import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import daily


class BulletinTests(unittest.TestCase):
    def fetch(self, body):
        cmd, payload, rc = daily.bulletin(None, body, g.CODEC, None)
        fields = g.decode(payload)
        self.assertEqual((cmd,rc,fields[1]),(138,0,[0]))
        rows = [g.decode(x) for x in fields.get(2,[])]
        return fields[3], {r[1][0]:r for r in rows}

    def test_guide_priority_and_images(self):
        with patch('modules29.bulletin.time.time',return_value=1797268800):
            for body in (b'',g.field(1,0),g.field(1,1)):
                whole, rows = self.fetch(body)
                self.assertEqual(whole,[1])
                self.assertEqual(len(rows),6)
                for tab in (0,1):
                    guide, update = [r for r in rows.values() if r[2]==[tab]]
                    self.assertGreater(guide[3],update[3])
                    for r,key,title in ((guide,'announcement','V2.9离线版说明'),(update,'update','更新公告V0.1.0')):
                        self.assertEqual(r[4],[title.encode()])
                        self.assertEqual(r[6],[('Event/Immediately/B29/'+key).encode()])
                        self.assertIn(b'GITHUB/ClearwSea',r[8][0])
                        self.assertNotIn(b'2.4',r[8][0])
                        self.assertEqual(r[12],[1797268800])
                        self.assertEqual(set(r),set(range(1,13)))
                self.assertEqual([rows[i][6][0].split(b'/')[-1] for i in (1,2)],[b'bridge1',b'bridge2'])
                self.assertEqual([r[2][0] for r in rows.values()].count(2),2)

    def test_release_copy_and_inline_numbers(self):
        _, rows = self.fetch(b'')
        for tab in (0, 1):
            guide, update = (rows[key+tab][8][0].decode() for key in (201910, 201920))
            for page in (guide, update):
                self.assertIn('@Hssssssssi、@你为什么不笑', page)
                self.assertEqual(page.count('<color='), page.count('</color>'))
            self.assertIn('此版本由独立打包器进行构建', update)
            self.assertIn('使用角色及报错截图', update)
            plain = re.sub(r'<[^>]*>', '', update)
            self.assertEqual(re.findall(r'^(\d+)\.(?=首次发布|尝试)', plain, re.M),
                             [str(i) for i in range(1, 14)])
            self.assertNotIn('<b>', update)

    def test_detail_filters(self):
        for kind in (2,3):
            whole, rows = self.fetch(g.field(1,kind)+g.field(2,201921)+g.field(2,1))
            self.assertEqual((whole,set(rows)),([0],{201921,1}))
            self.assertEqual(self.fetch(g.field(1,kind)+g.field(2,201901)),([0],{}))
            self.assertEqual(self.fetch(g.field(1,kind)+g.field(2,b'\x01\x02'))[1].keys(),{1,2})

    def test_invalid_type(self):
        for value in (4,b'bad'):
            self.assertEqual(daily.bulletin(None,g.field(1,value),g.CODEC,None)[2],1)
