"""Maintainer-only import of an audited snapshot. Never included in app/."""
import hashlib, io, json, sys, zipfile, zlib, struct, collections
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parent
app=root/'app'
b,d,out=map(Path,sys.argv[1:])
r=b/'r79-audit'
def sha(x):return hashlib.sha256(x).hexdigest()
def dump(x):return json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()
def load(n):return json.loads((r/(n+'.json')).read_bytes())
assert sha((r/'SHA256.json').read_bytes())=='226a026c88b8e53665c3236c0953714de0f750bcbf7852e26f82a655ac8e3b74'
for k,v in load('SHA256').items():assert sha((r/k).read_bytes())==v,k
def checked(x,h):
 assert sha(x)==h,h
 return x
def filehash(f):
 with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
refs={k:v for k,v in (s.split() for s in (r/'scan.log').read_text().splitlines()[:6])}
def archive(path,key):
 assert filehash(path)==refs[key]
 return zipfile.ZipFile(path)
apk=archive(b/'r78b-news/candidate-signed.apk','apk')
media=archive(b/'p10b3/client-resources-r12/client-resources.zip','media')
jp=archive(d/'com.miHoYo.bh3rdJP.apk','JP')
obb=archive(d/'main.190.com.miHoYo.bh3rdJP.obb','OBB')
art=zipfile.ZipFile(io.BytesIO(apk.read('assets/artwork.zip')))
run=zipfile.ZipFile(io.BytesIO(apk.read('assets/server29-runtime.zip')))
def layout(z):
 return {i.filename:[i.compress_type,i.date_time,i.external_attr,i.create_system,i.create_version,i.extract_version,i.flag_bits] for i in z.infolist()}
def put(z,k,data,method=8):
 i=zipfile.ZipInfo(k);i.compress_type=method
 z.writestr(i,data)
def delta(a,t):
 # Same-length edit spans, or indexed copy ranges with variable-length literals.
 if len(a)==len(t):
  idx=np.flatnonzero(np.frombuffer(a,'u1')!=np.frombuffer(t,'u1'))
  if not len(idx):return []
  breaks=np.flatnonzero(np.diff(idx)>12)
  return [(int(i),int(j)+1,t[i:j+1]) for i,j in zip(np.r_[idx[0],idx[breaks+1]],np.r_[idx[breaks],idx[-1]])]
 stride=96
 index={a[i:i+stride]:i for i in range(0,len(a)-stride,stride)}
 edits=[];p=q=i=0
 while i+stride<=len(t):
  j=index.get(t[i:i+stride])
  if j is None or j<p:
   i+=1;continue
  left=0
  while left<min(i-q,j-p) and t[i-left-1]==a[j-left-1]:left+=1
  if j-left!=p or i-left!=q:edits.append((p,j-left,t[q:i-left]))
  length=stride
  for step in (65536,1024,32,1):
   while i+length+step<=len(t) and t[i+length:i+length+step]==a[j+length:j+length+step]:length+=step
  p=j+length;q=i=i+length
 if p<len(a) or q<len(t):edits.append((p,len(a),t[q:]))
 return edits
out.mkdir(parents=True,exist_ok=True)
sup=zipfile.ZipFile(out/'BH2019-LOCRENASCI-B29-Supplements-v0.1.0.zip','w',8)
host=zipfile.ZipFile(app/'host.zip','w',8)
catalog={};pool={}
def blob(n,x):
 h=sha(x);k='objects/'+h
 if k not in pool:put(sup,k,x);pool[k]=len(x)
 catalog[n]=h
 return h
def add_delta(n,a,t,kind):
 edits=delta(a,t)
 literals=sum(len(v) for i,j,v in edits)
 if kind!='OBB.redirect':print(kind,n,len(a),len(t),literals,flush=True)
 if kind=='PATCH.jp' and n.endswith('.so'):assert literals<1000000
 rebuilt=io.BytesIO();p=0
 for i,j,v in edits:rebuilt.write(a[p:i]);rebuilt.write(v);p=j
 rebuilt.write(a[p:]);assert rebuilt.getvalue()==t
 data=b''.join(struct.pack('<III',i,j,len(v))+v for i,j,v in edits)
 if kind in ['MIX.texture','MIX.manager']:return {'extra':blob('delta/'+n,data)}
 return {'ops':data.hex()}
plan={s:load(s+'-plan') for s in ('apk','artwork','runtime','media')}
plan['layouts']={s:layout(z) for s,z in [('apk',apk),('runtime',run),('artwork',art),('media',media)]}
plan['refs']={k:refs[k] for k in ['JP','OBB','media']}
plan['tables']={k:v[1] for k,v in load('CN').items() if k.startswith('Data/data/')}
assert len(plan['tables'])==2
for s,z in [('media',media),('runtime',run),('artwork',art)]:
 for n,x in plan[s].items():
  if x['route'].startswith('SUP.'):blob(s+'/'+n,checked(z.read(n),x['sha256']))
  if x['route']=='CODE.review':
   # Stage the audited baseline. refresh.py then installs current runtime sources.
   dest=app/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(checked(z.read(n),x['sha256']))
reg=load('sprite-inputs')
for n,x in plan['apk'].items():
 kind=x['route']
 if kind in ('BUILD.signature','JP.copy','JP.rename') or n.endswith(('artwork.zip','server29-runtime.zip')):continue
 t=checked(apk.read(n),x['sha256'])
 if kind.startswith('SUP.') or kind=='MIX.table':blob('apk/'+n,t)
 elif kind in ('BUILD.host','BUILD.index'):put(host,n,t)
 elif kind=='MIX.sprite':
  item=reg[n];raw=checked((b/item['stage']).read_bytes(),item['sha256'])
  at=t.index(raw);x['image']=blob('rgba/'+x['name'],raw)
  template=obb.read(x['template']);x['source_sha256']=sha(template)
  x['offset']=at;x.update(add_delta(n,template,t[:at]+t[at+len(raw):],kind))
 else:
  if kind in ('PATCH.jp','MIX.manager'):
   pre=jp.read(n);x['source_sha256']=sha(pre)
  elif kind=='OBB.scene':pre=b''.join(checked(obb.read(k),h) for k,h in x['sources'].items())
  else:pre=checked(obb.read(x['source']),x['source_sha256'])
  x.update(add_delta(n,pre,t,kind))
host.close()
manifest=dump(dict(project='bh3-2019',version='0.1.0',schema=1,files=pool,uses=catalog,notice='Third-party and localized game assets. Excluded from MIT.'))
put(sup,'supplements.json',manifest);sup.close()
plan['supplements']=sha(manifest)
plan['host']=filehash(app/'host.zip')
(app/'plan.json').write_bytes(dump(plan))
print('finished',len(pool),len(catalog),len(dump(plan)),sha(manifest))

