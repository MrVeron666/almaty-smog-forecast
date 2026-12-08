/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" — статическая сборка для GitHub Pages: данные лежат рядом в data/*.json */
  readonly VITE_STATIC?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
