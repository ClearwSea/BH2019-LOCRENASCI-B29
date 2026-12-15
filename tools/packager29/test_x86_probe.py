"""Offline checks for the developer-only x86 assembly path."""
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import urlopen
from zipfile import ZipFile

if __package__:
    from . import x86_probe as x
else:
    import x86_probe as x


class ProbeTests(unittest.TestCase):
    def test_bridge_parity(self):
        if __package__:
            from . import galtouch29, x86_gameplay as game
        else:
            import galtouch29
            import x86_gameplay as game
        self.assertEqual([site.name.split(':')[0] for site in galtouch29.DUAL_MODE_SITES],
                         [row[0] for row in game.BRIDGE])
        self.assertEqual(len({row[1] for row in game.BRIDGE}), len(game.BRIDGE))
        for site, (_, pos, before, replacement) in zip(galtouch29.DUAL_MODE_SITES, game.BRIDGE):
            self.assertLessEqual(len(bytes.fromhex(replacement)), len(bytes.fromhex(before)))
            if site.replacement == galtouch29.ARM_MOV_R0_0_BX_LR:
                self.assertEqual(replacement, '31c0c3')
            elif site.replacement == galtouch29.ARM_MOV_R0_1_BX_LR:
                self.assertEqual(replacement, 'b801000000c3')
            elif site.replacement == galtouch29.ARM_NOP:
                self.assertEqual(replacement, '')
            else:
                self.assertEqual(pos + 5 + int.from_bytes(bytes.fromhex(replacement)[1:],
                                                         'little', signed=True), 0x2483f5b)

    def test_gameplay_rejects_foreign_input_before_build(self):
        if __package__:
            from . import x86_gameplay as game
        else:
            import x86_gameplay as game
        with patch.object(game.subprocess, "run") as build:
            for raw in (b"", b"\x7fELF" + bytes(256)):
                with self.assertRaisesRegex(ValueError, "original JP"):
                    game.gameplay(raw, None, None)
            build.assert_not_called()

    def test_gateway_variants(self):
        original = (x.ROOT / x.HANDSHAKE).read_bytes()
        with patch.dict(os.environ, {}, clear=True):
            for raw, expected in [(original, ""), (x.local_gateway(original), "0")]:
                scope = {"__file__": str(x.ROOT / x.HANDSHAKE), "__name__": "probe_test"}
                exec(compile(raw, x.HANDSHAKE, "exec"), scope)
                with ThreadingHTTPServer(("127.0.0.1", 0), scope["HTTP"]) as server:
                    server.context = SimpleNamespace(log=lambda *a, **kw: None)
                    server.game_port = 32961
                    thread = threading.Thread(target=server.serve_forever, args=(0.02,))
                    thread.start()
                    try:
                        with urlopen(f"http://127.0.0.1:{server.server_port}/query_gateway", timeout=3) as response:
                            ext = json.load(response)["ext"]
                        self.assertEqual(ext["data_use_asset_boundle"], expected)
                        self.assertEqual(ext["res_use_asset_boundle"], expected)
                        self.assertEqual(ext["update_streaming_asb"], "")
                    finally:
                        server.shutdown()
                        thread.join()

    def test_unknown_or_repeated_patch(self):
        raw = (x.ROOT / x.HANDSHAKE).read_bytes()
        for value in [b"", raw + raw, x.local_gateway(raw)]:
            with self.assertRaises(ValueError):
                x.local_gateway(value)

    def test_wrong_abi(self):
        for machine in [40, 62, 183]:
            header = bytearray(52)
            header[:6] = b"\x7fELF\x01\x01"
            header[18] = machine
            with self.assertRaises(ValueError):
                x.require_x86(header, "mismatch")

    def test_runtime_ledger(self):
        members = {x.HANDSHAKE: (x.ROOT / x.HANDSHAKE).read_bytes(),
                   "server29/keep.py": b"unchanged"}
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            for key, data in members.items():
                archive.writestr(key, data)
        raw = stream.getvalue()
        manifest = dict(archive_sha256=x.builder.sha(raw),
                        entries=[dict(path=k, size=len(v), sha256=x.builder.sha(v))
                                 for k, v in members.items()])
        result = x.adapt_runtime(raw, json.dumps(manifest))
        actual = json.loads(result[x.MANIFEST])
        self.assertEqual(actual["archive_sha256"], x.builder.sha(result[x.RUNTIME]))
        with ZipFile(BytesIO(result[x.RUNTIME])) as archive:
            self.assertEqual(archive.read("server29/keep.py"), members["server29/keep.py"])
            for row in actual["entries"]:
                data = archive.read(row["path"])
                self.assertEqual(row["sha256"], x.builder.sha(data))
                self.assertEqual(row["size"], len(data))
        manifest["entries"][0]["size"] += 1
        with self.assertRaises(ValueError):
            x.adapt_runtime(raw, json.dumps(manifest))


if __name__ == "__main__":
    unittest.main()
