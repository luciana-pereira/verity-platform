// Tela "Converse com a Lina" (D-10; ADR-0027). Histórico só da sessão (sem login): uma lista em
// memória, perdida ao recarregar a página. Sem IA configurada, a Lina responde com texto fixo do
// catálogo; com a IA ligada, a resposta é gerada pelo Gemini e marcada como tal. Em qualquer
// caso ela nunca decide autenticidade ou risco.
import { type FormEvent, useEffect, useRef, useState } from "react";
import { RateLimitedError } from "../../api";
import { Icon } from "../../components/Icon";
import { Lina } from "../../components/Lina";
import type { LinaPose } from "../../components/Lina";
import { type AnalysisContextKind, useAnalysisContext } from "./analysisContext";
import { sendChatMessage } from "./api";

const MESSAGE_LIMIT = 2000;
const UNAVAILABLE_TEXT = "Não consegui responder agora. Tente de novo em alguns instantes.";
// Falhas do provedor de IA: a resposta exibida é a do catálogo, e o aviso diz isso.
const AI_OFF = new Set(["DISABLED", "MISCONFIGURED", "NOT_USED", "OK"]);
const AI_UNAVAILABLE_NOTICE = "A assistente com IA está temporariamente indisponível. Abaixo está a resposta fixa do catálogo revisado da Lina, que não foi gerada por IA.";
const REDACTED_LABELS: Record<string, string> = {
  EMAIL: "e-mail", CPF: "CPF", CNPJ: "CNPJ", TELEFONE: "telefone", CARTAO: "cartão", CARTEIRA: "carteira",
  HASH_TRANSACAO: "hash de transação", DADO_HEX: "dado hexadecimal", LINK: "link", NUMERO: "número longo", SEGREDO: "senha ou chave",
};
// Fase 4: perguntas sobre a análise atual. São só sugestões; a conversa continua livre.
const CONTEXT_SUGGESTIONS: Record<AnalysisContextKind, string[]> = {
  VERIFICATION: ["Quais evidências justificam essa classificação?", "O que não foi possível confirmar nessa análise?"],
  MESSAGE_VERIFICATION: ["Quais evidências justificam essa classificação?", "O que não foi possível confirmar nessa análise?"],
  TRANSACTION_ANALYSIS: ["Por que essa transação apresenta risco?", "O que significa essa aprovação ilimitada?"],
  TRANSACTION_LOOKUP: ["O que significa esse evento identificado?", "O contrato teve seu código verificado pelo Sourcify?"],
};
const CONTEXT_UNAVAILABLE_NOTICE = "Não tenho o contexto dessa análise: ele expirou ou pertence a outra conversa. Execute a análise de novo para perguntar sobre ela.";
const CONTEXT_AI_NOTICE = "Explicação gerada por IA sobre a análise exibida. O resultado da VERITY é o que aparece na tela da análise e não muda.";
const SUGGESTIONS = [
  "O que a VERITY faz?",
  "O que significa NOT_RECOGNIZED?",
  "Como funciona a análise de transações?",
  "Como identificar uma mensagem suspeita?",
];

interface Turn {
  id: string;
  role: "user" | "lina";
  text: string;
  sources?: string[];
  pose?: LinaPose;
  isError?: boolean;
  aiLabel?: string | null;
  notice?: string | undefined;
}

const WELCOME: Turn = {
  id: "welcome",
  role: "lina",
  text: "Oi, eu sou a Lina. Posso explicar como a VERITY funciona, o que significam os resultados " +
    "das verificações e como reconhecer phishing, golpes e mensagens suspeitas. Pergunte do seu jeito.",
  pose: "ola",
};

function poseFor(topic: string): LinaPose {
  switch (topic) {
    case "PHISHING":
    case "SUSPICIOUS_MESSAGE":
      return "alerta";
    case "FINANCIAL_SCAM":
    case "IDENTITY_THEFT":
    case "COMPROMISED_ACCOUNT":
    case "DATA_BREACH":
      return "comparando";
    case "AUTHENTICITY_REFUSED":
      return "bracos-cruzados";
    case "OUT_OF_SCOPE":
      return "pensando";
    default:
      return "explicando";
  }
}

let nextId = 0;
function newId(): string {
  nextId += 1;
  return `turn-${nextId}`;
}

interface LinaChatProps {
  /** Quando informado (chat flutuante), mostra o botão de fechar no cabeçalho. */
  onClose?: () => void;
}

export function LinaChat({ onClose }: LinaChatProps) {
  const [turns, setTurns] = useState<Turn[]>([WELCOME]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const context = useAnalysisContext();
  const [askAboutContext, setAskAboutContext] = useState(true);
  const [aiActive, setAiActive] = useState(false);

  useEffect(() => { setAskAboutContext(true); }, [context?.id]);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const log = logRef.current;
    if (log && typeof log.scrollTo === "function") {
      log.scrollTo({ top: log.scrollHeight });
    }
  }, [turns]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await send(draft.trim());
  }

  async function send(message: string) {
    if (!message || sending) return;
    const userTurn: Turn = { id: newId(), role: "user", text: message };
    setTurns((prev) => [...prev, userTurn]);
    setDraft("");
    setSending(true);
    try {
      const reply = await sendChatMessage(message, conversationId, context && askAboutContext ? context.id : null);
      if (reply.conversation_id !== undefined) setConversationId(reply.conversation_id);
      const ai = reply.mode === "AI" && reply.generated_by_ai === true;
      if (reply.ai_status && reply.ai_status !== "DISABLED" && reply.ai_status !== "MISCONFIGURED") setAiActive(true);
      const notices: string[] = [];
      if (reply.context_status === "UNAVAILABLE") notices.push(CONTEXT_UNAVAILABLE_NOTICE);
      if (ai && reply.context_status === "ATTACHED") notices.push(CONTEXT_AI_NOTICE);
      if (!ai && reply.ai_status && !AI_OFF.has(reply.ai_status)) notices.push(AI_UNAVAILABLE_NOTICE);
      if (reply.redacted && reply.redacted.length > 0) {
        notices.push(`Removi da sua mensagem antes de processar: ${reply.redacted.map((r) => REDACTED_LABELS[r] ?? r).join(", ")}.`);
      }
      setTurns((prev) => [...prev, {
        id: newId(), role: "lina", text: reply.text, sources: reply.sources,
        pose: ai ? "explicando" : poseFor(reply.topic),
        aiLabel: ai ? (reply.label ?? "Resposta gerada por IA") : null,
        notice: notices.join(" ") || undefined,
      }]);
    } catch (error) {
      // Falha de rede, status de erro ou resposta fora do contrato (ServiceUnavailableError)
      // nunca inventam uma fala da Lina; o limite de consultas tem mensagem própria.
      const text = error instanceof RateLimitedError
        ? "Muitas mensagens em pouco tempo. Espere um pouco e tente de novo."
        : UNAVAILABLE_TEXT;
      setTurns((prev) => [...prev, { id: newId(), role: "lina", text, pose: "comparando", isError: true }]);
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="lina-chat" id="chat-lina" aria-labelledby="chat-title">
      <header className="chat-header">
        <Lina pose="rosto" width={40} alt="" />
        <div className="chat-header-text">
          <h2 id="chat-title">Converse com a Lina</h2>
          <p className="chat-subtitle">Assistente do VERITY</p>
        </div>
        {onClose && (
          <button type="button" className="icon-button" onClick={onClose} aria-label="Fechar conversa com a Lina">
            <Icon name="close" />
          </button>
        )}
      </header>
      <p className="chat-intro">
        A Lina explica a VERITY e conceitos de segurança digital. Ela não decide se um canal é
        autêntico nem se uma transação é segura; para isso, use as abas de verificação e de
        análise de transação.
      </p>

      <div className="chat-log" ref={logRef} role="log" aria-live="polite" aria-label="Conversa com a Lina">
        {turns.map((turn) => (
          <div key={turn.id} className={`chat-turn chat-turn-${turn.role}`}>
            {turn.role === "lina" && <Lina pose={turn.pose ?? "rosto"} width={48} alt="" />}
            <div className={`chat-bubble${turn.isError ? " chat-bubble-error" : ""}`}>
              {turn.notice && <p className="chat-notice" role="note">{turn.notice}</p>}
              <p>{turn.text}</p>
              {turn.aiLabel && <p className="chat-ai-label">{turn.aiLabel}</p>}
              {turn.sources && turn.sources.length > 0 && (
                <ul className="chat-sources">
                  {turn.sources.map((source) => (
                    <li key={source}><a href={source} target="_blank" rel="noreferrer">{source}</a></li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        ))}
        {sending && (
          <div className="chat-turn chat-turn-lina">
            <Lina pose="pensando" width={48} alt="" />
            <div className="chat-bubble chat-bubble-loading">Lina está respondendo…</div>
          </div>
        )}
      </div>

      {turns.length === 1 && (
        <div className="chat-suggestions" aria-label="Sugestões de perguntas">
          {SUGGESTIONS.map((suggestion) => (
            <button key={suggestion} type="button" className="chat-suggestion" disabled={sending}
              onClick={() => void send(suggestion)}>{suggestion}</button>
          ))}
        </div>
      )}
      {context ? (
        <div className="chat-context" role="status" aria-label="Análise disponível como contexto">
          <label className="chat-context-toggle">
            <input type="checkbox" checked={askAboutContext} onChange={(e) => setAskAboutContext(e.target.checked)} />
            <span>Perguntar sobre a análise atual: {context.label}</span>
          </label>
          {askAboutContext && (
            <div className="chat-suggestions">
              {CONTEXT_SUGGESTIONS[context.kind].map((suggestion) => (
                <button key={suggestion} type="button" className="chat-suggestion" disabled={sending}
                  onClick={() => void send(suggestion)}>{suggestion}</button>
              ))}
            </div>
          )}
        </div>
      ) : aiActive && (
        <p className="chat-privacy" role="status">Nenhuma análise disponível como contexto. Faça uma verificação ou análise de transação para perguntar sobre ela.</p>
      )}
      <p className="chat-privacy">Não compartilhe senhas, códigos, documentos ou dados de carteira.</p>
      <form onSubmit={submit} className="chat-form" noValidate>
        <label htmlFor="chat-input" className="sr-only">Sua mensagem para a Lina</label>
        <input
          id="chat-input"
          value={draft}
          maxLength={MESSAGE_LIMIT}
          autoComplete="off"
          placeholder="Pergunte sobre a VERITY, verificações ou golpes…"
          onChange={(event) => setDraft(event.target.value)}
        />
        <button className="primary-button" type="submit" disabled={!draft.trim() || sending}>
          <Icon name="send" size={18} />
          <span>{sending ? "Enviando…" : "Enviar"}</span>
        </button>
      </form>
    </section>
  );
}
