"""Adaptador do Gemini API para o resumo opcional (ADR-0020, emenda de 2026-12-04).

Único módulo autorizado a falar com o provedor de IA. Sem SDK: `http.client` da biblioteca
padrão, nenhuma dependência nova. Mesmos controles de saída do cliente EVM (ADR-0020):
- host fixo em allowlist (`generativelanguage.googleapis.com`), HTTPS na 443, sem proxy do
  ambiente e sem redirecionamento;
- todos os endereços resolvidos precisam ser públicos; a conexão vai ao endereço validado, com
  SNI e certificado do nome original (sem nova resolução: impede DNS rebinding);
- certificado e hostname sempre verificados, TLS 1.2+;
- prazo total do pedido (conexão, envio e leitura) limitado ao timeout recebido, sem nova
  tentativa; resposta de no máximo 64 KiB.
Sem ferramentas, busca (grounding) nem execução de código. A chave vai só no cabeçalho
`x-goog-api-key`, nunca na URL, em log ou em erro. O corpo da resposta nunca é registrado.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from typing import Any, Final
from urllib.parse import quote

from verity.trust.application.ports import (
    ProviderFailure,
    SummaryPrompt,
    SummaryProviderError,
)

GEMINI_HOST: Final = "generativelanguage.googleapis.com"
ALLOWED_HOSTS: Final = frozenset({GEMINI_HOST})
API_PATH: Final = "/v1beta/models/{model}:generateContent"
MAX_RESPONSE_BYTES: Final = 65_536
MAX_OUTPUT_TOKENS: Final = 600
USER_AGENT: Final = "VERITY-evidence-summary/1"
# Identificador do modelo como a API o recebe (ex.: o nome listado na documentação do Google).
# Nada de barra, espaço ou consulta: o valor entra no caminho da URL.
_MODEL = re.compile(r"[a-z0-9][a-z0-9.\-]{0,62}")


def valid_model_name(model: str) -> bool:
    return bool(_MODEL.fullmatch(model)) and ".." not in model


def valid_api_key(key: str) -> bool:
    """Só confere a forma (sem espaço ou controle); a validade quem decide é o provedor."""
    return 8 <= len(key) <= 256 and key.isascii() and key.isprintable() and " " not in key


def is_public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise SummaryProviderError(ProviderFailure.PROVIDER_UNAVAILABLE) from error
    return sorted({str(info[4][0]) for info in infos})


def tls_context() -> ssl.SSLContext:
    """Certificado e hostname sempre verificados; sem opção para desligar."""
    context = ssl.create_default_context()
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


# Transporte: (host, caminho, corpo, cabeçalhos, timeout em s) -> (status, corpo).
HttpsPost = Callable[[str, str, bytes, Mapping[str, str], float], tuple[int, bytes]]


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, timeout_s: float,
                 context: ssl.SSLContext) -> None:
        super().__init__(host, 443, timeout=timeout_s, context=context)
        self._address = address
        self._tls = context

    def connect(self) -> None:
        raw = socket.create_connection((self._address, 443), self.timeout)
        try:
            self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class PinnedHttpsPost:
    """POST HTTPS ao host da allowlist, no endereço público validado, dentro do prazo total."""

    def __init__(self, resolver: Resolver = system_resolver,
                 context: ssl.SSLContext | None = None,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._resolver = resolver
        self._tls = context or tls_context()
        self._monotonic = monotonic

    def __call__(self, host: str, path: str, body: bytes, headers: Mapping[str, str],
                 timeout_s: float) -> tuple[int, bytes]:
        if host not in ALLOWED_HOSTS:
            raise SummaryProviderError(ProviderFailure.PROVIDER_UNAVAILABLE)
        deadline = self._monotonic() + timeout_s
        addresses = self._resolver(host, 443)
        if not addresses or not all(is_public_address(a) for a in addresses):
            raise SummaryProviderError(ProviderFailure.PROVIDER_UNAVAILABLE)
        connection = _PinnedConnection(host, addresses[0], self._left(deadline), self._tls)
        try:
            connection.request("POST", path, body=body, headers=dict(headers))
            self._renew(connection, deadline)
            response = connection.getresponse()
            data = b""
            while len(data) <= MAX_RESPONSE_BYTES:
                self._renew(connection, deadline)
                chunk = response.read(8192)
                if not chunk:
                    break
                data += chunk
            if len(data) > MAX_RESPONSE_BYTES:
                raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
            return response.status, data
        except TimeoutError as error:
            raise SummaryProviderError(ProviderFailure.TIMEOUT) from error
        except (OSError, http.client.HTTPException, ssl.SSLError) as error:
            raise SummaryProviderError(ProviderFailure.PROVIDER_UNAVAILABLE) from error
        finally:
            connection.close()

    def _left(self, deadline: float) -> float:
        left = deadline - self._monotonic()
        if left <= 0:
            raise SummaryProviderError(ProviderFailure.TIMEOUT)
        return left

    def _renew(self, connection: http.client.HTTPSConnection, deadline: float) -> None:
        left = self._left(deadline)
        if connection.sock is not None:
            connection.sock.settimeout(left)


def _failure_for(status: int, body: bytes) -> ProviderFailure:
    if status in {401, 403}:
        return ProviderFailure.AUTH_FAILED
    if status == 400 and b"API_KEY_INVALID" in body:
        return ProviderFailure.AUTH_FAILED
    if status == 404:
        return ProviderFailure.MODEL_UNAVAILABLE
    if status == 429:
        return ProviderFailure.QUOTA_EXCEEDED
    if status >= 500:
        return ProviderFailure.PROVIDER_UNAVAILABLE
    return ProviderFailure.INVALID_RESPONSE


def _text_of(data: bytes) -> str:
    try:
        payload: Any = json.loads(data)
    except ValueError as error:
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE) from error
    if not isinstance(payload, dict):
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
    feedback = payload.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 1:
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
    candidate = candidates[0]
    if not isinstance(candidate, dict) or candidate.get("finishReason") != "STOP":
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list) or not parts:
        raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
    texts = []
    for part in parts:
        # Só texto: chamada de função, código ou arquivo invalida a resposta inteira.
        if not isinstance(part, dict) or set(part) - {"text", "thought"} \
                or not isinstance(part.get("text"), str) or part.get("thought"):
            raise SummaryProviderError(ProviderFailure.INVALID_RESPONSE)
        texts.append(part["text"])
    return "".join(texts)


class GeminiSummaryAdapter:
    """Implementa `EvidenceSummaryPort` com `generateContent` (v1beta), um pedido por chamada."""

    def __init__(self, api_key: str, model: str, transport: HttpsPost | None = None) -> None:
        if not valid_api_key(api_key) or not valid_model_name(model):
            raise ValueError("invalid Gemini configuration")
        self._key = api_key
        self._path = API_PATH.format(model=quote(model, safe=""))
        self._post: HttpsPost = transport or PinnedHttpsPost()

    def __repr__(self) -> str:  # nunca expõe a chave
        return "GeminiSummaryAdapter(<configured>)"

    def generate(self, prompt: SummaryPrompt, timeout_s: float) -> str:
        body = json.dumps({
            "systemInstruction": {"parts": [{"text": prompt.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt.payload_json}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "maxOutputTokens": MAX_OUTPUT_TOKENS, "candidateCount": 1},
        }, separators=(",", ":")).encode("utf-8")
        headers = {"Host": GEMINI_HOST, "User-Agent": USER_AGENT,
                   "Content-Type": "application/json", "Accept": "application/json",
                   "Accept-Encoding": "identity", "x-goog-api-key": self._key}
        status, data = self._post(GEMINI_HOST, self._path, body, headers, timeout_s)
        if status != 200:
            raise SummaryProviderError(_failure_for(status, data))
        return _text_of(data)
