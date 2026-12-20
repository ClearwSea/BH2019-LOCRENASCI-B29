import json,os,shutil,socket,tempfile,threading,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import game29 as g,frame29
from test_server29 import recv_packet,CAPTURE
from modules29 import daily
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]; SCRATCH=Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p7'
SCRATCH.mkdir(parents=True, exist_ok=True)
class DailyWire(unittest.TestCase):
 def test_period_rollover(self):
  state={};monday=datetime(2026,12,7,0,tzinfo=timezone.utc).timestamp();r=daily.runtime(state,monday);r['daily_points']=10;r['weekly_points']=20;r['claims']=[1]
  tuesday=monday+86400;r=daily.runtime(state,tuesday);self.assertEqual((r['daily_points'],r['weekly_points'],r['claims']),(0,20,[]))
  r=daily.runtime(state,monday+7*86400);self.assertEqual((r['daily_points'],r['weekly_points']),(0,0))
  r['daily_points']=10;r['weekly_points']=20;r['claims']=[1]
  r=daily.runtime(state,monday)
  self.assertEqual((r['day'],r['daily_points'],r['weekly_points'],r['claims']),('2026-12-14',10,20,[1]))
 def test_tcp_restarts(self):
  old=os.environ.get('BH3_ENABLE_LOCAL_RECHARGE');os.environ['BH3_ENABLE_LOCAL_RECHARGE']='1'
  try:
   with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
    root=Path(tmp);path=root/'save.json';shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',path)
    state=json.loads(path.read_text(encoding='utf8'));state['main'].update(hcoin=0,scoin=0,friends_point=2000);path.write_text(json.dumps(state),encoding='utf8')
    def start():
     http,tcp=g.start(root,path,0,0);threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
     for t in threads:t.start()
     return http,tcp,threads
    def stop(h,t,threads):
     for s in (h,t):s.shutdown();s.server_close()
     for x in threads:x.join()
    def auth(t):
     c=socket.create_connection(t.server_address,timeout=3);c.settimeout(3);c.sendall(CAPTURE.read_bytes()[:388]);recv_packet(c);c.sendall(frame29.pack(6,b''));recv_packet(c);return c
    def send(c,cmd,body=b'',expected=()):
     c.sendall(frame29.pack(cmd,body));result=[]
     for k in expected:
      p=recv_packet(c);self.assertEqual(p['header']['cmd'],k);result.append(g.decode(bytes.fromhex(p['body_hex'])))
     return result
    h,t,threads=start()
    try:
     with auth(t) as c:
      self.assertEqual(send(c,112,expected=(113,))[0][1],[0]);self.assertEqual(send(c,121,expected=(122,))[0][1],[0]);self.assertEqual(send(c,137,g.field(1,1),expected=(138,))[0][1],[0])
      from modules29 import recharge
      vip=send(c,197,expected=(198,))[0]
      self.assertEqual((vip[1],vip[2]),([0],[0]))
      self.assertEqual([(g.decode(r)[1][0],g.decode(r)[2][0],g.decode(r)[7][0]) for r in vip[3]],
                       [(level,threshold,0) for level,threshold,_,_ in recharge.WELFARE_TIERS])
      nonce=send(c,62,g.field(1,1)+g.field(2,100),expected=(63,))[0][8][0]
      draw=g.field(1,1)+g.field(2,10)+g.field(4,nonce)
      refresh=send(c,58,draw,expected=(11,25,27,59,63,113))[-1]
      missions={row[1][0]:row for row in map(g.decode,refresh[2])}
      self.assertEqual((missions[37028][2],missions[37028][3]),([3],[1]))
      self.assertEqual((missions[37029][2],missions[37029][3]),([3],[2]))
      self.assertEqual(send(c,123,expected=(11,25,27,122,124))[-1][1],[0]);self.assertEqual(send(c,123,expected=(124,))[0][1],[1])
      baseline=json.loads(path.read_text(encoding='utf8'))['main']['hcoin']
      a=g.field(1,'local_hcoin_60');b=g.field(1,'local_hcoin_300')
      self.assertEqual(send(c,761,a,expected=(83,11,198))[-1][2],[60])
      self.assertEqual(send(c,905,b,expected=(906,83,11,198))[-1][2],[360])
    finally:stop(h,t,threads)
    h,t,threads=start()
    try:
     with auth(t) as c:
      self.assertEqual(send(c,197,expected=(198,))[0][2],[360])
      self.assertEqual(send(c,905,g.field(1,'unknown_product'),expected=(906,))[0][1],[1])
      self.assertEqual(send(c,123,expected=(124,))[0][1],[1])
    finally:stop(h,t,threads)
    self.assertEqual(json.loads(path.read_text(encoding='utf8'))['main']['hcoin'],baseline+10000+300)
  finally:
   if old is None:os.environ.pop('BH3_ENABLE_LOCAL_RECHARGE',None)
   else:os.environ['BH3_ENABLE_LOCAL_RECHARGE']=old
if __name__=='__main__':unittest.main()
