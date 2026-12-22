import copy
import datetime
import unittest
from decimal import Decimal

from programigy import config, engine, packs
from programigy import scaling as sc
from tests.helpers import codecheck_pack, item, make_game, type_keys


class Scaling(unittest.TestCase):
    def test_huge_stages(self):
        self.assertAlmostEqual(sc.log10(sc.monster_hp(100_000)), 99_999 * 0.0492180227 + 1.69897, places=2)
        self.assertGreater(sc.monster_hp(1_000_001), sc.monster_hp(1_000_000))
        self.assertAlmostEqual(float(sc.monster_hp(1)), 50)

    def test_numbers_read_well(self):
        for value, text in ((0, "0"), (99_999, "99,999"), (123_456, "123K"), (12_345_678, "12.3M"),
                            (Decimal(10) ** 15, "1.00aa"), (Decimal(10) ** 18, "1.00ab")):
            self.assertEqual(sc.fmt(value), text)
        self.assertEqual(sc.fmt(Decimal(10) ** (3 * (5 + 26 * 26))), "1.00aaa")

    def test_combo_has_no_cap(self):
        self.assertEqual(sc.combo_multiplier(100), 2)
        self.assertGreater(sc.combo_multiplier(100_000), sc.combo_multiplier(10_000))


class Fighting(unittest.TestCase):
    def test_keys_do_damage_and_build_combo(self):
        game = make_game()
        type_keys(game, 5)
        self.assertEqual(game.combo, 5)
        self.assertLess(game.state["monster"]["hp"], game.state["monster"]["max"])

    def test_combo_ends_after_a_pause(self):
        game = make_game()
        now = type_keys(game, 5)
        game.tick(now + config.DECAY_SECONDS - 0.1)
        self.assertEqual(game.combo, 5)
        game.tick(now + game.combo_time() + 0.1)
        self.assertEqual(game.combo, 0)

    def test_backspace_only_keeps_the_combo(self):
        game = make_game()
        now = type_keys(game, 5)
        before = copy.deepcopy(game.state)
        now += game.combo_time() - 0.1
        game.keep_combo(now)
        now += game.combo_time() - 0.1
        game.tick(now)
        self.assertEqual(game.combo, 5)
        game.keep_combo(now + 0.2)      # too late, the combo has run out
        self.assertEqual(game.combo, 0)
        self.assertEqual(game.state, before)

    def test_one_kill_per_key_with_damage_carried_over(self):
        game = make_game()
        game.hit(0.1)       # the first key of a day recalculates power
        game.power = sc.monster_hp(1) * 1000
        game.hit(0.2)
        self.assertEqual(game.state["counters"]["kills"], 1)
        self.assertEqual(game.state["monster"]["hp"], 1)

    def test_finisher_hits_hard_then_cools_down(self):
        game = make_game()
        game.state["monster"]["hp"] = game.state["monster"]["max"] = Decimal(10**6)
        game.hit(1.0)
        plain = 10**6 - game.state["monster"]["hp"]
        game.hit(1.1, finisher=True)
        big = 10**6 - game.state["monster"]["hp"] - plain
        game.hit(1.2, finisher=True)
        self.assertGreater(big, plain * 3)
        self.assertEqual(game.state["counters"]["finishers"], 1)
        game.hit(1.3 + game.finisher_cooldown(), finisher=True)
        self.assertEqual(game.state["counters"]["finishers"], 2)

    def test_stage_waits_until_you_are_strong_enough(self):
        game = make_game()
        game.state["stage"], game.state["kill"] = 200, 9
        game._spawn()
        game.state["monster"]["hp"] = Decimal(1)
        game.hit(0.1)
        self.assertEqual(game.state["stage"], 200)
        self.assertTrue(game.state["holding"])
        game.state["shop"]["training"] = 2000
        game._refresh()
        game.state["kill"] = 9
        game._spawn()
        game.state["monster"]["hp"] = Decimal(1)
        game.hit(0.2)
        self.assertGreater(game.state["stage"], 200)
        self.assertFalse(game.state["holding"])

    def test_rested_after_a_break(self):
        game = make_game()
        type_keys(game, 1)
        self.assertEqual(game.state["rested_left"], 0)
        game.test_clock.now += engine.RESTED_AFTER + 1
        type_keys(game, 1, start=1000)
        self.assertGreater(game.state["rested_left"], 100)

    def test_deep_game_still_works(self):
        game = make_game()
        game.state.update(stage=100_000, level=100_000)
        game.state["clean"]["architecture"] = 46_500
        game._refresh()
        game._spawn()
        type_keys(game, 200)
        self.assertGreater(game.state["counters"]["kills"], 100)
        self.assertGreater(game.buy_max("training"), 0)
        self.assertGreaterEqual(game.state["gold"], 0)


class Regions(unittest.TestCase):
    def test_abundance_falls_here_and_recovers_elsewhere(self):
        game = make_game()
        here, other = list(game.library.regions)[:2]
        game.state["abundance"][other] = 50.0
        game._use_up_region()
        self.assertEqual(game.abundance(here), 96.0)
        self.assertEqual(game.abundance(other), 51.0)
        for _ in range(100):
            game._use_up_region()
        self.assertEqual(game.abundance(here), engine.ABUNDANCE_FLOOR)

    def test_travel_costs_gold(self):
        game = make_game()
        other = list(game.library.regions)[1]
        self.assertFalse(game.travel(other))
        game.state["gold"] = game.travel_price()
        self.assertTrue(game.travel(other))
        self.assertEqual(game.state["gold"], 0)
        self.assertEqual(game.state["region"], other)


class Gear(unittest.TestCase):
    def test_better_gear_waits_and_worse_gear_becomes_gold(self):
        game = make_game()
        game.state["gear"]["keyboard"] = item(level=10)
        game._refresh()
        game.state["bag"] = [item(level=30, uid=1), item(level=20, uid=2)]
        self.assertGreater(game.upgrade_percent(game.state["bag"][0]), 0)
        self.assertEqual(game.equip_best(), 1)
        self.assertEqual(game.state["gear"]["keyboard"]["uid"], 1)
        self.assertEqual(game.state["bag"], [])
        self.assertGreater(game.state["gold"], 0)

    def test_bag_never_overflows(self):
        game = make_game()
        for slot in packs.SLOTS:
            game.state["gear"][slot] = item(slot)
        game.state["stage"] = 500
        for _ in range(300):
            game.give_item()
        self.assertLessEqual(len(game.state["bag"]), engine.BAG_SIZE)

    def test_rarity_goes_past_mythic_and_luck_helps(self):
        game = make_game()
        plain = [game.roll_rarity(0) for _ in range(20_000)]
        lucky = [game.roll_rarity(20) for _ in range(20_000)]
        self.assertGreater(max(lucky), engine.MYTHIC + 1)
        self.assertGreater(sum(lucky), sum(plain) * 2)
        counts = [plain.count(r) for r in range(6)]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(engine.rarity_name(engine.MYTHIC + 3), "Mythic ★3")

    def test_buy_max_never_overspends(self):
        game = make_game()
        for gold in (0, 19, 20, 21, 500, 10**9, Decimal(10) ** 300):
            game.state["gold"], before = Decimal(gold), game.state["shop"].get("training", 0)
            bought = game.buy_max("training")
            self.assertGreaterEqual(game.state["gold"], 0)
            self.assertEqual(game.state["shop"].get("training", 0), before + bought)


class Growth(unittest.TestCase):
    def test_levels_give_skill_points(self):
        game = make_game()
        game.gain_xp(sc.xp_needed(1) + sc.xp_needed(2))
        self.assertEqual((game.state["level"], game.state["skill_points"]), (3, 2))
        self.assertTrue(game.learn("core_skills.strong_typing"))
        self.assertFalse(game.learn("core_skills.sharp_eye"))      # branch needs 3 points

    def test_pets_evolve_and_duplicates_add_stars(self):
        game = make_game()
        game.state["eggs"] = 200
        while game.hatch():
            pass
        self.assertEqual(set(game.state["pets"]), set(game.library.pets))
        self.assertTrue(all(p["stars"] > 0 for p in game.state["pets"].values()))
        pet = game.state["pets"][game.state["pet"]]
        first = game.pet_name(game.state["pet"])
        pet["level"] = 50
        self.assertNotEqual(game.pet_name(game.state["pet"]), first)
        stars = game.pet_stars(pet)
        pet["level"] = 400
        self.assertEqual(game.pet_stars(pet), stars + 3)

    def test_refactor_keeps_the_right_things(self):
        game = make_game()
        s = game.state
        self.assertEqual(game.refactor(), 0)
        s.update(stage=60, level=70, gold=Decimal(999), eggs=2, streak=4)
        s["skills"]["core_skills.strong_typing"] = 5
        s["pets"]["core_pets.duck"] = {"level": 9, "xp": 0.0, "stars": 1}
        s["shop"]["training"] = 50
        s["gear"]["mug"] = item("mug", 60)
        game._refresh()
        reward = game.refactor()
        self.assertGreater(reward, engine.REFACTOR_REWARD)
        self.assertEqual((s["stage"], s["level"], s["gold"], s["shop"]), (1, 1, 0, {}))
        self.assertIsNone(s["gear"]["mug"])
        self.assertEqual((s["clean_code"], s["refactors"], s["eggs"], s["streak"]), (reward, 1, 2, 4))
        self.assertIn("core_pets.duck", s["pets"])
        self.assertEqual(s["skills"]["core_skills.strong_typing"], 5)
        self.assertGreater(game.refactor_stage(), engine.REFACTOR_STAGE)
        weak = game.power
        self.assertTrue(game.buy_clean("architecture"))
        self.assertGreater(game.power, weak)

    def test_achievements_repeat_at_ten_times_the_goal(self):
        game = make_game()
        game._count("kills", 100)
        self.assertEqual(game.state["achievements"]["core_goals.kills"], 1)
        game._count("kills", 10_000)
        self.assertEqual(game.state["achievements"]["core_goals.kills"], 3)
        game.state["title"] = "core_goals.kills"
        self.assertEqual(game.title(), "Bug Slayer III")


class Days(unittest.TestCase):
    def test_quests_finish_and_overtime_never_ends(self):
        game = make_game()
        type_keys(game, 1)
        self.assertEqual(len(game.state["quests"]), engine.QUESTS_PER_DAY)
        for _ in range(25):
            for quest in [q for q in game.state["quests"] if not q["done"]]:
                amount = quest["goal"] if quest["counts"] in packs.PEAK_COUNTERS else quest["goal"] + 1
                game._count(quest["counts"], amount)
        self.assertGreater(game.state["quests_done_today"], 20)
        self.assertTrue([q for q in game.state["quests"] if not q["done"]])
        self.assertGreaterEqual(game.state["eggs"], 1)

    def test_a_missed_day_costs_one_streak_day(self):
        game = make_game()
        for _ in range(5):
            type_keys(game, 1)
            game.test_clock.now += 86_400
        self.assertEqual(game.state["streak"], 5)
        game.test_clock.now += 86_400       # one day missed
        type_keys(game, 1)
        self.assertEqual(game.state["streak"], 5)

    def test_clock_going_backwards_is_harmless(self):
        game = make_game()
        type_keys(game, 1)
        game.test_clock.now -= 5 * 86_400
        type_keys(game, 5)
        self.assertEqual(game.state["streak"], 1)

    def test_night_effects(self):
        game = make_game()
        moment = datetime.datetime(2024, 1, 6, 23, 0)       # a Saturday night
        game.test_clock.now = moment.timestamp()
        self.assertLessEqual({"night", "weekend"}, game.conditions())


class CodeCheckRewards(unittest.TestCase):
    def setUp(self):
        library = packs.load([packs.BUILT_IN])
        library.codechecks.clear()
        library.add(packs.check_pack(codecheck_pack())[0], "demo")
        self.game = make_game(library)

    def test_nothing_charges_until_a_language_is_on(self):
        self.game.power = sc.monster_hp(1)
        type_keys(self.game, 100)
        self.assertEqual(self.game.state["checks"]["ready"], 0)
        self.game.toggle_language("demo")
        self.game.power = sc.monster_hp(400)
        type_keys(self.game, 2000, start=100)
        self.assertEqual(self.game.state["checks"]["ready"], engine.CODECHECK_MAX)

    def test_right_wrong_and_practice(self):
        game, checks = self.game, self.game.state["checks"]
        game.toggle_language("demo")
        checks["ready"] = 1
        language, check = game.next_check()
        self.assertEqual(game.answer(language, check, "nope"), (False, 0, None))
        self.assertEqual(checks["ready"], 1)                # wrong answers cost nothing
        language, check = game.next_check()
        right, crits, found = game.answer(language, check, f"  {check['answers'][0]} ")
        self.assertTrue(right and found)
        self.assertGreaterEqual(crits, engine.CODECHECK_CRITS)
        self.assertEqual((checks["ready"], game.state["crits_left"]), (0, crits))
        game.state["monster"]["hp"] = game.state["monster"]["max"] = Decimal(10**9)
        type_keys(game, crits)
        self.assertEqual(game.state["counters"]["crits"], crits)
        language, check = game.next_check()
        self.assertEqual(game.answer(language, check, check["answers"][0]), (True, 0, None))


if __name__ == "__main__":
    unittest.main()
