"""Main window of the PACT formatter: one tab per editor page."""

import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget

from .error_handling import configure_logging, install_exception_hook, show_error
from .paths import LOG_PATH

# Where Qt stores window size and other preferences between sessions.
SETTINGS_ORGANIZATION = "Blakeline-was-taken"
SETTINGS_APPLICATION = "PACT Formatter"

# Colors and sizes of every widget. Rules are grouped by what they style.
STYLE_SHEET = """
    /* Window surfaces and tab navigation */
    QMainWindow, QWidget { background: #f5f7fb; color: #202938; }
    QTabWidget::pane { border: 1px solid #dce2ec; background: #ffffff; }
    QTabWidget::tab-bar { alignment: left; }
    QTabBar::tab {
        background: #e5eaf2; border: 1px solid #cbd5e1;
        border-bottom: 2px solid #cbd5e1;
        border-top-left-radius: 6px; border-top-right-radius: 6px;
        padding: 12px 18px 10px; margin: 3px 2px 0 0;
    }
    QTabBar::tab:selected {
        background: #ffffff; border-bottom-color: #ffffff;
        margin-top: 0;
    }

    /* Shared input and action-control styling */
    QLineEdit, QComboBox, QSpinBox, QPushButton {
        min-height: 28px;
    }
    QLineEdit, QComboBox {
        background: #ffffff; border: 1px solid #b8c4d4;
        border-radius: 4px; padding: 4px 8px; color: #202938;
    }
    QComboBox::drop-down { border-left: 1px solid #d5dce6; width: 24px; }
    QComboBox QAbstractItemView {
        background: #ffffff; color: #202938; selection-background-color: #dce9fa;
        selection-color: #17365d; border: 1px solid #b8c4d4;
    }
    /* Menus (right-click and rich-text menus). Without this, the QWidget rule above removes the hover highlight. */
    QMenu {
        background: #ffffff; color: #202938;
        border: 1px solid #b8c4d4; padding: 4px 0;
    }
    QMenu::item { padding: 5px 24px 5px 20px; background: transparent; }
    QMenu::item:selected { background: #dce9fa; color: #17365d; }
    QMenu::item:disabled { color: #9aa6b6; }
    QMenu::separator { height: 1px; background: #dce2ec; margin: 4px 8px; }
    QCheckBox { spacing: 8px; color: #202938; }
    QCheckBox::indicator {
        width: 18px; height: 18px; border: 1px solid #8b9bb0;
        border-radius: 4px; background: #ffffff;
    }
    QCheckBox::indicator:hover { border-color: #3978c5; background: #eef5ff; }
    QCheckBox::indicator:checked { border-color: #2868b2; background: #3978c5; }
    QCheckBox::indicator:checked:hover { background: #2868b2; }
    QPushButton#primaryButton {
        background: #3978c5; border: 1px solid #2868b2; border-radius: 4px;
        color: #ffffff; font-weight: 600; padding: 6px 10px;
    }
    QPushButton#primaryButton:hover { background: #2868b2; }
    QPushButton#primaryButton:disabled { background: #a8bad0; border-color: #a8bad0; }

    /* Expandable template section navigation */
    #templateSectionButton, #templateSubsectionButton {
        background: #ffffff; border: 1px solid #cbd5e1; border-radius: 5px;
        color: #334155; padding: 7px 10px; text-align: left;
    }
    #templateSectionButton { font-weight: 600; }
    #templateSectionButton:hover, #templateSubsectionButton:hover {
        background: #edf4fd; border-color: #8eafd6;
    }
    #templateSectionButton:checked, #templateSubsectionButton:checked {
        background: #dce9fa; border-color: #3978c5; color: #17365d;
    }

    /* Page hierarchy, panels, and status feedback */
    #pageTitle { font-size: 26px; font-weight: 600; }
    #pageDescription { color: #586579; font-size: 13px; }
    #sectionTitle { font-size: 18px; font-weight: 600; }
    #filterSectionTitle {
        color: #334155; font-size: 13px; font-weight: 600;
        border-bottom: 1px solid #dce2ec; padding-bottom: 4px;
    }
    QGroupBox {
        background: #ffffff; border: 1px solid #dce2ec;
        border-radius: 6px; margin-top: 10px; padding-top: 18px;
    }
    QGroupBox::title { subcontrol-origin: margin; left: 16px; padding: 0 6px; }
    #emptyState { color: #334155; font-size: 16px; }
    #mutedText { color: #68758a; }
    QStatusBar { background: #edf1f7; color: #586579; }
    QToolTip {
        background: #ffffff; color: #202938; border: 1px solid #b8c4d4;
        border-radius: 4px; padding: 5px 7px;
    }
"""


def _tab_definitions():
    """
    Return the tabs of the window, in order: (title, page class, tooltip).

    To add a tab, add a line here. The pages are imported here rather than at
    the top of the file because they load the renderer and data files.
    """
    from .card_editor import CardEditor
    from .export_panel import ExportPanel
    from .sigil_trait_editor import SigilTraitEditor
    from .template_editor import TemplateEditor

    return (
        (
            "Export Panel", ExportPanel,
            "Filter items, select them, and export cards, sigils, or traits.",
        ),
        (
            "Card Editor", CardEditor,
            "Create and edit card data, preview cards, and export individual cards.",
        ),
        (
            "Sigil/Trait Editor", SigilTraitEditor,
            "Create and edit sigils and traits, their descriptions, icons, and tags.",
        ),
        (
            "Template Editor", TemplateEditor,
            "Adjust rendering settings for temple, tier, and background combinations.",
        ),
    )


class EditorWindow(QMainWindow):
    """The application window: one tab per editor page, and a status bar."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PACT Formatter")
        self.setMinimumSize(960, 640)
        self.resize(1180, 760)

        self.settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        self._restore_window_preferences()

        self._build_tabs()
        self.statusBar().showMessage("Ready")

    # -------------------------------------------------------------- Window size and state

    def _restore_window_preferences(self):
        """Reopen the window with the size and mode (windowed/maximized/fullscreen) it was closed in."""
        geometry = self.settings.value("window/geometry")
        if geometry:
            self.restoreGeometry(geometry)

        mode = self.settings.value("window/mode", "windowed")
        if mode == "fullscreen":
            self.setWindowState(self.windowState() | Qt.WindowFullScreen)
        elif mode == "maximized":
            self.setWindowState(self.windowState() | Qt.WindowMaximized)

    def _save_window_preferences(self):
        """Remember the window's mode, and its size if it is a normal window."""
        if self.isFullScreen():
            mode = "fullscreen"
        elif self.isMaximized():
            mode = "maximized"
        else:
            mode = "windowed"
            self.settings.setValue("window/geometry", self.saveGeometry())

        self.settings.setValue("window/mode", mode)
        self.settings.sync()

    def closeEvent(self, event):
        self._save_window_preferences()
        super().closeEvent(event)

    # -------------------------------------------------------------- Tabs

    def _build_tabs(self):
        """Create one tab per entry of _tab_definitions()."""
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(False)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.setCentralWidget(self.tabs)

        for title, page_class, tooltip in _tab_definitions():
            index = self.tabs.addTab(page_class(), title)
            self.tabs.setTabToolTip(index, tooltip)

        self.tabs.setCurrentIndex(0)

    def _tab_changed(self, index):
        """Show the open tab's name in the status bar."""
        self.statusBar().showMessage(f"{self.tabs.tabText(index)} selected")


def _apply_style(app):
    """Apply the shared font, widget style and colors to the whole application."""
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE_SHEET)


def run():
    """Open the GUI and run it until the window is closed. Returns the exit code."""
    app = QApplication.instance() or QApplication(sys.argv)
    _apply_style(app)

    try:
        configure_logging(LOG_PATH)
    except OSError as error:
        show_error(None,
            "Could not initialize error logging",
            f"Could not open the application log file at {LOG_PATH}.",
        error)
        return 1

    # Unexpected errors are shown over the window (once it exists).
    window = None
    install_exception_hook(lambda: window)

    try:
        window = EditorWindow()
    except Exception as error:
        show_error(None,
            "Could not start PACT Formatter",
            "The formatter window could not be initialized.",
        error)
        return 1

    window.show()
    return app.exec()
