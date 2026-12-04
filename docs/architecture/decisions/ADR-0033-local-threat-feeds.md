# ADR-0033: Feeds comunitários de ameaça, locais
- Status: Accepted (2026-12-04). Implementado; só ativo com `THREAT_FEED_PATH` e `IDENTIFICATION_EVIDENCE_ENABLED=true`.
- Data: 2026-12-04
- Relacionados: ADR-0020, ADR-0028.

## Decisão
1. **Arquivo local.** A operação baixa um feed comunitário gratuito, por exemplo a lista do OpenPhish ou do URLhaus, conforme os termos de cada um, para um arquivo fora do repositório. A VERITY só lê esse arquivo e não consulta nenhuma fonte de ameaça por pedido.
2. **Formato:** uma URL ou um domínio por linha, com `#` para comentários. O arquivo é recarregado quando muda e tem no máximo 32 MiB.
3. **Sem arquivo:** a fonte fica `UNAVAILABLE`; isso nunca vira "não listado".
4. **Interpretação.** Estar no feed é o sinal `LISTED_IN_THREAT_FEED`, com o nome do arquivo como fonte. Não estar não indica nada.

## Pendências
O download automatizado do feed não está implementado e é responsabilidade da operação.
