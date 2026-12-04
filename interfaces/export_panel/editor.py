"""
Export panel tab: filter cards, sigils or traits, select them, and export them in bulk.

The page has three columns: filters | matching items | selected items.
Which filters exist is described in data.py (CARD_TEXT_FILTERS,
CARD_LIST_FILTERS, STAT_FILTERS) and registry.py (COST_FILTERS, tags).
"""

import csv
import logging
from itertools import permutations
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from model import sigils
from ..card_formatting import SIGIL_LAYOUT_OPTIONS, load_card_formatting, save_card_formatting
from ..error_handling import show_error
from ..gui_helpers import ColorPickerButton, NoWheelComboBox, open_folder, set_widget_tooltip
from ..paths import CARDS_PATH, EXPORTS_PATH, SIGIL_EXPORT_FOLDERS, SIGIL_PATCH_FORMAT, SIGILS_PATH, TRAITS_PATH
from ..registry import (
    CARD_TAG_OPTIONS,
    CARD_TAG_TOOLTIPS,
    COST_FILTERS,
    SIGIL_TRAIT_TAG_OPTIONS,
    SIGIL_TRAIT_TAG_TOOLTIPS,
    background_from_tag,
    parse_card_tags,
    split_csv_list,
)
from .data import (
    CARD_LIST_FILTERS,
    CARD_TEXT_FILTERS,
    EXPORT_TYPES,
    STAT_FILTERS,
    STAT_OPERATORS,
    card_list_values,
    cost_tokens,
    display_name,
    load_csv,
    matches_stat,
    matches_values,
    unique,
)
from .service import ExportJob
from .widgets import (
    CARD_PREVIEW_SIZE,
    PATCH_PREVIEW_SIZE,
    SIGIL_PREVIEW_SIZE,
    TRAIT_PREVIEW_SIZE,
    DragSelectListWidget,
    ExportProgressDialog,
    ExportResultsDelegate,
    ExportResultsModel,
    ExportResultsView,
    ExportSummaryDialog,
    ListFilter,
    OptionalSpinBox,
    make_autocomplete,
)

# How long to wait after the last filter edit before refreshing results (milliseconds).
RESULTS_REFRESH_DELAY_MS = 120

# Narrowest result tile when showing raw thumbnails, in pixels.
MINIMUM_TILE_WIDTH = 120

# Sigil formats where the preview is a wide strip rather than a square.
WIDE_SIGIL_PREVIEW_FORMATS = ("Standard", "Shortened")


class ExportPanel(QWidget):
    """
    Tab for filtering items, selecting them and exporting them.

    State:
        item_type:     "Cards", "Sigils" or "Traits".
        selected:      {row id: row} of the items selected for export.
        visible_rows:  the rows matching the current filters, in display order.
        output_dirs:   {item type: output folder}, remembered between sessions.
    """

    def __init__(self):
        super().__init__()

        self._load_data()

        self.item_type = EXPORT_TYPES[0]
        self.selected = {}
        self.selected_list_items = {}
        self.visible_rows = []

        # Output folders are remembered per item type between sessions.
        self.settings = QSettings("Blakeline-was-taken", "PACT Formatter")
        self.output_dirs = {}
        for item_type in EXPORT_TYPES:
            saved_dir = self.settings.value(f"exportDirectories/{item_type}", str(EXPORTS_PATH))
            self.output_dirs[item_type] = str(saved_dir)

        self.result_model = ExportResultsModel(self)
        self.result_model.previewFailed.connect(self._preview_failed)

        # Drag-selection state: whether dragging over tiles selects or deselects them.
        self._drag_selecting = False
        self._drag_selection_value = True

        self._export_jobs = []
        self._progress_dialog = None
        self._active_output_dir = None

        # Filter edits in quick succession only refresh the results once.
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(RESULTS_REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self._refresh_results)

        self._build_ui()
        self._set_type_content()

    def _load_data(self):
        """Read cards, sigils and traits, and register sigils/traits with the renderer."""
        try:
            self.cards = load_csv(CARDS_PATH)
            self.sigils = load_csv(SIGILS_PATH)
            self.traits = load_csv(TRAITS_PATH)
        except (OSError, UnicodeError, csv.Error) as error:
            show_error(self,
                "Could not load export data",
                "Could not read the cards, sigils, or traits CSV files required by the export panel.",
            error)
            self.cards, self.sigils, self.traits = [], [], []

        for row in self.sigils:
            sigils.add_sigil(row)
        for row in self.traits:
            sigils.add_trait(row)

        # {sigil or trait name (lowercase): its tags (lowercase)}, for the stat-sigil filters.
        self.effect_tags_by_name = {}
        for row in self.sigils + self.traits:
            name = display_name(row.get("Name", "")).casefold()
            tags = {tag.casefold() for tag in split_csv_list(row.get("Tags") or "")}
            self.effect_tags_by_name.setdefault(name, set()).update(tags)

    # =========================================================================
    # Page layout
    # =========================================================================

    def _build_ui(self):
        """Lay out the page: setup and filters | results | selected items."""
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setChildrenCollapsible(False)
        self.main_splitter = splitter

        self.filter_column = self._build_filter_column()
        splitter.addWidget(self.filter_column)

        self.collection_column = self._build_results_column()
        splitter.addWidget(self.collection_column)

        self.selected_panel = self._build_sidebar()
        splitter.addWidget(self.selected_panel)

        # Only the results column grows when the window is resized.
        splitter.setSizes([298, 690, 302])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)

        root.addWidget(splitter, 1)

    def _build_filter_column(self):
        """Build the left column: export setup, then the scrollable filters."""
        column = QWidget()
        column.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(self._build_setup_box())

        filter_title = QLabel("Filters")
        filter_title.setObjectName("sectionTitle")
        layout.addWidget(filter_title)

        # Filled by _set_type_content() with the filters of the current item type.
        self.filter_content = QWidget()
        self.filter_layout = QVBoxLayout(self.filter_content)
        self.filter_layout.setContentsMargins(8, 8, 8, 8)
        self.filter_layout.setSpacing(12)

        self.filter_scroll = QScrollArea()
        self.filter_scroll.setWidgetResizable(True)
        self.filter_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.filter_scroll.setWidget(self.filter_content)
        layout.addWidget(self.filter_scroll, 1)

        return column

    def _build_setup_box(self):
        """Build the "Export setup" box: type, options, output folder."""
        self.header = QGroupBox("Export setup")
        self.header.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        layout = QFormLayout(self.header)

        self.type_combo = NoWheelComboBox()
        self.type_combo.addItems(EXPORT_TYPES)
        self.type_combo.setToolTip("Choose to view and export cards, sigils, or traits.")
        self.type_combo.currentTextChanged.connect(self._change_type)
        layout.addRow("Export type", self.type_combo)

        # Filled by _set_type_content() with the options of the current item type.
        self.options_widget = QWidget()
        self.options_layout = QVBoxLayout(self.options_widget)
        self.options_layout.setContentsMargins(0, 0, 0, 0)
        layout.addRow("Options", self.options_widget)

        self.output_edit = QLineEdit(self.output_dirs[self.item_type])
        self.output_edit.setReadOnly(True)
        self.output_edit.setToolTip("Destination folder for the exports.")

        self.output_browse_button = QPushButton("Choose folder...")
        self.output_browse_button.setToolTip("Choose the output folder for the exports.")
        self.output_browse_button.clicked.connect(self._choose_output)

        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.output_browse_button)
        layout.addRow("Output folder", output_row)

        return self.header

    def _build_results_column(self):
        """Build the middle column: the header buttons and the grid of matching items."""
        column = QWidget()
        column.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Available Items ... [count] [See preview] [Select all] [Deselect all]
        header = QHBoxLayout()

        result_title = QLabel("Available Items")
        result_title.setObjectName("sectionTitle")
        header.addWidget(result_title)
        header.addStretch()

        self.result_count = QLabel()
        self.result_count.setObjectName("mutedText")
        self.result_count.setToolTip("Number of items matching the current filters.")
        header.addWidget(self.result_count)

        self.preview_button = QPushButton("See preview")
        self.preview_button.setCheckable(True)
        self.preview_button.setToolTip("Toggle between raw assets and rendered export previews.")
        self.preview_button.toggled.connect(self._toggle_preview)
        header.addWidget(self.preview_button)

        select_all = QPushButton("Select all")
        select_all.setToolTip("Add every item currently visible after filtering to the export selection.")
        select_all.clicked.connect(self._select_all_visible)
        header.addWidget(select_all)

        deselect_all = QPushButton("Deselect all")
        deselect_all.setToolTip("Remove every currently visible item from the export selection.")
        deselect_all.clicked.connect(self._deselect_all_visible)
        header.addWidget(deselect_all)

        layout.addLayout(header)

        # Shown when a rendered preview fails.
        self.preview_error_label = QLabel()
        self.preview_error_label.setWordWrap(True)
        self.preview_error_label.setObjectName("mutedText")
        self.preview_error_label.setToolTip("Export preview could not be rendered.")
        self.preview_error_label.hide()
        layout.addWidget(self.preview_error_label)

        # The grid of tiles. Click or drag across tiles to (de)select them.
        self.results = ExportResultsView()
        self.results.setModel(self.result_model)
        self.results_delegate = ExportResultsDelegate(self.result_model, self.results)
        self.results.setItemDelegate(self.results_delegate)
        self.results.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.results.itemPressed.connect(self._result_item_pressed)
        self.results.itemHovered.connect(self._result_item_hovered)
        self.results.selectionDragFinished.connect(self._finish_result_drag_selection)
        self.results.resized.connect(self._update_result_columns)
        layout.addWidget(self.results, 1)

        return column

    def _build_sidebar(self):
        """Build the right column: the selected items and the Export button."""
        sidebar = QGroupBox("Selected items")
        sidebar.setToolTip("Items selected for the next export. Drag across items in the collection to select them.")
        layout = QVBoxLayout(sidebar)

        self.selected_count = QLabel("0 selected")
        self.selected_count.setToolTip("Number of items currently selected for export.")
        layout.addWidget(self.selected_count)

        self.selected_list = DragSelectListWidget()
        self.selected_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.selected_list.setToolTip("Selected items. Select one or more entries here before removing them.")
        layout.addWidget(self.selected_list, 1)

        remove = QPushButton("Remove selected")
        remove.setToolTip("Remove highlighted entries from the export selection.")
        remove.clicked.connect(self._remove_selected)
        layout.addWidget(remove)

        self.export_button = QPushButton("Export")
        self.export_button.setObjectName("primaryButton")
        self.export_button.setToolTip("Export all selected items to the output folder.")
        self.export_button.clicked.connect(self._start_export)
        layout.addWidget(self.export_button)

        return sidebar

    # =========================================================================
    # Switching item type
    # =========================================================================

    def _change_type(self, item_type):
        """Switch to another item type (the selection is cleared, after confirmation)."""
        if item_type == self.item_type:
            return

        if self.selected:
            answer = QMessageBox.question(
                self,
                "Clear selected items?",
                f"Switching to {item_type.lower()} will clear your {self.item_type.lower()} selection. Continue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                # Put the dropdown back without triggering this method again.
                self.type_combo.blockSignals(True)
                self.type_combo.setCurrentText(self.item_type)
                self.type_combo.blockSignals(False)
                return

        self.selected.clear()
        self.item_type = item_type
        self.output_edit.setText(self.output_dirs[item_type])
        self._refresh_selected()
        self._set_type_content()

    def _clear_layout(self, layout):
        """Delete everything in a layout, including nested layouts."""
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()

            if widget:
                widget.deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _set_type_content(self):
        """Rebuild the options and filters for the current item type."""
        self._clear_layout(self.filter_layout)
        self._clear_layout(self.options_layout)

        if self.item_type == "Cards":
            self._build_card_options()
            self._build_card_filters()
        elif self.item_type == "Sigils":
            self._build_item_options()
            self._build_item_filters(self.sigils)
        else:
            self._build_item_options()
            self._build_item_filters(self.traits)

        self.filter_layout.addStretch()

        # Re-attach the filters once Qt has processed the deletions, so the
        # scroll area recomputes its size.
        QTimer.singleShot(0, self._refresh_filter_scroll)
        self._refresh_results()

    def _refresh_filter_scroll(self):
        """Re-attach the filters to their scroll area so it resizes to them."""
        self.filter_scroll.takeWidget()
        self.filter_scroll.setWidget(self.filter_content)

    # =========================================================================
    # Export options
    # =========================================================================

    def _build_card_options(self):
        """Build the card options: sort into Temple/Tier folders, and the allowed sigil layouts."""
        self.sorted_option = QCheckBox("Sort into Temple/Tier folders")
        self.sorted_option.setChecked(True)
        self.sorted_option.setToolTip("Place exported cards in subfolders named after their temple and tier.")
        self.options_layout.addWidget(self.sorted_option)

        # Sigil layouts, tried in this order until the sigils fit.
        # Remembered between sessions and used by every card the GUI renders (not config.json).
        layouts_label = QLabel("Sigil layouts (tried in order):")
        layouts_label.setToolTip("Which sigil layouts cards may use. Each is tried in order until the sigils and traits fit.")
        self.options_layout.addWidget(layouts_label)

        formatting = load_card_formatting()
        self.layout_checks = {}
        for key, (label, tooltip) in SIGIL_LAYOUT_OPTIONS.items():
            check = QCheckBox(label)
            check.setToolTip(tooltip)
            check.setChecked(formatting[key])
            check.toggled.connect(self._card_formatting_changed)
            self.options_layout.addWidget(check)
            self.layout_checks[key] = check

        self.options_layout.addStretch()

    def _card_formatting(self):
        """Return {layout key: bool}: the sigil layouts ticked in the card options."""
        formatting = {}
        for key, check in self.layout_checks.items():
            formatting[key] = check.isChecked()
        return formatting

    def _card_formatting_changed(self, *_):
        """Remember the sigil layouts straight away, and refresh previews."""
        save_card_formatting(self._card_formatting())
        self._preview_options_changed()

    def _build_item_options(self):
        """Build the sigil and trait options: export color, and for sigils, the formats to export."""
        self.export_color = (0, 0, 0)
        self.color_button = ColorPickerButton(self.export_color, "Color")
        self.color_button.setToolTip("Choose the color applied to exported sigils or traits.")
        self.color_button.colorPicked.connect(self._set_export_color)
        self.options_layout.addWidget(self.color_button)

        # One checkbox per sigil format (see paths.SIGIL_EXPORT_FOLDERS). Standard is on by default.
        self.format_checks = {}
        if self.item_type == "Sigils":
            for label in SIGIL_EXPORT_FOLDERS:
                check = QCheckBox(label)
                check.setToolTip(f"Include the {label.lower()} sigil variant in the export.")
                check.setChecked(label == "Standard")
                check.toggled.connect(self._preview_options_changed)
                self.options_layout.addWidget(check)
                self.format_checks[label] = check
        else:
            traitline_note = QLabel("Traitline output is unavailable (assets are not installed).")
            traitline_note.setObjectName("mutedText")
            self.options_layout.addWidget(traitline_note)

        self.options_layout.addStretch()

    def _set_export_color(self, color):
        """Use a new export color (and refresh previews)."""
        self.export_color = color
        self._preview_options_changed()

    def _selected_formats(self):
        """Return the sigil formats ticked in the options."""
        return [name for name, check in self.format_checks.items() if check.isChecked()]

    def _preview_options(self):
        """Return the export options that change how previews look."""
        if self.item_type == "Sigils":
            return {"formats": self._selected_formats(), "color": self.export_color}

        if self.item_type == "Traits":
            return {"color": self.export_color}

        return {"formatting": self._card_formatting()}

    def _preview_options_changed(self, *_):
        """Re-render previews after an option changed."""
        self.result_model.set_preview_mode(self.preview_button.isChecked(), self._preview_options())
        self._update_result_columns()

    def _toggle_preview(self, enabled):
        """Switch the grid between raw thumbnails and rendered previews."""
        self.preview_button.setText("Show raw assets" if enabled else "See preview")
        self.preview_error_label.clear()
        self.preview_error_label.hide()
        self._preview_options_changed()

    def _preview_failed(self, item_name, error, details):
        """Show that a preview couldn't be rendered (full traceback in the tooltip)."""
        self.preview_error_label.setText(f"Could not preview {item_name}.\n{error}")
        self.preview_error_label.setToolTip(details)
        self.preview_error_label.show()

    # =========================================================================
    # Building filters
    # =========================================================================

    def _filter_box(self, title):
        """Add a titled group to the filter column and return its layout."""
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        heading = QLabel(title)
        heading.setObjectName("filterSectionTitle")
        layout.addWidget(heading)

        self.filter_layout.addWidget(box)
        return layout

    def _labeled_filter(self, label, field, layout):
        """Add a label and its field to layout, both with the field's tooltip."""
        tooltip = field.toolTip() or f"Filter available items by {label.lower()}."

        label_widget = QLabel(label)
        label_widget.setToolTip(tooltip)
        set_widget_tooltip(field, tooltip)

        layout.addWidget(label_widget)
        layout.addWidget(field)

    def _autocomplete(self, values, placeholder):
        """Create a text filter offering values, refreshing results when edited."""
        field = make_autocomplete(values, placeholder)
        field.currentTextChanged.connect(self._schedule_results_refresh)
        return field

    def _list_filter(self, label, choices, placeholder, tooltip, all_tooltip, only_tooltip, option_tooltips=None):
        """Create a ListFilter that refreshes results when edited."""
        list_filter = ListFilter(label, choices, placeholder, tooltip, all_tooltip, only_tooltip, option_tooltips)
        list_filter.changed.connect(self._schedule_results_refresh)
        return list_filter

    def _build_card_filters(self):
        """Build every card filter group."""
        self._build_card_text_filters()
        self._build_cost_filters()
        self._build_stat_filters()
        self._build_card_list_filters()
        self._build_card_tag_filters()

    def _build_card_text_filters(self):
        """Build the "Card Data" filters: one search box per entry of CARD_TEXT_FILTERS."""
        layout = self._filter_box("Card Data")

        # {label: (cards.csv column, field)}
        self.text_filters = {}

        for label, column, tooltip in CARD_TEXT_FILTERS:
            values = [display_name(row.get(column, "")) for row in self.cards]
            field = self._autocomplete(values, label)
            field.setToolTip(tooltip)
            self._labeled_filter(label, field, layout)
            self.text_filters[label] = (column, field)

    def _build_cost_filters(self):
        """Build the "Cost" filters: one checkbox per entry of registry.COST_FILTERS, plus All / Only."""
        layout = self._filter_box("Cost")

        # {cost token: checkbox}, laid out on two columns.
        self.cost_checks = {}
        grid = QGridLayout()
        for index, (label, token) in enumerate(COST_FILTERS):
            check = QCheckBox(label)
            check.setToolTip(f"Include cards that cost {label.lower()}.")
            check.toggled.connect(self._schedule_results_refresh)
            self.cost_checks[token] = check
            grid.addWidget(check, index // 2, index % 2)
        layout.addLayout(grid)

        self.cost_all = QCheckBox("All")
        self.cost_all.setToolTip("Require cards to have all selected costs.")
        self.cost_all.toggled.connect(self._schedule_results_refresh)
        layout.addWidget(self.cost_all)

        self.cost_only = QCheckBox("Only")
        self.cost_only.setToolTip("Require cards to have no costs besides the selected costs.")
        self.cost_only.toggled.connect(self._schedule_results_refresh)
        layout.addWidget(self.cost_only)

    def _build_stat_filters(self):
        """Build the "Stats" filters: for each entry of STAT_FILTERS, a comparison and a "has stat sigil" box."""
        layout = self._filter_box("Stats")

        # {stat: (comparison dropdown, value box, "has sigil" checkbox)}
        self.stat_filters = {}

        for stat in STAT_FILTERS:
            comparison = NoWheelComboBox()
            comparison.addItems(STAT_OPERATORS)
            comparison.setToolTip(f"Comparison used to filter cards by {stat.lower()}.")
            comparison.currentTextChanged.connect(self._schedule_results_refresh)

            value = QLineEdit()
            value.setPlaceholderText("Value")
            value.setToolTip(f"Value compared with the card's {stat.lower()}. Leave blank to ignore.")
            value.textChanged.connect(self._schedule_results_refresh)

            row = QHBoxLayout()
            row.addWidget(QLabel(stat))
            row.addWidget(comparison)
            row.addWidget(value)
            layout.addLayout(row)

            has_sigil = QCheckBox(f"Has {stat.lower()} sigil")
            has_sigil.setToolTip(f"Show only cards with a sigil or trait tagged to replace {stat.lower()}.")
            has_sigil.toggled.connect(self._schedule_results_refresh)
            layout.addWidget(has_sigil)

            self.stat_filters[stat] = (comparison, value, has_sigil)

    def _build_card_list_filters(self):
        """Build one filter group per entry of CARD_LIST_FILTERS (sigils, traits, tribes, artists...)."""
        # {title: (cards.csv column, ListFilter)}
        self.list_filters = {}

        for title, column in CARD_LIST_FILTERS:
            layout = self._filter_box(title)
            name = title.lower()

            values = []
            for card in self.cards:
                values.extend(card_list_values(card, column))

            list_filter = self._list_filter(
                f"Select {name}",
                unique(values),
                f"Search {name}...",
                f"Filter cards by one or more {name}.",
                f"Require all selected {name}.",
                f"Require no other {name} besides the selected ones.",
            )
            layout.addWidget(list_filter)
            self.list_filters[title] = (column, list_filter)

    def _build_card_tag_filters(self):
        """Build the "Tags" filters: simple tags, then background, extra cells and symbols."""
        layout = self._filter_box("Tags")

        self.card_tag_filter = self._list_filter(
            "General tags",
            CARD_TAG_OPTIONS,
            "Search tags...",
            "Filter by known or custom tags. Background, symbols, and extra cells have separate filters below.",
            "Require cards to have every selected general tag.",
            "Require cards to have no other general tags besides the selected ones.",
            option_tooltips=CARD_TAG_TOOLTIPS,
        )
        layout.addWidget(self.card_tag_filter)

        # Background modifiers used by cards ("bloodless" for "bloodless_bg").
        backgrounds = []
        for card in self.cards:
            for tag in split_csv_list(card.get("Tags", "")):
                backgrounds.append(background_from_tag(tag))

        self.background_filter = self._autocomplete(backgrounds, "Background modifier")
        self.background_filter.setToolTip("Show cards whose background modifier contains this text.")
        self._labeled_filter("Background", self.background_filter, layout)

        self.extra_cells_filter = OptionalSpinBox()
        self.extra_cells_filter.setToolTip("Match this exact number of extra energy cells. Leave blank to ignore.")
        self.extra_cells_filter.valueChanged.connect(self._schedule_results_refresh)
        self._labeled_filter("Extra Cells", self.extra_cells_filter, layout)

        # Two symbol filters side by side: cards must use both (on either side).
        sigil_names = [display_name(row.get("Name", "")) for row in self.sigils]
        self.symbol_filters = []

        symbols = QWidget()
        symbol_layout = QHBoxLayout(symbols)
        symbol_layout.setContentsMargins(0, 0, 0, 0)

        for label in ("Symbol 1", "Symbol 2"):
            field = self._autocomplete(sigil_names, label)
            field.setToolTip("Filter by a sigil used as a symbol.")
            self.symbol_filters.append(field)

            column = QVBoxLayout()
            column.setContentsMargins(0, 0, 0, 0)
            self._labeled_filter(label, field, column)
            symbol_layout.addLayout(column, 1)

        layout.addWidget(symbols)

    def _build_item_filters(self, rows):
        """Build the sigil or trait filters: name, then tags."""
        item_name = self.item_type[:-1]  # "Sigils" -> "Sigil"
        plural = self.item_type.lower()

        layout = self._filter_box(f"{item_name} Data")
        names = [display_name(row.get("Name", "")) for row in rows]
        self.item_name_filter = self._autocomplete(names, f"Search {item_name.lower()} name...")
        self.item_name_filter.setToolTip(f"Show {plural} whose names contain this text.")
        self._labeled_filter(f"{item_name} Name", self.item_name_filter, layout)

        layout = self._filter_box("Tags")
        self.item_tag_filter = self._list_filter(
            "Select tags",
            SIGIL_TRAIT_TAG_OPTIONS,
            "Search tags...",
            f"Filter {plural} by known or custom tags.",
            f"Require {plural} to have every selected tag.",
            f"Require {plural} to have no other tags besides the selected ones.",
            option_tooltips=SIGIL_TRAIT_TAG_TOOLTIPS,
        )
        layout.addWidget(self.item_tag_filter)

    # =========================================================================
    # Filtering
    # =========================================================================

    def _filtered_rows(self):
        """Return the rows of the current item type that pass every filter."""
        if self.item_type == "Cards":
            return [row for row in self.cards if self._card_matches(row)]

        source = self.sigils if self.item_type == "Sigils" else self.traits
        return [row for row in source if self._item_matches(row)]

    def _item_matches(self, row):
        """Return whether a sigil or trait passes the name and tag filters."""
        name_filter = self.item_name_filter.currentText().strip().casefold()
        if name_filter and name_filter not in display_name(row.get("Name", "")).casefold():
            return False

        return self.item_tag_filter.matches(split_csv_list(row.get("Tags", "")))

    def _card_matches(self, row):
        """Return whether a card passes every card filter."""
        card_tags = parse_card_tags(row.get("Tags", ""))

        return (
            self._card_matches_text(row)
            and self._card_matches_cost(row)
            and self._card_matches_stats(row)
            and self._card_matches_lists(row)
            and self._card_matches_tags(card_tags)
        )

    def _card_matches_text(self, row):
        """Return whether the card's columns contain the text typed in each "Card Data" filter."""
        for column, field in self.text_filters.values():
            query = field.currentText().strip().casefold()
            if query not in display_name(row.get(column, "")).casefold():
                return False
        return True

    def _card_matches_cost(self, row):
        """Return whether the card's cost passes the cost checkboxes."""
        selected_costs = [token for token, check in self.cost_checks.items() if check.isChecked()]

        return matches_values(
            cost_tokens(row.get("Cost", "")),
            selected_costs,
            self.cost_all.isChecked(),
            self.cost_only.isChecked(),
        )

    def _card_matches_stats(self, row):
        """Return whether the card's stats pass their comparisons and "has stat sigil" boxes."""
        for stat, (comparison, value, has_sigil) in self.stat_filters.items():
            if not matches_stat(row.get(stat, ""), comparison.currentText(), value.text()):
                return False

            if has_sigil.isChecked() and not self._card_has_effect_tag(row, STAT_FILTERS[stat]):
                return False

        return True

    def _card_has_effect_tag(self, row, tag):
        """Return whether one of the card's sigils or traits has a tag."""
        effect_names = card_list_values(row, "Sigils") + card_list_values(row, "Traits")

        for name in effect_names:
            if tag in self.effect_tags_by_name.get(name.casefold(), set()):
                return True
        return False

    def _card_matches_lists(self, row):
        """Return whether the card passes every multi-value filter (sigils, traits, tribes, artists...)."""
        for column, list_filter in self.list_filters.values():
            if not list_filter.matches(card_list_values(row, column)):
                return False
        return True

    def _card_matches_tags(self, card_tags):
        """Return whether the card passes the tag, background, extra-cell and symbol filters."""
        if not self.card_tag_filter.matches(card_tags["general_tags"]):
            return False

        background = self.background_filter.currentText().strip().casefold()
        if background and background not in card_tags["background"].casefold():
            return False

        # The extra-cells box only filters once something was entered in it.
        if self.extra_cells_filter.lineEdit().text().strip():
            if card_tags["extra_cells"] != self.extra_cells_filter.value():
                return False

        requested = [field.currentText().strip().casefold() for field in self.symbol_filters]
        requested = [symbol for symbol in requested if symbol]
        available = [symbol.casefold() for symbol in card_tags["symbols"].values() if symbol]

        return self._symbols_match(requested, available)

    @staticmethod
    def _symbols_match(requested, available):
        """
        Return whether every requested symbol is found in a different card symbol.

        Matching is "contains": "death" matches a "Touch of Death" symbol.
        """
        if not requested:
            return True

        # Try every way of pairing requested symbols with distinct card symbols.
        for symbols in permutations(available, len(requested)):
            if all(wanted in symbol for wanted, symbol in zip(requested, symbols)):
                return True
        return False

    # =========================================================================
    # Results grid
    # =========================================================================

    def _schedule_results_refresh(self, *_):
        """Refresh the results shortly (edits in quick succession only refresh once)."""
        self._refresh_timer.start()

    def _refresh_results(self, *_):
        """Show the rows matching the filters."""
        if not hasattr(self, "result_model"):
            return

        rows = self._filtered_rows()
        self.visible_rows = rows
        self.result_count.setText(f"{len(rows)} items")

        self.result_model.set_rows(rows, self.item_type)
        self.result_model.set_selected_keys(self.selected)
        self.result_model.set_preview_mode(self.preview_button.isChecked(), self._preview_options())
        self._update_result_columns()

    def _preview_tile_image_size(self):
        """Return the image size of preview tiles for the current item type and format."""
        if self.item_type == "Traits":
            return TRAIT_PREVIEW_SIZE

        if self.item_type == "Sigils":
            formats = self._selected_formats()
            if formats and formats[0] == SIGIL_PATCH_FORMAT:
                return PATCH_PREVIEW_SIZE
            if not formats or formats[0] in WIDE_SIGIL_PREVIEW_FORMATS:
                return SIGIL_PREVIEW_SIZE

        return CARD_PREVIEW_SIZE

    def _update_result_columns(self):
        """Size the tiles so they fill the grid's width exactly."""
        if not hasattr(self, "results") or not hasattr(self, "results_delegate"):
            return

        # Width available for tiles, always leaving room for a scrollbar.
        scrollbar = self.results.verticalScrollBar()
        available_width = self.results.viewport().width()
        if scrollbar.isVisible():
            available_width += scrollbar.width()
        available_width = max(available_width - scrollbar.sizeHint().width(), 1)

        large_preview = self.preview_button.isChecked()
        if large_preview:
            preview_size = self._preview_tile_image_size()
            self.results_delegate.preview_icon_size = preview_size
            minimum_tile_width = preview_size.width() + 8
        else:
            minimum_tile_width = MINIMUM_TILE_WIDTH

        # As many columns as fit, then stretch the tiles to share the leftover space.
        columns = max(1, available_width // minimum_tile_width)
        tile_width = max(minimum_tile_width, available_width // columns)
        row_count = (len(self.visible_rows) + columns - 1) // columns

        # Tile height: the image, plus room for the name under it.
        if large_preview:
            text_height = 60 if self.item_type == "Cards" else 52
            tile_height = self.results_delegate.preview_icon_size.height() + text_height
        else:
            tile_height = 150 if row_count == 1 else 130

        tile_size = QSize(tile_width, tile_height)
        self.results_delegate.tile_size = tile_size
        self.results.setGridSize(tile_size)
        self.result_column_count = columns
        self.results.setMinimumHeight(tile_height)
        self.results.doItemsLayout()

    # =========================================================================
    # Selection
    # =========================================================================

    def _result_item_pressed(self, row_index):
        """Toggle a tile, and apply the same choice to the other tiles dragged over."""
        if not 0 <= row_index < len(self.visible_rows):
            return

        row = self.visible_rows[row_index]
        key = id(row)

        self._drag_selecting = True
        self._drag_selection_value = key not in self.selected
        self._set_item_selected(key, row, self._drag_selection_value)

    def _result_item_hovered(self, row_index):
        """Apply the drag's select/deselect choice to a tile the mouse moves over."""
        if not self._drag_selecting or not 0 <= row_index < len(self.visible_rows):
            return

        row = self.visible_rows[row_index]
        self._set_item_selected(id(row), row, self._drag_selection_value)

    def _finish_result_drag_selection(self):
        self._drag_selecting = False

    def _update_selected_count(self):
        self.selected_count.setText(f"{len(self.selected)} selected")

    def _set_item_selected(self, key, row, selected):
        """Add an item to the selection, or remove it."""
        if selected:
            self.selected[key] = row
            if key not in self.selected_list_items:
                self._add_selected_item(key, row)
        else:
            self.selected.pop(key, None)
            self._remove_selected_item(key)

        self.result_model.set_selected(key, selected)
        self._update_selected_count()

    def _add_selected_item(self, key, row):
        """Add an entry to the "Selected items" list."""
        name = display_name(row.get("Card Name", row.get("Name", "")))
        if self.item_type == "Cards":
            name = f"{name} ({row.get('Temple', '')} / {row.get('Tier', '')})"

        item = QListWidgetItem(name)
        item.setData(Qt.UserRole, key)
        self.selected_list.addItem(item)
        self.selected_list_items[key] = item

    def _remove_selected_item(self, key):
        """Remove an entry from the "Selected items" list."""
        item = self.selected_list_items.pop(key, None)
        if item:
            self.selected_list.takeItem(self.selected_list.row(item))

    def _refresh_selected(self):
        """Rebuild the "Selected items" list from self.selected."""
        self.selected_list.clear()
        self.selected_list_items.clear()

        for key, row in self.selected.items():
            self._add_selected_item(key, row)

        self._update_selected_count()

    def _remove_selected(self):
        """Remove the entries highlighted in the "Selected items" list."""
        for item in self.selected_list.selectedItems():
            key = item.data(Qt.UserRole)
            row = self.selected.pop(key, None)

            if row is not None:
                self._remove_selected_item(key)
                self.result_model.set_selected(key, False)

        self._update_selected_count()

    def _select_all_visible(self):
        """Select every item matching the filters."""
        for row in self.visible_rows:
            key = id(row)
            if key not in self.selected:
                self.selected[key] = row
                self._add_selected_item(key, row)

        self.result_model.set_selected_keys(self.selected)
        self._update_selected_count()

    def _deselect_all_visible(self):
        """Deselect every item matching the filters."""
        for row in self.visible_rows:
            key = id(row)
            self.selected.pop(key, None)
            self._remove_selected_item(key)

        self.result_model.set_selected_keys(self.selected)
        self._update_selected_count()

    # =========================================================================
    # Exporting
    # =========================================================================

    def _choose_output(self):
        """Pick the output folder of the current item type (remembered for next time)."""
        folder = QFileDialog.getExistingDirectory(self, "Choose export folder", self.output_edit.text())
        if not folder:
            return

        self.output_edit.setText(folder)
        self.output_dirs[self.item_type] = folder
        self.settings.setValue(f"exportDirectories/{self.item_type}", folder)

    def _export_options(self):
        """Return the options of the export job, or None if they aren't valid."""
        if self.item_type == "Cards":
            formatting = self._card_formatting()

            layout_selected = False
            for allowed in formatting.values():
                if allowed:
                    layout_selected = True

            if not layout_selected:
                QMessageBox.warning(self, "No sigil layout selected", "Select at least one sigil layout.")
                return None

            return {
                "sorted": self.sorted_option.isChecked(),
                "all_card_rows": self.cards,
                "formatting": formatting,
            }

        if self.item_type == "Sigils":
            formats = self._selected_formats()
            if not formats:
                QMessageBox.warning(self, "No formats selected", "Select at least one sigil export format.")
                return None
            return {"formats": formats, "color": self.export_color}

        return {"color": self.export_color}

    def _set_export_controls_enabled(self, enabled):
        """Lock (or unlock) the controls that must not change during an export."""
        self.export_button.setEnabled(enabled)
        self.export_button.setText("Export" if enabled else "Exporting...")
        self.type_combo.setEnabled(enabled)
        self.output_browse_button.setEnabled(enabled)

    def _close_progress_dialog(self):
        """Close and delete the progress dialog, if one is open."""
        if self._progress_dialog is None:
            return

        self._progress_dialog.allow_close = True
        self._progress_dialog.close()
        self._progress_dialog.deleteLater()
        self._progress_dialog = None

    def _start_export(self):
        """Export every selected item in the background, with a progress dialog."""
        if not self.selected:
            QMessageBox.information(self, "Nothing selected", "Select at least one item to export.")
            return

        options = self._export_options()
        if options is None:
            return

        self._set_export_controls_enabled(False)

        rows = list(self.selected.values())
        self._progress_dialog = ExportProgressDialog(len(rows), self)
        self._progress_dialog.status.setText(f"Exporting {self.item_type.lower()}...")

        output_dir = Path(self.output_edit.text())
        self._active_output_dir = output_dir
        job = None

        try:
            job = ExportJob(rows, self.item_type, options, output_dir, self)
            job.progress.connect(self._update_export_progress)
            job.message.connect(self._show_export_message)
            job.finished.connect(self._export_finished)
            job.finished.connect(lambda *_args, target=job: self._forget_job(target))
            self._export_jobs.append(job)

            self._progress_dialog.show()
            job.start()

        except Exception as error:
            self._set_export_controls_enabled(True)
            self._forget_job(job)
            self._close_progress_dialog()
            show_error(self,
                "Could not start export",
                f"Could not start exporting {self.item_type.lower()} to {output_dir}.",
            error)

    def _forget_job(self, job):
        """Stop tracking a finished (or failed) export job."""
        if job in self._export_jobs:
            self._export_jobs.remove(job)

    def _update_export_progress(self, completed, total, item_name):
        """Move the progress bar after each exported item."""
        if self._progress_dialog is None:
            return

        self._progress_dialog.status.setText(f"Exporting {item_name}... ({completed} of {total})")
        self._progress_dialog.progress.setValue(completed)

    def _show_export_message(self, item_name, level, message):
        """Add a warning or error to the progress dialog."""
        if self._progress_dialog is not None:
            self._progress_dialog.add_message(item_name, level, message)

    def _export_finished(self, succeeded, failed, total, warnings, errors):
        """Close the progress dialog, summarize problems, and offer to open the folder."""
        if self._progress_dialog is not None:
            self._progress_dialog.progress.setValue(total)
        self._close_progress_dialog()
        self._set_export_controls_enabled(True)

        output_dir = str(self._active_output_dir)

        if errors:
            details = f"Errors:\n{errors}"
            if warnings:
                details = f"Warnings:\n{warnings}\n\n{details}"

            ExportSummaryDialog(
                "Export completed with errors",
                f"Exported {succeeded} of {total} items ({failed} failed).",
                details,
                self,
            ).exec()

        elif warnings:
            ExportSummaryDialog(
                "Export completed with warnings",
                f"Exported {succeeded} {self.item_type.lower()} with warnings to:\n{output_dir}",
                f"Warnings:\n{warnings}",
                self,
            ).exec()

        if not succeeded:
            return

        answer = QMessageBox.question(
            self,
            "Open export folder?",
            f"Exported {succeeded} {self.item_type.lower()} to:\n{output_dir}\n\nOpen this folder?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes and not open_folder(output_dir):
            logging.getLogger("pact").warning("Could not open export folder %s.", output_dir)
            QMessageBox.warning(self, "Could not open folder", f"Could not open the export folder:\n{output_dir}")

    def closeEvent(self, event):
        """Offer to wait for a running export before closing."""
        active_jobs = [job for job in self._export_jobs if job.is_running()]
        if not active_jobs:
            event.accept()
            return

        answer = QMessageBox.question(
            self,
            "Export in progress",
            "An export is still running. Wait for it to finish before closing?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            event.ignore()
            return

        for job in active_jobs:
            job.wait_for_done()
        event.accept()
