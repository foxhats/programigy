"""Loads, checks and reloads content packs.

A pack is a JSON file in content/ (built in) or my_content/ (your own). It can
hold any mix of sections. The game and validate.py both use check_pack(), so a
pack that validates will load.

Packs may come from strangers, so nothing in them is ever run, and all text is
cleaned before it reaches the terminal or the overlay.
"""

import difflib
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .effects import CONDITIONS, MAX_EFFECTS, MAX_POWER, MAX_TOTAL_POWER, STATS

ROOT = Path(__file__).resolve().parent.parent
BUILT_IN = ROOT / "content"
PERSONAL = ROOT / "my_content"
FLAGGED_FILE = "flagged_codechecks.json"
MAX_FILE_BYTES = 2_000_000

SLOTS = {"keyboard": "Keyboard", "chair": "Chair", "mug": "Mug", "charm": "Charm"}
BLANK = "____"

# Things quests and achievements can count. "peak" counters keep the highest
# value; the rest add up.
COUNTERS = {
    "keys": "keystrokes",
    "kills": "monsters squashed",
    "bosses": "bosses beaten",
    "crits": "critical hits",
    "finishers": "finishers landed",
    "overdrives": "times entering Overdrive",
    "stages": "stages cleared",
    "levels": "levels gained",
    "items": "items found",
    "rares": "Rare or better items found",
    "travels": "trips between regions",
    "eggs": "eggs hatched",
    "codechecks": "CodeChecks answered correctly",
    "quests": "quests finished",
    "days": "days played",
    "refactors": "Refactors",
    "best_combo": "best combo",
    "best_stage": "highest stage",
}
PEAK_COUNTERS = {"best_combo", "best_stage"}
# Counters that make sense as a goal for a single day.
DAILY_COUNTERS = {
    "keys", "kills", "bosses", "crits", "finishers", "overdrives", "stages",
    "levels", "items", "rares", "travels", "eggs", "codechecks", "best_combo",
}

SYNTAXES = {"cpp", "gdscript", "lua"}

# Words that are also ordinary English, so a hint may use them freely.
_COMMON_WORDS = {
    "a", "and", "as", "break", "case", "class", "continue", "do", "else", "end",
    "for", "from", "function", "if", "in", "is", "match", "new", "not", "of",
    "or", "return", "then", "this", "to", "until", "while", "with",
}

_ID = re.compile(r"[a-z0-9][a-z0-9_]{0,39}")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def clean_text(text, multiline=False):
    """Remove control and invisible direction characters."""
    keep = "\n\t" if multiline else ""
    return "".join(
        c for c in text
        if c in keep or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")
    )


class _Checker:
    """Collects problems with a pack, in words that say how to fix them."""

    def __init__(self):
        self.errors = []

    def error(self, where, message):
        self.errors.append(f"{where}: {message}")

    def keys(self, obj, where, required, optional=()):
        if not isinstance(obj, dict):
            self.error(where, "should be an object like {\"id\": ...}")
            return False
        known = set(required) | set(optional)
        for key in obj:
            if key not in known:
                self.error(where, f"unknown field \"{key}\"{suggest(key, known)}")
        missing = [k for k in required if k not in obj]
        for key in missing:
            self.error(where, f"missing \"{key}\"")
        return not missing

    def text(self, obj, key, where, limit, multiline=False, required=True):
        value = obj.get(key)
        if value is None and not required:
            return ""
        if not isinstance(value, str) or not value.strip():
            self.error(where, f"\"{key}\" should be some text")
            return ""
        value = clean_text(value, multiline)
        if len(value) > limit:
            self.error(where, f"\"{key}\" is {len(value)} characters long, the limit is {limit}")
        return value if multiline else value.strip()

    def ident(self, obj, where, key="id"):
        value = obj.get(key)
        if not isinstance(value, str) or not _ID.fullmatch(value):
            self.error(where, f"\"{key}\" should be lowercase letters, digits and _ (up to 40), "
                              f"not {json.dumps(value)[:60]}")
            return ""
        return value

    def choice(self, obj, key, where, options):
        value = obj.get(key)
        if not isinstance(value, str) or value not in options:
            self.error(where, f"\"{key}\" is {json.dumps(value)[:60]}, but should be one of: "
                              f"{', '.join(options)}")
            return ""
        return value

    def whole(self, obj, key, where, low, high, default=None):
        value = obj.get(key, default)
        if type(value) is not int or not low <= value <= high:
            self.error(where, f"\"{key}\" should be a whole number from {low} to {high}")
            return low
        return value

    def rows(self, value, where, low=1, high=500):
        if not isinstance(value, list) or not low <= len(value) <= high:
            self.error(where, f"should be a list of {low} to {high} entries")
            return []
        return value

    def effects(self, obj, where):
        rows = self.rows(obj.get("effects"), f"{where} effects", 1, MAX_EFFECTS)
        result, total = [], 0
        for n, row in enumerate(rows, 1):
            here = f"{where} effect {n}"
            if not self.keys(row, here, ("stat", "power"), ("when",)):
                continue
            stat, when = row["stat"], row.get("when")
            if not isinstance(stat, str) or stat not in STATS:
                self.error(here, f"unknown stat {json.dumps(stat)[:60]}{suggest(stat, STATS)} "
                                 f"Stats: {', '.join(STATS)}")
                continue
            if when is not None and (not isinstance(when, str) or when not in CONDITIONS):
                self.error(here, f"unknown condition {json.dumps(when)[:60]}{suggest(when, CONDITIONS)} "
                                 f"Conditions: {', '.join(CONDITIONS)}")
                continue
            points = self.whole(row, "power", here, 1, MAX_POWER)
            total += points
            effect = {"stat": stat, "power": points}
            if when:
                effect["when"] = when
            result.append(effect)
        if total > MAX_TOTAL_POWER:
            self.error(where, f"has {total} power in total, the limit is {MAX_TOTAL_POWER}")
        return result


def suggest(word, options):
    close = difflib.get_close_matches(str(word), list(options), 1)
    return f", did you mean \"{close[0]}\"?" if close else "."


# ---------------- one function per section ----------------

def _regions(c, rows, pack):
    seen = set()
    for n, row in enumerate(rows, 1):
        where = f"regions[{n}]"
        if not c.keys(row, where, ("id", "name", "flavor", "favours", "monsters", "bosses"), ("color",)):
            continue
        region = {
            "id": c.ident(row, where),
            "name": c.text(row, "name", where, 28),
            "flavor": c.text(row, "flavor", where, 90),
            "favours": c.choice(row, "favours", where, SLOTS),
            "color": row.get("color", "#8ecae6"),
        }
        if not isinstance(region["color"], str) or not _COLOR.fullmatch(region["color"]):
            c.error(where, "\"color\" should look like \"#8ecae6\"")
        for kind, low in (("monsters", 3), ("bosses", 1)):
            region[kind] = []
            for m, beast in enumerate(c.rows(row[kind], f"{where} {kind}", low, 20), 1):
                here = f"{where} {kind}[{m}]"
                if c.keys(beast, here, ("id", "name"), ("flavor",)):
                    if isinstance(beast["id"], str):
                        if beast["id"] in seen:
                            c.error(here, f"the monster id \"{clean_text(beast['id'])[:40]}\" is used twice")
                        seen.add(beast["id"])
                    region[kind].append({
                        "id": f"{pack}.{c.ident(beast, here)}",
                        "name": c.text(beast, "name", here, 26),
                        "flavor": c.text(beast, "flavor", here, 90, required=False),
                    })
        yield region


def _items(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"items[{n}]"
        if c.keys(row, where, ("id", "slot", "name", "effects"), ("flavor",)):
            yield {
                "id": c.ident(row, where),
                "slot": c.choice(row, "slot", where, SLOTS),
                "name": c.text(row, "name", where, 32),
                "flavor": c.text(row, "flavor", where, 90, required=False),
                "effects": c.effects(row, where),
            }


def _affixes(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"affixes[{n}]"
        if c.keys(row, where, ("id", "name", "effects")):
            yield {
                "id": c.ident(row, where),
                "name": c.text(row, "name", where, 18),
                "effects": c.effects(row, where),
            }


def _pets(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"pets[{n}]"
        if not c.keys(row, where, ("id", "forms", "face", "effects"), ("flavor",)):
            continue
        forms = c.rows(row["forms"], f"{where} forms", 4, 4)
        yield {
            "id": c.ident(row, where),
            "forms": [c.text({"name": f}, "name", f"{where} forms[{i}]", 24)
                      for i, f in enumerate(forms, 1)],
            "face": c.text(row, "face", where, 12),
            "flavor": c.text(row, "flavor", where, 90, required=False),
            "effects": c.effects(row, where),
        }


def _skills(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"skills[{n}]"
        if c.keys(row, where, ("id", "name", "branch", "effects"), ("flavor", "needs")):
            yield {
                "id": c.ident(row, where),
                "name": c.text(row, "name", where, 26),
                "branch": c.text(row, "branch", where, 16),
                "flavor": c.text(row, "flavor", where, 90, required=False),
                "needs": c.whole(row, "needs", where, 0, 50, 0),
                "effects": c.effects(row, where),
            }


def _quests(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"quests[{n}]"
        if c.keys(row, where, ("id", "name", "counts", "min_goal"), ("size",)):
            yield {
                "id": c.ident(row, where),
                "name": c.text(row, "name", where, 32),
                "counts": c.choice(row, "counts", where, sorted(DAILY_COUNTERS)),
                "min_goal": c.whole(row, "min_goal", where, 1, 100_000),
                "size": c.whole(row, "size", where, 1, 3, 2),
            }


def _achievements(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"achievements[{n}]"
        if c.keys(row, where, ("id", "name", "counts", "first_goal", "title")):
            yield {
                "id": c.ident(row, where),
                "name": c.text(row, "name", where, 32),
                "counts": c.choice(row, "counts", where, sorted(COUNTERS)),
                "first_goal": c.whole(row, "first_goal", where, 1, 1_000_000),
                "title": c.text(row, "title", where, 26),
            }


def _prefixes(c, rows, pack):
    for n, row in enumerate(rows, 1):
        where = f"prefixes[{n}]"
        if c.keys(row, where, ("id", "name")):
            yield {"id": c.ident(row, where), "name": c.text(row, "name", where, 16)}


def normalise_answer(text):
    return " ".join(text.split())


def hint_gives_away(hint, answer):
    """True if the hint contains the answer itself."""
    answer = normalise_answer(answer)
    if re.fullmatch(r"\w+", answer):
        if answer.lower() in _COMMON_WORDS:
            return re.search(rf"[`'\"]{re.escape(answer)}[`'\"]", hint) is not None
        return re.search(rf"(?<!\w){re.escape(answer)}(?!\w)", hint) is not None
    return len(answer) > 1 and answer in hint


def _codechecks(c, section, pack):
    where = "codechecks"
    if not c.keys(section, where, ("language", "name", "topics", "checks"), ("syntax",)):
        return
    language = c.ident(section, where, "language")
    name = c.text(section, "name", where, 24)
    syntax = section.get("syntax")
    if syntax is not None and (not isinstance(syntax, str) or syntax not in SYNTAXES):
        c.error(where, f"\"syntax\" can only be {', '.join(sorted(SYNTAXES))}. Leave it out for other languages")
    topics = [c.text({"name": t}, "name", f"{where} topics[{i}]", 28)
              for i, t in enumerate(c.rows(section["topics"], f"{where} topics", 1, 40), 1)]
    if len(set(topics)) != len(topics):
        c.error(where, "the same topic is listed twice")
    checks, used = [], set()
    for n, row in enumerate(c.rows(section["checks"], f"{where} checks"), 1):
        here = f"checks[{n}]"
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            here += f" ({clean_text(row['id'])[:40]})"
        if not c.keys(row, here, ("id", "topic", "level", "code", "answers", "hint", "explain"),
                      ("scope", "setup")):
            continue
        code = c.text(row, "code", here, 400, multiline=True).strip("\n")
        if code.count(BLANK) != 1 or "_____" in code:
            c.error(here, f"\"code\" needs exactly one blank, written as {BLANK} (4 underscores)")
        lines = code.split("\n")
        if len(lines) > 8 or max(map(len, lines)) > 68:
            c.error(here, "\"code\" should be at most 8 lines of 68 characters")
        answers = [c.text({"answer": a}, "answer", f"{here} answers[{i}]", 40)
                   for i, a in enumerate(c.rows(row["answers"], f"{here} answers", 1, 12), 1)]
        hint = c.text(row, "hint", here, 140)
        for answer in answers:
            if answer and hint_gives_away(hint, answer):
                c.error(here, f"the hint contains the answer \"{answer}\". Describe it instead")
        topic = row["topic"]
        if topic not in topics:
            c.error(here, f"topic {json.dumps(topic)[:60]} is not in \"topics\"{suggest(topic, topics)}")
        check_id = c.ident(row, here)
        if check_id in used:
            c.error(here, "this id is used twice")
        used.add(check_id)
        checks.append({
            "id": f"{pack}.{check_id}",
            "topic": topic,
            "level": c.whole(row, "level", here, 1, 3),
            "code": code,
            "answers": answers,
            "hint": hint,
            "explain": c.text(row, "explain", here, 200),
            "scope": c.choice({"scope": row.get("scope", "body")}, "scope", here, ("body", "file")),
            "setup": c.text(row, "setup", here, 600, multiline=True, required=False),
            "hash": hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:16],
        })
    for topic in topics:
        if not any(check["topic"] == topic for check in checks):
            c.error(where, f"topic \"{topic}\" has no checks")
    yield {"id": language, "name": name, "syntax": syntax, "topics": topics, "checks": checks}


SECTIONS = {
    "regions": _regions, "items": _items, "affixes": _affixes, "pets": _pets,
    "skills": _skills, "quests": _quests, "achievements": _achievements,
    "prefixes": _prefixes, "codechecks": _codechecks,
}


def check_pack(data):
    """Returns (sections, errors). Only use the sections if errors is empty."""
    c = _Checker()
    if not isinstance(data, dict):
        return {}, ["the file should hold one JSON object: {\"pack\": \"my_pack\", ...}"]
    c.keys(data, "pack", ("pack",), ("author", "about", *SECTIONS))
    pack = c.ident(data, "pack", "pack") if "pack" in data else ""
    for key in ("author", "about"):
        c.text(data, key, "pack", 200, required=False)
    if not any(section in data for section in SECTIONS):
        c.error("pack", f"nothing in it. Add at least one of: {', '.join(SECTIONS)}")

    result = {}
    for section, build in SECTIONS.items():
        if section not in data:
            continue
        rows = data[section] if section == "codechecks" else c.rows(data[section], section)
        built = list(build(c, rows, pack))
        if section != "codechecks":
            ids = [row["id"] for row in built if row["id"]]
            for twice in sorted({i for i in ids if ids.count(i) > 1}):
                c.error(section, f"the id \"{twice}\" is used twice")
            for row in built:
                row["id"] = f"{pack}.{row['id']}"
        result[section] = built
    return result, c.errors


def read_pack(path):
    """Returns (sections, errors) for a file, whatever is in it."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return {}, ["the file is larger than 2 MB"]
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        return {}, [f"not valid JSON: {err.msg} at line {err.lineno}, column {err.colno}"]
    except (OSError, UnicodeDecodeError, RecursionError, ValueError) as err:
        return {}, [f"could not be read: {err}"]
    return check_pack(data)


def pack_files(folders=None):
    files = []
    for folder in folders or (BUILT_IN, PERSONAL):
        if folder.is_dir():
            files += sorted(p for p in folder.rglob("*.json")
                            if p.name != FLAGGED_FILE and p.is_file())
    return files


@dataclass
class Library:
    """Everything the loaded packs contain, by full id."""
    regions: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    affixes: dict = field(default_factory=dict)
    pets: dict = field(default_factory=dict)
    skills: dict = field(default_factory=dict)
    quests: dict = field(default_factory=dict)
    achievements: dict = field(default_factory=dict)
    prefixes: dict = field(default_factory=dict)
    codechecks: dict = field(default_factory=dict)      # language id -> language
    problems: list = field(default_factory=list)        # "file: message"

    def add(self, sections, source):
        for section, rows in sections.items():
            if section == "codechecks":
                for language in rows:
                    self._add_language(language, source)
                continue
            store = getattr(self, section)
            for row in rows:
                if row["id"] in store:
                    self.problems.append(f"{source}: {section} \"{row['id']}\" already exists, skipped")
                else:
                    store[row["id"]] = row

    def _add_language(self, new, source):
        """Packs for the same language are joined into one."""
        old = self.codechecks.get(new["id"])
        if old is None:
            self.codechecks[new["id"]] = {**new, "topics": list(new["topics"]),
                                          "checks": {k["id"]: k for k in new["checks"]}}
            return
        old["topics"] += [t for t in new["topics"] if t not in old["topics"]]
        for check in new["checks"]:
            if check["id"] in old["checks"]:
                self.problems.append(f"{source}: CodeCheck \"{check['id']}\" already exists, skipped")
            else:
                old["checks"][check["id"]] = check

    def monsters(self):
        return {beast["id"]: beast for region in self.regions.values()
                for beast in region["monsters"] + region["bosses"]}

    def find_check(self, check_id):
        for language in self.codechecks.values():
            if check_id in language["checks"]:
                return language, language["checks"][check_id]
        return None, None


def load(folders=None):
    library = Library()
    for path in pack_files(folders):
        try:
            source = str(path.relative_to(ROOT))
        except ValueError:
            source = path.name
        sections, errors = read_pack(path)
        if errors:
            more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
            library.problems.append(f"{source}: {errors[0]}{more}")
        else:
            library.add(sections, source)
    return library


def fingerprint(folders=None):
    """Changes whenever a pack file is added, edited or removed."""
    marks = []
    for path in pack_files(folders):
        try:
            info = path.stat()
        except OSError:
            continue
        marks.append((str(path), info.st_mtime_ns, info.st_size))
    return tuple(marks)
