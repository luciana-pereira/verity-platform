import type { ReactNode } from "react";
import { Icon } from "../components/Icon";
import { VIEWS, type ViewId } from "./navigation";

// Barra superior das telas menores (menu em gaveta). No desktop ela não é montada: a navegação
// fica só no menu lateral, que também tem o único seletor de tema da aplicação.
interface HeaderProps {
  active: ViewId;
  menuOpen: boolean;
  onToggleMenu: () => void;
  sidebarId: string;
  /** Situação do registro assinado (dado real da API). */
  status: ReactNode;
}

export function Header({ active, menuOpen, onToggleMenu, sidebarId, status }: HeaderProps) {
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
      <div className="header-actions">{status}</div>
    </header>
  );
}
