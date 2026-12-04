"""Sigil/trait editor tab: search, edit, preview, reorder, save, export and delete sigils and traits."""

import csv
import logging
import shutil
from pathlib import Path

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from model import DEFAULT_CONFIG, sigils
from .data import (
    CONDUIT_SIGIL_ICON_DIR,
    ITEM_COLUMNS,
    ITEM_SECTIONS,
    SIGIL_ICON_DIR,
    SigilTraitRepository,
    conduit_icon_name,
    item_type_for_section,
    normalize_sigil_name,
    section_for_item_type,
)
from ..card_editor.fields import TagList
from ..error_handling import exception_details, log_exception, show_error
from ..gui_helpers import (
    PREVIEW_BACKGROUND_STYLE,
    AspectRatioPixmapLabel,
    Gemification,
    NoWheelComboBox,
    create_card_preview,
    safe_filename,
    set_widget_tooltip,
)
from ..rich_text import RichTextLineEdit
from ..paths import (
    EXPORTS_PATH,
    SIGIL_EXPORT_FOLDERS,
    SIGIL_ICON_EXPORT_FOLDER,
    SIGIL_PATCH_FORMAT,
    SIGIL_PATCH_SUFFIX,
    TRAIT_EXPORT_FOLDER,
)
from ..registry import (
    CONDUIT_SIGIL_TAG,
    GEMIFIED,
    LEFT_SYMBOL_TAG_SUFFIX,
    MOX_INDICATOR_TAG,
    MOX_TAG_PREFIX,
    NO_CONDITIONAL,
    PREVIEW_CONDITIONAL_LABELS,
    RIGHT_SYMBOL_TAG_SUFFIX,
    SIGIL_TRAIT_TAG_OPTIONS,
    SIGIL_TRAIT_TAG_TOOLTIPS,
    DISPLAY_NAME_TAG_KEY,
    conditional_by_label,
    is_display_name_tag,
    join_csv_list,
    preview_sigil_entries,
    split_csv_list,
)
from ..sorting import SortDialog, sort_records

PREVIEW_TOOLTIP = "Live card preview showing this item in a sample card."

# Item types, as shown in the "Type" dropdown.
SIGIL = item_type_for_section("Sigils")
TRAIT = item_type_for_section("Traits")

# Image files accepted as icons.
ICON_FILE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.webp)"

# Added to an icon's filename for its colorless variant: "<Sigil>_outline.png".
OUTLINE_SUFFIX = "_outline"


def _existing_file_name(path, enabled=True):
    """Return path's filename if it exists (and enabled is True), else ""."""
    if enabled and path.is_file():
        return path.name
    return ""


class SigilTraitEditor(QWidget):
    """
    Tab for searching, editing, previewing, saving and deleting sigils and traits.

    State:
        data:             {"Sigils": rows, "Traits": rows} as read from the CSV files.
        current_section:  collection shown in the list: "Sigils" or "Traits".
        current_name:     name of the saved item in the form ("" for a new item).
        original:         the item as it was last loaded or saved.
        loading:          True while the form is being filled, to skip preview updates.
    """

    def __init__(self):
        super().__init__()
        self.repository = SigilTraitRepository()
        self.data = self.repository.load_items()

        self.current_section = "Sigils"
        self.current_name = ""
        self.original = {}
        self.loading = False

        self._build_ui()
        self._refresh_search()
        self._refresh_order_list()

        # Start on the first item of the collection, or on an empty form.
        names = self._names_for_current_section()
        self._select_name(names[0] if names else "")

    def _names_for_current_section(self):
        """Return the name of every item of the collection shown in the list."""
        return [row.get("Name", "") for row in self.data.get(self.current_section, []) if row.get("Name")]

    def _current_item_type(self):
        """Return the type (Sigil or Trait) selected in the form."""
        return self.type_combo.currentText()

    # =========================================================================
    # Page layout
    # =========================================================================

    def _build_ui(self):
        """Lay out the page: item list | form | preview."""
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)

        # The form and the preview share the right-hand side.
        content = QSplitter(Qt.Horizontal)
        content.addWidget(self._build_form())
        content.addWidget(self._build_preview())
        content.setSizes([300, 360])
        content.setStretchFactor(0, 1)
        content.setStretchFactor(1, 0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(content)
        splitter.setSizes([300, 860])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        root.addWidget(splitter, 1)

    def _build_sidebar(self):
        """Build the left column: collection and search, then the reorderable item list."""
        sidebar = QWidget()
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_header())

        order_box = QGroupBox("Sigil/Trait list")
        order_layout = QVBoxLayout(order_box)

        # Items can be dragged up and down to change their order in their CSV file.
        self.order_list = QListWidget()
        self.order_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.order_list.setDefaultDropAction(Qt.MoveAction)
        self.order_list.setDragDropOverwriteMode(False)
        self.order_list.setDropIndicatorShown(True)
        self.order_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.order_list.setToolTip("Drag items to change their order in the current CSV file.")
        self.order_list.model().rowsMoved.connect(self._order_list_moved)
        self.order_list.itemDoubleClicked.connect(self._load_order_selection)
        order_layout.addWidget(self.order_list, 1)

        # [Load] [Save order] [Sort]
        order_actions = QHBoxLayout()

        load_selected = QPushButton("Load")
        load_selected.setToolTip("Load the sigil or trait selected in the order list.")
        load_selected.clicked.connect(self._load_order_selection)
        order_actions.addWidget(load_selected, 1)

        save_order = QPushButton("Save order")
        save_order.setToolTip("Save the current collection order without saving unsaved form edits.")
        save_order.clicked.connect(self._save_order)
        order_actions.addWidget(save_order, 1)

        sort = QPushButton("Sort")
        sort.setToolTip("Sort items by one or more attributes.")
        sort.clicked.connect(self._sort_items)
        order_actions.addWidget(sort, 1)

        order_layout.addLayout(order_actions)
        layout.addWidget(order_box, 1)
        return sidebar

    def _build_header(self):
        """Build the collection dropdown, the search box and the "+ New item" button."""
        box = QGroupBox("Sigil/Trait selection")
        layout = QVBoxLayout(box)

        self.category = NoWheelComboBox()
        self.category.addItems(list(ITEM_SECTIONS))
        self.category.setToolTip("Choose which collection to search and edit.")
        self.category.currentTextChanged.connect(self._switch_section)
        layout.addWidget(self.category)

        # Typing filters the dropdown. Nothing is loaded until "Edit" is clicked.
        self.search = NoWheelComboBox()
        self.search.setEditable(True)
        self.search.setPlaceholderText("Search sigils and traits...")
        self.search.setToolTip("Search for a sigil or trait in the selected collection.")
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.lineEdit().textEdited.connect(self._filter_names)

        load = QPushButton("Edit")
        load.setToolTip("Load the item currently selected in the search field.")
        load.clicked.connect(self._search_activated)

        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(load)
        layout.addLayout(search_row)

        new = QPushButton("+ New item")
        new.setToolTip("Clear the form and start a new sigil or trait.")
        new.clicked.connect(self._new_item)
        layout.addWidget(new)

        return box

    def _build_form(self):
        """Build the scrollable item form and the "Delete item" button."""
        container = QWidget()
        outer = QVBoxLayout(container)

        title = QLabel("Item data")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        body = QWidget()
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        form = QFormLayout(body)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        # Name
        self.name_edit = QLineEdit()
        self.name_edit.setToolTip("Name used by card data and to locate the item's icon asset.")
        self.name_edit.textChanged.connect(self._changed)
        form.addRow("Name", self.name_edit)

        # Display name (sigils only, written as a display_name=<text> tag)
        self.display_name_row = self._build_display_name_row()
        form.addRow("Display name", self.display_name_row)
        self.display_name_label = form.labelForField(self.display_name_row)

        # Description
        self.description_edit = RichTextLineEdit()
        self.description_edit.setToolTip(
            "Description shown with this sigil or trait. Supports line breaks and rich-text markup."
        )
        self.description_edit.textChanged.connect(self._changed)
        form.addRow("Description", self.description_edit)

        # Type (changing it moves the item to the other CSV file when saved)
        self.type_combo = NoWheelComboBox()
        self.type_combo.addItems(list(ITEM_SECTIONS.values()))
        self.type_combo.setToolTip("Select whether this item belongs to the sigil or trait collection.")
        self.type_combo.currentTextChanged.connect(self._changed)
        form.addRow("Type", self.type_combo)

        # Icons are found from the item's name. Choosing one copies it into the icon folder.
        form.addRow("Icon", self._build_icon_row())
        form.addRow("Colorless Icon", self._build_colorless_icon_row())

        # Tags
        self.tags = TagList(SIGIL_TRAIT_TAG_OPTIONS, SIGIL_TRAIT_TAG_TOOLTIPS)
        self.tags.setToolTip("Add known or custom tags.")
        self.tags.changed.connect(self._changed)
        form.addRow("Tags", self.tags)

        # Conduit image (only shown for sigils tagged conduit_sigil)
        self.conduit_icon_row = self._build_conduit_icon_row()
        form.addRow("Conduit image", self.conduit_icon_row)
        self.conduit_icon_label = form.labelForField(self.conduit_icon_row)

        scroll.setWidget(body)
        outer.addWidget(scroll)

        delete = QPushButton("Delete item")
        delete.setObjectName("dangerButton")
        delete.setToolTip("Delete this sigil or trait data record after confirmation.")
        delete.clicked.connect(self._delete_item)

        actions = QHBoxLayout()
        actions.addWidget(delete)
        outer.addLayout(actions)

        return container

    def _build_display_name_row(self):
        """Build [x] Override displayed name [text]."""
        self.display_name_enabled = QCheckBox("Override displayed name")
        self.display_name_enabled.setToolTip(
            "Use an alternate displayed name for this sigil. Traits do not display a name."
        )
        self.display_name_enabled.toggled.connect(self._changed)

        self.display_name = RichTextLineEdit()
        self.display_name.setPlaceholderText("Leave blank to hide the sigil name")
        self.display_name.setToolTip("Displayed sigil name. An empty value hides the name.")

        # Commas separate tags in the CSV, so they can't be part of the name.
        no_commas = QRegularExpressionValidator(QRegularExpression("[^,]*"), self.display_name)
        self.display_name.setValidator(no_commas)
        self.display_name.textChanged.connect(self._changed)

        # The text box can only be edited while the checkbox is ticked.
        self.display_name.setEnabled(False)
        self.display_name_enabled.toggled.connect(self.display_name.setEnabled)

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.display_name_enabled)
        layout.addWidget(self.display_name, 1)
        return row

    def _build_icon_row(self):
        """Build the main icon row: [filename] [Choose icon...]."""
        self.icon_edit = QLineEdit()
        self.icon_edit.setReadOnly(True)
        self.icon_edit.setToolTip("Primary icon asset used to render this sigil or trait.")

        choose_icon = QPushButton("Choose icon...")
        choose_icon.setToolTip("Choose the primary icon image for this item.")
        choose_icon.clicked.connect(lambda: self._choose_icon())

        row = QHBoxLayout()
        row.addWidget(self.icon_edit, 1)
        row.addWidget(choose_icon)
        return row

    def _build_colorless_icon_row(self):
        """Build the colorless icon row: [filename] [Choose colorless icon...] [X]."""
        self.colorless_icon_edit = QLineEdit()
        self.colorless_icon_edit.setReadOnly(True)
        self.colorless_icon_edit.setToolTip("Optional monochrome outline icon used for colorless exports.")

        choose_icon = QPushButton("Choose colorless icon...")
        choose_icon.setToolTip("Choose the monochrome outline icon used for colorless exports.")
        choose_icon.clicked.connect(lambda: self._choose_icon(colorless=True))

        delete_icon = QPushButton("X")
        delete_icon.setToolTip("Remove the optional colorless outline icon.")
        delete_icon.setFixedWidth(30)
        delete_icon.clicked.connect(self._delete_colorless_icon)

        row = QHBoxLayout()
        row.addWidget(self.colorless_icon_edit, 1)
        row.addWidget(choose_icon)
        row.addWidget(delete_icon)
        return row

    def _build_conduit_icon_row(self):
        """Build the conduit image row: [filename] [Choose conduit image...]."""
        self.conduit_icon_edit = QLineEdit()
        self.conduit_icon_edit.setReadOnly(True)
        self.conduit_icon_edit.setToolTip(
            f"Optional indicator artwork used when this sigil is tagged {CONDUIT_SIGIL_TAG}."
        )

        choose_icon = QPushButton("Choose conduit image...")
        choose_icon.setToolTip("Choose the conduit indicator artwork for this sigil.")
        choose_icon.clicked.connect(lambda: self._choose_icon(conduit=True))

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.conduit_icon_edit, 1)
        layout.addWidget(choose_icon)
        return row

    def _build_preview(self):
        """Build the live preview, its conditional picker, and the Save buttons."""
        box = QGroupBox("Live preview")
        layout = QVBoxLayout(box)

        self.preview = AspectRatioPixmapLabel("Select an item")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(200, 320)
        self.preview.setStyleSheet(PREVIEW_BACKGROUND_STYLE)
        self.preview.setToolTip(PREVIEW_TOOLTIP)
        layout.addWidget(self.preview, 1)

        # Conditional picker (sigils only): previews the sigil as Cell, Latch, Gemified...
        self.preview_bar = QWidget()
        preview_layout = QHBoxLayout(self.preview_bar)
        preview_layout.setContentsMargins(0, 0, 0, 0)

        self.preview_condition = NoWheelComboBox()
        self.preview_condition.addItems(PREVIEW_CONDITIONAL_LABELS)
        self.preview_condition.setCurrentText(NO_CONDITIONAL)
        self.preview_condition.setToolTip("Choose a conditional style for the sample sigil preview.")
        self.preview_condition.currentTextChanged.connect(self._condition_changed)
        self.preview_condition.setVisible(False)
        preview_layout.addWidget(self.preview_condition)

        # Gem buttons, only shown for the gemified conditional.
        self.preview_gems = Gemification(False)
        set_widget_tooltip(self.preview_gems, "Choose gem colors for the sample sigil preview.")
        self.preview_gems.changed.connect(self._render_preview)
        self.preview_gems.setVisible(False)
        preview_layout.addWidget(self.preview_gems)

        layout.addWidget(self.preview_bar)

        # [Save] [Save and Export]
        buttons = QHBoxLayout()

        save = QPushButton("Save")
        save.setToolTip("Save the current item data without exporting an icon.")
        save.clicked.connect(lambda: self._save(export=False))
        buttons.addWidget(save)

        save_export = QPushButton("Save and Export")
        save_export.setToolTip("Save this item and export its selected icon assets.")
        save_export.clicked.connect(lambda: self._save(export=True))
        buttons.addWidget(save_export)

        layout.addLayout(buttons)
        return box

    # =========================================================================
    # Collection, search and item list
    # =========================================================================

    def _switch_section(self, section):
        """Show the other collection (sigils or traits) in the list."""
        self.current_section = section

        self._update_conduit_icon_visibility()
        self._update_preview_visibility()
        self._refresh_search()
        self._refresh_order_list()
        self.order_list.setCurrentRow(-1)

    def _set_search_items(self, names, text):
        """Fill the search dropdown with names and show text in it, without side effects."""
        self.search.blockSignals(True)
        self.search.clear()
        self.search.addItems(names)
        self.search.setCurrentText(text)
        self.search.blockSignals(False)

    def _refresh_search(self, text=""):
        """List every item of the collection in the search dropdown."""
        self._set_search_items(self._names_for_current_section(), text)

    def _filter_names(self, text):
        """Narrow the search dropdown to items whose name contains the typed text."""
        query = text.lower()
        matches = [name for name in self._names_for_current_section() if query in name.lower()]
        self._set_search_items(matches, text)

    def _search_activated(self):
        """Load the item whose name is in the search box (the "Edit" button)."""
        name = self.search.currentText().strip()
        if name and name in self._names_for_current_section():
            self._select_name(name)

    def _refresh_order_list(self, selected_row=None):
        """Rebuild the item list, keeping an item highlighted (the one in the form by default)."""
        rows = self.data.get(self.current_section, [])

        if selected_row is None:
            for row in rows:
                if row.get("Name") == self.current_name:
                    selected_row = row
                    break

        self.order_list.clear()

        # Each list item stores the Python id of its row, so dragged items can be
        # matched back to their row.
        self._order_records = {}

        selected_item = None
        for row in rows:
            item = QListWidgetItem(row.get("Name", "") or "(unnamed item)")
            record_id = id(row)
            item.setData(Qt.UserRole, record_id)
            self._order_records[record_id] = row
            self.order_list.addItem(item)

            if row is selected_row:
                selected_item = item

        if selected_item is not None:
            self.order_list.setCurrentItem(selected_item)
        else:
            self.order_list.setCurrentRow(-1)

    def _sync_items_from_order_list(self):
        """Reorder the collection to match the item list after a drag-and-drop."""
        reordered = []
        for index in range(self.order_list.count()):
            record_id = self.order_list.item(index).data(Qt.UserRole)
            reordered.append(self._order_records[record_id])

        self.data[self.current_section] = reordered
        self._refresh_search(self.search.currentText())

    def _order_list_moved(self, *args):
        """Update the item order after an item was dragged to a new position."""
        self._sync_items_from_order_list()

    def _load_order_selection(self, *args):
        """Load the item highlighted in the item list ("Load" or double-click)."""
        item = self.order_list.currentItem()
        if item is None:
            return

        row = self._order_records.get(item.data(Qt.UserRole))
        if row is not None:
            self._select_row(row)

    def _save_order(self):
        """Write the current item order (unsaved form edits are not included)."""
        self._sync_items_from_order_list()

        try:
            self.repository.save_items(self.data)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not save item order",
                f"Could not save the {self.current_section.lower()} data file order.",
            error)
            return

        self._refresh_order_list()
        QMessageBox.information(self, "Item order saved", f"The {self.current_section.lower()} order was saved.")

    def _sort_items(self):
        """Open the sort dialog and reorder the item list."""
        rows = self.data.get(self.current_section, [])
        columns = list(rows[0].keys()) if rows else list(ITEM_COLUMNS)

        dialog = SortDialog(columns, self.current_section, self)
        if dialog.exec() != QDialog.Accepted:
            return

        # Keep the highlighted item highlighted after sorting.
        current_item = self.order_list.currentItem()
        active_record = None
        if current_item is not None:
            active_record = self._order_records.get(current_item.data(Qt.UserRole))

        self.data[self.current_section] = sort_records(rows, dialog.sort_specifications())
        self._refresh_search(self.search.currentText())
        self._refresh_order_list(active_record)

        if dialog.save_on_apply:
            self._save_order()

    def _select_name(self, name):
        """Show the item called name (or an empty form if name is "")."""
        if not name:
            self._new_item()
            return

        for row in self.data[self.current_section]:
            if row.get("Name") == name:
                self._select_row(row)
                return

    def _select_row(self, row):
        """Show one item of the current collection in the form, list and preview."""
        name = row.get("Name", "")
        if not name:
            return

        self.current_name = name
        self.original = dict(row)
        self.original["Type"] = item_type_for_section(self.current_section)

        self._populate(row)
        self._refresh_search(name)
        self._refresh_order_list(row)
        self._render_preview()

    def _new_item(self):
        """Empty the form to start a new item in the current collection."""
        self.current_name = ""
        self.original = {}

        empty_item = {"Name": "", "Description": "", "Tags": "", "Type": item_type_for_section(self.current_section)}
        self._populate(empty_item)

        self.order_list.setCurrentRow(-1)
        self._render_preview()

    # =========================================================================
    # Form <-> CSV row
    # =========================================================================

    def _populate(self, row):
        """Fill the form from one item, and find its icon files."""
        # Filling fields emits change signals: skip the preview until done.
        self.loading = True

        name = row.get("Name", "")
        self.name_edit.setText(name)
        self.description_edit.setText(row.get("Description", ""))
        self.type_combo.setCurrentText(row.get("Type", item_type_for_section(self.current_section)))

        # Icon files are named after the item.
        icon_name = normalize_sigil_name(name)
        icon_path = SIGIL_ICON_DIR / f"{icon_name}.png"
        outline_path = SIGIL_ICON_DIR / f"{icon_name}{OUTLINE_SUFFIX}.png"
        conduit_path = CONDUIT_SIGIL_ICON_DIR / f"{conduit_icon_name(name)}.png"

        self.icon_edit.setText(_existing_file_name(icon_path, enabled=bool(icon_name)))
        self.colorless_icon_edit.setText(_existing_file_name(outline_path, enabled=bool(icon_name)))
        self.conduit_icon_edit.setText(_existing_file_name(conduit_path, enabled=bool(name)))

        # Sigils show their display_name tag in its own control, not in the tag list.
        tag_values = split_csv_list(row.get("Tags", ""))
        if self._current_item_type() == SIGIL:
            display_name, display_name_enabled = sigils.parse_display_name_tag(name, tag_values)
            tag_values = [tag for tag in tag_values if not is_display_name_tag(tag)]
        else:
            display_name, display_name_enabled = "", False

        self.display_name.setText(display_name if display_name_enabled else "")
        self.display_name_enabled.setChecked(display_name_enabled)
        self.tags.set_values(tag_values)

        self.loading = False
        self._update_conduit_icon_visibility()
        self._update_preview_visibility()

    def _current_data(self):
        """Return the item in the form as {"Name", "Description", "Tags", "Type"}."""
        tags = self.tags.values()
        item_type = self._current_item_type()

        # Sigils store the display name as a display_name=<text> tag.
        if item_type == SIGIL:
            tags = [tag for tag in tags if not is_display_name_tag(tag)]
            if self.display_name_enabled.isChecked():
                tags.append(f"{DISPLAY_NAME_TAG_KEY}={self.display_name.text().strip()}")

        return {
            "Name": self.name_edit.text().strip(),
            "Description": self.description_edit.text().strip(),
            "Tags": join_csv_list(tags),
            "Type": item_type,
        }

    # =========================================================================
    # Showing and hiding controls
    # =========================================================================

    def _update_conduit_icon_visibility(self):
        """Show the conduit image row only for sigils tagged conduit_sigil."""
        has_conduit_tag = any(tag.casefold() == CONDUIT_SIGIL_TAG for tag in self.tags.values())
        is_conduit = self.current_section == "Sigils" and self._current_item_type() == SIGIL and has_conduit_tag

        self.conduit_icon_row.setVisible(is_conduit)
        self.conduit_icon_label.setVisible(is_conduit)

    def _update_preview_visibility(self):
        """Show the conditional picker and display-name row only for sigils."""
        is_sigil = self._current_item_type() == SIGIL

        conditional = conditional_by_label(self.preview_condition.currentText())
        is_gemified = conditional is not None and conditional.style == GEMIFIED

        self.preview_condition.setVisible(is_sigil)
        self.preview_gems.setVisible(is_sigil and is_gemified)
        self.display_name_row.setVisible(is_sigil)
        self.display_name_label.setVisible(is_sigil)

    def _changed(self):
        """Update dependent controls and the preview after an edit (not while filling the form)."""
        if self.loading:
            return

        self._update_conduit_icon_visibility()
        self._update_preview_visibility()
        self._render_preview()

    def _condition_changed(self):
        """Update the preview after another conditional was picked."""
        self._update_preview_visibility()
        self._render_preview()

    # =========================================================================
    # Preview
    # =========================================================================

    def _preview_entry(self):
        """Return the item in the form plus the Sigils/Traits cells of its sample card."""
        row = self._current_data()
        name = row["Name"] or "Example sigil"

        entry = {
            "Type": row["Type"],
            "Name": name,
            "Description": row["Description"],
            "Tags": row["Tags"],
            "Sigils": "",
            "Traits": "",
        }

        # Sigils are shown with the conditional chosen under the preview.
        if row["Type"] == SIGIL:
            sigil_entries = preview_sigil_entries(name, self.preview_condition.currentText(), self.preview_gems)
            entry["Sigils"] = ", ".join(sigil_entries)
        else:
            entry["Traits"] = name

        return entry

    def _register_preview_item(self, entry):
        """
        Register the edited item with the renderer so the sample card can draw it.

        The renderer looks sigils and traits up by name in global tables, so the
        edited version replaces any saved one (and a same-named item of the
        other type is removed, so the preview isn't ambiguous).
        """
        name = entry["Name"]

        if entry["Type"] == SIGIL:
            sigils.SIGILS[name] = sigils.Sigil(name, entry["Description"], entry["Tags"])
            sigils.TRAITS.pop(name, None)
        else:
            sigils.TRAITS[name] = sigils.Sigil(name, entry["Description"], entry["Tags"], is_trait=True)
            sigils.SIGILS.pop(name, None)

    def _render_preview(self):
        """Render a sample card using the item. On failure, show the error in the preview pane."""
        try:
            entry = self._preview_entry()
            self._register_preview_item(entry)

            # The item is also shown as the card's left and right symbols.
            name = entry["Name"]
            card_tags = [f"{name}{LEFT_SYMBOL_TAG_SUFFIX}", f"{name}{RIGHT_SYMBOL_TAG_SUFFIX}"]

            # Mox items need the card's mox indicator to be visible.
            if MOX_TAG_PREFIX in entry["Tags"]:
                card_tags.append(MOX_INDICATOR_TAG)

            image = create_card_preview(sigils=entry["Sigils"], traits=entry["Traits"], tags=", ".join(card_tags))
            self.preview.set_source_pixmap(QPixmap.fromImage(ImageQt(image)))
            self.preview.setToolTip(PREVIEW_TOOLTIP)

        except Exception as error:
            item_name = self.name_edit.text().strip() or "(unnamed item)"
            item_type = item_type_for_section(self.current_section).lower()
            context = f"Could not render the preview for {item_type} {item_name!r}."

            # Short message in the pane, full traceback in its tooltip and error.log.
            summary = log_exception(context, error)
            self.preview.clear()
            self.preview.setText(f"Preview unavailable for {item_name}.\n{summary}")
            self.preview.setToolTip(exception_details(error))

    # =========================================================================
    # Icons
    # =========================================================================

    def _choose_icon(self, colorless=False, conduit=False):
        """
        Let the user pick an image and copy it into the icon folder, named after the item.

        Arguments:
            colorless:  pick the outline icon ("<Name>_outline.png") instead.
            conduit:    pick the conduit indicator image (in its own folder) instead.
        """
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter a name before choosing an icon.")
            return

        # Which icon is being chosen decides the field, folder and target filename.
        if conduit:
            field = self.conduit_icon_edit
            icon_dir = CONDUIT_SIGIL_ICON_DIR
            title = "Choose conduit image"
            target = icon_dir / f"{conduit_icon_name(name)}.png"
        else:
            field = self.colorless_icon_edit if colorless else self.icon_edit
            icon_dir = SIGIL_ICON_DIR
            title = "Choose sigil icon"
            suffix = OUTLINE_SUFFIX if colorless else ""
            target = icon_dir / f"{normalize_sigil_name(name)}{suffix}.png"

        filename, _ = QFileDialog.getOpenFileName(self, title, str(icon_dir), ICON_FILE_FILTER)
        if not filename:
            return

        source = Path(filename)

        # The chosen file is already the right one: nothing to copy.
        if source.resolve() == target.resolve():
            field.setText(target.name)
            return

        if target.exists():
            result = QMessageBox.warning(
                self,
                "Overwrite image?",
                f"Replace the existing {target.name} image?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if result != QMessageBox.Yes:
                return

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except OSError as error:
            show_error(self,
                "Could not copy icon",
                f"Could not copy {source} to {target}.",
            error)
            return

        field.setText(target.name)
        self._render_preview()

    def _delete_colorless_icon(self):
        """Delete the item's outline icon file, after confirmation."""
        name = self.name_edit.text().strip()
        if not name:
            return

        target = SIGIL_ICON_DIR / f"{normalize_sigil_name(name)}{OUTLINE_SUFFIX}.png"
        if not target.is_file():
            self.colorless_icon_edit.setText("")
            return

        result = QMessageBox.warning(
            self,
            "Delete icon?",
            f"Are you sure you want to delete {target.name}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if result != QMessageBox.Yes:
            return

        try:
            target.unlink()
        except OSError as error:
            show_error(self,
                "Could not delete icon",
                f"Could not delete icon file {target}.",
            error)
            return

        self.colorless_icon_edit.setText("")
        self._render_preview()

    # =========================================================================
    # Save, export and delete
    # =========================================================================

    def _confirm_type_change(self, old_name, name, source_section, target_section):
        """
        Ask before moving a renamed item to the other collection.

        Also offers to update the cards that use it. Returns False to cancel the save.
        """
        source_type = item_type_for_section(source_section)
        target_type = item_type_for_section(target_section)

        warning = QMessageBox.warning(
            self,
            "Type change",
            f"Changing '{old_name}' from {source_type} to {target_type} "
            f"will remove the old entry and create a new one in the "
            f"{target_type.lower()} file. Continue?",
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if warning != QMessageBox.Yes:
            return False

        prompt = QMessageBox.question(
            self,
            "Update related cards?",
            f"Update cards that reference '{old_name}' so they move it "
            f"from {source_section.lower()} to {target_section.lower()}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if prompt != QMessageBox.Yes:
            return True

        try:
            self.repository.update_card_references(old_name, name, source_section, target_section)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not update related cards",
                f"Could not update references to {old_name!r} in {self.repository.cards_path}.",
            error)
            return False

        return True

    def _save(self, export=False):
        """Save the item in the form, and export its image if asked. Returns True on success."""
        item = self._current_data()
        name = item["Name"]

        if not name:
            QMessageBox.warning(self, "Cannot save item", "Name is required.")
            return False

        target_type = item["Type"]
        source_section = self.current_section
        target_section = section_for_item_type(target_type)
        old_name = self.current_name

        # A renamed item that also changes type moves between the two CSV files.
        if old_name and old_name != name and source_section != target_section:
            if not self._confirm_type_change(old_name, name, source_section, target_section):
                return False

        try:
            self.data = self.repository.write_item(self.data, old_name, name, item, target_section)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not save item",
                f"Could not save {target_type.lower()} {name!r} to the item data files.",
            error)
            return False

        # The saved item is now the one in the form.
        self.current_name = name
        self.original = dict(item)
        self._refresh_search(name)
        self.category.setCurrentText(target_section)

        saved_row = next(row for row in self.data[target_section] if row.get("Name") == name)
        self._refresh_order_list(saved_row)
        self._render_preview()

        if export:
            return self._export_item(name, target_type)
        return True

    def _export_item(self, name, item_type):
        """Render the saved item into exports/sigils or exports/traits. Returns True on success."""
        try:
            if item_type == SIGIL:
                item = sigils.SIGILS[name]
                export_dir = EXPORTS_PATH / SIGIL_EXPORT_FOLDERS["Standard"]
            else:
                item = sigils.TRAITS[name]
                export_dir = EXPORTS_PATH / TRAIT_EXPORT_FOLDER

            image = item.getImage(config=DEFAULT_CONFIG, color_map=sigils.get_color_mapping("default"))

            export_dir.mkdir(parents=True, exist_ok=True)
            target = export_dir / f"{safe_filename(name)}.png"
            image.save(target)

        except Exception as error:
            show_error(self,
                "Item export failed",
                f"Could not render or save {item_type.lower()} {name!r} to {EXPORTS_PATH}.",
            error)
            return False

        QMessageBox.information(self, "Exported", f"{name} was exported to {target}.")
        return True

    def _export_files_for(self, item_name):
        """Return every export file an item may have, as (folder, filename) pairs."""
        if self.current_section != "Sigils":
            return [(TRAIT_EXPORT_FOLDER, f"{item_name}.png")]

        files = []
        for format_name, folder in SIGIL_EXPORT_FOLDERS.items():
            suffix = SIGIL_PATCH_SUFFIX if format_name == SIGIL_PATCH_FORMAT else ""
            files.append((folder, f"{item_name}{suffix}.png"))

        files.append((SIGIL_ICON_EXPORT_FOLDER, f"{item_name}.png"))
        return files

    def _delete_item(self):
        """Delete the item in the form, after confirmation, and optionally its exports."""
        if not self.current_name or self.current_section not in self.data:
            return

        result = QMessageBox.warning(
            self,
            "Delete item",
            f"Delete '{self.current_name}' from the {self.current_section.lower()} file?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if result != QMessageBox.Yes:
            return

        item_name = self.current_name
        try:
            self.data = self.repository.delete_item(self.data, self.current_section, item_name)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not delete item",
                f"Could not remove {item_name!r} from the {self.current_section.lower()} data files.",
            error)
            return

        delete_exports = QMessageBox.question(
            self,
            "Delete exports?",
            f"Also delete exports for '{item_name}'?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if delete_exports == QMessageBox.Yes:
            self._delete_export_files(self._export_files_for(item_name))

        self.current_name = ""
        self._refresh_search()
        self._refresh_order_list()
        self._new_item()

    def _delete_export_files(self, files):
        """Delete the (folder, filename) export files that exist, reporting any failure."""
        failures = []

        for folder, filename in files:
            target = EXPORTS_PATH / folder / safe_filename(filename)
            try:
                if target.is_file():
                    target.unlink()
            except OSError as error:
                failures.append(f"{target}: {error}")

        if not failures:
            return

        for failure in failures:
            logging.getLogger("pact").error("Could not delete export: %s", failure)

        QMessageBox.warning(
            self,
            "Could not delete all exports",
            "Some export files could not be deleted. See error.log for details.\n\n" + "\n".join(failures),
        )
