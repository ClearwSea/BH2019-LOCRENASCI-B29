import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_home_wire import ROOT, live_client, recv_packet, frame29, g
from modules29 import dorm_events as events, router, presets_gm
from save29 import Save


class DormTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.path = self.root/'save.json'
        shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',self.path)
        self.save = Save(self.path)
        state = self.save.data
        state['dormitory'].update(room_avatars={'1012':[101,201]},finish_talk_plot_id_list=[])
        state['materials'] = []
        self.save.commit()

    def run_cmd(self,cmd,body):
        return router.dispatch(cmd,self.save,body,g.CODEC,{})

    def talk(self,ids=(101,201),plot=100101):
        return self.run_cmd(741,g.field(1,plot)+b''.join(g.field(2,a) for a in ids))

    def test_talk(self):
        for actors in [(101,),(101,101),(101,301),()]:
            self.assertEqual(self.talk(actors)[2],2)
        self.assertEqual(self.talk((201,),100204)[2],2)
        with ThreadPoolExecutor(2) as ex:
            self.assertEqual(sorted(r[2] for r in ex.map(self.talk,[(101,201),(201,101)])),[0,3])
        self.save=Save(self.path)
        self.assertEqual(self.talk()[2],3)
        state=self.save.reload()
        self.assertEqual({m['id']:m['num'] for m in state['materials']},{3113:2,3114:2})
        self.assertEqual(state['dormitory']['finish_talk_plot_id_list'],[100101])

    def test_split_room_and_full(self):
        self.save.data['dormitory']['room_avatars']={'1012':[101],'1011':[201]}
        self.save.commit()
        self.assertEqual(self.talk()[2],2)
        self.save.data['dormitory']['room_avatars']={'1012':[101,201]}
        self.save.data['materials']=[dict(id=3114,num=presets_gm.ROWS['MaterialData'][3114]['quantityLimit'])]
        self.save.commit()
        before=self.path.read_bytes()
        self.assertEqual(self.talk()[2],0)
        self.assertEqual(self.talk()[2],3)
        self.assertEqual(self.save.reload()['materials'][0]['num'],presets_gm.ROWS['MaterialData'][3114]['quantityLimit'])

    def test_wire(self):
        with live_client(self.root,self.path) as c:
            def exchange(cmd,body,expected):
                c.sendall(frame29.pack(cmd,body))
                for code in expected:
                    packet=recv_packet(c)
                    self.assertEqual(packet['header']['cmd'],code)
                return g.decode(bytes.fromhex(packet['body_hex']))
            events1=exchange(701,g.field(1,3),[702])[10]
            self.assertEqual(events1,exchange(701,b'',[702])[10])
            event=g.decode(events1[0])
            aid=event[1][0]
            eid=event[2][0]
            body=g.field(1,eid)+g.field(2,aid)
            self.assertEqual(exchange(717,body,[25,718])[1],[0])
            self.assertEqual(exchange(717,body,[718])[1],[2])
            self.assertEqual(len(exchange(701,g.field(1,3),[702])[10]),1)
            self.assertIn(2,exchange(741,g.field(1,100101)+g.field(2,101)+g.field(2,201),[25,27,742]))
        self.assertEqual(len(self.save.reload()['dormitory']['finish_talk_plot_id_list']),1)

    def test_change_day_and_move(self):
        with patch.object(events,'day',return_value='2026-12-14'):
            self.run_cmd(701,b'')
            state=self.save.reload()
            before=next(a for a in state['avatars'] if a['id']==101).get('touch_goodfeel',0)
            eid=state['dormitory']['interactions']['101']
            body=g.field(1,eid)+g.field(2,101)
            self.assertEqual(self.run_cmd(717,body)[2],0)
            state=self.save.reload()
            self.assertEqual(next(a for a in state['avatars'] if a['id']==101)['touch_goodfeel'],before+events.EVENTS[eid][0])
            state['dormitory']['room_avatars']={}
            events.refresh(state)
            state['dormitory']['room_avatars']={'1012':[101,201]}
            self.assertNotIn(101,events.refresh(state))
        with patch.object(events,'day',return_value='2026-12-15'):
            self.assertIn(101,events.refresh(state))
