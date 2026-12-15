import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import handshake29
from http.server import ThreadingHTTPServer


class Context:
    def log(self, *args, **kwargs):
        pass


class AssetHttpTests(unittest.TestCase):
    def test_offline_defaults_without_cache(self):
        import runpy
        # Reloading in place invalidates the GMHTTP class already imported by game29.
        with patch.dict(os.environ, {}, clear=True):
            isolated = runpy.run_path(handshake29.__file__)
            self.assertEqual(isolated['ASSET_ROOT'],
                             Path(handshake29.__file__).resolve().parent / 'Resources/event/gachapic')
            self.assertFalse(isolated['dynamic_assets_enabled']())

    def test_optional_version_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            version = Path(temp) / 'ResourceVersion.unity3d'
            version.write_bytes(b'candidate-version-bundle')
            with patch.dict(os.environ, {'BH3_GACHA_VERSION_BUNDLE': str(version),
                                         'BH3_GACHA_RESOURCE_BUNDLE': str(version)}):
                server = ThreadingHTTPServer(('127.0.0.1', 0), handshake29.HTTP)
                server.context = Context()
                server.game_port = 16100
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    base = f'http://127.0.0.1:{server.server_port}'
                    with urlopen(base + '/query_gateway') as response:
                        self.assertEqual(json.load(response)['ext']['res_use_asset_boundle'], '')
                    with patch.dict(os.environ, {'BH3_GACHA_DYNAMIC_ASSETS': '1'}):
                        with urlopen(base + '/query_gateway') as response:
                            ext = json.load(response)['ext']
                        self.assertEqual(ext['res_use_asset_boundle'], '1')
                        self.assertEqual(ext['data_use_asset_boundle'], '')
                        with patch.dict(os.environ, {'BH3_GACHA_VERSION_BUNDLE': str(version.parent / 'missing')}):
                            with urlopen(base + '/query_gateway') as response:
                                self.assertEqual(json.load(response)['ext']['res_use_asset_boundle'], '')
                    for prefix in ('', '/asset_bundle', '/assets'):
                        with urlopen(base + prefix + '/event/build.status') as response:
                            self.assertEqual(response.read(), b'p5b-local-1\n')
                        with urlopen(base + prefix + '/event/android_compressed/ResourceVersion.unity3d') as response:
                            self.assertEqual(response.read(), b'candidate-version-bundle')
                        with urlopen(base + prefix + '/resource/android_compressed/ResourceVersion.unity3d') as response:
                            self.assertEqual(response.read(), b'candidate-version-bundle')
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_allowlist_and_integrity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b'UnityFS test fixture'
            name = 'test_123.unity3d'
            (root / name).write_bytes(payload)
            allowed = {name: {'size': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}}
            with patch.object(handshake29, 'ASSET_ROOT', root), patch.object(handshake29, 'ASSET_FILES', allowed):
                server = ThreadingHTTPServer(('127.0.0.1', 0), handshake29.HTTP)
                server.context = Context()
                server.game_port = 16100
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f'http://127.0.0.1:{server.server_port}'
                try:
                    for prefix in ('/asset_bundle/event/gachapic/', '/assets/event/gachapic/'):
                        with urlopen(base + prefix + name + '?v=1') as response:
                            self.assertEqual(response.read(), payload)
                            self.assertEqual(response.headers['Content-Type'], 'application/octet-stream')
                        for bad in ('unknown.unity3d', '../' + name, '%2e%2e%2f' + name):
                            with self.assertRaises(HTTPError) as failure:
                                urlopen(base + prefix + bad)
                            self.assertEqual(failure.exception.code, 404)
                    (root / name).write_bytes(b'changed')
                    with self.assertRaises(HTTPError) as failure:
                        urlopen(base + '/assets/event/gachapic/' + name)
                    self.assertEqual(failure.exception.code, 404)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_audited_cache_bytes(self):
        if not handshake29.ASSET_ROOT.is_dir():
            self.skipTest('CN asset cache not configured')
        server = ThreadingHTTPServer(('127.0.0.1', 0), handshake29.HTTP)
        server.context = Context()
        server.game_port = 16100
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for name, expected in handshake29.ASSET_FILES.items():
                with self.subTest(name=name):
                    with urlopen(f'http://127.0.0.1:{server.server_port}/assets/event/gachapic/{name}') as response:
                        data = response.read()
                    self.assertEqual(len(data), expected['size'])
                    self.assertEqual(hashlib.sha256(data).hexdigest(), expected['sha256'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

if __name__ == '__main__':
    unittest.main()
