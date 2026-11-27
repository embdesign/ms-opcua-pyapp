"""Integration tests for the headless device-file CLI against the demo server."""

from __future__ import annotations

import asyncio
import json

from opcua_explorer import cli_file
from opcua_explorer.demo.demo_server import DEMO_FILE_CONTENT


def _run(argv: list[str]) -> int:
    return cli_file.main(argv)


async def test_cli_reads_a_device_file_to_disk(demo_model, tmp_path) -> None:
    target = tmp_path / "config.bin"

    code = await asyncio.to_thread(
        _run,
        [
            "--endpoint",
            demo_model.endpoint,
            "--node",
            demo_model.node_ids["device_config"],
            "--output",
            str(target),
            "--quiet",
        ],
    )

    assert code == 0
    assert target.read_bytes() == DEMO_FILE_CONTENT


async def test_cli_json_reports_size_and_digest(demo_model, tmp_path, capsys) -> None:
    code = await asyncio.to_thread(
        _run,
        [
            "--endpoint",
            demo_model.endpoint,
            "--node",
            demo_model.node_ids["device_config"],
            "--output",
            str(tmp_path / "config.bin"),
            "--json",
            "--quiet",
        ],
    )

    assert code == 0
    document = json.loads(capsys.readouterr().out)
    assert document["format"] == "opcua-file"
    assert document["version"] == 1
    assert document["transfer"]["size"] == len(DEMO_FILE_CONTENT)
    assert len(document["transfer"]["sha256"]) == 64
    assert "data" not in document["transfer"]


async def test_cli_writes_a_file_and_reads_it_back(demo_model, tmp_path) -> None:
    source = tmp_path / "new-config.bin"
    source.write_bytes(b"speed=800\n" * 400)
    node = demo_model.node_ids["device_config"]

    code = await asyncio.to_thread(
        _run,
        ["--endpoint", demo_model.endpoint, "--node", node, "--input", str(source), "--confirm", "--quiet"],
    )
    assert code == 0

    target = tmp_path / "back.bin"
    code = await asyncio.to_thread(
        _run,
        ["--endpoint", demo_model.endpoint, "--node", node, "--output", str(target), "--quiet"],
    )
    assert code == 0
    assert target.read_bytes() == source.read_bytes()
