# Rendered motion (video and GIF from code)

For producing a video or GIF file: hero loop, product demo, animated explainer.

## Live motion or a file

| Criterion | Build it live (CSS, JS) | Render a file |
|-----------|-------------------------|---------------|
| Reacts to input, data or theme | Yes | No |
| Text must stay sharp, translatable, readable by assistive tech | Yes | No: pixels, needs a text alternative |
| Weight | Simple shapes and UI | Layers or effects too costly to run live |
| Destination accepts no code (social, CMS media field, email, chat) | No | Yes |

On a site you control, default to live motion.

## Frame-driven contract

- One clock: every frame is a function of time. Expose `seek(t)` that draws the frame for `t`, in any order, any number of times.
- No CSS keyframes or transitions, `setTimeout`, `requestAnimationFrame` deltas or `Date.now()` in rendered output. A timeline library is paused and seeked.
- Randomness is seeded. No network requests during render; fonts and images are local and loaded before frame 0.
- The chosen tool's own docs add rules on top of these.

## Loop, pacing and checks

- A loop of duration `D` has `seek(0)` equal to `seek(D)`. Encode frames `0` to `D * fps - 1`; adding the frame at `D` shows the first frame twice.
- Return elements to their start by motion, not by a jump.
- After each move, hold long enough to read its text once.
- One idea per scene; motion shows a state change, not constant activity.
- Before delivery, open the frames at start, mid-move, each hold, last frame and `D`. Check that text fits, nothing is clipped, frame 0 has the correct font, the loop seam matches and placeholder figures are labelled as examples.

## Delivery on the web

```html
<video muted loop playsinline preload="none" poster="hero.jpg" aria-label="..." width="1280" height="720">
  <source src="hero.mp4" type="video/mp4">
</video>
```

- Start playback from script when the video is near the viewport and `prefers-reduced-motion` does not match; otherwise the poster stays. `autoplay` in markup cannot honour that preference.
- Motion that starts automatically, lasts more than 5 s and sits beside other content needs a pause, stop or hide control (WCAG 2.2.2, level A). A loop counts.
- Prefer MP4 or WebM over GIF: GIF files are larger and have no controls. With WebM or AV1 sources, read `webkit-motion-boot.md` in this folder.

## GIF limits

- At most 256 colours per frame, so gradients band. Frame delays are stored in hundredths of a second, so 30 fps is not exact.
- Fewer frames, fewer colours or smaller dimensions reduce size; 10-30 fps and 48-128 colours are a working range.
- Slack, per Anthropic's `slack-gif-creator`: emoji 128x128 and under 3 s, message 480x480.

## Tools

Check what is installed first. Install or download nothing, `npx` packages included, without the user's approval. Never use paid generation (hosted rendering, AI video, voice or music) without explicit approval.

| Tool | Pick it for | License |
|------|-------------|---------|
| Remotion | Video composed as React components, data-driven variants | Remotion License: free for individuals, non-profits, evaluation and for-profit organizations with up to 3 employees; larger ones need a company license. Confirm before adopting |
| HyperFrames | Video from HTML with a paused, seekable timeline | Apache-2.0. Its CLI needs Node.js 22.19+ and FFmpeg; its skills send a usage note unless the user declines, so ask first |
| Manim (Community) | Maths, graph and system diagram explainers | MIT |
| FFmpeg | Encoding frames to MP4, WebM or GIF | LGPL 2.1+; builds with GPL parts enabled are GPL |

A headless browser already in the project can capture the `seek(t)` frames for FFmpeg to encode, with no extra framework.

## Sources

Read as reference; no text copied. [`motion-graphics-skills`](https://github.com/charlie947/motion-graphics-skills) `d99fc1b` (MIT), [`hyperframes`](https://github.com/heygen-com/hyperframes) `9dd7dfd` (Apache-2.0), [`ECC`](https://github.com/affaan-m/ECC) `manim-video` `b5aa19e` (MIT), [`anthropics/skills`](https://github.com/anthropics/skills) `slack-gif-creator` `719bc4d` (Apache-2.0), [Remotion license](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) `a4f5253`, [WCAG 2.2.2](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html). Read on 2026-12-29; Remotion announces license changes in 5.0.
