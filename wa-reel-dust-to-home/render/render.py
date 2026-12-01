#!/usr/bin/env python3
"""WA Construct - Oradell before/after Reel renderer.

Reproducible renderer for the "editing timeline" trend reel.
  python3 render/render.py            # full render + all deliverables
  python3 render/render.py --frames 0.5,9.0   # dump test frames only (to out/_test)

Reads script/edl.json (src paths relative to footage/oradell/), renders
1080x1920 @30fps with Ken Burns moves, phone-video grade/grain, and the
timeline overlay measured from reference/ref.mp4 (720x1280, scaled x1.5).
Requires: python3, numpy, pillow, opencv-python-headless, ffmpeg, Inter font.
"""
import argparse
import json
import math
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDL = os.path.join(ROOT, "script", "edl.json")
FOOT = os.path.join(ROOT, "footage", "oradell")
REF = os.path.join(ROOT, "reference", "ref.mp4")
MUSIC = os.path.join(ROOT, "reference", "music.mp3")
OUT = os.path.join(ROOT, "out")

W, H, FPS = 1080, 1920, 30
S = 1.5  # reference (720 wide) -> 1080

# ---------------------------------------------------------------- overlay geometry
# All values measured on reference frames (720x1280) and multiplied by 1.5.
STRIP_X0, STRIP_X1 = 171, 954          # ref 114..636
STRIP_Y0, STRIP_Y1 = 430, 564          # ref 287..376 (opaque black band)
THUMB_Y0, THUMB_Y1 = 437, 552          # ref 291..368 (thumbnail row)
THUMB_H = THUMB_Y1 - THUMB_Y0          # 115
TILE_W = 65                            # ref ~43 px per thumbnail tile
CLIP_R = 10                            # rounded corners of each clip block
CLIP_SEP = 4                           # black gap between adjacent clip blocks
PLAYHEAD_X = 563.25                    # ref 375.5
PLAYHEAD_W = 8
PLAYHEAD_Y0, PLAYHEAD_Y1 = 429, 563
PPS = 333.0                            # ref scrolls ~222 px/s -> px per second
PILL_W, PILL_H, PILL_R = 42, 40, 12    # ref 28x27 white trim handle
PILL_BAR_W, PILL_BAR_H = 5, 18         # ref ~3x12 dark bar inside pill
PILL_CY = 495                          # ref y 330
PLUS_BOX = (864, 464, 929, 528)        # ref 576..619 x 309..351
PLUS_R = 15
PLUS_ARM, PLUS_THICK = 30, 8           # ref 20 x 5
LABEL_CX, LABEL_BASE = 540, 323        # ref text centred on frame, baseline ~215
LABEL_SIZE = 57
HOOK_SIZE = 84                         # v4 hook text
HOOK_Y0 = 640                          # sprite top (text centred ~y770, clear of IG UI)
PRE_START_GREY = 19                    # area before t=0 in the ref strip
FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
    "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def ease_in_out(p):
    p = min(max(p, 0.0), 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * p)


def ease_motion(p):
    # Mostly linear (reads as a continuous camera move, even on 0.2s flashes)
    # with soft shoulders so pans don't start/stop abruptly.
    return 0.55 * p + 0.45 * ease_in_out(p)


# ---------------------------------------------------------------- grading
def grade(img, kind, warmth=0.0):
    """img float32 RGB 0..1. kind: 'before' | 'after' | 'hero'."""
    x = img
    lum = (x[..., 0:1] * 0.2126 + x[..., 1:2] * 0.7152 + x[..., 2:3] * 0.0722)
    if kind == "before":
        sat, gain, lift, expo, contrast = 0.80, (1.045, 1.01, 0.93), 0.035, 0.97, 0.90
    elif kind == "hero":  # v3: golden, lamp-lit finale (closer to the reference's mood)
        sat, gain, lift, expo, contrast = 0.97, (1.09, 1.0, 0.84), 0.010, 0.97, 1.02
    else:                 # v3: warmer, slightly lower exposure for the reveal
        sat, gain, lift, expo, contrast = 0.93, (1.07, 1.0, 0.87), 0.012, 0.95, 1.01
    x = lum + (x - lum) * sat
    # v4: warm the mids/shadows but keep near-whites neutral (white cabinets, walls, marble stay white)
    m = np.clip((0.90 - lum) / 0.35, 0.0, 1.0)
    g = np.array(gain, np.float32)
    x = x * (1.0 + (g - 1.0) * m) * expo
    x = (x - 0.5) * contrast + 0.5
    x = lift + x * (1.0 - lift)
    # gentle highlight roll-off (phone tone curve)
    x = np.where(x > 0.8, 0.8 + (x - 0.8) * 0.75, x)
    return np.clip(x, 0, 1).astype(np.float32)


def vignette_mask():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    return (1.0 - 0.16 * np.clip(d, 0, 1) ** 2.2)[..., None].astype(np.float32)


# ---------------------------------------------------------------- sources
# Renderer-side overrides of EDL motion values (documented deviations).
# IMG_4487: at zoom 1.0 a 9:16 window of a 4:3 landscape covers the full source
# height, so focus_y cannot keep the neighbour houses out of the top edge as the
# EDL note intends. A slightly tighter zoom achieves the note's intent.
OVERRIDES = {
    "before/IMG_4487.jpg": {"zoom": [1.10, 1.18], "focus_y": 0.66},
    # EDL note: "Floor-outlet cutout lower right sits near crop edge; nudge to 0.5 if visible" (it was).
    "after/VMD_033.jpg": {"focus_x": 0.50},
}


class Clip:
    def __init__(self, e, start):
        e = dict(e)
        if e.get("src") in OVERRIDES:
            e.update(OVERRIDES[e["src"]])
        self.e = e
        self.start = start
        self.dur = float(e["dur"])
        self.end = start + self.dur
        self.label = e["label"]
        self.is_gap = e["type"] == "gap"
        if self.is_gap:
            return
        src = e["src"]
        self.kind = "before" if src.startswith("before/") else "after"
        if os.path.basename(src) == "VMD_036.jpg":
            self.kind = "hero"
        im = cv2.cvtColor(cv2.imread(os.path.join(FOOT, src), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
        h0, w0 = im.shape[:2]
        z0 = max(e["zoom"])
        cover = max(W / w0, H / h0)
        # pre-scale so the final warp is a mild (~0.8x) downscale: no aliasing,
        # still sub-pixel accurate.
        k = min(1.0, cover * z0 * 1.25)
        if k < 1.0:
            im = cv2.resize(im, (round(w0 * k), round(h0 * k)), interpolation=cv2.INTER_AREA)
        self.img = grade(im.astype(np.float32) / 255.0, self.kind)
        self.h, self.w = self.img.shape[:2]
        self.cover = max(W / self.w, H / self.h)

    # Stabilised camera (v2): moves are SPEED-based, not distance-based, so a
    # 0.2s flash barely moves and a 1.3s shot glides; endpoints are clamped
    # first and then interpolated linearly, so the camera never hits the image
    # edge mid-move (which caused the sudden stops/jerks in v1).
    ZOOM_RATE = 0.035      # +3.5% scale per second for push_in / pull_out
    PAN_RATE = 66.0        # output px per second (~2.2 px/frame) for pans/tilts

    def _clamped(self, fx, fy, z):
        scale = self.cover * z
        hw, hh = W / 2 / scale, H / 2 / scale
        cx = min(max(fx * self.w, hw), self.w - hw)
        cy = min(max(fy * self.h, hh), self.h - hh)
        return cx, cy, scale

    def _endpoints(self, extra):
        if getattr(self, "_ep", None) and self._ep[0] == extra:
            return self._ep[1]
        e = self.e
        z0 = e["zoom"][0] * extra
        fx, fy, mv = e["focus_x"], e["focus_y"], e["move"]
        zr = 1.0 + self.ZOOM_RATE * self.dur
        if mv == "push_in":
            za, zb = z0, z0 * zr
        elif mv == "pull_out":
            za, zb = max(e["zoom"]) * extra, max(e["zoom"]) * extra / zr
        else:
            za = zb = z0 * (1.0 + 0.5 * self.ZOOM_RATE * self.dur)  # tiny drift-in
        a = self._clamped(fx, fy, za)
        travel = self.PAN_RATE * self.dur / a[2]   # source px
        dx = dy = 0.0
        if mv == "pan_right":
            dx = travel
        elif mv == "pan_left":
            dx = -travel
        elif mv == "tilt_up":
            dy = -travel
        elif mv == "tilt_down":
            dy = travel
        a = self._clamped((fx * self.w - dx / 2) / self.w, (fy * self.h - dy / 2) / self.h, za)
        b = self._clamped((fx * self.w + dx / 2) / self.w, (fy * self.h + dy / 2) / self.h, zb)
        self._ep = (extra, (a, b))
        return a, b

    def window(self, p, extra=1.012):
        """Return (cx, cy, scale) in source px for progress p (0..1)."""
        p = min(max(p, 0.0), 1.0)
        (ax, ay, as_), (bx, by, bs) = self._endpoints(extra)
        # constant velocity; scale interpolated geometrically (uniform zoom speed)
        s = as_ * (bs / as_) ** p
        return ax + (bx - ax) * p, ay + (by - ay) * p, s

    def render(self, t, drift=False):  # v2: synthetic handheld wobble disabled (read as shake)
        p = (t - self.start) / self.dur
        cx, cy, s = self.window(p)
        ang = 0.0
        ox = oy = 0.0
        if drift:  # subtle handheld micro-drift (within the 1.2% overscan)
            tt = t * 1.0
            ox = 2.6 * math.sin(2 * math.pi * 0.37 * tt + 0.7) + 1.2 * math.sin(2 * math.pi * 0.91 * tt + 2.1)
            oy = 2.2 * math.sin(2 * math.pi * 0.29 * tt + 1.9) + 1.0 * math.sin(2 * math.pi * 0.83 * tt)
            ang = 0.07 * math.sin(2 * math.pi * 0.23 * tt + 0.4)
        a = math.radians(ang)
        ca, sa = math.cos(a) * s, math.sin(a) * s
        # dst = R*S*(src - c) + (W/2, H/2) + offset
        M = np.array([[ca, -sa, W / 2 + ox - (ca * cx - sa * cy)],
                      [sa, ca, H / 2 + oy - (sa * cx + ca * cy)]], np.float32)
        return cv2.warpAffine(self.img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)

    def thumb(self):
        """Thumbnail tile (TILE_W x THUMB_H) from the clip's start framing."""
        cx, cy, s = self.window(0.0, extra=1.0)
        # tile shows a crop of the 9:16 frame, centred, with tile aspect
        hh = H / 2 / s
        hw = hh * TILE_W / THUMB_H
        x0, x1 = cx - hw, cx + hw
        y0, y1 = cy - hh, cy + hh
        sx, sy = TILE_W / (x1 - x0), THUMB_H / (y1 - y0)
        M = np.array([[sx, 0, -x0 * sx], [0, sy, -y0 * sy]], np.float32)
        small = cv2.resize(self.img, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        M2 = M.copy()
        M2[:, :2] *= 4.0
        return cv2.warpAffine(small, M2, (TILE_W, THUMB_H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REFLECT)


class VideoClip:
    """Real video segment (v4). 16:9 source cropped to 9:16 at focus_x; real camera motion only."""

    def __init__(self, e, start):
        self.e = dict(e)
        self.start = start
        self.dur = float(e["dur"])
        self.end = start + self.dur
        self.label = e["label"]
        self.is_gap = False
        self.kind = "after"
        cap = cv2.VideoCapture(os.path.join(FOOT, e["src"]))
        sfps = cap.get(cv2.CAP_PROP_FPS) or 29.97
        n = int(round(self.dur * FPS))
        want = [int(round((e["in"] + k / FPS) * sfps)) for k in range(n + 1)]
        first = want[0]
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        cache, idx = {}, first
        while idx <= want[-1]:
            ok, fr = cap.read()
            if not ok:
                break
            if idx in want:
                cache[idx] = fr
            idx += 1
        cap.release()
        last = max(cache)
        self.frames = []
        for wi in want:
            fr = cache.get(wi, cache[min(wi, last)] if min(wi, last) in cache else cache[last])
            self.frames.append(self._prep(fr))

    def _prep(self, fr):
        h0, w0 = fr.shape[:2]
        cw = h0 * W / H
        fx = self.e.get("focus_x", 0.5)
        x0 = min(max(fx * w0 - cw / 2, 0), w0 - cw)
        crop = fr[:, int(round(x0)):int(round(x0 + cw))]
        im = cv2.resize(crop, (W, H), interpolation=cv2.INTER_CUBIC)
        # gentle unsharp to offset the 1.78x upscale
        bl = cv2.GaussianBlur(im, (0, 0), 1.6)
        im = cv2.addWeighted(im, 1.35, bl, -0.35, 0)
        im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        return grade(im, "after")

    def render(self, t, drift=False):
        k = int(round((t - self.start) * FPS))
        return self.frames[min(max(k, 0), len(self.frames) - 1)].copy()

    def thumb(self):
        f = self.frames[0]
        hh = H
        hw = hh * TILE_W / THUMB_H
        x0 = (W - hw) / 2
        crop = f[:, max(int(x0), 0):int(x0 + hw)] if hw < W else f
        return cv2.resize(crop, (TILE_W, THUMB_H), interpolation=cv2.INTER_AREA)


def make_clip(e, start):
    return VideoClip(e, start) if e["type"] == "video" else Clip(e, start)


# ---------------------------------------------------------------- overlay
def aa_rounded(w, h, r, ss=4):
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), r * ss, fill=255)
    return np.asarray(m.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0


def pill_sprite():
    ss = 4
    im = Image.new("RGBA", (PILL_W * ss, PILL_H * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, PILL_W * ss - 1, PILL_H * ss - 1), PILL_R * ss, fill=(255, 255, 255, 255))
    bx0 = (PILL_W - PILL_BAR_W) / 2 * ss
    by0 = (PILL_H - PILL_BAR_H) / 2 * ss
    d.rounded_rectangle((bx0, by0, bx0 + PILL_BAR_W * ss, by0 + PILL_BAR_H * ss), PILL_BAR_W * ss / 2,
                        fill=(10, 10, 10, 255))
    im = im.resize((PILL_W, PILL_H), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def build_timeline(clips, total):
    """Pre-render the whole scrolling timeline row as premultiplied RGB + alpha.

    Coordinates: x = PAD + T*PPS. Area before T=0 / after the end = dark grey,
    gaps = black (the strip background), clips = rounded thumbnail blocks.
    """
    pad = int(STRIP_X1 - STRIP_X0) + 40
    tw = int(math.ceil(total * PPS)) + 2 * pad
    rgb = np.zeros((THUMB_H, tw, 3), np.float32)
    g = PRE_START_GREY / 255.0
    rgb[:, :pad] = g
    rgb[:, pad + int(round(total * PPS)):] = g
    vids = [c for c in clips if not c.is_gap]
    for c in vids:
        x0 = pad + c.start * PPS
        x1 = pad + c.end * PPS
        # separation only where it touches another clip / timeline start
        a = x0 + (CLIP_SEP / 2 if c.start > 1e-6 else 0)
        b = x1 - CLIP_SEP / 2
        ia, ib = int(round(a)), int(round(b))
        wblk = ib - ia
        tile = c.thumb()
        n = int(math.ceil(wblk / TILE_W))
        row = np.concatenate([tile] * n, axis=1)[:, :wblk]
        m = aa_rounded(wblk, THUMB_H, CLIP_R)[..., None]
        rgb[:, ia:ib] = rgb[:, ia:ib] * (1 - m) + row * m
    # trim handles: one pill centred on every clip edge (not at timeline start)
    pill = pill_sprite()
    edges = set()
    for c in vids:
        if c.start > 1e-6:
            edges.add(round(c.start, 4))
        edges.add(round(c.end, 4))
    py0 = PILL_CY - THUMB_Y0 - PILL_H // 2
    for T in sorted(edges):
        cx = pad + T * PPS
        px0 = int(round(cx - PILL_W / 2))
        a = pill[..., 3:4]
        sl = rgb[py0:py0 + PILL_H, px0:px0 + PILL_W]
        sl[:] = sl * (1 - a) + pill[..., :3] * a
    return rgb, pad


class Overlay:
    def __init__(self, clips, total):
        self.tl, self.pad = build_timeline(clips, total)
        self.strip_w = STRIP_X1 - STRIP_X0
        font = next(f for f in FONT_CANDIDATES if os.path.exists(f))
        self.font = ImageFont.truetype(font, LABEL_SIZE)
        self.labels = {}
        for c in clips:
            if c.label not in self.labels:
                self.labels[c.label] = self._label_sprite(c.label)
        # static layer: playhead + plus button (RGBA, AA via supersampling)
        ss = 4
        im = Image.new("RGBA", (W * ss // 4 * 4, 160 * ss), (0, 0, 0, 0))
        self.static_y0 = 420
        d = ImageDraw.Draw(im)
        oy = self.static_y0
        bx0, by0, bx1, by1 = PLUS_BOX
        d.rounded_rectangle((bx0 * ss, (by0 - oy) * ss, bx1 * ss, (by1 - oy) * ss), PLUS_R * ss,
                            fill=(255, 255, 255, 255))
        pcx, pcy = (bx0 + bx1) / 2, (by0 + by1) / 2 - oy
        d.rounded_rectangle(((pcx - PLUS_ARM / 2) * ss, (pcy - PLUS_THICK / 2) * ss,
                             (pcx + PLUS_ARM / 2) * ss, (pcy + PLUS_THICK / 2) * ss), 1.5 * ss, fill=(8, 8, 8, 255))
        d.rounded_rectangle(((pcx - PLUS_THICK / 2) * ss, (pcy - PLUS_ARM / 2) * ss,
                             (pcx + PLUS_THICK / 2) * ss, (pcy + PLUS_ARM / 2) * ss), 1.5 * ss, fill=(8, 8, 8, 255))
        d.rounded_rectangle(((PLAYHEAD_X - PLAYHEAD_W / 2) * ss, (PLAYHEAD_Y0 - oy) * ss,
                             (PLAYHEAD_X + PLAYHEAD_W / 2) * ss, (PLAYHEAD_Y1 - oy) * ss), PLAYHEAD_W / 2 * ss,
                            fill=(255, 255, 255, 255))
        im = im.resize((W, 160), Image.LANCZOS)
        self.static = np.asarray(im).astype(np.float32) / 255.0
        self.texts = {}
        for c in clips:
            tx = c.e.get("text")
            if tx and tx not in self.texts:
                self.texts[tx] = self._text_sprite(tx)

    def _text_sprite(self, text):
        """v4 hook text: bold white, soft shadow, centred under the timeline."""
        from PIL import ImageFilter
        ss = 2
        f = ImageFont.truetype(self.font.path, HOOK_SIZE * ss)
        im = Image.new("RGBA", (W * ss, 260 * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.multiline_text((W * ss // 2, 130 * ss), text, font=f, fill=(255, 255, 255, 255),
                         anchor="mm", align="center", spacing=10 * ss)
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(14 * ss)).point(lambda v: min(255, int(v * 1.15))))
        sh2 = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh2.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(3 * ss)).point(lambda v: int(v * 0.6)))
        sh = Image.alpha_composite(sh, sh2)
        im = Image.alpha_composite(sh, im).resize((W, 260), Image.LANCZOS)
        return np.asarray(im).astype(np.float32) / 255.0

    def _label_sprite(self, text):
        ss = 3
        f = ImageFont.truetype(self.font.path, LABEL_SIZE * ss)
        im = Image.new("RGBA", (420 * ss, 120 * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        # anchor: middle-baseline at (210, 90) in sprite coords
        d.text((210 * ss, 90 * ss), text, font=f, fill=(255, 255, 255, 255), anchor="ms")
        # very faint soft shadow so the label survives on white ceilings
        from PIL import ImageFilter
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(4 * ss)).point(lambda v: int(v * 0.22)))
        im = Image.alpha_composite(sh, im)
        im = im.resize((420, 120), Image.LANCZOS)
        return np.asarray(im).astype(np.float32) / 255.0

    def apply(self, frame, t, label, text=None):
        if text:
            sp = self.texts[text]
            a = sp[..., 3:4]
            sl = frame[HOOK_Y0:HOOK_Y0 + sp.shape[0]]
            sl[:] = sl * (1 - a) + sp[..., :3] * a
        # 1. opaque strip band
        frame[STRIP_Y0:STRIP_Y1, STRIP_X0:STRIP_X1] = 0.0
        frame[STRIP_Y0:STRIP_Y0 + 2, STRIP_X0:STRIP_X1] = 0.035   # faint top edge like the ref
        # 2. scrolling thumbnails (sub-pixel translation, no jitter)
        x_tl_at_strip0 = self.pad + t * PPS - (PLAYHEAD_X - STRIP_X0)
        M = np.array([[1, 0, -x_tl_at_strip0], [0, 1, 0]], np.float32)
        row = cv2.warpAffine(self.tl, M, (self.strip_w, THUMB_H), flags=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=(PRE_START_GREY / 255.0,) * 3)
        frame[THUMB_Y0:THUMB_Y1, STRIP_X0:STRIP_X1] = row
        # 3. playhead + plus button
        y0 = self.static_y0
        st = self.static
        a = st[..., 3:4]
        sl = frame[y0:y0 + st.shape[0]]
        sl[:] = sl * (1 - a) + st[..., :3] * a
        # 4. duration label
        lab = self.labels[label]
        lx0 = LABEL_CX - 210
        ly0 = LABEL_BASE - 90
        a = lab[..., 3:4]
        sl = frame[ly0:ly0 + lab.shape[0], lx0:lx0 + lab.shape[1]]
        sl[:] = sl * (1 - a) + lab[..., :3] * a
        return frame


# ---------------------------------------------------------------- frame renderer
class Renderer:
    def __init__(self):
        with open(EDL) as f:
            edl = json.load(f)
        self.clips = []
        t = 0.0
        for e in edl:
            c = make_clip(e, t)
            self.clips.append(c)
            t = c.end
        self.total = t
        self.nframes = int(round(self.total * FPS))
        self.vig = vignette_mask()
        self.overlay = Overlay(self.clips, self.total)

    def clip_at(self, t):
        for c in self.clips:
            if c.start - 1e-9 <= t < c.end - 1e-9:
                return c
        return self.clips[-1]

    def frame(self, i, overlay=True, t=None):
        if t is None:
            t = i / FPS
        c = self.clip_at(t)
        if c.is_gap:
            f = np.zeros((H, W, 3), np.float32)
        else:
            f = c.render(t)
            # phone-video softness + grain + vignette
            f = cv2.GaussianBlur(f, (0, 0), 0.65)
            f = f * self.vig
            rng = np.random.default_rng(1000 + i)
            n = rng.normal(0, 1, (H // 2, W // 2)).astype(np.float32)
            n = cv2.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)
            lum = f.mean(axis=2, keepdims=True)
            amp = 0.015 * (0.55 + 0.9 * lum * (1 - lum) * 2)   # strongest in midtones
            f = np.clip(f + n[..., None] * amp, 0, 1)
        if overlay:
            f = self.overlay.apply(f, t, c.label, c.e.get("text"))
        return c, f

    @staticmethod
    def to8(f):
        return (np.clip(f, 0, 1) * 255.0 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------- outputs
def ffmpeg_writer(path):
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
           "-map", "0:v", "-map", "1:a",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "18",
           "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "128k", "-shortest",
           "-movflags", "+faststart", path]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def render_all(r):
    os.makedirs(OUT, exist_ok=True)
    pub = os.path.join(OUT, "WA_Oradell_BeforeAfter_IG_9x16_NOMUSIC.mp4")
    p = ffmpeg_writer(pub)
    for i in range(r.nframes):
        _, f = r.frame(i)
        p.stdin.write(Renderer.to8(f).tobytes())
        if i % 60 == 0:
            print(f"frame {i}/{r.nframes}", flush=True)
    p.stdin.close()
    if p.wait() != 0:
        sys.exit("ffmpeg failed")
    dur = r.total
    prev = os.path.join(OUT, "WA_Oradell_BeforeAfter_IG_9x16_PREVIEW_refaudio.mp4")
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", pub, "-i", MUSIC,
                           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                           "-af", f"afade=t=out:st={dur - 0.25:.2f}:d=0.25", "-t", f"{dur:.3f}",
                           "-movflags", "+faststart", prev])
    return pub, prev


def covers(r):
    # hero end shot (VMD_036) near the end of its pull-out, no overlay
    hero = [c for c in r.clips if not c.is_gap and c.e["src"].endswith("VMD_036.jpg")][0]
    t = hero.start + hero.dur * 0.6
    i = int(t * FPS)
    _, f = r.frame(i, overlay=False, t=t)
    Image.fromarray(Renderer.to8(f)).save(os.path.join(OUT, "cover.jpg"), quality=95)
    _, f = r.frame(i, overlay=True, t=t)
    Image.fromarray(Renderer.to8(f)).save(os.path.join(OUT, "cover_with_overlay.jpg"), quality=95)


def read_frame(path, t, w, h):
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1",
                          "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return Image.frombytes("RGB", (w, h), out)


def contact_sheet(pub, total):
    tw, th = 216, 384
    times = [k / 2 for k in range(int(total * 2) + 1) if k / 2 < total]
    cols = 9
    rows = math.ceil(len(times) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * (th + 28)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    fnt = ImageFont.truetype(next(f for f in FONT_CANDIDATES if os.path.exists(f)), 20)
    for k, t in enumerate(times):
        im = read_frame(pub, t, tw, th)
        x, y = (k % cols) * tw, (k // cols) * (th + 28)
        sheet.paste(im, (x, y + 28))
        d.text((x + 6, y + 3), f"{t:.1f}s", font=fnt, fill=(230, 230, 230))
    sheet.save(os.path.join(OUT, "qa_contact_sheet.jpg"), quality=90)


def side_by_side(pub):
    times = [0.5, 4.0, 9.0, 12.0, 16.0, 19.9]
    tw, th = 360, 640
    sheet = Image.new("RGB", (len(times) * (2 * tw + 16), th + 40), (25, 25, 25))
    d = ImageDraw.Draw(sheet)
    fnt = ImageFont.truetype(next(f for f in FONT_CANDIDATES if os.path.exists(f)), 22)
    for k, t in enumerate(times):
        x = k * (2 * tw + 16)
        sheet.paste(read_frame(REF, min(t, 20.35), tw, th), (x, 40))
        sheet.paste(read_frame(pub, t, tw, th), (x + tw, 40))
        d.text((x + 6, 8), f"{t:.1f}s  ref | ours", font=fnt, fill=(235, 235, 235))
    sheet.save(os.path.join(OUT, "qa_side_by_side.jpg"), quality=90)


def self_check(r, pub):
    rep = []
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "default=nw=1:nk=1", pub]).decode())
    vdur = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-count_frames",
                                    "-show_entries", "stream=nb_read_frames,width,height,r_frame_rate,profile,pix_fmt",
                                    "-of", "compact", pub]).decode().strip()
    rep.append(f"container duration {dur:.3f}s (target {r.total:.2f} +-0.05): {'OK' if abs(dur - r.total) <= 0.05 else 'FAIL'}")
    rep.append("video stream: " + vdur)
    # decode all frames at low res and check black frames + cut times + overlay stability
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", pub, "-vf", "scale=270:480", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270, 3).astype(np.float32)
    n = fr.shape[0]
    # picture area outside the overlay (rows below the strip)
    pic = fr[:, 160:, :, :].mean(axis=(1, 2, 3))
    black = [i for i in range(n) if pic[i] < 6]
    exp_black = [i for i in range(n) if r.clip_at(i / FPS).is_gap]
    rep.append(f"frames decoded: {n}; black picture frames: {len(black)}; expected (gaps): {len(exp_black)}; "
               f"unexpected black: {sorted(set(black) - set(exp_black))}; gap frames not black: {sorted(set(exp_black) - set(black))}")
    # cut detection on the picture area
    diff = np.abs(np.diff(fr[:, 160:], axis=0)).mean(axis=(1, 2, 3))
    # a cut = a frame difference that spikes well above its neighbours
    # (pans over detailed textures give high but smooth differences)
    def nb(i):
        return max(diff[i - 1] if i > 0 else 0, diff[i + 1] if i + 1 < len(diff) else 0)
    cuts = [round((i + 1) / FPS, 3) for i in range(len(diff)) if diff[i] > 12 and diff[i] > 2.0 * nb(i)]
    edl_cuts = [round(c.start, 3) for c in r.clips[1:]]
    exp_frames = [math.ceil(c.start * FPS - 1e-6) / FPS for c in r.clips[1:]]
    miss = [round(e, 3) for e in exp_frames if not any(abs(e - c) < 0.5 / FPS for c in cuts)]
    rep.append(f"EDL cuts: {edl_cuts}")
    rep.append(f"detected cuts: {cuts}")
    rep.append(f"EDL cuts (frame-quantised) not detected: {miss}")
    # overlay stability: static parts (plus button, playhead) must be identical-ish every frame
    plus = fr[:, int(470 / 4):int(522 / 4), int(870 / 4):int(924 / 4)].mean(axis=(1, 2, 3))
    ph = fr[:, int(440 / 4):int(550 / 4), int(PLAYHEAD_X / 4)].mean(axis=(1, 2))
    rep.append(f"plus-button mean luma range across frames: {plus.min():.1f}..{plus.max():.1f}")
    rep.append(f"playhead mean luma range across frames: {ph.min():.1f}..{ph.max():.1f}")
    txt = "\n".join(rep)
    print(txt)
    with open(os.path.join(OUT, "qa_selfcheck.txt"), "w") as f:
        f.write(txt + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", help="comma list of times to dump as PNG test frames (no video)")
    ap.add_argument("--skip-video", action="store_true")
    args = ap.parse_args()
    r = Renderer()
    print(f"EDL: {len(r.clips)} entries, {r.total:.3f}s, {r.nframes} frames")
    if args.frames:
        d = os.path.join(OUT, "_test")
        os.makedirs(d, exist_ok=True)
        for t in [float(x) for x in args.frames.split(",")]:
            _, f = r.frame(int(round(t * FPS)), t=t)
            Image.fromarray(Renderer.to8(f)).save(os.path.join(d, f"t_{t:05.2f}.png"))
        return
    pub = os.path.join(OUT, "WA_Oradell_BeforeAfter_IG_9x16_NOMUSIC.mp4")
    if not args.skip_video:
        pub, _ = render_all(r)
    covers(r)
    contact_sheet(pub, r.total)
    side_by_side(pub)
    self_check(r, pub)


if __name__ == "__main__":
    main()
