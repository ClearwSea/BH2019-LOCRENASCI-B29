"""Regression coverage for the R128 early-account client traces."""
import json
import unittest
from urllib.parse import quote, unquote

import test_story_missions as story
from test_growth import equipment
from test_home_wire import live_client
from test_server29 import recv_packet
import frame29
import game29
from modules29 import core_login, onboarding, story_missions, unity_cache


class UnityDisplayCache(unittest.TestCase):
    def setUp(self):
        self.receipt = dict(type='MAIL_INNER', id=12, time='2026-12-20T15:42:02.0000000+08:00')
        self.other = dict(type='MAIL_OTHER', id=12)
        self.player = dict(_allMailSet=[self.receipt, self.other, self.receipt],
                           _readMailIdList=[self.receipt], _lastChapterID=2,
                           _lastMainStoryCameraPosDict=[{'Key': {'Key': 2, 'Value': 'Normal'}, 'Value': -4.1}],
                           _needPlayLevelAnimationSet=[10116], _isShowedBirthdayDialog=True)
        compact = json.dumps(self.player, separators=(',', ':'))
        self.raw = quote(compact[:-1] + ',"other":"字+%","speed":1.230000}', safe='')
        self.row = dict(type=1, id=12, story_mid=95349, claimed=False)
        self.state = dict(mail_list=[self.row])

    def test_false_receipts_removed_without_changing_other_bytes(self):
        result = unity_cache.reconcile(self.raw, self.state, False)
        actual = json.loads(unquote(result))
        self.assertEqual(actual['_readMailIdList'], [])
        self.assertEqual(actual['_allMailSet'], [self.other])
        self.assertEqual(actual['_lastMainStoryCameraPosDict'], self.player['_lastMainStoryCameraPosDict'])
        self.assertTrue(unquote(result).endswith('"other":"字+%","speed":1.230000}'))
        self.assertEqual(unity_cache.reconcile(result, self.state, False), result)
        self.assertFalse(self.row['claimed'])

    def test_first_map_camera_only_for_unplayed_normal_chapters_on_wide_devices(self):
        key = unity_cache.CAMERA
        def synced(raw, clears, changed=False):
            state = {'stages': [{'id': sid, 'progress': 1} for sid in clears]}
            return unity_cache.reconcile(raw, state, changed, wide=True)

        for initial in ('', '%7B%7D', quote('{"' + key + '":{}}', safe=''),
                        quote('{"other":7,"' + key + '":[]}', safe='')):
            first = synced(initial, [])
            parsed = json.loads(unquote(first))
            self.assertEqual([r['Key']['Key'] for r in parsed[key]], [1, 2])
            self.assertEqual(synced(first, []), first)
            second = synced(first, [10101])
            self.assertEqual([r['Key']['Key'] for r in json.loads(unquote(second))[key]], [2])
            self.assertEqual(json.loads(unquote(synced(second, [10101, 10201])))[key], [])
            if not initial:
                self.assertTrue(parsed['_isShowedBirthdayDialog'])
        self.assertEqual(unity_cache.reconcile('%7B%7D', {}, False), '%7B%7D')
        retained = json.loads(unquote(synced(self.raw, [10101])))[key]
        self.assertEqual(retained, self.player[key])
        self.assertNotEqual(json.loads(unquote(synced(self.raw, [10101], True)))[key], retained)

    def test_paid_mail_unchanged_on_restart_and_camera_is_scoped(self):
        self.state['mission_claims'] = [95349]
        self.assertEqual(unity_cache.reconcile(self.raw, self.state, False), self.raw)
        self.state['mission_claims'] = []
        self.row['claimed'] = True
        self.assertEqual(unity_cache.reconcile(self.raw, self.state, False), self.raw)
        switched = json.loads(unquote(unity_cache.reconcile(self.raw, {}, True)))
        self.assertEqual(switched['_lastMainStoryCameraPosDict'], [])
        self.assertEqual(switched['_needPlayLevelAnimationSet'], [])
        self.assertEqual(switched['_readMailIdList'], [])
        self.assertTrue(switched['_isShowedBirthdayDialog'])
        self.assertEqual(switched['_lastChapterID'], 2)
        for blank in ('', '%7B%7D', '%5B%5D'):
            self.assertEqual(unity_cache.reconcile(blank, {}, True), blank)

    def test_story_shortcut_does_not_cross_starter_saves(self):
        keys = ('_lastChapterID', '_lastActID', '_lastWorldMapFeatureSelectedContentID')
        source = dict(zip(keys, (2, 201, 2)))
        source['_lastWorldMapFeatureType'] = 'GENERAL_ACTIVITY_MAIN_STORY'

        def location(level, won, player=source, switched=True):
            state = dict(main=dict(level=level), stages=[dict(id=i, progress=1) for i in won])
            raw = quote(json.dumps(player, separators=(',', ':')), safe='')
            changed = json.loads(unquote(unity_cache.reconcile(raw, state, switched, wide=True)))
            return tuple(changed[k] for k in keys)

        self.assertEqual(location(1, []), (1, 101, 1))
        self.assertEqual(location(5, range(10101, 10105)), (1, 101, 1))
        self.assertEqual(location(1, [], switched=False), (2, 201, 2))
        other = dict(source, _lastWorldMapFeatureType='OTHER')
        self.assertEqual(location(1, [], other), (2, 201, 2))
        first = dict(source, **dict(zip(keys, (1, 101, 1))))
        self.assertEqual(location(7, range(10101, 10116), first), (2, 201, 2))
        self.assertEqual(location(11, [10115, 10201, 10202, 10203], first), (2, 201, 2))
        self.assertEqual(location(35, [10115, 10301], first), (1, 101, 1))


class EarlyProgression(unittest.TestCase):
    setUp = story.StoryMissionsTests.setUp
    complete_stage = story.StoryMissionsTests.complete_stage

    def test_same_key_rollback_parks_only_unpaid_unity_receipts(self):
        external = self.path.parent / 'app'
        path = self.path.parent / 'save' / 'account.json'
        save = game29.Save(path)
        self.assertTrue(game29.switch_mail_cache(save, external))
        save.data['mail_list'] = [dict(type=1, id=i, claimed=i == 3) for i in (3, 12)]
        save.commit()
        raw = path.read_bytes()
        active = external / 'mail_backup/1'
        active.mkdir(parents=True)
        names = ['MAIL_INNER_3_20261220_154159', 'MAIL_INNER_12_20261220_154202',
                 'MAIL_OTHER_12_20261220_154202', 'unknown']
        for name in names:
            (active / name).write_bytes(b'receipt')
        for _ in range(2):
            self.assertFalse(game29.switch_mail_cache(game29.Save(path), external))
            self.assertEqual({p.name for p in active.iterdir()}, set(names) - {names[1]})
            self.assertEqual(path.read_bytes(), raw)
        archived, = (external / 'mail_archives/1').glob('stale-*/*')
        self.assertEqual((archived.name, archived.read_bytes()), (names[1], b'receipt'))

    def test_supply_ticket_waits_for_level_then_pays_once_after_missed_step(self):
        for sid in range(10101, 10110):
            self.complete_stage(sid)
        self.save.finish_local_cg([1061], False)
        before = self.save.reload()
        self.assertLess(before['main']['level'], 7)
        self.assertFalse(onboarding.eligible(before, 1061))
        def cards(s):
            return sum(r['num'] for r in s['materials'] if r['id'] == 1101)
        initial = cards(before)
        for sid in range(10110, 10116):
            self.complete_stage(sid)
        for _ in range(2):
            self.save = game29.Save(self.path)
            core_login.main_data(self.save, b'', self.c)
            state = self.save.reload()
            self.assertEqual(state['guide_reward_claimed'].count(1061), 1)
            self.assertEqual(cards(state), initial + 1)
            self.assertNotIn(1074, state['finished_guides'])

    def test_evolution_replaces_cached_form_before_avatar(self):
        state = self.save.reload()
        state['main']['scoin'] = 10000
        state['materials'] = [dict(id=3000, num=6), dict(id=4005, num=2)]
        self.save.commit()
        with live_client(self.path.parent, self.path) as sock:
            def receive(cmd):
                packet = recv_packet(sock)
                self.assertEqual(packet['header']['cmd'], cmd)
                return self.c.decode(bytes.fromhex(packet['body_hex']))

            for kind, uid, form, slot in ((3, 1, 20002, 6), (4, 2, 30002, 7)):
                with self.subTest(kind=kind):
                    power = frame29.pack(31, equipment(kind, uid, 3000, 1))
                    sock.sendall(power)
                    for cmd in (11, 25, 27, 32):
                        self.assertEqual(receive(cmd)[1], [0])
                    request = frame29.pack(37, equipment(kind, uid, 4005, 1))
                    sock.sendall(request)
                    self.assertEqual(receive(28), {kind - 2: [uid]})
                    self.assertEqual(receive(11)[1], [0])
                    item, = map(self.c.decode, receive(27)[kind - 1])
                    self.assertEqual((item[1], item[2], item[3]), ([uid], [form], [1]))
                    avatar, = map(self.c.decode, receive(25)[2])
                    self.assertEqual(avatar[slot], [uid])
                    response = receive(38)
                    self.assertEqual(self.c.decode(response[2][0]), {1: [kind], 2: [uid]})
                    before = self.path.read_bytes()
                    sock.sendall(request)
                    self.assertEqual(receive(38)[1], [1])
                    self.assertEqual(self.path.read_bytes(), before)
                    sock.sendall(power)
                    receive(11)
                    receive(25)
                    item, = map(self.c.decode, receive(27)[kind - 1])
                    self.assertEqual(item[2], [form])
                    self.assertGreater(item[3][0], 5)
                    self.assertEqual(receive(32)[1], [0])
        state = game29.Save(self.path).data
        self.assertEqual(state['weapons'][0]['id'], 20002)
        self.assertEqual(state['stigmata'][0]['id'], 30002)

    def test_old_premature_guide_rearms_once_and_level_gate_is_preserved(self):
        for sid in range(10101, 10116):
            self.complete_stage(sid)
        self.save.finish_local_cg([1060, 1074], False)
        core_login.main_data(self.save, b'', self.c)
        state = self.save.reload()
        self.assertEqual(state['main']['level'], 7)
        self.assertEqual(state['finished_guides'], [1060])
        self.assertFalse(onboarding.owns(state, 301))
        self.assertEqual(story_missions.visible(state)[0][10010], (3, 1))
        for sid in (10201, 10202, 10203):
            self.complete_stage(sid)
            state = self.save.reload()
            self.assertEqual(onboarding.owns(state, 301), state['main']['level'] >= 9)
        self.assertFalse(onboarding.team_prompt_unavailable(state))
        self.save.finish_local_cg([1074], False)
        for _ in range(2):
            core_login.main_data(self.save, b'', self.c)
        self.assertEqual(self.save.reload()['finished_guides'].count(1074), 1)

    def test_no_third_slot_or_full_inventory_never_marks_completion(self):
        state = self.save.reload()
        state['main'].pop('auto_equipment_limit', None)
        state['main'].update(level=9, equipment_size_limit=2)
        state['stages'] = [dict(id=10105, progress=1, is_done=True)]
        self.save.commit()

        def prompt_hidden():
            core_login.main_data(self.save, b'', self.c)
            wire = core_login.guides(self.save, b'', self.c)[1]
            self.assertNotIn(1074, self.save.reload()['finished_guides'])
            return 1074 in self.c.decode(wire)[2]

        self.assertTrue(prompt_hidden())
        self.save.data['main']['equipment_size_limit'] = 4
        self.save.commit()
        self.assertFalse(prompt_hidden())
        self.save.data['teams'] = [dict(stage_type=1, avatar_ids=[101, 201, 301])]
        self.save.commit()
        self.assertTrue(prompt_hidden())

    def test_bulk_skip_does_not_reopen_prompts(self):
        from save29 import GUIDE_IDS
        state = self.save.reload()
        state['finished_guides'] = sorted(GUIDE_IDS)
        state['stages'] = [dict(id=10109, progress=1, is_done=True)]
        self.assertFalse(onboarding.repair_guides(state, self.c))
        self.assertIn(1074, state['finished_guides'])
