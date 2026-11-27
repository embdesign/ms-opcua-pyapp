"""Unit tests for the headless device-file CLI (no network)."""

from __future__ import annotations

import pytest

from opcua_explorer import cli_file
from opcua_explorer.cli import EXIT_USAGE

ENDPOINT = "opc.tcp://127.0.0.1:4840"


def _args(*extra: str):
    return cli_file.build_parser().parse_args(
        ["--endpoint", ENDPOINT, "--node", "ns=2;s=DeviceConfig", *extra]
    )


def test_one_direction_is_required() -> None:
    with pytest.raises(SystemExit):
        cli_file.build_parser().parse_args(["--endpoint", ENDPOINT, "--node", "i=1"])


def test_output_and_input_are_mutually_exclusive() -> None:
    with pytest.raises(SystemExit):
        _args("--output", "a.bin", "--input", "b.bin")


def test_an_upload_without_confirm_stops_before_connecting(capsys) -> None:
    code = cli_file.main(["--endpoint", ENDPOINT, "--node", "i=1", "--input", "config.bin"])

    assert code == EXIT_USAGE
    assert "--confirm" in capsys.readouterr().err


def test_confirm_is_refused_for_a_read(capsys) -> None:
    code = cli_file.main(["--endpoint", ENDPOINT, "--node", "i=1", "--output", "a.bin", "--confirm"])

    assert code == EXIT_USAGE
    assert "stores nothing on the device" in capsys.readouterr().err


def test_an_empty_local_file_is_refused_before_connecting(tmp_path, capsys) -> None:
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")

    code = cli_file.main(
        ["--endpoint", ENDPOINT, "--node", "i=1", "--input", str(empty), "--confirm"]
    )

    assert code == EXIT_USAGE
    assert "empty" in capsys.readouterr().err


def test_a_missing_local_file_is_refused_before_connecting(tmp_path, capsys) -> None:
    code = cli_file.main(
        [
            "--endpoint",
            ENDPOINT,
            "--node",
            "i=1",
            "--input",
            str(tmp_path / "nope.bin"),
            "--confirm",
        ]
    )

    assert code == EXIT_USAGE
    assert "Could not read" in capsys.readouterr().err
