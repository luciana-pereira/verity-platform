# ADR-0034: Comunicados oficiais assinados (`VERITY-ADVISORY-v1`)
- Status: **Proposed** (2026-12-07; revisado em 2026-12-07; estratégia de desenvolvimento individual em 2026-12-07). Só a Etapa 1 do §13 está implementada (2026-12-07): formato, esquema estrutural e vetores de teste no `trust-core`. Nenhum backend, signer, rota ou interface usa esse formato, e nenhuma outra etapa está implementada.
- Data: 2026-12-07
- Relacionados: ADR-0003, ADR-0010, ADR-0011, ADR-0012, ADR-0013 (e nota do Lote 7), ADR-0014, ADR-0015, ADR-0017, ADR-0018, ADR-0019, ADR-0025, regra `60-signer`, `docs/security/key-management.md`, `specs/incident-response/`, `specs/trust-verification/design.md` §6.3.

O ADR continua `Proposed` porque a governança da publicação institucional não está resolvida (§12). As decisões Q-ADV-2 a Q-ADV-5 foram tomadas pela responsável em 2026-12-07 e permitem implementar o mecanismo só em teste e homologação, com chaves sintéticas (§11 e §13).

## Contexto
A auditoria do módulo Incident Response (2026-12-07) mostrou:
- a página "Incidentes" é um console administrativo (`/api/v1/admin/incidents`), desligado em produção (404); não existe comunicado público;
- a única publicação assinada é o registro institucional: Ed25519 sobre JCS (RFC 8785) com prefixo de domínio, em `packages/trust-core` (`envelope.py`: `signing_input(prefix, payload)`, `REGISTRY_PREFIX = "VERITY-REGISTRY-v1"`, `AUDIT_CHECKPOINT_PREFIX = "VERITY-AUDIT-CHECKPOINT-v1"`; `ed25519.py`: `verify`), assinado no Offline Signer (`signer/src/verity_signer/profiles.py`: perfis `REGISTRY_PUBLICATION`, `REGISTRY_RENEWAL`, `AUDIT_CHECKPOINT`, `ROOT_CUSTODY`) e verificado no backend antes de servir (`trust/domain/validation.py`: validade máxima P-TR-01, tolerância P-TR-03, marca d'água por `registry_id` e `trust_epoch`);
- o registro é publicado por arquivo versionado (`deploy/registry/registry.json`, `anchors.json`), sem rota de escrita;
- a escrita administrativa depende do ADR-0011 (sessões, papéis; `Accepted`, não implementado, Q-SEC-1 a Q-SEC-4 abertas) ou da credencial provisória do ADR-0025 (`Proposed`, desligada em produção).

A instituição precisa publicar comunicados de incidente, campanha fraudulenta, indisponibilidade e alerta que o investidor consiga verificar sem confiar na API nem no console administrativo.

Fatos verificados na revisão (2026-12-07), que limitam o que este ADR pode prometer:
- **Raiz de confiança atual:** as âncoras do registro (`deploy/registry/anchors.json`) não são assinadas por nada. A confiança nelas vem do histórico do Git, da revisão do PR e da imagem publicada. `docs/security/key-management.md` (§3, §8 e §10) prevê a chave pública fixada no build do frontend, mas o frontend não fixa chave nem verifica assinatura: ele lê `/api/v1/registry/current` e confia na verificação do backend.
- **Marca d'água:** no ambiente publicado ela fica no PostgreSQL do Neon (D-DEPLOY-2). `deploy/entrypoint.sh` recusa iniciar sem `DATABASE_URL` PostgreSQL. Ela sobrevive a reinício e a novo deploy, mas não a uma recriação ou restauração antiga do banco.
- **Deploy:** `render.yaml` usa `autoDeployTrigger: commit`. O Render publica a cada commit no branch, sem esperar a CI. A CI não bloqueia o deploy hoje.
- **Pessoas:** o projeto é desenvolvido por uma única pessoa, sem segunda pessoa disponível para revisão independente (confirmado pela responsável em 2026-12-07). Não existe `.github/CODEOWNERS`.
- **Ambientes:** `APP_ENV` aceita só `local-dev`, `test` e `demo-public` (`verity/shared/config.py`). Não existe ambiente de produção institucional. O registro publicado (`registry_id` `verity-demo`) e suas entradas são sintéticos; nenhuma chave do projeto é institucional.
- **Tempo:** nenhum tempo de CI, deploy ou cerimônia de assinatura foi medido.

## Decisão proposta

### 1. Um documento assinado próprio, com o mecanismo criptográfico existente
- **Formato:** um feed assinado de comunicados, no mesmo envelope já usado pelo registro: `{"payload": {...}, "key_id": "ed25519:<32 hex>", "signature": "<base64url>"}`.
- **Bytes assinados:** `signing_input("VERITY-ADVISORY-v1", payload)` do `trust-core` (prefixo de domínio + JCS). O prefixo já é aceito pelo padrão de `envelope.py` (`VERITY-[A-Z]+(-[A-Z]+)*-v[1-9][0-9]*`): a implementação acrescenta só constantes de prefixo. Não há nova canonicalização, nem nova biblioteca, nem nova verificação Ed25519.
- **Separação de domínio:** o prefixo impede que uma assinatura de registro, checkpoint ou declaração de chave seja aceita como comunicado, e o contrário. Mesmo assim, a chave também é separada (item 2).

### 2. Chave, âncoras e autorização pela instituição
- **Chave de comunicados** distinta da chave do registro e da de auditoria (Q-ADV-4). Comprometimento de uma não afeta as outras; o ritmo de um comunicado não fica preso à cerimônia do registro.
- **Âncoras próprias:** `deploy/advisories/anchors.json`, com `registry_id`, `environment` (§11), `trust_epoch` (a **época de comunicados**, independente da época do registro), `keys[]` (`key_id`, `public_key`, `status` `ACTIVE`, `RETIRED` ou `REVOKED`) e `authorizations[]`. O `registry_id` precisa ser o mesmo das âncoras do registro. O arquivo de âncoras do registro não muda.
- **Autorização da chave pela instituição (Q-ADV-2):** o arquivo de âncoras de comunicados, sozinho, não é confiável. Cada chave de comunicados só vale se tiver em `authorizations[]` um envelope `VERITY-ADVISORY-KEY-AUTHORIZATION-v1` assinado por uma chave do **registro**. Payload: `schema_version` `"1"`, `registry_id`, `environment`, `key_id` (a chave do registro que assina), `registry_trust_epoch`, `advisory_trust_epoch`, `advisory_key_id`, `advisory_public_key`, `purpose` `"ADVISORY_SIGNING"`, `issued_at`, `not_before`. A autorização vale se:
  - o `key_id` do payload é igual ao `key_id` do envelope, como no registro (D-F2-2). Assim a chave do registro que autorizou fica dentro dos bytes assinados e não pode ser trocada no envelope;
  - essa chave está nas âncoras do registro com status `ACTIVE` ou `RETIRED`, a assinatura verifica com ela e a `registry_trust_epoch` é a época atual do registro (chave `REVOKED` ou época anterior invalida a autorização);
  - `advisory_key_id`, `advisory_public_key`, `advisory_trust_epoch` e `environment` coincidem com a chave, a época e o ambiente das âncoras de comunicados;
  - `advisory_key_id` é diferente do `key_id` da chave do registro que assina. É a exigência de chave de comunicados distinta da chave do registro (primeiro item desta seção), aplicada já no esquema: a chave do registro autorizando a si mesma como chave de comunicados é recusada como `ADVISORY_SCHEMA_INVALID`.
- **Sem dependência circular:** a cadeia é âncoras do registro → autorização → chave de comunicados → feed. O registro nunca cita comunicados. A verificação do feed usa as **âncoras** do registro, não o **documento** do registro: um registro expirado não invalida o feed; só deixa os canais citados como "não confirmados" (item 4, passo 8). O schema v1 do registro e seus vetores não mudam.
- **O que a autorização prova e o que não prova:** prova que quem custodia a chave do registro autorizou a chave de comunicados, e reduz duas raízes de confiança a uma (as âncoras do registro). Não protege contra quem controla ao mesmo tempo o repositório e a chave do registro, nem substitui a distribuição independente das âncoras do registro, que continua pendente (fixação no frontend, `key-management.md` §3). Com uma única pessoa, essa pessoa controla as duas coisas (§8).
- **Quem assina a autorização:** é alteração de confiança (ADR-0014, item 2). Fica no escopo do perfil `ROOT_CUSTODY` (sem modo automático), com o novo prefixo. Hoje `ROOT_CUSTODY` não tem comando; a implementação acrescenta só o comando deste prefixo, sem mudar os prefixos e o modo já definidos para o perfil. A credencial automática do `REGISTRY_RENEWAL` não pode assinar autorizações, porque o perfil recusa o modo automático.
- **Perfil do feed:** `ADVISORY_PUBLICATION`, perfil novo, que só assina `VERITY-ADVISORY-v1`, nunca sem confirmação humana (`unattended_allowed = false`). Antes de tocar na chave, o signer recusa uma chave de comunicados que esteja nas âncoras do registro ou que seja a chave de auditoria (extensão do SoD-05), e recusa `environment = "PRODUCTION"` enquanto a publicação institucional estiver bloqueada (§12). Os perfis existentes não mudam. `ADVISORY_RENEWAL` fica fora da v1 (Q-ADV-3).
- **Rotação planejada:** nova chave, nova autorização, novo feed assinado pela chave nova no mesmo PR; a anterior fica `RETIRED`. O passo 2 da verificação só aceita feed de chave `ACTIVE`, então não há período em que um feed da chave antiga continue válido. A época de comunicados não muda.
- **Comprometimento da chave de comunicados:** chave `REVOKED`, `trust_epoch` de comunicados + 1, nova chave gerada em estação limpa, nova autorização, novo feed com `sequence` recomeçando na época nova (como `specs/trust-verification/design.md` §6.3). Até o novo feed ser publicado, a verificação responde `UNABLE_TO_CONFIRM` (falha segura). Nesse intervalo a instituição não tem comunicado assinado e orienta por outros canais. A via emergencial do ADR-0014 só revoga; ela não publica feed nem ativa chave.
- **Comprometimento da chave do registro:** a época do registro sobe e todas as autorizações de comunicados ficam inválidas, porque o atacante poderia ter autorizado uma chave própria. O feed volta a valer quando a nova chave do registro assinar nova autorização para a mesma chave de comunicados, que não foi comprometida. Esse é o custo de não aceitar autorização de época anterior.

### 3. Conteúdo do payload (schema v1)
Campos obrigatórios do feed:

| Campo | Regra |
|---|---|
| `schema_version` | `"1"` |
| `registry_id` | igual ao das âncoras de comunicados e das âncoras do registro |
| `environment` | `TEST`, `HOMOLOGATION` ou `PRODUCTION` (§11); igual ao das âncoras e da autorização |
| `trust_epoch` | época de comunicados; igual à das âncoras de comunicados |
| `sequence` | inteiro ≥ 1, estritamente crescente por (`registry_id`, `environment`, `trust_epoch`); recomeça em 1 numa época nova |
| `previous_document_hash` | hash do feed anterior da mesma época (vazio só na primeira sequência da época), como no registro |
| `issued_at`, `not_before`, `expires_at` | RFC 3339 UTC; validade máxima `P-ADV-01` = 72 h (Q-ADV-3) |
| `key_id` | chave `ACTIVE` e autorizada das âncoras de comunicados |
| `advisories[]` | até `P-ADV-02` = 50 itens (Q-ADV-3); pode ser vazio |

Cada item de `advisories[]`:

| Campo | Regra |
|---|---|
| `advisory_id` | identificador estável (`[A-Za-z0-9][A-Za-z0-9._-]{0,63}`), único no feed |
| `revision` | inteiro ≥ 1; cresce a cada atualização do mesmo `advisory_id` |
| `status` | `ACTIVE`, `CONTAINED` ou `CLOSED` |
| `category` | `INCIDENT`, `FRAUD_CAMPAIGN`, `SERVICE_UNAVAILABILITY` ou `SECURITY_ALERT` |
| `severity` | `LOW`, `MEDIUM`, `HIGH` ou `CRITICAL` (vocabulário D-IR-4) |
| `published_at`, `updated_at` | RFC 3339 UTC; `updated_at` ≥ `published_at` |
| `title` | texto simples, até 160 caracteres |
| `summary` | texto simples e factual, até 2.000 caracteres |
| `investor_guidance[]` | até 10 itens de texto simples, até 300 caracteres cada |
| `official_channel_refs[]` | `entry_id` de entradas do registro institucional (nunca URL livre) |
| `incident_ref` | opcional; referência pública escolhida pela equipe, nunca o UUID interno |
| `history[]` | revisões anteriores do mesmo comunicado: `revision`, `updated_at`, `status`, `note` (até 300 caracteres) |

Regras: esquema fechado (campo desconhecido recusa o feed inteiro); texto sem HTML e exibido só como texto; nenhuma URL fora das referências ao registro; nenhum dado pessoal.

### 4. Verificação antes de exibir (backend, somente leitura)
O backend carrega os arquivos publicados e só serve o feed se tudo passar; senão, responde `UNABLE_TO_CONFIRM` com o motivo e não mostra comunicado nenhum:
1. JSON estrito (chave duplicada recusa), esquema v1 fechado, para o feed e para as âncoras;
2. âncoras: `registry_id` das âncoras de comunicados igual ao das âncoras do registro; `key_id` do feed `ACTIVE` nas âncoras de comunicados, com autorização válida (item 2); chave listada como sintética recusada quando o ambiente esperado é `PRODUCTION` (`ADVISORY_SYNTHETIC_KEY`, §11);
3. assinatura Ed25519 sobre `signing_input("VERITY-ADVISORY-v1", payload)`;
4. `registry_id`, `trust_epoch` e `environment` do payload iguais aos das âncoras de comunicados; `environment` aceito pelo `APP_ENV` do backend (§11), senão `ADVISORY_ENVIRONMENT_MISMATCH`;
5. janela `not_before` a `expires_at` vigente, com a tolerância de relógio do registro (P-TR-03) e validade máxima P-ADV-01;
6. marca d'água por (`registry_id`, `environment`, `trust_epoch`): `sequence` menor que a maior aceita recusa (`ADVISORY_ROLLBACK`); mesma `sequence` com hash diferente recusa (`ADVISORY_EQUIVOCATION`); `sequence` igual à aceita + 1 com `previous_document_hash` diferente do hash aceito recusa (`ADVISORY_CHAIN_BROKEN`); salto de sequência é aceito, porque o deploy publica só o último commit;
7. `revision` de um `advisory_id` nunca menor que a do último feed aceito;
8. cada `official_channel_refs[]` é resolvido no documento vigente do registro: entrada `ACTIVE` aparece como canal oficial; ausente, revogada ou registro indisponível aparece como "canal não confirmado" (`UNABLE_TO_CONFIRM`), nunca como oficial.

Os passos 1 a 7 não dependem do documento do registro, só das âncoras.

Rotas públicas novas, só `GET`, sem autenticação, `Cache-Control: no-store`: `/api/v1/advisories/current` (feed verificado, no formato do envelope) e `/api/v1/advisories/trust-anchors` (âncoras de comunicados com as autorizações). Sem rota de escrita. A resposta inclui `environment`.

### 5. Proteção contra regressão
- **Reinício e novo deploy:** a marca d'água fica numa tabela própria de Trust no PostgreSQL e sobrevive. Um deploy que traga feed mais antigo que o aceito (inclusive o rollback de versão do Render) faz o backend responder `UNABLE_TO_CONFIRM` até um feed novo ser publicado. Isso é intencional e precisa constar no procedimento de operação.
- **Banco recriado ou restaurado de backup antigo:** a marca d'água volta ou some, e o backend aceita o feed presente na imagem. Para servir um feed antigo nessa situação, seria preciso ao mesmo tempo perder a marca d'água e publicar uma imagem com feed antigo. O feed antigo ainda precisa estar dentro do `expires_at` (no máximo 72 h). O procedimento de restauração passa a comparar a marca d'água restaurada com a `sequence` do feed no `master` e registrar a diferença. O backend continua sem rota para escrever a marca d'água.
- **Mesma sequência, feeds diferentes:** mesma época → `ADVISORY_EQUIVOCATION` para quem viu o primeiro; épocas diferentes → espaços de sequência distintos, e um feed de época anterior falha no passo 4 e, depois de comprometimento, também no passo 2 (chave `REVOKED`); `registry_id` ou `environment` diferente → falha nos passos 2 ou 4.
- **Histórico público:** todo feed publicado precisa estar no histórico do `master`. A CI recusa um PR cujo feed não continue a cadeia do feed do `master` (`sequence` maior, `previous_document_hash` igual ao hash do feed do `master` na mesma época). Um feed servido que não está no histórico do `master` é suspeito por definição.
- **Clientes independentes:** um verificador sem estado só prova assinatura, autorização e vigência; ele não distingue o feed atual de um anterior ainda vigente. Por isso o script de verificação (com o `trust-core`, sem rede e sem a API) refaz os passos 1 a 7 e aceita `--state ARQUIVO`, onde guarda ambiente, época, `sequence` e hash do último feed aceito e recusa regressão e equivocação como o backend. Também mostra `environment`, `issued_at` e a idade do feed. Para detectar versão antiga sem estado prévio, o investidor compara o hash do feed da API com o do `master`. A interface pública não faz verificação própria nesta versão; ela confia no backend.

### 6. Fluxo de publicação (sem API administrativa)
1. Incidente interno registrado no Incident Response (console local ou, no futuro, autenticado). Nada é publicado.
2. Triagem e confirmação pela equipe, registradas na timeline do incidente.
3. Quem prepara escreve o payload sem assinatura (`deploy/advisories/advisories.payload.json`), com `sequence`, `previous_document_hash`, `revision` e `history[]` atualizados, e abre o PR.
4. Revisão do PR. Em `PRODUCTION`, por outra pessoa, obrigatória (Q-ADV-5). Em `HOMOLOGATION`, a v1 aceita o merge pela própria autora, registrado como **sem revisão independente** (§12).
5. O custodiante de comunicados assina no Offline Signer, perfil `ADVISORY_PUBLICATION`, na estação dele, depois de ler o resumo legível. O envelope entra no mesmo PR.
6. A CI verifica: o payload do envelope é idêntico em JCS ao payload revisado; assinatura, autorização, ambiente e cadeia contra as âncoras e o feed do `master`. Assim a aprovação vale para o conteúdo exato (regra do ADR-0014), sem nova revisão só pelo commit da assinatura.
7. Merge e publicação pelo deploy; o backend verifica antes de servir (item 4).
8. Conferência pública: `curl` em `/api/v1/advisories/current` e script de verificação.

Uma consulta de link, domínio, carteira, mensagem ou transação **nunca** gera comunicado: os contextos de verificação não conhecem o feed, e o feed só nasce de um arquivo assinado e revisado.

### 7. Prazo de resposta
A meta de 30 minutos é **meta não comprovada**. Ela continua assim até o fluxo completo ser medido em exercício (critério B-6). O roteiro de 30 minutos (`blueprint.md` §8) é um roteiro de exercício, não promessa operacional. A orientação ao usuário por canal independente está na fase de 20 a 30 minutos. Etapas no caminho crítico, todas sem medição:

| Etapa | Depende de | Medido |
|---|---|---|
| Declarar o incidente e confirmar o fato | equipe | não |
| Redigir título, resumo e orientações | equipe | não |
| Preparar o payload (`sequence`, hash anterior, `revision`, `history[]`) | ferramenta de preparo, ainda inexistente; à mão é sujeito a erro | não |
| Abrir o PR | quem prepara | não |
| Revisão e aprovação | segunda pessoa, **inexistente hoje** | não |
| Levar o payload à estação do custodiante, ler o resumo, digitar a senha, assinar, devolver o envelope | custodiante presente | não |
| CI do PR (jobs `secrets`, `backend`, `signer`, `frontend`, `image`, `evm-simulator`) | GitHub Actions | não |
| Merge | quem aprova | não |
| Build da imagem Docker, migrations e health check no Render (plano gratuito) | Render | não |
| Leitura pelo backend (cache do feed, se houver) e conferência pública | backend | não |

Consequências:
- Uma medição feita em homologação, com uma pessoa e sem revisão independente, mede só as etapas técnicas (preparo, assinatura, CI, deploy). Ela não comprova a meta, porque falta a etapa de revisão.
- Com `autoDeployTrigger: commit`, o deploy não espera a CI. Mudar para `checksPass` faz a CI bloquear o deploy, mas soma a CI ao caminho crítico. A decisão fica para o desbloqueio (§12, B-4).
- O ADR-0014 não permite publicação por aprovação única na emergência. Um comunicado urgente continua exigindo revisão e assinatura.

### 8. Custódia e revisão
- **Três chaves, três finalidades:** registro (`KEY_CUSTODIAN`), auditoria (`AUDIT_CUSTODIAN`, Q-KM-1 e Q-SEC-5) e comunicados (custodiante de comunicados). O signer garante que as **chaves** são distintas (item 2). Ele não conhece pessoas e não garante que os **custodiantes** são distintos: isso é organizacional e só será validado no backend com o ADR-0011.
- **Custódia individual (Q-ADV-4):** hoje a mesma pessoa custodia as três chaves sintéticas. A separação de chaves limita o efeito técnico de um vazamento ou de um erro de perfil. Ela não separa pessoas: uma única pessoa pode, sozinha, autorizar uma chave e publicar um feed. Isso é uma limitação declarada da fase de desenvolvimento, não um controle, e impede a publicação institucional (§12).
- **Revisão independente (Q-ADV-5):** é obrigatória para publicação institucional real. O GitHub não deixa o autor aprovar o próprio PR. Com um único mantenedor, a revisão obrigatória no `master` impede o merge ou é contornada pela permissão de administrador, o que anula o controle. Por isso a v1 não chama de "revisão" nem de "aprovação" o merge feito pela própria autora.
- **Alteração de confiança:** âncoras de comunicados e autorização de chave caem no item 2 do ADR-0014, que exige duas pessoas sem exceção. Em homologação, com chaves sintéticas, elas são feitas por uma pessoa e registradas como sem aprovação dupla. Em produção, só com duas pessoas.
- **Proibido simular segunda aprovação:** segunda conta do GitHub da mesma pessoa; bot, aplicativo ou workflow que aprove PR; contorno de administrador registrado como revisão; campo `approved_by` ou equivalente preenchido com a mesma identidade de quem preparou; qualquer texto ou indicador que apresente o fluxo individual como aprovação dupla. A v1 não registra aprovador para comunicados.
- **Configuração necessária quando houver segunda pessoa:** proteção do `master` com uma revisão obrigatória, descarte de aprovação antiga após novo commit (compatível com o passo 6 do fluxo, porque a CI compara o payload), sem contorno para administradores, e `CODEOWNERS` para `deploy/advisories/` e `deploy/registry/`.

### 9. Segurança administrativa
- **Não depende do ADR-0011 nem do ADR-0025** na primeira versão: não existe rota de escrita; a publicação é o arquivo assinado revisado em PR, como o registro.
- O ADR-0025 **não** é aceito por este ADR como solução de publicação. Ele continua `Proposed` e desligado. Uma rota administrativa de comunicados só pode existir depois do ADR-0011 (sessões, papéis, MFA, aprovação dupla registrada), e mesmo assim ela só prepara o pedido de assinatura: a chave continua no Offline Signer (ADR-0013). A API administrativa de incidentes continua desligada em `demo-public`.
- **Auditoria:** sem rota de escrita, a publicação não passa pela auditoria do backend (ADR-0012). A trilha é o PR (quem preparou, horários, hash) e o registro local do signer. A rejeição de feed (rollback, equivocação, cadeia quebrada, ambiente divergente) é registrada pelo backend como sinal de segurança, como no registro.

### 10. Contexto dono e persistência
- **Dono:** Trust & Identity. Ele já tem as âncoras, a verificação, a marca d'água, as rotas públicas somente leitura e as entradas do registro que os comunicados referenciam. Incident Response continua dono do incidente interno; o feed só cita `incident_ref` público.
- **Persistência da v1:** só a marca d'água do feed (maior `sequence` aceita e hash, por `registry_id`, ambiente e época de comunicados), numa tabela própria de Trust criada por migration nova na implementação. A tabela `trust_watermarks` do registro não é reaproveitada para não misturar finalidades.
- **Não obrigatórios para a v1:** migrations `0005` e `0007`, despachante da outbox, projeção de incidentes em Trust, autor e responsável por registro, tempos do protocolo de 30 minutos. Ficam para etapas posteriores.
- **`demo-public`:** compatível; só leitura de arquivo e `GET`.

### 11. Separação dos ambientes
O campo `environment` é assinado no feed, nas âncoras e na autorização. Trocar o rótulo exige nova assinatura, e um feed de um ambiente falha no passo 4 em outro.

| Ambiente | `APP_ENV` | `environment` aceito | Chaves | Onde ficam as âncoras | Publicação |
|---|---|---|---|---|---|
| Desenvolvimento local | `local-dev` | `TEST`, `HOMOLOGATION` | sintéticas, geradas na estação local | arquivos locais, fora do Git ou em `deploy/advisories/` de homologação | nenhuma |
| Testes automatizados | `test` | `TEST` | sintéticas de semente fixa e pública, só nos vetores | `packages/trust-core/test-vectors/advisory/v1/` | nenhuma |
| Homologação com chaves sintéticas | `demo-public` (Render atual) | `HOMOLOGATION` | sintéticas, autorizadas pela chave de demonstração `verity-demo` | `deploy/advisories/` | feed sintético, com aviso visível de que não é comunicado institucional |
| Produção institucional | **não existe** | `PRODUCTION` | institucionais, ainda inexistentes | a definir no desbloqueio | **bloqueada** (§12) |

Regras:
- **Nenhuma chave sintética é aceita como institucional.** Toda chave de comunicados de teste ou homologação entra numa lista pública de chaves sintéticas (`key_id`), versionada com os vetores. O verificador recusa qualquer chave dessa lista quando o ambiente esperado é `PRODUCTION` (`ADVISORY_SYNTHETIC_KEY`), e a CI recusa âncoras `PRODUCTION` que contenham chave da lista.
- **Produção bloqueada no código da v1:** nenhum `APP_ENV` aceita `environment = PRODUCTION`, e o perfil `ADVISORY_PUBLICATION` se recusa a assinar esse valor. Um teste fixa as duas regras. Desbloquear exige mudança de código revisada por outra pessoa e aceite deste ADR, o que deixa rastro no Git. Com uma só pessoa, isso não impede tecnicamente a mudança. A regra torna a mudança explícita e auditável, sem prometer mais do que isso.
- **`registry_id`:** a produção institucional usará `registry_id` próprio, diferente de `verity-demo`.
- **Interface:** em `HOMOLOGATION`, todo comunicado aparece com o aviso "Comunicado sintético de homologação. Não é um comunicado institucional." Em `TEST`, só nos testes.

### 12. Desenvolvimento individual: limites e bloqueios
**Limitações declaradas da fase atual:**
- uma pessoa prepara, assina, autoriza chaves e faz o merge; não existe revisão independente nem aprovação dupla;
- a mesma pessoa custodia a chave do registro de demonstração, a de auditoria e a de comunicados;
- os registros dessa fase (PR, signer) mostram uma única identidade e são descritos como "sem revisão independente".

**A publicação institucional real fica bloqueada até haver, com evidência registrada:**

| ID | Requisito | Evidência exigida |
|---|---|---|
| B-1 | Custódia e governança formalmente definidas | custodiantes nomeados para registro, auditoria e comunicados, pessoas distintas ou acúmulo aceito por escrito pela governança; notas no ADR-0013, ADR-0014 e `key-management.md` |
| B-2 | Revisão independente | segunda pessoa com acesso de revisão; proteção do `master` e `CODEOWNERS` configurados (§8); um PR de exercício aprovado por ela |
| B-3 | Chave institucional de produção autorizada | cerimônia registrada da chave institucional do registro e da de comunicados, com `registry_id` institucional, autorização com aprovação dupla, nenhuma chave da lista sintética |
| B-4 | CI e fluxo de publicação validados | CI bloqueando o deploy (`checksPass` ou equivalente decidido), verificação de ambiente, autorização e cadeia na CI, e um ciclo completo executado em homologação |
| B-5 | Recuperação e revogação testadas | exercício de comprometimento da chave de comunicados (revogação, época + 1, nova autorização, novo feed) e de restauração do banco com comparação da marca d'água, com resultado registrado |
| B-6 | Prazo medido | horários de cada etapa do §7 num exercício com revisão independente, antes de citar qualquer prazo |

Até lá, a v1 não cria valor `APP_ENV` de produção, nem âncoras `PRODUCTION`, nem chave institucional.

### 13. Escopo permitido para implementação
Permitido com o ADR em `Proposed`, só em `TEST` e `HOMOLOGATION`, com chaves sintéticas. Cada etapa exige aprovação própria antes de começar, segue o ciclo de trabalho do projeto e só é dada como implementada com testes executados.

| Etapa | Entrega | Testes mínimos | Situação |
|---|---|---|---|
| 1. Envelope `VERITY-ADVISORY-v1` | constantes `ADVISORY_PREFIX` e `ADVISORY_KEY_AUTHORIZATION_PREFIX` no `trust-core`; validação de esquema do feed, das âncoras e da autorização; vetores em `packages/trust-core/test-vectors/advisory/v1/` e lista de chaves sintéticas | vetores válidos e inválidos (§ Estratégia de testes); vetores do registro inalterados | **Implementada em 2026-12-07.** `trust_core.advisory`, vetores e gerador restrito às chaves da RFC 8032 §7.1 (`scripts/generate-advisory-vectors.py`). Evidência: testes do `trust-core` e assinaturas conferidas também com OpenSSL (`test-vectors/advisory/v1/SOURCES.md`). Só formato: nenhum consumidor; a recusa de `PRODUCTION`, a validade, a marca d'água e a semântica da autorização são das etapas seguintes. Suíte completa do backend ainda não executada até o fim |
| 2. Perfil `ADVISORY_PUBLICATION` em teste | perfil novo no signer, sem modo automático, recusando outros prefixos, chave do registro ou de auditoria e `PRODUCTION`; perfis existentes sem mudança | recusa antes de tocar na chave; tabela de perfis existentes idêntica | Não iniciada |
| 3. Autorização de chaves | comando do prefixo de autorização no escopo de `ROOT_CUSTODY`, sem modo automático; verificação da autorização no `trust-core` | autorização ausente, de chave fora das âncoras, `REVOKED`, de época anterior, `RETIRED` na época atual, ambiente divergente | Não iniciada |
| 4. Verificação Ed25519 e JCS | passos 1 a 5 e 7 do item 4 em Trust e no script independente | assinatura e payload adulterados, prefixo trocado, expirado, `not_before` futuro, validade acima de 72 h, ambiente divergente | Não iniciada |
| 5. Marca d'água e rollback | tabela própria de Trust por migration nova (escrita e revisada nesta etapa, aplicada só em teste e homologação); passo 6; `--state` no script | regressão, equivocação, cadeia quebrada, salto aceito, reinício, banco recriado | Não iniciada |
| 6. Endpoint público somente leitura | `GET /api/v1/advisories/current` e `/api/v1/advisories/trust-anchors` | escrita responde 405; feed inválido vira `UNABLE_TO_CONFIRM`; nenhum dado interno na resposta; `environment` presente | Não iniciada |
| 7. Interface pública de incidentes | página pública de comunicados lendo só a rota pública, com o aviso de homologação; o console administrativo continua desligado | ativo, contido, encerrado, vazio, inválido, canal não confirmado, aviso de homologação sempre visível, texto sem HTML | Não iniciada |
| 8. Testes automatizados | vetores executados pelo backend, signer e script; job de CI para `deploy/advisories/` | assinatura, expiração, adulteração, sequência, ambiente e chave sintética em produção | Não iniciada |

Fora do escopo permitido: chave ou âncoras `PRODUCTION`, `APP_ENV` de produção, endpoint administrativo de comunicados, ADR-0025 ligado, alteração dos perfis existentes, `ADVISORY_RENEWAL`, qualquer mecanismo que simule segunda aprovação.

## Alternativas avaliadas
| Alternativa | A favor | Contra | Decisão |
|---|---|---|---|
| Comunicados dentro do payload do registro | Uma cerimônia, uma chave | Muda o schema v1 do registro (vetores publicados não podem mudar; exigiria v2); comunicado urgente fica preso à validade de 24 h do registro; mistura finalidades | Rejeitada |
| Mesma chave do registro com prefixo novo | Uma chave a custodiar | Comprometimento ou uso indevido atinge o registro; o perfil passaria a aceitar dois prefixos com o mesmo segredo | Rejeitada |
| Chave e âncoras próprias, mesmo envelope e `trust-core` | Isolamento de chave e finalidade sem duplicar criptografia | Mais uma chave a custodiar e mais um arquivo de âncoras | **Escolhida** |
| Âncoras de comunicados confiáveis só pelo Git | Nenhuma cerimônia extra | Segunda raiz de confiança; o cliente não consegue provar que a instituição autorizou a chave | Rejeitada (Q-ADV-2) |
| Chave de comunicados como entrada do registro | Reaproveita a publicação do registro | Exige tipo de canal novo no schema v1; liga o feed à validade de 24 h do documento do registro | Rejeitada |
| Autorização assinada pela chave do registro, fora do registro | Uma raiz (âncoras do registro); sem mudar o schema do registro; sem ciclo | Um prefixo e um comando a mais em `ROOT_CUSTODY`; nova autorização após comprometimento da chave do registro | **Escolhida** (Q-ADV-2) |
| Um envelope por comunicado | Cada comunicado verificável sozinho | Sem sequência global: servir um conjunto antigo ou omitir um comunicado não é detectável | Rejeitada para a v1 |
| Feed único assinado, com sequência e cadeia | Anti-regressão e anti-omissão pela marca d'água; reaproveita a lógica do registro | Atualizar um comunicado republica o feed | **Escolhida** |
| Validade maior que 72 h ou `ADVISORY_RENEWAL` na v1 | Menos reassinaturas manuais | Janela maior de regressão após perda da marca d'água, ou mais uma credencial automática | Rejeitada (Q-ADV-3) |
| Aprovação única aceita para publicação institucional, com nota no ADR-0014 | Destrava a publicação real com uma pessoa | Contradiz o ADR-0014; o comunicado oficial passaria a depender de uma só pessoa | Rejeitada (Q-ADV-5) |
| Segunda aprovação simulada (segunda conta, bot, contorno registrado como revisão) | Nenhum | Cria evidência falsa de controle | Proibida |
| Ambiente só por configuração do backend, sem campo assinado | Simples | Um feed de homologação poderia ser servido como institucional trocando a configuração | Rejeitada |
| Publicação por rota administrativa (ADR-0025) | Rápida | Sem sessões, papéis nem MFA; segredo compartilhado; a assinatura continuaria fora do backend | Rejeitada para a v1 |
| Publicação por arquivo assinado em PR | Revisão no PR, histórico no Git, nenhuma rota de escrita | Depende de segunda pessoa e do tempo de CI e deploy, ambos não confirmados | **Escolhida** |
| Comunicado gerado a partir de verificação individual | Nenhum | Falso positivo vira comunicado oficial; viola a separação de domínios | Rejeitada |

## Impacto em ADRs e documentos existentes
Nenhum deles é alterado enquanto este ADR estiver `Proposed`, salvo as notas que cada etapa do §13 exigir, com aprovação própria. Na aceitação:
- **ADR-0010:** sem mudança de algoritmo; registrar os prefixos `VERITY-ADVISORY-v1` e `VERITY-ADVISORY-KEY-AUTHORIZATION-v1`.
- **ADR-0013 e regra `60-signer`:** nota com o perfil `ADVISORY_PUBLICATION`, o novo prefixo no escopo de `ROOT_CUSTODY` (só esse comando), a recusa de chave do registro ou de auditoria e a recusa de `PRODUCTION` enquanto bloqueado.
- **ADR-0014:** nota dizendo que a publicação de feed de comunicados exige aprovação dupla, e que as âncoras e a autorização da chave de comunicados são alteração de confiança. Sem exceção para desenvolvimento individual em produção. A via emergencial continua só revogando.
- **ADR-0012:** a trilha de publicação de comunicados é o PR e o registro do signer enquanto não houver rota de escrita.
- **ADR-0018 / D-DEPLOY-1:** o ambiente publicado é homologação com chaves sintéticas; rollback de versão no Render deixa os comunicados em `UNABLE_TO_CONFIRM` até um feed novo; `commit` ou `checksPass` decidido em B-4.
- **ADR-0011 e ADR-0025:** sem mudança.
- **`docs/security/key-management.md`:** seção nova para a chave de comunicados (geração, rotação, comprometimento, época própria, lista sintética). Registrar a divergência já existente: o frontend não fixa a chave do registro, ao contrário do que dizem §3, §8 e §10.
- **Incident Response (`blueprint.md` §8 e roteiro de 30 minutos):** a meta continua não comprovada; a fase de 20 a 30 minutos só pode citar o comunicado assinado depois de B-6.

## Decisões
Tomadas pela responsável em 2026-12-07:
- **Q-ADV-2:** autorização `VERITY-ADVISORY-KEY-AUTHORIZATION-v1` assinada pela chave do registro, no escopo de `ROOT_CUSTODY`, sem modo automático (§2).
- **Q-ADV-3:** P-ADV-01 = 72 h, com reassinatura manual; sem `ADVISORY_RENEWAL` na v1; P-ADV-02 = 50 itens. Feed expirado vira `UNABLE_TO_CONFIRM`.
- **Q-ADV-4:** chave de comunicados independente das chaves do registro e de auditoria; a custódia individual é limitação declarada, não controle (§8, §12).
- **Q-ADV-5:** revisão independente obrigatória para publicação institucional real; sem exceção por aprovação única e sem segunda aprovação simulada (§8).

Em aberto:
- **Q-ADV-1:** aceitar este ADR. Depende de B-1 a B-6 (§12) para a publicação institucional. A implementação do §13 não depende do aceite.

## Fora da v1
ADR-0011, `ADVISORY_RENEWAL`, rota administrativa, integração com a outbox, notificação ativa ao investidor, verificação de assinatura no frontend, ambiente `PRODUCTION`, ferramenta de preparo do payload (recomendada antes do exercício de tempo).

## Fluxo de dados
```
Equipe ──(incidente interno)──► Incident Response (timeline, auditoria)       [nada público]
Custodiante do registro ──(ROOT_CUSTODY, autorização de chave)──► deploy/advisories/anchors.json (PR)
Equipe ──(payload, PR)──► revisão (independente só quando houver segunda pessoa)
Custodiante de comunicados ──(Offline Signer, ADVISORY_PUBLICATION)──► envelope assinado no PR
CI ──(trust-core: JCS + Ed25519 + autorização + ambiente + cadeia contra o master)──► merge ──► deploy
Backend/Trust ──(lê arquivos, verifica 1–8, marca d'água)──► GET /api/v1/advisories/current
Investidor ──(interface pública, ou script com trust-core + âncoras + --state)──► verificação independente
```

## Modelo conceitual
- **AdvisoryFeed** (documento assinado): `registry_id`, `environment`, `trust_epoch` (de comunicados), `sequence`, `previous_document_hash`, janela de validade, `key_id`, `advisories[]`.
- **Advisory** (item): `advisory_id`, `revision`, `status`, `category`, `severity`, datas, `title`, `summary`, `investor_guidance[]`, `official_channel_refs[]` → **RegistryEntry** (Trust), `incident_ref` (texto público), `history[]`.
- **AdvisoryAnchors**: ambiente, época de comunicados, chaves (`ACTIVE`, `RETIRED`, `REVOKED`) e **AdvisoryKeyAuthorization** (envelope assinado por chave do registro).
- **AdvisoryWatermark** (Trust): maior `sequence` aceita e hash, por (`registry_id`, ambiente, época de comunicados).
- **Incident** (Incident Response): independente; sem chave estrangeira para o feed.

## Estratégia de testes
- **Vetores compartilhados** em `packages/trust-core/test-vectors/advisory/v1/`, executados pelo backend, pelo signer e pelo script: válido; assinatura adulterada; payload adulterado; chave de registro assinando feed; prefixo `VERITY-REGISTRY-v1` com payload de comunicado; `key_id` desconhecido, `RETIRED` e `REVOKED`; campo desconhecido; chave JSON duplicada; validade acima de 72 h; expirado; `not_before` futuro; sequência regressiva; mesma sequência com hash diferente; cadeia quebrada em sequência + 1; `revision` regressiva; `registry_id` divergente; `trust_epoch` divergente das âncoras; `environment` divergente entre feed, âncoras e autorização; `PRODUCTION` recusado em todo `APP_ENV`; chave da lista sintética com ambiente esperado `PRODUCTION`. Autorização: ausente; `key_id` do payload diferente do `key_id` do envelope; assinada por chave fora das âncoras do registro, `REVOKED` ou de época anterior; `RETIRED` na época atual (aceita); `key_id`, chave pública, época ou ambiente divergente; prefixo trocado. Vetor publicado nunca muda.
- **Signer:** `ADVISORY_PUBLICATION` assina só o prefixo do feed e recusa os outros antes de tocar na chave; recusa chave presente nas âncoras do registro ou de auditoria; recusa `PRODUCTION`; o comando de autorização recusa o modo automático; perfis existentes inalterados.
- **Backend:** verificação 1–8; feed válido com documento do registro expirado (comunicados exibidos, canais "não confirmados"); feed mais antigo após marca d'água maior (rollback de deploy); canal referenciado ativo, revogado e ausente; feed indisponível ou inválido (`UNABLE_TO_CONFIRM`, nenhum comunicado exibido); rotas só `GET` (escrita responde 405); ausência de dados internos na resposta.
- **Script:** passos 1–7; `--state` recusa regressão e equivocação; sem `--state`, a saída diz que não detecta versão anterior vigente.
- **Separação:** nenhuma rota de verificação individual cria ou altera comunicado (teste de arquitetura de imports e de chamadas).
- **Governança:** nenhum código, workflow ou dado registra aprovador de comunicado na v1; nenhum workflow aprova PR.
- **Frontend:** comunicado ativo, contido e encerrado; sem comunicados; feed inválido nunca exibido; canal não confirmado; aviso de homologação sempre visível; texto renderizado como texto (regressão de XSS); Lina recebe só códigos de status, categoria e severidade.
- **CI:** a cada PR que mexa em `deploy/advisories/`, verificação do feed, da autorização, do ambiente, da lista sintética, da igualdade com o payload revisado e da cadeia contra o `master`.

## Critérios de aceite
**A. Implementação em teste e homologação (§13):**
1. Ninguém publica sem assinatura válida de chave `ACTIVE` e autorizada: feed adulterado, de outra chave, de chave sem autorização ou de outro prefixo nunca aparece (teste e verificação no ambiente de homologação).
2. Feed expirado, regressivo, equivocado, de cadeia quebrada ou de outro ambiente vira `UNABLE_TO_CONFIRM`, sem exibir comunicado.
3. `PRODUCTION` é recusado pelo signer e por todo `APP_ENV`, e chave sintética nunca passa como institucional (testes executados).
4. O script de verificação independente confere o feed de homologação sem a API e detecta regressão com `--state`.
5. Nenhuma rota de escrita de comunicados existe em `demo-public`; a API administrativa de incidentes continua desligada.
6. Canais oficiais vêm só do registro vigente; canal não resolvido aparece como não confirmado.
7. A interface mostra, sem login: comunicados ativos, o que aconteceu, quando foi publicado e atualizado, canal oficial, como verificar e o que fazer, com atalho para as verificações individuais, e o aviso de homologação.
8. Perfis existentes do signer e vetores do registro inalterados; nenhum mecanismo registra ou simula segunda aprovação.
9. Nenhum documento ou tela afirma publicação institucional, aprovação dupla ou cumprimento da meta de 30 minutos.

**B. Desbloqueio da publicação institucional:** B-1 a B-6 do §12 cumpridos com evidência, e Q-ADV-1 aceita.

## Consequências
- Mais uma chave, uma autorização e duas cerimônias novas; em troca, o schema do registro não muda, nenhuma rota de escrita é aberta e a raiz de confiança continua única.
- O mecanismo pode ser construído e testado por uma pessoa, mas o que ele publica nessa fase é sintético e rotulado como tal.
- Atualizar um comunicado exige novo feed assinado e deploy: é mais lento que uma rota, porém verificável. O prazo não está medido.
- Comprometimento da chave do registro suspende os comunicados até nova autorização.
- Sem `ADVISORY_RENEWAL`, a reassinatura manual a cada 72 h é obrigatória, inclusive em homologação; sem ela, a página mostra `UNABLE_TO_CONFIRM`.
- A v1 não notifica o investidor ativamente; ele consulta a página ou o arquivo.
- Enquanto não houver segunda pessoa, não existe revisão independente nem publicação institucional.
