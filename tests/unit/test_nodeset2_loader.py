"""Reading a NodeSet2 model file back into a snapshot (no server, synthetic XML)."""

from __future__ import annotations

import pytest

from opcua_explorer.errors import ExportError
from opcua_explorer.exporters import load_nodeset2, load_snapshot_file, snapshot_from_nodeset2
from opcua_explorer.exporters.nodeset2_loader import _access_level_names as access_level_names
from opcua_explorer.opcua.attributes import decode_access_level

DOCUMENT = """<?xml version="1.0" encoding="utf-8"?>
<UANodeSet xmlns="http://opcfoundation.org/UA/2011/03/UANodeSet.xsd"
           xmlns:uax="http://opcfoundation.org/UA/2008/02/Types.xsd">
  <NamespaceUris>
    <Uri>urn:test:demo</Uri>
  </NamespaceUris>
  <Aliases>
    <Alias Alias="Boolean">i=1</Alias>
    <Alias Alias="Double">i=11</Alias>
    <Alias Alias="String">i=12</Alias>
    <Alias Alias="DateTime">i=13</Alias>
    <Alias Alias="ByteString">i=15</Alias>
    <Alias Alias="Organizes">i=35</Alias>
    <Alias Alias="HasTypeDefinition">i=40</Alias>
    <Alias Alias="HasComponent">i=47</Alias>
  </Aliases>
  <UAObject NodeId="ns=1;s=Plant" BrowseName="1:Plant" ParentNodeId="i=85">
    <DisplayName>Plant</DisplayName>
    <References>
      <Reference ReferenceType="HasTypeDefinition">i=58</Reference>
      <Reference ReferenceType="Organizes" IsForward="false">i=85</Reference>
    </References>
  </UAObject>
  <UAVariable NodeId="ns=1;s=Temperature" BrowseName="1:Temperature" ParentNodeId="ns=1;s=Plant"
              DataType="Double" ValueRank="-1" AccessLevel="3" UserAccessLevel="1">
    <DisplayName>Temperature</DisplayName>
    <Description>Room temperature</Description>
    <References>
      <Reference ReferenceType="HasTypeDefinition">i=63</Reference>
      <Reference ReferenceType="HasComponent" IsForward="false">ns=1;s=Plant</Reference>
    </References>
    <Value><uax:Double>21.5</uax:Double></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Samples" BrowseName="1:Samples" ParentNodeId="ns=1;s=Plant"
              DataType="Double" ValueRank="1" ArrayDimensions="3">
    <References>
      <Reference ReferenceType="HasComponent" IsForward="false">ns=1;s=Plant</Reference>
    </References>
    <Value><uax:ListOfDouble><uax:Double>1</uax:Double><uax:Double>2.5</uax:Double></uax:ListOfDouble></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Text" BrowseName="1:Text" ParentNodeId="ns=1;s=Plant" DataType="String" ValueRank="-1">
    <Value><uax:String>hello</uax:String></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Stamp" BrowseName="1:Stamp" ParentNodeId="ns=1;s=Plant" DataType="DateTime" ValueRank="-1">
    <Value><uax:DateTime>2026-11-24T09:42:48Z</uax:DateTime></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Blob" BrowseName="1:Blob" ParentNodeId="ns=1;s=Plant" DataType="ByteString" ValueRank="-1">
    <Value><uax:ByteString>AAEC/w==</uax:ByteString></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Flag" BrowseName="1:Flag" ParentNodeId="ns=1;s=Plant" DataType="Boolean" ValueRank="-1">
    <Value><uax:Boolean>true</uax:Boolean></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Note" BrowseName="1:Note" ParentNodeId="ns=1;s=Plant" DataType="LocalizedText" ValueRank="-1">
    <Value><uax:LocalizedText><uax:Locale>en</uax:Locale><uax:Text>ok</uax:Text></uax:LocalizedText></Value>
  </UAVariable>
  <UAVariable NodeId="ns=1;s=Custom" BrowseName="1:Custom" ParentNodeId="ns=1;s=Plant" DataType="i=887" ValueRank="-1">
    <Value>
      <uax:ExtensionObject>
        <uax:TypeId><uax:Identifier>i=887</uax:Identifier></uax:TypeId>
        <uax:Body><uax:EUInformation><uax:UnitId>4408652</uax:UnitId></uax:EUInformation></uax:Body>
      </uax:ExtensionObject>
    </Value>
  </UAVariable>
  <UAMethod NodeId="ns=1;s=Start" BrowseName="1:Start" ParentNodeId="ns=1;s=Plant">
    <References>
      <Reference ReferenceType="HasComponent" IsForward="false">ns=1;s=Plant</Reference>
    </References>
  </UAMethod>
</UANodeSet>
"""


def _snapshot():
    return snapshot_from_nodeset2(_root(DOCUMENT), name="model.xml")


def _root(xml: str):
    from xml.etree import ElementTree

    return ElementTree.fromstring(xml)


def test_namespaces_and_node_classes_are_read() -> None:
    snapshot = _snapshot()

    assert snapshot.endpoint_url == "nodeset2:model.xml"
    assert [(entry.index, entry.uri) for entry in snapshot.namespaces] == [
        (0, "http://opcfoundation.org/UA/"),
        (1, "urn:test:demo"),
    ]
    assert snapshot.nodes["ns=1;s=Plant"].node_class == "Object"
    assert snapshot.nodes["ns=1;s=Temperature"].node_class == "Variable"
    assert snapshot.nodes["ns=1;s=Start"].node_class == "Method"


def test_browse_name_namespace_and_uri_are_kept() -> None:
    record = _snapshot().nodes["ns=1;s=Plant"]

    assert (record.browse_name, record.browse_name_namespace_index) == ("Plant", 1)
    assert record.namespace_uri == "urn:test:demo"
    assert record.display_name == "Plant"


def test_attributes_needed_by_the_comparison_are_read() -> None:
    temperature = _snapshot().nodes["ns=1;s=Temperature"]

    assert temperature.data_type == "i=11"  # alias resolved
    assert temperature.value_rank == -1
    # A file carries no ArrayDimensions for a non-array Variable; it stays unknown
    # instead of being claimed as an empty list (`compare` treats both as equal).
    assert temperature.array_dimensions is None
    assert temperature.access_level == 3
    assert temperature.access_level_names == ["CurrentRead", "CurrentWrite"]
    assert temperature.user_access_level == 1
    assert temperature.user_access_level_names == ["CurrentRead"]
    assert temperature.description == "Room temperature"
    assert temperature.type_definition == "i=63"


def test_the_access_level_names_match_the_session_decoder() -> None:
    for mask in (0, 1, 2, 3, 4, 8, 16, 32, 64, 0b1011_0011):
        assert access_level_names(mask) == decode_access_level(mask)


def test_inverse_references_are_normalised_to_forward_edges() -> None:
    snapshot = _snapshot()
    triples = {(edge.source, edge.target, edge.reference_type) for edge in snapshot.references}

    # The file writes the parent reference on the child with IsForward="false".
    assert ("ns=1;s=Plant", "ns=1;s=Temperature", "i=47") in triples
    assert ("i=85", "ns=1;s=Plant", "i=35") in triples
    names = {edge.reference_type: edge.reference_type_name for edge in snapshot.references}
    assert names["i=47"] == "HasComponent"
    assert names["i=35"] == "Organizes"
    assert names["i=40"] == "HasTypeDefinition"


def test_roots_are_the_nodes_whose_parent_is_outside_the_file() -> None:
    snapshot = _snapshot()

    assert snapshot.roots == ["ns=1;s=Plant"]
    # A model file states no download scope, so the comparison reports it as
    # "not recorded" instead of pretending its top nodes were start NodeIds.
    assert snapshot.download_roots == []


def test_scalar_values_are_decoded_into_the_json_safe_shapes() -> None:
    snapshot = _snapshot()

    assert snapshot.nodes["ns=1;s=Temperature"].value.value == 21.5
    assert snapshot.nodes["ns=1;s=Samples"].value.value == [1.0, 2.5]
    assert snapshot.nodes["ns=1;s=Samples"].array_dimensions == [3]
    assert snapshot.nodes["ns=1;s=Text"].value.value == "hello"
    assert snapshot.nodes["ns=1;s=Stamp"].value.value == {"$type": "DateTime", "iso": "2026-11-24T09:42:48.000Z"}
    assert snapshot.nodes["ns=1;s=Blob"].value.value == {"$type": "ByteString", "base64": "AAEC/w=="}
    assert snapshot.nodes["ns=1;s=Flag"].value.value is True
    assert snapshot.nodes["ns=1;s=Note"].value.value == {"$type": "LocalizedText", "locale": "en", "text": "ok"}
    assert snapshot.values_included is True


def test_an_undecoded_value_leaves_the_node_without_a_value_and_is_reported() -> None:
    snapshot = _snapshot()

    assert snapshot.nodes["ns=1;s=Custom"].value is None
    assert any("1 value(s) are XML types this client does not compare" in text for text in snapshot.limitations)
    assert any("device attributes" in text for text in snapshot.limitations)
    assert any("not validated" in text for text in snapshot.limitations)


NO_VALUE_DOCUMENT = """<?xml version="1.0" encoding="utf-8"?>
<UANodeSet xmlns="http://opcfoundation.org/UA/2011/03/UANodeSet.xsd">
  <NamespaceUris><Uri>urn:test:demo</Uri></NamespaceUris>
  <UAVariable NodeId="ns=1;s=Temperature" BrowseName="1:Temperature" DataType="i=11" ValueRank="-1"/>
</UANodeSet>
"""


def test_a_document_without_a_value_reports_no_values_included() -> None:
    snapshot = snapshot_from_nodeset2(_root(NO_VALUE_DOCUMENT))

    assert snapshot.nodes["ns=1;s=Temperature"].value is None
    assert snapshot.values_included is False


def test_load_nodeset2_refuses_what_is_not_a_nodeset() -> None:
    with pytest.raises(ExportError):
        snapshot_from_nodeset2(_root("<NotANodeSet/>"))


def test_load_snapshot_file_dispatches_by_suffix(tmp_path) -> None:
    xml_path = tmp_path / "model.xml"
    xml_path.write_text(DOCUMENT, encoding="utf-8")
    assert len(load_nodeset2(xml_path).nodes) == 10
    assert len(load_snapshot_file(xml_path).nodes) == 10

    with pytest.raises(ExportError) as excinfo:
        load_snapshot_file(tmp_path / "model.txt")
    assert "neither a JSON export" in str(excinfo.value)


def test_a_broken_file_is_reported_not_raised_raw(tmp_path) -> None:
    empty = tmp_path / "empty.xml"
    empty.write_text("   \n", encoding="utf-8")
    with pytest.raises(ExportError) as empty_error:
        load_nodeset2(empty)
    assert "is empty" in str(empty_error.value)

    broken = tmp_path / "broken.xml"
    broken.write_text("<UANodeSet>", encoding="utf-8")
    with pytest.raises(ExportError) as broken_error:
        load_nodeset2(broken)
    assert "not well-formed" in str(broken_error.value)

    missing = tmp_path / "missing.xml"
    with pytest.raises(ExportError) as missing_error:
        load_nodeset2(missing)
    assert "could not be read" in str(missing_error.value)


def test_a_doctype_or_entity_declaration_is_refused(tmp_path) -> None:
    target = tmp_path / "entity.xml"
    target.write_text(
        """<!DOCTYPE foo [<!ENTITY bar "baz">]>
<UANodeSet xmlns="http://opcfoundation.org/UA/2011/03/UANodeSet.xsd">&bar;</UANodeSet>
""",
        encoding="utf-8",
    )

    with pytest.raises(ExportError) as excinfo:
        load_nodeset2(target)

    assert "DOCTYPE" in str(excinfo.value)
