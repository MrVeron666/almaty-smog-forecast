import { defineConfig } from "vite";

export default defineConfig({
  server: {
    // в разработке API отдаёт FastAPI: `python -m smog serve`
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: {
    target: "es2022",
    chunkSizeWarningLimit: 1600, // MapLibre весит около 1 МБ, это нормально
  },
});
