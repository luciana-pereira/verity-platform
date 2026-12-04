/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL pública do simulador EVM isolado (ADR-0024). Sem ela, nenhuma execução é feita. */
  readonly VITE_EVM_SIMULATOR_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
