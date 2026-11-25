"""Offline chain and revocation reporting (no server, generated certificates)."""

from __future__ import annotations

import json

import pytest

from opcua_explorer.config import TrustedCrl, TrustStore
from opcua_explorer.opcua.certificate_chain import (
    certificate_pem,
    inspect_certificate_chain,
    load_crl,
)
from tests.support import (
    certificate_der,
    make_ca_certificate,
    make_certificate_der,
    make_crl_pem,
    make_server_certificate,
)
from tests.support import (
    certificate_pem as certificate_pem_text,
)


def _leaf_and_ca(*, valid_days: int = 90):
    ca, ca_key = make_ca_certificate()
    leaf, _leaf_key = make_server_certificate(ca, ca_key, valid_days=valid_days)
    return leaf, ca, ca_key


def test_a_self_signed_certificate_is_not_approved() -> None:
    report = inspect_certificate_chain(make_certificate_der(common_name="standalone"))

    assert report.status == "self-signed"
    assert report.is_trusted is False
    assert report.links and report.links[0].subject == "CN=standalone"
    assert report.revocation[0].status == "no-crl"


def test_an_approved_fingerprint_is_directly_trusted() -> None:
    leaf, _ca, _key = _leaf_and_ca()

    report = inspect_certificate_chain(
        certificate_der(leaf), trusted_pems=[certificate_pem_text(leaf)]
    )

    assert report.status == "directly-trusted"
    assert report.is_trusted is True
    assert report.trusted_fingerprint == leaf.fingerprint(_hash()).hex()
    assert report.links[0].trusted is True


def test_a_certificate_chains_to_an_approved_ca() -> None:
    leaf, ca, _key = _leaf_and_ca()

    report = inspect_certificate_chain(
        certificate_der(leaf), trusted_pems=[certificate_pem_text(ca)]
    )

    assert report.status == "chained"
    assert report.is_trusted is True
    assert [link.subject.split(",")[0] for link in report.links] == ["CN=test-server", "CN=test-ca"]
    assert report.links[-1].trusted is True
    assert report.trusted_fingerprint == ca.fingerprint(_hash()).hex()
    assert "Chains to the approved certificate CN=test-ca" in report.summary_text()


def test_a_missing_issuer_makes_the_chain_incomplete() -> None:
    leaf, _ca, _key = _leaf_and_ca()

    # The trust store knows an unrelated certificate, so the issuer is unknown.
    other, _other_key = make_ca_certificate(common_name="other-ca")
    report = inspect_certificate_chain(
        certificate_der(leaf), trusted_pems=[certificate_pem_text(other)]
    )

    assert report.status == "incomplete"
    assert any("No certificate for the issuer" in problem for problem in report.problems)
    assert "Chain incomplete" in report.summary_text()


def test_an_empty_trust_store_cannot_build_a_chain() -> None:
    leaf, _ca, _key = _leaf_and_ca()

    report = inspect_certificate_chain(certificate_der(leaf))

    assert report.status == "incomplete"
    assert report.is_trusted is False
    assert report.revocation[0].status == "issuer-unavailable"


def test_a_signature_that_does_not_verify_is_invalid() -> None:
    leaf, _ca, _key = _leaf_and_ca()
    # Same subject, different key: this certificate cannot have issued the leaf.
    fake_ca, _fake_key = make_ca_certificate(common_name="test-ca")

    report = inspect_certificate_chain(
        certificate_der(leaf), trusted_pems=[certificate_pem_text(fake_ca)]
    )

    assert report.status == "invalid"
    assert report.is_trusted is False
    assert any("does not verify" in problem for problem in report.problems)


def test_an_unparseable_certificate_is_reported() -> None:
    report = inspect_certificate_chain(b"not a certificate")

    assert report.status == "unparseable"
    assert report.problems


def test_a_revoked_certificate_is_reported_even_when_the_chain_is_trusted() -> None:
    leaf, ca, ca_key = _leaf_and_ca()

    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(ca, ca_key, revoked=[leaf])],
    )

    assert report.status == "chained"
    assert report.is_revoked is True
    assert report.revocation[0].status == "revoked"
    assert "REVOKED" in report.summary_text()


def test_a_valid_crl_without_the_certificate_reports_not_revoked() -> None:
    leaf, ca, ca_key = _leaf_and_ca()

    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(ca, ca_key)],
    )

    assert report.revocation[0].status == "not-revoked"
    assert "Not revoked" in report.summary_text()


def test_a_crl_from_another_issuer_is_not_used() -> None:
    leaf, ca, ca_key = _leaf_and_ca()
    other_ca, other_key = make_ca_certificate(common_name="other-ca")

    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(other_ca, other_key)],
    )

    assert report.revocation[0].status == "no-crl"
    assert report.revocation[0].detail.startswith("no CRL for CN=test-ca")


def test_a_crl_signed_by_the_wrong_key_is_rejected() -> None:
    leaf, ca, ca_key = _leaf_and_ca()
    _other_ca, other_key = make_ca_certificate(common_name="other-ca")

    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(ca, ca_key, signer_key=other_key)],
    )

    assert report.revocation[0].status == "crl-signature-invalid"
    assert "not signed" in report.revocation[0].detail


def test_an_expired_crl_is_not_used_as_evidence() -> None:
    leaf, ca, ca_key = _leaf_and_ca()

    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(ca, ca_key, next_update_days=-1)],
    )

    assert report.revocation[0].status == "crl-expired"
    assert "Revocation status unknown" in report.summary_text()


def test_the_report_is_json_safe() -> None:
    leaf, ca, ca_key = _leaf_and_ca()
    report = inspect_certificate_chain(
        certificate_der(leaf),
        trusted_pems=[certificate_pem_text(ca)],
        crl_pems=[make_crl_pem(ca, ca_key, revoked=[leaf])],
    )

    payload = json.loads(json.dumps(report.to_dict()))

    assert payload["status"] == "chained"
    assert payload["is_revoked"] is True
    assert payload["links"][0]["subject"].startswith("CN=test-server")


def test_load_crl_round_trips_through_the_trust_store(tmp_path) -> None:
    ca, ca_key = make_ca_certificate()
    path = tmp_path / "test.crl.pem"
    path.write_text(make_crl_pem(ca, ca_key), encoding="utf-8")

    record = load_crl(path)
    store = TrustStore(tmp_path / "trust.json")
    store.add_crl(record)
    reloaded = TrustStore(tmp_path / "trust.json")

    assert isinstance(record, TrustedCrl)
    assert record.issuer == ca.subject.rfc4514_string()
    assert record.pem.startswith("-----BEGIN X509 CRL-----")
    assert [crl.sha256 for crl in reloaded.crls] == [record.sha256]
    assert reloaded.remove_crl(record.sha256) is True
    assert TrustStore(tmp_path / "trust.json").crls == []


def test_load_crl_refuses_a_certificate(tmp_path) -> None:
    ca, _key = make_ca_certificate()
    path = tmp_path / "not-a-crl.pem"
    path.write_text(certificate_pem_text(ca), encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        load_crl(path)
    assert "not a certificate revocation list" in str(excinfo.value)


def test_certificate_pem_never_raises() -> None:
    ca, _key = make_ca_certificate()

    assert certificate_pem(certificate_der(ca)).startswith("-----BEGIN CERTIFICATE-----")
    assert certificate_pem(b"broken") == ""
    assert certificate_pem(None) == ""


def _hash():
    from cryptography.hazmat.primitives import hashes

    return hashes.SHA256()
