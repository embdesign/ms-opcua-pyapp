"""Unit tests for the shared history export (no network, no Qt)."""

from __future__ import annotations

import json

import pytest

from opcua_explorer import cli_history
from opcua_explorer.errors import ExportError
from opcua_explorer.exporters.history_log import (
    HISTORY_COLUMNS,
    history_log_csv,
    history_log_document,
    write_history_log,
)
from opcua_explorer.models import HistoryResult, ValueSnapshot


def _result() -> HistoryResult:
    return HistoryResult(
        node_id="ns=2;s=Temperature",
        status="Good",
        historizing=True,
        pages=1,
        values=[
            ValueSnapshot(value=21.5, status="Good", source_timestamp="2026-11-21T10:00:00.000Z"),
            ValueSnapshot(value=22.0, status="Good", source_timestamp="2026-11-21T10:00:01.000Z"),
        ],
    )


def test_document_is_versioned_and_carries_the_whole_result() -> None:
    document = history_log_document(_result())
    assert document["format"] == "opcua-history"
    assert document["version"] == 1
    assert document["result"]["node_id"] == "ns=2;s=Temperature"
    assert document["result"]["pages"] == 1
    assert len(document["result"]["values"]) == 2


def test_csv_has_the_column_header_and_one_row_per_value() -> None:
    text = history_log_csv(_result())
    lines = text.splitlines()
    assert lines[0] == ",".join(HISTORY_COLUMNS)
    assert len(lines) == 3
    assert lines[1].startswith("2026-11-21T10:00:00.000Z,")
    assert lines[1].endswith(",21.5")
    assert text.endswith("\n")


def test_the_cli_prints_exactly_this_document_and_csv(capsys) -> None:
    """One shape: the tab and ``opcua-history`` share these writers."""
    result = _result()
    cli_history._print_result(result, as_json=True, as_csv=False)
    assert json.loads(capsys.readouterr().out) == history_log_document(result)

    cli_history._print_result(result, as_json=False, as_csv=True)
    assert capsys.readouterr().out == history_log_csv(result)


def test_write_json_uses_the_document_and_csv_uses_the_rows(tmp_path) -> None:
    result = _result()
    json_path = write_history_log(tmp_path / "history.json", result)
    assert json.loads(json_path.read_text(encoding="utf-8")) == history_log_document(result)

    # The parent folder is created; the CSV is UTF-8 with BOM like the other exports.
    csv_path = write_history_log(tmp_path / "exports" / "history.csv", result)
    rows = csv_path.read_text(encoding="utf-8-sig").splitlines()
    assert rows[0] == ",".join(HISTORY_COLUMNS)
    assert len(rows) == 3


def test_write_reports_an_unwritable_target(tmp_path) -> None:
    with pytest.raises(ExportError, match="Could not write"):
        write_history_log(tmp_path, _result())
