"""Avaliação V-08 da identificação dinâmica contra o corpus sintético (sem rede).

Cada caso monta as evidências em memória (RDAP, DNS, feed, base oficial) e roda o mesmo código
da rota principal: normalização do domínio, sinais Unicode do verificador (`unicode_signals`,
com um índice sintético de hosts registrados), `correlate_domain` e `findings`.

Duas medidas separadas:

1. **Detecção de risco.** Predição positiva: `RISK_SIGNALS`. Predição negativa: sem
   `RISK_SIGNALS` e com todas as fontes respondendo (`completeness == COMPLETE`). Sem
   `RISK_SIGNALS` e com fonte indisponível, o motor **se abstém**: o caso não conta como VN nem
   como FN, porque indisponibilidade não é ausência de ameaça. Um sinal de risco obtido com fonte
   indisponível conta como predição positiva só porque veio de regra local (C-06 ou sinais
   Unicode do registro), o que o teste confere.
2. **Capacidade conclusiva.** Resultado conclusivo: `findings` sem `INCONCLUSIVE`. Mede quantos
   casos têm conclusão, separando fontes completas e parciais. Com fonte indisponível, o
   resultado nunca pode ser conclusivo.

Uso, em apps/backend:
  PYTHONPATH=src:../../packages/trust-core/src \
    uv run --frozen python -m tests.evaluation.identification [--json saida.json]

As métricas são sintéticas: medem as regras v1 contra rótulos da equipe, não desempenho em
produção.
"""

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from verity.trust.domain.correlation import (
    Completeness,
    DnsFacts,
    EvidenceItem,
    EvidenceOutcome,
    Finding,
    Holder,
    HolderKind,
    RdapFacts,
    SourceKind,
    correlate_domain,
    findings,
)
from verity.trust.domain.model import ChannelType
from verity.trust.domain.normalization import normalize
from verity.trust.domain.phishing_brands import Brand
from verity.trust.domain.reason_codes import VerificationState
from verity.trust.domain.registrable import registrable_domain
from verity.trust.domain.signals import HostIndex, unicode_signals
from verity.trust.infrastructure.unicode_security import shared_unicode_security
from verity.trust.infrastructure.url_parser import AdaUrlParser

CORPUS = Path(__file__).with_name("identification_corpus.json")
REPORT = Path(__file__).resolve().parents[4] / "docs" / "delivery" / "v08-identification-report.md"
COMMAND = ("cd apps/backend && PYTHONPATH=src:../../packages/trust-core/src uv run --frozen "
           "python -m tests.evaluation.identification --markdown "
           "../../docs/delivery/v08-identification-report.md")
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
HOLDER = Holder(HolderKind.LEGAL_ENTITY, "Empresa Exemplo Ltda", "11222333000181")
# Sinais calculados sem rede: podem aparecer mesmo com todas as fontes externas fora.
LOCAL_SIGNALS = frozenset({"LOOKALIKE_OF_BRAND", "BRAND_NAME_IN_UNRELATED_DOMAIN",
                           "SAME_REGISTRABLE_DOMAIN_AS_REGISTERED", "RESTRICTED_CATEGORY_DOMAIN"})


@dataclass(frozen=True)
class CaseOutcome:
    case_id: str
    category: str
    truth: str
    flagged: bool
    complete: bool
    findings: tuple[str, ...]
    signals: tuple[str, ...]
    registry_reasons: tuple[str, ...]
    expect_inconclusive: bool
    known_gap: str | None

    @property
    def conclusive(self) -> bool:
        return Finding.INCONCLUSIVE.value not in self.findings

    @property
    def kind(self) -> str:
        """TP, FP, FN, TN ou ABSTAIN (sem sinal e com fonte indisponível)."""
        risk = self.truth == "RISK"
        if self.flagged:
            return "TP" if risk else "FP"
        if not self.complete:
            return "ABSTAIN"
        return "FN" if risk else "TN"

    @property
    def is_error(self) -> bool:
        return self.kind in ("FP", "FN")


@dataclass
class RiskCounts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    abstain: int = 0
    abstain_with_risk: int = 0  # abstenções em que havia ameaça (perda por indisponibilidade)

    @property
    def decided(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    def precision(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fp)

    def recall(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fn)


@dataclass
class ConclusiveCounts:
    cases: int = 0
    complete: int = 0
    conclusive_when_complete: int = 0
    partial: int = 0
    conclusive_when_partial: int = 0  # precisa ser zero

    def rate_when_complete(self) -> float | None:
        return _ratio(self.conclusive_when_complete, self.complete)


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def load_corpus() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CORPUS.read_text("utf-8"))
    return data


def _item(source: SourceKind, outcome: str, **facts: Any) -> EvidenceItem:
    return EvidenceItem(source, f"sintetico-{source.value.lower()}", NOW, 1,
                        EvidenceOutcome(outcome), **facts)


def _evidence(case: dict[str, Any], defaults: dict[str, Any]) -> tuple[EvidenceItem, ...]:
    rdap = case.get("rdap", defaults["rdap"])
    dns = case.get("dns", defaults["dns"])
    feed = case.get("feed", defaults["feed"])
    official = case.get("official", defaults["official"])
    items = []
    if rdap["outcome"] == "OK":
        holder = HOLDER if rdap["holder"] == "LEGAL_ENTITY" else Holder(HolderKind.UNDISCLOSED)
        items.append(_item(SourceKind.RDAP, "OK", rdap=RdapFacts(
            True, holder, NOW - timedelta(days=rdap["registered_days"]), None, None, 2, None)))
    else:
        items.append(_item(SourceKind.RDAP, rdap["outcome"]))
    items.append(_item(SourceKind.DNS, "OK", dns=DnsFacts(dns["resolves"], 2, True, True, True,
                                                          None))
                 if dns["outcome"] == "OK" else _item(SourceKind.DNS, dns["outcome"]))
    items.append(_item(SourceKind.THREAT_FEED, "OK", feed_listed=feed["listed"])
                 if feed["outcome"] == "OK" else _item(SourceKind.THREAT_FEED, feed["outcome"]))
    items.append(_item(SourceKind.OFFICIAL_BASE, official))
    return tuple(items)


def evaluate(corpus: dict[str, Any] | None = None) -> list[CaseOutcome]:
    corpus = corpus or load_corpus()
    parser, unicode = AdaUrlParser(), shared_unicode_security()
    brands = tuple(Brand(b["name"], tuple(b["tokens"]), tuple(b["official_domains"]))
                   for b in corpus["brands"])
    hosts = frozenset(corpus["registered_hosts"])
    index = HostIndex("sintetico", hosts,
                      frozenset(unicode.skeleton(parser.to_unicode(h)) for h in hosts))
    registrables = frozenset(p.registrable for h in hosts if (p := registrable_domain(h)))
    outcomes = []
    for case in corpus["cases"]:
        identifier = normalize(ChannelType.DOMAIN, case["host"], parser)
        exact = identifier.value in hosts
        state = VerificationState.RECOGNIZED if exact else VerificationState.NOT_RECOGNIZED
        reasons = tuple(r.value for r in unicode_signals(identifier, state, index, parser,
                                                         unicode))
        parts = registrable_domain(identifier.value)
        assert parts is not None, case["id"]
        ident = correlate_domain(parts, _evidence(case, corpus["defaults"]), registrables,
                                 exact, NOW, brands)
        found = tuple(f.value for f in findings(ident, state.value, reasons))
        outcomes.append(CaseOutcome(
            case["id"], case["class"], case["truth"], Finding.RISK_SIGNALS.value in found,
            ident.completeness is Completeness.COMPLETE, found,
            tuple(s.code.value for s in ident.signals), reasons,
            bool(case.get("expect_inconclusive")), case.get("known_gap")))
    return outcomes


def _grouped(outcomes: list[CaseOutcome]) -> dict[str, list[CaseOutcome]]:
    groups: dict[str, list[CaseOutcome]] = {}
    for item in outcomes:
        groups.setdefault(item.category, []).append(item)
    groups["TOTAL"] = list(outcomes)
    return groups


def risk_by_class(outcomes: list[CaseOutcome]) -> dict[str, RiskCounts]:
    result = {}
    for name, items in _grouped(outcomes).items():
        counts = RiskCounts()
        for o in items:
            attr = o.kind.lower()
            setattr(counts, attr, getattr(counts, attr) + 1)
            if o.kind == "ABSTAIN" and o.truth == "RISK":
                counts.abstain_with_risk += 1
        result[name] = counts
    return result


def conclusive_by_class(outcomes: list[CaseOutcome]) -> dict[str, ConclusiveCounts]:
    result = {}
    for name, items in _grouped(outcomes).items():
        counts = ConclusiveCounts(cases=len(items))
        for o in items:
            if o.complete:
                counts.complete += 1
                counts.conclusive_when_complete += o.conclusive
            else:
                counts.partial += 1
                counts.conclusive_when_partial += o.conclusive
        result[name] = counts
    return result


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def report(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    risk = [{"class": n, "cases": c.decided + c.abstain, "tp": c.tp, "fp": c.fp, "fn": c.fn,
             "tn": c.tn, "abstain": c.abstain, "abstain_with_risk": c.abstain_with_risk,
             "precision": c.precision(), "recall": c.recall()}
            for n, c in risk_by_class(outcomes).items()]
    conclusive = [{"class": n, "cases": c.cases, "complete": c.complete,
                   "conclusive_when_complete": c.conclusive_when_complete,
                   "partial": c.partial, "conclusive_when_partial": c.conclusive_when_partial,
                   "rate_when_complete": c.rate_when_complete()}
                  for n, c in conclusive_by_class(outcomes).items()]
    errors = [{"id": o.case_id, "kind": o.kind, "known_gap": o.known_gap}
              for o in outcomes if o.is_error]
    abstentions = [o.case_id for o in outcomes if o.kind == "ABSTAIN"]
    return {"corpus": load_corpus()["version"], "synthetic": True, "risk": risk,
            "conclusive": conclusive, "errors": errors, "abstentions": abstentions}


def render(data: dict[str, Any]) -> str:
    lines = ["Corpus sintético de identificação (V-08). Não é evidência de produção.", "",
             "Detecção de risco (abstenção = sem sinal e com fonte indisponível; "
             "fora de VP/FP/FN/VN)",
             "| Classe | Casos | VP | FP | FN | VN | Abstenções (com ameaça) | Precisão "
             "| Revocação |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in data["risk"]:
        lines.append(f"| {r['class']} | {r['cases']} | {r['tp']} | {r['fp']} | {r['fn']} | "
                     f"{r['tn']} | {r['abstain']} ({r['abstain_with_risk']}) | "
                     f"{_fmt(r['precision'])} | {_fmt(r['recall'])} |")
    lines += ["", "Capacidade conclusiva (conclusivo = findings sem INCONCLUSIVE)",
              "| Classe | Casos | Fontes completas | Conclusivos (completas) | Fontes parciais | "
              "Conclusivos (parciais) | Taxa conclusiva (completas) |",
              "|---|---|---|---|---|---|---|"]
    for r in data["conclusive"]:
        lines.append(f"| {r['class']} | {r['cases']} | {r['complete']} | "
                     f"{r['conclusive_when_complete']} | {r['partial']} | "
                     f"{r['conclusive_when_partial']} | {_fmt(r['rate_when_complete'])} |")
    lines += ["", "Erros de detecção (todos com lacuna documentada):"]
    lines += [f"- {e['id']} ({e['kind']}): {e['known_gap']}" for e in data["errors"]]
    lines += ["", f"Abstenções: {', '.join(data['abstentions'])}"]
    return "\n".join(lines)


CLASS_LABEL = {
    "LEGITIMATE_RECENT": "Domínios legítimos recentes", "TYPOSQUATTING": "Typosquatting",
    "HOMOGRAPH": "Homógrafos", "FALSE_POSITIVE_TRAP": "Armadilhas de falso positivo",
    "FEED_SIGNAL": "Sinais de feed (inclui feed vencido)",
    "UNAVAILABLE_SOURCES": "Fontes indisponíveis", "TOTAL": "Total",
}


def _br(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}".replace(".", ",")


def render_markdown(data: dict[str, Any], corpus: dict[str, Any]) -> str:
    """Relatório V-08 determinístico (sem horário), versionado em docs/delivery."""
    out = [
        "# V-08: avaliação sintética da identificação dinâmica", "",
        "> Arquivo gerado. Não editar à mão. Regenerar com:",
        f"> `{COMMAND}`", "",
        "**Resultados sintéticos.** Marcas, domínios, titulares e respostas de fonte são "
        "fictícios e montados em memória, sem nenhuma consulta real. As taxas medem as regras "
        "`CorrelationRuleSet` v1 e os sinais Unicode locais contra rótulos escritos pela equipe. "
        "Não representam desempenho em produção.", "",
        f"- Corpus: `{data['corpus']}` ({len(corpus['cases'])} casos), "
        "`apps/backend/tests/evaluation/identification_corpus.json`.",
        "- Código avaliado: normalização do domínio, `unicode_signals` (índice sintético dos "
        "hosts registrados), Public Suffix List estática, `correlate_domain` e `findings`.",
        "- As regras de produção não foram alteradas para a avaliação.", "",
        "## Critérios de classificação", "",
        "- **Verdade:** `RISK` (imitação de marca, homógrafo ou listagem em feed) ou `NO_RISK`.",
        "- **Predição positiva:** `findings` contém `RISK_SIGNALS`.",
        "- **Predição negativa:** sem `RISK_SIGNALS` e com todas as fontes respondendo "
        "(`completeness = COMPLETE`).",
        "- **Abstenção:** sem `RISK_SIGNALS` e com fonte indisponível. Não conta como VN nem "
        "como FN: indisponibilidade não é ausência de ameaça.",
        "- Sinal de risco com fonte indisponível só conta como positivo porque vem de regra "
        "local (C-06 ou sinais Unicode); o teste confere.",
        "- **Conclusivo:** `findings` sem `INCONCLUSIVE`. Com fonte indisponível, nunca.", "",
        "## Detecção de risco", "",
        "| Classe | Casos | VP | FP | FN | VN | Abstenções (com ameaça real) | Precisão "
        "| Revocação |", "|---|---|---|---|---|---|---|---|---|"]
    for r in data["risk"]:
        out.append(f"| {CLASS_LABEL[r['class']]} | {r['cases']} | {r['tp']} | {r['fp']} | "
                   f"{r['fn']} | {r['tn']} | {r['abstain']} ({r['abstain_with_risk']}) | "
                   f"{_br(r['precision'])} | {_br(r['recall'])} |")
    out += ["", "Precisão 0,00 numa classe sem ameaça real quer dizer que todo alerta da classe "
            "foi falso. A revocação conta só casos decididos; ameaças perdidas por abstenção "
            "aparecem na coluna de abstenções.", "",
            "## Capacidade conclusiva", "",
            "| Classe | Casos | Fontes completas | Conclusivos (completas) | Fontes parciais "
            "| Conclusivos (parciais) | Taxa conclusiva (completas) |",
            "|---|---|---|---|---|---|---|"]
    for r in data["conclusive"]:
        out.append(f"| {CLASS_LABEL[r['class']]} | {r['cases']} | {r['complete']} | "
                   f"{r['conclusive_when_complete']} | {r['partial']} | "
                   f"{r['conclusive_when_partial']} | {_br(r['rate_when_complete'])} |")
    notes = {c["id"]: c.get("note") for c in corpus["cases"]}
    out += ["", "## Erros de detecção", ""]
    out += [f"- {e['id']} ({e['kind']}): {e['known_gap']}" for e in data["errors"]]
    out += ["", "## Abstenções", ""]
    out += [f"- {case_id}" + (f": {notes[case_id]}" if notes.get(case_id) else "")
            for case_id in data["abstentions"]]
    out += ["", "## Limitações", "",
            f"- Corpus pequeno ({len(corpus['cases'])} casos), escrito pela mesma equipe que "
            "escreveu as regras. Serve para comparar versões das regras, não para estimar "
            "desempenho real.",
            "- Marcas sintéticas; a lista real de marcas (`phishing_brands.py`) não foi medida.",
            "- RDAP, DNS e feed simulados: sem medida de cobertura, latência ou erro das fontes "
            "reais.",
            "- Base CVM/BCB `DISABLED` em todos os casos (configuração padrão): corroboração "
            "institucional não medida.",
            "- `tests/evaluation/test_identification_corpus.py` falha se aparecer erro sem lacuna "
            "documentada, se uma lacuna deixar de ocorrer, se um caso com fonte indisponível "
            "virar VN, FN ou conclusivo, ou se este arquivo ficar diferente do gerado.", ""]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Avaliação V-08 da identificação dinâmica")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    data = report(evaluate())
    print(render(data))
    if args.json:
        args.json.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    if args.markdown:
        args.markdown.write_text(render_markdown(data, load_corpus()), "utf-8")


if __name__ == "__main__":
    main()
