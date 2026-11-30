# Vetores Ed25519

Vetores publicados não são alterados: são o contrato entre backend e signer (ADR-0013). `.gitattributes` marca este diretório como `-text -whitespace`.

| Arquivo | Origem | Licença |
|---|---|---|
| `rfc8032-section-7.1.json` | RFC 8032 §7.1, TEST 1, 2, 3 e SHA(abc), transcritos sem as chaves secretas (somente verificação) | Dados factuais da RFC; texto da RFC sob IETF Trust |
| `wycheproof/ed25519_test.json` | Projeto Wycheproof: https://github.com/C2SP/wycheproof, `testvectors_v1/ed25519_test.json`, commit `65ca494727a52944c204441c860b039e6786b99b`, obtido em 2026-11-28, sem modificação | Apache License 2.0 (texto integral em `wycheproof/UPSTREAM-LICENSE`, cópia do `LICENSE` de origem; o projeto não tem `NOTICE`) |

Os arquivos de `wycheproof/` não são relicenciados como MIT.

SHA-256:

```
44d0d18483809249e66eeb14ad8aa9f3cb09b4986955f75e2229e0f9ec34e80d  rfc8032-section-7.1.json
ea80ffebac085e21cb9d3e903e7fa2b448d96702da5b31f061d0b83b430b74b3  wycheproof/ed25519_test.json
58d1e17ffe5109a7ae296caafcadfdbe6a7d176f0bc4ab01e12a689b0499d8bd  wycheproof/UPSTREAM-LICENSE
```

Wycheproof: 210 testes (117 `valid`, 64 `invalid`, 29 `acceptable`). Os `acceptable` (por exemplo, chave de ordem pequena) dependem da implementação; o VERITY só aceita chaves das âncoras de confiança.
