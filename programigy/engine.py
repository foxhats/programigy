"""The game itself. Knows nothing about windows, terminals or real keys.

Call hit() for every keystroke and tick() now and then. Listen for what
happened with on_event(). Everything worth saving is in game.state.
"""

import collections
import copy
import datetime
import math
import random
import time
from decimal import Decimal

from . import codechecks, config, effects, packs
from . import scaling as sc

# ---------------- rarity ----------------
RARITIES = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythic"]
MYTHIC = 5
RARE = 2
RARITY_POWER = [1.0, 1.04, 1.09, 1.16, 1.26, 1.40]      # damage per slot
RARITY_EFFECTS = [1.0, 1.15, 1.3, 1.5, 1.75, 2.0]       # strength of its effects
RARITY_AFFIXES = [0, 1, 1, 2, 2, 3]
RARITY_STEP = [0.45, 0.40, 0.35, 0.30, 0.22]            # chance to go one better
STAR_STEP = 0.18                                        # chance of each star after Mythic
STAR_POWER = 0.06
STAR_EFFECTS = 0.10

# ---------------- pacing ----------------
CRIT_CHANCE = 0.05
CRIT_DAMAGE = 1.0           # extra damage on a crit, so x2
OVERDRIVE_CRIT = 0.15
OVERDRIVE_LUCK = 0.5
FINISHER_HITS = 10
FINISHER_COOLDOWN = 8.0
RESTED_AFTER = 600          # seconds away
RESTED_KEYS = 150
RESTED_XP = 0.5
DROP_CHANCE = 0.08
BOSS_DROP_CHANCE = 0.75
EGG_CHANCE = 0.08           # per boss
BAG_SIZE = 30
WORTH_KEEPING = 1.0         # percent better than what you wear

ABUNDANCE_DROP = 4.0        # points lost per stage cleared
ABUNDANCE_SHARED = 7.0      # points shared between the other regions
ABUNDANCE_FLOOR = 40.0

CODECHECK_KILLS = 25
CODECHECK_MAX = 5
CODECHECK_CRITS = 25

REFACTOR_STAGE = 50         # needed for the first Refactor
REFACTOR_STEP = 30          # extra stages needed for each one after that
REFACTOR_REWARD = 20        # Clean Code from the first Refactor
REFACTOR_GROWTH = 2.4       # how much more each later Refactor pays
BLITZ = 10                  # most stages skipped at once while one-shotting
QUESTS_PER_DAY = 3
QUEST_SHARE = {1: 0.25, 2: 0.45, 3: 0.7}    # part of a usual day, by quest size

# Bought with gold. "training" multiplies damage, the rest add an effect.
SHOP = {
    "training": ("Typing Drills", "damage", 20, sc.TRAINING_COST_GROWTH),
    "espresso": ("Double Espresso", "crit_damage", 150, 1.6),
    "magnet": ("Coin Magnet", "gold", 150, 1.6),
    "textbook": ("Heavy Textbook", "xp", 150, 1.6),
    "clover": ("Four-Leaf Semicolon", "luck", 150, 1.6),
}
SHOP_STEP = 0.03
MYSTERY_BOX_STAGES = 2      # price in stages of gold
EGG_STAGES = 4
EGG_PRICE_GROWTH = 1.3

# Bought with Clean Code, kept forever. "architecture" multiplies damage.
CLEAN_CODE = {
    "architecture": ("Clean Architecture", "damage", 0.25),
    "docs": ("Good Documentation", "xp", 0.15),
    "income": ("Passive Income", "gold", 0.15),
    "commits": ("Lucky Commits", "luck", 0.15),
    "coverage": ("Full Test Coverage", "codecheck_crits", 0.15),
}
CLEAN_CODE_COST = 5
CLEAN_CODE_COST_GROWTH = 1.35

PET_FORMS_AT = (10, 25, 50)
PET_BENCH = 0.10            # share of its bonus an inactive pet still gives

DEFAULT_TITLE = "Junior Bug Slayer"


def new_state():
    return {
        "stage": 1, "kill": 0, "monster": None, "holding": False,
        "level": 1, "xp": Decimal(0), "gold": Decimal(0), "skill_points": 0,
        "gear": {slot: None for slot in packs.SLOTS}, "bag": [], "next_item": 1,
        "auto_equip": False,
        "shop": {}, "eggs_bought": 0, "skills": {},
        "pets": {}, "pet": None, "eggs": 0,
        "region": None, "abundance": {}, "warned_low": False,
        "quests": [], "quests_done_today": 0, "day": None, "streak": 0,
        "today": {}, "pace": {},
        "counters": {}, "achievements": {}, "bestiary": {}, "found": [],
        "title": None,
        "checks": {"enabled": {}, "charge": 0.0, "ready": 0, "streak": 0, "asked": 0,
                   "last": None, "cards": {}, "mastery": {}, "flagged": {}, "answered": 0},
        "crits_left": 0, "rested_left": 0, "last_key": 0.0,
        "refactors": 0, "clean_code": 0, "clean": {}, "told_refactor": False,
        "muted": False,
        "gold_earned": Decimal(0),
    }


def rarity_name(rarity):
    return RARITIES[rarity] if rarity <= MYTHIC else f"Mythic ★{rarity - MYTHIC}"


def rarity_power(rarity):
    if rarity <= MYTHIC:
        return RARITY_POWER[rarity]
    return RARITY_POWER[MYTHIC] + STAR_POWER * (rarity - MYTHIC)


def rarity_effects(rarity):
    if rarity <= MYTHIC:
        return RARITY_EFFECTS[rarity]
    return RARITY_EFFECTS[MYTHIC] + STAR_EFFECTS * (rarity - MYTHIC)


def pet_xp_needed(level):
    return 4 * level ** 1.3


def mastery_needed(level):
    return 6 * level ** 1.2


def goal_tier(amount, first_goal):
    """How many of first_goal, x10, x100 ... have been reached."""
    tier = 0
    while amount >= first_goal * 10 ** tier:
        tier += 1
    return tier


class Game:
    def __init__(self, library, state=None, rng=None, clock=time.time):
        self.library = library
        self.state = state or new_state()
        self.rng = rng or random.Random()
        self.clock = clock
        self.combo = 0
        self.in_overdrive = False
        self.last_hit = None            # monotonic time of the last keystroke
        self.finisher_ready_at = 0.0
        self.log = collections.deque(maxlen=60)
        self._listeners = []
        self._calendar = (0.0, frozenset())
        self._refresh()
        if self.state["region"] not in library.regions:
            self.state["region"] = next(iter(library.regions), None)
        if self.state["monster"] is None:
            self._spawn()

    # ---------------- events ----------------
    def on_event(self, listener):
        self._listeners.append(listener)

    def _emit(self, kind, text="", **data):
        if text:
            self.log.append((kind, text, data))
        for listener in self._listeners:
            listener(kind, text, data)

    # ---------------- bonuses ----------------
    def _sources(self):
        """Every (effect list, scale) the hero currently has."""
        s, lib = self.state, self.library
        for item in s["gear"].values():
            if item:
                yield self.item_effects(item), rarity_effects(item["rarity"])
        for skill_id, rank in s["skills"].items():
            if skill_id in lib.skills:
                yield lib.skills[skill_id]["effects"], rank
        for pet_id, pet in s["pets"].items():
            if pet_id in lib.pets:
                share = 1.0 if pet_id == s["pet"] else PET_BENCH
                yield lib.pets[pet_id]["effects"], share * self.pet_scale(pet)

    def _refresh(self):
        """Work out all bonuses again. Call after anything that changes them."""
        s = self.state
        flat = collections.defaultdict(float)
        conditional = collections.defaultdict(list)
        for rows, scale in self._sources():
            for effect in rows:
                amount = effects.value(effect, scale)
                if effect.get("when"):
                    conditional[effect["stat"]].append((effect["when"], amount))
                else:
                    flat[effect["stat"]] += amount
        for key, rank in s["shop"].items():
            if key in SHOP and key != "training":
                flat[SHOP[key][1]] += SHOP_STEP * rank
        for key, rank in s["clean"].items():
            if key in CLEAN_CODE and key != "architecture":
                flat[CLEAN_CODE[key][1]] += CLEAN_CODE[key][2] * rank
        tiers = sum(s["achievements"].values())
        flat["damage"] += 0.01 * tiers + 0.005 * self.bestiary_tiers()
        flat["gold"] += 0.01 * tiers
        flat["xp"] += 0.01 * s["streak"]
        flat["crit_damage"] += 0.02 * sum(m["level"] - 1 for m in s["checks"]["mastery"].values())
        self._flat, self._conditional = flat, conditional

        log = math.log10(sc.BASE_DAMAGE)
        log += s["shop"].get("training", 0) * math.log10(sc.TRAINING_GROWTH)
        log += (s["level"] - 1) * math.log10(sc.LEVEL_GROWTH)
        log += s["clean"].get("architecture", 0) * math.log10(1 + CLEAN_CODE["architecture"][2])
        log += sum(self.item_power(i) for i in s["gear"].values() if i)
        self.power_log = log
        self.power = sc.from_log10(log)
        self._achievement_goals()

    def bonus(self, stat, active=frozenset()):
        total = self._flat.get(stat, 0.0)
        for when, amount in self._conditional.get(stat, ()):
            if when in active:
                total += amount
        return total

    def conditions(self):
        s, m = self.state, self.state["monster"]
        active = set(self._time_conditions())
        if m["boss"]:
            active.add("boss")
        if m["hp"] * 10 < m["max"] * 3:
            active.add("wounded")
        elif m["hp"] * 10 > m["max"] * 9:
            active.add("fresh")
        if self.combo >= 50:
            active.add("combo_50")
        if s["rested_left"] > 0:
            active.add("rested")
        if s["crits_left"] > 0:
            active.add("codecheck")
        abundance = self.abundance()
        if abundance > 80:
            active.add("high_abundance")
        elif abundance < 60:
            active.add("low_abundance")
        if self.combo >= self.overdrive_at(active):
            active.add("overdrive")
        return active

    def _time_conditions(self):
        now = self.clock()
        if not 0 <= now - self._calendar[0] < 60:
            moment = datetime.datetime.fromtimestamp(now)
            active = set()
            if moment.hour >= 22 or moment.hour < 5:
                active.add("night")
            if moment.weekday() >= 5:
                active.add("weekend")
            self._calendar = (now, frozenset(active))
        return self._calendar[1]

    def overdrive_at(self, active=frozenset()):
        shorter = sc.diminish(self.bonus("overdrive_start", active))
        return max(20, round(config.RAINBOW_THRESHOLD * shorter))

    def combo_time(self):
        return config.DECAY_SECONDS + sc.soft_cap(self.bonus("combo_time"), 7)

    def finisher_cooldown(self):
        return max(1.0, FINISHER_COOLDOWN * sc.diminish(self.bonus("finisher_speed")))

    def crit_chance(self, active=frozenset()):
        extra = OVERDRIVE_CRIT if "overdrive" in active else 0
        return CRIT_CHANCE + extra + self.bonus("crit_chance", active)

    def crit_damage(self, active=frozenset()):
        return CRIT_DAMAGE + self.bonus("crit_damage", active)

    def keys_to_kill(self, stage):
        """Average keystrokes for a normal monster, with no combo at all."""
        average = (1 + self.bonus("damage")) * (1 + self.crit_chance() * self.crit_damage())
        return float(min(Decimal(10**9), sc.monster_hp(stage) / (self.power * Decimal(average))))

    # ---------------- playing ----------------
    def hit(self, now, finisher=False):
        """One keystroke. now is a time.monotonic() value."""
        s = self.state
        self._new_day()
        self._rest()
        if self.last_hit is not None and now - self.last_hit > self.combo_time():
            self._end_combo()
        self.last_hit = now
        self.combo += 1
        self._count("keys")
        self._count("best_combo", self.combo)

        active = self.conditions()
        if "overdrive" in active and not self.in_overdrive:
            self.in_overdrive = True
            self._count("overdrives")
            self._emit("overdrive", "Overdrive! More crits, better drops")

        combo = 1 + (sc.combo_multiplier(self.combo) - 1) * (1 + self.bonus("combo_power", active))
        multiplier = (1 + self.bonus("damage", active)) * combo * self.rng.uniform(0.9, 1.1)
        if finisher and now >= self.finisher_ready_at:
            self.finisher_ready_at = now + self.finisher_cooldown()
            multiplier *= FINISHER_HITS * (1 + self.bonus("finisher", active))
            self._count("finishers")
            self._emit("finisher")

        chance = self.crit_chance(active)
        crit = math.floor(chance) + (self.rng.random() < chance % 1)
        if s["crits_left"] > 0:
            s["crits_left"] -= 1
            crit = max(1, crit)
        if crit:
            multiplier *= 1 + crit * self.crit_damage(active)
            self._count("crits")
            self._emit("crit", tier=crit)

        self._strike(self.power * Decimal(multiplier), active)
        if s["rested_left"] > 0:
            s["rested_left"] -= 1

    def keep_combo(self, now):
        """Backspace: restarts the combo's timer and does nothing else."""
        self.tick(now)
        if self.combo:
            self.last_hit = now

    def tick(self, now):
        """Lets the combo run out. Call a few times a second."""
        if self.combo and now - self.last_hit > self.combo_time():
            self._end_combo()

    def _end_combo(self):
        self.combo = 0
        self.in_overdrive = False

    def _rest(self):
        s, now = self.state, self.clock()
        if s["last_key"] and now - s["last_key"] >= RESTED_AFTER:
            s["rested_left"] = round(RESTED_KEYS * (1 + self.bonus("rested")))
            self._emit("rested", f"Welcome back! +{RESTED_XP:.0%} XP for {s['rested_left']} keys")
        s["last_key"] = now

    def _strike(self, damage, active):
        monster = self.state["monster"]
        monster["hp"] -= damage
        if monster["hp"] <= 0:
            left_over = -monster["hp"]
            self._kill(active)
            fresh = self.state["monster"]
            fresh["hp"] = max(Decimal(1), fresh["max"] - left_over)

    def _kill(self, active):
        s, monster = self.state, self.state["monster"]
        boss, share = monster["boss"], self.abundance() / 100
        luck = self.bonus("luck", active) + (OVERDRIVE_LUCK if "overdrive" in active else 0)

        self.gain_gold(sc.kill_gold(s["stage"], boss) * Decimal(share * (1 + self.bonus("gold", active))))
        rested = RESTED_XP if "rested" in active else 0
        self.gain_xp(sc.kill_xp(s["stage"], boss)
                     * Decimal(share * (1 + self.bonus("xp", active) + rested)))

        self._count("kills")
        before = goal_tier(s["bestiary"].get(monster["id"], 0), 10)
        s["bestiary"][monster["id"]] = s["bestiary"].get(monster["id"], 0) + 1
        if goal_tier(s["bestiary"][monster["id"]], 10) > before:
            self._refresh()

        if self.rng.random() < (BOSS_DROP_CHANCE if boss else DROP_CHANCE) * share * (1 + luck):
            self.give_item(luck=luck)
        if boss:
            self._count("bosses")
            self._emit("boss", f"{monster['name']} defeated!")
            if self.rng.random() < EGG_CHANCE * (1 + self.bonus("egg_chance", active)):
                self.give_egg()
        self._feed_pet(active)
        self._charge_codecheck(active)

        s["kill"] += 1
        if s["kill"] >= sc.KILLS_PER_STAGE:
            self._clear_stage()
        self._spawn()

    def _clear_stage(self):
        s = self.state
        s["kill"] = 0
        self._count("stages")
        self._use_up_region()
        if self.keys_to_kill(s["stage"] + 1) <= sc.MAX_KEYS_PER_KILL:
            jump = 1
            while jump < BLITZ and self.keys_to_kill(s["stage"] + jump + 1) <= 1:
                jump += 1
            s["stage"] += jump
            s["holding"] = False
            self._count("best_stage", s["stage"])
            self._emit("stage", f"Stage {s['stage']:,}")
        elif not s["holding"]:
            s["holding"] = True
            self._emit("holding", f"Training at stage {s['stage']:,} until you're stronger")
        if self.can_refactor() and s["holding"] and not s["told_refactor"]:
            s["told_refactor"] = True
            self._emit("refactor_ready", "Slowing down? A Refactor would make you much stronger")

    def _spawn(self):
        s = self.state
        region = self.library.regions.get(s["region"])
        boss = s["kill"] == sc.KILLS_PER_STAGE - 1
        if region:
            beast = self.rng.choice(region["bosses" if boss else "monsters"])
        else:
            beast = {"id": "none.bug", "name": "Bug", "flavor": ""}
        hp = sc.monster_hp(s["stage"], boss)
        s["monster"] = {"id": beast["id"], "name": self._monster_name(beast["name"]),
                        "flavor": beast["flavor"], "boss": boss, "hp": hp, "max": hp}

    def _monster_name(self, name):
        """The same monsters return with new prefixes and version numbers."""
        cycle, tier = self.state["stage"] // 10, self.state["refactors"]
        prefixes = list(self.library.prefixes.values())
        if cycle == 0 and tier == 0:
            return name
        prefix = prefixes[(cycle + tier * 3) % len(prefixes)]["name"] + " " if prefixes else ""
        return f"{prefix}{name} v{tier + 1}.{cycle}"

    # ---------------- gold, XP and levels ----------------
    def gain_gold(self, amount):
        self.state["gold"] += amount
        self.state["gold_earned"] += amount

    def gain_xp(self, amount):
        s = self.state
        s["xp"] += amount
        gained = 0
        while s["xp"] >= sc.xp_needed(s["level"]):
            s["xp"] -= sc.xp_needed(s["level"])
            s["level"] += 1
            s["skill_points"] += 1
            gained += 1
        if gained:
            self._refresh()
            self._count("levels", gained)
            self._emit("level", f"Level {s['level']:,}!", amount=gained)

    def stage_gold(self):
        return sc.travel_cost(self.state["stage"])

    def _spend(self, cost):
        if self.state["gold"] < cost:
            return False
        self.state["gold"] -= cost
        return True

    # ---------------- gear ----------------
    def roll_rarity(self, luck):
        def lucky(chance):
            return chance * (1 + luck) / (1 + chance * luck)
        rarity = 0
        for step in RARITY_STEP:
            if self.rng.random() >= lucky(step):
                return rarity
            rarity += 1
        tier = self.state["refactors"]
        chance = lucky(STAR_STEP + 0.3 * tier / (tier + 10))
        stars = math.log(1 - self.rng.random()) / math.log(chance)
        return rarity + int(stars)

    def make_item(self, luck=0.0):
        s, lib = self.state, self.library
        region = lib.regions.get(s["region"])
        slots = list(packs.SLOTS)
        if region and self.rng.random() < 0.4:
            slots = [region["favours"]]
        slot = self.rng.choice(slots)
        bases = [i for i in lib.items.values() if i["slot"] == slot]
        rarity = self.roll_rarity(max(0.0, luck))
        affixes = list(lib.affixes)
        count = min(len(affixes), RARITY_AFFIXES[min(rarity, MYTHIC)])
        item = {"uid": s["next_item"], "slot": slot, "level": s["stage"], "rarity": rarity,
                "base": self.rng.choice(bases)["id"] if bases else None,
                "affixes": self.rng.sample(affixes, count)}
        s["next_item"] += 1
        return item

    def item_effects(self, item):
        lib = self.library
        rows = list(lib.items[item["base"]]["effects"]) if item["base"] in lib.items else []
        for affix in item["affixes"]:
            if affix in lib.affixes:
                rows += lib.affixes[affix]["effects"]
        return rows

    def item_name(self, item):
        lib = self.library
        base = lib.items.get(item["base"])
        name = base["name"] if base else f"Forgotten {packs.SLOTS[item['slot']]}"
        first = next((lib.affixes[a]["name"] for a in item["affixes"] if a in lib.affixes), None)
        return f"{first} {name}" if first else name

    def item_power(self, item):
        """log10 of the damage multiplier from this item."""
        return ((item["level"] - 1) * math.log10(sc.GEAR_GROWTH) / len(packs.SLOTS)
                + math.log10(rarity_power(item["rarity"])))

    def item_score(self, item):
        """Compares items: damage first, with effects counted as extra."""
        points = sum(e["power"] for e in self.item_effects(item))
        return self.item_power(item) + math.log10(1 + 0.03 * points * rarity_effects(item["rarity"]))

    def upgrade_percent(self, item):
        worn = self.state["gear"][item["slot"]]
        change = self.item_score(item) - (self.item_score(worn) if worn else 0.0)
        return (10 ** min(change, 12) - 1) * 100

    def give_item(self, luck=0.0):
        s = self.state
        item = self.make_item(luck)
        self._count("items")
        if item["rarity"] >= RARE:
            self._count("rares")
        if item["base"] and item["base"] not in s["found"]:
            s["found"].append(item["base"])
        name, better = self.item_name(item), self.upgrade_percent(item) >= WORTH_KEEPING
        if s["gear"][item["slot"]] is None or (s["auto_equip"] and better):
            self._wear(item)
        elif better:
            s["bag"].append(item)
            if len(s["bag"]) > BAG_SIZE:
                self._salvage(min(s["bag"], key=self.item_score))
        else:
            self._salvage(item)
        self._emit("loot", f"{rarity_name(item['rarity'])}: {name}", rarity=item["rarity"])
        return item

    def salvage_value(self, item):
        return sc.kill_gold(item["level"]) * Decimal(1.5 * (1 + item["rarity"]))

    def _salvage(self, item):
        if item in self.state["bag"]:
            self.state["bag"].remove(item)
        self.gain_gold(self.salvage_value(item))

    def _wear(self, item):
        s = self.state
        old = s["gear"][item["slot"]]
        if item in s["bag"]:
            s["bag"].remove(item)
        s["gear"][item["slot"]] = item
        if old:
            self.gain_gold(self.salvage_value(old))
        self._refresh()
        s["bag"] = [i for i in s["bag"] if i["slot"] != item["slot"] or self._keep(i)]

    def _keep(self, item):
        if self.upgrade_percent(item) >= WORTH_KEEPING:
            return True
        self.gain_gold(self.salvage_value(item))
        return False

    def equip(self, item):
        if item in self.state["bag"]:
            self._wear(item)
            return True
        return False

    def equip_best(self):
        worn = 0
        for slot in packs.SLOTS:
            choices = [i for i in self.state["bag"] if i["slot"] == slot]
            if choices:
                self._wear(max(choices, key=self.item_score))
                worn += 1
        return worn

    def salvage(self, item):
        if item in self.state["bag"]:
            self._salvage(item)
            return True
        return False

    # ---------------- shop ----------------
    def shop_cost(self, key):
        _, _, first, growth = SHOP[key]
        return sc.power(growth, self.state["shop"].get(key, 0)) * Decimal(first)

    def buy(self, key):
        if not self._spend(self.shop_cost(key)):
            return False
        self.state["shop"][key] = self.state["shop"].get(key, 0) + 1
        self._refresh()
        return True

    def buy_max(self, key):
        """Buys as many as the gold allows, using the sum of the price series."""
        s, growth = self.state, SHOP[key][3]
        cost = self.shop_cost(key)
        if s["gold"] < cost:
            return 0
        ratio = s["gold"] / cost * Decimal(growth - 1) + 1
        count = max(1, int(sc.log10(ratio) / math.log10(growth) + 1e-9))
        while count:
            total = cost * (sc.power(growth, count) - 1) / Decimal(growth - 1)
            if count == 1:
                total = cost
            if self._spend(total):
                break
            count -= 1
        s["shop"][key] = s["shop"].get(key, 0) + count
        self._refresh()
        return count

    def mystery_box_cost(self):
        return self.stage_gold() * MYSTERY_BOX_STAGES

    def buy_mystery_box(self):
        if not self.library.items or not self._spend(self.mystery_box_cost()):
            return None
        return self.give_item(luck=1.0 + self.bonus("luck"))

    def egg_cost(self):
        return (self.stage_gold() * EGG_STAGES
                * sc.power(EGG_PRICE_GROWTH, self.state["eggs_bought"]))

    def buy_egg(self):
        if not self.library.pets or not self._spend(self.egg_cost()):
            return False
        self.state["eggs_bought"] += 1
        self.give_egg()
        return True

    # ---------------- skills ----------------
    def skill_cost(self, skill_id):
        return 1 + self.state["skills"].get(skill_id, 0) // 10

    def branch_points(self, branch):
        return sum(rank for i, rank in self.state["skills"].items()
                   if i in self.library.skills and self.library.skills[i]["branch"] == branch)

    def skill_open(self, skill_id):
        skill = self.library.skills[skill_id]
        return self.branch_points(skill["branch"]) >= skill["needs"]

    def learn(self, skill_id):
        s, cost = self.state, self.skill_cost(skill_id)
        if s["skill_points"] < cost or not self.skill_open(skill_id):
            return False
        s["skill_points"] -= cost
        s["skills"][skill_id] = s["skills"].get(skill_id, 0) + 1
        self._refresh()
        return True

    # ---------------- pets ----------------
    def give_egg(self):
        self.state["eggs"] += 1
        self._emit("egg", "You found an egg! Hatch it in Pets")

    def hatch(self):
        s, pets = self.state, list(self.library.pets)
        if not s["eggs"] or not pets:
            return None
        s["eggs"] -= 1
        pet_id = self.rng.choices(pets, [1 if p in s["pets"] else 3 for p in pets])[0]
        if pet_id in s["pets"]:
            s["pets"][pet_id]["stars"] += 1
            text = f"{self.pet_name(pet_id)} gained a star!"
        else:
            s["pets"][pet_id] = {"level": 1, "xp": 0.0, "stars": 0}
            s["pet"] = s["pet"] if s["pet"] in self.library.pets else pet_id
            text = f"{self.pet_name(pet_id)} hatched!"
        self._refresh()
        self._count("eggs")
        self._emit("pet", text)
        return pet_id

    def pet_stars(self, pet):
        """Stars from duplicate eggs, plus one each time the level doubles past 50."""
        return pet["stars"] + (int(math.log2(pet["level"] / 50)) if pet["level"] >= 100 else 0)

    def pet_scale(self, pet):
        return (1 + 0.05 * (pet["level"] - 1)) * (1 + 0.25 * self.pet_stars(pet))

    def pet_name(self, pet_id):
        pet = self.library.pets.get(pet_id)
        if not pet:
            return "Forgotten friend"
        level = self.state["pets"].get(pet_id, {"level": 1})["level"]
        return pet["forms"][sum(level >= at for at in PET_FORMS_AT)]

    def choose_pet(self, pet_id):
        if pet_id not in self.state["pets"]:
            return False
        self.state["pet"] = pet_id
        self._refresh()
        return True

    def _feed_pet(self, active):
        pet_id = self.state["pet"]
        pet = self.state["pets"].get(pet_id)
        if not pet or pet_id not in self.library.pets:
            return
        pet["xp"] += 1 + self.bonus("pet_xp", active)
        before = self.pet_name(pet_id)
        leveled = False
        while pet["xp"] >= pet_xp_needed(pet["level"]):
            pet["xp"] -= pet_xp_needed(pet["level"])
            pet["level"] += 1
            leveled = True
        if leveled:
            self._refresh()
            if self.pet_name(pet_id) != before:
                self._emit("pet", f"{before} evolved into {self.pet_name(pet_id)}!")

    # ---------------- regions ----------------
    def abundance(self, region_id=None):
        return self.state["abundance"].get(region_id or self.state["region"], 100.0)

    def _use_up_region(self):
        s, regions = self.state, self.library.regions
        if s["region"] not in regions:
            return
        drop = ABUNDANCE_DROP * sc.diminish(self.bonus("abundance"))
        s["abundance"][s["region"]] = max(ABUNDANCE_FLOOR, self.abundance() - drop)
        others = [r for r in regions if r != s["region"]]
        for other in others:
            s["abundance"][other] = min(100.0, self.abundance(other) + ABUNDANCE_SHARED / len(others))
        if self.abundance() < 70 and others and not s["warned_low"]:
            s["warned_low"] = True
            self._emit("region_low", f"{regions[s['region']]['name']} is running dry")

    def travel_price(self):
        return self.stage_gold() * Decimal(sc.diminish(self.bonus("travel_cost")))

    def travel(self, region_id):
        s = self.state
        if region_id not in self.library.regions or region_id == s["region"]:
            return False
        if not self._spend(self.travel_price()):
            return False
        s["region"], s["warned_low"] = region_id, False
        self._count("travels")
        self._emit("travel", f"Welcome to {self.library.regions[region_id]['name']}")
        return True

    # ---------------- CodeChecks ----------------
    def _charge_codecheck(self, active):
        checks = self.state["checks"]
        if checks["ready"] >= CODECHECK_MAX or not self.languages_on():
            return
        checks["charge"] += ((1.5 if "overdrive" in active else 1.0)
                             * (1 + self.bonus("codecheck_speed", active)))
        if checks["charge"] >= CODECHECK_KILLS:
            checks["charge"] = 0.0
            checks["ready"] += 1
            self._emit("codecheck_ready", "CodeCheck ready!")

    def languages_on(self):
        on = self.state["checks"]["enabled"]
        return [i for i in self.library.codechecks if on.get(i)]

    def toggle_language(self, language_id):
        on = self.state["checks"]["enabled"]
        on[language_id] = not on.get(language_id)
        return on[language_id]

    def next_check(self):
        return codechecks.pick(self.library, self.state["checks"], self.rng)

    def check_reward(self, check):
        crits = CODECHECK_CRITS * (1 + 0.2 * (check["level"] - 1)) + 2 * self.state["checks"]["streak"]
        return round(crits * (1 + self.bonus("codecheck_crits")))

    def answer(self, language, check, typed):
        """Marks an answer. Returns (right, crits won, item won)."""
        checks = self.state["checks"]
        right = codechecks.is_right(check, typed)
        codechecks.record(checks, check, right)
        checks["answered"] += 1
        if not right:
            return False, 0, None
        self._count("codechecks")
        mastery = checks["mastery"].setdefault(language["id"], {"level": 1, "xp": 0.0})
        mastery["xp"] += check["level"]
        while mastery["xp"] >= mastery_needed(mastery["level"]):
            mastery["xp"] -= mastery_needed(mastery["level"])
            mastery["level"] += 1
            self._refresh()
            self._emit("mastery", f"{language['name']} Mastery {mastery['level']}!")
        if not checks["ready"]:
            return True, 0, None        # practice, just for learning
        crits = self.check_reward(check)
        checks["ready"] -= 1
        checks["streak"] += 1
        self.state["crits_left"] += crits
        return True, crits, self.give_item(luck=check["level"] + self.bonus("luck"))

    # ---------------- days, quests and achievements ----------------
    def _new_day(self):
        s = self.state
        today = datetime.date.fromtimestamp(self.clock())
        if s["day"] == today.isoformat():
            return
        if s["day"]:
            missed = (today - datetime.date.fromisoformat(s["day"])).days - 1
            if missed < 0:
                return      # the clock went backwards, so wait for it to catch up
            s["streak"] = max(0, s["streak"] - missed)
            for stat in packs.DAILY_COUNTERS:
                now, usual = s["today"].get(stat, 0), s["pace"].get(stat)
                s["pace"][stat] = now if usual is None else 0.7 * usual + 0.3 * now
        s["day"], s["today"], s["quests_done_today"] = today.isoformat(), {}, 0
        s["streak"] += 1
        s["checks"]["streak"] = 0
        s["quests"] = []
        for _ in range(QUESTS_PER_DAY):
            self._add_quest()
        self._refresh()
        self._count("days")
        if s["streak"] > 1:
            self._emit("streak", f"{s['streak']} day streak! +{s['streak']}% XP")

    def _add_quest(self, harder=1.0):
        s = self.state
        used = {q["counts"] for q in s["quests"] if not q["done"]}
        choices = [q for q in self.library.quests.values() if q["counts"] not in used
                   and (q["counts"] != "codechecks" or self.languages_on())]
        if not choices:
            return
        quest = self.rng.choice(choices)
        usual = s["pace"].get(quest["counts"], 0) * QUEST_SHARE[quest["size"]]
        goal = max(quest["min_goal"], usual) * harder
        if goal > 100:
            step = 10 ** (len(str(int(goal))) - 2)
            goal = goal // step * step
        start = 0 if quest["counts"] in packs.PEAK_COUNTERS else s["today"].get(quest["counts"], 0)
        s["quests"].append({"name": quest["name"], "counts": quest["counts"], "size": quest["size"],
                            "goal": int(goal), "start": start, "done": False})

    def quest_progress(self, quest):
        return min(quest["goal"], self.state["today"].get(quest["counts"], 0) - quest["start"])

    def _finish_quest(self, quest):
        s = self.state
        quest["done"] = True
        s["quests_done_today"] += 1
        extra = Decimal(quest["size"] * (1 + self.bonus("quest_reward")))
        self.gain_gold(self.stage_gold() * extra * Decimal(0.75))
        self._emit("quest", f"Quest done: {quest['name']}")
        self.gain_xp(sc.xp_needed(s["level"]) * extra * Decimal(0.12))
        self._count("quests")
        if s["quests_done_today"] == QUESTS_PER_DAY:
            self.give_egg()
        if s["quests_done_today"] >= QUESTS_PER_DAY:
            overtime = s["quests_done_today"] - QUESTS_PER_DAY + 1
            s["quests"] = [q for q in s["quests"] if not q["done"]] or []
            self._add_quest(harder=1 + 0.25 * overtime)

    def _count(self, stat, amount=1):
        s = self.state
        for store in (s["counters"], s["today"]):
            if stat in packs.PEAK_COUNTERS:
                store[stat] = max(store.get(stat, 0), amount)
            else:
                store[stat] = store.get(stat, 0) + amount
        for quest in [q for q in s["quests"] if q["counts"] == stat and not q["done"]]:
            if self.quest_progress(quest) >= quest["goal"]:
                self._finish_quest(quest)
        if s["counters"][stat] >= self._goals.get(stat, math.inf):
            self._reach_achievements(stat)

    def _achievement_goals(self):
        """The next achievement goal for each counter, so checking is quick."""
        self._goals = {}
        for row in self.library.achievements.values():
            goal = row["first_goal"] * 10 ** self.state["achievements"].get(row["id"], 0)
            self._goals[row["counts"]] = min(goal, self._goals.get(row["counts"], math.inf))

    def _reach_achievements(self, stat):
        s = self.state
        for row in self.library.achievements.values():
            if row["counts"] != stat:
                continue
            tier = goal_tier(s["counters"].get(stat, 0), row["first_goal"])
            if tier > s["achievements"].get(row["id"], 0):
                s["achievements"][row["id"]] = tier
                again = f" {sc.roman(tier)}" if tier > 1 else ""
                self._emit("achievement", f"Achievement: {row['name']}{again}")
        self._refresh()

    def title_text(self, achievement):
        tier = self.state["achievements"].get(achievement["id"], 0)
        return achievement["title"] + (f" {sc.roman(tier)}" if tier > 1 else "")

    def title(self):
        row = self.library.achievements.get(self.state["title"])
        return self.title_text(row) if row else DEFAULT_TITLE

    def bestiary_tiers(self):
        return sum(goal_tier(kills, 10) for kills in self.state["bestiary"].values())

    # ---------------- Refactor (prestige) ----------------
    # Each Refactor needs a deeper stage and pays more, in step with the rising
    # price of permanent upgrades. That keeps every run about as long as the last.
    def refactor_stage(self):
        return REFACTOR_STAGE + REFACTOR_STEP * self.state["refactors"]

    def can_refactor(self):
        return self.state["stage"] >= self.refactor_stage()

    def refactor_reward(self):
        if not self.can_refactor():
            return 0
        depth = (self.state["stage"] / self.refactor_stage()) ** 2
        return int(sc.power(REFACTOR_GROWTH, self.state["refactors"])
                   * Decimal(REFACTOR_REWARD * depth))

    def refactor(self):
        if not self.can_refactor():
            return 0
        s, reward, fresh = self.state, self.refactor_reward(), new_state()
        for key in ("stage", "kill", "holding", "level", "xp", "gold", "gear", "bag", "shop",
                    "eggs_bought", "told_refactor", "abundance", "warned_low"):
            s[key] = copy.deepcopy(fresh[key])
        s["clean_code"] += reward
        s["refactors"] += 1
        self._refresh()
        self._count("refactors")
        self._spawn()
        self._emit("refactor", f"Refactored! +{reward} Clean Code. World Tier {s['refactors'] + 1}")
        return reward

    def clean_cost(self, key):
        rank = self.state["clean"].get(key, 0)
        return math.ceil(sc.power(CLEAN_CODE_COST_GROWTH, rank) * CLEAN_CODE_COST)

    def buy_clean(self, key):
        s, cost = self.state, self.clean_cost(key)
        if s["clean_code"] < cost:
            return False
        s["clean_code"] -= cost
        s["clean"][key] = s["clean"].get(key, 0) + 1
        self._refresh()
        return True

    # ---------------- content packs ----------------
    def use_library(self, library):
        """Swap in reloaded packs and announce anything new."""
        old, self.library = self.library, library
        s = self.state
        if s["region"] not in library.regions and library.regions:
            s["region"] = next(iter(library.regions))
        self._refresh()
        names = {"regions": "region", "items": "item", "pets": "pet", "skills": "skill",
                 "quests": "quest", "achievements": "achievement", "codechecks": "CodeCheck language"}
        for section, word in names.items():
            before, after = getattr(old, section), getattr(library, section)
            added = [after[i] for i in after if i not in before]
            if len(added) == 1:
                row = added[0]
                name = row["forms"][0] if section == "pets" else row["name"]
                self._emit("content", f"New {word}: {name}")
            elif added:
                self._emit("content", f"{len(added)} new {word}s")
        extra = (sum(len(x["checks"]) for i, x in library.codechecks.items() if i in old.codechecks)
                 - sum(len(x["checks"]) for i, x in old.codechecks.items() if i in library.codechecks))
        if extra > 0:
            self._emit("content", f"{extra} new CodeChecks")

    def run_dry(self):
        """Areas where the player has seen everything, as requests for an AI."""
        s, lib, asks = self.state, self.library, {}
        beasts = lib.monsters()
        if beasts and all(s["bestiary"].get(i, 0) >= 10 for i in beasts):
            asks["regions"] = "Add 3 new regions to Programigy"
        if lib.pets and all(i in s["pets"] for i in lib.pets):
            asks["pets"] = "Add 5 new pets to Programigy"
        if lib.skills and all(s["skills"].get(i, 0) >= 10 for i in lib.skills):
            asks["skills"] = "Add a new skill branch to Programigy"
        # every item turns up within a day or two, so wait until they feel old
        if s["refactors"] >= 2 and lib.items and all(i in s["found"] for i in lib.items):
            asks["items"] = "Add 20 new items to Programigy"
        for language in lib.codechecks.values():
            flagged = codechecks.flagged_ids(lib, s["checks"])
            if (s["checks"]["enabled"].get(language["id"])
                    and codechecks.is_mastered(language, s["checks"]["cards"], flagged)):
                asks["codechecks"] = f"Add harder {language['name']} CodeChecks to Programigy"
        return asks
