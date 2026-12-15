import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as c
from modules29 import endless as tower, abyss_war as war
from test_ow_endless import DummySave

NOW = 1797321234


class War(unittest.TestCase):
    def setUp(self):
        mock = patch.object(tower.time,'time',return_value=NOW)
        self.clock = mock.start()
        self.addCleanup(mock.stop)
        self.save = DummySave({'uid':555, 'main':{'level':80}, 'avatars':[{'id':101,'star':1,'level':80}]})
        rt = tower._ensure_runtime(self.save.data,NOW)[0]
        rt.update(progress=10,max_progress=10,current_mode=1,claimed_floors=list(range(1,11)))
        self.team = c.field(1,101)

    @property
    def rt(self):
        return self.save.data['endless_runtime']

    def use(self,item,target=0):
        return tower.use_item(self.save,c.field(1,item)+c.field(2,target),c,None)[2]

    def near(self):
        ranks = tower.ranks(self.save.data,self.rt)
        return next(i for i in ranks if i != 555 and abs(ranks[555]-ranks[i]) == 1)

    def incoming(self,item=70003):
        self.assertTrue(war.strike(self.save.data,self.rt,tower.ranks(self.save.data,self.rt),
                                   self.near(),555,item,NOW))

    def test_no_charge_for_invalid_action(self):
        for iid, target in [(70017,0),(70003,555),(70001,self.near()),(71008,0),(70002,999)]:
            before = deepcopy(self.save.data)
            self.assertEqual(self.use(iid,target),1)
            self.assertEqual(self.save.data,before)
        self.rt['items']['70003']=0
        self.assertEqual(self.use(70003,self.near()),1)

    def test_real_target_and_cooldown(self):
        other = self.near()
        self.assertEqual(self.use(70003,other),0)
        self.assertEqual(self.use(70008,other),1)
        self.assertEqual(self.rt['items']['70008'],1)
        self.assertEqual(self.rt['bombs'][0]['target_uid'],other)
        self.assertEqual(self.rt['wars'][-1]['item_id'],70003)
        self.assertEqual([msg[0] for msg in tower.changes(self.save,c,0,True)],[152,151,151,153])
        self.rt['interaction_time']=5400
        victim = war.actors(self.save.data,self.rt)[other]
        old = victim['progress']
        war.settle(self.save.data,self.rt,NOW)
        self.assertEqual(victim['progress'],old-1)
        self.assertEqual(victim['max_progress'],old)
        tower._ensure_runtime(self.save.data,NOW+181)
        self.assertGreaterEqual(victim['progress'],old)

    def test_disarm_or_expire_first(self):
        self.incoming(70008)
        self.assertEqual(tower.begin(self.save,self.team,c,None)[2],0)
        self.rt['interaction_time']=5400
        end = c.field(1,1)
        reply = tower.end(self.save,end,c,None)
        self.assertEqual(self.rt['progress'],8)
        self.assertEqual(self.rt['max_progress'],10)
        self.assertEqual(self.rt['wars'][-1]['type'],3)
        self.assertNotIn(4,c.decode(reply[1]))
        self.assertEqual(tower.end(self.save,end,c,None),reply)
        self.assertEqual(self.rt['bombed_num'],1)

    def test_success_and_first_drop(self):
        self.incoming()
        self.assertEqual(self.use(70018),0)
        self.assertEqual(self.use(70018),1)
        first = tower.begin(self.save,self.team,c,None)
        self.assertEqual(c.decode(first[1])[5],[70018])
        self.assertEqual(tower.begin(self.save,self.team,c,None),first)
        self.rt['interaction_time']=5399
        self.save.data=json.loads(json.dumps(self.save.data))
        reply = tower.end(self.save,c.field(1,1),c,None)
        self.assertEqual(self.rt['progress'],11)
        self.assertEqual(self.rt['wars'][-1]['type'],2)
        self.assertEqual(c.decode(reply[1])[4],c.decode(first[1])[4])
        self.assertEqual(self.rt['items']['70020'],2)
        self.assertEqual(self.rt['effects'],[])

    def test_trap_exit_and_protection(self):
        self.assertTrue(tower.rules.place_trap(self.rt,self.near(),11,70013,NOW))
        self.incoming()
        result = tower.begin(self.save,self.team,c,None)
        self.assertNotIn(5,c.decode(result[1]))
        tower.end(self.save,c.field(1,4),c,None)
        self.assertEqual(len(self.rt['bombs']),1)
        self.rt['interaction_time']=1000
        self.assertEqual(c.decode(tower.begin(self.save,self.team,c,None)[1])[5],[70013])
        self.assertFalse(war.eligible(self.rt,70002))

    def test_revenge_and_no_offline_attacks(self):
        self.assertEqual(self.use(70002,self.near()),0)
        tower.heartbeat(self.save,'one',NOW)
        tower.heartbeat(self.save,'two',NOW+3600)
        self.assertEqual(len(self.rt['wars']),1)
        tower.heartbeat(self.save,'two',NOW+3661)
        self.assertEqual(self.rt['wars'][-1]['target_uid'],555)
        self.assertEqual(len(self.rt['wars']),2)

    def test_pinned_immune_and_final_window(self):
        self.rt['group']=35
        tower._ensure_runtime(self.save.data,NOW)
        self.assertEqual(self.use(70002,900000000),1)
        self.assertEqual(self.use(70002,900000001),1)
        self.assertEqual(self.use(70002,900000002),0)
        self.clock.return_value=self.rt['end']-5399
        self.assertEqual(self.use(70003,self.near()),1)

    def test_summit_best_and_replay_no_second_reward(self):
        self.rt.update(progress=24,max_progress=24,claimed_floors=list(range(1,25)))
        for seconds in [59, 80, 32]:
            self.assertEqual(tower.begin(self.save,self.team,c,None)[2],0)
            reply=tower.end(self.save,c.field(1,1)+c.field(6,seconds),c,None)
            self.assertEqual(4 in c.decode(reply[1]),seconds==59)
            self.assertEqual(self.save.data['main']['hcoin'],10)
        self.assertEqual(self.rt['progress_time'],self.rt['begin']+32)
        self.assertEqual(self.rt['hidden_item'],70017)
        self.assertEqual(self.rt['items']['70001'],2)

    def test_native_floor_ranges_and_empty_stack_push(self):
        other = self.near()
        victim = war.actors(self.save.data, self.rt)[other]
        victim.update(progress=14, max_progress=14, floor_schedule=[])
        self.assertEqual(self.use(70003,other),1)
        self.assertEqual(self.use(70008,other),0)
        updates = tower.changes(self.save,c,0,True)
        inventory = [c.decode(v) for v in c.decode(updates[0][1])[1]]
        self.assertIn({1:[70008],2:[0]}, inventory)
        self.assertEqual(self.rt['items']['70003'],1)
