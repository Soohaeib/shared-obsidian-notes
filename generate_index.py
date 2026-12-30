#!/usr/bin/env python3
"""
BBA Study Hub Index Generator
-----------------------------
Scans published semester folders inside the configured 'note-res' directory,
provisions reader index.html files, updates vault-index.json with rich
Wikilink lookup maps, and generates the solar-system landing page
(Sun -> Hub, orbiting planets -> semesters, dotted rings -> completion).
"""

import json
import os
import sys
import re
import html
from pathlib import Path

# Parse CLI arguments and flags
args = [a for a in sys.argv[1:] if not a.startswith('--')]
auto_fix_flag = '--auto-fix' in sys.argv or '--fix' in sys.argv

source_dir = os.path.abspath(args[0] if len(args) > 0 else '.')
out_path = args[1] if len(args) > 1 else os.path.join(source_dir, 'index.html')

# Load locations.json configuration
loc_file = os.path.join(source_dir, 'locations.json')
config = {
    'targetVaultDirectory': 'note-res',
    'sourceVaultPaths': ['~/Documents/Obsidian Vault/BBA Study'],
    'sourceExclusionFiles': [],
    'excludedFolders': ['.git', '.github', '.obsidian', '.trash', 'node_modules', 'guide', 'site-lib', 'backup', 'backups', 'backup-directory', '__pycache__'],
    'excludedFiles': ['.DS_Store', 'desktop.ini', 'Thumbs.db', 'ehthumbs.db', 'package-lock.json', 'bun.lock'],
    'excludedPatterns': [r'^\..*', r'.*\.bak$', r'.*\.tmp$', r'.*~$'],
    'vaultExclusionPaths': []
}

if os.path.exists(loc_file):
    try:
        with open(loc_file, 'r', encoding='utf-8') as f:
            parsed = json.load(f)
            config.update(parsed)
    except Exception as e:
        print(f"Notice: Could not parse locations.json ({e})")

vault_container = config.get('targetVaultDirectory', 'note-res')
locked_sections = config.get('lockedSections', {})
completion_overrides = config.get('completionOverrides', {})
raw_exclusion_paths = config.get('vaultExclusionPaths', config.get('sourceExclusionPaths', []))

parsed_exclusions = []
for excl in raw_exclusion_paths:
    if not excl or not str(excl).strip():
        continue
    clean = str(excl).strip().replace('\\', '/')
    rel_clean = clean.lstrip('/')
    parsed_exclusions.append({
        'raw': clean,
        'rel': rel_clean.lower(),
        'slug': re.sub(r'[\s_]+', '-', rel_clean.lower()),
        'abs': os.path.abspath(os.path.expanduser(clean)) if (clean.startswith('~') or (os.path.isabs(clean) and not clean.startswith('/' + rel_clean))) else None
    })

ignored_folders = set(config.get('excludedFolders', []))
ignored_files = set(config.get('excludedFiles', []))
ignored_patterns = [re.compile(p) for p in config.get('excludedPatterns', [])]

def slugify(text: str) -> str:
    """Generates clean, URL-safe kebab-case slugs eliminating whitespace and %20 encoding."""
    text = html.unescape(text)
    text = text.replace('&', ' and ')
    text = text.lower()
    text = re.sub(r'[\s_]+', '-', text)
    text = re.sub(r'[^a-z0-9-]', '', text)
    text = re.sub(r'-+', '-', text)
    return text.strip('-') or 'vault-folder'

def is_path_excluded(full_path):
    """Checks if a path or string component matches any configured vaultExclusionPaths."""
    if not full_path:
        return False
    norm_path = os.path.normpath(full_path).replace('\\', '/').rstrip('/')
    norm_low = norm_path.lower()

    for ex in parsed_exclusions:
        if ex['abs'] and norm_path.startswith(ex['abs']):
            return True
        ex_rel = ex['rel']
        if norm_low == ex_rel or norm_low.startswith(ex_rel + '/') or norm_low.endswith('/' + ex_rel) or f"/{ex_rel}/" in f"/{norm_low}/":
            return True
        ex_slug = ex['slug']
        if ex_slug and (norm_low == ex_slug or norm_low.startswith(ex_slug + '/') or norm_low.endswith('/' + ex_slug) or f"/{ex_slug}/" in f"/{norm_low}/"):
            return True
    return False

def is_ignored_folder(name, full_path=""):
    """Strictly ignores folders based on exact name matches in path components or exclusion paths."""
    p = Path(full_path or name)
    parts = p.parts

    # 1. Check if any path component is in the ignored_folders list
    if any(part in ignored_folders for part in parts):
        return True

    # 2. Check for hidden folders in any part of the path
    if any(part.startswith('.') for part in parts if part not in ['.', '..']):
        return True

    # 3. Check for configured vault exclusion paths
    if is_path_excluded(full_path or name):
        return True

    # 4. Pattern and specific suffix matches
    low = name.lower().strip()
    if any(pat.match(name) for pat in ignored_patterns):
        return True
    if low == 'backup' or low.endswith('.bak'):
        return True
    return False

def is_ignored_file(name):
    low = name.lower().strip()
    if name in ignored_files or name.startswith('.'):
        return True
    for f in ignored_files:
        if f.lower().strip() == low:
            return True
    if any(p.match(name) for p in ignored_patterns):
        return True
    if 'backup' in low or low.endswith('.bak') or low.endswith('.tmp'):
        return True
    return False

SOLUTION_FOLDER_NAMES = {'solutions', 'solution'}

def is_solution_path(path_str: str) -> bool:
    """Returns True for any Solutions/ folder or standalone *solution*.md file."""
    if not path_str:
        return False
    norm = str(path_str).replace('\\', '/').strip('/')
    parts = [p for p in norm.split('/') if p]
    if not parts:
        return False
    if any(p.lower() in SOLUTION_FOLDER_NAMES for p in parts[:-1]):
        return True
    last = parts[-1].lower()
    if last in SOLUTION_FOLDER_NAMES:
        return True
    if last.endswith('.md') and 'solution' in last:
        return True
    return False

def is_publishable(file_path):
    """Strict opt-in: returns True ONLY if markdown file has explicit publish: true in YAML frontmatter."""
    if not str(file_path).endswith('.md'):
        return True
    if is_solution_path(str(file_path)):
        return False
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(8192)
            if content.startswith('---'):
                fm_end = content.find('\n---', 3)
                if fm_end != -1:
                    frontmatter = content[3:fm_end]
                    if re.search(r'^\s*publish\s*:\s*(?:true|"true"|\'true\')\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        return True
    except Exception:
        pass
    return False

# Scan directories inside note-res
container_path = os.path.join(source_dir, vault_container)
scan_base = container_path if os.path.exists(container_path) and os.path.isdir(container_path) else source_dir

entries = []
all_md_files = []
vault_lookup = {}
discovered_folders = []

template_viewer = os.path.join(source_dir, 'site-lib', 'html', 'viewer.html')
t_content_raw = ""
if os.path.exists(template_viewer):
    with open(template_viewer, 'r', encoding='utf-8') as tf:
        t_content_raw = tf.read()

name_map_path = os.path.join(source_dir, 'site-lib', 'name-map.json')
name_map = {}
if os.path.exists(name_map_path):
    try:
        with open(name_map_path, 'r', encoding='utf-8') as nfh:
            name_map = json.load(nfh)
    except Exception:
        pass

planet_status_map = {}
planet_hashome_map = {}

# 1. Load Manifest
manifest_path = os.path.join(source_dir, 'site-lib', 'vault-manifest.json')
if not os.path.exists(manifest_path):
    print(f"[!] Error: Manifest not found at {manifest_path}. Run sync_site.py first.")
    sys.exit(1)

with open(manifest_path, 'r', encoding='utf-8') as f:
    raw_manifest = json.load(f)

# Clean stale solution / obsolete path entries from name_map
name_map = {
    k: v for k, v in name_map.items()
    if not is_solution_path(k) and 'non-circular-guides' not in k.lower()
}

# Filter out excluded, solution, or non-opt-in manifest items
manifest = []
skipped_untagged = []
for item in raw_manifest:
    orig = item.get('originalPath', '')
    slug = item.get('slugPath', '')
    planet = item.get('planetSlug', '')
    if is_path_excluded(orig) or is_path_excluded(slug) or is_path_excluded(planet):
        continue
    if is_solution_path(orig) or is_solution_path(slug):
        continue
    if item.get('type') == 'file' and item.get('isMarkdown'):
        abs_md = os.path.join(source_dir, vault_container, *slug.split('/'))
        if os.path.exists(abs_md) and not is_publishable(abs_md):
            skipped_untagged.append(orig or slug)
            continue
    manifest.append(item)

if skipped_untagged:
    print(f"[!] WARNING (generate_index.py): Skipped {len(skipped_untagged)} manifest note(s) lacking 'publish: true':")
    for s_path in sorted(skipped_untagged):
        print(f"    - [MISSING publish: true] {s_path}")

# 2. Build Data Structures from Manifest
all_md_files = []
vault_lookup = {}
planet_stats = {} # planetSlug -> { sub_folders, md_files, has_home }
planet_notes = {} # planetSlug -> [notes]
discovered_folders = []

BASE_CATEGORIES = ('overview', 'syllabus', 'mapping', 'pyq', 'raw_pyq')

def empty_completion_counts():
    return {}

def classify_completion_category(slug_path: str):
    """Classifies a markdown file by stem & structured subfolder so rings scale dynamically."""
    parts = [p.lower() for p in slug_path.replace('\\', '/').split('/') if p]
    stem_lower = Path(parts[-1]).stem.lower()
    subfolders = set(parts[1:-1])

    if 'syllabus-mapping' in stem_lower:
        return 'mapping'
    if stem_lower.startswith('overview-of-'):
        return 'overview'
    if stem_lower.startswith('syllabus-'):
        return 'syllabus'
    if 'raw-pyqs' in subfolders or stem_lower.startswith('raw-'):
        return 'raw_pyq'
    if 'sorted-pyqs' in subfolders or stem_lower.startswith('pyq-'):
        return 'pyq'
    if 'ct-questions' in subfolders or stem_lower.startswith('ct-'):
        return 'ct'
    if len(parts) > 2 and parts[1] != 'others':
        return f'folder:{parts[1]}'
    return None

def make_planet_stats(original_name: str):
    return {
        'sub_folders': 0,
        'md_files': 0,
        'has_home': False,
        'originalName': original_name,
        'completion': empty_completion_counts(),
    }

# First pass: identify planet folders
for item in manifest:
    if item['type'] == 'folder' and '/' not in item['originalPath']:
        p_slug = item['slugPath']
        if p_slug not in planet_stats:
            planet_stats[p_slug] = make_planet_stats(item['originalName'])
            discovered_folders.append(p_slug)

for item in manifest:
    p_slug = item['planetSlug']
    if p_slug not in planet_stats:
        # Fallback if the folder wasn't in the root of any vault
        planet_stats[p_slug] = make_planet_stats(p_slug.replace('-', ' ').title())
        discovered_folders.append(p_slug)

    if item['type'] == 'folder':
        if '/' in item['originalPath']:
            planet_stats[p_slug]['sub_folders'] += 1
        if item['slugPath'] not in name_map:
            clean_display = item['originalName']
            if clean_display == item['slugPath']:
                clean_display = clean_display.replace('-', ' ').replace('_', ' ').title()
                clean_display = re.sub(r'\bAi\b', 'AI', clean_display)
                clean_display = re.sub(r'(\d+)[Tt]h\b', r'\1th', clean_display)
            name_map[item['slugPath']] = clean_display
    else:
        if item['isMarkdown']:
            all_md_files.append(item['slugPath'])
            planet_stats[p_slug]['md_files'] += 1
            if item.get('isHome'):
                planet_stats[p_slug]['has_home'] = True
            cat = classify_completion_category(item['slugPath'])
            if cat:
                planet_stats[p_slug]['completion'][cat] = planet_stats[p_slug]['completion'].get(cat, 0) + 1

            # Build Wikilink Lookup
            slug_path = item['slugPath']
            orig_name = item['originalName']
            stem = Path(slug_path).stem

            lookup_entry = {
                "path": slug_path,
                "folder": p_slug,
                "relInFolder": slug_path[len(p_slug)+1:],
                "title": name_map.get(slug_path) or item.get('title') or orig_name,
                "originalName": orig_name,
                "isHome": item.get('isHome', False)
            }

            vault_lookup[orig_name] = lookup_entry
            vault_lookup[orig_name.lower()] = lookup_entry
            vault_lookup[slug_path] = lookup_entry
            vault_lookup[stem] = lookup_entry
            if item.get('title'):
                vault_lookup[item['title']] = lookup_entry
                vault_lookup[item['title'].lower()] = lookup_entry

            if slug_path not in name_map:
                name_map[slug_path] = item.get('title') or orig_name

# 3. Provision Folder Viewers
for p_slug, stats in planet_stats.items():
    planet_path = os.path.join(source_dir, vault_container, p_slug)
    if not os.path.isdir(planet_path): continue

    if t_content_raw:
        folder_index = os.path.join(planet_path, 'index.html')
        folder_title = name_map.get(p_slug)
        if not folder_title or folder_title == p_slug:
            orig = stats.get('originalName', '')
            if orig and orig != p_slug:
                folder_title = orig
            else:
                folder_title = p_slug.replace('-', ' ').replace('_', ' ').title()
        folder_title = re.sub(r'\bAi\b', 'AI', folder_title)
        folder_title = re.sub(r'(\d+)[Tt]h\b', r'\1th', folder_title)

        rel_to_root = "../../"

        t_content = t_content_raw
        t_content = re.sub(r'(\.\./)*site-lib/', f'{rel_to_root}site-lib/', t_content)
        t_content = re.sub(r'(<a\b[^>]*?\bhref=")\.\./(")', rf'\g<1>{rel_to_root}\g<2>', t_content)
        t_content = re.sub(r'<title>.*?</title>', f'<title>{folder_title} — BBA Study</title>', t_content, flags=re.IGNORECASE)

        is_locked = p_slug in locked_sections
        body_attrs = f'data-vault-folder="{p_slug}"'
        if is_locked:
            body_attrs += f' data-vault-locked="true" data-vault-token="{locked_sections[p_slug]}"'
        t_content = re.sub(r'<body([^>]*)>', f'<body\\1 {body_attrs}>', t_content, count=1, flags=re.IGNORECASE)
        t_content = re.sub(r'<span class="sidebar-title">.*?</span>', f'<span class="sidebar-title">{folder_title}</span>', t_content, flags=re.IGNORECASE)

        try:
            with open(folder_index, 'w', encoding='utf-8') as out_f:
                out_f.write(t_content)
        except Exception: pass

# 3a. Auto-generate Hub tables (MIRROR ONLY — never mutates local BBA Study) & README file tree
COURSE_CODE_RE = re.compile(r'\b([A-Z]{2,4})[- ]?(\d{3})\b')
PREFERRED_PLANET_ORDER = {'hub': 0, '6th-semester': 1, '5th-semester': 2, '4th-semester': 3}

def planet_sort_key(p_slug: str):
    if p_slug in PREFERRED_PLANET_ORDER:
        return (0, PREFERRED_PLANET_ORDER[p_slug], p_slug)
    m = re.match(r'^(\d+)', p_slug)
    if m:
        return (1, -int(m.group(1)), p_slug)
    return (2, 0, p_slug)

def read_heading_anchors(slug_path: str):
    abs_p = os.path.join(scan_base, *slug_path.split('/'))
    if not os.path.isfile(abs_p):
        return {}
    anchors = {}
    try:
        with open(abs_p, 'r', encoding='utf-8', errors='ignore') as fh:
            for line in fh:
                m = re.match(r'^##[ \t]+(.+)$', line.rstrip('\r\n'))
                if not m:
                    continue
                heading = m.group(1).strip()
                cm = COURSE_CODE_RE.search(heading)
                if cm:
                    code = f"{cm.group(1).upper()} {cm.group(2)}"
                    title_part = heading.split(':', 1)[1].strip() if ':' in heading else ''
                    anchors.setdefault(code, {'heading': heading, 'title': title_part})
    except OSError:
        pass
    return anchors

def build_auto_hub_tables():
    by_planet = {}
    for item in manifest:
        if item.get('type') == 'file' and item.get('isMarkdown'):
            by_planet.setdefault(item['planetSlug'], []).append(item)

    sem_planets = sorted((p for p in by_planet if p != 'hub'), key=planet_sort_key)
    sections = []

    for p_slug in sem_planets:
        files = by_planet[p_slug]
        label = name_map.get(p_slug) or planet_stats.get(p_slug, {}).get('originalName') or p_slug.replace('-', ' ').title()
        label = re.sub(r'(\d+)[Tt]h\b', r'\1th', label)

        overview_item = next((f for f in files if Path(f['slugPath']).stem.lower().startswith('overview-of-')), None)
        syllabus_item = next((f for f in files if Path(f['slugPath']).stem.lower().startswith('syllabus-') and 'syllabus-mapping' not in Path(f['slugPath']).stem.lower()), None)
        mapping_item = next((f for f in files if 'syllabus-mapping' in Path(f['slugPath']).stem.lower()), None)

        syl_anchors = read_heading_anchors(syllabus_item['slugPath']) if syllabus_item else {}
        map_anchors = read_heading_anchors(mapping_item['slugPath']) if mapping_item else {}

        courses = {}
        for code, info in syl_anchors.items():
            courses.setdefault(code, {'title': info['title']})

        for f in files:
            cat = classify_completion_category(f['slugPath'])
            if cat not in ('pyq', 'raw_pyq', 'ct'):
                continue
            cm = COURSE_CODE_RE.search(f['originalName'])
            if not cm:
                continue
            code = f"{cm.group(1).upper()} {cm.group(2)}"
            courses.setdefault(code, {'title': ''})
            courses[code][cat] = f['originalName']

        if not courses:
            continue

        has_syl = bool(syllabus_item)
        has_map = bool(mapping_item)
        has_pyq = any('pyq' in c for c in courses.values())
        has_raw = any('raw_pyq' in c for c in courses.values())
        has_ct = any('ct' in c for c in courses.values())

        block = [f"## {label}"]
        nav_bits = []
        if overview_item:
            nav_bits.append(f"Semester overview & NotebookLM links: [[{overview_item['originalName']}]]")
        if syllabus_item:
            nav_bits.append(f"Full Syllabus: [[{syllabus_item['originalName']}]]")
        if mapping_item:
            nav_bits.append(f"Syllabus Map: [[{mapping_item['originalName']}]]")
        if nav_bits:
            block.append("")
            block.append("> " + " | ".join(nav_bits))

        headers = ["Course"]
        aligns = [":---"]
        if has_syl: headers.append("Syllabus"); aligns.append(":---")
        if has_map: headers.append("Map"); aligns.append(":---")
        if has_pyq: headers.append("PYQ"); aligns.append(":---")
        if has_raw: headers.append("Raw"); aligns.append(":---")
        if has_ct: headers.append("CT"); aligns.append(":---")

        block.append("")
        block.append("| " + " | ".join(headers) + " |")
        block.append("| " + " | ".join(aligns) + " |")

        for code in sorted(courses):
            info = courses[code]
            course_cell = f"**{code}**" + (f" — {info['title']}" if info.get('title') else "")
            row = [course_cell]
            if has_syl:
                if code in syl_anchors:
                    row.append(f"[[{syllabus_item['originalName']}#{syl_anchors[code]['heading']}\\|Syllabus]]")
                else:
                    row.append("—")
            if has_map:
                if code in map_anchors:
                    row.append(f"[[{mapping_item['originalName']}#{map_anchors[code]['heading']}\\|Map]]")
                else:
                    row.append("—")
            if has_pyq:
                row.append(f"[[{info['pyq']}\\|PYQ]]" if 'pyq' in info else "`[Pending]`")
            if has_raw:
                row.append(f"[[{info['raw_pyq']}\\|Raw]]" if 'raw_pyq' in info else "`[Pending]`")
            if has_ct:
                row.append(f"[[{info['ct']}\\|CT]]" if 'ct' in info else "—")
            block.append("| " + " | ".join(row) + " |")

        sections.append("\n".join(block))

    return "\n\n---\n\n".join(sections)

def update_mirror_hub_overview():
    hub_md_path = os.path.join(scan_base, 'hub', 'overview-of-references.md')
    if not os.path.isfile(hub_md_path):
        return
    try:
        with open(hub_md_path, 'r', encoding='utf-8') as fh:
            raw = fh.read()
    except OSError:
        return

    auto_tables = build_auto_hub_tables()
    if not auto_tables:
        return

    start_tag = "<!-- AUTO-INDEX:START -->"
    end_tag = "<!-- AUTO-INDEX:END -->"
    if start_tag in raw and end_tag in raw:
        updated = re.sub(
            rf"{re.escape(start_tag)}.*?{re.escape(end_tag)}",
            f"{start_tag}\n\n{auto_tables}\n\n{end_tag}",
            raw,
            flags=re.DOTALL
        )
    else:
        # Preserve frontmatter + Resource Architecture callout (and trailing > [!tip] note if present)
        tip_match = re.search(r'(\n> \[!tip\].*)$', raw, flags=re.DOTALL)
        footer = ("\n\n" + tip_match.group(1).strip()) if tip_match else ""
        split_m = re.search(r'\n---\s*\n+## ', raw)
        if not split_m:
            return
        header = raw[:split_m.start()].rstrip()
        updated = f"{header}\n\n---\n\n{start_tag}\n\n{auto_tables}\n\n{end_tag}{footer}\n"

    if updated != raw:
        with open(hub_md_path, 'w', encoding='utf-8') as fh:
            fh.write(updated)
        print(f"Auto-updated mirror Hub overview tables in {hub_md_path}.")

def build_markdown_tree():
    tree = {}
    for item in manifest:
        if item.get('type') != 'file' or not item.get('isMarkdown'):
            continue
        parts = [p for p in item.get('originalPath', '').replace('\\', '/').split('/') if p]
        node = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = None

    def top_key(name: str):
        return planet_sort_key(slugify(name))

    lines = ["BBA Study/"]
    def render(node: dict, prefix: str = "", is_root: bool = False):
        keys = sorted(node.keys(), key=(lambda k: (0, top_key(k))) if is_root else (lambda k: (0 if isinstance(node[k], dict) else 1, k.lower())))
        for idx, name in enumerate(keys):
            is_last = idx == len(keys) - 1
            connector = "└── " if is_last else "├── "
            child = node[name]
            suffix = "/" if isinstance(child, dict) else ""
            lines.append(f"{prefix}{connector}{name}{suffix}")
            if isinstance(child, dict):
                extension = "    " if is_last else "│   "
                render(child, prefix + extension, is_root=False)

    render(tree, is_root=True)
    return "```text\n" + "\n".join(lines) + "\n```"

def update_readme_tree():
    readme_path = os.path.join(source_dir, 'README.md')
    if not os.path.isfile(readme_path):
        return
    try:
        with open(readme_path, 'r', encoding='utf-8') as fh:
            raw = fh.read()
    except OSError:
        return
    start_tag = "<!-- AUTO-TREE:START -->"
    end_tag = "<!-- AUTO-TREE:END -->"
    if start_tag not in raw or end_tag not in raw:
        return
    tree_block = build_markdown_tree()
    updated = re.sub(
        rf"{re.escape(start_tag)}.*?{re.escape(end_tag)}",
        f"{start_tag}\n{tree_block}\n{end_tag}",
        raw,
        flags=re.DOTALL
    )
    if updated != raw:
        with open(readme_path, 'w', encoding='utf-8') as fh:
            fh.write(updated)
        print("Auto-updated live vault file tree in README.md.")

update_mirror_hub_overview()
update_readme_tree()

# 3b. Provision Static HTML Share Snapshots (zero-JS, text/html, chatbot-readable)
share_root = os.path.join(source_dir, 'share')
generated_share_paths = set()
share_count = 0

def strip_frontmatter(md_text):
    if md_text.startswith('---'):
        end = md_text.find('\n---', 3)
        if end != -1:
            return md_text[end + 4:].lstrip('\r\n')
    return md_text

def build_share_html(note_title, folder_label, body_md, reader_href, raw_href):
    esc_title = html.escape(note_title)
    esc_folder = html.escape(folder_label)
    esc_body = html.escape(body_md)
    esc_desc = html.escape(f"Readable HTML snapshot of {note_title} ({folder_label}) from BBA Study.")
    esc_reader = html.escape(reader_href, quote=True)
    esc_raw = html.escape(raw_href, quote=True)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{esc_title} — BBA Study</title>
  <meta name="description" content="{esc_desc}" />
  <meta name="robots" content="index,follow" />
  <style>
    :root {{ color-scheme: dark light; }}
    body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; line-height: 1.6; background: #1c1c1c; color: #e4e4ec; }}
    main {{ max-width: 860px; margin: 0 auto; padding: 28px 20px 64px; }}
    header {{ border-bottom: 1px solid rgba(168,130,255,0.28); padding-bottom: 16px; margin-bottom: 24px; }}
    .eyebrow {{ font-size: 0.78rem; letter-spacing: 0.06em; text-transform: uppercase; color: #c4b5fd; margin: 0 0 6px; }}
    h1 {{ margin: 0 0 12px; font-size: 1.65rem; line-height: 1.25; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .actions a {{ display: inline-block; padding: 6px 12px; border-radius: 8px; border: 1px solid rgba(168,130,255,0.4); color: #e9ddff; text-decoration: none; font-size: 0.85rem; }}
    .actions a:hover {{ background: rgba(168,130,255,0.16); }}
    pre {{ margin: 0; white-space: pre-wrap; word-wrap: break-word; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.9rem; line-height: 1.62; color: inherit; }}
    @media (prefers-color-scheme: light) {{
      body {{ background: #f5f4fa; color: #242130; }}
      .eyebrow {{ color: #5b21b6; }}
      header {{ border-bottom-color: rgba(109,40,217,0.22); }}
      .actions a {{ border-color: rgba(109,40,217,0.32); color: #4c1d95; }}
      .actions a:hover {{ background: rgba(109,40,217,0.08); }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <p class="eyebrow">BBA Study &middot; {esc_folder}</p>
      <h1>{esc_title}</h1>
      <nav class="actions" aria-label="Note links">
        <a href="{esc_reader}">Open in Interactive Reader &rarr;</a>
        <a href="{esc_raw}">Raw Markdown (.md)</a>
      </nav>
    </header>
    <article>
      <pre>{esc_body}</pre>
    </article>
  </main>
</body>
</html>
"""

for slug_path in sorted(set(all_md_files)):
    norm_slug = slug_path.replace('\\', '/').strip('/')
    if not norm_slug.lower().endswith('.md'):
        continue
    if any(p.lower() in ('solutions', 'solution') for p in norm_slug.split('/')[:-1]) or 'solution' in Path(norm_slug).name.lower():
        continue

    src_md_path = os.path.join(scan_base, *norm_slug.split('/'))
    if not os.path.isfile(src_md_path):
        continue

    try:
        with open(src_md_path, 'r', encoding='utf-8') as mfh:
            raw_md = mfh.read()
    except OSError:
        continue

    parts = norm_slug.split('/')
    p_slug = parts[0]
    rel_in_folder = '/'.join(parts[1:]) if len(parts) > 1 else parts[0]
    rel_html_path = norm_slug[:-3] + '.html'
    dest_html_path = os.path.join(share_root, *rel_html_path.split('/'))
    os.makedirs(os.path.dirname(dest_html_path), exist_ok=True)

    depth = len(rel_html_path.split('/'))
    rel_to_root = '../' * depth
    reader_href = f"{rel_to_root}{vault_container}/{p_slug}/#{rel_in_folder}"
    raw_href = f"{rel_to_root}{vault_container}/{norm_slug}"

    note_title = name_map.get(norm_slug) or Path(norm_slug).stem.replace('-', ' ').title()
    folder_label = name_map.get(p_slug) or p_slug.replace('-', ' ').title()
    body_md = strip_frontmatter(raw_md)

    html_doc = build_share_html(note_title, folder_label, body_md, reader_href, raw_href)
    try:
        with open(dest_html_path, 'w', encoding='utf-8') as sfh:
            sfh.write(html_doc)
        generated_share_paths.add(os.path.normpath(dest_html_path))
        share_count += 1
    except OSError:
        pass

# Prune stale snapshot HTML files and empty folders under share/
if os.path.isdir(share_root):
    for root, dirs, files in os.walk(share_root, topdown=False):
        for fname in files:
            fpath = os.path.normpath(os.path.join(root, fname))
            if fpath not in generated_share_paths:
                try:
                    os.remove(fpath)
                except OSError:
                    pass
        if os.path.normpath(root) != os.path.normpath(share_root):
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass
print(f"Generated {share_count} static HTML share snapshot(s) in {share_root}.")

entries = []
for p_slug, stats in planet_stats.items():
    rel_url = f"./{vault_container}/{p_slug}/" if scan_base == container_path else f"./{p_slug}/"
    entries.append((p_slug, rel_url, stats['sub_folders']))

# Update site-lib/vault-index.json and site-lib/name-map.json
vault_index_path = os.path.join(source_dir, 'site-lib', 'vault-index.json')
name_map_path = os.path.join(source_dir, 'site-lib', 'name-map.json')

try:
    with open(name_map_path, 'w', encoding='utf-8') as nfh:
        json.dump(name_map, nfh, indent=2)
    print(f"Updated {name_map_path} with {len(name_map)} mappings.")
except Exception as e:
    print(f"Notice: Could not write name-map.json: {e}")

try:
    with open(vault_index_path, 'w', encoding='utf-8') as fh:
        json.dump({
            'files': sorted(all_md_files),
            'folders': sorted(discovered_folders),
            'lookup': vault_lookup,
            'nameMap': name_map,
            'lockedSections': locked_sections
        }, fh, indent=2)
    print(f"Updated {vault_index_path} with {len(all_md_files)} notes and {len(vault_lookup)} lookup entries.")
except Exception as e:
    print(f"Notice: Could not write vault-index.json: {e}")

# Run Vault Health & Markdown Syntax Diagnostic Engine
try:
    from vault_linter import VaultLinter
    auto_fix_requested = ('--auto-fix' in sys.argv or '--fix' in sys.argv)
    linter = VaultLinter(source_dir, target_vault_dir=vault_container, auto_fix=auto_fix_requested)
    health_rep = linter.run_all()
    s = health_rep['summary']
    print(f"✓ Vault Health Linter: {s['healthScore']}% Health | {s['totalFiles']} Notes ({s['cleanFiles']} Clean, {s['filesWithWarnings']} With Warnings) | {s['totalIssues']} Issues ({s['autoFixedIssues']} Auto-Fixed)")
except Exception as e:
    print(f"Notice: Vault health check skipped ({e})")

# Generate Node Data for the Graph Physics Engine
# Hub is bound directly to the central Sun node; only semester/content planets orbit it.
preferred_order = {'6th-semester': 1, '5th-semester': 2, '4th-semester': 3}
entries = [
    entry for entry in entries
    if os.path.isdir(os.path.join(source_dir, vault_container, entry[0]))
]

hub_entry = next((e for e in entries if e[0] == 'hub'), None)
root_url = hub_entry[1] if hub_entry else None
root_has_home = planet_stats.get('hub', {}).get('has_home', False) if hub_entry else False

planet_entries = [e for e in entries if e[0] != 'hub']
planet_entries.sort(key=lambda e: preferred_order.get(e[0], 99))

semester_planets = [p for p in planet_stats if p != 'hub']
COMPLETION_TARGETS = {k: 1 for k in BASE_CATEGORIES}
for p_slug in semester_planets:
    for cat, cnt in planet_stats[p_slug]['completion'].items():
        if cnt > COMPLETION_TARGETS.get(cat, 0):
            COMPLETION_TARGETS[cat] = cnt

default_expected_items = sum(COMPLETION_TARGETS.values())

def compute_completion(p_slug: str, stats: dict):
    cats = stats.get('completion', {})
    completed = sum(min(cats.get(k, 0), target) for k, target in COMPLETION_TARGETS.items())
    expected = default_expected_items
    override = completion_overrides.get(p_slug) if isinstance(completion_overrides, dict) else None
    if isinstance(override, (int, float)):
        pct = max(0, min(100, int(round(override))))
        return completed, expected, pct
    if isinstance(override, dict):
        if isinstance(override.get('expectedItems'), (int, float)) and override['expectedItems'] > 0:
            expected = int(override['expectedItems'])
            completed = min(stats.get('md_files', completed), expected)
        if isinstance(override.get('completionPct'), (int, float)):
            pct = max(0, min(100, int(round(override['completionPct']))))
            return completed, expected, pct
    pct = max(0, min(100, int(round((completed / expected) * 100)))) if expected > 0 else 0
    return completed, expected, pct

celestial_bodies = [{
    "id": "sun",
    "label": "BBA Study Hub",
    "url": root_url,
    "isSun": True,
    "hasHome": root_has_home,
    "status": "normal"
}]
for name, rel_url, sub_count in planet_entries:
    stats = planet_stats.get(name, {})
    raw_label = name_map.get(name) or stats.get('originalName') or name
    if '-' in raw_label or '_' in raw_label:
        label = raw_label.replace('-', ' ').replace('_', ' ').title()
    else:
        label = raw_label
    label = re.sub(r'\bAi\b', 'AI', label)
    label = re.sub(r'(\d+)[Tt]h\b', r'\1th', label)
    is_locked = name in locked_sections
    has_home = stats.get('has_home', False)
    completed_items, expected_items, completion_pct = compute_completion(name, stats)
    status = "locked" if is_locked else ("normal" if has_home else "fallback")
    planet_obj = {
        "id": name,
        "label": label,
        "url": rel_url,
        "isSun": False,
        "completedItems": completed_items,
        "expectedItems": expected_items,
        "completionPct": completion_pct,
        "status": status,
        "hasHome": has_home,
        "isLocked": is_locked
    }
    if is_locked:
        planet_obj["expectedToken"] = locked_sections[name]
    celestial_bodies.append(planet_obj)

bodies_json = json.dumps(celestial_bodies)

html_template = r'''<!DOCTYPE html>
<html lang="en" class="theme-dark">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=0" />
    <meta name="description" content="BBA Study Hub — official syllabi, syllabus maps, and past year questions." />
    <title>BBA Study</title>
    <link rel="icon" href="./site-lib/media/favicon.png" />

    <!-- Shared theme tokens synced with the BBA Study reader -->
    <link rel="stylesheet" href="./site-lib/styles/theme.css?v=20261230" />
    <link rel="stylesheet" href="./site-lib/styles/obsidian.css" />

    <style>
      body, html {
        margin: 0; padding: 0;
        width: 100%; height: 100%;
        background-color: var(--background-primary, #1e1e1e);
        overflow: hidden;
        font-family: var(--font-interface, 'Linux Biolinium O', 'Linux Biolinium', Georgia, serif, sans-serif);
      }

      .bg-layer {
        position: absolute; top: 0; left: 0; width: 100%; height: 100%;
        background-image: radial-gradient(var(--background-modifier-border, rgba(255, 255, 255, 0.05)) 1px, transparent 1px);
        background-size: 30px 30px;
        z-index: 0; pointer-events: none;
      }

      #graph-canvas {
        position: absolute; top: 0; left: 0;
        width: 100%; height: 100%;
        z-index: 10; cursor: default;
        /* Crucial for mobile dragging - disables browser pull-to-refresh/scrolling */
        touch-action: none;
      }

      /* --- PAGE TITLE (HUD STYLE) --- */
      .vault-header {
        position: absolute; top: 30px; left: 35px; z-index: 50;
        pointer-events: none; user-select: none;
      }
      .vault-header h1 {
        margin: 0 0 4px 0; font-size: 1.6rem; font-weight: 700;
        letter-spacing: -0.02em; color: var(--text-normal, #ffffff);
        text-shadow: 0 4px 16px rgba(0, 0, 0, 0.8), 0 1px 3px rgba(0, 0, 0, 0.6);
      }
      .vault-header p {
        margin: 0; font-size: 0.95rem; font-weight: 500;
        color: var(--interactive-accent, #a882ff);
        text-shadow: 0 2px 8px rgba(0, 0, 0, 0.8);
        text-transform: uppercase; letter-spacing: 0.05em;
      }

      /* --- FLOATING BUTTONS (SEARCH & INFO) --- */
      .info-btn, .search-btn {
        position: fixed; right: 30px;
        width: 54px; height: 54px; border-radius: 50%;
        background: hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.15);
        backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
        border: 1px solid hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.4);
        border-top-color: rgba(255, 255, 255, 0.2);
        color: var(--interactive-accent, #8b6ce3);
        cursor: pointer; box-shadow: 0 8px 32px rgba(0,0,0,0.3);
        z-index: 100; transition: all 0.3s cubic-bezier(0.25, 0.8, 0.25, 1);
        display: flex; justify-content: center; align-items: center;
      }
      .info-btn { bottom: 30px; }
      .search-btn { bottom: 96px; }
      .info-btn:hover, .search-btn:hover {
        transform: translateY(-4px) scale(1.05);
        background: var(--interactive-accent, #8b6ce3);
        color: var(--text-on-accent, white);
        border-color: var(--interactive-accent, #8b6ce3);
        box-shadow: 0 12px 36px hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.4);
      }

      /* --- MODAL OVERLAY & WINDOW --- */
      .modal-overlay {
        position: fixed; top: 0; left: 0; width: 100%; height: 100%;
        background: rgba(0, 0, 0, 0.5); z-index: 150;
        opacity: 0; pointer-events: none; transition: opacity 0.4s ease;
      }
      .modal-overlay.active { opacity: 1; pointer-events: auto; }

      .about-modal {
        position: fixed; top: 50%; left: 50%;
        transform: translate(-50%, -40%) scale(0.95);
        width: 90%; max-width: 440px;

        /* Simpler, brighter Frosted Glass Background */
        background: rgba(25, 25, 25, 0.45);
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);

        border: 1px solid rgba(255, 255, 255, 0.1);
        border-top: 1px solid rgba(255, 255, 255, 0.18);
        border-radius: 20px;

        padding: 36px; color: var(--text-normal, #dadada);
        box-shadow: 0 24px 64px rgba(0,0,0,0.6), inset 0 1px 0 rgba(255,255,255,0.05);
        z-index: 200; opacity: 0; pointer-events: none;
        transition: all 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275);
      }
      .about-modal.active {
        opacity: 1; pointer-events: auto; transform: translate(-50%, -50%) scale(1);
      }

      .about-modal h2 {
        margin: 0 0 16px 0; color: var(--h2-color, var(--text-normal));
        font-family: var(--h2-font); font-size: var(--h2-size, 1.5rem);
        display: flex; align-items: center; gap: 10px;
        text-shadow: 0 2px 10px rgba(0,0,0,0.5);
      }
      .about-modal p {
        margin: 0 0 16px 0; font-size: var(--font-ui-small, 0.95rem);
        line-height: var(--line-height-normal, 1.6); color: var(--text-muted, #b3b3b3);
      }

      .badge {
        display: inline-flex; align-items: center; padding: 6px 14px;
        background: linear-gradient(135deg, hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.25), hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.1));
        border: 1px solid hsla(var(--interactive-accent-hsl, 258, 88%, 66%), 0.3);
        color: var(--text-accent, #a882ff); border-radius: 20px;
        font-size: var(--font-smaller, 0.85rem); font-weight: 600; margin-bottom: 24px;
      }

      .close-btn {
        position: absolute; top: 20px; right: 20px;
        width: 32px; height: 32px; border-radius: 50%;
        background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.05);
        color: var(--text-muted, #b3b3b3); font-size: 1.2rem; cursor: pointer;
        display: flex; justify-content: center; align-items: center; transition: all 0.2s ease;
      }
      .close-btn:hover { background: rgba(255, 255, 255, 0.15); color: var(--text-normal, white); transform: rotate(90deg); }

      @media (max-width: 600px) {
        .vault-header { top: 20px; left: 20px; }
        .vault-header h1 { font-size: 1.35rem; }
        .info-btn { bottom: 20px; right: 20px; width: 48px; height: 48px; }
        .search-btn { bottom: 78px; right: 20px; width: 48px; height: 48px; }
        .about-modal { width: 85%; padding: 28px; }
      }
    </style>
  </head>
  <body>

    <div class="bg-layer"></div>
    <canvas id="graph-canvas"></canvas>

    <!-- Page Title HUD -->
    <div class="vault-header">
      <h1>BBA Study</h1>
      <p>Course Hub</p>
    </div>

    <!-- Floating Search & Info Interactions -->
    <button class="search-btn" id="search-btn" aria-label="Search BBA Study Notes (Ctrl+K)" title="Search Notes (Ctrl+K)">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="8"></circle>
        <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
      </svg>
    </button>
    <button class="info-btn" id="info-btn" aria-label="About BBA Study" title="About BBA Study">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10"></circle>
        <line x1="12" y1="16" x2="12" y2="12"></line>
        <line x1="12" y1="8" x2="12.01" y2="8"></line>
      </svg>
    </button>

    <div class="modal-overlay" id="modal-overlay"></div>

    <div class="about-modal" id="about-modal">
      <button class="close-btn" id="close-btn">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
      </button>
      <h2>About BBA Study</h2>
      <div class="badge">BBA Study Hub</div>
      <p>A clean public library of <b>BBA Study</b> references—official syllabi, syllabus maps, and past year questions (PYQs).</p>
      <p>Each semester orbits at a pace reflecting its uploaded material, with raw Markdown downloads ready for offline reading and study tools.</p>
      <p style="color: var(--text-faint, #666666); font-size: var(--font-smallest, 0.8rem); margin-top: 24px;">
        <em>How to navigate: Click the glowing sun to open the Study Hub, or pick any semester planet to browse its notes.</em>
      </p>
    </div>

    <div id="search-modal" class="view-modal-overlay" onclick="if(event.target === this) window.closeLandingSearchModal();" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); z-index: 1000; display: none; align-items: flex-start; justify-content: center; padding-top: 10vh; backdrop-filter: blur(4px);">
      <div class="search-palette" style="width: 90%; max-width: 600px; background: var(--background-primary); border-radius: 12px; border: 1px solid var(--background-modifier-border); box-shadow: 0 24px 48px rgba(0,0,0,0.4); overflow: hidden; display: flex; flex-direction: column;">
        <div class="search-input-wrapper" style="padding: 16px; border-bottom: 1px solid var(--background-modifier-border); display: flex; align-items: center; gap: 12px;">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color: var(--text-muted);"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
          <input id="search-modal-input" class="search-palette-input" type="text" placeholder="Search notes..." autocomplete="off" style="flex: 1; background: transparent; border: none; color: var(--text-normal); font-size: 1.1rem; outline: none;" />
          <select id="search-scope" class="search-scope-select" style="background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); color: var(--text-muted); border-radius: 4px; font-size: 0.75rem; padding: 2px 8px; cursor: pointer; outline: none;">
            <option value="global" selected>All Semesters</option>
          </select>
        </div>
        <div id="search-modal-results" class="search-results-list" style="max-height: 60vh; overflow-y: auto; padding: 8px;"></div>
      </div>
    </div>

    <script>
      document.addEventListener("DOMContentLoaded", () => {
        // --- 1. MODAL LOGIC ---
        const infoBtn = document.getElementById('info-btn');
        const modal = document.getElementById('about-modal');
        const overlay = document.getElementById('modal-overlay');
        const closeBtn = document.getElementById('close-btn');

        function toggleModal() {
          modal.classList.toggle('active');
          overlay.classList.toggle('active');
        }

        infoBtn.addEventListener('click', toggleModal);
        closeBtn.addEventListener('click', toggleModal);
        overlay.addEventListener('click', toggleModal);

        // --- 1B. STANDALONE QUICK SEARCH MODAL LOGIC ---
        let manifestData = null;
        const searchBtn = document.getElementById('search-btn');
        const searchModal = document.getElementById('search-modal');
        const searchInput = document.getElementById('search-modal-input');
        const searchResults = document.getElementById('search-modal-results');

        function openSearchModal() {
          if (!searchModal) return;
          searchModal.style.display = 'flex';
          if (searchInput) {
            searchInput.value = '';
            searchInput.focus();
          }
          if (!manifestData) {
            fetch('./site-lib/vault-manifest.json')
              .then(r => r.json())
              .then(data => { manifestData = data; renderSearchResults(''); })
              .catch(() => {});
          } else {
            renderSearchResults('');
          }
        }

        function closeSearchModal() {
          if (searchModal) searchModal.style.display = 'none';
        }

        window.closeLandingSearchModal = closeSearchModal;
        window.openLandingSearchModal = openSearchModal;
        window.ObsidianApp = { closeSearchModal, openSearchModal };

        function escapeHtml(str) {
          if (!str) return '';
          return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
        }

        function renderSearchResults(query) {
          if (!searchResults) return;
          if (!manifestData) {
            searchResults.innerHTML = '<div style="padding: 16px; text-align: center; color: var(--text-muted, #888);">Loading vault manifest...</div>';
            return;
          }
          const q = (query || '').toLowerCase().trim();
          const matches = manifestData.filter(item => {
            if (item.type !== 'file' || !item.isMarkdown) return false;
            if (!q) return true;
            const title = item.title || item.originalName || '';
            return title.toLowerCase().includes(q) || item.originalPath.toLowerCase().includes(q) || item.slugPath.toLowerCase().includes(q);
          }).slice(0, 25);

          if (matches.length === 0) {
            searchResults.innerHTML = '<div style="padding: 24px; text-align: center; color: var(--text-muted, #888);">No matching notes found.</div>';
            return;
          }

          let html = '';
          matches.forEach(item => {
            const displayTitle = item.title || item.originalName;
            const pathParts = item.originalPath.split('/');
            const breadcrumbs = pathParts.slice(0, -1).join(' > ');
            const relInFolder = item.slugPath.split('/').slice(1).join('/');
            const targetUrl = `./note-res/${item.planetSlug}/#${relInFolder}`;

            html += `
              <div class="search-item" style="padding: 10px 14px; border-radius: 8px; cursor: pointer; transition: background 0.15s ease;"
                   onmouseover="this.style.background='rgba(255,255,255,0.06)'" onmouseout="this.style.background='transparent'"
                   onclick="window.location.href='${targetUrl}';">
                <div style="font-weight: 500; color: var(--text-normal, #fff); font-size: 0.95rem;">${escapeHtml(displayTitle)}</div>
                <div class="search-item-path" style="font-size:0.75rem; color:var(--text-muted, #888); margin-top: 2px;">${escapeHtml(breadcrumbs || item.planetSlug)}</div>
              </div>
            `;
          });
          searchResults.innerHTML = html;
        }

        if (searchBtn) searchBtn.addEventListener('click', openSearchModal);
        if (searchInput) searchInput.addEventListener('input', (e) => renderSearchResults(e.target.value));

        window.addEventListener('keydown', (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            if (searchModal && searchModal.style.display === 'flex') closeSearchModal();
            else openSearchModal();
          }
          if (e.key === 'Escape') {
            closeSearchModal();
          }
        });

        // --- 2. SOLAR SYSTEM PHYSICS & RENDERING ---
        const canvas = document.getElementById('graph-canvas');
        const ctx = canvas.getContext('2d');

        const rawBodies = __BODIES_JSON__;

        // Local-only, privacy-safe performance hints (zero tracking or storage)
        const reducedMotionMQ = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
        let prefersReducedMotion = Boolean(reducedMotionMQ.matches);
        const navConn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
        const isLiteDevice = (typeof navigator.deviceMemory === 'number' && navigator.deviceMemory <= 4)
            || (typeof navigator.hardwareConcurrency === 'number' && navigator.hardwareConcurrency <= 4)
            || Boolean(navConn && navConn.saveData);

        let width, height;
        function resize() {
            width = window.innerWidth;
            height = window.innerHeight;
            const maxDpr = isLiteDevice ? 1.5 : 2;
            const dpr = Math.min(maxDpr, window.devicePixelRatio || 1);
            canvas.width = Math.round(width * dpr);
            canvas.height = Math.round(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
        window.addEventListener('resize', resize);
        resize();

        let orbitDistance = Math.min(width, height) * 0.25;
        function updateOrbitDistance() {
            orbitDistance = Math.max(125, Math.min(width, height) * 0.25);
        }
        window.addEventListener('resize', updateOrbitDistance);
        updateOrbitDistance();

        // Build solar system (sun at center, semester planets evenly spaced around it)
        const planetCount = rawBodies.filter(b => !b.isSun).length || 1;
        let planetIndex = 0;
        const bodies = rawBodies.map(body => {
            if (body.isSun) {
                return { ...body, x: width / 2, y: height / 2, vx: 0, vy: 0 };
            }
            const angle = -Math.PI / 2 + (planetIndex / planetCount) * Math.PI * 2;
            planetIndex += 1;
            return {
                ...body,
                x: width / 2 + Math.cos(angle) * orbitDistance,
                y: height / 2 + Math.sin(angle) * orbitDistance,
                vx: 0, vy: 0
            };
        });

        const sun = bodies.find(b => b.isSun);
        const planets = bodies.filter(b => !b.isSun);
        const orbitLinks = planets.map(planet => ({
            sunBody: sun, planet
        }));

        // Cached CSS theme colors (refreshed on theme toggle to avoid per-frame style thrashing)
        function getCSSColor(varName, fallback) {
            const val = getComputedStyle(document.body).getPropertyValue(varName).trim();
            return val ? val : fallback;
        }
        let palette = {};
        function refreshPalette() {
            palette = {
                cBg: getCSSColor('--background-primary', '#1c1c1c'),
                cPlanet: getCSSColor('--graph-node', '#a0a0a0'),
                cAccent: getCSSColor('--interactive-accent', '#a882ff'),
                cOrbitLine: getCSSColor('--graph-line', '#444444'),
                cText: getCSSColor('--graph-text', getCSSColor('--text-normal', '#ffffff')),
                cTextMuted: getCSSColor('--text-muted', '#b4b4be'),
                cNebulaBlue: getCSSColor('--color-blue', '#027aff'),
                cNebulaViolet: getCSSColor('--color-purple', '#a882ff'),
                font: getCSSColor('--font-interface', 'sans-serif'),
                isLight: document.documentElement.classList.contains('theme-light') || document.body.classList.contains('theme-light')
            };
        }
        refreshPalette();
        const themeObserver = new MutationObserver(() => {
            refreshPalette();
            if (prefersReducedMotion && typeof draw === 'function') draw(performance.now());
        });
        themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'data-theme'] });
        themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class', 'data-theme'] });

        // Solar-system physics constants
        const PLANET_REPULSION = 4600;
        const ORBIT_SPRING_K = 0.03;
        const DAMPING = 0.85;
        const CENTER_GRAVITY = 0.02;
        const HELD_PLANET_CLEARANCE = 190;
        const CURSOR_PULL_RADIUS = 290;

        let hoveredBody = null;
        let heldBody = null;
        let isDragging = false;
        let cursorPos = { x: width / 2, y: height / 2, active: false };
        let time = 0;
        let lastFrameTime = performance.now();
        const frameInterval = isLiteDevice ? (1000 / 30) : (1000 / 60);

        // Background starfield
        const starfield = Array.from({ length: isLiteDevice ? 26 : 45 }, () => ({
            x: Math.random() * width,
            y: Math.random() * height,
            radius: Math.random() * 1.2 + 0.4,
            speed: Math.random() * 0.2 + 0.05,
            opacity: Math.random() * 0.5 + 0.2
        }));

        // Rare falling stars drifting diagonally across the cosmos
        const fallingStars = [];
        let nextFallingStarAt = performance.now() + 1400;

        function spawnFallingStar() {
            const angle = 0.42 + Math.random() * 0.26;
            const speed = 4.6 + Math.random() * 2.8;
            const fromTop = Math.random() < 0.7;
            fallingStars.push({
                x: fromTop ? Math.random() * width * 0.85 : -30,
                y: fromTop ? -20 : Math.random() * height * 0.42,
                vx: Math.cos(angle) * speed,
                vy: Math.sin(angle) * speed,
                length: 65 + Math.random() * 60,
                life: 0,
                maxLife: 46 + Math.random() * 28,
                peakAlpha: 0.24 + Math.random() * 0.16
            });
        }

        let loopScheduled = false;
        function scheduleNextFrame() {
            if (prefersReducedMotion || loopScheduled) return;
            loopScheduled = true;
            requestAnimationFrame((ts) => {
                loopScheduled = false;
                draw(ts);
            });
        }

        function draw(now = performance.now()) {
            if (!prefersReducedMotion) scheduleNextFrame();
            if (document.hidden) return;

            if (!prefersReducedMotion) {
                const elapsed = now - lastFrameTime;
                if (elapsed < frameInterval) return;
                lastFrameTime = now - (elapsed % frameInterval);
                time += isLiteDevice ? 0.03 : 0.015;
            }

            const { cBg, cPlanet, cAccent, cOrbitLine, cText, cTextMuted, cNebulaBlue, cNebulaViolet, font, isLight } = palette;

            ctx.clearRect(0, 0, width, height);

            // --- A. COSMIC NEBULA, STARFIELD & FALLING STARS ---
            ctx.save();

            const nebulaClouds = [
                {
                    x: width * 0.4 + Math.cos(time * 0.05) * (width * 0.2),
                    y: height * 0.5 + Math.sin(time * 0.07) * (height * 0.2),
                    r: Math.max(width, height) * 0.5,
                    color: cAccent,
                    alpha: 0.04
                },
                {
                    x: width * 0.6 + Math.sin(time * 0.04) * (width * 0.2),
                    y: height * 0.6 + Math.cos(time * 0.06) * (height * 0.2),
                    r: Math.max(width, height) * 0.55,
                    color: cNebulaBlue,
                    alpha: 0.03
                },
                {
                    x: width * 0.5 + Math.cos(time * 0.03) * (width * 0.3),
                    y: height * 0.3 + Math.sin(time * 0.03) * (height * 0.3),
                    r: Math.max(width, height) * 0.6,
                    color: cNebulaViolet,
                    alpha: 0.03
                }
            ];
            nebulaClouds.forEach(cloud => {
                const grad = ctx.createRadialGradient(cloud.x, cloud.y, 0, cloud.x, cloud.y, cloud.r);
                grad.addColorStop(0, cloud.color);
                grad.addColorStop(1, 'transparent');
                ctx.fillStyle = grad;
                ctx.globalAlpha = isLight ? cloud.alpha * 2.0 : cloud.alpha;
                ctx.beginPath();
                ctx.arc(cloud.x, cloud.y, cloud.r, 0, Math.PI * 2);
                ctx.fill();
            });

            // Twinkling starfield (soft cosmic violet specks in light mode, white in dark mode)
            starfield.forEach(star => {
                if (!prefersReducedMotion) {
                    star.y -= star.speed;
                    if (star.y < 0) { star.y = height; star.x = Math.random() * width; }
                }
                ctx.beginPath();
                ctx.arc(star.x, star.y, star.radius, 0, Math.PI * 2);
                ctx.fillStyle = isLight ? '#5b21b6' : '#ffffff';
                ctx.globalAlpha = star.opacity * (isLight ? 0.42 : 1.0) * (0.8 + Math.sin(time + star.x) * 0.2);
                ctx.fill();
            });

            // Minimal falling stars (skipped in lite or reduced-motion mode)
            if (!isLiteDevice && !prefersReducedMotion && now >= nextFallingStarAt && fallingStars.length < 2) {
                spawnFallingStar();
                nextFallingStarAt = now + 2200 + Math.random() * 3600;
            }
            for (let i = fallingStars.length - 1; i >= 0; i--) {
                const star = fallingStars[i];
                star.x += star.vx;
                star.y += star.vy;
                star.life += 1;

                const progress = star.life / star.maxLife;
                if (progress >= 1 || star.x - star.length > width + 40 || star.y - star.length > height + 40) {
                    fallingStars.splice(i, 1);
                    continue;
                }

                let alpha = star.peakAlpha;
                if (progress < 0.18) alpha *= (progress / 0.18);
                else if (progress > 0.55) alpha *= ((1 - progress) / 0.45);

                const mag = Math.hypot(star.vx, star.vy) || 1;
                const tailX = star.x - (star.vx / mag) * star.length;
                const tailY = star.y - (star.vy / mag) * star.length;

                const streakGrad = ctx.createLinearGradient(tailX, tailY, star.x, star.y);
                if (isLight) {
                    streakGrad.addColorStop(0, 'rgba(109, 40, 217, 0)');
                    streakGrad.addColorStop(0.75, 'rgba(109, 40, 217, 0.35)');
                    streakGrad.addColorStop(1, 'rgba(91, 33, 182, 0.85)');
                } else {
                    streakGrad.addColorStop(0, 'rgba(255, 255, 255, 0)');
                    streakGrad.addColorStop(0.75, 'rgba(255, 255, 255, 0.45)');
                    streakGrad.addColorStop(1, 'rgba(255, 255, 255, 1)');
                }

                ctx.globalAlpha = isLight ? alpha * 0.85 : alpha;
                ctx.strokeStyle = streakGrad;
                ctx.lineWidth = 1.15;
                ctx.lineCap = 'round';
                ctx.beginPath();
                ctx.moveTo(tailX, tailY);
                ctx.lineTo(star.x, star.y);
                ctx.stroke();

                ctx.fillStyle = isLight ? '#5b21b6' : '#ffffff';
                ctx.globalAlpha = (isLight ? alpha * 0.85 : alpha) * 1.15;
                ctx.beginPath();
                ctx.arc(star.x, star.y, 1.25, 0, Math.PI * 2);
                ctx.fill();
            }

            ctx.restore();

            // --- B. GRAVITY, ORBITS & REPULSION ---
            if (!prefersReducedMotion) {
            bodies.forEach(b1 => {
                bodies.forEach(b2 => {
                    if (b1 === b2) return;
                    const dx = b2.x - b1.x;
                    const dy = b2.y - b1.y;
                    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
                    if (dist < 300) {
                        const force = PLANET_REPULSION / (dist * dist);
                        b1.vx -= (dx / dist) * force;
                        b1.vy -= (dy / dist) * force;
                    }
                    // Holding one planet keeps the other planets cleanly spaced away
                    if (heldBody && b2 === heldBody && !b1.isSun && b1 !== heldBody) {
                        if (dist < HELD_PLANET_CLEARANCE) {
                            const push = ((HELD_PLANET_CLEARANCE - dist) / HELD_PLANET_CLEARANCE) * 2.15;
                            b1.vx -= (dx / dist) * push;
                            b1.vy -= (dy / dist) * push;
                        }
                    }
                });
            });

            orbitLinks.forEach(link => {
                const dx = link.planet.x - link.sunBody.x;
                const dy = link.planet.y - link.sunBody.y;
                const dist = Math.sqrt(dx * dx + dy * dy) || 1;
                const force = (dist - orbitDistance) * ORBIT_SPRING_K;
                const sunWeight = 0.12;
                const planetWeight = link.planet === heldBody ? 0 : 1.0;
                link.sunBody.vx += (dx / dist) * force * sunWeight;
                link.sunBody.vy += (dy / dist) * force * sunWeight;
                link.planet.vx -= (dx / dist) * force * planetWeight;
                link.planet.vy -= (dy / dist) * force * planetWeight;
            });

            // Update Sun & Planet positions (orbit speed scales with ring completion)
            const dampFactor = (1 - DAMPING) / DAMPING;
            bodies.forEach(body => {
                if (body.isSun) {
                    body.vx += ((width / 2) - body.x) * (CENTER_GRAVITY * 4.2);
                    body.vy += ((height / 2) - body.y) * (CENTER_GRAVITY * 4.2);
                } else {
                    body.vx += ((width / 2) - body.x) * (CENTER_GRAVITY * 0.45);
                    body.vy += ((height / 2) - body.y) * (CENTER_GRAVITY * 0.45);

                    if (body !== heldBody && sun) {
                        if (body !== hoveredBody) {
                            const pct = Math.max(0, Math.min(100, body.completionPct || 0));
                            const orbitSpeed = 0.001 + (pct / 100) * 0.0032; // rad/frame
                            const rx = body.x - sun.x;
                            const ry = body.y - sun.y;
                            const distFromSun = Math.hypot(rx, ry) || 1;
                            const tx = -ry / distFromSun;
                            const ty = rx / distFromSun;
                            const targetTanVel = orbitSpeed * Math.max(distFromSun, orbitDistance * 0.7);
                            body.vx += tx * targetTanVel * dampFactor;
                            body.vy += ty * targetTanVel * dampFactor;
                        }

                        // Reverse cursor attraction: incomplete / newer planets pull closer for easier access,
                        // while completed planets stay steadier along their orbit
                        if (!heldBody && cursorPos.active) {
                            const pct = Math.max(0, Math.min(100, body.completionPct || 0));
                            const incompleteFactor = 1 - (pct / 100);
                            const pullRadius = CURSOR_PULL_RADIUS * (0.78 + incompleteFactor * 0.42);
                            const pullStrength = 0.04 + incompleteFactor * 0.34;
                            const px = cursorPos.x - body.x;
                            const py = cursorPos.y - body.y;
                            const pDist = Math.hypot(px, py) || 1;
                            if (pDist > 42 && pDist < pullRadius) {
                                const pull = (1 - pDist / pullRadius) * pullStrength;
                                body.vx += (px / pDist) * pull;
                                body.vy += (py / pDist) * pull;
                            }
                        }
                    }
                }

                body.vx *= DAMPING;
                body.vy *= DAMPING;

                if (heldBody === body) {
                    body.vx = 0; body.vy = 0;
                } else {
                    body.x += body.vx;
                    body.y += body.vy;
                    const pad = 42;
                    if (body.x < pad) { body.x = pad; body.vx *= -0.3; }
                    else if (body.x > width - pad) { body.x = width - pad; body.vx *= -0.3; }
                    if (body.y < pad) { body.y = pad; body.vy *= -0.3; }
                    else if (body.y > height - pad) { body.y = height - pad; body.vy *= -0.3; }
                }
            });
            }

            // Draw tether lines between the Sun and orbiting planets
            ctx.lineWidth = 1.5;
            orbitLinks.forEach(link => {
                const isLit = (hoveredBody === link.sunBody || hoveredBody === link.planet);
                ctx.strokeStyle = isLit ? cAccent : cOrbitLine;
                ctx.globalAlpha = isLit ? 0.8 : 0.5;
                ctx.beginPath();
                ctx.moveTo(link.sunBody.x, link.sunBody.y);
                ctx.lineTo(link.planet.x, link.planet.y);
                ctx.stroke();
            });
            ctx.globalAlpha = 1.0;

            // --- C. RENDER SUN, PLANETS & DOTTED RINGS ---
            bodies.forEach(body => {
                const isHovered = (body === hoveredBody);
                const r = body.isSun ? 15 : 5.5;

                // Solar corona & halo around the Sun
                if (body.isSun) {
                    const solarBreath = Math.sin(time * 2.0);
                    const solarPulse = 1.0 + solarBreath * 0.12;
                    ctx.save();

                    const outerCorona = ctx.createRadialGradient(body.x, body.y, r * 0.5, body.x, body.y, r * 5.2 * solarPulse);
                    outerCorona.addColorStop(0, cAccent);
                    outerCorona.addColorStop(0.28, cAccent);
                    outerCorona.addColorStop(1, 'transparent');
                    ctx.fillStyle = outerCorona;
                    ctx.globalAlpha = (isHovered ? 0.38 : (isLight ? 0.30 : 0.24)) + solarBreath * 0.06;
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, r * 5.2 * solarPulse, 0, Math.PI * 2);
                    ctx.fill();

                    const innerCorona = ctx.createRadialGradient(body.x, body.y, r * 0.4, body.x, body.y, r * 2.35 * solarPulse);
                    innerCorona.addColorStop(0, isLight ? '#f5f3ff' : '#ffffff');
                    innerCorona.addColorStop(0.45, cAccent);
                    innerCorona.addColorStop(1, 'transparent');
                    ctx.fillStyle = innerCorona;
                    ctx.globalAlpha = (isHovered ? 0.54 : (isLight ? 0.42 : 0.36)) + solarBreath * 0.08;
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, r * 2.35 * solarPulse, 0, Math.PI * 2);
                    ctx.fill();

                    // Airy dotted solar halo ring
                    const solarHaloRadius = r + 9;
                    const solarHaloDots = 20;
                    const solarHaloSpin = time * 0.14;
                    ctx.fillStyle = isHovered ? cText : cAccent;
                    for (let d = 0; d < solarHaloDots; d++) {
                        const a = solarHaloSpin + (d / solarHaloDots) * Math.PI * 2;
                        const wave = 0.5 + 0.5 * Math.sin(a * 2 - time * 1.1);
                        ctx.beginPath();
                        ctx.arc(body.x + Math.cos(a) * solarHaloRadius, body.y + Math.sin(a) * solarHaloRadius, 0.7 + wave * 0.55, 0, Math.PI * 2);
                        ctx.globalAlpha = (isHovered ? 0.36 : 0.18) + wave * (isHovered ? 0.28 : 0.18);
                        ctx.fill();
                    }

                    ctx.restore();
                }

                // Airy dotted orbital ring around each planet (progress reflected by lit dots)
                if (!body.isSun && typeof body.completionPct === 'number') {
                    const ringRadius = r + 11.5;
                    const pct = Math.max(0, Math.min(100, body.completionPct));
                    const ringDotCount = 14;
                    const litRingDots = pct > 0 ? Math.max(1, Math.round((pct / 100) * ringDotCount)) : 0;
                    const isRingFull = pct >= 100;
                    const ringColor = body.status === 'locked' ? '#b48ead' : cAccent;
                    const ringSpinDir = (body.id.charCodeAt(0) % 2 === 0) ? 1 : -1;
                    const ringSpin = -Math.PI / 2 + time * 0.24 * ringSpinDir;

                    ctx.save();
                    for (let d = 0; d < ringDotCount; d++) {
                        const angle = ringSpin + (d / ringDotCount) * Math.PI * 2;
                        const dx = body.x + Math.cos(angle) * ringRadius;
                        const dy = body.y + Math.sin(angle) * ringRadius;

                        if (d < litRingDots) {
                            let glowStrength;
                            if (isRingFull) {
                                glowStrength = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin((d / ringDotCount) * Math.PI * 2 - time * 1.5));
                            } else {
                                const t = litRingDots > 1 ? d / (litRingDots - 1) : 1;
                                const breath = 0.9 + 0.1 * Math.sin(time * 1.8 + d * 0.5);
                                glowStrength = (0.3 + 0.7 * Math.pow(t, 1.1)) * breath;
                            }

                            const dotRadius = 0.8 + glowStrength * (isHovered ? 0.95 : 0.7);
                            const alpha = (isHovered ? 0.48 : 0.26) + glowStrength * (isHovered ? 0.48 : 0.56);

                            if (glowStrength > 0.52 || isHovered) {
                                ctx.beginPath();
                                ctx.arc(dx, dy, dotRadius * 2.15, 0, Math.PI * 2);
                                ctx.fillStyle = ringColor;
                                ctx.globalAlpha = (isHovered ? 0.18 : 0.12) * glowStrength;
                                ctx.fill();
                            }

                            ctx.beginPath();
                            ctx.arc(dx, dy, dotRadius, 0, Math.PI * 2);
                            ctx.fillStyle = ringColor;
                            ctx.globalAlpha = alpha;
                            ctx.fill();
                        } else {
                            ctx.beginPath();
                            ctx.arc(dx, dy, isHovered ? 0.75 : 0.55, 0, Math.PI * 2);
                            ctx.fillStyle = cOrbitLine;
                            ctx.globalAlpha = isHovered ? 0.3 : 0.16;
                            ctx.fill();
                        }
                    }
                    ctx.restore();
                }

                // Hover focus ring (leaves Sun core luminous)
                if (isHovered && (!body.isSun || body.url)) {
                    ctx.save();
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, body.isSun ? r + 4.5 : r + 3.5, 0, Math.PI * 2);
                    if (!body.isSun) {
                        ctx.fillStyle = cBg;
                        ctx.fill();
                    }
                    ctx.lineWidth = body.isSun ? 1.6 : 1.5;
                    ctx.strokeStyle = cText;
                    ctx.globalAlpha = body.isSun ? 0.85 : 0.9;
                    ctx.stroke();
                    ctx.restore();
                }

                // Celestial body core
                ctx.save();
                if (body.isSun) {
                    const coreGrad = ctx.createRadialGradient(body.x - r * 0.2, body.y - r * 0.2, r * 0.1, body.x, body.y, r);
                    coreGrad.addColorStop(0, '#ffffff');
                    coreGrad.addColorStop(0.58, isHovered ? '#e9ddff' : cAccent);
                    coreGrad.addColorStop(1, cAccent);
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, r, 0, Math.PI * 2);
                    ctx.fillStyle = coreGrad;
                    ctx.fill();
                } else {
                    if (isHovered) {
                        ctx.beginPath();
                        ctx.arc(body.x, body.y, r + 5.5, 0, Math.PI * 2);
                        ctx.fillStyle = cAccent;
                        ctx.globalAlpha = 0.2;
                        ctx.fill();
                        ctx.globalAlpha = 1.0;
                    }
                    let planetColor = cPlanet;
                    if (body.status === 'locked') {
                        planetColor = '#b48ead';
                    } else if (body.status === 'fallback') {
                        planetColor = '#ebcb8b';
                    }
                    const baseColor = isHovered ? cAccent : planetColor;

                    // Light direction from the Sun so each planet's bright side rotates toward it
                    let lightX = -0.65;
                    let lightY = -0.76;
                    if (sun) {
                        const sx = sun.x - body.x;
                        const sy = sun.y - body.y;
                        const sDist = Math.hypot(sx, sy) || 1;
                        lightX = sx / sDist;
                        lightY = sy / sDist;
                    }

                    ctx.save();
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, r, 0, Math.PI * 2);
                    ctx.clip();

                    // Base sphere fill
                    ctx.fillStyle = baseColor;
                    ctx.fillRect(body.x - r - 1, body.y - r - 1, r * 2 + 2, r * 2 + 2);

                    // Sun-facing day-side highlight
                    const daySide = ctx.createRadialGradient(
                        body.x + lightX * r * 0.48,
                        body.y + lightY * r * 0.48,
                        r * 0.05,
                        body.x + lightX * r * 0.15,
                        body.y + lightY * r * 0.15,
                        r * 1.35
                    );
                    daySide.addColorStop(0, isHovered ? 'rgba(255, 255, 255, 0.85)' : 'rgba(255, 255, 255, 0.68)');
                    daySide.addColorStop(0.45, 'rgba(255, 255, 255, 0.16)');
                    daySide.addColorStop(1, 'rgba(255, 255, 255, 0)');
                    ctx.fillStyle = daySide;
                    ctx.fillRect(body.x - r - 1, body.y - r - 1, r * 2 + 2, r * 2 + 2);

                    // Opposite night-side terminator shadow for 3D depth
                    const nightSide = ctx.createRadialGradient(
                        body.x - lightX * r * 0.56,
                        body.y - lightY * r * 0.56,
                        r * 0.08,
                        body.x - lightX * r * 0.28,
                        body.y - lightY * r * 0.28,
                        r * 1.3
                    );
                    const shadowAlpha = isLight ? 0.36 : 0.64;
                    nightSide.addColorStop(0, `rgba(10, 7, 22, ${shadowAlpha})`);
                    nightSide.addColorStop(0.55, `rgba(10, 7, 22, ${shadowAlpha * 0.38})`);
                    nightSide.addColorStop(1, 'rgba(10, 7, 22, 0)');
                    ctx.fillStyle = nightSide;
                    ctx.fillRect(body.x - r - 1, body.y - r - 1, r * 2 + 2, r * 2 + 2);

                    // Crisp sunlit specular point
                    ctx.beginPath();
                    ctx.arc(body.x + lightX * r * 0.36, body.y + lightY * r * 0.36, r * 0.18, 0, Math.PI * 2);
                    ctx.fillStyle = 'rgba(255, 255, 255, 0.55)';
                    ctx.fill();

                    ctx.restore();

                    // Delicate edge rim facing the Sun for crisp silhouette separation
                    ctx.beginPath();
                    ctx.arc(body.x, body.y, r - 0.25, 0, Math.PI * 2);
                    ctx.lineWidth = 0.75;
                    ctx.strokeStyle = isLight ? 'rgba(20, 15, 36, 0.22)' : 'rgba(255, 255, 255, 0.22)';
                    ctx.stroke();
                }
                ctx.restore();

                // Label (Sun stays clean when idle; reveal its label & hint on hover)
                if (!body.isSun || isHovered) {
                    const labelOffsetY = body.isSun ? r + 14 : r + 17;
                    ctx.font = `${body.isSun ? 'bold 16px' : '13.5px'} ${font}`;
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'top';
                    ctx.fillStyle = isHovered ? cText : (body.isSun ? cText : cTextMuted);
                    ctx.fillText(body.label, body.x, body.y + labelOffsetY);

                    // Subtle Hub hint only on the Sun when hovered
                    if (isHovered && body.isSun && body.url) {
                        ctx.font = `600 11px ${font}`;
                        ctx.fillStyle = cAccent;
                        ctx.fillText('Open Hub', body.x, body.y + labelOffsetY + 21);
                    }
                }
            });
        }

        // --- Pointer & Touch Controls ---
        function getPointerPos(e) {
            const rect = canvas.getBoundingClientRect();
            const touch = e.touches && e.touches.length > 0 ? e.touches[0] : (e.changedTouches ? e.changedTouches[0] : null);
            const clientX = touch ? touch.clientX : e.clientX;
            const clientY = touch ? touch.clientY : e.clientY;
            return {
                x: clientX - rect.left,
                y: clientY - rect.top
            };
        }

        function getHoveredBody(pos, hitRadius = 600) {
            let found = null;
            bodies.forEach(body => {
                const dx = body.x - pos.x;
                const dy = body.y - pos.y;
                if (dx * dx + dy * dy < hitRadius) {
                    found = body;
                }
            });
            return found;
        }

        function handleMove(e) {
            const pos = getPointerPos(e);
            cursorPos.x = pos.x;
            cursorPos.y = pos.y;
            cursorPos.active = (e.type !== 'touchmove');

            if (heldBody) {
                isDragging = true;
                heldBody.x = pos.x;
                heldBody.y = pos.y;
            } else {
                hoveredBody = getHoveredBody(pos);
            }
            canvas.style.cursor = hoveredBody ? 'pointer' : 'default';
            if (prefersReducedMotion) draw(performance.now());
        }

        function handleDown(e) {
            const pos = getPointerPos(e);
            isDragging = false;

            if (e.type === 'touchstart') {
                hoveredBody = getHoveredBody(pos, 1000);
            }

            if (hoveredBody) {
                heldBody = hoveredBody;
            }
        }

        function handleUp(e) {
            heldBody = null;
            if (e.type === 'touchend' || e.type === 'mouseleave') {
                hoveredBody = null;
                cursorPos.active = false;
            }
        }

        canvas.addEventListener('mousemove', handleMove);
        canvas.addEventListener('touchmove', handleMove);

        canvas.addEventListener('mousedown', handleDown);
        canvas.addEventListener('touchstart', handleDown);

        canvas.addEventListener('mouseup', handleUp);
        canvas.addEventListener('touchend', handleUp);
        canvas.addEventListener('mouseleave', handleUp);

        function triggerGatekeeper(expectedToken, onUnlock) {
            if (document.getElementById('canvas-gatekeeper-overlay')) return;

            const overlay = document.createElement('div');
            overlay.id = 'canvas-gatekeeper-overlay';
            overlay.style.cssText = `
                position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
                background: rgba(25, 25, 25, 0.45);
                backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
                z-index: 10000; display: flex; flex-direction: column;
                align-items: center; justify-content: center;
                font-family: var(--font-interface, sans-serif);
                transition: opacity 0.4s ease;
            `;

            const closeBtn = document.createElement('button');
            closeBtn.innerHTML = '<svg width="18" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>';
            closeBtn.style.cssText = `
                position: absolute; top: 30px; right: 30px;
                width: 40px; height: 40px; border-radius: 50%;
                background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.1);
                color: #b3b3b3; font-size: 1.2rem; cursor: pointer;
                display: flex; justify-content: center; align-items: center; transition: all 0.2s ease;
            `;
            closeBtn.onclick = () => {
                overlay.style.opacity = '0';
                setTimeout(() => overlay.remove(), 400);
            };

            const title = document.createElement('h2');
            title.innerText = "This folder is protected. Enter Access Token:";
            title.style.cssText = `
                margin: 0 0 24px 0; font-size: 1.3rem; font-weight: 600;
                color: #e8e8e8; text-align: center; padding: 0 20px;
                text-shadow: 0 2px 10px rgba(0,0,0,0.5);
            `;

            const inputWrapper = document.createElement('div');
            inputWrapper.style.cssText = "position: relative; width: 80%; max-width: 340px;";

            const input = document.createElement('input');
            input.type = "password";
            input.placeholder = "Enter Access Token...";
            input.style.cssText = `
                width: 100%; box-sizing: border-box;
                background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.2);
                padding: 16px 20px; border-radius: 12px; color: white; font-size: 1.05rem;
                text-align: center; outline: none; letter-spacing: 2px;
                box-shadow: 0 8px 32px rgba(0,0,0,0.3); transition: all 0.3s ease;
            `;

            input.addEventListener('focus', () => {
                input.style.borderColor = "var(--interactive-accent, #8b6ce3)";
                input.style.boxShadow = "0 0 0 3px rgba(139, 108, 227, 0.3)";
            });

            input.addEventListener('blur', () => {
                input.style.borderColor = "rgba(255, 255, 255, 0.2)";
                input.style.boxShadow = "0 8px 32px rgba(0,0,0,0.3)";
            });

            input.addEventListener('input', (e) => {
                if (e.target.value === expectedToken) {
                    input.style.borderColor = "#4ade80";
                    input.style.color = "#4ade80";
                    input.style.textShadow = "0 0 12px rgba(74, 222, 128, 0.5)";
                    input.style.boxShadow = "0 0 0 3px rgba(74, 222, 128, 0.3)";
                    input.disabled = true;

                    setTimeout(() => {
                        overlay.style.opacity = '0';
                        setTimeout(() => {
                            overlay.remove();
                            if (typeof onUnlock === 'function') onUnlock();
                        }, 400);
                    }, 500);
                }
            });

            inputWrapper.appendChild(input);
            overlay.appendChild(closeBtn);
            overlay.appendChild(title);
            overlay.appendChild(inputWrapper);
            document.body.appendChild(overlay);

            setTimeout(() => input.focus(), 150);
        }

        canvas.addEventListener('click', (e) => {
            if (isDragging) return;
            const pos = getPointerPos(e);
            const selectedBody = getHoveredBody(pos, 1000);

            if (selectedBody && selectedBody.url) {
                if (selectedBody.isLocked) {
                    const sessionKey = 'vault_unlocked_' + selectedBody.id;
                    if (sessionStorage.getItem(sessionKey) === 'true') {
                        window.location.href = selectedBody.url;
                    } else {
                        triggerGatekeeper(selectedBody.expectedToken, () => {
                            sessionStorage.setItem(sessionKey, 'true');
                            window.location.href = selectedBody.url;
                        });
                    }
                } else {
                    window.location.href = selectedBody.url;
                }
            }
        });

        if (typeof reducedMotionMQ.addEventListener === 'function') {
            reducedMotionMQ.addEventListener('change', (ev) => {
                prefersReducedMotion = Boolean(ev.matches);
                draw(performance.now());
            });
        }
        window.addEventListener('resize', () => {
            if (prefersReducedMotion) draw(performance.now());
        });

        // Start solar-system loop (single static frame if prefers-reduced-motion is enabled)
        draw();
      });
    </script>
  </body>
</html>'''

html_content = html_template.replace('__BODIES_JSON__', bodies_json)
with open(out_path, 'w', encoding='utf-8') as fh:
    fh.write(html_content)

print(f"Generated {out_path} with {len(planet_entries)} orbiting planet(s)" + (" and Hub bound to Sun." if root_url else "."))
