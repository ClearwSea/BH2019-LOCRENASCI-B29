"""Local dual-ABI QA build from verified B29 v0.2.0 output and a user-supplied CN APK."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'release29/app'))
import build29
import build
import x86_stage
import story_cg29


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def media(src, cn, out, pv=None):
    videos = json.loads((HERE / 'cn_story_video.json').read_bytes())
    changes = {}
    with ZipFile(cn) as z:
        for name, sha in videos.items():
            k = 'assets/Video/' + name
            changes[k] = z.read(k)
            build29.check(changes[k], sha, name)
    if pv is not None:
        changes['assets/Video/PV.mp4'] = pv.read_bytes()
        build29.require(bool(changes['assets/Video/PV.mp4']), 'Empty PV')
    with ZipFile(next(src.glob('*A32.apk'))) as apk:
        manifest = json.loads(apk.read('assets/client-resources.json'))
    # Keep the original Unity expansion byte-identical. The JP player checks
    # external/assets/Video first for indexed movies with matching names.
    with ZipFile(src / build29.MEDIA) as source, ZipFile(out / build29.MEDIA, 'w') as target:
        for row in manifest['entries']:
            k = row['path']
            if row['pack'] == 'obb':
                with source.open(k) as r, target.open(k, 'w', force_zip64=True) as w:
                    shutil.copyfileobj(r, w, 1024 * 1024)
                continue
            data = source.read(k)
            build29.check(data, row['sha256'], k)
            if k == 'external/assets/Video/Version.txt':
                lines = data.splitlines()
                for name in changes:
                    line = (name.removeprefix('assets/') + '\t1').encode()
                    if line not in lines:
                        lines.append(line)
                data = b'\n'.join(lines) + b'\n'
                row.update(size=len(data), sha256=build29.sha(data))
            target.writestr(k, data)
        for name, data in changes.items():
            k = 'external/' + name
            build29.require(k not in source.namelist(), 'Conflicting video ' + k)
            target.writestr(k, data)
            manifest['entries'].append(dict(path=k, size=len(data), sha256=build29.sha(data), pack='video'))
    (out / 'client-resources.json').write_text(json.dumps(manifest, indent=2), 'utf8')


def pair(src, base, out):
    archive, meta = build.stage_runtime(out / 'runtime')
    common = {x86_stage.RUNTIME: archive.read_bytes(), x86_stage.MANIFEST: meta.read_bytes()}
    excel = story_cg29.EXCEL
    with ZipFile(next(src.glob('*A32.apk'))) as source:
        original = source.read(excel)
    onboarding = story_cg29.onboarding_assets(original)
    for abi in ('A32', 'X86'):
        changes = common.copy() if abi == 'A32' else x86_stage.adapt_runtime(*common.values())
        changes['assets/client-resources.json'] = (out / 'client-resources.json').read_bytes()
        dest = out / abi
        dest.mkdir()
        with ZipFile(next(src.glob('*' + abi + '.apk'))) as old, ZipFile(dest / 'raw.apk', 'w') as new:
            build29.require(old.read(excel) == original, 'Different tutorial tables for ' + abi)
            changes[excel] = onboarding
            for row in old.infolist():
                if not row.filename.startswith('META-INF/'):
                    name = row.filename
                    new.writestr(copy.copy(row), changes[name] if name in changes else old.read(row))
        filename = 'B29-' + abi + '.apk'
        cert = build29.sign(base, dest, filename)
        with ZipFile(dest / filename) as signed:
            for name, data in changes.items():
                build29.require(signed.read(name) == data, name)
        print(abi, cert, digest(dest / filename), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('src', 'base', 'out', 'cn'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--pv', type=Path, help='Optional prepared local 2.9 Chinese PV.mp4')
    args = parser.parse_args()
    args.out.mkdir()
    for name, expected in json.loads((args.src / 'receipt.json').read_bytes())['files'].items():
        build29.require(digest(args.src / name) == expected, name)
    media(args.src, args.cn, args.out, args.pv)
    pair(args.src, args.base, args.out)
