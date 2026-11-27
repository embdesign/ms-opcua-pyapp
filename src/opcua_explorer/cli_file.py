"""Headless device files: the ``opcua-file`` command.

Reads one OPC UA ``FileType`` object into a local file, or replaces it with a
local file - the latter only with ``--confirm`` - through the same service the
**Write & call** page uses (``OpcUaService.read_device_file`` /
``write_device_file``). The transfer is bounded and chunked, each chunk is one
method call sent exactly once, nothing is retried, and an upload reads a bounded
prefix back as evidence.

A read stores nothing on the device, so it needs no confirmation; a write does,
and without ``--confirm`` the command stops before it even connects.

Exit codes: ``0`` the transfer passed, ``1`` a connection/session failure, ``2``
unusable arguments or a refused upload (empty or too large), ``3`` a failed or
unknown transfer.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from . import __version__
from .cli import (
    EXIT_FAILED,
    EXIT_INVALID_OUTPUT,
    EXIT_OK,
    EXIT_USAGE,
    CliError,
    ProgressPrinter,
    _configure_logging,
    add_connection_arguments,
    add_output_arguments,
    approve_server_certificate,
    settings_from_args,
)
from .config import TrustStore
from .defaults import DEFAULT_FILE_CHUNK_BYTES, MAX_FILE_TRANSFER_BYTES
from .errors import OpcUaExplorerError
from .models import STATUS_PASSED, FileTransfer
from .opcua.client_service import OpcUaService
from .opcua.node_ids import normalise_node_id

FORMAT = "opcua-file"
FORMAT_VERSION = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="opcua-file",
        description="Read a device file (OPC UA FileType) to a local file, or replace it with one.",
        epilog=(
            "Examples:\n"
            "  opcua-file --endpoint opc.tcp://192.168.1.100:4840 --node ns=2;s=DeviceConfig "
            "--output config.bin\n"
            "  opcua-file --endpoint opc.tcp://plc:4840 --node ns=2;s=DeviceConfig "
            "--input config.bin --confirm\n"
            "\n"
            "A read stores nothing on the device. A write replaces the device file and is only sent\n"
            "with --confirm; each chunk is one method call, sent once and never retried. Passwords are\n"
            "read from --password-env or prompted on a terminal; they are never accepted as\n"
            "command-line arguments."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    target = parser.add_argument_group("target")
    target.add_argument("--endpoint", required=True, help="OPC UA endpoint URL, e.g. opc.tcp://192.168.1.100:4840")
    target.add_argument(
        "--node", required=True, metavar="NODEID", help="NodeId of the FileType object"
    )
    direction = parser.add_mutually_exclusive_group(required=True)
    direction.add_argument("--output", metavar="PATH", help="write the device file to this local file")
    direction.add_argument("--input", metavar="PATH", help="replace the device file with this local file")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="required with --input; without it nothing is sent",
    )
    parser.add_argument(
        "--chunk-bytes",
        type=int,
        default=DEFAULT_FILE_CHUNK_BYTES,
        metavar="N",
        help=f"bytes per Read/Write call (default: {DEFAULT_FILE_CHUNK_BYTES})",
    )
    parser.add_argument("--json", action="store_true", help="print a versioned JSON document")

    add_connection_arguments(parser)
    add_output_arguments(parser)
    return parser


def _print_transfer(transfer: FileTransfer, *, as_json: bool, output: str) -> None:
    if as_json:
        document = {"format": FORMAT, "version": FORMAT_VERSION, "transfer": transfer.to_dict()}
        if output:
            document["output_file"] = str(output)
        print(json.dumps(document, indent=2, ensure_ascii=False, default=str))
        return
    print(transfer.summary_text())
    if output:
        print(f"  written to: {output}")
    print(f"  sha256    : {transfer.sha256 or '-'}")
    if transfer.authorization is not None:
        print(f"  authority : {transfer.authorization.describe()}")


async def _run(args: argparse.Namespace) -> int:
    # The gate: a write names its confirmation before anything connects.
    if args.output and args.confirm:
        raise CliError("--confirm only applies to --input; a read stores nothing on the device.")
    if args.input and not args.confirm:
        raise CliError(
            "--input replaces the device file; repeat the command with --confirm to allow it."
        )
    payload = b""
    if args.input:
        try:
            payload = Path(args.input).read_bytes()
        except OSError as exc:
            raise CliError(f"Could not read {args.input}: {exc}") from exc
        if not payload:
            raise CliError(f"{args.input} is empty; nothing was sent.")
        if len(payload) > MAX_FILE_TRANSFER_BYTES:
            raise CliError(
                f"{len(payload)} bytes exceed the {MAX_FILE_TRANSFER_BYTES}-byte limit of one "
                "transfer; nothing was sent."
            )

    settings = settings_from_args(args)
    trust_store = TrustStore(args.trust_store) if args.trust_store else TrustStore()
    service = OpcUaService(trust_store=trust_store)
    progress = ProgressPrinter(sys.stderr, quiet=args.quiet)
    if settings.is_secure:
        await approve_server_certificate(service, settings, args, trust_store, progress)
    node_id = normalise_node_id(args.node)
    await service.connect(settings)
    try:
        if args.input:
            progress.note(f"Writing {len(payload)} byte(s) to {node_id}")
            transfer = await service.write_device_file(
                node_id, payload, chunk_bytes=int(args.chunk_bytes), reference="opcua-file"
            )
        else:
            progress.note(f"Reading the file of {node_id}")
            transfer = await service.read_device_file(
                node_id, chunk_bytes=int(args.chunk_bytes), reference="opcua-file"
            )
    finally:
        await service.shutdown()

    if args.output:
        try:
            Path(args.output).write_bytes(transfer.data)
        except OSError as exc:
            raise CliError(f"Could not write {args.output}: {exc}") from exc
    _print_transfer(transfer, as_json=args.json, output=str(args.output or ""))
    return EXIT_OK if transfer.status == STATUS_PASSED else EXIT_INVALID_OUTPUT


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_logging(args)
    try:
        return asyncio.run(_run(args))
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except OpcUaExplorerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        return EXIT_FAILED


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
