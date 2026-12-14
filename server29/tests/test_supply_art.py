import unittest
from test_server29 import FIXTURES
import server29 as s
from modules29 import supply_rotation as rot, shop_supply

class Art(unittest.TestCase):
    def test_native_banners(self):
        for key,t in rot.THEMES.items():
            for ch,tag,index in ([('5',6,0)] if key.startswith('E') else [('7',6,1),('3',4,0),('12',15,0)]):
                state=dict(main={'level':80},gacha_random=42,supply_keys={ch:key})
                packet=s.decode(shop_supply._display(state,s.CODEC,1,100))
                common=s.decode(s.decode(packet[tag][index])[1][0])
                self.assertEqual(common[2][0].decode(),'SpriteOutput/B29Supply/'+key)
                self.assertIn(t['name'],common[3 if ch=='7' else 4][0].decode())
                if ch == '7':
                    self.assertEqual(common[4][0], b'')
                if ch=='5':
                    self.assertNotEqual(common[15],[65])
                else:
                    self.assertEqual([s.decode(v)[1][0] for v in common[6]+common[7]],t['ids'])


class Movies(unittest.TestCase):
    def test_only_verified_movies_use_full_height(self):
        from modules29 import supply_movie as movies
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from hashlib import sha256
        from test_server29 import SCRATCH
        def entry(theme):
            state=dict(main={'level':80},gacha_random=46,supply_keys={'5':theme})
            packet=s.decode(shop_supply._display(state,s.CODEC,1,100))
            return s.decode(s.decode(packet[6][0])[1][0])
        self.assertEqual(movies.MOVIES['E25'],movies.MOVIES['E28'])
        with TemporaryDirectory(dir=SCRATCH) as tmp, patch.object(movies,'movie_dir',return_value=Path(tmp)):
            folder=Path(tmp)
            def info(c):
                return (c+'.mp4',sha256(c.encode()).hexdigest())
            with patch.dict(movies.MOVIES,{'E25':info('k'),'E28':info('k'),'E29':info('r'),'E27':info('h')}):
                self.assertEqual(entry('E28')[15],[64])
                for c in 'krh':(folder/(c+'.mp4')).write_bytes(c.encode())
                for key,c in [('E29','r'),('E27','h'),('E28','k'),('E25','k'),('E29','r')]:
                    self.assertEqual(entry(key)[15],[65])
                    self.assertEqual((folder/movies.ACTIVE).read_bytes(),c.encode())
                self.assertEqual(entry('E26')[15],[64])
                with patch.object(movies.os,'replace',side_effect=PermissionError()):
                    self.assertEqual(entry('E28')[15],[64])
                (folder/'k.mp4').write_bytes(b'bad')
                failed=entry('E28')
                self.assertEqual(failed[15],[64])
                self.assertEqual(failed[2],[b'SpriteOutput/B29Supply/E28'])
                self.assertEqual(failed[5],[113,702])
                self.assertEqual((folder/'r.mp4').read_bytes(),b'r')
                self.assertEqual((folder/movies.ACTIVE).read_bytes(),b'r')
    def test_restore_only_owned_extension(self):
        from modules29 import supply_movie as movies
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from hashlib import sha256
        from test_server29 import SCRATCH
        with TemporaryDirectory(dir=SCRATCH) as tmp, patch.object(movies,'_ready',False), patch.object(movies,'INDEX_SHA',sha256(b'base').hexdigest()):
            folder=Path(tmp)
            index=folder/'Version.txt'
            index.write_bytes(b'other'+movies.INDEX_LINE)
            self.assertFalse(movies.consume_index(folder))
            self.assertEqual(index.read_bytes(),b'other'+movies.INDEX_LINE)
            index.write_bytes(b'base'+movies.INDEX_LINE)
            self.assertTrue(movies.consume_index(folder))
            self.assertEqual(index.read_bytes(),b'base')
            self.assertTrue(movies.consume_index(folder))
