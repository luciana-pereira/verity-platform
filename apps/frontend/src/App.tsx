import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  type InputType,
  type MessageResponse,
  RateLimitedError,
  type RegistryStatus,
  type VerificationResponse,
  fetchRegistryStatus,
  verifyIdentifier,
  verifyMessage,
} from "./api";
import { Brand, ShieldMark } from "./components/Logo";
import { Lina } from "./components/Lina";
import { MessageResult, ResultCard } from "./components/ResultCard";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { IncidentResponse } from "./features/incident-response/IncidentResponse";
import { LinaChat } from "./features/lina-chat/LinaChat";
import { SecurityAssurance } from "./features/security-assurance/SecurityAssurance";
import { TransactionAnalysis } from "./features/transaction-intelligence/TransactionAnalysis";
import { DISCLAIMER, INPUT_TYPES, UNAVAILABLE_TEXT, rateLimitedText } from "./content";
import { type LinaContext, linaGuide } from "./linaContext";
import { type ThemeId, applyTheme, initialTheme } from "./theme";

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

function RegistryChip({ status }: { status: RegistryStatus | "loading" | "error" }) {
  if (status === "loading") return <span className="registry-chip">Consultando o registro…</span>;
  if (status === "error") {
    // Falha de rede ou resposta fora do contrato: nunca exibido como registro vigente.
    return <span className="registry-chip registry-off">Não foi possível confirmar o registro assinado</span>;
  }
  if (!status.available) {
    return <span className="registry-chip registry-off">Registro assinado indisponível</span>;
  }
  const expires = new Date(status.payload.expires_at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
  return (
    <span className="registry-chip registry-on">
      Registro assinado vigente · sequência {status.payload.sequence} · válido até {expires}
    </span>
  );
}

export function App() {
  const [theme, setTheme] = useState<ThemeId>(initialTheme);
  const [mode, setMode] = useState<Mode>("message");
  const [text, setText] = useState("");
  const [code, setCode] = useState("");
  const [inputType, setInputType] = useState<InputType>("URL_ORIGIN");
  const [value, setValue] = useState("");
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const [registry, setRegistry] = useState<RegistryStatus | "loading" | "error">("loading");
  const resultHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => applyTheme(theme), [theme]);
  useEffect(() => {
    fetchRegistryStatus().then(setRegistry, () => setRegistry("error"));
  }, []);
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
        setOutcome({ kind: "channel", result: await verifyIdentifier(inputType, value.trim()) });
      } else {
        const [message, codeResult] = await Promise.all([
          text.trim() ? verifyMessage(text) : Promise.resolve(null),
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
      <a className="skip-link" href="#verificar">Ir para a verificação</a>
      <header className="site-header">
        <Brand />
        <nav aria-label="Seções">
          <a href="#transacao">Analisar transação</a>
          <a href="#incidentes">Incidentes</a>
          <a href="#chat-lina">Converse com a Lina</a>
          <a href="#como-funciona">Como funciona</a>
          <a href="#seguranca">Segurança</a>
          <a href="#seguranca-lab">Evidências de segurança</a>
        </nav>
        <ThemeSwitcher theme={theme} onChange={setTheme} />
      </header>

      <main id="inicio">
        <section className="hero" aria-labelledby="hero-title">
          <div className="hero-copy">
            <span className="eyebrow">Verificação no registro assinado</span>
            <h1 id="hero-title">
              Antes de confiar, <em>verifique.</em>
            </h1>
            <p className="tagline">Trust is not assumed. <strong>It is verified.</strong></p>
            <p>Confira mensagens, sites, e-mails e códigos de referência contra o registro assinado da instituição antes de clicar, responder ou autorizar algo.</p>
            <RegistryChip status={registry} />
          </div>
          <div className="hero-lina">
            <Lina pose="ola" width={220} alt="Lina, a guia da VERITY, acenando" />
          </div>
        </section>

        <section className="verify-card" id="verificar" aria-labelledby="verify-title">
          <h2 id="verify-title">O que você deseja verificar?</h2>
          <div className="mode-tiles" role="radiogroup" aria-label="Tipo de verificação">
            <button type="button" role="radio" aria-checked={mode === "message"} className="mode-tile" onClick={() => setMode("message")}>
              <span className="mode-icon" aria-hidden="true">💬</span>
              <span>
                <strong>Mensagem</strong>
                <small>Verificar uma comunicação</small>
              </span>
            </button>
            <button type="button" role="radio" aria-checked={mode === "channel"} className="mode-tile" onClick={() => setMode("channel")}>
              <span className="mode-icon" aria-hidden="true">🏛</span>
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

        <TransactionAnalysis />
        <IncidentResponse />

        <LinaChat />

        <section className="info" id="como-funciona" aria-labelledby="how-title">
          <h2 id="how-title">Como funciona</h2>
          <ol className="steps">
            <li><strong>Registro assinado.</strong> A instituição publica a lista dos seus canais oficiais e a assina com Ed25519, numa estação offline.</li>
            <li><strong>Verificação.</strong> A VERITY confere a assinatura, a vigência e a sequência do registro antes de usar qualquer dado.</li>
            <li><strong>Resposta transparente.</strong> Você recebe um de três estados, os motivos e a próxima ação segura. Quando não dá para confirmar, a VERITY diz isso.</li>
          </ol>
        </section>

        <section className="info" id="seguranca" aria-labelledby="security-title">
          <h2 id="security-title">Segurança e limites</h2>
          <ul>
            <li>“Reconhecido” significa que o canal consta do registro assinado; não garante que a mensagem ou a operação sejam seguras.</li>
            <li>“Não reconhecido” não é acusação de fraude: confirme por um canal oficial obtido por conta própria.</li>
            <li>O texto das mensagens não é armazenado nem registrado.</li>
            <li>Dados da demonstração são sintéticos.</li>
          </ul>
        </section>

        <SecurityAssurance />
      </main>

      <footer className="site-footer">
        <div className="footer-lina">
          <Lina pose="rosto" width={56} alt="" />
          <p><strong>Lina</strong><br />Guia educativa da VERITY</p>
        </div>
        <p className="footer-values"><span aria-hidden="true">🔒</span> Privacidade · Transparência · Rastreabilidade</p>
        <p className="muted">VERITY by OneMind · Mascote Lina: kit oficial do Hacklab Glina</p>
      </footer>
    </>
  );
}
