"""Device-file transfer records (OPC UA Part 20 ``FileType``).

A ``FileType`` object keeps no content in an attribute: reading or writing a file
is a sequence of method calls (``Open``, ``Read``/``Write``, ``Close``). These
records describe one such transfer in either direction and carry the evidence a
transfer can produce - the bytes read, or a bounded prefix read back after a
write. A read-back is evidence, never proof that the device kept the file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .common import STATUS_FAILED, STATUS_OUTCOME_UNKNOWN, iso_utc, utc_now
from .writes import WriteAuthority

#: Transfer directions this client supports.
FILE_DIRECTIONS = ("download", "upload")


@dataclass(slots=True)
class FileTransfer:
    """One bounded transfer between a local file and a device ``FileType`` object.

    ``data`` holds a download payload and is never written into a document; the
    JSON/text representation carries the size, the digest and the read-back
    evidence instead. ``read_back_matches`` is ``None`` when an upload could not
    read its prefix back - unknown, not "different".
    """

    node_id: str
    direction: str = "download"
    status: str = STATUS_FAILED
    detail: str = ""
    size: int = 0
    chunks: int = 0
    truncated: bool = False
    status_code: str = ""
    #: SHA-256 of the bytes transferred, as hex; empty when nothing was transferred.
    sha256: str = ""
    #: Download payload.
    data: bytes = b""
    read_back_bytes: int | None = None
    read_back_matches: bool | None = None
    duration_ms: float = 0.0
    authorization: WriteAuthority | None = None
    received_at: datetime = field(default_factory=utc_now)

    def summary_text(self) -> str:
        verb = "Wrote" if self.direction == "upload" else "Downloaded"
        preposition = "to" if self.direction == "upload" else "from"
        parts = [
            f"{verb} {self.size} byte(s) {preposition} {self.node_id} in {self.chunks} chunk(s)"
        ]
        if self.truncated:
            parts.append("stopped at the size cap")
        if self.read_back_matches is True:
            parts.append(f"first {self.read_back_bytes} byte(s) read back and equal")
        elif self.read_back_matches is False:
            parts.append(f"first {self.read_back_bytes} byte(s) read back but different")
        elif self.direction == "upload" and self.status == STATUS_OUTCOME_UNKNOWN:
            parts.append("read-back unavailable")
        if self.detail:
            parts.append(self.detail)
        return "; ".join(parts) + "."

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "direction": self.direction,
            "status": self.status,
            "status_code": self.status_code,
            "size": self.size,
            "chunks": self.chunks,
            "truncated": self.truncated,
            "sha256": self.sha256,
            "read_back_bytes": self.read_back_bytes,
            "read_back_matches": self.read_back_matches,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
            "authorization": self.authorization.describe() if self.authorization else "",
            "received_at_utc": iso_utc(self.received_at),
        }
