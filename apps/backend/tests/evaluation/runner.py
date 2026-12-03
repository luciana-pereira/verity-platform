"""Execução do corpus contra o motor real (API, normalização, registro assinado, SQLite)."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.evaluation.metrics import IdentifierOutcome, MessageOutcome
from tests.support import BACKEND_DIR, FixedClock
from tests.trust_support import NOW, DocumentSigner, anchors, entry, write_json
from verity.main import create_app
from verity.shared.config import Settings

CORPUS_PATH = Path(__file__).with_name("corpus.json")


def load_corpus() -> dict[str, Any]:
    corpus: dict[str, Any] = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    return corpus


def registry_entries() -> list[dict[str, Any]]:
    """Registro sintético da avaliação (a fonte dos rótulos LEGITIMATE e REVOKED)."""
    return [
        entry("e-site", "URL_ORIGIN", "https://glina.example"),
        entry("e-portal", "URL_ORIGIN", "https://portal.glina.example:8443"),
        entry("e-dom", "DOMAIN", "glina.example"),
        entry("e-idn", "DOMAIN", "xn--bcher-kva.example"),
        entry("e-mail", "EMAIL", "atendimento@glina.example"),
        entry("e-old", "EMAIL", "antigo@glina.example", status="REVOKED"),
        entry("e-tel", "PHONE_TEST", "+5511999990000"),
        {**entry("c-ok", "INSTITUTION_REFERENCE_CODE", "GLN202611"),
         "bound_channels": ["e-site", "e-mail"]},
        {**entry("c-old", "INSTITUTION_REFERENCE_CODE", "GLN202510", status="REVOKED"),
         "bound_channels": ["e-site"]},
    ]


def build_client(workdir: Path) -> TestClient:
    """App real sobre um SQLite descartável. O limite de consultas é elevado ao máximo permitido
    porque a avaliação mede o motor, não o limitador."""
    url = f"sqlite:///{workdir / 'evaluation.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    signer = DocumentSigner()
    write_json(workdir / "anchors.json", anchors(signer))
    write_json(workdir / "registry.json",
               signer.sign(signer.payload(entries=registry_entries(), code_prefixes=["GLN"])))
    settings = Settings(app_env="test", database_url=url,
                        trust_anchors_path=workdir / "anchors.json",
                        registry_document_path=workdir / "registry.json",
                        rate_limit_verification_per_minute=10_000)
    return TestClient(create_app(settings, FixedClock(NOW)))


@dataclass
class Evaluation:
    identifiers: list[IdentifierOutcome] = field(default_factory=list)
    messages: list[MessageOutcome] = field(default_factory=list)
    latency_ms: dict[str, list[float]] = field(default_factory=dict)


def evaluate(
    client: TestClient, corpus: dict[str, Any], repeats: int = 1,
    timer: Callable[[], float] = time.perf_counter,
) -> Evaluation:
    """Classifica cada caso na primeira chamada; as repetições servem só para medir latência."""
    evaluation = Evaluation()

    def post(path: str, body: dict[str, str], bucket: str) -> dict[str, Any]:
        first: dict[str, Any] = {}
        for attempt in range(max(1, repeats)):
            started = timer()
            response = client.post(path, json=body)
            elapsed = (timer() - started) * 1000
            assert response.status_code == 200, (path, response.status_code)
            evaluation.latency_ms.setdefault(bucket, []).append(elapsed)
            if attempt == 0:
                first = response.json()
        return first

    for case in corpus["identifier_cases"]:
        body = post("/api/v1/verifications",
                    {"input_type": case["input_type"], "value": case["value"]}, case["input_type"])
        evaluation.identifiers.append(IdentifierOutcome(
            case_id=case["id"], input_type=case["input_type"], category=case["category"],
            truth=case["truth"], expected_state=case["expected_state"],
            observed_state=body["state"], observed_reason=body["reason_codes"][0],
            known_gap=case.get("known_gap")))

    for case in corpus["message_cases"]:
        body = post("/api/v1/verifications/message", {"text": case["text"]}, "MESSAGE_TEXT")
        items = body["items"]
        states = {(item["input_type"], item["value_normalized"]): item["state"] for item in items}
        evaluation.messages.append(MessageOutcome(
            case_id=case["id"], label=case["message_label"],
            expected=frozenset((i["input_type"], i["value_normalized"])
                               for i in case["expected_identifiers"]),
            found=frozenset(states), states=states,
            flagged=any(state != "RECOGNIZED" for state in states.values())))
    return evaluation
