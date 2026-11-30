"""Integration tests for device files (OPC UA Part 20 ``FileType``) on the demo server."""

from __future__ import annotations

import pytest

from opcua_explorer.demo.demo_server import DEMO_FILE_CONTENT
from opcua_explorer.errors import FileTransferError
from opcua_explorer.models import STATUS_PASSED


async def test_download_returns_the_device_file(service, demo_model) -> None:
    transfer = await service.read_device_file(demo_model.node_ids["device_config"])

    assert transfer.status == STATUS_PASSED, transfer.detail
    assert transfer.direction == "download"
    assert transfer.data == DEMO_FILE_CONTENT
    assert transfer.size == len(DEMO_FILE_CONTENT)
    assert transfer.truncated is False
    assert len(transfer.sha256) == 64
    assert transfer.chunks == 1


async def test_download_stops_at_the_cap_instead_of_claiming_the_end(service, demo_model) -> None:
    transfer = await service.read_device_file(
        demo_model.node_ids["device_config"], max_bytes=10
    )

    assert transfer.data == DEMO_FILE_CONTENT[:10]
    assert transfer.truncated is True
    assert "cap" in transfer.detail


async def test_upload_writes_the_file_and_reads_the_prefix_back(service, demo_model) -> None:
    node = demo_model.node_ids["device_config"]
    payload = b"speed=900\n" * 900

    written = await service.write_device_file(node, payload, chunk_bytes=8192)

    assert written.status == STATUS_PASSED, written.detail
    assert written.direction == "upload"
    assert written.chunks == 2  # 9000 bytes in 8192-byte chunks
    assert written.read_back_matches is True
    assert written.read_back_bytes == 4096

    back = await service.read_device_file(node, max_bytes=100_000)
    assert back.data == payload


async def test_a_shorter_upload_does_not_leave_the_old_tail_behind(service, demo_model) -> None:
    node = demo_model.node_ids["device_config"]
    await service.write_device_file(node, b"x" * 5000)

    await service.write_device_file(node, b"y" * 10)

    back = await service.read_device_file(node, max_bytes=100_000)
    assert back.data == b"y" * 10


async def test_an_object_without_file_methods_names_what_is_missing(service, demo_model) -> None:
    with pytest.raises(FileTransferError, match="does not expose the FileType method"):
        await service.read_device_file(demo_model.node_ids["shared_config"])
