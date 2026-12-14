"""Render exact B29 assets using the base's UnityPy and Pillow."""
import io
from collections import defaultdict

def render(plan, read, consume):
    import UnityPy
    groups = defaultdict(list)
    for name, item in plan.items():
        if item['origin'] == 'SUP':
            continue
        source = item.get('candidates', [item])[0]
        groups[item['origin'], source['path'], item.get('source_sha256') or source['sha256']].append(
            (name, source.get('ids',[item.get('id')]),item.get('mode')))
    for (origin, path, digest), rows in groups.items():
        env = UnityPy.load(read(origin,path,digest))
        objects = {obj.path_id:obj for obj in env.objects}
        for name, ids, mode in rows:
            refs = [objects[i] for i in set(ids)]
            obj, = [x for x in refs if x.type.name=='Sprite'] or refs
            value = obj.read()
            if mode == 'full texture':
                value = value.m_RD.texture.deref().read()
            buf = io.BytesIO()
            value.image.convert('RGBA').save(buf, 'PNG')
            consume(name,buf.getvalue())


