import json, socket, tempfile, threading, unittest, shutil, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unittest.mock import patch
from urllib.request import urlopen
import server29 as s
import frame29
from save29 import Save

ROOT=Path(__file__).resolve().parent.parent
FIXTURES=ROOT / "fixtures"
SCRATCH=Path(os.environ.get("BH3_P1_TEST_DIR", str(Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p1/server-work')))
SCRATCH.mkdir(parents=True, exist_ok=True)
CAPTURE=Path(os.environ.get('BH3_P1_LOGIN_CAPTURE',str(Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/r2a3/route2/login/sample.bin')))

def recv_packet(sock):
    buf=b''
    while len(buf)<40:
        chunk=sock.recv(40-len(buf))
        if not chunk: raise EOFError('closed in header')
        buf+=chunk
    h=dict(zip(frame29.FIELDS,frame29.HEADER.unpack(buf)))
    rem=h['body_length']+4
    while rem:
        part=sock.recv(rem)
        if not part: raise EOFError('closed')
        buf+=part; rem-=len(part)
    return next(frame29.parse(buf))

def raw_fields(data):
    """Inspect encoded keys and values independently of the server decoder."""
    def varint_at(pos):
        value=0; shift=0
        while True:
            byte=data[pos]; pos+=1; value|=(byte & 127)<<shift
            if byte < 128: return value,pos
            shift+=7
    fields=[]; pos=0
    while pos < len(data):
        key,pos=varint_at(pos); tag,wire=key>>3,key&7
        if wire==0: value,pos=varint_at(pos)
        elif wire==2:
            size,pos=varint_at(pos); value=data[pos:pos+size]; pos+=size
            if len(value)!=size: raise ValueError('truncated field')
        else: raise ValueError(f'unexpected wire {wire}')
        fields.append((tag,wire,value))
    return fields

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=SCRATCH); self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_avatar_presence_zero_and_saved_values(self):
        path=self.root/'save.json'; shutil.copyfile(FIXTURES/'save_v29.json',path)
        data=json.loads(path.read_text(encoding='utf8'))
        data['avatars'][0].pop('touch_goodfeel',None)
        data['avatars'][0].pop('stage_goodfeel',None)
        path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        def query(expected):
            # Login now records one business day. A same-day avatar read must stay read-only.
            from modules29 import newbie
            newbie.touch_login(Save(path))
            before=path.read_bytes()
            http,tcp=s.start(self.root,path,0,0)
            threads=[threading.Thread(target=v.serve_forever,daemon=True) for v in (http,tcp)]
            for t in threads: t.start()
            try:
                with socket.create_connection(tcp.server_address,timeout=2) as c:
                    c.settimeout(2)
                    c.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(c)['header']['cmd'],5)
                    c.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(c)['header']['cmd'],7)
                    c.sendall(frame29.pack(24,s.field(1,0))); rsp=recv_packet(c)
                    self.assertEqual(rsp['header']['cmd'],25)
                    outer=raw_fields(bytes.fromhex(rsp['body_hex']))
                    avatars=[value for tag,wire,value in outer if (tag,wire)==(2,2)]
                    self.assertEqual(len(avatars),1)
                    avatar=raw_fields(avatars[0])
                    for tag,value in ((11,expected[0]),(13,expected[1])):
                        self.assertEqual([f for f in avatar if f[0]==tag],[(tag,0,value)])
            finally:
                for v in (http,tcp): v.shutdown(); v.server_close()
                for t in threads: t.join()
            self.assertEqual(path.read_bytes(),before)
        query((0,0))
        data['avatars'][0].update(touch_goodfeel=37,stage_goodfeel=84)
        path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        query((37,84))
    def test_capture_and_heartbeats(self):
        packets=list(frame29.parse(CAPTURE.read_bytes()))
        self.assertEqual([p['header']['cmd'] for p in packets],[4,1,1,1,1])
        self.assertEqual(packets[0]['header']['signature'],0xdc3c1142)
        self.assertEqual(packets[0]['header']['body_length'],344)
        self.assertTrue(all(p['signature_status']=='VALID' for p in packets))
        self.assertTrue(all(p['header']['signature']==0 and p['header']['body_length']==0 for p in packets[1:]))
    def test_save_filters_and_persistence(self):
        p=self.root/'save.json'; save=Save(p)
        for name,key in [('avatars','id'),('weapons','unique_id'),('stigmata','unique_id'),('stages','id')]:
            row=save.select(name,[0],key)[0]
            self.assertEqual(save.select(name,[row[key]],key),[row])
            self.assertEqual(save.select(name,[999999],key),[])
        self.assertIsNone(save.finish_local_cg([41001,99999],True))
        self.assertEqual(Save(p).data['finished_guides'],[])
        self.assertEqual(save.finish_local_cg([41001],False),[41001])
        save.data['main']['nickname']='Changed'; save.commit()
        self.assertEqual(Save(p).data['main']['nickname'],'Changed')
    def test_guide_replay_does_not_commit(self):
        path=self.root/'save.json'; save=Save(path)
        with patch.object(save, 'commit', wraps=save.commit) as commit:
            self.assertEqual(save.finish_local_cg([9083, 9083], False), [9083])
            self.assertEqual(commit.call_count, 1)
            before=path.read_bytes()
            self.assertEqual(save.finish_local_cg([9083], True), [9083])
            self.assertEqual(commit.call_count, 1)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(Save(path).data['finished_guides'], [9083])

    def test_http_heartbeat_and_partial_frames(self):
        http,tcp=s.start(self.root,self.root/'save.json',0,0)
        th=[threading.Thread(target=server.serve_forever,daemon=True) for server in (http,tcp)]
        for t in th:t.start()
        try:
            base=f'http://127.0.0.1:{http.server_port}'
            dispatch=json.load(urlopen(base+'/query_dispatch')); gateway=json.load(urlopen(dispatch['region_list'][0]['dispatch_url']))
            self.assertEqual(gateway['gateway']['port'],tcp.server_address[1])
            with socket.create_connection(tcp.server_address,timeout=2) as c:
                c.settimeout(2); packet=frame29.pack(1); c.sendall(packet[:7]); c.sendall(packet[7:]+packet)
                self.assertEqual(recv_packet(c)['header']['cmd'],1); self.assertEqual(recv_packet(c)['header']['cmd'],1)
        finally:
            for server in (http,tcp): server.shutdown(); server.server_close()
            for t in th:t.join()
    def test_handshake(self):
        http,tcp=s.start(self.root,self.root/'save.json',0,0)
        threads=[threading.Thread(target=server.serve_forever,daemon=True) for server in (http,tcp)]
        for thread in threads:
            thread.start()
        try:
            base=f'http://127.0.0.1:{http.server_port}'
            with urlopen(base+'/query_dispatch',timeout=2) as response:
                dispatch=json.load(response)
            with urlopen(dispatch['region_list'][0]['dispatch_url'],timeout=2) as response:
                gateway=json.load(response)['gateway']
            with socket.create_connection((gateway['ip'],gateway['port']),timeout=2) as c:
                c.settimeout(2)
                first_capture=CAPTURE.read_bytes()[:388]
                c.sendall(first_capture)
                token_response=recv_packet(c)
                self.assertEqual(token_response['header']['cmd'],5)
                self.assertEqual(s.decode(bytes.fromhex(token_response['body_hex']))[1],[0])
                c.sendall(frame29.pack(6,b''))
                login_response=recv_packet(c)
                self.assertEqual(login_response['header']['cmd'],7)
                self.assertEqual(s.decode(bytes.fromhex(login_response['body_hex']))[1],[0])
                c.sendall(frame29.pack(10,b'')); rsp=recv_packet(c)
                self.assertEqual(rsp['header']['cmd'],11); self.assertEqual(s.decode(bytes.fromhex(rsp['body_hex']))[1],[0])
                c.sendall(frame29.pack(24,s.field(1,0))); rsp=recv_packet(c)
                self.assertEqual(rsp['header']['cmd'],25); self.assertEqual(len(s.decode(bytes.fromhex(rsp['body_hex']))[2]),1)
                c.sendall(frame29.pack(24,s.field(1,101))); rsp=recv_packet(c)
                self.assertEqual(len(s.decode(bytes.fromhex(rsp['body_hex']))[2]),1)
                c.sendall(frame29.pack(24,s.field(1,999999))); rsp=recv_packet(c)
                self.assertNotIn(2,s.decode(bytes.fromhex(rsp['body_hex'])))
                for command, full, matched, selected, response in ((26,s.field(1,0)+s.field(2,0)+s.field(3,0),s.field(1,1),s.field(1,999999)+s.field(2,999999),27),(41,s.field(1,0),s.field(1,10101),s.field(1,999999),42)):
                    c.sendall(frame29.pack(command,full)); rsp=recv_packet(c)
                    self.assertEqual(rsp['header']['cmd'],response)
                    rows=s.decode(bytes.fromhex(rsp['body_hex']))[2]
                    if command==41:
                        self.assertEqual([s.decode(row)[1][0] for row in rows],[10101,10998])
                    else:
                        self.assertEqual(len(rows),1)
                    c.sendall(frame29.pack(command,matched)); rsp=recv_packet(c)
                    self.assertEqual(len(s.decode(bytes.fromhex(rsp['body_hex']))[2]),1)
                    c.sendall(frame29.pack(command,selected)); rsp=recv_packet(c)
                    self.assertNotIn(2,s.decode(bytes.fromhex(rsp['body_hex'])))
        finally:
            for server in (http,tcp):
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join()
    def test_captured_initialization_and_restart(self):
        capture=Path(os.environ.get('BH3_P1_INIT_CAPTURE',str(Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/r2b1/device-login/sample.bin')))
        capture_bytes=capture.read_bytes(); packets=list(frame29.parse(capture_bytes))
        def captured(x):
            start=x['offset']; return capture_bytes[start:start+frame29.HEADER.size+x['header']['body_length']+4]
        wanted={110,112,117,125,137,231,364,553,556,572,580,685,876,1105,1113,1226,1637,1775}
        frames={x['header']['cmd']:x for x in packets if x['header']['cmd'] in wanted or x['header']['cmd'] in (4,6,129)}
        self.assertTrue(wanted.issubset(frames))
        path=self.root/'save.json'; shutil.copyfile(FIXTURES/'save_v29.json',path)
        def launch():
            http,tcp=s.start(self.root,path,0,0)
            threads=[threading.Thread(target=v.serve_forever,daemon=True) for v in (http,tcp)]
            for t in threads: t.start()
            return http,tcp,threads
        def stop(http,tcp,threads):
            for v in (http,tcp): v.shutdown(); v.server_close()
            for t in threads: t.join()
        def auth(c):
            for cmd in (4,6):
                x=frames[cmd]; c.sendall(captured(x))
                self.assertEqual(s.decode(bytes.fromhex(recv_packet(c)['body_hex']))[1],[0])
        http,tcp,threads=launch()
        try:
            with socket.create_connection(tcp.server_address,timeout=2) as c:
                c.settimeout(2); auth(c)
                for cmd in sorted(wanted):
                    x=frames[cmd]; self.assertEqual(x['signature_status'],'VALID')
                    c.sendall(captured(x))
                    rsp=recv_packet(c)
                    self.assertEqual(rsp['signature_status'],'VALID')
                    self.assertEqual(rsp['header']['cmd'],1777 if cmd==1775 else cmd+1)
                    self.assertEqual(s.decode(bytes.fromhex(rsp['body_hex']))[1],[1 if cmd == 1775 else 0])
                    if cmd==1775:
                        schema=json.loads((ROOT/'schema29_r2b2.json').read_text(encoding='utf8'))
                        enum=next(field['enum_values'] for field in
                                  schema['messages']['GetClientSettingRsp']['fields'] if field['tag']==1)
                        self.assertEqual(s.decode(bytes.fromhex(rsp['body_hex']))[1],[enum['SUCC']])
                    if cmd==580:
                        card=s.decode(bytes.fromhex(rsp['body_hex']))
                        self.assertEqual(card[3],[101,0,0]); self.assertEqual(card[4],[0,0,0]); self.assertEqual(card[6],[b''])
                    if cmd==112:
                        mission_fields = s.decode(bytes.fromhex(rsp['body_hex']))
                        self.assertEqual(mission_fields[7], [1])
                        self.assertEqual(mission_fields[3], [0])
                        self.assertEqual(mission_fields[5], [0])
                        missions = {row[1][0]: row for row in map(s.decode, mission_fields[2])}
                        self.assertEqual(missions[10001], {1: [10001], 2: [2], 3: [0]})
                        self.assertEqual({key: missions[37006][key] for key in (1,2,3)},
                                         {1: [37006], 2: [2], 3: [0]})
                        self.assertEqual(missions[37006][5][0] - missions[37006][4][0], 86400)
                    if cmd==110:
                        config_body = bytes.fromhex(rsp['body_hex'])
                        self.assertTrue(set(range(1,11)).issubset(s.decode(config_body)))
                        self.assertEqual([item for item in raw_fields(config_body) if item[0] == 41],
                                         [(41, 0, 100_000_000)])
                        # Tag 85 must instantiate the JP object and keep the local battle checked.
                        checks = [item for item in raw_fields(config_body) if item[0] == 85]
                        self.assertEqual(checks, [(85, 2, bytes.fromhex('08f54e'))])
                        self.assertEqual(raw_fields(checks[0][2]), [(1, 0, 10101)])
                for _ in range(2):
                    c.sendall(captured(frames[129])); reply=s.decode(bytes.fromhex(recv_packet(c)['body_hex']))
                    self.assertEqual(reply[1],[0]); self.assertEqual(reply[2],[41001]); self.assertEqual(reply[3],[1])
                c.sendall(frame29.pack(129,s.field(1,41001)+s.field(1,99999)+s.field(2,1)))
                self.assertEqual(s.decode(bytes.fromhex(recv_packet(c)['body_hex']))[1],[1])
            data=json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(data['client_reports'][-1],{'report_type':'cg_list','report_value':'41001,'})
            self.assertEqual(data['wiki_cg_count'], 1)
            self.assertEqual(data['finished_guides'],[41001])
        finally: stop(http,tcp,threads)
        data['main']['nickname']='RestartTest'; data['main']['level']=2
        path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        http,tcp,threads=launch()
        try:
            with socket.create_connection(tcp.server_address,timeout=2) as c:
                c.settimeout(2); auth(c); c.sendall(frame29.pack(127,b'')); guide=recv_packet(c)
                self.assertEqual(s.decode(bytes.fromhex(guide['body_hex']))[2],[41001,5002])
                c.sendall(frame29.pack(10,b'')); rsp=recv_packet(c)
                body=s.decode(bytes.fromhex(rsp['body_hex']))
                self.assertEqual(body[2],[b'RestartTest']); self.assertEqual(body[3],[2])
        finally: stop(http,tcp,threads)
if __name__=='__main__': unittest.main()

class Lv80WireTests(unittest.TestCase):
    def test_random_port_main_and_stage_records(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root=Path(td); path=root/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',path)
            from modules29 import core_login
            import game29
            core_login.main_data(Save(path), b'', game29.CODEC)
            original=path.read_bytes()
            http,tcp=s.start(root,path,0,0)
            threads=[threading.Thread(target=v.serve_forever,daemon=True) for v in (http,tcp)]
            for t in threads: t.start()
            try:
                with socket.create_connection(tcp.server_address,timeout=2) as c:
                    c.settimeout(2); c.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(c)['header']['cmd'],5)
                    c.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(c)['header']['cmd'],7)
                    c.sendall(frame29.pack(10,b'')); rsp=recv_packet(c); self.assertEqual(rsp['header']['cmd'],11)
                    fields=raw_fields(bytes.fromhex(rsp['body_hex']))
                    for tag,value in ((3,80),(6,1000000),(7,160)): self.assertIn((tag,0,value),fields)
                    c.sendall(frame29.pack(41,s.field(1,0))); rsp=recv_packet(c); self.assertEqual(rsp['header']['cmd'],42)
                    fields=raw_fields(bytes.fromhex(rsp['body_hex'])); stages=[raw_fields(v) for tag,wire,v in fields if (tag,wire)==(2,2)]
                    self.assertEqual(stages, [[(1,0,i),(2,0,1),(16,0,1)] for i in range(10101,10116)] +
                                     [[(1,0,i),(2,0,0)] for i in (10116,10201,10801,10901,11001,11101,214601)] +
                                     [[(1,0,10998),(2,0,0),(3,0,0),(4,0,0),(16,0,0)]])
                    c.sendall(frame29.pack(112,b'')); rsp=recv_packet(c)
                    self.assertEqual(rsp['header']['cmd'],113)
                    fields=raw_fields(bytes.fromhex(rsp['body_hex']))
                    self.assertIn((7,0,1),fields)
                    story_ids = (10001, 10007, 10009, 95301)
                    missions=[raw_fields(v) for tag,wire,v in fields if (tag,wire)==(2,2)
                              and s.decode(v)[1][0] in story_ids]
                    self.assertEqual(missions,[[(1,0,i),(2,0,3),(3,0,5 if i==95301 else 1)] for i in story_ids])
                    self.assertFalse({10002} & {s.decode(v)[1][0] for tag,wire,v in fields
                                                     if (tag,wire)==(2,2)})
            finally:
                for v in (http,tcp): v.shutdown(); v.server_close()
                for t in threads: t.join()
            self.assertEqual(path.read_bytes(),original)
