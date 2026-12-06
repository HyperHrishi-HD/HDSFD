# HDSFD — Next Mission (Winter Break)

**Status:** queued, not started. This is the mission of record after the 2026-11-29 delivery.
**Baseline:** `b0b8584` plus the assistant/phone polish commit that follows it. The live app is
`https://hdsfd.pythonanywhere.com`; the repository is a scrubbed public mirror and may lag the
live runtime files, so **always start from the live files**.

This file replaces the four "NOT NOW" bullets from the November mission with enough detail to
execute them without re-discovery. Do them in the order below unless the owner says otherwise.

---

## Guardrails (carry over from the November mission)

1. The live site is the source of truth. Pull the current live `index.html`, `app.js`,
   `hdsfd-ui.js`, `liquid-glass.js` and `app.py` before changing anything.
2. Workflow for every item: change → deploy → test the live site → fix what the live test
   exposes → deploy again → final live re-test. Local-only checks do not count as done.
3. Do not loosen, skip or delete a live check to make a change pass. Fix the behaviour or the
   check is wrong.
4. The Liquid Glass v3 system (`liquid-glass.js` + `liquid-glass-shader.js` + `.lg3-webgl` /
   `.lg3-css`) is the shared material for every surface, including the nav lens. Extend it;
   do not reintroduce `backdrop-filter` or substitute another design system.
5. Keep the public repository free of credentials, personal data, admin-only routes and private
   deployment details. Re-run gitleaks over full history before the final push.
6. Finish with a clean working tree, HEAD pushed, and the final deploy + full browser suite +
   API suite all recorded at the same commit, each later than the deploy.

---

## 1. Themes overhaul (highest priority)

### What exists today

- Eight theme classes live on `#app`: `theme-midnight`, `theme-obsidian`, `theme-cyber`,
  `theme-ocean`, `theme-sunset`, `theme-forest`, `theme-aurora`, `theme-rose`
  (`setTheme()` in `app.js`).
- `setTheme()` swaps the class, writes `hdsfd_theme` to `localStorage`, updates the
  `#current-theme-badge`, and highlights the selected `.theme-select-btn`.
- Guests are locked to Midnight unless `hdsfd_theme_unlocked_override` is set; the shop's
  "Cosmic Theme Key" is the unlock path.
- **The gap:** each class changes the page background gradient, but almost every surface,
  accent, border, glow, chart, note pad and tree tint is hard-coded purple/violet (Tailwind
  `purple-*`, `indigo-*`, `fuchsia-*` plus literal `rgba(124, 58, 237, …)` values). Switching
  themes therefore changes the wallpaper and nothing else.

### Goal

Switching a theme re-colours the **whole UI** — not just the background — while keeping the
existing glass character, spacing and layout pixel-identical.

### Work items

1. **Token layer.** Introduce a theme token block on `#app[class*="theme-"]` (or
   `data-theme`) with CSS custom properties for:
   - `--accent`, `--accent-strong`, `--accent-soft`, `--accent-contrast`
   - `--surface-1/2/3`, `--glass-tint`, `--glass-highlight`, `--glass-shadow`
   - `--text-1/2/3`, `--border-1/2`, `--focus-ring`
   - `--chart-1..4`, `--success`, `--warning`, `--danger`
   - `--tree-leaf`, `--tree-trunk`, `--tree-glow`, `--pad-*` (note pad tint per theme)
2. **Replace hard-coded purple.** Sweep `index.html`, `app.js`, `hdsfd-ui.js` for
   `purple-/indigo-/violet-/fuchsia-` utilities and literal purple rgba values on themed
   surfaces. Prefer tokens in CSS; where Tailwind utilities are unavoidable, add theme-scoped
   overrides rather than rewriting markup (the markup is large and the live suite asserts
   structure).
3. **Per-theme art direction.** Define eight coherent palettes (background, glass tint, accent,
   chart ramp, note pad, tree). Keep text contrast ≥ 4.5:1 for body and ≥ 3:1 for large text on
   glass; verify with a contrast probe on the rendered page.
4. **Instant, flash-free switching.** Apply the saved theme before first paint (inline boot
   script or a class on `<html>`), so a reload never flashes Midnight. Theme changes must
   re-colour without a reload and must not restart the tree animation.
5. **Every surface.** Dashboard, tasks/calendar/schedule, notes board and pad, assistant panel,
   shop and settings, music modal, Zen overlay, toasts, modals, scrollbars, focus rings and the
   nav lens all follow the active theme.
6. **Persistence + accounts.** A signed-in password or Google account keeps its theme across
   devices; guests keep the local theme. The shop unlock still gates premium themes.
7. **Reduced motion / low power.** No new continuous animation; existing motion stays behind
   `prefers-reduced-motion`.

### Acceptance

- For each of the eight themes: screenshot dashboard, tasks, notes, settings, assistant, music
  and Zen; the UI accent is visibly different from the other themes and text stays readable.
- Programmatic probe: computed accent/surface values differ per theme and equal the token
  values; contrast checks pass.
- Switching theme 20 times in a row leaks no listeners, leaves one theme class on `#app`, and
  keeps the selected state in Settings/shop correct.
- Reload after switching restores the theme with zero first-paint flash.
- Desktop layout bounding boxes are unchanged versus the pre-change baseline (allow only colour
  changes); mobile widths 360/390/430 still have no horizontal overflow.
- The full live browser suite and API suite pass on the final deploy.

### Risks

- Tailwind utilities outrank plain CSS: verify specificity on the real page, not just in source.
- The tree is drawn on canvas with its own palette; re-tinting it needs a redraw hook, not a CSS
  filter (a filter would also tint the glass behind it).
- Theme-locked guests must still see the sign-in prompt, not a silent no-op.

---

## 2. Tree upgrade

### What exists today

- `renderSanctuaryTree` / the canvas engine in `app.js` plus `liquid-glass.js`; a fixed
  full-viewport `#sanctuary-tree-layer` behind the cards.
- Growth is driven by lifetime coin XP with 100+ named stages ("Radiant Sapling" … "Cosmic
  World Tree"), a growth multiplier, vitality/healing, and shop buffs.
- Visuals are procedural but mostly static: a trunk, a canopy and a glow that step between
  stage presets as XP crosses thresholds.

### Goal

Make growth feel continuous and alive, and make the tree read clearly at every stage and
viewport — without hurting frame rate or the glass layers above it.

### Work items

1. **Continuous growth curve.** Replace threshold snapping with a smooth interpolated stage
   (or a small set of parametric growth functions) so the tree visibly grows between named
   stages; keep the existing stage names and XP thresholds for continuity.
2. **Better branching.** Deterministic seeded branching (stable across reloads, no flicker),
   with trunk taper, recursive branch angles, leaf clusters and depth-based shading. The same
   seed must produce the same tree for a given user.
3. **Seasonal / vitality states.** Vitality already exists; express it visually (leaf density,
   palette desaturation, falling leaves) and make healing visible.
4. **Depth and light.** Soft canopy shadows, rim light, parallax-free depth (no motion sickness),
   and a glow that scales with stage instead of a flat halo.
5. **Performance budget.** Target 60 fps at 1440×900 on the reference machine with the glass
   layers active; cap device pixel ratio at 2; pause rendering when the tab is hidden or Zen is
   open; degrade to the existing CSS tree when WebGL/2D canvas is unavailable.
6. **Mobile.** The tree stays visible through the glass at 360–430 px, never overlaps the bottom
   nav, and does not cost more than a few percent of a mid-range phone's frame budget.
7. **Tests.** Add deterministic checks: same seed → same geometry hash; XP increase → monotonic
   height/canopy area; stage boundaries align with names; no console errors; canvas present and
   non-blank (sample pixels).

### Acceptance

- A scripted XP sweep from stage 1 to the final stage renders every stage without a blank frame
  or console error, and the geometry hash is stable across reloads for the same seed.
- Frame-time sample stays within the budget on desktop; mobile keeps the no-overflow result.
- The tree remains visible through panels at the same clarity as today (pixel sample on the
  glass region).

### Risks

- A full rewrite of the renderer is tempting; keep the existing layer, stage names and XP
  economy, and replace only the drawing/growth internals.
- Deterministic seeds must not depend on `Math.random()` at draw time.

---

## 3. Coin system upgrade

### What exists today

- Coins are earned from focus sessions, task completion, exams and sign-in/subscribe rewards;
  lifetime coin XP drives the tree.
- Sinks: growth multiplier, coin boost, tree enchant, petals, aura, streak shield, theme key,
  crown. Prices range 50–500; sign-in grants +200 and the subscribe action +1000.
- Guest coins are local; signed-in coins sync through the API.

### Goal

A balanced, legible economy: predictable earn rates, meaningful choices, no runaway inflation,
no way to farm by refreshing, and a UI that explains what each purchase does.

### Work items

1. **Instrument first.** Log earn/spend per source per day (local + server) and build a small
   balance report; use it to set rates rather than guessing.
2. **Rate table.** Define coins/minute of focus, per task, per exam, daily streak, and caps per
   day. Remove or cap unbounded repeatable rewards (sign-in/subscribe) so they cannot be farmed.
3. **Sinks and pricing.** Re-price the shop against expected weekly income; add 2–3 meaningful
   mid/late-game sinks; keep "spending never shrinks the tree" behaviour.
4. **Anti-abuse.** Server-side validation for signed-in accounts (idempotent award keys,
   per-day caps, no client-supplied amounts); guests remain local and clearly marked.
5. **UI.** Show earn rate and next affordable item; explain buff duration and stacking; add a
   short transaction history; make insufficient-funds feedback specific ("need 9 more").
6. **Migration.** Existing balances and owned items survive; no negative balances; no duplicated
   awards when old clients retry.
7. **Tests.** Unit tests for the award/price functions and caps; live checks for buy/sell
   boundaries, persistence across reload, and guest/signed-in parity.

### Acceptance

- A simulated 30-day play loop stays within the intended coin band (no hyperinflation, no
  dead-end poverty); the report is in the final write-up.
- Buying at exactly the price succeeds; one coin short fails with a clear message.
- Reload, second device and guest→account merge preserve balance and items.
- No client can request an arbitrary coin amount from the API.

---

## 4. Full everything-audit

### Goal

A complete, evidence-backed pass over every feature and every screen, functional and visual,
with a defect log and a fix for everything real.

### Scope matrix

For each item, test: desktop 1440, laptop 1280, phone 360/390/430, light/dark system setting,
guest and signed-in states, empty and populated states.

- Home: clock, quote, soundscape, music deck, timer presets/custom/zen, schedule & status,
  starred tasks, tree, glass.
- Tasks: folders, add/edit/complete/delete, subtasks, priority, due/deadline, repeat, star,
  filters, search, calendar month navigation, schedule view, add class, exams, imports
  (CSV/ICS/PDF/TXT/DOCX + corrupt file), Google sync entry points.
- Notes: create, write, recolour, drag physics, resize, pen, pin, delete, board scroll on touch,
  pad colour follow, persistence.
- Assistant: server answer + badge, fallback signal, no-WebGPU message, Pro toggle persistence,
  Puter failure path, privacy gates (context off / actions off), history clear, action execution,
  greeting empty state.
- Music: search, play/pause, next/prev, queue, volume, mute, full player, background playback,
  hidden embed, dead track, relay and guest paths.
- Settings/shop: display name, stats, tree banner, every purchase, theme unlock, Drive backup
  states, account sign-in/out, password change, privacy toggles, footer links.
- Cross-cutting: keyboard focus order and visible focus, reduced motion, no console errors, no
  4xx/5xx on load, no horizontal overflow, tap targets ≥ 40 px, contrast, no clipped text,
  modals restore focus, Escape closes overlays.

### Method

1. Scripted Playwright pass for the mechanical checks (overflow, tap targets, console, network,
   screenshots per screen/width).
2. Manual review of the screenshots for look-and-feel defects the script cannot judge.
3. One defect log entry per issue: screen, width, steps, expected, actual, severity, fix commit.
4. Fix in severity order; redeploy; re-run the full live suites; keep the log in the final report.

### Acceptance

- Every matrix cell has a pass or a linked fix.
- Zero console errors and zero failed requests on a cold load of each screen.
- Both live suites green on the final deploy, with run IDs later than the deploy.

---

## Execution order and rough effort

| Order | Item | Rough effort | Depends on |
| --- | --- | --- | --- |
| 1 | Themes overhaul | 2–3 sessions | live file pull, token design |
| 2 | Everything-audit (first pass) | 1–2 sessions | themes landed, so the audit sees final colours |
| 3 | Tree upgrade | 2 sessions | stable theme tokens for tree palette |
| 4 | Coin economy | 1–2 sessions | instrumented data from normal use |
| 5 | Everything-audit (final pass) | 1 session | all of the above |

Run the everything-audit **after** themes land so contrast and look checks are done once against
the final palette, then a shorter final pass after the tree and coin work.

---

## Open questions for the owner

1. Should premium themes stay shop-locked, or unlock for any signed-in account?
2. For the tree: should users be able to choose a seed/species, or keep one signature tree?
3. Coin economy: is the goal a long grind (weeks per late item) or a short, generous loop?
4. Should the everything-audit include a written accessibility report, or fixes only?
5. Any theme names/palettes you specifically want (e.g. a school-blue or paper-white theme)?

---

## Definition of done for this mission

- All four items implemented on the live site, not just locally.
- Final deploy + full browser suite + API suite recorded at one commit, all later than the deploy.
- Working tree clean, HEAD pushed, gitleaks clean over full history, no new secrets.
- This file updated to mark what shipped and what moved to a later mission.
