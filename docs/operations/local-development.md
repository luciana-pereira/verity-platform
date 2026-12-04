# Execução local

Este guia explica como rodar o VERITY na sua máquina: frontend e backend juntos, com dados e chave sintéticos, sem acesso a serviços externos além da instalação de dependências.

## Modos disponíveis

| Comando | Para quê | Endereços |
|---|---|---|
| `bash scripts/dev-stack.sh` | **Desenvolvimento.** Frontend (Vite) e backend (FastAPI) juntos, com recarga automática nos dois. Atalho para `bash scripts/dev.sh --hot`. | interface `http://127.0.0.1:5173`, API `http://127.0.0.1:8000` |
| `bash scripts/dev.sh` | **Demonstração como em produção.** Compila o frontend e o backend serve interface e API na mesma origem. | interface e API `http://127.0.0.1:8000` |
| `bash scripts/dev.sh --tampered` | Demonstra a falha segura: o registro é adulterado depois de assinado e toda verificação responde `UNABLE_TO_CONFIRM` com `SIGNATURE_INVALID`. | igual ao modo anterior |

`--tampered` também funciona com `dev-stack.sh`.

```mermaid
flowchart LR
    dev([Pessoa desenvolvedora]) -->|bash scripts/dev-stack.sh| script[scripts/dev.sh --hot]
    script --> check[1-2. Confere Node 24, uv e Python 3.12<br/>instala o que faltar]
    check --> keys[3. Chave e registro sintéticos<br/>assinados pelo Offline Signer<br/>em diretório temporário]
    keys --> db[4. Migrações num SQLite temporário]
    db --> api[6. Backend FastAPI<br/>127.0.0.1:8000, recarga automática]
    api --> vite[7. Vite<br/>127.0.0.1:5173, recarga automática]
    browser([Navegador]) -->|interface| vite
    vite -->|proxy /api| api
    stop([Ctrl+C]) -.->|encerra os dois e apaga o diretório temporário| script
```

## Pré-requisitos

Verificados em Linux (WSL 2, Ubuntu 24.04):

| Ferramenta | Versão | Como instalar |
|---|---|---|
| Shell POSIX com `bash`, `curl` e `mktemp` | bash 5.1 ou superior | já presente no Ubuntu |
| [uv](https://docs.astral.sh/uv/) | 0.13.9 | instalador oficial; o script também encontra o `uv` em `~/.local/bin` |
| Python | 3.12 (`apps/backend/.python-version`) | o `uv` resolve |
| [nvm](https://github.com/nvm-sh/nvm) com Node.js 24 e npm | Node 24.22.3, npm 11.19.1 | `nvm install 24` |

No Windows, use o WSL. Abra o terminal do Ubuntu, entre na pasta do repositório dentro do WSL (por exemplo `~/dev/verity-platform`) e execute os comandos abaixo. O navegador do Windows acessa os endereços `http://127.0.0.1:...` normalmente.

## Passo a passo

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
bash scripts/dev-stack.sh
```

Na primeira execução, o script instala o que faltar:
- `uv sync --frozen` no backend e no signer;
- `npm ci` no frontend.

Ao final, ele mostra:

```text
VERITY em execução (dados e chave sintéticos, só nesta máquina)
  Interface: http://127.0.0.1:5173/
  API:       http://127.0.0.1:8000/api/v1/health
  Modo:      desenvolvimento (recarga automática no backend e no frontend)
  Registro:  válido por 12 h
```

Abra a interface no navegador. Alterações em `apps/frontend/src` aparecem na hora. Alterações em `apps/backend/src` ou em `packages/trust-core/src` reiniciam o backend automaticamente.

Pressione **Ctrl+C** para encerrar. O script para o Vite e o backend e apaga a chave, o banco e o registro temporários.

## O que o script faz

1. Carrega o nvm e exige Node 24 e npm.
2. Exige `uv` e Python 3.12 e sincroniza os ambientes do backend e do signer (`uv sync --frozen`) e do frontend (`npm ci`) quando faltarem.
3. Cria um diretório temporário (`/tmp/verity-dev.XXXXXX`, fora do repositório) e gera nele uma chave Ed25519 e um registro sintéticos. O registro é assinado pelo Offline Signer e vale 12 h.
4. Aplica as migrações Alembic num SQLite dentro desse diretório.
5. Compila o frontend, só no modo padrão. No modo `--hot`, o Vite serve o código-fonte e não há build.
6. Inicia o backend em `127.0.0.1` e confere o `/api/v1/health`. No modo `--hot`, liga a recarga automática.
7. No modo `--hot`, inicia o Vite em `127.0.0.1` com proxy de `/api` para o backend e confere a interface e o proxy.

Se um dos processos parar, o outro também é encerrado e os arquivos temporários são apagados.

## Configuração

| Variável | Padrão | Efeito |
|---|---|---|
| `VERITY_PORT` | `8000` | Porta do backend (1024 a 65535) |
| `VERITY_FRONTEND_PORT` | `5173` | Porta do Vite no modo `--hot`; precisa ser diferente de `VERITY_PORT` |

Exemplo com outras portas:

```bash
VERITY_PORT=8010 VERITY_FRONTEND_PORT=5180 bash scripts/dev-stack.sh
```

O proxy do Vite só aceita um backend em `http://127.0.0.1:<porta>`. O script informa essa porta pela variável `VERITY_API_URL`; qualquer outro valor é ignorado.

O backend sobe com:
- `APP_ENV=local-dev`;
- a API administrativa de incidentes ligada (`INCIDENT_ADMIN_API_ENABLED=true`, sem autenticação, só para dados sintéticos);
- o despachante da outbox ligado.

Integrações externas continuam **desligadas**: Gemini, Lina conversacional, Sourcify, RPC das redes públicas e evidências do roteador de entidades. Para testá-las localmente, veja a documentação de cada uma:
- `docs/operations/lina-ai-summary.md`
- `docs/operations/lina-conversational.md`
- `docs/operations/evm-rpc.md`
- `docs/operations/entity-identification.md`

## Exemplos para testar

| Onde | Entrada | Resultado esperado |
|---|---|---|
| Aba Instituição, tipo Site | `https://glina.example` | `RECOGNIZED` |
| Aba Instituição, tipo E-mail | `antigo@glina.example` | `NOT_RECOGNIZED` (canal revogado) |
| Aba Instituição, tipo Site | `https://g1ina.example` | `NOT_RECOGNIZED`, com aviso de endereço parecido |
| Aba Mensagem | um texto sem link nem e-mail | `UNABLE_TO_CONFIRM` (nenhum identificador) |
| Aba Instituição, Código de referência | `GLN202611` | `RECOGNIZED`, com os canais vinculados |

Pela API:

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s -X POST http://127.0.0.1:8000/api/v1/verifications \
  -H 'Content-Type: application/json' \
  -d '{"input_type":"URL_ORIGIN","value":"https://glina.example/"}'
curl -s -X POST http://127.0.0.1:8000/api/v1/verifications/entities \
  -H 'Content-Type: application/json' \
  -d '{"kind":"LINK","value":"https://glina.example/"}'
```

## Execução manual, sem o script

Use quando precisar controlar cada processo.

1. Backend, em `apps/backend`. Ele precisa de um registro e de âncoras válidos; sem eles, toda verificação responde `UNABLE_TO_CONFIRM`.
   ```bash
   export PYTHONPATH=src:../../packages/trust-core/src
   DATABASE_URL=sqlite:///./data/verity.db uv run --frozen alembic upgrade head
   TRUST_ANCHORS_PATH=<anchors.json> REGISTRY_DOCUMENT_PATH=<registry.json> \
     uv run --frozen uvicorn verity.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
   ```
2. Frontend, em `apps/frontend`, noutro terminal:
   ```bash
   source ~/.nvm/nvm.sh && nvm use 24
   npm ci
   npm run dev   # http://127.0.0.1:5173, proxy de /api para 127.0.0.1:8000
   ```

O registro publicado em `deploy/registry/` vale no máximo 24 h e pode estar vencido. Para uso local, prefira o script, que gera um registro sintético válido.

## Solução de problemas

| Mensagem | Causa e solução |
|---|---|
| `Node 24 não instalado no nvm` | Execute `nvm install 24`. |
| `uv não encontrado` | Instale pelo instalador oficial e abra um novo terminal. |
| `a porta 127.0.0.1:8000 já está em uso` | Outro processo usa a porta. Encerre-o ou use `VERITY_PORT=8010`. |
| `a porta 127.0.0.1:5173 já está em uso` | Use `VERITY_FRONTEND_PORT=5180`. |
| `falha nas migrações` | O log do Alembic é mostrado. Confira se `uv sync --frozen` terminou sem erro em `apps/backend`. |
| `o proxy /api do Vite não alcançou o backend` | O backend parou ou mudou de porta. Rode o script de novo. |
| A interface mostra "registro indisponível" | Você está rodando o backend sem o script e sem `TRUST_ANCHORS_PATH` e `REGISTRY_DOCUMENT_PATH`. |

## Segurança

- Tudo escuta só em `127.0.0.1`; não há opção para expor a aplicação na rede.
- A chave e a senha geradas são sintéticas e são apagadas ao encerrar. Nenhuma chave real, credencial pessoal ou dado real é usado.
- Nada é gravado no repositório; o build `apps/frontend/dist` do modo padrão é ignorado pelo Git.
