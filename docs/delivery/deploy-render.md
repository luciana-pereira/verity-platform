# Publicação da demonstração: Render + Neon

Guia da publicação pública (ADR-0018, D-FE-2, D-DEPLOY-2). Um único serviço web no Render, construído do `Dockerfile`, serve o frontend e a API na mesma origem. O banco é um PostgreSQL do **Neon**, criado fora do Render: o `render.yaml` não provisiona banco. A chave do registro nunca sai da estação do custodiante (ADR-0013).

> **Estado:** os arquivos de publicação estão prontos e foram testados localmente, com a imagem, um PostgreSQL 17 real (inclusive com TLS obrigatório) e `scripts/smoke-image.sh`. **Nada foi executado contra o Neon nem contra o Render.** A publicação exige as contas e a chave da custodiante. Só declare a demonstração publicada depois de executar a seção "Conferir a URL real".

## Limites dos planos gratuitos

Conferidos em 2026-12-01 em https://render.com/docs/free e https://neon.com/docs/introduction/plans. Eles mudam: confira antes de publicar. Nenhum dos dois planos garante disponibilidade permanente.

| Serviço | Limite | Efeito na demonstração |
|---|---|---|
| Render (web) | Hiberna após 15 min sem tráfego; voltar leva cerca de 1 min | Abra a URL alguns minutos antes de apresentar. O contador do rate limit e o cache do registro recomeçam |
| Render (web) | Disco efêmero; uma só instância; 750 horas por mês por workspace | Por isso o banco é externo e o rate limit é de instância única |
| Neon | 100 CU-horas de compute por projeto por mês; 1 GB de armazenamento por projeto; 5 GB de tráfego de saída por projeto por mês | A demonstração usa pouco, mas o consumo de compute depende do tempo em que ele fica ativo |
| Neon | O compute **suspende após 5 min sem uso**, e isso não pode ser desligado no plano gratuito; ao receber uma conexão, ele volta em alguns segundos | A primeira verificação depois de uma pausa pode demorar mais. Conexões que ficaram abertas durante a suspensão são descartadas e refeitas (`pool_pre_ping`) |
| Neon | Sem backups agendados; 1 snapshot manual; restauração dentro de uma janela de 6 h | Os dados são sintéticos, mas a marca d'água anti-rollback fica no banco (veja "Renovar") |

O health check (`/api/v1/health`) não consulta o banco, então ele não impede o Neon de suspender o compute.

## Por que a URL Direct do Neon

O Neon oferece duas URLs para o mesmo banco: a **Direct** (host `ep-...`) e a **pooled** (host `ep-...-pooler`, PgBouncer em modo transação). Use a **Direct**. A pooled é incompatível com o VERITY por dois motivos documentados pelo Neon (https://neon.com/docs/connect/connection-pooling e https://neon.com/docs/connect/connection-errors):

- as migrations usam `pg_advisory_lock` de **sessão** (para duas instâncias não migrarem ao mesmo tempo), e o pooler não mantém locks de sessão;
- a aplicação define `statement_timeout` no parâmetro de inicialização `options`, que o pooler recusa (`unsupported startup parameter in options`).

A URL Direct que o Neon mostra tem o formato abaixo (valores fictícios):

```text
postgresql://<usuario>:<senha>@ep-<nome>-<numero>.<regiao>.aws.neon.tech/<banco>?sslmode=require&channel_binding=require
```

- O VERITY aceita `postgresql://` e `postgres://` e converte para o driver psycopg 3 sem alterar o resto da URL. `sslmode` e `channel_binding` chegam intactos ao driver.
- A `libpq` embutida no psycopg (18.x) tem SNI, que o Neon usa para rotear a conexão, e `channel_binding`. Não é preciso o parâmetro `options=endpoint%3D...`. Não acrescente `options` à URL: a aplicação define o próprio `options` (timeout), que prevaleceria.
- `sslmode=require` cifra a conexão. `channel_binding=require` amarra a autenticação SCRAM ao canal TLS, o que protege a senha contra intermediários. Um endurecimento opcional é `sslmode=verify-full` com `sslrootcert=/etc/ssl/certs/ca-certificates.crt` (a imagem traz os certificados raiz). Essa combinação **não foi testada contra o Neon**; valide antes de adotar.

O que foi verificado localmente, sem o Neon: com um PostgreSQL 17 real exigindo TLS e a URL com `sslmode=require&channel_binding=require`, as migrations rodaram num banco vazio, de novo sem efeito (idempotentes), a conexão saiu em TLS 1.3, o `statement_timeout` foi aplicado e a API respondeu. Contra um servidor sem TLS, `sslmode=require` foi recusado. Nos testes de falha de conexão, a senha não apareceu na saída.

## Variáveis de ambiente

| Variável | Valor | Onde |
|---|---|---|
| `DATABASE_URL` | **Secret.** URL Direct do Neon, com `sslmode=require` | Painel do Render. O `render.yaml` só a declara (`sync: false`), sem valor |
| `APP_ENV` | `demo-public` (desliga `/docs`, liga HSTS) | `render.yaml` |
| `LOG_LEVEL` | `INFO` | `render.yaml` |
| `CLIENT_IP_HEADER` | `cf-connecting-ip`: endereço do cliente escrito pelo Cloudflare, à frente do Render (D-HTTP-2) | `render.yaml` |
| `TRUSTED_PROXY_HOPS` | `3`: reserva para quando `CF-Connecting-IP` faltar ("cliente, Cloudflare, proxy interno"). Confirme na seção "Conferir a URL real" | `render.yaml` |
| `PORT` | Fornecida pelo Render; o entrypoint a usa | Render |
| `RATE_LIMIT_VERIFICATION_PER_MINUTE`, `MAX_REQUEST_BODY_BYTES` | Opcionais; padrão 30 por minuto e 131 072 bytes | Painel, se precisar diminuir |
| `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`, `FRONTEND_DIST_PATH` | Apontam para dentro da imagem | `Dockerfile` |

A aplicação recusa iniciar sem um `DATABASE_URL` PostgreSQL (`deploy/entrypoint.sh`), para nunca rodar em disco efêmero. A URL nunca vai para o repositório nem para os logs: a configuração não repete uma URL inválida nas mensagens de erro, e os erros do banco não incluem a senha.

## 1. Criar o primeiro registro assinado (na sua estação)

O backend só lê arquivos: âncoras (chave pública) e o registro assinado, que vale no máximo 24 h. Ambos ficam em `deploy/registry/` e entram na imagem. A chave privada fica cifrada fora do repositório, em `~/.verity-signer/`.

```bash
(cd signer && uv sync --frozen)
bash scripts/renew-registry.sh --init
```

O script gera a chave Ed25519 (pede uma senha de 12 caracteres ou mais, duas vezes), monta o registro com as entradas sintéticas de `deploy/registry/registry-template.json` e chama o Offline Signer, que mostra o resumo e pede para digitar `ASSINAR`. Tenha a senha à mão: o signer recusa um registro cujo início tenha mais de 60 s.

Guarde a senha e uma cópia cifrada da chave em mídia separada (`docs/security/key-management.md`). **Sem a chave não é possível renovar o registro.**

Depois, commite `deploy/registry/registry.json` e `deploy/registry/anchors.json`. `anchors.json` só tem a chave pública. O repositório não recebe nenhuma chave privada, e `scripts/scan-secrets.py` roda no CI para garantir isso.

## 2. Criar o banco no Neon

Passos do console do Neon (https://neon.com/docs); não foram executados nesta preparação.

1. Crie um projeto no plano Free. Escolha uma região próxima da região do serviço no Render (o Render usa `oregon` por padrão), para reduzir a latência entre os dois.
2. No projeto, clique em **Connect**, **desligue "Connection pooling"** e copie a connection string **Direct**: o host não pode terminar em `-pooler`. Ela já vem com `sslmode=require&channel_binding=require`.
3. Guarde a URL só no gerenciador de senhas. Não a cole em arquivos do repositório, issues, PRs nem capturas de tela.

O banco começa vazio. Não é preciso criar tabelas: as migrations rodam sozinhas no primeiro deploy (seção 4).

## 3. Criar o serviço no Render

Passos do painel conforme a documentação do Render (https://render.com/docs/blueprint-spec); não foram executados nesta preparação.

1. Garanta que o branch publicado (o padrão é `master`) tem o registro assinado da seção 1.
2. No painel do Render, **New → Blueprint**, escolha o repositório e aplique o `render.yaml`. Ele cria só o serviço web `verity` (Docker, plano gratuito, health check em `/api/v1/health`, deploy a cada commit). Nenhum banco é criado no Render.
3. O Render pede o valor de `DATABASE_URL` (declarada com `sync: false`). Cole a URL Direct do Neon.

**Atenção:** o Render só pede valores `sync: false` **na criação inicial** do Blueprint. Em um Blueprint que já existe, ele ignora essa declaração e preserva as variáveis existentes. Se você já tinha criado o Blueprint com a versão anterior (que provisionava o banco `verity-db` no Render):

- em **verity → Environment**, substitua o valor de `DATABASE_URL` pela URL Direct do Neon e salve;
- o banco `verity-db` do Render não é apagado automaticamente: remova-o pelo painel, se ele existir e não for mais usado.

## 4. Migrations automáticas

A cada deploy, `deploy/entrypoint.sh`:

1. recusa iniciar se `DATABASE_URL` não for uma URL PostgreSQL;
2. executa `alembic upgrade head` com o `pg_advisory_lock` de sessão (só uma instância migra por vez; a outra espera);
3. só então inicia a API em `0.0.0.0:$PORT`.

Se a migration falhar (banco inacessível, URL errada, compute ainda acordando além do timeout), o processo termina com erro, o Render não promove o deploy e a versão anterior continua no ar. Os logs mostram `verity: applying migrations` e depois `verity: starting`. As migrations são idempotentes: num banco já migrado, não fazem nada. Os timeouts são de 10 s para conectar e 120 s por comando nas migrations, o que cobre o tempo de o compute do Neon voltar da suspensão.

## 5. Conferir a URL real

Substitua `URL` pela do serviço (`https://<nome>.onrender.com`). Nada abaixo foi executado contra o Render ainda.

```bash
curl -s  URL/api/v1/health                       # {"status":"ok"}
curl -s  URL/api/v1/registry/current | head -c 300   # payload com a sequência atual
curl -sI URL/ | grep -iE "content-security|strict-transport"
curl -s -X POST URL/api/v1/verifications -H 'Content-Type: application/json' \
  -d '{"input_type":"URL_ORIGIN","value":"https://glina.example"}'      # RECOGNIZED
curl -s -o /dev/null -w '%{http_code}\n' URL/docs                       # 404
```

`/api/v1/registry/current` com `200` confirma também que a aplicação chegou ao Neon: a marca d'água anti-rollback fica no banco. Sem banco, a resposta é `503`.

Abra a URL numa janela anônima, no computador e no celular, e teste os três temas.

**Confirme a identificação do cliente (D-HTTP-2).** O Render fica atrás do Cloudflare: o `X-Forwarded-For` chega como "cliente, Cloudflare, proxy interno", e o último endereço muda a cada conexão. Por isso o cliente vem de `CF-Connecting-IP` (`CLIENT_IP_HEADER=cf-connecting-ip`), que o Cloudflare sobrescreve; `TRUSTED_PROXY_HOPS=3` só vale se esse cabeçalho faltar, e a falta é registrada uma vez no log. Na auditoria de 2026-12-01, com `TRUSTED_PROXY_HOPS=1`, conexões novas escapavam do limite. Use corpo inválido (`-d '{}'`, resposta `422`): ele conta no limite e não grava nada.

1. Envie 31 requisições em conexões separadas (um `curl` por requisição): a 31ª deve responder `429`.
2. Repita com `-H 'X-Forwarded-For: 203.0.113.9'` e com `-H 'CF-Connecting-IP: 203.0.113.9'`: deve continuar `429`.
3. De outra rede (por exemplo, o celular fora do Wi-Fi), uma requisição deve responder normalmente enquanto a primeira máquina está bloqueada.

## 6. Renovar o registro

O registro expira em 24 h; depois disso toda verificação responde `UNABLE_TO_CONFIRM` e a interface mostra o registro como indisponível. Isso é o comportamento seguro, mas estraga uma apresentação.

```bash
bash scripts/renew-registry.sh --status     # sequência e quanto falta; código 2 se expirou
bash scripts/renew-registry.sh              # emite a próxima sequência, válida por 24 h
git add deploy/registry/registry.json
git commit -m "chore(registry): renew signed registry"
git push                                    # o push no branch publicado dispara um novo deploy
```

- Renove **pouco antes da apresentação**, e de novo a cada 24 h. `--hours N` encurta a validade.
- Sempre use o script. Ele encadeia a nova sequência ao hash do documento anterior. Reimplantar um registro **mais antigo** é recusado como `ROLLBACK_DETECTED`, de propósito: a marca d'água fica no PostgreSQL do Neon.
- Depois do deploy, confira `curl -s URL/api/v1/registry/current` e veja a nova sequência.
- Se o banco for trocado (outro projeto no Neon, ou o mesmo restaurado de um ponto anterior), a marca d'água recomeça do estado desse banco, e um registro anterior ainda válido voltaria a ser aceito até expirar. Faça um deploy do registro mais recente logo depois de trocar o banco.

## 7. Testar antes de publicar

```bash
bash scripts/test-postgres.sh     # suíte do backend contra um PostgreSQL real em container
bash scripts/smoke-image.sh       # constrói a imagem e a exercita com PostgreSQL e chave efêmera
```

O CI (`.github/workflows/ci.yml`) roda os mesmos comandos, mais a varredura de segredos e as auditorias de dependências. Nenhum desses testes usa o Neon: eles não precisam da URL de produção e não devem recebê-la.

## Limites desta publicação

- Uma única instância: o rate limit e o cache do registro vivem no processo (ADR-0018).
- Dois provedores gratuitos, sem garantia de disponibilidade: o serviço hiberna no Render e o compute suspende no Neon, e as duas pausas somam latência na primeira requisição.
- Sem backups agendados do banco gratuito.
- Os dados são sintéticos, e a auditoria encadeada só prova alteração até o último checkpoint (ADR-0012).
- Não há domínio próprio, monitoramento nem alertas.
- A simulação de transações (Anvil) e os módulos de transação e incidente não estão incluídos (FR-TX-14, ADR-0005).
