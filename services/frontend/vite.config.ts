import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// В docker compose API проксируется nginx'ом; в dev-режиме — на localhost:8000
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": process.env.API_ORIGIN ?? "http://localhost:8000",
    },
  },
});
