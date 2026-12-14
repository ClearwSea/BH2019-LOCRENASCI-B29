import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_r47_equipment import CATALOG, SCRATCH, Save, disjoin, field
from game29 import CODEC
from modules29 import init_compat, mecha, openworld, router


class World67(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(directory.cleanup)
        clock = patch('modules29.resource_recovery.clock', return_value=1_797_268_800)
        clock.start()
        self.addCleanup(clock.stop)
        self.save = Save(Path(directory.name) / 'save.json')
        state = self.save.reload()
        state['main']['scoin'] = 300
        state['materials'] = [dict(id=5400, num=100)]
        state['mechas'] = [dict(id=340100+i, unique_id=90000+i) for i in range(1,5)]
        openworld._ensure_ow(state)['active_map_id'] = 2
        self.save.commit()

    def call(self, cmd, body, ok=True):
        before = self.save.path.read_bytes()
        response, payload, rc = router.dispatch(cmd, self.save, body, CODEC, CATALOG)
        self.assertEqual((response, CODEC.decode(payload)[1], rc == 0), (cmd+1, [rc], ok))
        if cmd == 1643 and ok:
            self.assertEqual(CODEC.decode(payload)[2], [self.save.reload()['mechas'][-1]['unique_id']])
        if not ok:
            self.assertEqual(before, self.save.path.read_bytes())
        self.save = Save(self.save.path)
        return self.save.reload()

    def test_duplicate_resolution(self):
        for uid in (90002,90003,90004):
            state = self.call(179, disjoin(34, uid))
            self.call(179, disjoin(34, uid), False)
        self.assertEqual(state['main']['scoin'], 0)
        self.assertEqual(state['materials'][0]['num'], 104)
        self.assertEqual(state['mechas'], [dict(id=340101,unique_id=90001)])

    def test_reference_and_rollback(self):
        port = field(1,3)
        self.call(1650, port+field(2,99999), False)
        s = self.call(1650, port+field(2,340101))
        s['openworld']['mecha_teams'][0]['mecha_list'] = [dict(mecha_unique_id=90001)]
        self.save.commit()
        for ids in ((90001,), (90002,90002), (90003,99999), (90001,90002,90003,90004)):
            self.call(179, disjoin(34,*ids),False)
        ow = self.call(179, disjoin(34,90001,90002,90003))['openworld']
        self.assertEqual(ow['mecha_ports'], [dict(slot=3,mecha_id=90004)])
        self.assertEqual(ow['mecha_teams'][0]['mecha_list'][0]['mecha_unique_id'],90004)
        self.assertFalse(self.call(1650,port)['openworld']['mecha_ports'])

    def test_five_ports(self):
        for slot in (1,2,3,4,5):
            s = self.call(1650,field(1,slot)+field(2,90001))
            self.assertEqual(s['openworld']['mecha_ports'],[dict(slot=slot,mecha_id=90001)])
        self.call(1650,field(1,6)+field(2,90001),False)
        s['mechas'][1]['id'] = next(x['id'] for x in openworld.ow_catalog()['mechs'] if not x['can_ride'])
        self.save.data = s
        self.save.commit()
        self.call(1650,field(1,3)+field(2,90002),False)
        self.call(1650,field(1,4)+field(2,90002))

    def test_cost_and_protection(self):
        for coins,amount,protected in ((99,0,False),(100,99999,False),(100,0,True)):
            state = self.save.reload()
            state['main']['scoin'] = coins
            state['materials'][0]['num'] = amount
            state['mechas'][0]['is_protected'] = protected
            self.save.commit()
            self.call(179,disjoin(34,90001),False)

    def test_recipes(self):
        self.assertEqual(len(mecha.RECIPES),89)
        for template, (_,cost,num) in mecha.RECIPES.items():
            s = dict(main=dict(scoin=cost),materials=[],mechas=[dict(id=template,unique_id=1)])
            mecha.disjoin(s,[1],99999)
            self.assertEqual((s['main']['scoin'],s['materials'],s['mechas']),
                             (0,[dict(id=5400,num=num)],[]))

    def test_starters(self):
        s = self.save.reload()
        openworld._grant_starter_mechas(s)
        self.assertEqual(len({mecha.RECIPES[x['id']][0] for x in s['mechas']}),1)
        s['mechas'] = []
        openworld._grant_starter_mechas(s)
        self.assertEqual(len({mecha.RECIPES[x['id']][0] for x in s['mechas']}),4)

    def test_make(self):
        self.call(1643,field(1,2),False)
        for paper,level,cost in ((1,3,8),(3,10,12),(4,13,16),(5,15,20)):
            for lv,n,ok in ((level-1,cost,False),(level,cost-1,False),(level,cost,True)):
                s = self.save.reload()
                s['materials'] = [dict(id=5400,num=n)]
                s['openworld']['maps']['2']['tech_level'] = lv
                count = len(s['mechas'])
                self.save.commit()
                after = self.call(1643,field(1,paper),ok)
                self.assertEqual(len(after['mechas']),count+int(ok))
                self.assertEqual(sum(m['num'] for m in after['materials'] if m['id']==5400),0 if ok else n)

    def test_manufacture_wire_delta(self):
        from test_home_wire import live_client, recv_packet, frame29
        s = self.save.reload()
        s['openworld']['maps']['2']['tech_level'] = 3
        s['materials'] = [dict(id=5400,num=8)]
        self.save.commit()
        path = self.save.path
        with live_client(path.parent, path) as client:
            def receive(cmd):
                packet = recv_packet(client)
                self.assertEqual(packet['header']['cmd'],cmd)
                return CODEC.decode(bytes.fromhex(packet['body_hex']))
            request = frame29.pack(1643,field(1,1))
            client.sendall(request)
            delta = receive(27)
            self.assertEqual(set(delta),{1,4})
            self.assertEqual(CODEC.decode(delta[4][0]),{1:[5400],2:[0]})
            delta = receive(27)
            self.assertEqual(set(delta),{1,6})
            new, = delta[6]
            item = Save(path).reload()['mechas'][-1]
            self.assertEqual(CODEC.decode(new),{1:[item['unique_id']],2:[item['id']]})
            self.assertEqual(receive(1644),{1:[0],2:[item['unique_id']]})
            client.sendall(request)
            self.assertNotEqual(receive(1644)[1],[0])

    def test_hack(self):
        req = {1:[260],2:[0],3:[b'0'],4:[1],5:[900405]}
        def report(body):
            return init_compat.mission_progress(self.save,body,CODEC,None)[2]
        for change in ({4:[0]}, {3:[b'9']}, {5:[123]}):
            self.assertNotEqual(report(req|change),0)
        for i in range(9):
            self.assertEqual(report(req|{3:[str(i).encode()]}),0)
        state = Save(self.save.path).reload()
        self.assertEqual(state['openworld']['hack_counts'],{str(i):1 for i in range(9)})
        self.save.reload()['openworld']['active_map_id'] = 1
        self.save.commit()
        self.assertNotEqual(report(req),0)
