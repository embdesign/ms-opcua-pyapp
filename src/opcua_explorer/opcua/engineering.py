"""Engineering units and value range of one Variable.

An OPC UA Variable does not carry its unit or its range itself: an analog item
exposes them as *properties* (``EngineeringUnits``, an ``EUInformation``
structure, and ``EURange``, a ``Range`` structure). Reading them makes a value
readable for an engineer ("12.4 °C, range 0 … 100") instead of a bare number.

The properties are discovered by BrowseName below the node (``HasProperty``,
forward, subtypes included) and their Value attributes are read in **one** ``Read``
request. Nothing is inferred and nothing is cached: a node that does not expose a
property simply has no units/range, and a property that exists but is unreadable
or of another structure is reported, never guessed.

The standard places these properties in namespace 0; a device that puts an equal
BrowseName into its own namespace is accepted, but the namespace-0 instance wins
when both are present.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from asyncua import ua

from ..models import EngineeringContext
from .attributes import DECODE_ERROR_STATUS
from .browse import browse_many, node_id_to_string
from .ua_names import status_name

_logger = logging.getLogger(__name__)

#: Standard property BrowseNames (Part 8: ``BaseAnalogType``/``AnalogItemType``).
ENGINEERING_UNITS = "EngineeringUnits"
EU_RANGE = "EURange"
ENGINEERING_PROPERTY_NAMES: tuple[str, ...] = (ENGINEERING_UNITS, EU_RANGE)

__all__ = [
    "ENGINEERING_PROPERTY_NAMES",
    "ENGINEERING_UNITS",
    "EU_RANGE",
    "read_engineering_context",
]


def _localized_text(value: Any) -> str:
    """The text of a ``LocalizedText`` in any of the forms a server may send."""
    if isinstance(value, ua.LocalizedText):
        return (value.Text or "").strip()
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("Text") or "").strip()
    return ""


def _unit_details(eu_info: Any) -> tuple[str, int | None, str]:
    """``(display text, unit id, namespace uri)`` of an ``EUInformation`` value."""
    if isinstance(eu_info, ua.EUInformation):
        text = _localized_text(eu_info.DisplayName)
        unit_id = int(eu_info.UnitId) if eu_info.UnitId else None
        return text, unit_id, str(eu_info.NamespaceUri or "")
    if isinstance(eu_info, dict):
        text = _localized_text(eu_info.get("DisplayName"))
        try:
            raw_id = eu_info.get("UnitId")
            unit_id = int(raw_id) if raw_id else None
        except (TypeError, ValueError):
            unit_id = None
        return text, unit_id, str(eu_info.get("NamespaceUri") or "")
    return "", None, ""


def _range_bounds(value: Any) -> tuple[float | None, float | None]:
    """``(low, high)`` of a ``Range`` value, or ``(None, None)`` for anything else."""
    if isinstance(value, ua.Range):
        return float(value.Low), float(value.High)
    if isinstance(value, dict):
        try:
            return float(value["Low"]), float(value["High"])
        except (KeyError, TypeError, ValueError):
            return None, None
    return None, None


def _choose_reference(
    chosen: dict[str, ua.ReferenceDescription], reference: ua.ReferenceDescription
) -> None:
    """Keep the best instance of each property name (namespace 0 wins)."""
    browse_name = reference.BrowseName
    if not isinstance(browse_name, ua.QualifiedName):
        return
    name = browse_name.Name or ""
    if name not in ENGINEERING_PROPERTY_NAMES or reference.NodeClass != ua.NodeClass.Variable:
        return
    existing = chosen.get(name)
    if existing is None:
        chosen[name] = reference
        return
    existing_index = existing.BrowseName.NamespaceIndex if isinstance(existing.BrowseName, ua.QualifiedName) else -1
    if existing_index != 0 and int(browse_name.NamespaceIndex) == 0:
        chosen[name] = reference


def _build_read(node_ids: list[str]) -> ua.ReadParameters:
    parameters = ua.ReadParameters()
    parameters.TimestampsToReturn = ua.TimestampsToReturn.Neither
    for identifier in node_ids:
        read_value = ua.ReadValueId()
        read_value.NodeId = ua.NodeId.from_string(identifier)
        read_value.AttributeId = ua.AttributeIds.Value
        parameters.NodesToRead.append(read_value)
    return parameters


def _apply_value(context: EngineeringContext, name: str, data_value: ua.DataValue) -> None:
    status = status_name(data_value.StatusCode)
    if not data_value.StatusCode.is_good():
        if name == ENGINEERING_UNITS:
            context.units_status = status
        else:
            context.range_status = status
        return

    variant = data_value.Value
    raw = variant.Value if isinstance(variant, ua.Variant) else variant

    if name == ENGINEERING_UNITS:
        text, unit_id, namespace_uri = _unit_details(raw)
        if not text and unit_id is None:
            context.units_status = DECODE_ERROR_STATUS
            context.problems.append("EngineeringUnits is not an EUInformation value; it was not displayed.")
            return
        context.units = text or f"UnitId {unit_id}"
        context.unit_id = unit_id
        context.unit_namespace_uri = namespace_uri
        context.units_status = status
        return

    low, high = _range_bounds(raw)
    if low is None or high is None:
        context.range_status = DECODE_ERROR_STATUS
        context.problems.append("EURange is not a Range value; it was not displayed.")
        return
    context.low = low
    context.high = high
    context.range_status = status


async def read_engineering_context(session: Any, node_id: Any) -> EngineeringContext:
    """Read the ``EngineeringUnits`` and ``EURange`` properties of one node.

    One Browse for the properties and one batched Read; no retry, no cache. Any
    failure is recorded in ``EngineeringContext.problems`` (or in the per-property
    status) instead of raising, so a details view never breaks because a device
    answered one property with a Bad status.
    """
    node_text = node_id_to_string(node_id)
    context = EngineeringContext(node_id=node_text)

    try:
        outcomes = await browse_many(
            session,
            [node_text],
            reference_type=ua.ObjectIds.HasProperty,
            direction=ua.BrowseDirection.Forward,
            include_subtypes=True,
            batch_size=1,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        context.problems.append(f"Browsing the engineering properties failed: {type(exc).__name__}: {exc}")
        return context
    if not outcomes:
        return context
    outcome = outcomes[0]
    if not outcome.ok:
        context.problems.append(f"Browsing the engineering properties returned {outcome.status}.")
        return context

    chosen: dict[str, ua.ReferenceDescription] = {}
    for reference in outcome.references:
        _choose_reference(chosen, reference)
    if not chosen:
        return context

    targets = [(name, reference.NodeId.to_string()) for name, reference in chosen.items()]
    try:
        results = await session.read(_build_read([identifier for _, identifier in targets]))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        context.problems.append(f"Reading the engineering properties failed: {type(exc).__name__}: {exc}")
        return context
    if len(results) != len(targets):
        context.problems.append(
            f"The server returned {len(results)} value(s) for {len(targets)} engineering properties."
        )
    for (name, identifier), data_value in zip(targets, results, strict=False):
        if data_value is None:  # pragma: no cover - asyncua returns one entry per ReadValueId
            context.problems.append(f"{name} ({identifier}) was not returned by the server.")
            continue
        _apply_value(context, name, data_value)
    _logger.debug("Engineering context of %s: %s", node_text, context.summary_text() or "(none)")
    return context
