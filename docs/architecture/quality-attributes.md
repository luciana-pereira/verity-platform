# Atributos de qualidade — VERITY

- Status: **planned**. Nenhum critério abaixo foi medido. Não existem benchmarks nem resultados; os números são metas a validar, marcados como tal.
- Referências: `docs/architecture/blueprint.md` §9 a §14, `docs/product/product-brief.md`, `docs/testing/test-strategy.md`, `docs/security/threat-model.md`, `docs/architecture/c4.md`, `docs/architecture/deployment.md`, ADR-0004, ADR-0007, ADR-0009.
- Cada critério tem forma de verificação. Ele só muda de `planned` com evidência reproduzível (`docs/security/security-controls.md`). Rastreabilidade completa no Lote 9.

## Segurança
| ID | Critério verificável | Verificação |
|---|---|---|
| QA-SEC-01 | Toda falha técnica na verificação resulta em `UNABLE_TO_CONFIRM`; nenhuma resulta em `RECOGNIZED` | Teste parametrizado por `reason_code` da tabela de falhas de `trust-identity.md` |
| QA-SEC-02 | Nenhum artefato do frontend, imagem, log, evento ou resposta HTTP contém chave privada | Varredura de segredos no build e nos logs de teste |
| QA-SEC-03 | Toda rota administrativa rejeita requisição sem sessão, sem papel ou sem token CSRF | Teste de autorização por rota e papel |
| QA-SEC-04 | Documento com sequência menor que a marca d'água é rejeitado e a marca não muda | Teste de integração SQ-03 |
| QA-SEC-05 | O adaptador EVM recusa endpoint fora da allowlist e chain ID ≠ 31337 | Teste de integração |
| QA-SEC-06 | Alteração em qualquer registro de auditoria é detectada pelo verificador da cadeia até o último checkpoint | Teste que altera um registro e executa a verificação |
| QA-SEC-07 | Logs não contêm tokens, senhas, chaves ou texto de mensagem verificado | Teste de sanitização com valores sentinela |
| QA-SEC-08 | CI bloqueia vulnerabilidade crítica conhecida em dependência | Relatório de auditoria no pipeline |

## Disponibilidade e resiliência
Não há SLA; o objetivo é falhar de forma segura e visível.

| ID | Critério verificável | Verificação |
|---|---|---|
| QA-AV-01 | Com a fonte do registro indisponível e cache válido, a verificação continua; com cache expirado, retorna `UNABLE_TO_CONFIRM` (`CACHE_EXPIRED`) | Teste com relógio injetado |
| QA-AV-02 | Com o Anvil desligado, a análise estática continua e a simulação retorna `SIMULATION_UNAVAILABLE` | Teste de integração |
| QA-AV-03 | Com Trust indisponível, Transaction Intelligence marca contrapartes como `UNAVAILABLE` sem falhar a análise | Teste com porta falsa |
| QA-AV-04 | Toda chamada de I/O tem timeout configurado | Revisão de código e teste de timeout por adaptador |
| QA-AV-05 | Backup e restauração do banco documentados e executados uma vez antes da demo | Registro da execução |

## Desempenho
| ID | Critério | Verificação |
|---|---|---|
| QA-PF-01 | O usuário vê o resultado principal da verificação em até 10 segundos, do envio à renderização (`product-brief.md`) | Teste E2E cronometrado com dados sintéticos |
| QA-PF-02 | Meta a validar: p95 da rota de verificação ≤ 500 ms em `local-dev`, com registro sintético carregado | Medição registrada com hardware, volume de dados e comando |
| QA-PF-03 | Meta a validar: análise estática de transação ≤ 1 s em `local-dev`; simulação com timeout máximo configurado (P-TX-06, 5 s proposto e pendente de aprovação, Q-TX-3) | Medição registrada |
| QA-PF-04 | Limites de payload definidos e testados: URL ≤ 2048 caracteres (ADR-0010); texto de mensagem e calldata com limites P-TR-05 (`specs/trust-verification/design.md`) e P-TX-02 (`specs/transaction-intelligence/design.md`), propostos e pendentes de aprovação (Q-TR-5, Q-TX-3) | Teste de limite |

As metas QA-PF-02 e QA-PF-03 são propostas e podem ser revistas após a primeira medição. Resultados serão publicados com hardware, volume e comando usados.

## Escalabilidade
| ID | Critério | Verificação |
|---|---|---|
| QA-SC-01 | A documentação declara que o MVP roda em instância única (SQLite, rate limit local) e não afirma escala horizontal | Revisão de README e `deployment.md` |
| QA-SC-02 | O acesso a dados passa por repositórios, sem SQL específico do SQLite fora de `infrastructure` | Teste de arquitetura |
| QA-SC-03 | A migração para PostgreSQL exige ADR próprio com evidência de necessidade (ADR-0004, ADR-0001) | Revisão |

## Manutenibilidade
| ID | Critério | Verificação |
|---|---|---|
| QA-MT-01 | Regras de dependência DR-01 a DR-05 (`c4.md`) aplicadas | Teste de arquitetura no CI |
| QA-MT-02 | Domínio testável sem framework, banco ou rede | Testes unitários de domínio sem fixtures de infraestrutura |
| QA-MT-03 | Lint e typecheck sem erros no backend e no frontend (`strict`) | CI |
| QA-MT-04 | Toda mudança arquitetural é registrada em ADR ou em `docs/architecture/decision-register.md` | Revisão de cada entrega |
| QA-MT-05 | Regras de risco, ABIs e playbook versionados como dados, não espalhados no código | Revisão |

Cobertura de testes é indicador e não substitui asserções relevantes (`blueprint.md` §13).

## Observabilidade
| ID | Critério | Verificação |
|---|---|---|
| QA-OB-01 | Toda requisição e todo evento carregam `request_id`/correlation ID | Teste que segue uma requisição até o evento |
| QA-OB-02 | Logs estruturados com nível, contexto, caso de uso e resultado, sem dados sensíveis | Teste de formato e sanitização |
| QA-OB-03 | Contadores por estado de verificação e `reason_code`, por resultado de simulação e por falha de dependência | Teste que dispara cada caso e confere o contador |
| QA-OB-04 | Falha na reversão de snapshot do Anvil gera alerta operacional explícito | Teste com adaptador falso |

A ferramenta de métricas é escolhida na implementação; o MVP pode expor contadores em log estruturado sem novo serviço.

## Acessibilidade
| ID | Critério | Verificação |
|---|---|---|
| QA-A11Y-01 | Meta: WCAG 2.2 nível AA nas quatro telas principais, sem alegar conformidade sem auditoria | Verificação automatizada mais revisão manual registrada |
| QA-A11Y-02 | Todos os fluxos operáveis só com teclado, com foco visível | Roteiro de teste manual e E2E |
| QA-A11Y-03 | Estado de verificação comunicado por texto e ícone, nunca só por cor | Revisão de componentes |
| QA-A11Y-04 | Contraste adequado nos temas claro, escuro e alto contraste | Verificação de tokens |
| QA-A11Y-05 | Resultados anunciados a leitores de tela (região live) | Teste com leitor de tela registrado |

## Internacionalização
| ID | Critério | Verificação |
|---|---|---|
| QA-I18N-01 | Toda string visível vem de catálogo pt-BR, en ou es | Verificação de chaves ausentes no CI |
| QA-I18N-02 | Identificadores de estado e `reason_codes` nunca são traduzidos; só o texto exibido muda (ADR-0009) | Teste de contrato |
| QA-I18N-03 | Mensagens da Lina e textos de estado têm revisão humana registrada por idioma (ADR-0007) | Registro de revisão |
| QA-I18N-04 | Datas e números formatados pela localidade; valores de token formatados a partir de inteiros, sem `float` | Teste unitário de formatação |

## Sustentabilidade (Lote 7, aprovado; decisão Q-SUS-1)
Atributos de qualidade, sem novo contexto de domínio. **Todos os valores são metas propostas e nenhum foi medido**; um indicador só muda de estado com medição registrada (comando, ambiente, data e resultado). Regras:
- Tempo de CPU é indicador de custo computacional e **não** é apresentado como consumo de energia.
- Nenhuma estimativa de energia ou carbono é divulgada sem método validado.
- Eficiência nunca remove controle de segurança: verificação de assinatura, auditoria, rate limiting e validações permanecem obrigatórios.

### Ambiental
| ID | Indicador | Meta proposta | Critério de aceite | Verificação |
|---|---|---|---|---|
| QA-SUS-01 | Verificações Ed25519 por requisição de verificação | Assinatura verificada só na atualização do registro, nunca por consulta (índice CQ-01) | Em carga sintética, verificações Ed25519 = número de atualizações aceitas | Contadores em teste de integração |
| QA-SUS-02 | Registros individuais por verificação pública | Zero; só contadores agregados (CN-31) | Esquema sem tabela de consultas; teste confirma ausência | Inspeção e teste |
| QA-SUS-03 | Artefatos de evidência duplicados | Zero (armazenamento por hash) | Upload repetido não cria segundo arquivo | Teste |
| QA-SUS-04 | Retenção de logs e sessões | Dentro de P-SEC-12 e P-SEC-13 (pendentes em Q-DM-1) | Expurgo remove dados vencidos | Teste com relógio injetado |
| QA-SUS-05 | JavaScript inicial do frontend | Orçamento de tamanho definido na fatia de frontend | Build falha acima do orçamento | Relatório de build |
| QA-SUS-06 | Atualização automática em segundo plano no navegador | Nenhuma; atualização por ação do usuário | Revisão e teste de rede sem requisições periódicas | Teste E2E |
| QA-SUS-07 | Recursos ociosos | Anvil limitado (P-TX-12), ausente na demo pública; instância única | Configuração conferida | Inspeção |
| QA-SUS-08 | Custo computacional por operação | Tempo de CPU por rota registrado para análise futura; sem conversão para energia | Histograma disponível nas métricas | Teste de métricas |
| QA-SUS-09 | Uso de blockchain | Nenhuma blockchain pública no MVP; Anvil só local; ancoragem pública fora do MVP (ADR-0005, decisão Q-BC-1) | Nenhuma configuração aponta para rede pública | Teste de allowlist (SC-20) |

### Social
| ID | Indicador | Meta proposta | Critério de aceite | Verificação |
|---|---|---|---|---|
| QA-SUS-10 | Acessibilidade | WCAG 2.2 AA (Q-QA-1), sem alegar conformidade sem auditoria | QA-A11Y-01 a 05 atendidos | Ferramenta automática e revisão manual |
| QA-SUS-11 | Linguagem simples | Média de até 20 palavras por frase nas mensagens de estado; termo técnico sempre explicado | Checklist aprovado em revisão humana por idioma | Contagem automática e revisão |
| QA-SUS-12 | Compreensão | Teste com usuários de diferentes níveis de familiaridade financeira e tecnológica; número de participantes e protocolo a definir | Resultado registrado só após execução | Protocolo de teste |
| QA-SUS-13 | Internacionalização | 100% das chaves em pt-BR, en e es | CI sem chave ausente | QA-I18N-01 |
| QA-SUS-14 | Transparência sobre limites | 100% dos resultados com limite, versão e horário | Teste de componente | Teste |
| QA-SUS-15 | Acesso em condições limitadas | Verificação usável em 360 px e em rede lenta simulada | E2E com limitação de rede | Teste E2E |

### Governança
| ID | Indicador | Meta proposta | Critério de aceite | Verificação |
|---|---|---|---|---|
| QA-SUS-20 | Ações administrativas auditadas | 100% | Cada rota administrativa gera registro na cadeia | Teste de autorização com conferência da auditoria |
| QA-SUS-21 | Dados pessoais em logs | Zero | Teste com valores sentinela | QA-SEC-07 |
| QA-SUS-22 | Integridade de evidências | 100% das reconferências de hash corretas nos testes | Divergência sempre detectada | Teste de custódia (SC-35) |
| QA-SUS-23 | Decisões com responsável e data | 100% das questões decididas | Registro de decisões conferido | Revisão |
| QA-SUS-24 | Dupla aprovação | 100% das publicações normais | Teste de mesma pessoa rejeitado | SC-05 |

## Questões abertas
- **Q-QA-1 (decidida):** WCAG 2.2 AA é a meta de projeto; não é alegação de conformidade.
- **Q-QA-2 (decidida):** as metas de 500 ms (QA-PF-02) e 1 s (QA-PF-03) permanecem hipóteses até serem medidas.
