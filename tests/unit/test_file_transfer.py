"""Unit tests for the device-file transfer rules (no server, no Qt)."""

from __future__ import annotations

import pytest
from asyncua import ua

from opcua_explorer import defaults
from opcua_explorer.errors import FileTransferError
from opcua_explorer.models import STATUS_OUTCOME_UNKNOWN, FileTransfer, WriteAuthority
from opcua_explorer.opcua import file_transfer


def test_caps_bound_both_the_total_and_the_chunk():
    total, chunk = file_transfer._caps(10_000_000, 10_000_000)
    assert total == defaults.MAX_FILE_TRANSFER_BYTES
    assert chunk == defaults.MAX_FILE_CHUNK_BYTES

    total, chunk = file_transfer._caps(100, 10_000)
    assert (total, chunk) == (100, 100)  # the chunk never exceeds the remaining total


def test_output_value_unwraps_the_variant_asyncua_returns():
    assert file_transfer._output_value([ua.Variant(7, ua.VariantType.UInt32)]) == 7
    assert file_transfer._output_value([]) is None
    assert file_transfer._output_value([b"raw"]) == b"raw"


def test_as_bytes_accepts_what_a_bytestring_read_returns():
    assert file_transfer._as_bytes(b"x") == b"x"
    assert file_transfer._as_bytes(bytearray(b"x")) == b"x"
    assert file_transfer._as_bytes(None) == b""
    with pytest.raises(FileTransferError):
        file_transfer._as_bytes(42)


def test_require_names_every_missing_method():
    methods = file_transfer.FileMethods(object_node_id="ns=2;s=X", methods={"Open": "i=1"})
    methods.require("Open")
    with pytest.raises(FileTransferError, match="Read, Write"):
        methods.require("Read", "Write")


async def test_an_empty_upload_is_refused_before_the_object_is_touched():
    with pytest.raises(FileTransferError, match="empty"):
        await file_transfer.upload_file(
            None, "ns=2;s=X", b"", authorization=WriteAuthority("operator-dialog", "test")
        )


async def test_an_upload_over_the_limit_is_refused_before_the_object_is_touched():
    payload = b"\x00" * (defaults.MAX_FILE_TRANSFER_BYTES + 1)
    with pytest.raises(FileTransferError, match="exceed"):
        await file_transfer.upload_file(
            None, "ns=2;s=X", payload, authorization=WriteAuthority("operator-dialog", "test")
        )


def test_the_summary_and_document_state_the_evidence_and_never_the_payload():
    transfer = FileTransfer(
        node_id="ns=2;s=Config",
        direction="upload",
        status=STATUS_OUTCOME_UNKNOWN,
        size=10,
        chunks=1,
        sha256="a" * 64,
        data=b"secret-bytes",
        authorization=WriteAuthority("operator-dialog", "write device file ns=2;s=Config"),
    )
    summary = transfer.summary_text()
    assert "Wrote 10 byte(s) to ns=2;s=Config" in summary
    assert "read-back unavailable" in summary

    document = transfer.to_dict()
    assert "data" not in document
    assert document["read_back_matches"] is None
    assert document["sha256"] == "a" * 64
    assert document["authorization"] == "operator-dialog: write device file ns=2;s=Config"
