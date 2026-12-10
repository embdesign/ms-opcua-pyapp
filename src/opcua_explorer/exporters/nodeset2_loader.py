"""Read a NodeSet2 XML file back into an address-space snapshot.

The exporter writes NodeSet2 from a live session (``opcua/nodeset2.py``); this
loader is the other direction, so a **model file** can be one side of a comparison
("what does the device claim to implement" vs "what does it actually expose").
It is Qt-free and asyncua-free, like the JSON loader next to it: it only uses the
standard library's XML parser and the shared value conventions.

Scope, stated plainly:

* every node element of the UANodeSet schema is read (Object, Variable, Method,
  ObjectType, VariableType, DataType, ReferenceType, View) with the attributes a
  comparison needs — BrowseName, DisplayName, Description, DataType, ValueRank,
  ArrayDimensions, AccessLevel/UserAccessLevel, and the ``HasTypeDefinition``
  reference;
* ``Aliases`` are resolved, so ``ReferenceType="HasProperty"`` and
  ``DataType="Double"`` work;
* references are normalised to forward edges exactly like a download does;
* **values** are decoded for the built-in scalar types and their 1-D arrays, using
  the same JSON-safe shapes as :mod:`opcua_explorer.opcua.serialize` (so a file
  side and a live side compare equal for the same value). Structures,
  ``ExtensionObject`` bodies and ``StatusCode`` values are *not* decoded: the node
  simply has no value, which the comparison reports instead of comparing text;
* **device attributes** (write masks, historizing, sampling interval, …) are not
  read, so the ``device`` tolerance reports them as not compared instead of
  pretending they match.

A NodeSet2 file is a model, not a capture: it has no timestamps, no connection and
no inaccessible-node list, and this loader never invents them.
"""

from __future__ import annotations

import base64
import math
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from ..errors import ExportError
from ..models import AddressSpace, Edge, NamespaceEntry, NodeRecord, ValueSnapshot, iso_utc

#: Namespace of the UANodeSet document itself.
NODESET_NAMESPACE = "http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
#: Namespace of the ``uax:`` value elements.
TYPES_NAMESPACE = "http://opcfoundation.org/UA/2008/02/Types.xsd"
NS0_URI = "http://opcfoundation.org/UA/"

#: Node elements of the UANodeSet schema, mapped to this project's NodeClass names.
NODE_ELEMENTS: dict[str, str] = {
    "UAObject": "Object",
    "UAVariable": "Variable",
    "UAMethod": "Method",
    "UAObjectType": "ObjectType",
    "UAVariableType": "VariableType",
    "UADataType": "DataType",
    "UAReferenceType": "ReferenceType",
    "UAView": "View",
}

#: ``AccessLevel``/``UserAccessLevel`` are bit *positions* (OPC UA Part 3, 8.57).
ACCESS_LEVEL_BITS: tuple[str, ...] = (
    "CurrentRead",
    "CurrentWrite",
    "HistoryRead",
    "HistoryWrite",
    "SemanticChange",
    "StatusWrite",
    "TimestampWrite",
)

#: Reference types this project names even when the file uses the raw NodeId.
STANDARD_REFERENCE_TYPES: dict[str, str] = {
    "i=31": "References",
    "i=32": "NonHierarchicalReferences",
    "i=33": "HierarchicalReferences",
    "i=34": "HasChild",
    "i=35": "Organizes",
    "i=36": "HasEventSource",
    "i=37": "HasModellingRule",
    "i=38": "HasEncoding",
    "i=39": "HasDescription",
    "i=40": "HasTypeDefinition",
    "i=41": "GeneratesEvent",
    "i=44": "Aggregates",
    "i=45": "HasSubtype",
    "i=46": "HasProperty",
    "i=47": "HasComponent",
    "i=48": "HasNotifier",
    "i=49": "HasOrderedComponent",
    "i=3065": "AlwaysGeneratesEvent",
}

HAS_TYPE_DEFINITION = "i=40"

#: Attribute values the UANodeSet schema defines as the default for a Variable,
#: so an omitted attribute means this value (both the XSD and asyncua's writer omit
#: the default instead of writing it). ``ValueRank`` -1 is a scalar; an absent
#: ``AccessLevel`` is "CurrentRead". A file can therefore not express "no access at
#: all" (asyncua collapses 0 and 1 when writing); the live side still reports it.
#:
#: ``ArrayDimensions`` is deliberately **not** in this table: an omitted attribute
#: stays ``None`` ("not stated"), because a non-array Variable has no dimensions and
#: a server answers ``BadAttributeIdInvalid`` there. The comparison treats "not
#: stated" and an empty list as the same fact (``compare._attribute_differs``),
#: so every scalar in a file does not become a "not comparable" row.
VARIABLE_SCHEMA_DEFAULTS: dict[str, int] = {
    "ValueRank": -1,
    "AccessLevel": 1,
    "UserAccessLevel": 1,
}

_INTEGER_TYPES = frozenset({"SByte", "Byte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64"})
_FLOAT_TYPES = frozenset({"Float", "Double"})

#: Sentinel for "this value element is not a type this loader decodes".
_UNDECODED = object()


def _local_name(tag: Any) -> str:
    """Element tag without its ``{namespace}`` prefix."""
    text = str(tag)
    return text.rsplit("}", 1)[-1]


def _children(element: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [child for child in element if _local_name(child.tag) == name]


def _child_text(element: ElementTree.Element, name: str) -> str | None:
    for child in element:
        if _local_name(child.tag) == name:
            return (child.text or "").strip()
    return None


def _parse_browse_name(text: str) -> tuple[int, str]:
    """Split ``2:Name`` into ``(namespace index, name)``; a bare name is namespace 0."""
    value = (text or "").strip()
    index_text, separator, name = value.partition(":")
    if separator and index_text.isdigit():
        return int(index_text), name
    return 0, value


def _node_id_namespace_index(text: str) -> int:
    """Namespace index of a NodeId string (``ns=2;s=X`` -> 2, ``i=85`` -> 0).

    ``NodeRecord.namespace_uri`` is the URI of the **NodeId's** namespace, which is
    what a download records; the BrowseName has its own index.
    """
    head = text.split(";", 1)[0]
    if head.startswith("ns="):
        try:
            return int(head[3:])
        except ValueError:
            return 0
    return 0


def _access_level_names(mask: int | None) -> list[str]:
    if mask is None:
        return []
    return [name for position, name in enumerate(ACCESS_LEVEL_BITS) if mask & (1 << position)]


def _aliases(root: ElementTree.Element) -> dict[str, str]:
    """``Alias`` name -> NodeId text, as written by this project's exporter."""
    aliases: dict[str, str] = {}
    for container in _children(root, "Aliases"):
        for alias in _children(container, "Alias"):
            name = alias.get("Alias") or ""
            target = (alias.text or "").strip()
            if name and target:
                aliases[name] = target
    return aliases


def _node_id(text: str | None, aliases: dict[str, str]) -> str:
    """Resolve an alias to its NodeId text (``i=85``); unknown text is kept as is."""
    value = (text or "").strip()
    return aliases.get(value, value)


def _namespaces(root: ElementTree.Element) -> tuple[list[NamespaceEntry], dict[int, str]]:
    entries = [NamespaceEntry(0, NS0_URI)]
    for container in _children(root, "NamespaceUris"):
        for position, uri in enumerate(_children(container, "Uri"), start=1):
            entries.append(NamespaceEntry(position, (uri.text or "").strip()))
    return entries, {entry.index: entry.uri for entry in entries}


def _float_value(text: str) -> Any:
    """A float in the JSON-safe shape ``opcua.serialize`` uses for NaN/Inf."""
    number = float(text)
    if math.isnan(number):
        return {"$type": "Float", "value": "NaN"}
    if math.isinf(number):
        return {"$type": "Float", "value": "Infinity" if number > 0 else "-Infinity"}
    return number


def _datetime_value(text: str) -> Any:
    normalised = text.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalised)
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return {"$type": "DateTime", "iso": iso_utc(parsed)}


def _structure_value(element: ElementTree.Element) -> Any:
    """``LocalizedText``/``QualifiedName``/``NodeId`` in the same shape as a read."""
    kind = _local_name(element.tag)
    if kind == "LocalizedText":
        return {"$type": "LocalizedText", "locale": _child_text(element, "Locale"), "text": _child_text(element, "Text")}
    if kind == "QualifiedName":
        index = _child_text(element, "NamespaceIndex")
        return {
            "$type": "QualifiedName",
            "namespace_index": int(index) if index else 0,
            "name": _child_text(element, "Name") or "",
        }
    if kind in ("NodeId", "ExpandedNodeId"):
        identifier = _child_text(element, "Identifier") or ""
        return {"$type": kind, "value": identifier}
    return _UNDECODED


def _scalar_value(kind: str, element: ElementTree.Element) -> Any:
    text = (element.text or "").strip()
    try:
        if kind == "Boolean":
            return text.lower() in ("true", "1")
        if kind in _INTEGER_TYPES:
            return int(text)
        if kind in _FLOAT_TYPES:
            return _float_value(text)
        if kind == "String":
            return text
        if kind == "DateTime":
            return _datetime_value(text)
        if kind == "ByteString":
            base64.b64decode(text, validate=True)  # refuse text that is not base64
            return {"$type": "ByteString", "base64": text}
        if kind == "Guid":
            return {"$type": "Guid", "value": str(uuid.UUID(text))}
    except (ValueError, TypeError):
        return _UNDECODED
    return _structure_value(element)


def _variant_value(element: ElementTree.Element, *, depth: int = 0) -> Any:
    """Decode one ``uax:`` value element; ``_UNDECODED`` when unsupported."""
    if depth > 2:  # pragma: no cover - defensive, a Variant nests one level
        return _UNDECODED
    kind = _local_name(element.tag)
    if kind == "Variant":
        for child in element:
            return _variant_value(child, depth=depth + 1)
        return _UNDECODED
    if kind.startswith("ListOf"):
        item_kind = kind[len("ListOf") :]
        items: list[Any] = []
        for child in element:
            if _local_name(child.tag) != item_kind:
                return _UNDECODED
            decoded = _scalar_value(item_kind, child)
            if decoded is _UNDECODED:
                return _UNDECODED
            items.append(decoded)
        return items
    return _scalar_value(kind, element)


def _value_snapshot(element: ElementTree.Element) -> tuple[ValueSnapshot | None, str | None]:
    """The node's ``Value`` element as a snapshot, plus a reason when undecoded."""
    value_elements = [child for child in element if _local_name(child.tag) == "Value"]
    if not value_elements:
        return None, None
    decoded: Any = _UNDECODED
    for variant in value_elements[0]:
        decoded = _variant_value(variant)
        break
    if decoded is _UNDECODED:
        return None, "not decoded"
    return ValueSnapshot(value=decoded, status="Good", encoding="json"), None


def snapshot_from_nodeset2(root: ElementTree.Element, *, name: str | None = None) -> AddressSpace:
    """Build an :class:`AddressSpace` from a parsed ``UANodeSet`` element.

    ``name`` labels the side in reports (usually the file name) because a NodeSet2
    file carries no endpoint.
    """
    if _local_name(root.tag) != "UANodeSet":
        raise ExportError(
            f"Not a NodeSet2 document (root element is {_local_name(root.tag)!r}, expected 'UANodeSet')."
        )
    aliases = _aliases(root)
    namespaces, uri_by_index = _namespaces(root)

    nodes: dict[str, NodeRecord] = {}
    edges: dict[tuple[str, str, str], Edge] = {}
    parents: dict[str, str] = {}
    undecoded_values = 0

    for element in root:
        node_class = NODE_ELEMENTS.get(_local_name(element.tag))
        if node_class is None:
            continue
        node_id = _node_id(element.get("NodeId"), aliases)
        if not node_id:
            continue
        browse_index, browse_name = _parse_browse_name(element.get("BrowseName") or "")
        record = NodeRecord(
            node_id=node_id,
            node_class=node_class,
            browse_name=browse_name,
            browse_name_namespace_index=browse_index,
            display_name=_child_text(element, "DisplayName") or browse_name,
            description=_child_text(element, "Description"),
            namespace_uri=uri_by_index.get(_node_id_namespace_index(node_id)),
        )
        data_type = _node_id(element.get("DataType"), aliases)
        record.data_type = data_type or None
        value_rank = element.get("ValueRank")
        record.value_rank = int(value_rank) if value_rank not in (None, "") else None
        dimensions = element.get("ArrayDimensions")
        record.array_dimensions = (
            [int(part) for part in dimensions.split(",") if part.strip()] if dimensions else None
        )
        access = element.get("AccessLevel")
        record.access_level = int(access) if access not in (None, "") else None
        record.access_level_names = _access_level_names(record.access_level)
        user_access = element.get("UserAccessLevel")
        record.user_access_level = int(user_access) if user_access not in (None, "") else None
        record.user_access_level_names = _access_level_names(record.user_access_level)

        parent = _node_id(element.get("ParentNodeId"), aliases)
        if parent:
            parents[node_id] = parent

        for container in _children(element, "References"):
            for reference in _children(container, "Reference"):
                reference_type = _node_id(reference.get("ReferenceType"), aliases)
                target = _node_id(reference.text, aliases)
                if not reference_type or not target:
                    continue
                forward = (reference.get("IsForward") or "true").strip().lower() != "false"
                if forward and reference_type == HAS_TYPE_DEFINITION:
                    record.type_definition = target
                source, destination = (node_id, target) if forward else (target, node_id)
                key = (source, destination, reference_type)
                edges.setdefault(key, Edge(source=source, target=destination, reference_type=reference_type))

        if node_class in ("Variable", "VariableType"):
            if record.value_rank is None:
                record.value_rank = VARIABLE_SCHEMA_DEFAULTS["ValueRank"]
            if record.access_level is None:
                record.access_level = VARIABLE_SCHEMA_DEFAULTS["AccessLevel"]
                record.access_level_names = _access_level_names(record.access_level)
            if record.user_access_level is None:
                record.user_access_level = VARIABLE_SCHEMA_DEFAULTS["UserAccessLevel"]
                record.user_access_level_names = _access_level_names(record.user_access_level)
            value_result, reason = _value_snapshot(element)
            if value_result is not None:
                record.value = value_result
            elif reason is not None:
                undecoded_values += 1
        nodes[node_id] = record

    reference_types = {edge.reference_type for edge in edges.values()}
    for reference_type in reference_types:
        name_for_type = _reference_type_name(reference_type, aliases, nodes)
        for edge in edges.values():
            if edge.reference_type == reference_type:
                edge.reference_type_name = name_for_type

    for record in nodes.values():
        if record.type_definition and record.type_definition in nodes:
            record.type_definition_name = nodes[record.type_definition].browse_name or None
        if record.data_type and record.data_type in nodes:
            record.data_type_name = nodes[record.data_type].browse_name or None

    roots = sorted(node_id for node_id in nodes if node_id not in parents)
    if not roots:
        roots = sorted(
            node_id for node_id, parent in parents.items() if parent not in nodes
        )

    limitations: list[str] = []
    if undecoded_values:
        limitations.append(
            f"{undecoded_values} value(s) are XML types this client does not compare "
            "(structures, ExtensionObject bodies, StatusCodes); the affected nodes have no value."
        )
    limitations.append(
        "A NodeSet2 file carries no device attributes (write masks, historizing, sampling interval, "
        "permissions), so the device tolerance reports them as not compared."
    )
    limitations.append("The file is parsed as XML; the UANodeSet schema was not validated.")

    snapshot = AddressSpace(
        endpoint_url=f"nodeset2:{name}" if name else "nodeset2:document",
        roots=roots,
        nodes=nodes,
        references=list(edges.values()),
        namespaces=namespaces,
        values_included=any(record.value is not None for record in nodes.values()),
        limitations=limitations,
    )
    snapshot.finished_at = snapshot.started_at
    return snapshot


def _reference_type_name(reference_type: str, aliases: dict[str, str], nodes: dict[str, NodeRecord]) -> str | None:
    """A readable name: the file's alias, the file's own type node, or the standard table."""
    for name, target in aliases.items():
        if target == reference_type:
            return name
    node = nodes.get(reference_type)
    if node is not None and node.browse_name:
        return node.browse_name
    return STANDARD_REFERENCE_TYPES.get(reference_type)


def load_nodeset2(path: str | os.PathLike[str]) -> AddressSpace:
    """Read ``path`` and return the snapshot it describes (raises :class:`ExportError`)."""
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ExportError(f"{target} could not be read: {exc}") from exc
    if not raw.strip():
        raise ExportError(f"{target} is empty, so there is nothing to compare.")
    # A NodeSet2 file never needs a DTD; refusing one keeps entity expansion out of
    # an XML parser fed with files from arbitrary vendors.
    head = raw[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in head:
        raise ExportError(f"{target} contains a DOCTYPE/entity declaration; NodeSet2 files must not have one.")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ExportError(f"{target} is not well-formed XML: {exc}") from exc
    return snapshot_from_nodeset2(root, name=target.name)
