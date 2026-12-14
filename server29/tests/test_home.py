import json,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from game29 import CODEC as c
from save29 import Save
from modules29 import home

FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures' / 'save_v29_lv80.json'

class HomeTest(unittest.TestCase):
 def test_query_and_occupancy_restart_atomic(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'save.json'; seed=json.loads(FIXTURE.read_text(encoding='utf8'));p.write_text(json.dumps(seed),encoding='utf8');save=Save(p)
   cmd,wire,rc=home.island(save,b'',c,{});self.assertEqual((cmd,rc),(157,0));self.assertEqual(len(c.decode(wire)[2]),10)
   cmd,wire,rc=home.dorm(save,b'',c,{});data=c.decode(wire);self.assertEqual((cmd,rc),(702,0));h=c.decode(data[3][0]);self.assertEqual(len(h[3]),2);self.assertEqual(len(c.decode(data[9][0])[1]),9)
   room=c.field(1,1011)+c.field(2,101);body=c.field(1,101)+c.field(2,room)
   self.assertEqual(home.set_avatars(save,body,c,{})[2],0)
   save=Save(p);self.assertEqual(save.reload()['dormitory']['room_avatars']['1011'],[101])
   before=p.read_bytes();duplicate=c.field(1,1012)+c.field(2,101)
   self.assertEqual(home.set_avatars(save,c.field(1,101)+c.field(2,duplicate),c,{})[2],1);self.assertEqual(before,p.read_bytes())
   cmd,wire,rc=home.house(save,c.field(1,101),c,{});self.assertEqual(c.decode(c.decode(c.decode(wire)[2][0])[3][0])[4],[101])
 def test_island_collect_restart_and_replay(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'save.json';seed=json.loads(FIXTURE.read_text(encoding='utf8'));seed['main']['scoin']=100;p.write_text(json.dumps(seed),encoding='utf8');save=Save(p)
   with patch('time.time',return_value=10000):
    self.assertEqual(home.collect_query(save,b'',c,{})[2],0)
    self.assertEqual(home.collect(save,b'',c,{})[2],1)
   with patch('time.time',return_value=13600):
    self.assertEqual(c.decode(home.collect_query(save,b'',c,{})[1])[2],[270])
    self.assertEqual(c.decode(home.collect(save,b'',c,{})[1])[2],[270])
    before=p.read_bytes();self.assertEqual(home.collect(Save(p),b'',c,{})[2],1);self.assertEqual(before,p.read_bytes())
   self.assertEqual(Save(p).reload()['main']['scoin'],370)
 def test_engine_upgrade_persists_cost_and_real_deadline(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'save.json'; seed=json.loads(FIXTURE.read_text(encoding='utf8'))
   seed['main'].update(level=80,scoin=2000); seed['materials']=[{'id':4001,'num':1}]
   p.write_text(json.dumps(seed),encoding='utf8'); save=Save(p)
   with patch('modules29.home.time.time',return_value=10000):
    self.assertEqual(home.level_up_cabin(save,c.field(1,1),c,{})[2],0)
   state=Save(p).reload(); self.assertEqual(state['main']['scoin'],100)
   self.assertEqual(state['materials'][0]['num'],0)
   self.assertEqual(state['island']['cabin_upgrades'],{'1':11800})
   with patch('modules29.home.time.time',return_value=11799):
    island=c.decode(home.island(save,b'',c,{})[1]); cabin=c.decode(island[2][0])
   self.assertEqual((cabin[2],cabin[4]),([1],[11800]))
   before=p.read_bytes()
   with patch('modules29.home.time.time',return_value=12000):
    self.assertEqual(home.level_up_cabin(Save(p),c.field(1,1),c,{})[2],1)
   self.assertEqual(before,p.read_bytes())
if __name__=='__main__':unittest.main()
