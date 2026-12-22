import random

from programigy import packs
from programigy.engine import Game

START = 1_704_110_400.0     # a Monday at midday, UTC


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now


def make_game(library=None, seed=1, state=None):
    clock = Clock()
    game = Game(library or packs.load([packs.BUILT_IN]), state=state, rng=random.Random(seed), clock=clock)
    game.test_clock = clock
    game.events = []
    game.on_event(lambda kind, text, data: game.events.append((kind, text, data)))
    return game


def type_keys(game, count, start=0.0, gap=0.1):
    now = start
    for _ in range(count):
        now += gap
        game.hit(now)
    return now


def item(slot="keyboard", level=1, rarity=0, base=None, affixes=(), uid=999):
    return {"uid": uid, "slot": slot, "level": level, "rarity": rarity, "base": base,
            "affixes": list(affixes)}


def codecheck_pack(count=5, topics=("One", "Two"), language="demo"):
    return {"pack": f"{language}_pack", "codechecks": {
        "language": language, "name": language.title(), "topics": list(topics),
        "checks": [{"id": f"{t.lower()}_{n}", "topic": t, "level": 1, "code": "____ = 1",
                    "answers": [f"answer{n}"], "hint": "A clue.", "explain": "Because."}
                   for t in topics for n in range(count)]}}
