"""Resolve exact sprite paths in the local 2.9 Unity bundles."""

import argparse
import hashlib
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


_BUNDLE_SUFFIX = re.compile(r'_[0-9a-f]{32,40}\.unity3d$', re.ASCII)
_ASSET_PREFIXES = ('assets/asbres/', 'assets/resources/', 'assets/', 'resources/')


def asset_key(path):
    key = str(path).replace('\\', '/').lower()
    for prefix in _ASSET_PREFIXES:
        if key.startswith(prefix):
            key = key.removeprefix(prefix)
            break
    if key.endswith(('.png', '.jpg', '.jpeg', '.tga', '.psd', '.bmp', '.asset')):
        key = key.rsplit('.', 1)[0]
    return key


def bundle_index(roots, obb):
    index = defaultdict(list)
    for root in roots:
        for path in sorted(root.rglob('*.unity3d')):
            relative = path.relative_to(root).as_posix().lower()
            name = _BUNDLE_SUFFIX.sub('', relative)
            if name == relative:
                continue
            index[name].append((None, path))
    if obb:
        prefix = 'assets/asb/android/'
        for member in sorted(obb.namelist()):
            if not member.lower().startswith(prefix):
                continue
            relative = member.lower().removeprefix(prefix)
            name = _BUNDLE_SUFFIX.sub('', relative)
            if name != relative:
                index[name].append((obb, member))
    return index


def bundle_refs(environment, wanted):
    """Select actual Sprites when the same path also names its source texture."""
    matches = defaultdict(list)
    for obj in environment.objects:
        if obj.type.name != 'AssetBundle':
            continue
        for path, info in obj.read_typetree()['m_Container']:
            key = asset_key(path)
            if key not in wanted:
                continue
            ptr = info['asset']
            if ptr['m_FileID'] != 0:
                continue
            target = obj.assets_file.objects[ptr['m_PathID']]
            if target.type.name in ('Sprite', 'Texture2D'):
                matches[key].append(target)
    return matches


def resolve_artwork(paths, *bundle_roots, obb_path=None):
    """Return path → PNG plus a list of exact lookups the local bundles cannot satisfy."""
    pending = defaultdict(set)
    for path in paths:
        pending[asset_key(path)].add(path)
    roots = tuple(Path(root) for root in bundle_roots)
    if obb_path is not None:
        with ZipFile(obb_path) as obb:
            return _resolve(pending, bundle_index(roots, obb))
    return _resolve(pending, bundle_index(roots, None))


def _resolve(pending, lookup):
    import UnityPy

    planned = defaultdict(set)
    failures = {}
    for key in sorted(pending):
        prefix = key
        for _ in PurePosixPath(key).parts:
            bundles = lookup.get(prefix)
            if bundles:
                for bundle in bundles:
                    planned[bundle].add(key)
                break
            prefix = prefix.rsplit('/', 1)[0]
    images = {}
    for (archive, bundle), wanted in planned.items():
        wanted -= images.keys()
        if not wanted:
            continue
        source = archive.read(bundle) if archive else str(bundle)
        environment = UnityPy.load(source)
        refs = bundle_refs(environment, wanted)
        for key, candidates in refs.items():
            if any(target.type.name == 'Sprite' for target in candidates):
                candidates = [target for target in candidates if target.type.name == 'Sprite']
            distinct = {target.path_id: target for target in candidates}
            name = PurePosixPath(str(bundle).replace('\\', '/')).name
            if len(distinct) != 1:
                failures[key] = f'ambiguous sprites in {name}'
                continue
            sprite = next(iter(distinct.values())).read()
            try:
                image = sprite.image.convert('RGBA')
                with BytesIO() as pattern:
                    image.save(pattern, format='PNG')
                    images[key] = pattern.getvalue()
            except (KeyError, ValueError, OSError) as error:
                failures[key] = f'{name}: {error}'
    return ({path: images[key] for key in sorted(images) for path in sorted(pending[key])},
            {path: failures.get(key, 'no exact sprite in the selected local bundles')
             for key in sorted(pending.keys() - images.keys()) for path in sorted(pending[key])})


def catalog_targets(prototype, story, alternatives):
    for row in prototype['catalog']:
        path = row.get('iconPath') or ''
        yield row, 'icon', path, alternatives.get((row['cat'], row['id']), '')
    for row in prototype['avatars'].values():
        yield row, 'icon', row['iconPath'], ''
    for row in prototype['extra']:
        yield row, 'cover', row['coverPath'], ''
    for row in story['chapters']:
        yield row, 'cover', row['coverPath'], ''


def attach_artwork(prototype, story, alternatives, output, bundle_roots, obb_path=None):
    targets = list(catalog_targets(prototype, story, alternatives))
    paths = {path for _, _, path, _ in targets if path and path != '0'}
    images, missing = resolve_artwork(paths, *bundle_roots, obb_path=obb_path)
    alternate_paths = {fallback for _, _, path, fallback in targets if path not in images and fallback}
    secondary, secondary_missing = resolve_artwork(alternate_paths, *bundle_roots, obb_path=obb_path)
    files, fallbacks, incomplete = {}, [], []
    for row, key, path, fallback in targets:
        row.pop(key, None)
        resolved = path if path in images else fallback
        data = images.get(resolved) or secondary.get(resolved)
        if not data:
            incomplete.append({'id': row.get('id'), 'name': row.get('name'), 'category': row.get('cat', key),
                               'path': path, 'reason': missing.get(path) or '2.9 table has no icon path',
                               'alternate': fallback, 'alternate_reason': secondary_missing.get(fallback)})
            continue
        if resolved != path:
            fallbacks.append({'id': row.get('id'), 'path': path, 'resolved': resolved})
        name = 'prototype-assets/' + asset_key(resolved) + '.png'
        row[key] = name
        files[name] = data
    prototype['chapterCovers'] = {str(row['id']): row['cover'] for row in story['chapters'] if row.get('cover')}
    prototype['images'] = {row['name']: row['icon'] for row in prototype['catalog'] if row.get('icon')}
    with ZipFile(output, 'w') as archive:
        for path, data in sorted(files.items()):
            archive.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
    return {'requested_rows': len(targets), 'images': len(files), 'fallbacks': fallbacks, 'missing': incomplete}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--cab', type=Path, required=True)
    parser.add_argument('--unitypy-path', type=Path, required=True)
    parser.add_argument('--bundle-root', type=Path, action='append', required=True)
    parser.add_argument('--obb', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--cn30-apk', type=Path)
    parser.add_argument('--cn33-root', type=Path)
    parser.add_argument('--tw25-obb', type=Path)
    parser.add_argument('--cn19-apk', type=Path)
    parser.add_argument('--sea24-package', type=Path)
    parser.add_argument('--resource-tools', type=Path, help='directory containing server19_resources.py')
    parser.add_argument('--fallback-manifest', type=Path)

    args = parser.parse_args()
    sys.path.insert(0, str(args.unitypy_path))
    from table29 import read_tables

    tables = (
        ('MaterialData', '材料', 'imagePath'),
        ('StigmataData', '圣痕', 'smallIcon'),
    )
    source = read_tables(args.cab, ('MaterialData', 'StigmataData', 'WeaponData', 'EquipFragData', 'TextMap'))
    alternatives = {(kind, row['ID']): row[column] for table, kind, column in tables
                    for row in source[table] if row.get(column) and row[column] != '0'}
    gear_icons = {row['ID']: row['iconPath'] for table in ('WeaponData', 'StigmataData')
                  for row in source[table] if row.get('iconPath') and row['iconPath'] != '0'}
    for row in source['EquipFragData']:
        icon = gear_icons.get(row['equipment'])
        if icon:
            alternatives.setdefault(('材料', row['fragID']), icon)
    prototype_path = args.assets / 'prototype-data.json'
    story_path = args.assets / 'story-data.json'
    prototype = json.loads(prototype_path.read_text(encoding='utf8'))
    story = json.loads(story_path.read_text(encoding='utf8'))
    report = attach_artwork(prototype, story, alternatives, args.assets / 'artwork.zip', args.bundle_root, args.obb)
    fallback_args = (args.cn30_apk, args.cn33_root, args.tw25_obb, args.cn19_apk, args.sea24_package, args.resource_tools, args.fallback_manifest)
    if any(fallback_args):
        if not all(fallback_args): parser.error('all fallback inputs and --fallback-manifest are required together')
        from artwork_fallback29 import attach
        fallback = attach(prototype, alternatives, args.assets / 'artwork.zip', *fallback_args[:-1])
        retired = next(row for row in source['MaterialData'] if row['ID'] == 9011)
        title_key = retired['displayTitle']
        title = source['TextMap'].get(title_key)
        if title != '导师功勋 - 废弃':
            raise ValueError('9011 retirement evidence changed')
        fallback['retired'] = [{'id': 9011, 'table': 'MaterialData', 'title_key': title_key,
                                'title': title, 'cab_sha256': hashlib.sha256(args.cab.read_bytes()).hexdigest(),
                                'decision': 'excluded from artwork completeness'}]
        fallback['missing'] = [row for row in fallback['missing'] if row['id'] != 9011]
        args.fallback_manifest.parent.mkdir(parents=True, exist_ok=True)
        args.fallback_manifest.write_text(json.dumps(fallback, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        report['fallback_manifest'] = str(args.fallback_manifest)
        report['missing'] = fallback['missing'] + [r for r in report['missing'] if r['category'] != '材料']
        report['retired'] = fallback['retired']
    report['base_images'] = report['images']
    with ZipFile(args.assets / 'artwork.zip') as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError('duplicate artwork paths')
        report['images'] = len(names)
    for path, value in ((prototype_path, prototype), (story_path, story), (args.report, report)):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f"base_images={report['base_images']} images={report['images']} "
          f"missing={len(report['missing'])} retired={len(report.get('retired', []))}")


if __name__ == '__main__':
    main()
