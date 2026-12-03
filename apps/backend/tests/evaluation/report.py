"""Relatório de avaliação do motor atual contra o corpus sintético rotulado.

Uso, em apps/backend:
  PYTHONPATH=src:../../packages/trust-core/src \
    uv run --frozen python -m tests.evaluation.report [--repeats 20] [--json saida.json]

A latência é medida em processo (cliente de teste, SQLite em disco temporário): inclui o motor,
a validação do registro em cache e a gravação dos contadores, mas não rede, TLS nem o ambiente
publicado. Serve para comparar versões, não como evidência da meta de 10 s em produção.
"""

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

from tests.evaluation.metrics import (
    Counts,
    count,
    extraction_counts,
    flagging_counts,
    percentile,
    state_accuracy,
    summarize,
)
from tests.evaluation.runner import Evaluation, build_client, evaluate, load_corpus


def _fmt(value: float | None) -> str:
    return "n/d" if value is None else f"{value:.3f}"


def _row(name: str, counts: Counts) -> dict[str, Any]:
    return {
        "grupo": name, "VP": counts.tp, "FP": counts.fp, "FN": counts.fn, "VN": counts.tn,
        "ambiguos": counts.ambiguous, "precisao": counts.precision(), "recall": counts.recall(),
        "taxa_FP": counts.false_positive_rate(), "taxa_FN": counts.false_negative_rate(),
    }


def _rows(groups: dict[str, Counts]) -> list[dict[str, Any]]:
    return [_row(name, counts) for name, counts in groups.items()]


def build_report(evaluation: Evaluation, repeats: int) -> dict[str, Any]:
    identifiers = evaluation.identifiers
    return {
        "identificadores": {
            "total": _row("todos", count(identifiers)),
            "acuracia_de_estado": state_accuracy(identifiers),
            "por_tipo": _rows(summarize(identifiers, lambda o: o.input_type)),
            "por_categoria": _rows(summarize(identifiers, lambda o: o.category)),
            "falsas_confirmacoes": [
                o.case_id for o in identifiers
                if o.observed_state == "RECOGNIZED" and o.truth not in {"LEGITIMATE", "AMBIGUOUS"}],
            "falsos_negativos": [
                {"caso": o.case_id, "gap": o.known_gap, "observado": o.observed_state}
                for o in identifiers
                if o.truth == "LEGITIMATE" and o.observed_state != "RECOGNIZED"],
        },
        "mensagens": {
            "extracao": _row("extracao", extraction_counts(evaluation.messages)),
            "sinalizacao": _row("sinalizacao", flagging_counts(evaluation.messages)),
        },
        "latencia_ms": {
            tipo: {"amostras": len(values), "p50": percentile(values, 0.50),
                   "p95": percentile(values, 0.95), "p99": percentile(values, 0.99),
                   "max": max(values)}
            for tipo, values in sorted(evaluation.latency_ms.items())
        },
        "repeticoes": repeats,
    }


def render(report: dict[str, Any]) -> str:
    lines: list[str] = []

    def table(title: str, rows: list[dict[str, Any]]) -> None:
        lines.append(f"\n{title}")
        lines.append(f"{'grupo':<44}{'VP':>4}{'FP':>4}{'FN':>4}{'VN':>4}{'amb':>5}{'prec':>8}{'recall':>8}")
        for r in rows:
            lines.append(f"{r['grupo']:<44}{r['VP']:>4}{r['FP']:>4}{r['FN']:>4}{r['VN']:>4}"
                         f"{r['ambiguos']:>5}{_fmt(r['precisao']):>8}{_fmt(r['recall']):>8}")

    ids = report["identificadores"]
    table("Identificadores (positivo = canal legítimo reconhecido)", [ids["total"]])
    lines.append(f"Acurácia de estado (fora ambíguos): {_fmt(ids['acuracia_de_estado'])}")
    total = ids["total"]
    lines.append(f"Taxa de falsa confirmação: {_fmt(total['taxa_FP'])}; "
                 f"taxa de falso negativo: {_fmt(total['taxa_FN'])}")
    table("Por tipo de entrada", ids["por_tipo"])
    table("Por categoria", ids["por_categoria"])
    lines.append(f"\nFalsas confirmações: {ids['falsas_confirmacoes'] or 'nenhuma'}")
    lines.append(f"Falsos negativos: {ids['falsos_negativos'] or 'nenhum'}")
    table("Mensagens", [report["mensagens"]["extracao"], report["mensagens"]["sinalizacao"]])
    lines.append(f"\nLatência em processo (ms), {report['repeticoes']} repetição(ões) por caso")
    lines.append(f"{'tipo':<30}{'n':>6}{'p50':>9}{'p95':>9}{'p99':>9}{'max':>9}")
    for tipo, v in report["latencia_ms"].items():
        lines.append(f"{tipo:<30}{v['amostras']:>6}{v['p50']:>9.2f}{v['p95']:>9.2f}{v['p99']:>9.2f}{v['max']:>9.2f}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=20,
                        help="chamadas por caso, para a latência")
    parser.add_argument("--json", type=Path, help="grava o relatório em JSON")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="verity-eval-") as workdir:
        client = build_client(Path(workdir))
        evaluation = evaluate(client, load_corpus(), repeats=args.repeats)
    report = build_report(evaluation, args.repeats)
    print(render(report))
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
