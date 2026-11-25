"""Certificate dialogs: the chain/revocation evidence and the trust store actions."""

from __future__ import annotations

from PySide6.QtWidgets import QFileDialog, QLabel

from opcua_explorer.config import TrustStore
from opcua_explorer.gui.tabs.connection_dialogs import CertificateReviewDialog, TrustStoreDialog
from opcua_explorer.models import CertificateChainReport, ChainLink, EndpointInfo, RevocationCheck
from opcua_explorer.opcua.client_service import OpcUaService
from opcua_explorer.opcua.security import summarize_certificate

from ..support import certificate_pem, make_ca_certificate, make_certificate_der, make_crl_pem


def _endpoint() -> EndpointInfo:
    return EndpointInfo(
        endpoint_url="opc.tcp://demo:4840",
        security_policy_uri="http://opcfoundation.org/UA/SecurityPolicy#Basic256Sha256",
        security_policy_label="Basic256Sha256",
        security_mode="SignAndEncrypt",
        security_level=70,
    )


def _report(*, revoked: bool) -> CertificateChainReport:
    return CertificateChainReport(
        status="chained",
        links=[
            ChainLink(subject="CN=plant-server", issuer="CN=test-ca", sha256="ab" * 32),
            ChainLink(subject="CN=test-ca", issuer="CN=test-ca", sha256="cd" * 32, trusted=True),
        ],
        revocation=[
            RevocationCheck(
                subject="CN=plant-server",
                sha256="ab" * 32,
                status="revoked" if revoked else "not-revoked",
                detail="revoked at 2026-11-01T00:00:00Z" if revoked else "CRL valid until 2026-12-01T00:00:00Z",
            )
        ],
    )


def _labels(widget) -> str:
    return " ".join(label.text() for label in widget.findChildren(QLabel))


def test_the_review_dialog_shows_chain_and_revocation_evidence(qapp) -> None:
    summary = summarize_certificate(make_certificate_der(common_name="plant-server"))

    dialog = CertificateReviewDialog(None, _endpoint(), summary, report=_report(revoked=True))
    try:
        text = _labels(dialog)
        assert "Chains to the approved certificate CN=test-ca" in text
        assert "REVOKED" in text
        assert "Do not connect" in text
        # The approval stays an explicit act even with a revoked certificate.
        assert dialog._trust_button.isEnabled() is False
        dialog._confirm.setChecked(True)
        assert dialog._trust_button.isEnabled() is True
    finally:
        dialog.deleteLater()


def test_the_review_dialog_without_a_report_stays_the_same(qapp) -> None:
    summary = summarize_certificate(make_certificate_der())

    dialog = CertificateReviewDialog(None, _endpoint(), summary)
    try:
        text = _labels(dialog)
        assert "Chain and revocation" not in text
        assert summary.fingerprint_colon in text
    finally:
        dialog.deleteLater()


def test_the_trust_store_dialog_imports_an_anchor_and_a_crl(qapp, tmp_path, monkeypatch) -> None:
    store = TrustStore(tmp_path / "trust.json")
    service = OpcUaService(trust_store=store)
    ca, ca_key = make_ca_certificate()
    ca_path = tmp_path / "ca.pem"
    ca_path.write_text(certificate_pem(ca), encoding="utf-8")
    crl_path = tmp_path / "ca.crl.pem"
    crl_path.write_text(make_crl_pem(ca, ca_key), encoding="utf-8")

    dialog = TrustStoreDialog(None, service)
    try:
        assert "No CRLs loaded" in dialog._crls_label.text()

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(ca_path), ""))
        dialog._import_anchor()
        assert [anchor.subject.split(",")[0] for anchor in store.anchors] == ["CN=test-ca"]
        assert dialog._table.rowCount() == 1
        assert dialog._table.item(0, 5).text() == "CA anchor"

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(crl_path), ""))
        dialog._load_crl_file()
        assert len(store.crls) == 1
        assert "1 CRL(s) loaded" in dialog._crls_label.text()

        # An anchor is not an approval.
        assert store.is_trusted(store.anchors[0].sha256) is False
    finally:
        dialog.deleteLater()


def test_a_crl_that_is_not_a_crl_is_refused(qapp, tmp_path, monkeypatch) -> None:
    store = TrustStore(tmp_path / "trust.json")
    dialog = TrustStoreDialog(None, OpcUaService(trust_store=store))
    bad = tmp_path / "bad.pem"
    bad.write_text("not a CRL", encoding="utf-8")
    warnings: list[str] = []

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(bad), ""))
    monkeypatch.setattr(
        "opcua_explorer.gui.tabs.connection_dialogs.QMessageBox.warning",
        lambda parent, title, text: warnings.append(text),
    )
    try:
        dialog._load_crl_file()
        assert store.crls == []
        assert warnings and "not a certificate revocation list" in warnings[0]
    finally:
        dialog.deleteLater()
