"""Namespace-scope dialog of the Compare tab.

A checkbox list instead of a typed URI: the operator checks the namespaces to
leave out of the comparison and the dialog returns their **URIs**. Separate
module for the same reason as the other dialogs — ``compare_tab`` keeps the form
and the run state, this dialog keeps one bounded "what is out of scope"
decision. It owns no client and reads nothing: the caller passes the namespaces
it already knows.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

#: Role that carries the namespace URI of one row (the index is display only).
NAMESPACE_URI_ROLE = Qt.UserRole + 51


class NamespaceScopeDialog(QDialog):
    """Pick the namespaces the comparison leaves out, by URI and never by index."""

    def __init__(
        self,
        namespaces: list[tuple[int, str]],
        excluded: frozenset[str] = frozenset(),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Namespace scope")
        self.setModal(True)
        self.resize(720, 420)

        layout = QVBoxLayout(self)
        note = QLabel(
            "Checked namespaces are left out of the comparison on both sides, so their nodes can be neither "
            "missing nor extra. The list shows the namespaces the selected sessions and saved sides report; "
            "the bracketed number is that session's index and is not what gets excluded — the namespace URI "
            "is, because a NodeSet2 file numbers its namespaces differently. A URI that was typed by hand and "
            "is not in the list keeps its own row."
        )
        note.setWordWrap(True)
        note.setObjectName("hintLabel")
        layout.addWidget(note)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        for index, uri in namespaces:
            label = f"[{index}] {uri}" if index >= 0 else uri
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if uri in excluded else Qt.Unchecked)
            item.setData(NAMESPACE_URI_ROLE, uri)
            item.setToolTip(f"{uri}\nExcluded from the comparison on both sides." if uri in excluded else uri)
            self.list.addItem(item)
        layout.addWidget(self.list, 1)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("hintLabel")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)
        self.list.itemChanged.connect(lambda _item: self._update_summary())
        self._update_summary()

        buttons = QHBoxLayout()
        check_all = QPushButton("Check all")
        check_all.clicked.connect(lambda: self._set_all(True))
        check_none = QPushButton("Check none")
        check_none.clicked.connect(lambda: self._set_all(False))
        buttons.addWidget(check_all)
        buttons.addWidget(check_none)
        buttons.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        buttons.addWidget(box)
        layout.addLayout(buttons)

    # -- state -------------------------------------------------------------
    def _set_all(self, checked: bool) -> None:
        state = Qt.Checked if checked else Qt.Unchecked
        for position in range(self.list.count()):
            self.list.item(position).setCheckState(state)

    def set_excluded(self, uris: frozenset[str] | set[str]) -> None:
        """Check exactly the rows whose URI is in ``uris`` (used by tests and callers)."""
        for position in range(self.list.count()):
            item = self.list.item(position)
            item.setCheckState(Qt.Checked if str(item.data(NAMESPACE_URI_ROLE)) in uris else Qt.Unchecked)

    def excluded_uris(self) -> list[str]:
        """URIs of the checked rows, sorted — the dialog's answer."""
        return sorted(
            str(self.list.item(position).data(NAMESPACE_URI_ROLE))
            for position in range(self.list.count())
            if self.list.item(position).checkState() == Qt.Checked
        )

    def row_labels(self) -> list[str]:
        """Display text of every row, for tests and for a caller that logs the choice."""
        return [self.list.item(position).text() for position in range(self.list.count())]

    def _update_summary(self) -> None:
        total = self.list.count()
        checked = len(self.excluded_uris())
        if not total:
            self.summary_label.setText(
                "No namespace table is known yet: it comes from the selected sessions and saved sides. "
                "Select a connected session or a saved file, or type the URI into the field."
            )
        elif checked:
            self.summary_label.setText(f"{checked} of {total} namespace(s) excluded from the comparison.")
        else:
            self.summary_label.setText("No namespace excluded — every namespace is compared.")
