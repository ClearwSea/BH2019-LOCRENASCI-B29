"""Add the Memory Arena banners linked by the CN 2.9 Boss table."""

import argparse
from collections import defaultdict
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from artwork29 import asset_key, bundle_index, bundle_refs
from table29 import read_tables


def add_banners(cab, cn, base, output, report):
    import UnityPy
    from PIL import Image

    rows = read_tables(cab, ('ExBossMonsterData',))['ExBossMonsterData']
    prefix = 'spriteoutput/openworld/questbossicon'
    references = defaultdict(list)
    for row in rows:
        path = asset_key(row['ImagePath'])
        if not path.startswith(prefix + '/'):
            raise ValueError('unexpected ExBoss banner path: ' + path)
        references[path].append(row['BossId'])
    index = bundle_index((cn/'StreamingAsb/android', cn/'Resources'), None)
    [(_, bundle)] = index[prefix]
    found = bundle_refs(UnityPy.load(str(bundle)), set(references))
    if found.keys() != references.keys():
        raise ValueError('missing AssetBundle banner: ' + ', '.join(references.keys() - found.keys()))
    with bundle.open('rb') as stream:
        bundle_sha = file_digest(stream, 'sha256').hexdigest()

    banners = {}
    receipts = []
    for path in sorted(references):
        [obj] = [obj for obj in found[path] if obj.type.name == 'Sprite']
        sprite = obj.read()
        texture = sprite.m_RD.texture.deref().read()
        image = texture.image.convert('RGBA')
        name = path.rsplit('/', 1)[1]
        if sprite.m_Name.lower() != name or texture.m_Name.lower() != name or image.size != (256, 100):
            raise ValueError('unexpected full banner texture: ' + path)
        with BytesIO() as stream:
            image.save(stream, 'PNG')
            data = stream.getvalue()
        with Image.open(BytesIO(data)) as decoded:
            if decoded.format != 'PNG' or decoded.size != (256, 100):
                raise ValueError('invalid packaged image: ' + path)
            decoded.load()
        member = 'prototype-assets/' + path + '.png'
        banners[member] = data
        receipts.append({'member': member, 'source_version': 'CN 2.9', 'source_path': str(bundle),
                         'source_sha256': bundle_sha, 'source_asset': path, 'sprite_id': obj.path_id,
                         'boss_ids': sorted(references[path]), 'size_px': [256, 100],
                         'sha256': sha256(data).hexdigest()})

    if base.resolve() == output.resolve():
        raise ValueError('artwork output must differ from the input')
    with ZipFile(base) as existing:
        names = existing.namelist()
        if len(names) != len(set(names)) or not banners.keys().isdisjoint(names):
            raise ValueError('duplicate artwork member')
        with ZipFile(output, 'x') as result:
            for info in existing.infolist():
                result.writestr(info, existing.read(info))
            for member, data in banners.items():
                result.writestr(ZipInfo(member), data, compress_type=ZIP_DEFLATED)
    report.write_text(json.dumps(receipts, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(receipts)} original CN 2.9 banners for {len(rows)} Boss table rows')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('cab', 'cn', 'base', 'output', 'report', 'unitypy-path'):
        parser.add_argument('--' + option, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.unitypy_path))
    add_banners(args.cab, args.cn, args.base, args.output, args.report)
