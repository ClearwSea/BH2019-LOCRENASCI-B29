import hashlib
import struct
import unittest
import json
import os
import sys
from pathlib import Path

from table29 import evolution_chains, read_tables, textmap_from_raw


def unity_string(value):
    raw = value.encode('utf-8')
    return struct.pack('<i', len(raw)) + raw + b'\0' * (-len(raw) % 4)


def table(*pairs):
    return (bytes(28) + unity_string('TextMap') + struct.pack('<i', len(pairs))
            + b''.join(unity_string(k) + unity_string(v) for k, v in pairs))


class TextMapTests(unittest.TestCase):
    def test_utf8_and_alignment(self):
        self.assertEqual(textmap_from_raw(table(('a', '琪亚娜'), ('abcd', '月下初拥'))),
                         {'a': '琪亚娜', 'abcd': '月下初拥'})

    def test_rejects_duplicate_keys_and_truncation(self):
        with self.assertRaises(ValueError):
            textmap_from_raw(table(('x', '一'), ('x', '二')))
        with self.assertRaises(ValueError):
            textmap_from_raw(table(('x', '一'))[:-3])


class EvolutionTests(unittest.TestCase):
    def test_evolution_order_and_isolated_form(self):
        rows = [{'ID': 2, 'evoID': 3}, {'ID': 1, 'evoID': 2},
                {'ID': 3, 'evoID': 0}, {'ID': 4, 'evoID': 0}]
        self.assertEqual([[r['ID'] for r in chain] for chain in evolution_chains(rows)],
                         [[1, 2, 3], [4]])

    def test_rejects_broken_ambiguous_and_cyclic_chains(self):
        for rows in ([{'ID': 1, 'evoID': 2}],
                     [{'ID': 1, 'evoID': 3}, {'ID': 2, 'evoID': 3}, {'ID': 3, 'evoID': 0}],
                     [{'ID': 1, 'evoID': 2}, {'ID': 2, 'evoID': 1}],
                     [{'ID': 1, 'evoID': 0}, {'ID': 1, 'evoID': 0}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                evolution_chains(rows)


@unittest.skipUnless(os.environ.get('BH29_EXCEL_CAB') and os.environ.get('BH29_UNITYPY_PATH'),
                     'set BH29_EXCEL_CAB and BH29_UNITYPY_PATH for real-table checks')
class RealTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.environ['BH29_UNITYPY_PATH'])
        cls.tables = read_tables(os.environ['BH29_EXCEL_CAB'],
                                 {'AvatarData', 'TextMap', 'WeaponData', 'StigmataData'})

    def test_guide_fixture_matches_all_native_rows(self):
        fixture = Path(__file__).resolve().parents[2] / 'server29/fixtures/guide_ids29.json'
        actual = json.loads(fixture.read_text(encoding='utf8'))
        cab = Path(os.environ['BH29_EXCEL_CAB'])
        self.assertEqual(actual['cab_sha256'], hashlib.sha256(cab.read_bytes()).hexdigest())
        tables = read_tables(cab, {'TutorialData', 'StageTutorialData', 'CgData', 'TutorialStepData'})
        expected = {name: sorted({r[key] for r in tables[name] if r[key] > 0}) for name, key in
                    (('TutorialData', 'id'), ('StageTutorialData', 'tutorialId'), ('CgData', 'CgID'), ('TutorialStepData', 'id'))}
        self.assertEqual(actual['tables'], sorted(expected))
        self.assertEqual(actual['ids'], sorted(set().union(*map(set, expected.values()))))

    def test_avatar_source_set_and_translations(self):
        fixture = Path(__file__).resolve().parents[2] / 'server29/fixtures/gacha_avatars.json'
        expected = {row['avatar'] for row in json.loads(fixture.read_text(encoding='utf8'))['avatars']}
        avatars = self.tables['AvatarData']
        self.assertEqual(len(avatars), 39)
        self.assertEqual({row['avatarID'] for row in avatars}, expected)
        for row in avatars:
            name = self.tables['TextMap'].get(row['fullName'], '')
            self.assertTrue(name and '\ufffd' not in name, row['avatarID'])
        self.assertEqual(self.tables['TextMap']['Avatar_Name_101'], '领域装·白练')

    def test_all_source_gear_forms_in_one_chain(self):
        for name in ('WeaponData', 'StigmataData'):
            rows = self.tables[name]
            chains = evolution_chains(rows)
            forms = [row['ID'] for chain in chains for row in chain]
            self.assertEqual(len(forms), len(set(forms)))
            self.assertEqual(set(forms), {row['ID'] for row in rows})


if __name__ == '__main__':
    unittest.main()
