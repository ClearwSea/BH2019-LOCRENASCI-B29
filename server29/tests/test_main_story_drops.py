import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_server29 import FIXTURES, SCRATCH
from game29 import CODEC, Context, decode, field
from modules29 import battle_stage
from modules29.shop_supply import FRAGMENTS


class MainStoryDropTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "save.json"
        self.path.write_bytes((FIXTURES / "save_v29_lv80.json").read_bytes())
        self.ctx = Context(self.root, self.path)
        # 10134 needs 10133 and 56 normal chapter-one medals.
        state = self.ctx.save.reload()
        state['stages'] = [dict(id=i, progress=1, challenge_index_list=[0,1,2])
                           for i in range(10101, 10134)]
        self.ctx.save.commit()
        self.stage_id = 10134

    def begin(self):
        req = field(1, self.stage_id) + field(2, 101)
        cmd, body, rc = battle_stage.begin(self.ctx.save, req, CODEC, self.ctx.catalog)
        self.assertEqual((cmd, rc), (44, 0))
        return body

    def end_request(self, begin_body, drops, status=1):
        key = decode(begin_body)[6][0]
        body = field(1, self.stage_id) + field(2, status)
        body += b"".join(field(7, field(1, identity) + field(2, level) + field(3, count))
                         for identity, level, count in drops)
        sign = hashlib.sha256(body + key + b"A0SL8WDU2DS").hexdigest()
        return field(1, body) + field(2, sign)

    def end(self, body):
        return battle_stage.end(self.ctx.save, body, CODEC, self.ctx.catalog)

    def inventory(self):
        state = json.loads(self.path.read_text(encoding="utf8"))
        materials = {item["id"]: item["num"] for item in state["materials"]}
        fragments = {avatar["id"]: avatar.get("fragment", 0) for avatar in state["avatars"]}
        return materials, fragments

    def test_first_clear_and_picked_repeat_reconcile_through_restart(self):
        cmd, body, rc = battle_stage.drop_display(
            self.ctx.save, field(1, self.stage_id), CODEC, self.ctx.catalog
        )
        self.assertEqual((cmd, rc, decode(decode(body)[2][0])[2]), (61, 0, [5013, 3001, 10201]))
        first = self.begin()
        first_drops = [decode(item) for item in decode(first)[4]]
        self.assertEqual([(item[1][0], item[3][0], item[12][0]) for item in first_drops],
                         [(5013, 1, 1), (3000, 2, 1), (10201, 1, 1)])
        first_end = self.end_request(first, [(10201, 1, 1)])
        settle = self.end(first_end)
        self.assertEqual((settle[0], settle[2]), (46, 0))
        self.assertEqual(self.end(first_end), settle)
        materials, fragments = self.inventory()
        self.assertEqual((materials[5013], materials[3000], fragments[201]), (1, 2, 1))
        self.assertNotIn(3001, materials)
        self.assertNotIn(10201, materials)

        # Random selection is persisted once. A restart and a retry reuse it.
        with patch.object(battle_stage.secrets, "randbelow", side_effect=[0, 2]) as roll:
            repeat = self.begin()
            self.ctx = Context(self.root, self.path)
            self.assertEqual(self.begin(), repeat)
            self.assertEqual(roll.call_count, 2)
        self.assertEqual([decode(item) for item in decode(repeat)[4]],
                         [{1: [10201], 2: [1], 3: [1]}])
        before = self.path.read_bytes()
        for invalid in ([(5013, 1, 1)], [(10201, 2, 1)], [(10201, 1, 1)] * 2):
            self.assertEqual(self.end(self.end_request(repeat, invalid))[2], 2)
            self.assertEqual(self.path.read_bytes(), before)

        end_body = self.end_request(repeat, [(10201, 1, 1)])
        settle = self.end(end_body)
        self.assertEqual(settle[2], 0)
        self.ctx = Context(self.root, self.path)
        self.assertEqual(self.end(end_body), settle)
        self.assertEqual(self.inventory(), (materials, {**fragments, 201: 2}))
        receipt = self.ctx.save.reload()["stage_runtime"]["settlements"][-1]
        self.assertEqual(receipt["reported_drops"], receipt["credited_drops"])
        self.assertEqual(receipt["drop_plan"][0]["item_id"], 10201)

        for status, report in ((1, []), (2, [(10201, 1, 1)])):
            with patch.object(battle_stage.secrets, "randbelow", side_effect=[0, 2]):
                repeat = self.begin()
            self.assertEqual(self.end(self.end_request(repeat, report, status))[2], 0)
            self.assertEqual(self.inventory(), (materials, {**fragments, 201: 2}))

    def test_every_displayed_main_story_fragment_can_be_selected(self):
        stage_count = 0
        fragment_ids = set()
        for stage_id in battle_stage.main_catalog()["stages"]:
            display, _ = self.ctx.catalog["stage_drop_display"][int(stage_id)]
            fragments = set(display).intersection(FRAGMENTS)
            if not fragments:
                continue
            stage_count += 1
            fragment_ids.update(fragments)
            eligible = [item for item in dict.fromkeys(display)
                        if battle_stage._classify_item(item) in ("material", "avatar_fragment")]
            for fragment in fragments:
                with patch.object(battle_stage.secrets, "randbelow", side_effect=[48, eligible.index(fragment)]):
                    self.assertEqual(battle_stage._draw_main_story_repeat(display)[0]["item_id"], fragment)
        self.assertEqual((stage_count, len(fragment_ids)), (75, 19))
        with patch.object(battle_stage.secrets, "randbelow", return_value=75):
            self.assertEqual(battle_stage._draw_main_story_repeat([4001, 30001]), [])
        with patch.object(battle_stage.secrets, "randbelow", side_effect=[74, 0]):
            self.assertEqual(battle_stage._draw_main_story_repeat([4001, 30001])[0]["item_id"], 30001)

    def test_first_clear_at_fragment_limit_preserves_progress(self):
        initial = self.begin()
        state = self.ctx.save.reload()
        state["avatars"].append({"id": 201, "star": 0, "fragment": 9999})
        self.ctx.save.commit()
        before = self.path.read_bytes()
        request = self.end_request(initial, [])
        response = self.end(request)
        self.assertEqual(response[2], 0)
        self.assertEqual(self.end(request), response)
        self.assertFalse(self.ctx.save.reload()['stage_runtime']['active'])
        self.assertEqual(self.inventory()[1][201], 9999)
