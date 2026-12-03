// Estrutura da aplicação: menu lateral, cabeçalho, área principal e o chat flutuante da Lina.
// Só apresentação: as telas e o chat chegam prontos (props); nada aqui chama a API.
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Lina } from "../components/Lina";
import type { ThemeId } from "../theme";
import { FloatingLinaButton } from "./FloatingLinaButton";
import { Header } from "./Header";
import { PageHeader } from "./PageHeader";
import { Sidebar } from "./Sidebar";
import { VIEWS, type ViewId, viewFromHash } from "./navigation";
import { useMediaQuery } from "./useMediaQuery";

const SIDEBAR_ID = "app-sidebar";
const CHAT_PANEL_ID = "lina-panel";
const COLLAPSED_KEY = "verity-sidebar-collapsed";

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

function saveCollapsed(collapsed: boolean): void {
  try {
    window.localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch {
    // sem persistência: vale só nesta página
  }
}

interface AppLayoutProps {
  theme: ThemeId;
  onThemeChange: (theme: ThemeId) => void;
  /** Situação do registro, exibida no cabeçalho. */
  status: ReactNode;
  views: Record<ViewId, ReactNode>;
  /** O chat é montado uma única vez e só escondido ao fechar, para manter a conversa e o estado. */
  renderChat: (props: { onClose: () => void }) => ReactNode;
}

export function AppLayout({ theme, onThemeChange, status, views, renderChat }: AppLayoutProps) {
  const [view, setView] = useState<ViewId>(() => viewFromHash(window.location.hash) ?? "inicio");
  const [chatOpen, setChatOpen] = useState(() => window.location.hash === "#chat-lina");
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const isDrawer = useMediaQuery("(max-width: 1023px)");
  const fabRef = useRef<HTMLButtonElement>(null);
  const shownView = useRef(view);
  const chatWasOpen = useRef(false);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onHashChange() {
      const hash = window.location.hash;
      if (hash === "#chat-lina") {
        setChatOpen(true);
        return;
      }
      const next = viewFromHash(hash);
      if (next) {
        setView(next);
        setDrawerOpen(false);
      }
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Ao trocar de tela: volta ao topo e leva o foco ao título, para leitores de tela e teclado.
  useEffect(() => {
    if (shownView.current === view) return;
    shownView.current = view;
    document.documentElement.scrollTop = 0;
    document.querySelector<HTMLElement>(".view:not([hidden]) h1")?.focus();
  }, [view]);

  // Abrir leva o foco ao campo de mensagem; fechar devolve o foco ao botão flutuante.
  useEffect(() => {
    if (chatOpen) {
      document.getElementById("chat-input")?.focus();
    } else if (chatWasOpen.current) {
      fabRef.current?.focus();
      // Sem o hash, um novo clique num link #chat-lina volta a disparar o evento.
      if (window.location.hash === "#chat-lina") {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      }
    }
    chatWasOpen.current = chatOpen;
  }, [chatOpen]);

  // Escape fecha o chat de qualquer ponto da tela.
  useEffect(() => {
    if (!chatOpen) return;
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") setChatOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chatOpen]);

  // Teclado virtual (celulares): o painel sobe acima do teclado e encolhe, sem cobrir o campo de mensagem.
  useEffect(() => {
    const viewport = window.visualViewport;
    const panel = panelRef.current;
    if (!chatOpen || !viewport || !panel) return;
    function sync() {
      if (!viewport || !panel) return;
      const keyboard = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
      panel.style.setProperty("--kb", `${Math.round(keyboard)}px`);
      panel.style.setProperty("--vvh", `${Math.round(viewport.height)}px`);
      panel.dataset.keyboard = keyboard > 80 ? "true" : "false";
    }
    sync();
    viewport.addEventListener("resize", sync);
    viewport.addEventListener("scroll", sync);
    return () => {
      viewport.removeEventListener("resize", sync);
      viewport.removeEventListener("scroll", sync);
      panel.style.removeProperty("--kb");
      panel.style.removeProperty("--vvh");
      delete panel.dataset.keyboard;
    };
  }, [chatOpen]);

  // Menu em gaveta (telas menores): foco entra no menu ao abrir e volta ao botão ao fechar;
  // o fundo não rola nem recebe foco enquanto a gaveta está aberta.
  const drawerVisible = isDrawer && drawerOpen;
  const drawerWasVisible = useRef(false);
  useEffect(() => {
    if (drawerVisible) {
      document.querySelector<HTMLElement>(`#${SIDEBAR_ID} .nav-link`)?.focus();
      document.body.style.overflow = "hidden";
    } else if (drawerWasVisible.current) {
      document.querySelector<HTMLElement>(".menu-button")?.focus();
    }
    drawerWasVisible.current = drawerVisible;
    if (!drawerVisible) return;
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") setDrawerOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = "";
      window.removeEventListener("keydown", onKey);
    };
  }, [drawerVisible]);

  function toggleCollapsed() {
    setCollapsed((current) => {
      saveCollapsed(!current);
      return !current;
    });
  }

  return (
    <div className="app-shell" data-collapsed={collapsed && !isDrawer}>
      <a className="skip-link" href="#conteudo">Ir para o conteúdo</a>
      <Sidebar
        id={SIDEBAR_ID}
        active={view}
        collapsed={collapsed && !isDrawer}
        inert={isDrawer && !drawerOpen}
        open={drawerVisible}
        theme={theme}
        onThemeChange={onThemeChange}
        onToggleCollapsed={toggleCollapsed}
        onNavigate={() => setDrawerOpen(false)}
        onCloseDrawer={() => setDrawerOpen(false)}
      />
      <div className="scrim" hidden={!drawerVisible} onClick={() => setDrawerOpen(false)} />

      <div className="app-body" inert={drawerVisible}>
        {isDrawer ? (
          <Header
            active={view}
            menuOpen={drawerVisible}
            onToggleMenu={() => setDrawerOpen((current) => !current)}
            sidebarId={SIDEBAR_ID}
            status={status}
          />
        ) : (
          // Desktop: sem barra horizontal; a situação real do registro continua visível.
          <div className="desktop-status">{status}</div>
        )}
        <main id="conteudo" tabIndex={-1}>
          {VIEWS.map((entry) => (
            <div key={entry.id} className="view" id={entry.id === "inicio" ? "inicio" : undefined} hidden={entry.id !== view}>
              {entry.id !== "inicio" && (
                <PageHeader icon={entry.icon} title={entry.title} description={entry.description} />
              )}
              {views[entry.id]}
            </div>
          ))}
        </main>
        <footer className="site-footer">
          <div className="footer-lina">
            <Lina pose="rosto" width={44} alt="" />
            <p><strong>Lina</strong><br />Guia educativa da VERITY</p>
          </div>
          <p className="footer-values"><span aria-hidden="true">🔒</span> Privacidade · Transparência · Rastreabilidade</p>
          <p className="muted">VERITY by OneMind · Mascote Lina: kit oficial do Hacklab Glina</p>
        </footer>
      </div>

      <div id={CHAT_PANEL_ID} ref={panelRef} className="lina-panel" hidden={!chatOpen}>
        {renderChat({ onClose: () => setChatOpen(false) })}
      </div>
      <FloatingLinaButton ref={fabRef} open={chatOpen} panelId={CHAT_PANEL_ID} onToggle={() => setChatOpen((current) => !current)} />
    </div>
  );
}