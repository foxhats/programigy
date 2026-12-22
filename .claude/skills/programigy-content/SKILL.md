---
name: programigy-content
description: Add or fix Programigy game content. Use when the user asks for more CodeChecks (quiz questions for learning a programming language, such as "add CodeChecks for C++"), regions, monsters, items, gear, pets, skills, quests, achievements or a themed pack, says they've run out of something in the game, or wants flagged CodeChecks fixed.
---

Read `docs/ADDING_CONTENT.md` in the Programigy folder, then follow its steps.

- Put new packs in `my_content/<type>/<name>.json`, unless the user wants to contribute to the project itself.
- If they didn't say how much, add a useful amount: about 40 questions for a new language, 15 to 20 harder ones for an existing language, 2 or 3 regions, 5 pets, 10 to 20 items, or one skill branch.
- Run `python3 validate.py <file>` and fix everything it reports before you finish.
- Finish with a short list of what's new. A running game picks it up within a few seconds.
