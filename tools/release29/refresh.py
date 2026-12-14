"""Refresh host + runtime recipes after prepare.py. Keep commercial resources external."""
import json,sys,hashlib,io,shutil,tempfile,struct
from pathlib import Path
from zipfile import ZipFile,ZipInfo
from host29 import OBB,OBB_HASH,OBB_SIZE
app=Path(__file__).resolve().parent/'app'
sys.path.insert(0,str(app))
from build29 import add_obb,sha,filehash,edit
out,media,obb=map(Path,sys.argv[1:])
plan=json.loads((app/'plan.json').read_bytes())
assert filehash(obb)==OBB_HASH and obb.stat().st_size==OBB_SIZE
def update(x,data):
    x.update(size=len(data),sha256=sha(data))
def store(z,k,data):
    z.writestr(ZipInfo(k),data,compress_type=8)

# The JP sign-in receipt leaves the prefab's sample labels visible on catch-up.
# Keep the original redirect and replace only its two fixed-width text values.
receipt=plan['apk']['assets/bin/Data/13edcfe9e2f962cb4af3cd75a293fa3f']
with ZipFile(obb) as source:
    raw=source.read(receipt['source'])
assert sha(raw)==receipt['source_sha256']
ops=bytes.fromhex('fe0f0000ff0f00000100000066')
original=edit(raw,ops)
assert sha(original)=='886695b32abc5e19c57bee3629296a0c1b92d534f5da8e22ff8542c1d7a7341b'
for old,new in [(b'x100',b'    '),('指挥官经验值'.encode(),'按签到表发放'.encode())]:
    assert len(old)==len(new) and original.count(old)==1
    pos=original.index(old)
    assert struct.unpack_from('<I',original,pos-4)[0]==len(old)
    ops+=struct.pack('<III',pos,pos+len(old),len(new))+new
receipt['ops']=ops.hex()
update(receipt,edit(raw,ops))
with ZipFile(out/'host29-debug.apk') as host,ZipFile(app/'host.zip') as old, ZipFile(out/'host.zip','w') as dest:
    for n in old.namelist():
        raw=old.read(n)
        if n.startswith('classes') and n.endswith('.dex') or n in ('assets/server29-runtime.json','assets/client-resources.json'):
            raw=host.read(n)
        if sha(raw)!=plan['apk'][n]['sha256']:print('changed',n)
        update(plan['apk'][n],raw)
        store(dest,n,raw)
    assert {n for n in host.namelist() if n.endswith('.dex')}=={n for n in old.namelist() if n.endswith('.dex')}
    rt=host.read('assets/server29-runtime.zip')
    update(plan['apk']['assets/server29-runtime.zip'],rt)
    with ZipFile(io.BytesIO(rt)) as z:
        for n in sorted(set(plan['runtime']) - set(z.namelist())):
            path=Path(n)
            assert path.parent==Path('server29') and path.suffix=='.py'
            assert path.name.startswith(('generate_','validate_'))
            assert plan['runtime'][n]['route']=='CODE.review'
            dest=app/n
            if dest.exists():
                assert dest.resolve().parent==(app/'server29').resolve()
                assert sha(dest.read_bytes())==plan['runtime'][n]['sha256']
                dest.unlink()
            del plan['runtime'][n],plan['layouts']['runtime'][n]
        assert z.namelist()==list(plan['layouts']['runtime'])
        for n,x in plan['runtime'].items():
            data=z.read(n)
            if x['route']=='CODE.review':
                assert data==Path(n).read_bytes()
                (app/n).write_bytes(data)
                update(x,data)
            else:assert sha(data)==x['sha256'],n
    manifest=json.loads(host.read('assets/client-resources.json'))['entries']
    assert manifest[-1]==dict(path=OBB,size=OBB_SIZE,sha256=OBB_HASH,pack='obb')
    for x in manifest[:-1]:assert plan['media'][x['path']]['sha256']==x['sha256']
plan['media'][OBB]=dict(route='OBB.full',size=OBB_SIZE,sha256=OBB_HASH)
plan['layouts']['media'][OBB]=[0,[1980,1,1,0,0,0],25165824,0,20,20,0]
assert len(plan['media'])==len(manifest)==245
if filehash(media)=='9977e9cc1b14a5335ee175caa07fcbe4de14e51c63f71676be19d9286f94433b':
    with tempfile.TemporaryDirectory(dir=out) as td:
        ref=Path(td)/'reference.zip'
        shutil.copyfile(media,ref)
        with ZipFile(ref,'a') as dest:add_obb(dest,obb,OBB,plan['media'][OBB])
        plan['refs']['media']=filehash(ref)
else:
    assert filehash(media)==plan['refs']['media']
    with ZipFile(media) as z:assert z.namelist()==list(plan['media'])
print('media',plan['refs']['media'])
plan['host']=filehash(out/'host.zip')
shutil.copyfile(out/'host.zip',app/'host.zip')
(app/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,separators=(',',':')),'utf8')

