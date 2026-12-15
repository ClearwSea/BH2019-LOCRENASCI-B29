import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from game29 import StartupConfirmation


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.pending = root / 'abi.pending'
        self.live = root / 'abi.live'
        self.account = root / 'save/account.json'
        self.value = str(uuid.uuid4())
        self.pending.write_text(self.value, 'ascii')

    def test_no_request(self):
        self.pending.unlink()
        self.assertIsNone(StartupConfirmation(self.account).token)
        self.pending.write_bytes(b'\xff')
        self.assertIsNone(StartupConfirmation(self.account).token)

    @patch('game29.time.monotonic')
    def test_stable_heartbeat(self, clock):
        c = StartupConfirmation(self.account)
        c.sent(11, 0)
        c.sent(63, 2)
        c.sent(1, None)
        self.assertFalse(self.live.exists())
        clock.return_value = 1
        c.sent(63, 0)
        clock.return_value = 10
        c.sent(1, None)
        self.assertFalse(self.live.exists())
        clock.return_value = 11
        c.sent(1, None)
        self.assertEqual(self.live.read_text('ascii'), self.value)
        self.assertIsNone(c.token)

    @patch('game29.time.monotonic')
    def test_changed_request_or_login(self, clock):
        for reset in (True, False):
            clock.return_value = 1
            c = StartupConfirmation(self.account)
            c.sent(63, 0)
            c.sent(11, 0)
            if reset:
                c.sent(7, 0)
            else:
                self.pending.write_text(str(uuid.uuid4()), 'ascii')
            clock.return_value = 15
            c.sent(1, None)
            self.assertFalse(self.live.exists())
