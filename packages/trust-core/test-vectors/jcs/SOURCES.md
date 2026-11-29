# Vetores JCS (RFC 8785)

Vetores publicados não são alterados: são o contrato entre backend e signer (ADR-0013). Os arquivos são comparados byte a byte; `.gitattributes` os marca como `-text` para o Git não converter fim de linha.

| Arquivos | Origem | Licença |
|---|---|---|
| `rfc8785-cyberphone/input/*.json`, `rfc8785-cyberphone/output/*.json` | Implementação de referência do autor da RFC 8785: https://github.com/cyberphone/json-canonicalization, diretório `testdata/`, commit `32a48195b9b20fe67b1795e39e4509f14d860b45`, obtidos em 2026-11-28, sem modificação | Apache License 2.0, Copyright 2018 Anders Rundgren |
| `rfc8785-appendix-b-numbers.json` | RFC 8785, Apêndice B, Tabela 1 (valores IEEE 754 e sua serialização), transcrita com citação | Dados factuais da RFC; texto da RFC sob IETF Trust |

## Licença dos vetores de terceiros
- O repositório é MIT (`LICENSE` na raiz). Os arquivos de `rfc8785-cyberphone/input/` e `rfc8785-cyberphone/output/` **não** são relicenciados como MIT: continuam sob Apache License 2.0.
- `rfc8785-cyberphone/UPSTREAM-LICENSE`: aviso de copyright e licença do projeto de origem, copiado sem alteração (fim de linha CRLF original).
- `rfc8785-cyberphone/LICENSE-2.0.txt`: texto integral da Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0.txt), exigido pela seção 4(a).
- O projeto de origem não tem arquivo `NOTICE` no commit usado; não há aviso adicional a reproduzir (seção 4(d)).
- Os arquivos não foram modificados; não há aviso de modificação a incluir (seção 4(b)).
- Resumo para quem usa o repositório: `THIRD_PARTY_NOTICES.md` na raiz.

SHA-256 dos arquivos copiados (caminhos relativos a `rfc8785-cyberphone/`):

```
e503b6d71d1afa595b1c74b1016445c944cd89f90418066b23de1aeda7d17563  input/arrays.json
03676a951cd8753ac62589f72eb2105cc782c33425418cfe1d517c111f6e5d5a  input/french.json
d66893805be1784116af50af3110d08766c70a6b4aad93374723f72346e7aaa6  input/structures.json
4621864e014d4a805a563f55b9ea20aba4a2d2dc09c7394f625496998c00702c  input/unicode.json
c4a041b503d6bc236036ef44db4dac499272f60fc22c40dc3b7a54870ba6f1c3  input/values.json
a3a905266bd4a49a969274ea69baa14ee0c4af0ead926d6fa2b7612b4af75387  input/weird.json
099601b171cafed97c333f8878d68e7f8c8f795412adb34b2fdcf0e7c7beac42  output/arrays.json
d99d0ebdcb0033cb858cfa830ae46bc0fb3309413b271f1da828c89901a27ed5  output/french.json
605f65004ec2db7692522a0852c22f1c989e036d547e88963d1a3143cf3195d5  output/structures.json
0d99aad92a125196ff887876643fd3206786a84ddce2cee52ba4ad256d2381d3  output/unicode.json
2d5e01a318d0f0879ab568c4be289c8b1f64ef8921a53c6277d5e069978baacb  output/values.json
6af595a9aa80110b964b4de3f82a05fa6ae7423005019bacfa2620dddc4e94d1  output/weird.json
6821faaddedf2d78c95bb6d98b127e9e616097afd2f6bcc34389f000d13ab12d  UPSTREAM-LICENSE
cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30  LICENSE-2.0.txt
```
