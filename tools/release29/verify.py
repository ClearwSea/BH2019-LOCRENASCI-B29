"""Compare an offline build with the frozen baseline. No game installation required."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
from zipfile import ZipFile

def digest(stream):
    with stream:
        return file_digest(stream,'sha256').hexdigest()

def verify(folder,main):
    with ZipFile(main) as source:
        plan=json.loads(source.read('app/plan.json'))
    receipt=json.loads((folder/'receipt.json').read_bytes())
    apk,=folder.glob('*-A32.apk')
    x86,=folder.glob('*-X86.apk')
    media=folder/'client-resources.zip'
    if receipt['version']!=plan['version'] or receipt['abis']!=['armeabi-v7a','x86']:
        raise ValueError('version or ABI mismatch')
    if set(folder.glob('*.apk'))!={apk,x86} or set(receipt['files'])!={apk.name,x86.name,media.name}:
        raise ValueError('unexpected output set')
    for item in (apk,x86,media):
        if digest(item.open('rb'))!=receipt['files'][item.name]:
            raise ValueError(item.name)
    if receipt['files'][media.name]!=plan['refs']['media']:
        raise ValueError('external ZIP digest')
    for part,path in [('apk',apk),('x86',x86),('media',media)]:
        expected=plan['x86'] if part=='x86' else {n:v['sha256'] for n,v in plan[part].items() if v['route']!='BUILD.signature'}
        with ZipFile(path) as z:
            if len(z.namelist())!=len(set(z.namelist())):
                raise ValueError('duplicate member')
            actual={n:digest(z.open(n)) for n in z.namelist() if not (part!='media' and n.startswith('META-INF/'))}
        if actual!=expected:
            raise ValueError([n for n in sorted(actual.keys()|expected.keys()) if actual.get(n)!=expected.get(n)])
        print(part,len(expected),'OK')
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path,nargs='+')
    p.add_argument('--main',type=Path,required=True)
    args=p.parse_args()
    results=[verify(path,args.main) for path in args.folder]
    if any(x!=results[0] for x in results):
        raise ValueError('builds differ')
    print(json.dumps(results[0],indent=2))

