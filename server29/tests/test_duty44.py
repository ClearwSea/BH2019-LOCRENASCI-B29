"""R44. One persistent account through a simulated Monday to Monday."""
import hashlib
from datetime import date, timedelta
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from test_server29 import FIXTURES, SCRATCH
import game29 as g
from modules29 import daily, friends, router, weekday_activity

f = g.field


class DutyJourney(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=SCRATCH)))
        self.path = root/'save.json'
        self.path.write_bytes((FIXTURES/'save_v29_lv80.json').read_bytes())
        self.ctx = g.Context(root, self.path)
        state = self.ctx.save.reload()
        state['main'].update(scoin=10000000, hcoin=10000, stamina=930, friends_point=50000)
        state['materials'] = [{'id':i,'num':150} for i in (1001,3000)]
        state['avatars'][0]['level'] = 35
        for i in range(21):
            state['weapons'].append(dict(id=20001,unique_id=100+2*i,level=1,exp=0))
            state['stigmata'].append(dict(id=30001,unique_id=101+2*i,level=1,exp=0))
        # Prerequisites for the daily replay circuit, no attempts spent today.
        state['stages'] = [dict(id=i, progress=1) for i in
                           (10205, 10206, 20102, 20103, 20104, 20220, 30104)]
        self.ctx.save.commit()
        self.day = self.enterContext(patch.object(daily,'business_date',return_value=date(2026,12,14)))

    def run_cmd(self, cmd, request=b'', *, success=True):
        response, body, code = router.dispatch(cmd,g.Save(self.path),request,g.CODEC,self.ctx.catalog)
        self.assertEqual((response, code == 0), (cmd+1,success), (cmd,code,g.decode(request)))
        return g.decode(body)

    def fight(self, sid, status=1):
        ally = min(friends.assistant_uids())
        key = self.run_cmd(43,f(1,sid)+f(2,101)+f(3,ally))[6][0]
        payload = f(1,sid)+f(2,status)
        body = f(1,payload)+f(2,hashlib.sha256(payload+key+b'A0SL8WDU2DS').hexdigest())
        self.run_cmd(45,body)
        before = self.ctx.save.reload().get('daily_runtime')
        self.run_cmd(45,body)
        self.assertEqual(self.ctx.save.reload().get('daily_runtime'),before)

    def test_seven_days(self):
        for day in range(7):
            self.day.return_value = date(2026,12,14)+timedelta(days=day)
            self.fight(20101,3)
            self.assertFalse(daily.runtime(self.ctx.save.reload())['progress'])
            for sid in (20101,20101,20101,30101,30101,30102,20102,20102,20102,30103,30103):
                self.fight(sid)
            self.run_cmd(14)
            self.run_cmd(18)
            for i in range(3):
                self.run_cmd(35,f(1,101)+f(2,1001)+f(3,1))
                for kind,uid in ((3,100+day*6+2*i),(4,101+day*6+2*i)):
                    self.run_cmd(31,f(1,f(1,kind)+f(2,uid))+f(2,f(1,f(1,1)+f(2,3000)+f(3,1))))
            nonce = self.run_cmd(62,f(1,1)+f(2,100))[8][0]
            self.run_cmd(58,f(1,1)+f(2,10)+f(4,nonce))
            rows = [g.decode(r) for r in self.run_cmd(112)[2]]
            for r in rows:
                if r[1][0] in daily.MISSIONS and r[2]==[3]:
                    self.run_cmd(114,f(1,r[1][0]))
                    self.run_cmd(114,f(1,r[1][0]),success=False)
            rt = daily.runtime(self.ctx.save.reload())
            self.assertGreaterEqual(rt['daily_points'],150,rt)
            for (kind,ident),rule in daily.DUTY.items():
                eligible = kind==1 or (rt['weekly_points']>=rule['needDuty'] and ident not in rt['weekly_claims'])
                body = f(1,kind)+f(2,ident)
                self.run_cmd(288,body,success=eligible)
                self.run_cmd(288,body,success=False)
            self.assertEqual(daily.runtime(self.ctx.save.reload())['daily_claims'],[1,2,3,4,5])
        self.assertEqual(daily.runtime(self.ctx.save.reload())['weekly_claims'],[1,2])
        self.day.return_value += timedelta(days=1)
        rsp = self.run_cmd(112)
        self.assertEqual((rsp[3],rsp[5],rsp.get(4),rsp.get(6)),([0],[0],None,None))

    def test_activity_classes_and_reward_types(self):
        state = {}
        for row in daily.MISSIONS.values():
            daily.reward_spec(daily.REWARDS[row['rewardId']])
        for aid in (34214,1601,1001):
            sid = weekday_activity.activity_config(aid)['stages'][0]
            daily.record_victory(state,{},weekday_activity.weekday_stage_config(sid),10,False)
        p = daily.runtime(state)['progress']
        self.assertEqual((p['37032'],p['37033'],p['37014']),(1,1,2))


