// Lina, mascote do kit oficial do Hacklab Glina (D-FE-3).
// Usa somente os arquivos originais de src/assets/lina/ (SHA-256 em SOURCES.md). O build copia os bytes
// sem alteração; a exibição mantém a proporção (largura fixa, altura proporcional) e o fundo transparente.
// A Lina explica resultados; nunca é selo de aprovação nem indicador de segurança (ADR-0007).

export const LINA_POSES = [
  "alerta",
  "bracos-cruzados",
  "cofrinho",
  "comemorando",
  "comparando",
  "explicando",
  "ola",
  "pensando",
  "prancheta",
  "rosto",
] as const;

export type LinaPose = (typeof LINA_POSES)[number];

const FILES = import.meta.glob<string>("../assets/lina/*.png", { eager: true, query: "?url", import: "default" });

// Dimensões originais dos arquivos (pixels), usadas para reservar o espaço sem distorcer.
const DIMENSIONS: Record<LinaPose, [number, number]> = {
  alerta: [1024, 1536],
  "bracos-cruzados": [600, 830],
  cofrinho: [1024, 1536],
  comemorando: [1024, 1536],
  comparando: [1024, 1536],
  explicando: [1024, 1536],
  ola: [1024, 1536],
  pensando: [1024, 1536],
  prancheta: [1024, 1536],
  rosto: [1254, 1254],
};

export function linaSource(pose: LinaPose): string {
  const url = FILES[`../assets/lina/lina-${pose}.png`];
  if (!url) throw new Error(`arquivo original da Lina ausente: lina-${pose}.png`);
  return url;
}

interface LinaProps {
  pose: LinaPose;
  /** Largura exibida em pixels; a altura segue a proporção original. */
  width: number;
  /** Texto alternativo; vazio quando a imagem é decorativa e a fala está ao lado. */
  alt?: string;
  className?: string;
}

export function Lina({ pose, width, alt = "", className }: LinaProps) {
  const [w, h] = DIMENSIONS[pose];
  return (
    <img
      className={className ? `lina ${className}` : "lina"}
      src={linaSource(pose)}
      width={width}
      height={Math.round((width * h) / w)}
      alt={alt}
      decoding="async"
      draggable={false}
      data-pose={pose}
    />
  );
}
