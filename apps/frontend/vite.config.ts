import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Desenvolvimento: /api vai para o backend local (mesma origem para o navegador, sem CORS).
// Produção: o FastAPI serve o build (dist/) na mesma origem da API (D-FE-2).
// `VERITY_API_URL` (usada por scripts/dev.sh --hot) só aceita o próprio computador, para que o
// proxy de desenvolvimento nunca aponte para outro destino.
const LOCAL_API = /^http:\/\/127\.0\.0\.1:[0-9]{4,5}$/;
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env;
const apiTarget = env?.VERITY_API_URL && LOCAL_API.test(env.VERITY_API_URL)
  ? env.VERITY_API_URL
  : "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": apiTarget },
    // Só o próprio frontend e o domínio de confiança do backend (lido pelo teste de cobertura de motivos).
    fs: { allow: [".", "../backend/src/verity/trust/domain"] },
  },
  build: { outDir: "dist", sourcemap: false },
  test: { environment: "jsdom", globals: true, restoreMocks: true },
});
