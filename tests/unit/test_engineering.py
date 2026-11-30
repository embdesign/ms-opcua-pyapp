"""Reading ``EngineeringUnits``/``EURange`` properties with a fake session."""

from __future__ import annotations

from typing import Any

import pytest
from asyncua import ua

from opcua_explorer.opcua.engineering import read_engineering_context

NODE = "ns=2;s=Temperature"


def _reference(
    name: str, node_id: str, *, namespace: int = 0, node_class: ua.NodeClass = ua.NodeClass.Variable
) -> ua.ReferenceDescription:
    reference = ua.ReferenceDescription()
    reference.ReferenceTypeId = ua.NodeId(ua.ObjectIds.HasProperty)
    reference.IsForward = True
    reference.NodeId = ua.NodeId.from_string(node_id)
    reference.BrowseName = ua.QualifiedName(name, namespace)
    reference.DisplayName = ua.LocalizedText(name)
    reference.NodeClass = node_class
    reference.TypeDefinition = ua.NodeId(ua.ObjectIds.PropertyType)
    return reference


def _data_value(value: Any, status: int = ua.StatusCodes.Good) -> ua.DataValue:
    data_value = ua.DataValue(ua.Variant(value, ua.VariantType.ExtensionObject))
    data_value.StatusCode = ua.StatusCode(status)
    return data_value


def _units(value: str = "°C", unit_id: int = 4408652) -> ua.EUInformation:
    return ua.EUInformation(UnitId=unit_id, DisplayName=ua.LocalizedText(value))


class _FakeSession:
    def __init__(
        self,
        references: list[ua.ReferenceDescription] | None = None,
        values: list[ua.DataValue] | None = None,
        *,
        browse_status: int = ua.StatusCodes.Good,
        read_error: Exception | None = None,
    ) -> None:
        self.references = references or []
        self.values = values or []
        self.browse_status = browse_status
        self.read_error = read_error
        self.read_requests: list[ua.ReadParameters] = []
        self.browse_requests: list[ua.BrowseParameters] = []

    async def browse(self, parameters: ua.BrowseParameters) -> list[ua.BrowseResult]:
        self.browse_requests.append(parameters)
        result = ua.BrowseResult()
        result.StatusCode = ua.StatusCode(self.browse_status)
        result.References = list(self.references)
        result.ContinuationPoint = b""
        return [result for _ in parameters.NodesToBrowse]

    async def read(self, parameters: ua.ReadParameters) -> list[ua.DataValue]:
        self.read_requests.append(parameters)
        if self.read_error is not None:
            raise self.read_error
        return list(self.values)


async def test_units_and_range_are_read_with_one_request() -> None:
    session = _FakeSession(
        references=[
            _reference("EngineeringUnits", "ns=2;s=Temperature.EngineeringUnits"),
            _reference("EURange", "ns=2;s=Temperature.EURange"),
        ],
        values=[_data_value(_units()), _data_value(ua.Range(Low=-40.0, High=120.0))],
    )

    context = await read_engineering_context(session, NODE)

    assert context.node_id == NODE
    assert context.units == "°C"
    assert context.unit_id == 4408652
    assert (context.low, context.high) == (-40.0, 120.0)
    assert context.units_status == context.range_status == "Good"
    assert context.problems == []
    # One Browse for the properties and exactly one Read for their values.
    assert len(session.browse_requests) == 1
    assert len(session.read_requests) == 1
    assert [item.NodeId.to_string() for item in session.read_requests[0].NodesToRead] == [
        "ns=2;s=Temperature.EngineeringUnits",
        "ns=2;s=Temperature.EURange",
    ]


async def test_only_the_requested_properties_are_read() -> None:
    session = _FakeSession(
        references=[
            _reference("EngineeringUnits", "ns=2;s=Temperature.EngineeringUnits"),
            _reference("SerialNumber", "ns=2;s=Temperature.SerialNumber"),
        ],
        values=[_data_value(_units())],
    )

    context = await read_engineering_context(session, NODE)

    assert context.has_units
    assert not context.has_range
    assert len(session.read_requests[0].NodesToRead) == 1


async def test_a_node_without_properties_reads_nothing() -> None:
    session = _FakeSession(references=[_reference("SerialNumber", "ns=2;s=Recipe.SerialNumber")])

    context = await read_engineering_context(session, "ns=2;s=Recipe")

    assert context.is_empty()
    assert session.read_requests == []


async def test_namespace_zero_instance_wins() -> None:
    session = _FakeSession(
        references=[
            _reference("EngineeringUnits", "ns=2;s=Vendor.EngineeringUnits", namespace=2),
            _reference("EngineeringUnits", "ns=2;s=Standard.EngineeringUnits", namespace=0),
        ],
        values=[_data_value(_units("standard"))],
    )

    context = await read_engineering_context(session, NODE)

    assert context.units == "standard"
    assert [item.NodeId.to_string() for item in session.read_requests[0].NodesToRead] == [
        "ns=2;s=Standard.EngineeringUnits"
    ]


async def test_a_bad_status_is_recorded_per_property() -> None:
    session = _FakeSession(
        references=[
            _reference("EngineeringUnits", "ns=2;s=Temperature.EngineeringUnits"),
            _reference("EURange", "ns=2;s=Temperature.EURange"),
        ],
        values=[_data_value(_units()), _data_value(None, status=ua.StatusCodes.BadNotReadable)],
    )

    context = await read_engineering_context(session, NODE)

    assert context.has_units
    assert not context.has_range
    assert context.range_status == "BadNotReadable"


async def test_a_wrong_structure_is_reported_instead_of_displayed() -> None:
    session = _FakeSession(
        references=[_reference("EURange", "ns=2;s=Temperature.EURange")],
        values=[_data_value("not a range")],
    )

    context = await read_engineering_context(session, NODE)

    assert context.has_range is False
    assert context.range_status == "DecodeError"
    assert "EURange" in context.problems[0]


async def test_a_failing_browse_does_not_raise() -> None:
    session = _FakeSession(browse_status=ua.StatusCodes.BadNoMatch)

    context = await read_engineering_context(session, NODE)

    assert context.is_empty() is False  # the status is evidence
    assert "BadNoMatch" in context.problems[0]


async def test_a_failing_read_does_not_raise() -> None:
    session = _FakeSession(
        references=[_reference("EURange", "ns=2;s=Temperature.EURange")],
        read_error=RuntimeError("connection lost"),
    )

    context = await read_engineering_context(session, NODE)

    assert context.problems and "connection lost" in context.problems[0]


@pytest.mark.parametrize(
    ("units", "range_value", "expected_units", "expected_range"),
    [
        ({"UnitId": 4408652, "DisplayName": {"Text": "°C"}}, {"Low": 2, "High": 3}, "°C", (2.0, 3.0)),
        ({"NamespaceUri": "urn:units", "UnitId": 0, "DisplayName": "bar"}, None, "bar", None),
    ],
)
async def test_mapping_values_are_accepted(
    units: dict[str, Any],
    range_value: dict[str, Any] | None,
    expected_units: str,
    expected_range: tuple[float, float] | None,
) -> None:
    references = [_reference("EngineeringUnits", "ns=2;s=Temperature.EngineeringUnits")]
    values = [_data_value(units)]
    if range_value is not None:
        references.append(_reference("EURange", "ns=2;s=Temperature.EURange"))
        values.append(_data_value(range_value))

    context = await read_engineering_context(_FakeSession(references=references, values=values), NODE)

    assert context.units == expected_units
    assert ((context.low, context.high) if context.has_range else None) == expected_range
