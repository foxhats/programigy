import json
import re
import unittest

from programigy import effects, packs

GUIDE = (packs.ROOT / "docs" / "ADDING_CONTENT.md").read_text(encoding="utf-8")


class Guide(unittest.TestCase):
    """An AI only knows what the guide says, so it has to match the code."""

    def test_every_stat_and_condition_is_listed(self):
        for name, stat in effects.STATS.items():
            self.assertIn(f"| `{name}` | {stat.help} |", GUIDE)
        for name, text in effects.CONDITIONS.items():
            self.assertIn(f"| `{name}` | {text} |", GUIDE)
        rows = set(re.findall(r"^\| `(\w+)` \|", GUIDE, re.M))
        fields = {"topics", "level", "code", "answers", "hint", "explain", "syntax", "setup", "scope"}
        self.assertEqual(rows, set(effects.STATS) | set(effects.CONDITIONS) | fields)

    def test_every_section_and_counter_is_explained(self):
        for section in packs.SECTIONS:
            self.assertRegex(GUIDE, rf"### .*\b{section}\b")
        for counter in packs.COUNTERS:
            self.assertIn(f"`{counter}`", GUIDE)

    def test_the_examples_are_valid(self):
        blocks = re.findall(r"```json\n(.*?)```", GUIDE, re.S)
        found = {}
        for block in blocks:
            if "[ ... ]" in block or block.startswith("\"effects\""):
                continue
            if block.startswith("\"items\""):
                data = json.loads("{" + block + "}")
                found.update(data)
            else:
                data = json.loads(block)
                kind = next((name for key, name in (("codechecks", "codechecks"), ("monsters", "regions"),
                             ("forms", "pets"), ("branch", "skills"), ("min_goal", "quests"),
                             ("first_goal", "achievements")) if key in data))
                found[kind] = data["codechecks"] if kind == "codechecks" else [data]
        self.assertEqual(set(found), set(packs.SECTIONS) - {"prefixes"})
        found["codechecks"]["topics"] = ["Variables"]       # the example shows only one question
        self.assertEqual(packs.check_pack({"pack": "guide", **found})[1], [])


if __name__ == "__main__":
    unittest.main()
