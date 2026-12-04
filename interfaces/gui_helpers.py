"""Shared widgets and small helpers used by several editor tabs."""

import re
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from model.cards import create_card
from .card_formatting import load_card_formatting
from .paths import ROOT
from .registry import EXCLUSIVE_GEM, GEM_NAMES, is_gem_name

# Background color shared by every preview pane.
PREVIEW_BACKGROUND_STYLE = "background: #e8edf5;"


# =======================================================================
# Files and folders
# =======================================================================

def safe_filename(value, fallback="export"):
    """
    Replace characters that Windows doesn't allow in filenames.

    Leading/trailing spaces and dots are removed too. If nothing is left,
    the fallback name is returned instead.
    """
    # Characters forbidden in Windows filenames, plus control characters.
    forbidden_characters = r'[<>:"/\\|?*\x00-\x1f]'

    safe = re.sub(forbidden_characters, "_", str(value or ""))
    safe = safe.strip(" .")

    return safe or fallback


def open_folder(path):
    """
    Open a folder in the operating system's file browser.

    Returns False if the folder could not be opened.
    """
    folder_url = QUrl.fromLocalFile(str(Path(path).resolve()))
    return QDesktopServices.openUrl(folder_url)


# =======================================================================
# Unsaved changes
# =======================================================================

UNSAVED_SAVE = "save"
UNSAVED_DISCARD = "discard"
UNSAVED_CANCEL = "cancel"


def ask_unsaved_changes(parent, message, action="Load"):
    """
    Ask what to do with unsaved changes before continuing with action.

    Offers "Save & <action>", "Discard" and "Cancel".
    Returns UNSAVED_SAVE, UNSAVED_DISCARD or UNSAVED_CANCEL.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle("Unsaved changes")
    box.setText(message)

    # "&&" shows a literal "&" (a single "&" would mark a keyboard shortcut).
    save = box.addButton(f"Save && {action}", QMessageBox.AcceptRole)
    discard = box.addButton(QMessageBox.Discard)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)

    box.exec()

    clicked = box.clickedButton()
    if clicked is save:
        return UNSAVED_SAVE
    if clicked is discard:
        return UNSAVED_DISCARD
    return UNSAVED_CANCEL


# =======================================================================
# Tooltips
# =======================================================================

def set_widget_tooltip(widget, text):
    """
    Give a widget and all of its children the same tooltip.

    Children that already have their own, more specific tooltip keep it.
    """
    widget.setToolTip(text)

    for child in widget.findChildren(QWidget):
        if not child.toolTip():
            child.setToolTip(text)


# =======================================================================
# Card previews
# =======================================================================

def create_card_preview(
        card_name="",
        art_file="",
        temple="",
        tier="",
        cost="",
        power="",
        health="",
        sigils="",
        token="",
        traits="",
        tribes="",
        flavor_text="",
        credit="",
        tags="",
        config=None,
    ):
    """
    Render a sample card from individual column values.

    Each keyword argument matches one cards.csv column, so previews go through exactly the
    same renderer as real cards, with the sigil layouts chosen in the export panel.
    """
    card_data = {
        "Card Name": card_name,
        "Art File": art_file,
        "Temple": temple,
        "Tier": tier,
        "Cost": cost,
        "Power": power,
        "Health": health,
        "Sigils": sigils,
        "Token": token,
        "Traits": traits,
        "Tribes": tribes,
        "Flavor Text": flavor_text,
        "Credit": credit,
        "Tags": tags,
    }
    return create_card(card_data, config, formatting=load_card_formatting())


class AspectRatioPixmapLabel(QLabel):
    """Label that shows an image scaled to fit, without stretching it."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)

        # The full-size image, kept so it can be re-scaled whenever the label resizes.
        self._source_pixmap = None

    def set_source_pixmap(self, pixmap):
        """Show a new image, scaled to the label's current size."""
        self._source_pixmap = pixmap
        self._update_scaled_pixmap()

    def clear(self):
        """Remove the image (and forget it, so resizing doesn't bring it back)."""
        self._source_pixmap = None
        super().clear()

    def resizeEvent(self, event):
        """Re-scale the image whenever the label changes size."""
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def _update_scaled_pixmap(self):
        """Scale the stored image to the label's size, keeping its proportions."""
        if self._source_pixmap is None:
            return
        if self.width() <= 0 or self.height() <= 0:
            return

        scaled = self._source_pixmap.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        super().setPixmap(scaled)


# =======================================================================
# Input widgets
# =======================================================================

class NoWheelComboBox(QComboBox):
    """
    Dropdown that ignores the mouse wheel.

    Without this, scrolling a page with the wheel would change any dropdown
    that happens to pass under the cursor.
    """

    def setToolTip(self, text):
        """Also show the tooltip over the editable text field, if there is one."""
        super().setToolTip(text)

        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setToolTip(text)

    def wheelEvent(self, event):
        """Let the surrounding scroll area handle the mouse wheel."""
        event.ignore()


class NoWheelSpinBox(QSpinBox):
    """Number field that ignores the mouse wheel (see NoWheelComboBox)."""

    def setToolTip(self, text):
        """Also show the tooltip over the number's text field."""
        super().setToolTip(text)
        self.lineEdit().setToolTip(text)

    def wheelEvent(self, event):
        """Let the surrounding scroll area handle the mouse wheel."""
        event.ignore()


class ColorPickerButton(QPushButton):
    """
    Button that opens a color chooser and shows the chosen color as a swatch.

    Signals:
        colorPicked(rgb):     the user confirmed a color.
        colorPreviewed(rgb):  the color shown changed (while choosing, or after
                              cancelling, when it returns to the original).
    """

    colorPicked = Signal(object)
    colorPreviewed = Signal(object)

    def __init__(self, color=(0, 0, 0), label="Color", parent=None):
        super().__init__(parent)
        self.label = label
        self._color = (0, 0, 0)

        self.setToolTip("Choose an RGB color. The swatch shows the current value.")
        self.clicked.connect(self._choose_color)
        self.set_color(color)

    @property
    def color(self):
        """Return the selected color as an (R, G, B) tuple."""
        return self._color

    def set_color(self, color):
        """Select an (R, G, B) color and update the button's text and swatch."""
        self._color = tuple(color)
        selected = QColor(*self._color)

        # Button text, e.g. "Color: #ff0000".
        self.setText(f"{self.label}: {selected.name()}")

        # Small colored square shown as the button's icon.
        swatch = QPixmap(14, 14)
        swatch.fill(selected)
        self.setIcon(QIcon(swatch))
        self.setStyleSheet("")

    def _choose_color(self):
        """Open the color dialog, previewing colors live until it closes."""
        initial_color = self._color

        # Black is the default, so the dialog opens on white to make picking easier.
        if initial_color == (0, 0, 0):
            dialog_color = (255, 255, 255)
        else:
            dialog_color = initial_color

        dialog = QColorDialog(QColor(*dialog_color), self)
        dialog.setOption(QColorDialog.DontUseNativeDialog, True)
        dialog.setWindowTitle("Choose color")
        dialog.currentColorChanged.connect(self._preview_color)

        # Cancelled: go back to the color we had before opening the dialog.
        if dialog.exec() != QDialog.Accepted:
            self.set_color(initial_color)
            self.colorPreviewed.emit(initial_color)
            return

        selected = dialog.selectedColor()
        if not selected.isValid():
            return

        color = (selected.red(), selected.green(), selected.blue())
        self.set_color(color)
        self.colorPreviewed.emit(color)
        self.colorPicked.emit(color)

    def _preview_color(self, selected):
        """Show the color currently hovered in the dialog."""
        color = (selected.red(), selected.green(), selected.blue())
        self.set_color(color)
        self.colorPreviewed.emit(color)


class Gemification(QWidget):
    """
    Row of gem toggle buttons, optionally with a text field.

    Used for gemified stats, costs and sigils. The gem buttons come from
    GEM_NAMES in registry.py. Values are stored as underscore-separated text
    (gems, optional text, then base value), e.g. "green_blue_+1_3".
    """

    changed = Signal()

    def __init__(self, with_text):
        """Build the gem buttons, with a text field first if with_text is True."""
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Optional text placed between the gems and the base value.
        self.effect = None
        if with_text:
            self.effect = QLineEdit()
            self.effect.setPlaceholderText("Gemification text")
            self.effect.setToolTip("Optional text encoded with the selected gems.")
            self.effect.textChanged.connect(self.changed)
            layout.addWidget(self.effect, 1)

        # One toggle button per gem color.
        toggles = QHBoxLayout()
        self.checks = {}
        for gem in GEM_NAMES:
            check = QPushButton(gem.title())
            check.setToolTip(f"Select this gem for the value. {EXCLUSIVE_GEM.title()} is exclusive.")
            check.setCheckable(True)
            check.toggled.connect(self._toggle)
            toggles.addWidget(check)
            self.checks[gem] = check
        layout.addLayout(toggles, 1)

    def _toggle(self, checked):
        """Keep the exclusive gem alone, while other gems can be combined."""
        if checked:
            exclusive_check = self.checks[EXCLUSIVE_GEM]

            if self.sender() is exclusive_check:
                # The exclusive gem was selected: clear every other gem.
                for name, check in self.checks.items():
                    if name != EXCLUSIVE_GEM:
                        check.setChecked(False)
            else:
                # Another gem was selected: clear the exclusive gem.
                exclusive_check.setChecked(False)

        self.changed.emit()

    def set_value(self, value):
        """Select gems (and fill the text) from a stored value like "green_+1_3"."""
        parts = value.split("_")

        # The last part is the base value, and everything before it is gems or text.
        prefix_parts = parts[:-1]

        if self.effect:
            text_parts = []
            for part in prefix_parts:
                if not is_gem_name(part):
                    text_parts.append(part)
            self.effect.setText("_".join(text_parts))

        lowercase_parts = [part.lower() for part in prefix_parts]
        for gem, check in self.checks.items():
            check.setChecked(gem in lowercase_parts)

    def set_gems(self, gems):
        """Select exactly the gems named in a list."""
        lowercase_gems = [gem.lower() for gem in gems]
        for gem, check in self.checks.items():
            check.setChecked(gem in lowercase_gems)

    def value(self, base):
        """Return base wrapped with the selected gems (and text), or base if no gem is selected."""
        gems = [name for name, check in self.checks.items() if check.isChecked()]
        if not gems:
            return base

        text = ""
        if self.effect:
            text = self.effect.text().strip()

        parts = list(gems)
        if text:
            parts.append(text)
        parts.append(base)
        return "_".join(parts)
