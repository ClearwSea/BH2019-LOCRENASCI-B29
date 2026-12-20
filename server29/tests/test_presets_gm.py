import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server29
from save29 import Save
from modules29.presets_gm import CATALOG

SCRATCH = Path(os.environ.get('BH3_GM_TEST_DIR', str(Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p6')))
SCRATCH.mkdir(parents=True, exist_ok=True)

class GMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'save.json'
        self.env = patch.dict(os.environ, {'BH3_ENABLE_LOCAL_GM': '1'})
        self.env.start()
        self.http, self.tcp = server29.start(self.root, self.path, 0, 0)
        self.threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (self.http,self.tcp)]
        for t in self.threads: t.start()
        self.base = f'http://127.0.0.1:{self.http.server_port}'
    def tearDown(self):
        for s in (self.http,self.tcp): s.shutdown(); s.server_close()
        for t in self.threads: t.join()
        self.env.stop(); self.tmp.cleanup()
    def call(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        req = Request(self.base+path, data=data, headers={'Content-Type':'application/json'})
        with urlopen(req, timeout=3) as response: return json.load(response)
    def test_default_disabled(self):
        with patch.dict(os.environ, {'BH3_ENABLE_LOCAL_GM':'0'}):
            for path, payload in [('/gm/state',None),('/gm/preset/full',{}),('/gm/preset/reset',{}),('/gm/grant',{})]:
                with self.assertRaises(HTTPError) as e: self.call(path,payload)
                self.assertEqual(e.exception.code,404)
    def test_full_reset_and_cold_readback(self):
        initial = self.call('/gm/state')
        full = self.call('/gm/preset/full',{})
        self.assertEqual({a['id'] for a in full['avatars']}, {a['avatarID'] for a in CATALOG['AvatarData']})
        self.assertEqual(len(full['avatars']),39)
        self.assertEqual(len(full['weapons']),39)
        self.assertEqual(len(full['stigmata']),117)
        from modules29.avatar_equip import validate_slot
        from modules29.presets_gm import P1
        for avatar in full['avatars']:
            for slot, field in ((1,'weapon_unique_id'),(2,'stigmata_unique_id_1'),(3,'stigmata_unique_id_2'),(4,'stigmata_unique_id_3')):
                self.assertEqual(validate_slot(full, avatar, slot, avatar[field], P1), 0)
        self.assertTrue(all(m['num'] < 9999 for m in full['materials']))
        self.assertTrue({1101,1102,1103,1104} <= {m['id'] for m in full['materials']})
        self.assertEqual(Save(self.path).data,full)
        reset = self.call('/gm/preset/reset',{})
        expected = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/save_v29.json').read_text(encoding='utf8'))
        expected['uid'], expected['token'] = initial['uid'], initial['token']
        self.assertEqual(set(reset['resource_recovery']), {'skill_point'})
        self.assertGreater(reset['resource_recovery']['skill_point'], 0)
        expected['resource_recovery'] = reset['resource_recovery']
        expected['main'].update(level=1, stamina=80, friends_point=0, auto_equipment_limit=500, equipment_size_limit=500)
        expected.update(finished_guides=[], client_reports=[])
        self.assertEqual(reset, expected)
        self.assertEqual(Save(self.path).data, reset)
    def test_atomic_grant(self):
        before = self.path.read_bytes()
        with self.assertRaises(HTTPError) as e:
            self.call('/gm/grant',{'resources':{'hcoin':10},'items':[{'kind':'material','id':99999999,'count':1}]})
        self.assertEqual(e.exception.code,400)
        self.assertEqual(self.path.read_bytes(),before)
        result=self.call('/gm/grant',{'resources':{'hcoin':10},'items':[{'kind':'material','id':1101,'count':2}, {'kind':'weapon','id':20001,'count':1}]})
        self.assertEqual(result['main']['hcoin'],10)
        self.assertIn({'id':1101,'num':2},result['materials'])
        self.assertEqual(Save(self.path).data,result)

    def test_avatar_card_levels_and_limits(self):
        result = self.call('/gm/grant', {'items':[{'kind':'avatar','id':102,'count':1}, {'kind':'weapon','id':20001,'count':1,'level':5}], 'levels':{'player':80}})
        self.assertTrue(any(a['id']==102 and a['star'] for a in result['avatars']))
        self.assertEqual(result['weapons'][-1]['level'], 5)
        result = self.call('/gm/grant', {'items':[{'kind':'avatar_card','id':60102,'count':1}], 'levels':{'avatars':{'102':80}}})
        avatar = next(a for a in result['avatars'] if a['id']==102)
        self.assertEqual((avatar['level'], avatar['fragment']), (80,18))
        for payload in ({'resources':{'hcoin':4294967296}}, {'resources':{'hcoin':4294967295,'scoin':1}},
                        {'items':[{'kind':'weapon','id':20001,'count':1,'level':6}]},
                        {'levels':{'player':1}}, {'items':[{'kind':'avatar','id':102,'count':1}]}):
            before = self.path.read_bytes()
            try:
                response = self.call('/gm/grant',payload)
                # uint32 maximum is allowed once, then a subsequent addition must fail.
                if payload == {'resources':{'hcoin':4294967295,'scoin':1}}:
                    before = self.path.read_bytes()
                    with self.assertRaises(HTTPError): self.call('/gm/grant',{'resources':{'hcoin':1}})
                    self.assertEqual(self.path.read_bytes(),before)
                else: self.fail(f'expected rejection: {payload}')
            except HTTPError as exc:
                self.assertEqual(exc.code,400)
                self.assertEqual(self.path.read_bytes(),before)

if __name__ == '__main__': unittest.main()
