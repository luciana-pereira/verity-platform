# Test Strategy

## Pirâmide

1. **Unitários:** value objects, normalização, regras de estado, risco e templates da Lina.
2. **Integração:** repositórios, assinatura Ed25519, API e adaptador Anvil local.
3. **Contrato:** schemas HTTP e DTOs entre contextos.
4. **Frontend:** componentes, estados de erro, acessibilidade e temas.
5. **E2E:** jornadas principais com dados sintéticos.
6. **Segurança:** testes contra a cópia do laboratório explicitamente autorizada.

## Casos mínimos de Trust

- assinatura válida;
- payload alterado;
- assinatura inválida;
- registro expirado;
- `not_before` futuro;
- sequência inferior à última sequência confiável;
- canal revogado;
- domínio semelhante, mas diferente;
- IDN/punycode;
- serviço indisponível;
- chave desconhecida/rotacionada.

## Métricas

Medir verdadeiros positivos, falsos positivos, verdadeiros negativos e falsos negativos separadamente. Explicar conjunto sintético, tamanho, limites e casos não cobertos. Não apresentar acurácia isolada como prova de segurança.

## EVM

Testar chain ID permitido, endpoint rejeitado, calldata inválida, função desconhecida, approval limitado, approval ilimitado, spender reconhecido/não reconhecido e falha do nó. Confirmar que a simulação reverte o snapshot e não persiste estado.

## Evidências

Guardar comandos, versões, timestamp, resultado e commit. Não incluir segredos, tokens ou dados reais. Screenshots não substituem logs de teste.
