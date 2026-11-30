"""Server-supplied metadata for a variable or a method.

The guarded test checks and the universal sequence runner must read the same facts the same
way: the DataType and ValueRank of a variable, the ``InputArguments`` of a method, and
``Executable``. All of them come from the **server**, never from a guess, so a value that does
not fit is rejected locally instead of being sent as a wrong-typed write.

``MetadataUnavailable`` carries the operator-facing reason; callers translate it into their own
control flow (a skipped check, a failed step) without re-implementing the reads.
"""

from __future__ import annotations

import asyncio
from typing import Any

from asyncua import ua
from asyncua.ua.uaerrors import BadNoMatch

from ..errors import OpcUaExplorerError
from .ua_names import status_name


class MetadataUnavailable(OpcUaExplorerError):
    """The server did not provide a fact the caller needs; nothing has been sent."""


async def read_node_data_type(client: Any, node_id: str) -> tuple[ua.NodeId, int]:
    """DataType NodeId and ValueRank of a variable, as reported by the server."""
    node = client.get_node(node_id)
    try:
        data_type = await node.read_data_type()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise MetadataUnavailable(f"DataType of {node_id} could not be read: {exc}") from exc
    try:
        rank_result = await node.read_attribute(ua.AttributeIds.ValueRank)
        value_rank = int(rank_result.Value.Value)
    except asyncio.CancelledError:
        raise
    except Exception:
        # ValueRank is optional metadata. -3 ("scalar or one dimension") is the only
        # honest assumption when it cannot be read: it lets either text form through
        # instead of claiming a shape the server never reported.
        value_rank = -3
    return data_type, value_rank


async def read_input_arguments(client: Any, method_node_id: str) -> list[Any]:
    """``InputArguments`` of a method as ``ua.Argument``-like objects.

    asyncua 2.1.0 returns ``uaprotocol_auto.Argument`` for a decoded value while ``ua.Argument``
    is the hand-written class, so this checks the fields instead of the class identity.
    """
    method = client.get_node(method_node_id)
    try:
        argument_property = await method.get_child(["InputArguments"])
    except asyncio.CancelledError:
        raise
    except BadNoMatch:
        # A method without an InputArguments property takes no arguments.
        return []
    except Exception as exc:
        # Anything else means the property could not be located; never present that
        # as "the method takes no arguments".
        raise MetadataUnavailable(f"InputArguments of {method_node_id} could not be located: {exc}") from exc
    try:
        value = await argument_property.read_value()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise MetadataUnavailable(f"InputArguments of {method_node_id} could not be read: {exc}") from exc
    if not value:
        return []
    arguments = [
        argument
        for argument in value
        if all(hasattr(argument, field) for field in ("Name", "DataType", "ValueRank"))
    ]
    if len(arguments) != len(value):
        raise MetadataUnavailable(f"InputArguments of {method_node_id} contained malformed entries.")
    return arguments


async def read_executable(client: Any, method_node_id: str) -> tuple[bool | None, str]:
    """``Executable`` of a method: ``(value, StatusCode name)``; ``None`` when unavailable."""
    method = client.get_node(method_node_id)
    try:
        result = await method.read_attribute(ua.AttributeIds.Executable)
    except asyncio.CancelledError:
        raise
    except Exception:
        return None, "unavailable"
    status = status_name(result.StatusCode)
    if not result.StatusCode.is_good():
        return None, status
    return bool(result.Value.Value), status


def argument_structure(argument: Any) -> dict[str, Any]:
    """Normalise one ``InputArguments`` entry into a stable, JSON-safe dict.

    The comparison compares method signatures field-by-field, so the raw
    ``ua.Argument``-like object is reduced to name, DataType, ValueRank,
    dimensions and description. DataType is kept as its NodeId string (the
    comparison resolves it to a namespace URI like every other type reference).
    """
    data_type = getattr(argument, "DataType", None)
    description = getattr(argument, "Description", None)
    description_text = (
        (description.Text or "") if isinstance(description, ua.LocalizedText) else str(description or "")
    )
    if isinstance(data_type, ua.NodeId):
        data_type_text = data_type.to_string()
    elif isinstance(data_type, str):
        data_type_text = data_type
    else:
        data_type_text = None
    return {
        "name": str(getattr(argument, "Name", "") or ""),
        "data_type": data_type_text,
        "value_rank": int(getattr(argument, "ValueRank", -1) if getattr(argument, "ValueRank", None) is not None else -1),
        "array_dimensions": [int(item) for item in (getattr(argument, "ArrayDimensions", None) or [])],
        "description": description_text,
    }


async def read_method_arguments(client: Any, method_node_id: str) -> list[dict[str, Any]]:
    """``InputArguments`` of one method as stable, JSON-safe rows; nothing is called.

    A method without an ``InputArguments`` property takes no arguments and yields
    an empty list. A method whose arguments cannot be read raises
    :class:`MetadataUnavailable` (the caller records it as unavailable rather than
    pretending the signature is empty).
    """
    arguments = await read_input_arguments(client, method_node_id)
    return [argument_structure(argument) for argument in arguments]
