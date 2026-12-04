# Resumo explicativo da Lina por IA (Gemini API Free, experimental)

Decisão: ADR-0008, ADR-0007 e ADR-0020 (emendas de 2026-12-04, aceitas) e D-AI-1 em `docs/architecture/decision-register.md`.

**Situação:**
- Implementado e testado com provedor simulado (mocks).
- **Desligado por padrão**, em todos os ambientes.
- Não foi validado contra o Gemini real nem ativado no Render.

## O que é e o que não é

- A Lina continua apresentando a explicação determinística, escolhida por estado e `reason_codes` (ADR-0007). Ela aparece imediatamente, com o resultado.
- O resumo por IA é um **acréscimo opcional**:
  - fica em bloco separado, rotulado "Resumo gerado por IA (experimental)";
  - traz um aviso de que não é o resultado da verificação.
- **A IA não decide nada.** Estado (`RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM`), motivos, completude e próxima ação segura vêm só das regras determinísticas e do registro assinado.
- **Escopo atual:** só o resultado da verificação de canais e mensagens. A IA não é usada em análise de transações, classificação de risco nem decisão de segurança.

## Fluxo

1. O frontend recebe e mostra o resultado da verificação, com a fala determinística da Lina.
2. Depois disso, ele chama `POST /api/v1/lina/evidence-summaries`, levando só os códigos do resultado já exibido.
3. O backend valida a entrada pela allowlist e procura o resumo no cache em memória. Sem resumo em cache, chama o Gemini uma única vez, sem nova tentativa:
   - timeout do provedor: 2 s;
   - prazo absoluto da operação: 2,5 s.
4. A resposta do modelo passa pela validação determinística (`trust/domain/evidence_summary.py`). Reprovada, é descartada inteira.
5. A rota sempre responde 200 para uma entrada válida:
   - `available: true` e o resumo validado; ou
   - `available: false` e o motivo (`DISABLED`, `MISCONFIGURED`, `TIMEOUT`, `AUTH_FAILED`, `MODEL_UNAVAILABLE`, `QUOTA_EXCEEDED`, `PROVIDER_UNAVAILABLE`, `INVALID_RESPONSE`, `REJECTED_OUTPUT`, `CIRCUIT_OPEN`, `RATE_LIMITED`, `BUSY`).

   Entrada fora da allowlist responde 422, com mensagem fixa e sem eco.
6. A falha do resumo nunca muda o status HTTP nem o conteúdo da verificação. Com `available: false`, o frontend não mostra nada e a tela fica só com a explicação da Lina.

| Camada | Arquivo |
|---|---|
| Domínio (allowlist e validação da saída) | `apps/backend/src/verity/trust/domain/evidence_summary.py` |
| Porta `EvidenceSummaryPort` | `apps/backend/src/verity/trust/application/ports.py` |
| Caso de uso (cache, breaker, limites, prazo) | `apps/backend/src/verity/trust/application/evidence_summary.py` |
| Adaptador Gemini (único módulo com rede para IA) | `apps/backend/src/verity/trust/infrastructure/gemini_summary.py` |
| Rota | `apps/backend/src/verity/trust/presentation/summary_api.py` |
| Frontend | `apps/frontend/src/features/lina-summary/` |

## Dados enviados ao Gemini

**Enviados**, sempre a partir dos enums do domínio:

| Campo | Origem | Valores |
|---|---|---|
| `status` | `VerificationState` | `RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM` |
| `reason_codes` | `ReasonCode` | até 12 códigos, sem repetição |
| `completeness` | `Completeness` | `COMPLETE`, `PARTIAL` ou ausente |
| `signals` | `IndicatorCode` e `LinkSignal` | até 12 códigos, sem repetição |
| `language` | `SummaryLanguage` | `pt-BR` |

Junto com os códigos vai um texto fixo de instruções (`SYSTEM_INSTRUCTION`), igual para todos os pedidos.

**Nunca enviados:**
- texto de mensagem;
- links, domínios ou URLs;
- e-mails, telefones, códigos de referência ou CNPJ;
- carteiras, hashes ou dados de transação;
- cabeçalhos, IP ou `request_id`;
- versão e sequência do registro;
- dados de incidentes;
- qualquer dado bruto de requisição ou de resposta.

Campo desconhecido, valor fora dos enums, código repetido ou lista acima do limite são recusados na borda (Pydantic) e no domínio.

**As combinações de códigos identificam alguém?** Não. Os códigos são categorias fixas de um vocabulário fechado. Uma combinação descreve o tipo de resultado, como "não reconhecido, domínio parecido", e não diz quem consultou, o que foi consultado nem quando. O pedido não leva horário, identificador nem contador. O cache usa como chave um hash dos códigos, sem guardar o valor consultado.

## Condições do Gemini API Free

Fonte: Gemini API Additional Terms of Service, seção "Unpaid Services" (https://aistudio.google.com/docs/terms), consultada em 2026-12-04.

- **Uso dos dados:** no uso gratuito, o Google usa o conteúdo enviado e as respostas para fornecer, melhorar e desenvolver produtos e tecnologias de aprendizado de máquina.
- **Revisão humana:** revisores humanos podem ler, anotar e processar entradas e saídas.
- **Orientação dos termos:** não enviar informação sensível, confidencial ou pessoal.
- **Por isso, só códigos:** a VERITY envia apenas os códigos enumerados acima. Se essa condição não puder ser garantida em algum fluxo, a integração precisa continuar desligada.
- **Disponibilidade e limites:** a disponibilidade do Free Tier, os modelos acessíveis, os limites de uso e a elegibilidade por país dependem da conta e das condições do Google e podem mudar. A VERITY não presume que um modelo esteja disponível nem define um modelo padrão.
- **Faturamento:** o plano pago não é exigido. Se o projeto do Google Cloud tiver faturamento ativo, o uso passa a ser "Paid Service", com outras condições. Isso é decisão da operação, fora do MVP.

## Controles

- **Configuração:**
  - desligado por padrão;
  - liga só com `GEMINI_API_ENABLED=true`, chave e modelo válidos;
  - configuração incompleta ou inválida deixa o resumo `MISCONFIGURED` e nunca impede a aplicação de subir.
- **Rede (mesmos controles do ADR-0020):**
  - host fixo `generativelanguage.googleapis.com`;
  - HTTPS na porta 443 com certificado e hostname verificados;
  - todos os endereços resolvidos precisam ser públicos, e a conexão vai ao endereço validado (proteção contra DNS rebinding);
  - sem redirecionamento e sem proxy do ambiente;
  - resposta de no máximo 64 KiB;
  - sem ferramentas, busca ou execução de código;
  - sem SDK, só a biblioteca padrão.
- **Credencial:** a chave vai só no cabeçalho `x-goog-api-key`, nunca na URL, em log, em erro ou no frontend.
- **Proteção do provedor:**
  - rate limit por cliente na rota (balde `evidence_summary`);
  - no máximo 10 chamadas ao provedor por minuto no processo e 2 simultâneas;
  - circuit breaker: 5 minutos depois de erro de credencial ou de modelo, 1 minuto depois de cota esgotada, 30 segundos depois de 3 falhas transitórias.
- **Cache:**
  - só em memória;
  - TTL de `GEMINI_CACHE_TTL_SECONDS` (padrão 600 s; 0 desliga);
  - no máximo 256 entradas;
  - chave: hash dos códigos, do idioma, da versão do prompt (`lina-evidence-summary-v1`) e do modelo;
  - guarda só resumos já validados. Falhas e saídas reprovadas não entram no cache.
- **Validação da saída**, que descarta o resumo inteiro se qualquer etapa falhar:
  - schema exato e eco de estado e idioma iguais à entrada;
  - um ponto por código recebido, sem código novo nem repetido;
  - sustentação: cada ponto usa termos do próprio código, e nenhum tema característico de código ausente aparece no texto;
  - coerência com o estado (sem contradizer `RECOGNIZED`, `NOT_RECOGNIZED` ou `UNABLE_TO_CONFIRM`);
  - sem link, endereço, número, marcação, comando, recomendação de ação nem afirmação absoluta (oficial, seguro, fraude e equivalentes);
  - idioma pt-BR.
- **Logs:** só o resultado da etapa e a duração. Nunca a chave, o prompt, os códigos enviados ou a resposta.

## Variáveis de ambiente (só no backend)

| Variável | Padrão | Significado |
|---|---|---|
| `GEMINI_API_ENABLED` | `false` | Liga a integração. Só `true` liga; qualquer outro valor, inclusive inválido, mantém desligado. |
| `GEMINI_API_KEY` | vazio | Chave da API. **Segredo**: só como variável de ambiente ou secret do serviço. |
| `GEMINI_MODEL` | vazio | Identificador do modelo, exatamente como a API o recebe. Sem padrão. Formato aceito: minúsculas, dígitos, `.` e `-`. |
| `GEMINI_TIMEOUT_SECONDS` | `2` | Timeout do provedor, de 0,1 a 2 s. Acima de 2 vira `MISCONFIGURED`; o prazo absoluto de 2,5 s é fixo. |
| `GEMINI_CACHE_TTL_SECONDS` | `600` | TTL do cache em memória, de 0 a 86400 s. |

O frontend não tem variável nenhuma: a chave e o modelo nunca vão para o bundle.

## Ambiente local

1. No Google AI Studio, gere a chave e confira quais modelos a sua conta acessa no nível gratuito. Siga a lista de modelos e os limites da documentação oficial vigente.
2. No arquivo `.env` local, que é ignorado pelo Git (`**/.env` no `.gitignore`), defina:
   ```env
   GEMINI_API_ENABLED=true
   GEMINI_API_KEY=<CHAVE_CONFIGURADA_LOCALMENTE>
   GEMINI_MODEL=<MODELO_COM_ACESSO_FREE>
   GEMINI_TIMEOUT_SECONDS=2
   GEMINI_CACHE_TTL_SECONDS=600
   ```
3. Suba o backend e faça uma verificação na tela. O bloco "Resumo gerado por IA" só aparece se o provedor responder a tempo e a resposta passar na validação.
4. Para conferir sem a tela, chame a rota com um pedido só de códigos:
   ```bash
   curl -s -X POST http://127.0.0.1:8000/api/v1/lina/evidence-summaries \
     -H 'Content-Type: application/json' \
     -d '{"status":"NOT_RECOGNIZED","reason_codes":["NO_MATCH"],"signals":[],"language":"pt-BR"}'
   ```
   O campo `outcome` diz o que aconteceu, por exemplo `OK`, `AUTH_FAILED`, `MODEL_UNAVAILABLE` ou `QUOTA_EXCEEDED`. O log do backend mostra `evidence_summary outcome=...`, sem conteúdo.

## Render (ativação manual; nada disso foi feito)

No serviço backend do Render, em **Environment**, as variáveis ficam inicialmente assim. O `render.yaml` não foi alterado.

```env
GEMINI_API_ENABLED=false
GEMINI_API_KEY=
GEMINI_MODEL=
GEMINI_TIMEOUT_SECONDS=2
GEMINI_CACHE_TTL_SECONDS=600
```

Para ativar:
1. Confirme que a conta e o modelo escolhido têm acesso efetivo ao Free Tier e que os limites atendem ao uso esperado.
2. Cadastre `GEMINI_API_KEY` como **secret** do serviço e preencha `GEMINI_MODEL`.
3. Mude `GEMINI_API_ENABLED` para `true` e salve. O Render reinicia o serviço.
4. Valide com o `curl` acima, trocando a URL pela do serviço:
   - `outcome: OK` com resumo;
   - ou o motivo da indisponibilidade.
5. No log do serviço, confira as linhas `evidence_summary outcome=...` e confirme que nenhuma linha traz chave, códigos enviados ou texto gerado.
6. Para desligar, volte `GEMINI_API_ENABLED` para `false`. A verificação continua igual.

Antes de ativar na demo pública, decida se o uso de IA no produto será declarado na página do projeto (item 9.4 do edital). O README já descreve o recurso como experimental e desligado por padrão.

## Limitações

- **Sem validação real:** a validação contra o Gemini real não foi executada. O contrato do adaptador segue a documentação de `generateContent` (v1beta) consultada em 2026-12-04, e mudanças na API ou no modelo podem exigir ajuste.
- **Validação de sentido parcial:** a validação da saída é determinística e conservadora. Ela reduz, mas não elimina, o risco de um texto plausível e ainda impreciso. Por isso o rótulo deixa claro que o resultado acima prevalece.
- **Resumos descartados:** a validação pode reprovar textos aceitáveis. Nesse caso o resumo só não aparece.
- **Instância única:** cache, breaker e limites valem por processo.
- **Revisão humana:** o texto gerado não passa por revisão humana por mensagem (QA-I18N-03). Isso fica compensado em parte pelo rótulo e pela validação.

## Lina conversacional (Fase 3)
A mesma integração também serve a Lina conversacional (ADR-0027), que tem ativação própria (`LINA_CHAT_AI_ENABLED`) e regras de privacidade diferentes, porque envia texto livre. Detalhes em `docs/operations/lina-conversational.md`.
