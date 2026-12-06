# Regras de engenharia do VERITY

Referência versionada das regras técnicas do projeto. Até a decisão D-REPO-1, essas regras existiam apenas em configurações locais da ferramenta de desenvolvimento, que não fazem parte do repositório. Este documento transfere as regras aprovadas no planejamento (Lotes 0 a 7), sem criar regra nova. Cada seção indica sua origem. Em caso de divergência, prevalecem os ADRs em `docs/architecture/decisions/` e o registro `docs/architecture/decision-register.md`.

## 1. Núcleo
Origem: regras centrais aprovadas no Lote 0; ADR-0001 a ADR-0009.

**Stack e estilo**
- Backend: Python 3.12 + FastAPI, SQLAlchemy 2 + Alembic, SQLite no MVP (ADR-0004).
- Frontend: React + TypeScript `strict` + Vite.
- Modular Monolith (ADR-0001) com DDD, Clean e Hexagonal (ADR-0002).
- Bounded Contexts: Trust & Identity, Transaction Intelligence, Security Assurance, Incident Response.

**Vocabulário obrigatório (ADR-0009)**
- Verificação: `RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM`. Não usar sinônimos (`OFFICIAL`, `VERIFIED`, `SAFE`, `FRAUD`).
- `NOT_RECOGNIZED` nunca é prova de fraude ou golpe.
- Erro, indisponibilidade, cache expirado ou dado inconsistente resulta em `UNABLE_TO_CONFIRM`, nunca em resultado positivo.

**Regras invioláveis**
- Decisões de autenticidade e risco são determinísticas; nenhum LLM decide (ADR-0008). Lina usa templates por `reason_codes` (ADR-0007) e não recomenda investimentos.
- Exceção única (ADR-0008, emenda de 2026-12-04): resumo explicativo opcional por IA (Gemini), desligado por padrão, que só reescreve o resultado já calculado.
  - Recebe apenas códigos enumerados.
  - É validado antes de exibir e rotulado como IA.
  - Nunca substitui a explicação determinística nem é usado em transações, risco ou segurança.
  - Rede e LLM só no adaptador `trust/infrastructure/gemini_summary.py`.
- Chave privada Ed25519 nunca chega ao frontend, bundle, log ou Git.
- EVM somente Anvil local, chain ID 31337, contas e contratos sintéticos (ADR-0005).
- Laboratório (Edital nº 01/2026, Versão 2, item 4.5; ADR-0006): A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Não procurar nem solicitar laboratório da organização.
- Valores financeiros em inteiros de unidade mínima; nunca `float`.
- Um contexto nunca escreve no armazenamento de outro (`docs/architecture/context-map.md`).
- Não marcar requisito ou controle como implementado sem evidência reproduzível; o status padrão é `planned`.
- Não adicionar dependência, serviço ou infraestrutura paga sem justificar problema e alternativa.

**Onde está cada coisa**
- Arquitetura e ADRs: `docs/architecture/`, `docs/architecture/decisions/`.
- Especificações funcionais permanentes: `specs/<contexto>/`.
- Estado atual da implementação: `docs/architecture/current-state.md`.

## 2. Backend
Origem: regras de backend aprovadas no Lote 0; ADR-0001, ADR-0002, ADR-0004; `docs/architecture/blueprint.md` §4 e §10; `docs/architecture/directory-tree.md`; regras DR-01 a DR-06 em `docs/architecture/c4.md`.

**Estrutura**
- Pacote `apps/backend/src/verity/<contexto>/{domain,application,infrastructure,presentation}` e `shared/` para config, erros, relógio, logging e primitivas de segurança.
- Dependência: `presentation → application → domain` (DR-01). DR-02: `infrastructure` implementa as portas; `application` e `domain` não importam `infrastructure`. Portas consumidas por casos de uso ficam em `<contexto>/application/ports.py`. Portas exigidas por serviços de domínio ficam em `<contexto>/domain/ports.py`: são capacidades técnicas que o domínio não implementa sem biblioteca concreta, com contrato expresso em termos do domínio. Portas comuns a vários contextos ficam no Shared Kernel (D-ARCH-1).
- `domain/` não importa FastAPI, SQLAlchemy, Pydantic de transporte, Web3.py nem bibliotecas de criptografia concretas (DR-01).
- Criar pacotes só quando a primeira fatia vertical exigir. Não criar camadas vazias nem interface genérica sem consumidor.

**Regras**
- Contratos HTTP com Pydantic, versionados sob `/api/v1`; modelos ORM não saem de `infrastructure/` (DR-05).
- Integração entre contextos por DTO versionado ou caso de uso público; nunca por tabela ou ORM de outro contexto (DR-03).
- Eventos de domínio são fatos publicados após commit; sem segredos, tokens ou PII.
- Transações explícitas e constraints no banco; migrations por Alembic, uma por mudança.
- Relógio injetado por porta (`ClockPort`) para testar expiração, `not_before` e TTL.
- Timeouts em toda chamada de I/O; falha de dependência vira estado explícito, nunca sucesso presumido.
- Valores monetários e de token como `int` (unidade mínima); proibido `float`.
- Configuração tipada lida do ambiente; `.env.example` contém apenas placeholders.

**Testes**
- Unitários de domínio sem framework, banco ou rede; integração para adaptadores; testes de arquitetura verificando imports entre camadas e contextos.
- Ferramentas: pytest, Ruff e mypy strict (Q-DEP-1). Reportar somente resultados realmente executados.

## 3. Frontend
Origem: regras de frontend aprovadas no Lote 0; `docs/architecture/blueprint.md` §11; `docs/product/product-brief.md`; ADR-0007; ADR-0009.

**Estrutura e stack**
- React + TypeScript `strict` + Vite. Organização por `features/` (trust-verification, transaction-intelligence, incident-response, security-evidence), `components/ui/`, `design-system/`, `i18n/`.
- Telas: `Check a channel`, `Analyze a transaction`, `Incident response`, `Security evidence`.

**Estados e mensagens**
- Exibir exatamente `RECOGNIZED`, `NOT_RECOGNIZED` ou `UNABLE_TO_CONFIRM` recebidos da API, com motivo, versão do registro, horário da consulta e próxima ação segura.
- Nunca derivar estado positivo no cliente quando a API falhar, expirar ou responder de forma inválida: mostrar `UNABLE_TO_CONFIRM`.
- `NOT_RECOGNIZED` orienta confirmação por canal independente; não usar palavras como "golpe" ou "fraude".
- Textos em pt-BR, en e es vindos de catálogos revisados por humano; nada de texto livre gerado.

**Design system e acessibilidade**
- Tokens semânticos; temas claro, escuro e alto contraste.
- Teclado, foco visível, labels, contraste adequado e estado nunca comunicado apenas por cor.
- Responsivo para desktop e celular. Resultado principal da verificação visível em até 10 segundos.

**Lina**
- Explicadora educativa contextual com mensagens determinísticas por `reason_codes`.
- Nunca usar como selo de aprovação, escudo ou indicador de risco; não recomendar investimentos.
- Usar somente assets do kit oficial em `assets/lina/`, mantendo proporções, paleta e atribuição.

**Segurança no cliente**
- Nenhuma chave privada, segredo ou token de serviço no bundle. Apenas chave pública e `key_id`.
- Sessão por cookie gerenciado pelo servidor; não guardar credenciais em `localStorage`.

## 4. Segurança
Origem: regras de segurança aprovadas no Lote 0 e consolidadas nos Lotes 3 a 7; `docs/architecture/blueprint.md` §9; `docs/security/threat-model.md`; `docs/security/key-management.md`; `docs/security/security-controls.md` (SC-01 a SC-44); ADR-0003, ADR-0010 a ADR-0017; `specs/security-lab/design.md`; `docs/architecture/decision-register.md`.

**Confiança e criptografia**
- Assinar bytes canônicos (ADR-0010) com Ed25519; validar assinatura, schema, `not_before`, `expires_at`, sequência anti-rollback, `key_id` confiável e revogação antes de confiar em qualquer entrada.
- Chave privada fora do Git, logs, frontend e imagens de container; geração somente por comando explícito.
- Assinatura válida não impede replay: manter a maior sequência confiável observada.

**Aplicação**
- RBAC no servidor; a interface nunca é controle de acesso.
- Sessões opacas gerenciadas pelo servidor (ADR-0011): cookie `HttpOnly`, `Secure`, `SameSite`, expiração e revogação; proteção CSRF para requisições que mudam estado.
- Validação de schema e limites de payload em toda entrada; timeouts; rate limiting por identidade e IP. Rate limit local vale para instância única e deve ser descrito assim.
- CORS restrito a origens configuradas.
- Erros externos sem detalhes internos que facilitem enumeração.

**Logs, auditoria e segredos**
- Logs estruturados com `request_id`; mascarar tokens, chaves, credenciais e PII.
- Auditoria encadeada por hash (ADR-0012): detecta alteração, não garante imutabilidade absoluta.
- Segredos somente em variáveis de ambiente ou arquivos fora do Git. Arquivos locais de ferramentas de desenvolvimento não são lidos pela aplicação, não são copiados nem citados e não são versionados (D-REPO-1).

**Evidência**
- Controle só muda de `planned` para `implemented` com teste ou evidência reproduzível vinculada.
- OWASP ASVS 5.0.0 como catálogo de referência, sem alegar conformidade integral.

**Chaves e assinatura**
- Chave privada do registro só no Offline Signer (`signer/`), nunca no backend, servidor, container ou frontend (ADR-0013). O backend gera o pedido de assinatura e verifica a assinatura antes de publicar.
- Chave de checkpoint de auditoria independente da chave do registro, em outro Offline Signer com perfil de auditoria (ADR-0012, Q-KM-1). Cada perfil só assina seus prefixos (ADR-0013, nota do Lote 7).
- Validade máxima do registro 24 h, cache 5 min, tolerância de relógio 60 s só em `not_before` e `issued_at`; marca d'água por (`registry_id`, `trust_epoch`). São parâmetros, não garantias.

**Papéis e autorização**
- Negação por padrão; autorização verificada no caso de uso (`application`), além do router. Esconder rota ou botão não é controle.
- `AUDITOR` é somente leitura. `AUDIT_CUSTODIAN` só submete assinatura de checkpoint e não acumula `KEY_CUSTODIAN` nem `ADMIN` (Q-SEC-5).
- Separação de funções validada no backend: SoD-01 a SoD-07 (`specs/security-lab/design.md` B.3) e SoD-IR-01 a SoD-IR-05 (`specs/incident-response/design.md` §4.1). Atribuição em conflito retorna `SOD_CONFLICT`.
- Equipe mínima de incidente por cenário (Q-IR-7): 3 pessoas no caso geral, 4 com `RISK_ACCEPTED` ou chave comprometida, 5 com o executor sob suspeita. Quem assina o checkpoint não é comandante, aprovador de risco nem confirmador de falso alarme (SoD-IR-05). Não existe procedimento de emergência que dispense essas regras no MVP; custodiante indisponível mantém `CHECKPOINT_PENDING`.
- Aprovação dupla obrigatória para publicação, alteração de confiança e rotação; a aprovação vale só para o hash aprovado (ADR-0014).
- Revogação emergencial: aprovação única, só revoga, exige incidente ativo na projeção local de Trust e revisão posterior obrigatória; sem incidente projetado, falha com `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`, retentável e sem efeito. Trust nunca chama Incident Response (ADR-0014, ADR-0017).

**Estados que não podem ser confundidos**
- Verificação: `RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM` (ADR-0009). Falha nunca gera `RECOGNIZED`.
- Revogação em incidente: só `VERIFIED` conta como concluída. `RISK_ACCEPTED` é exceção com autoridade independente e nunca equivale a `VERIFIED`; incidente com ele encerra como `CLOSED_WITH_ACCEPTED_RISK`, nunca `RESOLVED`. `FALSE_ALARM` exige segunda pessoa independente.

**Eventos e auditoria**
- Pela outbox passam só os eventos de integração do Context Map (ADR-0015, nota do Lote 7). Fatos locais ficam em auditoria ou timeline; contadores agregados não guardam dados individuais.
- Auditoria encadeada por hash, somente inserção; alterações são detectáveis até o último checkpoint assinado, nunca "imutáveis" (ADR-0012).

**Laboratório e testes**
- `LAB` só contra o laboratório isolado da própria equipe (OWASP Juice Shop por digest, em `lab/`; SC-22). `SELF` só contra instância local da VERITY. Nada contra a plataforma do organizador, outros participantes ou terceiros.
- Status documentais: `planned`, `partial`, `implemented`, `not_applicable`, `out_of_scope` (Q-TM-1; `pending official lab` deixou de existir com o Edital Versão 2). Para o estado de entrega do D-10 usam-se as seis categorias de `docs/delivery/d10-completion-matrix.md`. `implemented` exige teste na suíte e evidência reproduzível.

## 5. EVM e Transaction Intelligence
Origem: regras de EVM aprovadas no Lote 0 e consolidadas no Lote 4 e na revisão integrada; ADR-0005; ADR-0016; `docs/architecture/blueprint.md` §6; `specs/transaction-intelligence/requirements.md` e `design.md`; decisões Q-TX-1 a Q-TX-8 e Q-BC-1.

**Ambiente**
- Somente Anvil local, chain ID 31337, endpoint em allowlist. Rejeitar qualquer outro endpoint ou chain ID por configuração e validação em runtime.
- Somente contas e contratos sintéticos. Nunca usar rede pública, carteira real, fundos reais nem enviar transação real.
- Chaves padrão do Anvil apenas no ambiente local descartável.
- Antes de codificar, confirmar que o Anvil está disponível; se não estiver, reportar e parar.

**Análise**
- Validar chain ID, endereço (checksum), tamanho de calldata, selector e ABI.
- Decodificar apenas selectors suportados; desconhecido retorna `UNKNOWN_FUNCTION`, sem adivinhar.
- Diferenciar `balance`, `allowance`, `transfer`, `approve` e `setApprovalForAll`.
- `approve(MAX_UINT256)` é permissão ilimitada, não transferência imediata.
- Valores em inteiros de unidade mínima; formatar com `decimals()` validado; proibido `float`.
- Risco por regras determinísticas versionadas, cada uma com justificativa rastreável.
- Informar se o resultado é decodificação estática ou simulação EVM.

**Catálogo v1 (fechado)**
- Ações suportadas: F-01 `transfer`, F-02 `transferFrom`, F-03 `approve`, F-06 `setApprovalForAll`, F-07 valor nativo para EOA comprovada, F-08 valor nativo para contrato. Leituras: R-01 a R-04.
- `increaseAllowance` e `decreaseAllowance` estão fora do v1 (IDs F-04 e F-05 reservados, não reutilizar) e retornam `UNKNOWN_FUNCTION`.
- `permit` (EIP-2612) e assinaturas fora da cadeia ficam para v2; a interface avisa que não são analisadas.
- Semântica de `approve` e `transferFrom` só com `ContractProfile` registrado, porque o seletor colide entre ERC-20 e ERC-721 (ADR-0016). Perfil de ABI e reconhecimento em Trust são fontes distintas.
- Símbolo e `decimals` exibidos vêm do perfil, nunca do contrato.
- Valor nativo sem calldata: `NATIVE_TRANSFER` só para EOA comprovada; destino com código é `VALUE_CALL_TO_CONTRACT`; sem evidência, `NATIVE_TARGET_UNVERIFIED` (`UNDETERMINED`).

**Regras de risco**
- `RuleSet` v1.2.0 com R-TX-001 a R-TX-023 (v1.1.0 sem simulador e v1.0.0 sem reconhecimento, preservadas); resultado por regra `TRIGGERED`, `NOT_TRIGGERED` ou `NOT_EVALUATED`. `NOT_EVALUATED` nunca conta como favorável. Não existe nível `SAFE` nem texto "seguro".
- Severidade de R-TX-002 em reavaliação (Q-TX-7); não alterar sem decisão.

**Simulação**
- Executar sob snapshot e reverter ao final; nenhum estado persiste; revert do snapshot conferido.
- Simulações serializadas, com limite de gás, timeouts e fila (P-TX-05 a P-TX-08, propostos).
- Nó indisponível ou falha retorna `SIMULATION_UNAVAILABLE`; nunca inferir resultado. A API principal não conecta ao Anvil; com `EVM_SIMULATOR_API_URL`, ela pede a simulação ao simulador isolado (ADR-0024, emenda D-TX-5, contrato `simulation-evidence-v1`) e, sem ele, a simulação retorna `SIMULATION_UNAVAILABLE`.
- Simulação descreve o estado da fixture local e não garante o resultado real.

**Contratos e blockchain**
- Não gerar contratos Solidity sem tarefa aprovada. `contracts/` conterá apenas contratos sintéticos de teste em Anvil local (Q-TX-4).
- Nenhuma blockchain pública no MVP (Q-BC-1). Ancoragem futura só com ADR próprio, apenas hashes de checkpoint, sem dados pessoais, mensagens ou códigos.

## 6. Laboratório e Security Assurance
Origem: regras de laboratório aprovadas no Lote 0; ADR-0006; `docs/architecture/blueprint.md` §7; `specs/security-lab/requirements.md`.

**Regra vigente (Edital nº 01/2026, Versão 2, de 30/11/2026, itens 4.5 e 20.2 e Anexo I, D-10):** A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. A organização não fornece sistema para os testes; não há laboratório oficial a localizar nem a solicitar, e isso não é bloqueio.

**Antes de qualquer tarefa de laboratório**
1. Confirmar que o alvo é o laboratório isolado da equipe (`lab/compose.yaml`, rede `internal`, imagem por digest) e que a massa de teste é sintética.
2. Nunca apontar um teste, scanner ou exploit para outro host: a guarda de `lab/tests/conftest.py` recusa qualquer alvo fora do serviço isolado.

**Permitido**
- Executar, no laboratório isolado da equipe, os testes de cada achado, antes e depois da correção.
- Documentar o processo, o modelo de achado e a separação de infraestrutura.

**Proibido**
- Testar sistemas da Glina, de terceiros ou de outras equipes.
- Trocar o alvo do laboratório sem registrar a decisão (ADR-0006, `docs/architecture/decision-register.md`) e a versão examinada.
- Compartilhar rede, volumes, banco ou credenciais entre o lab e a aplicação principal.

**Registro de achado (quando autorizado):** identificador, ativo e versão do lab, pré-condições, reprodução local, impacto demonstrado, causa raiz, correção, teste de regressão e evidência antes/depois vinculada a commit. Scanner não é prova única.

## 7. Offline Signer e trust-core
Origem: regras do signer aprovadas no Lote 7 (Q-ARCH-8); ADR-0003, ADR-0010, ADR-0012, ADR-0013 (nota do Lote 7); `docs/security/key-management.md` (seção Offline Signer); `docs/architecture/c4.md` (DR-06); `docs/architecture/deployment.md` (DP-11); decisões Q-DEP-2, Q-DEP-3 e D-F2-2.

**Isolamento**
- `signer/` não importa `apps/backend`, e `apps/backend` não importa `signer/`. Os dois só compartilham `packages/trust-core/` (DR-06).
- O signer não acessa rede, banco de dados nem serviços da aplicação. Entrada: arquivo de pedido de assinatura. Saída: arquivo de assinatura.
- O signer não entra no Docker Compose da aplicação nem é implantado em nenhum ambiente.
- Dependências próprias e mínimas, fixadas; cada nova dependência exige justificativa.

**Chaves**
- Chave privada só na estação do custodiante, cifrada, fora do repositório (`keys/` e `*.key` estão no `.gitignore`). Nunca em log, teste versionado, exemplo ou mensagem de erro.
- Geração apenas por comando explícito do custodiante.
- Testes usam chaves efêmeras geradas no próprio teste e descartadas.

**Perfis de chave**
- Perfil de registro (`KEY_CUSTODIAN`): assina somente `VERITY-REGISTRY-v1`, declarações de transição e de revogação de chave.
- Perfil de auditoria (`AUDIT_CUSTODIAN`): assina somente `VERITY-AUDIT-CHECKPOINT-v1`.
- Pedido com prefixo fora do perfil é recusado antes de qualquer acesso à chave.

**Antes de assinar:** recalcular o JCS e exigir bytes idênticos aos recebidos; conferir prefixo, `schema_version`, `key_id`, `trust_epoch`, validade máxima e tolerância de relógio; verificar o documento anterior; mostrar resumo legível; exigir confirmação explícita.

**trust-core**
- Pacote mínimo: JCS (RFC 8785, somente biblioteca padrão, Q-DEP-2) e verificação Ed25519 (via `cryptography`, Q-DEP-3). Sem rede, banco, framework web nem estado global.
- Vetores criptográficos versionados em `packages/trust-core/test-vectors/` são o contrato entre backend e signer; ambos executam os mesmos vetores.
- Nunca alterar um vetor publicado; mudança de formato gera nova versão de schema e novos vetores.

## 8. Repositório
Origem: D-REPO-1.
- Configurações locais de ferramentas de desenvolvimento (agentes, automações, regras, contextos e arquivos pessoais) existem só no ambiente local e nunca são versionadas, inclusive no histórico publicado. A exclusão é feita por configuração local ou global do Git, fora do repositório.
- Cada pessoa configura essa exclusão na própria máquina: em `core.excludesFile` (todas as cópias) ou em `.git/info/exclude` (uma cópia). A regra não vai para o `.gitignore` do repositório.
- Documentos versionados não dependem dessas configurações locais; regras técnicas ficam neste documento e o estado atual em `docs/architecture/current-state.md`.
