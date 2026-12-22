"""Saving and loading, in a way that never loses progress.

The save holds totals and game progress only. It never contains which keys
were pressed.
"""

import fcntl
import json
import os
import time
from decimal import Decimal

from . import config
from .engine import new_state

VERSION = 1


class SaveError(Exception):
    """The save can't be used safely. The message is meant for the player."""


def _encode(value):
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    raise TypeError(f"can't save {type(value).__name__}")


def _decode(obj):
    if obj.keys() == {"decimal"}:
        return Decimal(obj["decimal"])
    return obj


def _fill(saved, fresh):
    """Add fields that newer versions of the game introduced."""
    for key, value in fresh.items():
        if key not in saved:
            saved[key] = value
        elif isinstance(value, dict) and value and isinstance(saved[key], dict):
            _fill(saved[key], value)
    return saved


def _read(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_hook=_decode)
    version, state = data["version"], data["state"]
    if version > VERSION:
        raise SaveError(f"{path} was made by a newer version of Programigy. "
                        "Update the game to use it.")
    # catch files that are valid JSON but not a real save
    if not (isinstance(state["stage"], int) and isinstance(state["gold"], Decimal)
            and isinstance(state["counters"], dict)):
        raise ValueError("not a Programigy save")
    return _fill(state, new_state())


class SaveFile:
    def __init__(self, folder=None):
        self.folder = folder or config.data_dir()
        self.path = self.folder / "save.json"
        self.backup = self.folder / "save.json.bak"
        self._lock = None

    def lock(self):
        """Stops two copies of the game writing to the same save."""
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = open(self.folder / "lock", "w")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock.close()
            raise SaveError("it is already running. Press Ctrl+Alt+Q to close it.") from None

    def load(self):
        """Returns (state, message). state is None when there is no save yet."""
        damaged = []
        for path in (self.path, self.backup):
            if not path.exists():
                continue
            try:
                state = _read(path)
            except SaveError:
                raise
            except Exception as err:    # any damage at all: keep the file, try the next
                kept = path.with_name(f"damaged-{time.strftime('%Y%m%d-%H%M%S')}-{path.name}")
                os.replace(path, kept)
                damaged.append(f"{kept} ({type(err).__name__})")
                continue
            if damaged:
                return state, f"Your save was damaged, so the backup was loaded. Kept: {damaged[0]}"
            return state, None
        if damaged:
            return None, f"Your save and its backup were damaged, so this is a new game. Kept: {', '.join(damaged)}"
        return None, None

    def save(self, state):
        self.folder.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_name("save.json.new")
        with open(fresh, "w", encoding="utf-8") as file:
            json.dump({"version": VERSION, "state": state}, file, default=_encode)
            file.flush()
            os.fsync(file.fileno())
        if self.path.exists():
            os.replace(self.path, self.backup)
        os.replace(fresh, self.path)
