"""The versioned JSON export of one server-status snapshot (pure).

The **Server** page shows one read-only ``ServerStatus``/``ServerDiagnostics``
snapshot in two tables. This module turns that one ``ServerStatusSnapshot`` into
the document ``opcua-status --json`` prints (``format``, ``version``, ``status``),
so a commissioning record can be filed without copying cells by hand, and the tab
and the command can never describe the same read differently.

There is deliberately **no CSV**: a snapshot is a nested document (counters,
capability limits, the *not provided* and *unavailable* maps), not one row table,
so it has exactly one representation. The writer exports the snapshot it is given
and never reads, connects or subscribes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..errors import ExportError
from ..models import ServerStatusSnapshot

#: ``format`` of the snapshot document; the one ``opcua-status --json`` prints.
STATUS_LOG_FORMAT = "opcua-status"
#: Document version; bump it when ``ServerStatusSnapshot.to_dict()`` changes.
FORMAT_VERSION = 1


def status_log_document(snapshot: ServerStatusSnapshot) -> dict[str, Any]:
    """The canonical document for one snapshot; never a second read."""
    return {
        "format": STATUS_LOG_FORMAT,
        "version": FORMAT_VERSION,
        "status": snapshot.to_dict(),
    }


def write_status_log(
    path: str | os.PathLike[str], snapshot: ServerStatusSnapshot
) -> Path:
    """Write one snapshot file as the versioned JSON document."""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(status_log_document(snapshot), ensure_ascii=False, indent=2, default=str)
            + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"Could not write {target}: {exc}") from exc
    return target


__all__ = [
    "FORMAT_VERSION",
    "STATUS_LOG_FORMAT",
    "status_log_document",
    "write_status_log",
]
