import type { ReactNode } from "react";
import { Icon } from "../components/Icon";
import { ThemeSwitcher } from "../components/ThemeSwitcher";
import type { ThemeId } from "../theme";
import { VIEWS, type ViewId } from "./navigation";

interface HeaderProps {
  active: ViewId;
  theme: ThemeId;
  onThemeChange: (theme: ThemeId) => void;
  menuOpen: boolean;
  onToggleMenu: () => void;
  sidebarId: string;
  /** Situação do registro assinado (dado real da API). */
  status: ReactNode;
}

export function Header({ active, theme, onThemeChange, menuOpen, onToggleMenu, sidebarId, status }: HeaderProps) {
  const current = VIEWS.find((view) => view.id === active) ?? VIEWS[0];
  return (
    <header className="app-header">
      <button
        type="button"
        className="icon-button menu-button"
        aria-label={menuOpen ? "Fechar menu de navegação" : "Abrir menu de navegação"}
        aria-expanded={menuOpen}
        aria-controls={sidebarId}
        onClick={onToggleMenu}
      >
        <Icon name={menuOpen ? "close" : "menu"} />
      </button>
      <p className="header-page">
        <Icon name={current.icon} size={18} />
        <span>{current.label}</span>
      </p>
      <div className="header-actions">
        {status}
        <ThemeSwitcher theme={theme} onChange={onThemeChange} />
      </div>
    </header>
  );
}