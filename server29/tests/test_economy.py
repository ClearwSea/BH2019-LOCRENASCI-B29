import json, shutil, socket, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
from test_server29 import FIXTURES, CAPTURE, recv_packet
import server29 as s
import frame29

SCRATCH = Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p5/draw'
SCRATCH.mkdir(parents=True, exist_ok=True)

class EconomyTests(unittest.TestCase):
    def test_fragment_grant_and_distinct_duplicate_classes(self):
        from save29 import Save
        from modules29 import shop_supply as economy
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            path=Path(td)/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',path)
            save=Save(path); state=save.reload()
            state['main'].update(friends_point=1000, hcoin=1000, equipment_size_limit=2080)
            state['gacha_random']=99; state['materials']=[{'id':1101,'num':2}]
            state['avatars']=[a for a in state['avatars'] if a['id'] not in (102,111)]
            state['avatars'] += [{'id':102,'star':3,'fragment':0}, {'id':111,'star':3,'fragment':0}]
            save.commit()
            def run(kind, selected):
                nonce=save.reload()['gacha_random']
                with patch('modules29.shop_supply.secrets.choice',return_value=selected):
                    response=economy.draw(save,s.field(1,kind)+s.field(2,1)+s.field(4,nonce),s.CODEC,None)
                self.assertEqual(response[2],0)
                return s.decode(s.decode(response[1])[2][0])
            self.assertEqual(run(1,{'kind':'avatar_fragment','id':10102,'rare':False})[1],[10102])
            self.assertEqual(run(2,{'kind':'avatar_card','id':60102,'rare':True})[4],[30])
            self.assertEqual(run(2,{'kind':'avatar_card','id':60111,'rare':True})[4],[70])
            rows={a['id']:a for a in save.reload()['avatars']}
            self.assertEqual((rows[102]['fragment'],rows[111]['fragment']),(31,70))

    def test_rejections_are_atomic(self):
        from save29 import Save
        from modules29 import shop_supply as economy
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            path=Path(td)/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',path)
            save=Save(path); state=save.reload(); state['main'].update(hcoin=0,scoin=0,friends_point=0,equipment_size_limit=0)
            state['materials']=[{'id':1101,'num':1}]; state['gacha_random']=99; save.commit(); before=path.read_bytes()
            with patch('modules29.shop_supply.secrets.choice',side_effect=lambda pool: next(x for x in pool if x['kind']=='weapon')):
                self.assertNotEqual(economy.draw(save,s.field(1,2)+s.field(2,1)+s.field(4,99),s.CODEC,None)[2],0)
            self.assertNotEqual(economy.draw(save,s.field(1,1)+s.field(2,1)+s.field(4,99),s.CODEC,None)[2],0)
            self.assertNotEqual(economy.buy(save,s.field(1,1)+s.field(2,1),s.CODEC,None)[2],0)
            for payload in (s.field(1,2)+s.field(1,2)+s.field(2,1), s.field(1,b'2')+s.field(2,1)):
                self.assertNotEqual(economy.draw(save,payload,s.CODEC,None)[2],0)
            for payload in (s.field(1,1)+s.field(2,1)+s.field(2,1), s.field(1,1)+s.field(2,b'1')):
                self.assertNotEqual(economy.buy(save,payload,s.CODEC,None)[2],0)
            self.assertEqual(path.read_bytes(),before)

    def test_socket_transactions_restart(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root=Path(td); save=root/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',save)
            state=json.loads(save.read_text(encoding='utf8')); state['main'].update(hcoin=5000,scoin=50000,friends_point=2500,equipment_size_limit=2080)
            state['materials']=[{'id':1101,'num':11}]; state['avatars']=[a for a in state['avatars'] if a['id'] != 102]; save.write_text(json.dumps(state),encoding='utf8')
            def cycle(first):
                http,tcp=s.start(root,save,0,0); threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
                for t in threads: t.start()
                try:
                    with socket.create_connection(tcp.server_address,timeout=2) as conn:
                        conn.settimeout(2); conn.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(conn)['header']['cmd'],5)
                        conn.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(conn)['header']['cmd'],7)
                        def request(cmd,body,success=True):
                            conn.sendall(frame29.pack(cmd,body))
                            if success and cmd in (58,203):
                                for expected in (11,25,27): self.assertEqual(recv_packet(conn)['header']['cmd'],expected)
                            p=recv_packet(conn); data=s.decode(bytes.fromhex(p['body_hex']))
                            if success and cmd == 58:
                                pushed=recv_packet(conn); self.assertEqual(pushed['header']['cmd'],63)
                                self.assertEqual(bytes.fromhex(pushed['body_hex']),data[5][0])
                            return p['header']['cmd'],data
                        if first:
                            _,display=request(62,s.field(1,1)+s.field(2,100)); self.assertIn(2,display); self.assertIn(3,display); nonce=display[8][0]; self.assertGreater(nonce,0)
                            with patch('modules29.shop_supply.secrets.choice',side_effect=lambda pool: next((x for x in pool if x['id']==60102), pool[0])):
                                cmd,r=request(58,s.field(1,2)+s.field(2,1)+s.field(4,nonce)); self.assertEqual((cmd,r[1],len(r[2])),(59,[0],1)); old_nonce=nonce; nonce=r[4][0]; self.assertNotEqual(old_nonce,nonce); self.assertEqual(s.decode(r[5][0])[8],[nonce])
                            before_replay=save.read_bytes()
                            cmd,r=request(58,s.field(1,2)+s.field(2,1)+s.field(4,old_nonce),False); self.assertNotEqual(r[1],[0]); self.assertEqual(save.read_bytes(),before_replay)
                            with patch('modules29.shop_supply.secrets.choice',side_effect=lambda pool: next(x for x in pool if x['kind']=='weapon')):
                                cmd,r=request(58,s.field(1,2)+s.field(2,10)+s.field(4,nonce)); self.assertEqual((cmd,r[1],len(r[2])),(59,[0],10)); nonce=r[4][0]
                            cmd,r=request(58,s.field(1,2)+s.field(2,1)+s.field(4,nonce),False); self.assertNotEqual(r[1],[0])
                            cmd,r=request(58,s.field(1,1)+s.field(2,1)+s.field(4,nonce)); self.assertEqual((cmd,r[1]),(59,[0]))
                            cmd,r=request(203,s.field(1,1)+s.field(2,800001)); self.assertEqual((cmd,r[1],r[4]),(204,[0],[0]))
                            cmd,r=request(203,s.field(1,2)+s.field(2,800001),False); self.assertNotEqual(r[1],[0])
                        else:
                            _,shop=request(201,b''); shelf=s.decode(shop[2][0]); self.assertEqual(s.decode(shelf[5][0])[2],[0])
                finally:
                    for x in (http,tcp): x.shutdown(); x.server_close()
                    for t in threads:t.join()
            cycle(True); before=json.loads(save.read_text(encoding='utf8')); self.assertTrue(any(a['id']==102 for a in before['avatars'])); self.assertEqual(before['gacha_counts'],{'2':11,'1':1}); self.assertEqual(before['main']['friends_point'],2300); cycle(False)
            self.assertEqual(json.loads(save.read_text(encoding='utf8')),before)

    def test_four_pools_pity_and_cold_restart(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root=Path(td); path=root/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',path)
            state=json.loads(path.read_text(encoding='utf8'))
            state['main'].update(hcoin=20000,friends_point=5000,equipment_size_limit=2080)
            state['materials']=[{'id':i,'num':30} for i in (1101,1102,1103)]
            state['avatars']=[a for a in state['avatars'] if a['id'] != 704]
            state['gacha_pity']={'5':99}; path.write_text(json.dumps(state),encoding='utf8')
            def cycle(first):
                http,tcp=s.start(root,path,0,0); threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
                for t in threads: t.start()
                try:
                    with socket.create_connection(tcp.server_address,timeout=2) as conn:
                        conn.settimeout(2); conn.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(conn)['header']['cmd'],5)
                        conn.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(conn)['header']['cmd'],7)
                        def request(cmd,body):
                            conn.sendall(frame29.pack(cmd,body))
                            if cmd==58:
                                for expected in (11,25,27): self.assertEqual(recv_packet(conn)['header']['cmd'],expected)
                            p=recv_packet(conn); data=s.decode(bytes.fromhex(p['body_hex']))
                            if cmd==58:
                                pushed=recv_packet(conn); self.assertEqual(pushed['header']['cmd'],63)
                                self.assertEqual(bytes.fromhex(pushed['body_hex']),data[5][0])
                            return data
                        display=request(62,s.field(1,1)+s.field(2,100)); nonce=display[8][0]
                        if first:
                            d=s.decode(display[6][0]); self.assertEqual((d[13],d[14]),([100],[99]))
                            with patch('modules29.shop_supply.secrets.choice',side_effect=lambda pool: pool[0]):
                                r=request(58,s.field(1,5)+s.field(2,1)+s.field(4,nonce)); nonce=r[4][0]
                                item=s.decode(r[2][0]); self.assertEqual(item[1],[60704]); self.assertNotIn(4,item)
                                for kind in (1,2,3,5):
                                    for count in (1,10):
                                        r=request(58,s.field(1,kind)+s.field(2,count)+s.field(4,nonce)); nonce=r[4][0]
                                        self.assertEqual(r[1],[0]); self.assertEqual(len(r[2]),count)
                                        for raw in r[2]:
                                            entry=s.decode(raw)
                                            if kind in (2,3,5): self.assertEqual((entry[6],entry[7],entry[8]),([1001],[1],[1]))
                                            else: self.assertNotIn(6,entry)
                                        for raw in r[2]: self.assertNotIn(5,s.decode(raw))
                                        if count==10 and kind != 1:
                                            from modules29 import shop_supply as economy
                                            pools=json.loads((FIXTURES/'gacha_pools.json').read_text(encoding='utf8'))
                                            guaranteed={x['id'] for x in pools[str(kind)]['guarantee']}
                                            self.assertTrue(any(s.decode(x)[1][0] in guaranteed for x in r[2]))
                                for kind in (2,3,5):
                                    r=request(58,s.field(1,kind)+s.field(2,1)+s.field(3,1)+s.field(4,nonce)); nonce=r[4][0]
                        else:
                            self.assertEqual(s.decode(display[6][0])[14],[99])
                            r=request(58,s.field(1,5)+s.field(2,1)+s.field(4,nonce))
                            item=s.decode(r[2][0]); self.assertEqual((item[1],item[4]),([60704],[60]))
                finally:
                    for x in (http,tcp): x.shutdown(); x.server_close()
                    for t in threads:t.join()
            cycle(True)
            state=json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(next(a for a in state['avatars'] if a['id']==704)['star'],3)
            self.assertEqual(state['main']['hcoin'],20000-3*280)
            next(a for a in state['avatars'] if a['id']==704).update(star=5,fragment=0)
            state['gacha_pity']['5']=99; path.write_text(json.dumps(state),encoding='utf8')
            cycle(False)
            state=json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(next(a for a in state['avatars'] if a['id']==704)['fragment'],60)
            self.assertEqual(state['gacha_pity']['5'],0)
