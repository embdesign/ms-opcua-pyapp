"""The engineering-units/range model: display text and detail rows (no I/O)."""

from __future__ import annotations

from opcua_explorer.models import EngineeringContext


def test_absent_properties_are_empty_and_produce_no_rows() -> None:
    context = EngineeringContext(node_id="ns=2;s=Recipe")
    assert context.is_empty()
    assert context.summary_text() == ""
    assert context.range_text() == ""
    assert context.attribute_rows() == []


def test_units_and_range_read_as_one_line() -> None:
    context = EngineeringContext(
        node_id="ns=2;s=Temperature",
        units="°C",
        unit_id=4408652,
        low=-40.0,
        high=120.0,
        units_status="Good",
        range_status="Good",
    )
    assert not context.is_empty()
    assert context.has_units and context.has_range
    assert context.range_text() == "-40 … 120"
    assert context.summary_text() == "°C · range -40 … 120"


def test_units_alone_still_summarise() -> None:
    context = EngineeringContext(units="bar", units_status="Good")
    assert context.summary_text() == "bar"
    assert context.range_text() == ""


def test_range_bounds_are_rendered_without_invented_precision() -> None:
    context = EngineeringContext(low=0.0, high=2.5, range_status="Good")
    assert context.range_text() == "0 … 2.5"
    assert context.summary_text() == "range 0 … 2.5"


def test_exposed_properties_become_detail_rows() -> None:
    context = EngineeringContext(
        node_id="ns=2;s=Temperature",
        units="°C",
        unit_id=4408652,
        low=0.0,
        high=100.0,
        units_status="Good",
        range_status="Good",
    )
    rows = {row.attribute: row for row in context.attribute_rows()}
    assert set(rows) == {"EngineeringUnits", "EURange"}
    assert rows["EngineeringUnits"].display == "°C"
    assert rows["EngineeringUnits"].ok
    assert rows["EURange"].display == "0 … 100"
    assert rows["EURange"].value == {"low": 0.0, "high": 100.0}


def test_unreadable_property_is_reported_not_guessed() -> None:
    context = EngineeringContext(units_status="BadNotReadable", range_status="DecodeError")
    context.problems.append("EURange is not a Range value; it was not displayed.")
    rows = {row.attribute: row for row in context.attribute_rows()}
    assert rows["EngineeringUnits"].status == "BadNotReadable"
    assert rows["EngineeringUnits"].ok is False
    assert rows["EngineeringUnits"].display is None
    assert rows["EURange"].status == "DecodeError"
    assert rows["EURange"].ok is False
    # The problem is part of the summary so an operator sees why nothing is shown.
    assert context.summary_text() == "EURange is not a Range value; it was not displayed."


def test_to_dict_keeps_the_evidence() -> None:
    context = EngineeringContext(
        node_id="ns=2;s=Temperature",
        units="°C",
        unit_id=4408652,
        unit_namespace_uri="http://www.opcfoundation.org/UA/units/un/cefact",
        low=0.0,
        high=100.0,
        units_status="Good",
        range_status="Good",
        problems=["note"],
    )
    document = context.to_dict()
    assert document["units"] == "°C"
    assert document["unit_id"] == 4408652
    assert document["low"] == 0.0
    assert document["high"] == 100.0
    assert document["units_status"] == "Good"
    assert document["problems"] == ["note"]
