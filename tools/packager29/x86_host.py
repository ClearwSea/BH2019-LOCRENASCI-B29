"""Build only the B29 x86 integration host, offline, from a compatible 1.1.1 base."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]

# Chaquopy resolves its target classifiers through the buildscript classpath.
# Keep this small repository private to the temporary host build.
REPOSITORY = """buildscript {
 repositories {
  maven {
   url = uri(rootProject.file('../maven'))
   content {
    includeModule 'com.chaquo.python.runtime','chaquopy'
    includeModule 'com.chaquo.python.runtime','libchaquopy_java'
    includeModule 'com.chaquo.python','target'
   }
  }
 }
}
"""


def stage_dependencies(base, destination):
    tools = (base / 'tools').resolve()
    seen = set()
    for entry in json.loads((base / 'x86-dependencies.json').read_bytes())['files']:
        if not entry['path'].startswith('android/gradle-user/'):
            continue
        artifact = (tools / entry['path']).resolve()
        if not artifact.is_relative_to(tools):
            raise ValueError('Unexpected tool path')
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('Base dependency mismatch: ' + artifact.name)
        version = artifact.parents[1]
        group, module = version.parent.parent.name, version.parent.name
        seen.add((group, module))
        folder = destination / group.replace('.', '/') / module / version.name
        folder.mkdir(parents=True, exist_ok=True)
        for file in version.glob('*/*'):
            if file.suffix == '.pom' or file == artifact or file.name.endswith('-stdlib-pyc.zip'):
                shutil.copyfile(file, folder / file.name)
    if seen != {('com.chaquo.python.runtime', 'chaquopy'),
                ('com.chaquo.python.runtime', 'libchaquopy_java'),
                ('com.chaquo.python', 'target')}:
        raise ValueError('Incomplete x86 dependencies')


def build(base, out):
    out.mkdir(exist_ok=False, parents=True)
    stage_dependencies(base, out / 'maven')
    project = out / 'probe'
    shutil.copytree(ROOT / 'android-host29', project,
                    ignore=shutil.ignore_patterns('.gradle', 'build', 'local.properties', '__pycache__'))
    for name in ('build.gradle', 'app/build.gradle'):
        file = project / name
        text = file.read_text('utf8')
        if name.startswith('app/'):
            if text.count("abiFilters 'armeabi-v7a'") != 1:
                raise ValueError('Unexpected ABI configuration')
            text = text.replace("abiFilters 'armeabi-v7a'", "abiFilters 'x86'")
        file.write_text(REPOSITORY + text, 'utf8')
    for folder in ('assets', 'work', 'tmp'):
        (out / folder).mkdir()
    android = base / 'tools/android'
    env = os.environ.copy()
    env.update(JAVA_HOME=str(next((android / 'jdk').glob('jdk-17*'))),
               ANDROID_HOME=str(android / 'sdk'), ANDROID_SDK_ROOT=str(android / 'sdk'),
               ANDROID_USER_HOME=str(out / 'android-user'), GRADLE_USER_HOME=str(out / 'cache'),
               GRADLE_RO_DEP_CACHE=str(android / 'gradle-user/caches'),
               P10A_BUILD_PYTHON=str(android / 'python311/tools/python.exe'),
               TEMP=str(out / 'tmp'), TMP=str(out / 'tmp'))
    command = [android / 'gradle/gradle-8.9/bin/gradle.bat', '-p', project,
               '--project-cache-dir', out / 'project-cache',
               f"-Pp10aWorkDir={out / 'work'}", f"-Pp10aAssetsDir={out / 'assets'}",
               '--offline', '--no-daemon', '--console=plain', 'assembleDebug']
    with (out / 'gradle.log').open('wb') as log:
        subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    result = out / 'work/app/outputs/apk/debug/app-debug.apk'
    with ZipFile(result) as host:
        host.getinfo('lib/x86/libpython3.11.so')
        if any('armeabi' in name or 'x86_64' in name for name in host.namelist()):
            raise ValueError('Mixed host')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    print(build(args.base.resolve(), args.out.resolve()))
