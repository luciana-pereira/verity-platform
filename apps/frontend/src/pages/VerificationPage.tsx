// Tela "Verificação": a lógica e as chamadas são as mesmas da versão anterior (antes viviam em App.tsx).
import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  type InputType,
  type MessageResponse,
  RateLimitedError,
  type VerificationResponse,
  verifyIdentifier,
  verifyMessage,
} from "../api";
import { Icon } from "../components/Icon";
import { Lina } from "../components/Lina";
import { ShieldMark } from "../components/Logo";
import { MessageResult, ResultCard } from "../components/ResultCard";
import { AiSummary } from "../features/lina-summary/AiSummary";
import { type EvidenceInput, evidenceFrom, evidenceFromVerification } from "../features/lina-summary/api";
import { DISCLAIMER, INPUT_TYPES, UNAVAILABLE_TEXT, WALLET_NETWORKS, rateLimitedText } from "../content";
import { type LinaContext, linaGuide } from "../linaContext";

type Mode = "message" | "channel";

const MESSAGE_LIMIT = 10_000;

type Outcome =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "rateLimited"; retryAfter: number | null }
  | { kind: "channel"; result: VerificationResponse }
  | { kind: "message"; message: MessageResponse | null; code: VerificationResponse | null };

function outcomeContext(outcome: Outcome): LinaContext {
  switch (outcome.kind) {
    case "idle":
      return { kind: "welcome" };
    case "loading":
      return { kind: "loading" };
    case "unavailable":
      return { kind: "unavailable" };
    case "rateLimited":
      return { kind: "rateLimited" };
    case "channel":
      return { kind: "result", state: outcome.result.state, reasons: outcome.result.reason_codes };
    case "message": {
      const reasons = [
        ...(outcome.message?.items.flatMap((item) => item.reason_codes) ?? []),
        ...(outcome.code?.reason_codes ?? []),
      ];
      if (!outcome.message && outcome.code) {
        return { kind: "result", state: outcome.code.state, reasons };
      }
      return { kind: "message", state: outcome.message?.state ?? null, reasons };
    }
  }
}

// Resumo opcional por IA: só os códigos do resultado já exibido (nunca o texto ou o valor digitado).
function outcomeEvidence(outcome: Outcome): EvidenceInput | null {
  if (outcome.kind === "channel") return evidenceFromVerification(outcome.result);
  if (outcome.kind !== "message") return null;
  const reasons = [
    ...(outcome.message?.items.flatMap((item) => item.reason_codes) ?? []),
    ...(outcome.message?.notices ?? []),
    ...(outcome.code?.reason_codes ?? []),
  ];
  const state = outcome.message?.state ?? outcome.code?.state ?? null;
  return evidenceFrom(state, reasons, outcome.message?.analysis ?? null);
}

export function VerificationPage() {
  const [mode, setMode] = useState<Mode>("message");
  const [text, setText] = useState("");
  const [code, setCode] = useState("");
  const [inputType, setInputType] = useState<InputType>("URL_ORIGIN");
  const [value, setValue] = useState("");
  const [walletChain, setWalletChain] = useState<number>(WALLET_NETWORKS[0]!.chainId);
  // Rede das carteiras citadas na mensagem; sem escolha, nenhuma rede é consultada.
  const [messageChain, setMessageChain] = useState<number | null>(null);
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const resultHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (outcome.kind !== "idle" && outcome.kind !== "loading") resultHeading.current?.focus();
  }, [outcome]);

  const canSubmit = mode === "message" ? text.trim() !== "" || code.trim() !== "" : value.trim() !== "";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit || outcome.kind === "loading") return;
    setOutcome({ kind: "loading" });
    try {
      if (mode === "channel") {
        setOutcome({ kind: "channel", result: await verifyIdentifier(inputType, value.trim(), inputType === "WALLET" ? walletChain : null) });
      } else {
        const [message, codeResult] = await Promise.all([
          text.trim() ? verifyMessage(text, messageChain) : Promise.resolve(null),
          code.trim() ? verifyIdentifier("INSTITUTION_REFERENCE_CODE", code.trim()) : Promise.resolve(null),
        ]);
        setOutcome({ kind: "message", message, code: codeResult });
      }
    } catch (error) {
      // Qualquer falha (rede, status, contrato ou erro inesperado) nunca vira estado positivo.
      // O limite de consultas (429) é uma pausa pedida pelo serviço e tem mensagem própria.
      setOutcome(
        error instanceof RateLimitedError
          ? { kind: "rateLimited", retryAfter: error.retryAfterSeconds }
          : { kind: "unavailable" },
      );
    }
  }

  const guide = linaGuide(outcomeContext(outcome));
  const selectedType = INPUT_TYPES.find((option) => option.value === inputType) ?? INPUT_TYPES[0]!;

  return (
    <>
      <section className="verify-card" id="verificar" aria-labelledby="verify-title">
        <h2 id="verify-title">O que você deseja verificar?</h2>
        <div className="mode-tiles" role="radiogroup" aria-label="Tipo de verificação">
          <button type="button" role="radio" aria-checked={mode === "message"} className="mode-tile" onClick={() => setMode("message")}>
            <span className="mode-icon" aria-hidden="true"><Icon name="chat" size={26} /></span>
            <span>
              <strong>Mensagem</strong>
              <small>Verificar uma comunicação</small>
            </span>
          </button>
          <button type="button" role="radio" aria-checked={mode === "channel"} className="mode-tile" onClick={() => setMode("channel")}>
            <span className="mode-icon" aria-hidden="true"><Icon name="database" size={26} /></span>
            <span>
              <strong>Instituição</strong>
              <small>Consultar um canal ou referência</small>
            </span>
          </button>
        </div>

        <form onSubmit={submit} noValidate>
          {mode === "message" ? (
            <>
              <label htmlFor="message-text">Cole a mensagem que recebeu</label>
              <textarea
                id="message-text"
                value={text}
                maxLength={MESSAGE_LIMIT}
                rows={5}
                placeholder="Cole aqui o conteúdo da mensagem suspeita…"
                onChange={(event) => setText(event.target.value)}
                aria-describedby="message-help"
              />
              <p id="message-help" className="field-help">
                {text.length.toLocaleString("pt-BR")} de {MESSAGE_LIMIT.toLocaleString("pt-BR")} caracteres. O texto não é armazenado.
              </p>
              <label htmlFor="message-wallet-network">Rede das carteiras citadas na mensagem (opcional)</label>
              <select
                id="message-wallet-network"
                value={messageChain ?? ""}
                onChange={(event) => setMessageChain(event.target.value ? Number(event.target.value) : null)}
                aria-describedby="message-wallet-help"
              >
                <option value="">Não consultar carteiras</option>
                {WALLET_NETWORKS.map((network) => (
                  <option key={network.chainId} value={network.chainId}>{network.label} (chain ID {network.chainId})</option>
                ))}
              </select>
              <p id="message-wallet-help" className="field-help">Sem rede escolhida, carteiras da mensagem não são consultadas em nenhuma rede.</p>
              <label htmlFor="message-code">Código de referência institucional (opcional)</label>
              <input
                id="message-code"
                value={code}
                autoComplete="off"
                placeholder="Ex.: código fornecido pela instituição"
                onChange={(event) => setCode(event.target.value)}
              />
            </>
          ) : (
            <>
              <label htmlFor="channel-type">Tipo de identificador</label>
              <select id="channel-type" value={inputType} onChange={(event) => setInputType(event.target.value as InputType)}>
                {INPUT_TYPES.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
              {inputType === "WALLET" && (
                <>
                  <label htmlFor="wallet-network">Rede da carteira</label>
                  <select id="wallet-network" value={walletChain} onChange={(event) => setWalletChain(Number(event.target.value))}>
                    {WALLET_NETWORKS.map((network) => (
                      <option key={network.chainId} value={network.chainId}>{network.label} (chain ID {network.chainId})</option>
                    ))}
                  </select>
                </>
              )}
              <label htmlFor="channel-value">Valor recebido</label>
              <input
                id="channel-value"
                value={value}
                autoComplete="off"
                spellCheck={false}
                placeholder={selectedType.placeholder}
                onChange={(event) => setValue(event.target.value)}
              />
            </>
          )}
          <button className="primary-button" type="submit" disabled={!canSubmit || outcome.kind === "loading"}>
            <ShieldMark size={22} />
            {outcome.kind === "loading" ? "Verificando…" : "Verificar agora"}
          </button>
          <p className="disclaimer"><span aria-hidden="true">ⓘ</span> {DISCLAIMER}</p>
        </form>
      </section>

      <section className="results" aria-live="polite" aria-busy={outcome.kind === "loading"}>
        <div className="lina-guide">
          <Lina pose={guide.pose} width={120} />
          <p className="speech"><strong>Lina:</strong> {guide.speech}</p>
        </div>
        <AiSummary evidence={outcomeEvidence(outcome)} />
        {outcome.kind !== "idle" && outcome.kind !== "loading" && (
          <h2 ref={resultHeading} tabIndex={-1} className="results-title">Resultado</h2>
        )}
        {outcome.kind === "unavailable" && (
          <article className="result-card result-unable_to_confirm" aria-label="Serviço indisponível">
            <header className="result-header">
              <h3>Não foi possível confirmar</h3>
            </header>
            <p className="state-text">{UNAVAILABLE_TEXT}</p>
          </article>
        )}
        {outcome.kind === "rateLimited" && (
          <article className="result-card result-unable_to_confirm" aria-label="Limite de consultas">
            <header className="result-header">
              <h3>Muitas consultas em pouco tempo</h3>
            </header>
            <p className="state-text">{rateLimitedText(outcome.retryAfter)}</p>
          </article>
        )}
        {outcome.kind === "channel" && <ResultCard result={outcome.result} title={`${selectedType.label}: ${value.trim()}`} />}
        {outcome.kind === "message" && (
          <>
            {outcome.code && <ResultCard result={outcome.code} title={`Código de referência: ${code.trim()}`} />}
            {outcome.message && <MessageResult result={outcome.message} />}
          </>
        )}
      </section>
    </>
  );
}