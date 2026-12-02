// Tela "Início": boas-vindas, atalhos e a situação do registro. Todo número vem da API de registro;
// não há indicadores de uso (transações, incidentes) porque a aplicação não os fornece.
import { Icon, type IconName } from "../components/Icon";
import { Lina } from "../components/Lina";
import { type RegistryView, formatRegistryDate } from "../components/RegistryChip";
import { StatCard } from "../components/StatCard";
import { linaGuide } from "../linaContext";

const SHORTCUTS: { href: string; icon: IconName; title: string; text: string; featured?: boolean }[] = [
  { href: "#verificacao", icon: "shield", title: "Verificar autenticidade", text: "Confira a origem de mensagens, sites, e-mails e códigos.", featured: true },
  { href: "#transacao", icon: "layers", title: "Analisar transações", text: "Veja o que uma transação autoriza antes de assinar." },
  { href: "#incidentes", icon: "alert", title: "Responder a incidentes", text: "Registre, acompanhe e trate incidentes." },
  { href: "#registro", icon: "database", title: "Explorar o registro", text: "Consulte a situação do registro assinado." },
];

function protocolText(registry: RegistryView): { tone: "ok" | "warn" | "wait"; text: string } {
  if (registry === "loading") return { tone: "wait", text: "Protocolo de confiança: consultando" };
  if (registry === "error") return { tone: "warn", text: "Protocolo de confiança: não foi possível confirmar" };
  if (!registry.available) return { tone: "warn", text: "Protocolo de confiança: registro indisponível" };
  return { tone: "ok", text: "Protocolo de confiança ativo" };
}

function RegistryOverview({ registry }: { registry: RegistryView }) {
  if (registry === "loading") return <p className="muted">Consultando o registro…</p>;
  if (registry === "error" || !registry.available) {
    return (
      <div className="stat-grid">
        <StatCard label="Registro assinado" value={registry === "error" ? "Não confirmado" : "Indisponível"} tone="warn" />
      </div>
    );
  }
  const { payload } = registry;
  return (
    <div className="stat-grid">
      <StatCard label="Registro assinado" value="Vigente" tone="ok" />
      <StatCard label="Sequência" value={String(payload.sequence)} tone="info" />
      <StatCard label="Época de confiança" value={String(payload.trust_epoch)} tone="info" />
      <StatCard label="Válido até" value={formatRegistryDate(payload.expires_at)} />
    </div>
  );
}

export function HomePage({ registry }: { registry: RegistryView }) {
  const guide = linaGuide({ kind: "welcome" });
  const protocol = protocolText(registry);
  return (
    <>
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <span className="eyebrow">Verificação no registro assinado</span>
          <h1 id="hero-title" tabIndex={-1}>
            Antes de confiar, <em>verifique.</em>
          </h1>
          <p className="tagline">Trust is not assumed. <strong>It is verified.</strong></p>
          <p>Confira mensagens, sites, e-mails e códigos de referência contra o registro assinado da instituição antes de clicar, responder ou autorizar algo.</p>
        </div>
        <div className="hero-lina">
          <p className="speech hero-speech"><strong>Lina:</strong> {guide.speech}</p>
          <Lina pose="ola" width={190} alt="Lina, a guia da VERITY, acenando" />
        </div>
      </section>

      <nav className="shortcut-grid" aria-label="Acesso rápido">
        {SHORTCUTS.map((item) => (
          <a key={item.href} href={item.href} className={`shortcut${item.featured ? " shortcut-featured" : ""}`}>
            <span className="shortcut-icon"><Icon name={item.icon} size={26} /></span>
            <strong>{item.title}</strong>
            <span className="shortcut-text">{item.text}</span>
            <span className="shortcut-go"><Icon name="arrowRight" size={18} /><span className="sr-only">Abrir</span></span>
          </a>
        ))}
      </nav>

      <section className="panel" aria-labelledby="overview-title">
        <h2 id="overview-title">Visão geral do sistema</h2>
        <RegistryOverview registry={registry} />
        <p className={`protocol-bar protocol-${protocol.tone}`}>
          <span className="protocol-dot" aria-hidden="true" />
          {protocol.text}
        </p>
      </section>
    </>
  );
}