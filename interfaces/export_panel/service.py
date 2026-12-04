"""
Rendering and saving exported images, in parallel background threads.

ExportJob runs one _ExportTask per selected item on a thread pool. Each task
renders its item, saves it, and reports back (with any warnings the renderer
logged while working on it) through Qt signals.
"""

import logging
import os
import tempfile
import threading
import traceback
from logging import Handler, WARNING, getLogger
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from model import DEFAULT_CONFIG, GENERAL_ASSETS_DIR, cards, sigils
from ..card_editor.data import card_export_filenames, card_export_path
from ..gui_helpers import safe_filename
from ..paths import SIGIL_EXPORT_FOLDERS, SIGIL_PATCH_FORMAT, SIGIL_PATCH_SUFFIX, TRAIT_EXPORT_FOLDER
from ..registry import is_known_sigil_entry

# The default color map is shared by every thread, and built only once.
_COLOR_MAP_LOCK = threading.Lock()
_DEFAULT_COLOR_MAP = None

# While at least one task is capturing log messages, the root logger's level is
# lowered to WARNING (so warnings reach the tasks). These track that safely.
_LOGGING_LOCK = threading.Lock()
_LOG_CAPTURE_COUNT = 0
_ORIGINAL_LOG_LEVEL = None


# =======================================================================
# Capturing renderer warnings per task
# =======================================================================

class _TaskLogHandler(Handler):
    """Log handler that forwards warnings logged by one thread to a callback."""

    def __init__(self, thread_id, item_name, message_callback):
        super().__init__(WARNING)
        self.thread_id = thread_id
        self.item_name = item_name
        self.message_callback = message_callback

    def emit(self, record):
        # Every task's handler sees every record: keep only those of its own thread.
        if record.thread == self.thread_id:
            self.message_callback(self.item_name, record.levelname, record.getMessage())


def _attach_task_log_handler(handler):
    """Start capturing log messages for one task."""
    global _LOG_CAPTURE_COUNT, _ORIGINAL_LOG_LEVEL
    root_logger = getLogger()

    with _LOGGING_LOCK:
        # The first capturing task lowers the level, and the last one restores it.
        if _LOG_CAPTURE_COUNT == 0:
            _ORIGINAL_LOG_LEVEL = root_logger.level
            root_logger.setLevel(min(root_logger.level, WARNING))

        _LOG_CAPTURE_COUNT += 1
        root_logger.addHandler(handler)


def _detach_task_log_handler(handler):
    """Stop capturing log messages for one task."""
    global _LOG_CAPTURE_COUNT, _ORIGINAL_LOG_LEVEL
    root_logger = getLogger()

    with _LOGGING_LOCK:
        root_logger.removeHandler(handler)
        _LOG_CAPTURE_COUNT -= 1

        if _LOG_CAPTURE_COUNT == 0 and _ORIGINAL_LOG_LEVEL is not None:
            root_logger.setLevel(_ORIGINAL_LOG_LEVEL)
            _ORIGINAL_LOG_LEVEL = None


# =======================================================================
# Helpers
# =======================================================================

def _default_color_map():
    """Return the default temple's color map, building it the first time."""
    global _DEFAULT_COLOR_MAP

    # Checked again inside the lock, in case another thread built it meanwhile.
    if _DEFAULT_COLOR_MAP is None:
        with _COLOR_MAP_LOCK:
            if _DEFAULT_COLOR_MAP is None:
                _DEFAULT_COLOR_MAP = sigils.get_color_mapping("default")

    return _DEFAULT_COLOR_MAP


def _validate_card_effects(row):
    """Raise ValueError if a card uses a sigil or trait that doesn't exist."""
    issues = []

    for column, known_names in (("Sigils", sigils.SIGILS), ("Traits", sigils.TRAITS)):
        for entry in row.get(column, "").split(","):
            entry = entry.strip()

            if not entry or entry.casefold() == "none":
                continue

            if not is_known_sigil_entry(entry, known_names):
                # "Sigils" -> "sigil", "Traits" -> "trait".
                issues.append(f"Unknown {column.lower()[:-1]}: {entry}")

    if issues:
        raise ValueError("; ".join(issues))


def _save_image(image, destination):
    """
    Save an image as PNG without ever leaving a half-written file behind.

    The image is written to a temporary file, checked, then moved into place.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
                dir=destination.parent, prefix=f".{destination.stem}.", suffix=".tmp.png", delete=False,
            ) as temporary:
            temporary_path = Path(temporary.name)

        image.save(temporary_path, format="PNG")

        # verify() raises if the written file isn't a valid image.
        with Image.open(temporary_path) as saved_image:
            saved_image.verify()

        os.replace(temporary_path, destination)

    except Exception:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logging.getLogger("pact").exception("Could not remove incomplete export file %s.", temporary_path)
        raise

    if not destination.is_file() or destination.stat().st_size == 0:
        raise OSError(f"Export output was not created correctly: {destination}")

    return destination


# =======================================================================
# Rendering and exporting each item type
# =======================================================================

def _export_card(row, options, output_dir, filename=None):
    """Render and save one card. Returns the saved paths."""
    _validate_card_effects(row)
    image = cards.create_card(row, formatting=options.get("formatting"))

    if filename is None:
        filename = card_export_filenames([row], options["sorted"])[0]

    destination = card_export_path(row, filename, output_dir, options["sorted"])
    _save_image(image, destination)
    return [destination]


def _render_sigil(item, format_name, color, color_map):
    """Render a sigil in one export format (a key of paths.SIGIL_EXPORT_FOLDERS)."""
    if format_name == "Standard":
        return item.getImage(color=color, config=DEFAULT_CONFIG, color_map=color_map)

    if format_name == "Shortened":
        return item.getImage(shortened_format=True, color=color, config=DEFAULT_CONFIG, color_map=color_map)

    if format_name == "Base game":
        return item.getImage(base_game=True, color=color, config=DEFAULT_CONFIG, color_map=color_map)

    if format_name == SIGIL_PATCH_FORMAT:
        # The sigil's icon, centered on the patch background.
        with Image.open(GENERAL_ASSETS_DIR / "patch.png") as patch_source:
            patch = patch_source.convert("RGBA")

        icon = item.sigilImage(color=color)
        position = ((patch.width - icon.width) // 2, (patch.height - icon.height) // 2)
        return cards.paste_sigil(patch, icon, position)

    raise ValueError(f"Unsupported sigil export format: {format_name}")


def _export_sigil(row, options, output_dir):
    """Render and save one sigil in every selected format. Returns the saved paths."""
    if not options["formats"]:
        raise ValueError("At least one sigil export format must be selected.")

    item = sigils.SIGILS[row["Name"]].copy()
    color_map = _default_color_map()

    destinations = []
    for format_name in options["formats"]:
        image = _render_sigil(item, format_name, options["color"], color_map)

        folder = SIGIL_EXPORT_FOLDERS[format_name]
        suffix = SIGIL_PATCH_SUFFIX if format_name == SIGIL_PATCH_FORMAT else ""
        destination = output_dir / folder / f"{safe_filename(item.name)}{suffix}.png"

        destinations.append(_save_image(image, destination))

    return destinations


def _render_trait(row, color):
    """Render one trait."""
    item = sigils.TRAITS[row["Name"]].copy()
    return item.getImage(color=color, config=DEFAULT_CONFIG, color_map=_default_color_map())


def _export_trait(row, options, output_dir):
    """Render and save one trait. Returns the saved paths."""
    image = _render_trait(row, options["color"])
    destination = output_dir / TRAIT_EXPORT_FOLDER / f"{safe_filename(row['Name'])}.png"
    _save_image(image, destination)
    return [destination]


def render_export_preview(row, item_type, options):
    """Render one item in memory exactly as it would be exported (used for previews)."""
    if item_type == "Cards":
        _validate_card_effects(row)
        return cards.create_card(row, formatting=options.get("formatting"))

    if item_type == "Sigils":
        formats = options.get("formats", [])
        if not formats:
            raise ValueError("At least one sigil export format must be selected.")

        # Only the first selected format is previewed.
        item = sigils.SIGILS[row["Name"]].copy()
        return _render_sigil(item, formats[0], options["color"], _default_color_map())

    if item_type == "Traits":
        return _render_trait(row, options["color"])

    raise ValueError(f"Unsupported export type: {item_type}")


def _export_row(row, item_type, options, output_dir, card_filename=None):
    """Export one item of any type. Returns the saved paths."""
    if item_type == "Cards":
        return _export_card(row, options, output_dir, card_filename)

    if item_type == "Sigils":
        return _export_sigil(row, options, output_dir)

    if item_type == "Traits":
        return _export_trait(row, options, output_dir)

    raise ValueError(f"Unsupported export type: {item_type}")


# =======================================================================
# Background export
# =======================================================================

class _TaskSignals(QObject):
    """
    Signals of one task (QRunnable can't have signals of its own).

    Signals:
        completed(item name, succeeded, errors, warnings):  when the item is done.
        message(item name, level, message):                 when a warning or error was logged.
    """

    completed = Signal(str, bool, str, str)
    message = Signal(str, str, str)


class _ExportTask(QRunnable):
    """Exports one item on a worker thread."""

    def __init__(self, row, item_type, options, output_dir, card_filename=None):
        super().__init__()
        self.row = row
        self.item_type = item_type
        self.options = options
        self.output_dir = output_dir
        self.card_filename = card_filename
        self.signals = _TaskSignals()

    @Slot()
    def run(self):
        item_name = self.row.get("Card Name", self.row.get("Name", "Item"))
        warnings = []
        errors = []

        def collect_log(name, level, message):
            """Keep renderer warnings/errors for the summary, and show them live."""
            if level == "WARNING":
                warnings.append(message)
            elif level in ("ERROR", "CRITICAL"):
                errors.append(message)
            self.signals.message.emit(name, level, message)

        log_handler = _TaskLogHandler(threading.get_ident(), item_name, collect_log)
        _attach_task_log_handler(log_handler)

        try:
            output_paths = _export_row(self.row, self.item_type, self.options, self.output_dir, self.card_filename)

            # Double-check every written file is a valid, non-empty image.
            for output_path in output_paths:
                if not output_path.is_file() or output_path.stat().st_size == 0:
                    raise OSError(f"Export output was not created: {output_path}")
                with Image.open(output_path) as saved_image:
                    saved_image.verify()

            # An item that logged errors counts as failed, even if a file was written.
            self.signals.completed.emit(item_name, not errors, "\n".join(errors), "\n".join(warnings))

        except Exception as exception:
            error = traceback.format_exc()
            context = f"Exporting {self.item_type.lower()} {item_name!r} to {self.output_dir}"
            logging.getLogger("pact").exception(context)

            errors.append(error)
            self.signals.message.emit(item_name, "ERROR", str(exception) or type(exception).__name__)
            self.signals.completed.emit(item_name, False, f"{context}\n{error}", "\n".join(warnings))

        finally:
            _detach_task_log_handler(log_handler)


class ExportJob(QObject):
    """
    Export of a list of items, run on a pool of worker threads.

    Signals:
        progress(completed, total, item name):                 after each item.
        message(item name, level, message):                    when a warning or error was logged.
        finished(succeeded, failed, total, warnings, errors):  once every item is done.
    """

    progress = Signal(int, int, str)
    message = Signal(str, str, str)
    finished = Signal(int, int, int, str, str)

    def __init__(self, rows, item_type, options, output_dir, parent=None):
        super().__init__(parent)
        self.rows = list(rows)
        self.item_type = item_type
        self.options = dict(options)
        self.output_dir = Path(output_dir)
        self.total = len(self.rows)

        # One worker thread per CPU core.
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, os.cpu_count() or 1))

        # Card filenames are chosen across every card (not only the selected
        # ones), so they match the filenames used by single-card exports.
        self.card_filenames = {}
        if item_type == "Cards":
            all_card_rows = self.options.get("all_card_rows", self.rows)
            filenames = card_export_filenames(all_card_rows, self.options.get("sorted", False))
            self.card_filenames = {id(row): filename for row, filename in zip(all_card_rows, filenames)}

        self.completed = 0
        self.succeeded = 0
        self.failed = 0
        self.warnings = []
        self.errors = []
        self.done = False

        # Keeps the tasks (and their signal objects) alive while they run.
        self._tasks = []

    def start(self):
        """Queue every item on the thread pool."""
        if not self.rows:
            self.done = True
            self.finished.emit(0, 0, 0, "", "")
            return

        for row in self.rows:
            task = _ExportTask(row, self.item_type, self.options, self.output_dir, self.card_filenames.get(id(row)))
            task.signals.completed.connect(self._item_completed)
            task.signals.message.connect(self.message)
            self._tasks.append(task)
            self.pool.start(task)

    def is_running(self):
        return not self.done

    def wait_for_done(self):
        """Block until every queued item has been exported."""
        self.pool.waitForDone()

    @Slot(str, bool, str, str)
    def _item_completed(self, item_name, succeeded, error, warnings):
        """Count one finished item, and report the end once all are done."""
        self.completed += 1

        if succeeded:
            self.succeeded += 1
        else:
            self.failed += 1

        if error:
            self.errors.append(f"{item_name}:\n{error}")
        if warnings:
            self.warnings.append(f"{item_name}:\n{warnings}")

        self.progress.emit(self.completed, self.total, item_name)

        if self.completed == self.total:
            self.done = True
            self.finished.emit(
                self.succeeded, self.failed, self.total, "\n\n".join(self.warnings), "\n\n".join(self.errors)
            )
