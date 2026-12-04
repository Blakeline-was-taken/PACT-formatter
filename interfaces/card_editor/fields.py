"""
Widgets used to edit each column of a card.

Every card field widget follows the same small interface, so the card editor
can load and save any column the same way:

    set_csv_value(text):  show the value of a cards.csv cell.
    csv_value():          return the value to write back into the cell.
    changed:              signal emitted whenever the user edits the value.

create_card_field() picks the widget for a CardColumn (see data.py).
"""

from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from model import cards
from . import data
from ..gui_helpers import Gemification, NoWheelComboBox, set_widget_tooltip
from ..registry import (
    CARD_TAG_OPTIONS,
    CARD_TAG_TOOLTIPS,
    COST_RESOURCES,
    COST_RESOURCES_WITHOUT_AMOUNT,
    GEMIFIED,
    NO_CONDITIONAL,
    SIGIL_ROW_CONDITIONAL_LABELS,
    conditional_by_label,
    encode_sigil_entry,
    format_card_tags,
    join_csv_list,
    parse_card_tags,
    parse_sigil_entry,
    split_csv_list,
)
from ..reorderable import DraggableRow, RowContainer
from ..rich_text import RichTextLineEdit

# Accepts any text without a comma (commas separate values in the CSV).
NO_COMMA_PATTERN = "[^,]*"


def _no_comma_validator(parent):
    """Return a validator that stops commas from being typed into a field."""
    return QRegularExpressionValidator(QRegularExpression(NO_COMMA_PATTERN), parent)


def _is_gemified(conditional_label):
    """Return whether a conditional label is the gemified conditional."""
    conditional = conditional_by_label(conditional_label)
    return conditional is not None and conditional.style == GEMIFIED


# =======================================================================
# Factory
# =======================================================================

def create_card_field(column, suggestions):
    """
    Create the editor widget for one card column.

    Arguments:
        column:       a CardColumn from data.py.
        suggestions:  values offered in the field's dropdown (ignored by kinds without suggestions).
    """
    kind = column.kind

    if kind == data.TEXT:
        if column.rich_text:
            return RichTextField(column.tooltip)
        return TextField(column.tooltip)

    if kind == data.CHOICE:
        return ChoiceField(suggestions, column.tooltip)

    if kind == data.ART_FILE:
        return ArtFileField(column.tooltip)

    if kind == data.STAT:
        return StatField(column.name, column.tooltip, column.empty_value)

    if kind == data.COST:
        field = CostList()

    elif kind == data.SIGIL_LIST:
        field = SigilList(suggestions)

    elif kind == data.LIST:
        has_suggestions = column.suggestions != data.NO_SUGGESTIONS
        field = ElementList(column.name, suggestions, suggestions=has_suggestions)

    elif kind == data.SPACE_LIST:
        field = ElementList(column.name, suggestions, delimiter=" ")

    elif kind == data.TAGS:
        return CardTagsEditor(column.tooltip)

    else:
        raise ValueError(f"Unknown card field kind {kind!r} for column {column.name!r}.")

    # List fields share their tooltip with every child that has none of its own.
    set_widget_tooltip(field, column.tooltip)
    return field


# =======================================================================
# Single-value fields
# =======================================================================

class TextField(QLineEdit):
    """Single line of free text."""

    changed = Signal()

    def __init__(self, tooltip=""):
        super().__init__()
        self.setToolTip(tooltip)
        self.textChanged.connect(self.changed)

    def set_csv_value(self, value):
        self.setText(value or "")

    def csv_value(self):
        return self.text().strip()


class RichTextField(TextField, RichTextLineEdit):
    """TextField with the rich-text menu and shortcuts (see rich_text.py)."""


class ChoiceField(NoWheelComboBox):
    """Text field with a dropdown of suggestions, where any other value can be typed too."""

    changed = Signal()

    def __init__(self, suggestions=(), tooltip=""):
        super().__init__()
        self.setEditable(True)

        # Typed values are not added to the dropdown.
        self.setInsertPolicy(QComboBox.NoInsert)

        self.addItems(list(suggestions))
        self.setToolTip(tooltip)
        self.currentTextChanged.connect(self.changed)

    def set_csv_value(self, value):
        self.setCurrentText(value or "")

    def csv_value(self):
        return self.currentText().strip()

    def set_suggestions(self, suggestions):
        """Replace the dropdown's suggestions, keeping the typed text."""
        text = self.currentText()

        # Signals are blocked so refreshing the list doesn't look like an edit.
        self.blockSignals(True)
        self.clear()
        self.addItems(list(suggestions))
        self.setCurrentText(text)
        self.blockSignals(False)


class ArtFileField(QWidget):
    """Read-only art filename with a "Choose file..." button."""

    changed = Signal()

    def __init__(self, tooltip=""):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setToolTip(tooltip)
        self.path_edit.textChanged.connect(self.changed)
        layout.addWidget(self.path_edit, 1)

        choose = QPushButton("Choose file...")
        choose.setToolTip("Choose the image used as this card's artwork.")
        choose.clicked.connect(self._choose_art)
        layout.addWidget(choose)

    def set_csv_value(self, value):
        self.path_edit.setText(value or "")

    def csv_value(self):
        return self.path_edit.text().strip()

    def _choose_art(self):
        """
        Let the user pick an image, starting in the card-art folder.

        Images already in the card-art folder are stored by name only. Images
        from elsewhere keep their full path until the card is saved, at which
        point the editor copies them into the card-art folder.
        """
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Choose card art",
            str(data.ASSET_PATH),
            "Images (*.png *.jpg *.jpeg)",
        )
        if not filename:
            return

        selected = Path(filename)
        if selected.parent.resolve() == data.ASSET_PATH.resolve():
            self.path_edit.setText(selected.name)
        else:
            self.path_edit.setText(str(selected))


class StatField(QWidget):
    """
    Power or health value, with optional gemification.

    Gemified stats are stored as "<gems>_<text>_<value>", e.g. "orange_+1_1".
    """

    changed = Signal()

    def __init__(self, stat_name, tooltip="", empty_value=""):
        super().__init__()

        # Value shown when the cell is empty
        self.empty_value = empty_value

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText("Number...")
        self.value_edit.setToolTip(tooltip)
        self.value_edit.textChanged.connect(self.changed)
        layout.addWidget(self.value_edit, 1)

        # The gem buttons are only visible while "Gemified" is toggled on.
        self.gemified_toggle = QPushButton("Gemified")
        self.gemified_toggle.setToolTip(f"Enable gemification controls for the card's {stat_name.lower()}.")
        self.gemified_toggle.setCheckable(True)
        layout.addWidget(self.gemified_toggle)

        self.gems = Gemification(True)
        set_widget_tooltip(self.gems, "Choose the gem color and optional gemification text for this stat.")
        self.gems.setVisible(False)
        layout.addWidget(self.gems, 2)

        self.gemified_toggle.toggled.connect(self.gems.setVisible)
        self.gemified_toggle.toggled.connect(self.changed)
        self.gems.changed.connect(self.changed)

    def set_csv_value(self, value):
        value = value or ""
        gemification = cards.parse_stat_gemification(value)

        if gemification:
            gems, effect_text, stat_value = gemification
            self.value_edit.setText(stat_value)
            self.gemified_toggle.setChecked(True)
            self.gems.set_gems(gems)
            self.gems.effect.setText(effect_text)
        else:
            self.value_edit.setText(value or self.empty_value)
            self.gemified_toggle.setChecked(False)

    def csv_value(self):
        value = self.value_edit.text().strip()

        if self.gemified_toggle.isChecked():
            return self.gems.value(value)
        return value


# =======================================================================
# Rows used inside list fields
# =======================================================================

class BasicRow(DraggableRow):
    """Row holding one editable text value."""

    def __init__(self, value, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)

        self.label = QLineEdit(value)
        self.label.setFrame(False)
        self.label.setToolTip("Entry value. Drag its row to change the order.")
        self.label.textChanged.connect(self.changed)
        layout.addWidget(self.label, 1)

        self._add_remove_button(layout)


class TagRow(DraggableRow):
    """Row showing one tag as plain (non-editable) text."""

    def __init__(self, value, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)

        self.label = QLabel(value)
        layout.addWidget(self.label, 1)

        self._add_remove_button(layout)


class CostRow(DraggableRow):
    """Row holding one cost resource and its amount."""

    def __init__(self, resource, amount=1, enabled=True, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)

        self.label = QLineEdit(resource)
        self.label.setFrame(False)
        self.label.setToolTip("Cost resource name.")
        self.label.textChanged.connect(self.changed)
        layout.addWidget(self.label, 1)

        # Disabled for resources that never take an amount (such as "free").
        self.amount = QSpinBox()
        set_widget_tooltip(self.amount, "Amount of this resource.")
        self.amount.setRange(0, 99)
        self.amount.setValue(amount)
        self.amount.setFixedWidth(78)
        self.amount.setMinimumHeight(28)
        self.amount.setEnabled(enabled)
        self.amount.valueChanged.connect(self.changed)
        layout.addWidget(self.amount)

        self._add_remove_button(layout)


class SigilRow(DraggableRow):
    """Row holding one sigil name and its conditional (Cell, Latch, Gemified...)."""

    def __init__(self, name, conditional=NO_CONDITIONAL, gems="", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)

        self.label = QLineEdit(name)
        self.label.setFrame(False)
        self.label.setToolTip("Sigil name.")
        self.label.textChanged.connect(self.changed)
        layout.addWidget(self.label, 1)

        # The conditional choices come from registry.SIGIL_CONDITIONALS.
        self.conditional = NoWheelComboBox()
        self.conditional.addItems(SIGIL_ROW_CONDITIONAL_LABELS)
        self.conditional.setToolTip("Apply a conditional to this sigil.")
        self.conditional.setCurrentText(conditional)
        self.conditional.currentTextChanged.connect(self.changed)
        layout.addWidget(self.conditional)

        # Gem buttons, only visible for the gemified conditional.
        self.gemification = Gemification(False)
        self.gemification.set_gems(gems.split("_") if gems else [])
        self.gemification.setVisible(_is_gemified(conditional))
        self.gemification.changed.connect(self.changed)
        self.conditional.currentTextChanged.connect(self._update_gem_visibility)
        layout.addWidget(self.gemification)

        self._add_remove_button(layout)

    def _update_gem_visibility(self, conditional):
        """Show the gem buttons only while the gemified conditional is selected."""
        self.gemification.setVisible(_is_gemified(conditional))

    def csv_value(self):
        """Return this sigil as written in the Sigils column."""
        return encode_sigil_entry(
            self.label.text(),
            self.conditional.currentText(),
            self.gemification,
        )


# =======================================================================
# List fields
# =======================================================================

class ElementList(QWidget):
    """
    Ordered list of values: an input with "+ Add" above draggable rows.

    Arguments:
        title:          name of the list, used in placeholders and tooltips.
        options:        suggestions offered in the input's dropdown.
        delimiter:      text placed between values in the CSV cell.
                        With " " (tribes), cells are split on spaces instead of commas.
        suggestions:    False to use a plain text input instead of a dropdown.
        item_tooltips:  optional {value: tooltip} for suggestions and rows.
    """

    changed = Signal()

    def __init__(self, title, options, delimiter=", ", suggestions=True, item_tooltips=None):
        super().__init__()
        self.delimiter = delimiter

        # Tooltips are looked up case-insensitively.
        self.item_tooltips = {}
        for key, value in (item_tooltips or {}).items():
            self.item_tooltips[key.casefold()] = value

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Input row: [value input] [+ Add]
        controls = QHBoxLayout()
        if suggestions:
            self.search = self._build_suggestion_input(options)
        else:
            self.search = QLineEdit()
        self.search.setPlaceholderText(f"Input {title.lower()}...")
        self.search.setToolTip(f"Enter a {title.lower()} value to add it to the list.")
        controls.addWidget(self.search, 1)

        add = QPushButton("+ Add")
        add.setToolTip(f"Add the entered {title.lower()} value.")
        add.clicked.connect(self.add_item)
        controls.addWidget(add)
        layout.addLayout(controls)

        # The rows themselves.
        self.items = RowContainer()
        self.items.reordered.connect(self.changed)
        layout.addWidget(self.items)

    def _build_suggestion_input(self, options):
        """Create the editable dropdown used to type or pick a value."""
        search = NoWheelComboBox()
        search.setEditable(True)
        search.setInsertPolicy(QComboBox.NoInsert)
        search.addItems(options)

        # Show each known value's tooltip in the dropdown.
        for index, option in enumerate(options):
            tooltip = self.item_tooltips.get(option.casefold())
            if tooltip:
                search.setItemData(index, tooltip, Qt.ToolTipRole)

        return search

    # --- Input box ---

    def _input_text(self):
        """Return the text currently typed in the input."""
        if isinstance(self.search, QComboBox):
            return self.search.currentText()
        return self.search.text()

    def _clear_input(self):
        """Empty the input (its suggestions are kept)."""
        if isinstance(self.search, QComboBox):
            self.search.setCurrentText("")
        else:
            self.search.clear()

    # --- Rows ---

    def _new_row(self, value):
        """Create the row widget for one value (overridden by subclasses)."""
        return BasicRow(value)

    def _append_row(self, value):
        """Add a row for one value at the bottom of the list."""
        row = self._new_row(value)
        row.changed.connect(self.changed)
        self.items.add_row(row)

    def add_item(self):
        """Add the typed value as a new row (called by "+ Add")."""
        value = self._input_text().strip()
        if not value:
            return

        self._append_row(value)
        self._clear_input()
        self.changed.emit()

    def set_values(self, values):
        """Replace every row with the given values."""
        self.items.clear_rows()
        for value in values:
            self._append_row(value)

    def values(self):
        """Return the row values in their current order."""
        return [row.label.text() for row in self.items.rows]

    def serialized(self):
        """Return the values joined with this list's delimiter."""
        return self.delimiter.join(self.values())

    # --- CSV cell ---

    def set_csv_value(self, value):
        value = value or ""

        if self.delimiter == " ":
            # Space-separated lists also accept commas, e.g. "Avian, Insect".
            self.set_values(value.replace(",", " ").split())
        else:
            self.set_values(split_csv_list(value))

    def csv_value(self):
        return self.serialized()


class TagList(ElementList):
    """List of tags: known tags come with help, and custom tags are allowed."""

    def __init__(self, options=CARD_TAG_OPTIONS, tooltips=CARD_TAG_TOOLTIPS):
        item_tooltips = {tag: tooltips[tag] for tag in options if tag in tooltips}
        super().__init__("Tags", options, item_tooltips=item_tooltips)

        # Commas separate tags in the CSV, so they can't be typed inside one.
        self.search.lineEdit().setValidator(_no_comma_validator(self.search.lineEdit()))
        self.search.setToolTip(
            "Choose a known tag or enter a custom tag. "
            "Add one tag per row. Commas are reserved as separators."
        )

    def _new_row(self, value):
        """Create a read-only tag row, with the tag's help if it's a known tag."""
        row = TagRow(value)

        tooltip = self.item_tooltips.get(value.strip().casefold())
        row.setToolTip(tooltip)
        row.label.setToolTip(tooltip)

        return row

    def add_item(self):
        """Add the typed tag, refusing values that contain a comma."""
        value = self._input_text().strip()
        if "," in value:
            QMessageBox.warning(self, "Invalid tag", "Tags cannot contain commas. Add one tag per row.")
            return

        super().add_item()


class CostList(ElementList):
    """
    Ordered cost resources, each with an amount, plus optional whole-cost gemification.

    Stored as "<amount> <resource> + <amount> <resource>", e.g. "2 blood + 1 bone".
    An asterisk is attached to the cost before it: "3 bones* + 1 blood".
    A gemified cost wraps the whole cost: "green_+1_2 blood".
    """

    def __init__(self):
        super().__init__("Costs", COST_RESOURCES, delimiter=" + ")

        # The gem buttons are only visible while "Gemified" is toggled on.
        self.gemified = QPushButton("Gemified")
        self.gemified.setToolTip("Apply gemification to the cost.")
        self.gemified.setCheckable(True)
        self.layout().addWidget(self.gemified)

        self.gemification = Gemification(True)
        self.gemification.setVisible(False)
        self.layout().addWidget(self.gemification)

        self.gemified.toggled.connect(self.gemification.setVisible)
        self.gemified.toggled.connect(self.changed)
        self.gemification.changed.connect(self.changed)

    @staticmethod
    def _takes_amount(resource):
        """Return whether a resource is written with an amount ("2 blood" vs "free")."""
        return resource.casefold() not in COST_RESOURCES_WITHOUT_AMOUNT

    def add_item(self):
        """Add the typed resource as a new row with an amount of 1."""
        value = self._input_text().strip()
        if not value:
            return

        row = CostRow(value, enabled=self._takes_amount(value))
        row.changed.connect(self.changed)
        self.items.add_row(row)

        self._clear_input()
        self.changed.emit()

    @staticmethod
    def _is_asterisk(value):
        return value.strip().casefold() in ("*", "asterisk")

    def _add_asterisk_row(self):
        row = CostRow("asterisk", enabled=False)
        row.changed.connect(self.changed)
        self.items.add_row(row)

    def set_values(self, values):
        """Show cost segments (such as ["2 blood", "1 bone*"]) as rows."""
        self.items.clear_rows()

        for value in values:
            value = value.strip()
            if not value:
                continue

            # A lone asterisk ("*" or "asterisk") becomes its own row.
            if self._is_asterisk(value):
                self._add_asterisk_row()
                continue

            # An asterisk attached to a cost ("3 bones*") becomes a row after it.
            has_asterisk = value.endswith("*")
            value = value.rstrip("*").strip()

            # "<amount> <resource>", or just "<resource>" (amount 1).
            parts = value.split(" ", 1)
            if parts[0].isdigit() and len(parts) == 2:
                amount = int(parts[0])
                resource = parts[1]
            else:
                amount = 1
                resource = value

            # Segments still containing an underscore are kept exactly as written.
            is_encoded = "_" in value
            if is_encoded:
                amount = 0
                resource = value

            enabled = not is_encoded and self._takes_amount(resource)
            row = CostRow(resource, amount, enabled=enabled)
            row.changed.connect(self.changed)
            self.items.add_row(row)

            if has_asterisk:
                self._add_asterisk_row()

    def serialized(self):
        """Return the cost as written in the Cost column."""
        segments = []

        for row in self.items.rows:
            resource = row.label.text()

            if self._is_asterisk(resource):
                # The asterisk is attached to the previous cost ("3 bones*"),
                # or written alone when it comes first.
                if segments and not segments[-1].endswith("*"):
                    segments[-1] += "*"
                else:
                    segments.append("*")
            elif "_" in resource:
                # Already-encoded segments are written back unchanged.
                segments.append(resource)
            elif resource.casefold() == "free":
                segments.append("free")
            else:
                segments.append(f"{row.amount.value()} {resource}")

        value = " + ".join(segments)

        if self.gemified.isChecked():
            return self.gemification.value(value)
        return value

    def set_csv_value(self, value):
        value = (value or "").strip()

        self.gemified.setChecked(False)
        self.gemification.set_value("")

        # An underscore-encoded cost is gemified as a whole ("prism_-2_3 bones*"):
        # show its gems, then edit the base cost (the part after the last underscore).
        if "_" in value:
            self.gemified.setChecked(True)
            self.gemification.set_value(value)
            value = value.split("_")[-1]

        self.set_values(value.split(" + ") if value else [])


class SigilList(ElementList):
    """Ordered sigils, each with its own conditional (Cell, Latch, Gemified...)."""

    def __init__(self, options):
        super().__init__("Sigils", options)

    def _append_sigil_row(self, name, conditional=NO_CONDITIONAL, gems=""):
        """Add a sigil row at the bottom of the list."""
        row = SigilRow(name, conditional, gems)
        row.changed.connect(self.changed)
        self.items.add_row(row)

    def add_item(self):
        """Add the typed sigil as a new row with no conditional."""
        value = self.search.currentText().strip()
        if not value:
            return

        self._append_sigil_row(value)
        self._clear_input()
        self.changed.emit()

    def set_values(self, values):
        """Show Sigils entries (such as "Cell_Airborne") as rows."""
        self.items.clear_rows()

        for value in values:
            name, conditional, gems = parse_sigil_entry(value)
            self._append_sigil_row(name, conditional, gems)

    def values(self):
        """Return each row as written in the Sigils column."""
        return [row.csv_value() for row in self.items.rows]

    def set_csv_value(self, value):
        self.set_values(split_csv_list(value))

    def csv_value(self):
        return join_csv_list(self.values())


# =======================================================================
# Tags
# =======================================================================

class CardTagsEditor(QWidget):
    """
    Every control that writes into a card's Tags column.

    Simple tags are listed in a TagList. Tags that carry a value (background,
    display name, extra cells, symbols) each get their own control. See
    registry.parse_card_tags() for how they are written.
    """

    changed = Signal()

    def __init__(self, tooltip=""):
        super().__init__()
        self.setToolTip(tooltip)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Simple tags (known or custom).
        self.tag_list = TagList()
        self.tag_list.setToolTip("This is a custom tag that does nothing.")
        self.tag_list.changed.connect(self.changed)
        layout.addWidget(self.tag_list)

        layout.addLayout(self._build_display_name_row())
        layout.addLayout(self._build_background_row())

        # <n>_extra_cell
        self.extra_cell_amount = QSpinBox()
        self.extra_cell_amount.setRange(0, 99)
        self.extra_cell_amount.setPrefix("Extra cells: ")
        set_widget_tooltip(self.extra_cell_amount, "Number of extra energy cells to show.")
        self.extra_cell_amount.valueChanged.connect(self.changed)
        layout.addWidget(self.extra_cell_amount)

        layout.addLayout(self._build_symbol_row())

    def _build_display_name_row(self):
        """Build [x] Override displayed name [text] (the display_name=<text> tag)."""
        self.display_name_enabled = QCheckBox("Override displayed name")
        self.display_name_enabled.setToolTip("When checked, display the value below instead of Card Name.")
        self.display_name_enabled.toggled.connect(self.changed)

        self.display_name = RichTextLineEdit()
        self.display_name.setPlaceholderText("Leave blank to hide the card name")
        self.display_name.setToolTip(
            "Displayed card name. An empty value hides the name. Commas are reserved as tag separators."
        )
        self.display_name.setValidator(_no_comma_validator(self.display_name))
        self.display_name.textChanged.connect(self.changed)

        # The text box can only be edited while the checkbox is ticked.
        self.display_name.setEnabled(False)
        self.display_name_enabled.toggled.connect(self.display_name.setEnabled)

        row = QHBoxLayout()
        row.addWidget(self.display_name_enabled)
        row.addWidget(self.display_name, 1)
        return row

    def _build_background_row(self):
        """Build Background [modifier] (the <modifier>_bg tag)."""
        background_tooltip = "Optional background modifier used to select assets and template."

        self.background = ChoiceField(tooltip=background_tooltip)
        self.background.changed.connect(self.changed)

        label = QLabel("Background")
        label.setToolTip(background_tooltip)

        row = QHBoxLayout()
        row.addWidget(label)
        row.addWidget(self.background, 1)
        return row

    def _build_symbol_row(self):
        """Build Left symbol [sigil]  Right symbol [sigil] (the *_symbol tags)."""
        self.left_symbol = ChoiceField(tooltip="Sigil symbol shown at the bottom-left of the card.")
        self.right_symbol = ChoiceField(tooltip="Sigil symbol shown at the bottom-right of the card.")
        self.left_symbol.changed.connect(self.changed)
        self.right_symbol.changed.connect(self.changed)

        row = QHBoxLayout()
        for label, field in (("Left symbol", self.left_symbol), ("Right symbol", self.right_symbol)):
            side = QHBoxLayout()
            side.addWidget(QLabel(label))
            side.addWidget(field, 1)
            row.addLayout(side, 1)
        return row

    # --- Suggestions ---

    def set_background_suggestions(self, modifiers):
        """Replace the background modifiers offered in the dropdown."""
        self.background.set_suggestions(modifiers)

    def set_symbol_suggestions(self, sigil_names):
        """Replace the sigils offered for the left and right symbols."""
        self.left_symbol.set_suggestions(sigil_names)
        self.right_symbol.set_suggestions(sigil_names)

    # --- CSV cell ---

    def set_csv_value(self, value):
        card_tags = parse_card_tags(value or "")

        self.tag_list.set_values(card_tags["general_tags"])
        self.background.set_csv_value(card_tags["background"])
        self.extra_cell_amount.setValue(card_tags["extra_cells"])
        self.display_name_enabled.setChecked(card_tags["display_name_enabled"])
        self.display_name.setText(card_tags["display_name"])
        self.left_symbol.set_csv_value(card_tags["symbols"]["left"])
        self.right_symbol.set_csv_value(card_tags["symbols"]["right"])

    def csv_value(self):
        return format_card_tags(
            self.background.currentText(),
            self.tag_list.values(),
            self.left_symbol.currentText(),
            self.right_symbol.currentText(),
            self.extra_cell_amount.value(),
            self.display_name.text(),
            self.display_name_enabled.isChecked(),
        )
