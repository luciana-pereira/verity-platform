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
    # Endereço de escuta validado em Settings: loopback por padrão (ver config.py).
    # limit_concurrency: última barreira de conexões e tarefas (503 do próprio uvicorn), acima do
    # limite de pedidos em andamento da aplicação, que responde 503 `SIMULATOR_BUSY` em JSON.
    uvicorn.run(create_app(settings), host=settings.bind_host, port=settings.port,
                workers=1, access_log=False, proxy_headers=False, server_header=False,
                limit_concurrency=settings.http_limit_concurrency, timeout_keep_alive=5)


if __name__ == "__main__":
    main()
