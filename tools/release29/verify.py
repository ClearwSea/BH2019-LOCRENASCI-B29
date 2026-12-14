"""Compare an offline build with the frozen baseline. No game installation required."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
from zipfile import ZipFile

def digest(stream):
    with stream:
        return file_digest(stream,'sha256').hexdigest()

def verify(folder):
    root=Path(__file__).resolve().parent
    plan=json.loads((root/'app/plan.json').read_bytes())
    receipt=json.loads((folder/'receipt.json').read_bytes())
    apk,=folder.glob('*.apk')
    media=folder/'client-resources.zip'
    for item in (apk,media):
        if digest(item.open('rb'))!=receipt['files'][item.name]:
            raise ValueError(item.name)
    if receipt['files'][media.name]!=plan['refs']['media']:
        raise ValueError('external ZIP digest')
    for part,path in [('apk',apk),('media',media)]:
        expected={n:v['sha256'] for n,v in plan[part].items() if v['route']!='BUILD.signature'}
        with ZipFile(path) as z:
            if len(z.namelist())!=len(set(z.namelist())):
                raise ValueError('duplicate member')
            actual={n:digest(z.open(n)) for n in z.namelist() if not (part=='apk' and n.startswith('META-INF/'))}
        if actual!=expected:
            raise ValueError([n for n in sorted(actual.keys()|expected.keys()) if actual.get(n)!=expected.get(n)])
        print(part,len(expected),'OK')
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path,nargs='+')
    results=[verify(path) for path in p.parse_args().folder]
    if any(x!=results[0] for x in results):
        raise ValueError('builds differ')
    print(json.dumps(results[0],indent=2))

