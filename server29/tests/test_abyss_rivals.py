import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as c
from modules29 import endless as tower, ow_endless as sea

NOW = 1797321234


class League(unittest.TestCase):
    def setUp(self):
        self.state = {'uid': 555, 'main': {'level': 80}, 'avatars': []}

    def test_limits_and_final_order(self):
        for module, mode in [(tower, 1), (sea, 2)]:
            for level, rank in [(31, 1), (35, 3)]:
                s = dict(self.state)
                t = tower._ensure_runtime(s, NOW)[0]
                t.update(current_mode=mode, group=level)
                rt = module._ensure_runtime(s, NOW)[0]
                g = module.GROUPS_BY_LEVEL[level]
                rt['group'] = level
                if mode == 1:
                    rt.update(progress=25, max_progress=25, progress_time=t['begin']+1, best_seconds=1)
                else:
                    bc = sea._default_battle_config(g, t['begin'])
                    score = sea._max_bracket_score(bc, g)
                    rt.update(battle_config_id=bc['battleConfigID'], score=score,
                              max_score=score, score_time=t['end']-1)
                module._ensure_runtime(s, t['end'])
                result = rt['last_reward']
                self.assertEqual((result['rank'], result['cur_group_level']), (rank, 32 if level == 31 else 35))

    def test_no_auto_global_promotion(self):
        t = tower._ensure_runtime(self.state, NOW)[0]
        t.update(current_mode=1, group=34, max_progress=25, progress=25, progress_time=t['begin']+1)
        tower._ensure_runtime(self.state, t['end'])
        self.assertEqual(t['group'], 34)
        self.assertEqual(t['last_reward']['reward_type'], 2)

    def test_rank_ties(self):
        self.assertEqual(tower.ranking(555, 9, 30, [(2,'a',9,31),(8,'b',9,30),(9,'c',8,1)])[555], 2)


    def test_all_group_rewards_and_timed_medals(self):
        from modules29 import init_compat
        from test_ow_endless import DummySave
        for mode, table in [(1, tower), (2, sea)]:
            for group in table.GROUPS_BY_LEVEL.values():
                for field in ('normalRewardID','promoteRewardID','demoteRewardID'):
                    rid = group[field] or (sea.GROUPS_BY_LEVEL[group['groupLevel']][field] if mode == 1 else 0)
                    if not rid:
                        continue
                    s = {'main':{}, 'materials':[], 'abyss_payouts':{str(NOW):[mode,rid]}}
                    records = [{},{}]
                    records[mode-1]['last_reward'] = {'begin_time':NOW}
                    self.assertTrue(tower._pay_pending(s, *records, c, None), rid)
                    self.assertEqual(s['main'].get('hcoin',0),sea.REWARDS[str(rid)]['hcoin'])
                    if rid == 43502:
                        until = tower._period_window(NOW)[1]+604800
                        self.assertEqual(s['abyss_medals'], {'101032':until})
                        for t in (until-1, until):
                            with patch.object(init_compat.time,'time',return_value=t):
                                data = c.decode(init_compat.medal_data(DummySave(s), c)[1])
                                self.assertEqual(2 in data, t < until)

    def test_selected_season_status_then_query_is_idempotent(self):
        from test_ow_endless import DummySave
        for mode in (1,2):
            s = {'uid':555,'main':{'level':80},'materials':[]}
            old = tower._ensure_runtime(s, NOW)[0]
            old.update(progress=25, max_progress=25, current_mode=mode, reserved_mode=3-mode,
                       progress_time=old['begin']+1)
            sea._ensure_runtime(s,NOW)[0].update(score=51849,max_score=51849)
            save = DummySave(s)
            with patch.object(tower.time,'time',return_value=old['end']):
                self.assertEqual(tower.status(save,b'',c,None)[2],0)
                for _ in range(2):
                    result = c.decode(tower.last_reward(save,b'',c,None)[1])
                    self.assertEqual(result[10],[mode])
                    self.assertEqual(result[7],[43101])
                    self.assertIn(8,result)
                    self.assertEqual(s['main']['hcoin'],120)
                    self.assertEqual(s['materials'],[{'id':9001,'num':15}])

    def test_roster_reentry_and_rollback(self):
        import json
        t, g, _ = tower._ensure_runtime(self.state,NOW)
        t.update(progress=8, max_progress=9, reward_progress=6)
        self.assertEqual(len(t['bots']),19)
        copy = json.loads(json.dumps(self.state))
        tower._ensure_runtime(copy,NOW-8*86400)
        self.assertEqual(copy,self.state)
        s = dict(uid=555,main={'level':80})
        ref = json.loads(json.dumps(tower._ensure_runtime(s,NOW)[0]["bots"]))
        self.assertEqual(ref, t['bots'])
        tower._ensure_runtime(s,NOW+3600)
        self.assertTrue(all(a['progress']<=b['progress'] for a,b in zip(ref,s['endless_runtime']['bots'])))

    def test_clock_boundary(self):
        t = tower._ensure_runtime(self.state,NOW)[0]
        for delta, login in [(0,1),(100,1),(230,1),(231,2),(200,2),(240,2)]:
            tower.rivals.sample(t,login,NOW+delta)
        self.assertEqual(t['interaction_time'],109)

    def test_legacy_tower(self):
        t = tower._ensure_runtime(self.state,NOW)[0]
        for k in ('bots','bot_group','world_time'):
            t.pop(k,None)
        t.update(progress=15,max_progress=17,items={'70001':3},reward_progress=10,claimed_floors=[2])
        tower._ensure_runtime(self.state,NOW)
        self.assertEqual((t['progress'],t['max_progress'],t['reward_progress'],t['items'],t['claimed_floors']),
                         (15,17,10,{'70001':3},[2]))
        self.assertEqual(len(t['bots']),19)
