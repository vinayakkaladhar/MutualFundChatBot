import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/static/",
  build: {
    outDir: "../src/mf_faq/static",
    emptyOutDir: true,
    // The server only allows fonts loaded from its own files, not ones embedded in the CSS.
    assetsInlineLimit: 0,
  },
  server: {
    proxy: { "/api": process.env.API_URL ?? "http://127.0.0.1:8000" },
  },
});
