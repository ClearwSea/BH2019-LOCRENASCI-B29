"""R40 client regression. Supply a clean JP 2.9 or R39 APK as BH29_PICKER_BASE."""
import os
import struct
import unittest
from zipfile import ZipFile

if __package__:
    from . import abyss_picker29 as picker
else:
    import abyss_picker29 as picker


class AbyssPickerTests(unittest.TestCase):
    def test_reject_unknown(self):
        with self.assertRaises(ValueError):
            picker.patch_libil2cpp(b'')

    @unittest.skipUnless(os.getenv('BH29_PICKER_BASE'), 'requires JP 2.9 game library')
    def test_only_two_branches_change_and_destination_is_background_close(self):
        with ZipFile(os.environ['BH29_PICKER_BASE']) as archive:
            src = archive.read('lib/armeabi-v7a/libil2cpp.so')
        result, audit = picker.patch_libil2cpp(src)
        self.assertEqual(len(result), len(src))
        self.assertEqual(set(audit), {'OnEndlessBtnClick','OnOWEndlessBtnClick'})
        restored = bytearray(result)
        for row in audit.values():
            pos = row['offset']
            instruction = struct.unpack_from('<I',result,pos)[0]
            self.assertEqual(instruction >> 24, 0xEB)
            self.assertEqual(pos + 8 + 4 * (instruction & 0xFFFFFF), picker.DISMISS)
            restored[pos:pos+4] = src[pos:pos+4]
        self.assertEqual(bytes(restored),src)
        with self.assertRaises(ValueError):
            picker.patch_libil2cpp(result)
