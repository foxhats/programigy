# Adding content to Programigy

This guide is for AI assistants (and people) adding regions, items, pets, skills, quests, achievements or CodeChecks. Content is JSON only. You never need to change the Python code.

## Steps

1. **Pick the file.** For the player's own game, create `my_content/<type>/<pack_name>.json`. Git ignores that folder, so updates never clash with it. Only edit `content/` when the player wants to contribute to the project itself.
2. **Read the matching built-in pack** in `content/` for tone and format, and so you don't repeat what exists.
3. **Write the pack** using the formats below.
4. **Check it:** `python3 validate.py my_content/<type>/<pack_name>.json`. Fix everything it reports and run it again until it passes.
5. **Tell the player** what you added. If the game is running, the pack appears within a few seconds. No restart is needed.

Folders inside `my_content/` are only for tidiness. One file can mix any sections, so a themed pack can hold a region, its items and a pet together.

## Pack format

```json
{
  "pack": "my_ducks",
  "author": "optional",
  "about": "optional, one line",
  "items": [ ... ],
  "pets": [ ... ]
}
```

- `pack` must be unique, such as `rust_basics` or `space_theme`. Don't reuse a built-in name like `core_items` or `lua`.
- Every `id` uses lowercase letters, digits and `_`, up to 40 characters. IDs only need to be unique inside the pack.
- **Never change an `id` once the player has used the pack.** Saves refer to it. Changing names, text and effects is fine.

## Effects

Items, affixes, pets and skills have an `effects` list. An effect is a `stat`, a `power`, and optionally a condition in `when`:

```json
"effects": [{"stat": "crit_chance", "power": 2, "when": "boss"}]
```

- `power` is 1, 2 or 3. The game turns it into real numbers and scales it, so you never write percentages.
- At most 3 effects, with 5 power in total.
- An effect with a `when` is twice as strong, because it's only active some of the time.
- Combine stats and conditions to make things feel different. "Crit chance at night" is more interesting than "more damage".

| Stat | What it does |
|---|---|
| `damage` | all damage |
| `crit_chance` | over 100% becomes super-crits |
| `crit_damage` | how hard crits hit |
| `combo_power` | how much the combo adds to damage |
| `combo_time` | a longer pause before the combo ends |
| `overdrive_start` | a lower combo for Overdrive |
| `finisher` | the Ctrl+S hit |
| `finisher_speed` | a shorter finisher cooldown |
| `gold` | gold from kills |
| `xp` | XP from kills |
| `luck` | more drops, and rarer ones |
| `egg_chance` | pet eggs from bosses |
| `pet_xp` | faster pet levels |
| `abundance` | regions stay rich for longer |
| `travel_cost` | travelling between regions |
| `rested` | the bonus after a break |
| `quest_reward` | gold and XP from quests |
| `codecheck_speed` | how quickly CodeChecks charge |
| `codecheck_crits` | guaranteed crits for right answers |

| Condition | Active |
|---|---|
| `overdrive` | in Overdrive |
| `boss` | against bosses |
| `wounded` | against monsters below 30% health |
| `fresh` | against monsters above 90% health |
| `combo_50` | at 50+ combo |
| `rested` | while rested |
| `codecheck` | during CodeCheck crits |
| `high_abundance` | in regions above 80% abundance |
| `low_abundance` | in regions below 60% abundance |
| `night` | at night (10pm to 5am) |
| `weekend` | at the weekend |

## Tone

Bug-hunting fantasy: RPG gear and monsters made of programming jokes. Short, dry and friendly. Flavour text is one or two short sentences.

- Good: *Missing Semicolon. "Error reported 200 lines away from it."*
- Avoid: explaining the joke, memes that date quickly, and anything that mocks beginners, real people or groups.

## Sections

### regions

```json
{
  "id": "cloud_peaks", "name": "Cloud Peaks", "color": "#a0c4ff", "favours": "mug",
  "flavor": "Somebody else's mountain.",
  "monsters": [
    {"id": "cold_start", "name": "Cold Start", "flavor": "Give it a minute."},
    {"id": "surprise_bill", "name": "Surprise Bill", "flavor": "You left it running."},
    {"id": "yaml_yeti", "name": "YAML Yeti", "flavor": "One space too many."}
  ],
  "bosses": [{"id": "region_outage", "name": "Region Outage", "flavor": "The status page says all is well."}]
}
```

- `favours` is the gear slot that drops most there: `keyboard`, `chair`, `mug` or `charm`.
- 3 to 20 monsters (6 is typical) and 1 to 20 bosses (2 is typical). Names up to 26 characters.
- `color` and monster `flavor` are optional, but please include them.
- Adding regions doesn't upset the balance, however many there are.

### items and affixes

```json
"items": [{"id": "foam_sword", "slot": "charm", "name": "Foam Debugging Sword", "flavor": "Swing gently.",
           "effects": [{"stat": "finisher", "power": 2}]}],
"affixes": [{"id": "haunted", "name": "Haunted", "effects": [{"stat": "damage", "power": 2, "when": "night"}]}]
```

Rarity and level are rolled by the game. An affix name goes before the item name ("Haunted Foam Debugging Sword"), so use an adjective.

### pets

```json
{"id": "fox", "forms": ["Kit", "Quick Fox", "Brown Fox", "Lazy Dog Jumper"], "face": "/\\_^^_/\\",
 "flavor": "Uses every letter at least once.", "effects": [{"stat": "combo_power", "power": 2}]}
```

Exactly 4 `forms`: the hatchling, then evolutions at levels 10, 25 and 50. `face` is up to 12 characters of text art.

### skills

```json
{"id": "pair_up", "name": "Pair Programming", "branch": "Teamwork", "flavor": "Two heads, one keyboard.",
 "needs": 3, "effects": [{"stat": "xp", "power": 1}]}
```

- Use an existing `branch` (Impact, Flow, Fortune, Wisdom) or a new name to create a branch. A new branch works best with 4 to 6 skills.
- `needs` is how many points must be spent in the branch first, from 0 to 50. Give at least one skill in a new branch `0`, or nobody can start it.
- Skills have unlimited ranks, so keep each one to 1 or 2 power.

### quests

```json
{"id": "crit_day", "name": "Sharpen the pencils", "counts": "crits", "min_goal": 60, "size": 2}
```

The goal grows with the player's usual day and never drops below `min_goal`. `size` is 1 (small), 2 or 3 (large), and also sets the reward.

`counts` can be: `keys`, `kills`, `bosses`, `crits`, `finishers`, `overdrives`, `stages`, `levels`, `items`, `rares`, `travels`, `eggs`, `codechecks` or `best_combo`.

### achievements

```json
{"id": "night_shift", "name": "Ten Thousand Taps", "counts": "keys", "first_goal": 10000, "title": "Tap Dancer"}
```

It repeats at 10 times the goal, forever. `title` is what the player can wear. `counts` can be anything a quest can count, plus `quests`, `days`, `refactors` and `best_stage`.

### prefixes

`{"id": "sentient", "name": "Sentient"}`. An adjective for monsters that return at later stages.

### codechecks

Short fill-in-the-blank questions that teach a language. One language per file:

```json
{
  "pack": "rust",
  "codechecks": {
    "language": "rust",
    "name": "Rust",
    "topics": ["Variables", "Ownership"],
    "checks": [
      {"id": "var_mut", "topic": "Variables", "level": 1,
       "code": "let ____ score = 0;\nscore += 1;",
       "answers": ["mut"],
       "hint": "Variables can't change unless you add this three-letter keyword.",
       "explain": "Rust variables are immutable by default. mut lets them change."}
    ]
  }
}
```

**To add to a language that already exists**, use a new `pack` name and the same `language` and `name`. Topics and questions are joined to the existing ones. Built-in languages: `lua`, `cpp`, `gdscript`.

| Field | Rules |
|---|---|
| `topics` | In teaching order. Each opens after 60% of the one before it is known. Aim for at least 4 questions each |
| `level` | 1 fundamental, 2 needs some thought, 3 tricky |
| `code` | Exactly one blank, written as 4 underscores. Up to 8 lines of 68 characters |
| `answers` | **Every** correct answer. The first is shown as the solution |
| `hint` | Up to 140 characters. Must not contain the answer |
| `explain` | Up to 200 characters. One idea worth remembering |
| `syntax` | Next to `language`. `cpp`, `gdscript` or `lua` to have answers compiled by `validate.py`. Leave it out for other languages |
| `setup` | Optional. Hidden code that comes before the snippet when compiling, such as variables it uses. In GDScript, a script called `res://player.gd` exists |
| `scope` | Optional. `body` (default) puts the snippet inside a function. `file` is for functions, classes and imports |

Writing good questions:

1. **Test one idea.** The blank should be the thing being taught, not a variable name or trivia.
2. **Leave no doubt.** Ask yourself what else could fit. Add it to `answers`, or add a comment to the code that rules it out.
3. **Hint at the meaning.** Help the player work it out: "Joining text uses two dots, not a plus sign" teaches more than "it's punctuation".
4. **Don't put the blank next to another underscore**, as in `set_____`. Blank out the whole word.
5. **Be correct.** Players trust these. Use the current version of the language, and run real code if you're unsure.
6. **Start easy.** A new language needs about 40 questions over 6 to 9 topics, with roughly half at level 1.

Answers ignore extra spaces but not capital letters.

## Fixing flagged CodeChecks

When a player presses `f` on a bad question, it's added to `my_content/flagged_codechecks.json` with what they typed and what was accepted. To fix them:

1. Find each question by its `id`, which is `pack.id`, in `content/codechecks/` or `my_content/codechecks/`.
2. Decide whether the answer they typed should be accepted, or the question is unclear or wrong. If the question was right all along, make the hint or explanation clearer.
3. Edit it, keeping the same `id`, and run `validate.py`. The question returns to the game by itself once its content changes.
4. Remove the fixed entries from the flagged file.

## If you need something new

If an idea needs a stat or condition that doesn't exist, use the closest one. Adding one means changing `programigy/effects.py` and using it in `programigy/engine.py`, so ask the player first. Then run `python3 -m unittest` and `python3 sim.py`.
