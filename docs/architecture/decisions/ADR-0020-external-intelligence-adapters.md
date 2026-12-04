# ADR-0020: Adaptadores de inteligência externa isolados do núcleo determinístico
- Status: Accepted (2026-12-04, pela responsável pelo produto, na primeira implementação: adaptadores EVM de leitura; princípio aprovado como D2 em 2026-12-02)
- Data: 2026-12-02

## Contexto
O núcleo de verificação não usa rede, DNS nem LLM (ADR-0008, `specs/trust-verification/design.md` §3.1 e o teste `test_no_llm_dns_or_network_anywhere_in_backend`). O produto precisa de evidências externas complementares: RDAP, DNS, listas de ameaças, RPC de redes EVM e ABI pública. Sem uma fronteira clara, essas consultas contaminariam o domínio, tornariam as decisões não reproduzíveis e abririam risco de SSRF e de vazamento de dados.

## Decisão
1. **Fronteira.** O código que abre conexão de saída fica somente em pacotes de adaptadores (um cliente de saída restrito e um adaptador por fonte). `domain/` e `application/` enxergam apenas portas. O teste de arquitetura muda de "nenhuma rede no backend" para "rede somente nos pacotes de adaptadores autorizados"; domínio e aplicação continuam proibidos de importar bibliotecas de rede, DNS ou LLM.
2. **Núcleo determinístico preservado.** O estado vem do registro assinado e das regras de domínio. Uma fonte externa nunca produz `RECOGNIZED`. Ela só acrescenta `threat_signals`, motivos e `completeness` (ADR-0009, nota de 2026-12-02). A decisão sobre as evidências disponíveis é determinística; as evidências são registradas com fonte, horário e duração, para auditoria.
3. **Proteção contra SSRF e DNS rebinding.**
   - Destinos por allowlist de nomes de host fixos por adaptador. A entrada do usuário é só parâmetro da consulta (por exemplo, o domínio perguntado ao RDAP), nunca o destino da conexão. A VERITY não conecta ao host informado pelo usuário.
   - Servidores RDAP vindos do bootstrap da IANA só são usados se forem HTTPS e se o nome resolver para endereço público; o bootstrap é baixado com cadência controlada e validado.
   - O nome do destino é resolvido, o endereço é validado (rejeitando loopback, privado, link-local, CGNAT, multicast, reservado e o endereço de metadados de nuvem) e a conexão usa o endereço validado, com SNI e verificação de certificado do nome original. A validação é repetida a cada conexão, não só no cadastro.
   - HTTPS obrigatório, certificado verificado, sem redirecionamento automático (redirecionamento só para destino que também passa na allowlist e na validação), limite de tamanho de resposta e de tipos de conteúdo aceitos, sem proxy do ambiente.
   - Consultas DNS vão a resolvedores fixos configurados; a VERITY não resolve nem conecta ao host consultado.
4. **Tempo e resiliência.** Timeout por fonte entre 2 e 3 s, deadline global da API de 7500 ms (o cliente espera até 10 s), execução concorrente das fontes independentes e cancelamento das que passarem do prazo. Circuit breaker por fonte, limite de taxa de saída por fonte (respeitando os termos de cada uma) e no máximo uma nova tentativa, só para erro transitório e dentro do deadline.
5. **Cache por tipo de evidência**, com TTL próprio, resultados negativos com TTL menor e chave sem dado pessoal. Nenhum cache positivo ultrapassa a validade do registro assinado, e nenhuma evidência expirada sustenta confirmação positiva.
6. **Logs e métricas.** Sem valor consultado, sem corpo de resposta e sem segredo. Registram fonte, resultado (código), duração e idade do cache. As métricas existentes seguem o formato de contadores enumerados (`shared/kernel/metrics.py`).
7. **Degradação segura.** Fonte indisponível, lenta ou inválida gera `completeness: PARTIAL`, lista a fonte e o horário da tentativa e preserva o resultado das fontes locais válidas. Nunca gera confirmação positiva nem acusação.
8. **Segredos** só em variáveis de ambiente do backend, nunca no frontend, no repositório, em log ou em conversa. Sem chave, a fonte aparece como indisponível.

### Dados que podem sair da VERITY (decisão D7, LGPD)
| Dado | Pode ser enviado? | Destino e finalidade |
|---|---|---|
| Texto da mensagem | **Nunca** | Fica no backend, sem persistência nem log |
| Nome de host ou domínio registrável normalizado | Sim | RDAP, DNS e lista de ameaças, para avaliar o domínio |
| URL completa | Só sem consulta, fragmento nem credencial; por padrão só o host | Lista de ameaças, quando a fonte exige URL |
| E-mail | Só a parte do domínio | RDAP, DNS (SPF, DMARC) |
| Telefone | Nunca | Nenhuma fonte externa |
| Código de referência | Nunca | Só o registro assinado local |
| Endereço de carteira, chain ID, dados de transação | Sim (dados públicos de cadeia) | RPC e ABI pública, para leitura e decodificação |
| CNPJ | Nunca | Consulta à base local (ADR-0022) |
| Token, cabeçalhos, IP ou identificação do usuário | Nunca | A consulta parte do backend; o IP do servidor é visível à fonte |

A interface avisa, de forma clara, que o domínio informado é consultado em fontes públicas. Cada fonte nova exige registro da finalidade e conferência dos termos de uso antes da ativação.

### Testes obrigatórios
- Arquitetura: rede somente nos pacotes autorizados; domínio e aplicação sem bibliotecas de rede.
- SSRF: endereços privados, loopback, link-local, metadados, redirecionamento para fora da allowlist, rebinding (primeira resolução pública, segunda privada), esquemas não HTTPS, resposta acima do limite.
- Contrato dos adaptadores com respostas gravadas; nenhum teste do CI usa a internet.
- Degradação: cada fonte falhando, lenta e inválida, com o estado e a completude esperados.

## Alternativas descartadas
- Rede no domínio ou nos casos de uso: perde a reprodutibilidade e a análise de arquitetura.
- Serviço terceiro único de reputação que receba a mensagem: viola a minimização de dados.
- LLM para resumir ou decidir: vedado pelo ADR-0008.

## Consequências
- O teste de arquitetura atual precisa ser alterado de propósito, com revisão, junto com a primeira fonte.
- Cada fonte nova traz custo de manutenção (termos, limites, mudanças de formato).
- A latência passa a depender de terceiros; por isso o deadline, o cache e o resultado parcial fazem parte do contrato.

## Nota — 2026-12-04 (aceitação e primeira implementação: leitura EVM)
- Implementado em `apps/backend/src/verity/transaction_intelligence/infrastructure/evm_rpc.py`, autorizado no teste de arquitetura a abrir conexão (junto com o cliente regulatório já existente).
- Um `NetworkReader` por rede da D3 e um `EndpointClient` por endpoint (primário e secundário opcional). Destino só por `EVM_RPC_<REDE>_PRIMARY` e `EVM_RPC_<REDE>_SECONDARY`, com host obrigatoriamente em `EVM_RPC_ALLOWED_HOSTS`.
- **Transporte.** HTTPS na porta 443, sem credencial de usuário na URL e sem proxy do ambiente. Todos os endereços resolvidos precisam ser públicos; a conexão vai ao endereço validado, com SNI e verificação do certificado do nome original. Não há redirecionamento, e a resposta tem no máximo 2 MiB.
- **Tempos e tentativas.** O timeout é de 2,5 s por pedido, dentro de um prazo de 7,5 s por consulta. Há no máximo uma nova tentativa, no secundário quando existe. Cada endpoint tem um circuit breaker: ele abre depois de 3 falhas e libera uma tentativa depois de 30 s.
- **Rede conferida.** `eth_chainId` é conferido antes de ler e de novo a cada 5 minutos. Divergência recusa o endpoint (`RPC_CHAIN_ID_MISMATCH`).
- **Leitura.** Os métodos estão em allowlist (`eth_chainId`, `eth_blockNumber`, `eth_getTransactionByHash`, `eth_getTransactionReceipt`, `eth_getCode`). Não existe método de escrita, assinatura ou simulação.
- **Resposta.** O hash devolvido pelo provedor precisa ser o pedido, e todos os campos são validados antes do uso.
- **Segredo.** A URL configurada é segredo: não aparece em log, erro nem resposta. Só o papel do endpoint (primário ou secundário) é exposto.
- **Limite.** A VERITY confia no provedor configurado; ela confere a rede e o formato, não o consenso. Isso é declarado em toda resposta (`RPC_PROVIDER_IS_TRUSTED`).
- **Pendente:** os adaptadores RDAP, DNS, listas de ameaças e ABI pública deste ADR.
