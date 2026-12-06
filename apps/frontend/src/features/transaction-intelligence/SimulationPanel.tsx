// Execução de cenários sintéticos no simulador EVM isolado (Anvil local, chain ID 31337).
// Separa o que foi analisado (backend, estático) do que foi executado (simulador, estado
// restaurado depois). Simulador ausente ou com falha nunca vira resultado.
import { useEffect, useState } from "react";
import {
  type ScenarioList,
  type SimChange,
  type SimOutcome,
  type SimScenario,
  type SimTx,
  type SimulationResult,
  fetchScenarios,
  formatUnits,
  runSimulation,
  simulatorBaseUrl,
} from "./simulator";

const UNAVAILABLE_TEXT: Record<string, string> = {
  NOT_CONFIGURED: "O simulador não está configurado nesta publicação. Nenhuma transação é executada; a análise estática continua disponível.",
  STARTING: "O simulador está inicializando a rede local de demonstração. Tente de novo em alguns segundos.",
  UNAVAILABLE: "O simulador está indisponível agora. Nenhum resultado foi inferido.",
  BUSY: "O simulador está ocupado com outras execuções. Tente de novo em alguns segundos.",
  RATE_LIMITED: "Muitas execuções em pouco tempo. Espere um minuto e tente de novo.",
  TIMEOUT: "O simulador demorou demais para responder (ele pode estar acordando). Tente de novo.",
  INVALID_RESPONSE: "O simulador respondeu fora do formato esperado. O resultado foi descartado.",
};

const REJECTED_TEXT: Record<string, string> = {
  SENDER_NOT_IN_DEMO_ACCOUNTS: "o remetente não é uma das contas de demonstração.",
  TARGET_NOT_IN_DEMO_CATALOG: "o destino não é um contrato ou conta do catálogo de demonstração (contrato desconhecido).",
  FUNCTION_NOT_IN_DEMO_CATALOG: "a função não está entre as que o simulador executa (approve, transfer e transferFrom).",
  CHAIN_NOT_ALLOWED: "só a rede local de demonstração (chain ID 31337) é aceita.",
  ADDRESS_CHECKSUM_INVALID: "um endereço tem a verificação EIP-55 inválida.",
};

const CHANGE_LABEL: Record<SimChange["kind"], string> = {
  TOKEN_BALANCE: "Saldo de token",
  NATIVE_BALANCE: "Saldo de ETH de teste (inclui o gás)",
  ALLOWANCE: "Autorização",
};

const LIMITATION_TEXT: Record<string, string> = {
  LOCAL_DEMO_NETWORK_ONLY: "Executado numa rede EVM local de demonstração (Anvil, chain ID 31337), não numa blockchain pública.",
  SYNTHETIC_ACCOUNTS_AND_CONTRACT: "Contas e token são sintéticos, sem valor e sem ligação com carteiras reais.",
  STATE_REVERTED_AFTER_SIMULATION: "O estado foi restaurado logo depois: nada desta execução permanece.",
  NOT_A_PUBLIC_BLOCKCHAIN_RESULT: "O resultado vale só para o estado simulado; numa rede real ele pode ser diferente.",
};

/** Estado do serviço antes de qualquer execução: consultando, disponível ou não. */
export type SimulatorAvailability = SimOutcome<ScenarioList> | null;

const NOT_CONFIGURED: SimOutcome<ScenarioList> = { kind: "unavailable", reason: "NOT_CONFIGURED" };

/**
 * Fala da Lina no painel. Só oferece execução quando o simulador respondeu com o catálogo; sem
 * simulador, explica o que continua valendo, sem repetir o aviso de estado mostrado ao lado.
 */
export function simulationGuide(outcome: SimOutcome<SimulationResult> | null, availability: SimulatorAvailability = null): string {
  if (outcome === null) {
    if (availability === null) return "Assim que o simulador responder, mostro os cenários que posso executar.";
    if (availability.kind === "unavailable" && availability.reason === "NOT_CONFIGURED") {
      return "Nesta publicação não executo cenários. A análise acima continua valendo: ela mostra o que a transação pede, sem executar nada.";
    }
    if (availability.kind !== "ok") {
      return "Sem resposta do simulador, não executo cenários nem mostro antes e depois. A análise acima continua disponível.";
    }
    return "Posso executar um cenário de demonstração numa rede local isolada e mostrar o antes e o depois.";
  }
  if (outcome.kind !== "ok") return "Não consegui executar agora. Sem execução, não mostro antes e depois.";
  const result = outcome.data;
  if (result.receipt.status === "REVERTED") return "O contrato recusou a transação: nada mudou além do gás de teste gasto.";
  if (result.after.allowances.some((a) => a.unlimited === "true") && !result.before.allowances.some((a) => a.unlimited === "true")) {
    return "Veja o depois: a autorização ficou ilimitada. Quem a recebeu pode mover os tokens a qualquer momento, até ser revogada.";
  }
  return "Mostrei o que mudou na rede de demonstração. Numa rede real, confira sempre quem recebe e quanto.";
}

function changeText(change: SimChange, result: SimulationResult, labels: Map<string, string>): string {
  const who = labels.get(change.account) ?? change.account;
  const unit = change.kind === "NATIVE_BALANCE" ? "ETH de teste" : result.token.symbol;
  const decimals = change.kind === "NATIVE_BALANCE" ? 18 : result.token.decimals;
  const fmt = (raw: string) => formatUnits(raw, decimals, unit);
  const target = change.spender ? ` para ${labels.get(change.spender) ?? change.spender}` : "";
  return `${CHANGE_LABEL[change.kind]} de ${who}${target}: ${fmt(change.before)} → ${fmt(change.after)}`;
}

function ResultView({ result, labels }: { result: SimulationResult; labels: Map<string, string> }) {
  return (
    <article className="result-card" aria-label="Execução na EVM local">
      <header className="result-header">
        <h3>Transação executada na EVM local de demonstração</h3>
        <span className="state-badge">{result.receipt.status === "SUCCESS" ? "Executada" : "Rejeitada pelo contrato"}</span>
      </header>
      <dl className="result-meta">
        <div><dt>Rede</dt><dd>{result.environment.network} (chain ID {result.environment.chain_id})</dd></div>
        <div><dt>Função</dt><dd className="tx-mono">{result.transaction.function}</dd></div>
        <div><dt>Hash (só nesta rede local)</dt><dd className="tx-mono">{result.transaction.hash}</dd></div>
        <div><dt>Bloco local / gás usado</dt><dd>{result.receipt.block_number} / {result.receipt.gas_used}</dd></div>
        <div><dt>Estado restaurado depois</dt><dd>{result.environment.state_restored ? "Sim" : "Não"}</dd></div>
      </dl>
      <h4>O que mudou (antes → depois)</h4>
      {result.changes.length === 0
        ? <p>Nenhuma mudança de saldo ou autorização.</p>
        : <ul className="reason-list">{result.changes.map((c, i) => <li key={`c-${i}`}>{changeText(c, result, labels)}</li>)}</ul>}
      <h4>Eventos do contrato ({result.receipt.logs.length})</h4>
      <ul className="reason-list">
        {result.receipt.logs.map((log, i) => (
          <li key={`l-${i}`}>{log.event}: {formatUnits(log.value, result.token.decimals, result.token.symbol)}</li>
        ))}
      </ul>
      <details>
        <summary>Estado completo antes e depois</summary>
        <table className="tx-state-table">
          <caption>Saldos de {result.token.symbol} por conta</caption>
          <thead><tr><th scope="col">Conta</th><th scope="col">Antes</th><th scope="col">Depois</th></tr></thead>
          <tbody>
            {result.before.accounts.map((account, i) => (
              <tr key={account.address}>
                <th scope="row">{account.label}</th>
                <td>{formatUnits(account.token_units, result.token.decimals, result.token.symbol)}</td>
                <td>{formatUnits(result.after.accounts[i]?.token_units ?? "0", result.token.decimals, result.token.symbol)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <h4>Limites desta demonstração</h4>
      <ul className="reason-list">{result.limitations.map((code) => <li key={code}>{LIMITATION_TEXT[code] ?? code}</li>)}</ul>
    </article>
  );
}

interface Props {
  /** Pede a análise estática do mesmo cenário ao backend principal. */
  onAnalyze: (tx: SimTx) => void;
  baseUrl?: string | null;
}

export function SimulationPanel({ onAnalyze, baseUrl = simulatorBaseUrl() }: Props) {
  // Sem URL, o estado é conhecido de saída: nada é consultado e nada é oferecido.
  const [catalog, setCatalog] = useState<SimulatorAvailability>(baseUrl ? null : NOT_CONFIGURED);
  const [running, setRunning] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<SimOutcome<SimulationResult> | null>(null);

  useEffect(() => {
    if (!baseUrl) {
      setCatalog(NOT_CONFIGURED);
      return undefined;
    }
    let active = true;
    setCatalog(null);
    void fetchScenarios(baseUrl).then((result) => { if (active) setCatalog(result); });
    return () => { active = false; };
  }, [baseUrl]);

  async function execute(scenario: SimScenario) {
    setRunning(scenario.scenario_id);
    setOutcome(null);
    onAnalyze(scenario.transaction);
    setOutcome(await runSimulation(scenario.transaction, baseUrl));
    setRunning(null);
  }

  const labels = new Map(catalog?.kind === "ok" ? catalog.data.participants.map((p) => [p.address, p.label]) : []);

  return (
    <section className="verify-card" aria-labelledby="sim-title">
      <h2 id="sim-title">Executar na EVM local de demonstração</h2>
      {catalog?.kind === "ok" ? (
        <p>
          Cada cenário é analisado pela VERITY e executado numa <strong>rede EVM local isolada</strong> (Anvil, chain ID 31337), com contas e
          token sintéticos. Depois de cada execução o estado volta ao inicial. Nada é enviado a Ethereum, Sepolia ou outra rede pública.
        </p>
      ) : (
        <p>
          Quando o simulador de demonstração está disponível, este painel executa cenários sintéticos numa rede EVM local isolada
          (Anvil, chain ID 31337) e mostra o antes e o depois. Nada é enviado a Ethereum, Sepolia ou outra rede pública.
        </p>
      )}
      {catalog === null && <p aria-live="polite">Consultando o simulador…</p>}
      {catalog !== null && catalog.kind !== "ok" && (
        <p className="tx-undetermined" role="status">{catalog.kind === "unavailable" ? UNAVAILABLE_TEXT[catalog.reason] : UNAVAILABLE_TEXT.UNAVAILABLE}</p>
      )}
      {catalog?.kind === "ok" && (
        <div className="tx-examples" role="group" aria-label="Cenários de demonstração">
          {catalog.data.scenarios.map((s) => (
            <button key={s.scenario_id} type="button" className="tx-example" disabled={running !== null}
              title={s.description} onClick={() => void execute(s)}>
              {running === s.scenario_id ? "Executando…" : s.title}
            </button>
          ))}
        </div>
      )}
      <div className="results" aria-live="polite" aria-busy={running !== null}>
        <p className="speech"><strong>Lina:</strong> {simulationGuide(outcome, catalog)}</p>
        {outcome?.kind === "unavailable" && <p className="tx-undetermined" role="status">{UNAVAILABLE_TEXT[outcome.reason]}</p>}
        {outcome?.kind === "rejected" && <p className="tx-undetermined" role="status">Execução recusada: {REJECTED_TEXT[outcome.code] ?? outcome.code}</p>}
        {outcome?.kind === "ok" && <ResultView result={outcome.data} labels={labels} />}
      </div>
    </section>
  );
}
