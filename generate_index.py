#!/usr/bin/env python3
"""
Platform-Independent Obsidian Digital Garden Index Generator
------------------------------------------------------------
Scans site folders inside the configured 'note-res' vault directory,
provisions viewer index.html files, updates vault-index.json with rich
Wikilink lookup maps, and generates the BBA Study resource landing page.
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

# First pass: identify planet folders
for item in manifest:
    if item['type'] == 'folder' and '/' not in item['originalPath']:
        p_slug = item['slugPath']
        if p_slug not in planet_stats:
            planet_stats[p_slug] = {'sub_folders': 0, 'md_files': 0, 'has_home': False, 'originalName': item['originalName']}
            discovered_folders.append(p_slug)

for item in manifest:
    p_slug = item['planetSlug']
    if p_slug not in planet_stats:
        # Fallback if the folder wasn't in the root of any vault
        planet_stats[p_slug] = {'sub_folders': 0, 'md_files': 0, 'has_home': False, 'originalName': p_slug.replace('-', ' ').title()}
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
        t_content = re.sub(r'<a href="\.\./"', f'<a href="{rel_to_root}"', t_content)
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

# Generate landing cards and folder metadata in a predictable order.
# Preferred display order puts the public index and current semester first.
preferred_order = {'hub': 0, '6th-semester': 1, '5th-semester': 2, '4th-semester': 3}
entries = [
    entry for entry in entries
    if os.path.isdir(os.path.join(source_dir, vault_container, entry[0]))
]
entries.sort(key=lambda e: preferred_order.get(e[0], 99))

nodes_data = [{"id": "root", "label": "Shared Vault", "url": None, "isRoot": True, "moons": 0, "status": "normal"}]
for name, rel_url, sub_count in entries:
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
    status = "locked" if is_locked else ("normal" if has_home else "fallback")
    node_obj = {
        "id": name, 
        "label": label, 
        "url": rel_url, 
        "isRoot": False,
        "moons": sub_count,
        "status": status,
        "hasHome": has_home,
        "isLocked": is_locked
    }
    if is_locked:
        node_obj["expectedToken"] = locked_sections[name]
    nodes_data.append(node_obj)

# Render the semantic landing page from the same discovered folder list as the viewer indexes.
landing_details = {
    'hub': {
        'status': 'Start here',
        'title': 'Reference index',
        'description': 'A course-by-course directory of public syllabi, syllabus maps, and past-year questions.',
        'action': 'Open the reference index'
    },
    '6th-semester': {
        'status': 'Current semester',
        'title': '6th Semester',
        'description': 'Syllabus and course references for ACC 306–310, with materials added as they become available.',
        'action': 'Open current semester'
    },
    '5th-semester': {
        'status': 'Semester archive',
        'title': '5th Semester',
        'description': 'Syllabi, study maps, chapter questions, and raw papers for ACC 301–305.',
        'action': 'Browse 5th semester'
    },
    '4th-semester': {
        'status': 'Semester archive',
        'title': '4th Semester',
        'description': 'Course references and past-year questions for BCC 206–210.',
        'action': 'Browse 4th semester'
    }
}
landing_cards = []
landing_urls = {}
for node in nodes_data:
    if node.get('isRoot') or node.get('isLocked') or not node.get('url'):
        continue
    node_id = node.get('id', '')
    url = node['url']
    landing_urls[node_id] = url
    details = landing_details.get(node_id, {
        'status': 'Course resources',
        'title': node.get('label', 'Study resources'),
        'description': 'Browse the published course references in this section.',
        'action': f"Open {node.get('label', 'section')}"
    })
    landing_cards.append(
        '        <a class="library-card" href="{href}" aria-label="{action}: {title}">\n'
        '          <span class="card-status">{status}</span>\n'
        '          <h3>{title}</h3>\n'
        '          <p>{description}</p>\n'
        '          <span class="card-link">{action}<svg class="card-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"></path><path d="m13 6 6 6-6 6"></path></svg></span>\n'
        '        </a>'.format(
            href=html.escape(url, quote=True),
            title=html.escape(details['title']),
            status=html.escape(details['status']),
            description=html.escape(details['description']),
            action=html.escape(details['action'])
        )
    )

landing_template_path = os.path.join(source_dir, 'site-lib', 'html', 'landing.html')
with open(landing_template_path, 'r', encoding='utf-8') as template_file:
    html_content = template_file.read()
hub_url = landing_urls.get('hub', './')
active_url = landing_urls.get('6th-semester', hub_url)
html_content = html_content.replace('__LANDING_CARDS__', '\n'.join(landing_cards))
html_content = html_content.replace('__HUB_URL__', html.escape(hub_url, quote=True))
html_content = html_content.replace('__ACTIVE_URL__', html.escape(active_url, quote=True))

with open(out_path, 'w', encoding='utf-8') as fh:
    fh.write(html_content)

print(f"Generated {out_path} with {len(entries)} workspace folders.")
