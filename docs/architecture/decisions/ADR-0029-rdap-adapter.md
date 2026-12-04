# ADR-0029: Adaptador RDAP com bootstrap da IANA
- Status: Accepted (2026-12-04). Implementado e testado com respostas gravadas; desligado por padrão (`IDENTIFICATION_EVIDENCE_ENABLED`).
- Data: 2026-12-04
- Relacionados: ADR-0020, ADR-0028, ADR-0022.

## Decisão
1. **Rede.** Só pelo cliente de saída restrito do Trust (`regulatory/egress.py`): HTTPS 443, host em allowlist, IP público validado e fixado a cada conexão, redirecionamento só para host também permitido e limite de tamanho (bootstrap 512 KiB, resposta 256 KiB). Timeout de 2,5 s por fonte, dentro do prazo do roteador.
2. **Bootstrap.** `https://data.iana.org/rdap/dns.json` é baixado no máximo a cada 24 h.
   - Uma entrada só é aceita com URL HTTPS, nome de host válido, porta 443 e sem credencial, consulta ou fragmento.
   - IP literal, porta ou credencial são descartados.
   - A allowlist de cada consulta é **só** o host indicado para aquele TLD.
3. **Dado enviado:** só o domínio registrável, no caminho `domain/<registrável>`.
4. **Titular.**
   - Pessoa jurídica: só quando o RDAP informa CNPJ com dígitos verificadores válidos; ficam a razão social e o CNPJ.
   - CPF, titular sem documento ou CNPJ inválido: nome e documento são descartados no próprio adaptador, antes de cache, log ou resposta (`NATURAL_PERSON_WITHHELD` ou `UNDISCLOSED`).
5. **Fatos guardados:** situação ativa, datas de registro e expiração, nome da registradora, quantidade de servidores DNS e DNSSEC da delegação. Contatos não são lidos.
6. **Resultados:** 404 vira `NOT_FOUND`; 429 vira `RATE_LIMITED`; falha de rede ou endereço não público vira `UNAVAILABLE`; formato inválido vira `INVALID`; TLD sem servidor no bootstrap vira `NOT_FOUND`.

## Custos e limites
- Gratuito.
- O Registro.br publica uma política de uso e limita pedidos por IP; o IP do Render é compartilhado. O cache de 6 h e o limite de 5 domínios por pedido protegem a cota.
- Os termos de cada servidor precisam ser conferidos antes de ativar em produção.

## Testes
- RDAP real de `google.com.br` gravado em 2026-12-04 e reduzido, e bootstrap reduzido.
- Pessoa física sintética.
- Bootstrap com destinos de SSRF.
- O cliente restrito real recusando endereço privado.
- Classificação de 404, 429 e JSON inválido.
