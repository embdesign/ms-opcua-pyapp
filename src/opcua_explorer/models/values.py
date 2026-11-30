"""Explicit Value-read options and results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..defaults import DEFAULT_READ_MAX_AGE_MS, MAX_READ_MAX_AGE_MS
from .common import iso_utc, utc_now
from .graph import AttributeResult, ValueSnapshot

#: ``TimestampsToReturn`` names this client offers; the server may still return
#: fewer timestamps than asked for.
TIMESTAMPS_TO_RETURN = ("Source", "Server", "Both", "Neither")


@dataclass(slots=True)
class ValueReadOptions:
    """Options of one explicit Value read: a slice, a cache age and timestamps.

    ``index_range`` is a NumericRange string (``"1:3"``, ``"0,2"``) applied to the
    Value attribute; empty means the whole value. ``max_age_ms`` is the protocol
    ``MaxAge``: ``0`` lets the server answer from a cache, the maximum asks for a
    value from the device. ``timestamps`` selects ``TimestampsToReturn``.
    """

    index_range: str = ""
    max_age_ms: int = DEFAULT_READ_MAX_AGE_MS
    timestamps: str = "Both"

    def normalised(self) -> ValueReadOptions:
        name = self.timestamps if self.timestamps in TIMESTAMPS_TO_RETURN else "Both"
        return ValueReadOptions(
            index_range=self.index_range.strip(),
            max_age_ms=max(0, min(int(self.max_age_ms), MAX_READ_MAX_AGE_MS)),
            timestamps=name,
        )

    def label(self) -> str:
        parts = [f"timestamps {self.timestamps}", f"MaxAge {self.max_age_ms} ms"]
        if self.index_range:
            parts.insert(0, f"IndexRange {self.index_range}")
        return ", ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index_range": self.index_range,
            "max_age_ms": self.max_age_ms,
            "timestamps": self.timestamps,
        }


@dataclass(slots=True)
class ValueReadResult:
    """One explicit Value read with its options and the decoded snapshot."""

    node_id: str
    options: ValueReadOptions
    snapshot: ValueSnapshot
    duration_ms: float = 0.0
    detail: str = ""
    received_at: datetime = field(default_factory=utc_now)

    def summary_text(self) -> str:
        head = f"Value of {self.node_id} [{self.snapshot.status}]"
        return f"{head} — {self.detail}" if self.detail else head

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "options": self.options.to_dict(),
            "value": self.snapshot.to_dict(),
            "duration_ms": round(self.duration_ms, 3),
            "detail": self.detail,
            "received_at": iso_utc(self.received_at),
        }


def _number(value: float | None) -> str:
    """Render a range bound without invented precision (``0``, ``1013.25``)."""
    if value is None:
        return ""
    return f"{value:g}"


@dataclass(slots=True)
class EngineeringContext:
    """Engineering metadata of one Variable, read from the node's own properties.

    The client never invents these values: ``units``/``unit_id`` come from an
    ``EngineeringUnits`` property (an ``EUInformation`` structure) and
    ``low``/``high`` from an ``EURange`` property (a ``Range`` structure), both
    read once for the selected node. A property the node does not expose stays
    ``None`` with an empty status and produces no row; a property that is exposed
    but unreadable or not of the expected structure is reported instead of being
    guessed.
    """

    node_id: str = ""
    units: str | None = None
    unit_id: int | None = None
    unit_namespace_uri: str = ""
    low: float | None = None
    high: float | None = None
    #: ``"Good"`` when the property was read, the StatusCode text when it exists
    #: but could not be read, ``""`` when the node does not expose it at all.
    units_status: str = ""
    range_status: str = ""
    #: Structure/decode findings (for example a property that is not a ``Range``).
    problems: list[str] = field(default_factory=list)

    @property
    def has_units(self) -> bool:
        return self.units is not None

    @property
    def has_range(self) -> bool:
        return self.low is not None and self.high is not None

    def is_empty(self) -> bool:
        """True when the node exposed nothing and nothing failed."""
        return not (self.has_units or self.has_range or self.problems or self.units_status or self.range_status)

    def range_text(self) -> str:
        """``"0 … 100"`` for the engineering range, or ``""`` without one."""
        if not self.has_range:
            return ""
        return f"{_number(self.low)} … {_number(self.high)}"

    def summary_text(self) -> str:
        """One line for the value panel: ``"°C · range 0 … 100"``."""
        parts: list[str] = []
        if self.has_units:
            parts.append(str(self.units))
        if self.has_range:
            parts.append(f"range {self.range_text()}")
        parts.extend(self.problems)
        return " · ".join(parts)

    def attribute_rows(self) -> list[AttributeResult]:
        """The detail rows for the properties that exist (or failed to read)."""
        rows: list[AttributeResult] = []
        if self.units_status or self.has_units:
            rows.append(
                AttributeResult(
                    attribute="EngineeringUnits",
                    value=self.units,
                    status=self.units_status or "Good",
                    ok=self.units_status in ("", "Good") and self.has_units,
                    display=self.units,
                )
            )
        if self.range_status or self.has_range:
            rows.append(
                AttributeResult(
                    attribute="EURange",
                    value={"low": self.low, "high": self.high} if self.has_range else None,
                    status=self.range_status or "Good",
                    ok=self.range_status in ("", "Good") and self.has_range,
                    display=self.range_text() or None,
                )
            )
        return rows

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "units": self.units,
            "unit_id": self.unit_id,
            "unit_namespace_uri": self.unit_namespace_uri,
            "low": self.low,
            "high": self.high,
            "units_status": self.units_status,
            "range_status": self.range_status,
            "problems": list(self.problems),
        }
