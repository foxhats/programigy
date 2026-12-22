"""Picks CodeChecks, marks answers, and decides when a question returns.

A right answer moves a question up a box, and each box waits twice as long as
the one before. A wrong answer sends it back to the first box.
"""

import json

from . import packs

UNLOCK_SHARE = 0.6      # part of a topic to get right before the next opens
RETRY_AFTER = 2         # questions before a missed one returns
FIRST_WAIT = 4          # questions before a correct one returns, doubling each time
MAX_BOX = 12


def is_right(check, typed):
    typed = packs.normalise_answer(typed)
    return bool(typed) and any(typed == packs.normalise_answer(a) for a in check["answers"])


def known(cards, check_id):
    return cards.get(check_id, {}).get("box", 0) > 0


def topic_progress(language, cards):
    """[(topic, known, total, open)] in teaching order."""
    rows, is_open = [], True
    for topic in language["topics"]:
        ids = [c["id"] for c in language["checks"].values() if c["topic"] == topic]
        right = sum(known(cards, i) for i in ids)
        rows.append((topic, right, len(ids), is_open))
        is_open = is_open and right >= UNLOCK_SHARE * len(ids)
    return rows


def is_mastered(language, cards, flagged=()):
    ids = [i for i in language["checks"] if i not in flagged]
    return bool(ids) and all(known(cards, i) for i in ids)


def pick(library, state, rng):
    """The next (language, check), or (None, None) if there is nothing to ask."""
    language, check = _pick(library, state, rng, state.get("last"))
    return (language, check) if check else _pick(library, state, rng, None)


def _pick(library, state, rng, skip):
    cards, asked = state["cards"], state["asked"]
    choices = []
    for language in library.codechecks.values():
        if not state["enabled"].get(language["id"]):
            continue
        open_topics = {t: n for n, (t, _, _, is_open)
                       in enumerate(topic_progress(language, cards)) if is_open}
        usable = [c for c in language["checks"].values()
                  if c["topic"] in open_topics and not _is_flagged(state, c)
                  and c["id"] != skip]
        due = [c for c in usable if c["id"] in cards and cards[c["id"]]["due"] <= asked]
        new = [c for c in usable if c["id"] not in cards]
        if due:
            best = min(due, key=lambda c: cards[c["id"]]["due"])
        elif new:
            best = min(new, key=lambda c: (open_topics[c["topic"]], c["level"], rng.random()))
        elif usable:
            best = min(usable, key=lambda c: cards[c["id"]]["due"])
        else:
            continue
        choices.append((language, best))
    return rng.choice(choices) if choices else (None, None)


def record(state, check, right):
    state["asked"] += 1
    state["last"] = check["id"]
    card = state["cards"].setdefault(check["id"], {"box": 0, "due": 0})
    if right:
        card["box"] = min(MAX_BOX, card["box"] + 1)
        card["due"] = state["asked"] + FIRST_WAIT * 2 ** (card["box"] - 1)
    else:
        card["box"] = 0
        card["due"] = state["asked"] + RETRY_AFTER


def _is_flagged(state, check):
    """A flag only lasts until the question is changed."""
    return state["flagged"].get(check["id"]) == check["hash"]


def flagged_ids(library, state):
    return {c["id"] for language in library.codechecks.values()
            for c in language["checks"].values() if _is_flagged(state, c)}


def flag(library, state, check, typed, folder=packs.PERSONAL):
    """Hide a question and list it where the player's AI can find it."""
    state["flagged"][check["id"]] = check["hash"]
    path = folder / packs.FLAGGED_FILE
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(rows, list)
    except (OSError, ValueError, AssertionError):
        rows = []
    still = flagged_ids(library, state)
    rows = [r for r in rows if isinstance(r, dict) and r.get("id") in still and r["id"] != check["id"]]
    rows.append({"id": check["id"], "code": check["code"], "accepted": check["answers"],
                 "typed": packs.clean_text(typed)[:80], "hint": check["hint"]})
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
