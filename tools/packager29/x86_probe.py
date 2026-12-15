"""Local B29 x86 integration build. Requires the matching v0.1.0 A32 build,
JP input and a separately built x86 Android host. Not a release backend.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/release29/app"))
import build29 as builder

if __package__:
    from .x86_stage import *
else:
    from x86_stage import *

OUTPUT = "B29-X86-probe.apk"

def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("base", "jp", "host", "a32", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument('--gameplay', action='store_true')
    args = parser.parse_args()
    reference = json.loads(args.a32.with_name("receipt.json").read_bytes())
    builder.require(reference["abi"] == "armeabi-v7a" and
                    builder.filehash(args.a32) == reference["files"][args.a32.name],
                    "Wrong A32 reference")
    builder.require(builder.filehash(args.jp) == JP_HASH, "Wrong JP input")
    cert = (args.base / "user-data/keys/bh2019/certificate.txt").read_text("ascii").strip()
    builder.require(cert == reference["certificate"], "Use the same local signing key")
    dest = args.out.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    with ZipFile(args.a32) as old, ZipFile(args.jp) as jp, ZipFile(args.host) as host:
        expected = stage(old, jp, host, dest, args.base.resolve() if args.gameplay else None)
    default = builder.APK
    try:
        builder.APK = OUTPUT
        builder.require(builder.sign(args.base.resolve(), dest) == cert, "Certificate mismatch")
    finally:
        builder.APK = default
    with ZipFile(dest / OUTPUT) as apk:
        result = {n: builder.sha(apk.read(n)) for n in builder.unique(apk).namelist()
                  if not n.startswith("META-INF/")}
        builder.require(result == expected, "Signed APK content differs")
    report = dict(abi="x86", probe=True, gameplay=args.gameplay, verified=len(expected),
                  source=builder.filehash(args.a32), host=builder.filehash(args.host),
                  apk=builder.filehash(dest / OUTPUT),
                  resources=reference["files"]["client-resources.zip"])
    (dest / "probe.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    main()
