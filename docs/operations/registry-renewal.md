# Registro assinado: monitoramento, renovação e publicação

Decisões: ADR-0013 (Offline Signer), P-TR-01 (validade máxima de 24 h), D-F2-3 (arquivos somente leitura). Script de renovação: `scripts/renew-registry.sh`. Monitor: `scripts/check-registry.py` e o workflow `.github/workflows/registry-monitor.yml`.

## Princípio
A automação **monitora, valida e alerta; não assina**. A chave privada Ed25519 continua cifrada na estação offline da custodiante. Ela nunca vai para GitHub Secrets, imagem Docker, backend ou frontend. O protocolo de assinatura (JCS, prefixo `VERITY-REGISTRY-v1`, Ed25519, sequência e `previous_document_hash`) não muda.

## O que o monitor confere
Usa a mesma validação do backend (`validate_document`, 12 passos do design §6) com a chave **pública** de `deploy/registry/anchors.json`:

| Conferência | Como |
|---|---|
| Schema v1 e chave das âncoras | passos 2 a 4 |
| Assinatura Ed25519 sobre o JCS | passo 5 |
| Validade máxima (24 h), relógio, início e fim | passos 6 a 9; `expires_at` sem tolerância |
| Sequência e anti-rollback | marca d'água com o documento anterior do histórico do Git (passos 10 e 11) |
| Encadeamento | `previous_document_hash` igual ao hash do documento anterior; candidato precisa ter sequência maior |
| Coerência das entradas | passo 12 |
| Proximidade do vencimento | alerta quando faltam menos que a margem (padrão 6 h) |
| Publicado | `GET /api/v1/registry/current` da aplicação publicada: valida o documento servido e confere se é igual ao do repositório; 503 vira alerta com o motivo |

O modo é escolhido por `scripts/registry-check-mode.sh`: `candidate` só quando o PR altera `deploy/registry/registry.json` (ou quando a comparação com a base falha, por segurança), `document` nos demais PRs e no push, `published` no agendamento e no disparo manual.

Saída: `0` válido; `3` válido mas dentro da margem; `1` expirado, inválido, sequência inconsistente ou publicado divergente; `2` erro de uso, arquivo ausente ou caminho recusado.

Política de expiração (`--expiry-policy`): o padrão é `fail`, que reprova registro expirado. `warn` existe só para a validação documental e o workflow só a pede no modo `document` de um PR que não altera o registro (no `push`, que é publicação, vale `fail`). Combinada com `--candidate` ou `--public-url`, a CLI recusa com código `2`. Com `warn`, a expiração (ou a proximidade do vencimento) vira aviso com código `0` **somente** se a assinatura foi conferida e não há outro motivo. O estado continua `EXPIRED` no resumo e no JSON (`expiry_warned: true`). Assinatura inválida, chave desconhecida, schema inválido, rollback e encadeamento quebrado continuam reprovando. O resultado vai para o resumo da execução, para anotações e para o artifact `registry-check` (JSON, sem chave nem segredo).

## Quando o workflow roda
| Evento | O que confere | Alerta |
|---|---|---|
| `schedule` (de hora em hora) e `workflow_dispatch` | documento do repositório, encadeamento e o que a aplicação publicada serve | job falha (o GitHub notifica quem acompanha o repositório) |
| `pull_request` que altera `deploy/registry/registry.json` | o **candidato**: renovação válida, sequência maior e encadeada com o documento da branch base | job falha; o PR não deve ser mesclado |
| `pull_request` que altera só o monitor (script ou workflow) ou outro arquivo de `deploy/registry/` | o documento atual e o encadeamento, sem exigir renovação (não gera `NOT_RENEWED`); expiração como aviso (`--expiry-policy warn`) | job falha se o documento for inválido; se só estiver vencido, passa com aviso e o estado `EXPIRED` no resumo |
| `push` em `master` que altera `deploy/registry/**` | documento e encadeamento com o commit anterior (o deploy ainda não aconteceu, então o publicado não é comparado); como é publicação, a expiração reprova (`fail`) | job falha se o documento for inválido ou estiver vencido |

Configuração (variáveis do repositório, não secretas): `REGISTRY_PUBLIC_URL` (padrão `https://verity-vxp8.onrender.com`) e `REGISTRY_ALERT_MARGIN_HOURS` (padrão `6`). No disparo manual, a margem também pode ser informada. Agendamentos só rodam a partir do branch padrão e podem atrasar alguns minutos.

## Renovação (custodiante)
1. Ao receber o alerta "vence em N h" (ou "expirado"), na estação offline: `bash scripts/renew-registry.sh --status`, depois `bash scripts/renew-registry.sh`. O signer mostra o resumo e pede confirmação. A validade começa no momento da assinatura e dura até 24 h.
2. Opcional, antes de publicar: validar o candidato contra o registro publicado anterior, como descrito em [Verificação local](#verificação-local). O comando usa `--candidate` e o arquivo anterior copiado para `RUNNER_TEMP`.
3. Criar uma branch, commitar **só** `deploy/registry/registry.json` e abrir um PR. O job "Verificação do registro" valida o candidato.
4. Mesclar somente com o job verde. O merge em `master` dispara o deploy no Render.
5. Depois do deploy, disparar o workflow manualmente (ou esperar a próxima hora) e conferir "Publicado: HTTP 200, igual ao repositório: True".

Para a avaliação: renovar pouco antes da apresentação e repetir a cada 24 h.

**Estado em 2026-12-04 00:54 UTC:**
- Sequência 3 (`18b1f4e`) está em `master` (`8531344`) e é servida pelo Render, válida até 2026-12-04T20:03:27Z (17h03 de 04/12 em Brasília).
- A próxima renovação precisa acontecer antes desse horário, e de novo a cada 24 h durante a avaliação (05 a 07/12).
- Use `bash scripts/renew-registry.sh`, **sem** `--init`. O `--init` cria uma chave nova e a sequência 1, que a produção recusa (`KEY_UNKNOWN` e rollback).
- Como o registro vai dentro da imagem e o Render publica cada commit em `master`, conte com o tempo de build e deploy e renove com folga.

## Renovação operacional automática (ADR-0013, emenda de 2026-12-04)
No host isolado do signer, nunca no Render nem no GitHub Actions:

```bash
bash scripts/renew-registry.sh --unattended --passphrase-file /caminho/fora-do-repo/senha --hours 24
```

- **Perfil:** `REGISTRY_RENEWAL` do signer, a partir do `registry.json` atual.
- **O que muda:** só a sequência (+1), a vigência (até 24 h) e o encadeamento. Entradas, prefixos e chave ficam iguais.
- **O que é recusado:** chave fora das âncoras ou não ACTIVE, documento atual adulterado e qualquer mudança de conteúdo.
- **O que o script não faz:** não gera chave, não lê o modelo, não faz commit nem deploy.
- **Arquivo de senha:** precisa ser regular, `0600` e do usuário do signer.
- **Publicação:** commit, PR e deploy continuam iguais aos da renovação manual.
- **Agendamento:** o host, o agendamento e a publicação automática estão descritos em `docs/security/key-management.md` §12. Nada disso está provisionado.

## Verificação local
Os scripts `scripts/check-registry.py` e `lab/report.py` só leem e gravam:
- dentro do repositório;
- dentro de `RUNNER_TEMP`, que no GitHub Actions é o diretório temporário do job. Localmente, é um diretório criado por você.

Cada caminho é resolvido antes da conferência: `..`, caminho absoluto e links simbólicos são seguidos até o destino real. Qualquer destino fora dessas duas áreas é recusado com código `2` ("caminho recusado"). Para escrita, o destino também não pode ser um link simbólico nem um diretório.

Preparação de um diretório temporário próprio (só para esta sessão do terminal):

```bash
export RUNNER_TEMP="$(mktemp -d)"   # diretório privado, criado com permissão 700
cd "$(git rev-parse --show-toplevel)"
# registro anterior, tirado do Git (nada é assinado nem alterado):
git show origin/master:deploy/registry/registry.json > "$RUNNER_TEMP/previous.json"
```

Verificação do documento do repositório (a mesma do modo `document`):

```bash
cd apps/backend
PYTHONPATH=src:../../packages/trust-core/src uv run --frozen python ../../scripts/check-registry.py \
  --previous "$RUNNER_TEMP/previous.json" --json-out "$RUNNER_TEMP/registry-check.json"
echo "código: $?"
```

Para validar um candidato recém-renovado antes do PR, acrescente `--candidate`. Para comparar com a aplicação publicada, troque `--previous` por `--public-url https://<serviço>.onrender.com`; essa opção só faz uma leitura (`GET /api/v1/registry/current`). No fim, `rm -rf "$RUNNER_TEMP"`.

Como ler o resultado:

| Estado | Significado | O que fazer |
|---|---|---|
| `VALID` | assinatura conferida, dentro da vigência e da margem | nada |
| `EXPIRING_SOON` | válido, mas vence dentro da margem (padrão de 6 h) | renovar |
| `EXPIRED` com "Assinatura válida: True" | o documento é íntegro e foi assinado pela chave das âncoras, mas venceu. A aplicação **não** o usa: as verificações respondem "não foi possível confirmar" | renovar; não é sinal de adulteração |
| `INVALID` | assinatura, chave, schema, sequência ou encadeamento com problema (ver "Motivos") | não publicar; investigar |
| `NOT_YET_VALID` | a vigência ainda não começou ou o relógio diverge | conferir o relógio da estação e o horário da assinatura |

Mesmo com `--expiry-policy warn`, `EXPIRED` nunca significa registro utilizável. O aviso só evita que um PR sem relação com o registro fique vermelho; a aplicação e o monitor agendado continuam tratando o registro como não confiável até a renovação.

## Garantia de não publicar registro inválido
- **Hoje:** o PR é bloqueado pelo job quando o candidato é inválido, está vencido ou tem sequência inconsistente. A aplicação também nunca aceita um registro inválido ou com rollback: ela responde "não foi possível confirmar".
- **Pendente de decisão:** `render.yaml` usa `autoDeployTrigger: commit`, que publica qualquer commit em `master`. Para que o Render só publique com os checks verdes, trocar para `autoDeployTrigger: checksPass` (opção documentada pelo Render) e tornar o check obrigatório na proteção da branch `master`. Não alterei porque isso muda o comportamento do deploy de produção e `tests/architecture/test_deploy_blueprint.py` fixa o valor atual.

## Proposta separada: assinatura automática (não implementada)
Hoje o registro vence a cada 24 h e depende de uma pessoa. Alternativas, com riscos:

| Alternativa | Como seria | Riscos | Custo e mudanças |
|---|---|---|---|
| A. Chave em GitHub Secrets | workflow assina no runner | quem tem permissão de escrita no repositório ou em uma Action comprometida assina qualquer registro; viola ADR-0013 | nenhum custo; **rejeitada** |
| B. HSM ou KMS em nuvem com Ed25519 | o runner pede a assinatura ao serviço via OIDC, sem acesso à chave | dependência de terceiro; política de acesso mal feita assina qualquer conteúdo; disponibilidade do provedor | serviço pago ou com cota; novo ADR, revisão do modelo de ameaças e conferência de suporte a Ed25519 pelo provedor |
| C. Chave de curta duração delegada | a custodiante assina, offline, uma delegação para uma chave operacional que só pode renovar a vigência do mesmo conteúdo | exige mudança de protocolo (novo tipo de documento, verificação em dois níveis) e teste extensivo | sem custo direto; novo ADR e alteração de `trust-core`, do backend e do signer |
| D. Estação offline com lembrete | manter o modelo atual, com o monitor alertando com 6 h de antecedência | depende da disponibilidade da custodiante | nenhum; **é o modelo atual** |

Recomendação: manter D para o D-10 e, se for preciso eliminar a dependência diária, avaliar C com ADR próprio. A muda o modelo de confiança e não deve ser usada.
