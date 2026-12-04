# ADR-0027: Lina conversacional com Gemini (Fase 3)
- Status: Accepted (2026-12-04, pela responsável pelo produto, ao solicitar a Fase 3). A implementação foi testada localmente com provedor simulado. **Desligada por padrão.** A ativação em produção depende de decisão separada e não foi feita.
- Data: 2026-12-04
- Relacionados: ADR-0007 e ADR-0008 (emendas deste ADR), ADR-0020 (controles de saída), D-AI-1 (resumo da Fase 2).
- Numeração: o ADR-0026 está reservado ao Blockchain Reader (branch `feat/blockchain-reader`).

## Contexto
O chat da Lina do MVP escolhe uma resposta fixa por palavra-chave (ADR-0007). Ele não entende perguntas em linguagem natural, não guarda contexto e não sabe explicar a própria VERITY.

A Fase 2 (D-AI-1) já integrou o Gemini API Free, mas só para resumir códigos de um resultado. A Fase 3 pede uma assistente conversacional que use essa mesma integração.

A diferença decisiva é o conteúdo enviado. O resumo envia só códigos enumerados. A conversa envia texto livre da pessoa. Os termos do uso gratuito do Gemini permitem que o Google use o conteúdo para melhorar produtos e que pessoas o revisem, e pedem que não se envie informação pessoal ou sensível.

## Decisão
1. **Mesma integração.** A conversa usa a porta `EvidenceSummaryPort`, o adaptador `GeminiSummaryAdapter` e a configuração `GEMINI_*` da Fase 2. Os controles de saída (host fixo, TLS verificado, IP público fixado, 64 KiB, sem ferramentas) são os mesmos. O breaker e o orçamento de chamadas são as mesmas classes, com instâncias próprias. Não existe outro cliente HTTP, outra chave nem outro adaptador.
2. **Ativação dupla.** A IA na conversa exige `LINA_CHAT_AI_ENABLED=true` além de `GEMINI_API_ENABLED=true` e de uma configuração Gemini válida. Ligar o resumo não liga a conversa. O padrão é desligado, e um valor inválido também deixa desligado.
3. **Sem IA, o catálogo.** Desligada, mal configurada ou indisponível, a Lina responde pelo catálogo revisado do MVP (ADR-0007). Cada resposta informa:
   - `mode`: `AI` ou `CATALOG`;
   - `generated_by_ai`;
   - `ai_status`.
   Quando a IA está ligada mas falha, a interface avisa que a assistente com IA está indisponível e que o texto é a resposta fixa do catálogo. A resposta do catálogo nunca é apresentada como gerada pelo modelo.
4. **Decisões continuam determinísticas.** Um pedido para a Lina decidir autenticidade ou segurança é recusado pelo roteador determinístico antes de qualquer chamada ao modelo (`ai_status: NOT_USED`). O chat não lê nem escreve verificação, risco de transação, incidentes ou evidências. Um teste de arquitetura limita as importações a `trust.application.ports` e `trust.application.evidence_summary`.
5. **Contexto autorizado.** O modelo recebe um texto fixo sobre a VERITY (`lina_chat/domain/knowledge.py`, com versão). Ele é escrito por pessoas a partir do README e dos ADRs. A instrução manda responder só com base nele, admitir quando não sabe e perguntar quando a pergunta for ambígua.
6. **Memória.**
   - Histórico só em memória, por `conversation_id` aleatório (`secrets.token_urlsafe`) emitido pelo servidor.
   - Até 12 mensagens e 6000 caracteres por conversa.
   - Expira após 30 minutos sem uso; no máximo 500 conversas, e a mais antiga sai primeiro.
   - Um id desconhecido ou expirado abre uma conversa nova (`conversation_reset`).
   - Sem banco, sem cookie novo. Nada da conversa vira evidência.
7. **Privacidade.** Antes de sair para o modelo e antes de entrar no histórico, a mensagem passa por remoção determinística. Ela troca por marcadores: link, e-mail, CPF, CNPJ, telefone, cartão, carteira, hash de transação, dado hexadecimal, números de 6 ou mais dígitos e senhas, tokens e chaves. A resposta informa só as categorias removidas. Os logs registram só modo, estado, quantidade de categorias e duração.
8. **Prompt injection e saída não confiável.**
   - O histórico e a mensagem vão como dados JSON separados da instrução do sistema.
   - A resposta precisa ser o JSON `{"reply", "clarifying_question"}`, com até 1200 caracteres.
   - A resposta é descartada inteira (`REJECTED_OUTPUT`) quando tem campo extra, caractere de controle ou invisível, link, contato, documento, carteira, número longo ou o marcador interno das instruções.
   - O modelo não tem ferramentas nem execução de código.
9. **Tempo e limites.**
   - Timeout do provedor de 8 s e prazo absoluto de 9 s, abaixo dos 10 s do cliente web, sem nova tentativa.
   - Até 8 chamadas por minuto ao provedor e 2 simultâneas no processo.
   - O limite por cliente na rota é o do balde `lina_chat`.
   - O Free Tier é compartilhado com o resumo, e um 429 abre o breaker por 60 s.

## Consequências
- A Lina entende perguntas naturais e mantém contexto curto, mas só quando a operação ligar as duas opções. Por padrão, nada muda em relação ao MVP.
- Mesmo sem os dados reconhecidos pela remoção, o texto livre enviado ao Google pode conter informação pessoal que a remoção não detecta: nomes, endereços postais e frases de recuperação por extenso. Por isso a conversa continua desligada por padrão e a interface pede para não compartilhar dados.
- As respostas geradas não passam por revisão humana por mensagem. Elas podem conter erros e são rotuladas como geradas por IA, sem valor de verificação.
- Estado em memória vale para uma instância. Reiniciar o processo apaga as conversas.

## Implementação
- Backend: `lina_chat/domain/{privacy,knowledge,conversation}.py`, `lina_chat/application/conversation.py`, `lina_chat/presentation/api.py`, `main.py`, `shared/config.py`. Aliases públicos `ProviderBreaker`, `ProviderCallBudget` e `FAILURE_OUTCOME` em `trust/application/evidence_summary.py`. `lina_chat/application/chat.py` foi removido; o catálogo é servido por `ConverseWithLina` sem provedor.
- Frontend: `features/lina-chat/{api.ts,LinaChat.tsx}` e `styles.css`.
- Testes:
  - `tests/unit/lina_chat/test_conversation.py`;
  - `tests/integration/test_lina_conversation_api.py`;
  - `tests/architecture/test_dependency_rules.py::test_lina_chat_reaches_the_provider_only_through_the_existing_port`;
  - `apps/frontend/src/test/lina_chat.test.tsx`.

## Emenda — 2026-12-04 (Fase 4: contexto das análises)
Decisão da responsável pelo produto. A Lina passa a explicar uma análise real já executada pelo VERITY. Ela não executa verificações próprias e não altera nenhum resultado.

1. **Origem do contexto.** Com a conversa por IA ligada (item 2), as rotas `POST /api/v1/verifications`, `/verifications/message`, `/transactions/analyses` e `/transactions/lookups` entregam a própria resposta determinística a um publicador.
   - O publicador é injetado só pela raiz de composição; Trust e Transaction Intelligence não importam a Lina, e um teste de arquitetura garante isso.
   - Ele guarda em memória uma projeção autorizada e devolve um `analysis_context_id` aleatório na resposta da análise.
   - Com a IA desligada, nada é guardado e as respostas das análises ficam idênticas às anteriores.
2. **Projeção por allowlist** (`lina_chat/domain/analysis_context.py`):
   - entram estados, motivos, sinais, regras acionadas e não avaliadas, nível mais alto, permissões, movimentos, assinatura da função, status on-chain, confirmações, gás, taxas e bloco (ADR-0026), eventos (tipo e quantidade) e a decodificação auxiliar do Sourcify (status, correspondência, função e motivos);
   - textos da própria VERITY entram reduzidos e sem dados pessoais;
   - **não entram** o valor consultado (domínio, e-mail, telefone), o texto da mensagem, os hosts, os endereços e os hashes;
   - nomes vindos de ABI externa só passam como identificador simples, o que impede injeção por metadados;
   - um campo fora do formato recusa o contexto inteiro, e a análise segue igual;
   - limite de 8000 caracteres.
3. **Isolamento.** O navegador envia só o identificador.
   - O primeiro uso prende o contexto à conversa; outra conversa recebe `context_status: UNAVAILABLE`.
   - O contexto expira em 30 minutos, com no máximo 1000 por processo.
   - Um identificador inválido, expirado ou de outra conversa nunca reaproveita um contexto anterior.
4. **Autoridade determinística.** O contexto vai ao modelo como dado, ao lado da mensagem. A instrução manda:
   - explicar só o que ele contém, sem mudar estado, nível, motivos ou evidências;
   - separar o que foi confirmado, o que ficou inconclusivo e o que estava indisponível;
   - não tratar ausência como confirmação e lembrar que o Sourcify é auxiliar.
   Sem contexto, a Lina diz que não há análise e pede para executá-la. As respostas continuam validadas e rotuladas como IA.
5. **Mesma integração.** Não há nova chamada HTTP, nova variável nem nova dependência. A ativação continua dupla e desligada por padrão.

**Blockchain Reader:** com o ADR-0026 integrado ao `master` (PR #45), a consulta on-chain também leva ao contexto:
- tipo da transação, limite de gás, preço efetivo e taxa de execução;
- taxa L1, quando a rede informa;
- número, horário e quantidade de transações do bloco.
O hash do bloco não entra.

**Limites:** o contexto vale para uma instância e se perde ao reiniciar.

**Implementação:**
- `lina_chat/domain/analysis_context.py`, `lina_chat/application/analysis_context.py`, `lina_chat/application/conversation.py`, `lina_chat/presentation/api.py`;
- `trust/presentation/api.py` e `transaction_intelligence/presentation/api.py` (publicador opcional), `main.py`;
- frontend: `features/lina-chat/analysisContext.ts`, `LinaChat.tsx`, `api.ts` e os clientes das análises;
- testes: `tests/unit/lina_chat/test_analysis_context.py`, `tests/integration/test_lina_analysis_context_api.py`, teste de arquitetura e `lina_chat.test.tsx`.

## Emenda — 2026-12-04 (ADR-0028: Roteador Unificado de Entidades)
- `POST /api/v1/verifications/entities` publica o contexto `ENTITY_VERIFICATION` para a Lina.
- A projeção leva tipos, estado do registro, códigos de identificação e corroboração, titular PJ (razão social e CNPJ), sinais e as fontes com seus resultados. Não leva os valores consultados.
- A instrução da Lina (`lina-chat-v3`) diz que identificação técnica não equivale a canal oficial nem a segurança.
