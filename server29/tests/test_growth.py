import json, tempfile, unittest
from pathlib import Path
from test_server29 import SCRATCH
import game29 as game
from save29 import Save
from modules29 import avatar_equip as a

C = game.CODEC
CAT = {'growth':json.loads((Path(__file__).resolve().parents[1]/'fixtures/growth_catalog.json').read_text(encoding='utf8'))}

def equipment(kind,uid,mid,num):
    return game.field(1,game.field(1,kind)+game.field(2,uid))+game.field(2,game.field(1,game.field(1,1)+game.field(2,mid)+game.field(3,num)))

class GrowthTests(unittest.TestCase):
    def test_growth_transaction_restart_and_rejection(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
            save = Save(Path(temp)/'save.json')
            save.data['main'].update(level=80,scoin=10000)
            save.data['avatars'][0]['fragment']=20
            save.data['materials']=[{'id':1001,'num':2},{'id':3000,'num':2},{'id':4005,'num':2}]
            save.commit()
            self.assertEqual(a.grow_avatar(save,game.field(1,101)+game.field(2,1001)+game.field(3,1),C,CAT)[2],0)
            self.assertEqual(a.star_up(save,game.field(1,101),C,CAT)[2],0)
            self.assertEqual(a.equipment_power_up(save,equipment(3,1,3000,1),C,CAT)[2],0)
            self.assertEqual(a.equipment_power_up(save,equipment(4,2,3000,1),C,CAT)[2],0)
            self.assertEqual(a.equipment_evo(save,equipment(3,1,4005,1),C,CAT)[2],0)
            self.assertEqual(a.equipment_evo(save,equipment(4,2,4005,1),C,CAT)[2],0)
            before=save.path.read_bytes()
            self.assertEqual(a.equipment_evo(save,equipment(3,1,4005,1),C,CAT)[2],1)
            self.assertEqual(save.path.read_bytes(),before)
            loaded=Save(save.path).data
            self.assertEqual((loaded['avatars'][0]['star'],loaded['avatars'][0]['fragment']),(2,0))
            self.assertEqual((loaded['avatars'][0]['level'], loaded['avatars'][0]['exp']), (3, 20))
            self.assertEqual(loaded['main']['scoin'], 8600)
            self.assertEqual({m['id']:m['num'] for m in loaded['materials']}, {1001:1,3000:0,4005:0})
            self.assertEqual((loaded['weapons'][0]['id'],loaded['stigmata'][0]['id']),(20002,30002))

    def test_socket_growth_restart(self):
        import socket, threading
        from test_server29 import CAPTURE, recv_packet
        import frame29
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
            root=Path(temp); path=root/'save.json'; save=Save(path)
            save.data['main'].update(level=80,scoin=10000)
            save.data['materials']=[{'id':1001,'num':2},{'id':3000,'num':1}]
            save.data['avatars'][0]['fragment']=20
            save.data['weapons'].extend([
                dict(id=20001, unique_id=3, level=1, exp=0, is_protected=True),
                dict(id=25001, unique_id=4, level=15, exp=0),
                dict(id=25001, unique_id=5, level=1, exp=0),
            ])
            save.commit()
            def cycle(change):
                http,tcp=game.start(root,path,0,0)
                threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
                for thread in threads: thread.start()
                try:
                    with socket.create_connection(tcp.server_address,timeout=2) as conn:
                        conn.settimeout(2); conn.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(conn)['header']['cmd'],5)
                        conn.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(conn)['header']['cmd'],7)
                        def request(cmd,body,updates):
                            conn.sendall(frame29.pack(cmd,body))
                            packets=[recv_packet(conn) for _ in range(len(updates)+1)]
                            self.assertEqual([p['header']['cmd'] for p in packets],list(updates)+[cmd+1])
                            self.assertEqual(game.decode(bytes.fromhex(packets[-1]['body_hex']))[1],[0])
                            return packets
                        if change:
                            request(35,game.field(1,101)+game.field(2,1001)+game.field(3,1),(11,25,27))
                            request(29,game.field(1,101),(11,25,27))
                            request(31,equipment(3,1,3000,1),(11,25,27))
                            request(74,game.field(1,1)+game.field(2,1),(11,25,27))
                            evo = C.field(1, C.field(1,3)+C.field(2,4))+C.field(2,C.field(1,C.field(1,3)+C.field(2,5)))
                            packets = request(37, evo, (28,11,27,25))
                            self.assertEqual(C.decode(bytes.fromhex(packets[0]['body_hex'])), {1: [5,4]})
                            weapon_ids = {w[1][0]:w[2][0] for w in map(C.decode, C.decode(
                                bytes.fromhex(packets[2]['body_hex']))[2])}
                            self.assertEqual(weapon_ids[4], 25002)
                            self.assertNotIn(5, weapon_ids)
                            def sale(uid): return game.field(1,game.field(1,game.field(1,3)+game.field(2,uid)+game.field(3,1)))
                            for uid in (1,3):
                                conn.sendall(frame29.pack(33,sale(uid)))
                                failure=recv_packet(conn); self.assertEqual(failure['header']['cmd'],34)
                                self.assertEqual(game.decode(bytes.fromhex(failure['body_hex']))[1],[1])
                            request(74,game.field(1,0)+game.field(2,3),(11,25,27))
                            packets=request(33,sale(3),(28,11,25,27))
                            self.assertEqual(game.decode(bytes.fromhex(packets[0]['body_hex']))[1],[3])
                            self.assertEqual(game.decode(bytes.fromhex(packets[-1]['body_hex']))[2],[50])
                        else:
                            packets=request(24,game.field(1,101),())
                            avatar=game.decode(game.decode(bytes.fromhex(packets[0]['body_hex']))[2][0])
                            self.assertEqual((avatar[2],avatar[3],avatar[4]),([2],[3],[20]))
                            packets=request(26,b''.join(game.field(i,0) for i in (1,2,3)),())
                            equip=game.decode(game.decode(bytes.fromhex(packets[0]['body_hex']))[2][0])
                            self.assertEqual(equip[5],[1]); self.assertEqual(equip[3],[5])
                finally:
                    for server in (http,tcp): server.shutdown(); server.server_close()
                    for thread in threads: thread.join()
            cycle(True); cycle(False)
            weapons = {w['unique_id']: w['id'] for w in Save(path).data['weapons']}
            self.assertEqual(weapons[4], 25002)
            self.assertNotIn(5, weapons)
            self.assertNotIn(3, weapons)

    def test_skill_protection_and_disjoin(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
            save=Save(Path(temp)/'save.json'); state=save.data
            state['main'].update(level=80,scoin=10000,skill_point=10)
            state['avatars'][0]['level']=7
            state['weapons'].append({'id':20001,'unique_id':3,'level':1,'exp':0})
            save.commit()
            skill=game.field(1,101)+game.field(2,11)+game.field(3,101)
            self.assertEqual(a.skill_up(save,skill,C,CAT)[2],0)
            self.assertEqual(a.skill_up(save,skill,C,CAT)[2],1)
            save.reload()['avatars'][0]['level']=9; save.commit()
            self.assertEqual(a.skill_up(save,skill,C,CAT)[2],0)
            self.assertEqual(a.protect_equipment(save,game.field(1,1)+game.field(2,3),C,CAT)[2],0)
            recycle=game.field(1,3)+game.field(2,3)+game.field(3,1)
            self.assertEqual(a.disjoin_equipment(save,recycle,C,CAT)[2],1)
            self.assertEqual(a.protect_equipment(save,game.field(1,0)+game.field(2,3),C,CAT)[2],0)
            self.assertEqual(a.disjoin_equipment(save,recycle,C,CAT)[2],0)
            state=Save(save.path).data
            self.assertEqual(state['avatars'][0]['skill_list'][0]['sub_skill_list'][0]['level'],2)
            self.assertEqual(state['main']['scoin'],8900)
            self.assertEqual(state['materials'],[{'id':3000,'num':2}])
            self.assertFalse(any(i['unique_id']==3 for i in state['weapons']))
    def test_sale_equipped_locked_and_prices(self):
        def sale(*items):
            return game.field(1,b''.join(game.field(1,game.field(1,kind)+game.field(2,uid)+game.field(3,1)) for kind,uid in items))
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temp:
            save=Save(Path(temp)/'save.json'); save.data['main']['scoin']=100
            save.data['weapons'].append({'id':20001,'unique_id':3,'level':3,'exp':0,'is_protected':True})
            save.data['stigmata'].append({'id':30001,'unique_id':4,'level':1,'exp':0})
            save.commit(); before=save.path.read_bytes()
            self.assertEqual(a.sell_equipment(save,sale((3,1)),C,CAT)[2],1)
            self.assertEqual(a.sell_equipment(save,sale((3,3),(4,4)),C,CAT)[2],1)
            self.assertEqual(save.path.read_bytes(),before)
            self.assertEqual(a.protect_equipment(save,game.field(1,0)+game.field(2,3),C,CAT)[2],0)
            response=a.sell_equipment(save,sale((3,3),(4,4)),C,CAT)
            self.assertEqual((response[0],game.decode(response[1]),response[2]),(34,{1:[0],2:[120]},0))
            state=Save(save.path).data
            self.assertEqual(state['main']['scoin'],220)
            self.assertEqual([x['unique_id'] for x in state['weapons']],[1])
            self.assertEqual([x['unique_id'] for x in state['stigmata']],[2])
