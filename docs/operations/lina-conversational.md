# Lina conversacional (Gemini API Free, experimental)
Decisão: ADR-0027 e D-AI-2 em `docs/architecture/decision-register.md`. Integração reaproveitada da Fase 2: `docs/operations/lina-ai-summary.md`.

**Situação:**
- Implementado e testado com provedor simulado (mocks).
- **Desligado por padrão**, em todos os ambientes.
- Não foi validado contra o Gemini real nem ativado no Render.

## Comportamento
| Configuração | Resposta do chat |
|---|---|
| Padrão (nenhuma variável) | catálogo revisado do MVP; `mode: CATALOG`, `ai_status: DISABLED` |
| Só `GEMINI_API_ENABLED=true` (resumo) | igual ao padrão: ligar o resumo não liga a conversa |
| `LINA_CHAT_AI_ENABLED=true` sem Gemini válido | catálogo; `ai_status: DISABLED` ou `MISCONFIGURED` |
| `LINA_CHAT_AI_ENABLED=true` e Gemini válido | conversa gerada pelo modelo; `mode: AI`, com o rótulo "Resposta gerada por IA" |
| IA ligada, mas o provedor falha | catálogo, com o aviso de que a assistente com IA está indisponível; `ai_status` indica o motivo (`TIMEOUT`, `QUOTA_EXCEEDED`, `PROVIDER_UNAVAILABLE`, `AUTH_FAILED`, `MODEL_UNAVAILABLE`, `INVALID_RESPONSE`, `REJECTED_OUTPUT`, `CIRCUIT_OPEN`, `RATE_LIMITED`, `BUSY`) |
| Pedido para decidir autenticidade ou segurança | recusa fixa do catálogo, sem chamar o modelo; `ai_status: NOT_USED` |

## Rota
`POST /api/v1/lina-chat/messages` com `{"message": "...", "conversation_id": "<opcional>"}`.

A resposta mantém `topic`, `text` e `sources` e acrescenta:
- `mode`, `generated_by_ai`, `ai_status`, `label`;
- `conversation_id`, `conversation_reset`;
- `redacted` (só as categorias removidas, nunca os valores);
- `clarifying_question`.

O `conversation_id` é emitido pelo servidor. Um valor fora do formato `[A-Za-z0-9_-]{16,64}` responde 422, sem eco.

## Memória e retenção
- Histórico só na memória do processo, isolado por `conversation_id` aleatório.
- Até 12 mensagens e 6000 caracteres por conversa; expira após 30 minutos sem uso; no máximo 500 conversas por processo.
- Nada vai para o banco, para o log ou para outra conversa. Reiniciar o processo apaga tudo.
- O navegador guarda a conversa só na tela; recarregar a página começa outra.
- Conversas nunca são usadas como evidência de confiança.

## Dados enviados ao Gemini
- A instrução fixa da Lina e o contexto autorizado (`lina_chat/domain/knowledge.py`).
- O histórico recente e a nova mensagem, **depois** da remoção determinística de link, e-mail, CPF, CNPJ, telefone, cartão, carteira, hash de transação, dado hexadecimal, números de 6 ou mais dígitos e senhas, tokens ou chaves.
- **Nunca enviados:** resultados de verificação, dados de transação, IP, cabeçalhos, `request_id`, `conversation_id` e a chave da API, que vai só no cabeçalho do pedido.

**Limite da remoção:** ela não reconhece nomes próprios, endereços postais nem frases de recuperação escritas por extenso.

## Condições do Gemini API Free
Mesma fonte e consulta da Fase 2 (`docs/operations/lina-ai-summary.md`). No uso gratuito, o Google pode usar entradas e saídas para melhorar produtos, e pessoas podem revisá-las; os termos pedem que não se envie informação pessoal ou sensível.

Diferente do resumo, a conversa envia texto livre. Por isso ela tem opção própria e fica desligada por padrão. A interface avisa para não compartilhar senhas, códigos, documentos ou dados de carteira.

Os modelos disponíveis e os limites por minuto dependem da conta e podem mudar. O chat usa até 8 chamadas por minuto, e esse limite é compartilhado com o resumo, na mesma chave.

## Tempo e falhas
- Timeout do provedor de 8 s e prazo absoluto de 9 s, sem nova tentativa.
- Um breaker abre depois de 3 falhas seguidas, por 30 s. Credencial ou modelo inválido abrem por 300 s, e cota esgotada por 60 s.
- A falha nunca muda o status HTTP (200) nem nenhum resultado de verificação ou de risco.

## Ativação (local ou Render)
1. Configure o Gemini da Fase 2: `GEMINI_API_ENABLED=true`, `GEMINI_API_KEY` (secret) e `GEMINI_MODEL`.
2. Defina `LINA_CHAT_AI_ENABLED=true`.
3. Confira com uma pergunta simples no chat. O rótulo "Resposta gerada por IA" indica que a conversa está ligada; o aviso de indisponibilidade indica falha do provedor.

Para desligar, remova `LINA_CHAT_AI_ENABLED` ou use `false`. Não há migração nem dado a apagar.

## Contexto das análises (Fase 4)
Com a conversa por IA ligada, a Lina pode explicar a última análise feita na tela: verificação de canal, verificação de mensagem, análise de transação ou consulta de transação publicada, com o Sourcify quando houver.

**Como funciona:**
- A resposta da análise ganha `analysis_context_id`, um identificador opaco. Com a IA desligada, esse campo não existe e as respostas ficam iguais às anteriores.
- A tela da Lina mostra "Perguntar sobre a análise atual" e sugestões próprias para o tipo de análise. A pessoa pode desmarcar a opção e conversar sem contexto.
- O chat envia só o identificador. O backend entrega ao modelo a projeção autorizada:
  - estados, motivos, sinais, regras e níveis;
  - permissões, movimentos e função;
  - status on-chain, confirmações, gás, taxas, bloco e tipos de evento;
  - status e correspondência do Sourcify.
- **Nunca entram na projeção:** o valor consultado, o texto da mensagem, os hosts, os endereços e os hashes.
- `context_status` na resposta do chat:
  - `ATTACHED`: análise em uso;
  - `NONE`: sem análise; a Lina diz isso e pede para executar a análise;
  - `UNAVAILABLE`: o contexto expirou, é desconhecido ou pertence a outra conversa;
  - `DISABLED`: IA desligada.

**Retenção:** só em memória, por até 30 minutos, com no máximo 1000 contextos por processo. Cada contexto fica preso à primeira conversa que o usa.

**Autoridade:** a Lina só explica. Estado, classificação, nível de risco, motivos e evidências continuam sendo os da VERITY, exibidos na tela da análise.

**Blockchain Reader (ADR-0026):** na consulta on-chain, o contexto também leva:
- tipo da transação, limite de gás, preço efetivo e taxa de execução;
- taxa L1, quando a rede informa;
- número, horário e quantidade de transações do bloco.
O hash do bloco não entra.

**Ativação:** nenhuma variável nova. Vale a mesma ativação dupla (`GEMINI_*` válido e `LINA_CHAT_AI_ENABLED=true`).
