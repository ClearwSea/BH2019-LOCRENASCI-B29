"""End-to-end tests for full Main Story (Ch.1~11, 628 stages) battle & companion protocols."""
import hashlib
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
import server29 as s
import frame29


class MainStoryTests(unittest.TestCase):
    def _start(self, root, save):
        http, tcp = s.start(root, save, 0, 0)
        threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (http, tcp)]
        for t in threads:
            t.start()
        return http, tcp, threads

    def _stop(self, servers):
        http, tcp, threads = servers
        for x in (http, tcp):
            x.shutdown()
            x.server_close()
        for t in threads:
            t.join()

    def _auth(self, tcp):
        conn = socket.create_connection(tcp.server_address, timeout=2)
        conn.settimeout(2)
        for packet in (CAPTURE.read_bytes()[:388], frame29.pack(6, b"")):
            conn.sendall(packet)
            recv_packet(conn)
        return conn

    def _req(self, conn, cmd, body=b""):
        conn.sendall(frame29.pack(cmd, body))
        pkt = recv_packet(conn)
        return pkt["header"]["cmd"], s.decode(bytes.fromhex(pkt["body_hex"]))

    def test_multi_chapter_normal_hard_trial_and_companions(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            save = root / "save.json"
            state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
            state["main"]["hcoin"] = 5000
            state["main"]["stamina"] = 500
            state["stages"] = [row for row in state["stages"] if row["id"] != 10102]
            state["stages"].extend(dict(id=i, progress=1) for i in (10205, 10206))
            save.write_text(json.dumps(state), encoding="utf8")

            servers = self._start(root, save)
            try:
                with self._auth(servers[1]) as conn:
                    # 1. Act difficulty list (556 -> 557)
                    cmd, rsp = self._req(conn, 556)
                    self.assertEqual((cmd, rsp[1]), (557, [0]))
                    self.assertGreaterEqual(len(rsp.get(2, [])), 140)

                    # 2. Normal stage in Ch.1 (10102) + InnerDataReport (131) + Settlement
                    begin = s.field(1, 10102) + s.field(2, 101)
                    cmd, rsp = self._req(conn, 43, begin)
                    self.assertEqual((cmd, rsp[1], rsp[2]), (44, [0], [10102]))
                    self.assertTrue(rsp.get(4))  # first-clear reward plan
                    key = rsp[6][0]

                    cmd, r132 = self._req(conn, 131, s.field(3, 5))
                    self.assertEqual((cmd, r132[1]), (132, [0]))

                    # Report first drop item in StageEndReqBody
                    first_drop = s.decode(rsp[4][0])
                    drop_wire = (
                        s.field(1, first_drop[1][0])
                        + s.field(2, first_drop[2][0])
                        + s.field(3, first_drop[3][0])
                    )
                    payload = (
                        s.field(1, 10102)
                        + s.field(2, 1)
                        + s.field(6, 0)
                        + s.field(6, 1)
                        + s.field(6, 2)
                        + s.field(7, drop_wire)
                    )
                    sign = hashlib.sha256(payload + key + b"A0SL8WDU2DS").hexdigest()
                    cmd, end_rsp = self._req(conn, 45, s.field(1, payload) + s.field(2, sign))
                    self.assertEqual((cmd, end_rsp[1], end_rsp[2]), (46, [0], [10102]))
                    self.assertEqual(len(end_rsp[6]), 3)
                    pushed = [recv_packet(conn) for _ in range(5)]
                    self.assertEqual([p["header"]["cmd"] for p in pushed], [11, 25, 27, 42, 557])
                    # Verify pushed 42 GetStageDataRsp contains 10102 with 3 stars [0, 1, 2]
                    st42 = s.decode(bytes.fromhex(pushed[3]["body_hex"]))
                    st_10102 = [s.decode(x) for x in st42.get(2, []) if s.decode(x).get(1) == [10102]]
                    self.assertEqual(st_10102[0].get(5), [0, 1, 2])
                    self.assertEqual(st_10102[0][16], [1])

                    # 3. Pure Trial-Avatar story stages across Ch.8 (10801), Ch.9 (10901), Ch.11 (11101)
                    for sid, tid in ((10801, 1201), (10901, 1315), (11101, 1398)):
                        b = s.field(1, sid) + s.field(5, tid)
                        cmd, br = self._req(conn, 43, b)
                        self.assertEqual((cmd, br[1], br[2]), (44, [0], [sid]))
                        k = br[6][0]
                        p = s.field(1, sid) + s.field(2, 1) + s.field(6, 0)
                        sg = hashlib.sha256(p + k + b"A0SL8WDU2DS").hexdigest()
                        cmd, er = self._req(conn, 45, s.field(1, p) + s.field(2, sg))
                        self.assertEqual((cmd, er[1], er[2]), (46, [0], [sid]))
                        self.assertEqual([recv_packet(conn)["header"]["cmd"] for _ in range(5)], [11, 25, 27, 42, 557])

                    # 4. Hard stage (20101) enter + ResetStageEnterTimesReq (108 -> 109)
                    b = s.field(1, 20101) + s.field(2, 101)
                    cmd, br = self._req(conn, 43, b)
                    self.assertEqual((cmd, br[1]), (44, [0]))
                    p = s.field(1, 20101) + s.field(2, 1)
                    sg = hashlib.sha256(p + br[6][0] + b"A0SL8WDU2DS").hexdigest()
                    cmd, er = self._req(conn, 45, s.field(1, p) + s.field(2, sg))
                    self.assertEqual((cmd, er[1]), (46, [0]))
                    self.assertEqual([recv_packet(conn)["header"]["cmd"] for _ in range(5)], [11, 25, 27, 42, 557])

                    cmd, rr = self._req(conn, 108, s.field(1, 20101))
                    self.assertEqual((cmd, rr[1]), (109, [0]))
                    # Drain 2 pushed sync packets (11 MainData, 42 StageData)
                    self.assertEqual(recv_packet(conn)["header"]["cmd"], 11)
                    self.assertEqual(recv_packet(conn)["header"]["cmd"], 42)

                    # 4b. GetLobbyStatReq (1502) is silently dropped to prevent MonoMPPanel.OnPacket NRE
                    conn.sendall(frame29.pack(1502, b""))

                    # 5. Companion protocols: 685 TrialAvatar, 683 ActivateTrial, 929/931 ClientData, 1883 FinishPlot
                    self.assertEqual(self._req(conn, 685)[0], 686)
                    self.assertEqual(self._req(conn, 683, s.field(1, 1))[0], 684)
                    self.assertEqual(self._req(conn, 929, s.field(1, 10901) + s.field(2, 109) + s.field(3, b"abc"))[0], 930)
                    cmd, ld = self._req(conn, 931, s.field(1, 109))
                    self.assertEqual((cmd, ld[1], ld[3]), (932, [0], [b"abc"]))
                    cmd, fp = self._req(conn, 1883, s.field(1, 1) + s.field(2, 10) + s.field(3, 999) + s.field(4, 1))
                    self.assertEqual((cmd, fp[1], fp[4]), (1884, [0], [999]))
            finally:
                self._stop(servers)

    def test_gm_unlock_all_backup_restore_guard_and_reset(self):
        from modules29 import battle_stage

        # 1. Partial save: unlock creates pre-unlock backup and full-stars all 628 stages + 147 act tiers
        state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
        # Simulate partial progress (only 1-1 cleared)
        state["stages"] = [
            {"id": 10101, "progress": 1, "is_done": True, "challenge_index_list": [0, 1]}
        ]
        state["finished_chapter_list"] = []
        state["stage_act_difficulty_list"] = []

        desc0 = battle_stage.gm_describe_story(state)
        self.assertFalse(desc0["all_cleared_full_stars"])
        self.assertFalse(desc0["has_backup"])
        self.assertEqual(desc0["cleared_stages"], 1)
        self.assertEqual(desc0["earned_stars"], 2)
        self.assertEqual(len(desc0["chapters"]), 11)

        # 1b. Unlock up to Chapter 4 only: Ch.1~4 full-starred, Ch.5+ untouched, backup preserved at 1 cleared
        res_ch4 = battle_stage.gm_unlock_all_story(state, max_chapter=4)
        self.assertFalse(res_ch4["already_full"])
        self.assertEqual(res_ch4["target_chapter"], 4)
        self.assertEqual(state["finished_chapter_list"], [1, 2, 3, 4])
        desc_ch4 = battle_stage.gm_describe_story(state)
        self.assertFalse(desc_ch4["all_cleared_full_stars"])
        self.assertTrue(desc_ch4["has_backup"])
        self.assertEqual(desc_ch4["backup_cleared_stages"], 1)
        by_cid = {c["id"]: c for c in desc_ch4["chapters"]}
        self.assertTrue(by_cid[4]["up_to_full_cleared"])
        self.assertFalse(by_cid[5]["up_to_full_cleared"])
        self.assertEqual(by_cid[5]["cleared_stages"], 0)

        # Calling unlock up to Ch.4 again is an idempotent no-op
        res_ch4_dup = battle_stage.gm_unlock_all_story(state, max_chapter=4)
        self.assertTrue(res_ch4_dup["already_full"])

        # Advancing further to full 1~11 keeps original 1-stage backup intact
        res = battle_stage.gm_unlock_all_story(state)
        self.assertFalse(res["already_full"])
        self.assertEqual(res["unlocked_stages"], 628)
        self.assertEqual(res["chapters"], 11)
        self.assertEqual(len(state["finished_chapter_list"]), 11)

        desc1 = battle_stage.gm_describe_story(state)
        self.assertTrue(desc1["all_cleared_full_stars"])
        self.assertTrue(desc1["has_backup"])
        self.assertEqual(desc1["backup_cleared_stages"], 1)
        self.assertEqual(desc1["cleared_stages"], 628)
        self.assertEqual(desc1["earned_stars"], desc1["total_stars"])

        # 2. Restore returns to exact pre-unlock snapshot and removes backup
        restored = battle_stage.gm_restore_story(state)
        self.assertEqual(restored["restored_stages"], 1)
        desc2 = battle_stage.gm_describe_story(state)
        self.assertFalse(desc2["has_backup"])
        self.assertEqual(desc2["cleared_stages"], 1)
        self.assertEqual(desc2["earned_stars"], 2)
        with self.assertRaises(ValueError):
            battle_stage.gm_restore_story(state)

        # 3. Pre-cleared max save ("酒吧炒饭" guard): unlock does NOT fabricate a backup and restore is rejected
        battle_stage.gm_unlock_all_story(state)
        state.pop("story_progress_backup", None)  # simulate player entering with already-100%-cleared save
        res_dup = battle_stage.gm_unlock_all_story(state)
        self.assertTrue(res_dup["already_full"])
        self.assertEqual(res_dup["updated"], 0)
        desc_max = battle_stage.gm_describe_story(state)
        self.assertTrue(desc_max["all_cleared_full_stars"])
        self.assertFalse(desc_max["has_backup"])
        with self.assertRaises(ValueError):
            battle_stage.gm_restore_story(state)

        # 4. Reset clears all 628 stages, chapters, act chests, and backup
        res2 = battle_stage.gm_reset_story(state)
        self.assertEqual(res2["cleared_main_stages"], 628)
        self.assertEqual(state["finished_chapter_list"], [])
        self.assertEqual(state["stage_act_difficulty_list"], [])
        desc_reset = battle_stage.gm_describe_story(state)
        self.assertEqual(desc_reset["cleared_stages"], 0)
        self.assertFalse(desc_reset["has_backup"])


if __name__ == "__main__":
    unittest.main()
