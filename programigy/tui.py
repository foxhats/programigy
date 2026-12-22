"""Everything you see in the terminal.

Each tab is a function that returns its lines. Tabs with a list give each row
an action, and the keys in the footer act on the selected row.
"""

import textwrap
import time

from rich.cells import cell_len
from rich.console import Console
from rich.text import Text

from . import __version__, codechecks, effects, engine, packs
from . import scaling as sc
from .colors import rarity_color

MAX_WIDTH = 110
FRAME_GAP = 0.1         # at most ten redraws a second

ACCENT, DIM, GOOD, WARN, BAD, GOLD, BLUE = (
    "#4ecdc4", "#7f8796", "#7bd88f", "#ffb454", "#ef476f", "#ffd166", "#82aaff")

LOG_COLORS = {
    "loot": None, "level": "#8ecae6", "boss": BAD, "stage": DIM, "holding": WARN, "egg": GOLD,
    "pet": GOOD, "quest": GOOD, "achievement": GOLD, "codecheck_ready": BLUE, "mastery": BLUE,
    "content": BLUE, "refactor": ACCENT, "refactor_ready": ACCENT, "region_low": WARN,
    "travel": ACCENT, "overdrive": "#ff8fd8", "streak": WARN, "rested": GOOD,
}

TABS = [("1", "Battle"), ("2", "Hero"), ("3", "Bag"), ("4", "Shop"), ("5", "Map"),
        ("6", "Skills"), ("7", "Pets"), ("8", "Goals"), ("9", "CodeChecks"), ("0", "Stats")]
GOAL_PAGES = ["Quests", "Achievements", "Bestiary"]


def line(*parts):
    """line("plain", ("coloured", "red")) -> Text"""
    text = Text(no_wrap=True)
    for part in parts:
        if isinstance(part, Text):
            text.append_text(part)
        elif isinstance(part, tuple):
            text.append(part[0], style=part[1] or "")
        else:
            text.append(str(part))
    return text


def bar(share, width, color, empty="#3a3f4b"):
    filled = max(0, min(width, round(float(share) * width)))
    if share > 0 and not filled:
        filled = 1
    return line(("█" * filled, color), ("░" * (width - filled), empty))


def pad(text, width):
    """Cut or fill to an exact width on screen."""
    text = str(text)
    if cell_len(text) > width:
        while cell_len(text) > width - 1:
            text = text[:-1]
        text += "…"
    return text + " " * (width - cell_len(text))


def heading(text, extra=""):
    return line((text, f"bold {ACCENT}"), ("  " + extra if extra else "", DIM))


class Tui:
    def __init__(self, game, sounds=None, on_quit=None, clock=time.monotonic):
        self.game, self.sounds, self.on_quit, self.clock = game, sounds, on_quit, clock
        self.console = Console(highlight=False)
        self.tab = "1"
        self.focused = None         # None until the terminal reports it
        self.dirty = True
        self.message = ("", "")
        self.problems = []
        self.goal_page = 0
        self.check = None           # the CodeCheck being answered
        self._selected = {}         # tab -> row number
        self._rows = []             # row values on the current tab
        self._confirm_refactor = False
        self._last_frame = 0.0
        self._handlers = {
            "2": self._hero_key, "3": self._bag_key, "4": self._shop_key, "5": self._map_key,
            "6": self._skills_key, "7": self._pets_key, "8": self._goals_key, "9": self._checks_key,
        }
        game.on_event(lambda *_: setattr(self, "dirty", True))

    # ---------------- drawing ----------------
    def frame(self, width, height):
        """The whole screen as exactly `height` lines, none wider than `width`."""
        width = min(width, MAX_WIDTH)
        body_height = max(1, height - 6)
        self._row_lines, self._detail = [], []
        if self.check:
            body, help_text = self._check_screen(width), self._check_help()
        else:
            body, help_text = self._tab_screen(width, body_height)
        lines = [self._tab_bar(), self._status(width), line(("─" * width, "#3a3f4b"))]
        detail = self._detail[:max(body_height // 2, body_height - 7)]
        lines += self._scroll(body, body_height - len(detail)) + detail
        lines += [line()] * (body_height - (len(lines) - 3))
        lines += [line(("─" * width, "#3a3f4b")), line((self.message[0], self.message[1])),
                  line((help_text, DIM))]
        for text in lines:
            text.truncate(width, overflow="ellipsis")
        return lines[:height]

    def render(self, width, height):
        with self.console.capture() as capture:
            for text in self.frame(width, height):
                self.console.print(text, width=width, no_wrap=True, crop=True)
        rows = capture.get().split("\n")[:height]
        # go to the top left, then clear only what each new line doesn't cover
        return "\x1b[H" + "\x1b[K\r\n".join(rows) + "\x1b[K"

    def draw_if_needed(self, terminal):
        now = self.clock()
        if self.dirty and now - self._last_frame >= FRAME_GAP:
            self.dirty, self._last_frame = False, now
            terminal.write(self.render(*terminal.size()))

    def _scroll(self, body, height):
        """Keeps the selected row in view."""
        if len(body) <= height:
            return body
        if self.check:
            return body[:height]
        if self._row_lines and self._rows:
            focus = self._row_lines[min(self._pick_index(), len(self._row_lines) - 1)]
        else:
            focus = min(self._selected.get(self._page(), 0) + height // 2, len(body))
            self._selected[self._page()] = max(0, min(self._selected.get(self._page(), 0), len(body) - height))
        top = max(0, min(focus - height // 2, len(body) - height))
        if self._rows and (focus < height - 1 or self._pick_index() == 0):
            top = 0         # start from the top of the page, headings included
        elif self._rows and self._pick_index() == len(self._rows) - 1 and focus > len(body) - height:
            top = len(body) - height
        shown = body[top:top + height]
        if top + height < len(body):
            shown[-1] = line((f"  ↓ {len(body) - top - height + 1} more", DIM))
        if top > 0:
            shown[0] = line((f"  ↑ {top + 1} more", DIM))
        return shown

    def _page(self):
        return f"{self.tab}{self.goal_page if self.tab == '8' else ''}"

    def _waiting(self, key):
        """True if a tab has something for the player to do."""
        s = self.game.state
        return {"3": bool(s["bag"]), "4": s["gold"] >= self.game.shop_cost("training"),
                "6": s["skill_points"] > 0, "7": s["eggs"] > 0,
                "9": s["checks"]["ready"] > 0}.get(key, False)

    def _tab_bar(self):
        text = Text(no_wrap=True)
        for n, (key, name) in enumerate(TABS):
            if n:
                text.append(" ")
            if key == self.tab:
                text.append(f"{key} {name}", style=f"bold black on {ACCENT}")
            else:
                text.append(f"{key} {name}", style=GOLD if self._waiting(key) else DIM)
        return text

    def _status(self, width):
        s = self.game.state
        share = s["xp"] / sc.xp_needed(s["level"])
        text = line(("Lv ", DIM), (f"{s['level']:,} ", "bold"), (self.game.title(), ACCENT), "  ",
                    bar(share, 10, BLUE), "  ", (sc.fmt(s["gold"]), f"bold {GOLD}"), (" gold", DIM),
                    ("  Stage ", DIM), (f"{s['stage']:,}", "bold"))
        if s["refactors"]:
            text.append(f"  Tier {s['refactors'] + 1}", style=ACCENT)
        if width >= 90 and s["streak"] > 1:
            text.append(f"  {s['streak']} day streak", style=WARN)
        if s["muted"]:
            text.append("  muted", style=DIM)
        return text

    # ---------------- lists ----------------
    def _list(self, body, rows):
        """rows: [(value, Text)]. Adds them to body and marks the selected one."""
        first = len(self._rows)
        for value, text in rows:
            index = len(self._rows)
            self._rows.append(value)
            self._row_lines.append(len(body))
            chosen = index == self._selected.get(self._page(), 0)
            mark = line(("▶ ", f"bold {ACCENT}")) if chosen else line("  ")
            mark.append_text(text)
            if chosen:
                mark.stylize("bold")
            body.append(mark)
        return first

    def _pick_index(self):
        """The selected row, kept inside the list as it grows and shrinks."""
        page = self._page()
        self._selected[page] = max(0, min(self._selected.get(page, 0), len(self._rows) - 1))
        return self._selected[page]

    @staticmethod
    def _wrapped(label, text, width, style=DIM):
        """Long text over several lines, lined up after its label."""
        rows = textwrap.wrap(text, max(10, width - len(label))) or [""]
        return [line((label if not n else " " * len(label), DIM), (row, style)) for n, row in enumerate(rows)]

    def _picked(self):
        return self._rows[self._pick_index()] if self._rows else None

    def _tab_screen(self, width, height):
        self._rows, self._row_lines = [], []
        draw = [self._stats, self._battle, self._hero, self._bag, self._shop,
                self._map, self._skills, self._pets, self._goals, self._checks][int(self.tab)]
        body, help_text = draw(width, height)
        if self._rows and self._selected.get(self._page(), 0) >= len(self._rows):
            self._pick_index()              # the list shrank, so draw it once more
            self._rows, self._row_lines, self._detail = [], [], []
            body, help_text = draw(width, height)
        return body, help_text

    def _ask_ai(self, *areas):
        """A ready-made request, once the player has seen everything in an area."""
        asks = self.game.run_dry()
        return [text for area in areas if area in asks for text in
                (line(), line(("You've seen it all here. Ask your AI: ", DIM), (f"\"{asks[area]}\"", BLUE)))]

    # ---------------- tabs ----------------
    def _battle(self, width, height):
        game, s = self.game, self.game.state
        monster, region = s["monster"], game.library.regions.get(s["region"])
        active = game.conditions()
        body = [line((region["name"], f"bold {region['color']}"), ("  " + region["flavor"], DIM))
                if region else line("Nowhere"),
                line(("Abundance ", DIM), bar(game.abundance() / 100, 12, self._abundance_color(game.abundance())),
                     f" {game.abundance():.0f}%", ("   Fight ", DIM),
                     ("●" * s["kill"], GOOD), ("○" * (sc.KILLS_PER_STAGE - 1 - s["kill"]), DIM),
                     (" ♛" if monster["boss"] else " ♕", BAD if monster["boss"] else DIM),
                     ("   training until stronger" if s["holding"] else "", WARN)),
                line(),
                line((monster["name"], f"bold {BAD}" if monster["boss"] else "bold"),
                     ("  BOSS" if monster["boss"] else "", f"bold {BAD}")),
                line((monster["flavor"], f"italic {DIM}")),
                line(bar(monster["hp"] / monster["max"], min(46, width - 26), BAD if monster["boss"] else GOOD),
                     f" {sc.fmt(monster['hp'])} / {sc.fmt(monster['max'])}"),
                line()]
        combo = 1 + (sc.combo_multiplier(game.combo) - 1) * (1 + game.bonus("combo_power", active))
        wait = game.finisher_ready_at - self.clock()
        body.append(line(("Combo ", DIM), (f"x{game.combo:<5}", "bold"), (f" {combo:.2f}x damage", ""),
                         ("   Crit ", DIM), f"{game.crit_chance(active):.0%}",
                         ("   Ctrl+S ", DIM),
                         ("ready", GOOD) if wait <= 0 else (f"{wait:.0f}s", DIM)))
        buffs = []
        if game.in_overdrive:
            buffs.append(("OVERDRIVE  ", "bold #ff8fd8"))
        if s["crits_left"]:
            buffs.append((f"{s['crits_left']} guaranteed crits  ", BLUE))
        if s["rested_left"]:
            buffs.append((f"Rested, {s['rested_left']} keys left", GOOD))
        body += [line(*buffs), line()]
        if not game.languages_on() and game.library.codechecks:
            body += [line(("Want to learn a language while you play? Press ", DIM), ("9", "bold"),
                          (" to switch on CodeChecks.", DIM)), line()]
        room = max(3, height - len(body) - 1)
        body.append(heading("Recent"))
        for kind, text, data in list(game.log)[-room:][::-1]:
            color = rarity_color(data["rarity"]) if kind == "loot" else LOG_COLORS.get(kind, "")
            body.append(line("  ", (text, color)))
        if not game.log:
            body.append(line(("  Go and type some code. Every key is a hit.", DIM)))
        return body[:height], "c CodeCheck   m mute   q quit"

    @staticmethod
    def _abundance_color(value):
        return GOOD if value > 80 else GOLD if value >= 60 else BAD

    def _hero(self, width, height):
        game, s = self.game, self.game.state
        body = [heading("Power"),
                line(("  Damage per key ", DIM), sc.fmt(game.power * sc.Decimal(1 + game.bonus("damage"))),
                     ("   Crit ", DIM), f"{game.crit_chance():.0%} for {1 + game.crit_damage():.1f}x",
                     ("   Combo lasts ", DIM), f"{game.combo_time():.1f}s"),
                line(("  Bonus ", DIM), f"{game.bonus('gold'):.0%} gold, {game.bonus('xp'):.0%} XP, "
                                        f"{game.bonus('luck'):.0%} luck",
                     ("   Overdrive at ", DIM), f"x{game.overdrive_at()}"),
                line(), heading("Gear")]
        for slot, label in packs.SLOTS.items():
            item = s["gear"][slot]
            if not item:
                body.append(line((f"  {label:<9}", DIM), ("empty", DIM)))
                continue
            body.append(line((f"  {label:<9}", DIM), (game.item_name(item), rarity_color(item["rarity"])),
                             (f"  level {item['level']:,} {engine.rarity_name(item['rarity'])}", DIM)))
            body += self._wrapped(" " * 11, self._item_text(item), width)
        body += [line(), heading("Titles", "earned from achievements")]
        rows = [(None, line(engine.DEFAULT_TITLE, (" ✓" if not s["title"] else "", GOOD)))]
        for row in game.library.achievements.values():
            if s["achievements"].get(row["id"]):
                worn = " ✓" if s["title"] == row["id"] else ""
                rows.append((row["id"], line(game.title_text(row), (worn, GOOD))))
        self._list(body, rows)
        return body, "↑↓ choose   Enter wear title"

    def _hero_key(self, key):
        if key == "enter":
            self.game.state["title"] = self._picked()
            self.say(f"You are now \"{self.game.title()}\"", GOOD)

    def _item_text(self, item):
        rows = self.game.item_effects(item)
        return effects.describe_all(rows, engine.rarity_effects(item["rarity"])) or "no special effects"

    def _bag(self, width, height):
        game, s = self.game, self.game.state
        auto = "on" if s["auto_equip"] else "off"
        body = [heading("Upgrades waiting", f"{len(s['bag'])} of {engine.BAG_SIZE}. "
                                            "Worse gear is turned into gold for you")]
        bag = sorted(s["bag"], key=game.upgrade_percent, reverse=True)
        self._list(body, [(item, line((f"{'+' + sc.fmt(game.upgrade_percent(item)) + '%':>7} ", GOOD),
                                      (pad(packs.SLOTS[item["slot"]], 10), DIM),
                                      (pad(game.item_name(item), 40), rarity_color(item["rarity"])),
                                      (f" {engine.rarity_name(item['rarity'])}", DIM))) for item in bag])
        if not bag:
            body.append(line(("  Nothing yet. Monsters drop gear, and bosses drop more.", DIM)))
        else:
            item = bag[min(self._selected.get("3", 0), len(bag) - 1)]
            base, worn = game.library.items.get(item["base"]), s["gear"][item["slot"]]
            self._detail = [line(), line((game.item_name(item), f"bold {rarity_color(item['rarity'])}"),
                                         (f"  level {item['level']:,}", DIM)),
                            line((base["flavor"] if base else "Its pack is gone, but it remembers you.",
                                  f"italic {DIM}")),
                            *self._wrapped("  New:  ", self._item_text(item), width, "")]
            if worn:
                self._detail += self._wrapped("  Worn: ", self._item_text(worn), width)
        body += self._ask_ai("items")
        return body, f"Enter equip   e equip best   x sell   a auto-equip ({auto})"

    def _bag_key(self, key):
        game, item = self.game, self._picked()
        if key == "enter" and item:
            game.equip(item)
            self.say(f"Equipped {game.item_name(item)}", GOOD)
        elif key == "e":
            count = game.equip_best()
            self.say(f"Equipped {count} upgrade{'s' * (count != 1)}" if count else "Already wearing your best", GOOD)
        elif key == "x" and item:
            self.say(f"Sold for {sc.fmt(game.salvage_value(item))} gold", GOLD)
            game.salvage(item)
        elif key == "a":
            game.state["auto_equip"] = not game.state["auto_equip"]
            if game.state["auto_equip"]:
                game.equip_best()
            self.say(f"Auto-equip is {'on' if game.state['auto_equip'] else 'off'}", ACCENT)

    def _price(self, cost, have, unit=""):
        return (f"{sc.fmt(cost)}{unit}", GOLD if have >= cost else DIM)

    def _shop(self, width, height):
        game, s = self.game, self.game.state
        body, rows = [heading("Gold", "ranks never run out")], []
        for key, (name, stat, _, _) in engine.SHOP.items():
            rank = s["shop"].get(key, 0)
            gives = (f"x{sc.TRAINING_GROWTH} damage" if key == "training"
                     else effects.STATS[stat].label.format(f"+{engine.SHOP_STEP:.0%}"))
            rows.append((("gold", key), line(pad(name, 24), (pad(f"rank {rank:,}", 12), DIM), pad(gives, 26),
                                             self._price(game.shop_cost(key), s["gold"]))))
        rows.append((("box", None), line(pad("Mystery Box", 24), (pad("", 12), DIM), pad("one lucky item", 26),
                                         self._price(game.mystery_box_cost(), s["gold"]))))
        rows.append((("egg", None), line(pad("Mystery Egg", 24), (pad("", 12), DIM), pad("one pet egg", 26),
                                         self._price(game.egg_cost(), s["gold"]))))
        self._list(body, rows)
        body += [line(), heading("Clean Code", f"you have {sc.fmt(s['clean_code'])}. Permanent, kept forever")]
        rows = []
        for key, (name, stat, step) in engine.CLEAN_CODE.items():
            gives = (f"x{1 + step} damage" if key == "architecture"
                     else effects.STATS[stat].label.format(f"+{step:.0%}"))
            rows.append((("clean", key), line(pad(name, 24), (pad(f"rank {s['clean'].get(key, 0):,}", 12), DIM),
                                              pad(gives, 26),
                                              self._price(game.clean_cost(key), s["clean_code"], " CC"))))
        self._list(body, rows)
        body += [line(), heading("Refactor", "start again, much stronger")]
        if game.can_refactor():
            text = line(("Refactor now", f"bold {ACCENT}"), f" for {sc.fmt(game.refactor_reward())} Clean Code")
        else:
            text = line((f"Opens at stage {game.refactor_stage():,}", DIM))
        self._list(body, [(("refactor", None), text)])
        body += [line(("    Resets stage, level, gold, gold upgrades and gear.", DIM)),
                 line(("    Keeps skills, pets, achievements, bestiary, titles and CodeChecks.", DIM))]
        return body, "↑↓ choose   Enter buy   b buy max drills"

    def _shop_key(self, key):
        game, picked = self.game, self._picked()
        if key == "b":
            count = game.buy_max("training")
            self.say(f"Bought {count:,} ranks of Typing Drills" if count else "Not enough gold", GOOD if count else WARN)
            return
        if key != "enter" or not picked:
            self._confirm_refactor = False
            return
        kind, name = picked
        if kind == "refactor":
            if not game.can_refactor():
                self.say(f"Reach stage {game.refactor_stage():,} first", WARN)
            elif not self._confirm_refactor:
                self._confirm_refactor = True
                self.say("Press Enter again to Refactor. Any other key cancels", WARN)
            else:
                self._confirm_refactor = False
                self.say(f"Refactored! +{sc.fmt(game.refactor())} Clean Code to spend", ACCENT)
            return
        if kind == "gold":
            done, text = game.buy(name), engine.SHOP[name][0]
        elif kind == "clean":
            done, text = game.buy_clean(name), engine.CLEAN_CODE[name][0]
        elif kind == "egg":
            done, text = game.buy_egg(), "an egg. Hatch it in Pets"
        else:
            done = game.buy_mystery_box()
            text = f"{engine.rarity_name(done['rarity'])} {game.item_name(done)}" if done else ""
        self.say(f"Got {text}" if done else "You can't afford that yet", GOOD if done else WARN)

    def _map(self, width, height):
        game, s = self.game, self.game.state
        price = game.travel_price()
        body = [heading("Regions", f"travel costs {sc.fmt(price)} gold")]
        rows = []
        for region in game.library.regions.values():
            share = game.abundance(region["id"])
            here = ("  you are here", ACCENT) if region["id"] == s["region"] else ("", "")
            rows.append((region["id"], line((pad(region["name"], 22), region["color"]),
                                            bar(share / 100, 12, self._abundance_color(share)), f" {share:>3.0f}%",
                                            (f"   more {packs.SLOTS[region['favours']].lower()}s", DIM), here)))
        self._list(body, rows)
        picked = game.library.regions.get(self._rows[min(self._selected.get("5", 0), len(rows) - 1)]) if rows else None
        if picked:
            self._detail = [line(), line((picked["flavor"], f"italic {DIM}")),
                            line(("Bosses: ", DIM), ", ".join(b["name"] for b in picked["bosses"]))]
        body += [line(), line(("Abundance raises gold, XP and drops. It falls as you clear stages here,", DIM)),
                 line(("and recovers while you're somewhere else.", DIM))]
        return body + self._ask_ai("regions"), "↑↓ choose   Enter travel"

    def _map_key(self, key):
        if key == "enter" and self._picked():
            game, region = self.game, self.game.library.regions[self._picked()]
            if region["id"] == game.state["region"]:
                self.say("You're already here", DIM)
            elif game.travel(region["id"]):
                self.say(f"Welcome to {region['name']}. {region['flavor']}", region["color"])
            else:
                self.say("Not enough gold to travel yet", WARN)

    def _skills(self, width, height):
        game, s = self.game, self.game.state
        points = s["skill_points"]
        body = [line((f"{points:,} skill point{'s' * (points != 1)}", f"bold {GOLD if points else DIM}"),
                     ("  one per level, and skills have no top rank", DIM))]
        branches = {}
        for skill in game.library.skills.values():
            branches.setdefault(skill["branch"], []).append(skill)
        for branch, skills in branches.items():
            body += [line(), heading(branch, f"{game.branch_points(branch):,} points")]
            rows = []
            for skill in skills:
                rank = s["skills"].get(skill["id"], 0)
                if game.skill_open(skill["id"]):
                    cost = game.skill_cost(skill["id"])
                    end = ("" if cost == 1 else f"  costs {cost}", DIM)
                    style = ""
                else:
                    end, style = (f"  needs {skill['needs']} in {branch}", WARN), DIM
                rows.append((skill["id"], line((pad(skill["name"], 20), style), (f"{rank:>4,}  ", GOOD if rank else DIM),
                                               (effects.describe_all(skill["effects"], max(1, rank)), style or DIM), end)))
            self._list(body, rows)
        return body + self._ask_ai("skills"), "↑↓ choose   Enter learn   a spend all points here"

    def _skills_key(self, key):
        skill_id = self._picked()
        if key not in ("enter", "a") or not skill_id:
            return
        game, count = self.game, 0
        while game.learn(skill_id):
            count += 1
            if key == "enter":
                break
        skill = game.library.skills[skill_id]
        if count:
            self.say(f"{skill['name']} is now rank {game.state['skills'][skill_id]:,}. {skill['flavor']}", GOOD)
        elif not game.skill_open(skill_id):
            self.say(f"Put {skill['needs']} points in {skill['branch']} first", WARN)
        else:
            self.say("Not enough skill points", WARN)

    def _pets(self, width, height):
        game, s = self.game, self.game.state
        eggs = s["eggs"]
        body = [line((f"{eggs:,} egg{'s' * (eggs != 1)}", f"bold {GOLD if eggs else DIM}"),
                     ("" if eggs else "  bosses and quests drop them", DIM)), line(),
                heading("Your pets", f"{sum(p in game.library.pets for p in s['pets'])} of {len(game.library.pets)}. "
                                     f"Resting pets still give {engine.PET_BENCH:.0%}")]
        rows = []
        if eggs:
            rows.append(("egg", line((f"Hatch an egg{f' ({eggs:,} waiting)' if eggs > 1 else ''}", f"bold {GOLD}"))))
        for pet_id, pet in s["pets"].items():
            info = game.library.pets.get(pet_id)
            face = info["face"] if info else "?"
            stars = game.pet_stars(pet)
            rows.append((pet_id, line(pad(face, 13), pad(game.pet_name(pet_id), 25), f"level {pet['level']:<6,}",
                                      (f"★{stars}  " if stars else "    ", GOLD),
                                      ("with you" if pet_id == s["pet"] else "", GOOD))))
        self._list(body, rows)
        picked = self._rows[min(self._selected.get("7", 0), len(rows) - 1)] if rows else None
        if picked in game.library.pets:
            info, pet = game.library.pets[picked], s["pets"][picked]
            next_form = next((at for at in engine.PET_FORMS_AT if pet["level"] < at), None)
            grows = (f"Evolves at level {next_form}" if next_form
                     else "Earns a star each time its level doubles past 50")
            self._detail = [line(), line((info["flavor"], f"italic {DIM}")),
                            *self._wrapped("Gives ", effects.describe_all(info["effects"], game.pet_scale(pet)), width, ""),
                            line(("Next level ", DIM), bar(pet["xp"] / engine.pet_xp_needed(pet["level"]), 16, GOOD),
                                 (f"  {grows}", DIM))]
        if not s["pets"]:
            body.append(line(("  No pets yet.", DIM)))
        enter = "hatch" if picked == "egg" else "take with you"
        return body + self._ask_ai("pets"), f"↑↓ choose   Enter {enter}   h hatch egg"

    def _pets_key(self, key):
        game = self.game
        if key == "h" or (key == "enter" and self._picked() == "egg"):
            pet_id = game.hatch()
            if pet_id:
                if not game.state["eggs"]:
                    # the egg row is gone, so rest on the pet that's already with you
                    self._selected["7"] = list(game.state["pets"]).index(game.state["pet"])
                stars = game.state["pets"][pet_id]["stars"]
                face = game.library.pets[pet_id]["face"]
                self.say(f"{face}  {game.pet_name(pet_id)} " + (f"gained star {stars}!" if stars else "hatched!"), GOLD)
            else:
                self.say("No eggs to hatch", DIM)
        elif key == "enter" and self._picked():
            game.choose_pet(self._picked())
            self.say(f"{game.pet_name(self._picked())} is coming with you", GOOD)

    def _goals(self, width, height):
        game, s = self.game, self.game.state
        page = GOAL_PAGES[self.goal_page]
        tabs = []
        for name in GOAL_PAGES:
            tabs += [(name, f"bold {ACCENT}" if name == page else DIM), "   "]
        body = [line(*tabs), line()]
        if page == "Quests":
            body.append(line((f"{s['streak']} day streak", f"bold {WARN}"),
                             (f"  +{s['streak']}% XP. A missed day only costs one", DIM)))
            body.append(line())
            for quest in s["quests"]:
                done = game.quest_progress(quest) if not quest["done"] else quest["goal"]
                body.append(line(("✓ " if quest["done"] else "  ", GOOD), pad(quest["name"], 26),
                                 bar(done / quest["goal"], 16, GOOD if quest["done"] else BLUE),
                                 f" {done:,} / {quest['goal']:,} ", (packs.COUNTERS[quest["counts"]], DIM)))
            if not s["quests"]:
                body.append(line(("  Today's quests appear with your first keystroke.", DIM)))
            extra = s["quests_done_today"] - engine.QUESTS_PER_DAY
            body += [line(), line((f"{s['quests_done_today']} done today. " + (
                "Overtime quests keep coming." if extra >= 0 else "Finish all three for an egg."), DIM))]
        elif page == "Achievements":
            body.append(line((f"Every one repeats at ten times the goal. "
                              f"+{sum(s['achievements'].values())}% damage and gold so far", DIM)))
            for row in game.library.achievements.values():
                tier, have = s["achievements"].get(row["id"], 0), s["counters"].get(row["counts"], 0)
                goal = row["first_goal"] * 10 ** tier
                body.append(line(pad(row["name"], 27), (pad(sc.roman(tier) if tier else "", 5), GOLD),
                                 bar(have / goal, 12, GOLD), f" {sc.fmt(have)} / {sc.fmt(goal)} ",
                                 (packs.COUNTERS[row["counts"]], DIM)))
        else:
            body.append(line((f"Milestones at 10, 100, 1,000... kills. +{game.bestiary_tiers() * 0.5:.1f}% damage so far", DIM)))
            for region in game.library.regions.values():
                beasts = region["monsters"] + region["bosses"]
                seen = sum(b["id"] in s["bestiary"] for b in beasts)
                body += [line(), line((region["name"], f"bold {region['color']}"), (f"  {seen} of {len(beasts)}", DIM))]
                for beast in beasts:
                    kills = s["bestiary"].get(beast["id"], 0)
                    tier = engine.goal_tier(kills, 10)
                    if kills:
                        body.append(line("  ", pad(beast["name"], 24), f"{kills:>7,}  ",
                                         ("◆" * min(tier, 8) + " " * (4 - min(tier, 4)), GOLD), (beast["flavor"], DIM)))
                    else:
                        body.append(line(("  ???", DIM)))
            body += self._ask_ai("regions")
        return body, "←→ page   ↑↓ scroll"

    def _goals_key(self, key):
        if key in ("left", "right"):
            self.goal_page = (self.goal_page + (1 if key == "right" else -1)) % len(GOAL_PAGES)

    def _checks(self, width, height):
        game, checks = self.game, self.game.state["checks"]
        ready = checks["ready"]
        share = checks["charge"] / engine.CODECHECK_KILLS
        body = [line((f"{ready} CodeCheck{'s' * (ready != 1)} ready", f"bold {GOLD if ready else DIM}"),
                     ("  press c to answer  " if ready else "  press c to practise  ", DIM),
                     bar(1 if ready >= engine.CODECHECK_MAX else share, 12, BLUE)), line(),
                heading("Languages", "switch on the ones you want to learn")]
        cards, flagged = checks["cards"], codechecks.flagged_ids(game.library, checks)
        rows = []
        for language in game.library.codechecks.values():
            on = checks["enabled"].get(language["id"])
            known = sum(codechecks.known(cards, i) for i in language["checks"])
            mastery = checks["mastery"].get(language["id"], {"level": 1})["level"]
            rows.append((language["id"], line((" on  " if on else " off ", f"bold {GOOD}" if on else DIM),
                                              pad(language["name"], 25), (f"Mastery {mastery:<5,}", GOLD if on else DIM),
                                              f"{known} of {len(language['checks'])} known")))
        self._list(body, rows)
        picked = game.library.codechecks.get(self._rows[min(self._selected.get("9", 0), len(rows) - 1)]) if rows else None
        if picked:
            self._detail = [line(), heading(picked["name"], "topics open as you learn")]
            for topic, known, total, is_open in codechecks.topic_progress(picked, cards):
                self._detail.append(line("  ", (pad(topic, 28), "" if is_open else DIM), bar(known / total, 12, BLUE),
                                 f" {known}/{total}", ("" if is_open else "  locked", DIM)))
        if flagged:
            body += [line(), line((f"{len(flagged)} flagged. Ask your AI: ", DIM),
                                  ("\"Fix my flagged CodeChecks in Programigy\"", BLUE))]
        body += self._ask_ai("codechecks")
        body += [line(), line(("Another language? Ask your AI: ", DIM),
                              ("\"Add CodeChecks for Rust to Programigy\"", BLUE))]
        return body, "↑↓ choose   Enter switch on/off   c answer a CodeCheck"

    def _checks_key(self, key):
        if key == "enter" and self._picked():
            language = self.game.library.codechecks[self._picked()]
            on = self.game.toggle_language(language["id"])
            self.say(f"{language['name']} CodeChecks are {'on. Kills now charge them' if on else 'off'}", GOOD if on else DIM)

    def _stats(self, width, height):
        game, s = self.game, self.game.state
        body = [heading("All time")]
        for key, label in packs.COUNTERS.items():
            body.append(line(f"{sc.fmt(s['counters'].get(key, 0)):>10}  ", (label, DIM)))
        body.append(line(f"{sc.fmt(s['gold_earned']):>10}  ", ("gold earned", DIM)))
        lib = game.library
        body += [line(), heading("Content", f"Programigy {__version__}"),
                 line(f"  {len(lib.regions)} regions, {len(lib.monsters())} monsters, {len(lib.items)} items, "
                      f"{len(lib.pets)} pets, {len(lib.skills)} skills"),
                 line(f"  {sum(len(x['checks']) for x in lib.codechecks.values())} CodeChecks in "
                      f"{len(lib.codechecks)} languages"),
                 line(("  Want more of anything? Ask your AI, e.g. ", DIM), ("\"Add 5 new pets to Programigy\"", BLUE))]
        problems = lib.problems + self.problems
        if problems:
            body += [line(), line((f"{len(problems)} problem{'s' * (len(problems) != 1)}", f"bold {BAD}"),
                                  ("  run python3 validate.py for details", DIM))]
            body += [line("  ", (packs.clean_text(p), WARN)) for p in problems]
        return body, "↑↓ scroll   m mute   q quit"

    # ---------------- answering a CodeCheck ----------------
    def open_check(self):
        if not self.game.languages_on():
            self.tab = "9"
            self.say("Switch on a language first", WARN)
            return
        language, check = self.game.next_check()
        if not check:
            self.say("No questions left to ask. Every one is flagged", WARN)
            return
        self.check = {"language": language, "check": check, "typed": "", "result": None, "flagged": False}
        self.message = ("", "")

    def _check_screen(self, width):
        game, ask = self.game, self.check
        check, result = ask["check"], ask["result"]
        ready = game.state["checks"]["ready"]
        prize = (f"⚡ {game.check_reward(check)} guaranteed crits and an item" if ready else "practice, no prize")
        if result:
            prize = ""
        body = [line((f"CodeCheck: {ask['language']['name']}", f"bold {BLUE}"), (f" · {check['topic']}", DIM),
                     (f" · {'●' * check['level']}{'○' * (3 - check['level'])}", DIM), "   ", (prize, GOLD)), line()]
        filled = check["answers"][0] if result else packs.BLANK
        for row in check["code"].expandtabs(4).split("\n"):
            before, blank, after = row.partition(packs.BLANK)
            body.append(line("    ", (before, ""), (filled, f"bold {GOOD if result else GOLD}") if blank else "", (after, "")))
        body.append(line())
        if not result:
            body += [line(("Hint: ", DIM), check["hint"]), line(),
                     line(("> ", f"bold {ACCENT}"), (ask["typed"], "bold"), ("█", ACCENT))]
            return self._wrap(body, width)
        right, crits, item = result
        if right:
            body.append(line(("Correct! ", f"bold {GOOD}"), check["explain"]))
            if crits:
                body += [line(), line((f"⚡ Your next {crits} hits are crits", GOLD))]
            if item:
                body.append(line(("Found ", DIM), (f"{engine.rarity_name(item['rarity'])}: {game.item_name(item)}",
                                                   rarity_color(item["rarity"]))))
        else:
            others = check["answers"][1:]
            body += [line(("Not quite. ", f"bold {WARN}"), "You typed ", (ask["typed"], "bold"),
                          ". The answer is ", (check["answers"][0], f"bold {GOOD}"),
                          (f" (or {', '.join(others)})" if others else "", DIM)),
                     line(check["explain"]), line(),
                     line(("Nothing lost. You'll see this one again soon.", DIM))]
        if ask["flagged"]:
            body += [line(), line(("Flagged. Ask your AI: ", DIM), ("\"Fix my flagged CodeChecks in Programigy\"", BLUE))]
        return self._wrap(body, width)

    def _wrap(self, body, width):
        wrapped = []
        for text in body:
            text.no_wrap = False
            wrapped += list(text.wrap(self.console, width)) or [line()]
        return wrapped

    def _check_help(self):
        if not self.check["result"]:
            return "Type your answer   Enter submit   Esc back, the question will wait"
        return "c next question   f flag as wrong or unclear   Esc back"

    def _check_key(self, key):
        ask = self.check
        if ask["result"]:
            key = key.lower()
        if key == "esc":
            self.check = None
        elif ask["result"]:
            if key in ("c", "enter"):
                self.check = None
                self.open_check()
            elif key == "f" and not ask["flagged"]:
                try:
                    codechecks.flag(self.game.library, self.game.state["checks"], ask["check"], ask["typed"])
                    ask["flagged"] = True
                except OSError as err:
                    self.say(f"Couldn't save the flag: {err}", BAD)
        elif key == "enter":
            if ask["typed"].strip():
                ask["result"] = self.game.answer(ask["language"], ask["check"], ask["typed"])
                if self.sounds:
                    self.sounds.play("right" if ask["result"][0] else "wrong")
        elif key == "backspace":
            ask["typed"] = ask["typed"][:-1]
        elif len(key) == 1 and len(ask["typed"]) < 60:
            ask["typed"] += key

    # ---------------- keys ----------------
    def say(self, text, color=""):
        self.message = (text, color)
        self.dirty = True

    def key(self, key):
        if key in ("focus", "blur"):
            self.focused = key == "focus"
            return
        self.dirty = True
        if self.check:
            self._check_key(key)
            return
        key = key.lower()       # shortcuts work with Caps Lock on
        if key != "enter":
            self._confirm_refactor = False
        self.message = ("", "")
        names = [k for k, _ in TABS]
        if key in names:
            self.tab = key
        elif key in ("tab", "backtab"):
            self.tab = names[(names.index(self.tab) + (1 if key == "tab" else -1)) % len(names)]
        elif key in ("up", "down", "pageup", "pagedown", "home", "end"):
            step = {"up": -1, "down": 1, "pageup": -10, "pagedown": 10, "home": -10**6, "end": 10**6}[key]
            page = self._page()
            top = len(self._rows) - 1 if self._rows else 10**6
            self._selected[page] = max(0, min(top, self._selected.get(page, 0) + step))
        elif key == "c":
            self.open_check()
        elif key == "m":
            self.game.state["muted"] = not self.game.state["muted"]
            if self.sounds:
                self.sounds.muted = self.game.state["muted"]
            self.say("Sound off" if self.game.state["muted"] else "Sound on", DIM)
        elif key == "q":
            if self.on_quit:
                self.on_quit()
        elif self.tab in self._handlers:
            self._handlers[self.tab](key)
