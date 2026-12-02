type Tone = "neutral" | "ok" | "info" | "warn";

interface StatCardProps {
  label: string;
  value: string;
  hint?: string;
  tone?: Tone;
}

/** Indicador simples: o valor e o rótulo vêm sempre de dados reais da aplicação. */
export function StatCard({ label, value, hint, tone = "neutral" }: StatCardProps) {
  return (
    <div className={`stat-card stat-${tone}`}>
      <p className="stat-value">{value}</p>
      <p className="stat-label">{label}</p>
      {hint && <p className="stat-hint">{hint}</p>}
    </div>
  );
}