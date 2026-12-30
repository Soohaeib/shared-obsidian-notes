#!/usr/bin/env python3
"""
Vault Health & Markdown Syntax Diagnostic Engine
------------------------------------------------
Scans, lints, and auto-resolves Obsidian Markdown syntax errors:
- Unbalanced/mismatched LaTeX display math delimiters ($$)
- Malformed Obsidian callouts (> [!type])
- Broken WikiLinks, transclusions, and missing attachment embeds
- Unformatted headings (missing space after #, while protecting tags)
- Unbalanced code fences (```)
- Raw HTML centering tags (<center>, <div align="center">) outside code fences
- Accidental 4-space indented prose/directives after tables or blockquotes
- SVG font family normalization
"""

import os
import re
import json
import html
from pathlib import Path

class VaultLinter:
    def __init__(self, root_dir, target_vault_dir='note-res', auto_fix=False, write_report=True, check_unpublished=False):
        self.root_dir = os.path.abspath(root_dir)
        self.vault_dir = os.path.join(self.root_dir, target_vault_dir) if target_vault_dir and os.path.exists(os.path.join(self.root_dir, target_vault_dir)) else self.root_dir
        self.auto_fix = auto_fix
        self.write_report = write_report
        self.check_unpublished = check_unpublished
        self.unpublished_files = []
        self.all_notes = []
        self.all_assets = set()
        self.asset_basename_cache = {}
        self.note_stems = {}
        self.vault_lookup = {}
        self.blocked_solution_files = []
        self.report = {
            "summary": {
                "totalFiles": 0,
                "cleanFiles": 0,
                "filesWithWarnings": 0,
                "totalIssues": 0,
                "autoFixedIssues": 0,
                "healthScore": 100
            },
            "issues": []
        }

    @staticmethod
    def is_solution_path(path_str: str) -> bool:
        """Returns True for any Solutions/ folder or standalone *solution*.md file."""
        if not path_str:
            return False
        norm = str(path_str).replace('\\', '/').strip('/')
        parts = [p for p in norm.split('/') if p]
        if not parts:
            return False
        if any(p.lower() in ('solutions', 'solution') for p in parts[:-1]):
            return True
        last = parts[-1].lower()
        return last in ('solutions', 'solution') or (last.endswith('.md') and 'solution' in last)

    def slugify(self, text: str, is_directory: bool = False) -> str:
        """Standard URL-safe kebab-case slugification supporting full Unicode/i18n."""
        if not text:
            return ""
        if not is_directory:
            base, ext = os.path.splitext(text)
            if base.lower() == 'index':
                return f"index{ext.lower()}"
            t = html.unescape(base).replace('&', ' and ').lower()
            t = re.sub(r'[^\w\s_-]', '', t, flags=re.UNICODE)
            t = re.sub(r'[\s_]+', '-', t)
            t = re.sub(r'-+', '-', t)
            slug = t.strip('-') or 'untitled'
            return f"{slug}{ext.lower()}"
        else:
            t = html.unescape(text).replace('&', ' and ').lower()
            t = re.sub(r'[^\w\s_-]', '', t, flags=re.UNICODE)
            t = re.sub(r'[\s_]+', '-', t)
            t = re.sub(r'-+', '-', t)
            slug = t.strip('-') or 'untitled-folder'
            return slug

    def slugify_path(self, path_str: str) -> str:
        clean = re.sub(r'^(?:bba study|note-res|vault|\[inside\][^/]+)/', '', path_str, flags=re.IGNORECASE).strip('/\\')
        parts = clean.replace('\\', '/').split('/')
        if not parts or not parts[0]:
            return path_str
        slug_parts = [self.slugify(p, is_directory=True) for p in parts[:-1]]
        slug_parts.append(self.slugify(parts[-1], is_directory=False))
        return '/'.join(slug_parts)

    def load_vault_index(self):
        """Read site-lib/vault-index.json to utilize rich lookup dictionaries."""
        index_path = os.path.join(self.root_dir, 'site-lib', 'vault-index.json')
        if os.path.exists(index_path):
            try:
                with open(index_path, 'r', encoding='utf-8') as fh:
                    data = json.load(fh)
                    if isinstance(data, dict):
                        self.vault_lookup = data.get('lookup', {})
            except Exception as e:
                print(f"Notice: Could not load vault-index.json for linter: {e}")

    def collect_vault_index(self):
        """Single-pass I/O map of all notes and assets for link and embed validation."""
        self.load_vault_index()
        self.all_notes = []
        self.all_assets = set()
        self.asset_basename_cache = {}
        self.note_stems = {}

        md_files = []

        # 1. Walk filesystem to map raw assets and filenames
        for root, _, files in os.walk(self.vault_dir):
            for f in files:
                abs_f = os.path.join(root, f)
                rel = os.path.relpath(abs_f, self.root_dir).replace('\\', '/')
                f_lower = f.lower()
                rel_lower = rel.lower()
                clean_rel = re.sub(r'^(?:note-res|\[inside\][^/]+)/', '', rel_lower)
                
                self.all_assets.add(f_lower)
                self.all_assets.add(rel_lower)
                self.all_assets.add(clean_rel)
                self.all_assets.add(self.slugify(f, is_directory=False))
                self.all_assets.add(self.slugify_path(clean_rel))
                
                # Cache alphanumeric base for O(1) asset resolution (Supports Unicode/i18n)
                base_clean = re.sub(r'[^\w]', '', f_lower, flags=re.UNICODE)
                self.all_assets.add(base_clean)
                self.all_assets.add(re.sub(r'[^\w]', '', clean_rel, flags=re.UNICODE))

                if base_clean not in self.asset_basename_cache:
                    rel_to_vault = re.sub(r'^(?:note-res|\[inside\][^/]+)/', '', rel)
                    self.asset_basename_cache[base_clean] = rel_to_vault

                if f.endswith('.md'):
                    md_files.append((abs_f, rel, clean_rel, f))

        # 2. Single rapid-read pass for markdown frontmatter/metadata
        for abs_f, rel, clean_rel, f in md_files:
            if self.is_solution_path(clean_rel):
                self.blocked_solution_files.append(rel)
                continue

            try:
                with open(abs_f, 'r', encoding='utf-8', errors='ignore') as fh:
                    content = fh.read()
            except Exception:
                continue

            # Strict opt-in: require explicit publish: true in YAML frontmatter
            is_published = False
            if content.startswith('---'):
                fm_end = content.find('\n---', 3)
                if fm_end != -1:
                    fm = content[3:fm_end]
                    if re.search(r'^\s*publish\s*:\s*(?:true|"true"|\'true\')\s*$', fm, flags=re.MULTILINE | re.IGNORECASE):
                        is_published = True
            if not is_published:
                self.unpublished_files.append(rel)
                continue

            self.all_notes.append(rel)
            clean_stem = f.replace('.md', '').lower().strip()
            stems_to_add = [clean_stem, clean_rel.replace('.md', '')]
            
            # Extract YAML Aliases
            m_aliases = re.search(r'^aliases:\s*\[(.*?)\]', content, flags=re.MULTILINE | re.IGNORECASE)
            if m_aliases:
                for al in m_aliases.group(1).split(','):
                    v = al.strip().strip("'\"")
                    if v: stems_to_add.append(v.lower())
            else:
                m_aliases_multi = re.search(r'^aliases:\s*\n((?:[ \t]+-.*\n)+)', content, flags=re.MULTILINE | re.IGNORECASE)
                if m_aliases_multi:
                    for line in m_aliases_multi.group(1).split('\n'):
                        v = line.replace('-', '').strip().strip("'\"")
                        if v: stems_to_add.append(v.lower())

            # Extract Primary H1 Heading
            m_h1 = re.search(r'^#[ \t]+([^#\n\r]+)', content, flags=re.MULTILINE)
            if m_h1:
                stems_to_add.append(m_h1.group(1).strip().lower())

            # Register lookup stems
            for st in stems_to_add:
                if not st: 
                    continue
                self.note_stems[st] = rel
                self.note_stems[st.replace('-', ' ')] = rel
                self.note_stems[st.replace(' ', '-')] = rel
                self.note_stems[st.replace('_', '-')] = rel
                self.note_stems[st.replace('_', ' ')] = rel
                self.note_stems[re.sub(r'[^\w]', '', st, flags=re.UNICODE)] = rel

    def is_wikilink_resolved(self, inner):
        """Check if internal wikilink target exists via lookup dictionary or stem mapping."""
        if not inner:
            return True
        
        clean_target = inner.split('#')[0].split('^')[0].strip()
        if not clean_target:
            return True # Same-file anchor link [[#Heading]]

        clean_inner = re.sub(r'^(?:bba study|note-res|vault)/', '', clean_target, flags=re.IGNORECASE).strip()
        
        if self.vault_lookup:
            keys_to_check = [
                clean_target, clean_target.lower(), clean_inner, clean_inner.lower(),
                self.slugify(clean_inner), clean_inner.replace('_', ' '),
                clean_inner.replace('_', '-'), clean_inner.replace('-', ' '),
                re.sub(r'[^\w]', '', clean_inner.lower(), flags=re.UNICODE),
                os.path.basename(clean_inner).lower(), self.slugify(os.path.basename(clean_inner))
            ]
            for k in keys_to_check:
                if k in self.vault_lookup: return True

        target_clean = clean_inner.replace('.md', '').lower().split('/')[-1]
        stems_to_check = [
            target_clean, clean_inner.lower(), self.slugify(target_clean),
            target_clean.replace('_', '-'), target_clean.replace('_', ' '),
            target_clean.replace('-', ' '),
            re.sub(r'[^\w]', '', target_clean, flags=re.UNICODE),
            re.sub(r'[^\w]', '', clean_inner.lower(), flags=re.UNICODE)
        ]
        for s in stems_to_check:
            if s in self.note_stems: return True

        return False

    def is_asset_resolved(self, fname):
        """Check if asset or media file exists in all_assets."""
        clean_fname = re.sub(r'^(?:bba study|note-res|vault)/', '', fname, flags=re.IGNORECASE).strip().lower()
        base_fname = os.path.basename(clean_fname)

        candidates = [
            clean_fname, base_fname, self.slugify_path(clean_fname),
            self.slugify(base_fname, is_directory=False),
            re.sub(r'[^\w]', '', base_fname, flags=re.UNICODE),
            re.sub(r'[^\w]', '', clean_fname, flags=re.UNICODE)
        ]
        return any(c in self.all_assets for c in candidates)

    @staticmethod
    def is_pyq_path(file_path: str) -> bool:
        low = str(file_path or '').replace('\\', '/').lower()
        return bool(re.search(r'(?:^|/)(?:pyq-|raw-pyqs?/|raw-[a-z]{2,4}-\d+|ct-questions?/|ct-[a-z]{2,4}-\d+)', low))

    @staticmethod
    def split_table_cells(line: str):
        """Split a Markdown table row into cells without breaking on escaped pipes."""
        s = re.sub(r'^[ \t]*>?[ \t]*', '', line.rstrip('\r\n'))
        if s.startswith('|'):
            s = s[1:]
        if s.endswith('|') and not s.endswith('\\|'):
            s = s[:-1]
        return re.split(r'(?<!\\)\|', s)

    @staticmethod
    def is_table_separator_line(line: str) -> bool:
        s = re.sub(r'^[ \t]*>?[ \t]*', '', line.rstrip('\r\n')).strip()
        return bool(re.match(r'^\|?(?:[ \t]*:?-{1,}:?[ \t]*\|)+[ \t]*:?-{1,}:?[ \t]*\|?$', s))

    def check_frontmatter_compliance(self, content, file_path):
        """Validate YAML frontmatter integrity and publish flag syntax."""
        issues = []
        if content.startswith('---'):
            fm_end = content.find('\n---', 3)
            if fm_end == -1:
                issues.append({
                    "file": file_path, "line": 1, "category": "Frontmatter", "severity": "error",
                    "message": "Unclosed YAML frontmatter block (missing closing '---').",
                    "snippet": content.splitlines()[0][:100] if content else "---",
                    "suggestion": "Close the frontmatter block with '---' on its own line.",
                    "autoFixed": False
                })
            else:
                fm = content[3:fm_end]
                m_pub = re.search(r'^\s*publish\s*:\s*(.*)$', fm, flags=re.MULTILINE | re.IGNORECASE)
                if m_pub:
                    raw_val = m_pub.group(1).strip().strip('"\'').lower()
                    if raw_val not in ('true', 'false'):
                        line_no = content[:3 + m_pub.start()].count('\n') + 1
                        issues.append({
                            "file": file_path, "line": line_no, "category": "Frontmatter", "severity": "warning",
                            "message": f"Invalid 'publish:' value '{m_pub.group(1).strip()}'. Expected true or false.",
                            "snippet": m_pub.group(0).strip()[:100],
                            "suggestion": "Use 'publish: true' to publish or 'publish: false' to keep private.",
                            "autoFixed": False
                        })
        return issues

    def check_table_compliance(self, lines, file_path):
        """Validate Markdown table separator rows, column counts, and leading blank lines."""
        issues = []
        in_code = False
        fence_char = ''
        fence_len = 0
        i = 0
        n = len(lines)

        while i < n:
            line = lines[i].rstrip('\r\n')
            m_fence = re.match(r'^[ \t]*(`{3,}|~{3,})', line)
            if m_fence:
                marker = m_fence.group(1)
                if not in_code:
                    in_code = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len:
                    in_code = False
                i += 1
                continue
            if in_code:
                i += 1
                continue

            # Detect GFM table start: pipe line followed by separator line
            if '|' in line and i + 1 < n and self.is_table_separator_line(lines[i + 1]):
                header_cells = self.split_table_cells(line)
                sep_cells = self.split_table_cells(lines[i + 1])
                expected_cols = len(header_cells)

                # Warn if header immediately follows prose (no blank line)
                if i > 0:
                    prev = lines[i - 1].strip()
                    prev_is_quote = prev.startswith('>')
                    curr_is_quote = line.lstrip().startswith('>')
                    if prev and not prev.startswith('#') and prev_is_quote == curr_is_quote and not re.match(r'^([-*+]|\d+\.)\s*$', prev):
                        # Only warn if previous line is plain text, not a table/rule/callout marker
                        if '|' not in prev and not re.match(r'^[-=*]{3,}$', prev) and not prev.startswith('> [!'):
                            issues.append({
                                "file": file_path, "line": i + 1, "category": "Table Syntax", "severity": "info",
                                "message": "Table starts immediately after a text line with no blank line separator.",
                                "snippet": line[:100],
                                "suggestion": "Add a blank line before the table for clean Markdown portability.",
                                "autoFixed": False
                            })

                if len(sep_cells) != expected_cols:
                    issues.append({
                        "file": file_path, "line": i + 2, "category": "Table Syntax", "severity": "warning",
                        "message": f"Table separator has {len(sep_cells)} columns, but header has {expected_cols}.",
                        "snippet": lines[i + 1].strip()[:100],
                        "suggestion": f"Adjust the separator row to have exactly {expected_cols} columns.",
                        "autoFixed": False
                    })

                j = i + 2
                while j < n:
                    row_line = lines[j].rstrip('\r\n')
                    stripped_row = re.sub(r'^[ \t]*>?[ \t]*', '', row_line).strip()
                    if not stripped_row or '|' not in stripped_row:
                        break
                    row_cells = self.split_table_cells(row_line)
                    if len(row_cells) != expected_cols:
                        issues.append({
                            "file": file_path, "line": j + 1, "category": "Table Syntax", "severity": "warning",
                            "message": f"Table row has {len(row_cells)} cell(s); expected {expected_cols} to match header.",
                            "snippet": stripped_row[:100],
                            "suggestion": f"Check for missing or unescaped '|' pipes so the row has {expected_cols} cells.",
                            "autoFixed": False
                        })
                    j += 1
                i = j
                continue

            i += 1

        return issues

    def check_pyq_compliance(self, lines, file_path):
        """Validate PYQ note structure so per-question and per-part raw copy tools work reliably."""
        issues = []
        if not self.is_pyq_path(file_path):
            return issues

        in_code = False
        fence_char = ''
        fence_len = 0
        has_h2_group = False
        has_h3_question = False

        for idx, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip('\r\n')
            m_fence = re.match(r'^[ \t]*(`{3,}|~{3,})', line)
            if m_fence:
                marker = m_fence.group(1)
                if not in_code:
                    in_code = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len:
                    in_code = False
                continue
            if in_code:
                continue

            m_h2 = re.match(r'^##[ \t]+(.+)$', line)
            if m_h2:
                has_h2_group = True
                h2_text = m_h2.group(1).strip()
                if not re.match(r'^(?:\d{4}\b|chapter\b|part\b|class\s+test\b|ct\s*\d*\b|overview\b|contents\b|index\b)', h2_text, flags=re.IGNORECASE):
                    issues.append({
                        "file": file_path, "line": idx, "category": "PYQ Structure", "severity": "info",
                        "message": f"H2 heading '{h2_text[:60]}' does not start with a year or 'Chapter' (copy-section button skipped).",
                        "snippet": line[:100],
                        "suggestion": "Use '## 2025' (year-grouped) or '## Chapter 1: ...' (chapter-grouped).",
                        "autoFixed": False
                    })

            m_h3 = re.match(r'^###[ \t]+(.+)$', line)
            if m_h3:
                h3_text = m_h3.group(1).strip()
                if re.match(r'^(?:question\s+\d+|\d{4}(?:\s*\([^)]*\))?\s+examination\s*-\s*question\b)', h3_text, flags=re.IGNORECASE):
                    has_h3_question = True

            # Warn if a question part uses bare '(a) ...' instead of list item '- (a) ...'
            if re.match(r'^\([a-f]\)[ \t]+\S', line):
                issues.append({
                    "file": file_path, "line": idx, "category": "PYQ Structure", "severity": "warning",
                    "message": "Question part starts without a list bullet ('- '); per-part copy button requires '- (a)'.",
                    "snippet": line[:100],
                    "suggestion": f"Change to: '- {line[:90]}'",
                    "autoFixed": False
                })

        if not has_h2_group:
            issues.append({
                "file": file_path, "line": 1, "category": "PYQ Structure", "severity": "info",
                "message": "PYQ file has no H2 year/chapter grouping headings.",
                "snippet": file_path,
                "suggestion": "Group questions under '## 2025' or '## Chapter N: Title'.",
                "autoFixed": False
            })
        if not has_h3_question:
            issues.append({
                "file": file_path, "line": 1, "category": "PYQ Structure", "severity": "info",
                "message": "PYQ file has no recognized H3 question headings ('### Question N').",
                "snippet": file_path,
                "suggestion": "Use '### Question 1' or '### 2025 Examination - Question 1'.",
                "autoFixed": False
            })
        return issues

    def check_unbalanced_display_math(self, content, file_path):
        """Global scanner for detecting unbalanced $$ display blocks."""
        # Mask out code fences robustly
        text = re.sub(r'(?m)^[ \t]*(`{3,}|~{3,}).*?^\1', '', content, flags=re.DOTALL)
        # Mask out inline code
        text = re.sub(r'`[^`\n]+`', '', text)
        # Mask out escaped dollars without concatenating adjacent dollars
        text = re.sub(r'\\\$', '\x00', text)
        
        display_math_count = len(re.findall(r'\$\$', text))
        if display_math_count % 2 != 0:
            return [{
                "file": file_path,
                "line": content.count('\n') + 1,
                "category": "LaTeX / Math",
                "severity": "error",
                "message": f"Unbalanced display math delimiters: odd number ({display_math_count}) of '$$' markers found.",
                "snippet": "$$",
                "suggestion": "Ensure all '$$' blocks are properly closed.",
                "autoFixed": False
            }]
        return []

    def check_html_centering_and_indented_prose(self, lines, file_path):
        """Advisory checks for raw HTML centering tags and accidental 4-space indented prose/directives."""
        issues = []
        in_code = False
        fence_char = ''
        fence_len = 0
        last_non_empty = ''

        for idx, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip('\r\n')
            m_fence = re.match(r'^[ \t]*(`{3,}|~{3,})', line)
            if m_fence:
                marker = m_fence.group(1)
                if not in_code:
                    in_code = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len:
                    in_code = False
                last_non_empty = line.strip()
                continue
            if in_code:
                continue

            # 1. Raw HTML centering tags outside fenced code blocks
            if re.search(r'</?center\b|<div\s+[^>]*align\s*=\s*["\']?center\b', line, flags=re.IGNORECASE):
                issues.append({
                    "file": file_path, "line": idx, "category": "Table Syntax", "severity": "info",
                    "message": "Raw HTML centering tag detected outside a code block.",
                    "snippet": line.strip()[:100],
                    "suggestion": "Use standalone bold-only title lines above the table instead (paired with obsidian-snippets/financial-tables.css in Obsidian).",
                    "autoFixed": False
                })

            # 2. Accidental 4-space indented prose/directives directly after tables or blockquotes
            if re.match(r'^[ ]{4,}(?![ \t]|[-*+][ \t]|[>|]|\d+[.)][ \t])', line):
                prev_raw = lines[idx - 2].rstrip('\r\n') if idx >= 2 else ''
                prev_is_blank = (prev_raw.strip() == '')
                after_table_or_quote = (
                    last_non_empty.startswith('|')
                    or '|' in last_non_empty
                    or last_non_empty.startswith('>')
                )
                if (prev_is_blank and after_table_or_quote) or prev_raw.strip().startswith('|'):
                    issues.append({
                        "file": file_path, "line": idx, "category": "Markdown Hygiene", "severity": "info",
                        "message": "Line is indented 4+ spaces after a table or blockquote and may parse as a code block in strict CommonMark.",
                        "snippet": line.strip()[:100],
                        "suggestion": "Remove the leading 4-space indent (keep at column 0, or 2 spaces inside a list) for consistent Obsidian and web rendering.",
                        "autoFixed": False
                    })

            if line.strip() != '':
                last_non_empty = line.strip()

        return issues

    def lint_file(self, file_path):
        """Lint an individual markdown file and optionally auto-fix safe typos."""
        abs_path = os.path.join(self.root_dir, file_path) if not os.path.isabs(file_path) else file_path
        if not os.path.exists(abs_path):
            return []

        try:
            with open(abs_path, 'r', encoding='utf-8') as fh:
                content = fh.read()
        except Exception as e:
            return [{
                "file": file_path, "line": 1, "category": "File Error", "severity": "error",
                "message": f"Could not read file: {e}", "snippet": "", "suggestion": "", "autoFixed": False
            }]

        file_issues = []
        is_file_modified = False

        # --- 1. Frontmatter & Math Balance Check ---
        file_issues.extend(self.check_frontmatter_compliance(content, file_path))
        file_issues.extend(self.check_unbalanced_display_math(content, file_path))

        # --- 2. Code Fence Check ---
        code_fence_count = len(re.findall(r'(?m)^[ \t]*(`{3,}|~{3,})', content))
        if code_fence_count % 2 != 0:
            file_issues.append({
                "file": file_path, "line": content.count('\n') + 1, "category": "Code Fence", "severity": "error",
                "message": f"Unbalanced code fences detected ({code_fence_count} block markers).",
                "snippet": "```", "suggestion": "Ensure all code blocks are properly closed.", "autoFixed": False
            })

        # --- Line-by-line processing for Headings & Callouts ---
        lines = content.split('\n')
        in_code_block = False
        fence_str = ""
        prev_heading_level = 0
        
        for idx, line in enumerate(lines, start=1):
            # Strict logic for nested code blocks
            m_fence = re.match(r'^[ \t]*(`{3,}|~{3,})', line)
            if not in_code_block and m_fence:
                in_code_block = True
                fence_str = m_fence.group(1)
                continue
            elif in_code_block and m_fence and m_fence.group(1) == fence_str:
                in_code_block = False
                continue
                
            if in_code_block:
                continue

            # Heading Check (Must contain space elsewhere in the line to actively avoid stripping #tags)
            m_head = re.match(r'^(#{1,6})([^ \s#\n\r].*?\s+.*)$', line)
            if m_head and not line.startswith('#!'):
                fixed_line = f"{m_head.group(1)} {m_head.group(2)}"
                file_issues.append({
                    "file": file_path, "line": idx, "category": "Heading", "severity": "warning",
                    "message": "Heading missing space after '#' delimiter.", "snippet": line[:100],
                    "suggestion": f"Change to: '{fixed_line[:100]}'", "autoFixed": self.auto_fix
                })
                if self.auto_fix:
                    lines[idx-1] = fixed_line
                    is_file_modified = True

            # Heading Hierarchy Check (skipping levels, e.g. ## -> ####)
            m_valid_head = re.match(r'^(#{1,6})[ \t]+(.+)$', lines[idx - 1])
            if m_valid_head:
                lvl = len(m_valid_head.group(1))
                if prev_heading_level > 0 and lvl > prev_heading_level + 1:
                    file_issues.append({
                        "file": file_path, "line": idx, "category": "Heading", "severity": "info",
                        "message": f"Skipped heading level: H{prev_heading_level} followed directly by H{lvl}.",
                        "snippet": lines[idx - 1][:100],
                        "suggestion": f"Consider using H{prev_heading_level + 1} for clean outline hierarchy.",
                        "autoFixed": False
                    })
                prev_heading_level = lvl

            # Callout Check
            m_callout = re.match(r'^([ \t]*)> ?\[!([a-zA-Z0-9_\-]+)\]([+-]?)(?:[ \t]*(.*))?$', line)
            if m_callout:
                indent, ctype, fold, title = m_callout.group(1), m_callout.group(2), m_callout.group(3) or "", m_callout.group(4) or ""
                normalized = f"{indent}> [!{ctype}]{fold}" + (f" {title}" if title else "")
                if normalized != line.rstrip('\r\n'):
                    file_issues.append({
                        "file": file_path, "line": idx, "category": "Callout", "severity": "warning",
                        "message": "Callout missing standard spacing after '>' or '[!type]'.", "snippet": line[:100],
                        "suggestion": f"Change to: '{normalized[:100]}'", "autoFixed": self.auto_fix
                    })
                    if self.auto_fix:
                        lines[idx-1] = normalized
                        is_file_modified = True

        # --- 2b. Table, PYQ & Markdown Hygiene Compliance ---
        file_issues.extend(self.check_table_compliance(lines, file_path))
        file_issues.extend(self.check_pyq_compliance(lines, file_path))
        file_issues.extend(self.check_html_centering_and_indented_prose(lines, file_path))

        modified_content = '\n'.join(lines)

        # --- 3. Media Embed Normalization (with exact line numbers) ---
        def normalize_media_embed(match):
            nonlocal is_file_modified
            embed = match.group(1)
            reference, separator, options = embed.partition('|')
            reference = reference.strip()
            normalized = self.normalize_media_reference(file_path, reference)
            if not normalized or normalized == reference:
                return match.group(0)

            line_no = modified_content.count('\n', 0, match.start()) + 1
            file_issues.append({
                "file": file_path, "line": line_no, "category": "Media Embed", "severity": "info",
                "message": f"Normalized media path '{reference}' for the published reader.",
                "snippet": f"![[{embed}]]", "suggestion": f"Use '![[{normalized}{separator}{options}]]'.",
                "autoFixed": self.auto_fix
            })
            if self.auto_fix:
                is_file_modified = True
                suffix = f"{separator}{options}" if separator else ''
                return f"![[{normalized}{suffix}]]"
            return match.group(0)

        modified_content = re.sub(r'!\[\[([^\]\n]+)\]\]', normalize_media_embed, modified_content)

        # --- 4. Validation of Links and Transclusions ---
        def mask_code(m): return "\x00" * len(m.group(0))
        masked_content = re.sub(r'(?m)^[ \t]*(`{3,}|~{3,}).*?^\1', mask_code, modified_content, flags=re.DOTALL)
        masked_content = re.sub(r'`[^`\n]+`', mask_code, masked_content)

        # Find WikiLinks [[Target]]
        for match in re.finditer(r'(?<!!)\[\[([^\]\n]+)\]\]', masked_content):
            line_no = masked_content.count('\n', 0, match.start()) + 1
            inner = match.group(1).split('|')[0].strip()
            if inner.startswith('#') or inner.startswith('^'): continue
            
            target_base = inner.split('#')[0].split('^')[0].strip()
            if not target_base: continue
            
            clean_target = re.sub(r'^(?:bba study|note-res|vault)/', '', target_base, flags=re.IGNORECASE).strip()

            if clean_target.lower().endswith(('.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.pdf')):
                if not self.is_asset_resolved(clean_target):
                    file_issues.append({
                        "file": file_path, "line": line_no, "category": "Media Embed", "severity": "warning",
                        "message": f"Asset '{inner}' not found in vault.", "snippet": f"[[{match.group(1)}]]",
                        "suggestion": f"Ensure '{inner}' exists.", "autoFixed": False
                    })
                continue

            if 'solution' in clean_target.lower():
                file_issues.append({
                    "file": file_path, "line": line_no, "category": "Blocked Solution", "severity": "error",
                    "message": f"Blocked solution wikilink '[[{inner}]]' must not be published.", "snippet": f"[[{match.group(1)}]]",
                    "suggestion": "Remove this solution wikilink in the source vault before syncing.", "autoFixed": False
                })
                continue

            if not self.is_wikilink_resolved(clean_target):
                file_issues.append({
                    "file": file_path, "line": line_no, "category": "WikiLink", "severity": "info",
                    "message": f"Unresolved internal link to '[[{inner}]]'.", "snippet": f"[[{match.group(1)}]]",
                    "suggestion": f"Verify note '{inner}.md' exists.", "autoFixed": False
                })

        # Find Media/Transclusions ![[Target]]
        for match in re.finditer(r'!\[\[([^\]\n]+)\]\]', masked_content):
            line_no = masked_content.count('\n', 0, match.start()) + 1
            embed = match.group(1)
            fname = embed.split('|')[0].strip()
            clean_fname = re.sub(r'^(?:bba study|note-res|vault)/', '', fname, flags=re.IGNORECASE).strip()

            if 'solution' in clean_fname.lower():
                file_issues.append({
                    "file": file_path, "line": line_no, "category": "Blocked Solution", "severity": "error",
                    "message": f"Blocked solution transclusion '![[{fname}]]' must not be published.", "snippet": f"![[{embed}]]",
                    "suggestion": "Remove this solution embed in the source vault before syncing.", "autoFixed": False
                })
                continue
            
            if clean_fname.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.bmp', '.mp4', '.webm')):
                if not self.is_asset_resolved(clean_fname):
                    file_issues.append({
                        "file": file_path, "line": line_no, "category": "Media Embed", "severity": "warning",
                        "message": f"Missing image or attachment asset '{fname}'.", "snippet": f"![[{embed}]]",
                        "suggestion": f"Ensure '{fname}' is in vault.", "autoFixed": False
                    })
            else:
                if not self.is_wikilink_resolved(clean_fname):
                    file_issues.append({
                        "file": file_path, "line": line_no, "category": "Transclusion", "severity": "info",
                        "message": f"Unresolved note transclusion '![[{fname}]]'.", "snippet": f"![[{embed}]]",
                        "suggestion": f"Verify note '{clean_fname}.md' exists.", "autoFixed": False
                    })

        if self.auto_fix and is_file_modified:
            try:
                with open(abs_path, 'w', encoding='utf-8') as out_f:
                    out_f.write(modified_content)
            except Exception as e:
                print(f"Notice: Could not write auto-fixed file {file_path}: {e}")

        return file_issues

    def normalize_media_reference(self, file_path, reference):
        """Return a published-vault media path only when the asset exists."""
        if not reference.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.bmp', '.mp4', '.webm')):
            return reference

        clean_reference = reference.replace('\\', '/').strip()
        clean_reference = re.sub(r'^\./', '', clean_reference)
        clean_reference = re.sub(r'^(?:bba study|vault)/', '', clean_reference, flags=re.IGNORECASE)
        clean_reference = re.sub(r'^note-res/', '', clean_reference, flags=re.IGNORECASE)

        slugified_ref = self.slugify_path(clean_reference)

        note_path = Path(self.root_dir) / file_path
        note_directory = note_path.parent
        candidates = []
        if clean_reference:
            candidates.append((Path(self.vault_dir) / clean_reference, clean_reference))
            candidates.append((note_directory / clean_reference, reference))
            candidates.append((Path(self.vault_dir) / slugified_ref, slugified_ref))
            candidates.append((note_directory / os.path.basename(slugified_ref), os.path.basename(slugified_ref)))

        for candidate, published_reference in candidates:
            if candidate.is_file():
                return published_reference.replace('\\', '/')

        base_clean = re.sub(r'[^\w]', '', os.path.basename(clean_reference).lower(), flags=re.UNICODE)
        if base_clean in self.asset_basename_cache:
            return self.asset_basename_cache[base_clean]

        return reference

    def normalize_svg_fonts(self):
        """Normalize SVG font declarations to the bundled reader font."""
        fixes = []
        for root, _, files in os.walk(self.vault_dir):
            for name in files:
                if not name.lower().endswith('.svg'):
                    continue

                abs_path = os.path.join(root, name)
                rel_path = os.path.relpath(abs_path, self.root_dir).replace('\\', '/')
                try:
                    with open(abs_path, 'r', encoding='utf-8') as fh:
                        content = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue

                normalized = re.sub(
                    r'(font-family\s*:\s*)[^;}]+(?=;|})',
                    r'\1Inter, sans-serif',
                    content,
                    flags=re.IGNORECASE
                )
                normalized = re.sub(
                    r'(font-family\s*=\s*["\'])[^"\']+(["\'])',
                    r'\1Inter, sans-serif\2',
                    normalized,
                    flags=re.IGNORECASE
                )
                if normalized == content:
                    continue

                fixes.append({
                    "file": rel_path,
                    "line": 1,
                    "category": "Diagram Font",
                    "severity": "info",
                    "message": "Normalized SVG font declarations to the bundled Inter font.",
                    "snippet": "font-family",
                    "suggestion": "Use Inter, sans-serif for diagram labels.",
                    "autoFixed": self.auto_fix
                })
                if self.auto_fix:
                    try:
                        with open(abs_path, 'w', encoding='utf-8') as fh:
                            fh.write(normalized)
                    except OSError:
                        fixes[-1]["autoFixed"] = False

        return fixes

    def run_all(self):
        """Run full scan and produce health report."""
        self.collect_vault_index()
        all_issues = []
        clean_count = 0
        fixed_count = 0

        asset_issues = self.normalize_svg_fonts()
        fixed_count += sum(1 for issue in asset_issues if issue.get('autoFixed'))
        all_issues.extend(issue for issue in asset_issues if not issue.get('autoFixed'))

        for blocked_rel in sorted(set(self.blocked_solution_files)):
            all_issues.append({
                "file": blocked_rel,
                "line": 1,
                "category": "Blocked Solution",
                "severity": "error",
                "message": "Blocked solution file present in note-res/. Re-sync from BBA Study to prune it.",
                "snippet": blocked_rel,
                "suggestion": "Remove or keep Solutions files out of the published vault.",
                "autoFixed": False
            })

        if self.check_unpublished:
            for unpub in sorted(set(self.unpublished_files)):
                all_issues.append({
                    "file": unpub,
                    "line": 1,
                    "category": "Frontmatter",
                    "severity": "info",
                    "message": "Missing 'publish: true' in YAML frontmatter (file will be skipped during sync).",
                    "snippet": unpub,
                    "suggestion": "Add 'publish: true' inside top '---' frontmatter to publish this note.",
                    "autoFixed": False
                })

        for note_path in sorted(self.all_notes):
            issues = self.lint_file(note_path)
            fixed_issues = [issue for issue in issues if issue.get('autoFixed')]
            unresolved_issues = [issue for issue in issues if not issue.get('autoFixed')]
            fixed_count += len(fixed_issues)
            all_issues.extend(unresolved_issues)
            # Only errors and warnings degrade healthScore; info entries are advisory
            has_blocking = any(i.get('severity') in ('error', 'warning') for i in unresolved_issues)
            if not has_blocking:
                clean_count += 1

        total_files = len(self.all_notes)
        files_with_issues = total_files - clean_count
        
        health_score = int((clean_count / max(1, total_files)) * 100) if total_files > 0 else 100

        self.report = {
            "summary": {
                "totalFiles": total_files,
                "cleanFiles": clean_count,
                "filesWithWarnings": files_with_issues,
                "totalIssues": len(all_issues),
                "autoFixedIssues": fixed_count,
                "healthScore": health_score
            },
            "issues": all_issues
        }

        if self.write_report:
            site_lib_dir = os.path.join(self.root_dir, 'site-lib')
            os.makedirs(site_lib_dir, exist_ok=True)
            health_json_path = os.path.join(site_lib_dir, 'vault-health.json')
            try:
                with open(health_json_path, 'w', encoding='utf-8') as out_h:
                    json.dump(self.report, out_h, indent=2)
            except Exception as e:
                print(f"Notice: Could not write vault-health.json: {e}")

        return self.report

if __name__ == '__main__':
    import sys
    flags = {a for a in sys.argv[1:] if a.startswith('--')}
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    root = args[0] if len(args) > 0 else '.'
    fix = '--fix' in flags or '--auto-fix' in flags
    strict = '--strict' in flags
    check_unpub = '--check-unpublished' in flags
    write_rep = '--no-write' not in flags
    target_dir = '' if '--direct' in flags else 'note-res'

    linter = VaultLinter(
        root,
        target_vault_dir=target_dir,
        auto_fix=fix,
        write_report=write_rep,
        check_unpublished=check_unpub
    )
    rep = linter.run_all()
    errors = sum(1 for i in rep['issues'] if i.get('severity') == 'error')
    warnings = sum(1 for i in rep['issues'] if i.get('severity') == 'warning')
    infos = sum(1 for i in rep['issues'] if i.get('severity') == 'info')
    print(f"Vault Health Scan Complete: Score {rep['summary']['healthScore']}% | {rep['summary']['totalFiles']} Files | {errors} Error(s), {warnings} Warning(s), {infos} Info ({rep['summary']['autoFixedIssues']} Auto-Fixed)")
    if '--verbose' in flags or strict:
        for iss in rep['issues']:
            print(f"  [{iss['severity'].upper()}] {iss['file']}:{iss['line']} ({iss['category']}) — {iss['message']}")
    if strict and errors > 0:
        sys.exit(1)
