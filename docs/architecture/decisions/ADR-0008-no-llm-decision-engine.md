# ADR-0008: Nenhum LLM na decisão de segurança

- Status: Accepted
- Data: 2026-11-28

## Contexto

Decisões sobre autenticidade, autorização e risco precisam ser determinísticas e reproduzíveis.

## Decisão

Não usar LLM para decidir se um canal é oficial, se uma transação é segura ou se um evento é fraude. O MVP não depende de API paga nem de modelo local. Uma futura IA poderá resumir evidências já calculadas, com rótulo explícito e sem poder de ação.

## Consequências

- Menor superfície de ataque e menor custo.
- Explicações são previsíveis e podem ser testadas.
- Não oferecer conversa livre como se fosse aconselhamento financeiro.

## Nota — 2026-12-02 (decisão D2: consultas externas isoladas)
Esta nota acrescenta uma regra sem alterar a decisão acima. O **núcleo de decisão** (domínio e casos de uso de Trust, Transaction Intelligence e Incident Response) continua determinístico e **sem rede**. Evidências obtidas de fontes externas só entram por portas e por adaptadores isolados em pacotes próprios (ADR-0020): o resultado de uma fonte externa pode acrescentar sinais, motivos e a indicação de análise parcial, mas **nunca** produz `RECOGNIZED`, que continua exigindo correspondência no registro assinado. LLM e IA generativa permanecem proibidos para decidir.

## Emenda proposta — 2026-12-04 (resumo explicativo opcional por IA)
**Situação:** aceita em 2026-12-04, com a autorização da Fase 2 pela responsável pelo produto (seção "Aceitação e implementação" abaixo). Texto anterior: "proposta, aguarda aprovação da responsável pelo produto. Até a aprovação, vale só o texto acima." Esta emenda não altera a decisão original: ela detalha a possibilidade já prevista ("uma futura IA poderá resumir evidências já calculadas, com rótulo explícito e sem poder de ação").

### Decisão proposta
1. **Etapa opcional e posterior.** O resumo por IA é uma etapa separada, executada depois que o resultado determinístico está pronto. Ela recebe o resultado e só o reescreve em linguagem simples. Nunca participa do cálculo e nunca o altera:
   - status (`RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM`);
   - classificação de risco da transação;
   - `reason_codes`;
   - `completeness`;
   - `threat_signals`;
   - evidências calculadas.
2. **Resposta principal independente.** A resposta determinística é devolvida sem esperar a IA. A forma recomendada é uma chamada separada, feita pelo frontend depois de receber o resultado. Gerar o resumo dentro da mesma requisição atrasaria a resposta em até 2,5 s, o que contraria esta emenda.
3. **Tempo.** O pedido ao provedor tem timeout próprio de **2 s**. O prazo absoluto da etapa é de **2,5 s**, contando a preparação e a validação da saída. Sem nova tentativa, porque uma segunda tentativa não cabe no prazo. Passado o prazo, a chamada é cancelada e o resultado é descartado.
4. **Falha isolada.** Nos casos abaixo, a etapa devolve "resumo indisponível" e a interface mantém a explicação determinística:
   - timeout;
   - erro de rede ou do provedor;
   - limite de cota;
   - provedor desligado ou sem chave;
   - circuit breaker aberto;
   - resposta vazia;
   - resposta inválida ou recusada pela validação.

   A falha da IA não muda o status HTTP nem o conteúdo da resposta principal. Ela também não vira `UNABLE_TO_CONFIRM`, porque não é falha de verificação.
5. **Entrada mínima.** O provedor recebe só códigos enumerados já calculados:
   - tipo de contexto (verificação ou transação);
   - status;
   - `reason_codes`;
   - `completeness`;
   - códigos de sinais;
   - idioma.

   **Nunca** recebe nada que identifique o usuário ou o caso:
   - texto da mensagem;
   - identificador consultado (link, domínio, e-mail, telefone, código, CNPJ);
   - endereço de carteira, hash, valores ou calldata;
   - IP, cabeçalhos ou identificação do usuário.

   Isso vale também para as fontes da tabela de dados do ADR-0020. Motivo adicional: no uso gratuito do Gemini API, o Google usa o conteúdo enviado para melhorar os próprios produtos, revisores humanos podem lê-lo, e os termos pedem para não enviar informação pessoal ou sensível (Gemini API Additional Terms, seção "Unpaid Services", https://aistudio.google.com/docs/terms, consultado em 2026-12-04).
6. **Saída validada de forma determinística** antes de chegar ao usuário. Critérios:
   - texto simples e comprimento máximo;
   - sem URL, endereço, número de telefone nem marcação;
   - sem os termos vedados pelo ADR-0009: "oficial", "verificado", "seguro", "fraude", "golpe" e equivalentes;
   - sem recomendação de investimento;
   - sem afirmação que contrarie o status.

   Saída reprovada é descartada, nunca corrigida. A regra exata da validação é definida na implementação, com testes.
7. **Rótulo e papel.** O resumo aparece identificado como gerado por IA, junto da explicação determinística e nunca no lugar dela. Não é selo, não é aprovação e não é conversa livre.
8. **Sem poder de ação.** O adaptador não tem acesso a segredos além da própria chave de API. Ele não executa ferramentas, não chama outras fontes e não usa busca na web (grounding).
9. **Desligado por padrão.** A etapa só é ativada por configuração explícita do backend, com a chave em variável de ambiente. Sem configuração, a etapa responde "indisponível" e nada muda no produto.

### Pendências antes de aceitar
- **Plano do provedor.** No plano gratuito, os dados são usados pelo Google e os revisores humanos podem lê-los, o que só é aceitável com a entrada mínima do item 5. O plano pago exige conta de faturamento e cai na regra de não adicionar serviço pago sem justificativa. É preciso escolher.
- **Modelo e versão fixados.** Também é preciso confirmar a disponibilidade do provedor no ambiente publicado (Render).
- **Cache do resumo.** A proposta é usar como chave o conjunto de códigos, o idioma e a versão do prompt, sem dado pessoal. Falta decidir a política.
- **Declaração do uso de IA no produto.** README e página do projeto precisam declarar o uso (item 9.4 do edital: a garantia dos termos de uso vale para resultados de IA incorporados à Solução), e o provedor precisa ser incluído em `THIRD_PARTY_NOTICES.md`.
- **Revisão de textos.** Os textos gerados não passam pela revisão humana por mensagem (QA-I18N-03). O rótulo do item 7 e a validação do item 6 compensam isso só em parte, e a limitação precisa ser declarada.

### Aceitação e implementação (2026-12-04)
A responsável pelo produto autorizou a Fase 2 e fechou as pendências da proposta:

- **Provedor:** Gemini API, uso gratuito (Free Tier), como opção **experimental**. Não exige faturamento.
- **Plano e privacidade:** o uso gratuito permite que o Google use o conteúdo e que revisores humanos o leiam. Por isso vale a entrada mínima do item 5: só códigos enumerados, sem nenhum dado do usuário. Se em algum fluxo essa condição não puder ser garantida, a integração permanece desligada.
- **Entrega:** endpoint separado (`POST /api/v1/lina/evidence-summaries`), chamado pelo frontend depois do resultado. A resposta principal não espera a IA.
- **Modelo:** identificado só por `GEMINI_MODEL`, sem padrão. A VERITY não presume que um modelo esteja disponível no Free Tier.
- **Cache:** só em memória, TTL inicial de 600 s. A chave combina os códigos, o idioma, a versão do prompt e o modelo.
- **Validação da saída (item 6):** em camadas, não só por lista de palavras:
  - schema e eco de estado e idioma;
  - cobertura exata dos códigos;
  - sustentação de cada ponto pelo glossário do próprio código;
  - recusa de temas de códigos ausentes;
  - coerência com o estado;
  - recusa de link, número, marcação, comando, recomendação e afirmação absoluta;
  - idioma.
- **Desligado por padrão** em todos os ambientes, inclusive o Render. A ativação é manual (`docs/operations/lina-ai-summary.md`).
- **Escopo:** só o resultado da verificação de canais e mensagens. A IA não é usada em análise de transações, classificação de risco, verificação de autenticidade nem decisão de segurança.
- **Implementação e testes:** a tabela de camadas de `docs/operations/lina-ai-summary.md` lista os arquivos. Os testes usam provedor simulado; nenhum chama o Google.
- **Situação:** implementado e testado localmente com mocks. A validação com o provedor real e a ativação no Render continuam pendentes.
- **Pendência mantida:** a declaração do uso de IA no produto na página do projeto (item 9.4 do edital) depende da responsável. O README já descreve o recurso.

## Emenda — 2026-12-04 (ADR-0027: Lina conversacional)
- Nenhum LLM decide autenticidade, estado, risco, `reason_codes` ou evidências. Isso não muda.
- O chat conversacional (ADR-0027) é outra etapa opcional, separada do motor de verificação e do motor de risco de transações. Ele não lê nem altera seus resultados.
- Ele reaproveita a porta, o adaptador e a configuração do resumo da emenda anterior, com ativação própria e desligada por padrão.
- Diferente do resumo, envia texto livre da pessoa, depois da remoção determinística de dados pessoais. Essa diferença está registrada no ADR-0027.
