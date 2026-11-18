# BIT Automatizaciones — Brand & Design System (for PDFs)

Everything here is encoded in `assets/brand.css`. Theme from the tokens; don't
hard-code raw values. Sampled from the live brand at bitautomatizacion.com.ar.

## Colors

| Token | Hex | Use |
|-------|-----|-----|
| `--bit-ink` | `#121212` | Headings, primary text |
| `--bit-bg` | `#ffffff` | Page background (white) |
| `--bit-panel` | `#eceff4` | Optional lavender-grey tint for a single panel (`.panel`) |
| `--bit-dark` | `#1f1f1f` | Dark sections / dark cover |
| `--bit-white` | `#ffffff` | Cards, dark-on-light text |
| `--bit-purple` | `#7b5cd6` | Accent 1 |
| `--bit-blue` | `#3f86e0` | Accent 2 |
| `--bit-grad` | purple→blue | Gradient for emphasis & big numbers |
| `--bit-muted` | `#5d5d66` | Secondary text on light |
| `--bit-muted-dark` | `#9a9aa3` | Secondary text on dark |
| `--bit-line` | `#dadce5` | Hairlines / borders |

One accent system only. Color signals emphasis, never decorates.

## Typography — Hanken Grotesk (bundled)

Type scale (use these, nothing in between): display 46px · h1 30px · h2 21px ·
h3 16px · body 14px · small 12px · kicker 11.5px.

- Big titles: `class="display"` or `h1`, weight 700, `letter-spacing:-.02em`,
  `line-height` ~1.05. Tight tracking is the signature look.
- Gradient text accent (like "Impulsá tu crecimiento"): wrap words in
  `<span class="grad">…</span>`, or use `.c-purple` / `.c-blue` per word.
- Body: 14px, `line-height` 1.55, color `--bit-ink`; secondary text `.muted`.

## Components (classes in brand.css)

- **Kicker / eyebrow** — bracketed, the BIT trademark label:
  `<span class="kicker brackets">Propuesta comercial</span>`
  On dark sections add `on-dark`.
- **Buttons** — `<a class="btn">Pedí tu demo <span class="arrow">↗</span></a>`
  (black pill on light; auto-inverts to white on `.dark`). Also `.pill`, `.tag`.
- **Cards** — `.card` (hairline + radius). Icon chip: `.card .ico`.
- **Metric / KPI** — `.card.metric` with `.n` (gradient number) + `.l` (label).
- **Grids** — `.grid-2`, `.grid-3`.
- **Tables** — plain `<table>`; styled to horizontal hairlines only.
- **Dark section** — `.dark` block for "Pedí tu demo" closings (mirrors the
  website's dark band). Use `.cover.dark` or `.cover.grad` for the cover page.
- **Cover** — `.cover.grad` (gradient) or `.cover.dark`; full-bleed (`@page:first`
  has zero margin).

## Logo — where to drop the official file

The bundled `assets/logo.svg` is an **approximation** (gradient sphere + "BIT"
wordmark). To use the real logo:

1. **Save the official file into `assets/`.**
   - Easiest path: name it `logo.svg` (overwrite the placeholder) → **no code
     changes needed**, every template already points at it.
   - If it's a PNG, save it as `assets/logo.png` and update the `src` in the
     templates (see below).
   - Prefer **SVG**; if PNG, use a transparent background at ≥3× the display size
     (the cover shows it ~44px tall, so ≥600px wide PNG).

2. **It's referenced in exactly one spot** — the cover brandbar — in both
   `templates/starter.html` and `templates/full_example.html`:
   ```html
   <div class="brandbar">
     <img src="../assets/logo.svg" alt="BIT"
          style="height:44px;filter:brightness(0) invert(1)">
   </div>
   ```

3. **The `filter:brightness(0) invert(1)` forces the logo to solid white** so it
   reads on the gradient/dark cover.
   - Real logo already has good contrast and you want its true colors on the
     cover → **delete that `filter`**.
   - Using the logo on a white content page → **no filter** (and if your mark is
     light, it won't show on white — keep a dark/color version for light pages).

4. Keep aspect ratio: set only `height` (or only `width`), never both.


- Generous whitespace; let headings breathe.
- Left-aligned, grid-aligned. Avoid centered body text.
- Hairlines and radius, never heavy boxes or full table gridlines.
- Near-black on white, or white on `--bit-dark`. No pure black on pure white (ink is `#121212`). Need a tinted block? Use `.panel` (lavender-grey), not a full-page background.

## MANDATORY signature
Every BIT document is signed **"BIT Automatizaciones"** with the link
`https://bitautomatizacion.com.ar/`:
1. The render script prints it in the **running footer of every page** — keep it.
2. On the final content page, also add the block:
   ```html
   <div class="bit-footer">
     <span><span class="sig">BIT</span> Automatizaciones — Soluciones de IA y automatización</span>
     <a href="https://bitautomatizacion.com.ar/">bitautomatizacion.com.ar</a>
   </div>
   ```

## Don'ts
- No system fonts (always Hanken Grotesk). No rainbow of colors — only the purple/blue accent.
- No heavy borders, drop shadows everywhere, clip-art, or centered walls of text.
- Never omit the BIT signature/link.
