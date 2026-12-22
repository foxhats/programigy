"""The on-screen part: combo number, monster health bar and short popups.

It never takes focus and lets every click through.
"""

import collections
import colorsys
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

from . import config  # noqa: E402
from .colors import rarity_color  # noqa: E402

WIDTH, HEIGHT = 380, 118
BAR_WIDTH, BAR_HEIGHT = 170, 5
TEXT = (0.92, 0.94, 0.98)

# Which events pop up, how important each is, its colour, and how several at
# once are summed up.
POPUPS = {
    "refactor": (9, "#4ecdc4", None),
    "achievement": (7, "#ffd166", "{n} achievements!"),
    "pet": (6, "#7bd88f", None),
    "egg": (6, "#ffd166", "{n} eggs found!"),
    "codecheck_ready": (6, "#82aaff", None),
    "refactor_ready": (6, "#4ecdc4", None),
    "content": (6, "#82aaff", None),
    "mastery": (5, "#82aaff", None),
    "quest": (5, "#7bd88f", "{n} quests done!"),
    "streak": (5, "#ffb454", None),
    "region_low": (4, "#aab2bf", None),
    "rested": (4, "#7bd88f", None),
    "loot": (3, None, None),
    "level": (2, "#8ecae6", "+{n} levels!  Now {text}"),
    "boss": (1, "#ef476f", "{n} bosses defeated!"),
}
MIN_LOOT_RARITY = 2
ROUTINE = 3             # popups this important or less are held back when it's busy


def rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def format_text(combo):
    return f"{config.LABEL_TEXT} x{combo}" if config.LABEL_TEXT else f"x{combo}"


def tier_size(combo):
    if combo < 10:
        return 20
    if combo < 30:
        return 22
    if combo < 60:
        return 25
    return 26


def tier_color(combo, overdrive, now):
    if overdrive:
        return colorsys.hsv_to_rgb((now * config.RAINBOW_SPEED) % 1.0, 1.0, 1.0)
    if combo < 10:
        return rgb("#8ecae6")
    if combo < 30:
        return rgb("#ffd166")
    if combo < 60:
        return rgb("#f4a261")
    return rgb("#ef476f")


class PopupQueue:
    """Shows one popup at a time, most important first.

    Events of the same kind are merged, so a flood of levels is one line. Late
    in the game, loot, levels and bosses come constantly, so those wait their
    turn, and loot only shows when it's rarer than your usual finds.
    """

    KEEP = 6                # popups allowed to wait
    REST = 1.0              # seconds after any popup
    ROUTINE_REST = 9.0      # seconds after any popup before a routine one
    STALE = 20.0            # seconds before a waiting routine popup is dropped

    def __init__(self):
        self._finds = collections.deque(maxlen=30)
        self._waiting = collections.OrderedDict()   # kind -> [count, text, data]
        self.current = None                         # (text, color, start time)
        self._free_at = -self.ROUTINE_REST

    def _is_special(self, rarity):
        as_good = sum(found >= rarity for found in self._finds)
        self._finds.append(rarity)
        return rarity >= MIN_LOOT_RARITY and as_good <= 0.2 * max(10, len(self._finds))

    def add(self, kind, text, data, now=None):
        if kind not in POPUPS or not text or not config.POPUPS:
            return
        if kind == "loot" and not self._is_special(data["rarity"]):
            return
        count = data.get("amount", 1)
        if kind in self._waiting:
            old = self._waiting[kind]
            old[0] += count
            # keep the best loot, and the newest of anything else
            if kind != "loot" or data["rarity"] >= old[2]["rarity"]:
                old[1], old[2] = text, data
            return
        self._waiting[kind] = [count, text, data, time.monotonic() if now is None else now]
        if len(self._waiting) > self.KEEP:
            del self._waiting[min(self._waiting, key=lambda k: POPUPS[k][0])]

    def update(self, now):
        if self.current and now - self.current[2] > config.POPUP_SECONDS:
            self.current, self._free_at = None, now + self.REST
        for kind in [k for k, v in self._waiting.items()
                     if POPUPS[k][0] <= ROUTINE and now - v[3] > self.STALE]:
            del self._waiting[kind]
        if self.current is None and self._waiting and now >= self._free_at:
            kind = max(self._waiting, key=lambda k: POPUPS[k][0])
            if POPUPS[kind][0] <= ROUTINE and now < self._free_at - self.REST + self.ROUTINE_REST:
                return
            count, text, data, _ = self._waiting.pop(kind)
            _, color, several = POPUPS[kind]
            if several and count > 1:
                text = several.format(n=count, text=text.rstrip("!"))
            if kind == "loot":
                color = rarity_color(data["rarity"])
            self.current = (text, rgb(color), now)

    def alpha(self, now):
        if not self.current:
            return 0.0
        age, length = now - self.current[2], config.POPUP_SECONDS
        return max(0.0, min(1.0, age / 0.15, (length - age) / 0.4))


class Painter:
    """Draws the overlay onto any cairo context. Has no window of its own."""

    def __init__(self, game):
        self.game = game
        self.popups = PopupQueue()
        self.combo_alpha = 0.0
        self.shown_combo = 0
        self.shown_hp = 1.0
        self._flash_until = 0.0
        self._was_overdrive = False
        game.on_event(self._event)

    def _event(self, kind, text, data):
        self.popups.add(kind, text, data)
        if kind == "finisher":
            self._flash_until = time.monotonic() + 0.25

    def update(self, now):
        """Moves animations on. Returns True if anything needs drawing."""
        game, before = self.game, self.combo_alpha
        if game.combo:
            self.shown_combo, self._was_overdrive = game.combo, game.in_overdrive
            self.combo_alpha = 1.0
        else:
            step = config.POLL_MS / 1000 / max(0.05, config.FADE_DURATION)
            self.combo_alpha = max(0.0, self.combo_alpha - step)
        monster = game.state["monster"]
        real = max(0.0, min(1.0, float(monster["hp"] / monster["max"])))
        self.shown_hp = real if real > self.shown_hp else self.shown_hp + (real - self.shown_hp) * 0.5
        had_popup = self.popups.current is not None
        self.popups.update(now)
        return bool(self.combo_alpha or before or had_popup or self.popups.current)

    def draw(self, cr, width, height, now):
        right, bottom = config.CORNER.endswith("right"), config.CORNER.startswith("bottom")
        # lines are stacked away from the screen edge: combo, bar, name, popup
        lines = [(self._combo, 44), (self._bar, 12), (self._name, 20), (self._popup, 30)]
        y = height if bottom else 0
        for paint, line_height in lines:
            if not bottom:
                paint(cr, width, y, line_height, right, now)
                y += line_height
            else:
                y -= line_height
                paint(cr, width, y, line_height, right, now)

    def _text(self, cr, text, size, color, alpha, width, y, line_height, right, family=None):
        layout = PangoCairo.create_layout(cr)
        font = Pango.FontDescription()
        font.set_family(family or "Sans")
        font.set_weight(Pango.Weight.BOLD)
        font.set_size(int(size * Pango.SCALE))
        layout.set_font_description(font)
        layout.set_text(text, -1)
        layout.set_width((width - 8) * Pango.SCALE)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(0)
        layout.set_alignment(Pango.Alignment.RIGHT if right else Pango.Alignment.LEFT)
        _, text_height = layout.get_pixel_size()
        cr.move_to(4, y + (line_height - text_height) / 2)
        # a soft dark edge keeps text readable on any background
        PangoCairo.layout_path(cr, layout)
        cr.set_source_rgba(0, 0, 0, 0.55 * alpha)
        cr.set_line_width(2.5)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke_preserve()
        cr.set_source_rgba(*color, alpha)
        cr.fill()

    def _combo(self, cr, width, y, line_height, right, now):
        if self.combo_alpha <= 0 or not self.shown_combo:
            return
        combo = self.shown_combo
        self._text(cr, format_text(combo), tier_size(combo), tier_color(combo, self._was_overdrive, now),
                   self.combo_alpha, width, y, line_height, right, config.FONT_FAMILY)

    def _bar(self, cr, width, y, line_height, right, now):
        if self.combo_alpha <= 0 or not config.SHOW_HP_BAR:
            return
        boss = self.game.state["monster"]["boss"]
        long = BAR_WIDTH * (1.4 if boss else 1)
        x, top = (width - 4 - long if right else 4), y + (line_height - BAR_HEIGHT) / 2
        cr.set_source_rgba(0, 0, 0, 0.5 * self.combo_alpha)
        cr.rectangle(x - 1, top - 1, long + 2, BAR_HEIGHT + 2)
        cr.fill()
        color = (1, 1, 1) if now < self._flash_until else rgb("#ef476f" if boss else "#7bd88f")
        cr.set_source_rgba(*color, 0.9 * self.combo_alpha)
        cr.rectangle(x, top, long * self.shown_hp, BAR_HEIGHT)
        cr.fill()

    def _name(self, cr, width, y, line_height, right, now):
        if self.combo_alpha > 0 and config.SHOW_HP_BAR:
            self._text(cr, self.game.state["monster"]["name"], 9, TEXT, 0.8 * self.combo_alpha,
                       width, y, line_height, right)

    def _popup(self, cr, width, y, line_height, right, now):
        alpha = self.popups.alpha(now)
        if alpha > 0:
            text, color, _ = self.popups.current
            self._text(cr, text, 11.5, color, alpha, width, y, line_height, right)


class Overlay(Gtk.Window):
    def __init__(self, game):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.painter = Painter(game)
        self.set_title("Programigy")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_app_paintable(True)
        self.set_default_size(WIDTH, HEIGHT)
        self.stick()

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        self.transparent = bool(visual and screen.is_composited())
        if visual:
            self.set_visual(visual)
        self.connect("draw", self._on_draw)
        self.connect("realize", lambda *_: self.input_shape_combine_region(cairo.Region()))
        screen.connect("monitors-changed", lambda *_: self.place())
        screen.connect("size-changed", lambda *_: self.place())
        self.place()

    def place(self):
        screen = Gdk.Display.get_default()
        monitor = screen.get_primary_monitor() or screen.get_monitor(0)
        area = monitor.get_geometry()
        right, bottom = config.CORNER.endswith("right"), config.CORNER.startswith("bottom")
        x = area.x + (area.width - WIDTH - config.MARGIN if right else config.MARGIN)
        y = area.y + (area.height - HEIGHT - config.MARGIN if bottom else config.MARGIN)
        self.move(x, y)

    def refresh(self, now):
        """The window only exists on screen while there is something to show."""
        if self.painter.update(now):
            if not self.get_visible():
                self.show_all()
            self.queue_draw()
        elif self.get_visible():
            self.hide()

    def _on_draw(self, _widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        self.painter.draw(cr, WIDTH, HEIGHT, time.monotonic())
        return True
