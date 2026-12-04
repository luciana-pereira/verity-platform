"""TLS do cliente RPC (ADR-0020): certificado e hostname sempre verificados.

Servidor TLS real em 127.0.0.1 com certificados gerados no teste; nenhuma rede externa. A
conexão usa o mesmo `_PinnedHttpsConnection` da produção, que conecta ao endereço já validado e
confere o certificado do nome original.
"""

import socket
import ssl
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from verity.transaction_intelligence.infrastructure.evm_rpc import (
    PinnedHttpsTransport,
    _PinnedHttpsConnection,
    tls_context,
)

HOST = "rpc.verity.test"
NOW = datetime.now(UTC)
Issued = tuple[ec.EllipticCurvePrivateKey, x509.Certificate]


def _name(common: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])


def _key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _ca() -> Issued:
    key = _key()
    cert = (x509.CertificateBuilder().subject_name(_name("VERITY test CA"))
            .issuer_name(_name("VERITY test CA")).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(NOW - timedelta(days=1)).not_valid_after(NOW + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True,
                                         crl_sign=True, content_commitment=False,
                                         key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False,
                                         decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                           critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def _leaf(issuer: Issued | None, dns: str, *, expired: bool = False) -> Issued:
    key = _key()
    signer_key, issuer_name = (key, _name(dns)) if issuer is None else (issuer[0],
                                                                        issuer[1].subject)
    start, end = ((NOW - timedelta(days=3), NOW - timedelta(days=2)) if expired
                  else (NOW - timedelta(days=1), NOW + timedelta(days=1)))
    builder = (x509.CertificateBuilder().subject_name(_name(dns)).issuer_name(issuer_name)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(start).not_valid_after(end)
               .add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), critical=False)
               .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True))
    if issuer is not None:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer[0].public_key()),
            critical=False)
    return key, builder.sign(signer_key, hashes.SHA256())


def _pem(path: Path, cert: x509.Certificate, key: ec.EllipticCurvePrivateKey | None = None) -> Path:
    data = cert.public_bytes(serialization.Encoding.PEM)
    if key is not None:
        data += key.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    path.write_bytes(data)
    return path


def _read_request(conn: ssl.SSLSocket) -> None:
    """Lê cabeçalhos e corpo inteiros antes de responder (o cliente os envia separados)."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            return
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = next((int(line.split(b":", 1)[1]) for line in head.split(b"\r\n")
                   if line.lower().startswith(b"content-length:")), 0)
    while len(body) < length:
        chunk = conn.recv(65536)
        if not chunk:
            return
        body += chunk


class _TlsServer:
    """Aceita conexões TLS e responde um JSON-RPC mínimo; falhas de handshake são ignoradas."""

    def __init__(self, chain_pem: Path) -> None:
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(chain_pem)
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.port = self._socket.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while True:
            try:
                raw, _ = self._socket.accept()
            except OSError:
                return
            try:
                with self._context.wrap_socket(raw, server_side=True) as conn:
                    _read_request(conn)
                    body = b'{"jsonrpc":"2.0","id":1,"result":"0x1"}'
                    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                 b"Content-Length: " + str(len(body)).encode() +
                                 b"\r\nConnection: close\r\n\r\n" + body)
            except (OSError, ssl.SSLError):
                raw.close()

    def close(self) -> None:
        self._socket.close()


@pytest.fixture
def ca(tmp_path: Path) -> Iterator[tuple[Issued, Path]]:
    authority = _ca()
    yield authority, _pem(tmp_path / "ca.pem", authority[1])


def _serve(tmp_path: Path, leaf: Issued, name: str) -> _TlsServer:
    return _TlsServer(_pem(tmp_path / f"{name}.pem", leaf[1], leaf[0]))


def _post(server: _TlsServer, host: str, context: ssl.SSLContext) -> int:
    connection = _PinnedHttpsConnection(host, "127.0.0.1", 3000, context, port=server.port)
    try:
        connection.request("POST", "/", body=b"{}", headers={"Host": host})
        return connection.getresponse().status
    finally:
        connection.close()


def test_the_client_context_always_verifies_certificate_and_hostname() -> None:
    for context in (tls_context(), PinnedHttpsTransport()._tls):
        assert context.verify_mode is ssl.CERT_REQUIRED
        assert context.check_hostname is True
        assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_a_certificate_from_a_trusted_ca_for_the_right_name_is_accepted(
        tmp_path: Path, ca: tuple[Issued, Path]) -> None:
    authority, ca_pem = ca
    server = _serve(tmp_path, _leaf(authority, HOST), "good")
    try:
        assert _post(server, HOST, tls_context(cafile=str(ca_pem))) == 200  # controle positivo
    finally:
        server.close()


def test_a_self_signed_certificate_is_rejected_by_the_production_context(tmp_path: Path) -> None:
    server = _serve(tmp_path, _leaf(None, HOST), "self-signed")
    try:
        with pytest.raises(ssl.SSLCertVerificationError):
            _post(server, HOST, tls_context())
    finally:
        server.close()


def test_a_certificate_from_an_untrusted_ca_is_rejected(
        tmp_path: Path, ca: tuple[Issued, Path]) -> None:
    _, ca_pem = ca
    other = _ca()  # emissor que o cliente não conhece
    server = _serve(tmp_path, _leaf(other, HOST), "untrusted")
    try:
        with pytest.raises(ssl.SSLCertVerificationError):
            _post(server, HOST, tls_context(cafile=str(ca_pem)))
    finally:
        server.close()


def test_a_certificate_for_another_hostname_is_rejected(
        tmp_path: Path, ca: tuple[Issued, Path]) -> None:
    authority, ca_pem = ca
    server = _serve(tmp_path, _leaf(authority, "other.verity.test"), "wrong-name")
    try:
        with pytest.raises(ssl.SSLCertVerificationError):
            _post(server, HOST, tls_context(cafile=str(ca_pem)))
    finally:
        server.close()


def test_an_expired_certificate_is_rejected(
        tmp_path: Path, ca: tuple[Issued, Path]) -> None:
    authority, ca_pem = ca
    server = _serve(tmp_path, _leaf(authority, HOST, expired=True), "expired")
    try:
        with pytest.raises(ssl.SSLCertVerificationError):
            _post(server, HOST, tls_context(cafile=str(ca_pem)))
    finally:
        server.close()
