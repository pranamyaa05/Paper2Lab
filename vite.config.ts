import { configDefaults, defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

/** The FastAPI backend (backend/). In development Vite forwards /api to it. */
const API = process.env.PAPER2LAB_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    allowedHosts: [".trycloudflare.com", ".ngrok-free.dev", ".ngrok-free.app", ".ngrok.app", ".ngrok.dev"],
    proxy: { "/api": { target: API, changeOrigin: true } },
    watch: { ignored: ["**/.local/**", "**/.cache/**", "**/.venv/**"] },
  },
  preview: { allowedHosts: [".trycloudflare.com", ".ngrok-free.dev", ".ngrok-free.app", ".ngrok.app", ".ngrok.dev"], proxy: { "/api": { target: API, changeOrigin: true } } },
  test: { environment: "node", exclude: [...configDefaults.exclude, ".local/**"] },
});
