"""B29 JP 190 offline-only x86 gameplay adaptation, based on ClearwSea B24 (MIT).

The x86 update, navigation and damage methods were matched through the JP
method table and SymbolMap, not through the 2.4 addresses. Keep the on-disk
layout of the original sections. Separate the read-only code from the
single writable damage preference. Never apply to another game version.
"""
from pathlib import Path
import hashlib
import os
import struct
import subprocess

SRC = Path(__file__).resolve().parent
ORIGINAL = '4c874cc12a638c83132b0fd4e2fca642b18a40df939ec925442056ab48c64b50'
BUILDS = {
    'training': (0, '92dd2c58573b1142e91e568d6f3fea7ad1e1503a5a3e361e5af76d063253cb91'),
    'damage': (512, 'af533a6c189f6a5be0b2093c9264c98a91c28212df91edc84afcdaa249c1f9d5'),
}
CODE = 0x5ab5000
PH = struct.Struct('<8I')

# Same seven bridge rules and ordering as galtouch29.DUAL_MODE_SITES.
BRIDGE = (
    ('BaseMonoUIAvatar.BodyPartTouched', 0x1b1e3aa, '0f85bb030000', ''),
    ('GalTouchModule.get_IsGalTouchHeXie', 0x248ba2f, '5589e583e4fc', '31c0c3'),
    ('ConstValueDataReaderExtend.get_GalTouchChangeChestAndPrivateToNormal',
     0x26bc9b9, '5589e55383e4', '31c0c3'),
    ('ConstValueDataReaderExtend.get_GalInteractEnable', 0x26bc948, '5589e55383e4', 'b801000000c3'),
    ('GalInteractManager.InteractBegin', 0x2483e88, '0f84cd000000', 'e9ce000000'),
    ('GalInteractModule.NeedDownloadGalAsb', 0x2485c09, '5589e5535756', '31c0c3'),
    ('BaseGalTouchSystem.GetReaction', 0x2b08660, '0f84b7010000', ''),
)


def gameplay(raw, base, output):
    if hashlib.sha256(raw).hexdigest() != ORIGINAL:
        raise ValueError('Expected the original JP 190 x86 game library')
    data = bytearray(raw)
    ph = struct.unpack_from('<I', raw, 28)[0]
    rw = PH.unpack_from(raw, ph + 32)
    if rw != (1, 0x5653000, 0x5653000, 0x5653000, 0x3b6298, 0x460fac, 6, 4096):
        raise ValueError('Unexpected game data layout')
    if PH.unpack_from(raw, ph + 96) != (4, 244, 244, 244, 36, 36, 4, 4):
        raise ValueError('Unexpected JP identification header')
    file_base = (len(raw) + 4095) & ~4095
    data.extend(bytes(file_base + 4096 - len(raw)))
    struct.pack_into('<I', data, ph + 52, CODE - rw[2])
    PH.pack_into(data, ph + 96, 1, file_base, CODE, CODE, 4096, 4096, 5, 4096)

    def edit(pos, before, after):
        expected = bytes.fromhex(before)
        if data[pos:pos+len(expected)] != expected or len(after) > len(expected):
            raise ValueError('JP game code mismatch at ' + hex(pos))
        data[pos:pos+len(expected)] = after.ljust(len(expected), b'\x90')

    def branch(site, target, op=b'\xe9'):
        return op + struct.pack('<i', target - site - 5)

    zig = base / 'tools/zig/zig.exe'
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(output / 'zig-global'),
               ZIG_LOCAL_CACHE_DIR=str(output / 'zig-local'))
    for name, (at, digest) in BUILDS.items():
        obj, binary = output / (name + '.o'), output / (name + '.bin')
        subprocess.run([zig, 'cc', '-target', 'x86-linux-musl', '-c',
                        SRC / f'x86_{name}.S', '-o', obj], env=env, check=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        subprocess.run([zig, 'ld.lld', '-m', 'elf_i386', '--oformat=binary', '-T',
                        SRC / f'x86_{name}.ld', obj, '-o', binary], env=env, check=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        code = binary.read_bytes()
        if len(code) > 512 or hashlib.sha256(code).hexdigest() != digest:
            raise ValueError('Unverified local build of ' + name)
        data[file_base+at:file_base+at+len(code)] = code

    edit(0x275fd1a, 'e87b043aff', branch(0x275fd1a, CODE))
    edit(0x26ed5f1, 'c786dc00000002000000', branch(0x26ed5f1, CODE + 512))
    # Both ranking buttons should close the selection dialog before navigation.
    for i, (site, before) in enumerate(((0x31e56a3, '8d830c141200'), (0x31e5735, '8d834cbb1100'))):
        offset = 1024 + i * 32
        pos = CODE + offset
        code = bytes.fromhex('8b4508890424') + branch(pos + 6, 0x31e59d0, b'\xe8')
        code += bytes.fromhex(before) + branch(pos + 17, site + 6)
        data[file_base+offset:file_base+offset+len(code)] = code
        edit(site, before, branch(site, pos))
    for _, site, before, replacement in BRIDGE:
        edit(site, before, bytes.fromhex(replacement))
    return bytes(data)
