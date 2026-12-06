// Tela "Analisar transação" (blueprint §11). Mostra a análise estática do backend; o cliente não
// calcula risco nem estado. Falha, timeout ou resposta fora do contrato viram "não foi possível analisar".
import { type FormEvent, useEffect, useRef, useState } from "react";
import { RateLimitedError } from "../../api";
import { Lina } from "../../components/Lina";
import { type AnalysisResponse, type AnalysisResult, type Finding, type NetworkInfo, analyzeTransaction, fetchNetworks } from "./api";
import {
  CHAIN_ID,
  EXAMPLES,
  FIELD_LABEL,
  LEVEL_LABEL,
  LIMITATION_TEXT,
  ORIGIN_LABEL,
  OUTCOME_LABEL,
  REJECTION_TEXT,
  RULE_TEXT,
  SAMPLE,
  explainCall,
  formatAmount,
  formatNative,
  groupDigits,
  movementText,
  paramLabel,
  permissionText,
  profileText,
} from "./content";
import { Counterparties } from "./Counterparties";
import { SimulationEvidence } from "./SimulationEvidence";
import { type TransactionLinaContext, transactionGuide } from "./lina";
import { OnChainLookup } from "./OnChainLookup";
import { classifyRisk } from "./risk";
import { SimulationPanel } from "./SimulationPanel";
import type { SimTx } from "./simulator";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "rateLimited" }
  | { kind: "done"; response: AnalysisResponse };

// Modo informado pelo backend: SIMULATED só com evidência que ele mesmo obteve do simulador isolado
// (D-TX-5). Nenhum dos dois é execução real nem observação de rede pública.
const MODE_TEXT = {
  STATIC: "Análise estática: lê os dados, não executa a transação",
  SIMULATED: "Análise estática com simulação local (Anvil do simulador, estado restaurado): não é execução real",
} as const;

function FindingItem({ finding }: { finding: Finding }) {
  const source = finding.evidence[0]?.origin;
  const origin = source ? ORIGIN_LABEL[source] ?? source : null;
  return (
    <li className={`tx-finding tx-level-${finding.level.toLowerCase()}`}>
      <span className="tx-level-tag">{LEVEL_LABEL[finding.level]}</span>{" "}
      <strong>{finding.reason_code}</strong> <span className="muted">({finding.rule_id} v{finding.rule_version}{origin ? `, origem: ${origin}` : ""})</span>
      <p>{RULE_TEXT[finding.reason_code] ?? finding.reason_code}</p>
    </li>
  );
}

function AnalysisCard({ result }: { result: AnalysisResult }) {
  const triggered = result.findings.filter((f) => f.outcome === "TRIGGERED");
  const notEvaluated = result.findings.filter((f) => f.outcome === "NOT_EVALUATED");
  const notTriggered = result.findings.filter((f) => f.outcome === "NOT_TRIGGERED");
  const summary = result.summary.highest_level as keyof typeof LEVEL_LABEL;
  const understood = ["DECODED", "NO_OPERATION", "NATIVE_VALUE"].includes(result.call.decoding_status);
  const permissions = result.permissions ?? [];
  const movements = result.movements ?? [];
  const { transaction } = result;
  const risk = classifyRisk(result);
  const nativeValue = transaction.value_display && transaction.value_unit
    ? formatAmount({ raw: transaction.value, display: transaction.value_display, unit: transaction.value_unit })
    : formatNative(transaction.value);
  return (
    <article className="result-card" aria-label="Análise da transação">
      <header className="result-header">
        <h3>{result.call.signature ?? "Transação sem função do catálogo"}</h3>
        <span className={`state-badge tx-summary-${summary.toLowerCase()}`}>{LEVEL_LABEL[summary]}</span>
      </header>
      <p className="state-text">{explainCall(result)}</p>
      <section className={`tx-risk tx-risk-${risk.level === "PERIGO" ? "danger" : risk.level === "ATENÇÃO" ? "attention" : "low"}`} aria-label="Classificação de risco">
        <p><strong>Classificação de risco: {risk.level}</strong> (análise estática, regras v{result.ruleset_version})</p>
        <ul className="reason-list">{risk.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
      </section>
      {result.summary.undetermined && (
        <p className="tx-undetermined">
          Parte da análise não pôde ser feita ({result.summary.not_evaluated.length} regras não avaliadas). O que não foi avaliado não conta a favor da transação.
        </p>
      )}
      <h4>Resumo da operação</h4>
      <dl className="result-meta">
        <div><dt>Operação</dt><dd>{result.call.signature ?? (understood ? "Sem chamada de função" : "Não identificada")}</dd></div>
        <div><dt>Rede</dt><dd>{result.network ? `${result.network.name} (chain ID ${result.network.chain_id})` : `chain ID ${transaction.chain_id}`}</dd></div>
        <div>
          <dt>Contrato chamado</dt>
          <dd className="tx-mono">{result.contract?.address ?? transaction.to}</dd>
        </div>
        <div><dt>Perfil do contrato</dt><dd>{profileText(result.contract)}</dd></div>
        <div><dt>Origem</dt><dd className="tx-mono">{transaction.from}</dd></div>
        <div><dt>Valor nativo enviado</dt><dd>{transaction.value === "0" ? "Nenhum" : nativeValue}</dd></div>
      </dl>
      <h4>Movimentações pedidas ({movements.length})</h4>
      {movements.length === 0
        ? <p>{understood ? "Esta chamada não pede movimentação de valores." : "Não identificadas: os dados não foram interpretados."}</p>
        : <ul className="reason-list">{movements.map((m, i) => <li key={`m-${i}`}>{movementText(m)}</li>)}</ul>}
      <SimulationEvidence result={result} />
      <Counterparties items={result.counterparties} />
      <h4>Permissões concedidas ({permissions.length})</h4>
      {permissions.length === 0
        ? <p>{understood ? "Esta chamada não concede permissões." : "Não identificadas: os dados não foram interpretados, então nenhuma permissão pode ser descartada."}</p>
        : <ul className="reason-list">{permissions.map((p, i) => <li key={`p-${i}`} className={p.unlimited ? "tx-permission-wide" : undefined}>{permissionText(p)}</li>)}</ul>}
      {result.call.params.length > 0 && (
        <dl className="result-meta">
          {result.call.params.map((p) => (
            <div key={p.name}>
              <dt>{paramLabel(p.name)}</dt>
              <dd className="tx-mono">{p.type === "uint256" ? groupDigits(p.value) : p.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <dl className="result-meta">
        <div><dt>Modo</dt><dd>{MODE_TEXT[result.mode]}</dd></div>
        <div><dt>Catálogo / regras</dt><dd>v{result.abi_catalog_version} / v{result.ruleset_version}</dd></div>
        <div><dt>Analisado em</dt><dd>{new Date(result.checked_at).toLocaleString("pt-BR")}</dd></div>
      </dl>

      <h4>Riscos identificados: regras acionadas ({triggered.length})</h4>
      {triggered.length === 0
        ? <p>Nenhuma regra acionada. Isso não quer dizer que a transação é segura.</p>
        : <ul className="tx-findings">{triggered.map((f) => <FindingItem key={f.rule_id} finding={f} />)}</ul>}

      <h4>Não avaliadas ({notEvaluated.length})</h4>
      <ul className="reason-list">
        {notEvaluated.map((f) => (
          <li key={f.rule_id}><strong>{f.reason_code}</strong> ({f.rule_id}): {RULE_TEXT[f.reason_code] ?? f.reason_code}</li>
        ))}
      </ul>

      <details>
        <summary>{OUTCOME_LABEL.NOT_TRIGGERED} ({notTriggered.length})</summary>
        <ul className="reason-list">
          {notTriggered.map((f) => <li key={f.rule_id}>{f.reason_code} ({f.rule_id})</li>)}
        </ul>
      </details>

      <h4>Limites desta análise</h4>
      <ul className="reason-list">
        {result.limitations.map((code) => <li key={code}>{LIMITATION_TEXT[code] ?? code}</li>)}
      </ul>
    </article>
  );
}

export function TransactionAnalysis() {
  const [sender, setSender] = useState<string>(SAMPLE.sender);
  const [to, setTo] = useState("");
  const [value, setValue] = useState("0");
  const [data, setData] = useState("0x");
  const [chainId, setChainId] = useState<number>(CHAIN_ID);
  const [networks, setNetworks] = useState<NetworkInfo[]>([]);

  useEffect(() => {
    let active = true;
    // Sem a lista, só a rede local de teste continua selecionável; nada é inferido.
    fetchNetworks().then((list) => { if (active) setNetworks(list.networks); }).catch(() => undefined);
    return () => { active = false; };
  }, []);
  const [state, setState] = useState<State>({ kind: "idle" });
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (state.kind !== "idle" && state.kind !== "loading") heading.current?.focus();
  }, [state]);

  function applyExample(id: string) {
    const example = EXAMPLES.find((e) => e.id === id);
    if (!example) return;
    setSender(SAMPLE.sender);
    setChainId(CHAIN_ID);
    setTo(example.to);
    setValue(example.value);
    setData(example.data);
    setState({ kind: "idle" });
  }

  const canSubmit = sender.trim() !== "" && to.trim() !== "" && state.kind !== "loading";

  async function analyze(tx: { from: string; to: string; value: string; data: string }, chain: number = chainId, simulate = false) {
    setState({ kind: "loading" });
    try {
      // A API principal não executa transações. Só os cenários do simulador pedem `simulate`; o
      // backend chama o simulador por conta própria e nenhum resultado do navegador vai junto.
      const response = await analyzeTransaction({
        chain_id: chain, from: tx.from.trim(), to: tx.to.trim(), value: tx.value.trim(), data: tx.data.trim(), simulate,
      });
      setState({ kind: "done", response });
    } catch (error) {
      setState(error instanceof RateLimitedError ? { kind: "rateLimited" } : { kind: "unavailable" });
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    await analyze({ from: sender, to, value, data });
  }

  function analyzeScenario(tx: SimTx) {
    setSender(tx.from);
    setTo(tx.to);
    setValue(tx.value);
    setData(tx.data);
    setChainId(tx.chain_id);
    // Cenário do simulador: o backend pede a simulação ao simulador isolado (D-TX-5). O resultado
    // que o navegador recebeu do simulador nunca é enviado como evidência.
    void analyze(tx, tx.chain_id, true);
  }

  const guide = transactionGuide(state as TransactionLinaContext);

  return (
    <>
    <section className="verify-card" id="transacao" aria-labelledby="tx-title">
      <h2 id="tx-title">Analisar uma transação</h2>
      <p>
        Cole os dados de uma transação para ver o que ela autoriza antes de assinar. Escolha a rede: a rede local de teste
        (chain ID {CHAIN_ID}) ou uma das redes públicas aceitas. A análise é estática: lê os dados colados, não executa nada,
        não se conecta à rede e não assina nem envia transações.
      </p>
      <div className="tx-examples" role="group" aria-label="Exemplos sintéticos">
        {EXAMPLES.map((example) => (
          <button key={example.id} type="button" className="tx-example" onClick={() => applyExample(example.id)}>{example.label}</button>
        ))}
      </div>
      <form onSubmit={submit} noValidate>
        <label htmlFor="tx-network">Rede</label>
        <select id="tx-network" value={chainId} onChange={(e) => setChainId(Number(e.target.value))}>
          {(networks.length > 0 ? networks : [{ chain_id: CHAIN_ID, name: "Anvil (rede local de teste)", environment: "LOCAL_TEST" }]).map((n) => (
            <option key={n.chain_id} value={n.chain_id}>
              {n.name} (chain ID {n.chain_id}){n.environment === "LOCAL_TEST" ? " — teste" : ""}
            </option>
          ))}
        </select>
        <label htmlFor="tx-from">Remetente (from, EIP-55)</label>
        <input id="tx-from" className="tx-mono" value={sender} autoComplete="off" spellCheck={false} onChange={(e) => setSender(e.target.value)} />
        <label htmlFor="tx-to">Destino (to, EIP-55)</label>
        <input id="tx-to" className="tx-mono" value={to} autoComplete="off" spellCheck={false} placeholder="0x…" onChange={(e) => setTo(e.target.value)} />
        <label htmlFor="tx-value">Valor nativo em wei (inteiro)</label>
        <input id="tx-value" className="tx-mono" value={value} inputMode="numeric" autoComplete="off" onChange={(e) => setValue(e.target.value)} />
        <label htmlFor="tx-data">Dados da chamada (calldata, hexadecimal com 0x)</label>
        <textarea id="tx-data" className="tx-mono" rows={3} value={data} spellCheck={false} onChange={(e) => setData(e.target.value)} />
        <button className="primary-button" type="submit" disabled={!canSubmit}>
          {state.kind === "loading" ? "Analisando…" : "Analisar transação"}
        </button>
        <p className="disclaimer"><span aria-hidden="true">ⓘ</span> A VERITY não diz que uma transação é segura nem recomenda investimentos. Use somente dados sintéticos.</p>
      </form>

      <div className="results" aria-live="polite" aria-busy={state.kind === "loading"}>
        <div className="lina-guide">
          <Lina pose={guide.pose} width={120} />
          <p className="speech"><strong>Lina:</strong> {guide.speech}</p>
        </div>
        {state.kind !== "idle" && state.kind !== "loading" && (
          <h3 ref={heading} tabIndex={-1} className="results-title">Resultado da análise</h3>
        )}
        {state.kind === "unavailable" && (
          <article className="result-card result-unable_to_confirm" aria-label="Análise indisponível">
            <p className="state-text">Não foi possível analisar agora. Não assine até entender o que está sendo pedido.</p>
          </article>
        )}
        {state.kind === "rateLimited" && (
          <article className="result-card result-unable_to_confirm" aria-label="Limite de análises">
            <p className="state-text">Muitas análises em pouco tempo. Espere um minuto e tente de novo.</p>
          </article>
        )}
        {state.kind === "done" && state.response.result === "REJECTED" && (
          <article className="result-card result-unable_to_confirm" aria-label="Entrada recusada">
            <p className="state-text">
              {FIELD_LABEL[state.response.field] ?? state.response.field}: {REJECTION_TEXT[state.response.reason_codes[0] ?? ""] ?? "Entrada recusada."} Nada foi analisado.
            </p>
          </article>
        )}
        {state.kind === "done" && state.response.result === "ANALYZED" && <AnalysisCard result={state.response} />}
      </div>
    </section>
    <OnChainLookup networks={networks} />
    <SimulationPanel onAnalyze={analyzeScenario} />
    </>
  );
}
