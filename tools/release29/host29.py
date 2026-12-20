"""Build the Android launcher and stage audited B29 assets for a release."""
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packager29'))
import build
import media29
OBB='obb/main.190.local.bh3.locrenasci.s29.obb'
OBB_HASH='9b5650ce9129d089f6ee0241363ce9a5fb368a068238bc77d14364f5e8626a56'
OBB_SIZE=1917308294
if __name__=='__main__':
    out,base,cache,reference,supplement=map(lambda s:Path(s).resolve(),sys.argv[1:])
    assets=out/'assets'
    build.stage_runtime(assets)
    with ZipFile(reference) as z:
        for name in ('artwork.zip','launcher-hero-bg.png','prototype-data.json','story-data.json'):
            (assets/name).write_bytes(z.read('assets/'+name))
        original=z.read(media29.INDEX_NAME)
    index=media29.index_and_media(original,supplement)
    entry,=(v for v in json.loads(index)['entries'] if v['path']==OBB)
    if (entry['size'],entry['sha256'])!=(OBB_SIZE,OBB_HASH):
        raise ValueError('Original JP 190 OBB expected')
    (assets/'client-resources.json').write_bytes(index)
    tools=base/'tools/android'
    build.build_host(SimpleNamespace(gradle=tools/'gradle/gradle-8.9/bin/gradle.bat',gradle_cache=cache,
        java_home=next((tools/'jdk').glob('jdk-17*')),android_sdk=tools/'sdk',
        python311=tools/'python311/tools/python.exe'),out,assets)

