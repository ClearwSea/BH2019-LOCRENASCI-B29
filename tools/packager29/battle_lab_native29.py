"""One-shot private mailbox navigation on the JP 2.9 Unity menu thread.

Mirrors bh3-2018 (2.4) battle_lab_native.py with PIE-safe 32-bit PC-relative far jumps
(needed because JP 2.9 libil2cpp.so RX segment spans >32 MiB):
- Hooks MonoMainCanvas.Update epilogue (0x2B4DDE4..0x2B4DDF0) via a 12-byte PIC jump -> CAVE.
- CAVE executes the displaced instructions (`mov r1, #0; pop {r4-r6, r10, r11, lr}`),
  then polls /data/data/local.bh3.locrenasci.s29/files/gm-mailbox/battle-open every 16 frames
  using raw Linux ARMv7 syscalls (openat/read/close/unlinkat).
- When content is "10998\\n", invokes UINavigator.GoToNewbieSchoolLevelDetail(NULL, 10998, NULL).
- Tail-branches to BaseMonoCanvas.Update via PIC far jump.
- Lives at CAVE = 0x56a6eb8 inside PT_LOAD[1] right after damage29.py (0x56a6cb0..0x56a6eb8).
"""

from __future__ import annotations

import struct

PT_LOAD = 1
BASE_UPDATE = 0x1D65A24   # BaseMonoCanvas.Update
MAIN_UPDATE = 0x2B4DD30   # MonoMainCanvas.Update
HOOK = 0x2B4DDE4          # mov r1,#0; pop {r4-r6,r10,r11,lr}; b BaseMonoCanvas.Update
FRAME_COUNT = 0x44A8B74   # UnityEngine.Time.get_frameCount
NAVIGATE = 0x1C6884C      # UINavigator.GoToNewbieSchoolLevelDetail(int)
CAVE = 0x56A6EB8          # Right after damage29.py cave (0x56a6cb0..0x56a6eb8)
PAGE_LIMIT = 0x56A7000
PATH = b'/data/data/local.bh3.locrenasci.s29/files/gm-mailbox/battle-open\x00'

EXPECT = {
    BASE_UPDATE: 'f0482de910b08de20040a0e118019fe5',
    MAIN_UPDATE: '704c2de910b08de20040a0e1b8009fe5',
    HOOK: '0010a0e3704cbde80c5fc8ea',  # mov r1,#0; pop {r4-r6,r10,r11,lr}; b 0x1d65a24
    FRAME_COUNT: '30482de908b08de268009fe568409fe5',
    NAVIGATE: '704c2de910b08de274019fe50140a0e1',
}


def _b(src: int, dst: int, *, link: bool = False, cond: int = 0xE) -> int:
    diff = dst - (src + 8)
    if diff % 4 != 0 or not -(1 << 25) <= diff < (1 << 25):
        raise ValueError(f'ARM branch out of range: {src:#x} -> {dst:#x}')
    op = 0x0B000000 if link else 0x0A000000
    return (cond << 28) | op | ((diff >> 2) & 0x00FFFFFF)


def _movw(rd: int, imm16: int) -> int:
    return 0xE3000000 | ((imm16 >> 12) << 16) | (rd << 12) | (imm16 & 0xFFF)


def _movt(rd: int, imm16: int) -> int:
    return 0xE3400000 | ((imm16 >> 12) << 16) | (rd << 12) | (imm16 & 0xFFF)


def _add_pc(rd: int, src: int, dst: int) -> int:
    diff = dst - (src + 8)
    if not 0 <= diff <= 255:
        raise ValueError(f'PC-relative ADD out of imm8 range: {src:#x} -> {dst:#x} ({diff})')
    return 0xE28F0000 | (rd << 12) | diff


def assemble() -> tuple[bytes, bytes]:
    """Assemble the PIE-safe ARMv7 mailbox cave and the 12-byte PIC hook."""
    exit_va = CAVE + 0xC0
    path_va = CAVE + 0xD8

    insns = [
        # Displaced epilogue instructions from MonoMainCanvas.Update (0x2B4DDE4..0x2B4DDEC)
        0xE3A01000,                                    # +0x00: mov r1, #0
        0xE8BD4C70,                                    # +0x04: pop {r4, r5, r6, r10, r11, lr}
        # Poll mailbox every 16 frames
        0xE92D40BF,                                    # +0x08: push {r0-r5, r7, lr}
        0xE24DD008,                                    # +0x0C: sub sp, sp, #8
        0xE3A00000,                                    # +0x10: mov r0, #0
        _b(CAVE + 0x14, FRAME_COUNT, link=True),       # +0x14: bl Time.get_frameCount
        0xE310000F,                                    # +0x18: tst r0, #0xf
        _b(CAVE + 0x1C, exit_va, cond=0x1),            # +0x1C: bne exit
        0xE3E00063,                                    # +0x20: mvn r0, #99 (AT_FDCWD = -100)
        _add_pc(1, CAVE + 0x24, path_va),              # +0x24: add r1, pc, #(path - pc)
        0xE3A02000,                                    # +0x28: mov r2, #0 (O_RDONLY)
        0xE3A03000,                                    # +0x2C: mov r3, #0
        _movw(7, 322),                                 # +0x30: movw r7, #322 (__NR_openat)
        0xEF000000,                                    # +0x34: svc #0
        0xE3500000,                                    # +0x38: cmp r0, #0
        _b(CAVE + 0x3C, exit_va, cond=0xB),            # +0x3C: blt exit
        0xE1A04000,                                    # +0x40: mov r4, r0 (fd)
        0xE1A0100D,                                    # +0x44: mov r1, sp
        0xE3A02007,                                    # +0x48: mov r2, #7
        0xE3A07003,                                    # +0x4C: mov r7, #3 (__NR_read)
        0xEF000000,                                    # +0x50: svc #0
        0xE1A05000,                                    # +0x54: mov r5, r0 (nread)
        0xE1A00004,                                    # +0x58: mov r0, r4 (fd)
        0xE3A07006,                                    # +0x5C: mov r7, #6 (__NR_close)
        0xEF000000,                                    # +0x60: svc #0
        0xE3E00063,                                    # +0x64: mvn r0, #99 (AT_FDCWD = -100)
        _add_pc(1, CAVE + 0x68, path_va),              # +0x68: add r1, pc, #(path - pc)
        0xE3A02000,                                    # +0x6C: mov r2, #0
        _movw(7, 328),                                 # +0x70: movw r7, #328 (__NR_unlinkat)
        0xEF000000,                                    # +0x74: svc #0
        0xE3500000,                                    # +0x78: cmp r0, #0
        _b(CAVE + 0x7C, exit_va, cond=0x1),            # +0x7C: bne exit
        0xE3550006,                                    # +0x80: cmp r5, #6 ("10998\n")
        _b(CAVE + 0x84, exit_va, cond=0x1),            # +0x84: bne exit
        0xE59D0000,                                    # +0x88: ldr r0, [sp]
        _movw(1, 0x3031),                              # +0x8C: movw r1, #'01'
        _movt(1, 0x3939),                              # +0x90: movt r1, #'99'
        0xE1500001,                                    # +0x94: cmp r0, r1
        0x01DD00B4,                                    # +0x98: ldrheq r0, [sp, #4]
        _movw(1, 0x0A38),                              # +0x9C: movw r1, #'\n8'
        0x01500001,                                    # +0xA0: cmpeq r0, r1
        _b(CAVE + 0xA4, exit_va, cond=0x1),            # +0xA4: bne exit
        0xE3A00000,                                    # +0xA8: mov r0, #0 (this unused)
        _movw(1, 10998),                               # +0xAC: movw r1, #10998
        0xE3A02000,                                    # +0xB0: mov r2, #0 (MethodInfo*)
        0xE59FC018,                                    # +0xB4: ldr ip, [pc, #0x18] -> +0xD4 (lit_nav)
        0xE08FC00C,                                    # +0xB8: add ip, pc, ip (pc = CAVE + 0xC0)
        0xE12FFF3C,                                    # +0xBC: blx ip (GoToNewbieSchoolLevelDetail)
        # exit (+0xC0):
        0xE28DD008,                                    # +0xC0: add sp, sp, #8
        0xE8BD40BF,                                    # +0xC4: pop {r0-r5, r7, lr}
        0xE59FC000,                                    # +0xC8: ldr ip, [pc, #0] -> +0xD0 (lit_base)
        0xE08FF00C,                                    # +0xCC: add pc, pc, ip (pc = CAVE + 0xD4)
        (BASE_UPDATE - (CAVE + 0xD4)) & 0xFFFFFFFF,    # +0xD0: .word rel_base_update
        (NAVIGATE - (CAVE + 0xC0)) & 0xFFFFFFFF,       # +0xD4: .word rel_navigate
    ]
    assert len(insns) * 4 == 0xD8
    payload = b''.join(struct.pack('<I', w) for w in insns) + PATH
    if len(payload) % 4:
        payload += b'\x00' * (4 - len(payload) % 4)

    hook_patch = struct.pack(
        '<III',
        0xE59FC000,                                    # ldr ip, [pc, #0]
        0xE08FF00C,                                    # add pc, pc, ip
        (CAVE - (HOOK + 12)) & 0xFFFFFFFF,             # .word (CAVE - (HOOK + 12))
    )
    return payload, hook_patch


def patch_libil2cpp(raw: bytes) -> tuple[bytes, dict]:
    """Apply the battle-lab mailbox hook to a damage29-patched JP 2.9 libil2cpp.so."""
    if raw[:4] != b'\x7fELF' or raw[4] != 1 or raw[5] != 1:
        raise ValueError('expected 32-bit little-endian ELF')
    for va, expected_hex in EXPECT.items():
        expected = bytes.fromhex(expected_hex)
        if raw[va:va + len(expected)] != expected:
            raise ValueError(f'JP 2.9 battle-lab preimage mismatch at {va:#x}: got {raw[va:va+len(expected)].hex()}')

    payload, hook_patch = assemble()
    end_va = CAVE + len(payload)
    if end_va > PAGE_LIMIT:
        raise ValueError(f'battle-lab cave overflows RX page: {end_va:#x} > {PAGE_LIMIT:#x}')
    if any(raw[CAVE:end_va]):
        raise ValueError(f'battle-lab cave region {CAVE:#x}..{end_va:#x} is non-zero')

    buf = bytearray(raw)
    buf[HOOK:HOOK + 12] = hook_patch
    buf[CAVE:end_va] = payload

    # Extend PT_LOAD[1] (RX) filesz & memsz to cover CAVE..end_va
    e_phoff = struct.unpack_from('<I', buf, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from('<HH', buf, 42)
    extended = False
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from('<8I', buf, off)
        if p_type == PT_LOAD and p_vaddr == 0 and (p_flags & 1):
            if p_filesz < end_va:
                struct.pack_into('<II', buf, off + 16, end_va, end_va)
            extended = True
            break
    if not extended:
        raise ValueError('could not locate RX PT_LOAD segment')

    return bytes(buf), {
        'base_update': hex(BASE_UPDATE),
        'main_update': hex(MAIN_UPDATE),
        'hook': hex(HOOK),
        'frame_count': hex(FRAME_COUNT),
        'navigate': hex(NAVIGATE),
        'cave': hex(CAVE),
        'cave_end': hex(end_va),
        'cave_size': len(payload),
        'path': PATH[:-1].decode('ascii'),
    }
