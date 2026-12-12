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
`web/app/tokens.css` is the source of truth; Tailwind's theme maps to these variables (no arbitrary hex in class strings).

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
- Primary: `--color-accent` fill (pale ink) with `--color-accent-ink`, 6 px radius, 36 px tall (44 px hit target). One per screen.
- Secondary: 1 px `--color-rule-2` outline on `--color-paper-2`, same radius and height.
- Chips carry state only. Segmented controls for bearing pickers; the chosen segment on `--color-cool-soft`.
- Every control has 8 states (default, hover, focus-visible, active, disabled, loading, error, selected where it applies). Focus ring: 2 px `--color-focus`, offset 2 px, appears instantly.

## Charts
- Inline SVG built with d3-scale and d3-shape. No chart library styling, no decorative charts.
- Every chart has labelled axes with units, 3 to 5 solid 1 px gridlines, and a marked threshold drawn as a 1 px `--color-ink-2` line with its value labelled at the right edge.
- The series that argues is `--color-cool`; context series are `--color-muted`. Anomaly points get 6 px markers; DAQ clipping gets a distinct diamond; signal-lost snapshots are a hatched band, never a drop to zero.
- One y-axis per chart. Two units become two small charts sharing an x-axis (small multiples).
- Log scale only where the data needs it (reconstruction error), and the axis says "log scale".
- No gauges, donuts or pies. One value is a stat (figure plus label). Parts of a whole are a stacked horizontal bar. ISO zones are a horizontal zone band (A/B/C/D) with a marker at the estimated velocity.
- Text never wears the series colour; a swatch sits beside the label. Tooltips follow the pointer and the keyboard (arrow keys step through points).

## Motion
Character: still. A value changes when its source changes (`--dur-short`, ease-out); a chart may draw once on first load. No reveal on scroll, no hover lift, no parallax. Under `prefers-reduced-motion` everything ends at once.

## Never
Purple or blue gradients, glassmorphism, glow, shadows under cards, cards inside cards, emoji as icons, decorative status dots, eyebrow labels, tracked capitals, middle-dot meta strings, arrows glued to link text, invented numbers or testimonials.

## Deviations from the Console theme
- Console uses amber for "a person". Amber is our advisory status here, so the primary action is a pale-ink fill instead, and amber appears only as a status.
- Console's ok and bad pair is widened to the four-step status scale above, plus grey for unknown.

## Exports
`web/app/tokens.css` and the Tailwind theme extension in `web/tailwind.config.ts`.
