"""End-to-end tests for Chronicles / Extra Story (6 lines, 107 stages, 12 protocol pairs & GM helpers)."""
import hashlib
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
from test_story_missions import story_entry
import server29 as s
import frame29


class ExtraStoryTests(unittest.TestCase):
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

    def _clear_stage(self, conn, stage_id, avatar_id=101):
        begin = story_entry(s, stage_id, avatar_id)
        cmd, rsp = self._req(conn, 43, begin)
        self.assertEqual((cmd, rsp[1], rsp[2]), (44, [0], [stage_id]))
        key = rsp[6][0]
        payload = (
            s.field(1, stage_id)
            + s.field(2, 1)
            + s.field(6, 0)
            + s.field(6, 1)
            + s.field(6, 2)
        )
        if stage_id == 214701:
            payload += s.field(15, 5)
        sign = hashlib.sha256(payload + key + b"A0SL8WDU2DS").hexdigest()
        cmd, end_rsp = self._req(conn, 45, s.field(1, payload) + s.field(2, sign))
        self.assertEqual((cmd, end_rsp[1], end_rsp[2]), (46, [0], [stage_id]))
        pushed = [recv_packet(conn) for _ in range(6)]
        self.assertEqual([p["header"]["cmd"] for p in pushed], [11, 25, 27, 42, 557, 113])
        if stage_id == 214613:
            mode = recv_packet(conn)
            self.assertEqual(mode["header"]["cmd"], 603)
            self.assertEqual(s.decode(bytes.fromhex(mode["body_hex"])), {1: [0], 2: [1], 3: [0], 5: [102]})
            stages = s.decode(bytes.fromhex(pushed[3]["body_hex"]))[2]
            visible = {r[1][0]: r for r in map(s.decode, stages)}
            self.assertEqual(visible[214613][16], [1])
            self.assertEqual(visible[214701], {1: [214701], 2: [0]})
        if stage_id == 214701:
            # Retry the same first challenge settlement, including the hit threshold.
            cmd, retry = self._req(conn, 45, s.field(1, payload) + s.field(2, sign))
            self.assertEqual((cmd, retry), (46, end_rsp))
            replay = [recv_packet(conn) for _ in range(6)]
            for batch in (pushed, replay):
                fields = s.decode(bytes.fromhex(batch[-1]['body_hex']))
                rows = {r[1][0]: r for r in map(s.decode, fields[2])}
                self.assertEqual(rows[66001][2], [3])
                self.assertEqual(rows[66010][3], [1])
        return end_rsp, pushed

    def test_chronicles_wire_battle_challenge_and_rewards(self):
        from modules29 import extra_story

        cat = extra_story.extra_catalog()
        self.assertEqual(len(cat["lines"]), 6)
        self.assertEqual(len(cat["stages"]), 107)
        story_stages = [x for x in cat["stages"].values() if not x["isChallenge"]]
        chal_stages = [x for x in cat["stages"].values() if x["isChallenge"]]
        self.assertEqual(len(story_stages), 69)
        self.assertEqual(len(chal_stages), 38)

        # Pick first story stage in Line 1 (Ch.101) and first challenge stage in Line 1 (Ch.102)
        line1_story = sorted(
            [x for x in story_stages if int(x["lineId"]) == 1],
            key=lambda x: int(x["levelId"]),
        )[0]
        line1_chal = sorted(
            [x for x in chal_stages if int(x["lineId"]) == 1],
            key=lambda x: int(x["levelId"]),
        )[0]
        line1_achieve = next(g for g in cat["achieve_groups"] if int(g["chapterId"]) == 101)

        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            save = root / "save.json"
            state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
            state["main"]["stamina"] = 500
            save.write_text(json.dumps(state), encoding="utf8")

            servers = self._start(root, save)
            try:
                with self._auth(servers[1]) as conn:
                    # 1. GetExtraStoryData (231 -> 232)
                    cmd, r232 = self._req(conn, 231)
                    self.assertEqual((cmd, r232[1]), (232, [0]))

                    # 2. SwitchExtraStoryLineEnhance (1224 -> 1225) & verify tag 6 in 232
                    cmd, r1225 = self._req(conn, 1224)
                    self.assertEqual((cmd, r1225[1], r1225[2]), (1225, [0], [1]))
                    cmd, r232b = self._req(conn, 231)
                    self.assertEqual(r232b.get(6), [1])

                    # 3. GetExtraStoryAchieveData (235 -> 236) & claim reward (237 -> 238)
                    cmd, r236 = self._req(conn, 235, s.field(1, 101))
                    self.assertEqual((cmd, r236[1]), (236, [0]))
                    self.assertTrue(r236.get(2))
                    gid = int(line1_achieve["groupId"])
                    cmd, r238 = self._req(conn, 237, s.field(1, gid))
                    self.assertEqual(line1_achieve["rewardId"], 0)
                    self.assertEqual((cmd, r238[1], r238[2]), (238, [2], [gid]))
                    self.assertNotIn(gid, json.loads(save.read_text(encoding="utf8")).get(
                        "extra_story_state", {}).get("taken_achieve_ids", []))

                    # 4. Play a Line 1 Story stage (43 -> 44 -> 45 -> 46)
                    self._clear_stage(conn, int(line1_story["levelId"]), 101)
                    cmd, early = self._req(conn, 936, s.field(1, 1))
                    self.assertEqual((cmd, early[1]), (937, [2]))
                    # Clear the actual prerequisites for the challenge instead of skipping them.
                    for row in sorted(story_stages, key=lambda x: x["levelId"]):
                        if row["lineId"] == 1 and row != line1_story:
                            self._clear_stage(conn, row["levelId"])

                    # 5. Select Challenge Mode difficulty=1 for Ch.102 (604 -> 605 + push 42)
                    cmd, r605 = self._req(conn, 604, s.field(1, 102) + s.field(2, 1))
                    self.assertEqual((cmd, r605[1], r605[2], r605[3]), (605, [0], [102], [1]))
                    self.assertEqual(recv_packet(conn)["header"]["cmd"], 42)

                    # 6. Clear a Challenge stage (Ch.102) and verify avatar 101 is locked in 602 -> 603
                    self._clear_stage(conn, int(line1_chal["levelId"]), 101)
                    cmd, r603 = self._req(conn, 602, s.field(1, 102))
                    self.assertEqual((cmd, r603[1], r603[2], r603[3], r603[5]), (603, [0], [1], [1], [102]))
                    self.assertTrue(r603.get(4))
                    area_msg = s.decode(r603[4][0])
                    locked_av = s.decode(area_msg[2][0])
                    self.assertEqual(locked_av[1], [101])

                    # 7. Bind equip & lock check companion protocols (909, 1101, 1103)
                    self.assertEqual(self._req(conn, 909, s.field(1, 101))[0], 910)
                    cmd, r1102 = self._req(conn, 1101)
                    self.assertEqual((cmd, r1102[1], r1102[2]), (1102, [0], [0]))
                    cmd, r1104 = self._req(conn, 1103, s.field(1, 1))
                    self.assertEqual((cmd, r1104[1], r1104[3]), (1104, [0], [1]))

                    # 8. Reset challenge mode (diff=0) clears locks
                    cmd, r605_rst = self._req(conn, 604, s.field(1, 102) + s.field(2, 0))
                    self.assertEqual((cmd, r605_rst[1], r605_rst[3]), (605, [0], [0]))
                    self.assertEqual(recv_packet(conn)["header"]["cmd"], 42)

                    self.assertEqual(recv_packet(conn)["header"]["cmd"], 603)
                    cmd, r937 = self._req(conn, 936, s.field(1, 1))
                    self.assertEqual((cmd, r937[1]), (937, [0]))
                    self.assertIn(1, json.loads(save.read_text(encoding="utf8"))["extra_story_state"]["taken_reward_line_ids"])
            finally:
                self._stop(servers)

    def test_gm_extra_story_describe_unlock_reset(self):
        from modules29 import extra_story

        state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
        # Clean slate for extra story
        extra_story.gm_reset_extra_line(state, line_id=None)

        d0 = extra_story.gm_describe_extra_story(state)
        self.assertEqual(d0["total_stages"], 107)
        self.assertEqual(d0["cleared_stages"], 0)
        self.assertFalse(d0["all_cleared_full_stars"])
        self.assertEqual(len(d0["lines"]), 6)

        # Unlock Line 2 (轩辕篇: 16 story + 8 challenge = 24 stages)
        res2 = extra_story.gm_unlock_extra_line(state, line_id=2)
        self.assertEqual(res2["updated_stages"], 24)
        self.assertEqual(res2["lines"], [2])
        d1 = extra_story.gm_describe_extra_story(state)
        self.assertEqual(d1["cleared_stages"], 24)
        by_id = {x["id"]: x for x in d1["lines"]}
        self.assertTrue(by_id[2]["full_cleared"])
        self.assertEqual(by_id[2]["story_cleared"], 16)
        self.assertEqual(by_id[2]["challenge_cleared"], 8)
        self.assertFalse(by_id[1]["full_cleared"])

        # Reset only challenge mode of Line 2
        extra_story.gm_reset_extra_challenge(state, line_id=2)
        d2 = extra_story.gm_describe_extra_story(state)
        by_id2 = {x["id"]: x for x in d2["lines"]}
        self.assertEqual(by_id2[2]["story_cleared"], 16)
        self.assertEqual(by_id2[2]["challenge_cleared"], 0)
        self.assertEqual(state["extra_story_challenge_runtime"]["104"]["choose_difficulty"], 0)
        self.assertEqual(by_id2[2]["challenge_difficulty"], 1)
        self.assertFalse(by_id2[2]["full_cleared"])

        # Unlock all 6 lines
        res_all = extra_story.gm_unlock_extra_line(state, line_id=None)
        self.assertEqual(res_all["updated_stages"], 107)
        d3 = extra_story.gm_describe_extra_story(state)
        self.assertTrue(d3["all_cleared_full_stars"])
        self.assertEqual(d3["cleared_stages"], 107)
        self.assertEqual(d3["earned_stars"], d3["total_stars"])

        # Reset Line 5 only
        extra_story.gm_reset_extra_line(state, line_id=5)
        d4 = extra_story.gm_describe_extra_story(state)
        by_id4 = {x["id"]: x for x in d4["lines"]}
        self.assertEqual(by_id4[5]["story_cleared"], 0)
        self.assertEqual(by_id4[5]["challenge_cleared"], 0)
        self.assertFalse(d4["all_cleared_full_stars"])


if __name__ == "__main__":
    unittest.main()
