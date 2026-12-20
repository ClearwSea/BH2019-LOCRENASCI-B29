"""B29 V0.3.0 release media, for maintainers only. No videos are stored in source."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import argparse
import hashlib
import json
import tempfile

PACK = Path(__file__).resolve().parents[1] / 'packager29'
PREVIOUS = '2687d2acdfd1ecdbc52644eb7f8ff02ed05c480fdd47b2a76e510bba680df0ea'
SUPPLEMENT = 'a23996ec98e2a4fd3ca8c1a3fbcb269204f6c0e8f6af8fcee28266e4029472ed'
MEDIA = '3e60108acdc3a9b51e429b0333e0c9c582a1e266861d9bf094ae77f31ddd5cea'
INDEX = '3aa9b517a78333a636cfaf1ad94122c7be1313ed2b4a5d62c707f5d1ab3f92cd'
SUP_NAME = 'BH2019-LOCRENASCI-B29-Supplements-v0.3.0.zip'
INDEX_NAME = 'assets/client-resources.json'
VIDEO = 'external/assets/Video/'
VERSION_LIST = VIDEO + 'Version.txt'


def digest(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def checked(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Unexpected content for ' + name)
    return data


def video_files():
    clips = json.loads((PACK / 'cn_story_video.json').read_bytes())
    items = {VIDEO + name: value for name, value in clips.items()}
    items[VIDEO + 'PV.mp4'] = 'c56ba20d8715cc68e916ce81d87e8451189a8b921f9c4e68c63cca5cd58b5d51'
    items[VERSION_LIST] = '43ab69119a3a583f7f68d60bc9178601ef2cc2b245b34291b20d4c73ff938355'
    return items


def package(previous, resources, out):
    """Keep the old objects, adding only the reviewed external movies and their index."""
    if digest(previous) != PREVIOUS:
        raise ValueError('Expected the original V0.1.0 supplement')
    out.mkdir(parents=True, exist_ok=True)
    target = out / SUP_NAME
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        candidate = Path(folder) / SUP_NAME
        with ZipFile(previous) as old, ZipFile(resources) as media, ZipFile(candidate, 'x') as dest:
            if len(set(media.namelist())) != len(media.namelist()):
                raise ValueError('Duplicate resource path')
            doc = json.loads(old.read('supplements.json'))
            doc['version'] = '0.3.0'
            for name in old.namelist():
                if name != 'supplements.json':
                    dest.writestr(ZipInfo(name), old.read(name), compress_type=8, compresslevel=6)
            for path, value in video_files().items():
                key = 'objects/' + value
                raw = checked(media.read(path), value, path)
                if key not in doc['files']:
                    dest.writestr(ZipInfo(key), raw, compress_type=8, compresslevel=6)
                    doc['files'][key] = len(raw)
                doc['uses']['media/' + path] = value
            data = json.dumps(doc, ensure_ascii=False, separators=(',', ':')).encode()
            dest.writestr(ZipInfo('supplements.json'), data, compress_type=8, compresslevel=6)
        if digest(candidate) != SUPPLEMENT:
            raise ValueError('Supplement does not match the reviewed V0.3.0 package')
        candidate.rename(target)
    return target


def index_and_media(original, supplement, plan=None):
    """Build the same ordered list for the APK, the external archive and its recipe."""
    if digest(supplement) != SUPPLEMENT:
        raise ValueError('Expected the V0.3.0 supplement')
    index = json.loads(original)
    rows = {row['path']: row for row in index['entries']}
    if len(rows) != 245 or len(index['entries']) != len(rows) or VERSION_LIST not in rows:
        raise ValueError('Expected the original 245-entry B29 resource index')
    if plan is not None and list(plan['media']) != list(rows):
        raise ValueError('Original archive order differs from the APK index')
    with ZipFile(supplement) as source:
        raw = source.read('supplements.json')
        doc = json.loads(raw)
        if plan is not None:
            plan['supplements'] = hashlib.sha256(raw).hexdigest()
            plan['refs']['media'] = MEDIA
        for path, value in video_files().items():
            if doc['uses'].get('media/' + path) != value:
                raise ValueError('Incorrect supplement mapping for ' + path)
            size = doc['files']['objects/' + value]
            rows[path] = dict(path=path, size=size, sha256=value, pack='video')
            if plan is not None:
                plan['media'][path] = dict(size=size, sha256=value, route='SUP.media')
                # Retain the original layout of Version.txt and the OBB. The new
                # clips use stored data, a fixed DOS timestamp and normal local headers.
                if path != VERSION_LIST:
                    plan['layouts']['media'][path] = [0, [1980, 1, 1, 0, 0, 0], 0o600 << 16, 0, 20, 20, 0]
    index['entries'] = list(rows.values())
    data = json.dumps(index, ensure_ascii=False, indent=2).replace('\n', '\r\n').encode()
    return checked(data, INDEX, INDEX_NAME)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('previous', 'resources', 'out'):
        parser.add_argument(key, type=Path)
    print(package(**vars(parser.parse_args())))
