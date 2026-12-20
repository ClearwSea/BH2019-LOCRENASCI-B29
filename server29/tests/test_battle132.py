"""Shared stage attempts, trial teams, clear receipts and archived entry data."""
from datetime import datetime
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_server29 import FIXTURES, SCRATCH
from game29 import Context, Save, CODEC as c, field as f, decode
from modules29 import (battle_stage, dispatch_jobs, exboss, init_compat,
                       local_modes, presets_gm, router, weekday_activity)


def fields(*values):
    return b''.join(f(i, v) for i, v in enumerate(values, 1) if v is not None)


def report(begin, extra=b'', status=1):
    payload = fields(begin[2][0], status) + extra
    signature = hashlib.sha256(payload + begin[6][0] + b'A0SL8WDU2DS').hexdigest()
    return fields(payload, signature)


class CampaignCase(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=SCRATCH)))
        self.path = root / 'save.json'
        self.path.write_bytes((FIXTURES / 'save_v29_lv80.json').read_bytes())
        self.ctx = Context(root, self.path)
        self.save = self.ctx.save
        self.catalog = self.ctx.catalog

    def restart(self):
        self.ctx.save = self.save = Save(self.path)
        return self.save.data

    def send(self, cmd, body=b'', expected=0):
        code, wire, rc = router.dispatch(cmd, self.save, body, c, self.catalog)
        result = decode(wire)
        self.assertEqual((code, rc, result[1]), (cmd + 1, expected, [expected]), cmd)
        return result

    def query(self, cmd, body=b'', expected=0):
        code, wire, rc = init_compat.dispatch(cmd, self.save, body, c, lambda _: None, self.catalog)
        self.assertEqual((code, rc), (cmd + 1, expected))
        return decode(wire)

    def begin(self, sid, *team, expected=0):
        return self.send(43, f(1, sid) + b''.join(f(2, aid) for aid in team or (101,)), expected)

    def stage(self, sid):
        return next(s for s in self.save.reload()['stages'] if s['id'] == sid)


class Battle132(CampaignCase):
    def test_weekend_gold_uses_report_only_on_win_once_with_cap(self):
        for sid in weekday_activity.activity_config(1301)['stages']:
            with self.subTest(stage=sid):
                state = self.save.reload()
                state['gm_weekday_all_open'] = True
                state.pop('weekday_training', None)
                self.save.commit()
                row = battle_stage.stage_config(sid)
                gold, stamina = state['main']['scoin'], state['main']['stamina']
                start = self.begin(sid)
                before = self.path.read_bytes()
                for invalid in (f(5, row['maxScoinReward'] + 1), f(5, 1) * 2, f(5, b'x')):
                    self.send(45, report(start, invalid), 3)
                    self.assertEqual(self.path.read_bytes(), before)
                req = report(start, f(5, 15000))
                settled = self.send(45, req)
                self.assertEqual(settled[5], [15000])
                state = self.restart()
                self.assertEqual(state['main']['scoin'], gold + 15000)
                self.assertEqual(state['main']['stamina'], stamina - row['staminaCost'])
                self.assertEqual(self.send(45, req), settled)
                self.assertEqual(self.send(45, report(self.begin(sid), f(5, 1000), 2))[5], [0])
                self.assertEqual(self.restart()['weekday_training']['wins'], {'1301': 1})
                self.assertEqual(self.save.data['main']['scoin'], gold + 15000)
                self.save.data['main']['scoin_limit'] = gold + 15017
                self.save.commit()
                self.assertEqual(self.send(45, report(self.begin(sid), f(5, 200)))[5], [17])
                self.assertEqual(self.restart()['main']['scoin'], gold + 15017)
                self.save.data['main'].pop('scoin_limit')
                self.save.commit()

    def test_closed_exchange_and_wrong_reset_leave_wallet_unchanged(self):
        state = self.save.reload()
        state['materials'] = [dict(id=7034, num=5)]
        self.save.commit()
        wed = datetime(2026, 12, 16, 10, tzinfo=local_modes.ZONE)
        with patch.object(local_modes, '_now', return_value=wed):
            before = self.path.read_bytes()
            self.send(259, fields(1301), 2)
            self.assertEqual(self.path.read_bytes(), before)
            self.send(634, fields(1301))
            self.send(259, fields(1301))
            self.send(45, report(self.begin(101601)))
            self.assertEqual(self.restart()['weekday_training']['exchanges'], {'1301': 1})
            self.assertEqual(self.save.data['materials'], [dict(id=7034, num=0)])
            before = self.path.read_bytes()
            self.send(108, fields(101601), 4)
            self.send(259, fields(1301), 3)
            self.assertEqual(self.path.read_bytes(), before)

    def test_trial_cards_resolve_suit_and_awakened_partner_on_every_weekday(self):
        state = self.save.reload()
        state['gm_weekday_all_open'] = True
        state['materials'] = [dict(id=i, num=1) for i in (110000, 110001, 110055)]
        self.save.commit()
        for card in (110101, 110102, 111201):
            self.send(683, fields(card))
        for sid in (10101, 101601):
            for team in (f(2, 101) + f(5, 110101), f(5, 110101) + f(5, 110102),
                         f(5, 110101) * 2, f(2, 101) + f(5, 111201)):
                self.send(43, f(1, sid) + team, 5)
        stages = weekday_activity.weekday_catalog()['stages']
        self.assertEqual(len(stages), 182)
        # Isolate each row from the other stages sharing its activity limit.
        seed = self.path.read_bytes()
        for sid in stages:
            with self.subTest(stage=sid):
                self.path.write_bytes(seed)
                entry = self.send(43, f(1, int(sid)) + f(5, 110101))
                self.assertEqual(self.save.data['stage_runtime']['active']['avatar_ids'], [])
                self.assertFalse(dispatch_jobs.team(self.save.data, [101]))
                self.send(45, report(entry))
                self.assertEqual(self.stage(int(sid))['progress'], stages[sid]['maxProgress'])

    def test_shared_last_attempt_and_awake_exclusion(self):
        presets_gm.apply_full_preset(self.save)
        state = self.save.reload()
        battle_stage.gm_unlock_all_story(state)
        self.assertFalse(dispatch_jobs.team(state, [201, 211, 102]))
        row = next(r for r in state['stages'] if r['id'] == 20104)
        row['enter_times'] = 2
        battle_stage.rollover_attempts(state, entering=True)
        self.save.commit()
        entry = self.begin(20104)
        sweep = f(1, 1) + b''.join(f(2, i) for i in (201, 301, 102))
        before = self.path.read_bytes()
        self.send(1205, sweep, 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(dispatch_jobs.team(self.restart(), [101, 102, 103]))
        self.send(45, report(entry))
        self.assertEqual(self.stage(20104)['enter_times'], 3)
        self.begin(20104, expected=7)
        # Legacy overlap, already charged for a sweep while a fight was pending.
        self.stage(20104)['enter_times'] = 2
        self.save.commit()
        entry = self.begin(20104)
        self.stage(20104)['enter_times'] = 3
        self.save.commit()
        before = self.path.read_bytes()
        self.send(45, report(entry), 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.send(45, report(entry, status=2))
        self.assertEqual(self.stage(20104)['enter_times'], 3)

    def test_interrupted_battle_login_resume_and_fresh_choice(self):
        self.save.data['main']['hcoin'] = 500
        self.save.commit()
        entry = self.begin(10101)
        self.send(106, fields(0))
        self.send(106, fields(0))
        balance = self.restart()['main']['hcoin']
        self.begin(10102, expected=1)
        self.ctx.register_session('first', None, None, None, 1)
        self.assertEqual(self.begin(10101), entry)
        self.ctx.register_session('second', None, None, None, 1)
        self.begin(10102, expected=1)
        self.assertEqual(self.send(106, fields(1))[2], [2])
        self.assertEqual(self.save.reload()['main']['hcoin'], balance)
        self.ctx.unregister_session('first')
        self.ctx.unregister_session('second')
        self.ctx.register_session('new', None, None, None, 1)
        self.begin(9999999, expected=2)
        self.assertEqual(self.begin(10102)[2], [10102])
        self.send(45, report(entry), 2)
        self.assertEqual(self.restart()['main']['hcoin'], balance)

    def test_live_boss_schedule_info_and_rank_ignore_archived_totals(self):
        state = self.save.reload()
        rt, _, status = exboss._ensure_runtime(state)
        self.assertEqual(status, 'ok')
        rt['enter_times'] = 1
        self.save.commit()
        rank = fields(rt['rank_id'])
        expected = [self.query(608), self.query(610), self.query(627, rank)]
        state = self.save.reload()
        state['local_snapshots'] = {
            'ex_boss_schedule': dict(begin_time=10, end_time=20, min_level=38, image_path=''),
            'ex_boss_info': dict(boss_info=dict(enter_times=2, schedule_id=1, rank_id=1)),
        }
        self.save.commit()
        self.restart()
        before = self.path.read_bytes()
        self.assertEqual([self.query(608), self.query(610), self.query(627, rank)], expected)
        self.assertEqual(decode(expected[1][2][0])[1], [1])
        self.assertEqual(self.path.read_bytes(), before)

    def test_legacy_weekday_refund_partial_stack_restart_and_retry(self):
        state = self.save.data
        state.update(materials=[dict(id=7034, num=25)], weekday_return_coin=10, gm_weekday_all_open=True)
        self.save.commit()
        self.assertEqual(self.send(1219)[2], [5])
        state = self.restart()
        presets_gm._validate_state(state)
        self.assertEqual((state['materials'][0]['num'], state['weekday_return_coin']), (30, 5))
        before = self.path.read_bytes()
        self.send(1219, expected=2)
        self.assertEqual(self.path.read_bytes(), before)
        self.send(259, fields(1301))
        self.assertEqual(self.send(1219)[2], [5])
        self.assertEqual(self.restart()['weekday_return_coin'], 0)
        self.send(1219, expected=2)

    def test_wire_zero_material_pushes_and_current_weekday_data(self):
        from test_home_wire import frame29, live_client, recv_packet
        state = self.save.data
        state.update(materials=[dict(id=7034, num=5), dict(id=110000, num=1)], gm_weekday_all_open=True)
        state.setdefault('local_snapshots', {})['weekday_activities'] = [
            dict(activity_id=1001, enter_times=2, begin_time=1, end_time=2, stage_id_list=[101101])]
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            def receive(cmd):
                packet = recv_packet(client)
                self.assertEqual(packet['header']['cmd'], cmd)
                result = decode(bytes.fromhex(packet['body_hex']))
                self.assertEqual(result[1], [0])
                return result

            for cmd, value, mid, followup in ((259, 1301, 7034, 126), (683, 110101, 110000, 686)):
                client.sendall(frame29.pack(cmd, fields(value)))
                receive(cmd + 1)
                materials = {m[1][0]: m[2][0] for m in map(decode, receive(27)[4])}
                self.assertEqual(materials[mid], 0)
                update = receive(followup)
                if followup == 126:
                    rows = {r[1][0]: r for r in map(decode, update[2])}
                    self.assertEqual(rows[1301][7], [1])
                else:
                    self.assertEqual(decode(update[2][0])[1], [110101])

    def test_training_room_and_stage_cannot_replace_each_other(self):
        from modules29 import battle_lab29 as lab
        self.catalog.update(battle_lab_stage_id=lab.STAGE_ID, battle_lab_mailbox=self.path.parent / 'mailbox')
        lab.gm_command(self.save.data, self.catalog, 'battle_open', {})
        self.save.commit()
        original = self.begin(lab.STAGE_ID)
        self.restart()
        self.begin(10101, expected=1)
        self.assertEqual(self.begin(lab.STAGE_ID), original)
        self.assertFalse(dispatch_jobs.team(self.save.data, [101]))
        self.send(45, report(original, status=2))
        regular = self.begin(10101)
        self.begin(lab.STAGE_ID, expected=1)
        self.assertEqual(self.begin(10101), regular)
        self.send(45, report(regular, status=2))

    def test_sweep_reserves_stamina_until_active_stage_ends(self):
        presets_gm.apply_full_preset(self.save)
        state = self.save.reload()
        battle_stage.gm_unlock_all_story(state)
        cost = battle_stage.stage_config(20104)['staminaCost']
        state['main']['stamina'] = cost
        self.save.commit()
        entry = self.begin(20104)
        sweep = f(1, 1) + b''.join(f(2, i) for i in (201, 301, 102))
        self.send(1205, sweep, 1)
        self.assertEqual(self.stage(20104).get('enter_times', 0), 0)
        self.save.data['main']['stamina'] = cost * 2
        self.save.commit()
        self.send(1205, sweep)
        self.assertEqual(self.restart()['main']['stamina'], cost)
        self.send(45, report(entry))
        self.assertEqual(self.stage(20104)['enter_times'], 2)
        self.assertEqual(self.save.data['main']['stamina'], 0)
