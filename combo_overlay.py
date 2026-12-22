#!/usr/bin/env python3
"""
Programigy: an endless bug-hunting RPG that runs on your typing.

Every key you press while coding hits a monster. The corner of your screen
shows your combo, and this terminal is where you spend what you win.

Needs Linux with an X11 session (not Wayland). See README.md for setup.

Run:
    python3 combo_overlay.py

Quit:
    Ctrl+Alt+Q anywhere, or q in this terminal
"""

import argparse
import os
import signal
import sys
import time

SAVE_EVERY = 30             # seconds
IMPORTANT = {"refactor", "pet", "quest", "achievement", "mastery"}      # save soon after these
PACK_CHECK_EVERY = 3        # seconds


def stop(message):
    sys.exit(f"Programigy: {message}")


def check_system():
    if not sys.platform.startswith("linux"):
        stop("only Linux with X11 is supported, because of how the overlay and key counter work.")
    if sys.version_info < (3, 11):
        stop("needs Python 3.11 or newer.")
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        stop("this is a Wayland session, which doesn't let apps count keys in other windows.\n"
             "Log out and pick an X11 (or \"Xorg\") session on the login screen, then try again.")
    if not os.environ.get("DISPLAY"):
        stop("no X11 display found. Start it from a terminal on your desktop.")


def main():
    parser = argparse.ArgumentParser(description="An endless bug-hunting RPG that runs on your typing.")
    parser.add_argument("--no-terminal", action="store_true", help="only show the overlay")
    parser.add_argument("--no-overlay", action="store_true", help="only show the terminal")
    args = parser.parse_args()
    check_system()

    try:
        from gi.repository import GLib
        from programigy import config, inputs, packs
        from programigy.engine import Game
        from programigy.save import SaveError, SaveFile
        from programigy.sound import Sounds
        from programigy.terminal import Terminal
        from programigy.tui import Tui
        problems = config.load_user_config()        # before anything reads the settings
        from programigy import overlay as overlay_module
        from gi.repository import Gtk
    except (ImportError, ValueError) as err:
        stop(f"something it needs is missing ({err}). Install it with:\n"
             "    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-rich\n"
             "    pip install --user --break-system-packages pynput")

    save = SaveFile()
    try:
        save.lock()
        state, note = save.load()
    except SaveError as err:
        stop(str(err))
    except OSError as err:
        stop(f"can't use the save folder: {err}")

    game = Game(packs.load(), state=state)
    sounds = Sounds(save.folder)
    sounds.muted = game.state["muted"]
    game.on_event(sounds.on_event)
    keys = inputs.KeyCounter()
    window = inputs.ActiveWindow()
    own_window = window.window_id                   # the terminal this was started from
    overlay = None if args.no_overlay else overlay_module.Overlay(game)

    terminal = tui = None
    if not args.no_terminal and Terminal.available():
        terminal, tui = Terminal(), Tui(game, sounds, on_quit=Gtk.main_quit)
        tui.problems = problems
        if note:
            tui.say(note, "#ffb454")
        elif game.library.problems or problems:
            count = len(game.library.problems) + len(problems)
            tui.say(f"{count} content or settings problem{'s' * (count != 1)}. Details in Stats (0)", "#ffb454")
    else:
        for text in filter(None, [note, *problems, *game.library.problems]):
            print(f"Programigy: {text}", file=sys.stderr)
        print("Programigy is running. Press Ctrl+Alt+Q to quit.")
    if overlay and not overlay.transparent:
        warning = "Your desktop has no compositor, so the overlay will have a black background"
        tui.say(warning, "#ffb454") if tui else print(f"Programigy: {warning}", file=sys.stderr)

    last_save, save_soon = time.monotonic(), False
    marks = packs.fingerprint()

    def note_important(kind, _text, _data):
        nonlocal save_soon
        save_soon = save_soon or kind in IMPORTANT
    game.on_event(note_important)

    def in_game_terminal():
        if not tui:
            return False
        if tui.focused is None:     # this terminal doesn't report focus
            return window.window_id == own_window
        return tui.focused

    def save_now():
        nonlocal last_save, save_soon
        last_save, save_soon = time.monotonic(), False
        try:
            save.save(game.state)
        except OSError as err:
            if tui:
                tui.say(f"Couldn't save: {err}", "#ef476f")

    def every_frame():
        now = time.monotonic()
        counting = window.counts() and not in_game_terminal()
        while keys.queue:
            kind, moment = keys.queue.popleft()
            if kind == inputs.QUIT:
                Gtk.main_quit()
                return False
            if counting and kind == inputs.ERASE:
                game.keep_combo(moment)
            elif counting:
                game.hit(moment, finisher=kind == inputs.FINISHER)
                if tui:
                    tui.dirty = True
        had_combo = game.combo
        game.tick(now)
        if tui and had_combo and not game.combo:
            tui.dirty = True
        if overlay:
            overlay.refresh(now)
        if tui:
            tui.draw_if_needed(terminal)
        if now - last_save > (5 if save_soon else SAVE_EVERY):
            save_now()
        return True

    def every_half_second():
        window.poll()
        return True

    def every_few_seconds():
        nonlocal marks
        fresh = packs.fingerprint()
        if fresh != marks:
            marks = fresh
            library = packs.load()
            game.use_library(library)
            if tui:
                tui.dirty = True
                if library.problems:
                    tui.say(library.problems[0], "#ffb454")
        return True

    def read_terminal(_fd, condition):
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            Gtk.main_quit()
            return False
        for key in terminal.read_keys():
            tui.key(key)
        return True

    def leave(*_):
        Gtk.main_quit()
        return True

    def guarded(function):
        """GTK prints errors and carries on, which would hide them. Stop instead."""
        def run(*values):
            try:
                return function(*values)
            except Exception as err:
                crash.append(err)
                Gtk.main_quit()
                return False
        return run

    crash = []
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, number, leave)
    GLib.timeout_add(config.POLL_MS, guarded(every_frame))
    GLib.timeout_add(500, guarded(every_half_second))
    GLib.timeout_add_seconds(PACK_CHECK_EVERY, guarded(every_few_seconds))

    try:
        if terminal:
            terminal.enter()
            GLib.io_add_watch(terminal.fd, GLib.PRIORITY_DEFAULT,
                              GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, guarded(read_terminal))
            signal.signal(signal.SIGWINCH, lambda *_: setattr(tui, "dirty", True))
        keys.start()
        Gtk.main()
    finally:
        keys.stop()
        if terminal:
            terminal.leave()
        save_now()
    if crash:
        raise crash[0]
    print("Saved. See you next time!")


if __name__ == "__main__":
    main()
