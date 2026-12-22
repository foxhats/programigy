# Programigy

An endless RPG that runs on the player's typing. `combo_overlay.py` starts it.

## If you were asked for more content

Regions, monsters, items, pets, skills, quests, achievements and CodeChecks (quiz questions for learning a language) are JSON packs. Read `docs/ADDING_CONTENT.md` and follow its steps. In short:

1. Put new packs in `my_content/<type>/<name>.json`.
2. Run `python3 validate.py <file>` and fix what it reports.
3. Don't change the Python code for content.

To fix flagged CodeChecks, see "Fixing flagged CodeChecks" in the same guide.

## If you were asked to change the game

- `programigy/engine.py` holds the rules and knows nothing about the screen. `scaling.py` has every growth formula, `effects.py` every stat.
- `tui.py` draws the terminal, `overlay.py` the on-screen part, and `inputs.py` counts keys.
- Promises to keep: progress has no cap, nothing punishes the player, the overlay never takes focus or clicks, packs never contain code, and which keys were pressed is never saved, logged or sent.
- Run `python3 -m unittest` after any change, and `python3 sim.py` after changing numbers.
- The player's save is in `~/.local/share/programigy/`. Don't edit it. To try things out, set `PROGRAMIGY_DATA` to a temporary folder.
