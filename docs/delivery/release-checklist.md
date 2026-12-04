# Checklist geral do Desafio 10 (D-10) e da submissão

**Norma vigente:** Edital nº 01/2026 - Hacklab Glina, **Versão 2, revisada em 30/11/2026** (itens 4.5, 9.2, 9.2-A, 9.4, 9.5, 13.5, 20.2 e Anexos I e III). A Versão 2 substitui a Versão 1 (19/10/2026) e a revisão de 27/11; nada da Versão 1 vale como regra. Material de apoio: `10-guia.md` (guia do D-10).

**Regra do laboratório (item 4.5, item 20.2 e Anexo I, D-10):** A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado.

A organização não fornece sistema para os testes e não há laboratório oficial a procurar, a solicitar ou a registrar como bloqueio. Testar qualquer sistema fora do laboratório da equipe é motivo de desclassificação (itens 4.5 e 18.1, ix).

**Prazos:** meta interna 03/12/2026; limite oficial 04/12/2026 às 23h59 (Brasília), horário registrado pela Plataforma (item 9.3). O dia 04/12 é de conferência e submissão, não de desenvolvimento.

> **Atualização de 2026-12-03:** a situação vigente de cada requisito, com evidência, está em `docs/delivery/d10-completion-matrix.md`, que prevalece sobre os estados abaixo. Desde a redação deste checklist:
> - a demo foi publicada (Render e Vercel);
> - o registro sequência 3 está em `master`;
> - a LGPL foi autorizada pela organização (`docs/compliance/license-audit.md`, seção 0).

**Como ler:** cada linha usa uma categoria: `IMPLEMENTED_PENDING_VALIDATION`, `PARTIALLY_IMPLEMENTED`, `NOT_IMPLEMENTED`, `BLOCKED`, `VALIDATED` ou `PLANNED`. **Nenhuma linha está `VALIDATED`**: não há, nesta data, execução registrada dos testes. Marcar uma caixa só vale com evidência (comando, resultado, commit). O detalhe por requisito, as fontes e o plano estão em `docs/delivery/d10-completion-matrix.md` e `docs/delivery/d10-plan-until-2026-12-03.md`.

## A. Itens eliminatórios (item 9.2-A)

- [ ] (a) Repositório público no GitHub, com a branch final publicada. `NOT_IMPLEMENTED`: o trabalho atual está em alterações locais não commitadas; precisa de commit, push e merge decididos pela equipe.
- [ ] (a) Demo pública aberta no navegador, sem instalar, configurar, cadastrar ou fazer login. `PARTIALLY_IMPLEMENTED`: arquivos de publicação existem (`Dockerfile`, `render.yaml`, `apps/frontend/vercel.json`); a publicação não foi conferida.
- [ ] (b) Link público do vídeo pitch de até 3 minutos **ou** de slides. `NOT_IMPLEMENTED`. Slides ou vídeo acima de 3 minutos não desclassificam e afetam a nota de Apresentação; sem link no campo do vídeo, a Plataforma não exibe o selo "Projeto enviado" e aplica-se o 9.2-A.
- [ ] (c) Todos os links públicos, abertos em aba anônima, até a divulgação do resultado. Vídeo pode ser não listado, nunca privado.
- [ ] (d) Sem baixar nada e sem conta obrigatória. O D-10 não exige login; qualquer acesso de demonstração deve vir pronto.
- [ ] (e) Nenhum palavrão ou linguagem ofensiva em texto, código, vídeo, áudio, slides ou demo.
- [ ] (f) Todos os campos do item 9.2 preenchidos e selo "Projeto enviado" exibido.

## B. Campos da página do projeto (item 9.2)

- [ ] Nome e resumo do projeto.
- [ ] Link do vídeo pitch ou dos slides.
- [ ] Link do código-fonte em repositório público.
- [ ] Link da demo (a Solução em funcionamento).
- [ ] Detalhes do projeto como documentação técnica: o que faz, como testar, tecnologias, testes realizados, limitações, dados fictícios e componentes de terceiros com licenças (`README.md`, `THIRD_PARTY_NOTICES.md`).
- [ ] Declaração de uso de IA, com ferramentas e finalidade (`README.md`, "Uso de IA no desenvolvimento").

## C. Originalidade, licenças e conduta (itens 9.4, 9.5 e 13.5)

- [ ] Declaração de originalidade e de licenças de terceiros (inclui conteúdo gerado por IA).
- [ ] Nenhum componente sob licença de reciprocidade obrigatória (copyleft). **Aberto:** `psycopg` e `psycopg-binary` são LGPL-3.0 e vão na imagem publicada. Decisão da equipe pendente (Q-LIC-1, `docs/architecture/decision-register.md`).
- [ ] Termos do kit da mascote Lina conferidos para repositório público (`apps/frontend/src/assets/lina/LEIA-ME.txt`).
- [ ] Segredos removidos do working tree e do histórico Git revisado (`scripts/scan-secrets.py`).

## D. Entregáveis do D-10 (Anexo I)

- [ ] Verificador "isto é oficial?" contra registro assinado. `IMPLEMENTED_PENDING_VALIDATION`; o registro de demonstração vence a cada 24 h (ver matriz, risco R-01).
- [ ] Decodificador de transações em português. `PARTIALLY_IMPLEMENTED` (análise estática; sem simulação).
- [ ] Relatório de falhas da cópia isolada do laboratório da equipe. `PARTIALLY_IMPLEMENTED` (LAB-001 e LAB-002).
- [ ] Correções com testes automatizados. `PARTIALLY_IMPLEMENTED`.
- [ ] Defesas de base: limite de requisições, validação de entrada, segredos fora do código. `IMPLEMENTED_PENDING_VALIDATION`.

## E. Critérios de avaliação (Anexo III)

- [ ] Impacto, Criatividade, Validação, Relevância e Apresentação (0 a 20 cada). Relevância ou Validação com média abaixo de 12 não classifica (item 11.2): a evidência de teste e a demo funcionando pesam aqui.
- [ ] Pontuação extra de 10 pontos pelo check-in na live de 27/11 (item 8.3): conferir na Plataforma se algum integrante fez o check-in; não é requisito de entrega.

## F. Verificação antes de enviar

- [ ] Aplicação publicada em URL acessível e testada em janela anônima, em desktop e celular.
- [ ] Demonstração usa somente dados sintéticos.
- [ ] Testes executados com resultados reproduzíveis (comando, ambiente, commit); só então a linha correspondente pode ser `VALIDATED`.
- [ ] README explica instalação, arquitetura, dependências, limitações e uso de IA.
- [ ] Evidências incluem commit, comandos, resultados e capturas sem dados sensíveis.
- [ ] Créditos e licenças de bibliotecas e mascote corretos.
- [ ] Pitch de até 3 minutos ensaiado e dentro do limite.
- [ ] Não afirmar que laboratório, teste, auditoria ou controle foi concluído sem evidência. Não declarar certificação ou conformidade com o OWASP ASVS: ele é só catálogo de referência.
- [ ] Os fluxos dependentes de `Q-SEC-1..4`, `P-TR-09` e `Q-TR-4/5` continuam identificados como pendentes e não são apresentados como concluídos.