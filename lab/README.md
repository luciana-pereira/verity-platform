# Laboratório de segurança (D-10)

Status: **ativo**, conforme ADR-0006 (revisado em 2026-12-01) e decisão D-LAB-1
(`docs/architecture/decision-register.md`). Este diretório é o laboratório de Security Assurance
do Desafio 10, isolado da aplicação VERITY.

## Alvo

[OWASP Juice Shop](https://owasp.org/www-project-juice-shop/), aplicação deliberadamente
vulnerável mantida pela OWASP. Roda **somente como imagem oficial fixada por digest**, nunca por
tag solta e nunca com código clonado para este repositório:

```
bkimminich/juice-shop@sha256:2765a26de7647609099a338d5b7f61085d95903c8703bb70f03fcc4b12f0818d
```

(imagem `bkimminich/juice-shop:v19.0.0`, conferida em `lab/compose.yaml`). O código-fonte do
Juice Shop não entra neste repositório; licença e atribuição: ver `THIRD_PARTY_NOTICES.md`.

## Isolamento (D-10, item 3)

- `lab/compose.yaml` define uma rede Docker própria (`lab_net`), **sem** `driver_opts` de saída
  para a internet e **sem** nenhum serviço da VERITY.
- A porta do Juice Shop só é publicada em `127.0.0.1`; não há `0.0.0.0` em nenhum mapeamento.
- Nenhum volume, variável de ambiente, banco, credencial ou arquivo é compartilhado com
  `apps/backend` ou com o ambiente publicado. O Juice Shop usa o próprio SQLite interno, lançado
  do zero a cada `docker compose up`, sem persistência em volume do host.
- Todos os dados inseridos nos testes (contas, pedidos) são sintéticos, criados pelos próprios
  scripts deste diretório; nada vem de produção.
- Proibido: apontar qualquer teste deste diretório para um host que não seja o container do
  Juice Shop isolado. `lab/tests/conftest.py` recusa iniciar se a URL de alvo não apontar para
  `127.0.0.1`/`localhost` (ver função `_require_local_target`).

## Separação do ciclo de vida da VERITY

- `lab/` não é importado por nenhum módulo em `apps/backend/src` nem em `apps/frontend/src`
  (verificável por não haver nenhum `import` cruzado; não há teste de arquitetura dedicado ainda
  porque `lab/` roda fora do `apps/backend` e do seu `pyproject.toml`).
- `lab/` tem o próprio ambiente Python (ver `lab/pyproject.toml`), independente do backend.
- A suíte de testes da VERITY (`apps/backend/tests`) nunca inicia nem depende do Juice Shop.

## Ciclo de um achado

Ver `specs/security-lab/design.md` A.5 a A.7. Cada achado em `lab/findings/<ID>.md` registra:
identificador, componente do Juice Shop, severidade (qualitativa, com justificativa), pré-condição,
passos de reprodução contra o container isolado, impacto demonstrado, causa raiz, controle OWASP
ASVS 5.0.0 relacionado (catálogo de referência, sem conformidade declarada) e o commit do teste de
regressão que falha antes da "correção" documentada e passa depois.

Como o Juice Shop é código de terceiros fixado por imagem, "correção" aqui significa: a VERITY
documenta e testa a *defesa equivalente* que ela própria aplica (ou já aplica) para a mesma classe
de falha, com evidência reproduzível. Não editamos o código do Juice Shop.

## Execução local

```bash
cd lab
docker compose -f compose.yaml up -d          # só 127.0.0.1, rede isolada, sem saída à internet
bash scripts/wait-ready.sh                    # espera o Juice Shop responder (imagem distroless, sem HEALTHCHECK)
# ambiente do laboratório, isolado do apps/backend:
cd lab && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest tests/ -v
docker compose -f compose.yaml down -v        # remove o container e qualquer estado
```
