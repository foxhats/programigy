import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

from programigy import codechecks, packs
from programigy.engine import new_state
from tests.helpers import codecheck_pack, item, make_game, type_keys

GOOD = {"pack": "ducks", "author": "you", "items": [
    {"id": "rubber_duck", "slot": "charm", "name": "Rubber Duck", "flavor": "It just listens.",
     "effects": [{"stat": "crit_chance", "power": 2, "when": "boss"}]}]}


def changed(**fields):
    pack = copy.deepcopy(GOOD)
    pack["items"][0].update(fields)
    return pack


def errors(pack):
    return packs.check_pack(pack)[1]


class Checking(unittest.TestCase):
    def test_built_in_content_is_valid(self):
        library = packs.load([packs.BUILT_IN])
        self.assertEqual(library.problems, [])
        self.assertGreaterEqual(len(library.regions), 8)
        for region in library.regions.values():
            self.assertGreaterEqual(len(region["monsters"]), 6)
        for slot in packs.SLOTS:
            self.assertTrue([i for i in library.items.values() if i["slot"] == slot])
        self.assertEqual(set(library.codechecks), {"lua", "cpp", "gdscript"})

    def test_a_good_pack_passes(self):
        self.assertEqual(errors(GOOD), [])

    def test_mistakes_are_explained(self):
        effect = {"stat": "crit_chance", "power": 1}
        for pack, expected in (
            (changed(slot="hat"), "keyboard, chair, mug, charm"),
            (changed(id="Rubber Duck"), "lowercase"),
            (changed(name=""), "should be some text"),
            (changed(name="x" * 99), "the limit is 32"),
            (changed(efects=[]), "did you mean \"effects\"?"),
            (changed(effects=[{"stat": "crit_chanc", "power": 1}]), "did you mean \"crit_chance\"?"),
            (changed(effects=[{**effect, "power": 9}]), "from 1 to 3"),
            (changed(effects=[{**effect, "power": 3}] * 2), "limit is 5"),
            (changed(effects=[effect] * 4), "1 to 3 entries"),
            (changed(effects=[{**effect, "when": "tuesday"}]), "unknown condition"),
            ({"pack": "empty"}, "nothing in it"),
            ({"items": GOOD["items"]}, "missing \"pack\""),
        ):
            with self.subTest(expected):
                self.assertIn(expected, " | ".join(errors(pack)))

    def test_codecheck_rules(self):
        def with_check(**fields):
            pack = codecheck_pack()
            pack["codechecks"]["checks"][0].update(fields)
            return " | ".join(errors(pack))
        self.assertEqual(with_check(), "")
        self.assertIn("exactly one blank", with_check(code="no blank"))
        self.assertIn("exactly one blank", with_check(code="____ and ____"))
        self.assertIn("exactly one blank", with_check(code="set_____()"))
        self.assertIn("hint contains the answer", with_check(answers=["vector"], hint="Use a vector."))
        self.assertEqual(with_check(answers=["for"], hint="Good for counting."), "")
        self.assertIn("hint contains the answer", with_check(answers=["for"], hint="Type `for` here."))
        self.assertIn("not in \"topics\"", with_check(topic="Three"))

    def test_nasty_text_is_cleaned(self):
        sections, found = packs.check_pack(changed(name="\x1b[31mRed\x07 \u202eDuck\u200b"))
        self.assertEqual(found, [])
        self.assertEqual(sections["items"][0]["name"], "[31mRed Duck")

    def test_random_junk_never_crashes(self):
        rng = random.Random(4)
        junk = [None, True, 0, -1, 1e99, "", "x", "\x00", [], [[]], [None], {}, {"id": []}, [{"id": {}}]]
        bases = [json.loads(p.read_text()) for p in packs.pack_files([packs.BUILT_IN])]

        def damage(value):
            if rng.random() < 0.04:
                return rng.choice(junk)
            if isinstance(value, dict):
                return {k: damage(v) for k, v in value.items() if rng.random() > 0.01}
            if isinstance(value, list):
                return [damage(v) for v in value[:4]]
            return value
        for _ in range(600):
            packs.check_pack(damage(rng.choice(bases)))
        for value in junk:
            self.assertTrue(errors(value))


class Loading(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name, data):
        (self.folder / name).write_text(data if isinstance(data, str) else json.dumps(data))

    def load(self):
        return packs.load([packs.BUILT_IN, self.folder])

    def test_broken_packs_are_skipped_with_a_reason(self):
        self.write("a.json", "{oops")
        self.write("b.json", changed(slot="hat"))
        self.write("c.json", GOOD)
        self.write("d.json", GOOD)
        self.write("e.json", b"\xff\xfe".decode("latin-1"))
        library = self.load()
        self.assertIn("ducks.rubber_duck", library.items)
        text = " | ".join(library.problems)
        for expected in ("a.json: not valid JSON", "b.json: items[1]", "d.json: items \"ducks.rubber_duck\" already"):
            self.assertIn(expected, text)

    def test_new_content_is_noticed_and_announced(self):
        game = make_game(self.load())
        before = packs.fingerprint([self.folder])
        self.write("c.json", GOOD)
        self.assertNotEqual(packs.fingerprint([self.folder]), before)
        game.use_library(self.load())
        self.assertIn(("content", "New item: Rubber Duck", {}), game.events)

    def test_removed_packs_leave_a_working_save(self):
        self.write("c.json", {**GOOD,
            "regions": [{"id": "pond", "name": "Pond", "flavor": "Wet.", "favours": "charm",
                         "monsters": [{"id": f"m{n}", "name": f"M{n}"} for n in range(3)],
                         "bosses": [{"id": "b", "name": "B"}]}],
            "pets": [{"id": "pet", "forms": ["A", "B", "C", "D"], "face": "o", "effects": GOOD["items"][0]["effects"]}],
            "skills": [{"id": "s", "name": "S", "branch": "Pond", "effects": GOOD["items"][0]["effects"]}]})
        game = make_game(self.load())
        s = game.state
        s["region"], s["pet"], s["title"] = "ducks.pond", "ducks.pet", "ducks.gone"
        s["pets"]["ducks.pet"] = {"level": 5, "xp": 0.0, "stars": 0}
        s["skills"]["ducks.s"] = 4
        worn = item("charm", 5, 2, "ducks.rubber_duck", ["ducks.missing"])
        s["gear"]["charm"] = worn
        game._refresh()
        game._spawn()
        game.use_library(packs.load([packs.BUILT_IN]))
        type_keys(game, 500)
        self.assertEqual(game.item_name(worn), "Forgotten Charm")
        self.assertEqual(game.pet_name("ducks.pet"), "Forgotten friend")
        self.assertIn(s["region"], game.library.regions)
        game.use_library(self.load())                           # the pack comes back
        self.assertEqual(game.item_name(worn), "Rubber Duck")

    def test_two_packs_can_share_a_language(self):
        more = codecheck_pack(topics=("Two", "Three"))
        more["pack"] = "more"
        library = packs.Library()
        for pack in (codecheck_pack(), more):
            library.add(packs.check_pack(pack)[0], "test")
        self.assertEqual(library.codechecks["demo"]["topics"], ["One", "Two", "Three"])
        self.assertEqual(len(library.codechecks["demo"]["checks"]), 20)


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.library = packs.Library()
        self.library.add(packs.check_pack(codecheck_pack())[0], "test")
        self.state = new_state()["checks"]
        self.state["enabled"]["demo"] = True
        self.rng = random.Random(2)

    def pick(self):
        return codechecks.pick(self.library, self.state, self.rng)[1]

    def test_answers(self):
        check = {"answers": ["i += 1", "i++"]}
        for typed, right in (("i++", True), ("  i  +=  1 ", True), ("I++", False), ("", False), ("i+=1", False)):
            self.assertEqual(codechecks.is_right(check, typed), right)

    def test_topics_open_in_order(self):
        for _ in range(3):
            check = self.pick()
            self.assertEqual(check["topic"], "One")
            codechecks.record(self.state, check, True)
        progress = codechecks.topic_progress(self.library.codechecks["demo"], self.state["cards"])
        self.assertEqual([is_open for *_, is_open in progress], [True, True])

    def test_missed_questions_return_soon_and_known_ones_later(self):
        missed = self.pick()
        codechecks.record(self.state, missed, False)
        seen = []
        for _ in range(4):
            check = self.pick()
            seen.append(check["id"])
            codechecks.record(self.state, check, True)
        self.assertIn(missed["id"], seen)
        self.assertNotEqual(seen[0], missed["id"])
        waits = []
        for _ in range(4):
            codechecks.record(self.state, missed, True)
            waits.append(self.state["cards"][missed["id"]]["due"] - self.state["asked"])
        self.assertEqual(waits, sorted(waits))
        self.assertGreater(waits[-1], waits[0] * 4)

    def test_questions_never_run_out(self):
        for _ in range(500):
            check = self.pick()
            self.assertIsNotNone(check)
            codechecks.record(self.state, check, True)
        self.assertTrue(codechecks.is_mastered(self.library.codechecks["demo"], self.state["cards"]))

    def test_flagged_questions_hide_until_they_change(self):
        check = self.pick()
        with tempfile.TemporaryDirectory() as folder:
            path = codechecks.flag(self.library, self.state, check, "my answer", Path(folder))
            self.assertEqual(json.loads(path.read_text())[0]["typed"], "my answer")
            self.assertEqual(packs.pack_files([Path(folder)]), [])
        self.assertEqual(codechecks.flagged_ids(self.library, self.state), {check["id"]})
        for _ in range(50):
            other = self.pick()
            self.assertNotEqual(other["id"], check["id"])
            codechecks.record(self.state, other, True)
        self.library.codechecks["demo"]["checks"][check["id"]]["hash"] = "edited"
        self.assertEqual(codechecks.flagged_ids(self.library, self.state), set())


if __name__ == "__main__":
    unittest.main()
