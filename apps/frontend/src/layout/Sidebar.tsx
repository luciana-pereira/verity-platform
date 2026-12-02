import { type FocusEvent, type MouseEvent, useEffect, useState } from "react";
import { Icon, type IconName } from "../components/Icon";
import { Brand } from "../components/Logo";
import { THEMES, type ThemeId } from "../theme";
import { VIEWS, type ViewId } from "./navigation";

const THEME_ICON: Record<ThemeId, IconName> = { light: "sun", dark: "moon", contrast: "contrast" };

interface SidebarProps {
  id: string;
  active: ViewId;
  collapsed: boolean;
  /** Fora da tela (menu recolhido em telas menores): some da navegação por teclado e de leitores de tela. */
  inert: boolean;
  open: boolean;
  theme: ThemeId;
  onThemeChange: (theme: ThemeId) => void;
  onToggleCollapsed: () => void;
  onNavigate: () => void;
  onCloseDrawer: () => void;
}

interface Tip {
  label: string;
  top: number;
}

export function Sidebar({
  id, active, collapsed, inert, open, theme, onThemeChange, onToggleCollapsed, onNavigate, onCloseDrawer,
}: SidebarProps) {
  // Dica visual dos itens quando o menu está recolhido (só ícones). Fica fora do `overflow` do menu
  // (position: fixed), aparece no mouse e no foco do teclado e some com Escape (WCAG 1.4.13).
  const [tip, setTip] = useState<Tip | null>(null);

  useEffect(() => setTip(null), [collapsed]);
  useEffect(() => {
    if (!tip) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setTip(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tip]);

  function showTip(label: string, event: MouseEvent<HTMLElement> | FocusEvent<HTMLElement>) {
    if (!collapsed) return;
    const box = event.currentTarget.getBoundingClientRect();
    setTip({ label, top: box.top + box.height / 2 });
  }
  const hideTip = () => setTip(null);
  const tipHandlers = (label: string) => ({
    onMouseEnter: (event: MouseEvent<HTMLElement>) => showTip(label, event),
    onMouseLeave: hideTip,
    onFocus: (event: FocusEvent<HTMLElement>) => showTip(label, event),
    onBlur: hideTip,
  });

  const themeLabel = THEMES.find((option) => option.id === theme)?.label ?? "";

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
                aria-current={view.id === active ? "page" : undefined}
                onClick={onNavigate}
                {...tipHandlers(view.label)}
              >
                <Icon name={view.icon} size={20} />
                <span className="nav-label">{view.label}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>

      <div className="sidebar-footer">
        <div className="theme-select" {...tipHandlers(`Tema: ${themeLabel}`)}>
          <Icon name={THEME_ICON[theme]} size={20} />
          <label className="nav-label theme-select-label" htmlFor="sidebar-theme">Tema</label>
          <select
            id="sidebar-theme"
            value={theme}
            onChange={(event) => {
              const next = THEMES.find((option) => option.id === event.target.value);
              if (next) onThemeChange(next.id);
            }}
          >
            {THEMES.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>
        </div>
        <button
          type="button"
          className="sidebar-toggle"
          aria-pressed={collapsed}
          onClick={onToggleCollapsed}
          {...tipHandlers("Menu compacto")}
        >
          <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={18} />
          <span className="nav-label">Menu compacto</span>
        </button>
      </div>

      {tip && (
        <span className="nav-tooltip" style={{ top: tip.top }} aria-hidden="true">{tip.label}</span>
      )}
    </div>
  );
}
