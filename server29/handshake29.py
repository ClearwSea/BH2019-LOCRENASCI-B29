import hashlib
import hmac
import ipaddress
import json
import os
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

ASSET_ROOT = Path(os.environ.get('BH3_CN_GACHA_ASSET_ROOT') or
                  Path(__file__).resolve().parent / 'Resources/event/gachapic')
ASSET_FILES = json.loads((Path(__file__).parent / 'fixtures' / 'cn_gacha_assets.json').read_text(encoding='utf8'))['files']
ASSET_PREFIXES = ('/asset_bundle/event/gachapic/', '/assets/event/gachapic/')
VERSION_PREFIXES = ('/asset_bundle', '/assets', '')
LOOPBACK = '127.0.0.1'

def dynamic_assets_enabled():
    if os.environ.get('BH3_GACHA_DYNAMIC_ASSETS') != '1':
        return False
    for name in ('BH3_GACHA_VERSION_BUNDLE', 'BH3_GACHA_RESOURCE_BUNDLE'):
        path = os.environ.get(name)
        if not path or not Path(path).is_file():
            return False
    return True


class GMRoutes(BaseHTTPRequestHandler):
    def gm(self, path, method):
        if not path.startswith('/gm/'):
            return False
        if (not ipaddress.ip_address(self.client_address[0]).is_loopback or
                not self.gm_authorized() or
                self.headers.get('Origin') or self.headers.get('Sec-Fetch-Site')):
            self.send_error(404)
            return True
        from modules29 import presets_gm, missions_mail
        if (method, path) == ('POST', '/gm/command'):
            if not isinstance(self, GMHTTP):
                self.send_error(404)
                return True
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length < 1 or length > 65536 or self.headers.get_content_type() != 'application/json':
                    raise ValueError('invalid request')
                payload = json.loads(self.rfile.read(length))
                from modules29.gm_api29 import command
                result = command(self.server.context, payload)
                body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf8'); status = 200
            except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                body = json.dumps({'ok': False, 'message': str(exc)}, ensure_ascii=False).encode('utf8'); status = 400
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body)
            return True
        routes = {('GET', '/gm/state'): presets_gm.snapshot,
                  ('POST', '/gm/preset/full'): presets_gm.apply_full_preset,
                  ('POST', '/gm/preset/reset'): presets_gm.reset_account,
                  ('POST', '/gm/grant'): presets_gm.grant,
                  ('POST', '/gm/mail'): missions_mail.add_mail}
        action = routes.get((method, path))
        if action is None:
            self.send_error(404)
            return True
        try:
            if method == 'POST':
                length = int(self.headers.get('Content-Length', '0'))
                if length < 0 or length > 65536 or self.headers.get_content_type() != 'application/json':
                    raise ValueError('invalid request')
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError('invalid request')
                if action not in (presets_gm.grant, missions_mail.add_mail) and payload:
                    raise ValueError('unexpected fields')
                if isinstance(self, GMHTTP):
                    from modules29.gm_api29 import legacy
                    result = legacy(self.server.context, path, payload)
                else:
                    result = action(self.server.context.save, payload) if action in (presets_gm.grant, missions_mail.add_mail) else action(self.server.context.save)
            else:
                result = action(self.server.context.save)
            body = json.dumps(result, ensure_ascii=False).encode('utf8')
            status = 200
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            body = json.dumps({'error': str(exc)}).encode('utf8')
            status = 400
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def log_message(self, *args):
        pass


class GMHTTP(GMRoutes):
    timeout = 5

    def gm_authorized(self):
        token = self.server.gm_token
        return bool(token) and hmac.compare_digest(
            self.headers.get('Authorization', '').encode(), f'Bearer {token}'.encode()
        )

    def do_GET(self):
        if not self.gm(urlsplit(self.path).path, 'GET'):
            self.send_error(404)

    def do_POST(self):
        if not self.gm(urlsplit(self.path).path, 'POST'):
            self.send_error(404)


class HTTP(GMRoutes):
    def gm_authorized(self):
        return getattr(self.server, 'legacy_gm', True) and os.environ.get('BH3_ENABLE_LOCAL_GM') == '1'

    def do_GET(self):
        path = urlsplit(self.path).path
        if self.gm(path, 'GET'):
            return
        event_version = os.environ.get('BH3_GACHA_VERSION_BUNDLE')
        resource_version = os.environ.get('BH3_GACHA_RESOURCE_BUNDLE')
        event_routes = {prefix + suffix for prefix in VERSION_PREFIXES for suffix in
                        ('/event/build.status', '/event/android_compressed/ResourceVersion.unity3d')}
        resource_routes = {prefix + '/resource/android_compressed/ResourceVersion.unity3d'
                           for prefix in VERSION_PREFIXES}
        version_file = event_version if path in event_routes else (
            resource_version if path in resource_routes else None)
        if version_file:
            try:
                bundle = Path(version_file).read_bytes()
                body = b'p5b-local-1\n' if path.endswith('/build.status') else bundle
                status = 200
            except OSError:
                body, status = b'Not Found\n', 404
            self.server.context.log('http.jsonl',method='GET',path=self.path,status=status,asset='event-version')
            self.send_response(status)
            self.send_header('Content-Type', 'text/plain' if path.endswith('/build.status') else 'application/octet-stream')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        for prefix in ASSET_PREFIXES + tuple(p + tail for p in VERSION_PREFIXES for tail in ('/event/android_compressed/event/gachapic/', '/event/android_compressed/')):
            if path.startswith(prefix):
                name = path[len(prefix):]
                if name + '.unity3d' in ASSET_FILES:
                    name += '.unity3d'
                expected = ASSET_FILES.get(name)
                body = None
                if expected is not None:
                    try:
                        data = (ASSET_ROOT / name).read_bytes()
                        if len(data) == expected['size'] and hashlib.sha256(data).hexdigest() == expected['sha256']:
                            body = data
                    except OSError:
                        pass
                status = 200 if body is not None else 404
                if body is None:
                    body = b'Not Found\n'
                self.server.context.log('http.jsonl',method='GET',path=self.path,status=status,asset=name)
                self.send_response(status)
                self.send_header('Content-Type', 'application/octet-stream' if status == 200 else 'text/plain')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        port=self.server.server_address[1]; game=self.server.game_port
        base=f'http://{LOOPBACK}:{port}'; endpoint={'ip':LOOPBACK,'port':game}
        dispatch={'retcode':0,'region_list':[{'name':'os','title':'Asia','dispatch_url':base+'/query_gateway'}]}
        gateway={'retcode':0,'gateway':endpoint,'gameserver':endpoint,'is_data_ready':True,'account_url':base+'/account','account_url_backup':base+'/account','asset_boundle_url':base+'/asset_bundle','server_cur_time':0,'server_cur_timezone':8,'ext':{'data_use_asset_boundle':'','res_use_asset_boundle':'','ex_res_use_http':'','update_streaming_asb':'','streaming_asb_check_crc':'','ex_res_server_url':f'{LOOPBACK}:{port}/assets','ex_res_filename':'','ex_res_video_path':'','ex_res_version_code':'','oaserver_url':base+'/account'}}
        if dynamic_assets_enabled():
            gateway['ext']['res_use_asset_boundle'] = '1'
        result={'/query_dispatch':dispatch,'/query_gateway':gateway}.get(urlsplit(self.path).path)
        status=200 if result is not None else 404
        body=json.dumps(result,separators=(',',':')).encode() if result is not None else b'Not Found\n'
        self.server.context.log('http.jsonl',method='GET',path=self.path,status=status,response=body.decode())
        self.send_response(status); self.send_header('Content-Type','application/json' if status==200 else 'text/plain'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        if self.gm(urlsplit(self.path).path, 'POST'):
            return
        length=int(self.headers.get('Content-Length','0')); data=self.rfile.read(length)
        self.server.context.log('http.jsonl',method='POST',path=self.path,status=404,body_hex=data.hex())
        self.send_error(404)
