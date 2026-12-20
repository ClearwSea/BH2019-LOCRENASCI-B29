"""Daily limited attempts and the exceptional fixed EXP on 1-6."""
from datetime import date
from unittest.mock import patch
import hashlib, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import router, battle_stage


class StoryClock(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root/'account.json'
        self.path.write_bytes((Path(g.__file__).parent/'fixtures/save_v29_lv80.json').read_bytes())
        self.ctx = g.Context(root, self.path)
        state = self.ctx.save.reload()
        state['main'].update(stamina=500,hcoin=500)
        state['stages'] = [dict(id=i,progress=1,challenge_index_list=[0],enter_times=n,reset_times=1,assist_enter_times=1)
                           for i,n in ((20101,3),(30101,2),(10101,1),(901234,1))]
        self.ctx.save.commit()
        self.day = self.enterContext(patch('modules29.daily.business_date',return_value=date(2026,12,14)))
    def call(self,cmd,body,rc=0):
        code,data,result=router.dispatch(cmd,g.Save(self.path),body,g.CODEC,self.ctx.catalog)
        self.assertEqual((code,result),(cmd+1,rc))
        return g.decode(data)

    def test_legacy_and_day_change(self):
        self.assertEqual(sum(bool(battle_stage.limited_story(i)) for i in battle_stage.main_catalog()['stages']),382)
        sid=g.field(1,20101)
        self.call(43,sid+g.field(2,101),7)
        self.day.return_value=date(2026,12,13)
        self.call(43,sid+g.field(2,101),7)
        self.day.return_value=date(2026,12,15)
        self.assertEqual(g.decode(g.decode(g.core_login.stage_data(g.Save(self.path),sid,g.CODEC)[1])[2][0])[3],[0])
        self.call(108,sid,4)
        state=self.ctx.save.reload()
        self.assertEqual(state['main']['hcoin'],500)
        self.assertEqual([r['enter_times'] for r in state['stages']],[0,0,1,1])
        for r in state['stages'][:2]:
            self.assertEqual((r['reset_times'],r['assist_enter_times'],r['progress'],r['challenge_index_list']),(0,0,1,[0]))
        self.call(43,sid+g.field(2,101))

    def test_direct_reset_and_start(self):
        self.call(108,g.field(1,20101))
        self.day.return_value=date(2026,12,15)
        self.call(108,g.field(1,30101),4)
        self.assertEqual(self.ctx.save.reload()['stages'][1]['enter_times'],0)

    def test_fixed_exp_only(self):
        state = self.ctx.save.reload()
        state['stages'].extend(dict(id=sid, progress=1) for sid in range(10102, 10106))
        self.ctx.save.commit()
        sid=g.field(1,10106)
        key=self.call(43,sid+g.field(2,101))[6][0]
        for xp in (47,45,46):
            payload=sid+g.field(2,1)+g.field(4,xp)
            body=g.field(1,payload)+g.field(2,hashlib.sha256(payload+key+b'A0SL8WDU2DS').hexdigest())
            result=self.call(45,body,0 if xp==46 else 3)
        self.assertEqual(result[4],[46])

