import contextlib
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from rich.cells import cell_len

import sim
from programigy import engine, packs
from programigy.terminal import parse_keys
from programigy.tui import TABS, Tui
from tests.helpers import make_game, type_keys


def text(ui, width=80, height=24):
    return "\n".join(row.plain for row in ui.frame(width, height))


class Screens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = packs.load([packs.BUILT_IN])
        cls.played = sim.Typist(cls.library, 1)
        cls.played.play(30_000)

    def games(self):
        yield "new", make_game(self.library)
        late = self.played.game
        late.state["eggs"] = 3
        for _ in range(12):
            late.give_item(luck=30)
        yield "played", late
        huge = make_game(self.library)
        huge.state.update(stage=123_456, level=123_456, gold=Decimal(10) ** 6000, refactors=4000,
                          skill_points=99_999, streak=4000, eggs=5000)
        huge.state["clean"]["architecture"] = 60_000
        huge._refresh()
        huge._spawn()
        type_keys(huge, 50)
        for _ in range(40):
            huge.give_item(luck=500)
        yield "huge", huge

    def test_every_tab_fits_every_size(self):
        for name, game in self.games():
            ui = Tui(game)
            for width, height in ((80, 24), (200, 60), (40, 12), (20, 8)):
                for key, _ in TABS:
                    ui.key(key)
                    for extra in ("", "end", "right", "right"):
                        if extra:
                            ui.key(extra)
                        rows = ui.frame(width, height)
                        with self.subTest(game=name, tab=key, size=(width, height), extra=extra):
                            self.assertEqual(len(rows), height)
                            self.assertLessEqual(max(cell_len(r.plain) for r in rows), width)
                ui.render(width, height)

    def test_a_frame_is_one_piece_of_text(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            frame = Tui(self.played.game).render(80, 24)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(frame.count("\r\n"), 23)

    def test_tab_bar_fits_80_columns(self):
        self.assertTrue(text(Tui(make_game(self.library))).split("\n")[0].endswith("0 Stats"))

    def test_the_selected_row_stays_visible(self):
        ui = Tui(self.played.game)
        for tab in "4569":
            ui.key(tab)
            ui.frame(80, 24)
            for _ in range(len(ui._rows) + 3):
                self.assertIn("▶", text(ui), f"tab {tab}")
                ui.key("down")

    def test_details_and_headings_stay_visible(self):
        ui = Tui(self.played.game)
        ui.key("2")
        self.assertIn("Damage per key", text(ui))
        game = make_game(self.library)
        for slot in packs.SLOTS:
            game.state["gear"][slot] = {"uid": 0, "slot": slot, "level": 1, "rarity": 0, "base": None, "affixes": []}
        game.state["stage"] = 300
        while len(game.state["bag"]) < engine.BAG_SIZE:
            game.give_item()
        ui = Tui(game)
        ui.key("3")
        for _ in range(engine.BAG_SIZE):
            self.assertIn("New:", text(ui))
            ui.key("down")

    def test_keys_mash(self):
        import random
        rng, keys = random.Random(3), ["enter", "up", "down", "left", "right", "tab", "backtab", "esc", "backspace",
                                       "pageup", "pagedown", "home", "end", "focus", "blur", *"0123456789abcehmxfz"]
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("programigy.codechecks.flag.__defaults__", (Path(folder),)):
            for name, game in self.games():
                ui = Tui(game)
                for _ in range(1500):
                    ui.key(rng.choice(keys))
                    ui.frame(80, 24)
                    self.assertGreaterEqual(game.state["gold"], 0, name)
                    self.assertGreaterEqual(game.state["skill_points"], 0, name)


class Actions(unittest.TestCase):
    def setUp(self):
        self.game = make_game()
        self.quits = []
        self.ui = Tui(self.game, on_quit=lambda: self.quits.append(1))

    def press(self, *keys):
        for key in keys:
            self.ui.key(key)
            text(self.ui)

    def test_shopping(self):
        self.game.state["gold"] = Decimal(10_000)
        self.press("4", "enter", "b")
        self.assertGreater(self.game.state["shop"]["training"], 5)

    def test_refactor_needs_two_presses(self):
        self.game.state["stage"] = 60
        self.press("4", "end", "enter")
        self.assertEqual(self.game.state["refactors"], 0)
        self.press("up", "down", "enter")
        self.assertEqual(self.game.state["refactors"], 0)
        self.press("enter")
        self.assertEqual(self.game.state["refactors"], 1)

    def test_codecheck_typing_does_not_trigger_shortcuts(self):
        self.press("c")
        self.assertIsNone(self.ui.check)
        self.assertEqual(self.ui.tab, "9")
        self.press("enter", "c")
        self.assertIsNotNone(self.ui.check)
        self.press(*"qm19 c")
        self.assertEqual(self.ui.check["typed"], "qm19 c")
        self.assertEqual((self.quits, self.game.state["muted"], self.ui.tab), ([], False, "9"))
        self.press("backspace", "esc")
        self.assertIsNone(self.ui.check)
        self.assertEqual(self.game.state["checks"]["asked"], 0)

    def test_answering_right_and_wrong(self):
        self.game.state["checks"]["ready"] = 2
        self.press("9", "enter", "c")
        answer = self.ui.check["check"]["answers"][0]
        self.press(*answer, "enter")
        self.assertIn("Correct!", text(self.ui))
        self.assertGreaterEqual(self.game.state["crits_left"], engine.CODECHECK_CRITS)
        self.press("c", *"zzz", "enter")
        self.assertIn("Not quite.", text(self.ui))
        self.assertEqual(self.game.state["checks"]["ready"], 1)

    def test_hatching(self):
        for keys in ("7h", "7H", ["7", "enter"]):
            self.setUp()
            self.game.state["eggs"] = 1
            self.press(*keys)
            self.assertEqual((self.game.state["eggs"], len(self.game.state["pets"])), (0, 1), keys)
            self.assertIn("hatched!", text(self.ui))

    def test_extra_enter_after_hatching_keeps_your_pet(self):
        self.game.state["pets"] = {i: {"level": 1, "xp": 0.0, "stars": 0} for i in list(self.game.library.pets)[:3]}
        self.game.state["pet"] = list(self.game.state["pets"])[2]
        self.game.state["eggs"] = 2
        self.press("7", *["enter"] * 5)
        self.assertEqual(self.game.state["eggs"], 0)
        self.assertEqual(self.game.state["pet"], list(self.game.state["pets"])[2])

    def test_capital_letters_work_as_shortcuts_but_not_in_answers(self):
        self.press("M")
        self.assertTrue(self.game.state["muted"])
        self.press("9", "enter", "C", *"AbC")
        self.assertEqual(self.ui.check["typed"], "AbC")

    def test_quit_and_mute(self):
        self.press("m", "q")
        self.assertTrue(self.game.state["muted"])
        self.assertEqual(self.quits, [1])


class RawKeys(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual(parse_keys("a\x1b[A\x1b[Iq\r\x7f\x1b[O\x1b"),
                         ["a", "up", "focus", "q", "enter", "backspace", "blur", "esc"])
        self.assertEqual(parse_keys("\x1b[1;5A\x1b[200~\x01é"), ["é"])


if __name__ == "__main__":
    unittest.main()
