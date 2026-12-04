# ADR-0007: Lina como guia educativa determinística

- Status: Accepted
- Data: 2026-11-28

## Contexto

A experiência precisa explicar resultados técnicos em linguagem simples sem criar falsa certeza.

## Decisão

Lina apresenta mensagens pré-aprovadas selecionadas por estado e `reason_codes`. Ela não executa análise, não classifica investimentos, não recomenda ativos e não transforma `NOT_RECOGNIZED` em acusação de fraude.

## Consequências

- Sem custo ou latência de LLM.
- Mensagens são auditáveis e testáveis.
- Novos idiomas exigem revisão humana das traduções.
- Usar a mascote apenas conforme o kit oficial, preservando cores e proporções.

## Emenda proposta — 2026-12-04 (convivência com o resumo opcional por IA)
**Situação:** aceita em 2026-12-04, junto com a emenda do ADR-0008. A decisão acima continua valendo. Texto anterior: "proposta, depende da emenda do ADR-0008 da mesma data."
- A explicação da Lina continua sendo a mensagem pré-aprovada, escolhida por estado e `reason_codes`. Ela é apresentada **imediatamente**, junto com o resultado, sem esperar a IA.
- O resumo por IA, quando existe e passa na validação, aparece **em bloco separado**, rotulado como gerado por IA. Ele não substitui a fala da Lina, não muda a pose nem o estado mostrado, e não é atribuído à Lina como mensagem aprovada.
- Timeout, falha, conteúdo inválido ou indisponibilidade da IA não produzem mensagem de erro no lugar da explicação. A tela continua com a explicação determinística, e no máximo informa que o resumo não está disponível.
- A consequência "sem custo ou latência de LLM" passa a valer para a explicação principal. O resumo opcional tem custo e latência próprios, limitados pela emenda do ADR-0008, e não entra no tempo da resposta principal.

### Implementação (2026-12-04)
- **Fala da Lina:** a fala determinística (`linaContext.ts`) é calculada e exibida antes de qualquer pedido de resumo. O resumo não a altera.
- **Bloco do resumo:** fica em `apps/frontend/src/features/lina-summary/AiSummary.tsx`:
  - aparece abaixo da fala, como `<aside>` com o rótulo "Resumo gerado por IA (experimental)";
  - traz o aviso de que não é o resultado da verificação;
  - não aparece se a IA estiver desligada, lenta, com erro ou com a saída reprovada.
- **Escape:** o texto é sempre exibido como texto, nunca como HTML.
- **Revisão humana:** o texto gerado não passa pela revisão humana por mensagem (QA-I18N-03). Isso é declarado como limitação.

## Emenda — 2026-12-04 (ADR-0027: Lina conversacional)
- A explicação dos resultados de verificação e de análise continua determinística, por estado e `reason_codes`.
- O chat da Lina pode gerar respostas conversacionais pelo Gemini só com `LINA_CHAT_AI_ENABLED=true` e o Gemini configurado. Cada resposta gerada é rotulada como IA, sem valor de verificação.
- Sem IA, ou com o provedor indisponível, o chat usa o catálogo revisado deste ADR, rotulado como tal.
- Pedidos para decidir autenticidade ou segurança continuam recusados pelo catálogo, sem consultar o modelo.
