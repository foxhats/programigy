#!/usr/bin/env python3
"""Plays the real game with a pretend typist, to check the balance.

    python3 sim.py                  500,000 keystrokes, compares travelling and not
    python3 sim.py --keys 50000     a shorter run
    python3 sim.py --stress         adds packs with the strongest effects allowed

It never touches your save.
"""

import argparse
import multiprocessing
import random
import sys
import time

from programigy import packs
from programigy import scaling as sc
from programigy.effects import STATS
from programigy.engine import CLEAN_CODE, SHOP, Game

KEYS_PER_DAY = 8000
MONDAY = 1_704_096_000      # an arbitrary start date


class Typist:
    """Types in bursts, saves now and then, and opens the terminal sometimes."""

    def __init__(self, library, seed=1, travels=True, refactors=True, visits_every=1500, answers=True):
        self.rng = random.Random(seed)
        self.wall = float(MONDAY)
        self.now = 0.0
        self.game = Game(library, rng=random.Random(seed + 1), clock=lambda: self.wall)
        self.travels, self.refactors = travels, refactors
        self.visits_every, self.answers = visits_every, answers
        if answers:
            for language in library.codechecks:
                self.game.toggle_language(language)
        self.keys = 0
        self.kills = []             # keystrokes used by each normal kill
        self.popups = 0
        self.longest_quiet = 0
        self._quiet = self._since_kill = 0
        self.runs = []              # (keys, stage) at each Refactor
        self.game.on_event(self._event)

    def _event(self, kind, text, data):
        shown = kind in ("level", "boss", "egg", "pet", "quest", "achievement",
                         "codecheck_ready", "region_low")
        if shown or (kind == "loot" and data["rarity"] >= 2):
            self.popups += 1
            self.longest_quiet = max(self.longest_quiet, self._quiet)
            self._quiet = 0

    def _wait(self, seconds):
        self.now += seconds
        self.wall += seconds

    def play(self, keys):
        game, end = self.game, self.keys + keys
        while self.keys < end:
            for _ in range(max(1, int(self.rng.expovariate(1 / 45)))):
                self._key()
                self._wait(self.rng.uniform(0.08, 0.3))
            if self.rng.random() < 0.3:
                self._key(finisher=True)
            self._wait(self.rng.uniform(1, 25))
            if self.keys % KEYS_PER_DAY < 60:
                self._wait(14 * 3600)
            game.tick(self.now)

    def _key(self, finisher=False):
        game = self.game
        boss, kills = game.state["monster"]["boss"], game.state["counters"].get("kills", 0)
        game.hit(self.now, finisher)
        self.keys += 1
        self._quiet += 1
        self._since_kill += 1
        if game.state["counters"].get("kills", 0) > kills:
            if not boss:
                self.kills.append(self._since_kill)
            self._since_kill = 0
        if self.keys % self.visits_every == 0:
            self.visit()

    def visit(self):
        """What a player does in a few seconds in the terminal."""
        game, s = self.game, self.game.state
        while s["eggs"]:
            game.hatch()
        game.equip_best()
        if self.answers:
            while s["checks"]["ready"]:
                language, check = game.next_check()
                if not check:
                    break
                right = self.rng.random() < 0.7
                game.answer(language, check, check["answers"][0] if right else "?")
        if self.refactors and game.can_refactor() and s["holding"]:
            self.runs.append((self.keys, s["stage"], s["refactors"]))
            game.refactor()
            while True:
                key = min(CLEAN_CODE, key=lambda k: game.clean_cost(k) * (1 if k == "architecture" else 2.5))
                if not game.buy_clean(key):
                    break
        if self.travels and game.abundance() < 72:
            best = max(game.library.regions, key=game.abundance)
            game.travel(best)
        for key in SHOP:
            if key != "training" and game.shop_cost(key) < s["gold"] / 10:
                game.buy(key)
        game.buy_max("training")
        while True:
            open_skills = [i for i in game.library.skills if game.skill_open(i)]
            if not open_skills or not game.learn(min(open_skills, key=lambda i: s["skills"].get(i, 0))):
                break


def stress_library(library):
    """Adds the strongest legal content: full power, always active."""
    stats = list(STATS)
    rows = [{"id": f"s{n}", "slot": slot, "name": f"Stress {n}",
             "effects": [{"stat": "damage", "power": 3}, {"stat": stat, "power": 2}]}
            for n, (slot, stat) in enumerate((x, y) for x in packs.SLOTS for y in stats)]
    data = {"pack": "stress", "items": rows,
            "affixes": [{"id": r["id"], "name": "Stress", "effects": r["effects"]} for r in rows[:19]],
            "skills": [{"id": r["id"], "name": r["name"], "branch": "Stress", "effects": r["effects"]}
                       for r in rows[:19]],
            "pets": [{"id": r["id"], "forms": ["A", "B", "C", "D"], "face": "o", "effects": r["effects"]}
                     for r in rows[:19]]}
    sections, errors = packs.check_pack(data)
    assert not errors, errors
    library.add(sections, "stress")
    return library


def average(values):
    return sum(values) / len(values) if values else 0


SCENARIOS = {
    "Travelling when a region runs low": {},
    "Never travelling": {"travels": False},
    "Rarely opening the terminal, never refactoring":
        {"travels": False, "refactors": False, "answers": False, "visits_every": 20000},
}


def run(job):
    """Plays one scenario. Returns (report text, problems)."""
    name, options, keys, seed, stress = job
    library = packs.load([packs.BUILT_IN])
    typist = Typist(stress_library(library) if stress else library, seed, **options)
    lines = [f"\n{name}", f"{'keys':>9} {'stage':>7} {'level':>7} {'keys/kill':>10} "
                          f"{'refactors':>10} {'gold':>9}"]
    problems, s = [], typist.game.state
    for mark in (1000, 5000, 10000, 20000, 50000, 100000, 200000, 350000, 500000, 1000000):
        if mark > keys:
            break
        kills, refactors, stage = len(typist.kills), s["refactors"], s["stage"]
        typist.play(mark - typist.keys)
        pace = average(typist.kills[kills:])
        lines.append(f"{typist.keys:>9,} {s['stage']:>7,} {s['level']:>7,} {pace:>10.1f} "
                     f"{s['refactors']:>10} {sc.fmt(s['gold']):>9}")
        if pace > sc.MAX_KEYS_PER_KILL:
            problems.append(f"{name}: kills take {pace:.0f} keys by {mark:,}")
        if mark >= 50000 and s["refactors"] == refactors and s["stage"] <= stage:
            problems.append(f"{name}: no progress between checks at {mark:,}")
    if typist.runs:
        starts = [0] + [k for k, _, _ in typist.runs]
        gaps = [f"{(b - a) / 1000:.0f}k" for a, b in zip(starts, starts[1:])]
        lines.append(f"  keys between Refactors: {' '.join(gaps[:24])}")
    lines.append(f"  something to celebrate every {typist.keys / max(1, typist.popups):.0f} keys, "
                 f"longest gap {typist.longest_quiet:,}")
    return "\n".join(lines), problems, s["counters"]["best_stage"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keys", type=int, default=500_000)
    parser.add_argument("--stress", action="store_true")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    started = time.time()
    jobs = [(name, options, args.keys, args.seed, args.stress) for name, options in SCENARIOS.items()]
    with multiprocessing.Pool(min(len(jobs), multiprocessing.cpu_count())) as pool:
        results = pool.map(run, jobs)
    problems = []
    for text, found, _ in results:
        print(text)
        problems += found
    if results[0][2] < results[1][2] and args.keys >= 100_000:
        problems.append("travelling doesn't pay off")
    print(f"\n{'FAILED: ' + '; '.join(problems) if problems else 'Balance looks fine.'} "
          f"({time.time() - started:.0f}s)")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
