# BBA Study

**BBA Study** is a fast, clean, distraction-free study hub published from an Obsidian vault. It brings together semester overviews, official syllabi, syllabus mappings, and past year questions (PYQs) with crisp mathematical typesetting, diagrams, interactive navigation, and one-click raw Markdown copying for AI study tools like NotebookLM.

> **Source of truth:** All notes are authored inside the local **`BBA Study`** Obsidian vault. The published `note-res/` directory is a generated mirror — always edit notes in Obsidian and run sync rather than editing `note-res/` directly.

---

## Documentation Guides

This repository includes three guides tailored to different roles:

| Guide | Who It's For |
| :--- | :--- |
| **[README.md](README.md)** *(this file)* | General readers, students, and anyone exploring or running the site. |
| **[docs/NOTE_AUTHORING_GUIDE.md](docs/NOTE_AUTHORING_GUIDE.md)** | Authors writing or organizing notes inside the `BBA Study` Obsidian vault so they pass linting and render perfectly. |
| **[docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md)** | Developers who want to understand every detail of the architecture, theme system, rendering engines, sync pipeline, and tests. |

---

## What's Inside

- **Hub (Central Sun):** Clicking the central Sun on the landing page opens the `Hub` folder containing *Overview of References*, the master navigation map for the entire study collection.
- **Semester Workspaces (Orbiting Planets):** Each semester (`4th Semester`, `5th Semester`, `6th Semester`, etc.) orbits the Sun with a dotted ring reflecting content completion across overview, syllabus, mapping, PYQs, and raw PYQs.
- **Published Scope Only:**
  - `Overview of References.md` (central hub)
  - Semester overviews (`overview-of-*`)
  - Official syllabi and syllabus mappings under each semester's `Others/` folder (`Syllabus Mapping (<sem>).md`)
  - Chapter-grouped questions under `Sorted PYQs/PYQ <CODE>.md` and source papers under `Raw PYQs/Raw <CODE>.md`
  - Class Test questions under `CT Questions/CT <CODE>.md` *(questions only; no model answers or solutions)*

<details>
<summary><strong>Live Vault Structure</strong> <em>(auto-updated on build)</em></summary>

<!-- AUTO-TREE:START -->
```text
BBA Study/
├── Hub/
│   └── Overview of references.md
├── 6th Semester/
│   └── Others/
│       ├── Syllabus 6th Semester.md
│       └── Syllabus Mapping (6th).md
├── 5th Semester/
│   ├── CT Questions/
│   │   ├── CT ACC 301.md
│   │   ├── CT ACC 302.md
│   │   ├── CT ACC 303.md
│   │   ├── CT ACC 304.md
│   │   └── CT ACC 305.md
│   ├── Others/
│   │   ├── Syllabus 5th Semester.md
│   │   └── Syllabus Mapping (5th).md
│   ├── Raw PYQs/
│   │   ├── Raw ACC 301.md
│   │   ├── Raw ACC 302.md
│   │   ├── Raw ACC 303.md
│   │   ├── Raw ACC 304.md
│   │   └── Raw ACC 305.md
│   ├── Sorted PYQs/
│   │   ├── PYQ ACC 301.md
│   │   ├── PYQ ACC 302.md
│   │   ├── PYQ ACC 303.md
│   │   ├── PYQ ACC 304.md
│   │   └── PYQ ACC 305.md
│   └── Overview of 5th Semester.md
└── 4th Semester/
    ├── CT Questions/
    │   ├── CT BCC 207.md
    │   ├── CT BCC 208.md
    │   └── CT BCC 210.md
    ├── Others/
    │   ├── Syllabus 4th Semester.md
    │   └── Syllabus Mapping (4th).md
    ├── Raw PYQs/
    │   ├── Raw BCC 206.md
    │   ├── Raw BCC 207.md
    │   ├── Raw BCC 208.md
    │   ├── Raw BCC 209.md
    │   └── Raw BCC 210.md
    ├── Sorted PYQs/
    │   ├── PYQ BCC 206.md
    │   ├── PYQ BCC 207.md
    │   ├── PYQ BCC 208.md
    │   ├── PYQ BCC 209.md
    │   └── PYQ BCC 210.md
    └── Overview of 4th Semester.md
```
<!-- AUTO-TREE:END -->

</details>

- **Solutions Blocked by Policy:** `Solutions/` folders, `*solution*.md` files, and `[[...solution...]]` wikilinks are automatically blocked from syncing, indexing, discovery, and linting.

---

## Reader Features

- **Frosted Floating Panels:** Both the left file tree and right outline/graph panel float smoothly as translucent frosted-glass drawers over the margins without squeezing the note column.
- **Collapsible Right Panel:** **Contents** (table of contents) opens expanded by default with Markdown hash indicators (`#`, `##`, `###`), deduplicated anchor targeting for repeated headings (such as `Question 1` or `Reference Books`), and live heading filtering; **Interactive Graph** and **Linked References** stay neatly collapsed until needed.
- **Unified Dark & Light Cosmic Themes:** Both themes share the same celestial identity with a visible static nebula backdrop, subtle dot grid, and distinct high-contrast colors for every heading level (`H1`–`H6`), bold text, and italics. On the landing page, planets feature Sun-lit 3D shading, reverse cursor attraction (so newer/incomplete semesters stay easier to reach), a hover-only Sun label, and a gently breathing corona.
- **Direct Shareable Note Links:** Click **Reader Settings → Copy Link** to copy a static, chatbot-readable `text/html` snapshot URL (`.../share/<semester>/<note>.html`) that requires no JavaScript and links straight back to the interactive reader. You can also share interactive reader hash links (`.../note-res/<semester>/#<subfolder>/<note>.md` or `#<heading-slug>`); clicking items in the **Contents** panel preserves the note's URL.
- **Raw Markdown PYQ Copy Tools:** Every Year/Chapter heading, Question heading, and individual `(a)`, `(b)`, `(c)` part has a compact icon button (hover for tooltip) to copy that exact raw Markdown slice—preserving LaTeX and tables for AI study assistants. Use **Reader Settings → Download Full .md** to export the whole note.
- **Rich Math, Tables, Diagrams & Directives:** Hybrid KaTeX + MathJax math rendering, scrollable aligned Markdown tables with centered financial statement title blocks (mirror in Obsidian via `obsidian-snippets/financial-tables.css`), bold exam directive badges including `**Requirement:**`/`**Required:**`, Mermaid diagrams that fit comfortably inside cards with a crisp padded lightbox viewer, and Obsidian callouts. Use your browser's built-in zoom (`Ctrl`/`Cmd` + `+`/`-`) to scale reading size cleanly.
- **Instant Search & Preview:** Press `Ctrl+K` (`Cmd+K` on macOS) to search locally or across all semesters, and hover over internal links for quick previews that dismiss automatically the moment you navigate.
- **Vault Health Indicator:** Inspect note syntax health right from the Reader Settings menu.

---

## Quick Start

### Prerequisites
- **Node.js** v18+
- **Python** 3.8+ (standard library only)

### Run Locally

```bash
# 1. Install dependencies
npm install

# 2. Run the local server
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

### Sync & Rebuild

```bash
# Sync publish: true notes from your local BBA Study vault and rebuild all pages
npm run sync

# Rebuild indexes & viewer HTML from the existing note-res/ mirror (no local vault needed)
python3 generate_index.py

# Check note formatting compliance (read-only)
python3 vault_linter.py --verbose --no-write
```

---

## Key Commands

| Command | Purpose |
| :--- | :--- |
| `npm run dev` | Starts the local Express server on port `3000`. |
| `npm run start` | Production server entry point (`node server.js`). |
| `npm run sync` | Runs `sync_site.py --once` and `generate_index.py`. |
| `npm run build` | Alias for the full sync + build pipeline. |
| `npm test` | Runs the formula suite, entrypoint smoke tests, and vault math validator. |
| `python3 vault_linter.py --verbose` | Runs full note compliance checks and updates `site-lib/vault-health.json`. |
| `python3 vault_linter.py --fix` | Auto-repairs safe syntax issues (heading spacing, callout spacing, media paths). |
| `python3 vault_linter.py /path/to/BBA\ Study --direct --check-unpublished --no-write --verbose` | Lints your local Obsidian vault before syncing without modifying site files. |

---

## Hosting

The site works both as a **static build** (GitHub Pages with `.nojekyll`, Cloudflare Pages, Netlify, Vercel) and as a **Node.js/Express server** (`server.js`) exposing `/api/vault-discovery` and `/api/vault-health`.
