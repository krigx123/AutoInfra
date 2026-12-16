# Design: AutoInfra

The locked system for the web frontend (`web/`). Every page reads this first and all pages share it. Change it on purpose; this file is the rule.

## System
- Genre: modern-minimal (industrial monitoring tool, not a marketing site)
- Landing "/": Workbench shape, Banner hero, search-led top bar, index-column footer (Hallmark draw 218389)
- App routes: app screen (sidebar shell, tables before cards, density is the design)
- Theme: Console, graphite colourway (Hallmark deal 2/3), adapted for condition monitoring (see "Deviations")
- Axes: dark / grotesk-sans / chromatic-amber, posture restrained

## Idea
An instrument kept by careful people. Graphite in three lightness steps, hairline panels cut from one surface, a reading face for what a person reads and a mono face only for what an instrument measured. Nothing glows. Not a neon terminal, not a glass dashboard, not a sci-fi control room.

## Tokens
`web/app/tokens.css` is the source of truth. It is a Tailwind 4 `@theme` block, so every token is both a CSS variable and a utility (`bg-paper-2`, `text-muted`, `border-rule`); no arbitrary hex in class strings. The names below are the design roles; in code the status colours are `--color-ok`, `--color-advisory` and so on, and the mono face is `--font-measured`.

```css
:root {
  /* ground, three steps, no lamp */
  --color-paper: oklch(17% 0.008 250);   /* page */
  --color-paper-2: oklch(21% 0.009 250); /* panel */
  --color-paper-3: oklch(13.5% 0.007 250); /* deepest: inputs, code, raw readings */
  --color-ink: oklch(95% 0.005 250); --color-ink-2: oklch(83% 0.008 250); --color-muted: oklch(71% 0.01 250);
  --color-rule: oklch(31% 0.01 250); --color-rule-2: oklch(42% 0.012 250);
  /* the instrument: every trace, reading and selection */
  --color-cool: oklch(77% 0.12 245); --color-cool-soft: oklch(29% 0.05 245);
  /* the person: primary action, focus, the technician's sign-off */
  --color-accent: oklch(95% 0.005 250); --color-accent-ink: oklch(17% 0.008 250); --color-focus: oklch(77% 0.12 245);
  /* status, four steps and an unknown; only on status */
  --status-ok: oklch(76% 0.13 150);       --status-ok-soft: oklch(25% 0.03 150);
  --status-advisory: oklch(85% 0.14 95);  --status-advisory-soft: oklch(27% 0.04 95);
  --status-high: oklch(74% 0.16 55);      --status-high-soft: oklch(27% 0.05 55);
  --status-critical: oklch(68% 0.19 25);  --status-critical-soft: oklch(26% 0.06 25);
  --status-unknown: oklch(71% 0.01 250);  --status-unknown-soft: oklch(24% 0.01 250); /* signal lost, no data */
  --font-body: "Host Grotesk", ui-sans-serif, system-ui, sans-serif;
  --font-measured: "Atkinson Hyperlegible Mono", ui-monospace, monospace;
  --radius-card: 10px; --radius-control: 6px; --radius-chip: 4px; --rule-hair: 1px; --shadow-card: none;
}
```

Section heads use `--text-section` (28 to 44 px, fluid) on the landing page only.
Spacing: 2 / 4 / 8 / 12 / 16 / 24 / 40 / 64 / 96 / 144 px (`--space-3xs` to `--space-4xl`).
Type scale (app, ratio 1.2): 12 / 14 / 16 / 19.2 / 23 / 27.6 / 33.2 px. Landing display goes to 56–72 px. Body 16 px, line-height 1.55. Heads Host Grotesk 500, tracking -0.03em, one weight and one colour. Labels and table heads are the body face a step smaller, sentence case, `--color-muted`, never tracked capitals. Measured values (readings with units, ids, timestamps) use the mono face with tabular, slashed-zero numerals; mono is never a label, head or button.

Grid: content capped at 1280 px and centred; 12 columns, 24 px gutter. App shell: 232 px sidebar plus fluid content; under 60rem (960 px, tablet portrait) the sidebar becomes a top menu.

## Status
| Level | Used for | Shown as |
|---|---|---|
| ok | risk LOW, ISO zone A/B, below threshold | chip in ok tint with the word |
| advisory | risk MEDIUM, ISO zone C | chip in advisory tint with the word |
| high | risk HIGH, above threshold | chip in high tint with the word |
| critical | risk CRITICAL, ISO zone D | chip in critical tint with the word |
| unknown | signal lost, no data, DB down | chip in grey with the word |

Colour is never the only carrier: every status has its word. Status colour never decorates a heading, a button or a background band.

## Controls
- Primary: `--color-accent` fill (pale ink) with `--color-accent-ink`, 6 px radius, 36 px tall in the app (44 px hit target) and 44 px on the landing page. One per screen.
- Secondary: 1 px `--color-rule-2` outline on `--color-paper-2`, same radius and height.
- Chips carry state only. Segmented controls for bearing pickers; the chosen segment on `--color-cool-soft`.
- Every control has 8 states (default, hover, focus-visible, active, disabled, loading, error, selected where it applies). Focus ring: 2 px `--color-focus`, offset 2 px, appears instantly.

## Charts
- Inline SVG built with d3-scale and d3-shape. No chart library styling, no decorative charts.
- Every chart has labelled axes with units, 3 to 5 solid 1 px gridlines, and a marked threshold drawn as a 1 px dashed `--color-ink` line (the only dashed line on a chart) with its value labelled at the right edge.
- A log axis is floored two decades under the threshold; values under the floor sit on the axis and the axis caption says how many.
- The series that argues is `--color-cool`; context series are `--color-muted`. Anomaly points get 6 px markers; DAQ clipping gets a distinct diamond; signal-lost snapshots are a hatched band, never a drop to zero.
- One y-axis per chart. Two units become two small charts sharing an x-axis (small multiples).
- Log scale only where the data needs it (reconstruction error), and the axis says "log scale".
- No gauges, donuts or pies. One value is a stat (figure plus label). Parts of a whole are a stacked horizontal bar. ISO zones are a horizontal zone band (A/B/C/D) with a marker at the estimated velocity.
- Text never wears the series colour; a swatch sits beside the label. Tooltips follow the pointer and the keyboard (arrow keys step through points).

## Motion
Character: still. A value changes when its source changes (`--dur-short`, ease-out); a chart may draw once on first load. No reveal on scroll, no hover lift, no parallax. Under `prefers-reduced-motion` everything ends at once.

## Demo data
When PostgreSQL is down the API refuses to answer (503) unless demo data is switched on. While it is on, every screen carries the demo banner (advisory tint, the words "Demo data" and where the numbers come from) and a button to turn it off. Demo numbers are never shown without it.

## Imagery
None. The product is the picture: every visual is real data rendered live. No generated images, no stock photos.

## Never
Purple or blue gradients, glassmorphism, glow, shadows under cards, cards inside cards, emoji as icons, decorative status dots, eyebrow labels, tracked capitals, middle-dot meta strings, arrows glued to link text, invented numbers or testimonials.

## Deviations from the Console theme
- Console uses amber for "a person". Amber is our advisory status here, so the primary action is a pale-ink fill instead, and amber appears only as a status.
- Console's ok and bad pair is widened to the four-step status scale above, plus grey for unknown.

## Exports
`web/app/tokens.css` (Tailwind 4 `@theme`).

## Recorded checker waivers

Hallmark's checker flags these four defaults; each is a deliberate choice for this product, waived in `web/app/globals.css`:

- 23: the accent token equals the ink token, because amber is reserved for advisory status.
- 44c and 59: the landing hero is a Banner, so the signature chart starts on the first screen.
- 72: a closed `<details>` keeps a hidden layout box in Chromium; the open panel is padded.
