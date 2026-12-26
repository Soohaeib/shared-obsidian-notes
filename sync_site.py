#!/usr/bin/env python3
"""
Platform-Independent Obsidian Digital Garden Workspace Sync
---------------------------------------------------------
Two-Pass Sync with Source of Truth Manifest Architecture.
- Pass 1: Scan vaults, resolve slugs/collisions, and build a manifest.
- Pass 2: Physically sync files based on the manifest.
"""

import os
import json
import re
import html
import shutil
from pathlib import Path

def slugify(text: str, is_file=False) -> str:
    """Bulletproof slugification that handles ampersands, underscores, and preserves extensions."""
    text = html.unescape(text)
    text = text.replace('&', ' and ')
    
    if is_file and '.' in text:
        base, ext = text.rsplit('.', 1)
        base = base.lower().strip()
        base = re.sub(r'[\s_]+', '-', base)
        base = re.sub(r'[^a-z0-9-]', '', base)
        base = re.sub(r'-+', '-', base).strip('-')
        return f"{base}.{ext.lower()}"
    else:
        text = text.lower().strip()
        text = re.sub(r'[\s_]+', '-', text)
        text = re.sub(r'[^a-z0-9-]', '', text)
        text = re.sub(r'-+', '-', text)
        return text.strip('-')

SOLUTION_FOLDER_NAMES = {'solutions', 'solution'}
SOLUTION_WIKILINK_RE = re.compile(r'(!?)\[\[([^\]\n]*solution[^\]\n]*)\]\]', re.IGNORECASE)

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

def opening_fence(line: str):
    """Return a CommonMark fenced-code opener as (character, length), or None."""
    body = line.rstrip("\r\n")
    match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", body)
    if not match:
        return None
    markers, info = match.groups()
    if markers[0] == "`" and "`" in info:
        return None
    return markers[0], len(markers)


def closes_fence(line: str, fence):
    """Match a closing fence by character and minimum delimiter length."""
    body = line.rstrip("\r\n")
    character, length = fence
    return re.fullmatch(rf" {{0,3}}{re.escape(character)}{{{length},}}[ \t]*", body) is not None


def strip_solution_wikilinks(content: str):
    """Strip solution wikilinks outside CommonMark fenced and inline code."""
    removed = []
    code_tokens = {}
    token_idx = 0

    def stash(value):
        nonlocal token_idx
        key = f"\x00CODE_{token_idx}\x00"
        token_idx += 1
        code_tokens[key] = value
        return key

    # Mask whole fenced blocks, accepting longer valid closing fences.
    masked_parts = []
    fence = None
    fenced_lines = []
    for line in content.splitlines(keepends=True):
        if fence is None:
            opener = opening_fence(line)
            if opener is None:
                masked_parts.append(line)
            else:
                fence = opener
                fenced_lines = [line]
        else:
            fenced_lines.append(line)
            if closes_fence(line, fence):
                masked_parts.append(stash("".join(fenced_lines)))
                fence = None
                fenced_lines = []

    if fence is not None:
        masked_parts.append(stash("".join(fenced_lines)))
    masked = "".join(masked_parts)

    # Keep inline code intact too.
    masked = re.sub(r"`[^`\n]+`", lambda m: stash(m.group(0)), masked)

    def replace_link(m):
        is_embed = m.group(1) == "!"
        inner = m.group(2)
        target, sep, alias = inner.partition("|")
        removed.append(m.group(0))
        if is_embed:
            return ""
        return alias.strip() if (sep and alias.strip()) else "[Solution omitted]"

    sanitized = SOLUTION_WIKILINK_RE.sub(replace_link, masked)
    for key, value in code_tokens.items():
        sanitized = sanitized.replace(key, value)
    return sanitized, removed

def extract_metadata(file_path):
    """Extracts strict opt-in publish status and basic metadata from YAML frontmatter."""
    is_home = False
    publish = False
    publish_state = 'missing'
    title = ""
    if not str(file_path).endswith('.md'):
        return True, is_home, title, 'asset'

    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(8192)
            if content.startswith('---'):
                fm_end = content.find('\n---', 3)
                if fm_end != -1:
                    frontmatter = content[3:fm_end]
                    # Strict opt-in: require explicit publish: true
                    if re.search(r'^\s*publish\s*:\s*(?:true|"true"|\'true\')\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        publish = True
                        publish_state = 'true'
                    elif re.search(r'^\s*publish\s*:\s*(?:false|"false"|\'false\')\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        publish = False
                        publish_state = 'false'
                    # Home detection
                    if re.search(r'^\s*permalink\s*:\s*["\']?/(?:index\.md)?["\']?\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        is_home = True
                    if re.search(r'^\s*(?:home|entry|isHome)\s*:\s*(?:true|"true")\s*$', frontmatter, re.IGNORECASE | re.MULTILINE):
                        is_home = True
                    title_match = re.search(r'^\s*title\s*:\s*["\']?([^"\n\r\']+)', frontmatter, re.IGNORECASE | re.MULTILINE)
                    if title_match:
                        title = title_match.group(1).strip()
    except Exception:
        pass
    return publish, is_home, title, publish_state

def sync_vault():
    source_dir = os.path.abspath('.')
    loc_file = os.path.join(source_dir, 'locations.json')

    try:
        with open(loc_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
    except Exception as e:
        print(f"[!] Error loading locations.json: {e}")
        return

    target_dir = os.path.join(source_dir, config.get('targetVaultDirectory', 'note-res'))
    source_paths = [os.path.abspath(os.path.expanduser(p)) for p in config.get('sourceVaultPaths', [])]

    # DEV FALLBACK for AI Studio environment (non-destructive)
    is_fallback = False
    if not any(os.path.exists(p) for p in source_paths):
        print("[!] Dev Mode: Source vaults not found. Building manifest from existing note-res (non-destructive).")
        source_paths = [target_dir]
        is_fallback = True

    raw_exclusions = config.get('vaultExclusionPaths', config.get('sourceExclusionPaths', []))
    parsed_exclusions = []
    for excl in raw_exclusions:
        if not excl or not str(excl).strip():
            continue
        clean = str(excl).strip().replace('\\', '/')
        rel_clean = clean.lstrip('/')
        parsed_exclusions.append({
            'raw': clean,
            'rel': rel_clean.lower(),
            'slug': slugify(rel_clean, False) if '/' not in rel_clean else '/'.join([slugify(s, False) for s in rel_clean.split('/') if s]),
            'abs': os.path.abspath(os.path.expanduser(clean)) if (clean.startswith('~') or (os.path.isabs(clean) and not clean.startswith('/' + rel_clean))) else None
        })

    excluded_files = set(config.get('excludedFiles', []))
    excluded_folders = set(config.get('excludedFolders', ['.git', '.github', '.obsidian', '.trash', 'node_modules', 'guide', 'Solutions', 'solutions']))
    excluded_folders_low = {f.lower() for f in excluded_folders}
    excluded_patterns = [re.compile(p, re.IGNORECASE) for p in config.get('excludedPatterns', [])]

    def is_excluded(full_path, src_vault=""):
        p = Path(full_path)
        if any(part in excluded_folders or part.lower() in excluded_folders_low for part in p.parts):
            return True
        if any(part.startswith('.') for part in p.parts if part not in ['.', '..']):
            return True
        if any(pat.match(p.name) for pat in excluded_patterns):
            return True

        norm_full = os.path.abspath(full_path).replace('\\', '/').rstrip('/')
        norm_full_low = norm_full.lower()

        rel_path_low = ""
        rel_slug = ""
        base_for_rel = src_vault or target_dir
        if base_for_rel:
            try:
                rel = os.path.relpath(full_path, base_for_rel).replace('\\', '/').strip('/')
                if rel != '.' and not rel.startswith('..'):
                    rel_path_low = rel.lower()
                    rel_slug = '/'.join([slugify(s, False) for s in rel.split('/') if s])
                    if is_solution_path(rel):
                        return True
            except Exception:
                pass

        for ex in parsed_exclusions:
            # Absolute path match
            if ex['abs'] and norm_full.startswith(ex['abs']):
                return True
            # Relative path match from source vault
            if rel_path_low:
                if rel_path_low == ex['rel'] or rel_path_low.startswith(ex['rel'] + '/'):
                    return True
                if ex['slug'] and (rel_slug == ex['slug'] or rel_slug.startswith(ex['slug'] + '/')):
                    return True
            # Substring path component match
            ex_rel = ex['rel']
            if f"/{ex_rel}/" in f"/{norm_full_low}/" or norm_full_low.endswith(f"/{ex_rel}"):
                return True
            if ex['slug']:
                ex_slug = ex['slug']
                if f"/{ex_slug}/" in f"/{norm_full_low}/" or norm_full_low.endswith(f"/{ex_slug}"):
                    return True

        return False

    manifest = []
    skipped_missing_publish = []
    skipped_explicit_false = []
    blocked_solutions = []

    print("[*] Pass 1: Scanning vaults and building manifest (strict opt-in publish: true)...")

    for src_vault in source_paths:
        if not os.path.exists(src_vault): continue

        for root, dirs, files in os.walk(src_vault):
            if is_excluded(root, src_vault):
                if is_solution_path(root):
                    blocked_solutions.append(os.path.relpath(root, src_vault).replace(os.sep, '/'))
                dirs[:] = []
                continue

            # Record blocked solution directories before pruning traversal
            next_dirs = []
            for d in dirs:
                d_path = os.path.join(root, d)
                if is_excluded(d_path, src_vault):
                    if is_solution_path(os.path.relpath(d_path, src_vault)):
                        blocked_solutions.append(os.path.relpath(d_path, src_vault).replace(os.sep, '/') + '/')
                    continue
                next_dirs.append(d)
            dirs[:] = next_dirs

            # Process Folders for Manifest
            rel_folder = os.path.relpath(root, src_vault)
            if rel_folder != '.':
                parts = rel_folder.split(os.sep)
                slug_parts = [slugify(p, False) for p in parts]
                slug_path = "/".join(slug_parts)
                planet_slug = slug_parts[0]

                manifest.append({
                    "type": "folder",
                    "originalName": parts[-1],
                    "originalPath": rel_folder.replace(os.sep, "/"),
                    "slugPath": slug_path,
                    "planetSlug": planet_slug
                })

            # Process Files
            for file in files:
                if file.startswith('.') or file in excluded_files:
                    continue

                src_file = os.path.join(root, file)
                rel_file = os.path.relpath(src_file, src_vault).replace(os.sep, "/")

                if file.endswith('.md') and '/' not in rel_file:
                    print(f"[!] WARNING: Skipping root-level Markdown file '{rel_file}'. Place it inside a subfolder such as 'Hub/' so it belongs to a planet.")
                    continue

                if is_solution_path(rel_file):
                    blocked_solutions.append(rel_file)
                    continue
                if any(pat.match(file) for pat in excluded_patterns):
                    continue
                if is_fallback and file.lower() == 'index.html' and rel_file.count('/') == 1:
                    # Generated semester viewer entrypoint, not a vault asset
                    continue

                publish, is_home, title, publish_state = extract_metadata(src_file)

                if file.endswith('.md') and not publish:
                    if publish_state == 'missing':
                        skipped_missing_publish.append(rel_file)
                    else:
                        skipped_explicit_false.append(rel_file)
                    continue

                parts = rel_file.split('/')

                slug_parts = []
                for i, part in enumerate(parts):
                    is_file_part = (i == len(parts) - 1)
                    slug_parts.append(slugify(part, is_file_part))

                slug_path = "/".join(slug_parts)

                # Collision safety check
                dest_abs = os.path.join(target_dir, *slug_parts)
                if os.path.exists(dest_abs) and os.path.isdir(dest_abs):
                    base, ext = os.path.splitext(slug_parts[-1])
                    slug_parts[-1] = f"{base}-1{ext}"
                    slug_path = "/".join(slug_parts)

                planet_slug = slug_parts[0]

                manifest.append({
                    "type": "file",
                    "originalName": file.rsplit('.', 1)[0] if file.endswith('.md') else file,
                    "originalPath": rel_file,
                    "slugPath": slug_path,
                    "planetSlug": planet_slug,
                    "isHome": is_home,
                    "title": title,
                    "isMarkdown": file.endswith('.md'),
                    "fullSrcPath": src_file
                })

    # Print clear migration warnings before copying/pruning
    if blocked_solutions:
        print(f"[!] Blocked {len(blocked_solutions)} Solution folder/file path(s):")
        for bp in sorted(set(blocked_solutions)):
            print(f"    - [BLOCKED] {bp}")

    if skipped_missing_publish:
        print(f"[!] WARNING: Skipped {len(skipped_missing_publish)} Markdown file(s) missing 'publish: true' in frontmatter:")
        for sp in sorted(skipped_missing_publish):
            print(f"    - [MISSING publish: true] {sp}")

    if skipped_explicit_false:
        print(f"[*] Skipped {len(skipped_explicit_false)} Markdown file(s) marked 'publish: false'.")

    # Only keep folder entries that contain at least one published file
    active_folders = set()
    for item in manifest:
        if item['type'] == 'file':
            parts = item['slugPath'].split('/')[:-1]
            for i in range(1, len(parts) + 1):
                active_folders.add('/'.join(parts[:i]))
    manifest = [item for item in manifest if item['type'] == 'file' or item['slugPath'] in active_folders]

    print(f"[*] Pass 2: Syncing {len(manifest)} items to {target_dir}...")

    os.makedirs(target_dir, exist_ok=True)

    copied_md = 0
    copied_assets = 0
    stripped_links_total = 0

    for item in manifest:
        dest_path = os.path.join(target_dir, *item['slugPath'].split('/'))

        if item['type'] == 'folder':
            os.makedirs(dest_path, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            is_same_file = os.path.abspath(item['fullSrcPath']) == os.path.abspath(dest_path)
            if item['isMarkdown']:
                try:
                    with open(item['fullSrcPath'], 'r', encoding='utf-8') as src_f:
                        raw_content = src_f.read()
                    sanitized, removed_links = strip_solution_wikilinks(raw_content)
                    if removed_links:
                        stripped_links_total += len(removed_links)
                        print(f"[!] Blocked {len(removed_links)} solution wikilink(s) in {item['originalPath']}: {', '.join(removed_links)}")
                    if not is_same_file:
                        if removed_links:
                            with open(dest_path, 'w', encoding='utf-8') as dst_f:
                                dst_f.write(sanitized)
                        else:
                            shutil.copy2(item['fullSrcPath'], dest_path)
                except Exception as e:
                    print(f"[!] Error syncing {item['originalPath']}: {e}")
                    if not is_same_file:
                        shutil.copy2(item['fullSrcPath'], dest_path)
                copied_md += 1
            else:
                if not is_same_file:
                    shutil.copy2(item['fullSrcPath'], dest_path)
                copied_assets += 1

    # Recursive pruning of stale / excluded / unpublished files in target_dir
    if not is_fallback and os.path.exists(target_dir):
        allowed_files = {item['slugPath'].replace('\\', '/') for item in manifest if item['type'] == 'file'}
        allowed_planets = {item['planetSlug'] for item in manifest if item['type'] == 'file'}
        pruned_files = 0
        pruned_dirs = 0

        for root, dirs, files in os.walk(target_dir, topdown=False):
            for fname in files:
                abs_f = os.path.join(root, fname)
                rel_f = os.path.relpath(abs_f, target_dir).replace(os.sep, '/')
                # Keep generated planet viewer index.html files for active planets
                parts = rel_f.split('/')
                if len(parts) == 2 and parts[1].lower() == 'index.html' and parts[0] in allowed_planets:
                    continue
                if rel_f not in allowed_files or is_solution_path(rel_f):
                    try:
                        os.remove(abs_f)
                        pruned_files += 1
                    except Exception:
                        pass

            for dname in dirs:
                abs_d = os.path.join(root, dname)
                rel_d = os.path.relpath(abs_d, target_dir).replace(os.sep, '/')
                if is_solution_path(rel_d):
                    shutil.rmtree(abs_d, ignore_errors=True)
                    pruned_dirs += 1
                elif not os.listdir(abs_d):
                    try:
                        os.rmdir(abs_d)
                        pruned_dirs += 1
                    except Exception:
                        pass

        if pruned_files or pruned_dirs:
            print(f"[*] Recursively pruned {pruned_files} stale/blocked file(s) and {pruned_dirs} folder(s) from {target_dir}.")
    elif is_fallback:
        print("[*] Dev fallback mode: skipping destructive file deletion inside note-res/. Blocked/unpublished files remain excluded from the manifest and discovery API.")

    # Save manifest
    lib_dir = os.path.join(source_dir, 'site-lib')
    os.makedirs(lib_dir, exist_ok=True)
    manifest_out = os.path.join(lib_dir, 'vault-manifest.json')

    # Clean up internal paths before saving
    for item in manifest:
        if 'fullSrcPath' in item: del item['fullSrcPath']

    with open(manifest_out, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, indent=2)

    print(f"[v] Sync Complete: {copied_md} notes, {copied_assets} assets, {stripped_links_total} solution wikilinks blocked. Manifest saved to {manifest_out}")

    # Pass 3: Automatically invoke generate_index.py to rebuild landing page and viewers
    gen_script = os.path.join(source_dir, 'generate_index.py')
    if os.path.exists(gen_script):
        print("[*] Pass 3: Generating folder viewers and BBA Study library home page...")
        import subprocess
        try:
            subprocess.run([sys.executable, gen_script], check=True)
        except Exception as e:
            print(f"[!] Notice: generate_index.py execution error: {e}")

if __name__ == '__main__':
    import sys
    sync_vault()
