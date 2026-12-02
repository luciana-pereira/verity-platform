"""Camada HTTP de segurança, em ASGI puro (SC-13, SC-15, T-18, T-20).

Ordem no composition root (do mais externo ao mais interno): cabeçalhos de segurança,
correlação (`X-Request-ID`), rate limit, limite do corpo, rotas. Assim, até as respostas
429 e 413 saem com `X-Request-ID` e com os cabeçalhos de segurança.
"""

import ipaddress
import logging
import re
import traceback
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from verity.shared.infrastructure.rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)

API_PREFIX = "/api/"
# Respostas JSON da API não carregam documentos nem recursos: nada pode ser incorporado ou
# interpretado. O frontend estático tem a política própria de `verity.main`.
API_SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}
HSTS_VALUE = "max-age=31536000"  # só em demo-public (HTTPS); sem includeSubDomains nem preload
NO_STORE = "no-store"


class SecurityHeadersMiddleware:
    """Cabeçalhos de segurança nas respostas JSON da API e, se pedido, HSTS em todas."""

    def __init__(self, app: ASGIApp, hsts: bool = False) -> None:
        self.app = app
        self._hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_api = str(scope["path"]).startswith(API_PREFIX)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if is_api:
                    for name, value in API_SECURITY_HEADERS.items():
                        headers.setdefault(name, value)
                    headers.setdefault("Cache-Control", NO_STORE)
                if self._hsts:
                    headers.setdefault("Strict-Transport-Security", HSTS_VALUE)
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BodySizeLimitMiddleware:
    """Recusa corpos acima do limite com 413, antes de qualquer processamento.

    Com `Content-Length`, a recusa é imediata. Sem ele (chunked), o corpo é lido até o limite
    e repassado à aplicação; passou do limite, 413. O buffer nunca excede `max_bytes`.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self._max = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length")
        if declared is not None:
            if not declared.isdigit():
                await self._reject(scope, receive, send, 400, "Invalid Content-Length.")
                return
            if int(declared) > self._max:
                await self._reject(scope, receive, send, 413, "Request body too large.")
                return
        buffered: list[Message] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            total += len(message.get("body", b""))
            if total > self._max:
                await self._reject(scope, receive, send, 413, "Request body too large.")
                return
            buffered.append(message)
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            return buffered.pop(0) if buffered else await receive()

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
        response = JSONResponse({"detail": detail}, status_code=status,
                                headers={"Cache-Control": NO_STORE, "Connection": "close"})
        await response(scope, receive, send)


# Cabeçalhos de endereço do cliente escritos por uma borda confiável (D-HTTP-2). Lista fechada:
# um nome arbitrário vindo da configuração poderia apontar para um cabeçalho que o cliente controla.
CLIENT_IP_HEADERS = frozenset({"cf-connecting-ip", "true-client-ip"})


def _group(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    """IPv6 agrupado por /64; IPv4 mapeado em IPv6 vira IPv4."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def _edge_header_address(scope: Scope, header: str) -> str | None:
    """Endereço do cabeçalho da borda; exatamente uma ocorrência com um único IP, ou None."""
    name = header.encode("latin-1")
    values = [value.decode("latin-1").strip() for key, value in scope.get("headers", [])
              if key == name]
    if len(values) != 1:
        return None
    try:
        return _group(ipaddress.ip_address(values[0]))
    except ValueError:
        return None


def client_identity(scope: Scope, trusted_proxy_hops: int,
                    client_ip_header: str | None = None) -> str:
    """Identifica o cliente para o rate limit.

    Com `client_ip_header` (só os nomes de `CLIENT_IP_HEADERS`), vale o endereço que a borda
    escreveu nesse cabeçalho. No Render, a borda é o Cloudflare, que sobrescreve
    `CF-Connecting-IP` em toda requisição; o `X-Forwarded-For` chega como
    "cliente, borda, proxy interno", e o último endereço muda a cada conexão (D-HTTP-2).
    Cabeçalho ausente, repetido ou inválido cai na regra seguinte.

    Sem proxy confiável (`trusted_proxy_hops = 0`), vale o endereço da conexão e o
    `X-Forwarded-For` é ignorado: o cliente poderia forjá-lo. Com N proxies confiáveis à frente,
    vale o N-ésimo endereço contado da direita, que é o que o proxy mais próximo anexou; o que o
    cliente escreve à esquerda não conta. IPv6 é agrupado por /64 e IPv4 mapeado vira IPv4.
    """
    if client_ip_header is not None:
        if client_ip_header not in CLIENT_IP_HEADERS:
            raise ValueError("unsupported client IP header")
        edge = _edge_header_address(scope, client_ip_header)
        if edge is not None:
            return edge
    client = scope.get("client")
    peer = str(client[0]) if client else "unknown"
    if trusted_proxy_hops <= 0:
        return peer
    values = [value.decode("latin-1") for name, value in scope.get("headers", [])
              if name == b"x-forwarded-for"]
    parts = [part.strip() for value in values for part in value.split(",") if part.strip()]
    if len(parts) < trusted_proxy_hops:
        return peer
    try:
        address = ipaddress.ip_address(parts[-trusted_proxy_hops])
    except ValueError:
        return peer
    return _group(address)


@dataclass(frozen=True)
class RateLimitRule:
    """`path` pode ter segmentos `{nome}`, que casam com exatamente um segmento da URL."""

    method: str
    path: str
    bucket: str


_PATH_PARAM = re.compile(r"\\\{[A-Za-z_][A-Za-z0-9_]*\\\}")


def _path_pattern(path: str) -> re.Pattern[str]:
    escaped = re.escape(path)
    return re.compile(_PATH_PARAM.sub("[^/]+", escaped))


class RateLimitMiddleware:
    """429 com `Retry-After` quando um cliente excede o limite do balde da rota."""

    def __init__(self, app: ASGIApp, limiters: Mapping[str, SlidingWindowRateLimiter],
                 rules: Iterable[RateLimitRule], trusted_proxy_hops: int = 0,
                 client_ip_header: str | None = None) -> None:
        if client_ip_header is not None and client_ip_header not in CLIENT_IP_HEADERS:
            raise ValueError("unsupported client IP header")
        self.app = app
        self._limiters = limiters
        rules = tuple(rules)
        self._routes = {(rule.method, rule.path): rule.bucket for rule in rules
                        if "{" not in rule.path}
        self._templates = [(rule.method, _path_pattern(rule.path), rule.bucket)
                           for rule in rules if "{" in rule.path]
        self._hops = trusted_proxy_hops
        self._header = client_ip_header
        self._missing_header_logged = False

    def _bucket(self, method: str, path: str) -> str | None:
        bucket = self._routes.get((method, path))
        if bucket is not None:
            return bucket
        for rule_method, pattern, rule_bucket in self._templates:
            if rule_method == method and pattern.fullmatch(path):
                return rule_bucket
        return None

    def _identity(self, scope: Scope) -> str:
        if (self._header is not None and not self._missing_header_logged
                and _edge_header_address(scope, self._header) is None):
            # Uma vez por processo e sem endereço: só indica que a borda não mandou o cabeçalho.
            self._missing_header_logged = True
            logger.warning("client IP header missing or invalid: header=%s", self._header)
        return client_identity(scope, self._hops, self._header)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            bucket = self._bucket(scope["method"], scope["path"])
            if bucket is not None:
                decision = self._limiters[bucket].check(self._identity(scope))
                if not decision.allowed:
                    # Sem o endereço do cliente no log (dado pessoal): só o balde.
                    logger.warning("rate limit exceeded: bucket=%s", bucket)
                    response = JSONResponse(
                        {"detail": "Too many requests."}, status_code=429,
                        headers={"Retry-After": str(decision.retry_after_seconds),
                                 "Cache-Control": NO_STORE})
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def unhandled_error_handler_for(
    hsts: bool,
) -> Callable[[Request, Exception], Awaitable[Response]]:
    """500 genérico: nada da exceção (tipo de erro à parte, só no log) chega ao cliente."""

    async def handler(request: Request, exc: Exception) -> Response:
        frames = traceback.extract_tb(exc.__traceback__)
        where = "unknown"
        if frames:
            last = frames[-1]
            where = f"{Path(last.filename).name}:{last.lineno} in {last.name}"
        # Só o tipo e o local; a mensagem da exceção pode conter dados da requisição.
        logger.error("unhandled exception %s at %s", type(exc).__name__, where)
        headers = {"Cache-Control": NO_STORE}
        if request.url.path.startswith(API_PREFIX):
            headers.update(API_SECURITY_HEADERS)
        if hsts:
            headers["Strict-Transport-Security"] = HSTS_VALUE
        request_id = getattr(request.state, "request_id", None)
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        return JSONResponse({"detail": "Internal server error."}, status_code=500,
                            headers=headers)

    return handler
