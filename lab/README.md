# Laboratório de segurança (D-10)

Status do documento: revisado em 2026-12-03. Última execução registrada: reprodução local em 2026-12-03, com 13 de 13 testes do laboratório aprovados (`docs/security/d10-lab-test-matrix.md`). Os logs dessa execução não estão versionados.

O Juice Shop é uma **aplicação de treinamento** de terceiros, não faz parte da VERITY e não está na demo pública. A organização confirmou em 03/12/2026 que o laboratório vulnerável fica isolado e não precisa ser publicado nem executável pelo avaliador. Relatórios, testes e evidências ficam neste repositório.

## Regra normativa

Edital nº 01/2026 - Hacklab Glina, **Versão 2, revisada em 30/11/2026**, itens 4.5 e 20.2 e Anexo I (D-10):

> A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado.

A organização não fornece sistema para os testes. Este diretório é o laboratório da equipe. Testar qualquer outro alvo é motivo de desclassificação.

## Alvo

[OWASP Juice Shop](https://owasp.org/projects/juice-shop), aplicação de treinamento deliberadamente vulnerável, mantida pela OWASP. Roda **somente como imagem oficial fixada por digest**, nunca por tag solta e nunca com código clonado para este repositório:

```
bkimminich/juice-shop@sha256:2765a26de7647609099a338d5b7f61085d95903c8703bb70f03fcc4b12f0818d
```

(imagem `bkimminich/juice-shop:v19.0.0`, conforme `lab/compose.yaml`). Licença e atribuição: `THIRD_PARTY_NOTICES.md`.

## Isolamento (o que o `compose.yaml` realmente faz)

- Rede própria `lab_net` com `internal: true`: o Docker não cria rota de saída para a internet.
- **Não há `ports:`.** Uma rede `internal` não aceita porta publicada no host, então nada do laboratório é acessível pelo host nem por `127.0.0.1`. Só um container da mesma rede alcança a porta 3000, pelo nome do serviço `juice-shop`.
- Sem volume persistente, sem credencial, sem variável vinda da VERITY e sem serviço da VERITY neste arquivo.
- O executor dos testes é o serviço `lab-tests` (perfil `tests`, imagem de `lab/Dockerfile`), na mesma rede. A guarda de `lab/tests/conftest.py` só aceita o host `juice-shop` (`ALLOWED_HOSTS`) e recusa qualquer outro alvo, inclusive a VERITY publicada; `lab/tests/test_lab_guard.py` testa essa guarda sem fazer requisição.
- Todos os dados são sintéticos: o próprio conjunto de demonstração do Juice Shop (`NODE_ENV: ci`) e payloads de ataque públicos. Nenhuma conta, e-mail ou segredo real é usado.
- `lab/` não é importado por `apps/backend` nem por `apps/frontend`, e a suíte da VERITY (`apps/backend/tests`) nunca inicia nem depende do Juice Shop.
- O laboratório **não faz parte da aplicação publicada**: não há tela, rota nem dado dele na imagem da VERITY (separação de 2026-12-03). Ele roda só no workflow `.github/workflows/security-lab.yml` (manual, em pull request que toque o laboratório e em push para `master`), que cria o alvo, confere o isolamento, executa os testes, roda as regressões da VERITY e publica o relatório (`lab/report.py`) como artifact. O `ci.yml` continua sem executar o laboratório.
- Matriz de requisitos e evidências: `docs/security/d10-lab-test-matrix.md`.

## Ciclo de um achado

Ver `specs/security-lab/design.md` A.5 a A.7. Cada achado em `lab/findings/<ID>.md` registra identificador, componente do Juice Shop, severidade (qualitativa), pré-condição, passos de reprodução, impacto demonstrado, causa raiz, controle OWASP ASVS 5.0.0 relacionado (catálogo de referência, sem conformidade declarada) e o teste de regressão.

Como o Juice Shop é código de terceiros fixado por imagem, "correção" significa: a VERITY documenta e testa a *defesa equivalente* que ela mesma aplica para a mesma classe de falha. O código do Juice Shop não é editado. Hoje os dois achados (LAB-001, SQL injection, e LAB-002, XSS persistente) não motivaram mudança de código na VERITY: os testes de regressão comprovam defesas que já existiam.

## Execução local

Requer Docker. Em `lab/`:

```bash
docker compose -f compose.yaml up -d juice-shop
docker compose -f compose.yaml run --rm lab-tests     # constrói o executor e roda pytest -v tests/ dentro de lab_net
docker compose -f compose.yaml down -v                # remove os containers e todo o estado
```

Os testes de regressão da VERITY correspondentes rodam fora do laboratório, em `apps/backend` e `apps/frontend` (ver `lab/findings/`).

## Limitações conhecidas

- Só dois achados. A matriz de ameaças sugerida pelo guia do desafio (acesso a outro perfil, entrada não validada, sessão expirada, segredo exposto no código de treino) não está coberta.
- A prova "falha antes, passa depois" dos achados foi feita em 2026-12-01 com scripts fora do repositório (`~/recovery/scripts/`), então **não é reproduzível a partir do repositório**. As defesas da VERITY já existiam: o requisito de correções fica **parcial** (prevenção comprovada por regressão).
- Não há teste de carga controlado. O isolamento de rede é conferido pelo workflow (`docker network inspect` e `docker port`), não por um teste que tente sair para a internet.
- Não há evidência acessível de execução do workflow no GitHub Actions; a execução local dos mesmos passos em 2026-12-03 está registrada na matriz.
