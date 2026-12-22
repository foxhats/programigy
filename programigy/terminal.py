"""Puts the terminal into full-screen mode, reads keys, and always restores it."""

import atexit
import codecs
import os
import sys
import termios

_ENTER = "\x1b[?1049h\x1b[?25l\x1b[?1004h\x1b[2J"    # own screen, no cursor, focus reports
_LEAVE = "\x1b[?1004l\x1b[?25h\x1b[0m\x1b[?1049l"

_SEQUENCES = {
    "\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left",
    "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left",
    "\x1b[H": "home", "\x1b[F": "end", "\x1b[1~": "home", "\x1b[4~": "end", "\x1b[5~": "pageup", "\x1b[6~": "pagedown",
    "\x1b[Z": "backtab", "\x1b[I": "focus", "\x1b[O": "blur",
}
_SINGLE = {"\r": "enter", "\n": "enter", "\t": "tab", "\x7f": "backspace", "\x08": "backspace"}


def parse_keys(text):
    """Turns raw terminal input into key names. Printable characters stay as they are."""
    keys, i = [], 0
    while i < len(text):
        char = text[i]
        if char == "\x1b":
            if i + 1 < len(text) and text[i + 1] in "[O":
                end = i + 2
                while end < len(text) and not ("@" <= text[end] <= "~"):
                    end += 1
                name = _SEQUENCES.get(text[i:end + 1])
                if name:
                    keys.append(name)
                i = end + 1
                continue
            keys.append("esc")
        elif char in _SINGLE:
            keys.append(_SINGLE[char])
        elif char.isprintable():
            keys.append(char)
        i += 1
    return keys


class Terminal:
    def __init__(self):
        self.fd = sys.stdin.fileno()
        self._before = None
        self._decoder = codecs.getincrementaldecoder("utf-8")("ignore")

    @staticmethod
    def available():
        try:
            return sys.stdin.isatty() and sys.stdout.isatty()
        except (AttributeError, ValueError):
            return False

    def enter(self):
        self._before = termios.tcgetattr(self.fd)
        atexit.register(self.leave)
        mode = termios.tcgetattr(self.fd)
        mode[0] &= ~(termios.IXON | termios.IXOFF)              # so Ctrl+S can't freeze the screen
        mode[3] &= ~(termios.ICANON | termios.ECHO)             # keys arrive at once, unseen
        mode[6][termios.VMIN], mode[6][termios.VTIME] = 0, 0
        termios.tcsetattr(self.fd, termios.TCSADRAIN, mode)
        self.write(_ENTER)

    def leave(self):
        if self._before is None:
            return
        before, self._before = self._before, None
        try:
            self.write(_LEAVE)
            termios.tcsetattr(self.fd, termios.TCSANOW, before)
            termios.tcflush(self.fd, termios.TCIFLUSH)
        except (OSError, termios.error, ValueError):
            pass        # the terminal window is already gone

    def read_keys(self):
        return parse_keys(self._decoder.decode(os.read(self.fd, 4096)))

    @staticmethod
    def write(text):
        sys.stdout.write(text)
        sys.stdout.flush()

    @staticmethod
    def size():
        try:
            size = os.get_terminal_size(sys.stdout.fileno())
            return max(20, size.columns), max(8, size.lines)
        except OSError:
            return 80, 24
