"""Read and write one device file through the OPC UA Part 20 ``FileType``.

A ``FileType`` object stores no content in an attribute: its operations are
methods, so a transfer is a *sequence* of method calls - the only capability in
this client that is. It still goes through the one method-call implementation:
each call is prepared by ``write_service.prepare_call`` (so the arguments are
typed from the server's own ``InputArguments``) and sent by
``write_service.send_prepared_call`` (so it records its ``WriteAuthority``, is
sent exactly once and is never retried here).

Rules that must stay:

* the methods are resolved from the object's own components by BrowseName; no
  standard NodeId is assumed for an instance of a server-defined ``FileType``,
* one open/read/close or open/write/close per transfer, chunked, with both the
  chunk size and the total bounded *before* the first call, ``Close`` in a
  ``finally`` and no resume or retry,
* an upload names its ``WriteAuthority`` (keyword-only, no default) and reads a
  bounded prefix back afterwards: evidence, never proof that the device kept it.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from asyncua import ua
from asyncua.ua.uaerrors import BadNoMatch

from ..defaults import (
    DEFAULT_FILE_CHUNK_BYTES,
    DEFAULT_FILE_TRANSFER_BYTES,
    MAX_FILE_CHUNK_BYTES,
    MAX_FILE_READ_BACK_BYTES,
    MAX_FILE_TRANSFER_BYTES,
)
from ..errors import FileTransferError
from ..models import (
    AUTHORITY_OPERATOR_DIALOG,
    STATUS_FAILED,
    STATUS_OUTCOME_UNKNOWN,
    STATUS_PASSED,
    FileTransfer,
    WriteAuthority,
    utc_now,
)
from . import write_service
from .node_ids import normalise_node_id

_logger = logging.getLogger(__name__)

#: The method components a ``FileType`` object must expose for a transfer.
FILE_METHOD_NAMES = ("Open", "Read", "Write", "Close")


@dataclass(slots=True)
class FileMethods:
    """The ``FileType`` methods found below one object, by BrowseName."""

    object_node_id: str
    methods: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)

    def require(self, *names: str) -> None:
        absent = [name for name in names if name not in self.methods]
        if absent:
            raise FileTransferError(
                f"{self.object_node_id} does not expose the FileType method(s) "
                f"{', '.join(absent)}; nothing was sent. Found: "
                f"{', '.join(sorted(self.methods)) or 'none'}."
            )


async def resolve_file_methods(client: Any, object_node_id: str) -> FileMethods:
    """Locate ``Open``/``Read``/``Write``/``Close`` below the object by BrowseName.

    A ``FileType`` instance gets its own NodeIds, so the standard method NodeIds
    (``FileType_Open`` …) are not used: the object is asked for its components.
    """
    node = client.get_node(object_node_id)
    resolved = FileMethods(object_node_id=object_node_id)
    for name in FILE_METHOD_NAMES:
        try:
            child = await node.get_child([name])
        except asyncio.CancelledError:
            raise
        except BadNoMatch:
            resolved.missing.append(name)
            continue
        except Exception as exc:
            raise FileTransferError(
                f"The components of {object_node_id} could not be browsed: {exc}"
            ) from exc
        resolved.methods[name] = child.nodeid.to_string()
    return resolved


def _caps(max_bytes: int, chunk_bytes: int) -> tuple[int, int]:
    total = min(MAX_FILE_TRANSFER_BYTES, max(1, int(max_bytes)))
    chunk = min(MAX_FILE_CHUNK_BYTES, max(1, int(chunk_bytes)))
    return total, min(chunk, total)


def _output_value(values: list[Any]) -> Any:
    """Unwrap asyncua's single output ``Variant`` (see docs/api-verification.md)."""
    if not values:
        return None
    value = values[0]
    return value.Value if isinstance(value, ua.Variant) else value


async def _call(
    client: Any,
    methods: FileMethods,
    name: str,
    arguments: list[str],
    *,
    authorization: WriteAuthority,
) -> Any:
    """Prepare and send exactly one ``FileType`` method call."""
    method_node_id = methods.methods[name]
    try:
        prepared = await write_service.prepare_call(
            client, methods.object_node_id, method_node_id, arguments
        )
    except write_service.PrepareError as exc:
        raise FileTransferError(
            f"{name} on {methods.object_node_id} was not called: {exc}"
        ) from exc
    outcome = await write_service.send_prepared_call(prepared, authorization=authorization)
    if outcome.status != STATUS_PASSED:
        raise FileTransferError(
            outcome.detail
            or f"{name} on {methods.object_node_id} returned {outcome.status_code}."
        )
    return _output_value(outcome.output_values)


def _as_bytes(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, str):
        return value.encode("utf-8")
    raise FileTransferError(f"The device returned {type(value).__name__} where a ByteString was expected.")


async def _close_quietly(
    client: Any, methods: FileMethods, handle: int, authorization: WriteAuthority
) -> None:
    """Best-effort ``Close``; a failed close is logged, never raised over the result."""
    if "Close" not in methods.methods:
        return
    try:
        await _call(client, methods, "Close", [str(handle)], authorization=authorization)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - teardown of an already-failing transfer
        _logger.warning("Closing the file handle %s on %s failed: %s", handle, methods.object_node_id, exc)


async def download_file(
    client: Any,
    object_node_id: Any,
    *,
    max_bytes: int = DEFAULT_FILE_TRANSFER_BYTES,
    chunk_bytes: int = DEFAULT_FILE_CHUNK_BYTES,
    reference: str = "",
) -> FileTransfer:
    """Read one device file into memory, bounded by ``max_bytes``.

    ``Open`` is sent in ``Read`` mode and ``Close`` runs in a ``finally``. A read
    that returns an empty ``ByteString`` is the end of the file; reaching the cap
    first is reported as truncated instead of pretending the file ended.
    """
    node_id = normalise_node_id(object_node_id)
    total, chunk = _caps(max_bytes, chunk_bytes)
    authorization = WriteAuthority(
        AUTHORITY_OPERATOR_DIALOG, reference or f"read device file {node_id}"
    )
    transfer = FileTransfer(node_id=node_id, direction="download", authorization=authorization)
    started = time.perf_counter()
    methods = await resolve_file_methods(client, node_id)
    methods.require("Open", "Read", "Close")
    handle: int | None = None
    try:
        handle = int(
            await _call(
                client,
                methods,
                "Open",
                [str(int(ua.OpenFileMode.Read.value))],
                authorization=authorization,
            )
        )
        buffer = bytearray()
        while True:
            remaining = total - len(buffer)
            if remaining <= 0:
                transfer.truncated = True
                break
            data = _as_bytes(
                await _call(
                    client,
                    methods,
                    "Read",
                    [str(handle), str(min(chunk, remaining))],
                    authorization=authorization,
                )
            )
            if not data:
                break
            buffer.extend(data)
            transfer.chunks += 1
        transfer.data = bytes(buffer)
        transfer.size = len(buffer)
        transfer.sha256 = hashlib.sha256(transfer.data).hexdigest()
        transfer.status = STATUS_PASSED
        transfer.status_code = "Good"
        if transfer.truncated:
            transfer.detail = f"stopped at the {total}-byte cap; the file is longer"
    finally:
        if handle is not None:
            await _close_quietly(client, methods, handle, authorization)
        transfer.duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        transfer.received_at = utc_now()
    return transfer


async def upload_file(
    client: Any,
    object_node_id: Any,
    data: bytes,
    *,
    authorization: WriteAuthority,
    chunk_bytes: int = DEFAULT_FILE_CHUNK_BYTES,
    read_back_bytes: int = MAX_FILE_READ_BACK_BYTES,
) -> FileTransfer:
    """Write one file to a device ``FileType`` object and read a prefix back.

    ``Open`` uses ``Write | EraseExisting`` so a shorter file cannot leave the
    tail of the previous one behind. Each chunk is one ``Write`` call; ``Close``
    runs in a ``finally``. The read-back compares the first bytes only and says
    how many it compared - it is evidence, not proof of persistence.
    """
    node_id = normalise_node_id(object_node_id)
    payload = bytes(data)
    if not payload:
        raise FileTransferError("Nothing to write: the file is empty.")
    if len(payload) > MAX_FILE_TRANSFER_BYTES:
        raise FileTransferError(
            f"{len(payload)} bytes exceed the {MAX_FILE_TRANSFER_BYTES}-byte limit of one transfer; "
            "nothing was sent."
        )
    _, chunk = _caps(MAX_FILE_TRANSFER_BYTES, chunk_bytes)
    transfer = FileTransfer(
        node_id=node_id,
        direction="upload",
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        authorization=authorization,
    )
    started = time.perf_counter()
    methods = await resolve_file_methods(client, node_id)
    methods.require("Open", "Write", "Close")
    mode = int(ua.OpenFileMode.Write.value) | int(ua.OpenFileMode.EraseExisting.value)
    handle: int | None = None
    try:
        handle = int(await _call(client, methods, "Open", [str(mode)], authorization=authorization))
        for offset in range(0, len(payload), chunk):
            piece = payload[offset : offset + chunk]
            await _call(
                client,
                methods,
                "Write",
                [str(handle), base64.b64encode(piece).decode("ascii")],
                authorization=authorization,
            )
            transfer.chunks += 1
        transfer.status = STATUS_PASSED
        transfer.status_code = "Good"
    finally:
        if handle is not None:
            await _close_quietly(client, methods, handle, authorization)
        transfer.duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        transfer.received_at = utc_now()
    await _verify_upload(client, methods, transfer, payload, read_back_bytes, authorization)
    return transfer


async def _verify_upload(
    client: Any,
    methods: FileMethods,
    transfer: FileTransfer,
    payload: bytes,
    read_back_bytes: int,
    authorization: WriteAuthority,
) -> None:
    """Read a bounded prefix back; the answer is evidence, and it is recorded as such."""
    wanted = min(len(payload), max(1, int(read_back_bytes)))
    handle: int | None = None
    try:
        handle = int(
            await _call(
                client,
                methods,
                "Open",
                [str(int(ua.OpenFileMode.Read.value))],
                authorization=authorization,
            )
        )
        prefix = _as_bytes(
            await _call(
                client, methods, "Read", [str(handle), str(wanted)], authorization=authorization
            )
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - the write already happened; report, do not retry
        transfer.status = STATUS_OUTCOME_UNKNOWN
        transfer.detail = f"written, but the read-back failed: {exc}"
        return
    finally:
        if handle is not None:
            await _close_quietly(client, methods, handle, authorization)
    transfer.read_back_bytes = len(prefix)
    expected = payload[:wanted]
    transfer.read_back_matches = prefix == expected
    if not transfer.read_back_matches:
        transfer.status = STATUS_FAILED
        transfer.detail = (
            f"the first {len(prefix)} of {wanted} byte(s) read back differ from what was sent"
        )
    else:
        transfer.status = STATUS_PASSED
        transfer.detail = f"the first {len(prefix)} of {len(payload)} byte(s) read back and equal"


__all__ = [
    "FILE_METHOD_NAMES",
    "FileMethods",
    "download_file",
    "resolve_file_methods",
    "upload_file",
]
