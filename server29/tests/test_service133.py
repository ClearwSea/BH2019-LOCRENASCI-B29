"""R133 server-side interoperability, editor and write/notification recovery."""
from copy import deepcopy
import io
import json
from pathlib import Path
import threading
from unittest.mock import patch

import frame29
from game29 import CODEC as c, Save
from modules29 import battle_lab29 as lab, editor_api29, extra_story, gm_api29 as gm, presets_gm
from test_battle132 import CampaignCase, fields, report, f
from test_gm_api29 import ASSETS
from test_home_wire import live_client, recv_packet


class Service133(CampaignCase):
    def setUp(self):
        super().setUp()
        self.ctx.gm_assets = tuple(json.loads((ASSETS / name).read_bytes())
                                   for name in ("prototype-data.json", "story-data.json"))
        self.catalog.update(gm_prototype=self.ctx.gm_assets[0], battle_lab_stage_id=lab.STAGE_ID,
                            battle_lab_mailbox=self.path.parent / "mailbox")

    def editor(self):
        return editor_api29.EditorAPI(self.save, self.catalog, *self.ctx.gm_assets)

    def test_new_and_all_resets_share_profile_without_template_reports(self):
        def profile(state):
            return (state["main"], state["finished_guides"], state.get("client_reports"))

        fresh = profile(Save(self.path.parent / "new.json").data)
        self.assertEqual((fresh[0]["level"], fresh[0]["stamina"], fresh[0]["equipment_size_limit"]),
                         (1, 80, 500))
        self.assertEqual(fresh[1:], ([], []))
        for kind in ("starter", "starter_first_login"):
            self.assertEqual(profile(self.editor().dispatch("create", dict(uid=1, kind=kind))["account"]), fresh)
        for reset in (lambda: presets_gm.reset_account(self.save),
                      lambda: gm.legacy(self.ctx, "/gm/preset/reset", {}),
                      lambda: gm.command(self.ctx, dict(action="preset", kind="reset"))):
            presets_gm.apply_full_preset(self.save)
            self.assertEqual(self.save.data["client_reports"], [])
            reset()
            self.assertEqual(profile(self.restart()), fresh)

    def test_training_mailbox_failure_then_edit_and_finish(self):
        gm.command(self.ctx, {"action": "battle_open"})
        with patch.object(lab, "publish_settings", side_effect=OSError("test write failure")):
            self.begin(lab.STAGE_ID, expected=1)
        runtime = self.restart()["stage_runtime"]
        self.assertFalse(runtime.get("active"))
        self.assertIn("lab_pending", runtime)
        begin = self.begin(lab.STAGE_ID)
        gm.command(self.ctx, {"action": "resources", "field": "scoin", "value": 81})
        current = self.restart()
        self.assertEqual(current["main"]["scoin"], 81)
        editor = self.editor()
        account = editor.dispatch("load", {"id": "current"})["account"]
        editor.dispatch("save", {"account": account})
        editor.dispatch("import", {"account": current})
        for key, value in (("stage_id", 99999), ("avatar_ids", [101, 101]), ("revision", False)):
            broken = deepcopy(current)
            broken["stage_runtime"]["active"][key] = value
            with self.assertRaises(ValueError):
                editor.dispatch("import", {"account": broken})
        self.send(45, report(begin, f(2, 1), status=2), 2)
        self.send(45, report(begin, status=2))
        self.assertIsNone(self.restart()["stage_runtime"]["active"])

    def test_gm_rejects_ambiguous_resets_and_legacy_null_progress(self):
        for value in (None, False, True, "1"):
            with self.assertRaises(ValueError):
                gm.command(self.ctx, dict(action="gameplay", option="extra_story_reset_challenge",
                                          value=value, effective_begin=0))
        state = self.save.reload()
        state["extra_story_state"] = {"mission_progress": None}
        extra_story.gm_reset_extra_line(state)
        self.assertEqual(state["extra_story_state"]["mission_progress"], {})
        with self.assertRaises(ValueError):
            self.editor()._apply_one(state, dict(op="costume", equip=0, owned=True))

    def test_sync_failure_leaves_save_and_existing_tmp_intact(self):
        unrelated = self.path.with_suffix(".tmp")
        unrelated.write_bytes(b"other writer")
        before = self.path.read_bytes()
        for error in (patch("save29.os.fsync", side_effect=OSError("test sync failure")),
                      patch.object(Path, "replace", side_effect=OSError("test replace failure"))):
            candidate = deepcopy(self.save.reload())
            candidate["main"]["scoin"] += 1
            with error, self.assertRaises(OSError):
                presets_gm.replace_state(self.save, candidate)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(self.restart()["main"]["scoin"], candidate["main"]["scoin"] - 1)
            self.assertEqual(unrelated.read_bytes(), b"other writer")
            self.assertFalse(list(self.path.parent.glob(".*.tmp")))

    def test_editor_settles_before_cabin_changes(self):
        state = self.save.reload()
        state["island"] = {"collect_started_at": 1000, "cabin_levels": {"3": 2}}
        with patch("time.time", return_value=4600):
            self.editor()._apply_one(state, dict(op="cabin", cabin_type=3, level=15))
        self.assertEqual(state["island"]["collect_saved_units"], 290 * 3600)
        self.assertGreater(state["island"]["cabin_extends"]["3"], 1)

    def test_closed_trace_and_disconnected_peer_cannot_starve_later_clients(self):
        class Client:
            def __init__(self):
                self.seen = []
                self.lock = threading.Lock()

            def sendall(self, data):
                if not self.lock.locked():
                    raise AssertionError("missing connection lock")
                self.seen.append(next(frame29.parse(data))["header"]["cmd"])

        first, second, third = Client(), Client(), Client()
        closed = io.BytesIO()
        closed.close()
        for name, sock, trace in (("a", first, closed), ("b", second, None), ("c", third, io.BytesIO())):
            self.ctx.register_session(name, sock, sock.lock, trace, 190)
        with patch.object(second, "sendall", side_effect=OSError("disconnected")):
            self.assertEqual(gm._push_gm_live(self.ctx, "grant", {}), 2)
        self.assertEqual(first.seen, [11, 27, 25])
        self.assertEqual(third.seen, first.seen)
        self.assertNotIn("b", self.ctx._live_sessions)
        self.assertEqual(gm._push_gm_live(self.ctx, "preset", {}), 2)
        self.assertEqual(third.seen[3:], [11, 27, 25, 335, 122, 126, 48, 42, 128, 113, 85, 550, 581])

    def test_shop_medal_wire_and_profile_after_restart(self):
        state = self.save.reload()
        state["main"]["hcoin"] = 500
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            client.sendall(frame29.pack(203, fields(7, 800599)))
            packets = [recv_packet(client) for _ in range(5)]
            self.assertEqual([p["header"]["cmd"] for p in packets], [11, 25, 27, 550, 204])
            medals = c.decode(bytes.fromhex(packets[3]["body_hex"]))
            self.assertIn(101028, [c.decode(m)[1][0] for m in medals[2]])
            client.sendall(frame29.pack(582, fields(2, 101028)))
            self.assertEqual(recv_packet(client)["header"]["cmd"], 583)
        with live_client(self.path.parent, self.path) as client:
            client.sendall(frame29.pack(580, b""))
            card = recv_packet(client)
            self.assertEqual(card["header"]["cmd"], 581)
            self.assertEqual(c.decode(bytes.fromhex(card["body_hex"]))[4], [101028, 0, 0])

    def test_no_offline_side_effects_and_only_selected_ranking_is_pushed(self):
        from modules29 import endless

        before = self.path.read_bytes()
        for action in ('grant', 'gameplay'):
            self.assertEqual(gm._push_gm_live(self.ctx, action, {'option': 'temperature'}), 0)
        self.assertEqual(self.path.read_bytes(), before)
        captured = []
        for mode, ranking in ((1, 140), (2, 1252)):
            self.path.write_bytes(before)
            self.restart()
            self.assertEqual(endless.enter(self.save, mode, c, self.catalog)[2], 0)
            with patch.object(self.ctx, 'has_live_sessions', return_value=True), patch.object(
                    self.ctx, 'push_live', side_effect=lambda packets: captured.append([k for k, *_ in packets]) or 1):
                self.assertEqual(gm._push_gm_live(self.ctx, 'gameplay', {'option': 'temperature'}), 1)
                self.assertEqual(captured[-1], [1265, ranking])
                self.assertEqual(gm._push_gm_live(self.ctx, 'gameplay', {'option': 'endless_reselect'}), 1)
                self.assertEqual(captured[-1], [1265])

    def test_local_purchase_batch_holds_connection_lock(self):
        import game29 as game

        locks, checks = [], []
        register = game.Context.register_session
        pack = frame29.pack

        def observe_register(ctx, ident, sock, send_lock, *args):
            locks.append(send_lock)
            return register(ctx, ident, sock, send_lock, *args)

        def observe_packet(cmd, *args, **kwargs):
            if cmd in (83, 11, 198):
                checks.append((cmd, locks[-1].locked()))
            return pack(cmd, *args, **kwargs)

        with patch.object(game.Context, 'register_session', observe_register), patch.object(
                frame29, 'pack', observe_packet), live_client(self.path.parent, self.path) as client:
            client.sendall(pack(761, fields('local_hcoin_60')))
            packets = [recv_packet(client) for _ in range(3)]
            self.assertEqual([p['header']['cmd'] for p in packets], [83, 11, 198])
            self.assertEqual(checks, [(83, True), (11, True), (198, True)])
            self.assertEqual(c.decode(bytes.fromhex(packets[2]['body_hex']))[2], [60])
        self.assertEqual(len(self.restart()['recharge_runtime']['orders']), 1)

    def test_furniture_packet_contains_the_actual_new_depot_count(self):
        state = self.save.reload()
        state['main']['scoin'] = 500000
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            client.sendall(frame29.pack(203, fields(7, 800560)))
            packets = [recv_packet(client) for _ in range(5)]
            self.assertEqual([p['header']['cmd'] for p in packets], [11, 25, 27, 702, 204])
            dorm = c.decode(bytes.fromhex(packets[3]['body_hex']))
            stock = {c.decode(row)[1][0]: c.decode(row)[2][0] for row in dorm[5]}
            self.assertGreater(stock[140401], 0)
            self.assertEqual(self.restart()['dormitory']['depot']['140401'], stock[140401])
