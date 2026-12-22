import unittest

try:
    from pynput.keyboard import Key, KeyCode
    from programigy import config, inputs
except ImportError as err:      # pynput needs an X display
    raise unittest.SkipTest(f"no display: {err}")


def char(c):
    return KeyCode.from_char(c)


class Keys(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.keys = inputs.KeyCounter(clock=lambda: self.now)

    def tap(self, key, held=0.05, after=0.05):
        self.keys.on_press(key)
        self.now += held
        self.keys.on_release(key)
        self.now += after

    def kinds(self):
        kinds = [kind for kind, _ in self.keys.queue]
        self.keys.queue.clear()
        return kinds

    def test_typing_counts_and_lone_modifiers_do_not(self):
        for key in (char("a"), char("a"), Key.space, Key.enter, Key.tab):
            self.tap(key)
        for key in (Key.shift, Key.ctrl_l, Key.alt_l, Key.up, Key.f5, Key.esc):
            self.tap(key)
        self.assertEqual(self.kinds(), ["hit"] * 5)

    def test_backspace_is_its_own_kind(self):
        self.tap(char("a"))
        self.tap(Key.backspace)
        self.assertEqual(self.kinds(), ["hit", "erase"])

    def test_holding_backspace_keeps_reporting_it(self):
        for _ in range(5):
            self.keys.on_press(Key.backspace)
            self.now += 0.03
        self.assertEqual(self.kinds(), ["erase"] * 5)

    def test_holding_a_key_counts_once(self):
        self.keys.on_press(char("a"))           # repeats without releases
        self.now += 0.5
        for _ in range(40):
            self.keys.on_press(char("a"))
            self.now += 0.03
        self.keys.on_release(char("a"))
        self.now += 0.2
        self.assertEqual(self.kinds(), ["hit"])
        self.keys.on_press(char("b"))           # repeats as release and press pairs
        self.now += 0.5
        for _ in range(40):
            self.keys.on_release(char("b"))
            self.keys.on_press(char("b"))
            self.now += 0.03
        self.assertEqual(self.kinds(), ["hit"])

    def test_fast_double_letters_still_count(self):
        for _ in range(6):
            self.tap(char("l"), held=0.03, after=0.03)
        self.assertEqual(self.kinds(), ["hit"] * 6)

    def test_letting_go_of_shift_first_does_not_jam_a_key(self):
        for _ in range(3):
            self.keys.on_press(Key.shift)
            self.keys.on_press(char("!"))
            self.keys.on_release(Key.shift)
            self.now += 0.05
            self.keys.on_release(char("1"))
            self.now += 0.05
        self.assertEqual(self.kinds(), ["hit"] * 3)

    def test_shortcuts(self):
        self.keys.on_press(Key.ctrl_l)
        self.tap(char("s"))
        self.tap(char("c"))
        self.keys.on_press(Key.alt_l)
        self.tap(char("q"))
        self.keys.on_release(Key.alt_l)
        self.keys.on_release(Key.ctrl_l)
        self.tap(char("s"))
        self.assertEqual(self.kinds(), ["finisher", "hit", "quit", "hit"])

    def test_which_key_was_pressed_is_never_passed_on(self):
        for letter in "my secret password":
            self.tap(char(letter))
        for entry in self.keys.queue:
            self.assertEqual((entry[0], type(entry[1]), len(entry)), ("hit", float, 2))
        self.now += 1
        self.tap(char("x"))
        self.assertEqual(self.keys._pressed, {})
        self.assertLessEqual(len(self.keys._released), 1)


class Windows(unittest.TestCase):
    def test_only_coding_windows_count(self):
        window = inputs.ActiveWindow.__new__(inputs.ActiveWindow)
        for name, expected in (("code Code", True), ("com.microsoft.vscode com.microsoft.VSCode", True),
                               ("gnome-terminal-server Gnome-terminal", True), ("Godot_Editor Godot", True),
                               ("robloxstudiobeta.exe robloxstudiobeta.exe", True),
                               ("Navigator firefox", False), ("steamwebhelper steam", False),
                               ("discord discord", False), ("", False)):
            window.window_class = name.lower()
            self.assertEqual(window.counts(), expected, name)
        before = config.COUNT_IN
        self.addCleanup(setattr, config, "COUNT_IN", before)
        config.COUNT_IN = ["Everywhere"]
        self.assertTrue(window.counts())


if __name__ == "__main__":
    unittest.main()
