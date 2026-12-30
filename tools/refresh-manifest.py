#!/usr/bin/env python3
"""Make a local game manifest from YOUR OWN Steam download of a newer game version.

  refresh-manifest.py <game folder> [--version 1.7.0f1] [--out <file>]

Writes game-manifest.local.tsv next to game-manifest.tsv (default). verify and import use that
file automatically, so the kit then accepts your current game version. Run this again after the
game updates.

Only files under Cities2_Data are listed, without the Windows plugin folder; the .exe and the
root DLLs never take part in the Mac build. Folders with Steam-emulator files are refused here
too. A file whose path the pinned manifest knows keeps its group from there (base or an optional
dlc pack); a new path is listed as required (base). The game itself still starts only through
Steam for an account that owns it; nothing in this kit changes that.
"""
import argparse, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamecheck

UPSTREAM = os.environ.get('CS2KIT_UPSTREAM') or os.path.join(gamecheck.KIT, 'game-manifest.tsv')


def scan(root, known_groups):
    rows, total = [], 0
    for base, dirs, files in os.walk(os.path.join(root, 'Cities2_Data')):
        if 'Plugins' in os.path.relpath(base, root).split(os.sep):
            dirs[:] = []
            continue
        for n in files:
            if n == '.DS_Store' or n.startswith('._'):
                continue
            full = os.path.join(base, n)
            p = os.path.relpath(full, root).replace(os.sep, '/')
            group = known_groups.get(p)
            if group is None:
                m = re.match(r'Cities2_Data/Content/([^/]+)/.+', p)
                group = f'dlc:{m.group(1)}' if m and m.group(1) != 'Game' else 'base'
            rows.append((p, group))
            total += os.path.getsize(full)
    rows.sort()
    return rows, total


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder', help='game folder (the one that holds Cities2_Data)')
    ap.add_argument('--version', default='unknown', help='game version to record, e.g. 1.7.0f1')
    ap.add_argument('--out', default=gamecheck.LOCAL_MANIFEST, help='output manifest file')
    a = ap.parse_args(argv)
    root = os.path.abspath(os.path.expanduser(a.folder))
    if not os.path.isdir(os.path.join(root, 'Cities2_Data', 'Managed')):
        print(f'No Cities2_Data in {root}: point at the game folder itself (the one that holds Cities2_Data).')
        return 1
    if os.path.basename(os.path.abspath(a.out)) == 'game-manifest.tsv':
        print('Refusing to overwrite the pinned manifest; use --out (default: game-manifest.local.tsv).')
        return 1
    emu = gamecheck.emulator_files(root)
    if emu:
        print('This folder contains Steam-emulator files, which only cracked copies carry:')
        for p in emu[:10]:
            print('  ' + p)
        print('The kit only works with the game as Steam downloads it for its owner.')
        return 1
    rows_u, _ = gamecheck.load_manifest(UPSTREAM)
    known = {p: g for p, _, _, g in rows_u}
    rows, total = scan(root, known)
    matched = sum(1 for p, _ in rows if p in known)
    if known and matched < 0.3 * len(known):
        print(f'Only {matched} of {len(known)} known game files are present in {root}.')
        print('This does not look like the game data folder for this kit.')
        return 1
    tmp = a.out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(f"# cs2-mac-kit LOCAL game manifest: Cities: Skylines II {a.version}, made from this Mac's own"
                f' Steam download on {time.strftime("%Y-%m-%d")} by tools/refresh-manifest.py.\n')
        f.write('# verify and import use this file automatically. Run refresh-manifest again after the game updates.\n')
        f.write('# sha256\tsize\tgroup\tpath  (group base = required; dlc:<folder> = optional, all files or none)\n')
        for p, group in rows:
            full = os.path.join(root, p)
            f.write(f'{gamecheck.sha256(full)}\t{os.path.getsize(full)}\t{group}\t{p}\n')
    os.replace(tmp, a.out)
    print(f'Wrote {a.out}: {len(rows)} files, {total / 1e9:.1f} GB, game version {a.version}.')
    print(f'{matched} paths keep their group from the pinned manifest; {len(rows) - matched} new paths are required.')
    print('Next: ./setup.sh import <game folder>')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
