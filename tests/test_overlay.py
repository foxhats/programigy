import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import cairo
    from programigy import overlay
except (ImportError, ValueError) as err:
    raise unittest.SkipTest(f"no GTK: {err}")

from programigy import config, sound
from tests.helpers import make_game, type_keys


def watch(queue, seconds, events, start=100.0):
    """Runs the queue in 50 ms steps. Returns [(time, text)] for each popup shown."""
    shown, last = [], None
    for step in range(int(seconds * 20)):
        now = start + step / 20
        for kind, text, data in events(step / 20):
            queue.add(kind, text, data, now)
        queue.update(now)
        if queue.current and queue.current is not last:
            shown.append((now - start, queue.current[0]))
        last = queue.current
    return shown


class Popups(unittest.TestCase):
    def test_first_popup_is_immediate(self):
        shown = watch(overlay.PopupQueue(), 1, lambda t: [("level", "Level 2!", {})] if t == 0 else [])
        self.assertEqual(shown, [(0.0, "Level 2!")])

    def test_a_flood_stays_calm(self):
        def flood(t):
            return [("level", "Level 9!", {"amount": 1}), ("boss", "Bug defeated!", {}),
                    ("loot", "Rare: Mug", {"rarity": 2})]
        shown = watch(overlay.PopupQueue(), 120, flood)
        self.assertLessEqual(len(shown), 13)
        self.assertGreaterEqual(len(shown), 8)
        self.assertTrue(any(text.startswith("+") and "levels" in text for _, text in shown))

    def test_important_news_is_not_held_back(self):
        def events(t):
            rows = [("boss", "Bug defeated!", {})]
            return rows + [("egg", "You found an egg!", {})] if t == 5 else rows
        shown = watch(overlay.PopupQueue(), 9, events)
        self.assertIn("You found an egg!", [text for at, text in shown if at < 5.2])

    def test_loot_only_shows_when_unusual(self):
        queue = overlay.PopupQueue()
        self.assertTrue(queue._is_special(3))
        for _ in range(30):
            queue._is_special(4)
        self.assertFalse(queue._is_special(4))
        self.assertTrue(queue._is_special(6))
        self.assertFalse(overlay.PopupQueue()._is_special(1))


class Painting(unittest.TestCase):
    def test_draws_in_every_corner(self):
        self.addCleanup(setattr, config, "CORNER", config.CORNER)
        game = make_game()
        painter = overlay.Painter(game)
        type_keys(game, 120)
        painter.popups.add("content", "<b>not markup</b> & é ★", {})
        self.assertTrue(painter.update(1.0))
        painter.update(1.2)
        for corner in ("top_left", "top_right", "bottom_left", "bottom_right"):
            config.CORNER = corner
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, overlay.WIDTH, overlay.HEIGHT)
            painter.draw(cairo.Context(surface), overlay.WIDTH, overlay.HEIGHT, 1.3)
            self.assertTrue(any(surface.get_data()))

    def test_nothing_to_draw_when_idle(self):
        painter = overlay.Painter(make_game())
        self.assertFalse(painter.update(1.0))


class Sound(unittest.TestCase):
    def test_sounds_are_made_and_muting_works(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("shutil.which", lambda name: name if name == "pw-play" else None), \
                mock.patch("subprocess.Popen") as popen:
            now = [100.0]
            sounds = sound.Sounds(Path(folder), clock=lambda: now[0])
            self.assertEqual({p.stem for p in (Path(folder) / "sounds").iterdir()}, set(sound.SOUNDS))
            sounds.on_event("quest", "", {})
            self.assertEqual(popen.call_count, 1)
            command = popen.call_args.args[0]
            self.assertEqual(command[:3], ["env", "LC_ALL=C", "pw-play"])      # or 0.35 can mean 0
            self.assertIn("--media-role=Programigy", command)   # or it changes other apps' volume
            sounds.on_event("quest", "", {})            # too soon
            sounds.muted, now[0] = True, 200.0
            sounds.on_event("quest", "", {})
            self.assertEqual(popen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
