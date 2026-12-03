"""
Rows that can be reordered by dragging them, and the container that holds them.

Used by every ordered list in the editors (costs, sigils, traits, tags, sort
rules...). A row is a DraggableRow subclass that lays out its own controls,
and the RowContainer keeps the rows in order and handles drops.
"""

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QCursor, QDrag
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QVBoxLayout, QWidget

# How far (in pixels) the mouse must move with the button held before a drag starts.
# This keeps simple clicks on a row's controls from starting a drag.
DRAG_START_DISTANCE = 8

ROW_STYLE = (
    "QFrame#editorRow {"
    "  background-color: #eef1f5; border: 1px solid #d9dee6;"
    "  border-left: 4px solid #c4cbd5; border-radius: 4px;"
    "}"
    "QFrame#editorRow:hover {"
    "  border-color: #91a6c2; border-left-color: #8392a6;"
    "  background-color: #dfe6f0;"
    "}"
)

DROP_MARKER_STYLE = "#dropMarker { background: #3f78c5; border: 1px solid #245a9f; border-radius: 2px; }"
CONTAINER_STYLE = "RowContainer { border: 1px solid #dce2ec; border-radius: 4px; }"


class DraggableRow(QFrame):
    """
    Base class for one row of a reorderable list.

    Subclasses build their own layout and call _add_remove_button(layout)
    to add the "X" button.

    Signals:
        removeRequested:  the "X" button was clicked.
        changed:          the row's value was edited (emitted by subclasses).
    """

    removeRequested = Signal()
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        # Where the left mouse button was pressed, to measure drag distance.
        self._drag_start = QPoint()

        # The object name lets ROW_STYLE target rows without affecting their children.
        self.setObjectName("editorRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(ROW_STYLE)

        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.OpenHandCursor))
        self.setToolTip("Drag this row to reorder it. Use X to remove it.")

    def _add_remove_button(self, layout):
        """Add the "X" button that removes this row."""
        remove = QPushButton("X")
        remove.setToolTip("Remove this entry")
        remove.setFixedWidth(28)
        remove.clicked.connect(self.removeRequested)
        layout.addWidget(remove)

    def mousePressEvent(self, event):
        """Remember where a possible drag began."""
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """Start dragging this row once the mouse has moved far enough."""
        if not (event.buttons() & Qt.LeftButton):
            return

        distance = (event.position().toPoint() - self._drag_start).manhattanLength()
        if distance < DRAG_START_DISTANCE:
            return

        # Rows can only be dropped back into the container they belong to.
        container = self.parentWidget()
        if not isinstance(container, RowContainer):
            return

        # The drag carries this row's Python id, so the container can find it on drop.
        mime = QMimeData()
        mime.setText(str(id(self)))

        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)  # Blocks until the row is dropped.

        self.setCursor(QCursor(Qt.OpenHandCursor))


class RowContainer(QWidget):
    """
    Vertical list of DraggableRow widgets that can be reordered by drag-and-drop.

    self.rows always holds the rows in their visible order.

    Signals:
        reordered:  a row was moved or removed.
    """

    reordered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(2)

        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setStyleSheet(CONTAINER_STYLE)

        # Thin blue line showing where a dragged row will land.
        self.drop_marker = QFrame(self)
        self.drop_marker.setObjectName("dropMarker")
        self.drop_marker.setFixedHeight(5)
        self.drop_marker.setStyleSheet(DROP_MARKER_STYLE)
        self.drop_marker.hide()

    # -------------------------------------------------------------- Adding and removing rows

    def add_row(self, row):
        """Append a row at the bottom of the list."""
        row.setParent(self)

        # Binding row as a default argument gives each lambda its own row.
        row.removeRequested.connect(lambda target=row: self._remove_row(target))

        self.rows.append(row)
        self.layout.addWidget(row)

    def _remove_row(self, row):
        """Remove one row (after its "X" button was clicked)."""
        if row not in self.rows:
            return

        self.rows.remove(row)
        self.layout.removeWidget(row)
        row.deleteLater()
        self.reordered.emit()

    def clear_rows(self):
        """Remove every row."""
        while self.rows:
            row = self.rows.pop()
            self.layout.removeWidget(row)
            row.deleteLater()

    def move_row(self, source, target):
        """
        Move the row at index source to index target.

        Returns True if the order changed.
        """
        if source < 0 or source >= len(self.rows):
            return False

        target = max(0, min(target, len(self.rows) - 1))
        if source == target:
            return False

        row = self.rows.pop(source)
        self.rows.insert(target, row)

        # Rebuild the layout so it matches the new order of self.rows.
        while self.layout.count():
            self.layout.takeAt(0)
        for current in self.rows:
            self.layout.addWidget(current)

        self.reordered.emit()
        return True

    # -------------------------------------------------------------- Drag and drop

    def dragEnterEvent(self, event):
        """Accept drags only if they carry one of this container's rows."""
        if self._row_from_mime(event.mimeData()) is None:
            return

        self._show_drop_marker(event.position().toPoint().y())
        event.acceptProposedAction()

    def dragMoveEvent(self, event):
        """Move the drop marker along with the mouse."""
        if self._row_from_mime(event.mimeData()) is None:
            event.ignore()
            return

        self._show_drop_marker(event.position().toPoint().y())
        event.acceptProposedAction()

    def dropEvent(self, event):
        """Move the dragged row to where the drop marker is."""
        row = self._row_from_mime(event.mimeData())
        if row is None:
            event.ignore()
            return

        source = self.rows.index(row)
        target = self._drop_index(event.position().toPoint().y())

        # Removing the row first shifts every later row up by one.
        if target > source:
            target -= 1

        self.move_row(source, target)
        self._hide_drop_marker()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        """Hide the drop marker when the drag leaves the list."""
        self._hide_drop_marker()
        event.accept()

    def _drop_index(self, y):
        """Return the index a row dropped at height y should be inserted at."""
        for index, row in enumerate(self.rows):
            if y < row.geometry().center().y():
                return index
        return len(self.rows)

    def _show_drop_marker(self, y):
        """Place the drop marker just above the row it would be inserted before."""
        index = self._drop_index(y)

        if index < len(self.rows):
            marker_y = self.rows[index].geometry().top() - 3
        elif self.rows:
            marker_y = self.rows[-1].geometry().bottom() + 1
        else:
            marker_y = 0

        marker_width = max(20, self.width() - 8)
        self.drop_marker.setGeometry(4, marker_y, marker_width, 5)
        self.drop_marker.show()
        self.drop_marker.raise_()

    def _hide_drop_marker(self):
        """Hide the drop marker."""
        self.drop_marker.hide()

    def _row_from_mime(self, mime):
        """Return the row whose id is carried by a drag, or None if it isn't one of ours."""
        if not mime.hasText():
            return None

        row_id = mime.text()
        for row in self.rows:
            if str(id(row)) == row_id:
                return row
        return None
