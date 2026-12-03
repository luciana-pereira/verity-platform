"""Lista controlada de marcas para a comparação de domínios (ADR-0023).
Esta lista NÃO é o registro confiável. Ela só serve para (1) notar um domínio que contém ou
imita o nome de uma marca e (2) evitar falso positivo: o domínio oficial listado e seus
subdomínios não geram sinal. Constar aqui nunca torna um domínio `RECOGNIZED`; só o registro
assinado confirma canais (ADR-0009).
Incluir ou remover marca é decisão da equipe (muda `BRANDS_VERSION`). Os domínios abaixo
devem ser conferidos contra o site oficial de cada instituição antes da publicação.
Os nomes (`tokens`) são ASCII minúsculo, sem hífen e sem acento.
"""
from dataclasses import dataclass
from typing import Final

BRANDS_VERSION: Final = "brands-2026-12-03"


@dataclass(frozen=True)
class Brand:
    name: str  # grafia de exibição
    tokens: tuple[str, ...]
    official_domains: tuple[str, ...]  # A-label; o domínio e todos os seus subdomínios


BRANDS: Final[tuple[Brand, ...]] = (
    Brand("Itaú", ("itau",), ("itau.com.br",)),
    Brand("Bradesco", ("bradesco",), ("bradesco.com.br",)),
    Brand("Banco do Brasil", ("bancodobrasil", "bb"), ("bb.com.br", "bancodobrasil.com.br")),
    Brand("Caixa", ("caixa",), ("caixa.gov.br",)),
    Brand("Santander", ("santander",), ("santander.com.br",)),
    Brand("Nubank", ("nubank",), ("nubank.com.br",)),
    Brand("Banco Inter", ("bancointer",), ("bancointer.com.br", "inter.co")),
    Brand("Mercado Pago", ("mercadopago",), ("mercadopago.com.br",)),
    Brand("Mercado Livre", ("mercadolivre",), ("mercadolivre.com.br",)),
    Brand("PicPay", ("picpay",), ("picpay.com",)),
    Brand("Sicredi", ("sicredi",), ("sicredi.com.br",)),
    Brand("Sicoob", ("sicoob",), ("sicoob.com.br",)),
    Brand("Correios", ("correios",), ("correios.com.br",)),
    Brand("Serasa", ("serasa",), ("serasa.com.br",)),
    Brand("B3", ("b3",), ("b3.com.br",)),
    Brand("Binance", ("binance",), ("binance.com",)),
)

# Encurtadores comuns. O destino NÃO é resolvido (sem rede): só se avisa que ele não é visível.
SHORTENER_HOSTS: Final = frozenset({
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "ow.ly",
    "buff.ly", "shorturl.at", "t.ly", "tiny.cc",
})
