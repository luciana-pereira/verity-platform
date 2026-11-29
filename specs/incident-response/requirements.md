# Spec — Incident Response

## Objetivo

Orientar uma resposta simulada de 30 minutos, com responsabilidades e evidências.

## Requisitos

- FR-IR-01: Criar incidente com severidade, origem, responsável e timestamp.
- FR-IR-02: Registrar timeline append-only lógica de ações.
- FR-IR-03: Exigir papel autorizado para revogação/publicação.
- FR-IR-04: Exibir roteiro de 0–5, 5–10, 10–20 e 20–30 minutos.
- FR-IR-05: Orientar comunicação por canal independente.
- FR-IR-06: Preservar evidências sem coletar dados desnecessários.

## Critérios de aceite

- Ações administrativas não autorizadas são rejeitadas no backend.
- Revogação registra ator, motivo, versão anterior e nova versão.
- O painel distingue ação executada, pendente e apenas recomendada.

## Requisitos adicionados em 2026-11-28 (Lote 6, planned)

Design em `specs/incident-response/design.md`; decisões em `docs/architecture/decision-register.md`.

- FR-IR-07: Todo sinal recebido MUST ter dono e decisão registrada (declarar, descartar com justificativa ou anexar a incidente existente); registrar o recebimento não basta.
- FR-IR-08: Revogação crítica MUST ser confirmada por evento de Trust e verificada de forma independente antes de ser considerada concluída; o incidente MUST NOT ser encerrado com revogação apenas solicitada, aceita ou não verificada.
- FR-IR-09: Evidências MUST ter hash na coleta, cadeia de custódia somente acrescentável com registro de todo acesso, reconferência de hash no encerramento e retenção após o encerramento.
- FR-IR-10: O sistema MUST registrar tempos reais de cada ação contra as metas do playbook de 30 minutos e MUST NOT apresentar a meta como tempo demonstrado sem exercício registrado.
- FR-IR-11: O encerramento MUST exigir comandante e escriba atribuídos, ações críticas concluídas, revisões emergenciais concluídas, comunicações registradas, evidências reconferidas, resumo e checkpoint de auditoria assinado.
- FR-IR-12: Quando uma revogação aceita por Trust não puder ser verificada, o sistema MAY registrar `RISK_ACCEPTED` somente com autoridade explícita de pessoa independente, justificativa, evidências, responsável, risco residual e plano de acompanhamento; `RISK_ACCEPTED` MUST NOT ser apresentado como `VERIFIED` e o incidente MUST ser encerrado como `CLOSED_WITH_ACCEPTED_RISK`, nunca como `RESOLVED` (adicionado no fechamento do Lote 6).
- FR-IR-13: O encerramento como `FALSE_ALARM` MUST exigir confirmação por segunda pessoa independente do comandante e de quem declarou o incidente (adicionado no fechamento do Lote 6).
- FR-IR-14: O exercício do playbook MUST envolver no mínimo três pessoas distintas; acúmulo de papéis MUST ser rejeitado quando violar segregação de funções (adicionado no fechamento do Lote 6). Complemento do Lote 9 (Q-IR-7): o mínimo MUST ser quatro pessoas com `RISK_ACCEPTED` ou chave comprometida e cinco quando o executor da revogação de chave estiver sob suspeita; quem assina o checkpoint de encerramento MUST NOT ser o comandante, o aprovador de risco nem o confirmador de falso alarme; não há procedimento de emergência que dispense essas regras no MVP.

## Critérios de aceite adicionados (planned)

- Sinal sem dono ou sem decisão aparece como pendente; descarte sem justificativa é rejeitado.
- Encerramento com revogação em estado anterior a `VERIFIED` é bloqueado com o motivo.
- Toda leitura de evidência gera entrada de custódia; hash divergente bloqueia o encerramento.
- O resumo de encerramento mostra meta e tempo registrado de cada fase.
- Aceitação de risco incompleta ou aprovada por pessoa impedida é rejeitada; incidente com `RISK_ACCEPTED` só encerra como `CLOSED_WITH_ACCEPTED_RISK`.
- Falso alarme confirmado pelo próprio comandante ou por quem declarou é rejeitado.
- Encerramento com menos de três pessoas é bloqueado.
