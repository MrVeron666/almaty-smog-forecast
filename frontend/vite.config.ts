import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  // Статическая сборка для GitHub Pages: сайт лежит не в корне домена, поэтому все пути относительные.
  const isStatic = env.VITE_STATIC === "1";
  // Полный адрес сайта нужен только для картинки-превью в соцсетях (og:image должен быть абсолютным).
  const siteUrl = (env.SITE_URL ?? "").replace(/\/?$/, "/");

  return {
    base: isStatic ? "./" : "/",
    plugins: [{
      name: "site-url",
      transformIndexHtml: (html: string) => html.replaceAll("%SITE_URL%", siteUrl),
    }],
    server: {
      // в разработке API отдаёт FastAPI: `python -m smog serve`
      proxy: { "/api": "http://127.0.0.1:8000" },
    },
    build: {
      target: "es2022",
      chunkSizeWarningLimit: 1600, // MapLibre весит около 1 МБ, это нормально
    },
  };
});
