# Registro de decisões e questões abertas

Fonte única do estado de cada questão levantada no planejamento. Decisões estruturais viram ADR; parâmetros e regras de detalhe ficam na spec indicada. Valores numéricos são parâmetros iniciais de projeto, não resultados medidos.

| ID | Tema | Status | Decisão | Data | Onde está registrada |
|---|---|---|---|---|---|
| Q-TR-1 | Estado para entrada revogada ou expirada | Decidida | Entrada revogada ou fora da vigência individual: `NOT_RECOGNIZED`. Registro expirado ou assinatura inválida: `UNABLE_TO_CONFIRM` | 2026-11-28 | ADR-0009 (nota), `docs/domain/trust-identity.md` §11 |
| Q-TR-2 | Validade máxima e cache | Decidida | 24 h de validade máxima, 5 min de cache; configuráveis; sem renovação artificial | 2026-11-28 | ADR-0009 (nota), `specs/trust-verification/design.md` P-TR-01, P-TR-02 |
| Q-TR-3 | Separação de funções | Decidida | Aprovação dupla obrigatória para publicação, alteração de confiança e rotação | 2026-11-28 | ADR-0014 |
| Q-TR-4 | Renovação sem mudança de conteúdo | Aberta | Proposta: aprovação única quando o hash das entradas for idêntico ao da última versão aprovada em dupla | — | `specs/trust-verification/design.md` §14 |
| Q-TR-5 | Parâmetros P-TR-05 a P-TR-11 | Aberta | Valores propostos aguardam aprovação | — | `specs/trust-verification/design.md` §2 |
| Q-ARCH-1 | Local da assinatura | Decidida | Offline Signer; chave fora do processo web e do frontend | 2026-11-28 | ADR-0013, `docs/security/key-management.md` |
| Q-ARCH-2 | Verificação de mensagem e código | Decidida | Duas modalidades: `MESSAGE_TEXT` e `INSTITUTION_REFERENCE_CODE`; sem identificador: `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND` | 2026-11-28 | ADR-0009 (nota), `specs/trust-verification/design.md` §3 |
| Q-ARCH-3 | Anvil na demo pública | Decidida | Sem Anvil público; demo indica `SIMULATION_UNAVAILABLE` | 2026-11-28 | `docs/architecture/deployment.md` DP-08 |
| Q-ARCH-4 | Ed25519 no navegador | Decidida | Verificação autoritativa no backend; navegador complementar com detecção de suporte | 2026-11-28 | `specs/trust-verification/design.md` §5, `docs/architecture/c4.md` |
| Q-ARCH-5 | Arquivos de banco | Decidida | Um único SQLite com separação lógica por contexto e transações atômicas | 2026-11-28 | `docs/architecture/data-model.md` §2 |
| Q-ARCH-6 | Confiabilidade de eventos | Decidida | Transactional outbox para eventos críticos | 2026-11-28 | ADR-0015 |
| Q-ARCH-7 | Provedor da demo pública | Aberta | Precisa ser gratuito e suportar instância única com volume persistente | — | `docs/architecture/deployment.md` |
| Q-IR-1 | Revogação emergencial com aprovação dupla | Decidida | Aprovação única com auditoria e revisão posterior obrigatória; só revoga | 2026-11-28 | ADR-0014 |
| Q-TM-1 | `planned` versus `not_implemented` | Decidida | Status `planned`, `partial`, `implemented`, `not_applicable`, `out_of_scope`, `pending official lab`; `not_implemented` vira `planned` ou `out_of_scope` | 2026-11-28 | `docs/security/security-controls.md`, `specs/security-lab/design.md` Parte I |
| Q-TM-2 | Tolerância de relógio | Decidida | 60 s, somente em `not_before` e `issued_at` | 2026-11-28 | `specs/trust-verification/design.md` §6.2 |
| Q-DM-1 | Retenção de logs e sessões | Aberta | Proposta: logs 30 dias (P-SEC-12), sessões expiradas removidas em 7 dias (P-SEC-13) | — | `specs/security-lab/design.md` §F.4 |
| Q-DM-2 | Login do operador como PII | Aberta | Proposta: nome de usuário sem dado pessoal, não e-mail | — | `specs/security-lab/design.md` §B.1 |
| Q-QA-1 | Meta de acessibilidade | Decidida | WCAG 2.2 AA como meta de projeto | 2026-11-28 | `docs/architecture/quality-attributes.md` |
| Q-QA-2 | Metas de desempenho | Decidida | 500 ms e 1 s são hipóteses até medição | 2026-11-28 | `docs/architecture/quality-attributes.md` |
| Q-KM-1 | Chave de checkpoint de auditoria | Decidida | Chave independente no Offline Signer de um custodiante de auditoria distinto; nunca no backend; checkpoints a cada cerimônia de publicação e encerramento de incidente | 2026-11-28 | ADR-0012 (nota), `specs/security-lab/design.md` §E.2 |
| Q-DM-3 | Formato do UUID | Decidida (Fatia 1) | UUID v4 em forma canônica minúscula: a biblioteca padrão do Python 3.12 não gera v7 e a ordenação temporal não é requisito do MVP; ordenação usa `occurred_at` e sequência | 2026-11-28 | `docs/architecture/data-model.md` DM-06, `apps/backend/src/verity/shared/kernel/ids.py` |
| Q-TX-1 | Catálogo fechado e perfil de contrato | Decidida | ADR-0016 aceito | 2026-11-28 | ADR-0016 |
| Q-TX-2 | Extensões `increaseAllowance` e `decreaseAllowance` no catálogo v1 | Decidida | Fora do catálogo v1 (IDs F-04 e F-05 reservados); retornam `UNKNOWN_FUNCTION`; candidatas a v2 | 2026-11-28 | `specs/transaction-intelligence/design.md` §2.1, §2.4 |
| Q-TX-3 | Limites e timeouts propostos | Aberta | P-TX-01, 02, 05 a 09, 11, 12 aguardam aprovação | — | `specs/transaction-intelligence/design.md` §3 |
| Q-TX-4 | Contratos Solidity sintéticos para fixtures | Decidida | Autorizados somente para testes futuros em Anvil local; nenhum criado nesta etapa | 2026-11-28 | `specs/transaction-intelligence/design.md` §14 |
| Q-TX-5 | Registro dedicado de contratos reconhecidos | Aberta | Proposta: usar entradas `WALLET` de Trust no MVP | — | `specs/transaction-intelligence/design.md` §7 |
| Q-TX-6 | Análise de mensagens `permit` (EIP-2612) | Decidida | Fica para o catálogo v2 | 2026-11-28 | `specs/transaction-intelligence/design.md` §14 |
| Q-TX-7 | Severidade de R-TX-002 `ALLOWANCE_EXCEEDS_BALANCE` | Aberta | Recomendação da revisão integrada: `INFO`; permanece `CAUTION` até decisão | — | `specs/transaction-intelligence/design.md` §6.1, §14 |
| Q-TX-8 | Valor nativo para EOA versus contrato | Decidida | F-07 `NATIVE_TRANSFER` (EOA comprovada), F-08 `VALUE_CALL_TO_CONTRACT`, R-TX-022 e R-TX-023 | 2026-11-28 | `specs/transaction-intelligence/design.md` §2.1, §4.1, §6.1; FR-TX-15 |
| Q-SEC-1 | MFA por TOTP para papéis privilegiados | Aberta | Proposta: obrigatório para `PUBLISHER`, `KEY_CUSTODIAN`, `ADMIN` | — | `specs/security-lab/design.md` §B.1 |
| Q-SEC-2 | Aprovação de segundo `ADMIN` para papéis privilegiados | Aberta | Proposta: obrigatória (SoD-04) | — | `specs/security-lab/design.md` §B.3 |
| Q-SEC-3 | Ancorar cabeça da auditoria no registro assinado | Aberta | Mudaria o schema v1 do registro | — | `specs/security-lab/design.md` |
| Q-SEC-4 | Parâmetros P-SEC-03 a P-SEC-14 | Aberta | Valores propostos | — | `specs/security-lab/design.md` |
| Q-SEC-5 | Quem submete a assinatura de checkpoint | Decidida | Novo papel `AUDIT_CUSTODIAN`, só submete checkpoints; `AUDITOR` somente leitura; sem acúmulo com `KEY_CUSTODIAN` ou `ADMIN`, validado no backend | 2026-11-28 | ADR-0012 (nota do Lote 7), `context-map.md`, `specs/security-lab/design.md` B.2a e SoD-07 |
| Q-SEC-6 | Escala de severidade de achados | Aberta | Proposta: `CRITICAL` a `INFORMATIONAL`, CVSS 4.0 opcional | — | `specs/security-lab/design.md` §A.5 |
| Q-SEC-7 | Remover `ED25519_PRIVATE_KEY_PATH` do `.env.example` | Aberta | Na implementação da configuração | — | `specs/security-lab/design.md` §E.1 |
| Q-SEC-8 | Atualizar `key-management.md` §11 com a decisão Q-KM-1 | Decidida | Atualizado na revisão integrada, preservando o texto original | 2026-11-28 | `docs/security/key-management.md` §11 |
| Q-INT-1 | Verificação de `incident_id` ativo na revogação emergencial | Decidida | Alternativa D: projeção local de incidentes ativos em Trust, alimentada por `IncidentDeclared` e `IncidentClosed`; sem chamada síncrona; falha segura e retentável; monitoramento de atraso e falhas | 2026-11-28 | ADR-0017, `context-map.md`, `specs/trust-verification/design.md` §9, SQ-13 |
| Q-INT-2 | Eventos sem consumidor no MVP | Decidida | Alternativa C: só eventos de integração pela outbox; fatos locais em auditoria ou timeline; contadores agregados sem dados individuais | 2026-11-28 | `context-map.md` (Classificação de eventos), ADR-0015 (nota do Lote 7) |
| Q-ARCH-8 | Localização e isolamento do Offline Signer | Decidida | Alternativa C: `signer/` no mesmo repositório, sem importar `apps/backend`, sem rede, banco ou serviços, fora do Compose; pacote mínimo `packages/trust-core/`; vetores compartilhados; perfis de chave por tipo de documento | 2026-11-28 | ADR-0013 (nota do Lote 7), `directory-tree.md`, `c4.md` (DR-06), `deployment.md` (DP-11), `.kiro/steering/60-signer.md` |
| Q-SUS-1 | Sustentabilidade como atributo de qualidade | Decidida | Atributos ambientais, sociais e de governança em `quality-attributes.md`, sem novo contexto; todas as métricas são metas até medição; CPU não é energia; sem estimativa de energia ou carbono sem método validado | 2026-11-28 | `docs/architecture/quality-attributes.md` |
| Q-BC-1 | Uso de blockchain | Decidida | Manter Ed25519, JCS, auditoria encadeada e checkpoints assinados; nenhuma blockchain pública no MVP; ancoragem futura só com ADR próprio, apenas hashes de checkpoint, respeitando ADR-0005; Anvil só local | 2026-11-28 | Este registro, ADR-0005, ADR-0012 |
| Q-IR-7 | Equipe mínima e segregação no cenário de chave comprometida e de aceitação de risco | Decidida | SoD-IR-05 (quem assina o checkpoint não é comandante, aprovador de risco nem confirmador de falso alarme); mínimo de 3 pessoas no caso geral, 4 com `RISK_ACCEPTED` ou chave comprometida, 5 com o executor sob suspeita; sem break-glass no MVP; `CHECKPOINT_PENDING` com custodiante indisponível; SoD existentes preservadas | 2026-11-28 | `specs/incident-response/design.md` §4.1 e CL-09, FR-IR-14, I-IR-20, AC-IR-20, SC-39, SC-41, T-49 |
| Q-DEP-1 | Ferramenta de lock e dependências da Fatia 1 | Decidida | `uv` 0.13.9; produção: FastAPI 0.165.0 (condicionado à resolução e aos testes), Uvicorn 0.54.0, SQLAlchemy 2.1.9, Alembic 1.20.1, pydantic-settings 2.16.3; desenvolvimento: pytest 9.2.0, HTTPX 0.28.1, Ruff 0.17.6, mypy 2.4.1, pip-audit 2.10.1; lock com hashes, carência de 7 dias por `exclude-newer` | 2026-11-28 | Lote 9; resultado da resolução registrado no relatório do Lote 9 |
| Q-DEP-2 | Biblioteca de JCS (RFC 8785) prevista no ADR-0010 | Decidida (Fatia 1) | Implementação própria em `packages/trust-core/` (`trust_core.jcs`), somente com a biblioteca padrão do Python, sem dependência externa; validada pelos vetores da implementação de referência (cyberphone, Apache-2.0) e do Apêndice B da RFC 8785; inteiros fora de ±(2^53 - 1) recusados. Nesta etapa o backend consome `trust-core` pelo caminho (pytest, mypy, `alembic.ini` e `PYTHONPATH`), sem build backend e sem alterar o Q-DEP-1. UTS #46 continua em aberto para a fatia de Trust | 2026-11-28 | ADR-0010, ADR-0013, `packages/trust-core/README.md`, `packages/trust-core/test-vectors/jcs/SOURCES.md` |
| Q-IR-2 | Exceção para revogação aceita que não pode ser verificada | Decidida | Estado excepcional `RISK_ACCEPTED` com autoridade explícita independente, justificativa, evidências, responsável, risco residual e plano; nunca `VERIFIED`; encerramento como `CLOSED_WITH_ACCEPTED_RISK`, nunca `RESOLVED` | 2026-11-28 | `specs/incident-response/design.md` §6.1, §10.1; FR-IR-12 |
| Q-IR-3 | `FALSE_ALARM` com confirmação de segunda pessoa | Decidida | Confirmação obrigatória por pessoa independente do comandante e de quem declarou | 2026-11-28 | `specs/incident-response/design.md` §10.1; FR-IR-13 |
| Q-IR-4 | Parâmetros P-IR-01 a P-IR-06 | Decidida | Aprovados como valores iniciais de projeto, sujeitos a validação em exercícios | 2026-11-28 | `specs/incident-response/design.md` §2 |
| Q-IR-5 | Canal público de relato de usuários | Decidida | Fora do MVP | 2026-11-28 | `specs/incident-response/design.md` §3 |
| Q-IR-6 | Número mínimo de pessoas no exercício | Decidida | Mínimo de três pessoas; acúmulo de funções só sem conflito de segregação | 2026-11-28 | `specs/incident-response/design.md` §4.1; FR-IR-14 |

## Regra de manutenção
- Uma questão só muda para "Decidida" com decisão explícita do responsável pelo produto.
- Ao decidir, atualizar esta tabela, o ADR ou a spec indicada e a seção de questões do documento de origem.
- Decisões que contradizem um ADR aceito exigem nota no ADR ou ADR novo; nunca alteração silenciosa.
