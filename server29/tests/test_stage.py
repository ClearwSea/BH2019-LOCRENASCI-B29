import hashlib, json, shutil, socket, tempfile, threading, unittest
from pathlib import Path
from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
import server29 as s
import frame29

class StageTests(unittest.TestCase):
 def test_stage_sign_settle_idempotence_and_restart(self):
  with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
   root=Path(td); save=root/'save.json'; state=json.loads((FIXTURES/'save_v29_lv80.json').read_text(encoding='utf8')); state['stages']=[r for r in state['stages'] if r['id']!=10101]; save.write_text(json.dumps(state),encoding='utf8')
   def start():
    http,tcp=s.start(root,save,0,0); threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
    for t in threads:t.start()
    return http,tcp,threads
   def stop(servers):
    http,tcp,threads=servers
    for x in (http,tcp):x.shutdown();x.server_close()
    for t in threads:t.join()
   def auth(tcp):
    conn=socket.create_connection(tcp.server_address,timeout=2);conn.settimeout(2)
    for packet in (CAPTURE.read_bytes()[:388],frame29.pack(6,b'')):
     conn.sendall(packet);recv_packet(conn)
    return conn
   def request(conn,cmd,body):
    conn.sendall(frame29.pack(cmd,body)); packet=recv_packet(conn);return packet['header']['cmd'],s.decode(bytes.fromhex(packet['body_hex']))
   servers=start()
   try:
    with auth(servers[1]) as conn:
     begin=s.field(1,10101)+s.field(2,101)+s.field(2,0)+s.field(2,0); cmd,rsp=request(conn,43,begin); self.assertEqual((cmd,rsp[1],rsp[2],rsp[3]),(44,[0],[10101],[0])); key=rsp[6][0]
     self.assertEqual(request(conn,43,begin)[1][6][0],key); self.assertEqual(json.loads(save.read_text(encoding='utf8'))['main']['stamina'],160)
     payload=s.field(1,10101)+s.field(2,1)+s.field(6,0)+s.field(6,2); bad=s.field(1,payload)+s.field(2,'bad'); self.assertEqual(request(conn,45,bad)[1][1],[2])
     sign=hashlib.sha256(payload+key+b'A0SL8WDU2DS').hexdigest(); end=s.field(1,payload)+s.field(2,sign)
     cmd,rsp=request(conn,45,end); self.assertEqual((cmd,rsp[1],rsp[3],rsp[4],rsp[5],rsp[8]),(46,[0],[6],[25],[750],[1]))
     self.assertEqual([recv_packet(conn)['header']['cmd'] for _ in range(5)], [11, 25, 27, 42, 557])
     self.assertEqual(request(conn,45,end)[1],rsp); self.assertEqual([s.decode(x)[1][0] for x in rsp[6]],[0,2])
     self.assertEqual([recv_packet(conn)['header']['cmd'] for _ in range(5)], [11, 25, 27, 42, 557])
   finally:stop(servers)
   after=json.loads(save.read_text(encoding='utf8')); self.assertEqual(after['main']['stamina'],154);self.assertEqual(after['main']['scoin'],1000750);self.assertEqual(after['main']['hcoin'],10);self.assertEqual(after['main']['exp'],6);self.assertEqual(next(x for x in after['stages'] if x['id']==10101)['progress'],1);self.assertEqual((after['avatars'][0]['level'],after['avatars'][0]['exp']),(2,10))
   servers=start()
   try:
    with auth(servers[1]) as conn:
     self.assertEqual(request(conn,45,end)[1],rsp); self.assertEqual([s.decode(x)[1][0] for x in rsp[6]],[0,2])
     self.assertEqual([recv_packet(conn)['header']['cmd'] for _ in range(5)], [11, 25, 27, 42, 557])
     cmd, stages = request(conn, 41, s.field(1, 10101))
     self.assertEqual((cmd, stages[1]), (42, [0]))
     self.assertEqual(s.decode(stages[2][0]), {1: [10101], 2: [1], 5: [0, 2], 16: [1]})
   finally:stop(servers)
   self.assertEqual(json.loads(save.read_text(encoding='utf8')),after)
