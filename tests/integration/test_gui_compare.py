"""Headless GUI tests for the read-only Compare tab.

Two levels: the pure row/headline helpers (no widgets) and the tab itself fed
with a hand-built result, then one end-to-end run with two connected sessions.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea

from opcua_explorer.compare import (
    KIND_CHANGED,
    KIND_EXTRA_IN_CANDIDATE,
    KIND_MISSING_IN_CANDIDATE,
    STANDARD_NAMESPACE_URI,
    ComparisonConfig,
    compare_address_spaces,
)
from opcua_explorer.config import AppSettings, TrustStore
from opcua_explorer.defaults import DEFAULT_BATCH_SIZE, DEFAULT_CONCURRENCY
from opcua_explorer.exporters import export_json
from opcua_explorer.gui.async_runner import AsyncRunner
from opcua_explorer.gui.main_window import MainWindow
from opcua_explorer.gui.tabs import compare_tab
from opcua_explorer.gui.tabs.compare_tab import (
    FILE_SOURCE,
    FILTER_ALL,
    CompareTab,
    DownloadTimeLimitExceeded,
    ask_namespace_scope,
    comparison_headline,
    comparison_warnings_text,
    difference_payload,
    difference_row,
    filtered_differences,
    split_node_id_list,
)
from opcua_explorer.gui.tabs.namespace_scope_dialog import NamespaceScopeDialog
from opcua_explorer.models import AddressSpace, NamespaceEntry, NodeRecord, TraversalConfig
from opcua_explorer.opcua.client_service import OpcUaService

from .gui_support import connect_window, free_port, start_demo_server, stop_demo_server

NS0 = "http://opcfoundation.org/UA/"
PLANT = "urn:example:plant"


def _node(node_id: str, name: str, **fields: Any) -> NodeRecord:
    values: dict[str, Any] = {
        "node_class": "Variable",
        "data_type": "i=11",
        "value_rank": -1,
        "array_dimensions": [],
        "access_level_names": ["CurrentRead"],
        "user_access_level_names": ["CurrentRead"],
        "type_definition": "i=63",
        "display_name": name,
    }
    values.update(fields)
    return NodeRecord(
        node_id=node_id,
        browse_name=name,
        browse_name_namespace_index=1,
        namespace_uri=PLANT,
        **values,
    )


def _snapshot(endpoint: str, nodes: list[NodeRecord]) -> AddressSpace:
    return AddressSpace(
        endpoint_url=endpoint,
        nodes={record.node_id: record for record in nodes},
        namespaces=[NamespaceEntry(0, NS0), NamespaceEntry(1, PLANT)],
    )


def _result() -> Any:
    reference = _snapshot(
        "opc.tcp://old:4840",
        [_node("ns=1;s=Temperature", "Temperature"), _node("ns=1;s=OnlyOld", "OnlyOld")],
    )
    candidate = _snapshot(
        "opc.tcp://new:4840",
        [_node("ns=1;s=Temperature", "Temperature", node_class="Object", data_type=None), _node("ns=1;s=OnlyNew", "OnlyNew")],
    )
    return compare_address_spaces(reference, candidate, ComparisonConfig())


# -- pure helpers ----------------------------------------------------------


def test_rows_describe_kind_names_and_attributes() -> None:
    result = _result()
    rows = [difference_row(item) for item in result.differences]

    assert rows[0][0] == "missing on the candidate"
    assert rows[0][1] == "OnlyOld"
    assert rows[0][3] == "ns=1;s=OnlyOld"
    assert rows[2][0] == "changed"
    assert rows[2][5] == "NodeClass, DataType"


def test_payload_contains_every_attribute_difference() -> None:
    changed = _result().differences[-1]
    payload = difference_payload(changed)

    assert '"NodeClass"' in payload
    assert '"reference": "Variable"' in payload


def test_headline_reports_counts_and_warnings() -> None:
    result = _result()
    headline = comparison_headline(result)

    assert headline.startswith("3 difference(s) found")
    assert "matched 1" in headline
    assert "missing 1" in headline
    assert "extra 1" in headline
    assert comparison_warnings_text(result) == ""


def test_filter_selects_one_bucket() -> None:
    result = _result()

    assert filtered_differences(result, FILTER_ALL) == result.differences
    missing = filtered_differences(result, KIND_MISSING_IN_CANDIDATE)
    assert [item.kind for item in missing] == [KIND_MISSING_IN_CANDIDATE]
    assert filtered_differences(result, KIND_EXTRA_IN_CANDIDATE)[0].candidate_node_id == "ns=1;s=OnlyNew"
    assert filtered_differences(result, KIND_CHANGED)[0].key == f"{PLANT}|s=Temperature"


def test_node_id_lists_accept_commas_and_newlines() -> None:
    assert split_node_id_list(" i=2258, ns=2;s=Serial\nns=2;s=Counter ") == frozenset(
        {"i=2258", "ns=2;s=Serial", "ns=2;s=Counter"}
    )
    assert split_node_id_list("  ") == frozenset()


# -- widget ----------------------------------------------------------------


def test_tab_shows_rows_and_filters_them(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        tab.set_sessions([(object(), "Session 1"), (object(), "Session 2")])
        assert tab.reference_combo.count() == 3  # two sessions + the saved-document item
        assert tab.candidate_combo.currentIndex() == 1

        tab.apply_result(_result())

        assert tab.table.rowCount() == 3
        assert "3 difference(s) found" in tab.headline_label.text()
        assert tab.export_html_button.isEnabled() is True
        assert '"kind": "missing_in_candidate"' in tab.details_view.toPlainText()

        tab.table.selectRow(2)  # the changed node carries attribute details
        assert "NodeClass" in tab.details_view.toPlainText()

        tab.filter_combo.setCurrentIndex(tab.filter_combo.findData(KIND_CHANGED))
        assert tab.table.rowCount() == 1
        assert tab.table.item(0, 0).text() == "changed"

        tab.search_edit.setText("OnlyNew")
        tab.filter_combo.setCurrentIndex(tab.filter_combo.findData(FILTER_ALL))
        assert tab.table.rowCount() == 1
        assert tab.table.item(0, 1).text() == "OnlyNew"
    finally:
        tab.deleteLater()


def test_tab_reports_an_equal_result_without_rows(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        nodes = [_node("ns=1;s=Temperature", "Temperature")]
        result = compare_address_spaces(
            _snapshot("opc.tcp://old:4840", nodes), _snapshot("opc.tcp://new:4840", nodes)
        )

        tab.apply_result(result)

        assert tab.table.rowCount() == 0
        assert tab.headline_label.text().startswith("No difference found")
        assert tab.warnings_label.isVisible() is False
    finally:
        tab.deleteLater()


def test_tab_exports_json_and_html_reports(qapp, tmp_path, monkeypatch) -> None:
    from PySide6.QtWidgets import QFileDialog

    runner = AsyncRunner()
    runner.start()
    tab = CompareTab(runner)
    try:
        tab.apply_result(_result())
        for kind in ("json", "html"):
            target = tmp_path / f"comparison.{kind}"
            monkeypatch.setattr(
                QFileDialog,
                "getSaveFileName",
                lambda *args, _target=target, **kwargs: (str(_target), ""),
            )
            tab._export(kind)
            deadline = time.monotonic() + 20
            while not target.exists() and time.monotonic() < deadline:
                qapp.processEvents()
                time.sleep(0.03)
            qapp.processEvents()
            assert target.is_file(), tab.status_label.text()
            assert "Wrote" in tab.status_label.text()

        document = json.loads((tmp_path / "comparison.json").read_text(encoding="utf-8"))
        assert document["format"] == "opcua-comparison"
        assert document["difference_count"] == 3
        assert len(document["differences"]) == 3
        assert "OPC UA address-space comparison" in (tmp_path / "comparison.html").read_text(
            encoding="utf-8"
        )
    finally:
        tab.deleteLater()
        runner.stop()


def test_compare_all_values_checkbox_drives_both_configs(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        tab.all_values_check.setChecked(True)
        traversal = tab._traversal_config()
        config = tab._comparison_config()

        assert traversal.include_values is True
        assert config.compare_all_values is True

        tab.all_values_check.setChecked(False)
        assert tab._traversal_config().include_values is False
        assert tab._comparison_config().compare_all_values is False
    finally:
        tab.deleteLater()


class _StubService:
    """Service stand-in: returns a snapshot at once or finishes after ``delay``."""

    is_connected = True

    def __init__(self, snapshot: AddressSpace | None = None, delay: float = 0.0) -> None:
        self._snapshot = snapshot
        self._delay = delay

    async def download(
        self, roots: list[str], traversal: TraversalConfig, *, progress: Any = None
    ) -> AddressSpace:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._snapshot is None:  # pragma: no cover - a cancelled download never gets here
            raise AssertionError("the download stub was only meant to be cancelled")
        return self._snapshot


class _StubWorkspace:
    def __init__(self, snapshot: AddressSpace | None = None, delay: float = 0.0) -> None:
        self.service = _StubService(snapshot, delay)


def test_download_pacing_controls_shape_the_traversal_config(qapp) -> None:
    """A throttling device is asked gently when the operator lowers the pacing."""
    tab = CompareTab(AsyncRunner())
    try:
        assert tab.concurrency_spin.value() == DEFAULT_CONCURRENCY
        assert tab.batch_size_spin.value() == DEFAULT_BATCH_SIZE
        assert tab.download_timeout_spin.value() == 0.0

        tab.concurrency_spin.setValue(1)
        tab.batch_size_spin.setValue(5)
        traversal = tab._traversal_config()

        assert traversal.concurrency == 1
        assert traversal.batch_size == 5
    finally:
        tab.deleteLater()


def test_the_download_and_comparison_options_start_collapsed_and_name_non_defaults(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        # Collapsed with everything at its default: nothing to announce.
        assert tab.options.widget.isHidden() is True
        assert tab.options.toggle_text() == "Download & options ▸"
        # What defines the verdict stays in the working area.
        assert tab.tolerance_combo.isHidden() is False
        assert tab.scope_combo.isHidden() is False

        tab.concurrency_spin.setValue(1)
        tab.batch_size_spin.setValue(10)
        tab.download_timeout_spin.setValue(120.0)
        qapp.processEvents()

        text = tab.options.toggle_text()
        assert "concurrency 1" in text
        assert "batch 10" in text
        assert "time limit 120 s" in text
        assert text.endswith("▸")
        assert tab.options.widget.isHidden() is True

        tab.roots_edit.setText("i=85, ns=2;i=5")
        tab.references_check.setChecked(True)
        tab.ignore_edit.setText("i=2258, ns=2;s=Serial")
        tab.value_edit.setText("ns=2;s=Setpoint")
        tab.all_values_check.setChecked(True)
        tab.float_tolerance_spin.setValue(0.1)
        qapp.processEvents()

        text = tab.options.toggle_text()
        for expected in (
            "roots i=85, ns=2;i=5",
            "reference graph",
            "ignore 2",
            "values of 1 node(s)",
            "all values",
            "float ±0.1",
        ):
            assert expected in text, text

        tab.options.toggle.click()
        assert tab.options.widget.isHidden() is False
        assert tab.options.toggle_text() == "Download & options ▾"
    finally:
        tab.deleteLater()


def test_the_options_panel_keeps_its_height_in_a_short_window(qapp) -> None:
    """A short window shrinks the result table; it must never squeeze the rows together."""
    tab = CompareTab(AsyncRunner())
    try:
        tab.resize(900, 600)
        tab.show()
        qapp.processEvents()
        tab.options.toggle.click()
        qapp.processEvents()

        panel = tab.options.widget.layout().itemAt(0).widget()
        assert panel.height() == panel.sizeHint().height()

        grid = panel.layout()
        rows = [
            (grid.itemAtPosition(row, 1) or grid.itemAtPosition(row, 0)).widget().geometry()
            for row in range(grid.rowCount())
        ]
        for previous, current in zip(rows, rows[1:], strict=False):
            assert current.top() > previous.bottom(), (previous, current)
    finally:
        tab.close()
        tab.deleteLater()


def test_the_settings_scroll_instead_of_squeezing_the_option_grid(qapp) -> None:
    """A long verdict plus an open options row scrolls; it must never clip the grid.

    Regression: the page was the only tall one without a scroll area, so a window of
    about 1100x700 compressed the option rows into each other (labels and spin boxes
    overlapping) as soon as the warnings block and the expanded row were visible.
    """
    tab = CompareTab(AsyncRunner())
    try:
        result = _result()
        result.warnings.extend(
            f"Warning {index}: the comparison scope is narrower than the whole model." for index in range(5)
        )
        tab.apply_result(result)
        tab.resize(1100, 700)
        tab.show()
        qapp.processEvents()
        tab.options.toggle.click()
        qapp.processEvents()

        panel = tab.options.widget.layout().itemAt(0).widget()
        assert panel.height() == panel.sizeHint().height()

        grid = panel.layout()
        rows = [
            (grid.itemAtPosition(row, 1) or grid.itemAtPosition(row, 0)).widget().geometry()
            for row in range(grid.rowCount())
        ]
        for previous, current in zip(rows, rows[1:], strict=False):
            assert current.top() > previous.bottom(), (previous, current)

        scroll = tab.findChild(QScrollArea)
        assert scroll is not None
        assert scroll.verticalScrollBar().maximum() > 0, "the settings stack must scroll when it does not fit"
    finally:
        tab.close()
        tab.deleteLater()


def test_namespace_scope_maps_to_the_comparison_config(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        assert tab._comparison_config().excluded_namespace_uris == frozenset()
        assert tab.scope_edit.isEnabled() is False
        # The URI field only takes width when it has something to hold.
        assert tab.scope_edit.isHidden() is True

        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("exclude_standard"))
        assert tab._comparison_config().excluded_namespace_uris == frozenset({STANDARD_NAMESPACE_URI})
        assert tab.scope_edit.isEnabled() is False
        assert tab.scope_edit.isHidden() is True

        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("custom"))
        assert tab.scope_edit.isEnabled() is True
        assert tab.scope_edit.isHidden() is False
        tab.scope_edit.setText(" urn:example:plant ,\n http://opcfoundation.org/UA/ ")
        assert tab._comparison_config().excluded_namespace_uris == frozenset(
            {"urn:example:plant", STANDARD_NAMESPACE_URI}
        )
    finally:
        tab.deleteLater()


def test_the_namespace_dialog_answers_with_the_checked_uris(qapp) -> None:
    """Checkboxes decide the scope; the answer is URIs, never the session indexes."""
    dialog = NamespaceScopeDialog(
        [(0, STANDARD_NAMESPACE_URI), (3, "SitopProvider"), (4, "urn:example:plant")],
        frozenset({STANDARD_NAMESPACE_URI}),
        None,
    )
    try:
        assert dialog.row_labels()[1] == "[3] SitopProvider"
        assert dialog.excluded_uris() == [STANDARD_NAMESPACE_URI]

        dialog.list.item(1).setCheckState(Qt.Checked)
        assert dialog.excluded_uris() == sorted([STANDARD_NAMESPACE_URI, "SitopProvider"])

        dialog.list.item(0).setCheckState(Qt.Unchecked)
        assert dialog.excluded_uris() == ["SitopProvider"]

        dialog.set_excluded(set())
        assert dialog.excluded_uris() == []
        assert "every namespace is compared" in dialog.summary_label.text()
    finally:
        dialog.deleteLater()


def test_the_namespace_dialog_shows_the_namespaces_a_typed_uri_keeps(qapp) -> None:
    dialog = NamespaceScopeDialog([(-1, "urn:typed:by:hand")], frozenset({"urn:typed:by:hand"}), None)
    try:
        # No index is invented for a URI that is not in a session's namespace table.
        assert dialog.row_labels() == ["urn:typed:by:hand"]
        assert dialog.excluded_uris() == ["urn:typed:by:hand"]
    finally:
        dialog.deleteLater()


def test_the_choose_button_fills_the_exclusion_list(qapp, monkeypatch) -> None:
    tab = CompareTab(AsyncRunner())
    workspace = _StubWorkspace()
    workspace.service.namespaces = [
        NamespaceEntry(0, STANDARD_NAMESPACE_URI),
        NamespaceEntry(3, "SitopProvider"),
    ]
    seen: dict[str, Any] = {}

    def fake(parent: Any, namespaces: list[tuple[int, str]], excluded: frozenset[str]) -> list[str]:
        seen["rows"] = list(namespaces)
        seen["excluded"] = set(excluded)
        return ["SitopProvider"]

    monkeypatch.setattr(compare_tab, "ask_namespace_scope", fake)
    try:
        tab.set_sessions([(workspace, "Session 1"), (workspace, "Session 2")])
        assert tab.scope_choose_btn.isHidden() is True

        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("custom"))
        assert tab.scope_choose_btn.isHidden() is False

        tab.scope_choose_btn.click()

        assert (3, "SitopProvider") in seen["rows"]
        assert seen["excluded"] == set()
        assert tab.scope_edit.text() == "SitopProvider"
        assert tab._comparison_config().excluded_namespace_uris == frozenset({"SitopProvider"})
    finally:
        tab.deleteLater()


def test_clearing_every_namespace_returns_to_all_namespaces(qapp, monkeypatch) -> None:
    tab = CompareTab(AsyncRunner())
    monkeypatch.setattr(compare_tab, "ask_namespace_scope", lambda *_args: [])
    try:
        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("custom"))
        tab.scope_edit.setText("SitopProvider")

        tab.scope_choose_btn.click()

        assert tab.scope_combo.currentData() == "all"
        assert tab.scope_edit.text() == ""
        assert tab._comparison_config().excluded_namespace_uris == frozenset()
    finally:
        tab.deleteLater()


def test_cancelling_the_namespace_dialog_keeps_the_scope(qapp, monkeypatch) -> None:
    tab = CompareTab(AsyncRunner())
    monkeypatch.setattr(compare_tab, "ask_namespace_scope", lambda *_args: None)
    try:
        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("custom"))
        tab.scope_edit.setText("urn:example:plant")

        tab.scope_choose_btn.click()

        assert tab.scope_combo.currentData() == "custom"
        assert tab.scope_edit.text() == "urn:example:plant"
    finally:
        tab.deleteLater()


def _select_file_side(tab: CompareTab, side: str, path: str) -> None:
    """Point one side at a saved file without opening the file dialog."""
    combo = tab.reference_combo if side == "reference" else tab.candidate_combo
    tab._file_paths[side] = path
    combo.blockSignals(True)
    combo.setCurrentIndex(combo.findData(FILE_SOURCE))
    combo.blockSignals(False)


def test_a_saved_side_contributes_its_namespaces_to_the_picker(qapp, tmp_path) -> None:
    """The list must not stop at the live session: a file side has its own table."""
    runner = AsyncRunner()
    runner.start()
    tab = CompareTab(runner)
    workspace = _StubWorkspace()
    workspace.service.namespaces = [NamespaceEntry(0, NS0)]
    target = tmp_path / "old.json"
    export_json(_snapshot("opc.tcp://saved:4840", [_node("ns=1;s=Temperature", "Temperature")]), target)
    try:
        tab.set_sessions([(workspace, "Session 1")])
        _select_file_side(tab, "candidate", str(target))
        assert tab._known_namespaces() == [(0, NS0)]

        tab._read_file_namespaces(str(target))
        deadline = time.monotonic() + 20
        while str(target) not in tab._file_namespaces and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.03)
        qapp.processEvents()

        assert tab._known_namespaces() == [(0, NS0), (1, PLANT)]
        assert "namespace(s) read from old.json" in tab.status_label.text()
    finally:
        tab.deleteLater()
        runner.stop()


def test_a_live_index_wins_over_a_saved_index_for_the_same_uri(qapp) -> None:
    """A file numbers its namespaces differently, so the session's index is shown."""
    tab = CompareTab(AsyncRunner())
    workspace = _StubWorkspace()
    workspace.service.namespaces = [NamespaceEntry(3, PLANT)]
    try:
        tab.set_sessions([(workspace, "Session 1")])
        _select_file_side(tab, "candidate", "/tmp/old.json")
        tab._remember_file_namespaces("/tmp/old.json", _snapshot("nodeset2:old.json", []))

        known = tab._known_namespaces()

        assert (3, PLANT) in known
        assert (1, PLANT) not in known
        assert (0, NS0) in known
    finally:
        tab.deleteLater()


def test_choose_waits_for_a_saved_sides_namespace_table(qapp, monkeypatch) -> None:
    """Excluding less than the operator thinks is worse than one extra click."""
    tab = CompareTab(AsyncRunner())
    opened: list[Any] = []
    scheduled: list[str] = []
    monkeypatch.setattr(compare_tab, "ask_namespace_scope", lambda *_args: opened.append(True) or [])
    try:
        tab.set_sessions([(object(), "Session 1")])
        _select_file_side(tab, "candidate", "/tmp/not-read-yet.xml")
        monkeypatch.setattr(tab, "_read_file_namespaces", scheduled.append)
        tab.scope_combo.setCurrentIndex(tab.scope_combo.findData("custom"))

        tab.scope_choose_btn.click()

        assert scheduled == ["/tmp/not-read-yet.xml"]
        assert opened == []
        assert "press 'Choose…' again" in tab.status_label.text()
    finally:
        tab.deleteLater()


def test_ask_namespace_scope_returns_none_when_the_dialog_is_rejected(qapp, monkeypatch) -> None:
    """The module-level hand-off is what a caller (and these tests) stubs."""

    def reject(self: NamespaceScopeDialog) -> int:
        return 0

    monkeypatch.setattr(NamespaceScopeDialog, "exec", reject)
    assert ask_namespace_scope(None, [(3, "SitopProvider")], frozenset()) is None


def test_the_options_label_shows_a_literal_ampersand(qapp) -> None:
    """A single "&" would become a Qt mnemonic and disappear from the button."""
    tab = CompareTab(AsyncRunner())
    try:
        assert tab.options.toggle_text() == "Download & options ▸"
        assert tab.options.toggle.text() == "Download && options ▸"
    finally:
        tab.deleteLater()


def test_headline_names_the_namespace_scope() -> None:
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    result = compare_address_spaces(
        _snapshot("opc.tcp://old:4840", nodes),
        _snapshot("opc.tcp://new:4840", nodes),
        ComparisonConfig(excluded_namespace_uris=frozenset({STANDARD_NAMESPACE_URI})),
    )

    assert "scope excludes 1 namespace(s)" in comparison_headline(result)


def test_headline_names_a_scope_mismatch() -> None:
    """The one scope difference that looks like hundreds of missing nodes."""
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    reference = _snapshot("opc.tcp://old:4840", nodes)
    candidate = _snapshot("opc.tcp://new:4840", nodes)
    reference.download_roots = ["i=85"]
    candidate.download_roots = ["i=84"]

    result = compare_address_spaces(reference, candidate)

    assert result.is_equal
    assert "different start NodeIds" in comparison_headline(result)
    assert "different start NodeIds" in comparison_warnings_text(result)


def test_a_time_limit_discards_the_reference_side(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        with pytest.raises(DownloadTimeLimitExceeded) as error:
            asyncio.run(
                tab._compare_sources(
                    (_StubWorkspace(delay=5.0), None),
                    (None, None),
                    ["i=85"],
                    TraversalConfig(),
                    ComparisonConfig(),
                    None,
                    download_timeout=0.05,
                )
            )

        assert "reference" in str(error.value)
        assert "no comparison was produced" in str(error.value)
    finally:
        tab.deleteLater()


def test_the_time_limit_applies_to_each_side_separately(qapp) -> None:
    """The candidate gets its own budget; the reference having finished proves nothing."""
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    snapshot = _snapshot("opc.tcp://plc:4840", nodes)
    tab = CompareTab(AsyncRunner())
    try:
        with pytest.raises(DownloadTimeLimitExceeded) as error:
            asyncio.run(
                tab._compare_sources(
                    (_StubWorkspace(snapshot), None),
                    (_StubWorkspace(delay=5.0), None),
                    ["i=85"],
                    TraversalConfig(),
                    ComparisonConfig(),
                    None,
                    download_timeout=0.05,
                )
            )

        assert "candidate" in str(error.value)
    finally:
        tab.deleteLater()


def test_a_generous_time_limit_still_compares_both_sides(qapp) -> None:
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    snapshot = _snapshot("opc.tcp://plc:4840", nodes)
    tab = CompareTab(AsyncRunner())
    try:
        result = asyncio.run(
            tab._compare_sources(
                (_StubWorkspace(snapshot), None),
                (_StubWorkspace(snapshot), None),
                ["i=85"],
                TraversalConfig(),
                ComparisonConfig(),
                None,
                download_timeout=30.0,
            )
        )

        assert result.is_equal, result.summary_text()
        assert result.matched == 1
    finally:
        tab.deleteLater()


def test_session_selectors_follow_the_open_sessions(qapp) -> None:
    tab = CompareTab(AsyncRunner())
    try:
        first, second = object(), object()
        tab.set_sessions([(first, "Session 1")])
        assert tab.reference_combo.count() == 2  # one session + the saved-document item

        tab.set_sessions([(first, "Session 1"), (second, "Session 2")])
        tab.reference_combo.setCurrentIndex(0)
        tab.candidate_combo.setCurrentIndex(1)
        tab.set_sessions([(first, "Session 1"), (second, "Session 2")])
        assert tab.reference_combo.currentData() is first
        assert tab.candidate_combo.currentData() is second

        tab._on_swap()
        assert tab.reference_combo.currentData() is second
        assert tab.candidate_combo.currentData() is first

        tab.set_sessions([])
        assert tab.compare_button.isEnabled() is False
    finally:
        tab.deleteLater()


# -- saved documents -------------------------------------------------------


def test_a_saved_document_can_be_chosen_for_one_side(qapp, tmp_path, monkeypatch) -> None:
    from opcua_explorer.gui.tabs import compare_tab as module

    document = tmp_path / "old.json"
    export_json(_snapshot("opc.tcp://saved:4840", [_node("ns=1;s=Temperature", "Temperature")]), document)
    monkeypatch.setattr(module.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(document), ""))

    tab = CompareTab(AsyncRunner())
    try:
        tab.set_sessions([(object(), "Session 1"), (object(), "Session 2")])
        tab.reference_combo.setCurrentIndex(tab.reference_combo.findData(FILE_SOURCE))
        tab._on_source_activated("reference")

        workspace, path = tab._source("reference")
        assert workspace is None
        assert path == str(document)
        assert tab.reference_combo.currentText() == "Saved JSON: old.json"
        assert tab._source("candidate")[1] is None
    finally:
        tab.deleteLater()


def test_choosing_the_document_entry_again_replaces_the_file(qapp, tmp_path, monkeypatch) -> None:
    """The entry is already current, so only *activation* can open the dialog again."""
    from opcua_explorer.gui.tabs import compare_tab as module

    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    export_json(_snapshot("opc.tcp://saved:4840", nodes), first)
    export_json(_snapshot("opc.tcp://saved:4840", nodes), second)
    answers = [str(first), str(second)]
    monkeypatch.setattr(
        module.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (answers.pop(0), "")
    )

    tab = CompareTab(AsyncRunner())
    try:
        tab.set_sessions([(object(), "Session 1")])
        tab.reference_combo.setCurrentIndex(tab.reference_combo.findData(FILE_SOURCE))
        tab.reference_combo.activated.emit(tab.reference_combo.currentIndex())
        assert tab._source("reference") == (None, str(first))

        # Same entry, same index: only *activation* carries this, and it must still
        # open the dialog (the signal, not the slot, is what a click emits).
        tab.reference_combo.activated.emit(tab.reference_combo.currentIndex())
        assert tab._source("reference") == (None, str(second))
        assert tab.reference_combo.currentText() == "Saved JSON: second.json"
    finally:
        tab.deleteLater()


def test_cancelling_the_document_dialog_keeps_the_session(qapp, monkeypatch) -> None:
    from opcua_explorer.gui.tabs import compare_tab as module

    monkeypatch.setattr(module.QFileDialog, "getOpenFileName", lambda *args, **kwargs: ("", ""))

    tab = CompareTab(AsyncRunner())
    try:
        tab.set_sessions([(object(), "Session 1"), (object(), "Session 2")])
        tab.reference_combo.setCurrentIndex(0)
        tab.reference_combo.setCurrentIndex(tab.reference_combo.findData(FILE_SOURCE))

        tab._on_source_activated("reference")

        # Nothing was chosen, so the session remains the reference side.
        assert tab.reference_combo.currentData() is not FILE_SOURCE
        assert tab._source("reference")[1] is None
    finally:
        tab.deleteLater()


def test_two_saved_documents_compare_without_a_connection(qapp, tmp_path) -> None:
    nodes = [_node("ns=1;s=Temperature", "Temperature")]
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    export_json(_snapshot("opc.tcp://old:4840", nodes), old)
    export_json(_snapshot("opc.tcp://new:4840", nodes), new)

    tab = CompareTab(AsyncRunner())
    try:
        result = asyncio.run(
            tab._compare_sources(
                (None, str(old)),
                (None, str(new)),
                ["i=85"],
                TraversalConfig(),
                ComparisonConfig(),
                None,
            )
        )
        tab.apply_result(result)

        assert result.is_equal, result.summary_text()
        assert tab.table.rowCount() == 0
        assert tab.headline_label.text().startswith("No difference found")
    finally:
        tab.deleteLater()


# -- end to end ------------------------------------------------------------


def test_compare_tab_runs_against_two_connected_sessions(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    port = free_port()
    server = start_demo_server(port)
    runner = AsyncRunner()
    runner.start()
    window = MainWindow(runner, OpcUaService(trust_store=TrustStore(tmp_path / "trust.json")), AppSettings())
    try:
        url = f"opc.tcp://127.0.0.1:{port}"
        connect_window(window, port, qapp)

        second = window.add_session()
        second.connection_tab.url_edit.setText(url)
        second.connection_tab._on_connect()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            qapp.processEvents()
            if second.service.is_connected:
                break
            time.sleep(0.03)
        assert second.service.is_connected, second.connection_tab.error_label.text()

        tab = window.compare_tab
        assert tab.reference_combo.count() == 3  # two sessions + the saved-document item
        tab.reference_combo.setCurrentIndex(0)
        tab.candidate_combo.setCurrentIndex(1)
        tab.max_nodes_spin.setValue(0)  # unlimited: a truncated side cannot be compared
        tab._on_compare()

        deadline = time.monotonic() + 120
        while tab._result is None and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.03)

        assert tab._result is not None, tab.error_label.text()
        assert tab._result.matched > 5
        assert tab._result.is_equal, tab._result.summary_text()
        assert tab.table.rowCount() == 0
        assert tab.headline_label.text().startswith("No difference found")
        assert tab.warnings_label.isVisible() is False
    finally:
        window.shutdown()
        for session_service in window.services:
            runner.run_until_complete(session_service.shutdown, timeout=8.0)
        runner.stop()
        stop_demo_server(server)


def test_a_nodeset2_file_can_be_chosen_for_one_side(qapp, tmp_path, monkeypatch) -> None:
    from opcua_explorer.gui.tabs import compare_tab as module

    model = tmp_path / "device.NodeSet2.xml"
    model.write_text(
        '<UANodeSet xmlns="http://opcfoundation.org/UA/2011/03/UANodeSet.xsd">'
        '<UAVariable NodeId="ns=1;s=Temperature" BrowseName="1:Temperature" DataType="i=11"/>'
        "</UANodeSet>",
        encoding="utf-8",
    )
    monkeypatch.setattr(module.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(model), ""))

    tab = CompareTab(AsyncRunner())
    try:
        tab.set_sessions([(object(), "Session 1")])
        tab.reference_combo.setCurrentIndex(tab.reference_combo.findData(FILE_SOURCE))
        tab._on_source_activated("reference")

        workspace, path = tab._source("reference")
        assert workspace is None
        assert path == str(model)
        # The label names the format, because the two formats answer different questions.
        assert tab.reference_combo.currentText() == "NodeSet2: device.NodeSet2.xml"
    finally:
        tab.deleteLater()


def test_two_nodeset2_files_compare_without_a_connection(qapp) -> None:
    example = Path(__file__).resolve().parents[2] / "examples" / "demo-nodeset2.xml"

    tab = CompareTab(AsyncRunner())
    try:
        result = asyncio.run(
            tab._compare_sources(
                (None, str(example)),
                (None, str(example)),
                ["i=85"],
                TraversalConfig(),
                ComparisonConfig(compare_references=True),
                None,
            )
        )
        assert result.is_equal
        assert result.reference_endpoint == "nodeset2:demo-nodeset2.xml"
    finally:
        tab.deleteLater()
