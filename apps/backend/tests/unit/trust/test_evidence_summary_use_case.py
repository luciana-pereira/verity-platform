"""Caso de uso do resumo opcional: isolamento de falhas, prazos, cache, breaker e logs."""

import logging
import threading
import time
from dataclasses import dataclass, field

import pytest

from tests.summary_support import (
    NOT_RECOGNIZED_OUTPUT,
    RECOGNIZED_INPUT,
    RECOGNIZED_OUTPUT,
    codes,
    raw_output,
)
from verity.trust.application.evidence_summary import (
    ABSOLUTE_DEADLINE_S,
    PROMPT_VERSION,
    PROVIDER_CALLS_PER_MINUTE,
    PROVIDER_TIMEOUT_S,
    SummarizeEvidence,
    SummaryOutcome,
    build_prompt,
    cache_key,
)
from verity.trust.application.ports import ProviderFailure, SummaryPrompt, SummaryProviderError


@dataclass
class FakeProvider:
    reply: str = field(default_factory=raw_output)
    error: ProviderFailure | None = None
    delay_s: float = 0.0
    calls: list[tuple[SummaryPrompt, float]] = field(default_factory=list)

    def generate(self, prompt: SummaryPrompt, timeout_s: float) -> str:
        self.calls.append((prompt, timeout_s))
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.error is not None:
            raise SummaryProviderError(self.error)
        return self.reply


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _use_case(provider: FakeProvider | None, **kwargs: object) -> SummarizeEvidence:
    return SummarizeEvidence(provider, model="model-x", **kwargs)  # type: ignore[arg-type]


# ------------------------------------------------------------------- desligado e configuração

def test_without_a_provider_the_summary_is_disabled_and_nothing_is_called() -> None:
    use_case = SummarizeEvidence(None)
    assert not use_case.enabled
    assert use_case.execute(codes()).outcome is SummaryOutcome.DISABLED
    assert SummarizeEvidence(None, unavailable=SummaryOutcome.MISCONFIGURED).execute(
        codes()).outcome is SummaryOutcome.MISCONFIGURED


def test_a_provider_without_an_explicit_model_is_refused() -> None:
    with pytest.raises(ValueError):
        SummarizeEvidence(FakeProvider(), model=None)


def test_a_valid_reply_is_returned_after_validation() -> None:
    provider = FakeProvider()
    result = _use_case(provider).execute(codes())
    assert result.outcome is SummaryOutcome.OK and result.summary is not None
    assert result.summary.overview == NOT_RECOGNIZED_OUTPUT["overview"]
    assert not result.cached


def test_the_provider_receives_only_the_allowed_codes() -> None:
    provider = FakeProvider()
    _use_case(provider).execute(codes())
    prompt, _timeout = provider.calls[0]
    assert prompt.payload_json == build_prompt(codes()).payload_json
    assert prompt.payload_json == ('{"completeness":null,"language":"pt-BR",'
                                   '"reason_codes":["NO_MATCH"],"signals":["LOOKALIKE_SUSPECTED"],'
                                   '"status":"NOT_RECOGNIZED"}')
    assert prompt.prompt_version == PROMPT_VERSION


# ------------------------------------------------------------------- falhas isoladas

@pytest.mark.parametrize(("failure", "outcome"), [
    (ProviderFailure.AUTH_FAILED, SummaryOutcome.AUTH_FAILED),
    (ProviderFailure.MODEL_UNAVAILABLE, SummaryOutcome.MODEL_UNAVAILABLE),
    (ProviderFailure.QUOTA_EXCEEDED, SummaryOutcome.QUOTA_EXCEEDED),
    (ProviderFailure.PROVIDER_UNAVAILABLE, SummaryOutcome.PROVIDER_UNAVAILABLE),
    (ProviderFailure.TIMEOUT, SummaryOutcome.TIMEOUT),
    (ProviderFailure.INVALID_RESPONSE, SummaryOutcome.INVALID_RESPONSE),
])
def test_each_provider_failure_becomes_an_unavailable_summary_without_retry(
        failure: ProviderFailure, outcome: SummaryOutcome) -> None:
    provider = FakeProvider(error=failure)
    result = _use_case(provider).execute(codes())
    assert result.outcome is outcome and result.summary is None
    assert len(provider.calls) == 1  # nenhuma nova tentativa


def test_an_unexpected_adapter_exception_is_isolated() -> None:
    class Broken(FakeProvider):
        def generate(self, prompt: SummaryPrompt, timeout_s: float) -> str:
            raise RuntimeError("boom")
    assert _use_case(Broken()).execute(codes()).outcome is SummaryOutcome.PROVIDER_UNAVAILABLE


def test_an_invalid_or_contradictory_reply_is_discarded() -> None:
    for reply in ("not json", raw_output(status="RECOGNIZED"),
                  raw_output(overview="O identificador foi reconhecido no registro assinado.")):
        result = _use_case(FakeProvider(reply=reply)).execute(codes())
        assert result.outcome is SummaryOutcome.REJECTED_OUTPUT and result.summary is None


# ------------------------------------------------------------------- tempo

def test_the_timeouts_are_two_and_two_and_a_half_seconds_and_cannot_be_raised() -> None:
    assert PROVIDER_TIMEOUT_S == 2.0 and ABSOLUTE_DEADLINE_S == 2.5
    provider = FakeProvider()
    _use_case(provider, provider_timeout_s=30, deadline_s=30).execute(codes())
    assert provider.calls[0][1] == 2.0


def test_a_lower_configured_provider_timeout_is_passed_to_the_provider() -> None:
    provider = FakeProvider()
    _use_case(provider, provider_timeout_s=1.5).execute(codes())
    assert provider.calls[0][1] == 1.5


def test_a_slow_provider_is_abandoned_at_the_absolute_deadline() -> None:
    provider = FakeProvider(delay_s=0.6)
    started = time.monotonic()
    result = _use_case(provider, deadline_s=0.2).execute(codes())
    elapsed = time.monotonic() - started
    assert result.outcome is SummaryOutcome.TIMEOUT
    assert elapsed < 0.5  # não espera o provedor terminar
    assert len(provider.calls) == 1


def test_a_reply_that_arrives_after_the_absolute_deadline_is_discarded() -> None:
    clock = FakeClock()

    class LateProvider(FakeProvider):
        def generate(self, prompt: SummaryPrompt, timeout_s: float) -> str:
            clock.now += ABSOLUTE_DEADLINE_S + 0.1  # o relógio passa do prazo durante a chamada
            return super().generate(prompt, timeout_s)

    result = _use_case(LateProvider(), monotonic=clock).execute(codes())
    assert result.outcome is SummaryOutcome.TIMEOUT and result.summary is None


def test_the_real_two_and_a_half_second_bound_holds() -> None:
    provider = FakeProvider(delay_s=3.0)
    started = time.monotonic()
    result = _use_case(provider).execute(codes())
    elapsed = time.monotonic() - started
    assert result.outcome is SummaryOutcome.TIMEOUT
    assert 2.4 <= elapsed < 2.9


def test_concurrent_calls_beyond_the_limit_are_refused_immediately() -> None:
    provider = FakeProvider(delay_s=0.5)
    use_case = _use_case(provider, max_concurrent=1, deadline_s=0.1)
    assert use_case.execute(codes()).outcome is SummaryOutcome.TIMEOUT  # ocupa a única vaga
    other = codes(RECOGNIZED_INPUT)
    assert use_case.execute(other).outcome is SummaryOutcome.BUSY
    time.sleep(0.6)
    use_case.close()


# ------------------------------------------------------------------- cache

def test_a_validated_summary_is_cached_until_the_ttl() -> None:
    clock = FakeClock()
    provider = FakeProvider()
    use_case = _use_case(provider, monotonic=clock, cache_ttl_s=600)
    assert not use_case.execute(codes()).cached
    second = use_case.execute(codes())
    assert second.cached and second.outcome is SummaryOutcome.OK
    assert len(provider.calls) == 1
    clock.now += 600
    assert not use_case.execute(codes()).cached
    assert len(provider.calls) == 2


def test_a_zero_ttl_disables_the_cache() -> None:
    provider = FakeProvider()
    use_case = _use_case(provider, cache_ttl_s=0)
    use_case.execute(codes())
    use_case.execute(codes())
    assert len(provider.calls) == 2


def test_failures_and_rejected_replies_are_never_cached() -> None:
    provider = FakeProvider(reply="not json")
    use_case = _use_case(provider)
    use_case.execute(codes())
    provider.reply = raw_output()
    assert use_case.execute(codes()).outcome is SummaryOutcome.OK
    assert len(provider.calls) == 2


def test_different_inputs_never_share_a_cache_entry() -> None:
    provider = FakeProvider()
    use_case = _use_case(provider)
    use_case.execute(codes())
    provider.reply = raw_output(RECOGNIZED_OUTPUT)
    result = use_case.execute(codes(RECOGNIZED_INPUT))
    assert not result.cached and result.summary is not None
    assert result.summary.overview == RECOGNIZED_OUTPUT["overview"]


def test_the_cache_key_includes_codes_language_prompt_version_and_model() -> None:
    base = cache_key(codes(), "model-x")
    assert base == cache_key(codes(), "model-x", PROMPT_VERSION)
    assert base != cache_key(codes(), "model-y")
    assert base != cache_key(codes(), "model-x", "lina-evidence-summary-v2")
    assert base != cache_key(codes(RECOGNIZED_INPUT), "model-x")
    assert len(base) == 64 and "NO_MATCH" not in base  # hash, sem conteúdo em claro


def test_changing_the_model_does_not_reuse_an_old_summary() -> None:
    provider = FakeProvider()
    first = SummarizeEvidence(provider, model="model-x")
    first.execute(codes())
    second = SummarizeEvidence(provider, model="model-y")
    assert not second.execute(codes()).cached
    assert len(provider.calls) == 2


# ------------------------------------------------------------------- proteção do provedor

def test_credential_or_model_failures_open_the_breaker_without_hammering_the_provider() -> None:
    for failure in (ProviderFailure.AUTH_FAILED, ProviderFailure.MODEL_UNAVAILABLE):
        clock = FakeClock()
        provider = FakeProvider(error=failure)
        use_case = _use_case(provider, monotonic=clock)
        use_case.execute(codes())
        assert use_case.execute(codes()).outcome is SummaryOutcome.CIRCUIT_OPEN
        assert len(provider.calls) == 1
        clock.now += 301
        provider.error = None
        assert use_case.execute(codes()).outcome is SummaryOutcome.OK


def test_quota_errors_pause_the_provider_for_a_minute() -> None:
    clock = FakeClock()
    provider = FakeProvider(error=ProviderFailure.QUOTA_EXCEEDED)
    use_case = _use_case(provider, monotonic=clock)
    use_case.execute(codes())
    assert use_case.execute(codes()).outcome is SummaryOutcome.CIRCUIT_OPEN
    clock.now += 61
    provider.error = None
    assert use_case.execute(codes()).outcome is SummaryOutcome.OK


def test_repeated_transient_failures_open_the_breaker() -> None:
    provider = FakeProvider(error=ProviderFailure.PROVIDER_UNAVAILABLE)
    use_case = _use_case(provider)
    for _ in range(3):
        assert use_case.execute(codes()).outcome is SummaryOutcome.PROVIDER_UNAVAILABLE
    assert use_case.execute(codes()).outcome is SummaryOutcome.CIRCUIT_OPEN
    assert len(provider.calls) == 3


def test_the_global_call_budget_protects_the_free_tier() -> None:
    clock = FakeClock()
    provider = FakeProvider(error=ProviderFailure.INVALID_RESPONSE)
    use_case = _use_case(provider, monotonic=clock, calls_per_minute=2)
    use_case.execute(codes())
    use_case.execute(codes())
    assert use_case.execute(codes()).outcome is SummaryOutcome.RATE_LIMITED
    assert len(provider.calls) == 2
    assert PROVIDER_CALLS_PER_MINUTE == 10


# ------------------------------------------------------------------- logs

def test_logs_never_contain_the_prompt_payload_or_the_reply(
        caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    provider = FakeProvider()
    _use_case(provider).execute(codes())
    _use_case(FakeProvider(reply=raw_output(overview="O identificador foi reconhecido."))).execute(
        codes())
    text = caplog.text
    assert "outcome=OK" in text and "outcome=REJECTED_OUTPUT" in text
    for secret in (NOT_RECOGNIZED_OUTPUT["overview"], "NO_MATCH", "LOOKALIKE_SUSPECTED",
                   provider.calls[0][0].payload_json, "foi reconhecido"):
        assert secret not in text


def test_the_worker_threads_are_named_and_released() -> None:
    use_case = _use_case(FakeProvider())
    use_case.execute(codes())
    assert any(t.name.startswith("evidence-summary") for t in threading.enumerate())
    use_case.close()
