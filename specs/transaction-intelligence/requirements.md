# Spec — Transaction Intelligence

## Objetivo

Explicar em linguagem simples o efeito de uma transação EVM sintética antes de assinatura.

## Requisitos

- FR-TX-01: Validar chain ID, endereço, calldata e limites de payload.
- FR-TX-02: Decodificar somente selectors/ABIs suportados; desconhecidos permanecem desconhecidos.
- FR-TX-03: Representar valores em inteiros de unidade mínima.
- FR-TX-04: Distinguir transferência, aprovação e aprovação para operador.
- FR-TX-05: Classificar risco por regras determinísticas e apresentar justificativas.
- FR-TX-06: Executar simulação apenas em Anvil local com chain ID 31337.
- FR-TX-06A (2026-12-04, ADR-0005 emenda D3, ADR-0020): Ler, somente leitura, transações publicadas em Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453) por adaptadores independentes, com `eth_chainId` conferido, RPC primário e secundário em allowlist, timeout, no máximo uma nova tentativa e circuit breaker. MUST NOT assinar, transmitir ou simular transações nessas redes. Rede sem provedor responde `RPC_NOT_CONFIGURED`.
- FR-TX-06B (2026-12-04, ADR-0021): Na consulta de transação publicada, MAY mostrar decodificação auxiliar com ABI verificada do Sourcify v2, rotulada "Fonte externa: Sourcify" com rede, endereço, nível de correspondência e horário. MUST validar rede, endereço, correspondência do runtime e hash do bytecode; MUST NOT alterar risco, nível, `reason_codes` nem a decodificação do catálogo; seletor sem ABI confiável continua `UNKNOWN_FUNCTION`.
- FR-TX-07: Informar claramente se o resultado é decodificação estática ou simulação EVM.
- FR-TX-08: Se Anvil estiver indisponível, retornar `SIMULATION_UNAVAILABLE`.

## Critérios de aceite

- `approve(MAX_UINT256)` é explicado como permissão ilimitada, não transferência imediata.
- O estado de simulação é revertido após a execução.
- RPC externo ou chain ID não permitido é rejeitado.
- A Lina usa mensagens determinísticas selecionadas por códigos de motivo.
## Requisitos adicionados em 2026-11-28 (Lote 4, planned)
Design em `specs/transaction-intelligence/design.md`; decisões em `docs/architecture/decision-register.md`.
- FR-TX-09: O sistema MUST suportar somente o catálogo explícito de funções versionado e MUST NOT afirmar semântica de `approve` ou `transferFrom` sem perfil de contrato registrado.
- FR-TX-10: Cada classificação MUST incluir regra, versão, nível, justificativa e evidência usada.
- FR-TX-11: Regra sem evidência suficiente MUST aparecer como não avaliada e MUST NOT contar como resultado favorável; o sistema MUST NOT usar a classificação `SAFE` nem afirmar que uma transação é segura.
- FR-TX-12: A comparação antes e depois MUST usar leituras de estado em unidades-base; eventos emitidos são evidência complementar.
- FR-TX-13: A simulação MUST respeitar limite de gás, timeouts e execução serializada; excedido qualquer limite, o resultado é `SIMULATION_UNAVAILABLE`.
- FR-TX-14 (emendado em 2026-12-06, D-TX-5 e ADR-0024): A API principal MUST NOT conectar ao Anvil nem a RPC de simulação. Ela MAY pedir a simulação ao simulador isolado do ADR-0024 pelo contrato `simulation-evidence-v1`, quando `EVM_SIMULATOR_API_URL` estiver configurada. Sem simulador, com falha, timeout ou resposta inválida, a simulação retorna `SIMULATION_UNAVAILABLE` com o motivo e a análise estática continua completa. Resultado de simulação enviado pelo cliente MUST NOT ser aceito como evidência.
- FR-TX-15: O sistema MUST distinguir transferência de moeda nativa para conta (EOA) de envio de valor a contrato, e MUST NOT descrever como transferência simples um destino cujo tipo não foi comprovado (adicionado na revisão integrada, decisão Q-TX-8).
## Critérios de aceite adicionados (planned)
- Seletor conhecido em contrato sem perfil é decodificado por tipo com semântica marcada como não confirmada.
- Análise estática lista as regras dependentes de simulação como não avaliadas.
- Nenhuma resposta contém nível ou texto equivalente a "seguro".
- Simulação com nó lento, fila cheia ou revert de snapshot não confirmado retorna `SIMULATION_UNAVAILABLE`.
