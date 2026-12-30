import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Сборка фронтенда в dist/; в dev-режиме запросы /api проксируются на бэкенд.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist" },
  server: {
    proxy: {
      "/api": "http://localhost:8087",
    },
  },
});
