# Spec — Trust Verification

## Objetivo

Verificar em até 10 segundos se um identificador sintético corresponde ao registro assinado vigente.

## Requisitos

- FR-TR-01: O sistema MUST validar assinatura Ed25519 antes de confiar nas entradas do registro.
- FR-TR-02: O sistema MUST validar schema, `not_before`, `expires_at`, `sequence` e estado de revogação.
- FR-TR-03: O sistema MUST retornar `RECOGNIZED`, `NOT_RECOGNIZED` ou `UNABLE_TO_CONFIRM`.
- FR-TR-04: O sistema MUST retornar `reason_codes`, versão e horário da consulta.
- FR-TR-05: O sistema MUST evitar correspondência por substring para domínios e endereços.
- FR-TR-06: O sistema MUST instruir confirmação independente quando não reconhecer o identificador.
- FR-TR-07: O cliente MUST rejeitar assinatura inválida, registro expirado e rollback.

## Critérios de aceite

- Assinatura válida e registro vigente gera `RECOGNIZED` para entrada exata.
- Entrada ausente gera `NOT_RECOGNIZED`, sem afirmar fraude.
- Payload adulterado, expirado ou sequência antiga gera `UNABLE_TO_CONFIRM`.
- Serviço indisponível não gera resultado positivo.
- Testes incluem IDN/punycode, subdomínio, porta, trailing dot e domínios lookalike.
## Requisitos adicionados em 2026-11-28 (Lote 3, planned)
Decisões de origem em `docs/architecture/decision-register.md`; design em `specs/trust-verification/design.md`.
- FR-TR-08: O sistema MUST aceitar `MESSAGE_TEXT` e extrair identificadores de forma determinística, sem acessar rede, abrir links ou usar LLM.
- FR-TR-09: O sistema MUST retornar `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND` quando a mensagem não contiver identificador reconhecível, sem afirmar fraude.
- FR-TR-10: O sistema MUST aceitar `INSTITUTION_REFERENCE_CODE` como modalidade distinta e, quando reconhecido, informar a comunicação e os canais vinculados ao código.
- FR-TR-11: O sistema MUST exigir duas pessoas distintas para publicação, alteração de confiança e rotação de chave; revogação emergencial MAY ter aprovação única com auditoria e revisão posterior obrigatória.
- FR-TR-12: O sistema MUST rejeitar registro com validade acima do máximo configurado e MUST NOT usar documento em cache além do TTL configurado ou de `expires_at`.
- FR-TR-13: O processo web MUST NOT ler, armazenar ou transmitir a chave privada do registro; a assinatura ocorre no Offline Signer.
- FR-TR-14: O sistema MUST aplicar a tolerância de relógio configurada apenas a `not_before` e `issued_at`, nunca a `expires_at`.
## Critérios de aceite adicionados (planned)
- Mensagem sem identificador gera `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND`.
- Mensagem com identificadores gera um resultado por identificador e nenhum estado para a mensagem inteira.
- Código reconhecido mostra a comunicação e os canais vinculados, e o texto informa que o código não autentica a mensagem.
- A mesma pessoa não consegue preparar e aprovar a mesma publicação.
- Documento com validade acima do máximo é rejeitado; cache expirado sem atualização gera `UNABLE_TO_CONFIRM`.
