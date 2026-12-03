import http.client
import ssl
from collections.abc import Mapping

import pytest

from verity.trust.infrastructure.regulatory.egress import (
    ALLOWED_HOSTS,
    EgressClient,
    EgressCode,
    EgressError,
    is_public_address,
)

PUBLIC = "93.184.216.34"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.5.4",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104 (endereço não especificado, usado só como exemplo recusado)
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "nao-e-ip",
        "",
    ],
)
def test_non_public_addresses_are_rejected(address: str) -> None:
    assert not is_public_address(address)


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses_are_accepted(address: str) -> None:
    assert is_public_address(address)


class FakeRaw:
    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status, self._headers, self._body, self._read = status, headers, body, False

    def getheaders(self) -> list[tuple[str, str]]:
        return list(self._headers.items())

    def read(self, size: int = -1) -> bytes:
        if self._read:
            return b""
        self._read = True
        return self._body


class FakeConnection(http.client.HTTPSConnection):
    def __init__(
        self, raw: FakeRaw | Exception, log: list[tuple[str, str, str]], host: str, address: str
    ) -> None:
        self._raw, self._log, self._host_name, self._address = raw, log, host, address
        self.closed = False

    def request(
        self,
        method: str,
        url: str,
        body: object = None,
        headers: Mapping[str, object] | None = None,
        **_: object,
    ) -> None:
        self._log.append((self._host_name, self._address, url))
        self.sent_headers = {str(k): str(v) for k, v in (headers or {}).items()}

    def getresponse(self) -> FakeRaw:  # type: ignore[override]
        if isinstance(self._raw, Exception):
            raise self._raw
        return self._raw

    def close(self) -> None:
        self.closed = True


def _client(
    responses: list[FakeRaw | Exception], resolved: list[list[str]] | None = None, **kwargs: object
) -> tuple[EgressClient, list[tuple[str, str, str]], list[int]]:
    log: list[tuple[str, str, str]] = []
    resolutions: list[int] = []
    queue = list(responses)
    answers = list(resolved or [[PUBLIC]])

    def resolver(host: str, port: int) -> list[str]:
        resolutions.append(1)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def factory(host: str, address: str, timeout: float) -> http.client.HTTPSConnection:
        return FakeConnection(queue.pop(0), log, host, address)

    return EgressClient(resolver=resolver, connection_factory=factory, **kwargs), log, resolutions  # type: ignore[arg-type]


URL = "https://dados.cvm.gov.br/dados/INTERMED/CAD/DADOS/cad_intermed.zip"


def test_successful_get_pins_the_validated_address_and_keeps_the_host_name() -> None:
    client, log, resolutions = _client([FakeRaw(200, {"Last-Modified": "x"}, b"dados")])
    response = client.get(URL)
    assert (response.status, response.body, response.headers["last-modified"]) == (
        200,
        b"dados",
        "x",
    )
    assert log == [("dados.cvm.gov.br", PUBLIC, "/dados/INTERMED/CAD/DADOS/cad_intermed.zip")]
    assert resolutions == [1]  # resolvido uma vez: sem nova resolução entre validar e conectar


@pytest.mark.parametrize(
    "url",
    [
        "http://dados.cvm.gov.br/x",
        "https://evil.example/x",
        "https://dados.cvm.gov.br.evil.example/x",
        "https://user:pw@dados.cvm.gov.br/x",
        "https://dados.cvm.gov.br:8443/x",
        "ftp://dados.cvm.gov.br/x",
        "https://127.0.0.1/x",
        "https://localhost/x",
        "//dados.cvm.gov.br/x",
        "dados.cvm.gov.br/x",
    ],
)
def test_destinations_outside_the_allowlist_never_open_a_connection(url: str) -> None:
    client, log, resolutions = _client([FakeRaw(200, {}, b"x")])
    with pytest.raises(EgressError) as error:
        client.get(url)
    assert error.value.code is EgressCode.DESTINATION_NOT_ALLOWED
    assert log == [] and resolutions == []


@pytest.mark.parametrize(
    "answer", [["127.0.0.1"], ["10.1.2.3"], ["169.254.169.254"], [PUBLIC, "192.168.0.10"], []]
)
def test_a_host_resolving_to_a_non_public_address_is_refused(answer: list[str]) -> None:
    client, log, _ = _client([FakeRaw(200, {}, b"x")], [answer])
    with pytest.raises(EgressError) as error:
        client.get(URL)
    assert error.value.code is EgressCode.ADDRESS_NOT_PUBLIC
    assert log == []


def test_dns_rebinding_is_neutralised_by_connecting_to_the_validated_address() -> None:
    # A segunda resolução (maliciosa) nunca é consultada: a conexão usa o endereço já validado.
    client, log, resolutions = _client([FakeRaw(200, {}, b"ok")], [[PUBLIC], ["127.0.0.1"]])
    client.get(URL)
    assert log[0][1] == PUBLIC and len(resolutions) == 1


def test_redirect_to_the_same_allowed_host_is_followed_and_revalidated() -> None:
    client, log, resolutions = _client(
        [FakeRaw(302, {"Location": "/dados/outro.zip"}, b""), FakeRaw(200, {}, b"ok")]
    )
    assert client.get(URL).body == b"ok"
    assert [entry[2] for entry in log] == [
        "/dados/INTERMED/CAD/DADOS/cad_intermed.zip",
        "/dados/outro.zip",
    ]
    assert len(resolutions) == 2  # cada salto é resolvido e validado de novo


@pytest.mark.parametrize(
    "location", ["https://evil.example/x", "http://dados.cvm.gov.br/x", "https://127.0.0.1/x"]
)
def test_redirect_outside_the_allowlist_is_refused(location: str) -> None:
    client, log, _ = _client([FakeRaw(302, {"Location": location}, b"")])
    with pytest.raises(EgressError) as error:
        client.get(URL)
    assert error.value.code is EgressCode.DESTINATION_NOT_ALLOWED
    assert len(log) == 1


def test_redirect_loops_are_bounded() -> None:
    client, _, _ = _client([FakeRaw(302, {"Location": "/a"}, b"")] * 5)
    with pytest.raises(EgressError) as error:
        client.get(URL)
    assert error.value.code is EgressCode.REDIRECT_NOT_ALLOWED


def test_http_errors_and_oversized_bodies_are_failures() -> None:
    client, _, _ = _client([FakeRaw(503, {}, b"")])
    with pytest.raises(EgressError) as http_error:
        client.get(URL)
    assert (http_error.value.code, http_error.value.status) == (EgressCode.HTTP_ERROR, 503)
    big, _, _ = _client([FakeRaw(200, {}, b"x" * 100)], max_bytes=10)
    with pytest.raises(EgressError) as large:
        big.get(URL)
    assert large.value.code is EgressCode.TOO_LARGE


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError(),
        ssl.SSLError("x"),
        ConnectionResetError(),
        http.client.RemoteDisconnected("x"),
    ],
)
def test_network_errors_become_unavailable(failure: Exception) -> None:
    client, _, _ = _client([failure])
    with pytest.raises(EgressError) as error:
        client.get(URL)
    assert error.value.code is EgressCode.UNAVAILABLE


def test_request_headers_ask_for_identity_encoding_and_carry_no_credentials() -> None:
    sent: dict[str, str] = {}

    def factory(host: str, address: str, timeout: float) -> http.client.HTTPSConnection:
        connection = FakeConnection(FakeRaw(200, {}, b"ok"), [], host, address)
        sent_holder.append(connection)
        return connection

    sent_holder: list[FakeConnection] = []
    client = EgressClient(resolver=lambda h, p: [PUBLIC], connection_factory=factory)
    client.get(URL, {"Accept": "application/json"})
    sent = sent_holder[0].sent_headers
    assert sent["Accept-Encoding"] == "identity" and sent["Accept"] == "application/json"
    assert not {"Authorization", "Cookie"} & set(sent)


def test_the_allowlist_contains_only_the_two_approved_hosts() -> None:
    assert {"dados.cvm.gov.br", "olinda.bcb.gov.br"} == ALLOWED_HOSTS
