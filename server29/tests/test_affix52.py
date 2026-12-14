from pathlib import Path
import sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_home_wire import g,live_client,recv_packet,frame29
from modules29 import p9_growth as p, exboss, material_use, missions_mail
from save29 import Save


def refine_body(kind=3, special=3, items=((8601,1),(8102,100))):
    costs = b''.join(g.field(1,g.field(1,1)+g.field(2,mid)+g.field(3,num)) for mid,num in items)
    return g.field(1,kind)+g.field(2,2)+g.field(3,costs)+g.field(4,special)


class RuneTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.path=self.root/'save.json'
        self.save=Save(self.path)
        state=self.save.data
        state['main']['level']=20
        state['stigmata'][0].update(id=30034,is_affix_identify=True,slot_num=2,refine_value=9,
            rune_list=[dict(rune_id=30023,strength_percent=100),dict(rune_id=30033,strength_percent=90)])
        state['materials']=[dict(id=i,num=n) for i,n in [(8601,1),(8102,100),(8101,10),(8001,11)]]
        self.save.commit()

    def test_cost_and_pending(self):
        before=self.path.read_bytes()
        for body in (refine_body(special=2),refine_body(items=((8601,1),)),refine_body(items=((8601,1),(8101,300)))):
            self.assertNotEqual(p.refine(self.save,body,g.CODEC,{})[2],0)
            self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(p.refine(self.save,refine_body(),g.CODEC,{})[2],0)
        state=Save(self.path).data
        item=state['stigmata'][0]
        candidates=item['wait_select_rune_list']
        self.assertEqual(len({r['rune_id'] for r in candidates if r['rune_id'] in p.ATTACK}),2)
        self.assertGreaterEqual(p.score(candidates),800)
        self.assertEqual(item['refine_value'],0)
        self.assertEqual([m['num'] for m in state['materials'][:2]],[0,0])
        self.assertEqual(p.promote(self.save,g.field(1,2),g.CODEC,{})[2],5)
        self.assertEqual(p.select(self.save,g.field(1,2)+g.field(2,1),g.CODEC,{})[2],0)
        self.assertEqual(self.save.reload()['stigmata'][0]['rune_list'],candidates)

    def test_level_and_promote(self):
        self.save.data['main']['level']=19
        self.save.commit()
        self.assertEqual(p.promote(self.save,g.field(1,2),g.CODEC,{})[2],7)
        self.assertEqual(p.refine(self.save,refine_body(),g.CODEC,{})[2],16)
        self.save.data['main']['level']=20
        self.save.commit()
        for i in range(10):
            self.assertEqual(p.promote(self.save,g.field(1,2),g.CODEC,{})[2],0)
        self.assertEqual(p.promote(self.save,g.field(1,2),g.CODEC,{})[2],6)
        s=Save(self.path).data
        self.assertEqual(s['materials'][-1]['num'],1)
        self.assertEqual([r['strength_percent'] for r in s['stigmata'][0]['rune_list']],[100,100])

    def test_arena_box_to_promote(self):
        self.save.data['materials']=[]
        missions_mail.grant_reward(self.save.data,exboss._reward_spec_from_catalog(1211004),{},g.CODEC)
        self.save.commit()
        with patch.object(material_use.secrets,'choice',return_value=8001):
            self.assertEqual(material_use.use(self.save,g.field(1,8402),g.CODEC,{})[2],0)
        with live_client(self.root,self.path) as client:
            client.sendall(frame29.pack(332,g.field(1,2)))
            for cmd in (11,25,27,333):
                packet=recv_packet(client)
                self.assertEqual(packet['header']['cmd'],cmd)
            self.assertEqual(g.decode(bytes.fromhex(packet['body_hex']))[1],[0])
        self.assertEqual(self.save.reload()['stigmata'][0]['promote_times'],1)
        self.assertEqual(p.promote(self.save,g.field(1,2),g.CODEC,{})[2],3)

    def test_fallback(self):
        for tree in p.ROWS['AffixTreeNode'].values():
            for _ in range(30):
                pair=p.draw(tree,2,fallback=True)
                self.assertGreaterEqual(p.score(pair),tree['highQualityScore'])
                self.assertNotEqual(pair[0]['rune_id'],pair[1]['rune_id'])
        normal=refine_body(1,0,((8101,10),(8102,10)))
        self.assertEqual(p.refine(self.save,normal,g.CODEC,{})[2],0)
        self.assertEqual(p.select(self.save,g.field(1,2)+g.field(2,0),g.CODEC,{})[2],0)
        self.assertEqual(self.save.reload()['stigmata'][0]['rune_list'][1]['strength_percent'],90)
