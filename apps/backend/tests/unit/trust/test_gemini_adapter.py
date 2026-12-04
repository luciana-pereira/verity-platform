"""Adaptador do Gemini API com transporte falso: nenhuma chamada real ao Google."""

import json
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from tests.summary_support import codes, gemini_body, raw_output
from verity.trust.application.evidence_summary import build_prompt
from verity.trust.application.ports import ProviderFailure, SummaryProviderError
from verity.trust.infrastructure.gemini_summary import (
    GEMINI_HOST,
    MAX_RESPONSE_BYTES,
    GeminiSummaryAdapter,
    PinnedHttpsPost,
    tls_context,
    valid_api_key,
    valid_model_name,
)

KEY = "synthetic-test-key-not-real-0000"


@dataclass
class FakePost:
    status: int = 200
    body: bytes = field(default_factory=lambda: gemini_body(raw_output()))
    error: ProviderFailure | None = None
    calls: list[tuple[str, str, bytes, dict[str, str], float]] = field(default_factory=list)

    def __call__(self, host: str, path: str, body: bytes, headers: Mapping[str, str],
                 timeout_s: float) -> tuple[int, bytes]:
        self.calls.append((host, path, body, dict(headers), timeout_s))
        if self.error is not None:
            raise SummaryProviderError(self.error)
        return self.status, self.body


def _adapter(post: FakePost, model: str = "model-x") -> GeminiSummaryAdapter:
    return GeminiSummaryAdapter(KEY, model, transport=post)


def _failure(post: FakePost) -> ProviderFailure:
    with pytest.raises(SummaryProviderError) as caught:
        _adapter(post).generate(build_prompt(codes()), 2.0)
    return caught.value.failure


def test_the_request_goes_to_the_fixed_host_with_the_key_only_in_the_header() -> None:
    post = FakePost()
    text = _adapter(post).generate(build_prompt(codes()), 2.0)
    assert text == raw_output()
    host, path, body, headers, timeout = post.calls[0]
    assert host == GEMINI_HOST
    assert path == "/v1beta/models/model-x:generateContent"
    assert KEY not in path and KEY not in body.decode()
    assert headers["x-goog-api-key"] == KEY
    assert timeout == 2.0


def test_the_body_carries_only_the_prompt_and_the_allowed_codes_without_tools() -> None:
    post = FakePost()
    prompt = build_prompt(codes())
    _adapter(post).generate(prompt, 2.0)
    body = json.loads(post.calls[0][2])
    assert set(body) == {"systemInstruction", "contents", "generationConfig"}
    assert "tools" not in body and "toolConfig" not in body
    assert body["contents"] == [{"role": "user", "parts": [{"text": prompt.payload_json}]}]
    assert json.loads(body["contents"][0]["parts"][0]["text"]) == codes().payload()
    assert body["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize(("status", "body", "failure"), [
    (401, b"{}", ProviderFailure.AUTH_FAILED),
    (403, b'{"error":{"status":"PERMISSION_DENIED"}}', ProviderFailure.AUTH_FAILED),
    (400, b'{"error":{"details":[{"reason":"API_KEY_INVALID"}]}}', ProviderFailure.AUTH_FAILED),
    (404, b'{"error":{"status":"NOT_FOUND"}}', ProviderFailure.MODEL_UNAVAILABLE),
    (429, b'{"error":{"status":"RESOURCE_EXHAUSTED"}}', ProviderFailure.QUOTA_EXCEEDED),
    (500, b"", ProviderFailure.PROVIDER_UNAVAILABLE),
    (503, b"overloaded", ProviderFailure.PROVIDER_UNAVAILABLE),
    (400, b'{"error":{"status":"INVALID_ARGUMENT"}}', ProviderFailure.INVALID_RESPONSE),
    (302, b"", ProviderFailure.INVALID_RESPONSE),
])
def test_provider_errors_are_classified_and_called_once(status: int, body: bytes,
                                                        failure: ProviderFailure) -> None:
    post = FakePost(status=status, body=body)
    assert _failure(post) is failure
    assert len(post.calls) == 1


def test_transport_timeouts_are_reported_as_timeouts() -> None:
    assert _failure(FakePost(error=ProviderFailure.TIMEOUT)) is ProviderFailure.TIMEOUT


@pytest.mark.parametrize("body", [
    b"not json", b"[]", b'{"candidates": []}',
    gemini_body(raw_output(), finish="SAFETY"), gemini_body(raw_output(), finish="MAX_TOKENS"),
    json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode(),
    json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"functionCall": {"name": "x", "args": {}}}]}}]}).encode(),
    json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "a", "executableCode": {"code": "print(1)"}}]}}]}).encode(),
    json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "a", "thought": True}]}}]}).encode(),
    json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "a"}]}},
                               {"finishReason": "STOP", "content": {"parts": [{"text": "b"}]}}]
                }).encode(),
])
def test_blocked_tool_calls_or_malformed_responses_are_invalid(body: bytes) -> None:
    assert _failure(FakePost(body=body)) is ProviderFailure.INVALID_RESPONSE


def test_the_model_name_is_validated_and_never_silently_defaulted() -> None:
    assert valid_model_name("gemini-x.y-flash")
    for bad in ("", "Gemini", "models/x", "x/../y", "x?key=1", "x y", "a" * 64, "x..y"):
        assert not valid_model_name(bad), bad
    with pytest.raises(ValueError):
        GeminiSummaryAdapter(KEY, "")
    with pytest.raises(ValueError):
        GeminiSummaryAdapter("", "model-x")


def test_the_api_key_shape_is_checked_but_never_exposed() -> None:
    assert valid_api_key(KEY)
    for bad in ("", "short", "with space key value", "tab\tkey-value-xx", "chave-acentuada-é-x"):
        assert not valid_api_key(bad), bad
    adapter = GeminiSummaryAdapter(KEY, "model-x", transport=FakePost())
    assert KEY not in repr(adapter) and KEY not in str(adapter)


# ------------------------------------------------------------------- transporte de produção

def test_the_tls_context_always_verifies() -> None:
    context = tls_context()
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_the_transport_refuses_hosts_outside_the_allowlist() -> None:
    post = PinnedHttpsPost(resolver=lambda host, port: ["142.250.0.1"])
    with pytest.raises(SummaryProviderError) as caught:
        post("evil.example", "/", b"{}", {}, 2.0)
    assert caught.value.failure is ProviderFailure.PROVIDER_UNAVAILABLE


@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["192.168.1.1"], ["::1"],
    ["142.250.0.1", "10.0.0.5"], [],
])
def test_the_transport_refuses_non_public_resolutions(addresses: list[str]) -> None:
    post = PinnedHttpsPost(resolver=lambda host, port: addresses)
    with pytest.raises(SummaryProviderError) as caught:
        post(GEMINI_HOST, "/", b"{}", {}, 2.0)
    assert caught.value.failure is ProviderFailure.PROVIDER_UNAVAILABLE


def test_an_exhausted_deadline_is_a_timeout_before_connecting() -> None:
    times = iter([0.0, 5.0, 5.0, 5.0])
    post = PinnedHttpsPost(resolver=lambda host, port: ["142.250.0.1"],
                           monotonic=lambda: next(times))
    with pytest.raises(SummaryProviderError) as caught:
        post(GEMINI_HOST, "/", b"{}", {}, 2.0)
    assert caught.value.failure is ProviderFailure.TIMEOUT


def test_the_response_limit_is_sixty_four_kib() -> None:
    assert MAX_RESPONSE_BYTES == 65_536
