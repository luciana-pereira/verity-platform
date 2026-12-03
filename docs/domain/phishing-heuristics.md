# Análise heurística de phishing em mensagens

Decisão: ADR-0023. Implementação: `apps/backend/src/verity/trust/domain/phishing.py` (regras), `phishing_brands.py` (lista de marcas), `phishing_model.py` (tipos), chamada em `trust/application/message.py`. Interface: painel "Indícios no texto e nos links" em `apps/frontend/src/components/PhishingAnalysisPanel.tsx`.

## O que é
Uma leitura local e determinística do texto de uma mensagem de e-mail, SMS ou WhatsApp colada pela pessoa. Ela **complementa** a verificação por registro assinado (ADR-0009): não cria estado, não altera o estado de nenhum item, não é um escore e nunca afirma fraude ou segurança. É heurística: não substitui confirmação por canal oficial obtido de forma independente, validação humana nem a validação criptográfica do registro.

Entra no fluxo existente, em `POST /api/v1/verifications/message`, como o campo adicional `analysis`. Não há rota nova. Clientes que ignoram o campo continuam funcionando.

## O que não faz
- Não abre, baixa nem resolve URLs. Não consulta DNS, RDAP, reputação nem API paga. Não expande encurtadores (só avisa que o destino não é visível).
- Não usa NLP, modelo de linguagem nem dependência nova.
- Não lê remetente, cabeçalhos, anexos, imagens nem links escondidos em botões.
- Não guarda o texto: ele não vai para log, banco, métrica, evento nem exceção.

## Regras

### 1. Links no texto
- Links, domínios e e-mails: o `IdentifierExtractor` e o normalizador já existentes (sem duplicar). Cada item continua com o estado do registro.
- Formatação de WhatsApp (`*https://...*`, `_..._`, `~...~`) e pontuação final são tratadas pelo extrator.
- **Links ofuscados.** Só viram candidatos com marcador explícito: ponto entre colchetes sem espaços (`[.]`, `(.)`, `{.}`, `[dot]`, `(ponto)` e variantes) ou o esquema `hxxp(s)://`. Sem `hxxp`, o último rótulo precisa ser um TLD comum ou de duas letras (`valor(.)total` não é link). Texto comum com ponto, números, `mil [.] fim` e similares não são tratados como link. Um link ofuscado **nunca é confirmado**: o estado fica `null`, mesmo que o domínio desofuscado conste do registro, porque quem esconde o endereço não é o canal oficial. Limite: 10 por mensagem.
- Sinais de link: `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (já calculados pelo verificador), `BRAND_IN_DOMAIN`, `BRAND_LOOKALIKE`, `OBFUSCATED_LINK`, `SHORTENED_LINK`, `INSECURE_SCHEME` (`http://`). Link `RECOGNIZED` não recebe sinais.

### 2. Marcas (lista controlada)
A lista está em `phishing_brands.py` (`BRANDS_VERSION`) e cobre 16 marcas financeiras e de pagamento. **Não é o registro confiável.** Serve para duas coisas: notar um domínio que contém ou imita o nome de uma marca e não gerar sinal para o domínio oficial listado e seus subdomínios. Constar na lista nunca torna um domínio `RECOGNIZED`.
- Compara os rótulos do host (menos o último) e as partes separadas por hífen.
- `BRAND_IN_DOMAIN`: o nome da marca aparece igual, ou no começo ou no fim de uma parte (`itau-seguro`, `meubradesco`).
- `BRAND_LOOKALIKE`: grafia alterada. Usa o skeleton de confusáveis UTS #39 já existente (por exemplo, "і" cirílico), troca de dígitos por letras (`0→o`, `3→e`, `1→l`...) e uma edição de 1 caractere com a mesma letra inicial (`nubamk`, `itaau`). Nomes com menos de 4 letras (`bb`, `b3`) só valem por igualdade.
- Palavras comuns podem coincidir (`caixa-de-som`): por isso é só indício ("É um indício, não uma conclusão" na justificativa) e a correlação é `LINK_INDICATORS_ONLY`.
- Incluir ou remover marca é decisão da equipe e muda `BRANDS_VERSION`. Os domínios oficiais devem ser conferidos no site de cada instituição antes da publicação.

### 3. Engenharia social (português)
Frases fixas, sem acento e sem diferença de maiúsculas; as posições devolvidas são do texto original.

| Código | Nível | Exemplos do que procura |
|---|---|---|
| `URGENCY_THREAT` | ATTENTION | "sua conta será bloqueada", "último aviso", "urgente", "evite o bloqueio" |
| `CREDENTIAL_REQUEST` | ATTENTION | senha, token, código de verificação ou segurança, CVV, dados do cartão **com** verbo de pedido na mesma frase ("informe", "envie", "digite", "confirme"); "atualize seus dados" |
| `PAYMENT_DEMAND` | ATTENTION | "regularize", "fatura em atraso", "pague agora", "negativado", "taxa para liberar" |
| `PRIZE_OR_BENEFIT` | ATTENTION | "você ganhou", "parabéns", "prêmio", "valores a receber", "crédito liberado" |
| `CALL_TO_ACTION` | INFO | "clique", "acesse", "toque no link", "baixe o aplicativo" |

Frase com negação ("**nunca** informe sua senha") é o aviso comum de bancos legítimos e não conta como pedido de credencial.

### 4. Correlação com o registro

| `correlation` | Quando |
|---|---|
| `NO_INDICATORS` | sem indícios de texto e sem sinal de risco em link |
| `WEAK_INDICATORS` | só indício de nível INFO, ou nenhum de ATTENTION |
| `INDICATORS_WITHOUT_LINK` | indício de ATTENTION e nenhum link |
| `LINK_INDICATORS_ONLY` | sinal de risco em link e nenhum indício de ATTENTION no texto |
| `INDICATORS_WITH_UNCONFIRMED_LINK` | uma categoria ATTENTION e link não reconhecido |
| `CONVERGING_INDICATORS` | duas ou mais categorias ATTENTION com link não reconhecido, ou sinal de risco em link junto com indício de ATTENTION |
| `INDICATORS_WITH_REGISTERED_CHANNEL` | indício de ATTENTION e todos os links `RECOGNIZED` |
| `REGISTRY_NOT_AVAILABLE` | há links e o registro não está disponível ou expirou |

Nenhuma dessas faixas é um estado de verificação. Os três estados do ADR-0009 continuam sendo os únicos veredictos, por item. Ausência do domínio no registro (`NOT_RECOGNIZED`) sozinha não gera sinal. Com o registro indisponível, o texto ainda é lido, mas os links não são conferidos e nada é apresentado como confirmado.

## Limites
Texto até 10 000 caracteres (acima disso `INPUT_INVALID`, sem análise), até 20 itens verificados, até 10 links ofuscados, até 3 trechos por indício. Padrões são listas de literais, sem quantificadores aninhados.

## Exemplos reais da saída
Registro de teste com `https://glina.example`:

| Texto | Itens | `correlation` | Resumo |
|---|---|---|---|
| "URGENTE: sua conta será bloqueada hoje. Informe sua senha em https://itau-seguro.example/entrar" | `itau-seguro.example`: `NOT_RECOGNIZED` | `CONVERGING_INDICATORS` | indícios `URGENCY_THREAT` (2) e `CREDENTIAL_REQUEST`; link com `BRAND_IN_DOMAIN`: "contém o nome Itaú, mas não é um endereço conhecido dessa marca. É um indício, não uma conclusão." |
| "Olá, sua reunião é amanhã às 10h. Detalhes em https://glina.example" | `glina.example`: `RECOGNIZED` | `NO_INDICATORS` | "Não encontramos indícios conhecidos nesta análise. Isso não indica que a mensagem seja confiável." |
| "Pague a fatura em atraso: acesse hxxps://nubamk-pagamentos[.]example ou banco[.]example" | nenhum (links ofuscados não viram itens) | `CONVERGING_INDICATORS` | `PAYMENT_DEMAND`; links ofuscados com `BRAND_LOOKALIKE` (Nubank) e estado `null` |

Trecho da resposta:

```json
"analysis": {
  "rules_version": "phishing-rules-1.0.0",
  "brands_version": "brands-2026-12-03",
  "heuristic": true,
  "indicators": [{"code": "URGENCY_THREAT", "level": "ATTENTION", "occurrences": 2,
                  "spans": [[9, 20]], "justification": "..."}],
  "links": [{"start": 62, "end": 95, "host": "itau-seguro.example", "obfuscated": false,
             "registry_state": "NOT_RECOGNIZED", "signals": ["BRAND_IN_DOMAIN"],
             "justification": "Este link contém o nome Itaú, ..."}],
  "correlation": "CONVERGING_INDICATORS",
  "summary": "Vários indícios aparecem juntos ...",
  "limitations": ["Análise heurística por regras fixas ..."]
}
```
(`spans` e posições são índices de code point, como em `items`. Valores acima são ilustrativos.)

## Limitações conhecidas
- Heurística: indícios aparecem em mensagens legítimas e faltam em mensagens enganosas. Ausência de indício não indica segurança.
- Lista de marcas pequena; marcas fora dela não são comparadas. Marca nova exige alteração de código.
- Só português. Variações criativas de frase, imagens com texto e mensagens em outro idioma passam sem indício.
- Links ofuscados sem marcador explícito ou com TLD incomum (sem `hxxp`) não são detectados.
- Encurtadores não são expandidos; o destino fica desconhecido.
- A comparação de marcas usa o último rótulo como TLD e não conhece a lista de sufixos públicos: `itau.com.br.exemplo.net` é tratado pelos rótulos, não pelo domínio registrável.
- Não avalia remetente, cabeçalhos (SPF, DKIM), anexos nem reputação. Isso fica fora desta etapa.
- Sem corpus rotulado de mensagens legítimas e suspeitas, a taxa de falsos positivos e negativos **não foi medida** (matriz D-10, V-08).

## Como estender
Novas frases: editar as listas em `phishing.py` e acrescentar caso em `tests/unit/trust/test_phishing.py`, incluindo um caso de falso positivo. Novas marcas: `phishing_brands.py`, com atualização de `BRANDS_VERSION`. Nova dependência (por exemplo NLP) só com ADR e verificação de licença contra os itens 9.5 e 13.5 (`docs/compliance/license-audit.md`).
