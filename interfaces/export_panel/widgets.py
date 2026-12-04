"""Widgets of the export panel: filters, the results grid, and the progress/summary dialogs."""

import logging
import traceback

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from model import ASSETS_DIR, GENERAL_ASSETS_DIR
from ..gui_helpers import NoWheelComboBox, NoWheelSpinBox, set_widget_tooltip
from ..paths import CARD_ART_PATH, SIGIL_ICONS_PATH
from ..sigil_trait_editor.data import normalize_sigil_name
from .data import display_name, matches_values

# Size of the images shown in result tiles.
CARD_THUMBNAIL_SIZE = QSize(104, 86)
ICON_THUMBNAIL_SIZE = QSize(54, 86)
CARD_PREVIEW_SIZE = QSize(176, 220)
SIGIL_PREVIEW_SIZE = QSize(176, 66)
TRAIT_PREVIEW_SIZE = QSize(176, 82)
PATCH_PREVIEW_SIZE = QSize(176, 168)

# Share of the card art cut off each side for thumbnails (keeps the subject).
ART_CROP_LEFT = 0.1
ART_CROP_RIGHT = 0.1
ART_CROP_TOP = 0.2
ART_CROP_BOTTOM = 0.4

# Background color behind each temple's art thumbnails, read once per temple.
_TEMPLE_BACKGROUND_COLORS = {}


# =======================================================================
# Thumbnails
# =======================================================================

def crop_card_art(art):
    """Return the central part of a card art pixmap, used for thumbnails."""
    left = round(art.width() * ART_CROP_LEFT)
    right = round(art.width() * ART_CROP_RIGHT)
    top = round(art.height() * ART_CROP_TOP)
    bottom = round(art.height() * ART_CROP_BOTTOM)

    return art.copy(left, top, art.width() - left - right, art.height() - top - bottom)


def _temple_background_color(temple):
    """Return the second color of a temple's colors.png palette (its art background)."""
    key = (temple or "").casefold()

    if key not in _TEMPLE_BACKGROUND_COLORS:
        palette_path = ASSETS_DIR / key / "colors.png"
        if not palette_path.is_file():
            palette_path = GENERAL_ASSETS_DIR / "colors.png"

        palette = QImage(str(palette_path))
        if palette.isNull() or palette.width() < 2:
            raise ValueError(f"Could not read the second temple palette color from {palette_path}.")

        _TEMPLE_BACKGROUND_COLORS[key] = palette.pixelColor(1, 0)

    return _TEMPLE_BACKGROUND_COLORS[key]


def _framed_card_pixmap(art, temple, size=CARD_THUMBNAIL_SIZE, use_temple_color=True):
    """
    Return art scaled into size, centered, with a black frame.

    With use_temple_color, transparent parts show the temple's art background color.
    """
    thumbnail = QPixmap(size)
    thumbnail.fill(Qt.transparent)

    # Leave a 2-pixel margin for the frame.
    available_size = size - QSize(4, 4)
    scaled_art = art.scaled(available_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    left = (thumbnail.width() - scaled_art.width()) // 2
    top = (thumbnail.height() - scaled_art.height()) // 2
    art_rect = QRect(left, top, scaled_art.width(), scaled_art.height())

    painter = QPainter(thumbnail)

    if use_temple_color:
        painter.fillRect(art_rect, _temple_background_color(temple))

    painter.drawPixmap(left, top, scaled_art)

    painter.setPen(QPen(QColor(Qt.black), 2))
    painter.drawRect(QRect(left, top, scaled_art.width() - 1, scaled_art.height() - 1))

    painter.end()
    return thumbnail


# =======================================================================
# Dialogs
# =======================================================================

class ExportProgressDialog(QDialog):
    """
    Progress bar shown during an export, with a live list of warnings and errors.

    The user can't close it until the export panel sets allow_close, once the export is done.
    """

    def __init__(self, total, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Exporting")
        self.setWindowModality(Qt.WindowModal)
        self.allow_close = False

        layout = QVBoxLayout(self)

        self.status = QLabel("Preparing export...")
        layout.addWidget(self.status)

        self.progress = QProgressBar()
        self.progress.setRange(0, total)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.messages = QPlainTextEdit()
        self.messages.setReadOnly(True)
        self.messages.setPlaceholderText("Warnings and errors will appear here.")
        self.messages.setMaximumHeight(150)
        layout.addWidget(self.messages)

    def add_message(self, item_name, level, message):
        """Add the first line of a warning or error to the list."""
        first_line = message.splitlines()[0] if message else ""
        self.messages.appendPlainText(f"{level}: {item_name}: {first_line}")

    def closeEvent(self, event):
        """Refuse to close until the export is done."""
        if self.allow_close:
            event.accept()
        else:
            event.ignore()


class ExportSummaryDialog(QDialog):
    """Short summary of an export, with scrollable details below it."""

    def __init__(self, title, summary, details, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(560, 360)

        layout = QVBoxLayout(self)

        self.summary = QLabel(summary)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.details.setPlainText(details)
        layout.addWidget(self.details, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


# =======================================================================
# Filter inputs
# =======================================================================

class OptionalSpinBox(NoWheelSpinBox):
    """
    Number box (0 or more) that starts out empty, meaning "don't filter".

    It counts as set once the user types in it or changes its value. Check
    lineEdit().text() to know whether it is empty.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        # True until the user enters a value.
        self._blank = True

        self.setRange(0, 2147483647)
        self.setKeyboardTracking(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

        self.lineEdit().textEdited.connect(self._mark_nonblank)
        self.valueChanged.connect(self._mark_nonblank)
        self.lineEdit().clear()

    def textFromValue(self, value):
        """Show the initial 0 as an empty box."""
        if value == 0 and self._blank:
            return ""
        return super().textFromValue(value)

    def _mark_nonblank(self, *_):
        self._blank = False

    def focusOutEvent(self, event):
        """Keep the box empty when leaving it without entering anything."""
        was_empty = not self.lineEdit().text()
        super().focusOutEvent(event)

        if was_empty and self._blank and self.value() == 0:
            self.lineEdit().clear()

    def stepBy(self, steps):
        """Don't step down from an empty box (it would show 0)."""
        if not self.lineEdit().text() and steps < 0:
            return
        super().stepBy(steps)


def make_autocomplete(values, placeholder):
    """Return an empty editable dropdown offering values, matching anywhere in the text."""
    choices = sorted({value.strip() for value in values if value and value.strip()}, key=str.casefold)

    field = NoWheelComboBox()
    field.setEditable(True)
    field.setInsertPolicy(QComboBox.NoInsert)
    field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    field.setMinimumContentsLength(6)
    field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    field.setPlaceholderText(placeholder)
    field.addItems(choices)

    # Start empty, so the placeholder shows.
    field.setCurrentIndex(-1)
    field.setCurrentText("")

    # Suggest values containing the typed text anywhere, ignoring case.
    completer = QCompleter(choices, field)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setFilterMode(Qt.MatchContains)
    field.setCompleter(completer)

    return field


class SelectedValues(QWidget):
    """
    Search box with "Add", and the values added so far shown as removable chips.

    self.selected lists the added values, in order.
    """

    changed = Signal()

    def __init__(self, choices, placeholder, option_tooltips=None, unknown_option_tooltip=""):
        super().__init__()
        self.selected = []
        self.unknown_option_tooltip = unknown_option_tooltip

        # Tooltips are looked up case-insensitively.
        self.option_tooltips = {}
        for key, value in (option_tooltips or {}).items():
            self.option_tooltips[key.casefold()] = value

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # [search] [Add]
        row = QHBoxLayout()
        self.search = self._build_search(choices, placeholder)
        row.addWidget(self.search, 1)

        add = QPushButton("Add")
        add.setToolTip("Add the entered value to the filter.")
        add.setFixedWidth(44)
        add.clicked.connect(self.add_value)
        row.addWidget(add)
        layout.addLayout(row)

        # Chips, in a small scrollable area.
        self.chips_widget = QWidget()
        self.chips_widget.setFixedHeight(58)
        self.chips = QGridLayout(self.chips_widget)
        self.chips.setContentsMargins(0, 0, 0, 0)
        self.chips.setAlignment(Qt.AlignLeft | Qt.AlignTop)

        chips_scroll = QScrollArea()
        chips_scroll.setWidgetResizable(True)
        chips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        chips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        chips_scroll.setFixedHeight(64)
        chips_scroll.setWidget(self.chips_widget)
        layout.addWidget(chips_scroll)

    def _build_search(self, choices, placeholder):
        """Create the search dropdown, with each known value's tooltip."""
        search = NoWheelComboBox()
        search.setEditable(True)
        search.setInsertPolicy(QComboBox.NoInsert)
        search.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        search.setMinimumContentsLength(6)
        search.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        search.setPlaceholderText(placeholder)
        search.setToolTip("Search for a value, then add it to the selected filter values.")
        search.addItems(choices)

        # Start empty, so the placeholder shows.
        search.setCurrentIndex(-1)
        search.setCurrentText("")

        # Suggest values containing the typed text anywhere, ignoring case.
        completer = QCompleter(choices, search)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)

        # Tooltips both in the dropdown and in the completer's popup.
        for index, choice in enumerate(choices):
            tooltip = self.option_tooltips.get(choice.casefold())
            if not tooltip:
                continue
            search.setItemData(index, tooltip, Qt.ToolTipRole)
            completer.model().setData(completer.model().index(index, 0), tooltip, Qt.ToolTipRole)

        search.setCompleter(completer)
        search.lineEdit().returnPressed.connect(self.add_value)
        return search

    def add_value(self):
        """Add the typed value (if new) and empty the search box."""
        value = self.search.currentText().strip()
        already_selected = value.casefold() in {item.casefold() for item in self.selected}

        if value and not already_selected:
            self.selected.append(value)
            self._refresh_chips()
            self.changed.emit()

        self.search.setCurrentText("")

    def remove_value(self, value):
        """Remove one value (its chip was clicked)."""
        self.selected = [item for item in self.selected if item != value]
        self._refresh_chips()
        self.changed.emit()

    def _refresh_chips(self):
        """Rebuild one chip button per selected value."""
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for index, value in enumerate(self.selected):
            chip = QPushButton(f"{value} [x]")

            tooltip = self.option_tooltips.get(value.casefold(), self.unknown_option_tooltip)
            if tooltip:
                chip.setToolTip(f"{tooltip}\nClick to remove this filter value.")
            else:
                chip.setToolTip(f"Remove {value}")

            chip.setMaximumWidth(150)
            chip.clicked.connect(lambda checked=False, item=value: self.remove_value(item))
            self.chips.addWidget(chip, index, 0)


class ListFilter(QWidget):
    """
    Multi-value filter: a label, a SelectedValues picker, and "All" / "Only" checkboxes.

    Call matches(values) with a row's values to know whether it passes.
    """

    changed = Signal()

    def __init__(
            self,
            label,
            choices,
            placeholder,
            tooltip,
            all_tooltip,
            only_tooltip,
            option_tooltips=None,
        ):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        self.selector = SelectedValues(choices, placeholder, option_tooltips=option_tooltips)
        self.selector.setToolTip(tooltip)
        set_widget_tooltip(self.selector, tooltip)
        self.selector.changed.connect(self.changed)

        label_widget = QLabel(label)
        label_widget.setToolTip(tooltip)
        layout.addWidget(label_widget)
        layout.addWidget(self.selector)

        # "All": every selected value is required. "Only": no other value is allowed.
        self.all_check = QCheckBox("All")
        self.all_check.setToolTip(all_tooltip)
        self.all_check.toggled.connect(self.changed)
        layout.addWidget(self.all_check)

        self.only_check = QCheckBox("Only")
        self.only_check.setToolTip(only_tooltip)
        self.only_check.toggled.connect(self.changed)
        layout.addWidget(self.only_check)

    def matches(self, values):
        """Return whether a row with these values passes the filter."""
        return matches_values(
            values,
            self.selector.selected,
            self.all_check.isChecked(),
            self.only_check.isChecked(),
        )


class DragSelectListWidget(QListWidget):
    """List where dragging over entries selects (or deselects) all of them."""

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())

        if event.button() == Qt.LeftButton and item:
            # The first entry decides whether the drag selects or deselects.
            self._paint_selection = not item.isSelected()
            item.setSelected(self._paint_selection)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and hasattr(self, "_paint_selection"):
            item = self.itemAt(event.position().toPoint())
            if item:
                item.setSelected(self._paint_selection)
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and hasattr(self, "_paint_selection"):
            del self._paint_selection
            event.accept()
            return

        super().mouseReleaseEvent(event)


# =======================================================================
# Results grid
# =======================================================================

class ExportResultsModel(QAbstractListModel):
    """
    Model of the filtered items shown in the results grid, with their thumbnails.

    Thumbnails are created the first time each tile is painted, then cached.
    Rows are identified by their Python id (the same key the panel uses).
    """

    # Emitted when a rendered preview fails: (item name, short error, traceback).
    previewFailed = Signal(str, str, str)

    # Extra data roles read by the tile painter.
    ITEM_KEY_ROLE = Qt.UserRole + 1
    SELECTED_ROLE = Qt.UserRole + 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.selected_keys = set()
        self.icons = {}
        self.row_indexes = {}
        self.item_type = "Cards"

        # In preview mode, thumbnails are full renders instead of raw art/icons.
        self.preview_mode = False
        self.preview_options = {}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        """Return what Qt asks for about one tile (text, image, tooltip...)."""
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None

        row = self.rows[index.row()]
        key = id(row)
        name = display_name(row.get("Card Name", row.get("Name", "")))

        if role == Qt.DisplayRole:
            return name

        if role == Qt.DecorationRole:
            return self._icon_for_row(row, key)

        if role == Qt.ToolTipRole:
            return self._tooltip_for_row(row, name)

        if role == self.ITEM_KEY_ROLE:
            return key

        if role == self.SELECTED_ROLE:
            return key in self.selected_keys

        return None

    def _tooltip_for_row(self, row, name):
        """Return the hover text of one tile."""
        details = [name]

        if self.item_type == "Cards":
            details.append(f"Temple: {row.get('Temple', '')}")
            details.append(f"Tier: {row.get('Tier', '')}")

        details.append("Click or drag across items to add or remove them from the selection.")

        if self.preview_mode:
            details.append("The thumbnail is a rendered export preview.")

        return "\n".join(details)

    def set_rows(self, rows, item_type):
        """Show a new list of items."""
        # Cached thumbnails belong to the previous item type.
        if self.item_type != item_type:
            self.icons.clear()

        self.beginResetModel()
        self.rows = rows
        self.item_type = item_type
        self.row_indexes = {id(row): index for index, row in enumerate(rows)}
        self.endResetModel()

    def _emit_all_changed(self, role):
        """Tell the grid that one kind of data changed for every tile."""
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0), [role])

    def set_preview_mode(self, enabled, options=None):
        """Switch between raw thumbnails and rendered previews (with these export options)."""
        options = dict(options or {})
        if self.preview_mode == enabled and self.preview_options == options:
            return

        self.preview_mode = enabled
        self.preview_options = options
        self.icons.clear()
        self._emit_all_changed(Qt.DecorationRole)

    def set_selected(self, key, selected):
        """Mark one item as selected or not."""
        if selected:
            self.selected_keys.add(key)
        else:
            self.selected_keys.discard(key)

        row_index = self.row_indexes.get(key)
        if row_index is not None:
            model_index = self.index(row_index, 0)
            self.dataChanged.emit(model_index, model_index, [self.SELECTED_ROLE])

    def set_selected_keys(self, keys):
        """Replace the whole selection."""
        self.selected_keys = set(keys)
        self._emit_all_changed(self.SELECTED_ROLE)

    def _icon_for_row(self, row, key):
        """Return one tile's thumbnail, creating and caching it the first time."""
        if key not in self.icons:
            if self.preview_mode:
                self.icons[key] = self._render_preview_icon(row)
            else:
                self.icons[key] = self._raw_icon(row)

        return self.icons[key]

    def _render_preview_icon(self, row):
        """Return a rendered export preview, or an empty icon if rendering fails."""
        try:
            # Imported on first use, so this widgets module doesn't depend on the export service.
            from .service import render_export_preview

            image = render_export_preview(row, self.item_type, self.preview_options)
            pixmap = QPixmap.fromImage(ImageQt(image.convert("RGBA")))

            if self.item_type == "Cards":
                pixmap = _framed_card_pixmap(pixmap, row.get("Temple", ""), CARD_PREVIEW_SIZE, use_temple_color=False)

            return QIcon(pixmap)

        except Exception as error:
            item_name = row.get("Card Name", row.get("Name", "Item"))
            context = f"Could not render {self.item_type.lower()} preview for {item_name!r}"
            details = "".join(traceback.format_exception(type(error), error, error.__traceback__)).strip()

            logging.getLogger("pact").error("%s: %s", context, error, exc_info=(type(error), error, error.__traceback__))
            self.previewFailed.emit(item_name, f"{type(error).__name__}: {error}", details)
            return QIcon()

    def _raw_icon(self, row):
        """Return the card's cropped art or the sigil's icon (empty for traits or missing files)."""
        if self.item_type == "Cards":
            art_path = CARD_ART_PATH / (row.get("Art File") or "")
            if art_path.is_file():
                art = crop_card_art(QPixmap(str(art_path)))
                return QIcon(_framed_card_pixmap(art, row.get("Temple", "")))

        elif self.item_type == "Sigils":
            icon_path = SIGIL_ICONS_PATH / f"{normalize_sigil_name(row.get('Name', ''))}.png"
            if icon_path.is_file():
                return QIcon(QPixmap(str(icon_path)))

        return QIcon()


class ExportResultsDelegate(QStyledItemDelegate):
    """Paints each result tile (frame, image, name) directly, without a widget per tile."""

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model

        # Updated by the export panel when the grid is resized.
        self.tile_size = QSize(120, 130)
        self.preview_icon_size = CARD_PREVIEW_SIZE

    def sizeHint(self, option, index):
        return self.tile_size

    def paint(self, painter, option, index):
        rect = option.rect.adjusted(2, 2, -2, -2)
        selected = index.data(ExportResultsModel.SELECTED_ROLE)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        # Tile background: blue frame when selected.
        if selected:
            painter.setPen(QPen(QColor("#3978c5"), 2))
            painter.setBrush(QColor("#dce9fa"))
        else:
            painter.setPen(QPen(QColor("#dce2ec"), 1))
            painter.setBrush(QColor("#ffffff"))
        painter.drawRoundedRect(rect, 5, 5)

        # Image, centered at the top of the tile.
        if self.model.preview_mode:
            icon_size = self.preview_icon_size
        elif self.model.item_type == "Cards":
            icon_size = CARD_THUMBNAIL_SIZE
        else:
            icon_size = ICON_THUMBNAIL_SIZE

        icon_rect = QRect(
            rect.center().x() - icon_size.width() // 2,
            rect.top() + 6,
            icon_size.width(),
            icon_size.height(),
        )

        icon = index.data(Qt.DecorationRole)
        if not icon.isNull():
            icon.paint(painter, icon_rect, Qt.AlignCenter)

        # Name, under the image.
        text_rect = QRect(
            rect.left() + 5,
            icon_rect.bottom() + 4,
            rect.width() - 10,
            rect.bottom() - icon_rect.bottom() - 5,
        )
        painter.setPen(QColor("#202938"))
        painter.setFont(option.font)
        painter.drawText(text_rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, index.data(Qt.DisplayRole))

        painter.restore()


class ExportResultsView(QListView):
    """
    Grid of result tiles where clicking or dragging across tiles toggles them.

    Signals:
        itemPressed(row):       the mouse was pressed on a tile.
        itemHovered(row):       the mouse moved over a tile while pressed.
        selectionDragFinished:  the mouse was released.
        resized:                the grid changed size.
    """

    itemPressed = Signal(int)
    itemHovered = Signal(int)
    selectionDragFinished = Signal()
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        # Tiles laid out left to right, wrapping into rows.
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setSpacing(10)
        self.setUniformItemSizes(True)

        # Selection is handled by the export panel, not by Qt.
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setMouseTracking(True)

        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._drag_selecting = False

    def mousePressEvent(self, event):
        index = self.indexAt(event.position().toPoint())

        if event.button() == Qt.LeftButton and index.isValid():
            self._drag_selecting = True
            self.itemPressed.emit(index.row())
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_selecting and event.buttons() & Qt.LeftButton:
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                self.itemHovered.emit(index.row())
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_selecting:
            self._drag_selecting = False
            self.selectionDragFinished.emit()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    def paintEvent(self, event):
        """Paint the tiles, or a message when nothing matches the filters."""
        super().paintEvent(event)

        if self.model() and self.model().rowCount() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(QColor("#788397"))
            painter.drawText(self.viewport().rect(), Qt.AlignCenter, "No items match these filters.")
