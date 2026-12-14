"""Merge exact APK member payloads into the pinned R2c APK."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

BASE_HASH = "dea6deeb162570d9525a5562b157d88c24cb6a07022752c28f68bcb8f9224f8b"

def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def signature(name):
    return re.fullmatch(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))",name) is not None

def members(archive):
    result={}
    for item in archive.infolist():
        if item.is_dir() or signature(item.filename):
            continue
        assert item.filename not in result
        with archive.open(item) as stream:
            result[item.filename]=hashlib.file_digest(stream,"sha256").hexdigest()
    return result

def verify(base_apk, apk, overlays, base_hash):
    with ZipFile(base_apk) as base, ZipFile(apk) as result:
        before, after=members(base), members(result)
    assert not before.keys()-after.keys(), before.keys()-after.keys()
    expected={name:sha_file(path) for name,path in overlays.items()}
    assert after=={**before,**expected}
    changed={name:after[name] for name in expected if before.get(name)!=after[name]}
    assert changed and set(changed)==set(expected), set(expected)-set(changed)
    return dict(apk=str(apk),sha256=sha_file(apk),entries=len(after),base_sha256=base_hash,
                replaced={n:{"before":before[n],"after":h} for n,h in changed.items() if n in before},
                added={n:h for n,h in changed.items() if n not in before},
                unchanged=len(after)-len(changed),modified_native=[n for n in changed if n.endswith(".so")])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("apk",type=Path)
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--audit",type=Path)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--base-sha256", default=BASE_HASH)
    args=parser.parse_args()
    work_root=args.work_root.resolve()
    base_apk=args.base.resolve()
    apk=args.apk.resolve()
    if apk == base_apk: raise ValueError("Output must differ from the base APK")
    base_hash=args.base_sha256.lower()
    assert sha_file(base_apk)==base_hash
    overlays={}
    for entry in json.loads(args.manifest.read_text(encoding="utf-8-sig")):
        name=entry["member"]
        path=(work_root / entry["path"]).resolve()
        assert path.is_relative_to(work_root) and path.is_file()
        assert name not in overlays and not signature(name)
        assert sha_file(path)==entry["sha256"].lower(),path
        overlays[name]=path
    assert overlays
    if not args.verify_only:
        pending=apk.with_suffix(".pending")
        assert not pending.exists() and not apk.exists()
        remaining=dict(overlays)
        with ZipFile(base_apk) as before, ZipFile(pending,"w") as output:
            for item in before.infolist():
                name=item.filename
                if signature(name):
                    continue
                new=remaining.pop(name,None)
                if new:
                    with new.open("rb") as source, output.open(copy.copy(item),"w") as destination:
                        shutil.copyfileobj(source,destination)
                else:
                    with before.open(item) as source, output.open(copy.copy(item),"w") as destination:
                        shutil.copyfileobj(source,destination)
            for name,path in remaining.items():
                output.write(path,arcname=name,compress_type=ZIP_DEFLATED)
        verify(base_apk,pending,overlays,base_hash)
        pending.replace(apk)
    result=verify(base_apk,apk,overlays,base_hash)
    evidence=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if args.audit:
        assert args.audit.resolve() not in {apk, base_apk, args.manifest.resolve(), *overlays.values()}
        args.audit.write_text(evidence,encoding="utf-8")
    print(evidence,end="")

if __name__=="__main__":
    main()
