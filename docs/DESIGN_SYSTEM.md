# Gridora design system (the rules every screen follows)

Distilled from the design guides reviewed for this project (motion library, table-behaviour guide, UI-research method,
mobile-quality bar, design-system generators, art-direction guide). Treated as guidance only; nothing was copied or installed.

## 1. One theme
- One theme only: **white/paper surfaces, ink (black) chrome, lime as the single accent.** No dark/light toggle.
- Tokens live in `styles/app.css` (colour), `styles/tokens.css` (space, radius, type, motion, status). Never write a raw colour in a component.
- Black is used for the top bar, primary-action borders, pressed/selected states and the selected cell header. Lime is the accent; on white, "green text" uses `--hi` (#3f6212, 6.9:1).
- No decorative glow, gradients, or stacked shadows. Elevation = `--shadow-1/2/3`.
- Text contrast >= 4.5:1 (status pairs in tokens.css are checked), focus ring always visible (`--ring`).

## 2. Icons
- One set (`components/icons.ts`, 24 grid, stroke 1.75, round caps, `currentColor`). **No unicode glyphs or emoji as icons.**
- Use `<Icon name=... />`; size comes from the parent (`.ico` = 1.15em; buttons 18px; hub 22px).
- Direction-sensitive icons (next/back arrows) get `className="ico-flip"` so they mirror in RTL.
- Icon-only controls have an `aria-label` and a `title`. States: rest, hover, pressed (scale .88), on (`aria-pressed`, ink + lime), disabled (.4), focus ring.
- Every hub task has its own icon (`TASK_ICONS`), every data-operation category too (`OP_ICONS`).

## 3. Motion
- Tokens: `--dur-1` 120ms (hover/press), `--dur-2` 200ms (menus, panels), `--ease` cubic-bezier(.2,0,0,1). Nothing slower than 280ms except the gooey menu.
- Animate transform and opacity only; origin-aware menus; modals scale in from .985.
- `prefers-reduced-motion` removes all of it (global rule in tokens.css).

## 4. Tables and lists (from the table-behaviour guide)
- Sticky opaque headers; fixed column widths; single tab stop per grid with arrow-key movement.
- Sorting cycles asc -> desc -> off with `aria-sort`; shift-click selects ranges; hover-only actions appear only on `(hover: hover)` devices and are always visible on touch.
- Density 32/36/48px; skeleton, empty and error states for every list.

## 5. Process for a new screen
1. List 4-6 products that solve the same problem and note what they do for empty/loading/error/keyboard/touch.
2. Build with tokens and `<Icon>`; no hard-coded text; logical CSS only (RTL first).
3. Check in a real browser: contrast, focus, 360px width, keyboard-only, reduced motion.
4. Plain Persian wording, no jargon.
