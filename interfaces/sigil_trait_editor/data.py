"""Reading and writing sigils.csv and traits.csv, and the card references to them."""

import csv
import os
import tempfile
from pathlib import Path

from ..paths import CARDS_PATH
from ..paths import CONDUIT_SIGIL_ICONS_PATH as CONDUIT_SIGIL_ICON_DIR
from ..paths import SIGIL_ICONS_PATH as SIGIL_ICON_DIR
from ..paths import SIGILS_PATH as SIGIL_PATH
from ..paths import TRAITS_PATH as TRAIT_PATH
from ..registry import join_csv_list, split_csv_list

# Columns every sigils.csv / traits.csv must have. Any other column is kept as is.
ITEM_COLUMNS = ["Name", "Description", "Tags"]

# Each collection (as named in the GUI) and the type of one of its items.
# The collection name is also the cards.csv column that lists its items.
ITEM_SECTIONS = {
    "Sigils": "Sigil",
    "Traits": "Trait",
}


def item_type_for_section(section):
    """Return the item type of a collection: "Sigils" -> "Sigil"."""
    return ITEM_SECTIONS[section]


def section_for_item_type(item_type):
    """Return the collection of an item type: "Sigil" -> "Sigils"."""
    for section, section_type in ITEM_SECTIONS.items():
        if section_type == item_type:
            return section
    raise ValueError(f"Unknown item type {item_type!r}.")


def normalize_sigil_name(name):
    """
    Return the icon filename (without extension) used for a sigil name.

    Spaces and the characters ' , - ! ? are removed: "Touch of Death!" -> "TouchofDeath".
    """
    return name.translate(str.maketrans("", "", " ',-!?"))


def conduit_icon_name(name):
    """
    Return the conduit indicator filename (without extension) for a sigil name.

    Only spaces are removed here, which is what the renderer looks for.
    """
    return name.replace(" ", "")


def _read_item_file(path):
    """Return (column names, rows) of a sigils/traits CSV, checking its required columns."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)

        if reader.fieldnames is None:
            raise csv.Error(f"{path} has no CSV header")

        missing_fields = set(ITEM_COLUMNS) - set(reader.fieldnames)
        if missing_fields:
            missing = ", ".join(sorted(missing_fields))
            raise csv.Error(f"{path} is missing required CSV columns: {missing}")

        return list(reader.fieldnames), [dict(row) for row in reader]


def _find_item(data, name):
    """Return (section, index) of the item called name in any collection, or (None, None)."""
    for section in ITEM_SECTIONS:
        for index, row in enumerate(data[section]):
            if row.get("Name") == name:
                return section, index
    return None, None


class SigilTraitRepository:
    """
    Access to sigils.csv and traits.csv.

    Data is passed around as {"Sigils": [rows...], "Traits": [rows...]}.
    """

    def __init__(self, sigil_path=SIGIL_PATH, trait_path=TRAIT_PATH, cards_path=None):
        self.paths = {"Sigils": sigil_path, "Traits": trait_path}
        self.cards_path = cards_path or CARDS_PATH

        # Column order of each file, so saving keeps any extra columns in place.
        self.fieldnames = {section: list(ITEM_COLUMNS) for section in ITEM_SECTIONS}

    def load_items(self):
        """Read both files and return {"Sigils": rows, "Traits": rows}."""
        data = {}
        for section, path in self.paths.items():
            self.fieldnames[section], data[section] = _read_item_file(path)
        return data

    def write_item(self, data, old_name, name, item, target_section):
        """
        Save one edited item and return the updated data.

        The item replaces old_name (and any item already called name). It
        keeps its position if it stays in the same collection, and goes to
        the end of target_section if it moves between sigils and traits.
        """
        replaced_names = {name}
        if old_name:
            replaced_names.add(old_name)

        # Where the item was before, to put it back at the same place.
        source_section, source_index = None, None
        previous_row = {}
        if old_name:
            source_section, source_index = _find_item(data, old_name)
            if source_section is not None:
                previous_row = data[source_section][source_index]

        # Remove the old version from both collections.
        updated = {}
        for section in ITEM_SECTIONS:
            updated[section] = [row for row in data[section] if row.get("Name") not in replaced_names]

        # Extra columns of the previous version are kept.
        new_row = dict(previous_row)
        new_row["Name"] = name
        new_row["Description"] = item["Description"]
        new_row["Tags"] = item["Tags"]

        if source_section == target_section and source_index is not None:
            # Rows removed above that were before the item shift its position.
            rows_before = data[source_section][:source_index]
            insertion_index = sum(row.get("Name") not in replaced_names for row in rows_before)
            updated[target_section].insert(insertion_index, new_row)
        else:
            updated[target_section].append(new_row)

        self.save_items(updated)
        return updated

    def delete_item(self, data, section, name):
        """Remove one item from a collection, save, and return the updated data."""
        updated = {}
        for key, rows in data.items():
            if key == section:
                updated[key] = [row for row in rows if row.get("Name") != name]
            else:
                updated[key] = rows

        self.save_items(updated)
        return updated

    def save_items(self, data):
        """
        Write both files.

        Each file is first written to a temporary file next to it, and the
        originals are only replaced once both were written successfully.
        """
        temporary_paths = {}

        try:
            for section, path in self.paths.items():
                with tempfile.NamedTemporaryFile(
                        mode="w", newline="", encoding="utf-8", dir=path.parent, delete=False,
                    ) as handle:
                    temporary_path = Path(handle.name)
                    temporary_paths[temporary_path] = path

                    writer = csv.DictWriter(handle, fieldnames=self.fieldnames[section], extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(data[section])

            for temporary_path, path in temporary_paths.items():
                os.replace(temporary_path, path)

        finally:
            # Clean up temporary files left behind by a failure.
            for temporary_path in temporary_paths:
                try:
                    temporary_path.unlink()
                except FileNotFoundError:
                    pass

    def update_card_references(self, old_name, new_name, source_section, target_section):
        """
        Move an item between the Sigils and Traits columns of every card using it.

        Used when an item changes type (sigil <-> trait). The section names
        are also the cards.csv column names.
        """
        with self.cards_path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            fieldnames = reader.fieldnames

        # Nothing to update in an empty file.
        if not fieldnames:
            return

        for row in rows:
            source_values = split_csv_list(row.get(source_section, ""))
            if old_name not in source_values:
                continue

            source_values = [value for value in source_values if value != old_name]

            target_values = split_csv_list(row.get(target_section, ""))
            if new_name not in target_values:
                target_values.append(new_name)

            row[source_section] = join_csv_list(source_values)
            row[target_section] = join_csv_list(target_values)

        with self.cards_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
