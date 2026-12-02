import { forwardRef } from "react";
import { Lina } from "../components/Lina";

interface FloatingLinaButtonProps {
  open: boolean;
  panelId: string;
  onToggle: () => void;
}

/** Botão fixo no canto inferior direito: abre e fecha o chat da Lina em qualquer tela. */
export const FloatingLinaButton = forwardRef<HTMLButtonElement, FloatingLinaButtonProps>(
  function FloatingLinaButton({ open, panelId, onToggle }, ref) {
    return (
      <button
        ref={ref}
        type="button"
        className="lina-fab"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={open ? "Fechar chat com a Lina" : "Abrir chat com a Lina"}
        onClick={onToggle}
      >
        <Lina pose="rosto" width={56} alt="" />
      </button>
    );
  },
);