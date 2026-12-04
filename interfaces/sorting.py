"""Sort dialog and sorting rules shared by the card and sigil/trait editors."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
)

from model.text import strip_rich_text_tags
from .reorderable import DraggableRow, RowContainer

# CSV columns holding a list of values (lowercase).
# They are sorted by how many values they hold, then by the values themselves.
# Add a column here if a new list column is added to a CSV file.
MULTI_VALUE_COLUMNS = {"sigils", "traits", "tribes", "tags", "token", "credit"}

# List columns whose values are separated by spaces instead of commas.
SPACE_SEPARATED_COLUMNS = {"tribes"}

# The Cost column gets its own comparison (see _cost_key).
COST_COLUMN = "cost"

# Cost values that mean "this card is free".
FREE_COST_VALUES = {"", "none", "free"}


# =======================================================================
# Dialog
# =======================================================================

class SortRuleRow(DraggableRow):
    """One sort rule: a column name and an ascending/descending choice."""

    def __init__(self, column, parent=None):
        super().__init__(parent)
        self.column = column

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)

        # Clicks pass through the label so the row can still be dragged by it.
        self.label = QLabel(column)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.label, 1)

        # The item data is True for descending order.
        self.direction = QComboBox()
        self.direction.addItem("Ascending", False)
        self.direction.addItem("Descending", True)
        self.direction.setToolTip("Choose the direction for this sort rule.")
        layout.addWidget(self.direction)

        self._add_remove_button(layout)
        remove_button = layout.itemAt(layout.count() - 1).widget()
        remove_button.setToolTip("Remove this sort rule.")

        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    @property
    def descending(self):
        """Return whether this rule sorts in descending order."""
        return bool(self.direction.currentData())


class SortDialog(QDialog):
    """
    Dialog for building an ordered list of sort rules.

    After exec() returns Accepted, read sort_specifications() for the rules
    and save_on_apply to know whether "Apply and Save" was clicked.
    """

    def __init__(self, columns, item_type, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Sort {item_type}")
        self.setMinimumSize(520, 420)

        self.save_on_apply = False
        self.columns = list(columns)

        layout = QVBoxLayout(self)

        instructions = QLabel(
            "Rules apply top to bottom. Multi-value fields sort by count, "
            "then by values in listed order using natural text ordering."
        )
        instructions.setWordWrap(True)
        layout.addWidget(instructions)

        layout.addLayout(self._build_add_rule_row())

        # Scrollable list of the rules added so far.
        self.rules = RowContainer()
        self.rules.layout.setAlignment(Qt.AlignTop)

        self.rules_scroll = QScrollArea()
        self.rules_scroll.setWidgetResizable(True)
        self.rules_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rules_scroll.setWidget(self.rules)
        layout.addWidget(self.rules_scroll, 1)

        layout.addLayout(self._build_buttons())

    def _build_add_rule_row(self):
        """Build the "Sort by [column] [+ Add sort rule]" row."""
        row = QHBoxLayout()
        row.addWidget(QLabel("Sort by"))

        self.column_combo = QComboBox()
        self.column_combo.addItems(self.columns)
        self.column_combo.setToolTip("Choose an item attribute to sort by.")
        row.addWidget(self.column_combo, 1)

        add_rule = QPushButton("+ Add sort rule")
        add_rule.setToolTip("Add this attribute, then choose its direction in the sort rule.")
        add_rule.clicked.connect(self._add_rule)
        row.addWidget(add_rule)

        return row

    def _build_buttons(self):
        """Build the Apply / Apply and Save / Cancel buttons."""
        buttons = QHBoxLayout()
        buttons.addStretch()

        apply_button = QPushButton("Apply")
        apply_button.clicked.connect(lambda: self._finish(save=False))
        buttons.addWidget(apply_button)

        apply_and_save_button = QPushButton("Apply and Save")
        apply_and_save_button.clicked.connect(lambda: self._finish(save=True))
        buttons.addWidget(apply_and_save_button)

        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)

        return buttons

    def _add_rule(self):
        """Add a rule for the column chosen in the dropdown."""
        if not self.columns:
            return

        column = self.column_combo.currentText()
        self.rules.add_row(SortRuleRow(column))

    def _finish(self, save):
        """Close the dialog, remembering whether the result should be saved."""
        self.save_on_apply = save
        self.accept()

    def sort_specifications(self):
        """Return the rules as a list of (column, descending) pairs, top rule first."""
        return [(row.column, row.descending) for row in self.rules.rows]


# =======================================================================
# Sorting
# =======================================================================

def sort_records(records, specifications):
    """Return records sorted by a list of (column, descending) rules."""
    ordered = list(records)

    for column, descending in reversed(specifications):
        if column.casefold() == COST_COLUMN:
            # Sort by cost components, then move free cards before (or after) paid ones.
            ordered.sort(key=lambda record: _cost_key(record.get(column, "")), reverse=descending)
            ordered.sort(key=lambda record: not _is_free_cost(record.get(column, "")), reverse=descending)
        else:
            ordered.sort(key=lambda record: _sort_key(record.get(column, ""), column), reverse=descending)

    return ordered


def _sort_key(value, column):
    """Return the value used to compare one cell of the given column."""
    value = "" if value is None else str(value)

    if column.casefold() == COST_COLUMN:
        return _cost_key(value)

    # Lists: fewer values first, then compare the values in order.
    if column.casefold() in MULTI_VALUE_COLUMNS:
        values = _multi_value_values(value, column)
        value_keys = tuple(_natural_text_key(item) for item in values)
        return len(values), value_keys

    return _natural_text_key(value)


def _natural_text_key(value):
    """Return a key that sorts numbers inside text by value ("Card 2" before "Card 10")."""
    text = strip_rich_text_tags(value).casefold()

    # Splitting on (\d+) keeps the numbers: "card 10a" -> ["card ", "10", "a"].
    key = []
    for part in re.split(r"(\d+)", text):
        if part.isdigit():
            key.append((1, int(part)))
        else:
            key.append((0, part))
    return tuple(key)


def _multi_value_values(value, column):
    """Split a list cell into its individual values."""
    text = "" if value is None else str(value).strip()
    if text.casefold() in {"", "none"}:
        return []

    if column.casefold() in SPACE_SEPARATED_COLUMNS:
        return [item for item in re.split(r"[\s,]+", text) if item]

    return [item.strip() for item in text.split(",") if item.strip()]


def _cost_key(value):
    """
    Return a key comparing costs by resource name, then by amount.

    For example "2 blood + 1 bone" becomes (("blood", 2), ("bone", 1)).
    """
    value = "" if value is None else str(value)
    if _is_free_cost(value):
        return ()

    components = []
    for component in value.casefold().split(" + "):
        component = component.strip()

        # Gemified costs ("green_+1_2 blood") are compared by their base cost.
        gemified = re.fullmatch(r".+_[+-]?\d+_(.+)", component)
        if gemified:
            component = gemified.group(1).strip()

        # "<amount> <resource>"
        amount_match = re.fullmatch(r"([+-]?\d+)\s+(.+)", component)
        if amount_match:
            amount = int(amount_match.group(1))
            resource = amount_match.group(2).strip()
        else:
            amount = 0 if component == "free" else 1
            resource = component

        components.append((resource, amount))

    return tuple(sorted(components))


def _is_free_cost(value):
    """Return whether a Cost cell means the card is free."""
    if value is None:
        return True
    return str(value).strip().casefold() in FREE_COST_VALUES
