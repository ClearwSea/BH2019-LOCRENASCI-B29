import tempfile, unittest, json
from pathlib import Path
from test_server29 import SCRATCH
import game29 as g
from save29 import Save
from modules29 import p9_growth as p, core_login as login
C=g.CODEC
CAT={"growth":json.loads((Path(__file__).resolve().parents[1]/"fixtures/growth_catalog.json").read_text(encoding="utf8"))}

class P9GrowthTests(unittest.TestCase):
 def test_artifact_levels_reward_restart_and_rejection(self):
  with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
   save=Save(Path(temp)/'save.json'); a={'id':203,'star':5,'level':80,'exp':0,'fragment':0,'weapon_unique_id':1}
   save.data['avatars'].append(a);save.data['materials']=[{'id':8212,'num':267},{'id':8211,'num':20}];save.commit()
   body=g.field(1,203)+g.field(2,203)
   self.assertEqual(p.artifact_unlock(save,body,C,CAT)[2],0)
   for i in range(2,7):
    result=p.artifact_level_up(save,body,C,CAT);self.assertEqual(result[2],0)
    if i==3:
     response=g.decode(result[1]);reward=g.decode(response[5][0]);self.assertEqual(g.decode(reward[7][0])[1],[50073])
   state=Save(save.path).data;avatar=state['avatars'][-1]
   self.assertEqual(avatar['artifact']['level'],6);self.assertIn(50073,avatar['dress_list'])
   self.assertEqual([m['num'] for m in state['materials']],[0,0]);before=save.path.read_bytes()
   self.assertEqual(p.artifact_level_up(save,body,C,CAT)[2],1);self.assertEqual(save.path.read_bytes(),before)
   payload=login.avatar_data(save,g.field(1,203),C)[1]; av=g.decode(g.decode(payload)[2][0]);self.assertEqual(g.decode(av[18][0])[2],[6])
 def test_affix_identify_refine_select_restart(self):
  with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
   save=Save(Path(temp)/'save.json');save.data['main']['level']=20;save.data['stigmata'][0]['id']=30007;save.data['materials']=[{'id':8101,'num':100},{'id':8003,'num':2}];save.commit()
   self.assertEqual(p.identify(save,g.field(1,2),C,CAT)[2],0)
   state=save.reload();slot=state['stigmata'][0]['slot_num'];tree=p.ROWS['AffixTreeNode'][1]
   key='refineCost_0to1' if slot==0 else 'refineCost_'+str(slot)
   def body(cost):
    rows=b''.join(g.field(1,g.field(1,1)+g.field(2,x['materialID'])+g.field(3,x['materialNum'])) for x in cost)
    return g.field(1,1)+g.field(2,2)+g.field(3,rows)
   before=save.path.read_bytes();self.assertEqual(p.refine(save,body([]),C,CAT)[2],1);self.assertEqual(save.path.read_bytes(),before)
   self.assertEqual(p.refine(save,body(tree[key]),C,CAT)[2],0)
   if slot==0:
    self.assertEqual(p.refine(save,body(tree['refineCost_1']),C,CAT)[2],0)
   item=Save(save.path).data['stigmata'][0]; self.assertTrue(item['wait_select_rune_list'])
   wire=login.equipment_data(save,g.field(1,0)+g.field(2,0)+g.field(3,0),C)[1]
   projected=g.decode(g.decode(wire)[3][0]);self.assertIn(6,projected);self.assertIn(10,projected)
   candidates=item['wait_select_rune_list'];self.assertEqual(p.select(save,g.field(1,2)+g.field(2,1),C,CAT)[2],0)
   self.assertEqual(Save(save.path).data['stigmata'][0]['rune_list'],candidates)
 def test_artifact_skill_requirements(self):
  from modules29 import avatar_equip
  with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
   save=Save(Path(temp)/'save.json');save.data['main'].update(scoin=10000,skill_point=100)
   save.data['avatars'].append({'id':203,'star':5,'level':80,'exp':0,'fragment':0,'weapon_unique_id':1,'artifact':{'id':203,'level':1,'switch_on':True}});save.commit()
   body=g.field(1,203)+g.field(2,402)+g.field(3,731)
   self.assertEqual(avatar_equip.skill_up(save,body,C,CAT)[2],0)
   before=save.path.read_bytes();self.assertEqual(avatar_equip.skill_up(save,body,C,CAT)[2],1);self.assertEqual(save.path.read_bytes(),before)
   save.reload()['avatars'][-1]['artifact']['level']=2;save.commit()
   self.assertEqual(avatar_equip.skill_up(save,body,C,CAT)[2],0)
 def test_observed_add_slot_unidentified_frame(self):
  raw=bytes.fromhex('080210051a090a07080110a53f180a')
  with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
   save=Save(Path(temp)/'save.json');save.data['main']['level']=20;save.data['stigmata'].append({'id':30007,'unique_id':5,'level':1,'exp':0});save.data['materials']=[{'id':8101,'num':10}];save.commit()
   invalid=raw[:-1]+b'\x09';before=save.path.read_bytes()
   self.assertEqual(p.refine(save,invalid,C,CAT)[2],1);self.assertEqual(save.path.read_bytes(),before)
   rsp=p.refine(save,raw,C,CAT);self.assertEqual(rsp[2],0);self.assertEqual(len(g.decode(rsp[1])[2]),1)
   state=Save(save.path).data;item=state['stigmata'][-1]
   self.assertTrue(item['is_affix_identify']);self.assertEqual(item['slot_num'],1);self.assertEqual(len(item['rune_list']),1)
   self.assertEqual(state['materials'][0]['num'],0)
   wire=login.equipment_data(save,g.field(2,5),C)[1];projected=g.decode(g.decode(wire)[3][0]);self.assertEqual(projected[6],[1]);self.assertEqual(projected[8],[1]);self.assertEqual(len(projected[9]),1)
 def test_socket_transactions_and_restart(self):
  import socket, threading, frame29
  from test_server29 import CAPTURE, recv_packet
  with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
   root=Path(temp); path=root/'save.json'; save=Save(path)
   save.data['avatars'].append({'id':203,'star':5,'level':80,'exp':0,'fragment':0,'weapon_unique_id':1})
   save.data['materials']=[{'id':8212,'num':267},{'id':8211,'num':20}];save.commit()
   def cycle(changing):
    http,tcp=g.start(root,path,0,0);threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
    for t in threads:t.start()
    try:
     with socket.create_connection(tcp.server_address,timeout=3) as conn:
      conn.settimeout(3);conn.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv_packet(conn)['header']['cmd'],5)
      conn.sendall(frame29.pack(6,b''));self.assertEqual(recv_packet(conn)['header']['cmd'],7)
      if changing:
       conn.sendall(frame29.pack(1949,g.field(1,203)+g.field(2,203)))
       packets=[recv_packet(conn) for _ in range(4)];self.assertEqual([x['header']['cmd'] for x in packets],[11,25,27,1950])
       self.assertEqual(g.decode(bytes.fromhex(packets[-1]['body_hex']))[1],[0])
       before=path.read_bytes();conn.sendall(frame29.pack(193,b''));rsp=recv_packet(conn)
       self.assertEqual(rsp['header']['cmd'],194);self.assertEqual(g.decode(bytes.fromhex(rsp['body_hex']))[1],[1]);self.assertEqual(path.read_bytes(),before)
      else:
       conn.sendall(frame29.pack(24,g.field(1,203)));rsp=recv_packet(conn)
       avatar=g.decode(g.decode(bytes.fromhex(rsp['body_hex']))[2][0]);self.assertEqual(g.decode(avatar[18][0])[2],[1])
    finally:
     for srv in (http,tcp):srv.shutdown();srv.server_close()
     for t in threads:t.join()
   cycle(True);cycle(False)
if __name__=='__main__': unittest.main()
