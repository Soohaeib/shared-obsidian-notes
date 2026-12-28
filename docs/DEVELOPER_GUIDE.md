# Developer Guide — BBA Study Architecture & Design

This document describes every subsystem of the **BBA Study** repository: build pipeline, server, theme system, rendering engines, interactive widgets, linter, and automated tests.

---

## 1. High-Level Architecture

The project is a **static-first, dual-mode digital garden** generated from a local Obsidian vault (`BBA Study`):

```text
Local Obsidian Vault ("BBA Study")
        │
        ▼  sync_site.py (opt-in publish: true, blocks Solutions/, recursive pruning)
  note-res/  (generated mirror — never hand-edit)
        │
        ▼  generate_index.py (builds manifests, indexes, viewer HTML, landing page)
  ├── site-lib/vault-manifest.json
  ├── site-lib/vault-index.json
  ├── site-lib/name-map.json
  ├── site-lib/vault-health.json   (via vault_linter.py)
  ├── index.html                   (Solar-system landing page)
  ├── share/<planet>/<note>.html   (Zero-JS static text/html snapshots for chatbots & sharing)
  └── note-res/<planet>/index.html (Reader shells stamped from site-lib/html/viewer.html)
        │
        ▼  Served statically (GitHub Pages + .nojekyll) OR via Node/Express (server.js)
  Browser Runtime (site-lib/styles/* + site-lib/scripts/*)
```

---

## 2. Repository Map

| Path | Responsibility |
| :--- | :--- |
| `locations.json` | Vault source paths (`sourceVaultPaths`), mirror destination (`targetVaultDirectory: "note-res"`), `excludedFolders`, `excludedFiles`, `excludedPatterns` (including `(?i).*solution.*\.md$`), and `lockedSections`. |
| `sync_site.py` | Two-pass mirror sync: scans source vault, enforces `publish: true` opt-in, strips/blocks Solutions and `[[...solution...]]`, slugifies paths, recursively prunes stale files from `note-res/`, and writes `site-lib/vault-manifest.json`. |
| `vault_linter.py` | Diagnostic engine validating frontmatter, blocked solutions, math balance, code fences, headings/hierarchy, callouts, Markdown table integrity, PYQ part/heading compliance, media embeds, SVG fonts, and wikilinks. Writes `site-lib/vault-health.json`. |
| `generate_index.py` | Reads `vault-manifest.json`, builds `name-map.json` & `vault-index.json`, runs `VaultLinter`, stamps `note-res/<folder>/index.html` from `site-lib/html/viewer.html`, and generates the root solar-system `index.html`. |
| `server.js` | Express server on port `3000` (or `process.env.PORT`). Serves static assets plus `/api/vault-discovery` (strictly manifest-backed) and `/api/vault-health`. |
| `site-lib/html/viewer.html` | Canonical reader HTML template (header, floating left/right sidebars, search/graph/health modals, CDN KaTeX/MathJax/Marked/Mermaid hooks, cache-busted script/CSS imports). |
| `site-lib/styles/theme.css` | Core typography (`Linux Biolinium O`), dark & light theme tokens, distinct celestial heading/bold/italic palette, table alignment rules, and tags/code/blockquote styling. |
| `site-lib/styles/app-custom.css` | Override stylesheet loaded after the base stylesheets in `viewer.html`: cosmic nebula backdrop, frosted floating glass sidebars, collapsible right-panel accordions, redesigned TOC with hash indicators, PYQ copy button styling, `.table-scroll-wrapper`, and centered `.financial-table-block` headers. |
| `site-lib/styles/workspace.css` | Base desktop/mobile workspace rules, modals, header controls, transparent `#note-viewport` canvas layer, and Markdown container rules. |
| `site-lib/styles/diagrams.css` | Mermaid card framing, block-centered scrollable dot-grid diagram viewport, status dots, lightbox surface card, and cosmic violet diagram badges. |
| `obsidian-snippets/financial-tables.css` | Optional Obsidian Reading View CSS snippet mirroring the site's centered financial statement title blocks without plugins or raw HTML. |
| `site-lib/scripts/` | Modular client runtime engines (detailed in Section 5). |
| `tests/` | `smoke-entrypoints.js` (37 entrypoint checks) and `run-formula-suite.js` (48 deterministic math/callout/table tests). |
| `scripts/validate_vault_math.js` | Additional vault-wide math integrity validator run by `npm test`. |

---

## 3. Build, Sync & Hosting Design

### Why Dual-Mode (`server.js` + Static)
- **GitHub Pages / Static Hosting:** Everything is pre-built into HTML + JSON inside `note-res/` and `site-lib/`. `.nojekyll` disables Jekyll processing. All asset links inside reader pages use relative paths (`../site-lib/...`).
- **Node.js / Express (`server.js`):** Serves the same files locally or in container environments and exposes:
  - `GET /api/vault-discovery` — reads `site-lib/vault-manifest.json` so blocked/unindexed files are never leaked.
  - `GET /api/vault-health` — serves `site-lib/vault-health.json`.

### Landing Page Solar-System Metaphor (`generate_index.py`)
The root `index.html` uses celestial naming internally:
- **Sun:** Bound to the `Hub` planet (`overview-of-references.md`) with a `±12%` breathing corona pulse and soft opacity modulation. The label and `Open Hub` hint appear **only on hover**.
- **Planets:** Semester folders (`4th-semester`, `5th-semester`, `6th-semester`, ...) rendered with **Sun-lit 3D sphere shading** (day-side highlight facing the Sun, night-side shadow tuned per theme, specular dot, thin rim edge). Orbit pace scales gently with ring completion (`0.001 + (pct/100)*0.0032`). **Reverse cursor attraction** pulls newer/incomplete semesters more strongly (`pullStrength = 0.04 + incompleteFactor * 0.34`, `pullRadius = CURSOR_PULL_RADIUS * (0.78 + incompleteFactor * 0.42)`) so active semesters stay easier to reach.
- **Dotted Rings:** Progress completion calculated from filename-stem categories (`COMPLETION_TARGETS`: 1 overview, 1 syllabus, 1 mapping, 5 PYQs, 5 raw PYQs).
- **Atmosphere:** Starfield, shooting stars, and soft cosmic nebula clouds tuned for both dark (`#1c1c1c`) and light themes (violet stars `#5b21b6`, violet shooting stars, `2.0x` nebula cloud alpha, `#f5f3ff` inner corona highlight).
- **Performance Guardrails:** Caps canvas DPR at `2` (`1.5` on optional Chromium `deviceMemory <= 4` / `hardwareConcurrency <= 4` / `saveData` hints), drops to 26 stars / 30fps without shooting stars in lite mode, and renders a static interactive frame under `prefers-reduced-motion: reduce`.

### Cache-Busting Convention
All stylesheets and scripts are linked directly in `site-lib/html/viewer.html` (no duplicate CSS `@import` chain inside `app-custom.css`). Whenever CSS or JS under `site-lib/` changes, bump the `?v=YYYYMMDD` query string in:
- `site-lib/html/viewer.html` (CSS & JS links)
- `generate_index.py` (root landing page `theme.css` link)
- `site-lib/scripts/app-reader.js` (`this.rendererVersion` when Markdown rendering changes)

Then re-run `python3 generate_index.py` to stamp updated `index.html` files across `index.html` and `note-res/*/index.html`.

---

## 4. Visual System, Contrast & Nebula Performance

### Shared Cosmic Theme Identity (Dark & Light)
Both themes share the **same hue assignment per semantic role**, tuned for high contrast against each background (`#1c1c1c` dark vs `#f5f4fa` light):

| Role | CSS Token | Dark (`#1c1c1c`) | Light (`#f5f4fa`) |
| :--- | :--- | :--- | :--- |
| Body text | `--text-normal` | `#e4e4ec` | `#242130` |
| Bold (`**text**`) | `--bold-color` | `#fde68a` (Solar Gold) | `#7c3a00` (Deep Amber) |
| Italic (`*text*`) | `--italic-color` | `#f0abfc` (Cosmic Orchid) | `#86198f` (Deep Orchid) |
| Heading 1 (`#`) | `--h1-color` | `#ffffff` (Starlight White) | `#140f24` (Obsidian Ink) |
| Heading 2 (`##`) | `--h2-color` | `#c4b5fd` (Amethyst Violet) | `#5b21b6` (Deep Violet) |
| Heading 3 (`###`) | `--h3-color` | `#67e8f9` (Nebula Cyan) | `#0c6278` (Deep Cyan) |
| Heading 4 (`####`) | `--h4-color` | `#6ee7b7` (Aurora Emerald) | `#066248` (Deep Emerald) |
| Heading 5 (`#####`) | `--h5-color` | `#93c5fd` (Pulsar Blue) | `#1d4ed8` (Deep Royal Blue) |
| Heading 6 (`######`) | `--h6-color` | `#fda4af` (Supernova Rose) | `#9f1239` (Deep Rose) |
| Accent | `--interactive-accent` | `#a882ff` | `#6d28d9` |

Bold/italic elements inside headings inherit their heading's color (`color: inherit !important`) so headings remain visually cohesive.

### Reader Nebula Backdrop, Frosted Panels & Performance
- Both dark and light modes apply a **static multi-stop CSS `radial-gradient` nebula** layered behind a subtle `30px` dot grid on `.obsidian-main-center` (light-mode dot color `rgba(76, 55, 130, 0.085)`).
- `#note-viewport` keeps a **transparent background** (`transparent !important`) so the underlying nebula wash and dot grid remain clearly visible while scrolling.
- Floating sidebars use frosted glass (`--sidebar-glass-bg` at `0.68` opacity with `blur(22px) saturate(165%)`; `--header-glass-bg` at `0.72`; light-mode `.panel-section` at `0.36`). On mobile viewports (`<= 768px`) and optional Chromium `html.perf-lite` devices (`deviceMemory <= 4`, `hardwareConcurrency <= 4`, or `saveData`), sidebar blur relaxes to `blur(10px)` with slightly higher opacity (`0.82`–`0.88`), header blur drops to `6px`, and idle background prefetching is skipped while click/hover loading stays instant.
- `prefers-reduced-motion: reduce` disables sidebar slide transitions and pauses the landing-page orbit loop.
- **Performance impact is negligible:** `.obsidian-main-center` is a non-scrolling container (`#note-viewport` scrolls inside it), there is no JavaScript animation loop, and no full-screen `filter: blur()` layer. GPU repaints are avoided during reading/scrolling.
- Avoid putting `will-change: transform` on floating sidebars or diagram viewports, because browsers rasterize those layers at initial scale and blur text, canvases, and zoomed SVGs.

---

## 5. Client Runtime Modules (`site-lib/scripts/`)

### `app-reader.js` (`ObsidianVaultApp` + `ObsidianGraphRenderer`)
Core workspace orchestrator:
- **Routing & Caching:** Hash-based routing (`#path/to/note.md` and `#path/to/note.md#heading-slug`) with cross-folder redirects, `sessionStorage` raw note cache, versioned render cache (`rendererVersion`, currently `2027.01.07.audit-fixes-v7`), and idle speculative prefetching. The in-app Font Size Scaling control has been removed in favor of native browser zoom (any stale `obsidian_font_scale` key in `localStorage` is cleared on init).
- **Floating Sidebars:** Left (`#sidebar-left`) and right (`#sidebar-right`) frosted-glass drawers positioned over the canvas without squeezing `#note-container`. Persisted via `localStorage` (`obsidian_left_open`, `obsidian_right_open`).
- **Right-Panel Accordions:** Three collapsible `.panel-section` blocks persisted in `localStorage`:
  - `graph` (`obsidian_panel_graph_open`) — **collapsed by default** (`paused` until expanded).
  - `toc` (`obsidian_panel_toc_open`) — **expanded by default**.
  - `backlinks` (`obsidian_panel_backlinks_open`) — **collapsed by default**.
- **Contents (TOC) + Hash Indicators:**
  - Excludes redundant `h1.inline-title` when deeper headings exist.
  - Deduplicates repeated heading IDs deterministically (`question-1`, `question-1-2`, ...) in both `renderer.heading` and `buildTableOfContents()`.
  - Scrolls via direct element reference (`link._targetEl`) rather than `document.getElementById()` and does **not** overwrite `window.location.hash`, preserving the shareable note route.
  - Renders `<span class="toc-hash-indicator depth-N" aria-hidden="true">###</span>` separately from `<span class="toc-link-text">` so Markdown hashes visually communicate heading level without entering heading text, tooltips, screen readers, or search filter queries.
  - Uses a `requestAnimationFrame`-throttled scrollspy on `#note-viewport` instead of `IntersectionObserver` for reliable highlighting across tall sections.
- **Hover Link Previews:** Uses a monotonic request-ID guard (`_previewReqId`) across `await this.prefetchNote(...)`, verifies the link is still mounted and `:hover`ed, and dismisses immediately on link clicks (capture phase), `hashchange`, `popstate`, `loadNote`, `renderMarkdownNote`, `Escape`, outside clicks, and window `blur`.
- **PYQ Raw-Markdown Tools:**
  - Detects PYQ notes by path/headings (`isPyqNote`).
  - Does **not** inject a duplicate `Download Full .md` toolbar (full download lives under Reader Settings `#opt-btn-download-md`).
  - Pairs DOM `h2`/`h3` headings with raw Markdown slices (`parseRawHeadings` / `sliceRawMarkdownSection`) and injects compact **icon-only** tooltip buttons (`.pyq-copy-btn`).
  - Parses top-level `- (a)`, `- (b)`, ... parts (`parseRawQuestionParts`) including indented text, blockquotes, tables, `**Required:**`/`**Requirement:**`, and nested sub-items, attaching subtle icon-only `.pyq-part-copy-btn` controls to each matching `<li>`.
- **Markdown Table Wrapping & Financial Titles:** `wrapMarkdownTables()` wraps every article `<table>` in `.table-scroll-wrapper` for rounded borders and smooth horizontal scrolling (skipping already-wrapped accounting/LaTeX tables), then invokes `ObsidianExtendedMarkdown.groupFinancialTableHeaders(article)`.
- **Interactive Graph (`ObsidianGraphRenderer`):**
  - High-DPI canvas (`dpr = Math.max(2, Math.min(3, window.devicePixelRatio || 1))`) with integer CSS dimensions and `ResizeObserver`.
  - Screen-space rendering: strokes remain constant hairline width (`1px`/`1.6px`) and label pills render unscaled in `11px Inter` rounded rects regardless of zoom.
  - Tracks pointer drag distance (`hasMoved > 4px`) so dragging a node never accidentally triggers navigation.
  - Cosmic violet dark/light palettes with `paused` support when the accordion is collapsed.

### `math-renderer.js` (`ObsidianMathRenderer`)
Hybrid deterministic math extractor:
- Shields fenced code blocks and inline code first.
- Routes complex LaTeX environments (`array`, `aligned`, `cases`, `\multicolumn`, `\cline`, etc.) to **MathJax 3** and standard math to **KaTeX**.
- **Line-aware table cell splitting:** For Markdown table rows (`/^[ \t]*>?[ \t]*\|/`), inline `$ ... $` matching runs **inside each cell separately** (splitting on `/(?<!\\)\|/`) and skips bare currency tokens (`/^\d[\d,.\s]*$/`). This prevents `$650,000|$650,000` or `($)` headers from swallowing `|` column pipes while still rendering real inline math such as `.998$^a$`.
- Renders graceful `.math-engine-fallback` cards on MathJax failure.

### `mermaid-renderer.js` (`ObsidianMermaidRenderer`)
- Configures Mermaid with `theme: 'base'` and unified cosmic violet `themeVariables` for both dark and light modes.
- Uses `htmlLabels: false` and `useMaxWidth: false` so diagrams render as pure SVG vector text that stays sharp at any zoom level.
- Fits diagrams with `naturalW <= 1280` inside the card width cleanly; wider diagrams keep readable proportions and scroll cleanly from the left edge without flex-center clipping.

### `media-preview.js` (`ObsidianMediaPreview`)
- Interactive lightbox for SVGs, Mermaid diagrams, and images with drag-to-pan, cursor-anchored wheel zoom, pinch-zoom, and download.
- Displays Mermaid SVGs on a padded, theme-matched dot-grid card over a darker/frosted backdrop (`rgba(10, 10, 14, 0.90)` dark / `rgba(244, 246, 249, 0.92)` light).
- Scales SVGs **natively** by updating `width`/`height` attributes and CSS dimensions (`base * zoom`) instead of CSS `transform: scale()`, fitting with `0.80`/`0.74` stage padding capped at `1.35x`.

### `callout-renderer.js`, `wikilink-resolver.js`, `extended-markdown-features.js`
- **`callout-renderer.js`:** Auto-heals and renders foldable Obsidian callouts (`[!note]`, `[!tip]+`, `[!warning]-`, etc.) with icons and nested math/link support.
- **`wikilink-resolver.js`:** Three-tier resolution for `[[...]]` links, `![[...]]` embeds, tags, `==highlights==`, `[^footnotes]`, and smart human-readable labels via `vault-manifest.json`, `vault-index.json`, and `name-map.json`.
- **`extended-markdown-features.js`:**
  - Tracks a `<ul>`/`<ol>` stack so sub-list marker badges (`- i.`, `- (a)`, `- 1)`) only transform `<ul>` items, require trailing whitespace, and skip uppercase single-letter author initial pairs (e.g. `M. P. Todaro`).
  - Styles exam directives including singular `**Requirement:**` (`Requirements?`), `**Required:**`, `**Instructions:**`, etc., and turns `**[03]**` into mark badges.
  - `unindentAccidentalCodeBlocks(text)` unindents 4-space prose/directive lines directly after tables or blockquotes outside fenced code blocks.
  - `ensureTableBoundaries(text)` safely isolates table boundaries without splitting header/separator rows.
  - `groupFinancialTableHeaders(root)` wraps 1–4 standalone bold-only title lines above Markdown tables or MathJax `array`/`tabular` blocks into `<figure class="financial-table-block">`.

---

## 6. Linter Architecture (`vault_linter.py`)

`VaultLinter` can run automatically via `generate_index.py` or standalone from the CLI:
- `python3 vault_linter.py` — scans `note-res/` (published files with `publish: true`) and writes `site-lib/vault-health.json`.
- `python3 vault_linter.py <dir> --direct` — scans any directory directly (for example your local `BBA Study` folder).
- `--check-unpublished` — reports Markdown files lacking `publish: true` as `info`.
- `--no-write` — dry run without updating `site-lib/vault-health.json`.
- `--strict` — prints all findings and exits with status `1` if any `error` exists.
- `--fix` / `--auto-fix` — repairs safe syntax issues (missing space after `#`, callout spacing, media path normalization, SVG font declarations).

Additional advisory (`info`) checks validate:
- **Raw HTML centering tags** (`<center>`, `</center>`, `<div align="center">`) outside code fences — recommends standalone bold-only title lines + `obsidian-snippets/financial-tables.css`.
- **Accidental 4-space indented prose/directives** directly after tables or blockquotes outside code fences — keeps strict CommonMark rendering consistent with Obsidian.

Health score semantics: only `error` and `warning` entries lower `healthScore`; `info` entries are advisory.

---

## 7. Verification & Testing

Run these checks after modifying scripts, styles, templates, or Python generators:

```bash
# Syntax checks
python3 -m py_compile sync_site.py generate_index.py vault_linter.py
node --check site-lib/scripts/app-reader.js
node --check site-lib/scripts/math-renderer.js
node --check site-lib/scripts/mermaid-renderer.js
node --check site-lib/scripts/media-preview.js

# Regenerate site from existing note-res/ mirror
python3 generate_index.py

# Test suites
node tests/smoke-entrypoints.js
node tests/run-formula-suite.js
node scripts/validate_vault_math.js

# Linter check (read-only)
python3 vault_linter.py --verbose --no-write
```

> **Preserved Internal IDs:** Automated smoke tests and `server.js` rely on `note-res/`, `vault-manifest.json`, `vault-index.json`, `#vault-health-modal`, `data-vault-folder`, `ObsidianApp`, `obsidian_left_open`, `obsidian_right_open`, `#sidebar-left`, `#note-container`, and `#search-modal`. Keep these intact when refactoring UI copy.
