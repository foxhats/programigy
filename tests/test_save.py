import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from programigy import scaling as sc
from programigy.save import SaveError, SaveFile
from tests.helpers import make_game, type_keys


class Saving(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.save = SaveFile(self.folder)

    def played(self, keys=3000):
        game = make_game()
        type_keys(game, keys)
        return game

    def test_round_trip(self):
        game = self.played()
        game.state["gold"] = sc.monster_hp(100_000)
        self.save.save(game.state)
        state, note = SaveFile(self.folder).load()
        self.assertIsNone(note)
        self.assertEqual(state, game.state)
        type_keys(make_game(state=state), 200)

    def test_no_save_yet(self):
        self.assertEqual(self.save.load(), (None, None))

    def test_damaged_save_uses_the_backup_and_is_kept(self):
        game = self.played(500)
        self.save.save(game.state)
        self.save.save(game.state)
        for damage in ("", "{\"version\": 1", "[]", "{\"version\": 1, \"state\": {}}", "null"):
            with self.subTest(damage):
                self.save.path.write_text(damage)
                state, note = self.save.load()
                self.assertEqual(state["counters"], game.state["counters"])
                self.assertIn("backup", note)
                self.save.save(game.state)
        self.assertTrue(list(self.folder.glob("damaged-*")))

    def test_both_damaged_is_never_silent(self):
        self.save.path.write_text("junk")
        self.save.backup.write_text("junk")
        state, note = self.save.load()
        self.assertIsNone(state)
        self.assertIn("new game", note)
        self.assertEqual(len(list(self.folder.glob("damaged-*"))), 2)

    def test_newer_saves_are_left_alone(self):
        self.save.path.write_text(json.dumps({"version": 99, "state": {}}))
        with self.assertRaises(SaveError):
            self.save.load()
        self.assertTrue(self.save.path.exists())

    def test_missing_fields_are_filled_in(self):
        game = self.played(100)
        self.save.save(game.state)
        data = json.loads(self.save.path.read_text())
        del data["state"]["pets"], data["state"]["checks"]["flagged"]
        self.save.path.write_text(json.dumps(data))
        state, _ = self.save.load()
        self.assertEqual((state["pets"], state["checks"]["flagged"]), ({}, {}))
        self.assertIsInstance(state["gold"], Decimal)

    def test_only_one_copy_can_run(self):
        self.save.lock()
        self.addCleanup(self.save._lock.close)
        with self.assertRaises(SaveError):
            SaveFile(self.folder).lock()


if __name__ == "__main__":
    unittest.main()
