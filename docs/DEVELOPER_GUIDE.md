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
| `site-lib/styles/app-custom.css` | Master stylesheet importing `theme.css`, `obsidian.css`, `workspace.css`, `diagrams.css`, and `snippets.css`, plus cosmic nebula backdrop, floating glass sidebars, collapsible right-panel accordions, redesigned TOC with hash indicators, PYQ copy button styling, and `.table-scroll-wrapper`. |
| `site-lib/styles/workspace.css` | Base desktop/mobile workspace rules, modals, header controls, and Markdown container rules. |
| `site-lib/styles/diagrams.css` | Mermaid card framing, subtle dot-grid diagram viewport, status dots, and cosmic violet diagram badges. |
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
- **Sun:** Bound to the `Hub` planet (`overview-of-references.md`).
- **Planets:** Semester folders (`4th-semester`, `5th-semester`, `6th-semester`, ...). Orbit pace scales gently with ring completion; hovering attracts planets gently near the cursor while holding one keeps others spaced away.
- **Dotted Rings:** Progress completion calculated from filename-stem categories (`COMPLETION_TARGETS`: 1 overview, 1 syllabus, 1 mapping, 5 PYQs, 5 raw PYQs).
- **Atmosphere:** Starfield, minimal falling-star streaks, and soft cosmic nebula clouds on `#1c1c1c`.

### Cache-Busting Convention
Whenever CSS or JS under `site-lib/` changes, bump the `?v=YYYYMMDD` query string in:
- `site-lib/html/viewer.html` (CSS & JS links)
- `site-lib/styles/app-custom.css` (`@import` URLs)
- `generate_index.py` (root landing page `theme.css` link)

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

### Reader Nebula Backdrop & Performance
- Both dark and light modes apply a **static multi-stop CSS `radial-gradient` nebula** layered behind a subtle `30px` dot grid on `.obsidian-main-center`.
- **Performance impact is negligible:** `.obsidian-main-center` is a non-scrolling container (`#note-viewport` scrolls inside it), there is no JavaScript animation loop, and no full-screen `filter: blur()` layer. GPU repaints are avoided during reading/scrolling.
- Avoid putting `will-change: transform` on floating sidebars or diagram viewports, because browsers rasterize those layers at initial scale and blur text, canvases, and zoomed SVGs.

---

## 5. Client Runtime Modules (`site-lib/scripts/`)

### `app-reader.js` (`ObsidianVaultApp` + `ObsidianGraphRenderer`)
Core workspace orchestrator:
- **Routing & Caching:** Hash-based routing (`#path/to/note.md#heading`) with cross-folder redirects, `sessionStorage` raw note cache, versioned render cache (`rendererVersion`), and idle speculative prefetching.
- **Floating Sidebars:** Left (`#sidebar-left`) and right (`#sidebar-right`) frosted-glass drawers positioned over the canvas without squeezing `#note-container`. Persisted via `localStorage` (`obsidian_left_open`, `obsidian_right_open`).
- **Right-Panel Accordions:** Three collapsible `.panel-section` blocks persisted in `localStorage`:
  - `graph` (`obsidian_panel_graph_open`) — **collapsed by default** (`paused` until expanded).
  - `toc` (`obsidian_panel_toc_open`) — **expanded by default**.
  - `backlinks` (`obsidian_panel_backlinks_open`) — **collapsed by default**.
- **Contents (TOC) + Hash Indicators:**
  - Excludes redundant `h1.inline-title` when deeper headings exist.
  - Renders `<span class="toc-hash-indicator depth-N" aria-hidden="true">###</span>` separately from `<span class="toc-link-text">` so Markdown hashes visually communicate heading level without entering heading text, tooltips, screen readers, or search filter queries.
  - Uses a `requestAnimationFrame`-throttled scrollspy on `#note-viewport` instead of `IntersectionObserver` for reliable highlighting across tall sections.
- **Hover Link Previews:** Uses a monotonic request-ID guard (`_previewReqId`) across `await this.prefetchNote(...)`, verifies the link is still mounted and `:hover`ed, and dismisses immediately on link clicks (capture phase), `hashchange`, `popstate`, `loadNote`, `renderMarkdownNote`, `Escape`, outside clicks, and window `blur`.
- **PYQ Raw-Markdown Tools:**
  - Detects PYQ notes by path/headings (`isPyqNote`).
  - Does **not** inject a duplicate `Download Full .md` toolbar (full download lives under Reader Settings `#opt-btn-download-md`).
  - Pairs DOM `h2`/`h3` headings with raw Markdown slices (`parseRawHeadings` / `sliceRawMarkdownSection`) and injects compact **icon-only** tooltip buttons (`.pyq-copy-btn`).
  - Parses top-level `- (a)`, `- (b)`, ... parts (`parseRawQuestionParts`) including indented text, blockquotes, tables, `**Required:**`, and nested sub-items, attaching subtle icon-only `.pyq-part-copy-btn` controls to each matching `<li>`.
- **Markdown Table Wrapping:** `wrapMarkdownTables()` wraps every article `<table>` in `.table-scroll-wrapper` for rounded borders and smooth horizontal scrolling (skipping already-wrapped accounting/LaTeX tables).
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
- Preserves natural `viewBox` dimensions inside a scrollable dot-grid card body rather than squishing wide flowcharts.

### `media-preview.js` (`ObsidianMediaPreview`)
- Interactive lightbox for SVGs, Mermaid diagrams, and images with drag-to-pan, cursor-anchored wheel zoom, pinch-zoom, and download.
- Scales SVGs **natively** by updating `width`/`height` attributes and CSS dimensions (`base * zoom`) instead of CSS `transform: scale()`, preventing GPU blur at high zoom.

### `callout-renderer.js`, `wikilink-resolver.js`, `extended-markdown-features.js`
- **`callout-renderer.js`:** Auto-heals and renders foldable Obsidian callouts (`[!note]`, `[!tip]+`, `[!warning]-`, etc.) with icons and nested math/link support.
- **`wikilink-resolver.js`:** Three-tier resolution for `[[...]]` links, `![[...]]` embeds, tags, `==highlights==`, `[^footnotes]`, and smart human-readable labels via `vault-manifest.json`, `vault-index.json`, and `name-map.json`.
- **`extended-markdown-features.js`:** Transforms sub-list markers (`- i.`, `- (a)`, `- 1)`), styles exam directives (`**Required:**`, `**Instructions:**`, etc.), turns `**[03]**` into mark badges, and prevents accidental 4-space `<pre><code>` blocks in PYQ lists.

---

## 6. Linter Architecture (`vault_linter.py`)

`VaultLinter` can run automatically via `generate_index.py` or standalone from the CLI:
- `python3 vault_linter.py` — scans `note-res/` (published files with `publish: true`) and writes `site-lib/vault-health.json`.
- `python3 vault_linter.py <dir> --direct` — scans any directory directly (for example your local `BBA Study` folder).
- `--check-unpublished` — reports Markdown files lacking `publish: true` as `info`.
- `--no-write` — dry run without updating `site-lib/vault-health.json`.
- `--strict` — prints all findings and exits with status `1` if any `error` exists.
- `--fix` / `--auto-fix` — repairs safe syntax issues (missing space after `#`, callout spacing, media path normalization, SVG font declarations).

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
