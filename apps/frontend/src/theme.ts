export const THEMES = [
  { id: "light", label: "Claro" },
  { id: "dark", label: "Escuro" },
  { id: "contrast", label: "Alto contraste" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];

const STORAGE_KEY = "verity-theme";

function isTheme(value: string | null): value is ThemeId {
  return THEMES.some((theme) => theme.id === value);
}

/** Ordem: ?theme= na URL (demonstração), escolha salva, preferência do sistema, claro. */
export function initialTheme(): ThemeId {
  const fromUrl = new URLSearchParams(window.location.search).get("theme");
  if (isTheme(fromUrl)) return fromUrl;
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (isTheme(saved)) return saved;
  } catch {
    // armazenamento indisponível: segue para a preferência do sistema
  }
  if (window.matchMedia?.("(prefers-contrast: more)").matches) return "contrast";
  if (window.matchMedia?.("(prefers-color-scheme: dark)").matches) return "dark";
  return "light";
}

export function applyTheme(theme: ThemeId): void {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // sem persistência: o tema vale só nesta página
  }
}
