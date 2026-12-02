import { useEffect, useState } from "react";
import { fetchRegistryStatus } from "./api";
import { RegistryChip, type RegistryView } from "./components/RegistryChip";
import { IncidentResponse } from "./features/incident-response/IncidentResponse";
import { LinaChat } from "./features/lina-chat/LinaChat";
import { SecurityAssurance } from "./features/security-assurance/SecurityAssurance";
import { TransactionAnalysis } from "./features/transaction-intelligence/TransactionAnalysis";
import { AppLayout } from "./layout/AppLayout";
import { AboutPage } from "./pages/AboutPage";
import { HomePage } from "./pages/HomePage";
import { RegistryPage } from "./pages/RegistryPage";
import { VerificationPage } from "./pages/VerificationPage";
import { type ThemeId, applyTheme, initialTheme } from "./theme";

export function App() {
  const [theme, setTheme] = useState<ThemeId>(initialTheme);
  const [registry, setRegistry] = useState<RegistryView>("loading");

  useEffect(() => applyTheme(theme), [theme]);
  useEffect(() => {
    fetchRegistryStatus().then(setRegistry, () => setRegistry("error"));
  }, []);

  // Todas as telas ficam montadas (só escondidas quando inativas): o que o usuário digitou
  // e os resultados continuam ao trocar de tela, como na página única anterior.
  return (
    <AppLayout
      theme={theme}
      onThemeChange={setTheme}
      status={<RegistryChip status={registry} />}
      views={{
        inicio: <HomePage registry={registry} />,
        verificacao: <VerificationPage />,
        transacoes: <TransactionAnalysis />,
        incidentes: <IncidentResponse />,
        registro: <RegistryPage registry={registry} />,
        laboratorio: <SecurityAssurance />,
        sobre: <AboutPage />,
      }}
      renderChat={({ onClose }) => <LinaChat onClose={onClose} />}
    />
  );
}