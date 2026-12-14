"""Exact CN 2.9 material artwork fallbacks for the 29 asset generator.

Sources are read only. The legacy Sprite allowlists are visually reviewed against
contact sheets; they are not a classification of all other materials as retired.
"""
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import hashlib
import json
import struct
from zipfile import ZipFile

TW_IDS={907,2009,2010,2011,2012,3128,5001,5002,5003,5004,5501,5502,5503,5504,5505,5506,5530,5531,5551,5554,5563,7008,7009,7065,7180,7181,7200,7203,7205,7206,7207,7219,7224,7228,7230,7231,7232,7233,7234,7249,7261,7262,7268,7295,7298,7299,7300,7319,7935,8409,9103,9104,112001,112002,112004,112005,112006,112007,112008,112009,112012,112013,112014,112015}
SEA_IDS={7164,7177,7251,7252,7253,7258,7259}


def sha(data): return hashlib.sha256(data).hexdigest()


def png_for(obj):
    from PIL import Image
    image=obj.read().image.convert('RGBA'); output=BytesIO(); image.save(output,format='PNG'); data=output.getvalue()
    with Image.open(BytesIO(data)) as check: check.load()
    return data, list(image.size)


def cn30_matches(apk, paths, resource_tools):
    import sys, UnityPy
    sys.path.insert(0,str(resource_tools))
    from server19_resources import resource_map, serialized
    index=defaultdict(list)
    for r in resource_map(apk): index[r['path'].lower()].append(r)
    found={}
    with ZipFile(apk) as z:
        for path in sorted(paths):
            candidates=[]
            for rec in index[path.lower()]:
                member='assets/bin/Data/'+rec['file']; raw=z.read(member); env=UnityPy.load(raw)
                selected=[o for o in env.objects if o.path_id==rec['path_id']]
                if len(selected)!=1: continue
                obj=selected[0]; extra={}
                if obj.type.name=='GameObject':
                    renderers=[o for o in env.objects if o.type.name=='SpriteRenderer' and o.read_typetree()['m_GameObject']=={'m_FileID':0,'m_PathID':obj.path_id}]
                    if len(renderers)!=1: continue
                    ptr=renderers[0].read_typetree()['m_Sprite']; ext=serialized(raw)['externals']
                    if not 0<ptr['m_FileID']<=len(ext): continue
                    smember='assets/bin/Data/'+ext[ptr['m_FileID']-1].rsplit('/',1)[-1]; sraw=z.read(smember); senv=UnityPy.load(sraw)
                    matches=[o for o in senv.objects if o.path_id==ptr['m_PathID'] and o.type.name=='Sprite']
                    if len(matches)!=1: continue
                    obj=matches[0];extra={'sprite_member':smember,'sprite_source_sha256':sha(sraw)}
                if obj.type.name!='Sprite':continue
                try: data,size=png_for(obj)
                except (ValueError,KeyError,OSError):continue
                candidates.append((data,{'version':'CN 3.0','source_archive':str(apk),'source_member':member,'source_sha256':sha(raw),'path_id':obj.path_id,'resolved_path':path,'png_sha256':sha(data),'size':size,**extra}))
            if len(candidates)==1:found[path.lower()]=candidates[0]
    return found


def cn33_matches(root, paths):
    import UnityPy
    from artwork29 import asset_key,bundle_index,bundle_refs
    index=bundle_index([Path(root)/'StreamingAsb/android',Path(root)/'Resources'],None);found={}
    for path in sorted(paths):
        key=asset_key(path);prefix=key
        while prefix and prefix not in index:prefix=prefix.rsplit('/',1)[0] if '/' in prefix else ''
        candidates=[]
        for _,bundle in index.get(prefix,[]):
            raw=bundle.read_bytes()
            try:
                refs=bundle_refs(UnityPy.load(raw),{key}).get(key,[])
                for obj in refs:
                    if obj.type.name!='Sprite':continue
                    data,size=png_for(obj);candidates.append((data,{'version':'CN 3.3','source_path':str(bundle),'source_sha256':sha(raw),'path_id':obj.path_id,'resolved_path':path,'png_sha256':sha(data),'size':size}))
            except (ValueError,KeyError,OSError):continue
        if len(candidates)==1:found[path.lower()]=candidates[0]
    # 3.3 stores some bundles under numeric hash names. Inspect their native
    # AssetBundle container paths to distinguish icons from same-name figures.
    unresolved={asset_key(path):path for path in paths if path.lower() not in found}
    hashed=defaultdict(list)
    for bundle in (Path(root)/'StreamingAsb/android').rglob('*.unity3d'):
        if not all(part.isdigit() for part in bundle.stem.split('_')):continue
        raw=bundle.read_bytes(); refs=bundle_refs(UnityPy.load(raw),set(unresolved))
        for key,objects in refs.items():
            for obj in objects:
                if obj.type.name!='Sprite':continue
                try:data,size=png_for(obj)
                except (ValueError,KeyError,OSError):continue
                hashed[key].append((data,{'version':'CN 3.3','source_path':str(bundle),'source_sha256':sha(raw),'path_id':obj.path_id,'resolved_path':unresolved[key],'png_sha256':sha(data),'size':size}))
    for key,candidates in hashed.items():
        if len(candidates)==1:found[unresolved[key].lower()]=candidates[0]
    return found


def older_matches(archive, allowed, nested=None):
    import UnityPy
    found=defaultdict(list)
    with ZipFile(archive) as outer:
        stream=outer.open(nested) if nested else None
        z=ZipFile(stream) if stream else outer
        try:
            for member in z.namelist():
                if 'spriteoutput/materialicons_' not in member.lower() or not member.lower().endswith('.unity3d'):continue
                raw=z.read(member); env=UnityPy.load(raw)
                for obj in env.objects:
                    if obj.type.name!='Sprite':continue
                    name=(obj.peek_name() or '').lower()
                    for identity in allowed:
                        if name not in (str(identity),f'icons{identity}'):continue
                        try:data,size=png_for(obj)
                        except (ValueError,KeyError,OSError):continue
                        found[identity].append((data,{'version':'SEA 2.4' if nested else 'TW 2.5','source_archive':str(archive),'nested_obb':nested,'source_member':member,'source_sha256':sha(raw),'sprite':name,'path_id':obj.path_id,'png_sha256':sha(data),'size':size,'match':'same material ID and sprite name; inspected text-free'}))
        finally:
            if stream:z.close();stream.close()
    return {k:v[0] for k,v in found.items() if len(v)==1}


def _lz4_decode(src, prefix=b''):
    out=bytearray(prefix); i=0; n=len(src)
    while i<n:
        tok=src[i]; i+=1; lit=tok>>4
        if lit==15:
            while True:
                if i>=n: return bytes(out)
                b=src[i]; i+=1; lit+=b
                if b!=255: break
        if i+lit>n: break
        out+=src[i:i+lit]; i+=lit
        if i+2>n: break
        off=src[i]|(src[i+1]<<8); i+=2
        if off==0 or off>len(out): break
        ml=(tok&0x0F)+4
        if (tok&0x0F)==15:
            while True:
                if i>=n: return bytes(out)
                b=src[i]; i+=1; ml+=b
                if b!=255: break
        st=len(out)-off
        for k in range(ml): out.append(out[st+k])
    return bytes(out)


def _wmv_rgba_png(archive, offset, length):
    from PIL import Image
    with open(archive, 'rb') as f:
        f.seek(offset); raw=f.read(length)
    assert raw[:8]==b'UnityFS\x00'
    # Parse blocksInfo starting at 0x36 (16B zero prefix LZ4 stream)
    bi=_lz4_decode(raw[0x36:], b'\x00'*16)[16:]
    # Find block_count (u8 at offset 0 after stripping 16B zero prefix) and nodes
    bc=bi[0]; pos=1; blocks=[]
    for _ in range(bc):
        us,cs,fl=struct.unpack_from('>IIH', bi, pos); pos+=10; blocks.append((us,cs,fl))
    nc=struct.unpack_from('>I', bi, pos)[0]; pos+=4; nodes=[]
    for _ in range(nc):
        no,ns,nf=struct.unpack_from('>QQI', bi, pos); pos+=20
        end=bi.index(0, pos); npath=bi[pos:end].decode('utf-8'); pos=end+1
        nodes.append((no,ns,nf,npath))
    data_start=len(raw)-sum(cs for _,cs,_ in blocks)
    payload=bytearray(); cur=data_start
    for us,cs,fl in blocks:
        blk=raw[cur:cur+cs]; cur+=cs
        payload+=(_lz4_decode(blk) if (fl&0x3F) in (2,3) else blk)
    cab=bytes(payload[nodes[0][0]:nodes[0][0]+nodes[0][1]])
    ress=bytes(payload[nodes[1][0]:nodes[1][0]+nodes[1][1]])
    sig=struct.pack('<II', len(ress), 4)
    idx=cab.find(sig)
    assert idx>=8, f'Texture2D RGBA32 header not found for ress={len(ress)}'
    w, h = struct.unpack_from('<II', cab, idx-8)
    assert w*h*4==len(ress)
    im=Image.frombytes('RGBA', (w, h), ress[:w*h*4]).transpose(Image.FLIP_TOP_BOTTOM)
    out=BytesIO(); im.save(out, format='PNG'); data=out.getvalue()
    with Image.open(BytesIO(data)) as check: check.load()
    return data, list(im.size), sha(raw)


def map_matches(map_path, cn19_apk, resource_tools):
    import sys, UnityPy
    if not map_path.is_file(): return {}
    cfg=json.loads(map_path.read_text(encoding='utf8'))
    entries=cfg.get('direct_entries', [])+cfg.get('review_entries', [])
    found={}; zcache={}; icache={}; envcache={}
    def open_zip(p):
        if p not in zcache: zcache[p]=ZipFile(p)
        return zcache[p]
    def open_inner(outer_p, nested):
        k=(outer_p, nested)
        if k not in icache:
            st=open_zip(outer_p).open(nested); icache[k]=(st, ZipFile(st))
        return icache[k][1]
    # Optional CN 1.9 check for check_cn19 items
    cn19_by_id={}
    cn19_wanted={e['id'] for e in entries if e.get('check_cn19')}
    if cn19_wanted and cn19_apk and Path(cn19_apk).is_file():
        sys.path.insert(0, str(resource_tools))
        from server19_resources import resource_map
        rmap=defaultdict(list)
        for r in resource_map(cn19_apk): rmap[r['path'].lower()].append(r)
        with ZipFile(cn19_apk) as z19:
            for mid in cn19_wanted:
                for p in (f'spriteoutput/materialicons/{mid}', f'spriteoutput/materialfigures/{mid}'):
                    for rec in rmap.get(p, []):
                        mem='assets/bin/Data/'+rec['file']; raw=z19.read(mem); env=UnityPy.load(raw)
                        objs=[o for o in env.objects if o.path_id==rec['path_id'] and o.type.name=='Sprite']
                        if len(objs)==1:
                            try:
                                data,size=png_for(objs[0])
                                cn19_by_id[mid]=(data,{'version':'CN 1.9 (map)','source_archive':str(cn19_apk),'source_member':mem,'source_sha256':sha(raw),'path_id':objs[0].path_id,'resolved_path':p,'png_sha256':sha(data),'size':size})
                                break
                            except (ValueError,KeyError,OSError): pass
                    if mid in cn19_by_id: break
    try:
        for e in entries:
            mid=e['id']
            if mid in cn19_by_id: found[mid]=cn19_by_id[mid]; continue
            st=e['source_type']; arc=e['archive']
            if st=='block_entry':
                data,size,ssha=_wmv_rgba_png(arc, e['offset'], e['length'])
                found[mid]=(data,{'version':'CN 7.0 WMV','source_path':arc,'source_offset':e['offset'],'source_length':e['length'],'source_sha256':ssha,'entry_name':e.get('entry_name'),'path_id':e['path_id'],'resolved_path':e['asset_path'],'png_sha256':sha(data),'size':size})
            else:
                mem=e['member']
                if st=='nested_zip_bundle':
                    raw=open_inner(arc, e['nested_archive']).read(mem)
                    smeta={'version':'SEA 2.4 (map)','source_archive':arc,'nested_obb':e['nested_archive'],'source_member':mem,'source_sha256':sha(raw)}
                else:
                    raw=open_zip(arc).read(mem)
                    ver='JP 2.9 OBB (map)' if st=='archive_serialized' else ('CN 2.9-3.4 (map)' if '2.9-3.4' in arc else 'TW 2.5 (map)')
                    smeta={'version':ver,'source_archive':arc,'source_member':mem,'source_sha256':sha(raw)}
                ck=(arc, e.get('nested_archive'), mem)
                if ck not in envcache: envcache[ck]=UnityPy.load(raw)
                env=envcache[ck]
                objs=[o for o in env.objects if o.path_id==e['path_id'] and o.type.name=='Sprite']
                if len(objs)!=1: continue
                data,size=png_for(objs[0])
                found[mid]=(data,{**smeta,'path_id':e['path_id'],'resolved_path':e['asset_path'],'png_sha256':sha(data),'size':size,'lang':e.get('lang')})
    finally:
        for st, iz in icache.values(): iz.close(); st.close()
        for z in zcache.values(): z.close()
    return found


def attach(prototype, alternatives, archive_path, cn30, cn33, tw25, cn19, sea24, resource_tools):
    """Add fallbacks after 2.9, returning per-row findings and unresolved rows."""
    from artwork29 import asset_key
    from zipfile import ZipInfo,ZIP_DEFLATED
    rows=[r for r in prototype['catalog'] if r.get('cat')=='材料' and not r.get('icon')]
    paths={p for r in rows for p in (r.get('iconPath'),alternatives.get(('材料',r['id']))) if p and p!='0'}
    cn30found=cn30_matches(cn30,paths,resource_tools); cn33found=cn33_matches(cn33,paths)
    twfound=older_matches(tw25,TW_IDS)
    # 1.9 original ResourceManager is checked for exact paths, but its remaining
    # matching candidate icons contain text and are not selected for this UI.
    import sys
    sys.path.insert(0,str(resource_tools))
    from server19_resources import resource_map
    cn19paths={r['path'].lower() for r in resource_map(cn19)}
    with ZipFile(sea24) as z: obb=next(n for n in z.namelist() if n.lower().endswith('.obb'))
    seafound=older_matches(sea24,SEA_IDS,obb)
    mapfound=map_matches(Path(__file__).with_name('material_fallback_map.json'),cn19,resource_tools)
    added=[];files={};traces=[]
    for row in rows:
        identity=row['id'];options=list(dict.fromkeys(p for p in (row.get('iconPath'),alternatives.get(('材料',identity))) if p and p!='0'))
        choices=[('CN 3.0',next((cn30found[p.lower()] for p in options if p.lower() in cn30found),None)),('CN 3.3',next((cn33found[p.lower()] for p in options if p.lower() in cn33found),None)),('TW 2.5',twfound.get(identity)),('1.9',None),('SEA 2.4',seafound.get(identity)),('MAP_P10B3',mapfound.get(identity))]
        selected=next(((v,c) for v,c in choices if c is not None),None)
        trace={'id':identity,'paths':options,'search':{'CN 2.9':'baseline exact path and alternative','CN 3.0':'ResourceManager exact path','CN 3.3':'bundle exact path','TW 2.5':'materialicons exact ID, reviewed subset','1.9':'ResourceManager exact path; matches may contain text','SEA 2.4':'materialicons exact ID, reviewed subset','MAP_P10B3':'verified P10b-3 fallback map'},'cn19_exact_paths':[p for p in options if p.lower() in cn19paths]}
        if selected:
            version,(data,meta)=selected;name='prototype-assets/'+asset_key(options[0])+'.png'
            if name not in files:
                row['icon']=name;files[name]=data
                trace['selected']=version;added.append({'id':identity,'requested':options[0],**meta})
            else:
                trace['selected']=None
        else:trace['selected']=None
        traces.append(trace)
    # Identical 2.9 table paths necessarily refer to the same artwork binding.
    bound=defaultdict(list)
    for row in prototype['catalog']:
        if row.get('iconPath') and row.get('icon'):bound[row['iconPath'].lower()].append(row)
    shared=[]
    for row in rows:
        if row.get('icon') or not row.get('iconPath'):continue
        candidates=bound[row['iconPath'].lower()];icons={r['icon'] for r in candidates}
        if len(icons)==1:
            row['icon']=next(iter(icons));shared.append({'id':row['id'],'path':row['iconPath'],'source_ids':[r['id'] for r in candidates],'icon':row['icon']})
            next(t for t in traces if t['id']==row['id'])['selected']='same CN 2.9 table path'
    with ZipFile(archive_path,'a') as z:
        for name,data in sorted(files.items()):z.writestr(ZipInfo(name),data,compress_type=ZIP_DEFLATED)
    prototype['images']={r['name']:r['icon'] for r in prototype['catalog'] if r.get('icon')}
    missing=[{'id':r['id'],'name':r['name'],'path':r.get('iconPath')} for r in rows if not r.get('icon')]
    return {'added':added,'shared':shared,'search':traces,'missing':missing}
