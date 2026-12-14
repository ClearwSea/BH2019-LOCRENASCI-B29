import unittest
from unittest.mock import patch
from test_venture58 import Venture58 as Base
from modules29 import daily, dispatch_jobs, home_full as h, missions_mail
from game29 import CODEC as c
from save29 import Save


class DispatchDuty(unittest.TestCase):
    setup_context = Base.setup_context
    setUp = Base.setUp
    call = Base.call
    boundary = 20000 * 86400 - 14400

    def progress(self):
        rows = c.decode(daily.snapshot_fields(self.sv.reload(), c))[2]
        return {c.decode(r)[1][0]: c.decode(r)[3][0] for r in rows}

    def test_venture_due_before_claim(self):
        with patch('time.time', return_value=self.boundary - 60) as clock:
            self.assertEqual(self.call(h.dispatch_island_venture, 1, 101), 0)
            self.assertEqual(self.progress()[37022], 0)
            clock.return_value += 719
            self.assertEqual(self.progress()[37022], 0)
            clock.return_value += 1
            self.sv = Save(self.path)
            self.assertEqual(self.progress()[37022], 30)
            self.assertEqual(self.progress()[37023], 30)
            self.assertEqual(self.progress()[37018], 1)
            self.assertEqual(self.call(h.get_island_venture_reward, 1), 0)
            self.assertEqual(self.progress()[37022], 30)
            self.assertEqual(self.call(h.get_island_venture_reward, 1), 1)

    def test_accelerate_and_delay(self):
        with patch('time.time', return_value=self.boundary - 60) as clock:
            self.assertEqual(self.call(h.dispatch_island_venture, 1, 101), 0)
            self.assertEqual(self.call(h.cancel_dispatch_island_venture, 1), 0)
            self.assertEqual(self.sv.reload()['main']['stamina'], 160)
            self.assertEqual(self.progress()[37022], 0)
            self.assertEqual(self.call(h.dispatch_island_venture, 1, 101), 0)
            self.assertEqual(self.call(h.speed_up_island_venture, 6011, 1, 1), 0)
            self.assertEqual(self.progress()[37022], 30)
            clock.return_value += 60
            self.assertEqual(self.call(h.get_island_venture_reward, 1), 0)
            self.assertEqual(self.progress()[37022], 0)
            self.assertEqual(self.progress()[37018], 0)

    def test_sweep_day(self):
        with patch('time.time', return_value=self.boundary - 60) as clock:
            s=self.sv.reload()
            s['stages']=[dict(id=20104,progress=1,challenge_index_list=[0,1,2])]
            self.sv.commit()
            body=c.field(1,1)+b''.join(c.field(2,a['id']) for a in s['avatars'][:3])
            self.assertEqual(dispatch_jobs.start(self.sv,body,c,self.ctx.catalog)[2],0)
            self.assertEqual(self.progress()[37022],12)
            clock.return_value += 300
            self.assertEqual(self.call(dispatch_jobs.take,1),0)
            self.assertEqual(self.progress()[37022],0)
del Base
