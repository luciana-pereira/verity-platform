"""Dados sintéticos do resumo opcional por IA: só códigos enumerados e textos de exemplo."""

import json
from typing import Any

from verity.trust.domain.evidence_summary import EvidenceCodes, parse_evidence

NOT_RECOGNIZED_INPUT: dict[str, Any] = {
    "status": "NOT_RECOGNIZED", "reason_codes": ["NO_MATCH"], "completeness": None,
    "signals": ["LOOKALIKE_SUSPECTED"], "language": "pt-BR",
}
RECOGNIZED_INPUT: dict[str, Any] = {
    "status": "RECOGNIZED", "reason_codes": ["EXACT_MATCH"], "signals": [], "language": "pt-BR",
}
UNABLE_INPUT: dict[str, Any] = {
    "status": "UNABLE_TO_CONFIRM", "reason_codes": ["REGISTRY_UNAVAILABLE"], "signals": [],
    "language": "pt-BR",
}

NOT_RECOGNIZED_OUTPUT: dict[str, Any] = {
    "language": "pt-BR", "status": "NOT_RECOGNIZED",
    "overview": ("O identificador informado não foi reconhecido no registro assinado da VERITY, "
                 "e o resultado foi calculado pelas regras do sistema."),
    "points": [
        {"code": "NO_MATCH",
         "text": "Nenhuma entrada do registro corresponde exatamente ao identificador consultado."},
        {"code": "LOOKALIKE_SUSPECTED",
         "text": ("O endereço é parecido com o de um canal registrado, mas isso sozinho não diz "
                  "nada sobre quem o enviou.")},
    ],
}
RECOGNIZED_OUTPUT: dict[str, Any] = {
    "language": "pt-BR", "status": "RECOGNIZED",
    "overview": ("O canal consultado foi reconhecido no registro assinado da VERITY, que é a "
                 "única fonte usada nesta conferência."),
    "points": [{"code": "EXACT_MATCH",
                "text": ("O valor consultado corresponde exatamente a uma entrada vigente do "
                         "registro.")}],
}
UNABLE_OUTPUT: dict[str, Any] = {
    "language": "pt-BR", "status": "UNABLE_TO_CONFIRM",
    "overview": ("Não foi possível confirmar o resultado porque o registro assinado não estava "
                 "disponível para a consulta."),
    "points": [{"code": "REGISTRY_UNAVAILABLE",
                "text": "O registro assinado ficou indisponível para a consulta neste momento."}],
}


def codes(raw: dict[str, Any] | None = None) -> EvidenceCodes:
    return parse_evidence(dict(raw or NOT_RECOGNIZED_INPUT))


def raw_output(data: dict[str, Any] | None = None, **changes: Any) -> str:
    return json.dumps({**(data or NOT_RECOGNIZED_OUTPUT), **changes}, ensure_ascii=False)


def gemini_body(text: str, finish: str = "STOP") -> bytes:
    """Resposta no formato de `generateContent` com um candidato."""
    return json.dumps({"candidates": [{"content": {"role": "model", "parts": [{"text": text}]},
                                       "finishReason": finish}]}).encode()
