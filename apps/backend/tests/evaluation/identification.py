"""Avaliação V-08 da identificação dinâmica contra o corpus sintético (sem rede).

Cada caso monta as evidências em memória (RDAP, DNS, feed, base oficial) e roda o mesmo código
da rota principal: normalização do domínio, sinais Unicode do verificador (`unicode_signals`,
com um índice sintético de hosts registrados), `correlate_domain` e `findings`. Classe positiva:
o motor sinaliza `RISK_SIGNALS`.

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

from tests.evaluation.metrics import Counts
from verity.trust.domain.correlation import (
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
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
HOLDER = Holder(HolderKind.LEGAL_ENTITY, "Empresa Exemplo Ltda", "11222333000181")


@dataclass(frozen=True)
class CaseOutcome:
    case_id: str
    category: str
    truth: str
    flagged: bool
    findings: tuple[str, ...]
    signals: tuple[str, ...]
    registry_reasons: tuple[str, ...]
    expect_inconclusive: bool
    known_gap: str | None

    @property
    def kind(self) -> str:
        risk = self.truth == "RISK"
        return ("TP" if risk else "FP") if self.flagged else ("FN" if risk else "TN")

    @property
    def matches_truth(self) -> bool:
        return self.kind in ("TP", "TN")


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
            case["id"], case["class"], case["truth"], Finding.RISK_SIGNALS.value in found, found,
            tuple(s.code.value for s in ident.signals), reasons,
            bool(case.get("expect_inconclusive")), case.get("known_gap")))
    return outcomes


def counts_by_class(outcomes: list[CaseOutcome]) -> dict[str, Counts]:
    groups: dict[str, Counts] = {}
    for item in outcomes:
        counts = groups.setdefault(item.category, Counts())
        setattr(counts, item.kind.lower(), getattr(counts, item.kind.lower()) + 1)
    total = Counts()
    for counts in groups.values():
        total.add(counts)
    groups["TOTAL"] = total
    return groups


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def report(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    rows = [{"class": name, "cases": c.labeled, "tp": c.tp, "fp": c.fp, "fn": c.fn, "tn": c.tn,
             "precision": c.precision(), "recall": c.recall()}
            for name, c in counts_by_class(outcomes).items()]
    errors = [{"id": o.case_id, "kind": o.kind, "known_gap": o.known_gap}
              for o in outcomes if not o.matches_truth]
    return {"corpus": load_corpus()["version"], "synthetic": True, "rows": rows,
            "errors": errors}


def render(data: dict[str, Any]) -> str:
    lines = ["Corpus sintético de identificação (V-08). Não é evidência de produção.", "",
             "| Classe | Casos | VP | FP | FN | VN | Precisão | Revocação |",
             "|---|---|---|---|---|---|---|---|"]
    for r in data["rows"]:
        lines.append(f"| {r['class']} | {r['cases']} | {r['tp']} | {r['fp']} | {r['fn']} | "
                     f"{r['tn']} | {_fmt(r['precision'])} | {_fmt(r['recall'])} |")
    lines += ["", "Erros (todos com lacuna documentada):"]
    lines += [f"- {e['id']} ({e['kind']}): {e['known_gap']}" for e in data["errors"]]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Avaliação V-08 da identificação dinâmica")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    data = report(evaluate())
    print(render(data))
    if args.json:
        args.json.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
