"""Versioned JSON and CSV export of one history read (pure).

The **History** tab shows the values of exactly one ``HistoryRead`` - raw or one
aggregate - in a bounded table and as a trend chart. This module turns that one
``HistoryResult`` into the two formats the rest of the project already speaks, so
the values can be attached to a report, loaded by another tool or diffed:

* **JSON** - the versioned document ``opcua-history --json`` prints
  (``format``, ``version``, ``result``); ``result`` is ``HistoryResult.to_dict()``
  with the node, its StatusCode, the read metadata and every value.
* **CSV** - one header row and one row per value, in the columns
  ``opcua-history --csv`` writes.

Both front ends use this module, so the tab and the command can never describe
the same read differently. The writers export exactly the result they are given -
the GUI passes the result its table shows, so the table's bound is the export's
bound - and never read, connect or re-subscribe.
"""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
from typing import Any

from ..errors import ExportError
from ..formatting import flatten_for_csv
from ..models import HistoryResult

#: ``format`` of the history document; the one ``opcua-history --json`` prints.
HISTORY_LOG_FORMAT = "opcua-history"
#: Document version; bump it when the ``result`` shape changes.
FORMAT_VERSION = 1

#: Columns of the history CSV, in table order (the CLI prints this header).
HISTORY_COLUMNS = [
    "source_timestamp",
    "server_timestamp",
    "status",
    "variant_type",
    "value",
]


def history_log_document(result: HistoryResult) -> dict[str, Any]:
    """The canonical document for one read; never a second read."""
    return {
        "format": HISTORY_LOG_FORMAT,
        "version": FORMAT_VERSION,
        "result": result.to_dict(),
    }


def history_log_csv(result: HistoryResult) -> str:
    """The values of one read as CSV text (header included, no BOM, LF line ends)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HISTORY_COLUMNS)
    for snapshot in result.values:
        writer.writerow(
            [
                snapshot.source_timestamp or "",
                snapshot.server_timestamp or "",
                snapshot.status,
                snapshot.variant_type or "",
                flatten_for_csv(snapshot.value),
            ]
        )
    return buffer.getvalue()


def write_history_log(path: str | os.PathLike[str], result: HistoryResult) -> Path:
    """Write one file; ``.csv`` selects CSV, anything else the JSON document."""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.lower() == ".csv":
            target.write_text(history_log_csv(result), encoding="utf-8-sig", newline="")
        else:
            target.write_text(
                json.dumps(history_log_document(result), ensure_ascii=False, indent=2, default=str)
                + "\n",
                encoding="utf-8",
            )
    except OSError as exc:
        raise ExportError(f"Could not write {target}: {exc}") from exc
    return target


__all__ = [
    "FORMAT_VERSION",
    "HISTORY_COLUMNS",
    "HISTORY_LOG_FORMAT",
    "history_log_csv",
    "history_log_document",
    "write_history_log",
]
