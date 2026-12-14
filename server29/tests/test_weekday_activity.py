"""End-to-end tests for Weekday / Material Activities (11 activities, 84 stages, 4 companion protocols & GM)."""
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


class WeekdayActivityTests(unittest.TestCase):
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

    def test_weekday_open_battle_limit_exchange_and_companions(self):
        from modules29 import weekday_activity

        cat = weekday_activity.weekday_catalog()
        self.assertEqual(len(cat["activities"]), 20)
        self.assertEqual(len(cat["stages"]), 182)

        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            save = root / "save.json"
            state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
            state["main"]["stamina"] = 500
            state["main"]["scoin"] = 50000
            # Give player 30 x item 7034 (Time Pass / Activity Coin)
            mats = [m for m in state.get("materials", []) if int(m.get("id", 0)) != 7034]
            mats.append({"id": 7034, "num": 30})
            state["materials"] = mats
            save.write_text(json.dumps(state), encoding="utf8")

            # Pick an activity that is NOT open today by weekday schedule (e.g. from 1501..1541)
            desc0 = weekday_activity.gm_describe_weekday(state)
            closed_act = next(a for a in desc0["activities"] if not a["is_open"] and a["max_times"] == 1)
            aid = closed_act["id"]
            stage_id = weekday_activity.activity_config(aid)["stages"][0]

            servers = self._start(root, save)
            try:
                with self._auth(servers[1]) as conn:
                    # 1. Entering closed activity stage fails with retcode=2
                    cmd, r44_closed = self._req(conn, 43, s.field(1, stage_id) + s.field(2, 101))
                    self.assertEqual((cmd, r44_closed[1]), (44, [2]))

                    # 2. Open closed activity with 3000 scoin (634 -> 635 + push 11, 126)
                    cmd, r635 = self._req(conn, 634, s.field(1, aid))
                    self.assertEqual((cmd, r635[1]), (635, [0]))
                    pushed_open = [recv_packet(conn) for _ in range(2)]
                    self.assertEqual([p["header"]["cmd"] for p in pushed_open], [11, 126])

                    # 3. Battle & settle stage_id (43 -> 44 -> 45 -> 46 + push [11, 25, 27, 42, 557, 126])
                    cmd, r44 = self._req(conn, 43, s.field(1, stage_id) + s.field(2, 101))
                    self.assertEqual((cmd, r44[1], r44[2]), (44, [0], [stage_id]))
                    self.assertTrue(r44.get(4))  # drop plan present from stage_drop_display
                    key = r44[6][0]
                    payload = (
                        s.field(1, stage_id)
                        + s.field(2, 1)
                        + s.field(6, 0)
                        + s.field(6, 1)
                        + s.field(6, 2)
                    )
                    sign = hashlib.sha256(payload + key + b"A0SL8WDU2DS").hexdigest()
                    cmd, r46 = self._req(conn, 45, s.field(1, payload) + s.field(2, sign))
                    self.assertEqual((cmd, r46[1], r46[2]), (46, [0], [stage_id]))
                    pushed_end = [recv_packet(conn) for _ in range(6)]
                    self.assertEqual([p["header"]["cmd"] for p in pushed_end], [11, 25, 27, 42, 557, 126])

                    # 4. Second attempt hits maxEnterTimes=1 -> retcode=7
                    cmd, r44_lim = self._req(conn, 43, s.field(1, stage_id) + s.field(2, 101))
                    self.assertEqual((cmd, r44_lim[1]), (44, [7]))

                    # 5. Exchange +1 time using item 7034 (259 -> 260 + push 27, 126)
                    cmd, r260 = self._req(conn, 259, s.field(1, aid) + s.field(2, 1))
                    self.assertEqual((cmd, r260[1], r260[2]), (260, [0], [12]))
                    pushed_ex = [recv_packet(conn) for _ in range(2)]
                    self.assertEqual([p["header"]["cmd"] for p in pushed_ex], [27, 126])

                    # 6. Now 2nd entry succeeds!
                    cmd, r44_ok2 = self._req(conn, 43, s.field(1, stage_id) + s.field(2, 101))
                    self.assertEqual((cmd, r44_ok2[1]), (44, [0]))

                    # No inactive-captain entitlement and no pending weekday refund.
                    before = save.read_bytes()
                    cmd, r665 = self._req(conn, 664)
                    self.assertEqual((cmd, r665[1]), (665, [1]))
                    self.assertNotIn(2, r665)
                    self.assertEqual(save.read_bytes(), before)
                    cmd, r1220 = self._req(conn, 1219)
                    self.assertEqual((cmd, r1220[1]), (1220, [2]))
            finally:
                self._stop(servers)

    def test_gm_weekday_all_open_and_reset_today(self):
        from modules29 import local_modes, weekday_activity

        state = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
        d0 = weekday_activity.gm_describe_weekday(state)
        self.assertFalse(d0["all_open"])
        self.assertEqual(d0["total_activities"], 20)
        self.assertLess(d0["open_today_count"], 20)

        # Enable GM all-open -> all 20 activities (11 material + 8 boss advent + 1 trial) open
        weekday_activity.gm_set_all_open(state, True)
        d1 = weekday_activity.gm_describe_weekday(state)
        self.assertTrue(d1["all_open"])
        self.assertEqual(d1["open_today_count"], 20)
        self.assertEqual(len(local_modes.weekday(state)), 20)

        # Record a clear and reset today's counters
        weekday_activity.record_clear(state, weekday_activity.weekday_stage_config(101101))
        self.assertEqual(weekday_activity.gm_describe_weekday(state)["total_wins_today"], 1)
        res = weekday_activity.gm_reset_today(state)
        self.assertEqual(res["cleared_wins"], 1)
        self.assertEqual(weekday_activity.gm_describe_weekday(state)["total_wins_today"], 0)

        # Disable GM all-open -> back to normal weekday rotation
        weekday_activity.gm_set_all_open(state, False)
        self.assertFalse(weekday_activity.gm_describe_weekday(state)["all_open"])
        self.assertLess(len(local_modes.weekday(state)), 20)


if __name__ == "__main__":
    unittest.main()
