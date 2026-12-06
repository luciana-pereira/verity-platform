// Consulta somente leitura de uma transação publicada numa rede pública da decisão D3
// (Ethereum, Polygon PoS, BNB Smart Chain, Arbitrum One, Base). A VERITY lê pelo backend, que guarda
// os provedores RPC; o navegador nunca recebe endpoint nem chave. Nada é assinado nem enviado.
// ADR-0026: só redes habilitadas (EVM_RPC_ENABLED_CHAINS) e com provedor podem ser escolhidas.
import { type FormEvent, useEffect, useState } from "react";
import { RateLimitedError } from "../../api";
import { type LookupFound, type LookupResponse, type NetworkInfo, type OnChainEvent, type OnChainStatus, lookupTransaction } from "./api";
import { formatAmount } from "./content";
import { Counterparties } from "./Counterparties";
import { ExternalAbiPanel } from "./ExternalAbiPanel";
import { classifyRisk } from "./risk";

const HASH = /^0x[0-9a-fA-F]{64}$/;

const READ_TEXT: Record<string, string> = {
  AVAILABLE: "leitura disponível",
  NOT_CONFIGURED: "leitura não configurada nesta publicação",
  TEMPORARILY_UNAVAILABLE: "leitura temporariamente indisponível",
  DISABLED: "rede desabilitada nesta publicação",
};

const UNAVAILABLE_TEXT: Record<string, string> = {
  RPC_NOT_CONFIGURED: "Esta publicação não tem provedor configurado para essa rede. Nenhuma leitura foi feita.",
  RPC_UNAVAILABLE: "O provedor da rede não respondeu ou não forneceu os dados agora. Nenhum resultado foi inferido; tente de novo em instantes.",
  RPC_TEMPORARILY_DISABLED: "A leitura dessa rede foi suspensa por alguns segundos depois de falhas seguidas. Tente de novo em instantes.",
  RPC_CHAIN_ID_MISMATCH: "O provedor configurado respondeu com outra rede e foi recusado. Nenhum dado foi usado.",
  RPC_INVALID_RESPONSE: "O provedor respondeu fora do formato esperado. O resultado foi descartado.",
  RPC_NETWORK_DISABLED: "Esta rede não está habilitada nesta publicação. Nenhuma leitura foi feita.",
};

const LIMITATION_TEXT: Record<string, string> = {
  READ_ONLY_PUBLIC_NETWORK: "Consulta somente leitura numa rede pública: a VERITY não assina, não envia e não altera nada.",
  NOT_A_SIMULATION: "Isto não é uma simulação: são os dados que o provedor informou sobre a transação já publicada.",
  NO_SIGNING_OR_BROADCAST: "A VERITY nunca pede sua chave nem transmite transações.",
  STATE_MAY_HAVE_CHANGED: "Saldos, autorizações e o código dos contratos podem ter mudado depois desta transação.",
  RPC_PROVIDER_IS_TRUSTED: "A resposta depende do provedor RPC configurado; a VERITY confere a rede (chain ID) e o formato, não o consenso da rede.",
  CONTRACT_CREATION_NOT_ANALYZED: "Criação de contrato: a chamada não é analisada.",
  CALLDATA_TOO_LARGE_FOR_ANALYSIS: "Dados da chamada grandes demais para a análise estática.",
  PENDING_TRANSACTION: "Transação ainda pendente: sem receipt, o resultado da execução não é conhecido.",
  RECEIPT_UNAVAILABLE: "O provedor não forneceu o receipt: o resultado da execução, o gás usado e os eventos não são conhecidos.",
  EXECUTION_STATUS_NOT_REPORTED: "Receipt sem campo de resultado, como em transações anteriores à atualização Byzantium (2017): sucesso ou falha não são informados.",
  PROVIDER_HISTORY_MAY_BE_INCOMPLETE: "O provedor configurado pode não manter todo o histórico antigo da rede.",
};

const STATUS_TEXT: Record<OnChainStatus, string> = {
  SUCCESS: "Executada com sucesso na rede",
  REVERTED: "Revertida pela rede (não teve efeito, mas o gás foi cobrado)",
  PENDING: "Pendente (ainda não incluída num bloco)",
  RECEIPT_UNAVAILABLE: "Incluída num bloco, mas o provedor não forneceu o receipt: o resultado da execução não é conhecido",
  STATUS_NOT_REPORTED: "Incluída num bloco; a rede não registrava o resultado da execução nessa época (antes da atualização Byzantium, 2017), então sucesso ou falha não são informados",
};

/** O que faltou nesta consulta. Vazio quando a rede informou transação, receipt e bloco. */
export function partialDataReasons(chain: LookupFound["on_chain"]): string[] {
  const reasons: string[] = [];
  if (chain.status === "PENDING") reasons.push("a transação ainda não tem receipt (pendente)");
  if (chain.status === "RECEIPT_UNAVAILABLE") reasons.push("o provedor não forneceu o receipt: resultado, gás usado e eventos são desconhecidos");
  if (chain.status === "STATUS_NOT_REPORTED") reasons.push("o receipt não informa se a execução teve sucesso");
  if (chain.status !== "PENDING" && (chain.block ?? null) === null) reasons.push("o cabeçalho do bloco não pôde ser lido");
  return reasons;
}

function eventText(event: OnChainEvent): string {
  if (event.kind === "APPROVAL_FOR_ALL") {
    return `Operador ${String(event.operator)} ${event.approved ? "autorizado" : "desautorizado"} para todos os itens de ${String(event.owner)}`;
  }
  const amount = event.amount ?? (event.token_id === null ? "?" : `item #${event.token_id}`);
  return event.kind === "TRANSFER"
    ? `Transferência de ${amount} (unidade mínima) de ${String(event.from)} para ${String(event.to)}`
    : `Autorização de ${amount} (unidade mínima) de ${String(event.owner)} para ${String(event.spender)}`;
}

const MISSING = "não informado pela rede";

function wei(value: string | null | undefined): string {
  return value === null || value === undefined ? MISSING : `${value} wei`;
}

// Gás, taxas e bloco (ADR-0026). Só exibe o que a rede informou; nada é estimado no navegador.
function FeesAndBlock({ chain }: { chain: LookupFound["on_chain"] }) {
  const block = chain.block;
  const unit = chain.fee_unit ?? chain.value_unit;
  return (
    <>
      <div><dt>Limite de gás</dt><dd>{chain.gas_limit ?? MISSING}</dd></div>
      <div><dt>Preço do gás efetivo</dt><dd>{wei(chain.effective_gas_price ?? chain.gas_price)}</dd></div>
      {(chain.max_fee_per_gas ?? null) !== null && (
        <div><dt>Taxa máxima / prioridade (EIP-1559)</dt><dd>{wei(chain.max_fee_per_gas)} / {wei(chain.max_priority_fee_per_gas)}</dd></div>
      )}
      <div><dt>Taxa de execução paga</dt><dd>{chain.execution_fee && chain.execution_fee_display
        ? formatAmount({ raw: chain.execution_fee, display: chain.execution_fee_display, unit })
        : chain.status === "PENDING" ? "ainda não cobrada (pendente)" : MISSING}</dd></div>
      {(chain.l1_fee ?? null) !== null && <div><dt>Taxa de dados na L1</dt><dd>{wei(chain.l1_fee)}</dd></div>}
      {block ? (
        <>
          <div><dt>Hash do bloco</dt><dd className="tx-mono">{block.hash}</dd></div>
          <div><dt>Horário do bloco (UTC)</dt><dd>{block.time}</dd></div>
          <div><dt>Transações no bloco</dt><dd>{block.transaction_count}</dd></div>
          <div><dt>Gás do bloco (usado / limite)</dt><dd>{block.gas_used} / {block.gas_limit}</dd></div>
        </>
      ) : chain.status !== "PENDING" && (
        <div><dt>Cabeçalho do bloco</dt><dd>indisponível nesta consulta; os demais dados não dependem dele</dd></div>
      )}
    </>
  );
}

type State = { kind: "idle" } | { kind: "loading" } | { kind: "error"; text: string } | { kind: "done"; response: LookupResponse };

/**
 * Rede que pode receber consulta: habilitada e com provedor. Desabilitada ou sem provedor aparece
 * na lista, com o motivo, mas não pode ser escolhida; o pedido falharia sem ler nada. Rede
 * temporariamente indisponível (circuit breaker) continua escolhível: ela volta sozinha.
 */
export function isReadable(network: NetworkInfo): boolean {
  return network.read !== "DISABLED" && network.read !== "NOT_CONFIGURED";
}

export function OnChainLookup({ networks }: { networks: NetworkInfo[] }) {
  const publicNetworks = networks.filter((n) => n.environment === "PUBLIC_MAINNET");
  const readableIds = publicNetworks.filter(isReadable).map((n) => n.chain_id);
  const [chainId, setChainId] = useState<number | null>(readableIds[0] ?? null);
  const [txHash, setTxHash] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const valid = HASH.test(txHash.trim());
  const readableKey = readableIds.join(",");

  // A lista chega depois da primeira renderização (GET /networks) e pode mudar: a rede escolhida
  // precisa continuar legível; se não estiver, passa a ser a primeira rede legível.
  useEffect(() => {
    const ids = readableKey === "" ? [] : readableKey.split(",").map(Number);
    setChainId((current) => (current !== null && ids.includes(current) ? current : ids[0] ?? null));
  }, [readableKey]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || chainId === null || state.kind === "loading") return;
    setState({ kind: "loading" });
    try {
      setState({ kind: "done", response: await lookupTransaction(chainId, txHash.trim()) });
    } catch (error) {
      setState({ kind: "error", text: error instanceof RateLimitedError
        ? "Muitas consultas em pouco tempo. Espere um minuto e tente de novo."
        : "Não foi possível consultar agora. Nenhum resultado foi inferido." });
    }
  }

  if (publicNetworks.length === 0) return null;
  const response = state.kind === "done" ? state.response : null;

  return (
    <section className="verify-card" aria-labelledby="onchain-title">
      <h2 id="onchain-title">Consultar uma transação publicada</h2>
      <p>
        Informe o hash de uma transação já publicada em uma rede pública. A VERITY <strong>só lê</strong> os dados pelo servidor,
        decodifica a chamada e os eventos e aplica as mesmas regras da análise estática. Ela não assina nem envia nada.
      </p>
      <form onSubmit={submit} noValidate>
        <label htmlFor="onchain-network">Rede</label>
        <select id="onchain-network" value={chainId ?? ""} onChange={(e) => setChainId(Number(e.target.value))}>
          {chainId === null && <option value="" disabled>Nenhuma rede com leitura disponível</option>}
          {publicNetworks.map((n) => (
            <option key={n.chain_id} value={n.chain_id} disabled={!isReadable(n)}>
              {n.name} (chain ID {n.chain_id}) — {READ_TEXT[n.read] ?? n.read}
            </option>
          ))}
        </select>
        {chainId === null && (
          <p className="tx-undetermined" role="status">
            Nenhuma rede pública tem leitura configurada nesta publicação. A análise estática acima continua disponível.
          </p>
        )}
        <label htmlFor="onchain-hash">Hash da transação (0x seguido de 64 caracteres hexadecimais)</label>
        <input id="onchain-hash" className="tx-mono" value={txHash} autoComplete="off" spellCheck={false}
          aria-invalid={txHash !== "" && !valid} aria-describedby="onchain-hash-help" onChange={(e) => setTxHash(e.target.value)} />
        <p id="onchain-hash-help" className="field-error" role="status">{txHash !== "" && !valid ? "Formato inválido: use 0x e 64 caracteres hexadecimais." : ""}</p>
        <button className="primary-button" type="submit" disabled={!valid || chainId === null || state.kind === "loading"}>
          {state.kind === "loading" ? "Consultando…" : "Consultar na rede"}
        </button>
      </form>
      <div className="results" aria-live="polite" aria-busy={state.kind === "loading"}>
        {state.kind === "error" && <p className="tx-undetermined" role="status">{state.text}</p>}
        {response?.result === "REJECTED" && <p className="tx-undetermined" role="status">Consulta recusada: rede ou hash fora do formato aceito. Nada foi lido.</p>}
        {response?.result === "UNAVAILABLE" && (
          <p className="tx-undetermined" role="status">{UNAVAILABLE_TEXT[response.reason_codes[0] ?? ""] ?? UNAVAILABLE_TEXT.RPC_UNAVAILABLE}</p>
        )}
        {response?.result === "NOT_FOUND" && (
          <p className="tx-undetermined" role="status">
            O provedor configurado para {response.network.name} não retornou transação com esse hash. Ela pode não existir nessa rede,
            ter sido publicada em outra rede ou ser antiga demais para o histórico que o provedor mantém. Isso não quer dizer que o
            hash seja inválido nem suspeito: confira a rede escolhida e, se necessário, consulte um explorador de blocos.
          </p>
        )}
        {response?.result === "FOUND" && (
          <article className="result-card" aria-label="Transação publicada">
            <header className="result-header">
              <h3>Transação publicada em {response.network.name}</h3>
              <span className="state-badge">Consulta pública (somente leitura)</span>
            </header>
            <p className="state-text">{STATUS_TEXT[response.on_chain.status]}.</p>
            {(() => {
              const missing = partialDataReasons(response.on_chain);
              return missing.length > 0 && (
                <section className="tx-undetermined" role="note" aria-label="Dados parciais">
                  <p><strong>Dados parciais.</strong> Esta consulta não é completa:</p>
                  <ul className="reason-list">{missing.map((m) => <li key={m}>{m}.</li>)}</ul>
                  <p>A classificação abaixo cobre só a chamada da transação, não o resultado da execução. Nada do que faltou foi presumido.</p>
                </section>
              );
            })()}
            {response.analysis && (() => {
              const risk = classifyRisk(response.analysis);
              return (
                <section className="tx-risk" aria-label="Classificação de risco">
                  <p><strong>Classificação de risco: {risk.level}</strong> (análise estática da chamada, regras v{response.analysis.ruleset_version})</p>
                  <p>{response.analysis.call.signature ?? "Função fora do catálogo: o efeito não é conhecido."}</p>
                  <ul className="reason-list">{risk.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                  <Counterparties items={response.analysis.counterparties} />
                </section>
              );
            })()}
            <ExternalAbiPanel value={response.external_decoding} networkName={response.network.name} />
            <dl className="result-meta">
              <div><dt>Hash</dt><dd className="tx-mono">{response.tx_hash}</dd></div>
              <div><dt>Bloco / confirmações</dt><dd>{response.on_chain.block_number ?? "pendente"} / {response.on_chain.confirmations ?? "—"}</dd></div>
              <div><dt>Origem</dt><dd className="tx-mono">{response.on_chain.from}</dd></div>
              <div><dt>Destino</dt><dd className="tx-mono">{response.on_chain.to ?? "criação de contrato"}</dd></div>
              <div><dt>Destino tem código agora</dt><dd>{response.on_chain.destination_has_code === null ? "—" : response.on_chain.destination_has_code ? "Sim (contrato)" : "Não (conta)"}</dd></div>
              <div><dt>Valor nativo</dt><dd>{formatAmount({ raw: response.on_chain.value, display: response.on_chain.value_display, unit: response.on_chain.value_unit })}</dd></div>
              <div><dt>Gás usado</dt><dd>{response.on_chain.gas_used ?? "—"}</dd></div>
              <FeesAndBlock chain={response.on_chain} />
              <div><dt>Provedor usado</dt><dd>{response.on_chain.rpc_role === "PRIMARY" ? "primário" : "secundário"} ({response.on_chain.attempts} tentativa(s), {response.on_chain.duration_ms} ms)</dd></div>
              <div><dt>Consultado em (UTC)</dt><dd>{response.checked_at}</dd></div>
            </dl>
            {response.events_available === false ? (
              <>
                <h4>Eventos do receipt: indisponíveis</h4>
                <p>Sem o receipt, os eventos emitidos pela transação não são conhecidos. Isso não quer dizer que ela não emitiu eventos.</p>
              </>
            ) : (
              <>
                <h4>Eventos do receipt ({response.events.length}{response.unknown_logs ? `, mais ${response.unknown_logs} não reconhecidos` : ""})</h4>
                <ul className="reason-list">{response.events.map((e, i) => <li key={`e-${i}`}>{eventText(e)}</li>)}</ul>
              </>
            )}
            <h4>Limites desta consulta</h4>
            <ul className="reason-list">{response.limitations.map((c) => <li key={c}>{LIMITATION_TEXT[c] ?? c}</li>)}</ul>
          </article>
        )}
      </div>
    </section>
  );
}
