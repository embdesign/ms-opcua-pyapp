"""NodeSet2 import: a model file as one side of a comparison (against the demo)."""

from __future__ import annotations

from pathlib import Path

from opcua_explorer.compare import ComparisonConfig, compare_address_spaces, qualified_key
from opcua_explorer.exporters import load_nodeset2, load_snapshot_file
from opcua_explorer.models import TraversalConfig
from opcua_explorer.opcua.nodeset2 import NodeSet2Config

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


async def test_a_nodeset2_export_loads_back_with_the_same_attributes(service, demo_model, tmp_path) -> None:
    live = await service.download(["ns=2;s=Line1"], TraversalConfig(batch_size=50))
    target = tmp_path / "line1.xml"
    await service.export_nodeset2(target, live, NodeSet2Config())

    from_file = load_snapshot_file(target)

    assert from_file.nodes, "the file must contain the downloaded subtree"
    live_by_key = {
        qualified_key(node_id, live.namespace_uri): record for node_id, record in live.nodes.items()
    }
    file_by_key = {
        qualified_key(node_id, from_file.namespace_uri): record
        for node_id, record in from_file.nodes.items()
    }

    compared = 0
    for key, live_record in live_by_key.items():
        file_record = file_by_key.get(key)
        if file_record is None:  # types and other dependencies are not in the download
            continue
        compared += 1
        assert file_record.node_class == live_record.node_class
        assert file_record.namespace_uri == live_record.namespace_uri
        assert qualified_key(file_record.data_type, from_file.namespace_uri) == qualified_key(
            live_record.data_type, live.namespace_uri
        )
        assert file_record.value_rank == live_record.value_rank
        assert file_record.access_level_names == live_record.access_level_names
        assert file_record.user_access_level_names == live_record.user_access_level_names
        assert qualified_key(file_record.type_definition, from_file.namespace_uri) == qualified_key(
            live_record.type_definition, live.namespace_uri
        )

    assert compared >= 5, "the demo subtree must survive the round trip"


async def test_the_committed_example_compares_equal_with_itself() -> None:
    snapshot = load_nodeset2(EXAMPLES / "demo-nodeset2.xml")

    result = compare_address_spaces(
        snapshot, load_nodeset2(EXAMPLES / "demo-nodeset2.xml"), ComparisonConfig(compare_references=True)
    )

    assert result.is_equal
    assert result.difference_count == 0
    assert result.reference_edges_not_compared > 0, (
        "references to nodes outside the file (i=85, standard types) must be counted, not dropped"
    )


async def test_the_device_tolerance_says_a_file_has_no_device_attributes(service, demo_model, tmp_path) -> None:
    live = await service.download(["ns=2;s=Line1"], TraversalConfig(batch_size=50))
    target = tmp_path / "line1.xml"
    await service.export_nodeset2(target, live, NodeSet2Config())
    from_file = load_snapshot_file(target)

    result = compare_address_spaces(from_file, from_file, ComparisonConfig(tolerance="device"))

    assert result.device_attributes_compared is False
    assert any("device attributes" in warning for warning in result.warnings)


async def test_a_file_side_reports_what_it_could_not_read(service, demo_model, tmp_path) -> None:
    live = await service.download(["ns=2;s=Line1"], TraversalConfig(batch_size=50))
    target = tmp_path / "line1.xml"
    await service.export_nodeset2(target, live, NodeSet2Config())
    from_file = load_snapshot_file(target)

    assert from_file.endpoint_url.startswith("nodeset2:")
    assert any("not validated" in text for text in from_file.limitations)
