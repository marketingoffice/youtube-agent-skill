# QA Report: WA Oradell Before/After IG Reel

**Verdict: PASS, ready to post** (2 optional polish items listed below)

## Technical
| Check | Result |
|---|---|
| Format | 1080x1920, 30fps, H.264 High, yuv420p, +faststart ✅ |
| Duration | 20.500s, matches the reference so the trending audio lines up ✅ |
| Cuts | 28/28 EDL cuts land on the reference's beat times (frame-quantised) ✅ |
| Black frames | only the 4 intended timeline "gaps" (97 frames) ✅ |
| Overlay | stable, no flicker; geometry measured against the reference ✅ |
| Publish file audio | silent track, so the trending sound is added in-app via "Use audio" ✅ |
| File size | 40 MB (fine for IG) ✅ |

## Style match against the reference
- Editing-timeline overlay (duration label, thumbnail strip, trim pills, playhead, "+") ✅ matches closely
- Black scroll-gap frames between early shots ✅ (the ~1s gaps at 1.0s and 5.2s are as long as the reference's)
- Pacing: slower "before" shots, then pairs, then 0.2–0.5s reveal cuts, ending on the warm fireplace hero shot ✅
- Grade: muted and warm before; bright and warm after. The reveal is brighter than the reference's moody phone footage, because the pro photos were kept natural so the finishes aren't misrepresented. ⚠️ acceptable

## Honesty, brand and safety
- ONE project only (Oradell); every frame is from that house ✅
- No workers' faces, no other company's branding, no house numbers or plates ✅
- Copy: no invented timeline, price, quote, award or client name ✅. "Same house, start to finish" is accurate ✅
- Motion is Ken Burns on real photos only; no AI changes to the content ✅

## v2 camera fix (shake)
- v1: peak camera speed of 31 px/frame (the fast pans juddered), sudden stops when the crop hit the photo edge mid-tilt, and synthetic handheld wobble with rotation.
- v2: speed-based moves (~2.2 px/frame and 3.5% zoom per second), edges clamped before interpolating, wobble removed. Measured: peak 2.6 px/frame, no jerk; the rendered video's p95 frame-to-frame shift is 2.6 px ✅

## v4 (hook and retention)
- 0–1.0s: real kitchen video plus on-screen text "This house…", hard cut to the foundation pit with "…started as this." (hook in the first second)
- Before section cut from 8.3s to 4.2s; first room pair now lands at 5.2s (was 9.4s)
- Real tour video used for the after side of the family-room, foyer, kitchen and bath pairs, and for 4 reveal shots (built-ins, range, dining, mudroom)
- Grade: warmth applies to mids/shadows only, so whites, cabinets and marble stay neutral
- Privacy: the tour's burned-in address (clip_00 1–6s), its "6 / 4.5" stat overlays (clip_02) and its contact end card (clip_06) are all excluded ✅
- Self-check: 20.5s, every cut on its beat, black frames only in the single gap, overlay stable ✅
- Known minor: the kitchen appears twice (hook, then the pair payoff); the video clips are 1080p crops upscaled to 9:16, so they're slightly softer than the stills

## Optional polish (not blocking)
1. 12.0s: the VMD_010 shower "after" crop is mostly plain marble wall, which makes it the weakest match-cut. It could shift focus_x toward the bench.
2. 2.0–3.0s: IMG_5461 shows neighbour houses along the top edge. A slightly tighter zoom would hide them.
3. Caption Option A borrows the reference creator's phrase "dust, decisions and deadlines". That's fine as a trend nod, but Option C or a reworded line is safer if originality matters.

## Posting steps
1. Upload `out/WA_Oradell_BeforeAfter_IG_9x16_NOMUSIC.mp4` as a Reel
2. Audio: open the reference reel → "Use audio" (or search the track name) → music 100%, original 0%
3. Cover: `out/cover.jpg`. Caption and hashtags: copy/INSTAGRAM_COPY.md Option A. Location: Oradell, New Jersey
4. Pinned first comment, Stories and DM replies: see copy/INSTAGRAM_COPY.md sections 3 and 6
