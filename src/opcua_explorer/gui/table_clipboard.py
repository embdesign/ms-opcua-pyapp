"""Copy support for the read-only tables and trees of a session page.

``QTableWidget`` and ``QTreeWidget`` copy nothing on Ctrl+C out of the box — the
shortcut belongs to editors, and with ``NoEditTriggers`` there is no editor — so
a selection of rows could not be copied at all. :func:`install_copy_support`
gives one view the platform copy shortcut (Ctrl+C / Cmd+C) plus a small context
menu with *Copy selection* and *Copy all rows*, and copies **every selected row
and column** rather than the current cell.

The text shape lives in :func:`opcua_explorer.formatting.format_table_text`, so
the tab-separated form is testable without Qt. Nothing here writes to a model,
and a copy without a selection leaves the clipboard untouched instead of
clearing it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import QAbstractItemView

from ..formatting import format_table_text

#: Called with the number of data rows and columns that were copied, ``(0, 0)``
#: when the selection was empty, so the page can report what happened.
CopiedCallback = Callable[[int, int], None]


def _cell_text(view: QAbstractItemView, row: int, column: int) -> str:
    model = view.model()
    if model is None:  # pragma: no cover - a view without a model copies nothing
        return ""
    value = model.data(model.index(row, column), Qt.DisplayRole)
    return "" if value is None else str(value)


def _header_text(view: QAbstractItemView, column: int) -> str:
    model = view.model()
    if model is None:  # pragma: no cover - a view without a model copies nothing
        return ""
    value = model.headerData(column, Qt.Orientation.Horizontal, Qt.DisplayRole)
    return "" if value is None else str(value)


def _build(
    view: QAbstractItemView,
    rows: Iterable[int],
    first: int,
    last: int,
    *,
    selected: set[tuple[int, int]] | None,
    include_headers: bool,
) -> tuple[str, int, int]:
    """Text for ``rows`` between columns ``first`` and ``last``, plus its size.

    ``selected`` is ``None`` for a whole-table copy; otherwise a cell that is not
    part of the selection stays empty so the copied columns keep their position.
    """
    data = [
        [
            _cell_text(view, row, column) if selected is None or (row, column) in selected else ""
            for column in range(first, last + 1)
        ]
        for row in rows
    ]
    headers = [_header_text(view, column) for column in range(first, last + 1)] if include_headers else None
    columns = last - first + 1
    return format_table_text(data, headers=headers), len(data), columns


def _selection_parts(
    view: QAbstractItemView, *, include_headers: bool
) -> tuple[str, int, int]:
    selection = view.selectionModel()
    if selection is None:
        return "", 0, 0
    indexes = selection.selectedIndexes()
    if not indexes:
        return "", 0, 0
    rows = sorted({index.row() for index in indexes})
    columns = [index.column() for index in indexes]
    chosen = {(index.row(), index.column()) for index in indexes}
    return _build(
        view,
        rows,
        min(columns),
        max(columns),
        selected=chosen,
        include_headers=include_headers,
    )


def selection_text(view: QAbstractItemView, *, include_headers: bool = True) -> str:
    """The selected rows as tab-separated text (``""`` when nothing is selected)."""
    return _selection_parts(view, include_headers=include_headers)[0]


def all_rows_text(view: QAbstractItemView, *, include_headers: bool = True) -> str:
    """Every row of the view as tab-separated text (``""`` when it is empty)."""
    model = view.model()
    if model is None:  # pragma: no cover - a view without a model copies nothing
        return ""
    row_count = model.rowCount()
    column_count = model.columnCount()
    if row_count <= 0 or column_count <= 0:
        return ""
    return _build(
        view,
        range(row_count),
        0,
        column_count - 1,
        selected=None,
        include_headers=include_headers,
    )[0]


def _deliver(text: str, rows: int, columns: int, on_copied: CopiedCallback | None) -> str:
    if text:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
    if on_copied is not None:
        on_copied(rows if text else 0, columns if text else 0)
    return text


def copy_selection(
    view: QAbstractItemView,
    *,
    include_headers: bool = True,
    on_copied: CopiedCallback | None = None,
) -> str:
    """Copy the selection to the clipboard and return the copied text."""
    text, rows, columns = _selection_parts(view, include_headers=include_headers)
    return _deliver(text, rows, columns, on_copied)


def copy_all_rows(
    view: QAbstractItemView,
    *,
    include_headers: bool = True,
    on_copied: CopiedCallback | None = None,
) -> str:
    """Copy every row to the clipboard and return the copied text."""
    model = view.model()
    if model is None:  # pragma: no cover - a view without a model copies nothing
        return _deliver("", 0, 0, on_copied)
    row_count = model.rowCount()
    column_count = model.columnCount()
    if row_count <= 0 or column_count <= 0:
        return _deliver("", 0, 0, on_copied)
    text, rows, columns = _build(
        view,
        range(row_count),
        0,
        column_count - 1,
        selected=None,
        include_headers=include_headers,
    )
    return _deliver(text, rows, columns, on_copied)


def install_copy_support(
    view: QAbstractItemView,
    *,
    include_headers: bool = True,
    on_copied: CopiedCallback | None = None,
) -> None:
    """Give one read-only view the copy shortcut and a context menu.

    The shortcut is scoped to the view (``WidgetWithChildrenShortcut``), so it
    never steals Ctrl+C from a text field elsewhere on the page.
    """
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)

    copy_action = QAction("Copy selection", view)
    copy_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Copy))
    copy_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    copy_action.setToolTip("Copy the selected rows as tab-separated text (Ctrl+C).")
    copy_action.triggered.connect(
        lambda: copy_selection(view, include_headers=include_headers, on_copied=on_copied)
    )
    view.addAction(copy_action)

    copy_all_action = QAction("Copy all rows", view)
    copy_all_action.setToolTip("Copy every row of this table as tab-separated text.")
    copy_all_action.triggered.connect(
        lambda: copy_all_rows(view, include_headers=include_headers, on_copied=on_copied)
    )
    view.addAction(copy_all_action)
