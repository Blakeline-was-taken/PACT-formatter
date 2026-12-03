"""
Template editor settings, their help text and preview samples, and config.json access.

The template editor builds its whole page from TEMPLATE_SECTIONS below.

* To show a new config.json setting, add it (with its built-in default) to
  the "settings" of a section or subsection. The control is chosen from the
  default's type: True/False -> checkbox, number -> number box, [x, y] -> X/Y
  boxes, text -> text box ("font" gets a dropdown of installed fonts).
* To explain it, add it to SETTING_TOOLTIPS. Otherwise a tooltip is guessed
  from its name (see setting_tooltip()).
* Sigil conditional settings live in registry.SIGIL_CONDITIONALS instead, and
  are added to the "Sigil Conditional" section automatically.
"""

import csv
import json
from dataclasses import dataclass, field

from ..paths import CONFIG_PATH
from ..registry import SIGIL_CONDITIONALS


# =======================================================================
# Sections
# =======================================================================

@dataclass
class SettingsGroup:
    """
    Section (or subsection) of the template editor.

    Fields:
        tooltip:      help shown on the section's button.
        settings:     {config key: built-in default} edited in this section.
        preview:      sample-card values used to preview this section. Keys are
                      create_card_preview() arguments (card_name, cost, power,
                      health, sigils, traits, tribes, flavor_text, credit, tags).
                      "tags" is a list. A subsection's preview is applied on top
                      of its section's preview.
        subsections:  {name: SettingsGroup} shown as buttons inside the section.
    """

    tooltip: str
    settings: dict = field(default_factory=dict)
    preview: dict = field(default_factory=dict)
    subsections: dict = field(default_factory=dict)


# Name of the section that uses the rich-text color editor instead of settings.
RICH_TEXT_COLORS_SECTION = "Rich Text Colors"

# Section opened when a configuration layer is loaded.
DEFAULT_SECTION = "Formatting"


def _conditional_subsections():
    """Build the "Sigil Conditional" subsections from registry.SIGIL_CONDITIONALS."""
    subsections = {}

    for conditional in SIGIL_CONDITIONALS:
        # Conditionals without their own settings get no subsection.
        if not conditional.template_settings:
            continue

        subsections[conditional.subsection_title] = SettingsGroup(
            tooltip=conditional.template_tooltip,
            settings=dict(conditional.template_settings),
            preview={"sigils": conditional.template_preview},
        )

    return subsections


TEMPLATE_SECTIONS = {
    "Formatting": SettingsGroup(
        tooltip="Choose which card elements and rendering layouts are enabled.",
        settings={
            "write_card_metadata": True,
            "write_art_credit": True,
            "show_power_sigil": True,
            "show_health_sigil": True,
            "allow_colored_sigils": True,
            "colorless_symbols": True,
            "display_tribe_icons": True,
            "show_conduit_sigil_indicators": True,
            "center_card_name": True,
            "traits_at_bottom": True,
            "allow_card_bottom_removal": True,
            "allow_default_formatting": True,
            "allow_shortened_formatting": True,
            "allow_base_game_display": True,
        },
        preview={
            "card_name": "Template Preview",
            "credit": "Template Artist",
            "power": "2",
            "health": "3",
            "sigils": "TemplateIndicators",
            "traits": "TemplateTrait",
            "tribes": "Test Test",
            "tags": ["Template_left_symbol", "Template_right_symbol"],
        },
    ),
    "Text": SettingsGroup(
        tooltip="Adjust fonts, text sizes, colors, wrapping limits, and text placement.",
        settings={
            "font": "heavyweight",
            "name_font_size": 110,
            "name_max_width": 870,
            "flavor_text_font_size": 45,
            "metadata_font_size": 45,
            "art_credit_font_size": 45,
            "stats_font_size": 110,
            "flavor_text_color_index": 6,
            "metadata_color_index": 6,
            "art_credit_color_index": 6,
            "trait_color_index": 6,
            "name_top_border": 138,
            "name_left_border": 138,
            "metadata_top_border": 15,
            "art_credit_top_border": 1510,
            "flavor_text_top_border": 962,
            "flavor_text_left_border": 300,
            "flavor_text_right_border": 1000,
            "power_center": [220, 925],
            "health_center": [915, 265],
            "sigil_name_font_size": 55,
            "sigil_description_font_size": 45,
            "trait_description_font_size": 40,
        },
        preview={
            "card_name": "Template Preview",
            "credit": "Template Artist",
            "flavor_text": "Sample flavor text for previewing typography and layout.",
            "power": "2",
            "health": "3",
            "sigils": "Template",
            "traits": "TemplateTrait",
        },
    ),
    "Indicators": SettingsGroup(
        tooltip="Position tribe icons, decorative symbols, conduit/Mox indicators, and extra cells.",
        settings={
            "indicator_displacement": 15,
            "left_symbol": [130, 1440],
            "right_symbol": [1000, 1440],
            "tribes_top_border": 265,
            "tribes_left_border": 980,
            "tribes_vertical_displacement": -1,
            "extra_cells_top_border": 26,
            "extra_cells_left_border": 3,
        },
        preview={
            "flavor_text": "Sample flavor text.",
            "tribes": "Test Test",
            "tags": [
                "Template_left_symbol",
                "Template_right_symbol",
                "mox_indicator",
                "mox_green",
                "conduit_indicator",
                "2_extra_cell",
            ],
        },
    ),
    "Cost": SettingsGroup(
        tooltip="Position card costs and adjust spacing between resource icons.",
        settings={
            "cost_right_border": 99,
            "cost_left_border": 67,
            "cost_bottom_border": 91,
        },
        subsections={
            "Blood": SettingsGroup(
                tooltip="Adjust spacing between blood-cost icons.",
                settings={"blood_right_displacement": 0},
                preview={"cost": "2 blood"},
            ),
            "Bones": SettingsGroup(
                tooltip="Adjust spacing between bone-cost icons.",
                settings={"bone_right_displacement": -1},
                preview={"cost": "3 bones"},
            ),
            "Energy": SettingsGroup(
                tooltip="No additional energy-cost spacing values are available.",
                preview={"cost": "2 max + 3 energy"},
            ),
            "Gems": SettingsGroup(
                tooltip="Adjust spacing between gem-cost icons.",
                settings={"gem_right_displacement": -1},
                preview={"cost": "1 emerald + 1 sapphire + 1 ruby"},
            ),
            "Asterisk": SettingsGroup(
                tooltip="Adjust spacing between asterisk-cost icons.",
                settings={"asterisk_right_displacement": -1},
                preview={"cost": "4 bones + 2 blood + asterisk"},
            ),
        },
    ),
    "Sigils": SettingsGroup(
        tooltip="Set sigil sizing, available layout space, and trait spacing.",
        settings={
            "sigil_img_scale": 100,
            "sigil_img_space": 180,
            "sigil_space": 880,
            "sigil_vertical_spacing": 5,
            "sigil_top_displacement": 3,
            "sigil_left_border": 120,
            "sigil_bottom_border": 1430,
            "traitline_vertical_spacing": 6,
            "trait_vertical_spacing": 0,
        },
        preview={
            "flavor_text": "Sample flavor text.",
            "sigils": "Template, Template",
            "traits": "TemplateTrait, TemplateTrait",
        },
    ),
    "Gemification": SettingsGroup(
        tooltip="Position gemified stats and costs, and tune gemified sigil layouts.",
        settings={
            "gemification_font_size": 80,
            "gemification_health_top_border": 17,
            "gemification_health_horizontal_center": 101,
            "gemification_health_text_top_border": 105,
            "gemification_health_text_horizontal_center": 1015,
            "gemification_power_bottom_border": 87,
            "gemification_power_horizontal_center": 9,
            "gemification_power_text_top_border": 865,
            "gemification_power_text_horizontal_center": 95,
            "gemification_cost_bottom_border": 84,
            "gemification_cost_horizontal_center": 103,
            "gemification_cost_text_top_border": 835,
            "gemification_cost_text_horizontal_center": 1035,
            "cost_right_border_gemification_displacement": -2,
            "gemification_sigil_top_displacement": 0,
            "gemification_sigil_bottom_displacement": 0,
            "gemification_sigil_gems_right_border": 14,
            "gemification_sigil_small_max_height": 150,
            "gemification_sigil_medium_max_height": 200,
        },
        preview={
            "sigils": "green_blue_Template, Template",
            "cost": "blue_-1_1 blood",
            "power": "orange_+1_1",
            "health": "green_+2_2",
        },
    ),
    "Sigil Conditional": SettingsGroup(
        tooltip="Adjust the layout and labels used by conditional sigil styles.",
        subsections=_conditional_subsections(),
    ),
    RICH_TEXT_COLORS_SECTION: SettingsGroup(
        tooltip="Create named colors used by rich-text markup in rendered text.",
    ),
}


def _collect_defaults():
    """Return {config key: built-in default} for every setting of every section."""
    defaults = {}

    for section in TEMPLATE_SECTIONS.values():
        defaults.update(section.settings)

        for subsection in section.subsections.values():
            defaults.update(subsection.settings)

    return defaults


# Every setting the template editor can edit, with its built-in default value.
TEMPLATE_DEFAULTS = _collect_defaults()


def is_coordinate(default_value):
    """Return whether a setting is an [x, y] point (edited with two number boxes)."""
    return (
        isinstance(default_value, list)
        and len(default_value) == 2
        and all(isinstance(part, int) for part in default_value)
    )


# =======================================================================
# Setting tooltips
# =======================================================================

# Help text for settings whose name alone doesn't explain them.
SETTING_TOOLTIPS = {
    "font": "Font file used for rendered text. Options come from data/fonts.",
    "write_card_metadata": "Show card metadata such as temple, tier, and tribes.",
    "write_art_credit": "Show the card's artist credit.",
    "show_power_sigil": "Replace the power number with its tagged sigil when applicable.",
    "show_health_sigil": "Replace the health number with its tagged sigil when applicable.",
    "allow_colored_sigils": "Keep native sigil colors instead of using monochrome outline variants.",
    "colorless_symbols": "Use colorless outline variants for the card's decorative symbols.",
    "display_tribe_icons": "Show tribe icons on the card's upper-right border.",
    "show_conduit_sigil_indicators": "Show conduit sigil indicators when matching art is available.",
    "center_card_name": "Center the card title instead of anchoring it at the left border.",
    "traits_at_bottom": "Pin traits to the bottom of the layout instead of stacking them under sigils.",
    "allow_card_bottom_removal": "Allow the renderer to remove the bottom card area when needed.",
    "allow_default_formatting": "Allow the full-size primary sigil layout.",
    "allow_shortened_formatting": "Allow the compact sigil layout as a fallback when content overflows.",
    "allow_base_game_display": "Allow the final fallback layout with standalone sigil icons and no descriptions.",
    "power_center": "Shared X/Y center point for the power value or its replacement sigil, in template pixels.",
    "health_center": "Shared X/Y center point for the health value or its replacement sigil, in template pixels.",
    "left_symbol": "X/Y position of the decorative symbol at the card's bottom-left, in template pixels.",
    "right_symbol": "X/Y position of the decorative symbol at the card's bottom-right, in template pixels.",
    "arcane_text": "Label shown in the arcane conditional divider.",
    "tribal_text": "Label shown in the tribal conditional divider.",
}

# Tooltips guessed from the end of a setting's name, checked in this order.
# "{subject}" is replaced by the rest of the name, e.g. "name_font_size" -> "name".
_SUFFIX_TOOLTIPS = (
    (("_font_size",), "Font size in pixels for {subject}."),
    (("_color_index",), "1-based index into the active color palette for {subject}."),
    (("_max_width",), "Maximum text width in template pixels for {subject}."),
    (("_max_height",), "Height threshold in template pixels for {subject}."),
    (("_horizontal_center",), "Horizontal center coordinate in template pixels for {subject}."),
    (("_top_border", "_text_y"), "Vertical position in template pixels for {subject}."),
    (("_bottom_border",), "Bottom-edge position in template pixels for {subject}."),
    (("_left_border",), "Left-edge or horizontal position in template pixels for {subject}."),
    (("_right_border",), "Right-edge or horizontal boundary in template pixels for {subject}."),
    (("_center",), "Center point in template pixels for {subject}."),
    (("_vertical_spacing",), "Vertical gap in template pixels for {subject}."),
    (("_top_displacement",), "Vertical offset from the top in template pixels for {subject}."),
    (("_bottom_displacement",), "Vertical offset from the bottom in template pixels for {subject}."),
    (("_vertical_displacement",), "Vertical offset in template pixels for {subject}."),
    (("_right_displacement", "_displacement"), "Placement offset in template pixels for {subject}."),
    (("_img_scale",), "Percentage scale applied to the rendered sigil image."),
    (("_img_space", "_space"), "Available layout space in template pixels for {subject}."),
)


def setting_tooltip(key):
    """Return the help text of a setting: from SETTING_TOOLTIPS, or guessed from its name."""
    if key in SETTING_TOOLTIPS:
        return SETTING_TOOLTIPS[key]

    for suffixes, template in _SUFFIX_TOOLTIPS:
        for suffix in suffixes:
            if key.endswith(suffix):
                subject = key[:-len(suffix)].replace("_", " ")
                return template.format(subject=subject)

    return f"Adjusts {key.replace('_', ' ')} in the active template configuration."


# =======================================================================
# Configuration layers
# =======================================================================
# config.json is a tree: temple -> tier -> background modifier -> settings.
# A layer is a (temple, tier, modifier) path, where "default" means "any".

DEFAULT_LAYER = ("default", "default", "default")


def layer_paths(temple, tier, modifier):
    """
    Return the layers that apply to a selection, least specific first.

    Later layers override earlier ones. This mirrors model.load_config().
    """
    paths = [DEFAULT_LAYER]

    if temple != "default":
        paths.append((temple, "default", "default"))

    if tier != "default":
        paths.append(("default", tier, "default"))
        if temple != "default":
            paths.append((temple, tier, "default"))

    if modifier != "default":
        paths.append(("default", "default", modifier))
        if temple != "default":
            paths.append((temple, "default", modifier))
        if tier != "default":
            paths.append(("default", tier, modifier))
            if temple != "default":
                paths.append((temple, tier, modifier))

    return paths


def effective_config(config_tree, temple, tier, modifier, exclude_path=None):
    """
    Return the settings that apply to a selection, every layer merged in order.

    exclude_path leaves one layer out (used to see what a layer inherits).
    """
    effective = {}

    for path in layer_paths(temple, tier, modifier):
        if path == exclude_path:
            continue

        # Walk down the tree. A missing level means an empty layer.
        section = config_tree
        for key in path:
            if isinstance(section, dict):
                section = section.get(key, {})
            else:
                section = {}

        if isinstance(section, dict):
            effective.update(section)

    return effective


def target_layer(config_tree, path, create=False):
    """
    Return the settings dictionary of one layer.

    With create=True, missing levels are added to the tree.
    """
    section = config_tree

    for key in path:
        if create:
            section = section.setdefault(key, {})
        else:
            section = section.get(key, {})

        if not isinstance(section, dict):
            raise ValueError(f"Configuration layer '{'.'.join(path)}' is not an object.")

    return section


# =======================================================================
# Files
# =======================================================================

def read_selector_values(cards_path):
    """Return the (temples, tiers, background tags) used in cards.csv, each sorted."""
    temples, tiers, modifiers = set(), set(), set()

    # utf-8-sig also accepts files saved with a byte-order mark (by Excel, for example).
    with cards_path.open("r", newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            temple = (row.get("Temple") or "").strip()
            if temple:
                temples.add(temple)

            tier = (row.get("Tier") or "").strip()
            if tier:
                tiers.add(tier)

            for tag in (row.get("Tags") or "").split(","):
                tag = tag.strip()
                if tag.lower().endswith("_bg"):
                    modifiers.add(tag)

    def sort_values(values):
        return sorted(values, key=str.casefold)

    return sort_values(temples), sort_values(tiers), sort_values(modifiers)


def read_config(config_path=CONFIG_PATH):
    """Read config.json, checking that it has a "default" layer."""
    with config_path.open("r", encoding="utf-8") as handle:
        config_tree = json.load(handle)

    if not isinstance(config_tree, dict) or not isinstance(config_tree.get("default"), dict):
        raise ValueError("config.json must contain an object with a 'default' layer.")

    return config_tree


def write_config(config_tree, config_path=CONFIG_PATH):
    """Write config.json, indented and in UTF-8."""
    serialized = json.dumps(config_tree, indent=4, ensure_ascii=False) + "\n"
    config_path.write_text(serialized, encoding="utf-8")
