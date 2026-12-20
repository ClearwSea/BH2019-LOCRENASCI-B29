import json, os, shutil, socket, tempfile, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import game29 as g, frame29
from test_server29 import recv_packet, CAPTURE

ROOT=Path(__file__).resolve().parents[1]
SCRATCH=Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p6'; SCRATCH.mkdir(parents=True,exist_ok=True)

class MissionsMail(unittest.TestCase):
 def test_transactions(self):
  with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
   root=Path(tmp); path=root/'save.json'; shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',path)
   state=json.loads(path.read_text(encoding='utf8')); state['main']['level']=80; state['materials']=[]; path.write_text(json.dumps(state),encoding='utf8')
   os.environ['BH3_ENABLE_LOCAL_GM']='1'
   def launch():
    http,tcp=g.start(root,path,0,0); threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
    for t in threads:t.start()
    return http,tcp,threads
   def stop(http,tcp,threads):
    for x in (http,tcp):x.shutdown();x.server_close()
    for t in threads:t.join()
   def auth(tcp):
    c=socket.create_connection(tcp.server_address,timeout=3);c.settimeout(3);c.sendall(CAPTURE.read_bytes()[:388]);recv_packet(c);c.sendall(frame29.pack(6,b''));recv_packet(c);return c
   def send(c,cmd,body=b'',updates=0):
    c.sendall(frame29.pack(cmd,body))
    for _ in range(updates):recv_packet(c)
    p=recv_packet(c);self.assertEqual(p['header']['cmd'],cmd+1);return g.decode(bytes.fromhex(p['body_hex']))
   http,tcp,threads=launch()
   try:
    with auth(tcp) as c:
     missions=send(c,112); available={g.decode(x)[1][0] for x in missions[2]}
     self.assertTrue({10001,10007,10009,95301} <= available)
     self.assertTrue({10002}.isdisjoint(available))
     self.assertEqual(g.decode(missions[11][0])[2],[1])
     self.assertEqual(send(c,114,g.field(1,95301),4)[1],[0])
     self.assertEqual(g.decode(send(c,112)[11][0])[2],[2])
     self.assertEqual(send(c,114,g.field(1,10001),4)[1],[0]);self.assertEqual(send(c,114,g.field(1,10001))[1],[3])
     for mid in range(10002,10009):
      self.assertEqual(send(c,114,g.field(1,mid),4)[1],[0])
     self.assertEqual(send(c,114,g.field(1,10009),4)[1],[0])
     group_reward = send(c,114,g.field(1,95302),4)
     self.assertEqual(g.decode(group_reward[2][0])[2],[1000])
     self.assertEqual(send(c,114,g.field(1,95302))[1],[3])
     rows={g.decode(x)[1][0]:g.decode(x)[2][0] for x in send(c,112)[2]};self.assertEqual(rows[10009],5)
     request=Request(f'http://127.0.0.1:{http.server_port}/gm/mail',data=json.dumps({'title':'test','content':'hello','sender':'GM','reward':{'hcoin':5,'items':[{'kind':'material','id':3000,'count':3}]}}).encode(),headers={'Content-Type':'application/json'},method='POST')
     key=json.load(urlopen(request)); mail=send(c,84);self.assertEqual(len(mail[2]),1)
     body=g.field(1,g.field(1,key['id'])+g.field(2,key['type']))
     self.assertEqual(send(c,86,body,3)[1],[0])
     remaining=recv_packet(c)
     self.assertEqual(remaining['header']['cmd'],85)
     self.assertEqual(g.decode(bytes.fromhex(remaining['body_hex'])),{1:[0],3:[1]})
     self.assertEqual(send(c,86,body)[1],[1])
   finally:stop(http,tcp,threads)
   snapshot=json.loads(path.read_text(encoding='utf8'));self.assertEqual(snapshot['mission_claims'],[95301,*range(10001,10010),95302]);self.assertEqual(next(x['num'] for x in snapshot['materials'] if x['id']==3000),5);self.assertTrue(snapshot['mail_list'][0]['claimed'])
   self.assertEqual(next(x['num'] for x in snapshot['materials'] if x['id']==3007),4)
   http,tcp,threads=launch()
   try:
    with auth(tcp) as c:
     self.assertEqual(send(c,114,g.field(1,10001))[1],[3]);self.assertEqual(send(c,86,body)[1],[1])
     self.assertEqual(send(c,114,g.field(1,95302))[1],[3])
     self.assertNotIn(2,send(c,84))
   finally:stop(http,tcp,threads)
 def test_failed_mail_batch_is_atomic(self):
  from modules29 import missions_mail
  with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
   root=Path(tmp); path=root/'save.json'; shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',path)
   save=g.Save(path); state=save.reload();state['materials']=[]
   state['mail_list']=[{'id':1,'type':1,'reward':{'hcoin':5},'claimed':False}, {'id':2,'type':1,'reward':{'items':[{'kind':'material','id':999999,'count':1}]},'claimed':False}];save.commit()
   catalog=json.loads((ROOT/'fixtures/p1_catalog.json').read_text(encoding='utf8'))
   key=lambda i:g.field(1,g.field(1,i)+g.field(2,1))
   before=path.read_bytes(); self.assertEqual(missions_mail.mail_claim(save,key(1)+key(2),g.CODEC,catalog)[2],1); self.assertEqual(path.read_bytes(),before)

if __name__=='__main__':unittest.main()
