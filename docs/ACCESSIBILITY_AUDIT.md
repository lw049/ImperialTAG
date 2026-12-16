# Accessibility audit - ImperialTAG workspace (v2.5.0)

- **Date:** 16 December 2026
- **Scope:** the offline web workspace (`src/imperialtag/static`), served by
  `python -m imperialtag serve` on 127.0.0.1:8600.
- **Tooling:** agent-browser 0.45.0 driving Chrome 158.0.8127.107 with the embedded
  axe-core 4.12.1 audit (no CDN); hand-written contrast and layout probes through the
  browser's JavaScript console.
- **Target:** WCAG 2.2 level AA.

## Method

1. **Automated audit** with axe-core on the Overview, Appraisal and Advanced tabs at
   1280x800, and on the Overview at 320x640.
2. **Manual contrast** for SVG chart text, which axe reports as *incomplete* because it
   cannot resolve the background behind SVG text: computed the WCAG ratio from the
   rendered `fill` and the nearest painted ancestor background.
3. **Keyboard walk**: 28 real Tab key presses, recording `document.activeElement` after
   each; then the ARIA tablist pattern with ArrowRight, ArrowLeft, Home and End.
4. **Reflow** (1.4.10): 320 px viewport, then a real `window.scrollTo` to see whether
   the page actually scrolls horizontally.
5. **Target size** (2.5.8): measured every visible button, link, input, select and tab.
6. **Structure / accessible names**: the accessibility-tree snapshot plus table
   captions and landmark/heading inspection.

## Results

| Check | Result |
| :--- | :--- |
| axe-core, Overview 1280 / 320 | 0 violations (55 passes at 320) |
| axe-core, Appraisal 1280 | 0 violations (54 passes) |
| axe-core, Advanced 1280 | 0 violations, 0 incomplete (54 passes) |
| SVG text contrast (manual) | 49 nodes on Overview, 35 on Appraisal; minimum 5.42:1 (Mean, magenta on white), all >= 4.5:1 |
| Keyboard walk | 28 steps in DOM order, wraps through BODY back to the skip link; no trap |
| Tablist keys | ArrowRight/ArrowLeft move and wrap, Home/End jump; `aria-selected` and the visible panel follow |
| Reflow at 320 px | no horizontal scroll (scrollWidth 320, `scrollX` 0 after a forced scroll) |
| Target size | range inputs now 24 px high; the native 16x16 checkbox is a user-agent control with a large text label |

The tab sequence is: skip link, scenario select, New/Clone, Research lab, Export, eight
sliders, Methods controls, Reset, the selected tab, the active panel, its table and
chart regions, then back to the start. Disabled controls are correctly skipped, and
only the selected tab is in the Tab order (the rest use arrow keys).

## Findings fixed

| # | Finding | Fix |
| :--- | :--- | :--- |
| 1 | `aria-labelledby` on a role-less `.rail-section` (`aria-prohibited-attr`) | `role="group"` in `index.html` |
| 2 | `aria-label` on a role-less `.sdi-legend` | `role="group"` in `app.js` |
| 3 | SDI matrix text: white-on-blue intended, but `.data-table td` outranked the `.sdi-p3` colour, leaving charcoal on Imperial Blue (about 1.6:1) | double-class selectors (`.sdi-cell.sdi-p3`) in `styles.css` |
| 4 | Negative totals in crimson `#DC143C` on `#EDEDF2` (4.26:1) | table-footer background to Imperial Light Grey `#F5F5F5` (4.77:1) |
| 5 | Consensus "top" cell: slate-ink on the Imperial-Blue tint (4.36:1 on a striped row) | charcoal span in `styles.css` |
| 6 | Reflow: the 758 px SDI table escaped its scrolling wrapper and scrolled the page 448 px at 320 px | `contain: paint` on `.table-wrap`; verified 0 px scroll |
| 7 | Range inputs were 20 px high (target size 2.5.8) | 24 px in `styles.css` |

## Not covered / known limits

- No real screen-reader session (NVDA/JAWS/VoiceOver was not available). Accessible
  names and roles were checked through the accessibility tree and axe, which is an
  approximation.
- Text spacing (1.4.12), 400% zoom beyond the 320 px reflow check, and content on
  hover (1.4.13) were not separately exercised.
- axe's remaining *incomplete* item is SVG contrast, covered manually above.
- The native checkbox stays 16x16 (2.5.8 user-agent-control exception); its label is
  a much larger click target.
- **Python matrix:** only 3.14 is installed on this machine (`py -0p`). The 3.11-3.13
  jobs are configured in `.github/workflows/tests.yml` but have not been executed
  locally; they are CI-only until a runner with those interpreters is available.

Re-run the audit after a UI change: start the server, then
`agent-browser a11y --tags wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa --session <name>`
on each tab, and repeat the 320 px reflow probe.
