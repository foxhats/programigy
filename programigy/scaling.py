"""Every formula that makes the game endless, plus number formatting.

Values that grow with the stage are Decimals, because ordinary floats stop
working at very high stages. Powers are worked out through logarithms so that
stage 1,000,000 costs the same to calculate as stage 1.
"""

import decimal
import math
from decimal import Decimal

_CONTEXT = decimal.Context(prec=16, Emax=decimal.MAX_EMAX, Emin=decimal.MIN_EMIN)
decimal.setcontext(_CONTEXT)

# growth per step
STAGE_GROWTH = 1.12         # monster HP, gold and XP per stage
GEAR_GROWTH = 1.03          # damage per item level
TRAINING_GROWTH = 1.03      # damage per training rank
LEVEL_GROWTH = 1.01         # damage per hero level
TRAINING_COST_GROWTH = 1.13

BASE_HP = 50
BASE_GOLD = 5
BASE_XP = 10
BASE_DAMAGE = 1.6
XP_TO_LEVEL = 60

KILLS_PER_STAGE = 10        # nine monsters and a boss
BOSS_HP = 6
BOSS_GOLD = 6
BOSS_XP = 5
MAX_KEYS_PER_KILL = 60      # the next stage waits until kills are this quick

# one stage of gold, counted in normal kills
STAGE_KILLS_WORTH = (KILLS_PER_STAGE - 1) + BOSS_GOLD


def from_log10(x):
    whole = math.floor(x)
    return Decimal(10 ** (x - whole)).scaleb(whole, _CONTEXT)


def power(base, exponent):
    return from_log10(exponent * math.log10(base))


def log10(value):
    """log10 of a positive Decimal as a float, at any size."""
    value = Decimal(value)
    if value <= 0:
        return 0.0
    exp = value.adjusted()
    return exp + math.log10(float(value.scaleb(-exp, _CONTEXT)))


def stage_value(base, stage):
    return power(STAGE_GROWTH, stage - 1) * Decimal(base)


def monster_hp(stage, boss=False):
    return stage_value(BASE_HP * (BOSS_HP if boss else 1), stage)


def kill_gold(stage, boss=False):
    return stage_value(BASE_GOLD * (BOSS_GOLD if boss else 1), stage)


def kill_xp(stage, boss=False):
    return stage_value(BASE_XP * (BOSS_XP if boss else 1), stage)


def xp_needed(level):
    return stage_value(XP_TO_LEVEL, level)


def travel_cost(stage):
    return stage_value(BASE_GOLD * STAGE_KILLS_WORTH, stage)


def combo_multiplier(combo):
    """x1 at 0, x2 at 100, then slowly upwards forever."""
    if combo <= 100:
        return 1 + combo / 100
    return 2 + 0.5 * math.log2(combo / 100)


def diminish(x):
    """Turns an endless bonus into a multiplier that nears, never hits, zero."""
    return 1 / (1 + max(0.0, x))


def soft_cap(x, cap):
    """Close to x while small, and never more than cap."""
    return cap * (1 - math.exp(-max(0.0, x) / cap))


# ---------------- formatting ----------------
_SUFFIXES = ["", "K", "M", "B", "T"]


def _suffix(group):
    if group < len(_SUFFIXES):
        return _SUFFIXES[group]
    # aa, ab ... zz, aaa, aab ... and so on without end
    n = group - len(_SUFFIXES)
    length = 2
    while n >= 26 ** length:
        n -= 26 ** length
        length += 1
    letters = ""
    for _ in range(length):
        n, rest = divmod(n, 26)
        letters = chr(97 + rest) + letters
    return letters


def fmt(value):
    """1234 -> 1,234 and 12345678 -> 12.3M, up to aa, ab and beyond."""
    value = Decimal(value)
    if value < 0:
        return "-" + fmt(-value)
    if value < 100_000:
        return f"{int(value):,}"
    group = value.adjusted() // 3
    short = value.scaleb(-group * 3, _CONTEXT)
    digits = 2 if short < 10 else 1 if short < 100 else 0
    text = f"{short.quantize(Decimal(1).scaleb(-digits), rounding=decimal.ROUND_DOWN)}"
    return text + _suffix(group)


def roman(n):
    if n >= 40:
        return str(n)
    out = ""
    for value, mark in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out += mark
            n -= value
    return out
