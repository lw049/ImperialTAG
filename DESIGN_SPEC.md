# ImperialTAG Design Specification

Extracted from the Imperial College London design authority at
`C:\Users\Lucas\OneDrive - Imperial College London\Design` (DESIGN.md, AGENTS.md,
`tokens/brand.yaml`, `tokens/brand.css`, `tokens/tailwind.tokens.js`,
`tokens/imperial_theme.py`, and the Font/Logos asset folders).

Every ImperialTAG view, chart, table and export MUST conform to this document.

## 1. Colour

### Signature palette
| Token | Hex | RGB | Role |
| :--- | :--- | :--- | :--- |
| Imperial Blue | `#0000CD` | 0, 0, 205 | Primary brand, buttons, links, focus rings, data series 1 |
| Imperial Navy | `#000080` | 0, 0, 128 | Dark canvas, headers, hover state, data series 9 |
| White | `#FFFFFF` | 255, 255, 255 | Default page canvas |
| Black | `#000000` | 0, 0, 0 | High-contrast print text |

### Canvas & neutrals
| Token | Hex | Role |
| :--- | :--- | :--- |
| Imperial Cream | `#FBF7DC` | Warm accessible canvas, report cover |
| Cream Alt | `#F8F3C6` | Secondary warm fill |
| Imperial Light Grey | `#F5F5F5` | Cool canvas, card and table stripe fills |
| Imperial Charcoal | `#232333` | Primary body text, dark UI surface |
| Imperial Slate Grey | `#708090` | Secondary text, borders, gridlines, inactive states |

### Extended 30-hue system (tiers)
- Shades: Black `#000000`, Charcoal `#232333`, Navy `#000080`, Saddle Brown `#8B4513`,
  Teal `#008080`, Magenta `#C71585`, Indigo `#4B0082`, Crimson `#DC143C`,
  Orange Red `#FF4500`, Dark Green `#006400`.
- Pure hues: White `#FFFFFF`, Slate Grey `#708090`, Imperial Blue `#0000CD`,
  Yellow `#FFFF00`, Turquoise `#40E0D0`, Violet `#EE82EE`, Medium Blue Slate `#7B68EE`,
  Red `#FF0000`, Dark Orange `#FF8C00`, Spring Green `#00FF7F`.
- Tints: White `#FFFFFF`, Light Grey `#F5F5F5`, Deep Sky Blue `#00BFFF`, Khaki `#F0E68C`,
  Pale Turquoise `#AFEEEE`, Light Pink `#FFB6C1`, Lavender `#E6E6FA`, Salmon `#FA8072`,
  Orange `#FFA500`, Pale Green `#98FB98`.

### Data visualisation sequence (strict order)
1. `#0000CD` Imperial Blue
2. `#C71585` Magenta
3. `#7B68EE` Medium Blue Slate
4. `#FF4500` Orange Red
5. `#008080` Teal
6. `#FF0000` Red
7. `#006400` Dark Green
8. `#8B4513` Saddle Brown
9. `#000080` Navy
10. `#708090` Slate Grey

Every chart in ImperialTAG (Python and frontend SVG) assigns series colours in this
order. Framework defaults (`#1f77b4`, `#3b82f6`, `#0d6efd`) are forbidden.

### Accessibility
- Imperial Blue on white: 7.42:1 (WCAG AAA). Navy on white: 13.9:1. Charcoal on white: 14.8:1.
- Never place Light Grey, Yellow, Pale Turquoise or Khaki text on white.
- Body text minimum contrast 4.5:1; large text 3:1.
- Colour is never the only carrier of meaning: charts pair colour with labels,
  patterns or direct annotation.

## 2. Typography

### Families
- Display: `'Imperial Sans Display'` (hero titles, big numbers, chart titles).
- Text: `'Imperial Sans Text'` (body, UI, tables, captions).
- Fallback: `Arial, Helvetica, sans-serif` when Imperial Sans cannot be loaded.
- Never substitute Times New Roman, Calibri or Roboto.

### Weights
Extralight 200, Light 300, Regular 400, Medium 500, Semibold 600, Bold 700, Extrabold 800.

### Scale (CSS custom properties from brand.css)
- Hero: `clamp(2.5rem, 5vw, 4.5rem)`, line-height 1.1, Display 700.
- H1: `clamp(2rem, 3.5vw, 2.75rem)`, line-height 1.15, Display 600.
- H2: `clamp(1.5rem, 2.5vw, 2rem)`, line-height 1.2, Text 600.
- H3: `clamp(1.25rem, 1.8vw, 1.5rem)`, line-height 1.25, Text 600.
- Body large: 1.125rem / 1.4.
- Body: 1rem / 1.5.
- Body small: 0.875rem / 1.4.
- Caption: 0.75rem / 1.35.

### Five-level hierarchy
1. Primary body text (Regular 400, no bullet).
2. Section subheading (Semibold 600, no bullet).
3. First-level bullet (Regular 400, disc bullet in Imperial Blue).
4. Second-level bullet (Regular 400, en-dash or circle).
5. Third-level bullet (Regular 400, square or hyphen).

### Mechanics
- Sentence case for section headings; title case only for formal document titles.
- Dates in prose: `Day Month Year` (e.g. 26 October 2026). Footers: `DD/MM/YYYY`.
- Numbers one to nine spelled out in prose; numerals with units.
- First mention "Imperial College London", then "Imperial"; never "ICL".

## 3. Spacing & Layout

- Base unit 8 px. Scale: 4, 8, 16, 24, 32, 48, 64 px.
- Desktop ≥1280 px: 12-column grid, 24 px gutter, 1280 px max content width.
- Tablet 768–1279 px: 8-column grid, 16 px gutter.
- Mobile <768 px: 4-column grid, 16 px margins.
- Border radii: 4 px (controls/buttons), 8 px (cards), 16 px (panels).
- Presentation margins (16:9) when exporting slides: top 14 mm, bottom 12 mm,
  left/right 18 mm. A0 poster margin 50 mm, gutter 25 mm.

## 4. Components

### App header
- White or Navy bar, Imperial wordmark left aligned at 28–36 px height.
- Product name in Imperial Sans Display Semibold next to the wordmark.
- Sticky on scroll; bottom hairline Slate Grey at 20% opacity.

### Navigation tabs
- Text style: Imperial Sans Text Medium, 0.875 rem, sentence case.
- Active: Imperial Blue text with 2 px Imperial Blue bottom border.
- Inactive: Slate Grey; hover: Navy.
- Keyboard focus: 2 px Imperial Blue outline, 2 px offset.

### Buttons
- Primary: Imperial Blue fill, white text, 4 px radius, 8/16 px padding.
  Hover: Navy `#000080`. Disabled: Slate Grey fill, white text.
- Secondary: transparent fill, 1.5 px Imperial Blue outline, Imperial Blue text.
- Destructive: Orange Red `#FF4500` (never a framework red).
- Focus ring: 2 px `#0000CD` outline with 2 px offset on every interactive element.

### Cards / panels
- White surface, 8 px radius, 1 px Slate Grey at 20% border, 24 px padding.
- Section title H3 in Charcoal, optional eyebrow caption in Imperial Blue.
- Optional cream `#FBF7DC` variant for callouts and report covers.

### Tables (AST / TEE / Public Accounts / AMCB / SDI)
- Header row: Navy background, white Imperial Sans Text Semibold 0.75 rem, uppercase tracking 0.04 em.
- Body rows: 0.875 rem, Charcoal; alternating white / Light Grey stripes.
- Numeric columns right-aligned, tabular numerals, £ with thousands separators,
  negative values in Crimson `#DC143C`, positive in Dark Green `#006400`.
- 1 px Slate Grey at 25% row rules. No vertical rules.
- Caption above table: 0.75 rem Slate Grey, explains units and price base.

### Sliders
- Track: 4 px Light Grey, filled portion Imperial Blue, thumb 16 px Imperial Blue circle with white 2 px border.
- Label row: parameter name (Text Medium), live value right aligned in Imperial Blue tabular numerals.
- Focus ring as buttons.
- Each slider pairs with a numeric readout and unit.

### Charts (SVG, hand-rendered)
- Canvas white; axes and gridlines Slate Grey at 30% (`#708090`), 1 px.
- Axis labels 0.75 rem Slate Grey; chart title 1 rem Semibold Charcoal.
- Data colours follow the 10-hue sequence.
- Tornado: diverging horizontal bars, negative Orange Red `#FF4500`, positive Imperial Blue `#0000CD`, centre axis Slate Grey.
- Monte Carlo histogram: Imperial Blue bars with 60% opacity, 5th/50th/95th percentile lines in Navy, Taupe absent; mean line Magenta `#C71585`.
- Choropleth: 5-class sequential ramp from Light Grey `#F5F5F5` through `#7B68EE` to Imperial Blue `#0000CD`; zone outlines white 1 px; hover tooltip.
- Every chart has an accessible text summary and a data table equivalent.

### Map
- Rendered with Leaflet, vendored locally under `static/vendor/` (no CDN, no external URLs).
- Basemap tiles from the local `/tiles/{z}/{x}/{y}.png` route; offline misses render the vector UK coastline/LAD tile, never a solid grey field.
- Base fill Imperial Light Grey `#F5F5F5`, UK local-authority outlines Slate Grey at 30%.
- Station/stop coordinates always use `L.latLng(lat, lon)` order; never swap the axes.
- Corridor semantics use the high-contrast map palette below; Imperial Blue/Navy stay for UI chrome (header, tabs, buttons, links, focus).

| Map class | Condition | Colour | Style |
| :--- | :--- | :--- | :--- |
| Baseline | `in_base = true` | Slate `#64748B` | 2.5 px solid |
| Proposed New | `in_base = false`, `in_scheme = true` | Vermilion `#D9480F` | 5 px with halo |
| Upgraded | `in_base = true`, `policy_target = true` | Teal `#0F766E` | 4.5 px solid |
| Bypassed stop | `bypassed = true` | Crimson `#B91C1C` | `X` badge |
| Cycle lane | `mode = cycle` | Green `#15803D` | 3.5 px solid with dashed casing |

- Green `#15803D` is the cycle semantic colour; it is separate from the Imperial Blue UI chrome.
- Stations: white circles with a mode-colour stroke; interchange filled Navy.
- Pan/zoom via pointer drag and wheel; stations clickable and keyboard reachable; selected station ring in Orange Red `#FF4500`.
- Legend always visible, top-left, on a white card, with layer toggles for zones, corridors and stations.
- `map.invalidateSize()` runs whenever the map tab becomes visible.

### Badges / VfM chips
- Very High: Dark Green background tint, Dark Green text.
- High: Imperial Blue tint, Imperial Blue text.
- Medium: Khaki tint `#F0E68C`, Charcoal text.
- Low: Orange `#FFA500` tint, Charcoal text.
- Poor: Crimson `#DC143C` tint, Crimson text.
- All chips 4 px radius, 0.75 rem Semibold, never colour-only (text label always present).

### KPI tiles
- White card, 1 px border, label caption Slate Grey, value in Display Bold 2 rem.
- Primary KPI value in Imperial Blue; adverse values Crimson; neutral Charcoal.
- Unit suffix 0.875 rem Slate Grey.

### Export
- Single primary action "Export appraisal pack" producing a ZIP with the report,
  AST, TEE, PA, AMCB, SDI CSVs and chart SVGs/PNGs.
- Export follows the same typography and colour rules in its HTML/Markdown render.

## 5. Motion
- Interface transitions 120–180 ms ease-out; never longer than 250 ms.
- Live recalculation shows a 2 px Imperial Blue indeterminate top bar; results
  update in place without layout shift.
- Respect `prefers-reduced-motion`: disable non-essential transitions.

## 6. Voice
Confident, accessible, evidence-led, active. Explain technical results in plain
English without losing rigour. No jargon for its own sake. No "ICL".

## 7. Non-negotiables checklist
- [ ] Imperial Blue `#0000CD` is the primary blue everywhere; Imperial Blue/Navy stay for UI chrome.
- [ ] Corridor map semantics use the high-contrast map palette: Baseline `#64748B`, Proposed New `#D9480F`, Upgraded `#0F766E`, Bypassed `#B91C1C`.
- [ ] Cycle infrastructure uses its semantic green `#15803D`, separate from the Imperial Blue UI chrome.
- [ ] Leaflet is vendored locally under `static/vendor/` and station coordinates use `L.latLng(lat, lon)`.
- [ ] Chart series follow the 10-hue sequence.
- [ ] Fonts are Imperial Sans Display/Text, falling back to Arial.
- [ ] Tables use Navy header, Light Grey striping, right-aligned tabular numerics.
- [ ] Focus rings are 2 px Imperial Blue with 2 px offset.
- [ ] Every chart has a text summary and table equivalent.
- [ ] Dates use `Day Month Year` in prose, `DD/MM/YYYY` in footers.
- [ ] The College Crest is never used in the UI, reports or exports.
