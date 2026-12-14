"""Build offline rotations from the approved poster index and 2.9 item tables."""
import hashlib, json, re, sys
from pathlib import Path

def load(p):
    return p.read_text('utf-8-sig')

def generate(root, tables, proto):
    data = json.loads(load(tables))
    gear = {}
    for table in ('WeaponData', 'StigmataData'):
        for r in sorted(data[table], key=lambda x:x['ID']):
            if r['rarity']==4:
                gear.setdefault(data['TextMap'].get(r['displayTitle']), r['ID'])
    names = {r['name']:r['id'] for r in json.loads(load(proto))['valkyries']}
    result = {}
    def entry(key, path, label, ids, **extra):
        assert key not in result and len(set(ids))==len(ids)
        result[key] = dict(name=label, ids=ids, poster=path.relative_to(root).as_posix(),
                           sha256=hashlib.sha256(path.read_bytes()).hexdigest(), **extra)
    def equip(k, path, w, st):
        # 1.6 names only the middle piece. Use the same set for all three slots.
        st = st.replace('女娲','丹朱').replace('伏羲','苍玄')
        parts = st.split('、') if '(' in st and '、' in st else [st.split('（')[0].split('(')[0]+'('+x+')' for x in '上中下']
        ids = [gear[x] for x in [w]+parts]
        entry('P'+k,path,w+'＋'+' / '.join(dict.fromkeys(x.split('(')[0] for x in parts)),ids)
    def role(k,path,chars,a,b):
        entry('E'+k,path,'＋'.join(chars),[names[c] for c in chars],a='P'+a,b='P'+b)
    early=root/'1.0–1.9'
    rows=re.findall('<h3>(.*?) <small>.*?</h3><p>(.*?)</p>',load(early/'审阅索引.html'))
    keys='10 10b 10c 11 11b 12 13 13b 14 14b 15 15b 16 16b 17 17b 18 18b 19 19b'.split()
    assert len(rows)==len(keys)
    for k,(who,txt) in zip(keys,rows):
        folder=next(early.glob(k[0]+'.'+k[1]+'*/'+who))
        equip(k,folder/'精准海报.png',*txt.split(' · '))
        paired=k[:2]+'b' in keys
        other=k[:2] if k.endswith(('b','c')) or not paired else k+'b'
        chars=[who]
        if k.startswith('11'):
            chars=['白骑士·月光',who]  # launch S support for the A/B-only event
        elif int(k[:2])>=13:
            chars=[rows[keys.index(x)][0] for x in (k[:2],k[:2]+'b')]
        role(k,folder/'扩充海报.png',chars,k,other)
    mid=root/'2.0–2.4'
    for row in json.loads(load(mid/'主题清单.json'))['themes']:
        k=row['version'].replace('.','')
        for i,f in enumerate(row['focused']):
            equip(k+('b' if i else ''),mid/f['poster'],f['weapon'],f['stigmata_set'])
        role(k,mid/row['expansion_poster'],row['expansion_up'],k,k+('b' if i else ''))
    for r in json.loads(load(root/'2.5–2.9/主题清单.json'))['records']:
        k=r['version'].replace('.','')
        path=root.parent/r['file']
        if '第二期' in path.name: k+='s'
        if r['type']=='扩充':
            role(k,path,[r['main'],r['secondary']],k,k[:2]+'b')
        elif r['type']=='精准':
            equip(k+('b' if 'B' in path.stem else ''),path,r['weapon'],r['stigmata'])
    assert len(result)==68
    return result

if __name__=='__main__':
    out=Path(__file__).resolve().parents[2]/'server29/fixtures/supply_themes.json'
    out.write_text(json.dumps(generate(*map(Path,sys.argv[1:])),ensure_ascii=False,indent=2)+'\n','utf8')
def stage_posters(archive, root):
    """Add the user's approved PNGs to a staged GM archive without modifying originals."""
    from zipfile import ZipFile, ZIP_STORED
    themes=json.loads(load(Path(__file__).resolve().parents[2]/'server29/fixtures/supply_themes.json'))
    with ZipFile(archive,'a') as target:
        for key,theme in themes.items():
            name='supply29/'+key+'.png'
            data=(root/theme['poster']).read_bytes()
            if hashlib.sha256(data).hexdigest()!=theme['sha256']:
                raise ValueError('supply poster changed: '+key)
            if name in target.namelist():
                if target.read(name)!=data:
                    raise ValueError('conflicting poster: '+key)
            else:
                target.writestr(name,data,compress_type=ZIP_STORED)
