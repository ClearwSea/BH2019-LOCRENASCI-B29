"""Shared x86 APK assembly for the B29 builder and local integration tests."""
from copy import copy
from io import BytesIO
import json
from zipfile import ZipFile
import build29 as builder

JP_HASH = "bcaa55f3b148cc307f24ad7b2139b5babeeaeb32fd0fa950d74b007c8a0e26f4"
HANDSHAKE = "server29/handshake29.py"
RUNTIME = "assets/server29-runtime.zip"
MANIFEST = "assets/server29-runtime.json"
PYTHON = "assets/chaquopy/"
ARCH = "lib/x86/"



def local_gateway(raw):
    # JP x86 treats absent overrides as "download". Keep the existing
    # optional event-resource override, and leave the A32 source unchanged.
    for name in (b"data_use_asset_boundle", b"res_use_asset_boundle"):
        field = b"'" + name + b"':''"
        builder.require(raw.count(field) == 1, "Unexpected gateway defaults")
        raw = raw.replace(field, field[:-1] + b"0'")
    compile(raw, HANDSHAKE, "exec")
    return raw


def adapt_runtime(raw, metadata):
    manifest = json.loads(metadata)
    builder.check(raw, manifest["archive_sha256"], RUNTIME)
    entries = {row["path"]: row for row in manifest["entries"]}
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(output, "w") as dst:
        builder.unique(src)
        builder.require(len(entries) == len(manifest["entries"]) and
                        set(entries) == set(src.namelist()) and HANDSHAKE in entries,
                        "Runtime manifest mismatch")
        for info in src.infolist():
            name = info.filename
            row = entries[name]
            data = builder.check(src.read(info), row["sha256"], name)
            builder.require(len(data) == row["size"], name)
            if name == HANDSHAKE:
                data = local_gateway(data)
                row.update(size=len(data), sha256=builder.sha(data))
            dst.writestr(copy(info), data)
    value = output.getvalue()
    manifest["archive_sha256"] = builder.sha(value)
    return {RUNTIME: value, MANIFEST: json.dumps(manifest, separators=(",", ":")).encode()}


def require_x86(raw, name):
    builder.require(len(raw) >= 52 and raw[:6] == b'\x7fELF\x01\x01'
                    and raw[18:20] == b'\x03\x00', "Expected ELF32 i386 " + name)


def inspect_host(host, original):
    names = host.namelist()
    dex = [n for n in names if n.endswith(".dex")]
    builder.require(len(dex) == 7 and all(original.read(n) == host.read(n) for n in dex),
                    "Unexpected host DEX layout")
    builder.require(not any("armeabi" in n or "arm64" in n or "x86_64" in n for n in names),
                    "Mixed-architecture host")
    for name in names:
        if name.endswith(".so"):
            require_x86(host.read(name), name)
        if name.endswith(".imy") and host.read(name)[:2] == b"PK":
            with ZipFile(BytesIO(host.read(name))) as inner:
                for path in inner.namelist():
                    if path.endswith(".so"):
                        require_x86(inner.read(path), path)
    builder.require(PYTHON + "stdlib-x86.imy" in names and
                    ARCH + "libpython3.11.so" in names, "Incomplete x86 Python runtime")


def stage(original, jp, host, dest, gameplay_base=None):
    for archive in (original, jp, host):
        builder.unique(archive)
    inspect_host(host, original)
    changes = adapt_runtime(original.read(RUNTIME), original.read(MANIFEST))
    if gameplay_base is not None:
        if __package__:
            from .x86_gameplay import gameplay
        else:
            from x86_gameplay import gameplay
        client = ARCH + "libil2cpp.so"
        changes[client] = gameplay(jp.read(client), gameplay_base, dest)
    expected = {}
    with ZipFile(dest / "raw.apk", "x") as out:
        def add(src, name):
            builder.require(name not in expected, "Duplicate " + name)
            raw = changes[name] if name in changes else src.read(name)
            if name.endswith(".so"):
                require_x86(raw, name)
            expected[name] = builder.sha(raw)
            out.writestr(copy(src.getinfo(name)), raw)
        for name in original.namelist():
            if not name.startswith(("lib/", PYTHON, "META-INF/")):
                add(original, name)
        for source, count in ((jp, 10), (host, 9)):
            libs = [n for n in source.namelist() if n.startswith(ARCH) and n.endswith(".so")]
            builder.require(len(libs) == count, "Incomplete native library set")
            for name in libs:
                add(source, name)
        for name in host.namelist():
            if name.startswith(PYTHON):
                add(host, name)
    return expected
