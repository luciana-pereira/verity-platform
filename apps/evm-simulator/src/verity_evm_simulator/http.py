"""Proteções HTTP: limite de corpo, rate limit por cliente, limite de pedidos simultâneos e
cabeçalhos de segurança.

Rate limit em memória do processo: vale para uma única instância (regra 30-security).

Identificação do cliente (`client_key`), da mais restrita para a mais permissiva:
- sem proxy confiável (`trusted_proxy_hops = 0`): endereço da conexão; `X-Forwarded-For` e
  `CF-Connecting-IP` são ignorados, porque o cliente poderia forjá-los;
- com N proxies confiáveis: o endereço N-ésimo a partir da direita do `X-Forwarded-For`, que é
  quem se conectou à borda confiável. Só os N últimos itens são lidos; o resto pode ser forjado;
- com redes do Cloudflare configuradas: se esse endereço for do Cloudflare, vale o
  `CF-Connecting-IP`, que o Cloudflare sobrescreve. Se não for (alguém chegou à borda sem passar
  pelo Cloudflare), o `CF-Connecting-IP` é ignorado e vale o próprio endereço.
Cabeçalho ausente, repetido, grande demais ou com endereço inválido cai num balde único de
"não identificados", nunca numa chave escolhida pelo cliente.
"""

from __future__ import annotations

import ipaddress
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping, Sequence
from typing import Any

log = logging.getLogger("verity.evm_simulator")

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

MAX_BODY_BYTES = 8 * 1024
SECURITY_HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"referrer-policy": b"no-referrer",
    b"cache-control": b"no-store",
    b"content-security-policy": b"default-src 'none'; frame-ancestors 'none'",
    b"cross-origin-resource-policy": b"cross-origin",
}


async def _json(send: Send, status: int, body: bytes, extra: list[tuple[bytes, bytes]]) -> None:
    headers = [(b"content-type", b"application/json"), (b"content-length",
                                                         str(len(body)).encode()), *extra]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BodyLimitMiddleware:
    """Recusa corpo acima do limite, declarado ou em blocos (chunked), com 413."""

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for name, value in scope.get("headers", []):
            if name == b"content-length" and (not value.isdigit() or int(value) > self.limit):
                await _json(send, 413, b'{"error":"PAYLOAD_TOO_LARGE"}', [])
                return
        received = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    raise _TooLargeError
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLargeError:
            if not started:
                await _json(send, 413, b'{"error":"PAYLOAD_TOO_LARGE"}', [])


class _TooLargeError(Exception):
    pass


MAX_RATE_LIMIT_KEYS = 10_000
OVERFLOW_KEY = "overflow"
UNIDENTIFIED_KEY = "unidentified"
MAX_FORWARDED_BYTES = 1024
MAX_EDGE_HEADER_BYTES = 64
HEALTH_PER_MINUTE = 120


class RateLimiter:
    """Janela deslizante por chave, com número máximo de chaves.

    Com o mapa cheio, primeiro descarta as chaves sem pedido na janela. Se ainda estiver cheio,
    chaves novas dividem um balde comum: a memória fica limitada e nenhum cliente existente tem
    o contador zerado (descartar chaves ativas deixaria quem cria chaves novas escapar do limite).
    """

    def __init__(self, limit: int, window_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 max_keys: int = MAX_RATE_LIMIT_KEYS) -> None:
        self.limit = limit
        self.window = window_s
        self.max_keys = max_keys
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._last_purge = float("-inf")

    def __len__(self) -> int:
        return len(self._hits)

    def _purge(self, now: float) -> None:
        for stale in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
            del self._hits[stale]
        self._last_purge = now

    def allow(self, key: str) -> tuple[bool, int]:
        now = self._clock()
        if key not in self._hits and len(self._hits) >= self.max_keys:
            # A varredura é O(n); com o mapa cheio, no máximo uma por segundo.
            if now - self._last_purge >= 1.0:
                self._purge(now)
            if len(self._hits) >= self.max_keys:
                key = OVERFLOW_KEY
        # No máximo `max_keys` chaves de cliente, mais o balde comum.
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False, max(1, int(self.window - (now - hits[0])) + 1)
        hits.append(now)
        return True, 0


def _address(raw: bytes, max_bytes: int) -> IPAddress | None:
    if len(raw) > max_bytes:
        return None
    try:
        return ipaddress.ip_address(raw.decode("ascii").strip())
    except (UnicodeDecodeError, ValueError):
        return None


def _key(address: IPAddress) -> str:
    # IPv6: agrupa por /64, que costuma ser de um mesmo cliente; impede trocar de endereço
    # dentro da própria rede para escapar do limite.
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is None:
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(address)


def _single_header(scope: Scope, name: bytes) -> tuple[int, bytes]:
    values = [value for key, value in scope.get("headers", []) if key == name]
    return len(values), (values[0] if len(values) == 1 else b"")


def parse_networks(raw: str) -> tuple[IPNetwork, ...]:
    """Lista de redes CIDR separadas por vírgula. Recusa curinga, rede privada e rede ampla."""
    networks: list[IPNetwork] = []
    for item in (part.strip() for part in raw.split(",")):
        if not item:
            continue
        network = ipaddress.ip_network(item, strict=True)
        broad = network.prefixlen < (8 if network.version == 4 else 16)
        if broad or not network.is_global:
            raise ValueError("rede fora do formato aceito")
        networks.append(network)
    return tuple(networks)


def client_key(scope: Scope, trusted_proxy_hops: int,
               cloudflare_networks: Sequence[IPNetwork] = ()) -> str:
    """Chave do rate limit para o pedido. Ver o docstring do módulo."""
    client = scope.get("client")
    peer = str(client[0]) if client else "unknown"
    if trusted_proxy_hops <= 0:
        return peer
    count, forwarded = _single_header(scope, b"x-forwarded-for")
    if count != 1 or len(forwarded) > MAX_FORWARDED_BYTES:
        return UNIDENTIFIED_KEY
    entries = forwarded.split(b",")
    if len(entries) < trusted_proxy_hops:
        return UNIDENTIFIED_KEY
    trusted = [_address(item, MAX_EDGE_HEADER_BYTES) for item in entries[-trusted_proxy_hops:]]
    edge = trusted[0]
    if edge is None or any(item is None for item in trusted):
        return UNIDENTIFIED_KEY
    if cloudflare_networks and any(edge in network for network in cloudflare_networks):
        cf_count, cf_value = _single_header(scope, b"cf-connecting-ip")
        address = _address(cf_value, MAX_EDGE_HEADER_BYTES) if cf_count == 1 else None
        # Veio do Cloudflare sem um CF-Connecting-IP válido: balde do próprio nó do Cloudflare.
        return _key(address) if address is not None else f"cloudflare:{_key(edge)}"
    return _key(edge)


def _kind(raw: bytes, cloudflare_networks: Sequence[IPNetwork]) -> str:
    address = _address(raw, MAX_EDGE_HEADER_BYTES)
    if address is None:
        return "invalid"
    if any(address in network for network in cloudflare_networks):
        return "cloudflare"
    return "public" if address.is_global else "private"


class ProxyShapeLog:
    """Registra o formato da cadeia de proxies (sem endereços), uma vez por formato distinto.

    Serve para conferir, no serviço publicado, quantos saltos o `X-Forwarded-For` tem e de que
    tipo é cada um antes de ajustar `SIMULATOR_TRUSTED_PROXY_HOPS` e as redes do Cloudflare.
    """

    def __init__(self, cloudflare_networks: Sequence[IPNetwork], max_shapes: int = 16) -> None:
        self._networks = tuple(cloudflare_networks)
        self._seen: set[str] = set()
        self._max = max_shapes

    def observe(self, scope: Scope) -> None:
        if len(self._seen) >= self._max:
            return
        count, forwarded = _single_header(scope, b"x-forwarded-for")
        cf_count, _ = _single_header(scope, b"cf-connecting-ip")
        if count != 1 or len(forwarded) > MAX_FORWARDED_BYTES:
            kinds = "absent" if count == 0 else "malformed"
            entries = 0
        else:
            items = forwarded.split(b",")
            entries = len(items)
            kinds = ",".join(_kind(item, self._networks) for item in items[-4:])
        shape = (f"xff_headers={count} xff_entries={entries} last_kinds={kinds} "
                 f"cf_headers={cf_count}")
        if shape not in self._seen:
            self._seen.add(shape)
            log.info("proxy_chain_shape %s", shape)


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, simulations: RateLimiter, reads: RateLimiter,
                 trusted_proxy_hops: int,
                 cloudflare_networks: Sequence[IPNetwork] = ()) -> None:
        self.app = app
        self.simulations = simulations
        self.reads = reads
        self.health = RateLimiter(HEALTH_PER_MINUTE)
        self.hops = trusted_proxy_hops
        self.networks = tuple(cloudflare_networks)
        self.shapes = ProxyShapeLog(self.networks)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        self.shapes.observe(scope)
        if scope.get("method") == "POST":
            limiter = self.simulations
        elif scope.get("path") == "/health":
            # Balde próprio: o health check da plataforma e a espera do frontend durante o
            # cold start não consomem o limite de leituras dos cenários.
            limiter = self.health
        else:
            limiter = self.reads
        allowed, retry = limiter.allow(client_key(scope, self.hops, self.networks))
        if not allowed:
            await _json(send, 429, b'{"error":"RATE_LIMITED"}',
                        [(b"retry-after", str(retry).encode())])
            return
        await self.app(scope, receive, send)


class InFlightLimitMiddleware:
    """Limita pedidos HTTP em andamento no processo; acima do limite, 503 `SIMULATOR_BUSY`.

    Mesmo corpo JSON do "ocupado" da fila de execução, para o cliente tratar os dois igual. O
    `limit_concurrency` do uvicorn fica acima deste limite, como última barreira de conexões.
    """

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit
        self.in_flight = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if self.in_flight >= self.limit:
            await _json(send, 503, b'{"error":"SIMULATOR_BUSY"}', [(b"retry-after", b"5")])
            return
        self.in_flight += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.in_flight -= 1


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", [])
                           if h[0].lower() not in SECURITY_HEADERS]
                message["headers"] = headers + list(SECURITY_HEADERS.items())
            await send(message)

        await self.app(scope, receive, with_headers)
