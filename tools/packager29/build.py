"""Build the ARMv7 host and stage its local Python runtime assets."""

import argparse
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import copy
import struct
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
WORK_ROOT = Path(os.environ.get("BH3_B29_WORK") or ROOT / "build") / "bh3-2019-build/p10a"
HOST_DIR = ROOT / "android-host29"
ARCHIVE_NAME = "server29-runtime.zip"
MANIFEST_NAME = "server29-runtime.json"
HOST_ID = "local.bh3.locrenasci.s29"
DISPATCH_URL = "http://127.0.0.1:32989/query_dispatch"
PACKAGE_ID = 'local.bh3.locrenasci.s29'
SPLIT = "assets/bin/Data/sharedassets0.assets.split"


def channel_urls(text):
    match = re.search(r'"DispatchUrls"\s*:\s*\[([^]]*)\]', text, re.DOTALL)
    if not match:
        raise ValueError("ChannelConfig DispatchUrls missing")
    return re.findall(r'"([^"\r\n]+)"', match.group(1))


def patch_dispatch(base, output, unitypy_path):
    """Edit the existing Unity TextAsset through UnityPy, preserving its raw bytes."""
    sys.path.insert(0, str(unitypy_path))
    import UnityPy
    with ZipFile(base) as apk:
        parts = [apk.read(SPLIT + str(i)) for i in (0, 1)]
    env = UnityPy.load(b''.join(parts))
    obj = next(o for o in env.objects if o.path_id == 7 and o.type.name == 'TextAsset')
    asset = obj.read()
    if asset.m_Name != 'ChannelConfig':
        raise ValueError('Unexpected pathID 7')
    old = channel_urls(asset.m_Script)
    if len(old) != 2 or len(set(old)) != 1 or old[0] != 'http://127.0.0.1:8899/query_dispatch':
        raise ValueError(f'Unexpected DispatchUrls: {old!r}')
    raw = obj.get_raw_data()
    before = ('"' + old[0] + '"').encode()
    after = ('"' + DISPATCH_URL + '"').encode()
    if raw.count(before + b' ') != 2:
        raise ValueError('Unexpected raw DispatchUrls count')
    raw = raw.replace(before + b' ', after)
    obj.set_raw_data(raw)
    result = env.file.save()
    reread = UnityPy.load(result)
    check = next(o.read() for o in reread.objects if o.path_id == 7)
    if check.m_Name != 'ChannelConfig' or channel_urls(check.m_Script) != [DISPATCH_URL] * 2:
        raise ValueError('Dispatch readback failed')
    output.mkdir(parents=True, exist_ok=False)
    split_at = len(parts[0])
    manifest = []
    for i, data in enumerate((result[:split_at], result[split_at:])):
        if data == parts[i]:
            continue
        name = f'sharedassets0.assets.split{i}'
        (output / name).write_bytes(data)
        manifest.append({'member': SPLIT + str(i), 'path': name,
                         'sha256': hashlib.sha256(data).hexdigest()})
    write_json(output / 'merge-manifest.json', manifest)
    return manifest


def build_media(source, audio_base, output):
    output.mkdir(parents=True, exist_ok=False)
    video = source / 'Video'
    audio = source / 'Audio/GeneratedSoundBanks/Android'
    files = [(p, 'external/assets/Video/' + p.name) for p in sorted(video.iterdir()) if p.is_file()]
    files += [(p, 'external/assets/Audio/GeneratedSoundBanks/Android/' + p.name) for p in sorted(audio.iterdir()) if p.is_file()]
    files += [(audio_base / name, 'external/assets/Audio/GeneratedSoundBanks/Android/' + name) for name in ('Init.bnk', 'AUDIO_Default.pck')]
    if len([1 for _, n in files if n.lower().endswith('.mp4')]) != 219:
        raise ValueError('Expected 219 P3 video files')
    entries = []
    with ZipFile(output / 'client-resources.zip', 'x') as bundle:
        for path, name in files:
            if not path.is_file():
                raise FileNotFoundError(path)
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            with path.open('rb') as src, bundle.open(info, 'w', force_zip64=True) as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            entries.append({'path': name, 'size': path.stat().st_size, 'sha256': read_digest(path), 'pack': 'video'})
    write_json(output / 'client-resources.json', {'entries': entries})
    return entries


def apply_launcher_config(tree, fmt):
    chunks = []
    count = 0
    for chunk in tree.chunks:
        if struct.unpack_from('<H', chunk)[0] == 0x102 and tree.text(fmt.u32(chunk, 20)) == 'activity':
            attrs = [chunk[p:p + 20] for p in tree.attrs(chunk)]
            if any(tree.text(fmt.u32(a, 4)) == 'name' and a[15] == 3 and
                   tree.text(fmt.u32(a, 16)) == 'local.bh3.server19probe.GmProbeLauncher' for a in attrs):
                attrs = [a for a in attrs if tree.text(fmt.u32(a, 4)) != 'configChanges']
                attrs.append(tree.attribute('configChanges', 0xDA0, 0x0101001f, 0x11))
                chunk = tree.element('activity', attrs)[0]
                count += 1
        chunks.append(chunk)
    if count != 1:
        raise ValueError('expected exactly one GmProbeLauncher activity')
    tree.chunks = chunks


APP_LABEL = '崩坏3·2019 独立版'


def apply_brand(tree, fmt):
    # Both the JP application and game activity reference the old title.
    labels = set()
    for chunk in tree.chunks:
        if struct.unpack_from('<H', chunk)[0] != 0x102:
            continue
        tag = tree.text(fmt.u32(chunk, 20))
        if tag not in ('application', 'activity'):
            continue
        for pos in tree.attrs(chunk):
            if tree.text(fmt.u32(chunk, pos+4)) != 'label' or fmt.u32(chunk,pos+16) != 0x7f0700d6:
                continue
            index = tree.index(APP_LABEL)
            struct.pack_into('<IHBBI', chunk, pos+8, index, 8, 0, 3, index)
            labels.add(tag)
    if labels != {'application','activity'}:
        raise ValueError('Unexpected JP 190 application labels')


def launcher_icons():
    result = {}
    for dpi, size in zip(('l','m','h','xh','xxh','xxxh'), (36,48,72,96,144,192)):
        path = f'res/drawable-{dpi}dpi-v4/app_icon'
        for suffix, width in [('',size), ('_background',size*9//4)]:
            if suffix and dpi == 'l':
                continue
            result[path+suffix+'.png'] = (ROOT/'tools/packager29/brand'/f'{width}.png').read_bytes()
    return result


def merge_host(game, host, output, legacy_path, hero_zip, media_manifest=None):
    """Merge the existing ARMv7 wrapper into the localized game APK."""
    spec = importlib.util.spec_from_file_location('p10a_legacy_manifest', legacy_path)
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    with ZipFile(game) as src, ZipFile(host) as wrapper, ZipFile(hero_zip) as hero, ZipFile(output, 'x') as dst:
        icons = launcher_icons()
        if not icons.keys() <= set(src.namelist()):
            raise ValueError('JP launcher icon set is incomplete')
        names = set()
        # Place wrapper dex files first so offline overrides (e.g. GoogleBilling) take precedence in ART.
        dex_index = 1
        def alloc_dex_name():
            nonlocal dex_index
            n = 'classes.dex' if dex_index == 1 else f'classes{dex_index}.dex'
            dex_index += 1
            return n
        wrapper_dex = sorted(
            (i for i in wrapper.infolist() if not i.is_dir() and re.fullmatch(r'classes\d*\.dex', i.filename)),
            key=lambda i: int(re.search(r'\d+', i.filename)[0]) if re.search(r'\d+', i.filename) else 1,
        )
        for item in wrapper_dex:
            name = alloc_dex_name()
            with wrapper.open(item) as source, dst.open(name, 'w') as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
            names.add(name)
        for item in src.infolist():
            name = item.filename
            if item.is_dir() or name.startswith('lib/x86/') or (name.upper().startswith('META-INF/') and name.upper().endswith(('.RSA', '.DSA', '.EC', '.SF', 'MANIFEST.MF'))):
                continue
            if re.fullmatch(r'classes\d*\.dex', name):
                name = alloc_dex_name()
                with src.open(item) as source, dst.open(name, 'w') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                names.add(name)
                continue
            if name in names:
                raise ValueError('duplicate game member: ' + name)
            names.add(name)
            if name == 'AndroidManifest.xml':
                manifest = legacy.manifest_bytes(src.read(item))
                spec2 = importlib.util.spec_from_file_location('p10a_manifest_format', legacy.REFERENCE)
                fmt = importlib.util.module_from_spec(spec2)
                spec2.loader.exec_module(fmt)
                tree = fmt.Manifest(manifest)
                changed = 0
                for chunk in tree.chunks:
                    if struct.unpack_from('<H', chunk)[0] != 0x102:
                        continue
                    tag = tree.text(fmt.u32(chunk, 20))
                    for pos in tree.attrs(chunk):
                        key = tree.text(fmt.u32(chunk, pos + 4))
                        if chunk[pos + 15] != 3:
                            continue
                        value = tree.text(fmt.u32(chunk, pos + 16))
                        replacement = None
                        if tag == 'manifest' and key == 'package' and value == 'com.miHoYo.bh3rdJP':
                            replacement = PACKAGE_ID
                            changed += 1
                        elif key == 'authorities' and value and 'com.miHoYo.bh3rdJP' in value:
                            replacement = value.replace('com.miHoYo.bh3rdJP', PACKAGE_ID)
                        if replacement is not None:
                            index = tree.index(replacement)
                            struct.pack_into('<I', chunk, pos + 8, index)
                            struct.pack_into('<I', chunk, pos + 16, index)
                if changed != 1:
                    raise ValueError('Unexpected game package name')
                apply_launcher_config(tree, fmt)
                apply_brand(tree, fmt)
                dst.writestr(copy.copy(item), tree.encode())
            elif name in icons:
                dst.writestr(copy.copy(item), icons[name])
            else:
                with src.open(item) as source, dst.open(copy.copy(item), 'w') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
        for item in wrapper.infolist():
            name = item.filename
            if item.is_dir() or re.fullmatch(r'classes\d*\.dex', name):
                continue
            if not name.startswith(('assets/', 'lib/armeabi-v7a/')):
                continue
            if name in names:
                if src.read(name) != wrapper.read(item):
                    raise ValueError('host/game member collision: ' + name)
                continue
            with wrapper.open(item) as source, dst.open(name, 'w') as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
            names.add(name)
        hero_name = 'assets/launcher-hero-bg.png'
        hero_data = hero.read('images/launcher/hero-bg.png')
        if len(hero_data) != 1299323:
            raise ValueError('unexpected launcher hero size')
        if hero_name in names:
            if wrapper.read(hero_name) != hero_data:
                raise ValueError('host launcher hero differs from supplied asset')
        else:
            dst.writestr(hero_name, hero_data)
        if media_manifest:
            if 'assets/client-resources.json' in names:
                raise ValueError('host already has media manifest')
            dst.writestr('assets/client-resources.json', media_manifest.read_bytes())
    legacy.verify_apk_manifest(output)
REQUIRED_RUNTIME = ("frame29.py", "game29.py", "handshake29.py", "save29.py", "server29.py", "schema29_r2b2.json")


def read_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def runtime_files(server=ROOT / "server29"):
    for name in REQUIRED_RUNTIME:
        if not (server / name).is_file():
            raise FileNotFoundError(server / name)
    if not (server / 'modules29').is_dir() or not (server / 'fixtures').is_dir():
        raise FileNotFoundError('server29 modules29 and fixtures directories are required')
    paths = [*(server / name for name in REQUIRED_RUNTIME),
             *(server / 'modules29').rglob('*.py'),
             *(p for p in (server / 'fixtures').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')]
    return sorted(path.relative_to(server).as_posix() for path in paths)


def stage_runtime(assets, server=ROOT / "server29"):
    files = runtime_files(server)
    assets.mkdir(parents=True)
    archive = assets / ARCHIVE_NAME
    entries = []
    with ZipFile(archive, "x") as bundle:
        for path in files:
            data = (server / path).read_bytes()
            member = f"server29/{path}"
            bundle.writestr(ZipInfo(member), data, compress_type=ZIP_DEFLATED)
            entries.append({"path": member, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    manifest = assets / MANIFEST_NAME
    write_json(manifest, {"entries": entries, "archive_sha256": read_digest(archive)})
    return archive, manifest


def verify_runtime_source(manifest, server=ROOT / 'server29'):
    records = json.loads(manifest.read_text(encoding='utf-8'))['entries']
    expected = {'server29/' + path for path in runtime_files(server)}
    if len(records) != len(expected) or {r['path'] for r in records} != expected:
        raise ValueError('server29 source member set changed during build')
    for row in records:
        path = server / row['path'].removeprefix('server29/')
        if path.stat().st_size != row['size'] or read_digest(path) != row['sha256']:
            raise ValueError('server29 source changed during build: ' + row['path'])


def checked_log(command, logfile, env):
    with logfile.open("wb") as stream:
        result = subprocess.run([str(part) for part in command], env=env, stdout=stream,
                                stderr=subprocess.STDOUT, check=False)
    if result.returncode:
        raise RuntimeError(f"{command[0]} exited {result.returncode}. See {logfile}")
    return logfile.read_text(encoding="utf-8", errors="replace")


def verify_host(apk, assets, build_tools, output, env):
    signature = checked_log(
        [build_tools / "apksigner.bat", "verify", "--verbose", apk],
        output / "apksigner.log", env,
    )
    if "Verified using v2 scheme (APK Signature Scheme v2): true" not in signature:
        raise ValueError("Host APK signature verification did not report v2")
    metadata = checked_log(
        [build_tools / "aapt.exe", "dump", "badging", apk], output / "aapt.log", env,
    )
    expected = rf"^package: name='{re.escape(HOST_ID)}' versionCode='190' versionName='2\.9\.0'"
    if not re.search(expected, metadata, re.MULTILINE):
        raise ValueError("Host APK identity or version differs from the expected metadata")
    if not re.search(r"^native-code: 'armeabi-v7a'[ \t]*$", metadata, re.MULTILINE):
        raise ValueError("Host APK native ABI does not match ARMv7")
    if not re.search(r"^launchable-activity: name='local\.bh3\.server19probe\.GmProbeLauncher'",
                     metadata, re.MULTILINE):
        raise ValueError("Host APK launcher activity differs from the expected entry point")
    with ZipFile(apk) as package:
        package.getinfo("lib/armeabi-v7a/libpython3.11.so")
        with ZipFile(BytesIO(package.read("assets/chaquopy/app.imy"))) as python_app:
            if not {"r29_entry", "process_guard"}.issubset(
                Path(name).stem for name in python_app.namelist()
            ):
                raise ValueError("Host APK is missing embedded Python entry modules")
        for name in (ARCHIVE_NAME, MANIFEST_NAME):
            if package.read(f"assets/{name}") != (assets / name).read_bytes():
                raise ValueError(f"Embedded runtime member differs: {name}")


def build_host(args, output, assets):
    work = output / "android-build"
    work.mkdir()
    cache = output / "gradle-user"
    env = os.environ.copy()
    env.update(
        JAVA_HOME=str(args.java_home), ANDROID_HOME=str(args.android_sdk),
        ANDROID_SDK_ROOT=str(args.android_sdk), ANDROID_USER_HOME=str(output / "android-user"),
        GRADLE_USER_HOME=str(cache), P10A_BUILD_PYTHON=str(args.python311),
        TEMP=str(work), TMP=str(work),
    )
    if args.gradle_cache:
        env['GRADLE_RO_DEP_CACHE'] = str(args.gradle_cache / 'caches')
    checked_log(
        [args.gradle, "-p", HOST_DIR, "--project-cache-dir", work / "project-cache",
         f"-Pp10aWorkDir={work}", f"-Pp10aAssetsDir={assets}",
         "--offline", "--no-daemon", "--console=plain", "assembleDebug"],
        output / "gradle.log", env,
    )
    apk = work / "app/outputs/apk/debug/app-debug.apk"
    verify_host(apk, assets, args.android_sdk / "build-tools/35.0.0", output, env)
    final = output / "host29-debug.apk"
    shutil.copyfile(apk, final)
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help=f"new subdirectory of {WORK_ROOT}")
    parser.add_argument("--stage-only", action="store_true", help="only prepare runtime assets")
    parser.add_argument("--patch-dispatch", type=Path, help="P3 APK input; generate a tools/apk merge manifest")
    parser.add_argument("--unitypy-path", type=Path, help="directory containing UnityPy and its dependencies")
    parser.add_argument("--merge-game", type=Path, help="localized APK with patched Dispatch")
    parser.add_argument("--host-apk", type=Path)
    parser.add_argument("--legacy-manifest", type=Path, help="2.4 build_r18_standalone.py manifest implementation")
    parser.add_argument("--hero-zip", type=Path)
    parser.add_argument("--media-manifest", type=Path)
    parser.add_argument("--media-source", type=Path, help="P3 source assets directory")
    parser.add_argument("--audio-base", type=Path, help="P3 JP positive-control audio directory")
    parser.add_argument("--gradle", type=Path)
    parser.add_argument("--gradle-cache", type=Path, help="existing Gradle user home for offline cache seeding")
    parser.add_argument("--java-home", type=Path)
    parser.add_argument("--android-sdk", type=Path)
    parser.add_argument("--python311", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if WORK_ROOT.resolve() not in output.parents:
        parser.error(f"--output must be a new directory below {WORK_ROOT}")
    if args.patch_dispatch:
        if not args.unitypy_path or not args.unitypy_path.is_dir():
            parser.error('--patch-dispatch requires --unitypy-path')
        patch_dispatch(args.patch_dispatch, output, args.unitypy_path)
        print(f'Dispatch merge manifest: {output / "merge-manifest.json"}')
        return
    if args.media_source:
        if not args.audio_base:
            parser.error('--media-source requires --audio-base')
        build_media(args.media_source, args.audio_base, output)
        print(f'Media staged: {output}')
        return
    if args.merge_game:
        if not all(p and p.is_file() for p in (args.host_apk, args.legacy_manifest, args.hero_zip)):
            parser.error('--merge-game requires --host-apk, --legacy-manifest and --hero-zip')
        output.mkdir(parents=True, exist_ok=False)
        merged = output / 'unsigned.apk'
        merge_host(args.merge_game, args.host_apk, merged, args.legacy_manifest, args.hero_zip, args.media_manifest)
        write_json(output / 'receipt.json', [{'path': str(merged), 'size': merged.stat().st_size,
                                             'sha256': read_digest(merged)}])
        print(f'Unsigned candidate: {merged}')
        return
    if not args.stage_only:
        for option in ("gradle", "java_home", "android_sdk", "python311"):
            path = getattr(args, option)
            if path is None or not path.exists():
                parser.error(f"--{option.replace('_', '-')} must point to an existing tool path")
            setattr(args, option, path.resolve())
    output.mkdir(parents=True, exist_ok=False)
    assets = output / "assets"
    archive, manifest = stage_runtime(assets)
    artifacts = [archive, manifest]
    if not args.stage_only:
        artifacts.append(build_host(args, output, assets))
    receipt = [{"path": str(path), "size": path.stat().st_size, "sha256": read_digest(path)}
               for path in artifacts]
    write_json(output / "receipt.json", receipt)
    for item in receipt:
        print(f"{item['path']}  {item['size']} bytes  {item['sha256']}")


if __name__ == "__main__":
    main()
