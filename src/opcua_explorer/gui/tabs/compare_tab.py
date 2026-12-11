"""Comparison of two sessions' address spaces — read-only, no client of its own.

The tab observes the sessions that already exist in the window: it runs one
bounded download per side through that session's own :class:`OpcUaService` and
hands both snapshots to :func:`opcua_explorer.compare.compare_address_spaces`.
How hard each side is asked is the operator's choice: concurrent Browse
requests, nodes per request and a wall-clock limit per side. That matters on a
device that throttles — a failed Browse fails its whole batch, which the
comparison reports as *not comparable* rows rather than as a finding.
It never connects, writes, subscribes or creates a client, and it owns no
subscription — the session tabs remain the only owners of their state.

Results are shown as one row per difference (kind, browse path, node ids,
attributes) with a filter; the selected row shows its full attribute payload.
JSON and HTML reports are produced by the same writers the ``opcua-compare``
command uses, so a GUI result and a CLI result are identical documents.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...compare import (
    KIND_CHANGED,
    KIND_EXTRA_IN_CANDIDATE,
    KIND_LABELS,
    KIND_MISSING_IN_CANDIDATE,
    KIND_NOT_COMPARABLE,
    STANDARD_NAMESPACE_URI,
    ComparisonConfig,
    ComparisonResult,
    NodeDifference,
    compare_address_spaces,
)
from ...config import AppSettings
from ...defaults import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_COMPARE_DOWNLOAD_TIMEOUT,
    DEFAULT_CONCURRENCY,
    DEFAULT_MAX_COMPARISON_DIFFERENCES,
    MAX_COMPARE_DOWNLOAD_TIMEOUT,
    MAX_TRAVERSAL_BATCH_SIZE,
    MAX_TRAVERSAL_CONCURRENCY,
)
from ...exporters import load_snapshot_file
from ...models import TraversalConfig, TraversalProgress
from ...reporting import write_comparison_html, write_comparison_json
from ..async_runner import AsyncRunner, TaskHandle, await_with_time_limit
from ..tab_notice import OptionsRow, TabNotice
from ..theme import ERROR, mono_font
from .namespace_scope_dialog import NamespaceScopeDialog

_logger = logging.getLogger(__name__)

FILTER_ALL = "all"
#: Combo value that selects a saved JSON export instead of a live session.
FILE_SOURCE = "__saved_document__"

TOLERANCE_LABELS = (
    ("functional", "functional (structure)"),
    ("strict", "strict (+ display text)"),
    ("device", "device (+ masks, historizing, permissions)"),
)

_COLUMNS = ("Kind", "Browse path", "Node class", "Reference NodeId", "Candidate NodeId", "Attributes")
#: Width of the two NodeId columns. The path and attribute columns share whatever
#: is left, so resizing the window widens what matters instead of squeezing a
#: column to zero or pushing it out of view.
_NODE_ID_COLUMN_WIDTH = 150


class DownloadTimeLimitExceeded(RuntimeError):
    """One side did not finish inside the operator's per-download time limit.

    The partial snapshot is discarded instead of compared: half an address space
    would report every unvisited node as a difference of the model.
    """



# -- pure presentation helpers (no Qt, unit-tested without a window) --------


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


def attribute_summary(difference: NodeDifference) -> str:
    """One-line summary of a row's attribute differences."""
    if difference.attributes:
        return ", ".join(item.attribute for item in difference.attributes)
    return difference.note


def difference_row(difference: NodeDifference) -> list[str]:
    """Table cells for one difference, in :data:`_COLUMNS` order."""
    return [
        kind_label(difference.kind),
        difference.browse_path or "—",
        difference.node_class or "—",
        difference.reference_node_id or "—",
        difference.candidate_node_id or "—",
        attribute_summary(difference),
    ]


def difference_payload(difference: NodeDifference) -> str:
    """Full JSON of one difference for the details pane (attribute values included)."""
    return json.dumps(difference.to_dict(), indent=2, ensure_ascii=False, default=str)


def filtered_differences(result: ComparisonResult, kind: str) -> list[NodeDifference]:
    """Rows for the selected bucket (``all`` keeps every difference)."""
    items = result.differences
    if kind and kind != FILTER_ALL:
        items = [item for item in items if item.kind == kind]
    return items


def comparison_headline(result: ComparisonResult) -> str:
    verdict = "No difference found" if result.is_equal else f"{result.difference_count} difference(s) found"
    parts = [
        verdict,
        f"matched {result.matched}",
        f"missing {len(result.missing_in_candidate)}",
        f"extra {len(result.extra_in_candidate)}",
        f"changed {len(result.changed)}",
        f"not comparable {len(result.not_comparable)}",
    ]
    if result.ignored:
        parts.append(f"ignored {result.ignored}")
    if result.roots_differ:
        # Before the namespace scope: a different start NodeId is the reason a
        # whole subtree can look like hundreds of missing/extra nodes.
        parts.append("different start NodeIds")
    if result.excluded_namespace_uris:
        parts.append(f"scope excludes {len(result.excluded_namespace_uris)} namespace(s)")
    if result.namespace_differences:
        parts.append(f"namespace differences {len(result.namespace_differences)}")
    if result.reference_differences:
        parts.append(f"reference differences {len(result.reference_differences)}")
    return " · ".join(parts)


def comparison_warnings_text(result: ComparisonResult) -> str:
    return "\n".join(f"• {warning}" for warning in result.warnings)


def split_list(text: str) -> frozenset[str]:
    """Comma- or newline-separated values from one edit field."""
    parts = text.replace("\n", ",").split(",")
    return frozenset(part.strip() for part in parts if part.strip())


def split_node_id_list(text: str) -> frozenset[str]:
    """Comma- or newline-separated NodeIds from one edit field."""
    return split_list(text)


def ask_namespace_scope(
    parent: QWidget | None,
    namespaces: list[tuple[int, str]],
    excluded: frozenset[str],
) -> list[str] | None:
    """Ask which namespaces to leave out of the comparison.

    Returns the checked URIs, or ``None`` when the operator cancelled. Module-level
    so a test can stub the dialog instead of driving it, the same way the guarded
    write path stubs its confirmation.
    """
    dialog = NamespaceScopeDialog(namespaces, excluded, parent)
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.excluded_uris()
    finally:
        dialog.deleteLater()


# -- widget ----------------------------------------------------------------


class CompareTab(QWidget):
    """Compare the address spaces of two existing sessions (read-only)."""

    #: Status-bar message (text, timeout in ms).
    message = Signal(str, int)
    #: One-line summary for the shared "Logs & reports" tab.
    report = Signal(str)

    def __init__(
        self,
        runner: AsyncRunner,
        settings: AppSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._settings = settings
        self._sessions: list[tuple[Any, str]] = []
        self._handle: TaskHandle | None = None
        self._result: ComparisonResult | None = None
        #: Saved JSON export per side (used when the combo selects FILE_SOURCE).
        self._file_paths: dict[str, str | None] = {"reference": None, "candidate": None}
        #: Namespace table of a saved side, read once per path (`[(index, uri)]`).
        self._file_namespaces: dict[str, list[tuple[int, str]]] = {}
        #: Last live-session index per side, restored when a file dialog is cancelled.
        self._last_index: dict[str, int] = {"reference": 0, "candidate": 0}

        self._build_ui()
        self._set_busy(False)

    # -- construction ------------------------------------------------------
    def _build_ui(self) -> None:
        # The settings stack changes height: the options row opens, a session title
        # wraps, a saved-side hint appears. A window that is too short for it scrolls
        # the stack instead of squeezing the option grid into itself — Qt compresses
        # rows below their minimum when the page as a whole does not fit, which clips
        # labels and spin boxes (the other tall pages solve it the same way).
        # The actions, the verdict and the result table stay outside the scroll area,
        # so a result is never scrolled out of sight.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self._page_scroll = scroll
        outer.addWidget(scroll, 1)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        title = QLabel("Compare two sessions")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        layout.addWidget(
            TabNotice(
                "Structural comparison of two address spaces; read-only, and a side may be a saved JSON export.",
                "Downloads the address space of both sessions and compares them structurally. Read-only: the "
                "comparison writes, calls and subscribes nothing. Both sessions should use the same identity, "
                "otherwise access levels cannot be compared. Both live sides are downloaded with the same scope "
                "and the same pacing (concurrent Browse requests, nodes per request, per-download time limit); a "
                "side that exceeds its time limit is discarded instead of compared. A saved file keeps the scope "
                "it was downloaded with, so the result names both start NodeIds and warns when they differ. The "
                "namespace scope can leave whole namespaces out of the comparison; the result then names them "
                "and counts the nodes it did not compare, so an equal result is never read as 'everything "
                "matches'. 'Choose…' lists the namespaces the selected sessions report, so a scope can be "
                "picked by name instead of typed as a URI — the exclusion itself is always by URI, because "
                "`[n]` indexes are session-local. Start NodeIds, node budgets, "
                "the download pacing and the advanced comparison settings "
                "are behind 'Download & options', whose toggle names every value that is not at its default. A "
                "side can also be a saved JSON export (Export tab → Export JSON…), which needs no connection.",
            )
        )

        sessions_box = QGroupBox("Sessions")
        sessions_layout = QFormLayout(sessions_box)
        reference_row = QHBoxLayout()
        self.reference_combo = QComboBox()
        self.reference_combo.setMinimumWidth(320)
        self.candidate_combo = QComboBox()
        self.candidate_combo.setMinimumWidth(320)
        self.swap_button = QPushButton("Swap")
        self.swap_button.setToolTip("Exchange the reference and the candidate")
        self.swap_button.clicked.connect(self._on_swap)
        reference_row.addWidget(self.reference_combo, 1)
        sessions_layout.addRow("Reference (baseline):", reference_row)
        candidate_row = QHBoxLayout()
        candidate_row.addWidget(self.candidate_combo, 1)
        candidate_row.addWidget(self.swap_button)
        sessions_layout.addRow("Candidate (new device):", candidate_row)
        self.reference_combo.currentIndexChanged.connect(lambda _index: self._on_source_changed("reference"))
        self.candidate_combo.currentIndexChanged.connect(lambda _index: self._on_source_changed("candidate"))
        # ``activated`` also fires when the entry that is already current is chosen
        # again, which is how the operator replaces a document.
        self.reference_combo.activated.connect(lambda _index: self._on_source_activated("reference"))
        self.candidate_combo.activated.connect(lambda _index: self._on_source_activated("candidate"))
        layout.addWidget(sessions_box)

        # What defines the verdict stays visible: the tolerance and the namespace
        # scope change what "equal" means, so they are never hidden.
        self.tolerance_combo = QComboBox()
        for value, label in TOLERANCE_LABELS:
            self.tolerance_combo.addItem(label, value)
        self.tolerance_combo.setToolTip(
            "Attributes that define equivalence. 'device' also reads and compares the device attributes "
            "(write masks, historizing, permissions, type definitions, method signatures)."
        )
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("all namespaces", "all")
        self.scope_combo.addItem("exclude the OPC UA standard namespace", "exclude_standard")
        self.scope_combo.addItem("exclude these namespace URIs…", "custom")
        self.scope_combo.setToolTip(
            "Namespaces left out of the comparison on both sides. Excluding a namespace removes its nodes "
            "from matching; the result names what was excluded and how many nodes were not compared."
        )
        self.scope_edit = QLineEdit()
        self.scope_edit.setPlaceholderText("urn:example:plant, http://opcfoundation.org/UA/")
        self.scope_edit.setToolTip(
            "Namespace URIs to exclude (comma separated); indexes differ per session, so the URI is what "
            "is compared. Pick a known one with the list on the right instead of typing it."
        )
        self.scope_edit.setMinimumWidth(180)
        # Only the "custom" mode has anything to type, so the field does not take
        # width (or the operator's attention) until it is selected.
        self.scope_edit.setEnabled(False)
        self.scope_edit.setVisible(False)
        self.scope_choose_btn = QPushButton("Choose…")
        self.scope_choose_btn.setToolTip(
            "Check the namespaces to leave out of the comparison. The list is built from the selected "
            "sessions; the bracketed index is that session's own numbering and is not what is excluded."
        )
        self.scope_choose_btn.setVisible(False)
        self.scope_choose_btn.clicked.connect(self._on_choose_namespaces)
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)

        # Everything else is a secondary setting. The toggle names whatever is not at
        # its default, so a collapsed row can never shape a request silently.
        self.options = OptionsRow("Download & options")

        essentials = QHBoxLayout()
        essentials.addWidget(QLabel("Tolerance:"))
        essentials.addWidget(self.tolerance_combo)
        essentials.addSpacing(14)
        essentials.addWidget(QLabel("Namespace scope:"))
        essentials.addWidget(self.scope_combo, 2)
        essentials.addWidget(self.scope_edit, 2)
        essentials.addWidget(self.scope_choose_btn)
        essentials.addStretch(1)
        essentials.addWidget(self.options.toggle)
        layout.addLayout(essentials)

        self.roots_edit = QLineEdit("i=85")
        self.roots_edit.setToolTip(
            "Start NodeIds, comma separated (default i=85 = Objects folder). Applies to a side that is "
            "downloaded; a saved file keeps the scope it was exported with, and the result names both."
        )
        self.max_nodes_spin = QSpinBox()
        self.max_nodes_spin.setRange(0, 1_000_000)
        self.max_nodes_spin.setValue(0)
        self.max_nodes_spin.setSpecialValueText("unlimited")
        self.max_nodes_spin.setToolTip(
            "Node budget per side. A truncated side cannot be compared, so the default is unlimited."
        )
        self.concurrency_spin = QSpinBox()
        self.concurrency_spin.setRange(1, MAX_TRAVERSAL_CONCURRENCY)
        self.concurrency_spin.setValue(DEFAULT_CONCURRENCY)
        self.concurrency_spin.setToolTip(
            "Concurrent Browse requests per side. A device with a low concurrent-request limit "
            "answers BadTooManyOperations/BadServerTooBusy; ask it one at a time instead."
        )
        self.batch_size_spin = QSpinBox()
        self.batch_size_spin.setRange(1, MAX_TRAVERSAL_BATCH_SIZE)
        self.batch_size_spin.setValue(DEFAULT_BATCH_SIZE)
        self.batch_size_spin.setToolTip(
            "Nodes per Browse request. One failed request marks every node in it as not comparable, "
            "so a smaller batch keeps a single timeout from turning into 50 difference rows."
        )
        self.download_timeout_spin = QDoubleSpinBox()
        self.download_timeout_spin.setDecimals(0)
        self.download_timeout_spin.setRange(0.0, MAX_COMPARE_DOWNLOAD_TIMEOUT)
        self.download_timeout_spin.setSingleStep(30.0)
        self.download_timeout_spin.setValue(DEFAULT_COMPARE_DOWNLOAD_TIMEOUT)
        self.download_timeout_spin.setSuffix(" s")
        self.download_timeout_spin.setSpecialValueText("no limit")
        self.download_timeout_spin.setToolTip(
            "Wall-clock limit for each side's download. A side that does not finish in time is "
            "discarded and the comparison is not run, so the default is no limit."
        )
        self.references_check = QCheckBox("Also compare the reference graph")
        self.ignore_edit = QLineEdit()
        self.ignore_edit.setPlaceholderText("i=2258, ns=2;s=SerialNumber")
        self.ignore_edit.setToolTip("Nodes expected to differ (current time, counters, serial numbers)")
        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText("ns=2;s=Setpoint")
        self.value_edit.setToolTip(
            "Compare the values of these nodes (status, type, payload). Values are read only for them."
        )
        self.all_values_check = QCheckBox("Compare the value of every variable")
        self.all_values_check.setToolTip(
            "Compare the value of every matched Variable/VariableType (reads all values during the "
            "download); a value missing on one side is a difference."
        )
        self.float_tolerance_spin = QDoubleSpinBox()
        self.float_tolerance_spin.setDecimals(6)
        self.float_tolerance_spin.setRange(0.0, 1_000_000.0)
        self.float_tolerance_spin.setSingleStep(0.1)
        self.float_tolerance_spin.setToolTip("Absolute tolerance for compared numbers; 0 means exact")
        # Numeric fields keep their own width, so the row reads as label/field pairs
        # instead of five stretched spin boxes.
        for spin in (
            self.max_nodes_spin,
            self.concurrency_spin,
            self.batch_size_spin,
            self.download_timeout_spin,
            self.float_tolerance_spin,
        ):
            spin.setMaximumWidth(160)

        options_panel = QWidget()
        options_grid = QGridLayout(options_panel)
        options_grid.setContentsMargins(0, 4, 0, 4)
        options_grid.setHorizontalSpacing(10)
        options_grid.setVerticalSpacing(10)
        options_grid.addWidget(QLabel("Start NodeIds:"), 0, 0)
        options_grid.addWidget(self.roots_edit, 0, 1, 1, 3)
        options_grid.addWidget(QLabel("Maximum nodes per side:"), 1, 0)
        options_grid.addWidget(self.max_nodes_spin, 1, 1)
        options_grid.addWidget(QLabel("Concurrent Browse requests:"), 1, 2)
        options_grid.addWidget(self.concurrency_spin, 1, 3)
        options_grid.addWidget(QLabel("Nodes per Browse request:"), 2, 0)
        options_grid.addWidget(self.batch_size_spin, 2, 1)
        options_grid.addWidget(QLabel("Time limit per download:"), 2, 2)
        options_grid.addWidget(self.download_timeout_spin, 2, 3)
        options_grid.addWidget(self.references_check, 3, 1)
        options_grid.addWidget(self.all_values_check, 3, 3)
        options_grid.addWidget(QLabel("Ignore (comma separated):"), 4, 0)
        options_grid.addWidget(self.ignore_edit, 4, 1, 1, 3)
        options_grid.addWidget(QLabel("Compare values of:"), 5, 0)
        options_grid.addWidget(self.value_edit, 5, 1, 1, 3)
        options_grid.addWidget(QLabel("Float tolerance:"), 6, 0)
        options_grid.addWidget(self.float_tolerance_spin, 6, 1)
        options_grid.setColumnStretch(1, 1)
        options_grid.setColumnStretch(3, 1)
        # The grid keeps its natural height: a short window shrinks the result table
        # (which scrolls) instead of squeezing rows into each other.
        options_panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.options.widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.options.add_widget(options_panel, 1)
        layout.addWidget(self.options.widget)
        # Opening the row can make the page taller than its viewport, so bring the row
        # into view instead of leaving it below the fold.
        self.options.toggle.toggled.connect(self._reveal_options)

        for signal in (
            self.roots_edit.textChanged,
            self.max_nodes_spin.valueChanged,
            self.concurrency_spin.valueChanged,
            self.batch_size_spin.valueChanged,
            self.download_timeout_spin.valueChanged,
            self.references_check.toggled,
            self.ignore_edit.textChanged,
            self.value_edit.textChanged,
            self.all_values_check.toggled,
            self.float_tolerance_spin.valueChanged,
        ):
            signal.connect(self._update_options_summary)
        self._update_options_summary()

        buttons = QHBoxLayout()
        self.compare_button = QPushButton("Compare")
        self.compare_button.clicked.connect(self._on_compare)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._on_cancel)
        self.export_html_button = QPushButton("Export HTML report…")
        self.export_html_button.clicked.connect(lambda: self._export("html"))
        self.export_json_button = QPushButton("Export JSON…")
        self.export_json_button.clicked.connect(lambda: self._export("json"))
        buttons.addWidget(self.compare_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        buttons.addWidget(self.export_html_button)
        buttons.addWidget(self.export_json_button)
        outer.addLayout(buttons)

        self.status_label = QLabel("Select two sessions and press Compare.")
        self.status_label.setObjectName("hintLabel")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        self.headline_label = QLabel("")
        self.headline_label.setObjectName("sectionTitle")
        self.headline_label.setWordWrap(True)
        self.headline_label.hide()
        layout.addWidget(self.headline_label)

        self.warnings_label = QLabel("")
        self.warnings_label.setObjectName("hintLabel")
        self.warnings_label.setWordWrap(True)
        self.warnings_label.hide()
        layout.addWidget(self.warnings_label)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet(f"color: {ERROR};")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Show:"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("All differences", FILTER_ALL)
        self.filter_combo.addItem(kind_label(KIND_MISSING_IN_CANDIDATE), KIND_MISSING_IN_CANDIDATE)
        self.filter_combo.addItem(kind_label(KIND_EXTRA_IN_CANDIDATE), KIND_EXTRA_IN_CANDIDATE)
        self.filter_combo.addItem(kind_label(KIND_CHANGED), KIND_CHANGED)
        self.filter_combo.addItem(kind_label(KIND_NOT_COMPARABLE), KIND_NOT_COMPARABLE)
        self.filter_combo.currentIndexChanged.connect(self._populate)
        filter_row.addWidget(self.filter_combo)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter rows (browse path, NodeId, attribute)…")
        self.search_edit.textChanged.connect(self._populate)
        filter_row.addWidget(self.search_edit, 1)
        layout.addLayout(filter_row)

        splitter = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(_COLUMNS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # Kind
        header.setSectionResizeMode(1, QHeaderView.Stretch)  # Browse path
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)  # Node class
        header.setSectionResizeMode(5, QHeaderView.Stretch)  # Attributes
        header.setMinimumSectionSize(80)
        self.table.setColumnWidth(3, _NODE_ID_COLUMN_WIDTH)
        self.table.setColumnWidth(4, _NODE_ID_COLUMN_WIDTH)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.details_view = QPlainTextEdit()
        self.details_view.setReadOnly(True)
        self.details_view.setFont(mono_font())
        self.details_view.setPlaceholderText("Select a row to see its attribute differences.")
        splitter.addWidget(self.table)
        splitter.addWidget(self.details_view)
        splitter.setChildrenCollapsible(False)
        # The result keeps a usable height even when the page has to scroll.
        splitter.setMinimumHeight(280)
        splitter.setSizes([720, 400])
        layout.addWidget(splitter, 1)

        self._rows: list[NodeDifference] = []

    # -- sessions ----------------------------------------------------------
    def set_sessions(self, sessions: list[tuple[Any, str]], descriptions: dict[Any, str] | None = None) -> None:
        """Rebuild the two session selectors; existing selections are kept by identity."""
        previous = (self.reference_combo.currentData(), self.candidate_combo.currentData())
        self._sessions = list(sessions)
        descriptions = descriptions or {}
        for side, combo in self._combos():
            combo.blockSignals(True)
            combo.clear()
            for workspace, title in self._sessions:
                combo.addItem(title, workspace)
                if workspace in descriptions:
                    combo.setItemData(combo.count() - 1, descriptions[workspace], Qt.ToolTipRole)
            combo.addItem(self._file_item_text(side), FILE_SOURCE)
            combo.blockSignals(False)

        if not self._sessions:
            self.status_label.setText("No session is open. Open one with File → New connection.")
            self.compare_button.setEnabled(False)
            return

        self.compare_button.setEnabled(True)
        self._restore_selection(previous)
        self.status_label.setText(
            "Both sides are downloaded again so the comparison uses one scope and one point in time."
        )

    def _combos(self) -> tuple[tuple[str, QComboBox], tuple[str, QComboBox]]:
        return (("reference", self.reference_combo), ("candidate", self.candidate_combo))

    def _combo(self, side: str) -> QComboBox:
        return self.reference_combo if side == "reference" else self.candidate_combo

    def _file_item_text(self, side: str) -> str:
        path = self._file_paths[side]
        if path:
            # Name the format, because a JSON export and a NodeSet2 model answer
            # different questions ("what did the device say" vs "what does it claim").
            kind = "NodeSet2" if Path(path).suffix.lower() == ".xml" else "Saved JSON"
            return f"{kind}: {Path(path).name}"
        return "Saved JSON or NodeSet2 file…"

    def _on_source_changed(self, side: str) -> None:
        """Track the selection; the document itself is chosen on *activation*."""
        combo = self._combo(side)
        if combo.currentData() == FILE_SOURCE:
            # The file dialog follows on ``activated``; a re-pick of the entry that is
            # already current changes no index, so it cannot be handled here.
            return
        self._file_paths[side] = None
        self._last_index[side] = max(0, combo.currentIndex())
        # The document is no longer used, so its name leaves the entry again.
        combo.setItemText(combo.count() - 1, self._file_item_text(side))

    def _on_source_activated(self, side: str) -> None:
        """Open the file dialog when the saved-document entry is activated."""
        if self._combo(side).currentData() == FILE_SOURCE:
            self._choose_document(side)

    def _choose_document(self, side: str) -> None:
        """Ask for a document; cancelling keeps the side that is in effect."""
        combo = self._combo(side)
        start = self._file_paths[side] or (self._settings.last_export_dir if self._settings else "") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Saved address space for the {side}",
            start,
            "Address-space files (*.json *.xml);;JSON export (*.json);;NodeSet2 model (*.xml);;All files (*)",
        )
        combo.blockSignals(True)
        try:
            if not path:
                if not self._file_paths[side]:
                    # Nothing was chosen yet, so the session stays selected.
                    combo.setCurrentIndex(self._last_index[side])
                return
            self._file_paths[side] = path
            combo.setItemText(combo.currentIndex(), self._file_item_text(side))
            combo.setItemData(combo.currentIndex(), path, Qt.ToolTipRole)
        finally:
            combo.blockSignals(False)
        self._read_file_namespaces(path)
        self.status_label.setText(
            f"The {side} side is the saved file {path}; only the other side is downloaded."
        )

    def _source(self, side: str) -> tuple[Any | None, str | None]:
        """Resolve one side into ``(workspace, None)`` or ``(None, document path)``."""
        data = self._combo(side).currentData()
        if data == FILE_SOURCE:
            return None, self._file_paths[side]
        if data is None:
            return None, None
        return data, None

    def _restore_selection(self, previous: tuple[Any, Any]) -> None:
        for _side, combo in self._combos():
            combo.blockSignals(True)
        try:
            for side, combo, wanted in zip(
                ("reference", "candidate"), (self.reference_combo, self.candidate_combo), previous, strict=True
            ):
                if wanted == FILE_SOURCE and self._file_paths[side]:
                    combo.setCurrentIndex(combo.findData(FILE_SOURCE))
                    continue
                index = combo.findData(wanted) if wanted is not None else -1
                combo.setCurrentIndex(index if index >= 0 else 0)
        finally:
            for _side, combo in self._combos():
                combo.blockSignals(False)
        if (
            self.candidate_combo.count() > 2
            and self.candidate_combo.currentIndex() == 0
            and len(self._sessions) > 1
        ):
            self.candidate_combo.setCurrentIndex(1)

    def _on_swap(self) -> None:
        reference = self.reference_combo.currentIndex()
        candidate = self.candidate_combo.currentIndex()
        paths = dict(self._file_paths)
        for _side, combo in self._combos():
            combo.blockSignals(True)
        try:
            self.reference_combo.setCurrentIndex(candidate)
            self.candidate_combo.setCurrentIndex(reference)
            self._file_paths["reference"], self._file_paths["candidate"] = (
                paths["candidate"],
                paths["reference"],
            )
            for side, combo in self._combos():
                if combo.currentData() == FILE_SOURCE:
                    combo.setItemText(combo.currentIndex(), self._file_item_text(side))
                    combo.setItemData(combo.currentIndex(), self._file_paths[side], Qt.ToolTipRole)
        finally:
            for _side, combo in self._combos():
                combo.blockSignals(False)

    # -- inputs ------------------------------------------------------------
    def _roots(self) -> list[str]:
        roots = [part.strip() for part in self.roots_edit.text().replace("\n", ",").split(",") if part.strip()]
        return roots or ["i=85"]

    def _traversal_config(self) -> TraversalConfig:
        values = split_node_id_list(self.value_edit.text())
        compare_all = self.all_values_check.isChecked()
        max_nodes = self.max_nodes_spin.value()
        return TraversalConfig(
            max_nodes=None if max_nodes <= 0 else int(max_nodes),
            concurrency=int(self.concurrency_spin.value()),
            batch_size=int(self.batch_size_spin.value()),
            include_values=bool(values) or compare_all,
            # The device tolerance compares attributes that are not part of the data
            # model, so the download has to read them - otherwise the comparison would
            # report "not compared" for every node.
            include_device_attributes=str(self.tolerance_combo.currentData() or "") == "device",
        ).normalised()

    def _download_timeout(self) -> float:
        """Wall-clock limit for one side's download; ``0`` means no limit."""
        return float(self.download_timeout_spin.value())

    def _reveal_options(self, shown: bool) -> None:
        """Scroll the opened options row into view when the viewport is too short."""
        if shown:
            self._page_scroll.ensureWidgetVisible(self.options.widget, 0, 8)

    def _on_scope_changed(self) -> None:
        custom = str(self.scope_combo.currentData() or "") == "custom"
        self.scope_edit.setEnabled(custom)
        self.scope_edit.setVisible(custom)
        self.scope_choose_btn.setVisible(custom)

    def _known_namespaces(self) -> list[tuple[int, str]]:
        """``(index, uri)`` of every namespace the selected sides report.

        A live session has its table from the connect; a saved side is parsed for it
        once (``_read_file_namespaces``). A URI both know is listed with the live
        session's index, because a file numbers its namespaces differently — the URI
        is what an exclusion is matched on either way.
        """
        indexes: dict[str, int] = {}
        documents: list[str] = []
        for side, _combo in self._combos():
            workspace, document = self._source(side)
            if document:
                documents.append(document)
                continue
            service = getattr(workspace, "service", None)
            for entry in getattr(service, "namespaces", ()) or ():
                uri = str(getattr(entry, "uri", "") or "")
                if uri:
                    indexes.setdefault(uri, int(getattr(entry, "index", 0) or 0))
        for document in documents:
            for index, uri in self._file_namespaces.get(document, ()):
                indexes.setdefault(uri, index)
        return sorted(((index, uri) for uri, index in indexes.items()), key=lambda item: item[1].lower())

    def _read_file_namespaces(self, path: str) -> None:
        """Read a saved side's namespace table once, off the GUI thread.

        The picker can only offer what is known: a saved side has to be parsed for
        its table. Only the table is kept, and only for this path, so selecting the
        same file again costs nothing.
        """
        if path in self._file_namespaces:
            return
        try:
            self._runner.submit_call(
                load_snapshot_file,
                path,
                on_done=lambda snapshot: self._remember_file_namespaces(path, snapshot),
                on_error=lambda message: self.status_label.setText(
                    f"The namespace table of {Path(path).name} could not be read: {message}"
                ),
            )
        except RuntimeError:
            # No worker loop (a harness without one, or shutdown): the table stays
            # unknown, and the URI can still be typed into the field.
            _logger.debug("Namespace table of %s not read: the worker loop is not running.", path)
            return
        self.status_label.setText(f"Reading the namespace table of {Path(path).name}…")

    def _remember_file_namespaces(self, path: str, snapshot: Any) -> None:
        """Keep a saved side's namespace table for the picker."""
        self._file_namespaces[path] = [(int(entry.index), str(entry.uri)) for entry in snapshot.namespaces]
        self.status_label.setText(
            f"{len(snapshot.namespaces)} namespace(s) read from {Path(path).name}; "
            "'Choose…' lists them as well."
        )

    def _namespace_scope_rows(self) -> list[tuple[int, str]]:
        """Picker rows: the known namespaces plus any URI that was typed by hand."""
        known = self._known_namespaces()
        typed = split_list(self.scope_edit.text()) - {uri for _index, uri in known}
        # -1 renders without an index: it is not in a session's namespace table.
        return [*known, *((-1, uri) for uri in sorted(typed))]

    def _on_choose_namespaces(self) -> None:
        """Open the checkbox list and take its answer as the exclusion list."""
        # A list that silently misses a side's namespaces would let the operator
        # exclude less than they think, so wait for the table instead.
        pending: list[str] = []
        for side, _combo in self._combos():
            _workspace, document = self._source(side)
            if document and document not in self._file_namespaces:
                pending.append(document)
        if pending:
            for document in pending:
                self._read_file_namespaces(document)
            self.status_label.setText(
                f"Reading the namespace table of {Path(pending[0]).name}… — press 'Choose…' again when it "
                "is read; the list then includes that file's namespaces."
            )
            return

        chosen = ask_namespace_scope(
            self, self._namespace_scope_rows(), split_list(self.scope_edit.text())
        )
        if chosen is None:
            return
        if chosen:
            self.scope_combo.setCurrentIndex(self.scope_combo.findData("custom"))
            self.scope_edit.setText(", ".join(chosen))
            self.status_label.setText(
                f"{len(chosen)} namespace(s) will be left out of the comparison on both sides."
            )
        else:
            # Nothing left out is the same statement as "all namespaces" — say it that way.
            self.scope_combo.setCurrentIndex(self.scope_combo.findData("all"))
            self.scope_edit.clear()
            self.status_label.setText("No namespace excluded: every namespace is compared.")

    def _update_options_summary(self, *_unused: Any) -> None:
        """Name every non-default option the collapsed row is hiding."""
        self.options.set_active(self._options_summary())

    def _options_summary(self) -> str:
        """Compact list of the download/comparison settings that left their default."""
        parts: list[str] = []
        roots = self.roots_edit.text().strip()
        if roots and roots != "i=85":
            parts.append(f"roots {roots}")
        if self.max_nodes_spin.value() > 0:
            parts.append(f"max {self.max_nodes_spin.value()} node(s)")
        if self.concurrency_spin.value() != DEFAULT_CONCURRENCY:
            parts.append(f"concurrency {self.concurrency_spin.value()}")
        if self.batch_size_spin.value() != DEFAULT_BATCH_SIZE:
            parts.append(f"batch {self.batch_size_spin.value()}")
        if self.download_timeout_spin.value() > 0:
            parts.append(f"time limit {self.download_timeout_spin.value():g} s")
        if self.references_check.isChecked():
            parts.append("reference graph")
        ignored = split_node_id_list(self.ignore_edit.text())
        if ignored:
            parts.append(f"ignore {len(ignored)}")
        values = split_node_id_list(self.value_edit.text())
        if values:
            parts.append(f"values of {len(values)} node(s)")
        if self.all_values_check.isChecked():
            parts.append("all values")
        if self.float_tolerance_spin.value() > 0:
            parts.append(f"float ±{self.float_tolerance_spin.value():g}")
        return ", ".join(parts)

    def _excluded_namespaces(self) -> frozenset[str]:
        """Namespace URIs left out of the comparison (empty = compare every namespace)."""
        mode = str(self.scope_combo.currentData() or "all")
        if mode == "exclude_standard":
            return frozenset({STANDARD_NAMESPACE_URI})
        if mode == "custom":
            return split_list(self.scope_edit.text())
        return frozenset()

    def _comparison_config(self) -> ComparisonConfig:
        return ComparisonConfig(
            tolerance=str(self.tolerance_combo.currentData() or "functional"),
            compare_references=self.references_check.isChecked(),
            value_node_ids=split_node_id_list(self.value_edit.text()),
            compare_all_values=self.all_values_check.isChecked(),
            ignore_node_ids=split_node_id_list(self.ignore_edit.text()),
            excluded_namespace_uris=self._excluded_namespaces(),
            float_tolerance=float(self.float_tolerance_spin.value()),
            max_differences=DEFAULT_MAX_COMPARISON_DIFFERENCES,
        ).normalised()

    # -- run ---------------------------------------------------------------
    def _on_compare(self) -> None:
        reference = self._source("reference")
        candidate = self._source("candidate")
        if reference == (None, None) or candidate == (None, None):
            self._show_error("Choose a session or a saved file (JSON export or NodeSet2) for both sides.")
            return
        for role, (workspace, document) in (("reference", reference), ("candidate", candidate)):
            if document is None and not workspace.service.is_connected:
                self._show_error(f"The {role} session is not connected. Connect it on its Connection tab first.")
                return

        roots = self._roots()
        traversal = self._traversal_config()
        config = self._comparison_config()
        timeout = self._download_timeout()
        self.error_label.hide()
        self._result = None
        self._rows = []
        self.table.setRowCount(0)
        self.details_view.clear()
        self.headline_label.clear()
        self.headline_label.hide()
        self.warnings_label.clear()
        self.warnings_label.hide()
        self._set_busy(True)
        scope_text = (
            " Excluding " + ", ".join(sorted(config.excluded_namespace_uris)) + "."
            if config.excluded_namespace_uris
            else ""
        )
        self.status_label.setText(
            ("Reading both address spaces…" if reference[1] is None and candidate[1] is None
             else "Reading the live side and the saved document…")
            + scope_text
        )

        key = self._runner.new_key()
        progress = self._runner.progress_callback(key)
        self._handle = self._runner.submit(
            lambda: self._compare_sources(
                reference, candidate, roots, traversal, config, progress, download_timeout=timeout
            ),
            key=key,
            on_done=self._on_done,
            on_error=self._on_error,
            on_progress=self._on_progress,
        )

    async def _compare_sources(
        self,
        reference: tuple[Any | None, str | None],
        candidate: tuple[Any | None, str | None],
        roots: list[str],
        traversal: TraversalConfig,
        config: ComparisonConfig,
        progress: Any,
        *,
        download_timeout: float = 0.0,
    ) -> ComparisonResult:
        reference_snapshot = await self._snapshot_of(
            reference, roots, traversal, progress, role="reference", download_timeout=download_timeout
        )
        candidate_snapshot = await self._snapshot_of(
            candidate, roots, traversal, progress, role="candidate", download_timeout=download_timeout
        )
        return compare_address_spaces(reference_snapshot, candidate_snapshot, config)

    async def _snapshot_of(
        self,
        source: tuple[Any | None, str | None],
        roots: list[str],
        traversal: TraversalConfig,
        progress: Any,
        *,
        role: str = "side",
        download_timeout: float = 0.0,
    ) -> Any:
        workspace, document = source
        if document is not None:
            return load_snapshot_file(document)
        download = workspace.service.download(roots, traversal, progress=progress)
        if download_timeout <= 0:
            return await download
        return await await_with_time_limit(
            download,
            download_timeout,
            on_timeout=lambda: DownloadTimeLimitExceeded(
                f"The {role} download did not finish within {float(download_timeout):g} s. "
                "A partial side is never compared, so no comparison was produced. Raise "
                "'Time limit per download', or lower 'Concurrent Browse requests' / "
                "'Nodes per Browse request' for a device that throttles, and run it again."
            ),
        )

    def _on_progress(self, payload: Any) -> None:
        if not isinstance(payload, TraversalProgress):
            return
        self.status_label.setText(
            f"{payload.phase}: {payload.message or 'working'} · {payload.nodes_collected} node(s) collected"
        )

    def _on_done(self, result: ComparisonResult) -> None:
        self._handle = None
        self._set_busy(False)
        self.apply_result(result)

    def _on_error(self, message: str) -> None:
        self._handle = None
        self._set_busy(False)
        self._show_error(f"Comparison failed: {message}")

    def _on_cancel(self) -> None:
        if self._handle is not None:
            self.status_label.setText("Cancelling…")
            self._handle.cancel()
            self._handle = None
            self._set_busy(False)

    # -- results -----------------------------------------------------------
    def apply_result(self, result: ComparisonResult) -> None:
        """Show a completed comparison (also used by tests and by the CLI-only path)."""
        self._result = result
        self.headline_label.setText(comparison_headline(result))
        self.headline_label.setVisible(True)
        self.warnings_label.setText(comparison_warnings_text(result))
        self.warnings_label.setVisible(bool(result.warnings))
        self.status_label.setText(
            "Comparison finished. Select a row to see its attribute differences."
            if not result.is_equal
            else "Comparison finished without differences in the compared scope."
        )
        self._populate()
        self.export_html_button.setEnabled(True)
        self.export_json_button.setEnabled(True)
        one_line = (
            f"Comparison {result.reference_endpoint} → {result.candidate_endpoint}: "
            f"{result.difference_count} difference(s), {result.matched} matched"
        )
        self.report.emit(one_line)
        self.message.emit(one_line, 10000)
        _logger.info(one_line)

    def _populate(self) -> None:
        if self._result is None:
            return
        kind = self.filter_combo.currentData() or FILTER_ALL
        needle = self.search_edit.text().strip().lower()
        rows = filtered_differences(self._result, str(kind))
        if needle:
            rows = [row for row in rows if needle in " ".join(difference_row(row)).lower()]
        self._rows = rows
        self.table.setRowCount(len(rows))
        for position, difference in enumerate(rows):
            for column, text in enumerate(difference_row(difference)):
                item = QTableWidgetItem(text)
                if column == 0:
                    item.setToolTip(_bucket_hint(difference.kind))
                self.table.setItem(position, column, item)
        if rows:
            self.table.selectRow(0)
        else:
            self.details_view.clear()

    def _on_row_selected(self) -> None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            self.details_view.clear()
            return
        position = selected[0].row()
        if 0 <= position < len(self._rows):
            self.details_view.setPlainText(difference_payload(self._rows[position]))

    # -- export ------------------------------------------------------------
    def _default_path(self, suffix: str) -> Path:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        base = Path(self._settings.last_export_dir) if self._settings and self._settings.last_export_dir else Path.home()
        return base / f"comparison-{stamp}.{suffix}"

    def _export(self, kind: str) -> None:
        if self._result is None:
            self._show_error("Run a comparison before exporting a report.")
            return
        filter_text = "HTML report (*.html)" if kind == "html" else "JSON document (*.json)"
        path, _ = QFileDialog.getSaveFileName(self, f"Export {kind.upper()}", str(self._default_path(kind)), filter_text)
        if not path:
            return
        target = Path(path)
        result = self._result
        self.status_label.setText(f"Writing {target.name}…")
        writer = write_comparison_html if kind == "html" else write_comparison_json

        self._runner.submit_call(
            writer,
            result,
            target,
            on_done=lambda report: self._on_export_done(report, target),
            on_error=lambda message: self._show_error(f"Writing the report failed: {message}"),
        )

    def _on_export_done(self, report: Any, target: Path) -> None:
        if self._settings is not None:
            self._settings.last_export_dir = str(target.parent)
        self.status_label.setText(f"Wrote {target}")
        self.report.emit(f"Comparison report written: {target}")
        self.message.emit(f"Comparison report written to {target}.", 8000)

    # -- state -------------------------------------------------------------
    def _set_busy(self, busy: bool) -> None:
        self.compare_button.setEnabled(not busy and bool(self._sessions))
        self.cancel_button.setEnabled(busy)
        self.export_html_button.setEnabled(not busy and self._result is not None)
        self.export_json_button.setEnabled(not busy and self._result is not None)

    def _show_error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.show()
        self.status_label.setText("Comparison not started." if "failed" not in text.lower() else "See the message above.")
        _logger.warning("%s", text)

    def shutdown(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None


def _bucket_hint(kind: str) -> str:
    return {
        KIND_MISSING_IN_CANDIDATE: "Present on the reference, absent on the candidate.",
        KIND_EXTRA_IN_CANDIDATE: "Present on the candidate, absent on the reference.",
        KIND_CHANGED: "Matched node with different functional attributes.",
        KIND_NOT_COMPARABLE: "An attribute or node could not be read on one side — this is not equality.",
    }.get(kind, "")
