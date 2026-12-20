"""R137. JP 2.9 requests observed during the R136 out-of-battle checks."""
from copy import deepcopy
from unittest.mock import patch

from modules29 import extra_story, presets_gm, core_login, gm_api29 as gm
from test_battle132 import CampaignCase, c, decode, f, fields


class Chronicle137(CampaignCase):
    def test_released_chapter_uses_only_eligible_difficulty_without_rebinding(self):
        cat = extra_story.extra_catalog()
        for line in cat['lines']:
            lid, cid = line['lineId'], line['challengeChapterId']
            with self.subTest(line=lid):
                state = self.save.reload()
                extra_story.gm_unlock_extra_line(state)
                extra_story.gm_reset_extra_challenge(state, lid)
                self.save.commit()
                state = self.restart()
                before = self.path.read_bytes()
                stage_ids = {row['levelId'] for row in cat['stages'].values() if row['chapterId'] == cid}
                self.assertEqual(self.query(602, fields(cid)), {1: [0], 2: [1], 3: [0], 5: [cid]})
                self.assertEqual(len(stage_ids & extra_story.eligible_stage_ids(state)), 1)
                self.assertFalse(stage_ids & {s['id'] for s in state['stages']})
                self.assertEqual(state['extra_story_challenge_runtime'][str(cid)],
                                 {'choose_difficulty': 0, 'is_can_reset': False, 'areas': {}})
                self.assertEqual(self.path.read_bytes(), before)
                state['main']['level'] = line['challengeMinLv'] - 1
                self.assertFalse(stage_ids & extra_story.eligible_stage_ids(state))
                state['main']['level'] += 1
                self.assertIn(cid, [decode(row[1])[5][0] for row in extra_story.mode_updates(
                    state, c, state['main']['level'] - 1)])
                sid = next(r['levelId'] for r in cat['stages'].values()
                           if r['lineId'] == lid and not r['isChallenge'])
                state['stages'] = [r for r in state['stages'] if r['id'] != sid]
                self.assertFalse(stage_ids & extra_story.eligible_stage_ids(state))

    def test_jp_reward_codes_no_duplicate_grant(self):
        state = self.save.reload()
        extra_story.gm_unlock_extra_line(state)
        state['extra_story_state']['taken_reward_line_ids'] = []
        self.save.commit()
        for lid in range(1, 7):
            self.assertTrue(self.send(936, fields(lid))[3][0])
            self.restart()
            before = self.path.read_bytes()
            self.assertEqual(self.send(936, fields(lid), 3), {1: [3], 2: [lid]})
            self.assertNotIn(3, self.send(936, fields(lid) * 2, 1))
            self.assertEqual(self.path.read_bytes(), before)


class Card137(CampaignCase):
    def setUp(self):
        super().setUp()
        presets_gm.apply_full_preset(self.save)
        state = self.save.reload()
        state['player_card'] = dict(avatar_ids=[101, 0, 0], medal_ids=[0, 0, 0])
        state['medals'] = [101028]
        self.uid = state['uid']
        self.save.commit()

    def test_native_slots_live_preview_detail_clear_and_restart(self):
        for wire in ('08011205080110c901', '08011205080210ad02', '08021206080010a49506'):
            body = bytes.fromhex(wire)
            self.assertEqual(self.send(582, body)[3], decode(body)[2])
        state = self.restart()
        own = self.query(580)
        self.assertEqual(own[3], [101, 201, 301])
        self.assertEqual(own[4], [101028, 0, 0])
        preview = self.send(590, fields(self.uid))
        self.assertEqual(preview[4], self.send(72, fields(self.uid))[2])
        detail = decode(preview[4][0])
        self.assertEqual(detail[2], [state['main']['nickname'].encode()])
        self.assertEqual(detail[3], [state['main']['level']])
        card = decode(preview[3][0])
        self.assertEqual(card[1], [self.uid])
        self.assertEqual(decode(card[3][0]), {1: [0], 2: [101028]})
        for i, data in enumerate(card[2]):
            self.assertEqual(decode(data)[1], [i])
            avatar = decode(decode(data)[2][0])
            av = next(a for a in state['avatars'] if a['id'] == own[3][i])
            self.assertEqual(avatar[1], [av['id']])
            self.assertEqual(avatar[3], [av['level']])
            self.assertEqual(decode(avatar[4][0])[3], [av['weapon_unique_id']])
        self.send(582, bytes.fromhex('0802120408001000'))
        self.send(582, bytes.fromhex('0801120408011000'))
        self.restart()
        self.assertEqual(self.query(580)[3], [101, 0, 301])
        card = decode(self.send(590, fields(self.uid))[3][0])
        self.assertNotIn(3, card)
        self.assertEqual([decode(m)[1][0] for m in card[2]], [0, 2])

    def test_partial_swap_atomic_denials_and_expiry(self):
        self.send(582, fields(1, fields(1, 201)))
        self.send(582, fields(1, fields(0, 201)) + f(2, fields(1, 101)))
        self.assertEqual(self.query(580)[3], [201, 101, 0])
        before = self.path.read_bytes()
        for args in (fields(1, fields(0, 101)), fields(1, fields(3, 201)),
                     fields(1, fields(0, 0)) + f(2, fields(0, 101)), fields(1, fields(2, 999999)),
                     fields(2, fields(2, 101029)), fields(1, fields(0, 0)) + f(2, 101),
                     fields(1, fields(0)), fields(1, b''), fields(1), fields(1, b'\x08\x00\x10')):
            self.send(582, args, 1)
        self.send(590, fields(99999999), 1)
        self.assertEqual(self.path.read_bytes(), before)
        state = self.save.reload()
        state['abyss_medals'] = {'101030': 50}
        self.save.commit()
        with patch('modules29.social.time.time', return_value=49):
            self.send(582, fields(2, fields(2, 101030)))
        self.assertEqual(self.query(580)[4], [0, 0, 0])
        self.assertNotIn(3, decode(self.send(590, fields(self.uid))[3][0]))


class Trial137(CampaignCase):
    def test_bag_and_avatar_share_one_activation_without_recurring_prompt(self):
        state = self.save.reload()
        state['materials'] = [dict(id=110000, num=2), dict(id=110001, num=2)]
        state['local_snapshots']['trial_avatars'] = [dict(sample_id=111201, end_time=1800000100,
                                                        is_first_show=True)]
        self.save.commit()
        with patch('time.time', return_value=1800000000):
            self.assertEqual(self.send(251, fields(110000, 1)), {1: [0], 4: [110000], 5: [1]})
            self.assertEqual(decode(self.send(683, fields(110102))[2][0])[3], [1])
            self.restart()
            before = self.path.read_bytes()
            self.send(683, fields(110101), 2)
            self.send(251, fields(110001, 1), 11)
            self.send(251, fields(110000, 2), 16)
            self.send(251, fields(110000, 1, 2), 1)
            self.send(683, fields(110101, 1), 4)
            self.send(683, fields(120302), 4)
            self.assertEqual([decode(r)[3] for r in self.send(685)[2]], [[0]] * 3)
            self.assertEqual(self.path.read_bytes(), before)
        with patch('time.time', return_value=1800000000 + 7 * 86400):
            self.assertNotIn(2, self.send(685))
            self.send(683, fields(110101))
            self.send(251, fields(110001))
            self.assertEqual([m['num'] for m in self.restart()['materials']], [0, 0])
        with patch('time.time', return_value=1800000000 + 14 * 86400):
            self.send(683, fields(110101), 3)
            self.send(251, fields(110001), 2)

    def test_all_97_trial_materials_both_paths_days_levels_and_no_recruitment(self):
        from modules29 import battle_stage as battle, material_use
        cards = battle.TRIAL_CARDS
        mats = {i for i, r in material_use.RULES.items() if r['useType'] == 6}
        self.assertEqual(len(mats), 97)
        self.assertEqual(set(battle.TRIAL_SAMPLES), mats)
        state = self.save.reload()
        state['main']['level'] = 65
        state['materials'] = [dict(id=i, num=2) for i in sorted(mats)]
        avatars = deepcopy(state['avatars'])
        self.save.commit()
        now = 1800000000
        with patch('time.time', return_value=now):
            for mid in sorted(mats):
                self.send(251, fields(mid, 1))
            self.restart()
            snapshot = {decode(v)[1][0]: decode(v) for v in self.send(685)[2]}
            self.assertEqual(len(snapshot), 97)
            for mid, sample in battle.TRIAL_SAMPLES.items():
                self.assertEqual(snapshot[sample][2], [now + 86400 * cards[sample]['days']])
                self.assertEqual(battle.trial_suit(sample), cards[sample]['avatar'])
                self.assertEqual(cards[sample]['material'], mid)
                self.send(683, fields(sample), 2)
        with patch('time.time', return_value=now + 100 * 86400):
            for sample in cards:
                self.send(683, fields(sample))
            self.assertEqual(len(self.send(685)[2]), 97)
        state = self.restart()
        self.assertEqual(state['avatars'], avatars)
        self.assertEqual(sum(m['num'] for m in state['materials']), 0)
        mid = next(k for k in mats if material_use.RULES[k]['useMax'] == 65)
        state['main']['level'] = 66
        state['materials'] = [dict(id=mid, num=1)]
        self.save.commit()
        before = self.path.read_bytes()
        self.send(683, fields(battle.TRIAL_SAMPLES[mid]), 5)
        self.send(251, fields(mid), 12)
        self.assertEqual(self.path.read_bytes(), before)

    def test_bag_tcp_publishes_consumption_and_only_one_first_show(self):
        from test_home_wire import frame29, live_client, recv_packet
        state = self.save.reload()
        state['materials'] = [dict(id=110000, num=1)]
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            def receive(cmd):
                packet = recv_packet(client)
                self.assertEqual(packet['header']['cmd'], cmd)
                return decode(bytes.fromhex(packet['body_hex']))

            client.sendall(frame29.pack(251, fields(110000, 1)))
            receive(11)
            receive(25)
            entries = list(map(decode, receive(27)[4]))
            self.assertIn(([110000], [0]), [(m[1], m[2]) for m in entries])
            self.assertEqual(receive(252)[1], [0])
            active = decode(receive(686)[2][0])
            self.assertEqual((active[1], active[3]), ([110101], [1]))
            client.sendall(frame29.pack(685, b''))
            self.assertEqual(decode(receive(686)[2][0])[3], [0])


class Refresh137(CampaignCase):
    def test_challenge_gm_push_matches_reloaded_list_and_lock_snapshot(self):
        state = self.save.reload()
        extra_story.gm_unlock_extra_line(state)
        extra_story.gm_reset_extra_challenge(state, 4)
        self.save.commit()
        packets = []
        with patch.object(self.ctx, 'has_live_sessions', return_value=True), patch.object(
                self.ctx, 'push_live', side_effect=lambda batch: packets.extend(batch) or 1):
            self.assertEqual(gm._push_gm_live(self.ctx, 'gameplay', dict(
                option='extra_story_reset_challenge', value=4)), 1)
        self.assertEqual([p[0] for p in packets], [42, 232, 603])
        self.restart()
        self.assertEqual(decode(packets[2][1]), self.query(602, fields(108)))
        self.assertEqual(decode(packets[1][1]), self.query(231))
        self.assertEqual(packets[0], core_login.stage_data(self.save, fields(0), c))


class Period137(CampaignCase):
    def setUp(self):
        super().setUp()
        from modules29 import endless
        self.old = endless
        self.clock = self.enterContext(patch('time.time', return_value=1797796772))
        self.assertEqual(endless.status(self.save, b'', c, self.catalog)[2], 0)
        self.boundary = self.save.reload()['endless_runtime']['end']

    def read(self, client, cmd):
        from test_home_wire import recv_packet
        packet = recv_packet(client)
        self.assertEqual(packet['header']['cmd'], cmd)
        return decode(bytes.fromhex(packet['body_hex']))

    def modes(self, client, modes):
        data = self.read(client, 1265)
        self.assertEqual(data[1], [0])
        self.assertEqual([decode(entry)[1][0] for entry in data[2]], modes)

    def test_dirac_portraits_are_distinct_stable_and_period_scoped(self):
        from modules29 import abyss_rivals as rivals, ow_endless as sea

        def portraits(top=False):
            handler = sea.top_group if top else sea.data
            cmd, body, rc = handler(self.save, b'', c, self.catalog)
            self.assertEqual((cmd, rc), (1279 if top else 1252, 0))
            rsp = decode(body)
            brief = rsp[3 if top else 9]
            if not top:
                self.assertEqual(brief[0], self.old._encode_self_brief(self.save.data, c))
                brief = brief[1:]
            self.assertEqual(len(brief), rivals.BOT_COUNT)
            result = {}
            for row in map(decode, brief):
                uid, suit = row[1][0], row[4][0]
                self.assertEqual(row[5], [presets_gm.ROWS['AvatarData'][suit]['unlockStar']])
                result[uid] = (row[2][0], suit)
            self.assertEqual(set(result), set(range(rivals.FIRST_BOT_UID, rivals.FIRST_BOT_UID + rivals.BOT_COUNT)))
            self.assertEqual(len({suit for name, suit in result.values()}), rivals.BOT_COUNT)
            return result

        ordinary, top = portraits(), portraits(True)
        self.restart()
        self.clock.return_value += 10
        self.assertEqual(ordinary, portraits())
        self.assertEqual(top, portraits(True))
        self.clock.return_value = self.boundary
        following = portraits()
        self.assertNotEqual([r[1] for r in ordinary.values()], [r[1] for r in following.values()])

    def test_reserved_mismatch_advances_even_when_first_query_is_old_board(self):
        self.assertEqual(self.old.enter(self.save, 1, c, self.catalog)[2], 0)
        self.assertEqual(self.old.select_type(self.save, fields(2), c, self.catalog)[2], 0)
        self.clock.return_value = self.boundary
        self.assertEqual(self.old.enter(self.save, 1, c, self.catalog)[2], 3)
        state = self.restart()
        self.assertEqual(state['endless_runtime']['begin'], self.boundary)
        self.assertEqual(state['ow_endless_runtime']['begin'], self.boundary)
        self.assertEqual(state['endless_runtime']['current_mode'], 2)
        self.assertNotIn('reserved_mode', state['endless_runtime'])
        self.assertEqual(self.old.enter(self.save, 2, c, self.catalog)[2], 0)

    def test_first_stale_sea_read_does_not_lock_new_period(self):
        self.assertEqual(self.old.enter(self.save, 2, c, self.catalog)[2], 0)
        self.clock.return_value = self.boundary
        self.assertEqual(self.old.enter(self.save, 2, c, self.catalog)[2], 0)
        self.assertEqual(self.restart()['endless_runtime']['current_mode'], 0)
        self.assertEqual(self.old.enter(self.save, 1, c, self.catalog)[2], 0)
        self.assertEqual(self.restart()['endless_runtime']['current_mode'], 1)

    def test_live_heartbeat_before_board_reverse_preview_and_then_choice(self):
        from test_home_wire import frame29, live_client
        self.old.enter(self.save, 2, c, self.catalog)
        with live_client(self.path.parent, self.path) as client:
            client.sendall(frame29.pack(1251, b''))
            self.assertEqual(self.read(client, 1252)[1], [0])
            self.clock.return_value = self.boundary
            client.sendall(frame29.pack(1, b'') + frame29.pack(1251, b'') + frame29.pack(139, b''))
            self.read(client, 1)
            self.modes(client, [1, 2])
            self.assertEqual(self.read(client, 1252)[1], [0])
            self.assertEqual(self.read(client, 140)[1], [0])
            self.assertEqual(self.restart()['endless_runtime']['current_mode'], 0)
            client.sendall(frame29.pack(139, b''))
            self.modes(client, [1])
            self.assertEqual(self.read(client, 140)[1], [0])
            self.assertEqual(self.restart()['endless_runtime']['current_mode'], 1)

    def test_hot_reserved_board_without_heartbeat_refreshes_and_pays_once(self):
        from test_home_wire import frame29, live_client
        self.old.enter(self.save, 1, c, self.catalog)
        self.old.select_type(self.save, fields(2), c, self.catalog)
        state = self.save.reload()
        state['endless_runtime'].update(progress=2, max_progress=2)
        begin = state['endless_runtime']['begin']
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            self.clock.return_value = self.boundary
            client.sendall(frame29.pack(139, b''))
            self.modes(client, [2])
            for cmd in (11, 27, 550):
                self.assertEqual(self.read(client, cmd)[1], [0])
            self.assertEqual(self.read(client, 140)[1], [3])
            state = self.restart()
            self.assertEqual(state['abyss_paid_period'], begin)
            self.assertEqual(state['endless_runtime']['current_mode'], 2)
            client.sendall(frame29.pack(1264, b'') + frame29.pack(1251, b''))
            self.modes(client, [2])
            self.assertEqual(self.read(client, 1252)[1], [0])
            after = self.restart()
            self.assertEqual(after['materials'], state['materials'])
            for key in ('hcoin', 'scoin'):
                self.assertEqual(after['main'][key], state['main'][key])


class LiveReset137(CampaignCase):
    def test_full_challenge_reset_clears_all_cached_rows_only_in_gm_push(self):
        from test_gm_api29 import ASSETS
        import json
        self.ctx.gm_assets = tuple(json.loads((ASSETS / name).read_bytes())
                                   for name in ('prototype-data.json', 'story-data.json'))
        state = self.save.reload()
        extra_story.gm_unlock_extra_line(state)
        self.save.commit()
        batch = []
        with patch.object(self.ctx, 'has_live_sessions', return_value=True), patch.object(
                self.ctx, 'push_live', side_effect=lambda packets: batch.extend(packets) or 1):
            gm.command(self.ctx, dict(action='gameplay', option='extra_story_reset_challenge',
                                      value=4, effective_begin=0))
        self.assertEqual([p[0] for p in batch], [42, 232, 603])
        ids = set(range(214821, 214829))
        live = {decode(s)[1][0]: decode(s) for s in decode(batch[0][1])[2]}
        self.assertTrue(ids <= live.keys())
        for sid in ids:
            self.assertEqual(live[sid], {1: [sid], 2: [0], 3: [0], 4: [0], 16: [0]})
        self.assertEqual(live[214801][16], [1])
        self.assertEqual(decode(batch[2][1]), {1: [0], 2: [1], 3: [0], 5: [108]})
        state = self.restart()
        self.assertFalse(ids.intersection(r['id'] for r in state['stages']))
        self.assertEqual(ids & extra_story.eligible_stage_ids(state), {214821})
        self.assertEqual(self.send(604, fields(999, 1), 3)[2], [999])


class Profile137(CampaignCase):
    def test_display_settings_and_offline_mentor_query(self):
        from modules29 import router, init_compat

        def settings():
            cmd, payload, rc = init_compat.dispatch(1775, self.save, fields(3), c, self.fail, self.catalog)
            self.assertEqual((cmd, rc), (1777, 1))
            return decode(payload)[4]

        uid = self.save.data['uid']
        before = self.path.read_bytes()
        self.assertEqual(self.query(764, fields(uid)), {1: [0], 2: [uid], 3: [b'']})
        self.query(764, fields(9999999), 8)
        self.query(1778, fields(9999999, 3), 2)
        self.query(1778, fields(uid, 3) + f(2, 3), 2)
        self.assertEqual(self.query(1778, fields(uid, 3), 1)[5],
                         [fields(2, 1), fields(3, 1)])
        update = router.NOTIFICATIONS[1776]
        for bad in (fields(3), fields(3, None, fields(2, 0)), fields(3, None, fields(3, 4)),
                    fields(3, None, fields(2, 3)) + f(3, fields(2, 1)), fields(3, None, b'\x08')):
            self.assertFalse(update(self.save, bad, c, self.catalog))
        self.assertEqual(self.path.read_bytes(), before)
        body = bytes.fromhex('08031a04080210031a04080310021a0408041001')
        self.assertTrue(update(self.save, body, c, self.catalog))
        self.restart()
        self.assertEqual(len(self.save.reload()['client_settings']['sns_show_priviledge_list']), 3)
        self.assertEqual(settings(), decode(body)[3][:2])
        self.assertEqual(self.query(1778, fields(uid, 3), 1)[5], decode(body)[3][:2])
        self.assertNotEqual(self.query(1778, fields(21001, 3), 1)[5], decode(body)[3][:2])
        self.assertTrue(update(self.save, fields(3, None, fields(2, 1)), c, self.catalog))
        self.assertEqual(settings(), [fields(2, 1), fields(3, 2)])

    def test_records_and_collection_are_read_only(self):
        state = self.save.reload()
        uid = state['uid']
        state['medals'] = [101028]
        state['wiki_cg_count'] = 3
        state['endless_runtime'] = dict(begin=1700000000, end=1800000000, current_mode=1,
                                       group=31, progress=1, max_progress=2)
        state['exboss_runtime'] = dict(begin=1700000000, end=1800000000, rank_id=1,
                                       bosses={'3': dict(boss_id=3, score=101)})
        self.save.commit()
        before = self.path.read_bytes()
        with patch('time.time', return_value=1750000000):
            record = self.query(1771, fields(2, uid), 1)
            self.assertEqual(decode(record[4][0])[1], [31])
            self.assertEqual(decode(record[5][0])[2], [101])
            wiki = self.query(1771, fields(3, uid), 1)
            counts = {decode(x)[1][0]: decode(x)[2][0] for x in wiki[6]}
            self.assertEqual((counts[5], counts[6]), (3, 1))
            scores = {decode(x)[1][0]: decode(x)[3][0] for x in wiki[6]}
            self.assertEqual(scores[1], sum(counts[i] for i in (2, 3, 4, 5, 6, 8)))
            self.assertEqual(scores[10], 0)
            self.assertEqual(decode(self.send(590, fields(uid))[4][0])[37], [scores[1]])
            self.query(1771, fields(3, 21001, 1), 2)
            self.query(1771, fields(2, uid) + f(2, uid), 2)
            other = self.query(764, fields(uid) + f(1, 21001))
            self.assertEqual(other[3], [b'', b''])
        self.assertEqual(self.path.read_bytes(), before)
