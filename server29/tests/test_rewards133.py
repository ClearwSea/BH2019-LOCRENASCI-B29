"""Legacy receipts, reward capacity, card ownership and business-day behavior."""
from datetime import timedelta
from unittest.mock import patch

from game29 import CODEC as c, decode
from modules29 import core_login, daily, init_compat, missions_mail, onboarding, presets_gm, shop29
from test_battle132 import CampaignCase, f, fields


def key(ident):
    return f(1, fields(ident, 1))


def letter(ident, amount):
    return dict(id=ident, type=1, time=1, claimed=False, title="test", content="test",
                sender="test", reward=dict(scoin=amount))


class Rewards133(CampaignCase):
    def test_cached_and_conflicting_mail_do_not_block_other_keys(self):
        state = self.save.reload()
        state["mail_list"] = [
            letter(1, 5), letter(1, 5), letter(2, 7), letter(2, 9),
            dict(letter(3, 100), expire_time=1), letter(4, 13),
        ]
        coins = state["main"]["scoin"]
        self.save.commit()
        visible = self.send(84)[2]
        self.assertEqual([decode(r)[1][0] for r in visible], [1, 4])
        result = self.send(86, key(1) + key(2) + key(3) + key(4))
        self.assertEqual([decode(r)[1][0] for r in result[2]], [1, 4])
        after = self.restart()
        self.assertEqual(after["main"]["scoin"], coins + 18)
        self.assertEqual([r["claimed"] for r in after["mail_list"]],
                         [True, True, False, False, False, True])
        self.send(86, key(1), 1)
        self.send(86, key(2), 1)
        self.assertNotIn(2, self.send(84))

    def test_gm_dress_mail_preflight_and_actual_receipt(self):
        def send_dress(ident):
            item = dict(kind="dress", id=ident, count=1)
            return missions_mail.add_mail(self.save, dict(title="test", sender="test",
                                          content="test", reward={"items": [item]}))
        with self.assertRaises(ValueError):
            send_dress(99999999)
        mailed = send_dress(50019)
        self.restart()
        self.send(86, key(mailed["id"]))
        self.send(86, key(mailed["id"]), 1)
        self.assertEqual(self.restart()["avatars"][0]["dress_list"].count(50019), 1)

    def test_pending_larger_than_uint32_keeps_exact_debt(self):
        maximum = 0xffffffff
        state = self.save.reload()
        caps = dict(scoin=100_000_000, hcoin=maximum, stamina=maximum,
                    friends_point=maximum, skill_point=maximum)
        state["main"].update(caps)
        state["mission_pending"] = {k: maximum for k in caps}
        daily.apply_timed_reward(state, {k: 10 for k in caps}, self.catalog, c)
        self.save.commit()
        self.restart()
        self.assertEqual(core_login.main_data(self.save, b"", c)[2], 0)
        state = self.save.reload()
        self.assertEqual(state["mission_pending"], {k: maximum + 10 for k in caps})
        for name in caps:
            state["main"][name] -= 12
        self.save.commit()
        self.restart()
        for _ in range(2):
            self.assertEqual(core_login.main_data(self.save, b"", c)[2], 0)
            state = self.save.reload()
            self.assertEqual({k: state["main"][k] for k in caps}, caps)
            self.assertEqual(state["mission_pending"], {k: maximum - 2 for k in caps})
        with self.assertRaises(ValueError):
            missions_mail.grant_reward(state, {"scoin": maximum + 1}, self.catalog, c)

    def test_coupon_cannot_consume_full_price_twice(self):
        state = self.save.reload()
        state["materials"] = [dict(id=9001, num=1)]
        self.save.commit()
        before = self.path.read_bytes()
        for args in [(9001, 1), (9001, 1, 9001), (0, 1), (0, 0, 9001)]:
            self.send(203, fields(1, 800001, *args), shop29.RET_COUPON_ERROR)
            self.assertEqual(self.path.read_bytes(), before)
        self.send(203, fields(1, 800001))
        presets_gm._validate_state(self.restart())

    def test_real_medal_purchase_profile_and_expiration(self):
        state = self.save.reload()
        state["main"]["hcoin"] = 500
        self.save.commit()
        self.send(582, fields(2, 101028), 1)
        self.send(203, fields(7, 800599))
        self.send(582, fields(2, 101028))
        self.restart()
        self.assertEqual(self.query(580)[4], [101028, 0, 0])
        for args in [fields(2, 101028) + f(2, 101028), fields(1, 101) + f(2, 101),
                     fields(2, 101028) + f(2, 0) * 3, fields(8), fields(3)]:
            self.send(582, args, 1)
        self.send(582, fields(3, None, 7))
        self.assertEqual(self.query(580)[5], [7])
        state = self.save.reload()
        state["abyss_medals"] = {"101030": 1800000000}
        self.save.commit()
        with patch("modules29.social.time.time", return_value=1799999999):
            self.send(582, fields(2, 101030) + f(2, 101028))
            self.assertEqual(self.query(580)[4], [101030, 101028, 0])
        with patch("modules29.social.time.time", return_value=1800000000):
            self.assertEqual(self.query(580)[4], [0, 101028, 0])
            self.send(582, fields(2, 101030), 1)
        self.send(582, fields(2, 0))
        self.restart()
        self.assertEqual(self.query(580)[4], [0, 0, 0])

    def test_future_day_query_preserves_progress_and_claims(self):
        state = self.save.reload()
        tomorrow = daily.business_date() + timedelta(days=1)
        state["daily_runtime"] = {"day": tomorrow.isoformat(), "daily_points": 7,
                                  "progress": {"1": 1}, "claims": [1]}
        self.save.commit()
        self.assertEqual(self.send(112)[3], [7])
        state = self.restart()
        rt = daily.runtime(state)
        self.assertEqual((rt["day"], rt["claims"], rt["daily_points"]), (tomorrow.isoformat(), [1], 7))

    def test_guide_flag_set_is_not_a_bulk_skip_receipt(self):
        state = self.save.reload()
        state.update(stages=[dict(id=10109, progress=1, is_done=True)],
                     finished_guides=list(onboarding.GUIDES),
                     guide_reward_claimed=[i for i in onboarding.GUIDES if i != 1061])
        self.save.commit()
        for _ in range(2):
            self.restart()
            self.assertEqual(core_login.main_data(self.save, b"", c)[2], 0)
            self.assertEqual(self.save.reload()["guide_reward_claimed"].count(1061), 1)

    def test_bubble_only_selected_event_once_across_restart(self):
        req = fields(101, 1010101)
        with patch("modules29.avatar_equip.time.time", return_value=1800000000):
            self.send(915, fields(101, 0), 1)
            self.send(915, req, 1)
            self.send(913, req)
            self.send(915, req + f(2, 1010102), 1)
            with patch.object(self.save, "commit", side_effect=AssertionError("duplicate selection")):
                self.assertEqual(self.send(913, req)[2], [1010101])
            self.send(915, fields(101, 1010102), 1)
            self.send(915, req)
            self.restart()
            self.send(915, req, 1)
            self.assertEqual(self.send(913, req)[2], [0])
            avatar = self.save.reload()["avatars"][0]
            self.assertEqual(avatar["today_has_add_goodfeel"], 100)
        with patch("modules29.avatar_equip.time.time", return_value=1800086400):
            state = self.restart()
            self.assertEqual(state["avatars"][0]["today_has_add_goodfeel"], 0)
            self.assertEqual(state["avatars"][0]["touch_goodfeel"], 100)
            self.assertEqual(self.send(913, req)[2], [1010101])

    def test_single_read_for_equipment_and_teams_and_legacy_sns(self):
        state = self.save.reload()
        state["client_settings"]["sns_show_priviledge_list"] = [1, 2]
        self.save.commit()
        code, wire, rc = init_compat.settings(self.save, {1: [3]}, c, self.fail)
        self.assertEqual((code, rc), (1777, 1))
        self.assertNotIn(4, decode(wire))
        for handler in (core_login.equipment_data, core_login.teams):
            with patch.object(self.save, "reload", wraps=self.save.reload) as read:
                handler(self.save, fields(0, 0, 0), c)
                self.assertEqual(read.call_count, 1)
