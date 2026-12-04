# VERITY — Blueprint de Arquitetura

## 1. Objetivo e escopo

A VERITY ajuda o investidor a responder: (1) este canal ou identidade consta do registro confiável? (2) o que esta chamada de transação está pedindo para eu autorizar? (3) como a organização deve agir diante de um incidente?

O produto possui quatro Bounded Contexts:

1. **Trust & Identity** — registro oficial sintético, identidades/canais, assinatura, validade, versão, revogação e verificação.
2. **Transaction Intelligence** — decodificação de chamadas EVM, análise de permissões e simulação local de operações fictícias.
3. **Security Assurance** — evidências do laboratório autorizado, achados, correções e testes de regressão.
4. **Incident Response** — incidente, linha do tempo, ações, responsáveis, preservação de evidências e playbook de 30 minutos.

Lina é uma capacidade transversal de apresentação educativa, não um contexto que toma decisões de segurança.

## 2. Princípios arquiteturais

- Modular Monolith com limites de domínio explícitos; sem microsserviços no MVP.
- DDD para linguagem e invariantes; Clean/Hexagonal Architecture para dependências.
- API-first; contratos Pydantic versionados.
- Eventos internos após transações confirmadas; outbox apenas quando a persistência de eventos exigir confiabilidade adicional.
- Segurança por padrão, privilégio mínimo, separação de funções e auditabilidade.
- O sistema deve comunicar incerteza explicitamente.
- Determinismo para decisões de autenticidade e risco; IA generativa não participa da decisão.
- Cada funcionalidade demonstrada precisa de teste e evidência.

## 3. Visão lógica

```mermaid
flowchart TB
  U[Investor / Operator] --> FE[React Web Experience]
  FE --> API[FastAPI Application Boundary]
  API --> TI[Trust & Identity]
  API --> TX[Transaction Intelligence]
  API --> SA[Security Assurance]
  API --> IR[Incident Response]
  TI --> DB[(SQLite / PostgreSQL)]
  TX --> DB
  SA --> DB
  IR --> DB
  TI --> K[Ed25519 Signing / Verification Ports]
  TX --> EVM[Local Anvil Adapter]
  SA --> LAB[Authorized Isolated Lab]
  IR --> EVT[Internal Domain Events]
  EVT --> AUD[Audit Trail]
```

O diagrama é lógico. Não implica que todos os componentes já existam nem que sejam processos separados.

## 4. Estrutura interna de cada contexto

Cada contexto pode conter:

- `domain/`: entidades, value objects, invariantes, eventos e serviços de domínio puros.
- `application/`: casos de uso, comandos/consultas, DTOs e portas.
- `infrastructure/`: adaptadores de banco, criptografia, EVM e relógio.
- `presentation/`: routers HTTP e schemas externos.

Regra de dependência: `presentation → application → domain`; `infrastructure` implementa portas definidas para dentro. O domínio não importa FastAPI, SQLAlchemy, Web3.py ou componentes React.

## 5. Trust & Identity

### Registro

O registro é um documento versionado e canônico contendo, no mínimo:

- `schema_version`, `registry_id`, `sequence`, `issued_at`, `not_before`, `expires_at`;
- identificadores de canais e identidades sintéticas;
- tipo do canal (domínio, e-mail, telefone de teste, carteira ou outro identificador permitido);
- valor normalizado, status, validade individual e metadados mínimos;
- identificador da chave pública e algoritmo de assinatura.

O registro publicado é assinado com Ed25519. O payload assinado deve ter canonicalização estável e documentada. Não assinar JSON serializado de forma ambígua. O verificador valida assinatura, schema, validade, sequência anti-rollback, chave confiável e revogação.

### Estados externos de verificação

- `RECOGNIZED`: registro assinado, atual, válido e não revogado contém correspondência exata.
- `NOT_RECOGNIZED`: não há correspondência no registro consultado. Não afirmar fraude.
- `UNABLE_TO_CONFIRM`: assinatura inválida, registro expirado, chave desconhecida, sequência desatualizada, revogação inconsistente ou serviço necessário indisponível.

A API não deve colapsar estados de erro em `NOT_RECOGNIZED`. Retornar `reason_codes`, `registry_version`, `checked_at` e instrução segura. Não expor detalhes internos que ajudem enumeração.

### Normalização

Normalizar conforme tipo. Para domínios, converter IDN para ASCII/punycode, normalizar case e tratar porta/trailing dot com regras explícitas. Não remover caminhos, parâmetros ou subdomínios de forma que crie equivalência falsa. Comparar origem/host de acordo com a política definida; não usar substring. Para carteiras, validar checksum e chain ID. Para arquivos, calcular SHA-256 no cliente e validar no servidor quando houver upload.

### Revogação e frescor

Uma assinatura válida não impede replay de versão antiga. Verificadores devem manter a maior sequência confiável observada, validar `expires_at`, e consultar/receber estado de revogação com TTL limitado. O MVP pode usar refresh explícito e cache curto; nunca apresentar cache expirado como confirmação atual.

## 6. Transaction Intelligence

- Aceitar apenas redes configuradas e contratos de teste conhecidos no MVP.
- Validar chain ID, endereço, tamanho de calldata, selector e ABI.
- Decodificar apenas funções suportadas; caso contrário retornar `UNKNOWN_FUNCTION` sem adivinhar.
- Representar valores em unidades inteiras (wei/unidades mínimas); formatar usando `decimals()` validados.
- Diferenciar `balance`, `allowance`, `transfer`, `approve` e `setApprovalForAll`.
- Classificar risco com regras versionadas e justificativas rastreáveis.
- Uma permissão ilimitada não significa que os ativos já foram transferidos.
- Simulação de estado só ocorre em Anvil local, chain ID 31337, com contas e contratos sintéticos. O adaptador deve recusar RPC externo por allowlist de endpoint e chain ID.
- Se simulação falhar, mostrar `SIMULATION_UNAVAILABLE`; nunca inferir resultado.
- O registro de contratos reconhecidos é separado do registro de canais, mas pode compartilhar o mecanismo de assinatura e versionamento.

EVM é complementar. A raiz de confiança para o registro continua sendo assinatura Ed25519 e política de frescor; blockchain não substitui controle de acesso, aprovação ou gestão de chaves.

**Atualização de 2026-12-04 (ADR-0026, Blockchain Reader):** a consulta de transações publicadas informa também gás, taxas e o cabeçalho do bloco, conferidos contra a transação e o receipt. Só as redes de `EVM_RPC_ENABLED_CHAINS` leem (padrão Ethereum, Polygon e Base). São fatos exibidos; o risco continua só no RuleSet determinístico.

**Atualização de 2026-12-04 (ADR-0021):** na consulta de transações publicadas, uma ABI verificada no Sourcify v2 pode nomear os parâmetros como **decodificação auxiliar**, rotulada como fonte externa e desligada por padrão.
- **Validação:** rede, endereço, correspondência do runtime e hash do bytecode.
- **Proxies:** só EIP-1967 de implementação.
- **Catálogo:** o catálogo fechado e as regras de risco não mudam.

## 7. Security Assurance e laboratório

O laboratório fica fora da aplicação principal, em diretório e rede separados. O alvo deve ser o repositório oficial disponibilizado pela organização. O estado atual é `PENDING`.

Até confirmação, implementar apenas a documentação do processo, o harness de teste não ofensivo e a separação de infraestrutura. Não criar uma aplicação vulnerável substituta nem executar exploits contra outro alvo sem confirmar que a regra do desafio permite explicitamente essa alternativa.

Para cada achado autorizado, registrar: identificador, ativo de laboratório, pré-condições, reprodução local, impacto demonstrado, causa raiz, correção, teste de regressão e evidência antes/depois. Não usar scanner como única prova.

## 8. Incident Response

O playbook de 30 minutos deve ter ações, responsáveis, tempos-alvo e critérios de conclusão:

- 0–5 min: declarar incidente, designar comandante, abrir canal interno seguro e preservar evidências.
- 5–10 min: validar escopo, registrar identificadores, congelar alterações não essenciais.
- 10–20 min: revogar canal/chave/sessão afetada conforme autorização; publicar nova versão do registro; notificar responsáveis.
- 20–30 min: orientar usuários por canal independente, acompanhar impacto, registrar decisões e planejar recuperação.

É um roteiro de exercício, não uma promessa de resposta operacional real. Ações de revogação exigem RBAC, aprovação quando aplicável e trilha de auditoria.

## 9. Segurança transversal

- Autenticação administrativa com sessão segura; MFA quando viável.
- RBAC no servidor, nunca apenas na interface.
- Senhas com Argon2id se houver senha local; preferir provedor OIDC quando houver infraestrutura.
- Cookies `HttpOnly`, `Secure`, `SameSite` para sessão web; proteção CSRF se cookies autenticados forem usados.
- Rate limiting por identidade e IP, limites de payload, timeouts e validação de esquema.
- CORS restrito a origens explicitamente configuradas.
- Segredos fora do Git e dos logs; `.env.example` contém apenas placeholders.
- Logs estruturados com correlação; mascarar tokens, chaves, credenciais e PII.
- Auditoria append-only lógica; não alegar imutabilidade criptográfica se não houver encadeamento/verificação.
- Dependências fixadas, atualização controlada, análise de vulnerabilidades e CI bloqueando falhas críticas.
- Backups e restauração documentados se persistência for usada.

## 10. Persistência e infraestrutura

**MVP:** SQLite para reduzir operação e dependências. SQLAlchemy 2 + Alembic, transações explícitas e constraints. Não executar múltiplas instâncias concorrentes com SQLite em produção.

**Evolução:** PostgreSQL quando concorrência, deploy ou requisitos operacionais justificarem. Redis não é obrigatório; rate limit pode começar com mecanismo local claramente limitado a instância única. Não apresentar rate limiting local como proteção distribuída.

Docker Compose é ambiente de desenvolvimento. Anvil, backend, frontend e lab devem usar redes separadas; não expor RPC Anvil publicamente. O lab não deve compartilhar credenciais, volumes ou banco com a aplicação principal.

## 11. Frontend e experiência

- React + TypeScript `strict` + Vite.
- Design system com tokens semânticos; temas claro, escuro e alto contraste.
- Responsivo e acessível (teclado, foco visível, labels, contraste, mensagens não dependentes apenas de cor).
- Telas: `Check a channel`, `Analyze a transaction`, `Incident response`, `Security evidence`.
- Resultado principal em até 10 segundos no fluxo de verificação, com estado e justificativa visíveis.
- Lina aparece em educação contextual, onboarding e explicação de resultados; nunca como selo de segurança ou aprovação.
- A mascote deve manter proporções e paleta oficiais; atribuição conforme kit do evento.

## 12. IA

Não usar LLM para decidir autenticidade, risco, fraude ou segurança. O MVP não precisa de API paga nem de modelo local. Lina usa templates determinísticos selecionados por `reason_codes`. Se IA for adicionada futuramente, será apenas para resumir evidências já calculadas, com saída claramente identificada, sem acesso a segredos e sem capacidade de executar ações.

**Atualização de 2026-12-04 (ADR-0008, emenda aceita):** essa possibilidade foi implementada como resumo opcional da Lina.
- **Provedor:** Gemini API Free, experimental, desligado por padrão.
- **Entrada:** só códigos enumerados.
- **Entrega:** endpoint separado, chamado depois do resultado determinístico. Timeout de 2 s e prazo absoluto de 2,5 s.
- **Saída:** validada antes de exibir e rotulada como IA.
- **Falha:** mantém só a explicação determinística.
- **Escopo:** a IA continua fora de qualquer decisão, da análise de transações e da classificação de risco.

Detalhes em `docs/operations/lina-ai-summary.md`.

**Atualização de 2026-12-04 (ADR-0027, Fases 3 e 4):** o chat da Lina pode conversar pelo Gemini, com ativação própria (`LINA_CHAT_AI_ENABLED`) e desligado por padrão.
- **Memória:** histórico curto só em memória.
- **Privacidade:** dados pessoais detectados são removidos antes do envio.
- **Saída:** a resposta é validada e rotulada como IA.
- **Contexto das análises:** a conversa pode receber a projeção autorizada da última análise determinística feita na tela, referenciada por identificador opaco e presa à conversa.
- **Autoridade:** a Lina só explica. Estado, risco, motivos e evidências continuam vindo só do motor determinístico.

Detalhes em `docs/operations/lina-conversational.md`.

## 13. Observabilidade e qualidade

- `request_id`/correlation ID em chamadas e eventos.
- Métricas simples: latência, taxa de erro, estados de verificação, simulações concluídas/falhas, testes de regressão.
- Não coletar URLs privadas ou dados pessoais além do necessário; usar dados sintéticos na demo.
- Testes unitários de domínio, integração de adaptadores, API, frontend, E2E e testes de segurança no alvo autorizado.
- Cobertura é indicador, não substituto de assertividade. Testar falsos positivos e falsos negativos separadamente.

## 14. Critérios de pronto

Uma capacidade só pode ser marcada como concluída quando:

1. comportamento e estados de erro estão documentados;
2. testes relevantes passam;
3. validações de segurança estão incluídas;
4. logs não vazam segredos;
5. interface comunica limites e incerteza;
6. documentação e evidências correspondem ao código real;
7. não há dependência externa não declarada;
8. revisão manual confirma que a implementação segue o ADR aplicável.

## 15. Não objetivos do MVP

- microsserviços, Kubernetes, Kafka e service mesh;
- blockchain pública ou ativos reais;
- custódia de fundos, recomendação de investimento ou execução real de transações;
- análise de qualquer URL arbitrária por scraping;
- LLM como motor de decisão;
- integração com sistemas reais da Glina ou terceiros;
- alegação de certificação ou conformidade formal sem auditoria.
