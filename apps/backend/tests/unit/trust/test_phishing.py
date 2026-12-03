"""Análise heurística de phishing (ADR-0023): regras, correlação com o registro e limites."""
import time
from dataclasses import dataclass, field
from typing import cast

import pytest
from trust_core.ed25519 import verify

from tests.support import FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry
from verity.trust.application.message import MAX_IDENTIFIERS, MAX_MESSAGE_LENGTH, VerifyMessage
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.application.verification import VerifyIdentifier
from verity.trust.domain import phishing
from verity.trust.domain.model import AcceptedDocument, MessageVerificationResult
from verity.trust.domain.phishing import PhishingAnalyzer, fold_text
from verity.trust.domain.phishing_model import (
    Correlation,
    IndicatorCode,
    LinkSignal,
    PhishingAnalysis,
)
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.schema import parse_anchors, parse_signed_document
from verity.trust.domain.validation import validate_document
from verity.trust.infrastructure.unicode_security import UnicodeSecurity
from verity.trust.infrastructure.url_parser import AdaUrlParser

SIGNER = DocumentSigner()
LATER = NOW.replace(hour=13)
ENTRIES = [
    entry("e-site", "URL_ORIGIN", "https://glina.example"),
    entry("e-mail", "EMAIL", "comunicados@glina.example"),
]


def _document() -> AcceptedDocument:
    signed = SIGNER.sign(SIGNER.payload(entries=ENTRIES, code_prefixes=["GLN"]))
    outcome = validate_document(parse_signed_document(signed), parse_anchors(anchors(SIGNER)),
                                LATER, None, verify)
    assert outcome.accepted is not None
    return outcome.accepted


DOCUMENT = _document()


@dataclass
class FakeState:
    status: RegistryStatus = field(default_factory=lambda: RegistryStatus(DOCUMENT))

    def current(self) -> RegistryStatus:
        return self.status


class Counter:
    def record(self, state: VerificationState, primary_reason: ReasonCode) -> None:
        pass


def _use_case(status: RegistryStatus | None = None, *, with_analyzer: bool = True,
              analyzer: PhishingAnalyzer | None = None) -> VerifyMessage:
    state = cast(TrustRegistryState, FakeState(status or RegistryStatus(DOCUMENT)))
    parser, unicode, clock = AdaUrlParser(), UnicodeSecurity(), FixedClock(LATER)
    verifier = VerifyIdentifier(state, parser, unicode, clock, Counter())
    if analyzer is None and with_analyzer:
        analyzer = PhishingAnalyzer(parser, unicode)
    return VerifyMessage(verifier, state, parser, clock, Counter(), analyzer=analyzer)


def _analysis(text: str, status: RegistryStatus | None = None) -> PhishingAnalysis:
    analysis = _use_case(status).execute(text).analysis
    assert analysis is not None
    return analysis


def _codes(analysis: PhishingAnalysis) -> set[IndicatorCode]:
    return {indicator.code for indicator in analysis.indicators}


# ------------------------------------------------------------------ mensagens sem indício ------
def test_legitimate_message_without_signals() -> None:
    result = _use_case().execute("Olá, sua reunião é amanhã às 10h na sala 3. Abraço, Ana")
    analysis = result.analysis
    assert analysis is not None
    assert analysis.indicators == () and analysis.links == ()
    assert analysis.correlation is Correlation.NO_INDICATORS
    assert analysis.heuristic is True
    assert "não indica que a mensagem seja confiável" in analysis.summary
    # Contrato existente preservado: sem identificador, o estado é o do aviso.
    assert result.state is VerificationState.UNABLE_TO_CONFIRM
    assert result.notices == (ReasonCode.NO_IDENTIFIER_FOUND,)


def test_empty_text_has_neutral_analysis() -> None:
    analysis = _analysis("")
    assert analysis.correlation is Correlation.NO_INDICATORS


def test_message_without_url_but_with_social_engineering() -> None:
    result = _use_case().execute("Você ganhou um prêmio! Regularize sua dívida em 24 horas.")
    assert result.analysis is not None
    assert _codes(result.analysis) == {IndicatorCode.PRIZE_OR_BENEFIT,
                                       IndicatorCode.PAYMENT_DEMAND}
    assert result.analysis.correlation is Correlation.INDICATORS_WITHOUT_LINK
    assert result.notices == (ReasonCode.NO_IDENTIFIER_FOUND,)


# ------------------------------------------------------------------ engenharia social ---------
def test_urgency_and_link_not_in_registry() -> None:
    text = "URGENTE: sua conta será bloqueada hoje. Clique em https://glina-seguro.example/login"
    result = _use_case().execute(text)
    analysis = result.analysis
    assert analysis is not None
    assert _codes(analysis) == {IndicatorCode.URGENCY_THREAT, IndicatorCode.CALL_TO_ACTION}
    assert [(i.code, i.level) for i in analysis.indicators] == [
        (IndicatorCode.URGENCY_THREAT, "ATTENTION"), (IndicatorCode.CALL_TO_ACTION, "INFO")]
    assert analysis.links[0].registry_state is VerificationState.NOT_RECOGNIZED
    assert analysis.correlation is Correlation.INDICATORS_WITH_UNCONFIRMED_LINK
    # O estado do item continua sendo o do registro: a análise não o altera.
    assert result.items[0].result.state is VerificationState.NOT_RECOGNIZED


def test_several_categories_and_unconfirmed_link_converge() -> None:
    analysis = _analysis("Seu acesso será bloqueado hoje. Informe sua senha em "
                         "https://glina-acesso.example")
    assert {IndicatorCode.URGENCY_THREAT, IndicatorCode.CREDENTIAL_REQUEST} <= _codes(analysis)
    assert analysis.correlation is Correlation.CONVERGING_INDICATORS
    assert "não prova" in analysis.summary


def test_spans_are_code_point_positions_of_the_original_text() -> None:
    text = "Olá! Sua conta SERÁ BLOQUEADA agora."
    analysis = _analysis(text)
    indicator = analysis.indicators[0]
    start, end = indicator.spans[0]
    assert fold_text(text[start:end]) == "sua conta sera bloqueada"
    assert indicator.occurrences == 1


def test_accents_and_case_do_not_matter() -> None:
    assert IndicatorCode.CREDENTIAL_REQUEST in _codes(
        _analysis("ENVIE O CÓDIGO DE VERIFICAÇÃO que chegou por SMS"))


def test_warning_about_not_sharing_credentials_is_not_flagged() -> None:
    analysis = _analysis("Nunca informe sua senha ou token a ninguém. Use apenas o app oficial.")
    assert IndicatorCode.CREDENTIAL_REQUEST not in _codes(analysis)


def test_ambiguous_words_do_not_trigger_unrelated_categories() -> None:
    # "dúvida" não é "dívida"; "senhor" não é "senha".
    analysis = _analysis("Senhor Paulo, tire sua dúvida sobre o prazo de entrega.")
    assert analysis.indicators == ()


def test_call_to_action_alone_is_a_weak_indicator() -> None:
    analysis = _analysis("Acesse o aplicativo do seu banco para ver o extrato.")
    assert _codes(analysis) == {IndicatorCode.CALL_TO_ACTION}
    assert analysis.correlation is Correlation.WEAK_INDICATORS


def test_spans_are_limited_but_occurrences_are_counted() -> None:
    analysis = _analysis("urgente " * 10)
    indicator = analysis.indicators[0]
    assert indicator.occurrences == 10
    assert len(indicator.spans) == phishing.MAX_SPANS


# ------------------------------------------------------------------ marcas e Unicode ----------
@pytest.mark.parametrize(("url", "signal"), [
    ("https://itau-seguro.example", LinkSignal.BRAND_IN_DOMAIN),
    ("https://itau.cliente-seguro.example", LinkSignal.BRAND_IN_DOMAIN),
    ("https://meubradesco.example", LinkSignal.BRAND_IN_DOMAIN),
    ("https://itaau.example", LinkSignal.BRAND_LOOKALIKE),
    ("https://bradesc0.example", LinkSignal.BRAND_LOOKALIKE),
    ("https://nubamk.example", LinkSignal.BRAND_LOOKALIKE),
    ("https://santand3r-app.example", LinkSignal.BRAND_LOOKALIKE),
])
def test_brand_names_and_lookalikes_in_domain(url: str, signal: LinkSignal) -> None:
    result = _use_case().execute(f"Acesse {url}")
    analysis = result.analysis
    assert analysis is not None
    assert signal in analysis.links[0].signals
    assert result.items[0].result.state is VerificationState.NOT_RECOGNIZED  # sem veredito
    assert "indício" in analysis.links[0].justification


def test_confusable_unicode_domain_is_a_brand_lookalike() -> None:
    # U+0456 (letra i do alfabeto cirílico) no lugar do "i" de "itau".
    result = _use_case().execute("Acesse https://\u0456tau.example/entrar")
    analysis = result.analysis
    assert analysis is not None
    assert {LinkSignal.BRAND_LOOKALIKE, LinkSignal.MIXED_SCRIPT} <= set(analysis.links[0].signals)
    assert "Itaú" in analysis.links[0].justification


@pytest.mark.parametrize("url", [
    "https://www.itau.com.br/app", "https://app.nubank.com.br/login", "https://caixa.gov.br",
    "https://bb.com.br", "https://finance.example", "https://itaupava.example",
])
def test_official_brand_domains_subdomains_and_ordinary_words_are_not_flagged(url: str) -> None:
    result = _use_case().execute(f"Veja {url}")
    analysis = result.analysis
    assert analysis is not None
    brand = {LinkSignal.BRAND_IN_DOMAIN, LinkSignal.BRAND_LOOKALIKE}
    if "itaupava" in url:  # prefixo do nome da marca: indício fraco, documentado como ambíguo
        assert LinkSignal.BRAND_IN_DOMAIN in analysis.links[0].signals
    else:
        assert not brand & set(analysis.links[0].signals)
    # Constar na lista de marcas nunca torna o domínio reconhecido.
    assert result.items[0].result.state is VerificationState.NOT_RECOGNIZED


def test_ambiguous_brand_word_is_only_an_indication() -> None:
    result = _use_case().execute("Compre em https://caixa-de-som.example")
    analysis = result.analysis
    assert analysis is not None
    assert LinkSignal.BRAND_IN_DOMAIN in analysis.links[0].signals
    assert analysis.correlation is Correlation.LINK_INDICATORS_ONLY
    assert result.items[0].result.state is VerificationState.NOT_RECOGNIZED


def test_email_address_domain_is_compared_with_brands() -> None:
    analysis = _analysis("Fale com suporte@bradesco-atendimento.example")
    assert LinkSignal.BRAND_IN_DOMAIN in analysis.links[0].signals


# ------------------------------------------------------------------ links -------------------
def test_obfuscated_links_are_detected_but_never_confirmed() -> None:
    text = "Acesse glina[.]example agora ou hxxps://itau-login[.]example/entrar"
    result = _use_case().execute(text)
    analysis = result.analysis
    assert analysis is not None
    assert result.items == ()  # nenhum link ofuscado vira identificador verificável
    assert [(link.host, link.obfuscated, link.registry_state) for link in analysis.links] == [
        ("glina.example", True, None), ("itau-login.example", True, None)]
    assert all(LinkSignal.OBFUSCATED_LINK in link.signals for link in analysis.links)
    assert LinkSignal.BRAND_IN_DOMAIN in analysis.links[1].signals
    assert analysis.correlation is Correlation.LINK_INDICATORS_ONLY


@pytest.mark.parametrize("text", [
    "banco(.)example(.)com", "banco{.}example", "banco[dot]example", "banco(ponto)example",
])
def test_common_obfuscation_markers(text: str) -> None:
    analysis = _analysis(f"Entre em {text}")
    assert [link.host for link in analysis.links] == [
        text.replace("(.)", ".").replace("{.}", ".").replace("[dot]", ".")
        .replace("(ponto)", ".")]


@pytest.mark.parametrize("text", [
    "Versão 2.0 saiu em 3.5 meses", "mil [.] fim de papo", "arquivo.txt e nota.fiscal",
    "[.] [.] [.]", "valor(.)total", "x[.]1", "hxxp://", "a[.]b",
])
def test_arbitrary_text_is_not_turned_into_a_link(text: str) -> None:
    assert _analysis(text).links == ()


def test_multiple_links_each_get_their_own_state() -> None:
    text = ("Portal https://glina.example e https://glina-info.example "
            "e www.itau-bonus.example")
    result = _use_case().execute(text)
    analysis = result.analysis
    assert analysis is not None
    assert [link.registry_state for link in analysis.links] == [
        VerificationState.RECOGNIZED, VerificationState.NOT_RECOGNIZED,
        VerificationState.NOT_RECOGNIZED]
    assert [link.start for link in analysis.links] == [item.start for item in result.items]
    assert LinkSignal.BRAND_IN_DOMAIN in analysis.links[2].signals


def test_whatsapp_formatting_around_link() -> None:
    analysis = _analysis("*Atenção:* acesse *https://itau-seguro.example* agora")
    assert analysis.links[0].host == "itau-seguro.example"


def test_http_link_is_flagged_without_being_resolved() -> None:
    result = _use_case().execute("Abra http://glina.example/pagar")
    analysis = result.analysis
    assert analysis is not None
    assert result.items[0].result.reason_codes == (ReasonCode.UNSUPPORTED_SCHEME,)
    assert LinkSignal.INSECURE_SCHEME in analysis.links[0].signals
    assert analysis.links[0].host == "glina.example"


def test_shortener_is_flagged_without_network() -> None:
    analysis = _analysis("Veja https://bit.ly/3abcde")
    assert LinkSignal.SHORTENED_LINK in analysis.links[0].signals
    assert "não foi consultado" in analysis.links[0].justification


# ------------------------------------------------------------------ registro ------------------
def test_registered_channel_with_suspicious_text_is_not_vouched_for() -> None:
    result = _use_case().execute("Urgente: confirme sua senha em https://glina.example")
    analysis = result.analysis
    assert analysis is not None
    assert analysis.links[0].registry_state is VerificationState.RECOGNIZED
    assert not analysis.links[0].signals
    assert analysis.correlation is Correlation.INDICATORS_WITH_REGISTERED_CHANNEL
    assert "confirma o canal, não a mensagem" in analysis.links[0].justification
    assert result.items[0].result.state is VerificationState.RECOGNIZED


def test_recognized_item_gets_no_signals() -> None:
    analysis = _analysis("Veja https://glina.example")
    assert analysis.links[0].signals == ()


@pytest.mark.parametrize("reasons", [
    (ReasonCode.REGISTRY_UNAVAILABLE,), (ReasonCode.REGISTRY_EXPIRED,),
    (ReasonCode.CACHE_EXPIRED, ReasonCode.SIGNATURE_INVALID),
])
def test_unavailable_or_expired_registry_is_reported_not_assumed(
        reasons: tuple[ReasonCode, ...]) -> None:
    result = _use_case(RegistryStatus(None, reasons)).execute(
        "Urgente: acesse https://glina.example agora")
    analysis = result.analysis
    assert analysis is not None
    assert analysis.correlation is Correlation.REGISTRY_NOT_AVAILABLE
    assert IndicatorCode.URGENCY_THREAT in _codes(analysis)  # o texto continua sendo lido
    assert result.items[0].result.state is VerificationState.UNABLE_TO_CONFIRM
    assert analysis.links[0].registry_state is VerificationState.UNABLE_TO_CONFIRM


def test_absence_from_registry_alone_is_not_a_signal() -> None:
    analysis = _analysis("Atualização no portal https://outra-empresa.example/novidades")
    assert analysis.links[0].registry_state is VerificationState.NOT_RECOGNIZED
    assert analysis.links[0].signals == ()
    assert analysis.correlation is Correlation.NO_INDICATORS


# ------------------------------------------------------------------ limites e robustez -------
def test_oversized_text_is_rejected_without_analysis() -> None:
    result = _use_case().execute("a" * (MAX_MESSAGE_LENGTH + 1))
    assert result.analysis is None
    assert result.notices == (ReasonCode.INPUT_INVALID,)


def test_many_links_are_capped() -> None:
    text = " ".join(f"https://site{i}.example" for i in range(MAX_IDENTIFIERS + 15))
    result = _use_case().execute(text)
    assert result.analysis is not None
    assert result.notices == (ReasonCode.IDENTIFIERS_TRUNCATED,)
    assert len(result.analysis.links) == MAX_IDENTIFIERS


def test_obfuscated_links_are_capped() -> None:
    text = " ".join(f"site{i}[.]example" for i in range(40))
    analysis = _analysis(text)
    assert len(analysis.links) == phishing.MAX_OBFUSCATED_LINKS


@pytest.mark.parametrize("text", [
    "[.]" * 3300, "a[.]" * 2500, "-" * 9000 + "[.]a", "acesse " * 1400,
    "informe " * 1200 + "senha", ("https://" + "a" * 60 + "[.]") * 100,
])
def test_adversarial_inputs_stay_fast(text: str) -> None:
    started = time.perf_counter()
    _use_case().execute(text[:MAX_MESSAGE_LENGTH])
    assert time.perf_counter() - started < 3.0


def test_analysis_never_changes_existing_results() -> None:
    text = ("Urgente! Acesse https://glina.example, https://itau-seguro.example e "
            "comunicados@glina.example")
    with_analysis = _use_case().execute(text)
    without = _use_case(with_analyzer=False).execute(text)
    assert without.analysis is None

    def view(result: MessageVerificationResult) -> list[object]:
        return [(i.input_type, i.value_normalized, i.start, i.end, i.result) for i in result.items]

    assert view(with_analysis) == view(without)
    assert with_analysis.notices == without.notices
    assert with_analysis.next_safe_action == without.next_safe_action


def test_analyzer_failure_does_not_break_verification(
        monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    analyzer = PhishingAnalyzer(AdaUrlParser(), UnicodeSecurity())

    def boom(*_args: object) -> PhishingAnalysis:
        raise RuntimeError("texto-sentinela-9c1d")

    monkeypatch.setattr(analyzer, "analyze", boom)
    result = _use_case(analyzer=analyzer).execute("Veja https://glina.example")
    assert result.analysis is None
    assert result.items[0].result.state is VerificationState.RECOGNIZED
    assert "sentinela" not in caplog.text


def test_texts_never_assert_fraud_or_safety() -> None:
    texts = [*phishing.LIMITATIONS, *phishing._SUMMARY.values(),
             *phishing._INDICATOR_TEXT.values(), *phishing._LINK_TEXT.values()]
    banned = ("fraude", "golpe", "falso", "falsa", "scam", "oficial confirmado", "seguro")
    lowered = " ".join(texts).lower()
    assert not [word for word in banned if word in lowered.replace("segurança", "")]
    assert all(summary for summary in phishing._SUMMARY.values())
    assert set(phishing._SUMMARY) == set(Correlation)
