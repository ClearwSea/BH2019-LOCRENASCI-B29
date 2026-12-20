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
                self.assertEqual(len(rows),10)
                for tab in (0,1):
                    guide, latest, previous, update = [r for r in rows.values() if r[2]==[tab]]
                    self.assertGreater(guide[3],latest[3])
                    self.assertEqual([r[3][0] for r in (latest,previous,update)], [102,101,100])
                    for r,key,title in ((guide,'announcement','V2.9离线版说明'),(latest,'update','更新公告V0.3.0'),
                                        (previous,'update','更新公告V0.2.0'),(update,'update','更新公告V0.1.0')):
                        self.assertEqual(r[4],[title.encode()])
                        self.assertEqual(r[6],[('Event/Immediately/B29/'+key).encode()])
                        self.assertIn(b'GITHUB/ClearwSea',r[8][0])
                        self.assertNotIn(b'2.4',r[8][0])
                        self.assertEqual(r[12],[1797268800])
                        self.assertEqual(set(r),set(range(1,13)))
                self.assertEqual([rows[i][6][0].split(b'/')[-1] for i in (1,2)],[b'bridge1',b'bridge2'])
                self.assertEqual([r[2][0] for r in rows.values()].count(2),2)

    def test_progression_and_supplement_announcement(self):
        import hashlib
        for tab in (0, 1):
            key = 201940 + tab
            for kind in (2, 3):
                whole, rows = self.fetch(g.field(1, kind) + g.field(2, key))
                self.assertEqual((whole, list(rows)), ([0], [key]))
                self.assertEqual(rows[key][2], [tab])
                raw = rows[key][8][0]
                self.assertEqual(hashlib.sha256(raw).hexdigest(),
                                 '64354b8e89ee1b571431b4fdc216571cffca3f2633496f70d0a13727fad51d13')
                text = raw.decode()
                self.assertEqual(text.count('<color='), text.count('</color>'))
                self.assertEqual(text.count('<b>'), text.count('</b>'))
                self.assertEqual(re.findall(r'^(\d+)\.\u00a0', text, re.M),
                                 [str(n) for n in range(1, 11)])
                for item in ('绯红', '战车', '快雪迎春', '17段', '补领', '迪拉克之海',
                             'V0.3.0构建主包和补充包', 'client-resources.zip'):
                    self.assertIn(item, text)

    def test_x86_announcement(self):
        for tab in (0, 1):
            key = 201930 + tab
            whole, rows = self.fetch(g.field(1, 2) + g.field(2, key))
            self.assertEqual((whole, list(rows)), ([0], [key]))
            self.assertEqual(rows[key][2], [tab])
            text = rows[key][8][0].decode()
            self.assertEqual(text.count('<color='), text.count('</color>'))
            self.assertEqual(text.count('<b>'), text.count('</b>'))
            self.assertEqual(re.findall(r'^(\d+)\.\u00a0', text, re.M), ['1', '2', '3', '4', '5', '6'])
            plain = re.sub(r'<[^>]+>', '', text)
            self.assertIn('5.\xa0尝试修复主线关卡问题及战斗复活异常的问题。', plain.splitlines())
            self.assertIn('6.\xa0尝试修复部分主线剧情对话没有声音的问题。', plain.splitlines())
            for phrase in ('14.0.29.0', '9.5.39.0', '兼容性检查', '@Hssssssssi', '无尽深渊', '迪拉克之海', '主线 1-1'):
                self.assertIn(phrase, text)
            self.assertNotIn('你为什么不笑', text)

    def test_release_copy_and_inline_numbers(self):
        _, rows = self.fetch(b'')
        for tab in (0, 1):
            guide, update = (rows[key+tab][8][0].decode() for key in (201910, 201920))
            self.assertNotIn('你为什么不笑', guide)
            self.assertIn('@Hssssssssi、@你为什么不笑', update)
            for page in (guide, update):
                self.assertIn('@Hssssssssi', page)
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
