# WA Construct — "Dust to Home" Instagram Reel (style mimic)

## Goal
One Instagram Reel (9:16, 1080x1920, 30fps, ~20s) for **WA Construct** that copies the editing style, pacing and music feel of the reference reel `reference/ref.mp4`, using only real WA footage.

## Reference breakdown (`reference/ref.mp4`, 720x1280, 20.5s, AAC stereo)
- Trend format: **"editing-timeline" overlay**. Every shot has a fake phone video-editor timeline strip across the upper third (~y=12–15% of the frame height):
  - a duration label centred above it in white bold sans with a comma decimal, e.g. `1,0s`, `0,8s`
  - a dark rounded strip holding small thumbnails of the clip, with white trim-handle pills at both ends of the selected clip, a vertical white playhead line in the centre, and a white rounded "+" button on the right
- Between many shots there's a **black "gap" frame** (~0.3–0.6s) showing only the timeline strip. It reads as scrolling the timeline from one clip to the next.
- Story arc: empty/dusty raw space → trades working (cutting, installing) → cabinetry and joinery going in → **reveal**: finished, warm-lit rooms (lamps, plants, golden light)
- Pacing: shots last 0.8–1.3s early on, with cuts speeding up to 0.2–0.5s on the final reveal. Detected cuts at: 1.0, 1.87, 3.13, 3.7, 3.9, 4.3, 5.17, 6.17, 7.53, 8.3, 9.4, 10.47, 11.6, 12.4, 12.7, 12.97, 13.77, 14.77, 15.53, 16.07, 16.33, 16.63, 17.13, 17.97, 18.53, 18.77, 19.0, 19.27, 19.6, 20.23
- Grade: muted, warm, slightly desaturated phone footage. The finished shots are warmer and brighter.
- No voiceover and no captions on screen. The title lives in the IG caption: "From dust, decisions and deadlines to a space that finally feels like home."
- Audio: a soft, emotional trending track (reference audio extracted to `reference/music.mp3`, mean -15 dB, peak -1.5 dB).

## Project (ONE project only, per the user's direction): **Oradell, NJ, WA Construct before/after**
This is a **before/after** reel. All media comes from the same house.
- `footage/oradell/before/`: phone photos from the Drive folder "Oradell Short listed PDF / Before" (HEIC, converted to JPG)
- `footage/oradell/after/`: professional finished photos from the same folder (VMD_*.jpg)
- Source PDFs (`Oradell - Before Photos.pdf`, `Oradell.pdf`) are in Drive if more context is needed.
The reference uses video clips. We have stills, so they're turned into motion with subtle Ken Burns push-ins/pans (and, optionally, AI camera-motion via Open-Generative-AI image-to-video on a few hero AFTER stills, camera move only and never altering the room's content, so the result stays a truthful record of our work).
Story mapping onto the reference arc: BEFORE (dated / raw / mid-demo rooms) → work in progress if any → AFTER reveal, with fast 0.2–0.5s cuts, warm grade. Where possible, pair the same room before → after.

## Honesty rule
Use only Oradell media. Don't invent quotes, prices, timelines or awards. AI motion may only move the camera; it must never add or change finishes or furniture.

## Music rule
Don't bake the reference's copyrighted track into the export we publish. Deliver:
1. `out/WA_DustToHome_IG_9x16_NOMUSIC.mp4`: the publish file. The trending sound gets added in the Instagram app with "Use audio" from the reference reel, which keeps it licensed and counts toward the trend.
2. `out/WA_DustToHome_IG_9x16_PREVIEW_refaudio.mp4`: internal preview only, cut to the reference audio so the team can judge the timing.

## Brand
WA Construct is a residential design-build contractor in New Jersey (Scotch Plains, Florham Park, Ridgewood, Haworth projects). It belongs to the same group as Home Estimator AI. Tone: calm, premium, trustworthy, craft-focused.
