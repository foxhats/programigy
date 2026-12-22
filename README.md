# Programigy

An endless RPG that runs on your typing. Every key you press while coding hits a bug. Bugs drop XP, gold and loot, and a small overlay in the corner of your screen shows your combo.

It's meant for a quick hit of fun on the side. It won't measure how good a programmer you are, and it never punishes you for stopping to think.

<!-- Add a screenshot or GIF here: ![Programigy](docs/screenshot.png) -->

> **Linux with X11 only.** It doesn't work on Wayland, Windows or macOS. Ubuntu uses Wayland by default, so pick "Ubuntu on Xorg" from the gear menu on the login screen. To check what you're using: `echo $XDG_SESSION_TYPE`

## Install

On Ubuntu, Linux Mint or Debian, with Python 3.11 or newer:

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-rich python3-pynput
python3 combo_overlay.py
```

Prefer pip? `python3 -m venv --system-site-packages .venv`, then `.venv/bin/pip install -r requirements.txt`. GTK still has to come from your system's packages.

Optional: the combo number looks best in [Gorditas](https://fonts.google.com/specimen/Gorditas). Without it, your system font is used.

## How it works

- **Type** in your editor or terminal. Each key is a hit, and a longer combo hits harder. Backspace isn't a hit, it just keeps your combo from running out.
- **Ctrl+S** is your finisher. It still saves your file.
- **100 combo** starts Overdrive: more crits, better drops, and a rainbow.
- **Take a break** and you come back rested, with bonus XP.

The overlay fades when you stop, and clicks go straight through it. Everything else is in the terminal:

| Key | Tab | |
|---|---|---|
| `1` | Battle | The current fight |
| `2` | Hero | Your power, gear and title |
| `3` | Bag | Better gear waiting to be equipped |
| `4` | Shop | Upgrades, and Refactor |
| `5` | Map | Travel. Regions run low as you clear them, so move around |
| `6` | Skills | One point per level, no top rank |
| `7` | Pets | Hatch eggs and choose a companion |
| `8` | Goals | Quests, achievements and bestiary |
| `9` | CodeChecks | Choose languages to learn |
| `0` | Stats | Totals, and any problems with content packs |

`c` answers a CodeCheck, `m` mutes, and `q` quits. `Ctrl+Alt+Q` quits from anywhere.

**Nothing has a last level.** When progress slows, Refactor to start again with permanent upgrades.

## CodeChecks

Short fill-in-the-blank questions that help you learn a language. Kills charge them, they wait until you feel like it, and a right answer gives you a run of guaranteed crits and an item. Wrong answers cost nothing and come back sooner.

Lua, C++ and Advanced GDScript are included. Switch them on in tab `9`.

## Get more content with your AI

Everything in the game is a small JSON file, and there's a guide that teaches AI assistants to write them. Open Claude Code, or any AI that can edit files, in this folder and ask:

- "Add CodeChecks for Rust to Programigy"
- "Add 3 new regions with a space theme"
- "Add 5 new pets"
- "Fix my flagged CodeChecks"

New content appears in a running game within seconds. It goes in `my_content/`, which git ignores, so updating the game won't touch it.

If your AI doesn't find the guide by itself, point it to [docs/ADDING_CONTENT.md](docs/ADDING_CONTENT.md). To check packs yourself, run `python3 validate.py`. Packs contain only data and are never run as code.

## Your privacy

This program sees every key you press, in every window. That's how global key counting works, so here is exactly what it does:

- **It counts keys, and only keeps the count.** Which key it was is used for a moment to spot Backspace, Ctrl+S, Ctrl+Alt+Q and held keys, then forgotten.
- **It never saves, logs or sends which keys you press.** There is no network code.
- **It only counts in editors and terminals.** It checks the type of the active window, not its title or contents.
- **It saves** game progress, totals and the time you last typed, in `~/.local/share/programigy/`. If you flag a CodeCheck, the answer you typed into the game is kept in `my_content/` so it can be fixed.

You can check this yourself: [programigy/inputs.py](programigy/inputs.py) is the only file that sees your keys, and it's short.

## Settings

Create `~/.config/programigy/config.toml` and add what you want to change:

```toml
CORNER = "top_right"        # top_left, top_right, bottom_left, bottom_right
DECAY_SECONDS = 4           # pause allowed before the combo ends
VOLUME = 0.2                # 0 to 1
POPUPS = false              # only show the combo and health bar
COUNT_IN = ["code", "terminal"]     # or ["everywhere"]
```

If your editor isn't counted, run `xprop WM_CLASS`, click its window, and put part of that name in `COUNT_IN`. This replaces the default list. All settings are in [programigy/config.py](programigy/config.py).

`--no-terminal` shows only the overlay, and `--no-overlay` shows only the terminal.

## Contributing

New packs are welcome in `content/`. Before you open a pull request, run:

```sh
python3 validate.py
python3 -m unittest
python3 sim.py          # after changing any numbers
```

## License

[MIT](LICENSE)
