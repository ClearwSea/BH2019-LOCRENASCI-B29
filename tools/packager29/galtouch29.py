"""ARMv7 libil2cpp.so patcher for JP 2.9 GalTouch + GalInteract dual-mode bridge interaction.

In 'dual' mode (default):
- Classic avatars that have native TouchData / BodyPart colliders support BOTH
  direct body touch (uncensored) AND GalInteract speech bubbles simultaneously.
- Newer avatars without native TouchData support GalInteract speech bubbles.
- Offline GalAsb download gate (NeedDownloadGalAsb) is bypassed cleanly.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

ARM_MOV_R0_0_BX_LR = bytes.fromhex("0000a0e31eff2fe1")  # mov r0, #0; bx lr
ARM_MOV_R0_1_BX_LR = bytes.fromhex("0100a0e31eff2fe1")  # mov r0, #1; bx lr
ARM_NOP = bytes.fromhex("00f020e3")                     # nop


@dataclass(frozen=True)
class PatchSite:
    name: str
    rva: int
    expected: bytes
    replacement: bytes
    context_offset: int = 0
    expected_context: bytes = b""


DUAL_MODE_SITES: tuple[PatchSite, ...] = (
    PatchSite(
        name="BaseMonoUIAvatar.BodyPartTouched:allow_touch_with_bubble",
        rva=0x01D862C4,
        expected=bytes.fromhex("ec00001a"),
        replacement=ARM_NOP,
        context_offset=-8,
        expected_context=bytes.fromhex("2800d0e5000050e3"),
    ),
    PatchSite(
        name="GalTouchModule.get_IsGalTouchHeXie:return_false",
        rva=0x02813D14,
        expected=bytes.fromhex("2410d0e50000a0e3"),
        replacement=ARM_MOV_R0_0_BX_LR,
    ),
    PatchSite(
        name="ConstValueDataReaderExtend.get_GalTouchChangeChestAndPrivateToNormal:return_false",
        rva=0x02A8E224,
        expected=bytes.fromhex("30482de908b08de2"),
        replacement=ARM_MOV_R0_0_BX_LR,
    ),
    PatchSite(
        name="ConstValueDataReaderExtend.get_GalInteractEnable:return_true",
        rva=0x02A8E16C,
        expected=bytes.fromhex("30482de908b08de2"),
        replacement=ARM_MOV_R0_1_BX_LR,
    ),
    PatchSite(
        name="GalInteractManager.InteractBegin:always_init_bubble",
        rva=0x0280A6A0,
        expected=bytes.fromhex("3b00000a"),
        replacement=bytes.fromhex("3b0000ea"),  # b #0x280a794 (MonoGalInteract.InitBubble)
    ),
    PatchSite(
        name="GalInteractModule.NeedDownloadGalAsb:return_false",
        rva=0x0280CBFC,
        expected=bytes.fromhex("704c2de910b08de2"),
        replacement=ARM_MOV_R0_0_BX_LR,
    ),
    PatchSite(
        name="BaseGalTouchSystem.GetReaction:bypass_BodyPartSwitches",
        rva=0x02F75E74,
        expected=bytes.fromhex("b900001a"),
        replacement=ARM_NOP,
        context_offset=-4,
        expected_context=bytes.fromhex("010050e3"),
    ),
)


def elf32_rva_to_offset(blob: bytes, rva: int) -> int:
    """Translate an ARM32 ELF virtual address (RVA) to a file offset via PT_LOAD."""
    if blob[:4] != b"\x7fELF" or blob[4] != 1 or blob[5] != 1:
        raise ValueError("not an ELF32 little-endian binary")
    e_phoff = struct.unpack_from("<I", blob, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", blob, 42)
    for idx in range(e_phnum):
        off = e_phoff + idx * e_phentsize
        p_type, p_offset, p_vaddr, _p_paddr, p_filesz = struct.unpack_from("<5I", blob, off)
        if p_type == 1 and p_vaddr <= rva < p_vaddr + p_filesz:
            return p_offset + (rva - p_vaddr)
    raise ValueError(f"RVA {rva:#x} not covered by any ELF PT_LOAD segment")


def patch_libil2cpp(blob: bytes, *, mode: str = "dual") -> tuple[bytes, list[dict]]:
    """Patch JP 2.9 armeabi-v7a libil2cpp.so for GalTouch + GalInteract.

    Raises ValueError on any preimage mismatch so silent corruption is impossible.
    """
    if mode != "dual":
        raise ValueError(f"unsupported galtouch patch mode: {mode!r}")
    out = bytearray(blob)
    audit: list[dict] = []
    for site in DUAL_MODE_SITES:
        file_off = elf32_rva_to_offset(blob, site.rva)
        if site.expected_context:
            ctx_off = file_off + site.context_offset
            actual_ctx = bytes(out[ctx_off : ctx_off + len(site.expected_context)])
            if actual_ctx != site.expected_context:
                raise ValueError(
                    f"{site.name} context mismatch at {site.rva:#x} (file {ctx_off:#x}): "
                    f"got {actual_ctx.hex()}, expected {site.expected_context.hex()}"
                )
        actual = bytes(out[file_off : file_off + len(site.expected)])
        if actual != site.expected:
            raise ValueError(
                f"{site.name} preimage mismatch at {site.rva:#x} (file {file_off:#x}): "
                f"got {actual.hex()}, expected {site.expected.hex()}"
            )
        out[file_off : file_off + len(site.replacement)] = site.replacement
        audit.append({
            "name": site.name,
            "rva": f"{site.rva:#x}",
            "file_offset": f"{file_off:#x}",
            "before": site.expected.hex(),
            "after": site.replacement.hex(),
        })
    return bytes(out), audit
