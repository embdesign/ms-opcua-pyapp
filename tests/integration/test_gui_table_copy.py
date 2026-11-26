"""Headless GUI test for copying rows out of the read-only tables."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTableWidgetItem, QTableWidgetSelectionRange

from opcua_explorer.config import AppSettings, TrustStore
from opcua_explorer.gui.async_runner import AsyncRunner
from opcua_explorer.gui.main_window import MainWindow
from opcua_explorer.models import AttributeResult, DiscoveryResult, EndpointInfo
from opcua_explorer.opcua.client_service import OpcUaService

_REFERENCES = [
    ("Forward", "HasComponent", "PSU8600", "ns=3;i=100000", "Object"),
    ("Forward", "HasComponent", "Module 1", "ns=3;i=100001", "Object"),
    ("Inverse", "Organizes", "PSU8600", "ns=3;i=100002", "Object"),
]


def _reference(direction: str, kind: str, target: str, node_id: str, node_class: str) -> SimpleNamespace:
    return SimpleNamespace(
        direction=direction,
        reference_type_name=kind,
        reference_type=kind,
        target_display_name=target,
        target_browse_name=target,
        target_node_id=node_id,
        target_node_class=node_class,
    )


def _window(tmp_path, qapp) -> MainWindow:
    runner = AsyncRunner()
    service = OpcUaService(trust_store=TrustStore(tmp_path / "trust.json"))
    window = MainWindow(runner, service, AppSettings())
    window.show()
    window.activateWindow()
    qapp.processEvents()
    return window


def _press_copy(qapp, window: MainWindow, table) -> None:
    """Deliver Ctrl+C the way the platform does: to the window, not the widget.

    A key event handed straight to the widget bypasses Qt's shortcut map, so the
    QAction shortcut would never be exercised. The table must be the visible
    details page: a hidden widget cannot take focus, and a window-scoped
    shortcut only fires while its widget holds the focus.
    """
    window.activateWindow()
    qapp.processEvents()
    table.setFocus()
    qapp.processEvents()
    QTest.keyClick(table.window().windowHandle(), Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()


def test_references_table_copies_the_whole_selection_as_tsv(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.browser_tab
        window.show_tab(tab)
        tab._fill_references([_reference(*entry) for entry in _REFERENCES])
        table = tab.references_table
        tab.details_tabs.setCurrentWidget(table)
        table.selectAll()
        _press_copy(qapp, window, table)

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines[0].split("\t") == [
            "Direction",
            "Reference type",
            "Target",
            "Target NodeId",
            "Node class",
        ], lines
        assert len(lines) == 1 + len(_REFERENCES), lines
        assert lines[2].split("\t") == ["Forward", "HasComponent", "Module 1", "ns=3;i=100001", "Object"]
        assert "Copied 3 row(s) × 5 column(s)" in tab.status_label.text()
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_one_selected_column_copies_only_that_column(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.browser_tab
        window.show_tab(tab)
        tab._fill_references([_reference(*entry) for entry in _REFERENCES])
        table = tab.references_table
        tab.details_tabs.setCurrentWidget(table)
        # Select the Target NodeId column only (what "copy the targets" needs).
        table.setRangeSelected(QTableWidgetSelectionRange(0, 3, table.rowCount() - 1, 3), True)
        assert table.selectionModel().selectedIndexes()
        _press_copy(qapp, window, table)

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines == ["Target NodeId", "ns=3;i=100000", "ns=3;i=100001", "ns=3;i=100002"], lines
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_copy_all_rows_copies_the_attributes_table_without_a_selection(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.browser_tab
        window.show_tab(tab)
        tab._fill_attributes(
            [
                AttributeResult(attribute="NodeId", value="ns=3;i=100000", status="Good"),
                AttributeResult(attribute="BrowseName", value="PSU8600", status="Good"),
            ]
        )
        table = tab.attributes_table
        table.clearSelection()

        copy_all = [action for action in table.actions() if action.text() == "Copy all rows"]
        assert copy_all, [action.text() for action in table.actions()]
        copy_all[0].trigger()
        qapp.processEvents()

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines == [
            "Attribute\tValue\tStatus",
            "NodeId\tns=3;i=100000\tGood",
            "BrowseName\tPSU8600\tGood",
        ], lines
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def _endpoint(url: str, policy: str, mode: str, level: int) -> EndpointInfo:
    return EndpointInfo(
        endpoint_url=url,
        security_policy_uri=f"http://opcfoundation.org/UA/SecurityPolicy#{policy}",
        security_policy_label=policy,
        security_mode=mode,
        security_level=level,
        token_types=["Anonymous", "UserName"],
    )


def test_advertised_endpoints_copy_all_rows_without_a_connection(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.connection_tab
        window.show_tab(tab)
        tab._fill_endpoints(
            DiscoveryResult(
                endpoint_url="opc.tcp://192.168.20.2:4840",
                endpoints=[
                    _endpoint("opc.tcp://192.168.20.2:4840", "Aes128_Sha256_RsaOaep", "Sign", 70),
                    _endpoint("opc.tcp://192.168.20.2:4840", "None", "None", 0),
                ],
            )
        )
        table = tab.endpoints_table
        table.clearSelection()

        copy_all = [action for action in table.actions() if action.text() == "Copy all rows"]
        assert copy_all, [action.text() for action in table.actions()]
        copy_all[0].trigger()
        qapp.processEvents()

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines[0].split("\t") == [
            "Endpoint URL",
            "Policy",
            "Mode",
            "Level",
            "Identity tokens",
            "Certificate SHA-256",
        ], lines
        assert len(lines) == 3, lines
        assert lines[1].split("\t")[:4] == ["opc.tcp://192.168.20.2:4840", "Aes128_Sha256_RsaOaep", "Sign", "70"]
        assert "Copied 2 row(s) × 6 column(s)" in tab.endpoints_hint.text()
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_advertised_endpoints_ctrl_c_copies_the_selected_row(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.connection_tab
        window.show_tab(tab)
        tab._fill_endpoints(
            DiscoveryResult(
                endpoint_url="opc.tcp://192.168.20.2:4840",
                endpoints=[
                    _endpoint("opc.tcp://192.168.20.2:4840", "Basic256Sha256", "SignAndEncrypt", 115),
                    _endpoint("opc.tcp://192.168.20.2:4840", "None", "None", 0),
                ],
            )
        )
        table = tab.endpoints_table
        table.selectRow(0)

        _press_copy(qapp, window, table)

        lines = QGuiApplication.clipboard().text().splitlines()
        assert len(lines) == 2, lines
        assert lines[1].split("\t")[1:3] == ["Basic256Sha256", "SignAndEncrypt"]
        assert "Copied 1 row(s) × 6 column(s)" in tab.endpoints_hint.text()
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_server_status_and_diagnostics_tables_copy_their_rows(qapp, tmp_path) -> None:
    window = _window(tmp_path, qapp)
    try:
        tab = window.server_tab
        window.show_tab(tab)
        rows = [("State", "State", "running", "Good"), ("Time", "Uptime", "3 d 04:05:06", "Good")]
        table = tab.values_table
        table.setRowCount(len(rows))
        for index, values in enumerate(rows):
            for column, text in enumerate(values):
                table.setItem(index, column, QTableWidgetItem(text))
        table.selectAll()

        _press_copy(qapp, window, table)

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines[0] == "Group\tItem\tValue\tStatus", lines
        assert lines[1:] == ["State\tState\trunning\tGood", "Time\tUptime\t3 d 04:05:06\tGood"], lines
        assert "Copied 2 row(s) × 4 column(s)" in tab.status_label.text()

        # The monitored-item table is a second, independent copy source.
        monitor = tab.monitor_table
        monitor.setRowCount(1)
        for column, text in enumerate(("ns=2;s=Temperature", "7", "Good", "1000")):
            monitor.setItem(0, column, QTableWidgetItem(text))
        monitor.selectAll()
        copy_all = [action for action in monitor.actions() if action.text() == "Copy all rows"]
        assert copy_all, [action.text() for action in monitor.actions()]
        copy_all[0].trigger()
        qapp.processEvents()

        lines = QGuiApplication.clipboard().text().splitlines()
        assert lines == [
            "NodeId\tServer handle\tStatus\tSampling (ms)",
            "ns=2;s=Temperature\t7\tGood\t1000",
        ], lines
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()
