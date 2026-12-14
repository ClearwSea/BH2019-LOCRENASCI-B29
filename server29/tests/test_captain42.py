import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import missions_mail, resource_recovery, router


class CaptainGrowth(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "account.json"
        self.ctx = g.Context(root, self.path)

    def req(self, cmd, body):
        code, reply, rc = router.dispatch(cmd, g.Save(self.path), body, g.CODEC, self.ctx.catalog)
        self.assertEqual((code, rc), (cmd + 1, 0))
        return g.decode(reply)

    def clear(self, stage):
        start = self.req(43, g.field(1,stage)+g.field(2,101))
        payload = g.field(1,stage)+g.field(2,1)
        sign = hashlib.sha256(payload + start[6][0] + b'A0SL8WDU2DS').hexdigest()
        body = g.field(1,payload)+g.field(2,sign)
        self.req(45, body)
        before = self.path.read_bytes()
        self.req(45, body)
        self.assertEqual(before, self.path.read_bytes())

    def test_no_gm_first_two_stages_and_mission(self):
        initial = self.ctx.save.reload()['main']
        self.assertEqual([initial[k] for k in ('stamina','skill_point','skill_point_limit','equipment_size_limit')], [80,0,50,500])
        self.clear(10101)
        self.req(114, g.field(1,10001))
        self.clear(10102)
        main = g.Save(self.path).reload()['main']
        self.assertEqual([main[k] for k in ('level','exp','stamina','scoin')], [2,1,78,1600])

    def test_multi_level_mission_ceiling_and_rollback(self):
        state = self.ctx.save.reload()
        lv = resource_recovery.PLAYER_LEVELS
        amount = sum(lv[n]['exp'] for n in range(1,11))
        def grant(exp):
            missions_mail.grant_reward(state, {'exp':exp}, self.ctx.catalog, g.CODEC)
        grant(amount)
        self.assertEqual([state['main'][k] for k in ('level','exp','stamina','scoin')], [11,0,270,3250])
        state['main']['scoin']=100_000_000
        with self.assertRaises(ValueError):
            grant(lv[11]['exp'])
        self.assertEqual(state['main']['level'],11)
        state['main'].update(level=80,exp=0)
        grant(9999)
        self.assertEqual(state['main']['exp'],lv[80]['exp'])
        self.assertEqual(state['main']['stamina'],270)

    def test_fresh_and_legacy_login_have_all_initialization_responses(self):
        from modules29 import newbie, init_compat
        save = self.ctx.save
        for legacy in (False, True):
            if legacy:
                st=save.reload()
                for key in ('local_snapshots','local_config','player_card','client_settings'):
                    st.pop(key)
                st['main'].update(stamina=39,hcoin=27)
                save.commit()
            newbie.touch_login(save)
            for cmd in (110,364,553,572,580,876,1105,1637,1775):
                reply=init_compat.dispatch(cmd,save,b'',g.CODEC,self.fail,self.ctx.catalog)
                self.assertEqual(reply[2],int(cmd==1775))
            if legacy:
                self.assertEqual([save.reload()['main'][k] for k in ('stamina','hcoin')],[39,27])
