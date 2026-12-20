"""Combine a source checkout with matching B29 release inputs in a new directory."""
from pathlib import Path
from zipfile import ZipFile
import argparse, hashlib, json

ROOT = Path(__file__).resolve().parents[2]
MAIN = 'e3b82646b6252a8cc554a2a139b6d97aee0e3efae53ebfe6d326d70373149937'
SUP = 'a23996ec98e2a4fd3ca8c1a3fbcb269204f6c0e8f6af8fcee28266e4029472ed'


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def materialize(main, supplements, target):
    if digest(main) != MAIN or digest(supplements) != SUP:
        raise ValueError('Expected the B29 v0.3.0 main ZIP and v0.3.0 supplement')
    target.mkdir(parents=True, exist_ok=False)
    with ZipFile(main) as package, ZipFile(supplements) as extra:
        plan = json.loads(package.read('app/plan.json'))
        uses = json.loads(extra.read('supplements.json'))['uses']
        for member in package.namelist():
            if not member.startswith('app/') or member.endswith('/'):
                continue
            relative = Path(member)
            dest = target / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            if relative.name in ('host.zip', 'x86-host.zip', 'plan.json'):
                data = package.read(member)
            elif relative.name.startswith('x86_') or relative.name in ('story_cg29.py','tower_jump03.lua','battle-lab.lua'):
                src = ROOT / 'tools/packager29' / relative.name
                data = src.read_bytes()
                if data != package.read(member):
                    raise ValueError('Source differs from release: ' + str(src))
            else:
                src = ROOT / (Path(*relative.parts[1:]) if relative.parts[1]=='server29'
                              else Path('tools/release29') / relative)
                data = src.read_bytes()
                if data != package.read(member):
                    raise ValueError('Source differs from release: ' + str(src))
            dest.write_bytes(data)
        for name, row in plan['runtime'].items():
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if row['route']=='CODE.review':
                data = (ROOT / name).read_bytes()
            else:
                data = extra.read('objects/' + uses['runtime/' + name])
            if hashlib.sha256(data).hexdigest()!=row['sha256']:
                raise ValueError('Runtime mismatch: ' + name)
            dest.write_bytes(data)
    print('Ready:', target / 'app/build29.py')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('main','supplements','target'):
        parser.add_argument(key, type=Path)
    materialize(**vars(parser.parse_args()))
