"""Card CSV access and the description of each cards.csv column in the editor."""

import csv
import logging
from dataclasses import dataclass
from pathlib import Path

from ..gui_helpers import safe_filename
from ..paths import CARD_ART_PATH as ASSET_PATH
from ..paths import CARD_EXPORT_FOLDER, CARDS_PATH, DATA_PATH

# Column order used when cards.csv has to be written without a header to copy.
# Keep it aligned with data/cards.csv so the CLI and renderer can read new files.
CARD_FIELDS = [
    "Card Name", "Art File", "Temple", "Tier", "Cost", "Power", "Health",
    "Sigils", "Token", "Traits", "Tribes", "Flavor Text", "Credit", "Tags",
]


# =======================================================================
# Card editor form description
# =======================================================================
# Each entry of CARD_COLUMNS describes how one cards.csv column is edited.
# The card editor builds its form from this table, in this order, so:
#
# - to change a label, tooltip or suggestions, edit the entry below.
# - to support a new CSV column, add an entry (an existing kind is usually enough).
# - a column of cards.csv that has no entry still gets a plain text field at the bottom of the form,
# so its values are never lost when saving.
#
# The widget used for each kind is chosen in fields.create_card_field().

# Kinds of editor widget.
TEXT = "text"                  # single line of text
CHOICE = "choice"              # text with a dropdown of suggestions
ART_FILE = "art file"          # image filename with a "Choose file..." button
STAT = "stat"                  # power/health value with optional gemification
COST = "cost"                  # ordered resources joined by " + "
SIGIL_LIST = "sigil list"      # ordered sigils, each with a conditional
LIST = "list"                  # ordered values joined by ", "
SPACE_LIST = "space list"      # ordered values joined by spaces (tribes)
TAGS = "tags"                  # simple tags + background, symbols, extra cells, display name

# Where a field's suggestions come from.
NO_SUGGESTIONS = ""            # free text only
COLUMN_VALUES = "column"       # values already used in this column by other cards
SIGIL_NAMES = "sigils"         # names from sigils.csv
TRAIT_NAMES = "traits"         # names from traits.csv
TRIBE_NAMES = "tribes"         # every tribe already used by a card


@dataclass(frozen=True)
class CardColumn:
    """
    How one cards.csv column appears in the card editor.

    Fields:
        name:         the CSV header.
        kind:         which editor widget to use (see the kinds above).
        tooltip:      help text for the field.
        label:        text shown next to the field (defaults to the CSV header).
        suggestions:  where the field's suggestions come from (see above).
        empty_value:  value shown when the cell is empty (used by stats).
        rich_text:    TEXT fields only: add the rich-text menu and shortcuts
                      ({color:...}, {sigil:...}, {icon:...}, \n).
    """

    name: str
    kind: str
    tooltip: str
    label: str = ""
    suggestions: str = NO_SUGGESTIONS
    empty_value: str = ""
    rich_text: bool = False

    @property
    def form_label(self):
        """Return the text shown next to the field in the form."""
        return self.label or self.name


CARD_COLUMNS = (
    CardColumn(
        "Card Name", TEXT,
        "Name shown on the card.",
        rich_text=True,
    ),
    CardColumn(
        "Flavor Text", TEXT,
        "Narrative text shown on the card.",
        rich_text=True,
    ),
    CardColumn(
        "Temple", CHOICE,
        "Temple used to choose the card's assets and template.",
        suggestions=COLUMN_VALUES,
    ),
    CardColumn(
        "Tier", CHOICE,
        "Tier used to choose the card's assets and template.",
        suggestions=COLUMN_VALUES,
    ),
    CardColumn(
        "Art File", ART_FILE,
        "Card-art image filename from the general card-art asset folder.",
        label="Art file",
    ),
    CardColumn(
        "Power", STAT,
        "Base power value, or the text value used for gemification.",
        empty_value="0",
    ),
    CardColumn(
        "Health", STAT,
        "Base health value, or the text value used for gemification.",
        empty_value="1",
    ),
    CardColumn(
        "Cost", COST,
        "Build the card's cost by adding resources.",
    ),
    CardColumn(
        "Sigils", SIGIL_LIST,
        "Add sigils, or \"TRIBAL\"/\"RAINBOW\" for the non-sigil-specific conditionals. Each row can have a conditional.",
        suggestions=SIGIL_NAMES,
    ),
    CardColumn(
        "Traits", LIST,
        "Add traits.",
        suggestions=TRAIT_NAMES,
    ),
    CardColumn(
        "Tribes", SPACE_LIST,
        "Tribes displayed with tribe icons.",
        suggestions=TRIBE_NAMES,
    ),
    CardColumn(
        "Token", LIST,
        "Values inserted in order wherever a sigil or trait description contains the TOKEN keyword.",
    ),
    CardColumn(
        "Credit", LIST,
        "Artist attributions shown at the bottom of the card.",
        suggestions=COLUMN_VALUES,
    ),
    CardColumn(
        "Tags", TAGS,
        "Appearance and layout tags used when rendering this card.",
    ),
)


def columns_for_fieldnames(fieldnames):
    """
    Return the CardColumn of every field to show, in form order.

    Columns described in CARD_COLUMNS come first.
    Any other column of the CSV file gets a plain text field after them.
    """
    columns = list(CARD_COLUMNS)
    described = {column.name for column in CARD_COLUMNS}

    for name in fieldnames:
        if name and name not in described:
            columns.append(CardColumn(name, TEXT, f"Value of the \"{name}\" column in cards.csv."))

    return columns


# =======================================================================
# Export file paths
# =======================================================================

def card_export_filenames(rows, sorted_by_folder):
    """
    Choose an export filename for every card, avoiding duplicates.

    Cards are named after their art file.
    When two cards in the same folder would get the same name, later ones get "_2", "_3"... added.
    Returns one filename per row, in the same order.
    """
    # Filenames already taken, per destination folder (lowercase, for Windows).
    used_by_folder = {}
    filenames = []

    for row in rows:
        # Name after the art file, or after the card name if there's no art file.
        art_file = row.get("Art File") or ""
        if not art_file:
            art_file = f"{row.get('Card Name') or 'export'}.png"

        # Keep only the file's name if a full path was given.
        art_file = art_file.replace("\\", "/").rsplit("/", 1)[-1]
        filename = safe_filename(art_file)

        # Cards only clash with other cards exported to the same folder.
        if sorted_by_folder:
            temple_folder = safe_filename(row.get("Temple", "")).casefold()
            tier_folder = safe_filename(row.get("Tier", "")).casefold()
            folder = (temple_folder, tier_folder)
        else:
            folder = ()
        used = used_by_folder.setdefault(folder, set())

        # Add _2, _3... until the name is free.
        candidate = filename
        suffix_number = 1
        while candidate.casefold() in used:
            suffix_number += 1
            path = Path(filename)
            candidate = f"{path.stem}_{suffix_number}{path.suffix}"

        used.add(candidate.casefold())
        filenames.append(candidate)

    return filenames


def card_export_path(row, filename, output_dir, sorted_by_folder):
    """
    Return where a card image is exported.

    Sorted by folder:  <output_dir>/cards/<Temple>/<Tier>/<filename>.
    Flat:              <output_dir>/cards/<filename>.
    """
    destination = Path(output_dir) / CARD_EXPORT_FOLDER

    if sorted_by_folder:
        destination = destination / safe_filename(row.get("Temple", "")) / safe_filename(row.get("Tier", ""))

    return destination / filename


# =======================================================================
# Reading and writing cards.csv
# =======================================================================

class CardRepository:
    """Reads and writes cards.csv, and reads names used as suggestions."""

    def __init__(self, cards_path=CARDS_PATH, data_path=DATA_PATH):
        self.cards_path = cards_path
        self.data_path = data_path

    def load_cards(self):
        """
        Return (column names, list of card rows) from cards.csv.

        The column names keep the file's own order, so saving doesn't reorder columns.
        """
        with self.cards_path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = [dict(row) for row in reader]
            return reader.fieldnames or CARD_FIELDS, rows

    def load_names(self, path, key):
        """
        Return every non-empty value of one column of a data CSV.

        Used for suggestions only, so a missing or broken file just gives an empty list (and a line in error.log).

        Arguments:
            path:  a full path, or a filename inside the data folder.
            key:   the column to read.
        """
        path = self.data_path / path

        try:
            with path.open(newline="", encoding="utf-8") as handle:
                return [row[key] for row in csv.DictReader(handle) if row.get(key)]

        except (OSError, csv.Error, KeyError):
            logging.getLogger("pact").exception("Could not load suggestions from %s (column %r).", path, key)
            return []

    def save_cards(self, rows, fieldnames):
        """Write every card row to cards.csv, with the given column order."""
        with self.cards_path.open("w", newline="", encoding="utf-8") as handle:
            # extrasaction="ignore" drops any value whose column isn't in fieldnames.
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
