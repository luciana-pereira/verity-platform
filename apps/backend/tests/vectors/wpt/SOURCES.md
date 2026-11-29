# Vetores WHATWG URL e IDNA (web-platform-tests)

Usados para validar a compatibilidade do adaptador `ada-url` (Q-DEP-4) com o algoritmo WHATWG URL e o "domain to ASCII" (UTS #46 não transicional). Sem modificação; `.gitattributes` marca o diretório como `-text -whitespace`.

| Arquivo | Origem |
|---|---|
| `IdnaTestV2.json`, `toascii.json`, `urltestdata.json` | https://github.com/web-platform-tests/wpt, `url/resources/`, commit `7171919fcff069da8967607ec3729a326542a851`, obtidos em 2026-11-28 |

Licenças:
- web-platform-tests: 3-Clause BSD License, texto em `UPSTREAM-LICENSE.md` (cópia do `LICENSE.md` de origem).
- `IdnaTestV2.json` é gerado a partir dos dados de teste do Unicode (UTS #46, `IdnaTestV2.txt`): Unicode License v3, texto em `UNICODE-LICENSE.txt` (https://www.unicode.org/license.txt).

Os arquivos não são relicenciados como MIT.

SHA-256:

```
84de621e5239676e59e5a3e68ef3e2b1acde9da5480a633d2ef446ef03238b76  IdnaTestV2.json
644eba9d5b593df8095cfa307222f3014542ff9cc02d555f8e5660059d80470f  toascii.json
24b83b7d2f1b29d041822c8b055c94f961caa7a284eaf019d0d5e040d7bd4bef  urltestdata.json
5fac07febb0e2a97fb0d7b0def149ec08b642e1ba4b9c345283ab1cbd2af6570  UPSTREAM-LICENSE.md
e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96  UNICODE-LICENSE.txt
```
