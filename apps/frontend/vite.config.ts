import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Desenvolvimento: /api vai para o backend local (mesma origem para o navegador, sem CORS).
// Produção: o FastAPI serve o build (dist/) na mesma origem da API (D-FE-2).
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
    // Só o próprio frontend e o domínio de confiança do backend (lido pelo teste de cobertura de motivos).
    fs: { allow: [".", "../backend/src/verity/trust/domain"] },
  },
  build: { outDir: "dist", sourcemap: false },
  test: { environment: "jsdom", globals: true, restoreMocks: true },
});
