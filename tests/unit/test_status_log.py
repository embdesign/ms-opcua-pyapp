"""Unit tests for the shared server-snapshot export (no network, no Qt)."""

from __future__ import annotations

import json

import pytest

from opcua_explorer import cli_status
from opcua_explorer.errors import ExportError
from opcua_explorer.exporters.status_log import (
    FORMAT_VERSION,
    STATUS_LOG_FORMAT,
    status_log_document,
    write_status_log,
)
from opcua_explorer.models import ServerStatusSnapshot


def _snapshot() -> ServerStatusSnapshot:
    return ServerStatusSnapshot(
        state="Running",
        uptime_seconds=42.0,
        counters={"CurrentSessionCount": 1},
        limits={"MaxNodesPerRead": 10000},
        not_provided=["CurrentSessionCount"],
        unavailable={"State": "BadInternalError"},
    )


def test_document_is_versioned_and_carries_the_whole_snapshot() -> None:
    document = status_log_document(_snapshot())
    assert document["format"] == "opcua-status"
    assert document["version"] == 1
    assert document["status"]["state"] == "Running"
    assert document["status"]["limits"]["MaxNodesPerRead"] == 10000
    assert document["status"]["not_provided"] == ["CurrentSessionCount"]
    assert document["status"]["unavailable"] == {"State": "BadInternalError"}


def test_the_cli_prints_exactly_this_document_and_the_text(capsys) -> None:
    """One shape: the tab and ``opcua-status`` share this writer."""
    snapshot = _snapshot()
    cli_status._print_snapshot(snapshot, as_json=True, limits_only=False)
    assert json.loads(capsys.readouterr().out) == status_log_document(snapshot)

    cli_status._print_snapshot(snapshot, as_json=False, limits_only=False)
    assert "Server Running" in capsys.readouterr().out


def test_the_cli_keeps_the_document_format_names() -> None:
    assert cli_status.FORMAT == STATUS_LOG_FORMAT == "opcua-status"
    assert cli_status.FORMAT_VERSION == FORMAT_VERSION


def test_write_creates_the_parent_folder_and_the_document(tmp_path) -> None:
    snapshot = _snapshot()
    target = write_status_log(tmp_path / "snapshots" / "status.json", snapshot)
    assert json.loads(target.read_text(encoding="utf-8")) == status_log_document(snapshot)


def test_write_reports_an_unwritable_target(tmp_path) -> None:
    with pytest.raises(ExportError, match="Could not write"):
        write_status_log(tmp_path, _snapshot())
