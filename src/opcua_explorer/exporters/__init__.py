"""File exporters and loaders operating on an :class:`~opcua_explorer.models.AddressSpace`.

This package holds the JSON and CSV writers, the JSON snapshot loader and the
NodeSet2 loader. NodeSet2 *export* lives in ``opcua/nodeset2.py`` instead, because
it needs a live session to resolve dependencies; see ``docs/architecture.md`` for
the approach and its limitations.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..errors import ExportError
from ..models import AddressSpace
from .csv_exporter import CsvExportResult, export_csv
from .json_exporter import JsonExportResult, export_json, snapshot_to_document
from .json_loader import load_json_snapshot, snapshot_from_document
from .nodeset2_loader import load_nodeset2, snapshot_from_nodeset2


def load_snapshot_file(path: str | os.PathLike[str]) -> AddressSpace:
    """Read one saved address-space side, chosen by file type.

    ``.xml`` is a NodeSet2 model file, ``.json`` an exported snapshot. Anything
    else is refused instead of being guessed at: the two formats describe different
    things (a model vs. what a server answered) and a silent guess would produce a
    comparison nobody can explain.
    """
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix == ".xml":
        return load_nodeset2(target)
    if suffix == ".json":
        return load_json_snapshot(target)
    raise ExportError(
        f"{target} is neither a JSON export (.json) nor a NodeSet2 file (.xml)."
    )


__all__ = [
    "CsvExportResult",
    "JsonExportResult",
    "export_csv",
    "export_json",
    "load_json_snapshot",
    "load_nodeset2",
    "load_snapshot_file",
    "snapshot_from_document",
    "snapshot_from_nodeset2",
    "snapshot_to_document",
]
