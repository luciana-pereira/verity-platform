# ADR-0030: DNS sobre HTTPS em resolvedor fixo
- Status: Accepted (2026-12-04). Implementado e testado com respostas no formato documentado; desligado por padrão.
- Data: 2026-12-04
- Relacionados: ADR-0020, ADR-0028.

## Decisão
1. **Resolvedor.** Um único resolvedor público fixo, `cloudflare-dns.com` (`/dns-query`, `application/dns-json`), pelo cliente de saída restrito. A VERITY não resolve nem conecta ao domínio consultado. Nenhuma dependência nova: `dnspython` continua proibido pelo teste de arquitetura.
2. **Consultas.** NS primeiro; NXDOMAIN encerra ali. Depois A, MX, TXT (SPF) e `_dmarc` TXT. O timeout por consulta é um terço do da fonte.
3. **Fatos guardados:** o domínio resolve, quantidade de NS, presença de MX, SPF e DMARC, e o indicador DNSSEC do resolvedor. Endereços IP e textos de TXT não são guardados.
4. **Interpretação.** São fatos exibidos. Ter MX, SPF, DMARC ou DNSSEC não indica legitimidade. "Não resolve" é só sinal informativo.

## Custos
Gratuito, sujeito aos termos do resolvedor. Cache de 10 min por domínio registrável.
