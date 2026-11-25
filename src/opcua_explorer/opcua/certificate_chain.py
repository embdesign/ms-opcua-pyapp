"""Offline chain and revocation evidence for a presented server certificate.

A server presents one certificate; an operator approves a fingerprint. This
module reports what the approved certificates and the loaded CRLs can prove about
that certificate: whether it chains to an approval, which links were checked, and
whether any of them is revoked. It never changes a trust decision and never turns
"no CRL" into "not revoked".

Everything here is local (``cryptography`` only): no network call, no OCSP, and
no session.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from ..config import TrustedCrl
from ..models import CertificateChainReport, ChainLink, RevocationCheck, iso_utc

__all__ = [
    "certificate_der_from_bytes",
    "certificate_pem",
    "inspect_certificate_chain",
    "load_crl",
]


def certificate_der_from_bytes(data: bytes | None) -> bytes | None:
    """DER form of a certificate file's content (PEM or DER), or ``None``.

    Used when an operator imports a CA certificate: the file may be either form and
    an unusable file must be reported, never half-imported.
    """
    if not data:
        return None
    try:
        if b"-----BEGIN" in data:
            certificate = x509.load_pem_x509_certificate(data)
            return certificate.public_bytes(serialization.Encoding.DER)
        x509.load_der_x509_certificate(data)
        return data
    except Exception:  # noqa: BLE001 - "this is not a certificate" is the answer
        return None


def _now() -> datetime:
    return datetime.now(UTC)


def certificate_pem(der: bytes | None) -> str:
    """PEM text of a DER certificate, for the trust store. Never raises."""
    if not der:
        return ""
    try:
        return x509.load_der_x509_certificate(der).public_bytes(serialization.Encoding.PEM).decode("ascii")
    except Exception:  # noqa: BLE001 - a malformed certificate simply has no PEM form
        return ""


def load_crl(path: str | Path) -> TrustedCrl:
    """Read a CRL file (PEM or DER) and return its store record.

    Raises :class:`ValueError` with a readable message when the file is not a CRL;
    the caller decides how to report that (CLI usage error, GUI message).
    """
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ValueError(f"{target} could not be read: {exc}") from exc
    try:
        crl = x509.load_pem_x509_crl(raw) if b"-----BEGIN" in raw else x509.load_der_x509_crl(raw)
    except Exception as exc:  # noqa: BLE001 - any parse failure is the same operator problem
        raise ValueError(f"{target} is not a certificate revocation list: {exc}") from exc
    der = crl.public_bytes(serialization.Encoding.DER)
    digest = hashes.Hash(hashes.SHA256())
    digest.update(der)
    next_update = crl.next_update_utc
    return TrustedCrl(
        sha256=digest.finalize().hex(),
        issuer=crl.issuer.rfc4514_string(),
        this_update=iso_utc(crl.last_update_utc),
        next_update=iso_utc(next_update),
        pem=crl.public_bytes(serialization.Encoding.PEM).decode("ascii"),
    )


def _sha256(certificate: x509.Certificate) -> str:
    return certificate.fingerprint(hashes.SHA256()).hex()


def _times(certificate: x509.Certificate) -> tuple[str | None, str | None]:
    not_before = getattr(certificate, "not_valid_before_utc", None) or certificate.not_valid_before.replace(tzinfo=UTC)
    not_after = getattr(certificate, "not_valid_after_utc", None) or certificate.not_valid_after.replace(tzinfo=UTC)
    return iso_utc(not_before), iso_utc(not_after)


def _certs_from_pems(pems: Sequence[str], report: CertificateChainReport, what: str) -> list[x509.Certificate]:
    certificates: list[x509.Certificate] = []
    for index, pem in enumerate(pems, start=1):
        try:
            certificates.append(x509.load_pem_x509_certificate(str(pem).encode("ascii")))
        except Exception as exc:  # noqa: BLE001 - one bad entry must not stop the report
            report.notes.append(f"Trust store {what} #{index} could not be parsed: {exc}")
    return certificates


def _crls_from_pems(pems: Sequence[str], report: CertificateChainReport) -> list[x509.CertificateRevocationList]:
    crls: list[x509.CertificateRevocationList] = []
    for index, pem in enumerate(pems, start=1):
        try:
            crls.append(x509.load_pem_x509_crl(str(pem).encode("ascii")))
        except Exception as exc:  # noqa: BLE001
            report.notes.append(f"CRL #{index} in the trust store could not be parsed: {exc}")
    return crls


def _issuer_of(
    certificate: x509.Certificate,
    pool: list[x509.Certificate],
    report: CertificateChainReport,
) -> x509.Certificate | None:
    """The pool certificate that issued ``certificate``, if any verifies."""
    failures: list[str] = []
    for candidate in pool:
        if candidate.subject != certificate.issuer:
            continue
        try:
            certificate.verify_directly_issued_by(candidate)
        except Exception as exc:  # noqa: BLE001 - reported, not raised
            failures.append(f"{candidate.subject.rfc4514_string()}: {exc}")
            continue
        return candidate
    if failures:
        report.status = "invalid"
        report.problems.append(
            "A certificate for the issuer is in the trust store but does not verify the signature: "
            + "; ".join(failures)
            + "."
        )
    else:
        report.status = "incomplete"
        report.problems.append(
            f"No certificate for the issuer {certificate.issuer.rfc4514_string()} is in the trust store."
        )
    return None


def _build_chain(
    leaf: x509.Certificate,
    pool: list[x509.Certificate],
    approved: set[str],
    report: CertificateChainReport,
) -> list[x509.Certificate]:
    """Walk from the leaf to an approved certificate or to the end of the pool."""
    chain = [leaf]
    seen = {_sha256(leaf)}
    while _sha256(chain[-1]) not in approved:
        current = chain[-1]
        if current.subject == current.issuer:
            break
        issuer = _issuer_of(current, pool, report)
        if issuer is None:
            break
        digest = _sha256(issuer)
        if digest in seen:
            report.status = "invalid"
            report.problems.append("The certificate chain contains a loop.")
            break
        seen.add(digest)
        chain.append(issuer)
    return chain


def _revocation_checks(
    chain: list[x509.Certificate],
    crls: list[x509.CertificateRevocationList],
    report: CertificateChainReport,
) -> list[RevocationCheck]:
    """Check every certificate except the trust anchor against the loaded CRLs."""
    checks: list[RevocationCheck] = []
    checkable = chain[:-1] if len(chain) > 1 else chain
    for position, certificate in enumerate(checkable):
        subject = certificate.subject.rfc4514_string()
        digest = _sha256(certificate)
        issuer = chain[position + 1] if position + 1 < len(chain) else None
        if issuer is None and certificate.subject != certificate.issuer:
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="issuer-unavailable",
                    detail="the issuing certificate is not in the trust store",
                )
            )
            continue
        candidates = [crl for crl in crls if crl.issuer == certificate.issuer]
        if not candidates:
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="no-crl",
                    detail=f"no CRL for {certificate.issuer.rfc4514_string()} in the trust store",
                )
            )
            continue
        # The freshest list wins; older ones are superseded by it.
        candidates.sort(key=lambda crl: crl.last_update_utc, reverse=True)
        crl = candidates[0]
        try:
            signature_ok = crl.is_signature_valid((issuer or certificate).public_key())
        except Exception as exc:  # noqa: BLE001 - unsupported algorithm or key
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="crl-signature-invalid",
                    detail=f"the CRL signature could not be checked: {exc}",
                )
            )
            continue
        if not signature_ok:
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="crl-signature-invalid",
                    detail="the CRL is not signed by the issuing certificate",
                )
            )
            continue
        next_update = crl.next_update_utc
        if next_update is None or next_update < _now():
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="crl-expired",
                    detail=f"the CRL expired {iso_utc(next_update) if next_update else '(no nextUpdate)'}",
                )
            )
            continue
        entry = crl.get_revoked_certificate_by_serial_number(certificate.serial_number)
        if entry is not None:
            revoked_at = getattr(entry, "revocation_date_utc", None) or entry.revocation_date.replace(tzinfo=UTC)
            checks.append(
                RevocationCheck(
                    subject=subject,
                    sha256=digest,
                    status="revoked",
                    detail=f"revoked at {iso_utc(revoked_at)}",
                )
            )
            continue
        checks.append(
            RevocationCheck(
                subject=subject,
                sha256=digest,
                status="not-revoked",
                detail=f"CRL valid until {iso_utc(next_update)}",
            )
        )
    return checks


def inspect_certificate_chain(
    der: bytes | None,
    *,
    trusted_pems: Sequence[str] = (),
    crl_pems: Sequence[str] = (),
) -> CertificateChainReport:
    """Report how a presented certificate relates to the approved certificates.

    ``trusted_pems`` and ``crl_pems`` are the trust store's persisted PEM texts.
    The result is evidence for the operator: it never grants access, never turns
    "unknown" into "not revoked", and an expired link or a broken signature is a
    problem even when a fingerprint is approved (``is_trusted`` then stays False).
    """
    report = CertificateChainReport()
    if not der:
        report.problems.append("The endpoint did not provide a server certificate.")
        return report
    try:
        leaf = x509.load_der_x509_certificate(der)
    except Exception as exc:  # noqa: BLE001 - unparseable is a valid report
        report.status = "unparseable"
        report.problems.append(f"The certificate could not be parsed: {exc}")
        return report

    pool = _certs_from_pems(trusted_pems, report, "certificate")
    approved = {_sha256(certificate) for certificate in pool}
    leaf_digest = _sha256(leaf)
    chain = _build_chain(leaf, pool, approved, report)
    final_digest = _sha256(chain[-1])

    if leaf_digest in approved:
        report.status = "directly-trusted"
        report.trusted_fingerprint = leaf_digest
    elif final_digest in approved:
        report.status = "chained"
        report.trusted_fingerprint = final_digest
    elif report.status not in ("invalid", "incomplete"):
        report.status = "self-signed" if len(chain) == 1 else "untrusted-root"

    for certificate in chain:
        not_before, not_after = _times(certificate)
        problems: list[str] = []
        if not_after and not_after < iso_utc(_now()):
            problems.append("expired")
        link = ChainLink(
            subject=certificate.subject.rfc4514_string(),
            issuer=certificate.issuer.rfc4514_string(),
            sha256=_sha256(certificate),
            not_before=not_before,
            not_after=not_after,
            trusted=_sha256(certificate) in approved,
            problems=problems,
        )
        report.links.append(link)
        report.problems.extend(f"{link.subject} is {problem}." for problem in problems)

    report.revocation = _revocation_checks(chain, _crls_from_pems(crl_pems, report), report)
    return report
