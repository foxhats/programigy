"""Default settings.

Don't edit this file to change your own setup. Put the settings you want to
change in ~/.config/programigy/config.toml instead, using the same names:

    CORNER = "top_right"
    COUNT_IN = ["everywhere"]
"""

import os
import tomllib
from pathlib import Path

# ---------------- combo ----------------
DECAY_SECONDS = 3.0         # pause allowed before the combo resets
FADE_DURATION = 0.5         # seconds to fade out once the combo ends
RAINBOW_THRESHOLD = 100     # combo where Overdrive (the rainbow) starts
RAINBOW_SPEED = 0.6         # hue cycles per second during Overdrive

# ---------------- overlay ----------------
POLL_MS = 50                # overlay refresh rate
CORNER = "bottom_right"     # top_left, top_right, bottom_left, bottom_right
MARGIN = 40                 # distance from the screen edge
FONT_FAMILY = "Gorditas"    # falls back to your system font if not installed
LABEL_TEXT = ""             # word shown before the combo number, "" for none
SHOW_HP_BAR = True          # the thin monster health bar above the combo
POPUP_SECONDS = 1.6         # how long each popup stays
POPUPS = True               # loot, level-up and similar popups

# ---------------- sound ----------------
SOUND = True
VOLUME = 0.35               # 0.0 to 1.0
CRIT_SOUND = True           # the very quiet tick on critical hits

# ---------------- counting keys ----------------
# Keys only count while one of these windows is active. Each entry matches any
# part of the window's class name, ignoring case. To count in every window, use
# COUNT_IN = ["everywhere"]. To find a window's class, run: xprop WM_CLASS
COUNT_IN = [
    # editors
    "code", "codium", "cursor", "windsurf", "zed", "sublime_text", "kate",
    "kwrite", "gedit", "gnome-text-editor", "xed", "pluma", "mousepad",
    "geany", "emacs", "gvim", "neovide", "lapce", "jetbrains", "qtcreator",
    "eclipse", "netbeans", "arduino", "rstudio", "spyder", "thonny",
    # game engines
    "godot", "robloxstudio", "unityhub", "unity", "unrealeditor",
    # terminals
    "terminal", "konsole", "kitty", "alacritty", "wezterm", "foot", "tilix",
    "terminator", "xterm", "urxvt", "ghostty", "st-256color", "guake", "yakuake",
]


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "programigy" / "config.toml"


def load_user_config(path=None):
    """Apply the user's config.toml over the defaults. Returns problems found."""
    path = Path(path) if path else config_path()
    if not path.exists():
        return []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        return [f"{path}: could not be read ({err}). Using default settings."]

    problems = []
    for name, value in data.items():
        default = globals().get(name)
        if not name.isupper() or default is None:
            problems.append(f"config.toml: unknown setting {name}")
            continue
        if isinstance(default, float) and type(value) is int:
            value = float(value)
        if type(value) is not type(default):
            problems.append(f"config.toml: {name} should be a {type(default).__name__}")
            continue
        if name == "COUNT_IN" and not all(isinstance(v, str) for v in value):
            problems.append("config.toml: COUNT_IN should be a list of text entries")
            continue
        globals()[name] = value
    return problems


def data_dir():
    if os.environ.get("PROGRAMIGY_DATA"):
        return Path(os.environ["PROGRAMIGY_DATA"])
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "programigy"
