# Note Authoring Guide (BBA Study → Web Reader)

This guide explains how to write, structure, and validate notes in your local **`BBA Study`** Obsidian vault so they sync cleanly, pass the automated linter, and take full advantage of every formatting feature on the site.

> **Golden rule:** Always edit notes in your local `BBA Study` Obsidian vault, never inside `note-res/`. When you run `npm run sync`, `note-res/` is overwritten and pruned from your vault.

---

## 1. Opt-In Publishing (`publish: true`)

Publishing is **strictly opt-in**. A Markdown file is only synced and indexed if it contains valid YAML frontmatter at the very top with `publish: true`:

```yaml
---
publish: true
tags:
  - bba
  - acc-301
aliases:
  - Intermediate Accounting PYQ
---
```

### Rules
- Always open and close frontmatter with `---` on its own line.
- Use `publish: true` to publish or `publish: false` (or omit it) to keep a note private.
- Avoid typos like `publish: yes` or `publish: 1`—the linter flags anything other than `true`/`false`.
- Files without `publish: true` are listed as skipped during sync so nothing disappears silently.

---

## 2. Folder Structure & Blocked Content

### Recommended Vault Layout

```text
BBA Study/
├── Hub/
│   └── Overview of References.md       # Opens when clicking the central Sun
├── 4th Semester/
│   ├── Overview of 4th Semester.md
│   ├── Others/
│   │   └── Syllabus 4th Semester.md
│   ├── Sorted PYQs/
│   │   └── PYQ BCC 206.md
│   └── Raw PYQs/
│       └── Raw BCC 206.md
├── 5th Semester/
│   ├── Overview of 5th Semester.md
│   ├── Others/
│   │   ├── Syllabus 5th Semester.md
│   │   └── Syllabus Mapping (5th).md
│   ├── Sorted PYQs/
│   │   └── PYQ ACC 301.md
│   └── Raw PYQs/
│       └── Raw ACC 301.md
└── 6th Semester/
    └── Others/
        └── Syllabus 6th Semester.md
```

### Ring Completion Targets
On the landing page, each semester's dotted ring reflects upload progress based on filename stems (so reorganizing subfolders won't break progress):

| Category | Filename Pattern | Target per Semester |
| :--- | :--- | :---: |
| Overview | `overview-of-*` | 1 |
| Syllabus | `syllabus-*` | 1 |
| Syllabus Mapping | `syllabus-mapping*` | 1 |
| Chapter-Grouped PYQs | `pyq-*` | 5 |
| Year-Grouped Raw PYQs | `raw-*` | 5 |

### Permanently Blocked Content
Never link to or mark the following as `publish: true`:
- Any `Solutions/` or `solution/` folder.
- Any standalone `*solution*.md` file (for example `be-case-solutions.md`).
- Any wikilink or transclusion containing `solution` (e.g. `[[BE Case Solutions]]`).

Both `sync_site.py` and `vault_linter.py` block and flag these automatically.

---

## 3. Headings & Table of Contents

The reader's **Contents** panel displays Markdown hash badges (`#`, `##`, `###`, ...) beside each entry as visual level indicators (separate from the heading text itself), and both themes color each heading level distinctly.

### Rules
- **Always put a space after `#`:**
  - Good: `## Chapter 1: Cash and Receivables`
  - Bad: `##Chapter 1: Cash and Receivables` *(warning; auto-fixable with `--fix`)*
- **Don't skip heading levels:** Go `#` → `##` → `###` → `####` rather than jumping from `##` to `####`.
- **Don't repeat the filename as an `H1` inside the note:** The reader automatically renders the note's title as `h1.inline-title`, so start note sections at `##`.
- **Keep headings clean:** Avoid raw HTML tags or unnecessary trailing `###` inside heading lines.
- Single-word hashtags like `#review` or `#important` (with no spaces after `#`) are preserved as Obsidian tags and are never treated as headings.
- **Repeated headings are safe:** Sections like `### Question 1` or `### Reference Books` repeated across a note automatically receive unique anchor IDs (`question-1`, `question-1-2`, ...) in the reader so the **Contents** panel always jumps to the exact heading you clicked.
- **Direct sharing URLs:** Every note has a shareable link in the form `.../note-res/<semester>/#<subfolder>/<note>.md` (and optional `#<heading-slug>` to jump to a heading). Clicking entries in the **Contents** panel does not overwrite your URL bar.

---

## 4. Past Year Questions (PYQ) Formatting

The reader detects PYQ notes automatically by path (`Sorted PYQs/PYQ *.md` and `Raw PYQs/Raw *.md`) or heading structure. Following the template below activates **icon-only raw Markdown copy buttons** for every Year/Chapter, Question, and individual `(a)`, `(b)`, `(c)` part.

### Raw PYQ Template (`Raw ACC 301.md`)

```markdown
---
publish: true
---

## 2025 Final Examination

### Question 1

- (a) Define a "compensating balance." **[03]**
- (b) Explain the purpose of accounts receivable turnover. **[02]**
- (c)

> At the end of 2025, Example Co. had receivables of $900,000...
> **Required:**
> - i. Prepare the journal entry for the write-off.
> - ii. Compute cash realizable value. **[04]**

- (d)

    Presented below is transaction information:

| Date | Transaction | Amount |
| :--- | :--- | ---: |
| July 1 | Sold goods on credit | $30,000 |

**Required:** Prepare the journal entries. **[03]**
```

### Sorted PYQ Template (`PYQ BCC 206.md`)

Use `## Chapter 1: Topic Name` instead of `## 2025`, and `### 2025 Examination - Question 1` (or `### Question 1`).

### Critical PYQ Rules
- **Top-level parts MUST use list bullets:** Write `- (a) ...`, **never** bold the part label or use a bare `(a) ...` paragraph. Only list items receive per-part raw Markdown copy buttons.
- **Keep `H2` headings starting with a year (`## 2025`) or `Chapter` (`## Chapter 1: ...`)** so the copy-section button attaches.
- **Keep `H3` headings as `### Question N` or `### YYYY ... - Question N`** so the copy-question button attaches.
- **Exam Directives:** Start directive lines with bold labels ending in a colon so the reader styles them as badges:
  `**Required:**`, `**Requirement:**`, `**Requirements:**`, `**Instructions:**`, `**Data:**`, `**Scenario:**`, `**Note:**`, `**Additional Information:**`, `**Given:**`, `**Case:**`.
- **Mark Badges:** Wrap marks in bold brackets at the end of a prompt: `**[03]**`, `**[05]**`, or `**[10 Marks]**`.
- **Nested sub-items:** Indent nested list items by exactly four spaces, for example `    - i. ...`.
- **Avoid 4-space indented prose after tables or blockquotes:** In strict CommonMark, a plain paragraph indented 4+ spaces after a table, blockquote, or blank line becomes a code block. Keep prose paragraphs and `**Requirement:**` lines at column 0 (or 2 spaces inside a list). The web reader auto-heals accidental cases, but unindenting keeps Obsidian consistent too.
- **Ordered-list author initials are safe:** Sub-list marker styling (`i.`, `(a)`, `a.`) only runs inside unordered (`<ul>`) lists and skips author initial pairs like `M. P. Todaro`, so bibliography items inside numbered (`<ol>`) lists stay untouched.

---

## 5. Markdown Tables & Currency Safety

The reader wraps every Markdown table in a rounded horizontal scroll container and preserves GFM column alignments.

```markdown
| Account | Ending Balance ($) | Share (%) |
| :--- | ---: | :---: |
| Cash | $650,000 | 42% |
| Receivables | $250,000 | 16% |
```

### Rules
- **Leave a blank line before every table** (especially after prose paragraphs).
- **Match column counts across every row:** Header, separator (`| :--- | ---: |`), and every body row must have the exact same number of cells. Escape literal pipes inside cells as `\|`.
- **Use GFM alignment markers:** `:---` (left), `:---:` (center), `---:` (right — automatically uses tabular numbers for clean financial columns).
- **Currency `$` signs in tables are safe:** The math parser splits table rows per cell and ignores plain currency values like `$650,000` or `($)`. Real inline math like `.998$^a$` or `$x^2 + 1$` still renders cleanly inside cells.

### Centered Financial Table Titles

To center an accounting-style title block above a Markdown table or a LaTeX `$$ \begin{array}` statement **without raw HTML or plugins**, place 1–3 standalone bold-only lines directly above the table:

```markdown
**CHEN COMPANY**

**Comparative Balance Sheet**

**As of December 31, 2024 and 2025**

| Account | 2024 | 2025 |
| :--- | ---: | ---: |
| Cash | $650,000 | $710,000 |
```

Adjacent bold lines with single line breaks (`**Entity**\n**Statement**\n**Period**`) work identically.

- **On the website:** Automatically grouped into a centered header directly attached to its table (never wraps exam directives like `**Required:**`, `**Requirement:**`, `**Instructions:**`, or `**Prepare:**`).
- **Avoid raw HTML centering tags:** Do not use `<center>` or `<div align="center">`—use standalone bold-only lines instead so notes stay pure Markdown and portable.
- **In Obsidian:** Copy `obsidian-snippets/financial-tables.css` into `<Your Vault>/.obsidian/snippets/`, reload snippets in **Settings → Appearance → CSS snippets**, and toggle **financial-tables** on.

---

## 6. Math & LaTeX

The site uses a hybrid **KaTeX + MathJax** engine:
- **Inline math:** `$E(R_i) = R_f + \beta_i [E(R_m) - R_f]$`
- **Display math:** Always close every `$$` block on its own line:
  ```latex
  $$
  NPV = \sum_{t=1}^{n} \frac{CF_t}{(1 + r)^t} - CF_0
  $$
  ```
- **Complex LaTeX environments** (`array`, `aligned`, `cases`, `\multicolumn`, `\cline`) are routed automatically to MathJax.
- **Avoid unescaped literal `$` pairs** on the same non-table prose line if you mean currency—write `\$` or keep numbers plain (`$650,000` is auto-detected, but mixed prose like `cost $a to $b` can look like inline math).

---

## 7. Callouts, Code, Diagrams & Links

### Obsidian Callouts
```markdown
> [!tip]+ Key Formula
> Always check whether interest is compounded semi-annually.
```
- Use `+` (expanded by default) or `-` (collapsed by default).
- Put a single space after `>` and after `[!type]`/`+`/`-`.
- Always close fenced code blocks (```` ``` ```` or `~~~`).

### Mermaid Diagrams
Wrap diagrams in a standard ````mermaid```` fence. They render as crisp vector SVGs tuned automatically to dark and light themes, with click-to-expand zoom and pan.

### Images & SVGs
Embed attachments from any folder (`assets/`, `attachments/`, `diagrams/`, or beside the note):
```markdown
![[npv-profile.svg]]
![[npv-profile.svg|650]]
![NPV Profile](assets/npv-profile.svg)
```

### Internal Wikilinks
Use `[[Note Title]]`, `[[Note Title|Custom Label]]`, or `[[Note#Heading]]`. Avoid linking to unpublished notes or anything with `solution` in the name.

---

## 8. Linting Before You Sync

Run the linter directly on your local **`BBA Study`** vault before running `npm run sync`:

```bash
# Read-only full check (also lists notes missing publish: true)
python3 vault_linter.py "~/Documents/Obsidian Vault/BBA Study" --direct --check-unpublished --no-write --verbose

# Strict mode (exits non-zero if any blocking errors exist)
python3 vault_linter.py "~/Documents/Obsidian Vault/BBA Study" --direct --no-write --strict

# Auto-fix safe formatting issues (heading spacing, callout spacing, media paths)
python3 vault_linter.py "~/Documents/Obsidian Vault/BBA Study" --direct --no-write --fix
```

### What `vault_linter.py` Checks

| Category | Severity | What It Catches |
| :--- | :--- | :--- |
| `Frontmatter` | Error / Warning / Info | Unclosed `---`, invalid `publish:` values, or missing `publish: true` (with `--check-unpublished`). |
| `Blocked Solution` | Error | Files in `Solutions/`, `*solution*.md`, or `[[...solution...]]` links/embeds. |
| `LaTeX / Math` | Error | Odd/unclosed `$$` display math delimiters. |
| `Code Fence` | Error | Unclosed ```` ``` ```` or `~~~` fenced blocks. |
| `Table Syntax` | Warning / Info | Mismatched column counts in separator or body rows; missing blank line before a table; raw HTML centering tags (`<center>`, `<div align="center">`). |
| `PYQ Structure` | Warning / Info | Bare `(a)` lines missing `- ` list bullets; non-standard `H2`/`H3` headings. |
| `Markdown Hygiene` | Info | 4-space indented prose or directive lines after tables/blockquotes that strict CommonMark can parse as code blocks. |
| `Heading` | Warning / Info | Missing space after `#` (auto-fixable); skipped heading levels (e.g. `H2` → `H4`). |
| `Callout` | Warning | Irregular spacing after `>` or `[!type]` (auto-fixable). |
| `Media Embed` | Warning / Info | Missing attachment files; non-normalized media paths (auto-fixable). |
| `WikiLink` / `Transclusion` | Info | Unresolved internal links to unpublished or missing notes. |
