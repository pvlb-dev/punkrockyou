# Art brief - README and video visuals

Placeholder art ships in this folder so the README is never broken. Replace it
with better art (Gemini or anything else) by keeping the **filenames**; the
README already points at them.

## Style tokens

| token | value |
|---|---|
| background | `#0b0d10` (near-black), panel `#12161c`, line `#263041` |
| hot accent | `#f04e6e` (punk pink) |
| warm accent | `#ffd166` (key yellow) |
| cool accent | `#22d3ee` (cyan), `#8b5cf6` (violet) |
| good accent | `#57d6a0` (green) |
| type | monospace, lowercase wordmark `punk` + `rockyou` (pink) |
| mood | neon punk terminal, dark grid, soft glow, no photo-realism |
| avoid | legible real passwords as art, stock-photo locks, busy gradients |

## Slots

### 1. `hero.jpeg` - the README banner (delivered)

- **1600 x 900**, 318 KB, generated with Gemini by the operator on 2026-12-10.
- The prompt started from the repo's earlier vector draft: a cyberpunk rat in a
  hoodie typing on a keyboard, surrounded by neon password chips (letmein,
  h4Xx0r, password7171, ...) and code panels, with the PUNKROCKYOU wordmark and
  the line "573k-parameter RAT · dumb password generator".
- Text in the art is fine for a poster hero; keep it legible and matching the
  copy. The README title/badges sit above it, so avoid making the art taller
  than 16:9.
- To replace: keep the filename `hero.jpeg` and the README picks it up. The old
  vector placeholder (`hero.png` / `hero.svg`) is retired.

### 2. `architecture.svg` - the six-step pipeline

- Keep this one **vector**: it carries exact labels (data, tokens, model,
  train, export, browser) and must stay readable at any size. Do not replace it
  with generated art unless the six labels survive exactly.
- If you want a stylized version, keep the same six boxes and the two bottom
  lines (held-out result, privacy).

### 3. `page.png` - the real screenshot

- A browser screenshot of `web/index.html?demo=1` (currently 1265x1672).
- Do **not** generate this with AI; it is evidence. Regenerate it after UI
  changes with the headless Chromium command in the project log.

### 4. `social-card.png` (optional) - poster version

- 1200 x 480 poster with the wordmark, tagline and the dumb-list chips
  (`social-card.svg` is the editable source). Useful for the GitHub social
  preview, a video title card, or a talk slide.

## For the Gemini video (if you try it)

A solid storyboard is in the README ("Make a video from this README" section).
Visuals to feed it, in order:

1. `hero.jpeg` - hook, "573k parameters, one CPU, 59 minutes".
2. `architecture.svg` - the six steps.
3. `page.png` - the live demo, `123456` landing at #14.
4. the limits table - `kevin` vs `k3vin`; "not in the list is not safe".
5. `social-card.png` - close with the repo link.

Keep captions short. The honest line ("plausible generator, bad safety oracle")
is the story; do not let a video overclaim.
