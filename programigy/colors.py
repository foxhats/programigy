"""Rarity colours, shared by the overlay and the terminal."""

RARITY_COLORS = ["#aab2bf", "#7bd88f", "#5eb1ff", "#c792ea", "#ffb454", "#ff5370"]
STAR_COLOR = "#ffe66d"      # Mythic and beyond


def rarity_color(rarity):
    return RARITY_COLORS[rarity] if rarity < len(RARITY_COLORS) else STAR_COLOR
