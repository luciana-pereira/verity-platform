# Publicação da demonstração no Render

Guia da publicação pública (ADR-0018, D-FE-2). Um único serviço web, construído do `Dockerfile`, serve o frontend e a API na mesma origem e usa um PostgreSQL do Render. A chave do registro nunca sai da estação do custodiante (ADR-0013).

> **Estado:** os arquivos de publicação estão prontos e foram testados localmente (imagem, PostgreSQL real e `scripts/smoke-image.sh`). **A publicação no Render ainda não foi feita**: ela exige a conta e a chave da custodiante. Só declare a demonstração publicada depois de executar a seção "Conferir a URL real".

## Limites do plano gratuito

Conferidos em https://render.com/docs/free em 2026-11-30; podem mudar, confira antes de publicar.

| Recurso | Limite | Efeito na demonstração |
|---|---|---|
| Serviço web | Hiberna após 15 min sem tráfego; voltar leva cerca de 1 min | Abra a URL alguns minutos antes de apresentar. O contador do rate limit e o cache do registro recomeçam |
| Serviço web | Disco efêmero; uma só instância; 750 horas por mês | Por isso o banco é PostgreSQL e o rate limit é de instância única |
| Postgres | 1 GB, sem backups, **expira 30 dias após a criação** (14 dias de carência, depois é apagado) | Crie o banco perto da data da apresentação. Ao trocar de banco, a marca d'água anti-rollback recomeça vazia (veja "Renovar") |

## Variáveis de ambiente

O `render.yaml` define o que precisa. Nenhum valor secreto fica no repositório.

| Variável | Valor | Onde |
|---|---|---|
| `DATABASE_URL` | URL de conexão do banco (`postgres://` e `postgresql://` são aceitas) | `render.yaml`, vinda do banco `verity-db` |
| `APP_ENV` | `demo-public` (desliga `/docs`, liga HSTS) | `render.yaml` |
| `LOG_LEVEL` | `INFO` | `render.yaml` |
| `TRUSTED_PROXY_HOPS` | `1`: um proxy do Render à frente; o cliente é o último endereço de `X-Forwarded-For`. Confirme na seção "Conferir a URL real" | `render.yaml` |
| `PORT` | Fornecida pelo Render; o entrypoint a usa | Render |
| `RATE_LIMIT_VERIFICATION_PER_MINUTE`, `MAX_REQUEST_BODY_BYTES` | Opcionais; padrão 30 por minuto e 131 072 bytes | Painel, se precisar diminuir |
| `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`, `FRONTEND_DIST_PATH` | Apontam para dentro da imagem | `Dockerfile` |

A aplicação recusa iniciar sem um `DATABASE_URL` PostgreSQL (`deploy/entrypoint.sh`), para nunca rodar em disco efêmero.

## 1. Criar o primeiro registro assinado (na sua estação)

O backend só lê arquivos: âncoras (chave pública) e o registro assinado, que vale no máximo 24 h. Ambos ficam em `deploy/registry/` e entram na imagem. A chave privada fica cifrada fora do repositório, em `~/.verity-signer/`.

```bash
(cd signer && uv sync --frozen)
bash scripts/renew-registry.sh --init
```

O script gera a chave Ed25519 (pede uma senha de 12 caracteres ou mais, duas vezes), monta o registro com as entradas sintéticas de `deploy/registry/registry-template.json` e chama o Offline Signer, que mostra o resumo e pede para digitar `ASSINAR`. Tenha a senha à mão: o signer recusa um registro cujo início tenha mais de 60 s.

Guarde a senha e uma cópia cifrada da chave em mídia separada (`docs/security/key-management.md`). **Sem a chave não é possível renovar o registro.**

Depois:

```bash
git add deploy/registry/registry.json deploy/registry/anchors.json
git commit -m "chore(registry): create the demo registry"
```

`anchors.json` só tem a chave pública. O repositório não recebe nenhuma chave privada, e `scripts/scan-secrets.py` roda no CI para garantir isso.

## 2. Criar o serviço no Render

Passos do painel conforme a documentação do Render (https://render.com/docs/blueprint-spec); não foram executados nesta preparação.

1. Publique a branch no GitHub.
2. No painel do Render, **New → Blueprint**, escolha o repositório e a branch e aplique o `render.yaml`. Ele cria o banco `verity-db` (plano gratuito) e o serviço web `verity` (Docker, plano gratuito, health check em `/api/v1/health`, deploy a cada commit).
3. Acompanhe o primeiro deploy: o log mostra `verity: applying migrations` e depois `verity: starting`. Se as migrations falharem, o deploy não é promovido e a versão anterior continua no ar.

## 3. Conferir a URL real

Substitua `URL` pela do serviço (`https://<nome>.onrender.com`). Nada abaixo foi executado contra o Render ainda.

```bash
curl -s  URL/api/v1/health                       # {"status":"ok"}
curl -s  URL/api/v1/registry/current | head -c 300   # payload com a sequência atual
curl -sI URL/ | grep -iE "content-security|strict-transport"
curl -s -X POST URL/api/v1/verifications -H 'Content-Type: application/json' \
  -d '{"input_type":"URL_ORIGIN","value":"https://glina.example"}'      # RECOGNIZED
curl -s -o /dev/null -w '%{http_code}\n' URL/docs                       # 404
```

Abra a URL numa janela anônima, no computador e no celular, e teste os três temas.

**Confirme o `TRUSTED_PROXY_HOPS=1`.** Com o valor errado, ou todo mundo divide um único limite, ou o limite pode ser contornado:

1. Envie 31 verificações seguidas de uma máquina: a 31ª deve responder `429`.
2. Repita a 31ª com `-H 'X-Forwarded-For: 203.0.113.9'`: deve continuar `429` (um cabeçalho forjado não libera).
3. De outra rede (por exemplo, o celular fora do Wi-Fi), uma verificação deve responder `200` enquanto a primeira máquina está bloqueada.

Se todos recebem `429` ao mesmo tempo, o valor está baixo demais (o proxy foi tratado como cliente); se o passo 2 libera, está alto demais.

## 4. Renovar o registro

O registro expira em 24 h; depois disso toda verificação responde `UNABLE_TO_CONFIRM` e a interface mostra o registro como indisponível. Isso é o comportamento seguro, mas estraga uma apresentação.

```bash
bash scripts/renew-registry.sh --status     # sequência e quanto falta; código 2 se expirou
bash scripts/renew-registry.sh              # emite a próxima sequência, válida por 24 h
git add deploy/registry/registry.json
git commit -m "chore(registry): renew signed registry"
git push                                    # o push dispara um novo deploy no Render
```

- Renove **pouco antes da apresentação**, e de novo a cada 24 h. `--hours N` encurta a validade.
- Sempre use o script. Ele encadeia a nova sequência ao hash do documento anterior. Reimplantar um registro **mais antigo** é recusado como `ROLLBACK_DETECTED`, de propósito: a marca d'água fica no PostgreSQL.
- Depois do deploy, confira `curl -s URL/api/v1/registry/current` e veja a nova sequência.
- Se o banco for substituído (o gratuito expira em 30 dias), a marca d'água recomeça vazia e um registro anterior ainda válido voltaria a ser aceito até expirar. Faça um deploy do registro mais recente logo depois de trocar o banco.

## 5. Testar antes de publicar

```bash
bash scripts/test-postgres.sh     # suíte do backend contra um PostgreSQL real em container
bash scripts/smoke-image.sh       # constrói a imagem e a exercita com PostgreSQL e chave efêmera
```

O CI (`.github/workflows/ci.yml`) roda os mesmos comandos, mais a varredura de segredos e as auditorias de dependências. Ele ainda não foi executado no GitHub.

## Limites desta publicação

- Uma única instância: o rate limit e o cache do registro vivem no processo (ADR-0018).
- Sem backups do banco gratuito, e ele expira em 30 dias.
- Os dados são sintéticos, e a auditoria encadeada só prova alteração até o último checkpoint (ADR-0012).
- Não há domínio próprio, monitoramento nem alertas.
- A simulação de transações (Anvil) e os módulos de transação e incidente não estão incluídos (FR-TX-14, ADR-0005).
