// Tela "Converse com a Lina" (D-10). Histórico só da sessão (sem persistência, sem login):
// uma lista em memória, perdida ao recarregar a página. A Lina responde com texto fixo,
// escolhido por palavra-chave no backend (sem LLM); nunca decide autenticidade ou risco.
import { type FormEvent, useEffect, useRef, useState } from "react";
import { RateLimitedError } from "../../api";
import { Icon } from "../../components/Icon";
import { Lina } from "../../components/Lina";
import type { LinaPose } from "../../components/Lina";
import { sendChatMessage } from "./api";

const MESSAGE_LIMIT = 2000;
const UNAVAILABLE_TEXT = "Não consegui responder agora. Tente de novo em alguns instantes.";

interface Turn {
  id: string;
  role: "user" | "lina";
  text: string;
  sources?: string[];
  pose?: LinaPose;
  isError?: boolean;
}

const WELCOME: Turn = {
  id: "welcome",
  role: "lina",
  text: "Oi, eu sou a Lina. Pergunte sobre phishing, golpes financeiros, roubo de identidade, " +
    "contas comprometidas, vazamento de dados ou mensagens suspeitas.",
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
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const log = logRef.current;
    if (log && typeof log.scrollTo === "function") {
      log.scrollTo({ top: log.scrollHeight });
    }
  }, [turns]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = draft.trim();
    if (!message || sending) return;
    const userTurn: Turn = { id: newId(), role: "user", text: message };
    setTurns((prev) => [...prev, userTurn]);
    setDraft("");
    setSending(true);
    try {
      const reply = await sendChatMessage(message);
      setTurns((prev) => [...prev, {
        id: newId(), role: "lina", text: reply.text, sources: reply.sources,
        pose: poseFor(reply.topic),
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
        A Lina explica conceitos gerais de segurança digital, com fontes oficiais. Ela não decide
        se um canal é autêntico nem se uma transação é segura; para isso, use as abas de
        verificação e de análise de transação.
      </p>

      <div className="chat-log" ref={logRef} role="log" aria-live="polite" aria-label="Conversa com a Lina">
        {turns.map((turn) => (
          <div key={turn.id} className={`chat-turn chat-turn-${turn.role}`}>
            {turn.role === "lina" && <Lina pose={turn.pose ?? "rosto"} width={48} alt="" />}
            <div className={`chat-bubble${turn.isError ? " chat-bubble-error" : ""}`}>
              <p>{turn.text}</p>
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

      <form onSubmit={submit} className="chat-form" noValidate>
        <label htmlFor="chat-input" className="sr-only">Sua mensagem para a Lina</label>
        <input
          id="chat-input"
          value={draft}
          maxLength={MESSAGE_LIMIT}
          autoComplete="off"
          placeholder="Pergunte sobre phishing, golpes, contas comprometidas…"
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
