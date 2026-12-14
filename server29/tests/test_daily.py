import json, os, shutil, tempfile, unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import daily
ROOT=Path(__file__).resolve().parents[1]
SCRATCH=Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p7'
SCRATCH.mkdir(parents=True, exist_ok=True)
class DailyTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=SCRATCH); self.path=Path(self.tmp.name)/'save.json';shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',self.path);self.save=g.Save(self.path);self.catalog=json.loads((ROOT/'fixtures/p1_catalog.json').read_text(encoding='utf8'))
 def tearDown(self):self.tmp.cleanup()
 def test_actions_claim_chest_and_restart(self):
  state=self.save.reload();daily.record_action(state,35);daily.record_action(state,50);daily.record_action(state,58,2);self.save.commit()
  for mid in (37006,37010,37028,37029):
   self.assertEqual(daily.claim_mission(self.save,b'',g.CODEC,self.catalog,mid)[2],0)
   self.assertNotEqual(daily.claim_mission(self.save,b'',g.CODEC,self.catalog,mid)[2],0)
  self.assertEqual(self.save.reload()['daily_runtime']['daily_points'],35)
  req=g.field(1,1)+g.field(2,1)
  self.assertEqual(daily.duty_claim(self.save,req,g.CODEC,self.catalog)[2],0)
  self.assertNotEqual(daily.duty_claim(g.Save(self.path),req,g.CODEC,self.catalog)[2],0)
 def test_clock_and_recharge_replay(self):
  from datetime import datetime,timezone
  ts=datetime(2026,12,7,19,59,tzinfo=timezone.utc).timestamp()
  self.assertEqual(str(daily.business_date(ts)),'2026-12-07');self.assertEqual(str(daily.business_date(ts+60)),'2026-12-08')
  old=os.environ.get('BH3_ENABLE_LOCAL_RECHARGE');os.environ['BH3_ENABLE_LOCAL_RECHARGE']='1'
  try:
   b=g.field(1,'local_hcoin_60');before=self.save.reload()['main']['hcoin']
   self.assertEqual(daily.buy_product(self.save,b,g.CODEC,self.catalog)[2],0)
   self.assertNotEqual(daily.buy_product(g.Save(self.path),b,g.CODEC,self.catalog)[2],0)
   self.assertTrue(daily.click_recharge(g.Save(self.path),b,g.CODEC,self.catalog))
   b2=g.field(1,'local_hcoin_300')
   self.assertTrue(daily.click_recharge(self.save,b2,g.CODEC,self.catalog))
   self.assertEqual(self.save.reload()['main']['hcoin'],before+60)
   self.assertEqual(daily.buy_product(g.Save(self.path),b2,g.CODEC,self.catalog)[2],0)
   self.assertEqual(self.save.reload()['main']['hcoin'],before+360)
  finally:
   if old is None:os.environ.pop('BH3_ENABLE_LOCAL_RECHARGE',None)
   else:os.environ['BH3_ENABLE_LOCAL_RECHARGE']=old
 def test_signin_and_bulletin(self):
  self.assertEqual(g.decode(daily.vip_reward_data(self.save,b'',g.CODEC,self.catalog)[1]),{1:[0],2:[0]})
  self.assertNotEqual(daily.vip_reward_data(self.save,g.field(1,1),g.CODEC,self.catalog)[2],0)
  with patch.object(daily,'business_date',return_value=date(2026,12,14)):
   self.assertEqual(daily.signin_claim(self.save,b'',g.CODEC,self.catalog)[2],0)
   self.assertNotEqual(daily.signin_claim(self.save,b'',g.CODEC,self.catalog)[2],0)
  self.assertEqual(daily.bulletin(self.save,g.field(1,1),g.CODEC,self.catalog)[2],0)
if __name__=='__main__':unittest.main()
