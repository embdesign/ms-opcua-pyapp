"""Text formatting helpers shared by exporters, value encoding and the GUI.

This module deliberately imports neither asyncua nor Qt. ``exporters/`` must not
depend on the OPC UA client layer (see ``docs/architecture.md``), so the CSV
formatting it needs lives here rather than in ``opcua.serialize``. The table
clipboard shape (``format_table_text``) lives here for the same reason: the GUI
only hands it the cell texts it already shows.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any


def safe_repr(value: Any, limit: int = 200) -> str:
    """``repr()`` that never raises and never returns more than ``limit`` characters."""
    try:
        text = repr(value)
    except Exception:  # pragma: no cover - pathological __repr__
        text = f"<unrepresentable {type(value).__name__}>"
    return text if len(text) <= limit else text[: limit - 3] + "..."


def flatten_for_csv(value: Any) -> str:
    """Compact single-cell representation used by the CSV exporter."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):  # pragma: no cover - serializer output is JSON-safe
        return safe_repr(value)


def _clipboard_cell(value: Any) -> str:
    """One table cell as a single line (line breaks and tabs flattened)."""
    text = "" if value is None else str(value)
    for mark in ("\r\n", "\r", "\n", "\t"):
        text = text.replace(mark, " ")
    return text


def format_table_text(
    rows: Iterable[Sequence[Any]],
    *,
    headers: Sequence[Any] | None = None,
) -> str:
    """Table rows as tab-separated text for the clipboard (one row per line).

    Cells are joined with a tab and rows with a newline — the shape a spreadsheet
    or a text editor pastes back into columns. An embedded tab or line break in a
    cell becomes a single space, so a value can never shift a column; the view
    stays the place where the exact text is read.
    """
    lines: list[str] = []
    if headers:
        lines.append("\t".join(_clipboard_cell(cell) for cell in headers))
    for row in rows:
        lines.append("\t".join(_clipboard_cell(cell) for cell in row))
    return "\n".join(lines)


def format_duration(seconds: float | None) -> str:
    """Human-readable duration for diagnostics (``3 d 04:05:06`` / ``04:05:06``).

    ``None`` renders as an empty string; negative values are clamped to 0.
    """
    if seconds is None:
        return ""
    total = max(0, int(round(float(seconds))))
    days, remainder = divmod(total, 86_400)
    hours, remainder = divmod(remainder, 3_600)
    minutes, secs = divmod(remainder, 60)
    clock = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{days} d {clock}" if days else clock


def split_uris(text: str) -> list[str]:
    """Split an operator-entered filter into non-empty application URIs.

    Accepts the separators an operator is likely to type (comma, semicolon,
    newline, tab), trims each entry and drops empty ones. Lives here rather than
    in the FindServers dialog so it can be tested without Qt.
    """
    separators = [",", ";", "\n", "\t"]
    parts = [text or ""]
    for separator in separators:
        parts = [piece for part in parts for piece in part.split(separator)]
    return [part.strip() for part in parts if part.strip()]
