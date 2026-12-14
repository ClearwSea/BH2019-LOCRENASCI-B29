"""Combine a source checkout with matching B29 release inputs in a new directory."""
from pathlib import Path
from zipfile import ZipFile
import argparse, hashlib, json

ROOT = Path(__file__).resolve().parents[2]
MAIN = '52c53bb799afe81a226856124528e5da165db3d256c4b2c20a123f5de7151e30'
SUP = '2687d2acdfd1ecdbc52644eb7f8ff02ed05c480fdd47b2a76e510bba680df0ea'


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def materialize(main, supplements, target):
    if digest(main) != MAIN or digest(supplements) != SUP:
        raise ValueError('Expected the two matching B29 v0.1.0 release ZIPs')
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
            if relative.name in ('host.zip', 'plan.json'):
                data = package.read(member)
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
