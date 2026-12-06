// Bloco "Identificação técnica" (ADR-0028): evidências dinâmicas mostradas à parte do resultado do
// registro. Só exibe o que a API devolveu; nada é inferido no navegador. O resultado oficial de
// reconhecimento continua sendo o estado do registro assinado, mostrado acima no cartão.
import type { Identification, IdentificationEvidence, OfficialMatch } from "../api";

const FINDING_TEXT: Record<string, string> = {
  REGISTERED: "Registrado: o canal consta do registro institucional assinado.",
  IDENTIFIED: "Identificado: há evidência técnica sobre quem está por trás do domínio ou endereço.",
  CORROBORATED: "Corroborado: uma base oficial independente sustenta a identificação.",
  RISK_SIGNALS: "Sinais de risco: indicadores técnicos foram encontrados (veja abaixo).",
  INCONCLUSIVE: "Inconclusivo ou parcial: as evidências não bastam ou alguma fonte não respondeu.",
};

const IDENTIFICATION_TEXT: Record<string, string> = {
  HOLDER_IDENTIFIED: "Titular pessoa jurídica informado pelo registro do domínio",
  DOMAIN_ACTIVE_HOLDER_UNDISCLOSED: "Domínio ativo — titular não divulgado publicamente",
  DOMAIN_NOT_FOUND: "Domínio não encontrado no registro de domínios",
  IDENTIFICATION_UNAVAILABLE: "Não foi possível consultar o registro de domínios agora",
  NOT_REQUESTED: "Consulta de titular não se aplica ou não foi feita",
};

const INSTITUTION_TEXT: Record<string, string> = {
  HOLDER_IN_OFFICIAL_BASE: "O CNPJ do titular consta da base oficial carregada (CVM/BCB)",
  HOLDER_NOT_IN_LOADED_BASES: "O CNPJ do titular não consta das bases oficiais carregadas",
  CORROBORATION_UNAVAILABLE: "A base oficial não estava disponível para conferência",
  NOT_APPLICABLE: "Não consultada: não há CNPJ de titular para conferir",
};

// Texto de INCONCLUSIVE conforme a causa: fontes completas (evidência insuficiente) ou parciais.
const INCONCLUSIVE_COMPLETE = "Inconclusivo: as fontes consultadas responderam, mas as evidências não bastam para identificar quem está por trás do domínio ou endereço.";
const INCONCLUSIVE_PARTIAL = "Inconclusivo ou parcial: alguma fonte não respondeu, e as evidências disponíveis não bastam.";

// Domínio ativo com titular não divulgado (ADR-0029): explicação só de apresentação. A
// classificação continua a da API (INCONCLUSIVE); nada aqui infere legitimidade.
function HolderUndisclosedNote({ rdapAnswered }: { rdapAnswered: boolean }) {
  return (
    <div className="result-section holder-undisclosed" role="note" aria-labelledby="holder-undisclosed-title" data-holder-undisclosed="">
      <h5 id="holder-undisclosed-title">Domínio ativo — titular não divulgado publicamente</h5>
      <p>
        {rdapAnswered ? "O serviço de registro de domínios respondeu à consulta e confirmou informações sobre o domínio, " : "O serviço de registro confirmou informações sobre o domínio, "}
        mas não disponibilizou publicamente os dados do titular. Isso pode ocorrer por políticas de privacidade do registro.
        A identidade da instituição responsável ainda não foi comprovada por fontes independentes.
      </p>
      <p className="muted">A falta de titular público não indica fraude nem erro na consulta.</p>
      <p><strong>Antes de agir:</strong> confirme o endereço nos canais oficiais da instituição antes de compartilhar dados ou realizar pagamentos.</p>
    </div>
  );
}

const SIGNAL_TEXT: Record<string, string> = {
  SAME_REGISTRABLE_DOMAIN_AS_REGISTERED: "Mesmo domínio de um canal registrado, mas este endereço específico não está no registro",
  BRAND_NAME_IN_UNRELATED_DOMAIN: "Nome de marca conhecida dentro de um domínio que não é o dela",
  LOOKALIKE_OF_BRAND: "Domínio parecido com o de uma marca conhecida",
  RECENTLY_REGISTERED: "Domínio registrado há menos de 30 dias",
  LISTED_IN_THREAT_FEED: "Domínio presente em lista comunitária de ameaças",
  EVIDENCE_CONFLICT: "As fontes trazem informações em conflito",
  RESTRICTED_CATEGORY_DOMAIN: "Domínio de categoria com registro restrito no .br",
  DOMAIN_DOES_NOT_RESOLVE: "O domínio não existe no DNS",
  ADDRESS_IS_CONTRACT: "O endereço é um contrato, não uma conta comum",
  CONTRACT_SOURCE_PUBLISHED: "Código do contrato publicado no Sourcify (informação auxiliar)",
};

const SOURCE_TEXT: Record<string, string> = {
  RDAP: "Registro de domínios (RDAP)", DNS: "DNS", THREAT_FEED: "Lista de ameaças local",
  OFFICIAL_BASE: "Base oficial CVM/BCB", EVM_RPC: "Leitura da rede (RPC)", SOURCIFY: "Sourcify",
};

const OUTCOME_TEXT: Record<string, string> = {
  OK: "respondeu", NOT_FOUND: "sem registro", UNAVAILABLE: "indisponível", INVALID: "resposta inválida",
  RATE_LIMITED: "limite de consultas", DISABLED: "desligada", NOT_APPLICABLE: "não se aplica",
};

function cnpj(value: string): string {
  return value.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
}

function time(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString("pt-BR", { timeZone: "UTC" }) + " UTC";
}

function EvidenceRow({ item }: { item: IdentificationEvidence }) {
  return (
    <li>
      <strong>{SOURCE_TEXT[item.source] ?? item.source}</strong> ({item.source_name}): {OUTCOME_TEXT[item.outcome] ?? item.outcome}
      {item.queried_at && <span className="muted"> · {time(item.queried_at)}</span>}
      {item.cache_age_s !== null && item.cache_age_s !== undefined && <span className="muted"> · cache de {item.cache_age_s} s</span>}
    </li>
  );
}

function safeUrl(value: string): string | null {
  return /^https:\/\//.test(value) ? value : null;
}

// Endereços da base derivada: só caminhos da própria API da VERITY.
function derivedUrl(value: string): string | null {
  return /^\/api\/v1\/regulatory\/derived-database(\/package\.zip)?$/.test(value) ? value : null;
}

// Atribuição ODbL 1.0 (cláusula 4.3) de cada correspondência na base CVM/BCB.
function OfficialSource({ match }: { match: OfficialMatch }) {
  const prov = match.provenance;
  if (!prov) return <li>{match.legal_name}</li>;
  const dataset = safeUrl(prov.url);
  const license = safeUrl(prov.license_url);
  const derived = match.derived_database;
  const manifest = derived ? derivedUrl(derived.manifest_url) : null;
  const zip = derived ? derivedUrl(derived.package_url) : null;
  return (
    <li data-dataset={match.dataset}>
      {match.legal_name}.
      <span className="muted"> Fonte original: {prov.attribution}</span>
      {dataset && <> <a href={dataset} target="_blank" rel="noopener noreferrer">Conjunto de dados</a></>}
      {license && <> · <a href={license} target="_blank" rel="noopener noreferrer">Licença {prov.license}</a></>}
      {derived && manifest && (
        <span className="muted" data-derived-database="">
          {" "}Base derivada da VERITY: {derived.notice}{" "}
          <a href={manifest} target="_blank" rel="noopener noreferrer">Manifesto da base derivada</a>
          {zip && <> · <a href={zip} download>Baixar pacote ODbL (ZIP)</a></>}
        </span>
      )}
    </li>
  );
}

export function IdentificationPanel({ identification }: { identification: Identification }) {
  const { holder, domain } = identification;
  return (
    <section className="result-section identification-panel" aria-label="Identificação técnica">
      <h4>Identificação técnica (evidências dinâmicas)</h4>
      <p className="muted" role="note">{identification.notice}</p>
      <ul className="reason-list">
        {identification.findings.map((finding) => (
          <li key={finding} data-finding={finding}>
            {finding === "INCONCLUSIVE"
              ? (identification.completeness === "PARTIAL" ? INCONCLUSIVE_PARTIAL : INCONCLUSIVE_COMPLETE)
              : FINDING_TEXT[finding] ?? finding}
          </li>
        ))}
      </ul>
      <dl className="result-meta">
        {domain && (
          <div>
            <dt>Domínio analisado</dt>
            <dd>{domain.registrable}{domain.subdomain ? ` (subdomínio ${domain.host})` : ""}</dd>
          </div>
        )}
        {identification.evm && (
          <div><dt>Endereço analisado</dt><dd className="tx-mono">{identification.evm.value}</dd></div>
        )}
        <div><dt>Titular</dt><dd>{IDENTIFICATION_TEXT[identification.domain_identification] ?? identification.domain_identification}</dd></div>
        {holder?.kind === "LEGAL_ENTITY" && holder.name && holder.cnpj && (
          <div><dt>Titular informado</dt><dd>{holder.name} (CNPJ {cnpj(holder.cnpj)})</dd></div>
        )}
        <div><dt>Base oficial</dt><dd>{INSTITUTION_TEXT[identification.institution] ?? identification.institution}</dd></div>
      </dl>
      {identification.domain_identification === "DOMAIN_ACTIVE_HOLDER_UNDISCLOSED" && (
        <HolderUndisclosedNote rdapAnswered={identification.evidence.some((e) => e.source === "RDAP" && e.outcome === "OK")} />
      )}
      {identification.signals.length > 0 && (
        <>
          <h5>Sinais técnicos</h5>
          <ul className="reason-list">
            {identification.signals.map((signal) => (
              <li key={`${signal.code}-${signal.detail ?? ""}`}>{SIGNAL_TEXT[signal.code] ?? signal.code}{signal.detail ? ` (${signal.detail})` : ""}</li>
            ))}
          </ul>
        </>
      )}
      {identification.official_matches && identification.official_matches.length > 0 && (
        <>
          <h5>Base oficial: fonte e licença</h5>
          <ul className="reason-list">{identification.official_matches.map((match) => <OfficialSource key={`${match.dataset}-${match.legal_name}`} match={match} />)}</ul>
        </>
      )}
      <h5>Fontes consultadas</h5>
      <ul className="reason-list">{identification.evidence.map((item, index) => <EvidenceRow key={`${item.source}-${index}`} item={item} />)}</ul>
      {identification.completeness === "PARTIAL" && (
        <p className="muted">Análise parcial: {identification.unavailable_sources.length ? `fontes sem resposta: ${identification.unavailable_sources.join(", ")}.` : "evidências insuficientes."} A falta de informação não indica fraude.</p>
      )}
    </section>
  );
}
