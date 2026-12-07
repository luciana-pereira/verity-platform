// Evidência da simulação que o backend obteve no simulador isolado (D-TX-5). Sempre rotulada como
// simulação local, com estado restaurado: não é execução real nem dado de rede pública. Quantidades
// em unidade mínima e texto decimal, sem ponto flutuante. Mostra também o motivo quando a simulação
// foi pedida e não concluída.
import type { AnalysisResult } from "./api";
import { SIMULATION_REASON_TEXT, groupDigits } from "./content";

const ROLE_TEXT: Record<string, string> = {
  sender: "remetente", recipient: "destinatário", spender: "quem recebe a autorização",
  owner: "dono do saldo", operator: "operador", contract: "contrato", other_account: "outra conta",
};

function role(value: string): string {
  return ROLE_TEXT[value] ?? value;
}

function signed(delta: string): string {
  return delta.startsWith("-") ? `−${groupDigits(delta.slice(1))}` : `+${groupDigits(delta)}`;
}

// 2^256 − 1: autorização ilimitada no ERC-20. Mostrada pelo nome, não como número de 78 dígitos.
const MAX_UINT256 = "115792089237316195423570985008687907853269984665640564039457584007913129639935";

function units(value: string): string {
  return value === MAX_UINT256 ? "ilimitada (valor máximo)" : groupDigits(value);
}

export function SimulationEvidence({ result }: { result: AnalysisResult }) {
  const sim = result.simulation_evidence;
  if (!sim) {
    if (result.simulation !== "SIMULATION_UNAVAILABLE") return null;
    const reason = result.simulation_reason ?? "SIMULATOR_UNAVAILABLE";
    return (
      <section className="tx-undetermined" aria-label="Simulação indisponível">
        <h4>Simulação: não concluída</h4>
        <p>{SIMULATION_REASON_TEXT[reason] ?? SIMULATION_REASON_TEXT.SIMULATOR_UNAVAILABLE} A análise abaixo é só estática; nada foi inferido de uma execução.</p>
      </section>
    );
  }
  const unit = sim.state_contract.symbol;
  return (
    <section className="tx-simulation" aria-label="Resultado simulado">
      <h4>Resultado simulado (não é execução real)</h4>
      <p>
        Execução sintética no Anvil local do simulador (chain ID {sim.chain_id}), com estado restaurado depois. Não é uma
        transação real, não foi enviada a nenhuma rede pública e não é dado lido de blockchain. O resultado vale só para o
        estado de teste.
      </p>
      <dl className="result-meta">
        <div><dt>Resultado da execução simulada</dt><dd>{sim.receipt.status === "SUCCESS" ? "Concluída (simulação)" : "Revertida (simulação)"}</dd></div>
        <div><dt>Gás usado / preço efetivo</dt><dd>{groupDigits(sim.receipt.gas_used)} / {groupDigits(sim.receipt.effective_gas_price)} wei</dd></div>
        <div><dt>Taxa simulada</dt><dd>{groupDigits(sim.receipt.fee_wei)} wei</dd></div>
        <div><dt>Valor nativo enviado</dt><dd>{groupDigits(sim.native_breakdown.value_wei)} wei (separado da taxa)</dd></div>
        <div><dt>Destino</dt><dd>{sim.target.has_code ? "Contrato (código lido na simulação)" : "Conta sem código"}</dd></div>
      </dl>
      <h5>Mudanças medidas no estado simulado</h5>
      {sim.token_changes.length + sim.native_changes.length + sim.allowance_changes.length === 0
        ? <p>Nenhuma mudança medida nas contas lidas.</p>
        : (
          <ul className="reason-list">
            {sim.token_changes.map((c) => <li key={`t-${c.account}`}>Saldo de token ({unit}, unidades mínimas) do {role(c.role)}: {signed(c.delta)}</li>)}
            {sim.allowance_changes.map((c) => <li key={`a-${c.owner}-${c.spender}`}>Autorização do {role(c.owner_role)} para {role(c.spender_role)}: {units(c.before)} → {units(c.after)}</li>)}
            {sim.native_changes.map((c) => <li key={`n-${c.account}`}>Saldo nativo (wei) do {role(c.role)}: {signed(c.delta)}</li>)}
          </ul>
        )}
      <h5>Eventos emitidos na simulação ({sim.events.length})</h5>
      <ul className="reason-list">
        {sim.events.map((e, i) => <li key={`e-${i}`}>{e.kind === "TRANSFER" ? "Transfer" : "Approval"}: {e.value === MAX_UINT256 ? units(e.value) : `${groupDigits(e.value)} unidades mínimas`}</li>)}
      </ul>
      <p className="muted">Uma simulação concluída não torna a transação segura e não reduz os riscos das regras estáticas.</p>
    </section>
  );
}
