"""
Central registry of the game vocabulary understood by the GUI.

Every editor tab (card editor, sigil/trait editor, export panel and template
editor) reads its lists from here, so one edit updates the whole GUI.

The renderer itself lives in ``model/`` and must still be taught about the new
tag or conditional separately: this file only tells the GUI that it exists.
"""

from dataclasses import dataclass, field


# =======================================================================
# Shared CSV list helpers
# =======================================================================

def split_csv_list(value):
    """
    Split a comma-separated CSV cell into its trimmed, non-empty parts.

    Empty cells and the literal text "None" both mean "no values".
    """
    if not value or value == "None":
        return []

    parts = []
    for part in value.split(","):
        part = part.strip()
        if part:
            parts.append(part)
    return parts


def join_csv_list(values):
    """Join values back into a comma-separated CSV cell."""
    return ", ".join(values)


# =======================================================================
# Gems
# =======================================================================

# Gem colors usable in gemified stats, costs and sigils, in button order.
GEM_NAMES = ("green", "blue", "orange", "prism")

# Selecting this gem clears every other gem (and vice versa).
EXCLUSIVE_GEM = "prism"


def is_gem_name(text):
    """Return whether a piece of an underscore-encoded value is a gem name."""
    return text.casefold() in GEM_NAMES


# =======================================================================
# Tags
# =======================================================================

# Which CSV files a tag can be used in.
CARDS = "cards"
SIGILS_AND_TRAITS = "sigils and traits"


@dataclass(frozen=True)
class TagDefinition:
    """
    Simple on/off tag that the renderer reacts to.

    Fields:
        name:     the exact text written in the Tags column.
        tooltip:  help text shown in the tag pickers.
        used_by:  CARDS and/or SIGILS_AND_TRAITS, which decides where it's offered.
    """

    name: str
    tooltip: str
    used_by: tuple


# The order here is the order tags are listed in the GUI's tag pickers.
TAGS = (
    TagDefinition(
        "conduit_indicator",
        "Show a conduit overlay on the card's upper frame.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "mox_indicator",
        "Show a Mox indicator using selected gem tags.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "mox_green",
        "Add a green gem to the card's Mox indicator.",
        used_by=(CARDS, SIGILS_AND_TRAITS),
    ),
    TagDefinition(
        "mox_orange",
        "Add an orange gem to the card's Mox indicator.",
        used_by=(CARDS, SIGILS_AND_TRAITS),
    ),
    TagDefinition(
        "mox_blue",
        "Add a blue gem to the card's Mox indicator.",
        used_by=(CARDS, SIGILS_AND_TRAITS),
    ),
    TagDefinition(
        "mox_prism",
        "Add a prism gem to the card's Mox indicator.",
        used_by=(CARDS, SIGILS_AND_TRAITS),
    ),
    TagDefinition(
        "gemified_vanilla",
        "Use the vanilla-style gemification rendering.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "conduit_sigil_indicator",
        "Show a standard Null Conduit sigil indicator if no specific conduit sigil is assigned.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "force_shortened_format",
        "Skip the default sigil layout: start with the shortened one, even if it isn't allowed in the export options.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "force_base_game_format",
        "Use the base game sigil layout (icons only, no descriptions), even if it isn't allowed in the export options.",
        used_by=(CARDS,),
    ),
    TagDefinition(
        "power_sigil",
        "Replace the card's power with an icon.",
        used_by=(SIGILS_AND_TRAITS,),
    ),
    TagDefinition(
        "health_sigil",
        "Replace the card's health with an icon.",
        used_by=(SIGILS_AND_TRAITS,),
    ),
    TagDefinition(
        "conduit_sigil",
        "Show matching sigil conduit indicator art when available.",
        used_by=(SIGILS_AND_TRAITS,),
    ),
)


def _tag_names_for(usage):
    """Return the names of the registered tags offered for one CSV file."""
    return tuple(tag.name for tag in TAGS if usage in tag.used_by)


def _tag_tooltips_for(usage):
    """Return {tag name: tooltip} for the registered tags of one CSV file."""
    return {tag.name: tag.tooltip for tag in TAGS if usage in tag.used_by}


# Tags the GUI itself reacts to (besides listing them).
CONDUIT_SIGIL_TAG = "conduit_sigil"  # the sigil editor then offers a conduit image
MOX_TAG_PREFIX = "mox_"              # previews of mox sigils show the card's mox indicator
MOX_INDICATOR_TAG = "mox_indicator"


CARD_TAG_OPTIONS = _tag_names_for(CARDS)
CARD_TAG_TOOLTIPS = _tag_tooltips_for(CARDS)

SIGIL_TRAIT_TAG_OPTIONS = _tag_names_for(SIGILS_AND_TRAITS)
SIGIL_TRAIT_TAG_TOOLTIPS = _tag_tooltips_for(SIGILS_AND_TRAITS)


# -----------------------------------------------------------------------------
# Tags that carry a value
# -----------------------------------------------------------------------------
# These tags are not simple flags: part of the tag is a value chosen by the
# user (a background name, a sigil, a number...). The card editor shows a
# dedicated control for each of them instead of listing them with the
# simple tags above. To add a new one, add its pattern here, then teach
# parse_card_tags() and format_card_tags() below how to read and write it.

BACKGROUND_TAG_SUFFIX = "_bg"            # "<modifier>_bg"
LEFT_SYMBOL_TAG_SUFFIX = "_left_symbol"  # "<Sigil Name>_left_symbol"
RIGHT_SYMBOL_TAG_SUFFIX = "_right_symbol"
EXTRA_CELL_TAG_SUFFIX = "_extra_cell"    # "<number>_extra_cell"
DISPLAY_NAME_TAG_KEY = "display_name"    # "display_name=<text>"

SYMBOL_TAG_SUFFIXES = {
    "left": LEFT_SYMBOL_TAG_SUFFIX,
    "right": RIGHT_SYMBOL_TAG_SUFFIX,
}


def is_display_name_tag(tag):
    """Return whether a tag is a ``display_name=...`` tag (any spacing or case)."""
    key = tag.partition("=")[0]
    return key.strip().casefold() == DISPLAY_NAME_TAG_KEY


def background_from_tag(tag):
    """Return the modifier of a ``<modifier>_bg`` tag, or "" for any other tag."""
    if not tag.casefold().endswith(BACKGROUND_TAG_SUFFIX):
        return ""

    modifier = tag[:-len(BACKGROUND_TAG_SUFFIX)]
    return modifier


def extra_cells_from_tag(tag):
    """Return the count of a ``<number>_extra_cell`` tag, or None for any other tag."""
    if not tag.casefold().endswith(EXTRA_CELL_TAG_SUFFIX):
        return None

    # The number is everything before the first underscore.
    count = tag.split("_", 1)[0]
    if not count.isdigit():
        return None
    return int(count)


def parse_card_tags(value):
    """
    Split a card's Tags cell into the editor's dedicated tag controls.

    Returns a dictionary with:
        background:            the "<modifier>" of the first "<modifier>_bg" tag.
        symbols:               {"left": sigil, "right": sigil} from the *_symbol tags.
        extra_cells:           the number from the last "<n>_extra_cell" tag.
        display_name:          the text of the first display_name tag.
        display_name_enabled:  whether a display_name tag was present.
        general_tags:          every remaining tag, kept in its original order.
        tags:                  the set of every tag in the cell.
    """
    tags = split_csv_list(value)

    background = ""
    symbols = {"left": "", "right": ""}
    extra_cells = 0
    display_name = ""
    display_name_found = False

    # Every tag handled by a dedicated control is collected here so that it
    # can be left out of the general tag list.
    special_tags = set()

    for tag in tags:
        normalized = tag.casefold()

        # display_name=<text>: only the first one counts.
        if is_display_name_tag(tag):
            if not display_name_found:
                _key, separator, text = tag.partition("=")
                if not separator:
                    raise ValueError("The display_name tag must use the format 'display_name=<text>'.")
                display_name = text.strip()
                display_name_found = True
            special_tags.add(normalized)
            continue

        # <modifier>_bg: only the first one counts.
        modifier = background_from_tag(tag)
        if modifier:
            if not background:
                background = modifier.lower()
            special_tags.add(normalized)

        # <Sigil>_left_symbol / <Sigil>_right_symbol: the last one of each side counts.
        for side, suffix in SYMBOL_TAG_SUFFIXES.items():
            if normalized.endswith(suffix):
                sigil_name = tag[:-len(suffix)].strip()
                if sigil_name:
                    symbols[side] = sigil_name
                    special_tags.add(normalized)

        # <number>_extra_cell: the last one counts.
        count = extra_cells_from_tag(tag)
        if count is not None:
            extra_cells = count
            special_tags.add(normalized)

    general_tags = []
    for tag in tags:
        if tag.casefold() not in special_tags:
            general_tags.append(tag)

    return {
        "background": background,
        "tags": set(tags),
        "general_tags": general_tags,
        "symbols": symbols,
        "extra_cells": extra_cells,
        "display_name": display_name,
        "display_name_enabled": display_name_found,
    }


def format_card_tags(
        background,
        general_tags,
        left_symbol,
        right_symbol,
        extra_cells,
        display_name="",
        display_name_enabled=False,
    ):
    """
    Build a card's Tags cell from the editor's tag controls.

    The order (background, general tags, display name, symbols, extra cells)
    matches what the editor has always written, so saving an unchanged card
    leaves cards.csv unchanged.
    """
    tags = []

    background = background.strip()
    if background:
        tags.append(f"{background.lower()}{BACKGROUND_TAG_SUFFIX}")

    tags.extend(general_tags)

    if display_name_enabled:
        tags.append(f"{DISPLAY_NAME_TAG_KEY}={display_name.strip()}")

    if left_symbol.strip():
        tags.append(f"{left_symbol.strip()}{LEFT_SYMBOL_TAG_SUFFIX}")

    if right_symbol.strip():
        tags.append(f"{right_symbol.strip()}{RIGHT_SYMBOL_TAG_SUFFIX}")

    if extra_cells > 0:
        tags.append(f"{extra_cells}{EXTRA_CELL_TAG_SUFFIX}")

    return join_csv_list(tags)


# =======================================================================
# Sigil conditionals
# =======================================================================

# How a conditional is written in a card's Sigils column.
PREFIX = "prefix"           # "<keyword>_<Sigil Name>", e.g. "Cell_Airborne"
STANDALONE = "standalone"   # its own entry in the list, e.g. "tribal"
GEMIFIED = "gemified"       # "<gem>_<gem>_<Sigil Name>", e.g. "green_blue_Airborne"


@dataclass(frozen=True)
class SigilConditional:
    """
    Way of displaying a sigil on a card, understood by the renderer.

    Fields:
        label:              name shown in the GUI's conditional dropdowns.
        keyword:            text written in the Sigils column (matched case-insensitively).
                            Gemified conditionals have no keyword: they are written with gem names.
        style:              PREFIX, STANDALONE or GEMIFIED (see above).
        template_settings:  config.json settings for this conditional and their built-in defaults.
                            They are shown in the template editor's "Sigil Conditional" section.
                            Leave empty if its settings live elsewhere (or if it has none).
        template_title:     subsection title in the template editor, if different from the label.
        template_tooltip:   help shown on the template editor subsection's button.
        template_preview:   Sigils column used for the template editor's preview of this conditional.
    """

    label: str
    keyword: str
    style: str
    template_settings: dict = field(default_factory=dict)
    template_title: str = ""
    template_tooltip: str = ""
    template_preview: str = ""

    @property
    def subsection_title(self):
        """Return the title of this conditional's template-editor subsection."""
        return self.template_title or self.label


# The order here is the order conditionals are listed in the GUI.
SIGIL_CONDITIONALS = (
    SigilConditional(
        label="Cell",
        keyword="Cell",
        style=PREFIX,
        template_tooltip="Position sigils displayed in cell conditionals and set size thresholds.",
        template_preview="CELL_Template, Template",
        template_settings={
            "cell_sigil_top_displacement": 0,
            "cell_sigil_bottom_displacement": 0,
            "cell_sigil_small_max_height": 150,
            "cell_sigil_medium_max_height": 200,
        },
    ),
    SigilConditional(
        label="Conduit",
        keyword="Conduit",
        style=PREFIX,
        template_tooltip="Position sigils displayed in conduit conditionals and set size thresholds.",
        template_preview="CONDUIT_Template, Template",
        template_settings={
            "conduit_sigil_top_displacement": 0,
            "conduit_sigil_bottom_displacement": 0,
            "conduit_sigil_small_max_height": 150,
            "conduit_sigil_medium_max_height": 200,
        },
    ),
    SigilConditional(
        label="Latch",
        keyword="Latch",
        style=PREFIX,
        template_tooltip="Position latch sigils and heads, and set sigil size thresholds.",
        template_preview="LATCH_Template, Template",
        template_settings={
            "latch_sigil_top_displacement": 0,
            "latch_sigil_bottom_displacement": 0,
            "left_latch_head_border": 110,
            "right_latch_head_border": 1010,
            "latch_sigil_small_max_height": 150,
            "latch_sigil_medium_max_height": 200,
        },
    ),
    SigilConditional(
        label="Hint",
        keyword="Hint",
        style=PREFIX,
        template_tooltip="Choose the palette color used by hint-style sigils.",
        template_preview="HINT_Template",
        template_settings={
            "hint_color_index": 6,
        },
    ),
    SigilConditional(
        # Gemified sigil settings are in the template editor's Gemification section.
        label="Gemified",
        keyword="",
        style=GEMIFIED,
    ),
    SigilConditional(
        label="Rainbow",
        keyword="RAINBOW",
        style=STANDALONE,
        template_title="Arcane",
        template_tooltip="Position arcane dividers and edit their label, font, and colors.",
        template_preview="Template, RAINBOW, Template",
        template_settings={
            "arcane_sigil_top_displacement": -10,
            "arcane_sigil_bottom_displacement": -95,
            "arcane_text": "If you provide 2 mox colors:",
            "arcane_text_y": 20,
            "arcane_font_size": 43,
            "arcane_dark_color_index": 6,
            "arcane_light_color_index": 5,
        },
    ),
    SigilConditional(
        label="Tribal",
        keyword="TRIBAL",
        style=STANDALONE,
        template_tooltip="Position tribal dividers and edit their label, font, and colors.",
        template_preview="Template, TRIBAL, Template",
        template_settings={
            "tribal_sigil_top_displacement": -20,
            "tribal_sigil_bottom_displacement": -95,
            "tribal_text": "If this card shares a tribe with another:",
            "tribal_text_y": 30,
            "tribal_font_size": 43,
            "tribal_dark_color_index": 6,
            "tribal_light_color_index": 5,
        },
    ),
)

# Label used when a sigil has no conditional.
NO_CONDITIONAL = "None"


def conditionals_with_style(*styles):
    """Return the registered conditionals written in one of the given styles."""
    return tuple(conditional for conditional in SIGIL_CONDITIONALS if conditional.style in styles)


def conditional_by_label(label):
    """Return the registered conditional with this GUI label, or None."""
    for conditional in SIGIL_CONDITIONALS:
        if conditional.label == label:
            return conditional
    return None


def _conditional_by_keyword(keyword, style):
    """Return the conditional of the given style whose keyword matches, or None."""
    for conditional in conditionals_with_style(style):
        if conditional.keyword.casefold() == keyword.casefold():
            return conditional
    return None


# Labels offered on each sigil row of the card editor. Standalone conditionals
# are not offered there: they're added as their own entry in the sigil list.
SIGIL_ROW_CONDITIONAL_LABELS = (NO_CONDITIONAL,) + tuple(
    conditional.label for conditional in conditionals_with_style(PREFIX, GEMIFIED)
)

# Labels offered in the sigil editor's preview dropdown (every conditional).
PREVIEW_CONDITIONAL_LABELS = (NO_CONDITIONAL,) + tuple(
    conditional.label for conditional in SIGIL_CONDITIONALS
)

# Keywords of standalone conditionals, suggested alongside sigil names.
STANDALONE_CONDITIONAL_KEYWORDS = tuple(
    conditional.keyword for conditional in conditionals_with_style(STANDALONE)
)


def parse_sigil_entry(entry):
    """
    Decode one entry of a card's Sigils column.

    Returns (sigil name, conditional label, gems) where gems is an
    underscore-joined string ("" when the sigil isn't gemified):

        "Airborne"            -> ("Airborne", "None", "")
        "Cell_Airborne"       -> ("Airborne", "Cell", "")
        "green_blue_Airborne" -> ("Airborne", "Gemified", "green_blue")
        "tribal"              -> ("tribal", "None", "")
    """
    # Standalone conditionals are entries of their own, not wrapped sigils.
    if _conditional_by_keyword(entry, STANDALONE) is not None:
        return entry, NO_CONDITIONAL, ""

    parts = entry.split("_")

    # "<keyword>_<Sigil Name>"
    prefix_conditional = _conditional_by_keyword(parts[0], PREFIX)
    if prefix_conditional is not None:
        sigil_name = "_".join(parts[1:])
        return sigil_name, prefix_conditional.label, ""

    # "<gem>_<gem>_<Sigil Name>": gems come before the sigil name.
    gems = []
    for part in parts[:-1]:
        if is_gem_name(part):
            gems.append(part)

    if gems:
        gemified = conditionals_with_style(GEMIFIED)[0]
        return parts[-1], gemified.label, "_".join(gems)

    return entry, NO_CONDITIONAL, ""


def encode_sigil_entry(name, conditional_label, gemification=None):
    """
    Encode a sigil and its conditional for a card's Sigils column.

    Arguments:
        name:               the sigil's name.
        conditional_label:  label of a SigilConditional, or NO_CONDITIONAL.
        gemification:       the Gemification widget holding the selected gems
                            (only used when the conditional is gemified).
    """
    # Standalone conditionals typed as a sigil name are written in lowercase.
    standalone = _conditional_by_keyword(name, STANDALONE)
    if standalone is not None:
        return standalone.keyword.lower()

    conditional = conditional_by_label(conditional_label)
    if conditional is None:
        return name

    if conditional.style == PREFIX:
        return f"{conditional.keyword}_{name}"

    if conditional.style == GEMIFIED and gemification is not None:
        return gemification.value(name)

    return name


def preview_sigil_entries(name, conditional_label, gemification=None):
    """
    Return the Sigils entries used to preview a sigil with a conditional.

    Standalone conditionals are placed in front of the sigil, which is how
    they appear on a real card.
    """
    conditional = conditional_by_label(conditional_label)

    if conditional is not None and conditional.style == STANDALONE:
        return [conditional.keyword, name]

    return [encode_sigil_entry(name, conditional_label, gemification)]


def is_known_sigil_entry(entry, known_names):
    """
    Return whether the renderer can resolve a Sigils/Traits entry.

    Arguments:
        entry:        one entry of a card's Sigils or Traits cell.
        known_names:  the names of the sigils (or traits) that exist.
    """
    if entry in known_names:
        return True

    if _conditional_by_keyword(entry, STANDALONE) is not None:
        return True

    parts = entry.split("_")
    if len(parts) < 2:
        return False

    # "<keyword>_<Sigil Name>"
    if _conditional_by_keyword(parts[0], PREFIX) is not None:
        return "_".join(parts[1:]) in known_names

    # "<gem>_<gem>_<Sigil Name>": every part before the name must be a gem.
    if all(is_gem_name(part) for part in parts[:-1]):
        return parts[-1] in known_names

    return False


# =======================================================================
# Costs
# =======================================================================

# Resources suggested when building a card's cost, in suggestion order.
COST_RESOURCES = (
    "blood", "bones", "energy", "max", "free",
    "emerald", "sapphire", "ruby", "prism",
    "shattered emerald", "shattered sapphire", "shattered ruby", "shattered prism",
    "asterisk",
)

# Resources that are never preceded by an amount.
COST_RESOURCES_WITHOUT_AMOUNT = ("asterisk", "free")

# Gem resources, used to detect gem costs when filtering.
COST_GEMS = ("emerald", "ruby", "sapphire", "prism")

# Cost checkboxes of the export panel: (label shown, token found in the cost).
COST_FILTERS = (
    ("Blood", "blood"),
    ("Bones", "bone"),
    ("Energy", "energy"),
    ("Overcharge", "max"),
    ("Emerald", "emerald"),
    ("Ruby", "ruby"),
    ("Sapphire", "sapphire"),
    ("Prism", "prism"),
    ("Shatters", "shattered"),
    ("Free", "free"),
)
