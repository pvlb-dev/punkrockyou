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

### 1. `hero.png` - the README banner

- Size **1200 x 420** (a 1200 x 480 version is fine; the README scales it).
- Current placeholder: a vector rat holding a key over a keyboard, generated
  from `hero.svg` (editable source).
- **No text**: the README supplies the title, tagline and badges above it.
- Subject: a small neon rat, a key, a hint of a keyboard/terminal, dark grid,
  pink glow, a few green sparkles. Keep the rat cute, not menacing.

Prompt to start from (edit freely):

> Wide 1200x420 banner illustration for a hacker demo called "punkrockyou".
> A small friendly neon rat holding a golden key, standing on a dark keyboard,
> dark near-black background with a subtle grid, magenta and gold rim light,
> cyan and green accents, flat vector/cyberpunk poster style, high contrast,
> lots of empty dark space, no text, no logos, no watermark.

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

1. `hero.png` - hook, "573k parameters, one CPU, 59 minutes".
2. `architecture.svg` - the six steps.
3. `page.png` - the live demo, `123456` landing at #14.
4. the limits table - `kevin` vs `k3vin`; "not in the list is not safe".
5. `social-card.png` - close with the repo link.

Keep captions short. The honest line ("plausible generator, bad safety oracle")
is the story; do not let a video overclaim.
