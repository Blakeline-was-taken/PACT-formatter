"""Card editor tab: search, edit, preview, reorder, save, export and delete cards."""

import csv
import shutil
from pathlib import Path

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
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

from model import cards, sigils
from model.text import strip_rich_text_tags
from . import data
from .data import (
    ASSET_PATH,
    CARD_FIELDS,
    CardRepository,
    card_export_filenames,
    card_export_path,
    columns_for_fieldnames,
)
from .fields import create_card_field
from ..card_formatting import load_card_formatting
from ..error_handling import exception_details, log_exception, show_error
from ..gui_helpers import (
    PREVIEW_BACKGROUND_STYLE,
    UNSAVED_DISCARD,
    UNSAVED_SAVE,
    AspectRatioPixmapLabel,
    NoWheelComboBox,
    ask_unsaved_changes,
)
from ..paths import EXPORTS_PATH
from ..paths import SIGILS_PATH as SIGIL_PATH
from ..paths import TRAITS_PATH as TRAIT_PATH
from ..registry import STANDALONE_CONDITIONAL_KEYWORDS, background_from_tag, split_csv_list
from ..sorting import SortDialog, sort_records
PREVIEW_TOOLTIP = "Live card preview. Changes appear here before you save or export."


def _plain_card_name(row):
    """Return a card's name without rich-text markup."""
    return strip_rich_text_tags(row.get("Card Name", "")).strip()


class CardEditor(QWidget):
    """
    Tab for searching, editing, previewing, saving, exporting and deleting cards.

    State:
        rows:           every card row of cards.csv, in file order.
        fieldnames:     the CSV's column names, in file order.
        current_index:  index in rows of the card in the form (-1 for a new card).
        original:       the card as it was when loaded, to detect unsaved changes.
        fields:         {CSV column: field widget} for every field of the form.
        loading:        True while the form is being filled, to skip preview updates.
    """

    # Width of the card list on the left when the tab is first shown.
    _SIDEBAR_DEFAULT_WIDTH = 300

    def __init__(self):
        super().__init__()
        self._sidebar_default_pending = True

        self.rows = []
        self.fieldnames = CARD_FIELDS
        self.current_index = -1
        self.original = {}
        self.loading = False
        self.fields = {}
        self.repository = CardRepository()

        self._load_data()
        self._load_models()
        self._build_ui()

        self._refresh_order_list()
        self._select_index(0 if self.rows else -1)

    def showEvent(self, event):
        """Size the card list once, the first time the tab is shown."""
        super().showEvent(event)

        if self._sidebar_default_pending:
            self._sidebar_default_pending = False

            # Wait until Qt has laid out the window, so the splitter knows its width.
            QTimer.singleShot(0, self._set_default_sidebar_width)

    def _set_default_sidebar_width(self):
        """Give the card list its default width and the rest to the form."""
        splitter = self._sidebar_splitter
        available_width = max(0, splitter.width() - splitter.handleWidth())
        sidebar_width = min(self._SIDEBAR_DEFAULT_WIDTH, available_width)
        splitter.setSizes([sidebar_width, available_width - sidebar_width])

    # =========================================================================
    # Loading data
    # =========================================================================

    def _load_data(self):
        """Read every card from cards.csv."""
        try:
            self.fieldnames, self.rows = self.repository.load_cards()

        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not load cards",
                f"Could not read the card data file at {self.repository.cards_path}.",
            error)

    def _load_models(self):
        """Register every sigil and trait with the renderer, so previews can draw them."""
        for path, register in ((SIGIL_PATH, sigils.add_sigil), (TRAIT_PATH, sigils.add_trait)):
            try:
                with path.open(newline="", encoding="utf-8") as handle:
                    for row in csv.DictReader(handle):
                        register(row)

            except (OSError, csv.Error) as error:
                show_error(self,
                    "Could not load renderer data",
                    f"Could not load {path.name}. Definitions from this file will be unavailable.",
                error)

    # =========================================================================
    # Page layout
    # =========================================================================

    def _build_ui(self):
        """Lay out the page: card list | form | preview."""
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
        splitter.setSizes([self._SIDEBAR_DEFAULT_WIDTH, 830])
        self._sidebar_splitter = splitter

        root.addWidget(splitter, 1)

    def _build_sidebar(self):
        """Build the left column with the card search, then the reorderable card list."""
        sidebar = QWidget()
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_header())

        order_box = QGroupBox("Card list")
        order_layout = QVBoxLayout(order_box)

        # Cards can be dragged up and down to change their order in cards.csv.
        self.order_list = QListWidget()
        self.order_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.order_list.setDefaultDropAction(Qt.MoveAction)
        self.order_list.setDragDropOverwriteMode(False)
        self.order_list.setDropIndicatorShown(True)
        self.order_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.order_list.setToolTip("Drag cards to change their order in cards.csv.")
        self.order_list.model().rowsMoved.connect(self._order_list_moved)
        self.order_list.itemDoubleClicked.connect(self._load_order_selection)
        order_layout.addWidget(self.order_list, 1)

        # [Load] [Save order] [Sort]
        order_actions = QHBoxLayout()

        load_selected = QPushButton("Load")
        load_selected.setToolTip("Load the card selected in the order list.")
        load_selected.clicked.connect(self._load_order_selection)
        order_actions.addWidget(load_selected, 1)

        save_order = QPushButton("Save order")
        save_order.setToolTip("Save the card order to cards.csv.")
        save_order.clicked.connect(self._save_order)
        order_actions.addWidget(save_order, 1)

        sort = QPushButton("Sort")
        sort.setToolTip("Sort cards by one or more attributes.")
        sort.clicked.connect(self._sort_cards)
        order_actions.addWidget(sort, 1)

        order_layout.addLayout(order_actions)
        layout.addWidget(order_box, 1)
        return sidebar

    def _build_header(self):
        """Build the card search box and the "+ New card" button."""
        box = QGroupBox("Card selection")
        layout = QVBoxLayout(box)

        # Typing filters the dropdown. Nothing is loaded until "Load" is clicked.
        self.search = NoWheelComboBox()
        self.search.setEditable(True)
        self.search.setPlaceholderText("Search cards by name...")
        self.search.setToolTip("Search existing cards by name, then load one to edit.")
        self.search.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.search.lineEdit().textEdited.connect(self._filter_cards)

        load = QPushButton("Load")
        load.setToolTip("Load the card currently selected in the search field.")
        load.clicked.connect(self._search_activated)

        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(load)
        layout.addLayout(search_row)

        new = QPushButton("+ New card")
        new.setToolTip("Clear the form and start a new card record.")
        new.clicked.connect(self._new_card)
        layout.addWidget(new)

        self._refresh_search()
        return box

    def _build_form(self):
        """Build the scrollable form, with one field per card column."""
        container = QWidget()
        outer = QVBoxLayout(container)

        title = QLabel("Card data")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        # The form scrolls, while the preview next to it stays in place.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        body = QWidget()
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        form = QFormLayout(body)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        # One field per column, in the order and style described by data.CARD_COLUMNS.
        for column in columns_for_fieldnames(self.fieldnames):
            field = create_card_field(column, self._suggestions_for(column))
            field.changed.connect(self._changed)
            self.fields[column.name] = field
            form.addRow(column.form_label, field)

        self._refresh_tag_suggestions()

        scroll.setWidget(body)
        self.form_scroll = scroll
        self.form_body = body
        outer.addWidget(scroll)

        delete = QPushButton("Delete card")
        delete.setObjectName("dangerButton")
        delete.setToolTip("Delete this card's data record.")
        delete.clicked.connect(self._delete_card)
        outer.addWidget(delete)

        return container

    def _build_preview(self):
        """Build the live preview and the Save / Save and Export buttons."""
        box = QGroupBox("Live preview")
        layout = QVBoxLayout(box)

        self.preview = AspectRatioPixmapLabel("Select a card")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(200, 320)
        self.preview.setStyleSheet(PREVIEW_BACKGROUND_STYLE)
        self.preview.setToolTip(PREVIEW_TOOLTIP)
        layout.addWidget(self.preview, 1)

        buttons = QHBoxLayout()

        save = QPushButton("Save")
        save.setToolTip("Save the current card data without exporting an image.")
        save.clicked.connect(lambda: self._save(export=False))
        buttons.addWidget(save)

        save_export = QPushButton("Save and Export")
        save_export.setToolTip("Save the current card data and render its image.")
        save_export.clicked.connect(lambda: self._save(export=True))
        buttons.addWidget(save_export)

        layout.addLayout(buttons)
        return box

    # =========================================================================
    # Suggestions
    # =========================================================================

    def _suggestions_for(self, column):
        """Return the dropdown suggestions of one field (see data.CardColumn.suggestions)."""
        source = column.suggestions

        if source == data.COLUMN_VALUES:
            return self._unique_column_values(column.name)

        if source == data.TRIBE_NAMES:
            return self._unique_tribes()

        if source == data.TRAIT_NAMES:
            return self.repository.load_names(TRAIT_PATH, "Name")

        if source == data.SIGIL_NAMES:
            names = self.repository.load_names(SIGIL_PATH, "Name")

            # The sigil list also accepts the standalone conditionals (TRIBAL, RAINBOW...).
            if column.kind == data.SIGIL_LIST:
                names += list(STANDALONE_CONDITIONAL_KEYWORDS)
            return names

        return []

    def _unique_column_values(self, column_name):
        """Return every value used in one column by existing cards, sorted."""
        values = set()
        for row in self.rows:
            values.update(split_csv_list(row.get(column_name, "")))
        return sorted(values)

    def _unique_tribes(self):
        """Return every tribe used by existing cards (tribes are separated by spaces)."""
        values = set()
        for row in self.rows:
            tribes = row.get("Tribes", "") or ""
            values.update(tribes.replace(",", " ").split())
        return sorted(values)

    def _unique_background_modifiers(self):
        """Return every background modifier used by existing cards (from their *_bg tags)."""
        modifiers = set()
        for row in self.rows:
            for tag in split_csv_list(row.get("Tags", "")):
                modifier = background_from_tag(tag.lower())
                if modifier:
                    modifiers.add(modifier)
        return sorted(modifiers)

    def _refresh_tag_suggestions(self):
        """Refresh the background and symbol suggestions of the Tags field."""
        tags_field = self.fields.get("Tags")
        if tags_field is None:
            return

        tags_field.set_background_suggestions(self._unique_background_modifiers())
        tags_field.set_symbol_suggestions(self.repository.load_names(SIGIL_PATH, "Name"))

    # =========================================================================
    # Card search and card list
    # =========================================================================

    def _active_record(self):
        """Return the row of the card in the form, or None for a new card."""
        if 0 <= self.current_index < len(self.rows):
            return self.rows[self.current_index]
        return None

    def _index_of_record(self, record):
        """Return the index of a row in self.rows (compared by identity), or -1."""
        for index, row in enumerate(self.rows):
            if row is record:
                return index
        return -1

    def _set_search_items(self, names, text):
        """Fill the search dropdown with names and show text in it, without side effects."""
        self.search.blockSignals(True)
        self.search.clear()
        self.search.addItems(names)
        self.search.setCurrentText(text)
        self.search.blockSignals(False)

    def _refresh_search(self, text=""):
        """List every card in the search dropdown and show text in it."""
        names = [_plain_card_name(row) for row in self.rows]
        self._set_search_items(names, strip_rich_text_tags(text).strip())

    def _filter_cards(self, text):
        """Narrow the search dropdown to cards whose name contains the typed text."""
        query = strip_rich_text_tags(text).strip().casefold()

        matches = []
        for row in self.rows:
            name = _plain_card_name(row)
            if query in name.casefold():
                matches.append(name)

        self._set_search_items(matches, text)

    def _search_activated(self):
        """Load the card whose name is in the search box (the "Load" button)."""
        query = strip_rich_text_tags(self.search.currentText().strip()).strip().casefold()

        for index, row in enumerate(self.rows):
            if _plain_card_name(row).casefold() == query:
                if self._confirm_navigation():
                    self._select_index(index)
                return

    def _select_index(self, index):
        """Show the card at index in the form, list and preview."""
        if index < 0 or index >= len(self.rows):
            return

        self.current_index = index
        self.original = dict(self.rows[index])

        self._populate(self.original)
        self._refresh_search(self.original.get("Card Name", ""))
        self._select_order_record(self.rows[index])
        self._render_preview()

    def _refresh_order_list(self, selected_record=None):
        """Rebuild the card list, keeping a card highlighted (the active one by default)."""
        if selected_record is None:
            selected_record = self._active_record()

        self.order_list.clear()

        # Each list item stores the Python id of its row, so dragged items can be 
        # matched back to their row (names aren't unique).
        self._order_records = {}

        selected_item = None
        for row in self.rows:
            item = QListWidgetItem(_plain_card_name(row) or "(unnamed card)")
            record_id = id(row)
            item.setData(Qt.UserRole, record_id)
            self._order_records[record_id] = row
            self.order_list.addItem(item)

            if row is selected_record:
                selected_item = item

        if selected_item is not None:
            self.order_list.setCurrentItem(selected_item)
        else:
            self.order_list.setCurrentRow(-1)

    def _select_order_record(self, row):
        """Highlight one card in the card list."""
        for index in range(self.order_list.count()):
            item = self.order_list.item(index)
            if item.data(Qt.UserRole) == id(row):
                self.order_list.setCurrentItem(item)
                return

    def _sync_rows_from_order_list(self):
        """Reorder self.rows to match the card list after a drag-and-drop."""
        active_record = self._active_record()

        reordered = []
        for index in range(self.order_list.count()):
            record_id = self.order_list.item(index).data(Qt.UserRole)
            reordered.append(self._order_records[record_id])
        self.rows = reordered

        # The card in the form may have moved.
        if active_record is not None:
            self.current_index = self._index_of_record(active_record)

        if self.current_index >= 0:
            self._refresh_search(self.original.get("Card Name", ""))
        else:
            self._refresh_search(self.search.currentText())

    def _order_list_moved(self, *args):
        """Update the card order after a card was dragged to a new position."""
        self._sync_rows_from_order_list()

    def _load_order_selection(self, *args):
        """Load the card highlighted in the card list ("Load" or double-click)."""
        item = self.order_list.currentItem()
        if item is None:
            return

        row = self._order_records.get(item.data(Qt.UserRole))
        if row is None:
            return

        index = self._index_of_record(row)
        if index >= 0 and self._confirm_navigation():
            self._select_index(index)

    def _save_order(self):
        """Write the current card order to cards.csv (unsaved form edits are not included)."""
        self._sync_rows_from_order_list()

        try:
            self.repository.save_cards(self.rows, self.fieldnames)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not save card order",
                f"Could not write the card order to {self.repository.cards_path}.",
            error)
            return

        self._refresh_order_list()
        QMessageBox.information(self, "Card order saved", "The card order was saved to cards.csv.")

    def _sort_cards(self):
        """Open the sort dialog and reorder the card list."""
        dialog = SortDialog(self.fieldnames or CARD_FIELDS, "Cards", self)
        if dialog.exec() != QDialog.Accepted:
            return

        active_record = self._active_record()
        self.rows = sort_records(self.rows, dialog.sort_specifications())

        # Follow the card in the form to its new position.
        if active_record is not None:
            self.current_index = self._index_of_record(active_record)
        self._refresh_order_list(active_record)

        if self.current_index >= 0:
            self._refresh_search(self.original.get("Card Name", ""))
        else:
            self._refresh_search(self.search.currentText())

        if dialog.save_on_apply:
            self._save_order()

    # =========================================================================
    # Form <-> CSV row
    # =========================================================================

    def _populate(self, row):
        """Fill every field of the form from one card row."""
        # Filling fields emits "changed" for each one: skip the preview until done.
        self.loading = True

        for column_name, field in self.fields.items():
            field.set_csv_value(row.get(column_name, ""))

        self.loading = False

    def _current_row(self):
        """Return the card currently in the form, as a cards.csv row."""
        row = {column_name: "" for column_name in self.fieldnames}

        for column_name, field in self.fields.items():
            row[column_name] = field.csv_value()

        return row

    # =========================================================================
    # Preview and unsaved changes
    # =========================================================================

    def _changed(self):
        """Update the preview after an edit (but not while the form is being filled)."""
        if not self.loading:
            self._render_preview()

    def _render_preview(self):
        """Render the card in the form. On failure, show the error in the preview pane."""
        row = self._current_row()

        try:
            image = cards.create_card(row, formatting=load_card_formatting())
            self.preview.set_source_pixmap(QPixmap.fromImage(ImageQt(image)))
            self.preview.setToolTip(PREVIEW_TOOLTIP)

        except Exception as error:
            card_name = row.get("Card Name") or "(unnamed card)"
            temple = row.get("Temple") or "(blank)"
            tier = row.get("Tier") or "(blank)"
            context = f"Could not render the preview for card {card_name!r} (temple={temple!r}, tier={tier!r})."

            # Short message in the pane, full traceback in its tooltip and error.log.
            summary = log_exception(context, error)
            self.preview.clear()
            self.preview.setText(f"Preview unavailable for {card_name}.\n{summary}")
            self.preview.setToolTip(exception_details(error))

    def resizeEvent(self, event):
        """Keep the form as wide as its scroll area, and re-render the preview."""
        super().resizeEvent(event)

        if hasattr(self, "form_scroll"):
            self.form_body.setMinimumWidth(self.form_scroll.viewport().width())

        if self.current_index >= 0:
            self._render_preview()

    def _dirty(self):
        """Return whether the form differs from the card as it was loaded."""
        return self.current_index >= 0 and self._current_row() != self.original

    def _confirm_navigation(self, action="Load"):
        """
        Ask before leaving a card with unsaved changes: save it, discard the
        changes, or cancel. Returns True to go ahead.
        """
        if not self._dirty():
            return True

        answer = ask_unsaved_changes(self, "This card has unsaved changes.", action)
        if answer == UNSAVED_SAVE:
            return self._save()
        return answer == UNSAVED_DISCARD

    def _new_card(self):
        """Empty the form to start a new card."""
        if not self._confirm_navigation(action="New"):
            return

        self.current_index = -1
        self.original = {}

        # Empty cells: stats fall back to their default values (0 power, 1 health).
        self._populate({})
        self._refresh_search("")
        self.order_list.setCurrentRow(-1)
        self._render_preview()

    # =========================================================================
    # Save, export and delete
    # =========================================================================

    def _copy_art_into_assets(self, row):
        """
        Make sure the card's art is in the card-art folder, and store it by name.

        Art chosen from another folder is copied into the card-art folder.
        Returns False if copying failed.
        """
        source = Path(row["Art File"])

        try:
            if source.is_file() and source.parent.resolve() != ASSET_PATH.resolve():
                ASSET_PATH.mkdir(parents=True, exist_ok=True)
                copied_art = ASSET_PATH / source.name
                shutil.copy2(source, copied_art)

                row["Art File"] = copied_art.name
                self.fields["Art File"].set_csv_value(copied_art.name)

            elif source.name:
                row["Art File"] = source.name

        except OSError as error:
            show_error(self,
                "Could not copy card art",
                f"Could not copy card art {source} into {ASSET_PATH}.",
            error)
            return False

        return True

    def _save(self, export=False):
        """
        Save the card in the form to cards.csv, and export its image if asked.

        Returns True on success.
        """
        row = self._current_row()
        if not row["Card Name"]:
            QMessageBox.warning(self, "Cannot save card", "Card Name is required.")
            return False

        if not self._copy_art_into_assets(row):
            return False

        # A new card is added at the end, and an existing card is replaced in place.
        if self.current_index < 0:
            self.rows.append(row)
            self.current_index = len(self.rows) - 1
        else:
            self.rows[self.current_index] = row

        try:
            self.repository.save_cards(self.rows, self.fieldnames)
        except (OSError, csv.Error) as error:
            self._refresh_order_list(row)
            show_error(self,
                "Could not save cards",
                f"Could not write the card data file at {self.repository.cards_path}.",
            error)
            return False

        # The saved card is the new reference for unsaved-change checks.
        self.original = dict(row)
        self._refresh_search(row["Card Name"])
        self._refresh_tag_suggestions()
        self._refresh_order_list(row)

        if export and not self._export_card(row):
            return False

        self._render_preview()
        return True

    def _export_card(self, row):
        """Render the saved card into exports/cards/<Temple>/<Tier>/. Returns True on success."""
        target = None

        try:
            image = cards.create_card(row, formatting=load_card_formatting())

            # Use the same filenames as the export panel, so both overwrite the same file.
            filenames = card_export_filenames(self.rows, sorted_by_folder=True)
            target = card_export_path(row, filenames[self.current_index], EXPORTS_PATH, sorted_by_folder=True)

            target.parent.mkdir(parents=True, exist_ok=True)
            image.save(target)

        except Exception as error:
            destination = target or EXPORTS_PATH
            show_error(self,
                "Card export failed",
                f"Could not render or save card {row['Card Name']!r} to {destination}.",
            error)
            return False

        QMessageBox.information(self, "Card exported", f"{row['Card Name']} was exported to {target}.")
        return True

    def _export_paths_for(self, index):
        """Return where the card at index would have been exported (sorted and flat layouts)."""
        row = self.rows[index]

        sorted_name = card_export_filenames(self.rows, sorted_by_folder=True)[index]
        flat_name = card_export_filenames(self.rows, sorted_by_folder=False)[index]

        return (
            card_export_path(row, sorted_name, EXPORTS_PATH, sorted_by_folder=True),
            card_export_path(row, flat_name, EXPORTS_PATH, sorted_by_folder=False),
        )

    def _delete_card(self):
        """Delete the card in the form, after confirmation, and optionally its exports."""
        if self.current_index < 0:
            return

        result = QMessageBox.warning(
            self,
            "Delete card",
            "Delete this card?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if result != QMessageBox.Yes:
            return

        # Work out the export paths before the card leaves the list (they depend on it).
        export_paths = self._export_paths_for(self.current_index)
        self.rows.pop(self.current_index)
        self._refresh_tag_suggestions()

        delete_exports = QMessageBox.question(
            self,
            "Delete exports?",
            "Also delete exports for this card?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if delete_exports == QMessageBox.Yes:
            self._delete_files(export_paths)

        if not self._save_rows():
            return

        self._refresh_search("")
        self._select_index(min(self.current_index, len(self.rows) - 1))

    def _delete_files(self, paths):
        """Delete the files that exist among paths, reporting any failure."""
        for path in paths:
            try:
                if path.is_file():
                    path.unlink()
            except OSError as error:
                show_error(self,
                    "Could not delete card export",
                    f"Could not delete export file {path}.",
                error)

    def _save_rows(self):
        """Write every card to cards.csv. Returns True on success."""
        try:
            self.repository.save_cards(self.rows, self.fieldnames)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not save cards",
                f"Could not write the card data file at {self.repository.cards_path}.",
            error)
            return False

        self._refresh_order_list()
        return True
