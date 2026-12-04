"""
Template editor tab: edit config.json settings for any temple/tier/background layer, with a live preview.

The sections, settings, tooltips and preview samples shown here all come
from data.TEMPLATE_SECTIONS. This file only builds and runs the page.
"""

import copy
import csv
import json

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from model import DEFAULT_CONFIG, sigils
from ..error_handling import exception_details, log_exception, show_error
from ..gui_helpers import (
    PREVIEW_BACKGROUND_STYLE,
    ColorPickerButton,
    NoWheelComboBox,
    NoWheelSpinBox,
    UNSAVED_CANCEL,
    UNSAVED_SAVE,
    ask_unsaved_changes,
    create_card_preview,
    set_widget_tooltip,
)
from ..paths import CARDS_PATH, CONFIG_PATH, FONTS_PATH
from .data import (
    DEFAULT_LAYER,
    DEFAULT_SECTION,
    RICH_TEXT_COLORS_SECTION,
    TEMPLATE_DEFAULTS,
    TEMPLATE_SECTIONS,
    effective_config,
    is_coordinate,
    read_config,
    read_selector_values,
    setting_tooltip,
    target_layer,
    write_config,
)

PREVIEW_TOOLTIP = "Live sample card rendered with the active settings. It is not an exported card."

# Size of the preview image, in pixels.
PREVIEW_WIDTH = 320
PREVIEW_HEIGHT = 420

# How long to wait after the last edit before re-rendering the preview (milliseconds).
PREVIEW_DELAY_MS = 100

# Range accepted by number settings.
NUMBER_MINIMUM = -1_000_000
NUMBER_MAXIMUM = 1_000_000

# Palette entry types of a rich-text color.
RGB_ENTRY = "RGB color"
INDEX_ENTRY = "Color index"

# Names of the sample sigils and trait drawn on preview cards.
PREVIEW_SIGIL = "Template"
PREVIEW_INDICATOR_SIGIL = "TemplateIndicators"
PREVIEW_TRAIT = "TemplateTrait"

# Temple and tier used by the preview when the default layer is selected.
PREVIEW_FALLBACK_LAYER_NAME = "test"


def _is_rgb_triplet(value):
    """Return whether value is [r, g, b] with each channel an int from 0 to 255."""
    if not isinstance(value, list) or len(value) != 3:
        return False

    for channel in value:
        # bool is a subclass of int in Python, so True/False are excluded explicitly.
        if not isinstance(channel, int) or isinstance(channel, bool):
            return False
        if not 0 <= channel <= 255:
            return False

    return True


def _is_index_entry(value):
    """Return whether value is a palette index entry: {"index": n}."""
    return isinstance(value, dict) and set(value) == {"index"}


def _find_name(names, name):
    """Return the name in names equal to name ignoring case, or None."""
    for candidate in names:
        if candidate.casefold() == name.casefold():
            return candidate
    return None


class TemplateEditor(QWidget):
    """
    Tab for editing the settings of one config.json layer, with a live preview.

    State:
        _loaded_selection:   the (temple, tier, modifier) layer being edited.
        _loaded_values:      setting values when the layer was loaded (to detect changes).
        _effective_values:   every setting that applies to the layer, all layers merged.
        _field_controls:     {config key: control}, with an (x box, y box) tuple for coordinates.
        _text_colors:        rich-text colors being edited ({name: value}).
        _editing_color_key:  name of the color shown in the color editor (None if none).
    """

    def __init__(self):
        super().__init__()

        # True while controls are being filled, so they don't trigger previews.
        self._loading = False
        self._loading_color_editor = False

        self._loaded_selection = DEFAULT_LAYER
        self._loaded_values = {}
        self._effective_values = {}
        self._config_tree = {}

        # Settings controls and section navigation.
        self._field_controls = {}
        self._section_bodies = {}
        self._section_buttons = {}
        self._subsection_buttons = {}
        self._subsection_bodies = {}
        self._active_section = ""
        self._active_subsection = {}

        # Rich-text color editor.
        self._text_colors = {}
        self._loaded_text_colors = {}
        self._editing_color_key = None
        self._color_entries = []

        # Suggestions for the temple / tier / background selectors.
        try:
            self._temple_options, self._tier_options, self._modifier_options = read_selector_values(CARDS_PATH)
        except (OSError, csv.Error) as error:
            show_error(self,
                "Could not load template options",
                f"Could not read template selector values from {CARDS_PATH}.",
            error)
            self._temple_options, self._tier_options, self._modifier_options = [], [], []

        self._build_ui()
        self._load_selection(self._loaded_selection)

    # =========================================================================
    # Page layout
    # =========================================================================

    def _build_ui(self):
        """Lay out the page: layer selectors on top, settings | preview below."""
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.addWidget(self._build_header())

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_sections())
        splitter.addWidget(self._build_preview())
        splitter.setSizes([560, 500])
        root.addWidget(splitter, 1)

    def _build_header(self):
        """Build the temple, tier and background selectors and the Load button."""
        box = QGroupBox("Template configuration")
        layout = QHBoxLayout(box)

        self.temple_selector = self._make_selector("Temple", self._temple_options)
        self.temple_selector.setToolTip("Choose a temple layer. Leave blank to use the default layer.")
        layout.addWidget(self.temple_selector, 1)

        self.tier_selector = self._make_selector("Tier", self._tier_options)
        self.tier_selector.setToolTip("Choose a tier layer. Leave blank to use the default layer.")
        layout.addWidget(self.tier_selector, 1)

        self.modifier_selector = self._make_selector("Background modifier", self._modifier_options)
        self.modifier_selector.setToolTip("Choose a background-modifier layer. Leave blank to use the default layer.")
        layout.addWidget(self.modifier_selector, 1)

        load = QPushButton("Load")
        load.setToolTip("Load the effective settings for the selected temple, tier, and background modifier.")
        load.clicked.connect(self._load_requested)
        layout.addWidget(load)

        return box

    @staticmethod
    def _make_selector(placeholder, values):
        """Create an empty editable dropdown offering values."""
        selector = NoWheelComboBox()
        selector.setEditable(True)
        selector.setInsertPolicy(QComboBox.NoInsert)
        selector.setPlaceholderText(placeholder)
        selector.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        selector.addItems(values)

        # Start empty, so the placeholder shows.
        selector.setCurrentIndex(-1)
        return selector

    def _build_sections(self):
        """Build the scrollable list of section buttons, each with its collapsible body."""
        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 8, 0)

        title = QLabel("Template settings")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(4, 4, 4, 4)
        body_layout.setSpacing(6)

        for section_name, section in TEMPLATE_SECTIONS.items():
            # The section's button opens and closes its body.
            button = QPushButton(section_name)
            button.setCheckable(True)
            button.setChecked(False)
            button.setObjectName("templateSectionButton")
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.setToolTip(section.tooltip or "Open this group of template settings.")
            button.clicked.connect(lambda checked, name=section_name: self._toggle_section(name, checked))
            body_layout.addWidget(button)

            section_body = self._build_section_body(section_name, section)
            section_body.hide()
            body_layout.addWidget(section_body)

            self._section_buttons[section_name] = button
            self._section_bodies[section_name] = section_body

        body_layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        restore = QPushButton("Restore Default Settings")
        restore.setToolTip("Reset built-in defaults in the default layer, or remove overrides from the selected layer.")
        restore.clicked.connect(self._restore_defaults)
        outer.addWidget(restore)

        return container

    def _build_section_body(self, section_name, section):
        """Build the contents of one section: its settings, then its subsections."""
        section_body = QWidget()
        layout = QVBoxLayout(section_body)
        layout.setContentsMargins(10, 8, 10, 12)

        if section_name == RICH_TEXT_COLORS_SECTION:
            self._build_color_editor(layout)
            return section_body

        if section.settings:
            self._add_fields(layout, section.settings)

        if section.subsections:
            self._build_subsections(section_name, section.subsections, layout)

        return section_body

    def _build_subsections(self, section_name, subsections, parent_layout):
        """Build a row of subsection buttons, and one body per subsection (one shown at a time)."""
        subsection_names = list(subsections)

        self._subsection_buttons[section_name] = {}
        self._subsection_bodies[section_name] = {}
        self._active_subsection[section_name] = subsection_names[0]

        # Row of subsection buttons.
        navigation = QWidget()
        navigation_layout = QHBoxLayout(navigation)
        navigation_layout.setContentsMargins(0, 0, 0, 4)
        navigation_layout.setSpacing(4)

        for subsection_name, subsection in subsections.items():
            button = QPushButton(subsection_name)
            button.setCheckable(True)
            button.setObjectName("templateSubsectionButton")
            button.setToolTip(subsection.tooltip or f"Open {subsection_name.lower()} settings.")
            button.clicked.connect(
                lambda checked=False, section=section_name, name=subsection_name: self._open_subsection(section, name)
            )
            navigation_layout.addWidget(button)
            self._subsection_buttons[section_name][subsection_name] = button

        parent_layout.addWidget(navigation)

        # One body per subsection. Only the first one is visible to begin with.
        for subsection_name, subsection in subsections.items():
            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)

            if subsection.settings:
                self._add_fields(body_layout, subsection.settings)
            else:
                body_layout.addWidget(QLabel("No additional settings are available here."))

            body.setVisible(subsection_name == subsection_names[0])
            parent_layout.addWidget(body)
            self._subsection_bodies[section_name][subsection_name] = body

    def _add_fields(self, parent_layout, settings):
        """Add one labelled control per setting, chosen from the type of its default value."""
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(8)

        for key, default_value in settings.items():
            tooltip = setting_tooltip(key)

            if is_coordinate(default_value):
                field_widget, control = self._make_coordinate_control(key, default_value, tooltip)
            else:
                control = self._make_field_control(key, default_value)
                field_widget = control

            set_widget_tooltip(field_widget, tooltip)

            # "name_font_size" is labelled "Name Font Size".
            label = QLabel(key.replace("_", " ").title())
            label.setToolTip(tooltip)
            form.addRow(label, field_widget)

            self._field_controls[key] = control

        parent_layout.addLayout(form)

    # =========================================================================
    # Settings controls
    # =========================================================================

    def _make_field_control(self, key, default_value):
        """Create the control of one setting, based on its default value's type."""
        if isinstance(default_value, bool):
            control = QCheckBox()
            control.toggled.connect(self._field_changed)

        elif key == "font":
            # Fonts: every .ttf file of the fonts folder.
            control = NoWheelComboBox()
            control.setEditable(False)
            fonts = {path.stem for path in FONTS_PATH.iterdir() if path.is_file() and path.suffix.lower() == ".ttf"}
            control.addItems(sorted(fonts, key=str.casefold))
            control.setMaxVisibleItems(12)
            control.currentTextChanged.connect(self._field_changed)

        elif isinstance(default_value, int):
            control = self._make_number_control(key, default_value)

        else:
            control = QLineEdit()
            control.textChanged.connect(self._field_changed)

        control.setProperty("config-key", key)
        return control

    def _make_number_control(self, key, value):
        """Create a number box for one setting."""
        control = QSpinBox()
        control.setRange(NUMBER_MINIMUM, NUMBER_MAXIMUM)
        control.setValue(value)
        control.valueChanged.connect(self._field_changed)
        control.setProperty("config-key", key)
        return control

    def _make_coordinate_control(self, key, default_value, tooltip):
        """
        Create X and Y number boxes for an [x, y] setting.

        Returns (the widget holding both boxes, (x box, y box)).
        """
        field_widget = QWidget()
        layout = QHBoxLayout(field_widget)
        layout.setContentsMargins(0, 0, 0, 0)

        axis_controls = []
        for axis, value in zip(("X", "Y"), default_value):
            direction = "horizontal" if axis == "X" else "vertical"
            axis_tooltip = f"{tooltip} {axis} is the {direction} coordinate."

            axis_label = QLabel(axis)
            axis_label.setToolTip(axis_tooltip)
            layout.addWidget(axis_label)

            spin = self._make_number_control(key, value)
            spin.setToolTip(axis_tooltip)
            layout.addWidget(spin, 1)
            axis_controls.append(spin)

        return field_widget, tuple(axis_controls)

    @staticmethod
    def _set_control_value(control, value):
        """Show a setting's value in its control."""
        if isinstance(control, QCheckBox):
            control.setChecked(bool(value))

        elif isinstance(control, tuple):
            for axis_control, coordinate in zip(control, value):
                axis_control.setValue(coordinate)

        elif isinstance(control, QSpinBox):
            control.setValue(value)

        elif isinstance(control, QComboBox):
            control.setCurrentText(str(value))

        elif isinstance(value, list):
            control.setText(", ".join(str(part) for part in value))

        else:
            control.setText(str(value))

    def _values_from_controls(self):
        """
        Return {config key: value} read from every control.

        Raises ValueError if a text control holds a value of the wrong type.
        """
        values = {}

        for key, default_value in TEMPLATE_DEFAULTS.items():
            control = self._field_controls[key]

            if isinstance(control, tuple):
                values[key] = [axis.value() for axis in control]

            elif isinstance(control, QCheckBox):
                values[key] = control.isChecked()

            elif isinstance(control, QSpinBox):
                values[key] = control.value()

            elif isinstance(control, QComboBox):
                values[key] = control.currentText()

            # Text boxes holding numbers or lists must be converted (and checked).
            elif isinstance(default_value, int):
                try:
                    values[key] = int(control.text().strip())
                except ValueError as error:
                    raise ValueError(f"'{key}' must be an integer.") from error

            elif isinstance(default_value, list):
                try:
                    values[key] = [int(part.strip()) for part in control.text().split(",")]
                except ValueError as error:
                    raise ValueError(f"'{key}' must be a comma-separated list of integers.") from error

                if len(values[key]) != len(default_value):
                    raise ValueError(f"'{key}' must contain {len(default_value)} values.")

            else:
                values[key] = control.text()

        return values

    # =========================================================================
    # Rich-text color editor
    # =========================================================================
    # A named color is stored in text_colors as either one entry or a list of
    # entries, each being [r, g, b] or {"index": n} (a palette color).

    def _build_color_editor(self, parent_layout):
        """Build the color search, its name field, its palette entries and the add button."""
        # [search] [Create new] [Remove]
        search_row = QHBoxLayout()

        self.color_search = NoWheelComboBox()
        self.color_search.setEditable(True)
        self.color_search.setInsertPolicy(QComboBox.NoInsert)
        self.color_search.setPlaceholderText("Search colors")
        self.color_search.setToolTip("Search for a named rich-text color to edit.")
        self.color_search.activated.connect(self._select_color_from_search)
        self.color_search.lineEdit().returnPressed.connect(self._select_color_from_search_text)
        self.color_search.lineEdit().textEdited.connect(self._update_color_remove_button)
        search_row.addWidget(self.color_search, 1)

        create = QPushButton("Create new")
        create.setToolTip("Create a named rich-text color with an initial black RGB entry.")
        create.clicked.connect(self._create_color)
        search_row.addWidget(create)

        self.remove_color_button = QPushButton("Remove")
        self.remove_color_button.setToolTip("Delete the selected rich-text color.")
        self.remove_color_button.clicked.connect(self._remove_selected_color)
        self.remove_color_button.setEnabled(False)
        search_row.addWidget(self.remove_color_button)

        parent_layout.addLayout(search_row)

        # Name of the color being edited.
        form = QFormLayout()
        self.color_name = QLineEdit()
        self.color_name.setToolTip("Name used by rich-text color markup in card and item text.")
        self.color_name.textChanged.connect(self._color_editor_changed)
        form.addRow("Name", self.color_name)
        parent_layout.addLayout(form)

        # One row per palette entry.
        self.color_entries_layout = QVBoxLayout()
        self.color_entries_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addLayout(self.color_entries_layout)

        add_entry = QPushButton("Add palette color")
        add_entry.setToolTip("Add another RGB color or color-palette index to this named color.")
        add_entry.clicked.connect(lambda: self._add_color_entry())
        parent_layout.addWidget(add_entry)

    def _refresh_color_search(self, selected=""):
        """List every color name in the search dropdown, showing selected."""
        names = sorted(self._text_colors, key=str.casefold)

        self.color_search.blockSignals(True)
        self.color_search.clear()
        self.color_search.addItems(names)
        self.color_search.setCurrentIndex(-1)
        self.color_search.setEditText(selected)
        self.color_search.blockSignals(False)

    def _select_color_from_search(self, index):
        """Edit the color picked in the search dropdown."""
        name = self.color_search.itemText(index)
        self._load_color_editor(name)
        self._request_preview(immediate=True)
        self._update_color_remove_button()

    def _select_color_from_search_text(self):
        """Edit the color whose name was typed in the search box (Enter key)."""
        match = _find_name(self._text_colors, self.color_search.currentText().strip())
        if match is None:
            return

        self._load_color_editor(match)
        self._request_preview(immediate=True)
        self._update_color_remove_button()

    def _load_color_editor(self, name):
        """Show one color in the color editor."""
        entries = self._color_entries_from_value(name, self._text_colors[name])
        self._editing_color_key = name

        # Rebuilding the rows emits change signals: ignore them until done.
        self._loading_color_editor = True

        self.color_name.blockSignals(True)
        self.color_name.setText(name)
        self.color_name.blockSignals(False)

        self._clear_color_entries()
        for entry_type, value in entries:
            self._add_color_entry(entry_type, value)

        self._loading_color_editor = False

        self._refresh_color_search(name)
        self._update_color_entry_buttons()
        self._request_preview(immediate=True)
        self._update_color_remove_button()

    @staticmethod
    def _color_entries_from_value(name, value):
        """
        Return a color's palette entries as (entry type, value) pairs.

        Raises ValueError for values the color editor can't show.
        """
        # A single entry may be stored without the surrounding list.
        if _is_index_entry(value) or _is_rgb_triplet(value):
            entries = [value]
        elif isinstance(value, list) and value:
            entries = value
        else:
            raise ValueError(f"Text color '{name}' has an unsupported value.")

        parsed = []
        for entry in entries:
            if _is_index_entry(entry):
                index = entry["index"]
                is_valid_index = isinstance(index, int) and not isinstance(index, bool) and 1 <= index <= NUMBER_MAXIMUM
                if not is_valid_index:
                    raise ValueError(f"Text color '{name}' contains an invalid palette index.")
                parsed.append((INDEX_ENTRY, index))

            elif _is_rgb_triplet(entry):
                parsed.append((RGB_ENTRY, entry))

            else:
                raise ValueError(f"Text color '{name}' contains an unsupported palette entry.")

        return parsed

    def _clear_color_entries(self):
        """Remove every palette entry row."""
        while self.color_entries_layout.count():
            item = self.color_entries_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self._color_entries.clear()

    def _add_color_entry(self, entry_type=RGB_ENTRY, value=None):
        """
        Add one palette entry row: [type] then either [index] or [R][G][B][Pick], then [Remove].

        Each row is tracked as a dictionary of its controls in self._color_entries.
        """
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)

        type_selector = NoWheelComboBox()
        type_selector.addItems([RGB_ENTRY, INDEX_ENTRY])
        type_selector.setCurrentText(entry_type)
        type_selector.setToolTip("Choose an explicit RGB color or an index from the active temple palette.")
        layout.addWidget(type_selector)

        # Palette index (shown for "Color index" entries).
        index = NoWheelSpinBox()
        index.setRange(1, NUMBER_MAXIMUM)
        index.setToolTip("1-based index into the active color palette.")
        layout.addWidget(index)

        # R, G, B boxes and a color picker (shown for "RGB color" entries).
        rgb_widget, rgb_controls, picker = self._build_rgb_controls()
        layout.addWidget(rgb_widget, 1)

        remove = QPushButton("Remove")
        remove.setToolTip("Remove this color from the named palette.")
        remove.clicked.connect(lambda: self._remove_color_entry(row))
        layout.addWidget(remove)

        record = {
            "row": row,
            "type": type_selector,
            "index": index,
            "rgb_widget": rgb_widget,
            "rgb": rgb_controls,
            "picker": picker,
            "remove": remove,
        }
        self._color_entries.append(record)
        self.color_entries_layout.addWidget(row)

        # Show the saved value, or start a new entry as black / index 1.
        if isinstance(value, int):
            index.setValue(value)
        elif isinstance(value, list) and len(value) == 3:
            for control, channel in zip(rgb_controls, value):
                control.setValue(channel)
        else:
            index.setValue(1)
            for control in rgb_controls:
                control.setValue(0)

        # Connected only now, so filling the initial value above doesn't count as an edit.
        # Binding record as a default argument gives each lambda its own row.
        type_selector.currentTextChanged.connect(
            lambda selected, color_record=record: self._update_color_entry_type(color_record, selected)
        )
        index.valueChanged.connect(self._color_editor_changed)

        for control in rgb_controls:
            control.valueChanged.connect(lambda *_args, color_record=record: self._sync_color_picker(color_record))
            control.valueChanged.connect(self._color_editor_changed)

        picker.colorPicked.connect(lambda color, color_record=record: self._set_color_entry_rgb(color_record, color))
        picker.colorPreviewed.connect(lambda color, color_record=record: self._set_color_entry_rgb(color_record, color))

        self._update_color_entry_type(record, entry_type)
        self._sync_color_picker(record)
        self._update_color_entry_buttons()
        self._color_editor_changed()

    @staticmethod
    def _build_rgb_controls():
        """
        Build R, G and B number boxes and a color picker button.

        Returns (widget holding them, (red, green, blue) boxes, picker button).
        """
        rgb_widget = QWidget()
        rgb_layout = QHBoxLayout(rgb_widget)
        rgb_layout.setContentsMargins(0, 0, 0, 0)

        controls = []
        for label in ("R", "G", "B"):
            control = NoWheelSpinBox()
            control.setRange(0, 255)
            control.setToolTip("RGB channel value from 0 to 255.")
            control.setFixedWidth(72)
            controls.append(control)

            channel_label = QLabel(label)
            channel_label.setFixedWidth(14)

            channel = QWidget()
            channel_layout = QHBoxLayout(channel)
            channel_layout.setContentsMargins(0, 0, 0, 0)
            channel_layout.setSpacing(4)
            channel_layout.addWidget(channel_label)
            channel_layout.addWidget(control)
            rgb_layout.addWidget(channel)

        picker = ColorPickerButton((0, 0, 0), "Pick")
        rgb_layout.addWidget(picker)

        return rgb_widget, tuple(controls), picker

    def _sync_color_picker(self, record):
        """Update a row's picker swatch to match its R, G, B boxes."""
        record["picker"].set_color(tuple(control.value() for control in record["rgb"]))

    def _set_color_entry_rgb(self, record, color):
        """Copy a color chosen with the picker into a row's R, G, B boxes."""
        for control, channel in zip(record["rgb"], color):
            control.setValue(channel)

        self._sync_color_picker(record)
        self._color_editor_changed()

    def _update_color_entry_type(self, record, entry_type):
        """Show the index box or the RGB boxes of a row, depending on its type."""
        is_index = entry_type == INDEX_ENTRY
        record["index"].setVisible(is_index)
        record["rgb_widget"].setVisible(not is_index)
        self._color_editor_changed()

    def _remove_color_entry(self, row):
        """Remove one palette entry row."""
        record = next(record for record in self._color_entries if record["row"] is row)
        self._color_entries.remove(record)
        self.color_entries_layout.removeWidget(row)
        row.deleteLater()

        self._update_color_entry_buttons()
        self._color_editor_changed()

    def _update_color_entry_buttons(self):
        """Disable "Remove" when only one palette entry is left (a color needs at least one)."""
        can_remove = len(self._color_entries) > 1
        for record in self._color_entries:
            record["remove"].setEnabled(can_remove)

    def _update_color_remove_button(self, *args):
        """Enable the color's "Remove" button only when the search names an existing color."""
        name = self.color_search.currentText().strip()
        exists = _find_name(self._text_colors, name) is not None
        self.remove_color_button.setEnabled(exists)

    def _remove_selected_color(self):
        """Delete the color named in the search box, then edit another one."""
        match = _find_name(self._text_colors, self.color_search.currentText().strip())
        if match is None:
            return

        del self._text_colors[match]

        if self._text_colors:
            next_color = sorted(self._text_colors, key=str.casefold)[0]
            self._load_color_editor(next_color)
        else:
            # No color left: empty the editor.
            self._editing_color_key = None
            self._loading_color_editor = True
            self.color_name.clear()
            self._loading_color_editor = False

            self._clear_color_entries()
            self._refresh_color_search()
            self.remove_color_button.setEnabled(False)
            self._request_preview(immediate=True)

        self._field_changed()

    def _color_editor_value(self):
        """Return the edited color's entries, as stored in text_colors."""
        values = []
        for record in self._color_entries:
            if record["type"].currentText() == INDEX_ENTRY:
                values.append({"index": record["index"].value()})
            else:
                values.append([control.value() for control in record["rgb"]])
        return values

    def _color_editor_changed(self, *args):
        """Store the edited color (and its possibly new name) in self._text_colors."""
        if self._loading or self._loading_color_editor or self._editing_color_key is None:
            return

        name = self.color_name.text().strip()

        # Replace the old entry, in case the color was renamed.
        colors = copy.deepcopy(self._text_colors)
        colors.pop(self._editing_color_key, None)
        colors[name] = self._color_editor_value()

        self._text_colors = colors
        self._editing_color_key = name
        self._refresh_color_search(name)
        self._request_preview()

    def _create_color(self):
        """Ask for a new color name, then create it as a single black entry."""
        name, accepted = QInputDialog.getText(self, "Create rich text color", "Color name:")
        if not accepted:
            return

        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Invalid color name", "Color names cannot be empty.")
            return

        # Braces delimit rich-text markup, e.g. {color:red}.
        if "{" in name or "}" in name:
            QMessageBox.warning(self, "Invalid color name", "Color names cannot contain braces.")
            return

        if _find_name(self._text_colors, name) is not None:
            QMessageBox.warning(self, "Color already exists", f"A color named '{name}' already exists.")
            return

        self._text_colors[name] = [[0, 0, 0]]
        self._load_color_editor(name)
        self._field_changed()

    def _color_name_problem(self):
        """Return why the edited color's name can't be saved, or "" if it can."""
        if self._editing_color_key is None:
            return ""

        name = self.color_name.text().strip()
        if not name:
            return "Color names cannot be empty."

        if "{" in name or "}" in name:
            return "Color names cannot contain braces."

        for key in self._text_colors:
            if key != self._editing_color_key and key.casefold() == name.casefold():
                return f"A color named '{name}' already exists."

        return ""

    # =========================================================================
    # Preview
    # =========================================================================

    def _build_preview(self):
        """Build the preview image, its sample-line counts, and the Save button."""
        box = QGroupBox("Card preview")
        layout = QVBoxLayout(box)

        self.preview = QLabel("Load template values")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(PREVIEW_WIDTH, PREVIEW_HEIGHT)
        self.preview.setStyleSheet(PREVIEW_BACKGROUND_STYLE)
        self.preview.setToolTip(PREVIEW_TOOLTIP)
        layout.addWidget(self.preview, 1)

        # How many description lines the sample sigils and traits have.
        preview_lines = QHBoxLayout()
        self.preview_sigil_lines = self._make_preview_line_control("Sigil lines", preview_lines)
        self.preview_trait_lines = self._make_preview_line_control("Trait lines", preview_lines)
        layout.addLayout(preview_lines)

        save = QPushButton("Save")
        save.setToolTip("Save the current settings to the selected configuration layer.")
        save.clicked.connect(lambda: self._save())
        layout.addWidget(save)

        # Previews wait until edits pause (see _request_preview).
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._render_preview)

        return box

    def _make_preview_line_control(self, label, layout):
        """Add a labelled 1-8 number box to the preview options."""
        tooltip = f"Set how many sample {label.lower()} the preview card should display."

        line_label = QLabel(label)
        line_label.setToolTip(tooltip)
        layout.addWidget(line_label)

        control = QSpinBox()
        control.setRange(1, 8)
        control.setValue(1)
        set_widget_tooltip(control, tooltip)
        control.valueChanged.connect(self._request_preview)
        layout.addWidget(control, 1)

        return control

    def _field_changed(self, *args):
        """Schedule a preview after a setting or color was edited."""
        if self._loading:
            return
        self._request_preview()

    def _request_preview(self, *args, immediate=False):
        """Render the preview soon. Edits in quick succession only render once."""
        if hasattr(self, "_preview_timer"):
            self._preview_timer.start(0 if immediate else PREVIEW_DELAY_MS)

    def _render_preview(self):
        """Render the sample card with the current settings. On failure, show the error in the pane."""
        try:
            config = dict(self._effective_values)
            config.update(self._values_from_controls())
            config["text_colors"] = self._text_colors

            image = self._create_preview(config)
            pixmap = QPixmap.fromImage(ImageQt(image))
            scaled = pixmap.scaled(PREVIEW_WIDTH, PREVIEW_HEIGHT, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview.setPixmap(scaled)
            self.preview.setToolTip(PREVIEW_TOOLTIP)

        except Exception as error:
            section = self._active_section or DEFAULT_SECTION
            subsection = self._active_subsection.get(section, "")
            location = f"{section.lower()} / {subsection.lower()}" if subsection else section.lower()
            context = f"Could not render the {location} preview for configuration layer {self._loaded_selection}."

            # Short message in the pane, full traceback in its tooltip and error.log.
            summary = log_exception(context, error)
            self.preview.clear()
            self.preview.setText(f"Preview unavailable.\n{summary}")
            self.preview.setToolTip(exception_details(error))

    def _preview_card_values(self):
        """Return the sample card for the open section (see SettingsGroup.preview)."""
        values = {
            "card_name": "",
            "cost": "",
            "power": "",
            "health": "",
            "credit": "",
            "flavor_text": "",
            "tribes": "",
            "sigils": "",
            "traits": "",
            "tags": [],
        }

        section_name = self._active_section or DEFAULT_SECTION
        section = TEMPLATE_SECTIONS[section_name]
        values.update(copy.deepcopy(section.preview))

        # The open subsection's sample is applied on top of its section's.
        subsection_name = self._active_subsection.get(section_name, "")
        if subsection_name in section.subsections:
            values.update(copy.deepcopy(section.subsections[subsection_name].preview))

        # The color editor previews the color being edited.
        if section_name == RICH_TEXT_COLORS_SECTION and self._editing_color_key:
            color = self._editing_color_key
            values["flavor_text"] = "{color:" + color + "}Sample rich text color: " + color + "{/color}"

        # Show the selected background modifier.
        modifier = self._loaded_selection[2]
        if modifier != "default":
            values["tags"].append(f"{modifier}_bg")

        return values

    def _create_preview(self, config):
        """Render the sample card of the open section with config."""
        values = self._preview_card_values()
        temple, tier, _modifier = self._loaded_selection

        # Sample sigils and trait, with as many description lines as requested.
        sigil_description = r" \n".join(["Sample sigil line"] * self.preview_sigil_lines.value())
        trait_description = r" \n".join(["Sample trait line"] * self.preview_trait_lines.value())

        preview_sigils = {
            PREVIEW_SIGIL: sigils.Sigil(PREVIEW_SIGIL, sigil_description, ""),
            PREVIEW_INDICATOR_SIGIL: sigils.Sigil(
                PREVIEW_SIGIL, sigil_description, "power_sigil, health_sigil, conduit_sigil"
            ),
        }
        preview_trait = sigils.Sigil(PREVIEW_TRAIT, trait_description, "", is_trait=True)

        # The renderer looks sigils up by name in global tables: temporarily add
        # the samples, remembering anything they replace.
        replaced_sigils = {name: sigils.SIGILS.get(name) for name in preview_sigils}
        replaced_trait = sigils.TRAITS.get(PREVIEW_TRAIT)
        sigils.SIGILS.update(preview_sigils)
        sigils.TRAITS[PREVIEW_TRAIT] = preview_trait

        try:
            return create_card_preview(
                card_name=values["card_name"],
                temple=temple if temple != "default" else PREVIEW_FALLBACK_LAYER_NAME,
                tier=tier if tier != "default" else PREVIEW_FALLBACK_LAYER_NAME,
                cost=values["cost"],
                power=values["power"],
                health=values["health"],
                sigils=values["sigils"],
                traits=values["traits"],
                tribes=values["tribes"],
                flavor_text=values["flavor_text"],
                credit=values["credit"],
                tags=", ".join(values["tags"]),
                config=config,
            )

        finally:
            # Put the renderer's tables back as they were, even if rendering failed.
            for name, original in replaced_sigils.items():
                if original is None:
                    sigils.SIGILS.pop(name, None)
                else:
                    sigils.SIGILS[name] = original

            if replaced_trait is None:
                sigils.TRAITS.pop(PREVIEW_TRAIT, None)
            else:
                sigils.TRAITS[PREVIEW_TRAIT] = replaced_trait

    # =========================================================================
    # Sections
    # =========================================================================

    def _toggle_section(self, section_name, checked):
        """Open a section, or close it if it was the open one."""
        if not checked and self._active_section == section_name:
            for button in self._section_buttons.values():
                button.setChecked(False)
            for body in self._section_bodies.values():
                body.hide()
            return

        self._open_section(section_name)

    def _open_section(self, section_name):
        """Show one section (closing the others) and preview it."""
        for name, button in self._section_buttons.items():
            is_open = name == section_name
            button.setChecked(is_open)
            self._section_bodies[name].setVisible(is_open)

        self._active_section = section_name

        # Show the subsection that was last open in this section.
        if section_name in self._subsection_buttons:
            self._open_subsection(section_name, self._active_subsection[section_name], render=False)

        self._request_preview(immediate=True)

    def _open_subsection(self, section_name, subsection_name, render=True):
        """Show one subsection of a section (hiding the others), and preview it if render is True."""
        self._active_subsection[section_name] = subsection_name

        for name, button in self._subsection_buttons[section_name].items():
            is_open = name == subsection_name
            button.setChecked(is_open)
            self._subsection_bodies[section_name][name].setVisible(is_open)

        if render:
            self._request_preview(immediate=True)

    # =========================================================================
    # Loading a layer
    # =========================================================================

    def _selection_from_header(self):
        """
        Return the (temple, tier, modifier) layer chosen in the selectors.

        Blank selectors mean "default", and "bloodless_bg" is accepted for "bloodless".
        """
        temple = self.temple_selector.currentText().strip().lower()
        tier = self.tier_selector.currentText().strip().lower()
        modifier = self.modifier_selector.currentText().strip().lower()

        if modifier.endswith("_bg"):
            modifier = modifier[:-len("_bg")]

        return temple or "default", tier or "default", modifier or "default"

    def _load_requested(self):
        """Load the selected layer (the "Load" button), after confirming unsaved changes."""
        if self._has_unsaved_changes():
            answer = ask_unsaved_changes(self, "This template configuration has unsaved changes.")
            if answer == UNSAVED_CANCEL:
                return
            if answer == UNSAVED_SAVE and not self._save(notify=False):
                return

        self._load_selection(self._selection_from_header())

    def _load_selection(self, selection):
        """Show the settings that apply to one layer."""
        try:
            self._config_tree = read_config()
            self._effective_values = effective_config(self._config_tree, *selection)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            show_error(self,
                "Could not load template settings",
                f"Could not load the {selection} configuration layer from {CONFIG_PATH}.",
            error)
            return

        # Every setting: its value for this layer, or its built-in default if config.json lacks it.
        values = {}
        for key, default_value in TEMPLATE_DEFAULTS.items():
            values[key] = self._effective_values.get(key, default_value)

        self._loaded_selection = selection
        self._loaded_values = dict(values)

        # Fill every control without triggering a preview per control.
        self._loading = True
        for key, value in values.items():
            self._set_control_value(self._field_controls[key], value)

        if not self._load_text_colors(selection):
            self._loading = False
            return
        self._loading = False

        # Close every section, then open the default one.
        self._active_section = ""
        for name, button in self._section_buttons.items():
            button.setChecked(False)
            self._section_bodies[name].hide()

        self._open_section(DEFAULT_SECTION)
        self._request_preview()

    def _load_text_colors(self, selection):
        """Check and show the layer's rich-text colors. Returns False if they are invalid."""
        text_colors = self._effective_values.get("text_colors", {})

        try:
            if not isinstance(text_colors, dict):
                raise ValueError("'text_colors' must be an object.")

            for name, value in text_colors.items():
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("Text color names must be non-empty strings.")
                self._color_entries_from_value(name, value)

        except ValueError as error:
            show_error(self,
                "Could not load template settings",
                f"The {selection} configuration layer contains invalid rich-text colors.",
            error)
            return False

        self._text_colors = copy.deepcopy(text_colors)
        self._loaded_text_colors = copy.deepcopy(text_colors)

        if text_colors:
            first_color = sorted(text_colors, key=str.casefold)[0]
            self._load_color_editor(first_color)
        else:
            self._editing_color_key = None
            self.color_name.clear()
            self._clear_color_entries()
            self._refresh_color_search()

        return True

    def _has_unsaved_changes(self):
        """Return whether any setting or color differs from when the layer was loaded."""
        # A color name that can't be saved counts as an unsaved change.
        if self._color_name_problem():
            return True

        try:
            values = self._values_from_controls()
        except ValueError:
            return True

        return values != self._loaded_values or self._text_colors != self._loaded_text_colors

    # =========================================================================
    # Saving
    # =========================================================================

    def _save(self, notify=True):
        """
        Save the layer to config.json, and confirm it in a message if notify.

        The default layer stores every value. Other layers only store values
        that differ from what they would inherit, so they stay small overrides.

        Returns True on success.
        """
        selection = self._loaded_selection

        try:
            values = self._values_from_controls()

            problem = self._color_name_problem()
            if problem:
                raise ValueError(problem)

            # A renamed color must be stored under its new name before saving.
            color_name = self.color_name.text().strip()
            if self._editing_color_key is not None and color_name.casefold() != self._editing_color_key.casefold():
                self._color_editor_changed()

            values["text_colors"] = copy.deepcopy(self._text_colors)

            tree = read_config()
            target = target_layer(tree, selection, create=True)

            if selection == DEFAULT_LAYER:
                target.update(values)
            else:
                # What this layer would get from the layers below it.
                inherited = effective_config(tree, *selection, exclude_path=selection)
                self._store_overrides(target, values, inherited)

            write_config(tree)

        except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
            show_error(self,
                "Could not save template settings",
                f"Could not save template configuration layer {selection} to {CONFIG_PATH}.",
            error)
            return False

        self._load_selection(selection)
        if notify:
            QMessageBox.information(self, "Template saved", "Template settings were saved.")
        return True

    @staticmethod
    def _store_overrides(target, values, inherited):
        """
        Store in target only the values that differ from what is inherited.

        Values equal to the inherited ones are removed from target.
        """
        for key, value in values.items():
            if key == "text_colors":
                is_inherited = value == inherited.get(key, {})
            else:
                is_inherited = key in inherited and inherited[key] == value

            if is_inherited:
                target.pop(key, None)
            else:
                target[key] = value

    def _restore_defaults(self):
        """Reset the default layer to built-in values, or empty any other layer."""
        selection = self._loaded_selection
        is_default = selection == DEFAULT_LAYER

        if is_default:
            prompt = "Restore every template setting in the default configuration to its built-in value?"
        else:
            prompt = "Remove all values from this configuration layer?"

        answer = QMessageBox.warning(
            self,
            "Restore default settings",
            prompt,
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        try:
            tree = read_config()
            target = target_layer(tree, selection, create=is_default)

            if is_default:
                target.update(TEMPLATE_DEFAULTS)
                target["text_colors"] = copy.deepcopy(DEFAULT_CONFIG.get("text_colors", {}))
            else:
                target.clear()

            write_config(tree)

        except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
            show_error(self,
                "Could not restore template settings",
                f"Could not restore template configuration layer {selection} in {CONFIG_PATH}.",
            error)
            return

        self._load_selection(selection)
        QMessageBox.information(self, "Settings restored", "Template settings were restored.")
