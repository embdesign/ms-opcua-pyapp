"""Security dialogs of the Connection tab.

Keeping them out of ``connection_tab.py`` leaves that module focused on the
connection form, discovery/connect flow and the reconnect state machine.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...models import CertificateChainReport, EndpointInfo
from ...opcua.certificate_chain import certificate_der_from_bytes, certificate_pem, load_crl
from ...opcua.client_service import OpcUaService
from ...opcua.security import CertificateSummary, summarize_certificate
from ..theme import mono_font

_logger = logging.getLogger(__name__)


def _selectable(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setWordWrap(True)
    return label


class CertificateReviewDialog(QDialog):
    """Blocking, explicit approval of an unknown server certificate."""

    def __init__(
        self,
        parent: QWidget | None,
        endpoint: EndpointInfo,
        summary: CertificateSummary,
        *,
        replacing_fingerprint: str | None = None,
        report: CertificateChainReport | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review server certificate")
        self.setModal(True)
        self.resize(720, 520)
        self._summary = summary

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = QLabel("Unknown server certificate")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        intro = QLabel(
            "This server presented a certificate that has not been approved on this computer. "
            "Compare the SHA-256 fingerprint with the value published by the server's operator. "
            "If it does not match, do not connect."
        )
        intro.setWordWrap(True)
        intro.setObjectName("warningLabel")
        layout.addWidget(intro)

        if replacing_fingerprint:
            changed = QLabel(
                "This endpoint was trusted before with a different certificate. "
                "A changed certificate can be legitimate (renewal) or a sign of interception."
            )
            changed.setWordWrap(True)
            changed.setObjectName("errorLabel")
            layout.addWidget(changed)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("Endpoint:", _selectable(endpoint.endpoint_url))
        form.addRow("Security:", _selectable(endpoint.label()))
        form.addRow("Subject:", _selectable(summary.subject or "(could not be parsed)"))
        form.addRow("Issuer:", _selectable(summary.issuer or "(could not be parsed)"))
        form.addRow("Valid from:", _selectable(summary.not_before or "unknown"))
        form.addRow("Valid until:", _selectable(summary.not_after or "unknown"))
        if summary.dns_names:
            form.addRow("DNS names:", _selectable(", ".join(summary.dns_names)))
        if summary.parse_error:
            form.addRow("Parse error:", _selectable(summary.parse_error))
        layout.addLayout(form)

        if report is not None and report.links:
            chain_title = QLabel("Chain and revocation")
            chain_title.setObjectName("subTitle")
            layout.addWidget(chain_title)
            chain_text = QLabel(report.summary_text())
            chain_text.setWordWrap(True)
            chain_text.setObjectName("errorLabel" if (report.is_revoked or report.has_problems) else "hintLabel")
            layout.addWidget(chain_text)
            if report.is_revoked:
                revoked = QLabel(
                    "This certificate is listed as revoked. Do not connect; ask the server's operator for "
                    "the replacement certificate."
                )
                revoked.setObjectName("errorLabel")
                revoked.setWordWrap(True)
                layout.addWidget(revoked)

        fingerprint_label = QLabel("SHA-256 fingerprint")
        fingerprint_label.setObjectName("subTitle")
        layout.addWidget(fingerprint_label)

        fingerprint = QLabel(summary.fingerprint_colon)
        fingerprint.setObjectName("fingerprint")
        fingerprint.setFont(mono_font(9))
        fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        fingerprint.setWordWrap(True)
        layout.addWidget(fingerprint)

        if summary.is_expired:
            expired = QLabel("This certificate is expired. Prefer fixing the server certificate first.")
            expired.setObjectName("errorLabel")
            expired.setWordWrap(True)
            layout.addWidget(expired)

        self._confirm = QCheckBox("I verified this fingerprint out-of-band and trust this server")
        self._confirm.toggled.connect(self._sync_buttons)
        layout.addWidget(self._confirm)

        buttons = QDialogButtonBox()
        self._trust_button = buttons.addButton("Trust and connect", QDialogButtonBox.AcceptRole)
        self._trust_button.setObjectName("primary")
        cancel = buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        self._trust_button.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        cancel.setDefault(True)
        layout.addWidget(buttons)

    def _sync_buttons(self, checked: bool) -> None:
        self._trust_button.setEnabled(checked)

    @classmethod
    def ask(
        cls,
        parent: QWidget | None,
        endpoint: EndpointInfo,
        summary: CertificateSummary,
        *,
        replacing_fingerprint: str | None = None,
        report: CertificateChainReport | None = None,
    ) -> bool:
        dialog = cls(
            parent, endpoint, summary, replacing_fingerprint=replacing_fingerprint, report=report
        )
        return dialog.exec() == QDialog.Accepted


class TrustStoreDialog(QDialog):
    """Review and remove previously approved server certificates."""

    def __init__(self, parent: QWidget | None, service: OpcUaService) -> None:
        super().__init__(parent)
        self._service = service
        self.setWindowTitle("Trusted server certificates")
        self.resize(860, 420)

        layout = QVBoxLayout(self)
        note = QLabel(
            "Certificates listed here were approved explicitly by an operator; CA certificates listed as "
            "anchors are only used to report which approval a new certificate chains to. "
            "Removing an entry means the next connection to that server requires a new review; removing "
            "an anchor only makes the chain report incomplete again."
        )
        note.setWordWrap(True)
        note.setObjectName("hintLabel")
        layout.addWidget(note)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["SHA-256 (first 32)", "Subject", "Endpoint", "Approved", "Valid until", "Kind"]
        )
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        for index in (0, 2, 3, 4, 5):
            header.setSectionResizeMode(index, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self._table, 1)

        self._crls_label = QLabel()
        self._crls_label.setObjectName("hintLabel")
        self._crls_label.setWordWrap(True)
        layout.addWidget(self._crls_label)

        buttons = QHBoxLayout()
        remove = QPushButton("Remove selected")
        remove.setObjectName("danger")
        remove.clicked.connect(self._remove_selected)
        import_ca = QPushButton("Import CA certificate…")
        import_ca.setToolTip(
            "Add a CA certificate as a chain anchor. It is not an approval: a server certificate is still "
            "accepted only after its own fingerprint is approved."
        )
        import_ca.clicked.connect(self._import_anchor)
        load_crl_btn = QPushButton("Load CRL…")
        load_crl_btn.setToolTip("Load a certificate revocation list; it is used when a server certificate is reviewed.")
        load_crl_btn.clicked.connect(self._load_crl_file)
        remove_crls = QPushButton("Remove CRLs")
        remove_crls.clicked.connect(self._remove_crls)
        close = QPushButton("Close")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        buttons.addWidget(remove)
        buttons.addWidget(import_ca)
        buttons.addWidget(load_crl_btn)
        buttons.addWidget(remove_crls)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

        self._reload()

    def _reload(self) -> None:
        store = self._service.trust_store
        rows: list[tuple[object, str]] = [(entry, "approval") for entry in store.entries]
        rows.extend((anchor, "anchor") for anchor in store.anchors)
        self._table.setRowCount(len(rows))
        for row, (record, kind) in enumerate(rows):
            values = [
                record.sha256[:32],
                record.subject,
                getattr(record, "endpoint_url", ""),
                record.added_utc,
                record.not_after or "",
                "CA anchor" if kind == "anchor" else "server approval",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if column == 0:
                    item.setToolTip(record.sha256)
                    item.setData(Qt.UserRole, (kind, record.sha256))
                self._table.setItem(row, column, item)
        crls = store.crls
        if crls:
            newest = crls[-1]
            self._crls_label.setText(
                f"{len(crls)} CRL(s) loaded; newest from {newest.issuer}, valid until {newest.next_update}. "
                "They are used only to report a certificate's revocation status."
            )
        else:
            self._crls_label.setText(
                "No CRLs loaded: a server certificate's revocation status is reported as unknown."
            )

    def _remove_selected(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        sha_item = self._table.item(row, 0)
        if sha_item is None:
            return
        data = sha_item.data(Qt.UserRole)
        if not data:
            return
        kind, sha256 = data
        store = self._service.trust_store
        if kind == "anchor":
            question = f"Remove the chain anchor for\n{sha_item.toolTip()}\n\nChain reports become incomplete again; no approval is removed."
        else:
            entry = store.get(sha256)
            subject = entry.subject if entry else "this certificate"
            question = f"Remove the approval for\n{subject}\n\n{entry.endpoint_url if entry else ''}?"
        if QMessageBox.question(self, "Remove entry", question) == QMessageBox.Yes:
            removed = store.remove_anchor(sha256) if kind == "anchor" else store.remove(sha256)
            if removed:
                _logger.info("Removed %s %s…", "anchor" if kind == "anchor" else "trusted certificate", sha256[:16])
            self._reload()

    def _import_anchor(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Import CA certificate", "", "Certificates (*.pem *.der *.crt *.cer);;All files (*)"
        )
        if not path:
            return
        try:
            raw = Path(path).read_bytes()
        except OSError as exc:
            QMessageBox.warning(self, "Certificate not imported", f"{path} could not be read: {exc}")
            return
        der = certificate_der_from_bytes(raw)
        if der is None:
            QMessageBox.warning(self, "Certificate not imported", f"{path} does not contain a certificate.")
            return
        summary = summarize_certificate(der)
        if not summary.sha256:
            QMessageBox.warning(self, "Certificate not imported", "The certificate could not be fingerprinted.")
            return
        self._service.trust_store.add_anchor(
            sha256=summary.sha256,
            subject=summary.subject,
            not_after=summary.not_after,
            pem=certificate_pem(der),
        )
        _logger.info("Imported CA anchor %s (%s)", summary.subject or "unknown subject", summary.fingerprint_colon)
        self._reload()

    def _load_crl_file(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Load certificate revocation list", "", "CRLs (*.crl *.pem *.der);;All files (*)"
        )
        if not path:
            return
        try:
            record = load_crl(path)
        except ValueError as exc:
            QMessageBox.warning(self, "CRL not loaded", str(exc))
            return
        self._service.trust_store.add_crl(record)
        _logger.info("Loaded CRL from %s (issuer %s)", path, record.issuer)
        self._reload()

    def _remove_crls(self) -> None:
        store = self._service.trust_store
        if not store.crls:
            return
        if QMessageBox.question(
            self,
            "Remove CRLs",
            f"Remove {len(store.crls)} loaded CRL(s)? Revocation status becomes unknown again.",
        ) != QMessageBox.Yes:
            return
        for crl in list(store.crls):
            store.remove_crl(crl.sha256)
        self._reload()
