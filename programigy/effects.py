"""The fixed list of things content can do.

Packs never contain code or raw numbers. They pick a stat from STATS, a power
from 1 to 3, and optionally a condition from CONDITIONS. This file turns that
into real values, so no pack can break the balance.

To add a new stat: add a row to STATS, then use it in engine.py with
self.bonus("your_stat").
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Stat:
    label: str      # shown to the player, {} is the value
    per_power: float
    percent: bool   # show as a percentage
    help: str       # for docs/ADDING_CONTENT.md


STATS = {
    "damage": Stat("{} damage", 0.06, True, "all damage"),
    "crit_chance": Stat("{} crit chance", 0.02, True, "over 100% becomes super-crits"),
    "crit_damage": Stat("{} crit damage", 0.12, True, "how hard crits hit"),
    "combo_power": Stat("{} combo power", 0.06, True, "how much the combo adds to damage"),
    "combo_time": Stat("{}s combo time", 0.15, False, "a longer pause before the combo ends"),
    "overdrive_start": Stat("Overdrive starts {} sooner", 0.04, True, "a lower combo for Overdrive"),
    "finisher": Stat("{} finisher damage", 0.12, True, "the Ctrl+S hit"),
    "finisher_speed": Stat("{} faster finisher", 0.05, True, "a shorter finisher cooldown"),
    "gold": Stat("{} gold", 0.08, True, "gold from kills"),
    "xp": Stat("{} XP", 0.06, True, "XP from kills"),
    "luck": Stat("{} luck", 0.08, True, "more drops, and rarer ones"),
    "egg_chance": Stat("{} egg chance", 0.10, True, "pet eggs from bosses"),
    "pet_xp": Stat("{} pet XP", 0.10, True, "faster pet levels"),
    "abundance": Stat("{} slower depletion", 0.06, True, "regions stay rich for longer"),
    "travel_cost": Stat("{} cheaper travel", 0.08, True, "travelling between regions"),
    "rested": Stat("{} longer rested bonus", 0.12, True, "the bonus after a break"),
    "quest_reward": Stat("{} quest rewards", 0.10, True, "gold and XP from quests"),
    "codecheck_speed": Stat("{} faster CodeChecks", 0.08, True, "how quickly CodeChecks charge"),
    "codecheck_crits": Stat("{} CodeCheck crits", 0.08, True, "guaranteed crits for right answers"),
}

# Conditional effects are worth CONDITION_BONUS times as much, because they are
# only active some of the time.
CONDITION_BONUS = 2.0

CONDITIONS = {
    "overdrive": "in Overdrive",
    "boss": "against bosses",
    "wounded": "against monsters below 30% health",
    "fresh": "against monsters above 90% health",
    "combo_50": "at 50+ combo",
    "rested": "while rested",
    "codecheck": "during CodeCheck crits",
    "high_abundance": "in regions above 80% abundance",
    "low_abundance": "in regions below 60% abundance",
    "night": "at night (10pm to 5am)",
    "weekend": "at the weekend",
}

MAX_POWER = 3           # per effect
MAX_TOTAL_POWER = 5     # per item, pet or skill
MAX_EFFECTS = 3


def value(effect, scale=1.0):
    amount = STATS[effect["stat"]].per_power * effect["power"] * scale
    return amount * CONDITION_BONUS if effect.get("when") else amount


def describe(effect, scale=1.0):
    stat = STATS[effect["stat"]]
    amount = value(effect, scale)
    if stat.percent:
        number = f"{amount * 100:.0f}%" if amount >= 0.0995 else f"{amount * 100:.1f}%"
    else:
        number = f"{amount:.1f}" if amount >= 1 else f"{amount:.2f}"
    if stat.label.startswith("{}"):
        number = "+" + number
    text = stat.label.format(number)
    if effect.get("when"):
        text += f" {CONDITIONS[effect['when']]}"
    return text


def describe_all(effects, scale=1.0):
    return ", ".join(describe(e, scale) for e in effects)
