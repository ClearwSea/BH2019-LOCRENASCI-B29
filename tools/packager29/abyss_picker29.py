"""JP 2.9 ARMv7: dismiss the abyss picker before navigating to either ranking.

Both parameterless button handlers save LR, then set an otherwise unused frame
pointer. Call the dialog's existing background-click handler in that slot.
The original stack, alignment, register restores and both navigation tails stay
unchanged. Only the two audited leaf wrappers match these whole-method hashes.
"""
from hashlib import sha256
from struct import pack

DISMISS = 0x36EEB68
CALLBACKS = {
    'OnOWEndlessBtnClick': (0x36EE6BC, '819b014cbc80c888c8fa0b2113db88080adb02b4ff719c7f478321bb8846b63a'),
    'OnEndlessBtnClick': (0x36EE790, 'bf635c107729b1e577c558a9b7708e6ed8ffc86c863fa5e721d3617d04717176'),
}
CLOSE_HASH = 'c6f23de254cc3e0a1a5e1e98eac6185f23dcc38e45f7c5cd0ae55027cb59ffae'


def patch_libil2cpp(source):
    if sha256(source[DISMISS:DISMISS+292]).hexdigest() != CLOSE_HASH:
        raise ValueError('Unexpected OWEndlessSelectDialogContext.OnBGClick/Close')
    result = bytearray(source)
    audit = {}
    for name, (entry, digest) in CALLBACKS.items():
        if sha256(source[entry:entry+212]).hexdigest() != digest:
            raise ValueError('Unexpected abyss handler: ' + name)
        site = entry + 4
        call = pack('<I', 0xEB000000 | ((DISMISS - site - 8) // 4))
        result[site:site+4] = call
        audit[name] = dict(offset=site, before=source[site:site+4].hex(), after=call.hex())
    return bytes(result), audit
