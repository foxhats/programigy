"""Counts keystrokes, and works out whether they should count.

This is the only file that sees your keys. All it passes on is "a key was
pressed", "backspace was pressed" or "Ctrl+S was pressed". No key is ever saved,
logged or sent.
"""

import collections
import time

from pynput import keyboard
from Xlib import X, display, error

from . import config

HIT, ERASE, FINISHER, QUIT = "hit", "erase", "finisher", "quit"

REPEAT_GAP = 0.015      # a held key can be "released" and pressed again this fast
REPEAT_DELAY = 0.75     # longest wait before a held key starts repeating

_COUNTED = {keyboard.Key.space, keyboard.Key.enter, keyboard.Key.tab}
_CTRL = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r}
_ALT = {keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r}


class KeyCounter:
    """Turns key events into HIT, ERASE, FINISHER and QUIT, waiting in self.queue.

    on_press and on_release run on pynput's own thread, so they only add to the
    queue. The game empties it from the main loop.
    """

    def __init__(self, clock=time.monotonic):
        self.queue = collections.deque()
        self.clock = clock
        self._mods = set()
        self._pressed = {}      # key -> time, only for keys held right now
        self._released = {}     # key -> time, only for the last moment
        self._listener = None

    def start(self):
        self._listener = keyboard.Listener(on_press=self.on_press, on_release=self.on_release)
        self._listener.start()

    def stop(self):
        if self._listener:
            self._listener.stop()

    @staticmethod
    def _name(key):
        """The key without Shift, so 'a' and 'A' are the same key."""
        char = getattr(key, "char", None)
        return char.lower() if char else key

    def _is_repeat(self, name, now):
        held = name in self._pressed and now - self._pressed[name] < REPEAT_DELAY
        bounced = now - self._released.get(name, -1) < REPEAT_GAP
        self._pressed[name] = now
        return held or bounced

    def on_press(self, key):
        if key in _CTRL:
            self._mods.add("ctrl")
        elif key in _ALT:
            self._mods.add("alt")
        name, now = self._name(key), self.clock()
        repeat = self._is_repeat(name, now)
        if key == keyboard.Key.backspace:
            self.queue.append((ERASE, now))     # held too: it only keeps the combo going
            return
        if repeat:
            return
        if name == "q" and {"ctrl", "alt"} <= self._mods:
            self.queue.append((QUIT, now))
        elif name == "s" and self._mods == {"ctrl"}:
            self.queue.append((FINISHER, now))
        elif isinstance(name, str) or key in _COUNTED:
            self.queue.append((HIT, now))

    def on_release(self, key):
        if key in _CTRL:
            self._mods.discard("ctrl")
        elif key in _ALT:
            self._mods.discard("alt")
        name, now = self._name(key), self.clock()
        if name in self._pressed:
            del self._pressed[name]
        else:
            self._pressed.clear()   # Shift changed mid-press, so start afresh
        self._released = {k: t for k, t in self._released.items() if now - t < REPEAT_GAP}
        self._released[name] = now


class ActiveWindow:
    """Knows which kind of window you're typing in, by its class name only."""

    def __init__(self):
        self._display = display.Display()
        self._root = self._display.screen().root
        self._active = self._display.intern_atom("_NET_ACTIVE_WINDOW")
        self.window_id = None
        self.window_class = ""
        self.poll()

    def poll(self):
        try:
            prop = self._root.get_full_property(self._active, X.AnyPropertyType)
            window_id = prop.value[0] if prop and len(prop.value) else 0
            if window_id != self.window_id:
                self.window_id = window_id
                self.window_class = self._class_of(window_id)
        except (error.XError, error.ConnectionClosedError):
            self.window_id, self.window_class = None, ""

    def _class_of(self, window_id):
        if not window_id:
            return ""
        names = self._display.create_resource_object("window", window_id).get_wm_class()
        return " ".join(names).lower() if names else ""

    def counts(self):
        wanted = [name.lower() for name in config.COUNT_IN]
        return "everywhere" in wanted or any(name in self.window_class for name in wanted if name)
