"""Monitor e validação do registro assinado (P-TR-01, ADR-0013). Não assina nada.

Usa a mesma validação do backend (12 passos do design §6: schema, chave das âncoras, Ed25519 sobre
JCS, validade máxima, relógio, expiração, marca d'água e coerência) sobre:
- o documento do repositório (`deploy/registry/registry.json`) e as âncoras públicas;
- opcionalmente, o documento anterior (marca d'água: sequência maior e `previous_document_hash`);
- opcionalmente, o registro servido pela aplicação publicada (`GET /api/v1/registry/current`).

A chave privada nunca é usada nem procurada: só a chave pública das âncoras.

Uso (em apps/backend, com PYTHONPATH=src:../../packages/trust-core/src):
  uv run --frozen python ../../scripts/check-registry.py [--document P] [--anchors P]
      [--previous P] [--candidate] [--public-url https://...] [--margin-hours 6]
      [--json-out P]

Saída: 0 válido; 3 válido, mas vence dentro da margem; 1 inválido, expirado, sequência
inconsistente ou divergência com o publicado; 2 erro de uso ou arquivo ausente.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from trust_core import REGISTRY_PREFIX, document_hash, signing_input
from trust_core.ed25519 import verify

from verity.trust.domain.model import Watermark
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import SchemaError, parse_anchors, parse_signed_document
from verity.trust.domain.validation import validate_document

REPO = Path(__file__).resolve().parents[1]
OK, EXPIRING_SOON, PROBLEM, USAGE = 0, 3, 1, 2
_TIME_REASONS = {ReasonCode.REGISTRY_EXPIRED, ReasonCode.REGISTRY_NOT_YET_VALID}
FETCH_TIMEOUT_SECONDS = 90  # o plano gratuito do Render pode estar dormindo (partida a frio)

Fetch = Callable[[str], tuple[int, bytes]]


@dataclass
class Report:
    status: str = "UNKNOWN"
    reasons: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    checked_at: str = ""
    registry_id: str | None = None
    sequence: int | None = None
    not_before: str | None = None
    expires_at: str | None = None
    hours_left: float | None = None
    signature_valid: bool | None = None
    document_hash: str | None = None
    previous_sequence: int | None = None
    published: dict[str, Any] | None = None

    def alert(self, message: str) -> None:
        self.alerts.append(message)


def _ts(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _hash(payload: dict[str, Any]) -> str:
    return str(document_hash(signing_input(REGISTRY_PREFIX, payload)))


def _parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def check_document(document: dict[str, Any], anchors_raw: dict[str, Any], now: datetime,
                   margin: timedelta, previous: dict[str, Any] | None = None,
                   candidate: bool = False, report: Report | None = None) -> Report:
    report = report or Report()
    report.checked_at = _ts(now)
    try:
        anchors = parse_anchors(anchors_raw)
        signed = parse_signed_document(document)
    except SchemaError:
        report.status, report.reasons = "INVALID", [ReasonCode.SCHEMA_INVALID.value]
        report.alert("Registro ou âncoras fora do schema v1.")
        return report
    payload = document.get("payload", {})
    report.registry_id = payload.get("registry_id")
    report.sequence = payload.get("sequence")
    report.not_before, report.expires_at = payload.get("not_before"), payload.get("expires_at")
    watermark = None
    if previous is not None:
        prev_payload = previous["payload"]
        report.previous_sequence = prev_payload.get("sequence")
        watermark = Watermark(prev_payload["registry_id"], prev_payload["trust_epoch"],
                              prev_payload["sequence"], _hash(prev_payload))
    outcome = validate_document(signed, anchors, now, watermark, verify)
    if outcome.accepted is not None:
        report.signature_valid = True
        report.document_hash = outcome.accepted.document_hash
        left = outcome.accepted.payload.expires_at - now
        report.hours_left = round(left.total_seconds() / 3600, 2)
        report.status = "VALID" if left > margin else "EXPIRING_SOON"
        if report.status == "EXPIRING_SOON":
            report.alert(f"O registro vence em {report.hours_left} h (margem configurada: "
                         f"{margin.total_seconds() / 3600:g} h). Renove na estação da custodiante.")
    else:
        reason = outcome.reason or ReasonCode.SCHEMA_INVALID
        report.reasons.append(reason.value)
        if reason in _TIME_REASONS:
            # A assinatura (passo 5) vem antes da validade (passos 7 a 9): ela já foi conferida.
            report.signature_valid = True
            report.status = "EXPIRED" if reason is ReasonCode.REGISTRY_EXPIRED else "NOT_YET_VALID"
            if report.expires_at:
                report.hours_left = round((_parse_time(report.expires_at) - now)
                                          .total_seconds() / 3600, 2)
            # Integridade do restante (marca d'água e coerência) no início da vigência.
            start = _parse_time(report.not_before) if report.not_before else now
            rest = validate_document(signed, anchors, start, watermark, verify)
            if rest.accepted is None and rest.reason not in _TIME_REASONS and rest.reason:
                report.reasons.append(rest.reason.value)
                report.status = "INVALID"
            reasons = ", ".join(report.reasons)
            report.alert("Registro expirado: a aplicação responde 'não foi possível confirmar'."
                         if report.status == "EXPIRED"
                         else f"Registro inválido ou fora da vigência ({reasons}).")
        else:
            report.signature_valid = reason not in {ReasonCode.SIGNATURE_INVALID,
                                                    ReasonCode.KEY_UNKNOWN,
                                                    ReasonCode.KEY_REVOKED,
                                                    ReasonCode.SCHEMA_INVALID}
            report.status = "INVALID"
            report.alert(f"Registro recusado pela validação: {reason.value}.")
    if previous is not None and report.status != "INVALID":
        _check_chain(document, previous, candidate, report)
    return report


def _check_chain(document: dict[str, Any], previous: dict[str, Any], candidate: bool,
                 report: Report) -> None:
    payload, prev = document["payload"], previous["payload"]
    if payload.get("sequence") == prev.get("sequence") and document == previous:
        if candidate:
            report.status = "INVALID"
            report.reasons.append("NOT_RENEWED")
            report.alert("O candidato é o mesmo documento já publicado: nada foi renovado.")
        return
    if payload.get("sequence", 0) <= prev.get("sequence", 0):
        report.status = "INVALID"
        report.reasons.append("SEQUENCE_NOT_INCREASING")
        report.alert(f"Sequência {payload.get('sequence')} não é maior que a anterior "
                     f"({prev.get('sequence')}).")
    elif payload.get("previous_document_hash") != _hash(prev):
        report.status = "INVALID"
        report.reasons.append("PREVIOUS_HASH_MISMATCH")
        report.alert("previous_document_hash não corresponde ao documento anterior.")


def fetch_url(url: str) -> tuple[int, bytes]:
    # `url` só chega aqui montada por check_published: esquema https e host já conferidos.
    headers = {"Accept": "application/json", "User-Agent": "verity-registry-monitor"}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310

            return response.status, response.read(1_048_576)
    except urllib.error.HTTPError as error:
        return error.code, error.read(65_536)


def check_published(base_url: str, anchors_raw: dict[str, Any], repo_report: Report,
                    now: datetime, margin: timedelta, fetch: Fetch = fetch_url) -> dict[str, Any]:
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.path not in ("", "/") \
            or parsed.query or parsed.username:
        raise ValueError("--public-url deve ser https://host, sem caminho nem credencial")
    url = f"https://{parsed.netloc}/api/v1/registry/current"
    result: dict[str, Any] = {"url": url}
    try:
        status, body = fetch(url)
    except (OSError, TimeoutError) as error:
        result.update(reachable=False, error=type(error).__name__)
        repo_report.alert("A aplicação publicada não respondeu ao monitor.")
        return result
    result.update(reachable=True, http_status=status)
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        result["error"] = "INVALID_RESPONSE"
        repo_report.alert(f"Resposta inesperada da aplicação publicada (HTTP {status}).")
        return result
    if status == 503:
        result["reason_codes"] = [str(code) for code in data.get("reason_codes", [])][:10]
        repo_report.alert("A aplicação publicada não está servindo o registro: "
                          f"{', '.join(result['reason_codes']) or 'sem motivo informado'}.")
        return result
    if status != 200:
        result["error"] = "UNEXPECTED_STATUS"
        repo_report.alert(f"A aplicação publicada respondeu HTTP {status} ao registro.")
        return result
    served = {"payload": data.get("payload"), "signature": data.get("signature"),
              "key_id": data.get("key_id")}
    served_report = check_document(served, anchors_raw, now, margin)
    result.update(status=served_report.status, sequence=served_report.sequence,
                  expires_at=served_report.expires_at, reasons=served_report.reasons,
                  matches_repository=(served_report.document_hash is not None
                                      and served_report.document_hash
                                      == repo_report.document_hash))
    if not result["matches_repository"]:
        repo_report.alert("O registro publicado difere do registro do repositório (deploy "
                          "pendente ou divergente).")
    return result


def exit_code(report: Report) -> int:
    published = report.published or {}
    published_ok = (not published or (published.get("http_status") == 200
                                      and published.get("status") in ("VALID", "EXPIRING_SOON")
                                      and published.get("matches_repository") is True))
    if report.status not in ("VALID", "EXPIRING_SOON") or not published_ok:
        return PROBLEM
    return EXPIRING_SOON if report.status == "EXPIRING_SOON" else OK


def summary_markdown(report: Report) -> str:
    rows = [("Estado", report.status), ("Sequência", report.sequence),
            ("Vigência", f"{report.not_before} → {report.expires_at}"),
            ("Horas restantes", report.hours_left), ("Assinatura válida", report.signature_valid),
            ("Motivos", ", ".join(report.reasons) or "—"),
            ("Sequência anterior", report.previous_sequence)]
    if report.published is not None:
        p = report.published
        rows.append(("Publicado", f"HTTP {p.get('http_status', '—')}, estado "
                     f"{p.get('status', '—')}, igual ao repositório: "
                     f"{p.get('matches_repository', '—')}, motivos "
                     f"{', '.join(p.get('reason_codes', p.get('reasons', []))) or '—'}"))
    lines = ["## Registro assinado", "", "| Item | Valor |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows]
    if report.alerts:
        lines += ["", "### Alertas", ""] + [f"- {alert}" for alert in report.alerts]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, now: datetime | None = None,
         fetch: Fetch = fetch_url) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--document", type=Path, default=REPO / "deploy/registry/registry.json")
    parser.add_argument("--anchors", type=Path, default=REPO / "deploy/registry/anchors.json")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--candidate", action="store_true",
                        help="documento a publicar: exige renovação em relação a --previous")
    parser.add_argument("--public-url")
    parser.add_argument("--margin-hours", type=float, default=6.0)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    if not 0 <= args.margin_hours <= 24:
        parser.error("--margin-hours deve estar entre 0 e 24")
    now = now or datetime.now(UTC)
    margin = timedelta(hours=args.margin_hours)
    try:
        document, anchors = _load(args.document), _load(args.anchors)
        previous = _load(args.previous) if args.previous else None
    except (OSError, json.JSONDecodeError) as error:
        print(f"erro: não foi possível ler os arquivos ({type(error).__name__})", file=sys.stderr)
        return USAGE
    report = check_document(document, anchors, now, margin, previous, args.candidate)
    if args.public_url:
        try:
            report.published = check_published(args.public_url, anchors, report, now, margin,
                                               fetch)
        except ValueError as error:
            print(f"erro: {error}", file=sys.stderr)
            return USAGE
    code = exit_code(report)
    text = summary_markdown(report)
    print(text)
    for alert in report.alerts:
        level = "warning" if code == EXPIRING_SOON else "error"
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::{level} title=Registro assinado::{alert}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    if args.json_out:
        args.json_out.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
