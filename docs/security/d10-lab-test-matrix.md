# Matriz de testes de segurança do D-10

Rastreabilidade entre os requisitos de segurança do Desafio 10, os testes do laboratório isolado e as defesas da VERITY.

- Workflow: `.github/workflows/security-lab.yml`.
  - Job `lab`: Juice Shop isolado.
  - Job `regression`: defesas da VERITY.
  - Job `report`: relatório. O relatório e as evidências saem como artifacts `d10-security-report`, `d10-lab-evidence` e `d10-regression-evidence`.
- Gerador do relatório: `lab/report.py`, usando só a biblioteca padrão e os arquivos JUnit.
- **Alvo:** OWASP Juice Shop, **aplicação de treinamento** deliberadamente vulnerável, v19.0.0, imagem `bkimminich/juice-shop@sha256:2765a26de7647609099a338d5b7f61085d95903c8703bb70f03fcc4b12f0818d`. Ele não faz parte da VERITY: não entra na imagem, na demo pública nem no código da aplicação.
- **Esclarecimento da organização (03/12/2026):**
  - o laboratório vulnerável continua isolado e não precisa ser publicado nem executável pelo avaliador;
  - a demo pública mostra a aplicação funcional;
  - relatórios, testes e evidências devem estar no repositório público e nos detalhes do projeto;
  - publicar o código vulnerável é opcional. Este repositório não contém código do Juice Shop, só a referência à imagem.
- **Resultado obtido.** Vem da reprodução local dos mesmos passos do workflow, em 2026-12-03, com Docker 29.7.2 e a imagem do alvo fixada por digest. **Não há evidência acessível de execução no GitHub Actions**, nem dos artifacts. Os arquivos citados na coluna "Evidência" (`lab.xml`, `backend.xml`, `frontend.xml`, `isolation.txt`, `secret-scan.txt`) são gerados pelo workflow e ainda não estão versionados: pendentes de obtenção.
  - Total da execução local: 194 casos, 194 aprovados.
  - Detalhe: 13 no laboratório, 178 regressões do backend, 3 regressões do frontend e a varredura de segredos sem achado.
- **Como ler os resultados.** No alvo, "aprovado" significa que a falha conhecida do Juice Shop foi **reproduzida**. O código do Juice Shop é de terceiros e não é corrigido. A correção é a defesa equivalente da VERITY, comprovada pelo teste de regressão.
- **Limite do texto.** Nada aqui declara conformidade com o OWASP ASVS, que serve só como catálogo de referência. Requisito sem teste executado aparece como "não coberto".

## Pré-condições comuns

| Contexto | Pré-condição |
|---|---|
| Laboratório | Imagem `bkimminich/juice-shop@sha256:2765a26d…` (v19.0.0) criada pelo próprio workflow.<br>Rede Docker `internal`, sem rota de saída e sem portas publicadas, conferida antes dos testes (`isolation.txt`).<br>Dados de demonstração do próprio Juice Shop (`NODE_ENV: ci`) e payloads públicos.<br>Nenhum segredo, banco ou serviço da VERITY.<br>A guarda de `lab/tests/conftest.py` só aceita o host `juice-shop`. |
| VERITY | Banco SQLite temporário por teste, sem rede externa e sem segredo.<br>Nada é executado contra a aplicação publicada. |

## Requisitos

| ID | Requisito | Cenário de teste | Execução | Resultado esperado | Resultado obtido (local, 2026-12-03) | Evidência | Correção relacionada | Teste de regressão |
|---|---|---|---|---|---|---|---|---|
| D10-SEC-00 | Isolamento do laboratório | Rede e portas do alvo.<br>Guarda que recusa qualquer outro alvo (`localhost`, `127.0.0.1`, a URL publicada da VERITY, IP privado, domínio parecido, vazio) antes de conectar. | Passo "Confere o isolamento" e `lab/tests/test_lab_guard.py` | `internal=true` e nenhuma porta publicada.<br>Todo alvo diferente de `juice-shop` é recusado. | `internal=true`, portas: nenhuma.<br>8 de 8 aprovados. | `isolation.txt`, `lab.xml` | Teste da guarda criado nesta entrega (antes não havia) | `test_lab_guard.py` |
| D10-SEC-01 | Autenticação e bypass de autenticação | **Alvo (LAB-001):** login com `' OR 1=1--` no e-mail.<br>**VERITY:** a única API sem autenticação (admin de incidentes) não é montada sem opção explícita e é recusada em `demo-public`. | `test_lab_001_sql_injection_login.py`<br>`test_incident_response_api.py` e `test_config.py` | **Alvo:** token emitido sem senha (falha reproduzida); controle negativo sem payload recusado.<br>**VERITY:** rota ausente por padrão e configuração pública recusada. | **Alvo:** 2 de 2 (falha reproduzida, controle negativo ok).<br>**VERITY:** 3 de 3. | `lab.xml`, `backend.xml` | A VERITY **não tem autenticação** (ADR-0011 `PLANNED`), então não há fluxo de login próprio a proteger. A defesa é não publicar rota sem autenticação. | `test_the_admin_api_is_not_mounted_unless_explicitly_enabled`<br>`test_the_application_refuses_to_start_publicly_with_the_unauthenticated_admin_api`<br>`test_incident_admin_api_cannot_be_enabled_in_the_public_demo` |
| D10-SEC-02 | SQL injection | **Alvo:** LAB-001.<br>**VERITY:** payloads de SQL injection como valor de canal, texto de mensagem e endereço de transação. Também a inspeção do código que monta SQL. | `test_lab_001_*`<br>`test_sql_injection_regression.py` | **Alvo:** falha reproduzida.<br>**VERITY:** banco inalterado, sem erro de banco na resposta, nenhuma função monta SQL interpolando parâmetro. | 21 aprovados (2 no alvo e o restante na VERITY). | `lab.xml`, `backend.xml` | Consultas parametrizadas e ORM (SQLAlchemy). Não houve mudança de código: a defesa já existia (`lab/findings/LAB-001.md`). | `test_sql_injection_regression.py` (4 testes, alguns parametrizados) |
| D10-SEC-03 | Validação de entrada e saída | **Alvo (LAB-002):** comentário de feedback com script, gravado e devolvido sem sanitização (com controles negativos).<br>**VERITY:** o mesmo payload exibido como texto, nenhum componente com `dangerouslySetInnerHTML`, corpo acima do limite com 413. | `test_lab_002_persisted_xss_feedback.py`<br>`xss_regression.test.tsx`<br>`test_http_hardening.py` (limite de corpo) | **Alvo:** falha reproduzida.<br>**VERITY:** nenhuma tag do payload vira elemento e o corpo grande é recusado antes do processamento. | **Alvo:** 3 de 3.<br>**Frontend:** 3 de 3.<br>**Limite de corpo:** 2 de 2. | `lab.xml`, `frontend.xml`, `backend.xml` | Renderização de texto pelo React, sem HTML do usuário.<br>Esquemas Pydantic com `extra="forbid"` e limites.<br>Corpo máximo de 128 KiB.<br>Não houve mudança de código (`lab/findings/LAB-002.md`). | `xss_regression.test.tsx`<br>`test_a_declared_oversized_body_gets_413`<br>`test_an_oversized_chunked_body_without_content_length_gets_413` |
| D10-SEC-04 | Rate limiting | **VERITY:** 31ª verificação no minuto recebe 429, cabeçalho forjado não escapa do limite, conexões novas atrás da borda do Render. **Sem teste no alvo.** | `test_http_hardening.py` | 429 consistente e sem vazamento. Limite não contornável por `X-Forwarded-For`. | 3 de 3 nos casos mapeados. O arquivo inteiro também passou. | `backend.xml` | Janela deslizante por cliente (D-TR-11, D-HTTP-2). Contador local ao processo: vale para instância única. | `test_the_31st_verification_in_a_minute_gets_429` e os dois testes de evasão |
| D10-SEC-05 | Proteção de segredos | **VERITY:** varredura de segredos na árvore e no histórico, redação de segredos nos logs, chave privada nunca carregada. **Sem teste no alvo** (não há achado de segredo no código de treino). | `scripts/scan-secrets.py`<br>`test_scan_secrets.py`, `test_logging.py`, `test_config.py` | Nenhum achado. Segredos mascarados. Caminho de chave privada recusado. | Varredura sem achado (árvore e histórico); 43 casos aprovados. | `secret-scan.txt`, `backend.xml` | Segredos só em variáveis de ambiente e GitHub Secrets.<br>`render.yaml` com `sync: false`. | Mesmos testes |
| D10-SEC-06 | Tratamento seguro de erros | **VERITY:** erro inesperado vira 500 genérico, 429 sem detalhes, falha de banco sem vazar a mensagem. **Sem teste no alvo.** | `test_http_hardening.py`, `test_database_failure.py` | Nenhum detalhe interno, rastreamento de pilha ou mensagem do banco na resposta. | 3 de 3. | `backend.xml` | Handler genérico (D-HTTP-1). Falha de banco vira `UNABLE_TO_CONFIRM` (D-DB-2). | Mesmos testes |

## Prova das correções (achado → correção → reteste)

| Achado | 1. Reprodução controlada | 2. Comportamento vulnerável | 3. Correção ou defesa equivalente | 4. Regressão automatizada | 5. Reteste |
|---|---|---|---|---|---|
| LAB-001 (CWE-89) | `test_lab_001_sql_injection_login.py` no Juice Shop isolado; aprovado localmente em 2026-12-03 | `POST /rest/user/login` com `' OR 1=1--` devolve token sem senha válida; o controle negativo sem payload é recusado | VERITY: consultas parametrizadas e ORM; API sem autenticação nunca publicada. Juice Shop: não corrigido (terceiros) | `test_sql_injection_regression.py` (os mesmos payloads de SQL injection em canal, mensagem e endereço) | Aprovado localmente em 2026-12-03 (`backend.xml`) |
| LAB-002 (CWE-79) | `test_lab_002_persisted_xss_feedback.py`; aprovado localmente em 2026-12-03 | o comentário com script é gravado e devolvido sem sanitização pela API | VERITY: React renderiza texto; nenhum `dangerouslySetInnerHTML`. Juice Shop: não corrigido | `xss_regression.test.tsx` (o mesmo payload) | Aprovado localmente em 2026-12-03 (`frontend.xml`) |

**Situação do requisito "correções demonstradas por testes": parcial.** Isto é prevenção comprovada por regressão, não correção de código demonstrada. Em 2026-12-01 houve uma prova "falha antes, passa depois" introduzindo a falha numa cópia em `/tmp` (`lab/findings/LAB-001.md` e `LAB-002.md`, seção A.7), mas os scripts usados estão fora do repositório e a prova não é reproduzível a partir dele.

Limitação: as defesas da VERITY existiam antes dos achados, então não há uma versão vulnerável da VERITY para mostrar "falha antes". A "falha antes" é a reprodução no Juice Shop (coluna 1), feita na cópia isolada criada pelo workflow. Nenhuma execução anterior é declarada além das registradas aqui. Não há outros achados além de LAB-001 e LAB-002.

## Não coberto (não declarar como concluído)

- Acesso a outro perfil e sessão expirada (matriz L-09 e L-15). A VERITY não tem autenticação, e não existe achado no alvo sobre esses temas.
- Teste de carga controlado (L-14).
- Prova "falha antes, passa depois" das correções. As defesas já existiam antes dos achados, então não há versão vulnerável da VERITY para comparar (L-07).
- Execução do workflow no GitHub Actions e artifacts `d10-security-report`, `d10-lab-evidence` e `d10-regression-evidence`: sem evidência acessível (pendentes de obtenção).
