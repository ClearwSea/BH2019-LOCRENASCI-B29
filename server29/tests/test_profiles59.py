from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import presets_gm as gm,resource_recovery as rr,daily,init_compat,missions_mail
from game29 import CODEC as c
from save29 import Save
import unittest,time

class Profiles59(unittest.TestCase):
    setUp=Existing.setUp

    def check_profile(self, expected):
        sv=self.ctx.save
        s=sv.reload()
        now=int(time.time())
        self.assertEqual(rr.project_main(s,now)['equipment_size_limit'],expected)
        self.assertTrue(all(c.decode(init_compat.config(sv,c,self.fail,self.ctx.catalog)[1])[i][0] for i in range(16,31)))
        s=sv.reload()
        s['main']['scoin']=99999999
        daily.runtime(s,now)['daily_points']=5
        missions_mail.grant_earned(s,{'scoin':200,'items':[dict(kind='material',id=3000,count=1)]},self.ctx.catalog,c)
        sv.commit()
        s=Save(self.path).reload()
        self.assertEqual(s['main']['scoin'],100000000)
        self.assertEqual(daily.runtime(s,now)['daily_points'],5)
        self.assertEqual(daily.runtime(s,now+86400)['daily_points'],0)
        self.assertEqual(rr.project_main(s,now+86400)['equipment_size_limit'],expected)

    def test_starter(self):
        gm.reset_account(self.ctx.save)
        self.check_profile(500)

    def test_level25(self):
        gm.reset_account(self.ctx.save)
        gm.grant(self.ctx.save,dict(levels={'player':25}))
        self.check_profile(1107)

    def test_legacy80(self):
        self.check_profile(2500)

    def test_full(self):
        gm.apply_full_preset(self.ctx.save)
        self.check_profile(2500)
del Existing
