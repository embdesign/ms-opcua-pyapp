"""Engineering units and range against the demo server.

The demo's ``Temperature`` is an analog item with an ``EngineeringUnits`` and an
``EURange`` property (namespace 0, as Part 8 defines them); every other node
exposes neither, so the client must not invent one.
"""

from __future__ import annotations


async def test_the_details_of_a_variable_carry_units_and_range(service, demo_model) -> None:
    details = await service.read_node_details(demo_model.node_ids["temperature"])

    engineering = details.engineering
    assert engineering is not None
    assert engineering.units == "°C"
    assert engineering.unit_id == 4408652
    assert (engineering.low, engineering.high) == (-40.0, 120.0)
    assert engineering.units_status == engineering.range_status == "Good"
    assert engineering.problems == []

    rows = {row.attribute: row for row in details.attributes}
    assert rows["EngineeringUnits"].display == "°C"
    assert rows["EngineeringUnits"].ok
    assert rows["EURange"].display == "-40 … 120"
    assert rows["EURange"].value == {"low": -40.0, "high": 120.0}


async def test_a_variable_without_engineering_properties_reports_nothing(service, demo_model) -> None:
    details = await service.read_node_details(demo_model.node_ids["recipe"])

    assert details.engineering is not None
    assert details.engineering.is_empty()
    names = {row.attribute for row in details.attributes}
    assert "EngineeringUnits" not in names
    assert "EURange" not in names


async def test_an_object_has_no_engineering_context(service, demo_model) -> None:
    details = await service.read_node_details(demo_model.node_ids["plant"])

    assert details.engineering is None


async def test_the_value_reported_is_inside_the_declared_range(service, demo_model) -> None:
    details = await service.read_node_details(demo_model.node_ids["temperature"])
    value = details.record.value

    assert details.engineering is not None
    assert value is not None and value.value == 21.5
    assert details.engineering.low <= value.value <= details.engineering.high
