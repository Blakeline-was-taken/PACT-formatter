"""
Export panel filter definitions and the pure functions used to filter rows.

The card filters shown in the export panel are described by the tables below,
so adding a filter on another cards.csv column usually means adding
one line to CARD_TEXT_FILTERS (free-text search) or CARD_LIST_FILTERS
(pick one or more values). Cost checkboxes come from registry.COST_FILTERS.
"""

import csv
import operator
import re

from model.text import strip_rich_text_tags
from ..registry import COST_GEMS, parse_sigil_entry, split_csv_list

# What can be exported, as shown in the "Export type" dropdown.
EXPORT_TYPES = ("Cards", "Sigils", "Traits")


# =======================================================================
# Card filter definitions
# =======================================================================

# Free-text filters: (label, cards.csv column, tooltip).
# A card matches when the column contains the typed text (ignoring case).
CARD_TEXT_FILTERS = (
    ("Card Name", "Card Name", "Show cards whose names contain this text."),
    ("Temple", "Temple", "Show cards whose temple contains this text."),
    ("Tier", "Tier", "Show cards whose tier contains this text."),
)

# Multi-value filters: (title, cards.csv column).
# The values offered are every value used in that column (see card_list_values()).
CARD_LIST_FILTERS = (
    ("Sigils", "Sigils"),
    ("Traits", "Traits"),
    ("Tribes", "Tribes"),
    ("Artists", "Credit"),
)

# Stat filters: {cards.csv column: tag of the sigils/traits that replace this stat}.
STAT_FILTERS = {
    "Power": "power_sigil",
    "Health": "health_sigil",
}

# Comparisons offered for stats ("" means "don't filter").
STAT_COMPARISONS = {
    "=": operator.eq,
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "!=": operator.ne,
}
STAT_OPERATORS = ("",) + tuple(STAT_COMPARISONS)


# =======================================================================
# Reading values
# =======================================================================

def load_csv(path):
    """Return every row of a CSV file as a dictionary."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def unique(values):
    """Return the distinct non-empty values, trimmed and sorted ignoring case."""
    cleaned = {value.strip() for value in values if value and value.strip()}
    return sorted(cleaned, key=str.casefold)


def display_name(value):
    """Return a name without rich-text markup: "{color:red}Bee{/color}" -> "Bee"."""
    return strip_rich_text_tags(value or "").strip()


def card_list_values(row, column):
    """
    Return the individual values of a card's list column.

    Tribes are separated by spaces.
    Sigils are returned without their conditional ("Cell_Airborne" -> "Airborne").
    """
    value = row.get(column) or ""

    if column == "Tribes":
        return value.replace(",", " ").split()

    values = split_csv_list(value)

    if column == "Sigils":
        return [parse_sigil_entry(item)[0] for item in values]

    return values


def cost_tokens(value):
    """
    Return the resources found in a Cost cell, as the tokens used by COST_FILTERS.

    For example "2 blood + 1 shattered emerald" -> {"blood", "shattered", "emerald"}.
    """
    text = (value or "").lower()
    if not text or text == "none":
        return {"free"}

    tokens = set()

    if "free" in text:
        tokens.add("free")

    if "blood" in text:
        tokens.add("blood")

    if "bone" in text:
        tokens.add("bone")

    # Energy can also be written as "<n> cell".
    if "energy" in text or re.search(r"\b\d+\s*cell", text):
        tokens.add("energy")

    if "max" in text or "overcharge" in text:
        tokens.add("max")

    if "shattered" in text:
        tokens.add("shattered")

    for gem in COST_GEMS:
        if gem in text:
            tokens.add(gem)

    return tokens


def numeric_stat(value):
    """
    Return a stat as a number, or None if it isn't one.

    Gemified stats ("orange_+1_3") use their base value (3).
    """
    cleaned = strip_rich_text_tags(str(value or "")).strip()

    if "_" in cleaned:
        cleaned = cleaned.rsplit("_", 1)[-1]

    try:
        return float(cleaned)
    except ValueError:
        return None


# =======================================================================
# Matching
# =======================================================================

def matches_stat(value, comparison, target):
    """
    Return whether a stat passes a comparison such as ">= 2".

    An empty comparison or target always passes. Non-numeric stats or
    targets never pass.
    """
    if not comparison or not target.strip():
        return True

    try:
        expected = float(target)
    except ValueError:
        return False

    actual = numeric_stat(value)
    if actual is None:
        return False

    return STAT_COMPARISONS[comparison](actual, expected)


def matches_values(values, selected, require_all, require_only):
    """
    Return whether a row's values pass a multi-value filter.

    Arguments:
        values:        the row's values.
        selected:      the values picked in the filter (nothing picked always passes).
        require_all:   the row must have every selected value (otherwise: at least one).
        require_only:  the row must have no value besides the selected ones.
    """
    if not selected:
        return True

    row_values = {value.casefold() for value in values}
    requested = {value.casefold() for value in selected}

    if require_all:
        has_requested = requested.issubset(row_values)
    else:
        has_requested = bool(requested & row_values)

    if require_only and not row_values.issubset(requested):
        return False

    return has_requested
