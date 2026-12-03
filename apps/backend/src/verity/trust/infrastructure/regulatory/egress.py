"""Cliente HTTPS de saída restrito (ADR-0020): único módulo do backend que abre conexão de rede.

Proteções: só destinos de uma allowlist de nomes de host fixos (a entrada do usuário nunca é
destino), só HTTPS na porta 443, sem credenciais na URL, sem proxy do ambiente, resolução de nome
com validação de TODOS os endereços (público e global) e conexão ao endereço validado, com SNI e
certificado do nome original (o endereço não é resolvido de novo, o que impede DNS rebinding),
redirecionamento só para outro destino que também passe na allowlist, limite de tamanho e de
tempo, e `Accept-Encoding: identity` para não aceitar compressão inesperada.
"""

import http.client
import ipaddress
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit, urlunsplit

ALLOWED_HOSTS = frozenset({"dados.cvm.gov.br", "olinda.bcb.gov.br"})
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
MAX_REDIRECTS = 2
USER_AGENT = "verity-regulatory-etl/1"

Resolver = Callable[[str, int], list[str]]


class EgressCode(StrEnum):
    DESTINATION_NOT_ALLOWED = "DESTINATION_NOT_ALLOWED"
    ADDRESS_NOT_PUBLIC = "ADDRESS_NOT_PUBLIC"
    RESOLUTION_FAILED = "RESOLUTION_FAILED"
    REDIRECT_NOT_ALLOWED = "REDIRECT_NOT_ALLOWED"
    TOO_LARGE = "TOO_LARGE"
    UNAVAILABLE = "UNAVAILABLE"
    HTTP_ERROR = "HTTP_ERROR"


class EgressError(Exception):
    def __init__(self, code: EgressCode, status: int | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def is_public_address(value: str) -> bool:
    """Endereço roteável na internet pública: nega loopback, privado, link-local (inclui o de
    metadados de nuvem), CGNAT, multicast, reservado, não especificado e IPv4 mapeado em IPv6."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise EgressError(EgressCode.RESOLUTION_FAILED) from error
    return sorted({str(info[4][0]) for info in infos})


class _PinnedHttpsConnection(http.client.HTTPSConnection):
    """Conecta ao endereço já validado, mantendo SNI e verificação do certificado do nome."""

    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)  # type: ignore[attr-defined]


ConnectionFactory = Callable[[str, str, float], http.client.HTTPSConnection]


def _pinned(host: str, address: str, timeout: float) -> http.client.HTTPSConnection:
    return _PinnedHttpsConnection(host, address, timeout)


class EgressClient:
    def __init__(
        self,
        *,
        allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
        resolver: Resolver = system_resolver,
        connection_factory: ConnectionFactory = _pinned,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_bytes: int = DEFAULT_MAX_BYTES,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._allowed = allowed_hosts
        self._resolver = resolver
        self._connect = connection_factory
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._monotonic = monotonic

    def _validated_target(self, url: str) -> tuple[str, str]:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if (
            parts.scheme != "https"
            or host not in self._allowed
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
        ):
            raise EgressError(EgressCode.DESTINATION_NOT_ALLOWED)
        path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        return host, path

    def _pick_address(self, host: str) -> str:
        addresses = self._resolver(host, 443)
        if not addresses or not all(is_public_address(address) for address in addresses):
            raise EgressError(EgressCode.ADDRESS_NOT_PUBLIC)
        return addresses[0]

    def get(self, url: str, headers: dict[str, str] | None = None) -> HttpResponse:
        deadline = self._monotonic() + self._timeout * 2
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            host, path = self._validated_target(current)
            address = self._pick_address(host)
            response = self._request(host, address, path, headers or {}, deadline)
            if response.status in (301, 302, 307, 308):
                location = response.headers.get("location", "")
                target = urlsplit(location)
                current = (
                    location
                    if target.scheme
                    else urlunsplit(("https", host, target.path or "/", target.query, ""))
                )
                continue
            if response.status != 200:
                raise EgressError(EgressCode.HTTP_ERROR, response.status)
            return response
        raise EgressError(EgressCode.REDIRECT_NOT_ALLOWED)

    def _request(
        self, host: str, address: str, path: str, extra: dict[str, str], deadline: float
    ) -> HttpResponse:
        connection = self._connect(host, address, self._timeout)
        try:
            headers = {
                "Host": host,
                "User-Agent": USER_AGENT,
                "Accept-Encoding": "identity",
                **extra,
            }
            connection.request("GET", path, headers=headers)
            raw = connection.getresponse()
            body = bytearray()
            while chunk := raw.read(64 * 1024):
                body.extend(chunk)
                if len(body) > self._max_bytes:
                    raise EgressError(EgressCode.TOO_LARGE)
                if self._monotonic() > deadline:
                    raise EgressError(EgressCode.UNAVAILABLE)
            received = {name.lower(): value for name, value in raw.getheaders()}
            return HttpResponse(raw.status, received, bytes(body))
        except EgressError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as error:
            raise EgressError(EgressCode.UNAVAILABLE) from error
        finally:
            connection.close()
