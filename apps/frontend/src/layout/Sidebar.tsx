import { Icon } from "../components/Icon";
import { Brand } from "../components/Logo";
import { VIEWS, type ViewId } from "./navigation";

interface SidebarProps {
  id: string;
  active: ViewId;
  collapsed: boolean;
  /** Fora da tela (menu recolhido em telas menores): some da navegação por teclado e de leitores de tela. */
  inert: boolean;
  open: boolean;
  onToggleCollapsed: () => void;
  onNavigate: () => void;
  onCloseDrawer: () => void;
}

export function Sidebar({ id, active, collapsed, inert, open, onToggleCollapsed, onNavigate, onCloseDrawer }: SidebarProps) {
  return (
    <div id={id} className="sidebar" data-open={open} inert={inert}>
      <div className="sidebar-brand">
        <Brand />
        <button type="button" className="icon-button sidebar-close" aria-label="Fechar menu de navegação" onClick={onCloseDrawer}>
          <Icon name="close" />
        </button>
      </div>
      <nav aria-label="Navegação principal">
        <ul className="nav-list">
          {VIEWS.map((view) => (
            <li key={view.id}>
              <a
                className="nav-link"
                href={view.hash}
                title={collapsed ? view.label : undefined}
                aria-current={view.id === active ? "page" : undefined}
                onClick={onNavigate}
              >
                <Icon name={view.icon} size={20} />
                <span className="nav-label">{view.label}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <button
        type="button"
        className="sidebar-toggle"
        aria-pressed={collapsed}
        title={collapsed ? "Menu compacto" : undefined}
        onClick={onToggleCollapsed}
      >
        <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={18} />
        <span className="nav-label">Menu compacto</span>
      </button>
    </div>
  );
}