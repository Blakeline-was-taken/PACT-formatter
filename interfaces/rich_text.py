"""
Text field with shortcuts for writing rich-text markup.

The renderer understands these tags (see "Rich Text Formatting" in the README):
    {color:Name}text{/color}   colors the enclosed text with a color from text_colors
    {sigil:Name}               inserts a sigil image
    {icon:Name}                inserts an icon image
    \\n                         starts a new line

RichTextLineEdit is a normal QLineEdit that adds a "{ }" button inside the
field, a "Rich text" section in its right-click menu, and keyboard shortcuts:
    Ctrl+Space      open the rich-text menu at the cursor
    Shift+Enter     insert a line break (\\n)
"""

import json
import re

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QVBoxLayout,
)

from .paths import CONFIG_PATH, GENERAL_ASSETS_PATH, SIGIL_ICONS_PATH

ICONS_PATH = GENERAL_ASSETS_PATH / "icons"

# Same pattern as model/text.py: anything between curly brackets is a tag.
MARKUP_PATTERN = re.compile(r"\{[^{}]*\}")
LINE_BREAK = "\\n"

RICH_TEXT_TOOLTIP = (
    "Rich text: click { } or press Ctrl+Space to add colors, sigils and icons. "
    "Shift+Enter adds a line break."
)


# =======================================================================
# Available values
# =======================================================================

def configured_text_colors(config_path=CONFIG_PATH):
    """
    Return every color name defined in text_colors, in any layer of config.json.

    The file is read each time so colors added in the template editor show up without restarting.
    Names are sorted, ignoring case.
    """
    try:
        with open(config_path, "r", encoding="utf-8") as config_file:
            config_tree = json.load(config_file)
    except (OSError, ValueError):
        return []

    names = {}

    def collect(node):
        if not isinstance(node, dict):
            return
        text_colors = node.get("text_colors")
        if isinstance(text_colors, dict):
            for name in text_colors:
                # Color names are case-insensitive: keep the first spelling found.
                names.setdefault(name.casefold(), name)
        for value in node.values():
            collect(value)

    collect(config_tree)
    return sorted(names.values(), key=str.casefold)


def image_names(folder):
    """
    Return the names usable in {sigil:...} or {icon:...} for a folder of PNGs.

    "_outline" images are the colorless variants picked by the renderer, so
    they are not listed separately.
    """
    if not folder.is_dir():
        return []
    names = [path.stem for path in folder.glob("*.png") if not path.stem.endswith("_outline")]
    return sorted(names, key=str.casefold)


# =======================================================================
# Image picker
# =======================================================================

class ImagePickerDialog(QDialog):
    """Searchable list of the images in a folder, with thumbnails."""

    def __init__(self, title, folder, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(360, 480)
        self.folder = folder

        layout = QVBoxLayout(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setIconSize(QSize(32, 32))
        self.list.setUniformItemSizes(True)
        self.list.itemDoubleClicked.connect(self.accept)
        layout.addWidget(self.list, 1)

        for name in image_names(folder):
            item = QListWidgetItem(QIcon(str(folder / f"{name}.png")), name)
            self.list.addItem(item)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # Enter in the search box picks the first visible match.
        self.search.returnPressed.connect(self.accept)
        self.search.setFocus()

    def _filter(self, text):
        """Hide items that don't contain the typed text, and select the first match."""
        needle = text.strip().casefold()
        first_visible = None
        for row in range(self.list.count()):
            item = self.list.item(row)
            hidden = needle not in item.text().casefold()
            item.setHidden(hidden)
            if not hidden and first_visible is None:
                first_visible = item
        self.list.setCurrentItem(first_visible)

    def selected_name(self):
        """Return the chosen image name, or "" if none is selected."""
        item = self.list.currentItem()
        if item is None or item.isHidden():
            return ""
        return item.text()

    @classmethod
    def pick(cls, title, folder, parent=None):
        """Open the dialog and return the chosen name, or "" if cancelled."""
        dialog = cls(title, folder, parent)
        if dialog.exec() != QDialog.Accepted:
            return ""
        return dialog.selected_name()


# =======================================================================
# Text field
# =======================================================================

def _braces_icon():
    """Draw the "{ }" icon shown inside rich-text fields."""
    pixmap = QPixmap(20, 16)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(13)
    painter.setFont(font)
    painter.setPen(Qt.darkGray)
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "{ }")
    painter.end()
    return QIcon(pixmap)


class RichTextLineEdit(QLineEdit):
    """QLineEdit with menus and shortcuts that insert rich-text tags."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)

        menu_action = QAction(_braces_icon(), "Rich text", self)
        menu_action.setToolTip("Insert a color, sigil, icon or line break (Ctrl+Space).")
        menu_action.triggered.connect(self._show_menu_below)
        self.addAction(menu_action, QLineEdit.TrailingPosition)
        self.setToolTip("")

    def setToolTip(self, text):
        """Keep the field's own tooltip, followed by the rich-text shortcuts."""
        if text and RICH_TEXT_TOOLTIP not in text:
            text = f"{text}\n{RICH_TEXT_TOOLTIP}"
        super().setToolTip(text or RICH_TEXT_TOOLTIP)

    # -------------------------------------------------------------------
    # Menus
    # -------------------------------------------------------------------

    def build_rich_text_menu(self, parent_menu=None):
        """Return the menu of rich-text actions (as a submenu of parent_menu if given)."""
        if parent_menu is None:
            menu = QMenu(self)
        else:
            menu = parent_menu.addMenu("Rich text")

        has_selection = self.hasSelectedText()
        color_menu = menu.addMenu("Color selection" if has_selection else "Color")
        colors = configured_text_colors()
        if colors:
            for name in colors:
                color_menu.addAction(name, lambda name=name: self.insert_color(name))
        else:
            empty = color_menu.addAction("No colors in text_colors")
            empty.setEnabled(False)

        menu.addAction("Sigil...", self.insert_sigil)
        menu.addAction("Icon...", self.insert_icon)

        line_break = menu.addAction("Line break (\\n)", self.insert_line_break)
        line_break.setShortcut(QKeySequence("Shift+Return"))

        menu.addSeparator()
        clear = menu.addAction("Remove tags from selection", self.remove_tags_from_selection)
        clear.setEnabled(has_selection and bool(MARKUP_PATTERN.search(self.selectedText())))
        return menu

    def contextMenuEvent(self, event):
        """Add the rich-text submenu to the standard right-click menu."""
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        self.build_rich_text_menu(menu)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def _show_menu_below(self):
        """Open the rich-text menu under the field (from the "{ }" button)."""
        self._exec_menu(self.mapToGlobal(QPoint(0, self.height())))

    def _show_menu_at_cursor(self):
        """Open the rich-text menu under the text cursor (from Ctrl+Space)."""
        cursor = self.cursorRect()
        self._exec_menu(self.mapToGlobal(cursor.bottomLeft()))

    def _exec_menu(self, position):
        # The menu takes focus, so remember the selection to restore it.
        start, length = self.selectionStart(), len(self.selectedText())
        cursor = self.cursorPosition()
        menu = self.build_rich_text_menu()
        menu.aboutToHide.connect(lambda: self._restore_selection(start, length, cursor))
        menu.exec(position)
        menu.deleteLater()

    def _restore_selection(self, start, length, cursor):
        self.setFocus()
        if start >= 0 and length:
            self.setSelection(start, length)
        else:
            self.setCursorPosition(cursor)

    def keyPressEvent(self, event):
        """Handle Ctrl+Space and Shift+Enter, everything else as usual."""
        key = event.key()
        modifiers = event.modifiers()

        if key == Qt.Key_Space and modifiers & Qt.ControlModifier:
            self._show_menu_at_cursor()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and modifiers & Qt.ShiftModifier:
            self.insert_line_break()
            return
        super().keyPressEvent(event)

    # -------------------------------------------------------------
    # Inserting tags (each insert is one undo step)
    # -------------------------------------------------------------

    def insert_color(self, name):
        """
        Wrap the selection in {color:name}...{/color}.

        Without a selection, insert an empty span and put the cursor inside it.
        """
        opening, closing = f"{{color:{name}}}", "{/color}"
        selected = self.selectedText()
        if selected:
            start = self.selectionStart()
            self.insert(f"{opening}{selected}{closing}")
            self.setSelection(start + len(opening), len(selected))
        else:
            position = self.cursorPosition()
            self.insert(opening + closing)
            self.setCursorPosition(position + len(opening))

    def insert_sigil(self):
        name = ImagePickerDialog.pick("Insert sigil", SIGIL_ICONS_PATH, self)
        if name:
            self.insert(f"{{sigil:{name}}}")

    def insert_icon(self):
        name = ImagePickerDialog.pick("Insert icon", ICONS_PATH, self)
        if name:
            self.insert(f"{{icon:{name}}}")

    def insert_line_break(self):
        self.insert(LINE_BREAK)

    def remove_tags_from_selection(self):
        """Remove every {...} tag inside the selection, keeping its text."""
        selected = self.selectedText()
        if not selected:
            return
        start = self.selectionStart()
        cleaned = MARKUP_PATTERN.sub("", selected)
        self.insert(cleaned)
        self.setSelection(start, len(cleaned))
