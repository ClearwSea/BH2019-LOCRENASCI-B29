"""Assemble the B29 dual-ABI main ZIP from the published 0.1.0 kit and verified preflight builds."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import argparse, json, sys, tempfile
ROOT=Path(__file__).resolve().parents[2]
APP=Path(__file__).parent.resolve()/'app'
PACK=ROOT/'tools/packager29'
sys.path[:0]=[str(APP),str(PACK)]
import build29 as backend
import build, x86_stage
from build29 import require, filehash, sha, VERSION

BASE_MAIN='52c53bb799afe81a226856124528e5da165db3d256c4b2c20a123f5de7151e30'
ARM_REF='80a87f6bf65c6ab48402f426585905432951fc1f3edc9c8bbc8386ae4e6ad684'
X86_REF='94d7dc1e601c93ad8aaf1718400bfc6e71f82cd4b01be7e7a8845272049405ab'
SHARED=('story_cg29.py','x86_gameplay.py','x86_stage.py','x86_training.S','x86_training.ld','x86_damage.S','x86_damage.ld')

def dump(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()

def put(z,name,data):
    z.writestr(ZipInfo(name),data,compress_type=8)

def update(row,data):
    row.update(size=len(data),sha256=sha(data))

def package(main,arm,x86,host,out):
    for path,digest in ((main,BASE_MAIN),(arm,ARM_REF),(x86,X86_REF)):
        require(filehash(path)==digest,'Reference mismatch '+path.name)
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as td, ZipFile(main) as old, ZipFile(arm) as a, ZipFile(x86) as x, ZipFile(host) as h:
        tmp=Path(td)
        plan=json.loads(old.read('app/plan.json'))
        manifest=json.loads(old.read('main-manifest.json'))
        manifest.update(version=VERSION,supported_abis=['armeabi-v7a','x86'],files=[])
        plan['version']=VERSION
        sources={n:(APP/n).read_bytes() for n in ('launch_gui.py','NOTICE.txt','render.py','build29.py')}
        sources.update({n:(PACK/n).read_bytes() for n in SHARED})
        archive,meta=build.stage_runtime(tmp/'assets',ROOT/'server29')
        files={x86_stage.RUNTIME:archive.read_bytes(),x86_stage.MANIFEST:meta.read_bytes()}
        with ZipFile(archive) as rt:
            previous=plan['layouts']['runtime']
            require(set(previous)<=set(rt.namelist()),'Missing baseline runtime files')
            plan['layouts']['runtime']={n:previous.get(n,previous['server29/game29.py']) for n in rt.namelist()}
            for n in rt.namelist():
                data=rt.read(n)
                row=plan['runtime'].setdefault(n,dict(route='CODE.review'))
                if row['route']=='CODE.review':
                    require(n.endswith('.py'),'Unexpected code '+n)
                    sources[n]=data
                    update(row,data)
                else:
                    require(sha(data)==row['sha256'],'Supplement mismatch '+n)
        import io
        with ZipFile(io.BytesIO(old.read('app/host.zip'))) as src, ZipFile(tmp/'host.zip','w') as dst:
            for n in src.namelist():
                data=files.get(n,a.read(n))
                update(plan['apk'][n],data)
                put(dst,n,data)
        sources['host.zip']=(tmp/'host.zip').read_bytes()
        plan['host']=sha(sources['host.zip'])
        for n,row in plan['apk'].items():
            if row['route']=='BUILD.signature':continue
            if row['route']=='MIX.table':
                row['input_sha256']=row['sha256']
                update(row,a.read(n))
            if n in files:update(row,files[n])
            else:require(sha(a.read(n))==row['sha256'],'Unexpected A32 delta '+n)
        x86_stage.inspect_host(h,a)
        with ZipFile(tmp/'x86-host.zip','w') as dst:
            for n in h.namelist():
                if n.startswith(('lib/x86/','assets/chaquopy/')) or n.endswith('.dex'):
                    put(dst,n,x.read(n))
        sources['x86-host.zip']=(tmp/'x86-host.zip').read_bytes()
        plan['x86_host']=sha(sources['x86-host.zip'])
        ledger={n:sha(x.read(n)) for n in x.namelist() if not n.startswith('META-INF/')}
        for n,data in x86_stage.adapt_runtime(files[x86_stage.RUNTIME],files[x86_stage.MANIFEST]).items():
            ledger[n]=sha(data)
        plan['x86']=ledger
        sources['plan.json']=dump(plan)
        dest=out/f'BH2019-LOCRENASCI-B29-Builder-Main-v{VERSION}.zip'
        with ZipFile(tmp/dest.name,'w') as z:
            for n,data in sorted(sources.items()):
                manifest['files'].append(dict(path='app/'+n,size=len(data),sha256=sha(data)))
                put(z,'app/'+n,data)
            put(z,'main-manifest.json',dump(manifest))
        (tmp/dest.name).replace(dest)
        receipt=filehash(dest)+'  '+dest.name+'\n'
        (out/'SHA256SUMS.txt').write_text(receipt,encoding='ascii')
        print(receipt)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('main','arm','x86','host','out'):
        parser.add_argument(key,type=Path)
    package(**vars(parser.parse_args()))
