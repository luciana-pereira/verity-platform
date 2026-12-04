"""Ponto de entrada: `python -m verity_evm_simulator`. Um único worker (estado em processo)."""

from __future__ import annotations

import logging

import uvicorn

from .app import create_app
from .config import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Cada chamada ao Anvil geraria uma linha; só avisos e erros do cliente HTTP vão ao log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings.from_env()
    # access_log desligado: a URL e o cliente não são necessários e o corpo nunca é registrado.
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port,  # noqa: S104
                workers=1, access_log=False, proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
