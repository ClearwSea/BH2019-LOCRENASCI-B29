"""Verified private runtime and lifecycle for the embedded 2.9 server."""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import socket
import sys
import tempfile
import threading
from urllib.request import Request, urlopen
import zipfile

_runtime = None


def _asset(context, name):
    from java import jarray, jbyte
    stream = context.getAssets().open(name)
    buf = jarray(jbyte)(65536)
    out = io.BytesIO()
    try:
        while True:
            count = stream.read(buf)
            if count < 0:
                break
            out.write(bytes(buf)[:count])
    finally:
        stream.close()
    return out.getvalue()


def _publish(files, raw, metadata):
    manifest = json.loads(metadata)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != manifest['archive_sha256']:
        raise ValueError('runtime archive checksum mismatch')
    records = manifest['entries']
    names = [r['path'] for r in records]
    if len(names) != len(set(names)):
        raise ValueError('duplicate manifest member')
    stage = files / ('server29-runtime-' + digest)
    # Always verify extracted files, including after a process restart.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        actual = archive.namelist()
        if len(actual) != len(set(actual)) or set(actual) != set(names):
            raise ValueError('runtime archive member mismatch')
        with tempfile.TemporaryDirectory(prefix='.server29-', dir=files) as temp:
            output = Path(temp) / 'stage'
            output.mkdir()
            for record in records:
                name = record['path']
                path = PurePosixPath(name)
                if not name.startswith('server29/') or path.is_absolute() or '..' in path.parts or '\\' in name:
                    raise ValueError('invalid runtime path')
                payload = archive.read(name)
                if len(payload) != record['size'] or hashlib.sha256(payload).hexdigest() != record['sha256']:
                    raise ValueError('runtime member checksum mismatch: ' + name)
                target = output.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            if stage.exists():
                # Reuse only after checking every on-disk member against the manifest.
                existing = {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()}
                if existing != set(names):
                    raise ValueError('published runtime member mismatch')
                for record in records:
                    data = (stage / record['path']).read_bytes()
                    if len(data) != record['size'] or hashlib.sha256(data).hexdigest() != record['sha256']:
                        raise ValueError('published runtime checksum mismatch')
            else:
                output.rename(stage)
    return stage / 'server29'


class Runtime:
    def __init__(self, files, module, gm_assets):
        self.files, self.module = files, module
        self.servers, self.threads = (), []
        self.token_path = files / 'gm-token'
        self.active = set()
        self.lock = threading.Lock()
        self.editor_sessions = {}
        self.editor_assets = None
        self.gm_assets = gm_assets

    def start(self):
        self.token_path.unlink(missing_ok=True)
        token = secrets.token_urlsafe(32)
        os.environ['BH3_GM_TOKEN'] = token
        try:
            self.servers = self.module.start(self.files / 'server29-logs', self.files / 'save' / 'account.json', 32989, 32961, 32981)
            self.servers[0].context.gm_assets = self.gm_assets
            self.servers[0].context.catalog['gm_prototype'] = self.gm_assets[0]
            from modules29 import battle_lab29
            self.servers[0].context.catalog['battle_lab_stage_id'] = battle_lab29.STAGE_ID
            self.servers[0].context.catalog['battle_lab_capabilities'] = battle_lab29.CAPABILITIES
            self.servers[0].context.catalog['battle_lab_mailbox'] = self.files / 'gm-mailbox'
            battle_lab29.clear_session(self.servers[0].context.save, self.servers[0].context.catalog)
            for server in self.servers:
                server.daemon_threads = False
                original_process = server.process_request
                original_shutdown = server.shutdown_request
                def process(request, address, original=original_process):
                    with self.lock:
                        self.active.add(request)
                    try:
                        original(request, address)
                    except BaseException:
                        with self.lock:
                            self.active.discard(request)
                        raise
                def shutdown(request, original=original_shutdown):
                    try:
                        original(request)
                    finally:
                        with self.lock:
                            self.active.discard(request)
                server.process_request = process
                server.shutdown_request = shutdown
                thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
                thread.start()
                self.threads.append(thread)
            with urlopen('http://127.0.0.1:32989/query_gateway', timeout=5) as response:
                gateway = json.load(response)['gateway']
                if gateway != {'ip': '127.0.0.1', 'port': 32961}:
                    raise RuntimeError('unexpected gateway')
            with socket.create_connection(('127.0.0.1', 32961), timeout=5):
                pass
            request = Request('http://127.0.0.1:32981/gm/state', headers={'Authorization': 'Bearer ' + token})
            with urlopen(request, timeout=5) as response:
                json.load(response)
            fd = os.open(str(self.token_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf8') as stream:
                stream.write(token)
        except BaseException:
            self.stop()
            raise
        finally:
            os.environ.pop('BH3_GM_TOKEN', None)

    def stop(self):
        if self.servers:
            try:
                from modules29 import battle_lab29
                battle_lab29.clear_session(self.servers[0].context.save, self.servers[0].context.catalog)
            except Exception:
                pass
        for server, thread in zip(self.servers, self.threads):
            if thread.is_alive():
                server.shutdown()
        for thread in self.threads:
            thread.join()
        with self.lock:
            for connection in tuple(self.active):
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        for server in self.servers:
            server.server_close()
        self.servers, self.threads = (), []
        self.token_path.unlink(missing_ok=True)


def start(context):
    global _runtime
    if _runtime is not None:
        raise RuntimeError('service already running')
    files = Path(str(context.getFilesDir().getAbsolutePath()))
    stage = _publish(files, _asset(context, 'server29-runtime.zip'), _asset(context, 'server29-runtime.json'))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(stage))
    import game29
    gm_assets = tuple(json.loads(_asset(context, name)) for name in ('prototype-data.json', 'story-data.json'))
    runtime = Runtime(files, game29, gm_assets)
    _runtime = runtime
    try:
        runtime.start()
    except BaseException:
        # Keep the object reachable until any failed cleanup has been retried.
        if not runtime.servers:
            _runtime = None
        raise


def stop():
    global _runtime
    if _runtime is not None:
        _runtime.stop()
        _runtime = None


def _unique_json_object(fields):
    result = {}
    for key, value in fields:
        if key in result:
            raise ValueError('存档包含重复字段')
        result[key] = value
    return result


def _invalid_number(value):
    raise ValueError('存档包含非法数值')


def edit(context, exchange):
    """Run editor commands on the service worker, using TCP's own Save and lock."""
    from modules29.editor_api29 import EditorAPI

    if not isinstance(exchange, str) or not re.fullmatch(r'editor-[0-9a-f-]{36}\.json', exchange):
        raise ValueError('invalid editor exchange name')
    path = Path(str(context.getCacheDir().getAbsolutePath())) / exchange
    limit = 16 * 1024 * 1024
    if path.stat().st_size > limit:
        raise ValueError('editor request too large')
    command = json.loads(path.read_bytes())
    key = command['session']
    action = command['action']
    args = command['payload']
    runtime = _runtime
    game = runtime.servers[0].context
    try:
        if action == 'import':
            args = {'account': json.loads(args['content'].removeprefix('\ufeff'),
                                          object_pairs_hook=_unique_json_object,
                                          parse_constant=_invalid_number)}
        if runtime.editor_assets is None:
            runtime.editor_assets = tuple(json.loads(_asset(context, name))
                                          for name in ('prototype-data.json', 'story-data.json'))
        if action in ('load', 'create') and key not in runtime.editor_sessions:
            runtime.editor_sessions[key] = EditorAPI(game.save, game.catalog, *runtime.editor_assets)
        editor = runtime.editor_sessions.get(key)
        if editor is None:
            editor = EditorAPI(game.save, game.catalog, *runtime.editor_assets)
        result = editor.dispatch(action, args)
        if action == 'close':
            runtime.editor_sessions.pop(key, None)
        response = json.dumps({'ok': True, 'result': result}, ensure_ascii=False, allow_nan=False).encode('utf8')
        if len(response) > limit:
            raise ValueError('存档响应超过 16 MB')
    except ValueError as error:
        response = json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False).encode('utf8')
    with path.open('r+b') as stream:
        stream.write(response)
        stream.truncate()
