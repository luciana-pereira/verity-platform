# Auditoria de licenças e conformidade com o Edital Hacklab GLINA

- Data da auditoria: 2026-12-03.
- Norma: Edital nº 01/2026 - Hacklab Glina, Versão 2, revisada em 30/11/2026, itens 9.5 e 13.5.
- Escopo: repositório inteiro no estado da árvore de trabalho (branch `feat/verification-engine`, com alterações não commitadas).
- Esta etapa **não alterou código, dependências, locks, imagens nem configuração**. Só este arquivo foi criado.
- Isto é uma análise técnica de licenças, não parecer jurídico.
- **Atualização de 2026-12-03:** esclarecimento oficial da organização incorporado (seção 0). As seções 1 a 8 registram a auditoria original. Onde elas falam de B-1 e B-2 como abertos, vale a seção 0.

## 0. Esclarecimento oficial da organização (03/12/2026)

Resumo registrado pela equipe a partir da comunicação recebida em 03/12/2026:

1. A vedação dos itens 9.5 e 13.5 alcança **componentes incorporados à Solução**.
2. Ferramentas usadas exclusivamente em desenvolvimento, compilação e testes locais podem ser usadas, desde que:
   - não sejam incorporadas à Solução nem distribuídas com ela;
   - os componentes entregues tenham licenças permitidas;
   - as ferramentas sejam declaradas com suas licenças.
3. A LGPL não foi mencionada entre as licenças vedadas. Segundo a interpretação comunicada, seu uso é autorizado.

**Confirmação posterior sobre a Public Suffix List (P-8).** Consulta preparada em 2026-12-05: se é permitido distribuir a PSL sob MPL-2.0 como componente estático, sem modificação, da aplicação publicada. Resposta expressa da organização, transcrita como recebida pela equipe: "É permitido utilizar e distribuir a Public Suffix List sob MPL-2.0." Registrada em 2026-12-05. A data e o canal da resposta não foram informados no registro e não estão documentados aqui. Guardar a comunicação original junto com os documentos da submissão.

Alcance: vale para a PSL no uso descrito na consulta (arquivo `apps/backend/src/verity/trust/domain/data/public_suffix_list.dat`, versão `2026-12-04_14-00-15_UTC`, sem modificação). Não resolve outras licenças nem outras pendências: B-3 (ODbL) e os pontos jurídicos de `docs/compliance/odbl-cvm-bcb-matrix.md`, P-1 (imagem base) e os demais itens continuam como estão.

Efeitos:

| Item | Antes | Depois do esclarecimento |
|---|---|---|
| B-1 (`psycopg` e `psycopg-binary` 3.3.9, LGPL-3.0-only, na imagem) | Bloqueio | **Resolvido**: mantidos, sem troca de driver (Q-LIC-1 decidida). A LGPL continua classificada como **copyleft fraco**, não como permissiva. A declaração fica em `THIRD_PARTY_NOTICES.md`, com as bibliotecas nativas do wheel |
| B-2 (interpretação do edital) | Bloqueio | **Resolvido quanto a LGPL e a ferramentas de desenvolvimento.** MPL-2.0 (`certifi`, `pathspec`, `lightningcss`) aparece só em ferramentas de desenvolvimento e build, fora da imagem e do `dist/`, e está declarada. O esclarecimento não trata das camadas do sistema operacional da imagem base, que seguem como ponto de atenção (P-1) |
| B-3 (ODbL nos dados CVM/BCB) | Aberto | **Política decidida em 2026-12-05 (D-ODBL-1); validação jurídica pendente.** A base derivada fica sob ODbL 1.0, separada, com atribuição nas respostas e pacote público (4.6). O esclarecimento não trata de licenças de dados. Contenção mantida: o ETL não roda em modo `publish` em produção e a fonte fica desligada no roteador |
| Juice Shop (laboratório) | Fora do produto | Sem mudança: aplicação de treinamento usada só no laboratório isolado, não incorporada nem distribuída com a Solução (P-7) |

## 1. Resultado em uma página

O texto literal dos itens 9.5 e 13.5 **não está no repositório**. O que há são resumos (`docs/architecture/decision-register.md` Q-LIC-1, `docs/delivery/d10-completion-matrix.md` R-02, `docs/delivery/release-checklist.md` seção C), que dizem que os itens vedam componente sob licença de reciprocidade obrigatória (copyleft) e que o descumprimento é causa de desclassificação. A auditoria usa esse resumo. Antes da submissão, alguém da equipe precisa reler os dois itens no PDF do edital e confirmar a redação (principalmente "componente", "incorporado" e se LGPL e MPL entram).

| Grupo | Resultado |
|---|---|
| Copyleft forte (GPL, AGPL) em componente do produto | Nenhum nas dependências Python e npm. Há GPL nas camadas do sistema operacional da imagem base (seção 5.5) |
| Copyleft fraco em componente do produto | `psycopg` e `psycopg-binary` 3.3.9 (LGPL-3.0-only), na imagem publicada, mais bibliotecas nativas embutidas no wheel binário |
| Copyleft fraco só em ferramenta de dev/CI | MPL-2.0: `certifi`, `pathspec` (Python) e `lightningcss` com 11 binários de plataforma (npm). Fora da imagem e do `dist/` |
| Licença de dados com reciprocidade | ODbL nos três conjuntos CVM/BCB, aplicável à base derivada `trust_reg_*` (seção 6.4) |
| k6 (AGPL-3.0) | Não está no repositório, no CI nem em lock. Aparece só em planos e documentos (seção 6.1) |
| Sem licença identificada | Nenhum pacote Python ou npm. Pendente: termos do kit da Lina para repositório público; autoria do `favicon.svg` |

### Bloqueios a resolver antes da submissão

Situação em 2026-12-03: B-1 resolvido e B-2 resolvido quanto a LGPL pelo esclarecimento da seção 0; B-3 continua aberto. A tabela abaixo é o registro original.

| ID | Bloqueio | Gravidade | Dono da decisão |
|---|---|---|---|
| B-1 | `psycopg` e `psycopg-binary` (LGPL-3.0-only) vão na imagem publicada, e o wheel embute `libpq`, OpenSSL, Kerberos, LDAP, SASL, keyutils e libcrypt. É o Q-LIC-1, ainda aberto | Alta: risco direto de desclassificação se LGPL contar como copyleft | Equipe, com o texto do edital em mãos |
| B-2 | Interpretação do edital não confirmada: LGPL, MPL e ODbL contam como "reciprocidade obrigatória"? As camadas GPL do Debian na imagem base contam como "componente incorporado"? Sem resposta escrita, a equipe não consegue declarar conformidade nem escolher entre as ações de B-1 e B-3 | Alta | Equipe e organização do Hacklab (pergunta formal, seção 7) |
| B-3 | A base derivada de dados ODbL (`trust_reg_*`) ainda não tem política de publicação: aviso ODbL 4.3 nas respostas, regra de acesso à base ou ao arquivo de alterações (ODbL 4.6) e revisão jurídica. Nada foi publicado no PostgreSQL de produção até agora | Média. Passa a Alta se a demonstração publicada servir consultas a partir dessa base | Equipe, com revisão jurídica |

Pendências que não são bloqueios, mas precisam estar fechadas: P-1 imagens base fora do `THIRD_PARTY_NOTICES.md`; P-2 k6 nos documentos de plano; P-3 termos da Lina; P-4 autoria do favicon e declaração de IA (item 9.4, fora deste relatório); P-5 digest das imagens base. Detalhes na seção 7.

## 2. Método

1. **Python:** `importlib.metadata` sobre os ambientes `.venv` de `apps/backend` e `signer` (criados com `uv sync --frozen`), cruzado com `uv export --frozen --no-hashes` com e sem `--no-dev` para separar execução de desenvolvimento. Campos usados, nessa ordem: `License-Expression`, `License`, classificadores `License ::`. Os arquivos `LICENSE*`, `COPYING*` e `NOTICE*` de todos os pacotes foram varridos por texto GNU/Affero/Lesser/Mozilla.
2. **npm:** `apps/frontend/package-lock.json` (138 pacotes, campo `license`), conferido com o `package.json` de cada pacote instalado em `node_modules` (87 dos 138; os demais são binários opcionais de outras plataformas). Nenhuma divergência entre lock e `node_modules`. Varredura de texto nos `LICENSE*` de `node_modules`.
3. **Imagem Docker:** inspeção da imagem local `verity-smoke:local` (347 MB, Debian GNU/Linux 13 trixie, Python 3.12.16, 87 pacotes `dpkg`), lendo `/usr/share/doc/*/copyright` e o `site-packages` de `/opt/venv`. Também o Dockerfile, `lab/Dockerfile`, `lab/compose.yaml`, `render.yaml` e os workflows. Nenhum teste funcional foi repetido; os contêineres só listaram arquivos.
4. **Wheel binário:** conteúdo de `psycopg_binary.libs` e o SBOM CycloneDX embutido em `psycopg_binary-3.3.9.dist-info/sboms`.
5. **Ferramentas externas e dados:** API de licença do GitHub (`grafana/k6`, `zaproxy/zaproxy`, `juice-shop/juice-shop`, `locustio/locust`), JSON do PyPI (`pg8000`, `scramp`, `python-dateutil`, `asn1crypto`, `six`, `colorama`, `tzdata`, `uv`, `pip-audit`), texto da ODbL 1.0 em opendatacommons.org e os arquivos `LICENSE` e `SOURCES.md` do próprio repositório.

Limites da auditoria:
- A imagem inspecionada é a local `verity-smoke:local`. A imagem publicada no Render não foi inspecionada e a tag `python:3.12-slim` é móvel, então os pacotes Debian podem variar.
- O texto das licenças das bibliotecas nativas embutidas no wheel não está no pacote (o SBOM lista só `keyutils-libs`, `libcom_err` e `cyrus-sasl-lib`, sem licença). As licenças dessas bibliotecas na seção 5.4 vêm do conhecimento sobre cada projeto e **não foram verificadas por metadado**.
- A imagem do Juice Shop não foi inventariada por dentro.
- As licenças vêm do que cada pacote declara. Nenhuma varredura de código-fonte (por exemplo, ScanCode) foi feita.
- O workflow de CI não foi executado nesta etapa; as ações e imagens de CI foram lidas dos arquivos.

## 3. Classificação usada

| Classe | Critério |
|---|---|
| Permissiva | MIT, MIT-0, Apache-2.0, BSD-2/3-Clause, ISC, 0BSD, PSF-2.0, BlueOak-1.0.0, Unlicense, Unicode License v3 |
| Copyleft forte | GPL, AGPL e equivalentes |
| Copyleft fraco ou reciprocidade limitada | LGPL, MPL-2.0 (reciprocidade por arquivo) e equivalentes |
| Licença de dados | ODbL e equivalentes. Não é licença de software e não se estende ao código |
| Proprietária ou termos próprios | Kit da Lina |
| Sem licença identificada | Nenhuma licença declarada nem arquivo de licença |

**Integra o produto** = vai na imagem Docker publicada, no `dist/` do frontend ou no repositório entregue como código da solução (inclui o Offline Signer). **Ferramenta externa** = usada só em desenvolvimento, teste, build ou CI; não é distribuída com o produto. Estar na CI não contamina o produto por si só: o que importa é o que sai no artefato e o que o edital chama de "componente".

Risco perante os itens 9.5 e 13.5, sobre a leitura do resumo do edital descrita na seção 1:
- **Nenhum:** permissiva.
- **Baixo:** copyleft fraco ou de dados, fora do artefato entregue.
- **Médio:** depende da interpretação do edital.
- **Alto:** copyleft fraco ou forte dentro do artefato entregue.

## 4. Perímetro do produto

| Artefato | Conteúdo relevante |
|---|---|
| Imagem Docker (`Dockerfile`, 3 estágios) | Estágio final `python:3.12-slim`; `/opt/venv` com as dependências de execução do `uv.lock` (`uv sync --frozen --no-dev`); código do backend e do `trust-core`; `dist/` do frontend; `deploy/` e `lab/findings` (texto). Não contém o Offline Signer, chaves, testes, `uv` nem `node`. |
| `dist/` do frontend | Só `react`, `react-dom` e `scheduler` (MIT) como código de terceiros em execução, mais os 10 PNGs da Lina |
| Offline Signer (`signer/`) | CLI local, ambiente próprio. Fora da imagem, mas entregue no repositório |
| Repositório | Código MIT próprio; vetores de teste e dados Unicode de terceiros (seção 5.7) |
| Estágios de build (não vão na imagem final) | `node:24-slim`, `python:3.12-slim` com `uv==0.13.9` |
| Serviços de CI e testes | `postgres:17-alpine`, `postgres:17`, ações do GitHub |

## 5. Inventário por categoria

As tabelas completas por pacote estão nos Apêndices A a C (geradas dos metadados). Aqui ficam os pontos que exigem decisão.

### 5.1 Python: execução (imagem publicada)

27 pacotes no `/opt/venv` da imagem inspecionada, mais `tzdata`, que o lock só instala no Windows. A lista da imagem confere com `uv export --no-dev`. `colorama` só entra no desenvolvimento em Windows.

| Licença | Pacotes |
|---|---|
| MIT | alembic, annotated-doc, annotated-types, anyio, fastapi, h11, mako, pydantic, pydantic-core, pydantic-settings, sqlalchemy, typing-inspection |
| BSD-3-Clause | click, idna, markupsafe, pycparser, python-dotenv, starlette, uvicorn |
| Apache-2.0 | ada-url, opentelemetry-api, tzdata (só Windows) |
| Apache-2.0 OR BSD-3-Clause | cryptography |
| BSD-2-Clause AND Unlicense AND MIT | pycryptodome (só Keccak-256) |
| MIT-0 | cffi |
| PSF-2.0 | typing-extensions |
| **LGPL-3.0-only** | **psycopg, psycopg-binary** |

Fonte: metadados do pacote instalado (Apêndice A). O wheel do `cryptography` traz `LICENSE.APACHE` e `LICENSE.BSD`; o do `psycopg-binary` traz o texto da LGPL-3.0.

### 5.2 Python: desenvolvimento e CI

Não entram na imagem (`--no-dev`). Permissivas, exceto:

| Pacote | Licença | Observação |
|---|---|---|
| certifi 2026.11.20 | MPL-2.0 | Dependência de `httpx` e `httpcore`. Também instalado pelo `lab/Dockerfile` (executor de testes do laboratório, que não é o produto) |
| pathspec 1.1.1 | MPL-2.0 | Dependência de `mypy`. Presente nos ambientes do backend e do signer |

MPL-2.0 é reciprocidade por arquivo e só atinge quem modifica os arquivos MPL. Nenhum foi modificado.

### 5.3 Offline Signer

15 pacotes. Execução: `cryptography` 50.0.2, `cffi` e `pycparser`. O resto é desenvolvimento, com o mesmo `pathspec` MPL-2.0. Nenhum copyleft na execução.

### 5.4 Bibliotecas nativas embutidas no `psycopg-binary` 3.3.9

Arquivos em `psycopg_binary.libs` (nomes com hash do `auditwheel`): `libpq` 5.18, `libssl` 3, `libcrypto` 3, `libgssapi_krb5`, `libkrb5`, `libk5crypto`, `libkrb5support`, `libcom_err` (duas versões), `libkeyutils`, `libldap`, `liblber`, `libsasl2`, `libcrypt`. O SBOM do wheel nomeia só `keyutils-libs`, `libcom_err` e `cyrus-sasl-lib`, sem licença.

Licenças prováveis, **não verificadas por metadado**: libpq (PostgreSQL License), OpenSSL 3 (Apache-2.0), MIT Kerberos (estilo MIT), OpenLDAP (OpenLDAP Public License), Cyrus SASL (estilo BSD), libcom_err (estilo MIT) e **libkeyutils e libcrypt (LGPL-2.1 ou posterior, pelo projeto de origem)**. Ou seja, o wheel traz pelo menos mais duas bibliotecas LGPL além do próprio psycopg. O `THIRD_PARTY_NOTICES.md` hoje descreve o conjunto de forma genérica.

### 5.5 Imagens Docker e camadas

| Imagem | Uso | Entra no artefato? | Licenças relevantes |
|---|---|---|---|
| `python:3.12-slim` (estágio final) | Base de execução. Inspecionada: Debian 13 trixie, Python 3.12.16, **87 pacotes** | **Sim** | Python: PSF. Debian: 72 dos 87 pacotes declaram ao menos uma variante GPL ou LGPL no arquivo `copyright` (por exemplo bash, coreutils, grep, sed, tar, dpkg, apt e util-linux em GPL; libc6, libgmp e nettle em LGPL). 5 pacotes sem campo de licença legível |
| `python:3.12-slim` (estágio `python-deps`) com `uv==0.13.9` | Instala dependências | Não (só `/opt/venv` é copiado). `uv`: MIT OR Apache-2.0 (PyPI) | Permissiva |
| `node:24-slim` | Build do frontend | Não (só `dist/`) | Node: MIT. Camada Debian como acima |
| `postgres:17-alpine`, `postgres:17` | Serviço de CI e `scripts/test-postgres.sh` | Não | PostgreSQL License; a base Alpine inclui busybox (GPL-2.0); só testes |
| `bkimminich/juice-shop@sha256:2765a26d…` (v19.0.0) | Alvo do laboratório D-10 | Não (referência por digest em `lab/compose.yaml`; nada na imagem da VERITY) | Código MIT (seção 6.2) |
| `rhysd/actionlint`, `hadolint/hadolint`, `curlimages/curl` | Presentes no Docker local da máquina de desenvolvimento; **não referenciados** em workflow, script ou Dockerfile do repositório | Não | `hadolint` é GPL-3.0 pelo que se conhece do projeto (não verificado); ferramenta externa |

Distribuir uma imagem Debian implica distribuir programas GPL e bibliotecas LGPL do sistema, com seus avisos. É prática comum, mas a leitura literal de "nenhum componente sob copyleft" pode alcançar a imagem. **Nenhuma imagem base Python oficial resolve isso**: Alpine troca para busybox (GPL-2.0) e musl, e imagens distroless baseadas em Debian ainda trazem glibc (LGPL). A equipe não consegue remover o problema por escolha de base; só o esclarecimento do edital resolve (B-2).

### 5.6 Ferramentas de CI e desenvolvimento

| Ferramenta | Versão | Licença | Origem | Observação |
|---|---|---|---|---|
| `actions/checkout`, `actions/setup-node` | v7 | MIT (conhecimento do projeto; não verificado nesta rodada) | `.github/workflows/*.yml` | Executam no runner; nada vai ao artefato |
| `astral-sh/setup-uv` | v10.4.0 (por SHA) | MIT (não verificado) | idem | idem |
| `uv` | 0.13.9 (imagem), versão do `setup-uv` no CI | MIT OR Apache-2.0 | JSON do PyPI | Fora da imagem final |
| `ruff`, `mypy`, `pytest`, `httpx` | ver Apêndice A | MIT, MIT, MIT, BSD-3-Clause | metadados | Desenvolvimento |
| `pip-audit` | 2.10.1 via `uvx`, manual | Apache-2.0 (classificador no PyPI) | JSON do PyPI | Não está no lock |
| Vite, Vitest, jsdom, TypeScript 7.0.2 e demais | ver Apêndice C | MIT, Apache-2.0 etc. | lock e `node_modules` | Build e teste |
| `lightningcss` 1.33.0 | dependência direta do `vite` | **MPL-2.0** | lock; `node_modules/lightningcss/LICENSE` | Roda na compilação do CSS. O código do Vite o usa para minificar CSS, mas não conferi qual minificador está ativo. O MPL-2.0 vale para os arquivos do `lightningcss`, não para o CSS gerado |

### 5.7 Blockchain, criptografia e dados de terceiros no repositório

| Item | Licença | Origem da informação | Integra produto? |
|---|---|---|---|
| `cryptography` 50.0.2 (Ed25519: só verificação no backend; assinatura no signer) | Apache-2.0 OR BSD-3-Clause | metadados; `LICENSE.APACHE` e `LICENSE.BSD` | Sim |
| `pycryptodome` 4.5.0 (só `Crypto.Hash.keccak`) | BSD-2-Clause AND Unlicense AND MIT | metadados; `LICENSE.rst` | Sim |
| Bibliotecas EVM (web3, eth-*) | Nenhuma no repositório | `uv.lock`, `pyproject.toml` | n/a |
| Anvil/Foundry | Não usado em scripts, CI, Dockerfile nem lock | busca no repositório | n/a (plano; ADR-0005) |
| Dados Unicode 15.0.0 (`confusables.txt`, `Scripts.txt`, `ScriptExtensions.txt`, `PropertyValueAliases.txt`) | Unicode License v3 (permissiva) | `UNICODE-LICENSE.txt`, `SOURCES.md` | Sim (runtime) |
| Vetores WPT (`urltestdata.json`, `toascii.json`) | BSD-3-Clause | `UPSTREAM-LICENSE.md` | Só testes |
| `IdnaTestV2.json` | Unicode License v3 | `SOURCES.md` | Só testes |
| Vetores JCS (cyberphone) | Apache-2.0 | `LICENSE-2.0.txt` | Só testes |
| Vetores Wycheproof Ed25519 | Apache-2.0 | `UPSTREAM-LICENSE` | Só testes |
| `deploy/registry/*.json` | Dados sintéticos da própria equipe | n/a | Sim |

### 5.8 Ativos de terceiros

| Ativo | Licença ou termos | Observação |
|---|---|---|
| 10 PNGs da Lina (`apps/frontend/src/assets/lina/`) | **Termos próprios do kit do Hacklab**, não MIT (`LEIA-ME.txt`) | Permitem o uso da Lina em telas, boas-vindas, mensagens de ajuda, vídeo e apresentação, mantendo proporções e cores. O texto **não diz nada sobre redistribuição em repositório público nem na imagem Docker**. Não é copyleft; é a pendência P-3 |
| `apps/frontend/public/favicon.svg` | Sem fonte externa identificada no repositório | Declarar autoria (P-4) |
| Fontes e ícones externos | Nenhum | A busca por `@font-face`, links de CDN e imports de fonte não achou nada; o frontend usa fontes do sistema |

## 6. Pontos específicos pedidos

### 6.1 k6 (AGPL-3.0)

- **Licença:** AGPL-3.0, confirmada pela API de licença do GitHub (`grafana/k6`, SPDX `AGPL-3.0`).
- **Estado no repositório:** não está em `uv.lock`, `package-lock.json`, Dockerfile, workflows nem scripts. Existe só como plano em `docs/delivery/verification-engine-proposal.md` (seção 7.3 e etapa 9), `docs/testing/test-strategy.md` (seção "Testes de desempenho com k6") e `docs/architecture/decision-register.md` (D-PERF-1). A própria proposta já registra "AGPL-3.0, só no CI, sem incorporar ao produto".
- **Análise:** executar o k6 como programa externo contra a API não incorpora o k6 ao produto, então a licença dele não se aplica ao código da VERITY por esse uso. O risco é de leitura do edital (ferramenta AGPL no repositório e no CI pode ser lida como "componente da solução") e de scripts de teste que importam módulos do k6, cuja condição de obra derivada é discutível. Sem o texto do edital, não há como afirmar nenhuma das duas leituras.
- **Recomendação:** não introduzir o k6. Trocar o plano por ferramenta permissiva. **Locust (MIT, Python, confirmado pela API do GitHub)** combina com a pilha atual. Outras ferramentas permissivas conhecidas (oha, autocannon, Vegeta) não tiveram a licença verificada nesta rodada. Atualizar os três documentos antes da submissão (P-2).

### 6.2 OWASP Juice Shop

- **Código:** MIT (API de licença do GitHub, `juice-shop/juice-shop`). Imagem `v19.0.0` fixada por digest.
- **Uso:** alvo isolado do laboratório (`lab/compose.yaml`), em rede Docker `internal`. Nenhum código do Juice Shop está no repositório nem na imagem da VERITY.
- **Incerteza:** a imagem traz muitas dependências npm próprias, que não foram inventariadas. Como o contêiner não é distribuído com a solução, o risco perante 9.5 e 13.5 é baixo. Se a banca tratar o laboratório como parte da entrega, o inventário da imagem precisa ser feito (por exemplo, `docker create` e leitura do `node_modules`).
- **`lab/Dockerfile`:** instala `pytest` e `httpx` (e, por eles, `certifi`, MPL-2.0) em um executor de testes. É ferramenta, não produto.

### 6.3 OWASP ZAP

- **Licença:** Apache-2.0 (API de licença do GitHub, `zaproxy/zaproxy`).
- **Estado:** não é usado nem referenciado no repositório. Se entrar no laboratório, será ferramenta externa. Os add-ons do ZAP têm licenças próprias, que não foram verificadas.

### 6.4 ODbL dos conjuntos CVM/BCB

Resumo das obrigações, a partir do texto da ODbL 1.0 (opendatacommons.org):

- **Licença de dados, não de software.** A ODbL cobre direitos sobre o banco (copyright e direito sui generis) e contrato de uso. Não cobre o código que o processa, e a ODbL não dá base para exigir que o código da VERITY seja ODbL.
- **O ETL cria um "Derivative Database".** A definição inclui extrair parte substancial do conteúdo para um novo banco. `trust_reg_entities` e `trust_reg_staging` entram nisso.
- **Aviso em obras produzidas (4.3).** Usar publicamente um resultado de consulta (Produced Work) exige aviso associado, por exemplo "Contains information from <nome da base>, which is made available here under the Open Database License (ODbL)", com links. A descrição OpenAPI de `POST /api/v1/regulatory/lookups` cita a ODbL, mas **não verifiquei se o corpo da resposta traz o aviso**. Também não há tela para essa consulta hoje.
- **Share-alike (4.4).** Um Derivative Database usado publicamente deve ficar sob ODbL (ou licença compatível). A cláusula 4.4(c) trata um Produced Work publicado como uso público do banco derivado, enquanto 4.5(b) diz que gerar um Produced Work não cria Derivative Database. As duas cláusulas puxam em sentidos diferentes para uma API pública; a leitura segura exige revisão jurídica.
- **Acesso ao banco derivado (4.6).** Quem usa publicamente o banco derivado, ou um Produced Work dele, deve oferecer uma cópia legível por máquina do banco, ou um arquivo com as alterações, ou o método de obtê-las. O código aberto do ETL (`trust/infrastructure/regulatory/`) é um candidato a "método", mas isso também precisa de confirmação jurídica.
- **Uso interno (4.5c)** não aciona o share-alike.
- **Coleção (4.5a).** Um banco coletivo não precisa ser ODbL. As tabelas `trust_reg_*` já são separadas das tabelas próprias da VERITY, e a regra 4.4(d) pede que não se misture conteúdo incompatível no banco derivado. Manter assim.
- **Dados pessoais** ficam sob outras regras, que a ODbL apenas menciona. O ETL não ingere pessoas físicas.
- **Estado hoje:** nenhum dado das fontes está no repositório (os testes são sintéticos), no `dist/` ou na imagem. A base só existiria no PostgreSQL de quem rodar `publish`. Nada foi executado em produção.
- **Posição do edital:** se "reciprocidade obrigatória" inclui licença de dados com share-alike, a base derivada é afetada; se se limita a componentes de software, não é. É o ponto B-2 e a condição de B-3.
- **Contenção enquanto isso:** não executar o workflow em modo `publish` contra o banco da demonstração publicada até B-2 e B-3 serem decididos. O modo `dry-run` (SQLite temporário) não cria nada persistente.
- Os conjuntos têm licença ODbL declarada nos metadados dos portais (CKAN `odc-odbl`, conferidos em 2026-12-02 e 2026-12-03; ver `docs/domain/regulatory-sources.md`). Fundos, agentes autônomos, BCBase e STR/Pix **não** têm licença confirmada e não são ingeridos.

### 6.5 Dependências transitivas

- **Python:** nenhuma dependência transitiva introduz copyleft na execução além do par `psycopg` e `psycopg-binary` (que é direto, via `psycopg[binary]`). `certifi` e `pathspec` (MPL-2.0) chegam por `httpx` e `mypy`, só no grupo `dev`.
- **npm:** a única cadeia MPL-2.0 é `vite` → `lightningcss` (mais 11 pacotes de binário de plataforma, todos opcionais). Em execução (o que vai ao navegador), só React, React DOM e Scheduler (MIT).
- **Imagem:** o copyleft transitivo relevante é o do sistema operacional base (seção 5.5) e o das bibliotecas nativas do wheel (seção 5.4).
- A varredura de texto nos arquivos de licença achou menções a GNU e Mozilla em `librt`, `mypy` e `typing_extensions`. São textos históricos da licença do Python ("GPL-compatible", "previously distributed under the GNU General Public License") e não alteram a licença do pacote. As demais ocorrências são `psycopg`, `psycopg-binary` (LGPL), `certifi`, `pathspec` e `lightningcss` (MPL).

## 7. Ações recomendadas

### B-1: `psycopg` e `psycopg-binary` (LGPL-3.0-only)

**Decidido em 2026-12-03: opção 2 (manter e documentar)**, com base no esclarecimento da seção 0. A troca de driver não será feita. As opções abaixo ficam como registro.

Opções avaliadas:

1. **Trocar por driver permissivo (recomendada).** `pg8000` 1.31.7 (BSD-3-Clause, Python puro; JSON do PyPI), com `scramp` (MIT-0), `asn1crypto` (MIT) e `python-dateutil` (BSD-3-Clause segundo o metadado atual; conferir a versão que o lock fixar). Elimina também as bibliotecas nativas embutidas. Efeitos a tratar antes de decidir, **não testados**:
   - O `pg8000` não lê `sslmode=` e `channel_binding=` da URL como o libpq. A URL do Neon (D-DEPLOY-2) usa os dois, então a normalização de URL em `shared/config.py` e a criação do engine precisam passar um `ssl_context`.
   - A versão 1.31.7 foi publicada em 2026-11-29, depois do `exclude-newer` de 2026-11-21 do lock. É preciso fixar uma versão anterior ao corte ou mover o corte (decisão de segurança da cadeia de suprimentos).
   - Reexecutar a suíte PostgreSQL (`scripts/test-postgres.sh`) e o `scripts/smoke-image.sh`. Atualizar o ADR-0018 e o Q-LIC-1.
   - `psycopg` sem o extra `binary` não resolve: exige `libpq` do sistema, e a `libpq5` do Debian puxa bibliotecas LGPL.
2. **Manter e documentar**, só se a organização confirmar por escrito que LGPL-3.0 usada como biblioteca, sem modificação e substituível, não é "reciprocidade obrigatória". Exigiria também o texto da LGPL e os avisos das bibliotecas nativas no `THIRD_PARTY_NOTICES.md`.
3. Não recomendado: `asyncpg` (Apache-2.0), por exigir mudar o acesso a banco para assíncrono.

### B-2: pergunta formal à organização

**Respondida em 2026-12-03** quanto às perguntas 1 (LGPL; MPL só em ferramentas) e 3 (ferramentas fora do produto); ver seção 0. As perguntas 2 (sistema operacional da imagem), 3 (ODbL) e 4 não foram tratadas na resposta. Guardar a comunicação recebida junto com os documentos da submissão.

Perguntas enviadas:
1. LGPL-3.0 e MPL-2.0 usadas como biblioteca, sem modificação, contam como "reciprocidade obrigatória"?
2. A vedação alcança o sistema operacional da imagem de contêiner (Debian com GPL e LGPL), ou só bibliotecas e frameworks incorporados ao código?
3. A vedação alcança licenças de dados com share-alike (ODbL) para dados consumidos em execução, e ferramentas de teste executadas fora do produto (por exemplo, AGPL em CI)?
4. Um aviso de atribuição e uma lista de terceiros no repositório bastam como declaração do item 9.5?

### B-3: ODbL

1. Decidir entre não publicar a base na demonstração (só `dry-run`) ou publicar com política ODbL: aviso 4.3 nas respostas e telas, caminho para entregar o arquivo de alterações ou o método conforme 4.6, base derivada separada das tabelas da VERITY.
2. Fazer a revisão jurídica da leitura de 4.4(c) e 4.5(b) para uma API pública.
3. Se publicar, acrescentar o aviso às respostas de `/regulatory/lookups` e a qualquer tela futura (mudança de código, fora desta etapa).

Atualização em 2026-12-05 (D-ODBL-1, decisão do responsável pelo projeto): a VERITY adota a ODbL 1.0 para a base derivada CVM/BCB, separada da base principal.
- Implementado: aviso 4.3 em `/regulatory/lookups`, no roteador e na rota principal; pacote público da base derivada com manifesto, base inteira, método de geração e aviso (`GET /api/v1/regulatory/derived-database` e `.../package.zip`).
- Itens 1 e 3 acima: atendidos pela decisão e pela implementação.
- Item 2 (revisão jurídica de 4.4(c) e 4.5(b)) continua pendente, junto com os pontos listados em `docs/compliance/odbl-cvm-bcb-matrix.md`.
- A fonte continua desligada no roteador e o ETL não roda em `publish` em produção.

### Pendências não bloqueantes

| ID | Pendência | Ação |
|---|---|---|
| P-1 | `THIRD_PARTY_NOTICES.md` não lista `python:3.12-slim`, `node:24-slim`, `postgres:17-alpine`, `uv` nem os 87 pacotes Debian (a matriz já aponta isso em S-09) | Acrescentar seção "Imagens base" com os avisos, depois da resposta de B-2 |
| P-2 | k6 em `verification-engine-proposal.md` (7.3 e etapa 9), `test-strategy.md` e D-PERF-1 | Trocar por Locust (ou outra ferramenta permissiva verificada) ou registrar a decisão sobre AGPL |
| P-3 | Termos da Lina para repositório público e imagem Docker | Pedir confirmação ao Hacklab, ou manter só no artefato de demonstração e não redistribuir os PNGs fora dele |
| P-4 | Autoria do `favicon.svg` e declaração de conteúdo gerado por IA (item 9.4) | Declarar na originalidade |
| P-5 | Tags móveis `python:3.12-slim`, `node:24-slim`, `postgres:17-alpine` (o `uv` está fixado) | Fixar por digest para reproduzir o inventário |
| P-6 | Bibliotecas nativas do `psycopg-binary` sem licença verificada por metadado | Só relevante se B-1 optar por manter o driver |
| P-7 | Juice Shop e add-ons do ZAP sem inventário interno | Só se o laboratório for tratado como parte da entrega |
| P-8 | Public Suffix List (MPL-2.0) incorporada à imagem como arquivo de dados, sem modificação (D-06, 2026-12-05). O esclarecimento de 03/12/2026 cobriu MPL-2.0 só em ferramentas de desenvolvimento | **Resolvido** para o uso consultado (cópia estática, sem modificação, distribuída na aplicação publicada). Confirmação expressa da organização: "É permitido utilizar e distribuir a Public Suffix List sob MPL-2.0." Registrada pela equipe em 2026-12-05; data e canal da resposta não foram informados no registro. Ver seção 0 |

### Observação fora do escopo de licenças

`scripts/smoke-image.sh` confere `alembic_version = 0007_incident_related_ref` (atualizado em 2026-12-04, junto com a migration `0007`). Texto anterior: o script conferia `0005_trust_active_incidents` e falharia após a `0006_regulatory_registry`.

## 8. Como reproduzir

Nada abaixo altera o repositório.

```bash
# Python (em apps/backend ou signer)
uv sync --frozen
uv run --frozen python -c "import importlib.metadata as m; [print(d.metadata['Name'], d.metadata['Version'], d.metadata.get('License-Expression') or d.metadata.get('License')) for d in m.distributions()]"
uv export --frozen --no-hashes --no-dev --no-emit-project   # só execução

# npm (em apps/frontend)
npm ci --ignore-scripts
node -e "const l=require('./package-lock.json');for(const[k,v]of Object.entries(l.packages))if(k)console.log(k,v.version,v.license,v.dev?'dev':'prod')"

# Imagem
docker run --rm --entrypoint sh <imagem> -c 'dpkg-query -W; ls /opt/venv/lib/python3.12/site-packages'
```

## Apêndice A. Python do backend (41 instalados no Linux, mais 2 só de Windows)

Escopo "Produto" = presente em `uv export --no-dev` e no `/opt/venv` da imagem.

| Componente | Versão | Licença | Origem da informação | Classe | Escopo | Risco 9.5/13.5 | Ação |
|---|---|---|---|---|---|---|---|
| ada-url | 4.1.1 | Apache-2.0 | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| alembic | 1.20.1 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| annotated-doc | 0.0.7 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| annotated-types | 0.8.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| anyio | 4.16.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| ast_serialize | 0.13.1 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| certifi | 2026.11.20 | MPL-2.0 | Metadados do pacote instalado (.venv) | Copyleft fraco (MPL, por arquivo) | Ferramenta dev/CI | Baixo | Manter fora do artefato; sem modificação |
| cffi | 2.1.1 | MIT-0 | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| click | 8.5.1 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| fastapi | 0.165.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| h11 | 0.16.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| httpcore | 1.0.9 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| httpx | 0.28.1 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| idna | 3.20 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| iniconfig | 2.3.1 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| librt | 0.17.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| Mako | 1.4.3 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| MarkupSafe | 3.0.4 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| mypy | 2.4.1 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| mypy_extensions | 1.2.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| opentelemetry-api | 1.45.2 | Apache-2.0 | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| pathspec | 1.1.1 | MPL-2.0 | Metadados do pacote instalado (.venv) | Copyleft fraco (MPL, por arquivo) | Ferramenta dev/CI | Baixo | Manter fora do artefato; sem modificação |
| pluggy | 1.7.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| psycopg | 3.3.9 | LGPL-3.0-only | Metadados do pacote instalado (.venv) | Copyleft fraco | Produto (imagem) | **Alto** | Ver B-1 |
| psycopg-binary | 3.3.9 | LGPL-3.0-only | Metadados do pacote instalado (.venv) | Copyleft fraco | Produto (imagem) | **Alto** | Ver B-1 |
| pycparser | 3.12 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| pycryptodome | 4.5.0 | BSD-2-Clause AND Unlicense AND MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| pydantic | 2.14.4 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| pydantic-settings | 2.16.3 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| pydantic_core | 2.50.5 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| Pygments | 2.21.0 | BSD-2-Clause | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| pytest | 9.2.0 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| python-dotenv | 1.2.4 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| ruff | 0.17.6 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| SQLAlchemy | 2.1.9 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| starlette | 1.10.0 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| typing-inspection | 0.4.5 | MIT | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| typing_extensions | 4.16.0 | PSF-2.0 | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| uvicorn | 0.54.0 | BSD-3-Clause | Metadados do pacote instalado (.venv) | Permissiva | Produto (imagem) | Nenhum | - |
| colorama | 0.4.6 | BSD (classificador License :: OSI Approved :: BSD License) | JSON do PyPI (não instalado no Linux) | Permissiva | Só Windows (dev) | Nenhum | - |
| tzdata | 2026.6 | Apache-2.0 | JSON do PyPI (não instalado no Linux) | Permissiva | Só Windows (execução) | Nenhum | - |

## Apêndice B. Python do Offline Signer (15 pacotes)

| Componente | Versão | Licença | Origem da informação | Classe | Escopo | Risco 9.5/13.5 | Ação |
|---|---|---|---|---|---|---|---|
| ast_serialize | 0.13.1 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| cffi | 2.1.1 | MIT-0 | Metadados do pacote instalado (signer/.venv) | Permissiva | Offline Signer (execução, fora da imagem) | Nenhum | - |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | Metadados do pacote instalado (signer/.venv) | Permissiva | Offline Signer (execução, fora da imagem) | Nenhum | - |
| iniconfig | 2.3.1 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| librt | 0.17.0 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| mypy | 2.4.1 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| mypy_extensions | 1.2.0 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| pathspec | 1.1.1 | MPL-2.0 | Metadados do pacote instalado (signer/.venv) | Copyleft fraco (MPL, por arquivo) | Ferramenta dev/CI | Baixo | Manter fora do artefato; sem modificação |
| pluggy | 1.7.0 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| pycparser | 3.12 | BSD-3-Clause | Metadados do pacote instalado (signer/.venv) | Permissiva | Offline Signer (execução, fora da imagem) | Nenhum | - |
| Pygments | 2.21.0 | BSD-2-Clause | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| pytest | 9.2.0 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| ruff | 0.17.6 | MIT | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |
| typing_extensions | 4.16.0 | PSF-2.0 | Metadados do pacote instalado (signer/.venv) | Permissiva | Ferramenta dev/CI | Nenhum | - |

## Apêndice C. npm do frontend (138 pacotes do lock)

Escopo "Produto" = `dev: false` no lock (3 pacotes).

| Componente | Versão | Licença | Origem da informação | Classe | Escopo | Risco 9.5/13.5 | Ação |
|---|---|---|---|---|---|---|---|
| @babel/code-frame | 7.29.7 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @babel/helper-validator-identifier | 7.29.7 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @babel/runtime | 7.29.16 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @emnapi/core | 2.0.0-beta.2 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @emnapi/runtime | 2.0.0-beta.2 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @emnapi/wasi-threads | 2.2.0 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @exodus/bytes | 1.16.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @jridgewell/resolve-uri | 3.1.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @jridgewell/trace-mapping | 0.3.31 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @napi-rs/wasm-runtime | 1.2.6 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @oxc-project/types | 0.156.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @rolldown/binding-android-arm-eabi | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-android-arm64 | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-darwin-arm64 | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-darwin-x64 | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-freebsd-x64 | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-arm-gnueabihf | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-arm64-gnu | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-arm64-musl | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-ppc64-gnu | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-s390x-gnu | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-x64-gnu | 1.2.19 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-linux-x64-musl | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-openharmony-arm64 | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-wasm32-wasi | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-win32-arm64-msvc | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/binding-win32-x64-msvc | 1.2.19 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @rolldown/pluginutils | 1.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @testing-library/dom | 10.4.2 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @testing-library/react | 16.3.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @tybys/wasm-util | 0.10.5 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @types/aria-query | 5.0.4 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @types/chai | 5.2.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @types/deep-eql | 4.0.2 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @types/estree | 1.0.11 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @types/react | 19.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @types/react-dom | 19.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @typescript/typescript-aix-ppc64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-darwin-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-darwin-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-freebsd-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-freebsd-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-arm | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-loong64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-mips64el | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-ppc64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-riscv64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-s390x | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-linux-x64 | 7.0.2 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-netbsd-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-netbsd-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-openbsd-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-openbsd-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-sunos-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-win32-arm64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @typescript/typescript-win32-x64 | 7.0.2 | Apache-2.0 | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| @vitejs/plugin-react | 6.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @vitest/mocker | 5.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| @vitest/spy | 5.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| ansi-regex | 5.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| ansi-styles | 5.2.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| aria-query | 5.3.0 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| assertion-error | 2.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| bcp-47 | 2.1.2 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| bcp-47-match | 2.0.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| chai | 6.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| csstype | 3.2.4 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| data-urls | 8.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| decimal.js | 10.6.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| dequal | 2.0.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| detect-libc | 2.1.2 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| dom-accessibility-api | 0.5.16 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| entities | 9.0.0 | BSD-2-Clause | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| es-module-lexer | 2.3.2 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| estree-walker | 3.0.3 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| expect-type | 1.4.0 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| fdir | 6.5.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| fsevents | 2.3.3 | MIT | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| html-encoding-sniffer | 7.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| is-alphabetical | 2.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| is-alphanumerical | 2.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| is-decimal | 2.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| is-potential-custom-element-name | 1.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| js-tokens | 4.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| jsdom | 31.0.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| lightningcss | 1.33.0 | MPL-2.0 | package-lock.json e package.json em node_modules | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-android-arm64 | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-darwin-arm64 | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-darwin-x64 | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-freebsd-x64 | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-linux-arm-gnueabihf | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-linux-arm64-gnu | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-linux-arm64-musl | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 | package-lock.json e package.json em node_modules | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-linux-x64-musl | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-win32-arm64-msvc | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lightningcss-win32-x64-msvc | 1.33.0 | MPL-2.0 | package-lock.json (não instalado nesta plataforma) | Copyleft fraco (MPL, por arquivo) | Ferramenta de build/teste (binário opcional de plataforma) | Baixo | Dev apenas; não vai ao dist/ |
| lru-cache | 11.5.4 | BlueOak-1.0.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| lz-string | 1.5.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| magic-string | 1.4.5 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| nanoid | 3.3.20 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| obug | 3.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| parse5 | 8.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| parse5-parser-stream | 8.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| picocolors | 1.1.1 | ISC | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| picomatch | 4.0.7 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| postcss | 8.5.34 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| pretty-format | 27.5.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| punycode | 2.3.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| react | 19.3.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Produto (bundle do frontend) | Nenhum | - |
| react-dom | 19.3.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Produto (bundle do frontend) | Nenhum | - |
| react-is | 17.0.2 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| rolldown | 1.2.19 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| saxes | 6.0.0 | ISC | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| scheduler | 0.28.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Produto (bundle do frontend) | Nenhum | - |
| source-map-js | 1.3.0 | BSD-3-Clause | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| std-env | 4.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tinybench | 6.2.5 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tinyexec | 1.4.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tinyglobby | 0.2.17 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tldts | 7.6.4 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tldts-core | 7.6.4 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tough-cookie | 6.1.0 | BSD-3-Clause | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tr46 | 7.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| tslib | 2.9.1 | 0BSD | package-lock.json (não instalado nesta plataforma) | Permissiva | Ferramenta de build/teste (binário opcional de plataforma) | Nenhum | - |
| typescript | 7.0.2 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| undici | 8.14.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| vite | 8.3.8 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| vitest | 5.1.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| w3c-xmlserializer | 6.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| webidl-conversions | 8.0.1 | BSD-2-Clause | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| whatwg-mimetype | 5.0.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| whatwg-url | 17.3.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| why-is-node-running | 3.2.1 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| xml-name-validator | 5.0.0 | Apache-2.0 | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
| xmlchars | 2.2.0 | MIT | package-lock.json e package.json em node_modules | Permissiva | Ferramenta de build/teste | Nenhum | - |
