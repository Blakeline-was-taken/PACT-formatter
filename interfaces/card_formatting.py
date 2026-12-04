"""
Sigil layouts the GUI renders cards with, remembered between sessions.

The GUI ignores allow_default_formatting, allow_shortened_formatting and allow_base_game_display in config.json (those are for the CLI only).
They are chosen in the export panel's card options instead, saved as soon as they change, and used for every card the GUI renders.
"""

from PySide6.QtCore import QSettings

from model.cards import SIGIL_LAYOUT_KEYS

SETTINGS_ORGANIZATION = "Blakeline-was-taken"
SETTINGS_APPLICATION = "PACT Formatter"
_SETTINGS_GROUP = "cardFormatting"

# Checkbox label and tooltip of each layout, in the order the renderer tries them.
SIGIL_LAYOUT_OPTIONS = {
    "allow_default_formatting": (
        "Default layout",
        "Allow the full-size sigil layout. Tried first.",
    ),
    "allow_shortened_formatting": (
        "Shortened layout",
        "Allow the compact sigil layout when the default one doesn't fit.",
    ),
    "allow_base_game_display": (
        "Base game layout",
        "Allow the last-resort layout: sigil icons only, without descriptions.",
    ),
}

# Every layout is allowed until the user changes it.
DEFAULT_CARD_FORMATTING = {}
for _key in SIGIL_LAYOUT_KEYS:
    DEFAULT_CARD_FORMATTING[_key] = True


def _settings():
    return QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)


def load_card_formatting():
    """Return {layout key: bool}: the sigil layouts the GUI may use."""
    settings = _settings()
    formatting = {}
    for key, default in DEFAULT_CARD_FORMATTING.items():
        formatting[key] = settings.value(f"{_SETTINGS_GROUP}/{key}", default, type=bool)
    return formatting


def save_card_formatting(formatting):
    """Remember the sigil layouts for the next renders and sessions."""
    settings = _settings()
    for key in SIGIL_LAYOUT_KEYS:
        settings.setValue(f"{_SETTINGS_GROUP}/{key}", bool(formatting[key]))
    settings.sync()
