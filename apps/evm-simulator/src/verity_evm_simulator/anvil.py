"""Ciclo de vida do Anvil e do estado inicial determinístico.

Sequência de inicialização (ADR-0024):
1. inicia o processo `anvil` só no loopback, sem fork e com o mnemônico público padrão;
2. espera o RPC responder;
3. confere o chain ID 31337;
4. implanta o `DemoToken` por transação real e confere o endereço determinístico;
4a. implanta o `DivergentToken` (fixture divergente de teste, D-TX-5) pela mesma conta, também
    em endereço determinístico, e distribui o saldo inicial dele;
5. distribui saldos e a autorização inicial por transações reais, com receipt `0x1`;
6. confere o estado inicial lido do contrato;
7. só então marca o simulador como pronto.

Se o processo morrer ou o RPC parar de responder, `ensure_ready` recria tudo do zero.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .abi import (
    SEL_ALLOWANCE,
    SEL_APPROVE,
    SEL_BALANCE_OF,
    SEL_TRANSFER,
    decode_uint,
    encode_call,
    keccak_hex,
    to_checksum,
)
from .config import ANVIL_HOST, ANVIL_PORT, CHAIN_ID
from .rpc import RpcClient, RpcError

log = logging.getLogger("verity.evm_simulator")

TOKEN_UNIT = 10**18
INITIAL_SUPPLY = 1_000_000 * TOKEN_UNIT
INVESTOR_TOKENS = 1_000 * TOKEN_UNIT
INITIAL_OPERATOR_ALLOWANCE = 200 * TOKEN_UNIT
GAS_LIMIT = 300_000

# Contas públicas do mnemônico padrão do Anvil ("test test ... junk"). Conhecidas por todos, sem
# valor e válidas só neste Anvil descartável. O simulador nunca lê nem guarda chave privada: o
# Anvil assina com as contas desbloqueadas dele.
ISSUER = to_checksum("0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266")
INVESTOR = to_checksum("0x70997970c51812dc3a010c7d01b50e0d17dc79c8")
RECIPIENT = to_checksum("0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc")
OPERATOR = to_checksum("0x90f79bf6eb2c4f870365e785982e1f101e93b906")
# Primeiro contrato criado pela conta ISSUER (nonce 0): determinístico.
EXPECTED_TOKEN = to_checksum("0x5fbdb2315678afecb367f032d93f642f64180aa3")
# Terceiro contrato possível da conta ISSUER (nonce 2, depois da implantação e da transferência
# inicial do DemoToken): determinístico.
EXPECTED_DIVERGENT = to_checksum("0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0")
DIVERGENT_SUPPLY = 1_000_000 * TOKEN_UNIT

PARTICIPANTS: dict[str, str] = {
    ISSUER: "Emissor do token de demonstração",
    INVESTOR: "Ana (investidora de demonstração)",
    RECIPIENT: "Bruno (destinatário de demonstração)",
    OPERATOR: "Endereço não reconhecido (operador de demonstração)",
}


class SimulatorState(StrEnum):
    STARTING = "STARTING"
    READY = "READY"
    UNAVAILABLE = "UNAVAILABLE"


class InitializationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Token:
    address: str
    symbol: str = "VDT"
    decimals: int = 18
    # Keccak-256 do código implantado (`eth_getCode`), em hexadecimal com 0x; vazio se não lido.
    code_hash: str = ""
    role: str = "DEMO_TOKEN"


async def code_hash(rpc: RpcClient, address: str) -> str | None:
    """Keccak-256 do código no endereço, ou None quando não há código (conta)."""
    code = str(await rpc.call("eth_getCode", [address, "latest"]))
    if not code.startswith("0x") or len(code) % 2:
        raise InitializationError("código em formato inválido")
    if code == "0x":
        return None
    return "0x" + keccak_hex(bytes.fromhex(code[2:]))


def anvil_args() -> list[str]:
    return [
        "--host", ANVIL_HOST,
        "--port", str(ANVIL_PORT),
        "--chain-id", str(CHAIN_ID),
        "--accounts", "4",
        "--balance", "100",
        "--silent",
    ]


async def wait_receipt(rpc: RpcClient, tx_hash: str, attempts: int = 50) -> dict[str, object]:
    for _ in range(attempts):
        receipt = await rpc.call("eth_getTransactionReceipt", [tx_hash])
        if isinstance(receipt, dict):
            return receipt
        await asyncio.sleep(0.05)
    raise InitializationError("receipt não disponível")


async def send(rpc: RpcClient, sender: str, to: str | None, data: str,
               value: int = 0) -> dict[str, object]:
    tx: dict[str, str] = {"from": sender, "data": data, "gas": hex(GAS_LIMIT * 4 if to is None
                                                                    else GAS_LIMIT)}
    if to is not None:
        tx["to"] = to
    if value:
        tx["value"] = hex(value)
    tx_hash = await rpc.call("eth_sendTransaction", [tx])
    return await wait_receipt(rpc, str(tx_hash))


async def token_balance(rpc: RpcClient, token: str, account: str) -> int:
    result = await rpc.call("eth_call", [{"to": token,
                                          "data": encode_call(SEL_BALANCE_OF, account)}, "latest"])
    return decode_uint(str(result))


async def token_allowance(rpc: RpcClient, token: str, owner: str, spender: str) -> int:
    data = encode_call(SEL_ALLOWANCE, owner, spender)
    result = await rpc.call("eth_call", [{"to": token, "data": data}, "latest"])
    return decode_uint(str(result))


async def deploy_fixtures(rpc: RpcClient, bytecode_hex: str) -> Token:
    chain = decode_uint(str(await rpc.call("eth_chainId", [])))
    if chain != CHAIN_ID:
        raise InitializationError("chain ID diferente de 31337")
    deploy = await send(rpc, ISSUER, None, "0x" + bytecode_hex + format(INITIAL_SUPPLY, "064x"))
    if deploy.get("status") != "0x1" or not isinstance(deploy.get("contractAddress"), str):
        raise InitializationError("implantação do token falhou")
    address = to_checksum(str(deploy["contractAddress"]))
    if address != EXPECTED_TOKEN:
        raise InitializationError("endereço do token não é o determinístico esperado")
    steps = [
        (ISSUER, encode_call(SEL_TRANSFER, INVESTOR, INVESTOR_TOKENS)),
        (INVESTOR, encode_call(SEL_APPROVE, OPERATOR, INITIAL_OPERATOR_ALLOWANCE)),
    ]
    for sender, data in steps:
        receipt = await send(rpc, sender, address, data)
        if receipt.get("status") != "0x1":
            raise InitializationError("transação do estado inicial falhou")
    if (await token_balance(rpc, address, INVESTOR) != INVESTOR_TOKENS
            or await token_allowance(rpc, address, INVESTOR, OPERATOR)
            != INITIAL_OPERATOR_ALLOWANCE):
        raise InitializationError("estado inicial diferente do esperado")
    digest = await code_hash(rpc, address)
    if digest is None:
        raise InitializationError("token sem código")
    return Token(address=address, code_hash=digest)


async def deploy_divergent(rpc: RpcClient, bytecode_hex: str) -> Token:
    """Fixture divergente (D-TX-5): implantada depois do DemoToken, pela mesma conta."""
    deploy = await send(rpc, ISSUER, None, "0x" + bytecode_hex + format(DIVERGENT_SUPPLY, "064x"))
    if deploy.get("status") != "0x1" or not isinstance(deploy.get("contractAddress"), str):
        raise InitializationError("implantação da fixture divergente falhou")
    address = to_checksum(str(deploy["contractAddress"]))
    if address != EXPECTED_DIVERGENT:
        raise InitializationError("endereço da fixture divergente não é o esperado")
    receipt = await send(rpc, ISSUER, address, encode_call(SEL_TRANSFER, INVESTOR, INVESTOR_TOKENS))
    if receipt.get("status") != "0x1" or await token_balance(rpc, address, INVESTOR) \
            != INVESTOR_TOKENS:
        raise InitializationError("estado inicial da fixture divergente diferente do esperado")
    digest = await code_hash(rpc, address)
    if digest is None:
        raise InitializationError("fixture divergente sem código")
    return Token(address=address, symbol="VXT", code_hash=digest, role="DIVERGENT_TEST_CONTRACT")


class AnvilManager:
    """Um único Anvil por processo; todas as operações de estado passam pelo `lock`."""

    def __init__(self, rpc: RpcClient, anvil_bin: str, contract_bin_path: str,
                 start_timeout_s: float = 20.0, divergent_bin_path: str | None = None) -> None:
        self.rpc = rpc
        self._bin = anvil_bin
        self._contract_path = contract_bin_path
        # Sem caminho, a fixture divergente não é implantada e os cenários dela são recusados.
        self._divergent_path = divergent_bin_path
        self.divergent: Token | None = None
        self._timeout = start_timeout_s
        self._process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self.state = SimulatorState.STARTING
        self.token: Token | None = None
        self.starts = 0

    def _bytecode(self, path: str | None = None) -> str:
        text = Path(path or self._contract_path).read_text(encoding="ascii").strip()
        if not text or any(c not in "0123456789abcdef" for c in text.lower()):
            raise InitializationError("bytecode do contrato inválido")
        return text.lower()

    async def _spawn(self) -> None:
        self._process = await asyncio.create_subprocess_exec(
            self._bin, *anvil_args(),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)

    async def _wait_rpc(self) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._timeout
        while loop.time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                raise InitializationError("o processo anvil terminou na inicialização")
            with contextlib.suppress(RpcError):
                await self.rpc.call("eth_chainId", [])
                return
            await asyncio.sleep(0.1)
        raise InitializationError("RPC do anvil não respondeu a tempo")

    async def stop(self) -> None:
        process, self._process = self._process, None
        if process is not None and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()

    async def start(self) -> None:
        """Inicia (ou reinicia) o Anvil e recria o estado inicial. Chamar com `lock` adquirido."""
        self.state = SimulatorState.STARTING
        self.token = None
        self.divergent = None
        await self.stop()
        try:
            bytecode = self._bytecode()
            divergent = None if self._divergent_path is None \
                else self._bytecode(self._divergent_path)
            await self._spawn()
            await self._wait_rpc()
            self.token = await deploy_fixtures(self.rpc, bytecode)
            if divergent is not None:
                self.divergent = await deploy_divergent(self.rpc, divergent)
        except (OSError, RpcError, InitializationError) as exc:
            self.state = SimulatorState.UNAVAILABLE
            await self.stop()
            log.warning("simulator_start_failed reason=%s", type(exc).__name__)
            raise InitializationError(type(exc).__name__) from exc
        self.starts += 1
        self.state = SimulatorState.READY
        log.info("simulator_ready starts=%d", self.starts)

    def process_alive(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def healthy(self) -> bool:
        if self.state is not SimulatorState.READY or not self.process_alive():
            return False
        try:
            chain = decode_uint(str(await self.rpc.call("eth_chainId", [])))
        except (RpcError, ValueError):
            return False
        return chain == CHAIN_ID

    async def ensure_ready(self) -> Token:
        """Garante um Anvil saudável; reinicia e recria o estado se preciso. Exige `lock`."""
        if not await self.healthy():
            await self.start()
        if self.token is None:
            raise InitializationError("token ausente")
        return self.token
