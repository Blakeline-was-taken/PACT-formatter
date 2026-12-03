"""
Logging to error.log, and error dialogs that show what went wrong.

Also used by model/ (configure_logging), so keep these functions' names and arguments stable.
"""

import logging
import sys
import traceback
from pathlib import Path

# Marks our own log handler, so configure_logging() never adds it twice.
_LOG_HANDLER_ATTRIBUTE = "_pact_error_log_handler"

LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def configure_logging(log_path):
    """Write warnings and errors from anywhere in the program to log_path."""
    root_logger = logging.getLogger()
    resolved_path = Path(log_path).resolve()

    # Already logging to this file: nothing to do.
    for handler in root_logger.handlers:
        if getattr(handler, _LOG_HANDLER_ATTRIBUTE, None) == str(resolved_path):
            return

    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    handler = logging.FileHandler(resolved_path, encoding="utf-8")
    setattr(handler, _LOG_HANDLER_ATTRIBUTE, str(resolved_path))
    handler.setLevel(logging.WARNING)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))

    root_logger.addHandler(handler)
    root_logger.setLevel(min(root_logger.level, logging.WARNING))


def exception_details(error):
    """Return an exception's full traceback as text (shown in "Details" and tooltips)."""
    lines = traceback.format_exception(type(error), error, error.__traceback__)
    return "".join(lines).strip()


def log_exception(context, error):
    """
    Write an exception and what was being done to error.log.

    Returns a one-line summary such as "ValueError: bad value".
    """
    exc_info = (type(error), error, error.__traceback__)
    logging.getLogger("pact").error("%s: %s", context, error, exc_info=exc_info)

    return f"{type(error).__name__}: {error}"


def show_error(parent, title, context, error):
    """
    Log an exception, then show it in an error dialog with an expandable traceback.

    Arguments:
        parent:   the window to show the dialog over (or None).
        title:    the dialog's title.
        context:  what was being done, e.g. "Could not save cards.csv".
        error:    the exception.
    """
    log_exception(context, error)

    # Imported here so model/ can use this module without loading Qt.
    from PySide6.QtWidgets import QMessageBox

    dialog = QMessageBox(parent)
    dialog.setIcon(QMessageBox.Critical)
    dialog.setStandardButtons(QMessageBox.Ok)
    dialog.setWindowTitle(title)
    dialog.setText(context)
    dialog.setInformativeText(f"{type(error).__name__}: {error}")
    dialog.setDetailedText(exception_details(error))
    dialog.exec()


def install_exception_hook(parent_getter):
    """
    Log and show any error that nothing else caught, instead of failing silently.

    Arguments:
        parent_getter:  function returning the window to show the dialog over (or None).
    """
    original_hook = sys.excepthook

    def handle_exception(exception_type, exception, tb):
        context = "An unexpected application error occurred"
        logging.getLogger("pact").error(context, exc_info=(exception_type, exception, tb))

        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            # No GUI (anymore): fall back to Python's usual error printout.
            app = QApplication.instance()
            if app is None or app.closingDown():
                original_hook(exception_type, exception, tb)
                return

            details = "".join(traceback.format_exception(exception_type, exception, tb)).strip()

            dialog = QMessageBox(parent_getter())
            dialog.setIcon(QMessageBox.Critical)
            dialog.setStandardButtons(QMessageBox.Ok)
            dialog.setWindowTitle("Unexpected application error")
            dialog.setText(f"{context}: {exception}")
            dialog.setDetailedText(details)
            dialog.exec()

        except Exception:
            # Showing the dialog failed too: print the original error instead.
            original_hook(exception_type, exception, tb)

    sys.excepthook = handle_exception
