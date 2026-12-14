"""Chronicles bindings use recorded instances and survive restart."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from game29 import CODEC as c
from modules29 import extra_story
from save29 import Save


class BindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "save.json"
        state = json.loads((ROOT / "fixtures/save_v29_lv80.json").read_text(encoding="utf8"))
        self.catalog = json.loads((ROOT / "fixtures/p1_catalog.json").read_text(encoding="utf8"))
        self.a = next(a for a in state["avatars"] if a.get("star", 0) and a.get("weapon_unique_id"))
        self.aid = self.a["id"]
        self.bound = self.a["weapon_unique_id"]
        original = next(w for w in state["weapons"] if w["unique_id"] == self.bound)
        self.ordinary = max(x["unique_id"] for x in state["weapons"] + state["stigmata"]) + 1
        state["weapons"].append({**original, "unique_id": self.ordinary})
        extra_story.record_challenge_clear(state, {"isChallenge": True, "chapterId": 101, "areaId": 2401}, [self.aid])
        self.a["weapon_unique_id"] = self.ordinary
        self.path.write_text(json.dumps(state), encoding="utf8")
        self.save = Save(self.path)

    def call(self, fn, body=b""):
        return fn(self.save, body, c, self.catalog)

    def test_query_and_round_trip_after_restart(self):
        cmd, wire, rc = self.call(extra_story.get_avatar_bind_equip, c.field(1, self.aid))
        self.assertEqual((cmd, rc), (910, 0))
        row = c.decode(c.decode(wire)[2][0])
        self.assertEqual((row[1][0], row[2][0]), (self.aid, self.bound))
        self.assertEqual(len(row[3]), 3)
        self.assertEqual(c.decode(self.call(extra_story.check_locked_bind_equip)[1])[2], [1])
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 0)
        self.save = Save(self.path)
        av = next(a for a in self.save.reload()["avatars"] if a["id"] == self.aid)
        self.assertEqual(av["weapon_unique_id"], self.bound)
        self.assertEqual(c.decode(self.call(extra_story.check_locked_bind_equip)[1])[2], [0])
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 0))[2], 0)
        self.save = Save(self.path)
        self.assertEqual(next(a for a in self.save.reload()["avatars"] if a["id"] == self.aid)["weapon_unique_id"], self.ordinary)

    def test_restore_common_after_challenge_reset(self):
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 0)
        state = self.save.reload()
        state["extra_story_challenge_runtime"] = {}
        self.save.commit()
        self.save = Save(self.path)
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 0))[2], 0)
        self.assertEqual(next(a for a in Save(self.path).reload()["avatars"] if a["id"] == self.aid)["weapon_unique_id"], self.ordinary)

    def test_restore_conflict_preserves_common_snapshot(self):
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 0)
        state = self.save.reload()
        other = {**next(a for a in state["avatars"] if a["id"] == self.aid), "id": 102, "weapon_unique_id": self.ordinary,
                 "stigmata_unique_id_1": 0, "stigmata_unique_id_2": 0, "stigmata_unique_id_3": 0}
        state["avatars"].append(other)
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 0))[2], 1)
        self.assertEqual(Save(self.path).reload(), before)
        state = self.save.reload()
        state["avatars"] = [a for a in state["avatars"] if a["id"] != 102]
        self.save.commit()
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 0))[2], 0)
        self.assertEqual(next(a for a in Save(self.path).reload()["avatars"] if a["id"] == self.aid)["weapon_unique_id"], self.ordinary)

    def test_missing_and_conflicting_equipment_leave_save_untouched(self):
        state = self.save.reload()
        state["weapons"] = [w for w in state["weapons"] if w["unique_id"] != self.bound]
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 1)
        self.assertEqual(Save(self.path).reload(), before)
        state = self.save.reload()
        copied = next(w for w in state["weapons"] if w["unique_id"] == self.ordinary)
        state["weapons"].append({**copied, "unique_id": self.bound})
        other = {**next(a for a in state["avatars"] if a["id"] == self.aid), "id": 102, "weapon_unique_id": self.bound,
                 "stigmata_unique_id_1": 0, "stigmata_unique_id_2": 0, "stigmata_unique_id_3": 0}
        state["avatars"].append(other)
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 1)
        self.assertEqual(Save(self.path).reload(), before)

    def test_legacy_locks_are_never_guessed_or_overwritten(self):
        state = self.save.reload()
        area = state["extra_story_challenge_runtime"]["101"]["areas"]["2401"]
        area.pop("avatar_equipment")
        extra_story.record_challenge_clear(state, {"isChallenge": True, "chapterId": 101, "areaId": 2401}, [self.aid])
        self.assertNotIn("avatar_equipment", area)
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(self.call(extra_story.get_avatar_bind_equip, c.field(1, self.aid))[2], 1)
        self.assertEqual(self.call(extra_story.check_locked_bind_equip)[2], 1)
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 1)
        self.assertEqual(Save(self.path).reload(), before)

    def test_conflicting_area_snapshots_fail(self):
        state = self.save.reload()
        area = state["extra_story_challenge_runtime"]["101"]["areas"]["2401"]
        state["extra_story_challenge_runtime"]["101"]["areas"]["2402"] = {"avatar_ids": [self.aid], "avatar_equipment": {str(self.aid): [self.ordinary, 0, 0, 0]}}
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(self.call(extra_story.check_locked_bind_equip)[2], 1)
        self.assertEqual(self.call(extra_story.switch_locked_bind_equip, c.field(1, 1))[2], 1)
        self.assertEqual(Save(self.path).reload(), before)

if __name__ == "__main__": unittest.main()
