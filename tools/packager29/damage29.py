"""ARMv7 libil2cpp.so patcher for JP 2.9 1x / 20x assist damage switch.

Mirrors the audited SEA 2.4 trampoline design:
- Hooks MoleMole.DamageModelLogic.ResolveAttackDataFinal at 0x02ace618
  (right after all damage calculations, at `mov r0, #2; cmp r5, #0; str r0, [r4, #0xdc]`).
- Checks `AttackData.attackerCategory` (`[r4, #0x6a] == 3` -> AVATAR).
- Reads `/data/data/local.bh3.locrenasci.s29/files/damage-mode.bin` once via
  Linux ARM32 syscalls (openat/read/close) and caches the mode (1 or 20) in a
  4-byte BSS slot appended to PT_LOAD[2].
- When mode == 20, scales the 4 float damage channels on AttackData
  (`0x08`, `0x0c`, `0x14`, `0x10`) by 20.0f with FLT_MAX saturation.
- Uses 100% PIE-safe PC-relative `movw/movt/add pc, pc, r0` entry/exit jumps
  so it works cleanly across the 95 MiB JP 2.9 libil2cpp.so without ±32 MiB
  branch range limits.
"""

from __future__ import annotations

import hashlib
import struct

DAMAGE_SITE = 0x02ACE618
DAMAGE_RETURN = 0x02ACE624
# 0x02ace618: mov r0, #2; cmp r5, #0; str r0, [r4, #0xdc]
DAMAGE_PREIMAGE = bytes.fromhex("0200a0e3000055e3dc0084e5")
DAMAGE_CAVE = 0x056A6CB0
DAMAGE_ENTRY = DAMAGE_CAVE + 4
DAMAGE_CACHE = 0x05BDA8E8
DAMAGE_PATH = b"/data/data/local.bh3.locrenasci.s29/files/damage-mode.bin\x00"
DAMAGE_CHANNELS = (0x08, 0x0C, 0x14, 0x10)

_PROGRAM_HEADER = struct.Struct("<8I")
_EXPECTED_RX = [1, 0, 0, 0, DAMAGE_CAVE, DAMAGE_CAVE, 5, 0x10000]
_EXPECTED_RW = [1, 0x056B0000, 0x056B0000, 0x056B0000, 0x47F278, 0x52A8E8, 6, 0x10000]


def _movw(rd: int, imm16: int) -> int:
    imm16 &= 0xFFFF
    return 0xE3000000 | ((imm16 & 0xF000) << 4) | (rd << 12) | (imm16 & 0x0FFF)


def _movt(rd: int, imm16: int) -> int:
    imm16 &= 0xFFFF
    return 0xE3400000 | ((imm16 & 0xF000) << 4) | (rd << 12) | (imm16 & 0x0FFF)


def _b(cond: int, src: int, dst: int) -> int:
    delta = dst - (src + 8)
    if delta % 4 != 0 or not -0x2000000 <= delta < 0x2000000:
        raise ValueError(f"branch out of range: {src:#x} -> {dst:#x}")
    return (cond << 28) | 0x0A000000 | ((delta >> 2) & 0x00FFFFFF)


def _add_pc_imm(rd: int, delta: int) -> int:
    if delta < 0 or delta % 4 != 0 or delta > 0x3FC:
        raise ValueError(f"PC-relative immediate out of range: {delta:#x}")
    # rotate right by 30 (rot=15) == shift left by 2
    return 0xE28F0F00 | (rd << 12) | (delta >> 2)


def _build_trampoline() -> tuple[bytes, bytes]:
    """Assemble the entry stub (12 bytes) and code-cave payload."""
    # Entry stub at DAMAGE_SITE (0x02ace618):
    #   movw r0, #lo16(DAMAGE_ENTRY - (DAMAGE_SITE + 16))
    #   movt r0, #hi16(...)
    #   add  pc, pc, r0
    delta_in = (DAMAGE_ENTRY - (DAMAGE_SITE + 8 + 8)) & 0xFFFFFFFF
    entry_words = [
        _movw(0, delta_in & 0xFFFF),
        _movt(0, (delta_in >> 16) & 0xFFFF),
        0xE08FF000,  # add pc, pc, r0
    ]
    entry_stub = b"".join(struct.pack("<I", w) for w in entry_words)

    # Code cave layout at DAMAGE_CAVE (0x056a6cb0):
    #   +0x00: uint32 (DAMAGE_CACHE - DAMAGE_CAVE)
    #   +0x04: trampoline instructions (DAMAGE_ENTRY)
    #   +end : DAMAGE_PATH (NUL-terminated, 4-byte padded)
    insns: list[int] = []
    labels: dict[str, int] = {}
    fixups: list[tuple[int, int, str]] = []

    def cur_addr() -> int:
        return DAMAGE_ENTRY + len(insns) * 4

    def emit(word: int) -> int:
        addr = cur_addr()
        insns.append(word)
        return addr

    def emit_b(cond: int, target: str) -> int:
        idx = len(insns)
        addr = cur_addr()
        insns.append(0)
        fixups.append((idx, cond, target))
        return addr

    # Save registers & APSR
    emit(0xE92D10EF)  # push {r0, r1, r2, r3, r5, r6, r7, ip}
    emit(0xE10FC000)  # mrs ip, apsr
    emit(0xE24DD010)  # sub sp, sp, #0x10
    emit(0xE58DC008)  # str ip, [sp, #8]

    # Only scale player Avatar attacks: [r4, #0x6a] == 3
    emit(0xE1D406BA)  # ldrh r0, [r4, #0x6a]
    emit(0xE3500003)  # cmp r0, #3
    emit_b(0x1, "restore")  # bne restore

    # Load cached mode from BSS slot via PC-relative header word at DAMAGE_CAVE
    sub_pc_addr = emit(0xE24F5028)  # sub r5, pc, #0x28 -> DAMAGE_CAVE
    if (sub_pc_addr + 8) - 0x28 != DAMAGE_CAVE:
        raise AssertionError("sub r5, pc, #0x28 offset mismatch")
    emit(0xE5956000)  # ldr r6, [r5]
    emit(0xE0855006)  # add r5, r5, r6  -> DAMAGE_CACHE
    emit(0xE5956000)  # ldr r6, [r5]
    emit(0xE3560000)  # cmp r6, #0
    emit_b(0x1, "check_mode")  # bne check_mode

    # First call: openat(AT_FDCWD=-100, DAMAGE_PATH, O_RDONLY=0, 0)
    emit(0xE3E00063)  # mvn r0, #0x63 (-100)
    path_add_idx = len(insns)
    path_add_addr = emit(0)  # patched below with add r1, pc, #delta
    emit(0xE3A02000)  # mov r2, #0
    emit(0xE3A03000)  # mov r3, #0
    emit(0xE3007142)  # movw r7, #0x142 (__NR_openat)
    emit(0xEF000000)  # svc #0
    emit(0xE3A06014)  # mov r6, #20 (default 20x if file missing)
    emit(0xE3500000)  # cmp r0, #0
    emit_b(0xB, "store_cache")  # blt store_cache

    # read(fd, sp, 5); close(fd)
    emit(0xE1A0C000)  # mov ip, r0
    emit(0xE1A0100D)  # mov r1, sp
    emit(0xE3A02005)  # mov r2, #5
    emit(0xE3A07003)  # mov r7, #3 (__NR_read)
    emit(0xEF000000)  # svc #0
    emit(0xE1A03000)  # mov r3, r0
    emit(0xE1A0000C)  # mov r0, ip
    emit(0xE3A07006)  # mov r7, #6 (__NR_close)
    emit(0xEF000000)  # svc #0
    emit(0xE3530004)  # cmp r3, #4
    emit_b(0x1, "store_cache")  # bne store_cache
    emit(0xE59D0000)  # ldr r0, [sp]
    emit(0xE3500001)  # cmp r0, #1
    emit(0x03A06001)  # moveq r6, #1

    # Atomic publish to BSS cache
    labels["store_cache"] = cur_addr()
    emit(0xE1950F9F)  # ldrex r0, [r5]
    emit(0xE3500000)  # cmp r0, #0
    emit_b(0x1, "cache_raced")  # bne cache_raced
    emit(0xE1851F96)  # strex r1, r6, [r5]
    emit(0xE3510000)  # cmp r1, #0
    emit_b(0x1, "store_cache")  # bne store_cache
    emit_b(0xE, "check_mode")  # b check_mode

    labels["cache_raced"] = cur_addr()
    emit(0xF57FF01F)  # clrex
    emit(0xE1A06000)  # mov r6, r0

    # Apply 20.0f scaling if mode == 20
    labels["check_mode"] = cur_addr()
    emit(0xE3560014)  # cmp r6, #20
    emit_b(0x1, "restore")  # bne restore

    emit(0xED2D0B02)  # vpush {d0}
    emit(0xEEF16A10)  # vmrs r6, fpscr
    emit(0xE3A07000)  # mov r7, #0
    emit(0xEEE17A10)  # vmsr fpscr, r7
    emit(_movw(2, 0x0000))  # r2 = +inf (0x7f800000)
    emit(_movt(2, 0x7F80))
    emit(_movw(3, 0xFFFF))  # r3 = FLT_MAX (0x7f7fffff)
    emit(_movt(3, 0x7F7F))
    emit(_movw(1, 0x0000))  # r1 = 20.0f (0x41a00000)
    emit(_movt(1, 0x41A0))
    emit(0xEE001A90)  # vmov s1, r1

    for idx, ch in enumerate(DAMAGE_CHANNELS):
        skip_lbl = f"skip_ch_{idx}"
        emit(0xE5940000 | ch)  # ldr r0, [r4, #ch]
        emit(0xE3500000)       # cmp r0, #0
        emit_b(0x0, skip_lbl)  # beq skip_ch
        emit(0xE1500002)       # cmp r0, r2 (unsigned >= +inf -> NaN/Inf/neg)
        emit_b(0x2, skip_lbl)  # bhs skip_ch
        emit(0xEE000A10)       # vmov s0, r0
        emit(0xEE200A20)       # vmul.f32 s0, s0, s1
        emit(0xEE100A10)       # vmov r0, s0
        emit(0xE1500002)       # cmp r0, r2
        emit(0x21A00003)       # movhs r0, r3
        emit(0xE5840000 | ch)  # str r0, [r4, #ch]
        labels[skip_lbl] = cur_addr()

    emit(0xEEE16A10)  # vmsr fpscr, r6
    emit(0xECBD0B02)  # vpop {d0}

    # Restore regs, execute displaced instructions, and return to DAMAGE_RETURN
    labels["restore"] = cur_addr()
    emit(0xE59DC008)  # ldr ip, [sp, #8]
    emit(0xE28DD010)  # add sp, sp, #0x10
    emit(0xE128F00C)  # msr apsr_nzcvq, ip
    emit(0xE8BD10EF)  # pop {r0, r1, r2, r3, r5, r6, r7, ip}

    # Displaced: mov r0, #2; str r0, [r4, #0xdc]; cmp r5, #0
    # Note: r0 is dead on both targets of `beq` at DAMAGE_RETURN (0x02ace624),
    # and movw/movt/add (no S) preserve the APSR flags set by `cmp r5, #0`.
    emit(0xE3A00002)  # mov r0, #2
    emit(0xE58400DC)  # str r0, [r4, #0xdc]
    emit(0xE3550000)  # cmp r5, #0
    ret_add_addr = cur_addr() + 8
    delta_out = (DAMAGE_RETURN - (ret_add_addr + 8)) & 0xFFFFFFFF
    emit(_movw(0, delta_out & 0xFFFF))
    emit(_movt(0, (delta_out >> 16) & 0xFFFF))
    emit(0xE08FF000)  # add pc, pc, r0

    # Patch branch fixups and path address
    path_addr = cur_addr()
    insns[path_add_idx] = _add_pc_imm(1, path_addr - (path_add_addr + 8))
    for idx, cond, target in fixups:
        insns[idx] = _b(cond, DAMAGE_ENTRY + idx * 4, labels[target])

    padded_path = DAMAGE_PATH + b"\x00" * ((-len(DAMAGE_PATH)) % 4)
    header_word = struct.pack("<I", DAMAGE_CACHE - DAMAGE_CAVE)
    payload = header_word + b"".join(struct.pack("<I", w) for w in insns) + padded_path
    return entry_stub, payload


def _verify_disassembly(entry_stub: bytes, payload: bytes) -> None:
    try:
        from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs
    except ImportError:
        return
    arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    entry_ops = list(arm.disasm(entry_stub, DAMAGE_SITE))
    if [o.mnemonic for o in entry_ops] != ["movw", "movt", "add"]:
        raise ValueError(f"unexpected entry stub disassembly: {[(o.mnemonic, o.op_str) for o in entry_ops]}")
    padded_path_len = len(DAMAGE_PATH) + ((-len(DAMAGE_PATH)) % 4)
    code = payload[4 : len(payload) - padded_path_len]
    ops = list(arm.disasm(code, DAMAGE_ENTRY))
    if len(ops) * 4 != len(code):
        raise ValueError("trampoline failed full ARMv7 disassembly")
    if [o.mnemonic for o in ops[-6:]] != ["mov", "str", "cmp", "movw", "movt", "add"]:
        raise ValueError(f"unexpected trampoline epilogue: {[(o.mnemonic, o.op_str) for o in ops[-6:]]}")


def patch_libil2cpp(blob: bytes) -> tuple[bytes, dict]:
    """Apply the JP 2.9 1x/20x damage switch trampoline to armeabi-v7a libil2cpp.so."""
    if blob[:4] != b"\x7fELF" or blob[4] != 1 or blob[5] != 1:
        raise ValueError("not an ELF32 little-endian binary")
    phoff = struct.unpack_from("<I", blob, 28)[0]
    phentsize, phnum = struct.unpack_from("<HH", blob, 42)
    if (phentsize, phnum) != (_PROGRAM_HEADER.size, 6):
        raise ValueError(f"unexpected ELF program header table: {(phentsize, phnum)}")
    rx_off, rw_off = phoff + phentsize * 1, phoff + phentsize * 2
    rx = list(_PROGRAM_HEADER.unpack_from(blob, rx_off))
    rw = list(_PROGRAM_HEADER.unpack_from(blob, rw_off))
    if rx != _EXPECTED_RX or rw != _EXPECTED_RW:
        raise ValueError(f"unexpected JP 2.9 PT_LOAD layout: rx={rx} rw={rw}")
    if blob[DAMAGE_SITE : DAMAGE_SITE + len(DAMAGE_PREIMAGE)] != DAMAGE_PREIMAGE:
        raise ValueError(
            f"ResolveAttackDataFinal preimage mismatch at {DAMAGE_SITE:#x}: "
            f"got {blob[DAMAGE_SITE:DAMAGE_SITE+len(DAMAGE_PREIMAGE)].hex()}"
        )

    entry_stub, payload = _build_trampoline()
    _verify_disassembly(entry_stub, payload)

    cave_end = DAMAGE_CAVE + len(payload)
    page_end = (DAMAGE_CAVE | 0xFFF) + 1
    if cave_end > page_end:
        raise ValueError(f"trampoline overflows RX page: {cave_end:#x} > {page_end:#x}")
    if any(blob[DAMAGE_CAVE:cave_end]):
        raise ValueError("RX trailing padding is not zero-initialized")

    out = bytearray(blob)
    out[DAMAGE_SITE : DAMAGE_SITE + len(entry_stub)] = entry_stub
    out[DAMAGE_CAVE:cave_end] = payload
    rx[4] = rx[5] = cave_end
    rw[5] += 4
    _PROGRAM_HEADER.pack_into(out, rx_off, *rx)
    _PROGRAM_HEADER.pack_into(out, rw_off, *rw)
    result = bytes(out)
    audit = {
        "site": f"{DAMAGE_SITE:#x}",
        "return": f"{DAMAGE_RETURN:#x}",
        "cave": f"{DAMAGE_CAVE:#x}",
        "cave_end": f"{cave_end:#x}",
        "cache": f"{DAMAGE_CACHE:#x}",
        "path": DAMAGE_PATH[:-1].decode("ascii"),
        "payload_bytes": len(payload),
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "entry_stub_hex": entry_stub.hex(),
        "before_sha256": hashlib.sha256(blob).hexdigest(),
        "after_sha256": hashlib.sha256(result).hexdigest(),
    }
    return result, audit
