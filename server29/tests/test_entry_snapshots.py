import copy
import unittest
from types import SimpleNamespace

import game29 as codec
from modules29 import init_compat


class SnapshotReadOnlyTests(unittest.TestCase):
    def test_existing_empty_snapshots_and_unsupported_state(self):
        for cmd, key, response, flag in ((125, 'weekday_activities', 126, 3),
                                         (231, 'extra_story_chapters', 232, None)):
            for value in ([], [{'id': 1}], None):
                with self.subTest(cmd=cmd, value=value):
                    snapshots = {} if value is None else {key: value}
                    state = {'main': {'level': 2}, 'local_snapshots': snapshots}
                    before = copy.deepcopy(state)
                    notes = []
                    save = SimpleNamespace(reload=lambda: state)
                    result = init_compat.dispatch(cmd, save, b'', codec, notes.append, {})
                    self.assertEqual(state, before)
                    if value == [] or value is None:
                        expected = codec.field(1, 0)
                        if flag:
                            expected += codec.field(flag, 1)
                        self.assertEqual(result, (response, expected, 0))
                        self.assertEqual(notes, [])
                    else:
                        self.assertIsNone(result)
                        self.assertTrue(notes)
