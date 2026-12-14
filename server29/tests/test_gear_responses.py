from pathlib import Path
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frame29
import game29 as game
from test_home_wire import live_client, recv_packet, ROOT


class GearResponses(unittest.TestCase):
    def test_disabled_titles_and_retired_goods_preserve_existing_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            state = json.loads((ROOT / 'fixtures/save_v29_lv80.json').read_bytes())
            item = state['stigmata'][0]
            item.update(title_level=1, title_id=101001, title_exp=100)
            state['materials'] = [dict(id=i, num=10) for i in (8002, 8202, 8301, 8302, 8401)]
            path.write_text(json.dumps(state), encoding='utf8')
            before = path.read_bytes()
            with live_client(root, path) as client:
                def request(cmd, body, expected):
                    client.sendall(frame29.pack(cmd, body))
                    packet = recv_packet(client)
                    self.assertEqual(packet['header']['cmd'], cmd + 1)
                    self.assertEqual(game.decode(bytes.fromhex(packet['body_hex']))[1], [expected])

                uid = game.field(1, item['unique_id'])
                for cmd in (324, 326, 328, 330):
                    request(cmd, uid + (game.field(2, 2) if cmd == 328 else b''), 1)
                for sid, gids in ((7, (800707, 800708, 800709, 310, 308, 309)), (8, (800754, 210))):
                    for gid in gids:
                        request(203, game.field(1, sid) + game.field(2, gid), 2)
                request(26, game.ALL_EQUIPMENT, 0)
                self.assertEqual(path.read_bytes(), before)

    def test_rejection_and_follow_up_on_one_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', path)
            with live_client(root, path) as client:
                def expect(cmd, body, expected):
                    client.sendall(frame29.pack(cmd, body))
                    packet = recv_packet(client)
                    self.assertEqual(packet['header']['cmd'], cmd + 1)
                    self.assertEqual(game.decode(bytes.fromhex(packet['body_hex']))[1], [expected], cmd)
                before = path.read_bytes()
                for cmd in (31, 33, 37, 39, 74, 179, 191, 193, 195, 324, 326, 328, 330, 332, 870, 872, 1668, 1957):
                    expect(cmd, b'', 5 if cmd == 39 else 1)
                with patch.object(game.Save, 'commit', side_effect=OSError('write failed')) as commit:
                    expect(39, game.field(1,101)+game.field(2,1)+game.field(3,1), 1)
                    commit.assert_called_once()
                expect(26, game.ALL_EQUIPMENT, 0)
                self.assertEqual(path.read_bytes(), before)



