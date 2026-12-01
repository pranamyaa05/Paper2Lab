import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";
import { createHash } from "node:crypto";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";

/** The FastAPI backend (backend/). In development Vite forwards /api to it. */
const API = process.env.PAPER2LAB_API ?? process.env.PAPER2LAB_API_TARGET ?? "http://127.0.0.1:8000";

function referenceOfflineShell() {
  return {
    name: "paper2lab-reference-offline-shell",
    apply: "build" as const,
    closeBundle() {
      const files = readdirSync("dist/assets").filter(file => /\.(js|css|woff2?)$/.test(file)).map(file => "/assets/" + file);
      const catalog = ["/core/catalog.json", "/models/manifest.json", "/scientific/catalog.json",
        "/scientific/experiment-templates.json", "/scientific/mechanics.json"];
      const fingerprint = createHash("sha256").update(files.join(","));
      for (const file of catalog) fingerprint.update(readFileSync("dist" + file));
      const version = fingerprint.digest("hex").slice(0, 16);
      const assets = ["/reference/index.html", ...catalog, ...files];
      const worker = readFileSync("public/service-worker.js", "utf8")
        .replace("__SHELL_VERSION__", version)
        .replace(/\/\*__APP_ASSETS__\*\/[\s\S]*?;/, JSON.stringify(assets) + ";")
        .replace("caches.match('/index.html')", "caches.match('/reference/index.html')");
      writeFileSync("dist/service-worker.js", worker);
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), referenceOfflineShell()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: { rolldownOptions: { input: { studio: "index.html", reference: "reference/index.html" } } },
  server: { watch: { ignored: ["**/.local/**", "**/test-results/**", "**/playwright-report/**", "**/assets/blender/**", "**/docs/**"] },
    proxy: { "/api": { target: API, changeOrigin: true } } },
  preview: { proxy: { "/api": { target: API, changeOrigin: true } } },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
