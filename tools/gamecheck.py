#!/usr/bin/env python3
"""Check a folder of original Cities: Skylines II files against the active game manifest, and save a verified copy.

  gamecheck.py verify <game folder> [--quick]
  gamecheck.py import <game folder> <store folder>

The game folder is the one that holds Cities2_Data (Steam: steamapps/common/Cities Skylines II).
A local manifest (game-manifest.local.tsv, made by tools/refresh-manifest.py) is used when it exists.
Only Cities2_Data is read (without its Windows plugins). Folders with Steam-emulator files are refused:
the kit is for copies downloaded from Steam by their owner.
"base" files are required. Each DLC/content pack (Cities2_Data/Content/<pack>) is optional, but if
its folder exists every file in it must match. Nothing is ever written into the game folder.
"""
import hashlib, os, re, shutil, sys, json, time
from concurrent.futures import ThreadPoolExecutor

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_MANIFEST = os.path.join(KIT, 'game-manifest.local.tsv')   # made by tools/refresh-manifest.py
MANIFEST = (os.environ.get('CS2KIT_MANIFEST')
            or (LOCAL_MANIFEST if os.path.isfile(LOCAL_MANIFEST)
                else os.path.join(KIT, 'game-manifest.tsv')))
STAMP = '.cs2-mac-kit-verified.json'


def load_manifest(path=None):
    path = path or MANIFEST
    rows, version = [], 'unknown'
    for line in open(path, encoding='utf-8'):
        if line.startswith('#'):
            m = re.search(r'Cities: Skylines II (\S+)', line)
            if m:
                version = m.group(1).strip(',();')
            continue
        if not line.strip():
            continue
        h, size, group, path = line.rstrip('\n').split('\t', 3)
        rows.append((path, h, int(size), group))
    return rows, version


def sha256(path):
    d = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                return d.hexdigest()
            d.update(b)


def check(root, quick=False, progress=True):
    """Returns (ok, report dict). quick = size only (used on the saved copy, which was hashed on import)."""
    rows, version = load_manifest()
    packs = sorted({g[4:] for _, _, _, g in rows if g.startswith('dlc:')})
    present = {p for p in packs if os.path.isdir(os.path.join(root, 'Cities2_Data', 'Content', p))}
    want = [r for r in rows if r[3] == 'base' or r[3][4:] in present]
    missing, wrong_size, todo = [], [], []
    for path, h, size, g in want:
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            missing.append(path)
        elif os.path.getsize(full) != size:
            wrong_size.append(path)
        else:
            todo.append((path, h, size))
    changed = []
    if not quick and todo:
        total = sum(s for _, _, s in todo) or 1
        done = [0, time.time()]

        def one(item):
            path, h, size = item
            ok = sha256(os.path.join(root, path)) == h
            done[0] += size
            if progress and time.time() - done[1] > 5:
                done[1] = time.time()
                print(f'  checked {done[0] / total:6.1%} of {total / 1e9:.1f} GB', flush=True)
            return path, ok

        with ThreadPoolExecutor(max_workers=6) as ex:
            for path, ok in ex.map(one, todo):
                if not ok:
                    changed.append(path)
    report = {
        'packs_present': sorted(present),
        'packs_absent': sorted(set(packs) - present),
        'missing': missing, 'wrong_size': wrong_size, 'changed': changed,
        'files_checked': len(want), 'mode': 'size' if quick else 'sha256',
        'manifest': os.path.relpath(MANIFEST, KIT), 'version': version,
    }
    return not (missing or wrong_size or changed), report


def print_report(ok, r):
    print(f"  manifest: {r.get('manifest', '?')} (game version {r.get('version', 'unknown')})")
    for key, label in (('missing', 'missing'), ('wrong_size', 'wrong size'), ('changed', 'different content')):
        for p in r[key][:25]:
            print(f'  {label}: {p}')
        if len(r[key]) > 25:
            print(f'  ... and {len(r[key]) - 25} more {label}')
    print(f"  DLC/content packs found: {', '.join(r['packs_present']) or 'none'}")
    if ok:
        print(f"OK: {r['files_checked']} files match this manifest ({r['mode']}).")
    else:
        bad = len(r['missing']) + len(r['wrong_size']) + len(r['changed'])
        print(f'NOT OK: {bad} files do not match the manifest above.')
        print('  Many "different content" files usually mean a newer game version, not a broken or an illegal copy.')
        print('  If this folder is your own Steam download of that version, make a matching manifest, then import it:')
        print('    ./setup.sh refresh-manifest <game folder>')
        print('    ./setup.sh import <game folder>')
        print('  A few changed or missing files: repair the folder with Steam\'s "Verify integrity of game files" first.')


# Files that only cracked releases carry (a Steam emulator and its config); never present in a Steam download.
EMULATOR_SIGNS = ('steam_emu.ini', 'steam_api64.rne', 'steam_api.rne', 'steam_settings', 'cream_api.ini',
                  'SmartSteamEmu.ini', 'ColdClientLoader.ini', 'CODEX.ini', 'steam_interfaces.txt')


def emulator_files(root):
    found = []
    for base, dirs, files in os.walk(root):
        if os.path.join('Cities2_Data', 'Content') in base:
            dirs[:] = []
            continue
        for n in files + dirs:
            if n in EMULATOR_SIGNS or n.lower().endswith('.rne') or n.endswith('_Achievements'):
                found.append(os.path.relpath(os.path.join(base, n), root))
    return found


def main(argv):
    if len(argv) < 3 or argv[1] not in ('verify', 'import'):
        print(__doc__)
        return 2
    src = os.path.abspath(os.path.expanduser(argv[2]))
    if not os.path.isdir(os.path.join(src, 'Cities2_Data', 'Managed')):
        print(f'No Cities2_Data in {src}: point at the game folder itself (the one that holds Cities2_Data).')
        return 1
    emu = emulator_files(src)
    if emu:
        print('This folder contains Steam-emulator files, which only cracked copies carry:')
        for p in emu[:10]:
            print('  ' + p)
        print('The kit only works with the game as Steam downloads it for its owner. See README, step 2.')
        return 1
    if argv[1] == 'verify':
        ok, r = check(src, quick='--quick' in argv)
        print_report(ok, r)
        return 0 if ok else 1
    store = os.path.abspath(os.path.expanduser(argv[3])) if len(argv) > 3 else os.path.expanduser('~/CS2Mac/original')
    print(f'Checking {src} ...')
    ok, r = check(src)
    print_report(ok, r)
    if not ok:
        return 1
    if os.path.realpath(store) == os.path.realpath(src):
        print('The game folder is already the saved copy.')
    else:
        print(f'Copying to {store} ...')
        os.makedirs(store, exist_ok=True)
        force = False
        stamp_path = os.path.join(store, STAMP)
        if os.path.isfile(stamp_path):
            try:
                old_version = json.load(open(stamp_path)).get('version', 'unknown')
                force = old_version != r.get('version')
            except Exception:
                old_version, force = 'unknown', True
            if force:
                print(f'The saved copy holds game version {old_version}; updating it to {r.get("version", "unknown")} ...')
        rows_all, _ = load_manifest()
        for path, _, _, g in rows_all:
            if g != 'base' and g[4:] not in r['packs_present']:
                continue
            dst = os.path.join(store, path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if force or not (os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(os.path.join(src, path))):
                shutil.copy2(os.path.join(src, path), dst)
        ok2, r2 = check(store)
        if not ok2:
            print_report(ok2, r2)
            print('The copy does not match (disk problem?). Nothing was stamped.')
            return 1
    with open(os.path.join(store, STAMP), 'w') as f:
        json.dump({'version': r.get('version', 'unknown'), 'packs': r['packs_present'], 'source': src,
                   'time': time.strftime('%Y-%m-%d %H:%M:%S')}, f, indent=1)
    print(f'Saved and verified: {store}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
