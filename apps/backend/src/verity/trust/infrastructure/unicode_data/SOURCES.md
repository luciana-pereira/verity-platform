# Dados Unicode 15.0.0 (D-2B-3)

Usados em runtime pelo adaptador `unicode_security.py` para o skeleton de confusáveis (UTS #39) e a resolução de scripts. Versão 15.0.0, a mesma do `unicodedata` do Python 3.12. Sem modificação; `.gitattributes` marca o diretório como `-text -whitespace`.

| Arquivo | Origem |
|---|---|
| `confusables.txt` | https://www.unicode.org/Public/security/15.0.0/confusables.txt |
| `Scripts.txt` | https://www.unicode.org/Public/15.0.0/ucd/Scripts.txt |
| `ScriptExtensions.txt` | https://www.unicode.org/Public/15.0.0/ucd/ScriptExtensions.txt |
| `PropertyValueAliases.txt` | https://www.unicode.org/Public/15.0.0/ucd/PropertyValueAliases.txt (nomes curtos de scripts) |

Licença: Unicode License v3, texto em `UNICODE-LICENSE.txt` (https://www.unicode.org/license.txt). Os arquivos não são relicenciados como MIT.

SHA-256 (verificado na carga do adaptador e nos testes):

```
2b10130885c3370b101c52d7baedc452ab7f0e257b86c1e52ee657ecfc29ce64  confusables.txt
cca85d830f46aece2e7c1459ef1249993dca8f2e46d51e869255be140d7ea4b0  Scripts.txt
7e07313d9d0bee42220c476b64485995130ae30917bbcf7780b602d677d7e33f  ScriptExtensions.txt
13a7666843abea5c6b7eb8c057c57ab9bb2ba96cfc936e204224dd67d71cafad  PropertyValueAliases.txt
e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96  UNICODE-LICENSE.txt
```
