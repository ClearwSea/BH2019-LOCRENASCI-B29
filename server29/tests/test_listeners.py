import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import game29
from save29 import Save

SCRATCH = Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p10a'


class ListenerTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name) / 'runtime'
        self.save = Path(temporary.name) / 'save.json'

    def launch(self, token='bridge-test-token'):
        with patch.dict(os.environ, {'BH3_GM_TOKEN': token, 'BH3_ENABLE_LOCAL_GM': '1'}):
            servers = game29.start(self.output, self.save, 0, 0, 0)
        for server in servers:
            self.addCleanup(server.server_close)
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
            thread.start()
            self.addCleanup(thread.join)
            self.addCleanup(server.shutdown)
        return servers

    def request(self, server, route, token=None, payload=None, **headers):
        if token is not None:
            headers['Authorization'] = f'Bearer {token}'
        body = None if payload is None else json.dumps(payload).encode()
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = Request(f'http://127.0.0.1:{server.server_port}{route}', data=body, headers=headers)
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    def assert_hidden(self, *args, **kwargs):
        with self.assertRaises(HTTPError) as error:
            self.request(*args, **kwargs)
        self.assertEqual(error.exception.code, 404)

    def test_random_ports_and_gm_authorization(self):
        http, tcp, gm = self.launch()
        self.assertEqual({server.server_address[0] for server in (http, tcp, gm)}, {'127.0.0.1'})
        self.assertEqual(len({server.server_address[1] for server in (http, tcp, gm)}), 3)
        self.assertIs(http.context.save, tcp.context.save)
        self.assertIs(http.context.save, gm.context.save)
        dispatch = self.request(http, '/query_dispatch')
        self.assertEqual(dispatch['region_list'][0]['dispatch_url'],
                         f'http://127.0.0.1:{http.server_port}/query_gateway')
        gateway = self.request(http, '/query_gateway')
        self.assertEqual(gateway['gateway'], {'ip': '127.0.0.1', 'port': tcp.server_address[1]})
        self.assert_hidden(gm, '/query_dispatch', 'bridge-test-token')
        with patch.dict(os.environ, {'BH3_ENABLE_LOCAL_GM': '1'}):
            self.assert_hidden(http, '/gm/state', 'bridge-test-token')
            self.assert_hidden(http, '/gm/grant', 'bridge-test-token', {'resources': {'hcoin': 7}})
        self.assert_hidden(gm, '/gm/state')
        self.assert_hidden(gm, '/gm/state', 'incorrect')
        self.assert_hidden(gm, '/gm/state', 'bridge-test-token', Origin='https://example.test')
        before = self.save.read_bytes()
        self.assert_hidden(gm, '/gm/grant', payload={'resources': {'hcoin': 7}})
        self.assertEqual(self.save.read_bytes(), before)
        initial = self.request(gm, '/gm/state', 'bridge-test-token')
        saved = self.request(gm, '/gm/grant', 'bridge-test-token', {'resources': {'hcoin': 7}})
        self.assertEqual(saved['main']['hcoin'], initial['main']['hcoin'] + 7)
        self.assertEqual(self.request(gm, '/gm/state', 'bridge-test-token'), saved)
        self.assertEqual(Save(self.save).data, saved)

    def test_missing_token_disables_bridge_routes(self):
        _, _, gm = self.launch(token='')
        self.assert_hidden(gm, '/gm/state')
        self.assert_hidden(gm, '/gm/state', 'bridge-test-token')

    def test_conflicts_exit_without_releasing_the_original_listener(self):
        for index, name in enumerate(('HTTP', 'TCP', 'GM')):
            with self.subTest(name=name), socket.socket() as occupied:
                occupied.bind(('127.0.0.1', 0))
                occupied.listen()
                address = occupied.getsockname()
                ports = ['0', '0', '0']
                ports[index] = str(address[1])
                result = subprocess.run(
                    [sys.executable, '-B', str(ROOT / 'server29.py'), '--output-dir', str(self.output),
                     '--save', str(self.save), '--http-port', ports[0], '--tcp-port', ports[1],
                     '--gm-port', ports[2]],
                    capture_output=True, text=True, timeout=8,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn(f'{name} bind to 127.0.0.1:{address[1]} failed', result.stderr)
                self.assertNotIn('READY', result.stdout)
                self.assertFalse(self.save.exists())
                self.assertFalse(self.output.exists())
                with socket.create_connection(address, timeout=3), occupied.accept()[0]:
                    pass

    def test_duplicate_override_releases_previous_bind(self):
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        with self.assertRaisesRegex(game29.ListenerBindError, f'GM bind to 127.0.0.1:{port} failed'):
            game29.start(self.output, self.save, port, 0, port)
        with socket.socket() as released:
            released.bind(('127.0.0.1', port))

    def test_cli_defaults(self):
        argv = ['server29.py', '--output-dir', str(self.output), '--save', str(self.save)]
        with patch.object(sys, 'argv', argv), patch.object(game29, 'start', side_effect=RuntimeError) as start:
            with self.assertRaises(RuntimeError):
                game29.main()
        start.assert_called_once_with(self.output, self.save, 32989, 32961, 32981)
