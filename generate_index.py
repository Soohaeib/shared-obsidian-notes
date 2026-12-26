#!/usr/bin/env python3
"""
Platform-Independent Obsidian Digital Garden Index Generator
------------------------------------------------------------
Scans site folders inside the configured 'note-res' vault directory,
provisions viewer index.html files, updates vault-index.json with rich
Wikilink lookup maps, and generates the cosmic nebula landing page.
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

def extract_note_metadata(file_path):
    """Extract YAML title, is_home flag (from permalink or home property), or H1."""
    stem = Path(file_path).stem
    title = stem
    is_home = False
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(8192)
            if content.startswith('---'):
                fm_end = content.find('\n---', 3)
                if fm_end != -1:
                    frontmatter = content[3:fm_end]
                    # Detect permalink: /index.md or home: true
                    if re.search(r'^\s*permalink\s*:\s*["\']?/(?:index\.md)?["\']?\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        is_home = True
                    if re.search(r'^\s*(?:home|entry|isHome)\s*:\s*(?:true|"true")\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        is_home = True
                    if re.search(r'^\s*permalink\s*:\s*["\']?/(?:index)?["\']?\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        is_home = True

                    title_match = re.search(r'^\s*title\s*:\s*["\']?([^"\n\r\']+)', frontmatter, re.IGNORECASE | re.MULTILINE)
                    if title_match and title_match.group(1).strip():
                        return title_match.group(1).strip(), is_home

            h1_match = re.search(r'^\s*#\s+([^\n\r]+)', content, re.MULTILINE)
            if h1_match and h1_match.group(1).strip():
                title = h1_match.group(1).strip()
    except Exception:
        pass
    return title, is_home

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
        t_content = re.sub(r'<title>.*?</title>', f'<title>{folder_title} — Shared Notes</title>', t_content, flags=re.IGNORECASE)
        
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

# Generate Node Data for the Graph Physics Engine
# Preferred display order: ai-comprehension, 5th-semester, 4th-semester
preferred_order = {'ai-comprehension': 1, '5th-semester': 2, '4th-semester': 3}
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

nodes_json = json.dumps(nodes_data)

html_template = r'''<!DOCTYPE html>
<html lang="en" class="theme-dark">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=0" />
    <meta name="description" content="Public collection of shared notes, ideas, and coursework digital garden." />
    <title>Shared Obsidian Notes</title>
    <link rel="icon" href="./site-lib/media/favicon.png" />
    
    <!-- Fetching native Obsidian CSS to sync themes natively -->
    <link rel="stylesheet" href="./site-lib/styles/theme.css" />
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
      <h1>Shared Obsidian Notes</h1>
      <p>Digital Garden</p>
    </div>

    <!-- Floating Search & Info Interactions -->
    <button class="search-btn" id="search-btn" aria-label="Search Vault Notes (Ctrl+K)" title="Search Notes (Ctrl+K)">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="8"></circle>
        <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
      </svg>
    </button>
    <button class="info-btn" id="info-btn" aria-label="Vault Information" title="About Vault">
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
      <h2>About this Shared Vault</h2>
      <div class="badge">Digital Garden 🌱</div>
      <p>This is my <b>Digital Garden</b>—a public collection of my notes, ideas, and coursework.</p>
      <p>Unlike a blog, things here aren't always finished. Notes will grow, change, and interlink over time. Thank you for your patience!</p>
      <p style="color: var(--text-faint, #666666); font-size: var(--font-smallest, 0.8rem); margin-top: 24px;">
        <em>How to navigate: Click or tap the floating nodes to dive into a specific topic or semester.</em>
      </p>
    </div>

    <div id="search-modal" class="view-modal-overlay" onclick="if(event.target === this) window.closeLandingSearchModal();" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); z-index: 1000; display: none; align-items: flex-start; justify-content: center; padding-top: 10vh; backdrop-filter: blur(4px);">
      <div class="search-palette" style="width: 90%; max-width: 600px; background: var(--background-primary); border-radius: 12px; border: 1px solid var(--background-modifier-border); box-shadow: 0 24px 48px rgba(0,0,0,0.4); overflow: hidden; display: flex; flex-direction: column;">
        <div class="search-input-wrapper" style="padding: 16px; border-bottom: 1px solid var(--background-modifier-border); display: flex; align-items: center; gap: 12px;">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color: var(--text-muted);"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
          <input id="search-modal-input" class="search-palette-input" type="text" placeholder="Search notes..." autocomplete="off" style="flex: 1; background: transparent; border: none; color: var(--text-normal); font-size: 1.1rem; outline: none;" />
          <select id="search-scope" class="search-scope-select" style="background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); color: var(--text-muted); border-radius: 4px; font-size: 0.75rem; padding: 2px 8px; cursor: pointer; outline: none;">
            <option value="global" selected>Entire Vault</option>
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

        // --- 2. GRAPH PHYSICS & RENDERING ---
        const canvas = document.getElementById('graph-canvas');
        const ctx = canvas.getContext('2d');
        
        const rawNodes = __NODES_JSON__;
        
        let width, height;
        function resize() {
            width = window.innerWidth;
            height = window.innerHeight;
            canvas.width = width * window.devicePixelRatio;
            canvas.height = height * window.devicePixelRatio;
            ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
        }
        window.addEventListener('resize', resize);
        resize();

        // Build Graph Data
        const nodes = rawNodes.map(n => ({
            ...n,
            x: Math.random() * width,
            y: Math.random() * height,
            vx: 0, vy: 0
        }));
        
        const rootNode = nodes.find(n => n.isRoot);
        const edges = nodes.filter(n => !n.isRoot).map(n => ({
            source: rootNode, target: n
        }));

        // Dynamic CSS Color Extraction
        function getCSSColor(varName, fallback) {
            const val = getComputedStyle(document.body).getPropertyValue(varName).trim();
            return val ? val : fallback;
        }

        // Physics Constants
        const REPULSION = 4000;
        const SPRING_LEN = Math.min(width, height) * 0.25;
        const SPRING_K = 0.03;
        const DAMPING = 0.85;
        const CENTER_GRAVITY = 0.02;

        let hoveredNode = null;
        let draggedNode = null;
        let isDragging = false; 
        let time = 0; 
        let lastFrameTime = performance.now();
        const frameInterval = 1000 / 60;

        // Background stardust particles
        const stardust = Array.from({ length: 45 }, () => ({
            x: Math.random() * width,
            y: Math.random() * height,
            radius: Math.random() * 1.2 + 0.4,
            speed: Math.random() * 0.2 + 0.05,
            opacity: Math.random() * 0.5 + 0.2
        }));

        function draw(now = performance.now()) {
            // Schedule single frame at the beginning of loop tick
            requestAnimationFrame(draw);

            // Pause CPU cycles when tab is hidden
            if (document.hidden) return;

            // Cap at 60 FPS cleanly to prevent layout thrashing
            const elapsed = now - lastFrameTime;
            if (elapsed < frameInterval) return;
            lastFrameTime = now - (elapsed % frameInterval);

            time += 0.015; 

            const cBg = getCSSColor('--background-primary', '#1e1e1e');
            const cNode = getCSSColor('--graph-node', '#a0a0a0');
            const cNodeHover = getCSSColor('--interactive-accent', '#8b6ce3');
            const cLine = getCSSColor('--graph-line', '#444444');
            const cText = getCSSColor('--graph-text', getCSSColor('--text-normal', '#ffffff'));
            const cTextMuted = getCSSColor('--text-muted', '#a0a0a0');
            const font = getCSSColor('--font-interface', 'sans-serif');

            ctx.clearRect(0, 0, width, height);

            // --- A. DYNAMIC BACKGROUND NEBULA & STARDUST ---
            ctx.save();
            
            const neb1X = width * 0.4 + Math.cos(time * 0.05) * (width * 0.2);
            const neb1Y = height * 0.5 + Math.sin(time * 0.07) * (height * 0.2);
            const rad1 = Math.max(width, height) * 0.5;
            const grad1 = ctx.createRadialGradient(neb1X, neb1Y, 0, neb1X, neb1Y, rad1);
            grad1.addColorStop(0, cNodeHover);
            grad1.addColorStop(1, 'transparent');
            ctx.fillStyle = grad1;
            ctx.globalAlpha = 0.04;
            ctx.beginPath(); ctx.arc(neb1X, neb1Y, rad1, 0, Math.PI * 2); ctx.fill();

            const cBlue = getCSSColor('--color-blue', '#027aff');
            const neb2X = width * 0.6 + Math.sin(time * 0.04) * (width * 0.2);
            const neb2Y = height * 0.6 + Math.cos(time * 0.06) * (height * 0.2);
            const rad2 = Math.max(width, height) * 0.55;
            const grad2 = ctx.createRadialGradient(neb2X, neb2Y, 0, neb2X, neb2Y, rad2);
            grad2.addColorStop(0, cBlue);
            grad2.addColorStop(1, 'transparent');
            ctx.fillStyle = grad2;
            ctx.globalAlpha = 0.03;
            ctx.beginPath(); ctx.arc(neb2X, neb2Y, rad2, 0, Math.PI * 2); ctx.fill();

            const cPurple = getCSSColor('--color-purple', '#a882ff');
            const neb3X = width * 0.5 + Math.cos(time * 0.03) * (width * 0.3);
            const neb3Y = height * 0.3 + Math.sin(time * 0.03) * (height * 0.3);
            const rad3 = Math.max(width, height) * 0.6;
            const grad3 = ctx.createRadialGradient(neb3X, neb3Y, 0, neb3X, neb3Y, rad3);
            grad3.addColorStop(0, cPurple);
            grad3.addColorStop(1, 'transparent');
            ctx.fillStyle = grad3;
            ctx.globalAlpha = 0.03;
            ctx.beginPath(); ctx.arc(neb3X, neb3Y, rad3, 0, Math.PI * 2); ctx.fill();
            
            // Cosmic stardust
            stardust.forEach(star => {
                star.y -= star.speed;
                if (star.y < 0) { star.y = height; star.x = Math.random() * width; }
                ctx.beginPath();
                ctx.arc(star.x, star.y, star.radius, 0, Math.PI * 2);
                ctx.fillStyle = '#ffffff';
                ctx.globalAlpha = star.opacity * (0.8 + Math.sin(time + star.x) * 0.2);
                ctx.fill();
            });

            ctx.restore();

            // --- B. CALCULATE FORCES ---
            nodes.forEach(n1 => {
                nodes.forEach(n2 => {
                    if (n1 === n2) return;
                    let dx = n2.x - n1.x;
                    let dy = n2.y - n1.y;
                    let dist = Math.sqrt(dx * dx + dy * dy) || 1;
                    if (dist < 300) {
                        let force = REPULSION / (dist * dist);
                        n1.vx -= (dx / dist) * force;
                        n1.vy -= (dy / dist) * force;
                    }
                });
            });

            edges.forEach(e => {
                let dx = e.target.x - e.source.x;
                let dy = e.target.y - e.source.y;
                let dist = Math.sqrt(dx * dx + dy * dy) || 1;
                let force = (dist - SPRING_LEN) * SPRING_K;
                e.source.vx += (dx / dist) * force;
                e.source.vy += (dy / dist) * force;
                e.target.vx -= (dx / dist) * force;
                e.target.vy -= (dy / dist) * force;
            });

            // Update Positions
            nodes.forEach(n => {
                if (n.isRoot) {
                    n.vx += ((width / 2) - n.x) * (CENTER_GRAVITY * 3);
                    n.vy += ((height / 2) - n.y) * (CENTER_GRAVITY * 3);
                } else {
                    n.vx += ((width / 2) - n.x) * CENTER_GRAVITY;
                    n.vy += ((height / 2) - n.y) * CENTER_GRAVITY;
                }

                n.vx *= DAMPING;
                n.vy *= DAMPING;

                if (draggedNode === n) {
                    n.vx = 0; n.vy = 0;
                } else {
                    n.x += n.vx;
                    n.y += n.vy;
                }
            });

            // Draw Edges
            ctx.lineWidth = 1.5;
            edges.forEach(e => {
                const isHovered = (hoveredNode === e.source || hoveredNode === e.target);
                ctx.strokeStyle = isHovered ? cNodeHover : cLine;
                ctx.globalAlpha = isHovered ? 0.8 : 0.5;
                ctx.beginPath();
                ctx.moveTo(e.source.x, e.source.y);
                ctx.lineTo(e.target.x, e.target.y);
                ctx.stroke();
            });
            ctx.globalAlpha = 1.0;

            // Draw Nodes, Moons, & Stellar Corona
            nodes.forEach(n => {
                const isHovered = (n === hoveredNode);
                const r = n.isRoot ? 11 : 6;

                // STAR CORONA
                if (n.isRoot) {
                    const starPulse = 1.0 + Math.sin(time * 2.5) * 0.08; 
                    ctx.save();
                    const starGrad = ctx.createRadialGradient(n.x, n.y, r, n.x, n.y, r * 4.5 * starPulse);
                    starGrad.addColorStop(0, cNodeHover);
                    starGrad.addColorStop(0.3, isHovered ? cText : cNodeHover);
                    starGrad.addColorStop(1, 'transparent');
                    
                    ctx.fillStyle = starGrad;
                    ctx.globalAlpha = isHovered ? 0.32 : 0.18; 
                    ctx.beginPath(); ctx.arc(n.x, n.y, r * 4.5 * starPulse, 0, Math.PI * 2); ctx.fill();
                    ctx.restore();
                }

                // MOONS & ORBIT RINGS
                if (!n.isRoot && n.moons > 0) {
                    const visibleMoons = Math.min(n.moons, 10);
                    const orbitRadius = r + 11;
                    const rotationDir = (n.id.charCodeAt(0) % 2 === 0) ? 1 : -1;

                    // Delicate orbital ring
                    ctx.save();
                    ctx.beginPath();
                    ctx.arc(n.x, n.y, orbitRadius, 0, Math.PI * 2);
                    ctx.strokeStyle = isHovered ? cNodeHover : cLine;
                    ctx.lineWidth = 0.75;
                    ctx.globalAlpha = isHovered ? 0.45 : 0.2;
                    ctx.stroke();
                    ctx.restore();

                    for (let m = 0; m < visibleMoons; m++) {
                        const baseAngle = (m / visibleMoons) * Math.PI * 2;
                        const animatedAngle = baseAngle + (time * rotationDir);
                        const mx = n.x + Math.cos(animatedAngle) * orbitRadius;
                        const my = n.y + Math.sin(animatedAngle) * orbitRadius;

                        ctx.beginPath();
                        ctx.arc(mx, my, 1.5, 0, Math.PI * 2);
                        ctx.fillStyle = isHovered ? cNodeHover : cNode;
                        ctx.globalAlpha = isHovered ? 1.0 : 0.6; 
                        ctx.fill();
                    }
                    ctx.globalAlpha = 1.0;
                }

                // Accent Glow Ring
                if (isHovered && !n.isRoot) {
                    ctx.beginPath();
                    ctx.arc(n.x, n.y, r + 4, 0, Math.PI * 2);
                    ctx.fillStyle = cBg;
                    ctx.fill();
                    ctx.lineWidth = 2;
                    ctx.strokeStyle = cText;
                    ctx.stroke();
                }

                // Node Body
                ctx.beginPath();
                ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
                let nodeColor = cNode;
                if (n.status === 'locked') {
                    nodeColor = '#b48ead';
                } else if (n.status === 'fallback') {
                    nodeColor = '#ebcb8b';
                } else if (n.isRoot) {
                    nodeColor = cNodeHover;
                }
                ctx.fillStyle = isHovered ? cNodeHover : nodeColor;
                ctx.fill();

                // Node Text
                ctx.font = `${n.isRoot ? 'bold 16px' : '14px'} ${font}`;
                ctx.textAlign = 'center';
                ctx.textBaseline = 'top';
                ctx.fillStyle = isHovered ? cText : (n.isRoot ? cText : cTextMuted);
                ctx.fillText(n.label, n.x, n.y + r + 8);
            });
        }

        // --- Interaction Events (Touch precision & dragging) ---
        function getMousePos(e) {
            const rect = canvas.getBoundingClientRect();
            const touch = e.touches && e.touches.length > 0 ? e.touches[0] : (e.changedTouches ? e.changedTouches[0] : null);
            const clientX = touch ? touch.clientX : e.clientX;
            const clientY = touch ? touch.clientY : e.clientY;
            return {
                x: clientX - rect.left,
                y: clientY - rect.top
            };
        }

        function getHoveredNode(pos, hitRadius = 600) {
            let found = null;
            nodes.forEach(n => {
                const dx = n.x - pos.x;
                const dy = n.y - pos.y;
                if (dx * dx + dy * dy < hitRadius) { 
                    found = n;
                }
            });
            return found;
        }

        function handleMove(e) {
            const pos = getMousePos(e);
            
            if (draggedNode) {
                isDragging = true;
                draggedNode.x = pos.x;
                draggedNode.y = pos.y;
            } else {
                hoveredNode = getHoveredNode(pos);
            }
            canvas.style.cursor = hoveredNode ? 'pointer' : 'default';
        }

        function handleDown(e) {
            const pos = getMousePos(e);
            isDragging = false; 

            if (e.type === 'touchstart') {
                hoveredNode = getHoveredNode(pos, 1000);
            }

            if (hoveredNode) {
                draggedNode = hoveredNode;
            }
        }

        function handleUp(e) { 
            draggedNode = null; 
            if (e.type === 'touchend') {
                hoveredNode = null;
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
            const pos = getMousePos(e);
            const clickedNode = getHoveredNode(pos, 1000);

            if (clickedNode && !clickedNode.isRoot && clickedNode.url) {
                if (clickedNode.isLocked) {
                    const sessionKey = 'vault_unlocked_' + clickedNode.id;
                    if (sessionStorage.getItem(sessionKey) === 'true') {
                        window.location.href = clickedNode.url;
                    } else {
                        triggerGatekeeper(clickedNode.expectedToken, () => {
                            sessionStorage.setItem(sessionKey, 'true');
                            window.location.href = clickedNode.url;
                        });
                    }
                } else {
                    window.location.href = clickedNode.url;
                }
            }
        });

        // Start physics loop
        draw();
      });
    </script>
  </body>
</html>'''

html_content = html_template.replace('__NODES_JSON__', nodes_json)

with open(out_path, 'w', encoding='utf-8') as fh:
    fh.write(html_content)

print(f"Generated {out_path} with {len(entries)} workspace folders.")
