// Starts the FastAPI backend (port 8000) and the frontend together.
//   npm run dev:all      fast dev server, phone opens http://<your-ip>:5173 (no install/offline: that needs https)
//   npm run dev:phone    production build + Cloudflare https tunnel (new link each run): install and offline work
//   npm run dev:fixed    same, but on your fixed ngrok link (opens fine, but the install prompt is blocked by ngrok's warning page)
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import os from "node:os";
import fs from "node:fs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const backendDir = path.join(root, "backend");
// NGROK_DOMAIN (e.g. my-name.ngrok-free.dev) comes from the git-ignored .env, so the phone link never changes.
try {
  for (const line of fs.readFileSync(path.join(root, ".env"), "utf8").split("\n")) {
    const m = line.match(/^\s*NGROK_DOMAIN\s*=\s*(\S+)/);
    if (m) process.env.NGROK_DOMAIN ??= m[1].replace(/^["']|["']$/g, "");
  }
} catch {
  /* no .env */
}
// ngrok free puts a warning page in front of the manifest and service worker, which blocks installing the app,
// so the fixed ngrok link is opt-in (--ngrok). Plain --phone uses Cloudflare, where install and offline work.
const domain = process.argv.includes("--ngrok") ? process.env.NGROK_DOMAIN : undefined;
const phone = process.argv.includes("--phone") || process.argv.includes("--ngrok");
const venvUvicorn = path.join(
  backendDir,
  ".venv",
  process.platform === "win32" ? "Scripts" : "bin",
  process.platform === "win32" ? "uvicorn.exe" : "uvicorn",
);
const viteBin = path.join(root, "node_modules", "vite", "bin", "vite.js");
const procs = [
  fs.existsSync(venvUvicorn)
    ? spawn(venvUvicorn, ["app.main:app", "--reload", "--port", "8000"], { cwd: backendDir, stdio: "inherit" })
    : spawn(
        process.platform === "win32" ? "python" : "python3",
        ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
        { cwd: backendDir, stdio: "inherit" },
      ),
];
const stop = () => procs.forEach((p) => p.kill());
process.on("SIGINT", stop);
process.on("SIGTERM", stop);

if (phone) {
  const built = fs.existsSync(viteBin)
    ? spawnSync(process.execPath, [viteBin, "build"], { cwd: root, stdio: "inherit" })
    : spawnSync("npx", ["vite", "build"], { cwd: root, stdio: "inherit", shell: process.platform === "win32" });
  if (built.status !== 0) {
    stop();
    process.exit(1);
  }
  procs.push(
    fs.existsSync(viteBin)
      ? spawn(process.execPath, [viteBin, "preview", "--host", "--port", "4173"], { cwd: root, stdio: "inherit" })
      : spawn("npx", ["vite", "preview", "--host", "--port", "4173"], { cwd: root, stdio: "inherit", shell: process.platform === "win32" }),
  );
  if (domain) {
    procs.push(spawn("ngrok", ["http", `--url=${domain}`, "--traffic-policy-file", path.join(root, "scripts/ngrok-policy.yml"), "4173"], { cwd: root, stdio: "inherit" }));
    console.log(`\n  Open this on your phone (same link every time):  https://${domain}\n`);
  } else {
    startCloudflare();
  }
} else {
  procs.push(
    fs.existsSync(viteBin)
      ? spawn(process.execPath, [viteBin, "--host"], { cwd: root, stdio: "inherit" })
      : spawn("npx", ["vite", "--host"], { cwd: root, stdio: "inherit", shell: process.platform === "win32" }),
  );
  const ip = Object.values(os.networkInterfaces()).flat().find((n) => n && n.family === "IPv4" && !n.internal)?.address;
  if (ip) console.log(`\n  On your phone (same Wi-Fi), open:  http://${ip}:5173\n`);
}

function startCloudflare() {
  const tunnel = spawn(process.platform === "win32" ? "npx.cmd" : "npx", ["--yes", "cloudflared", "tunnel", "--url", "http://localhost:4173"], { cwd: root, stdio: ["ignore", "pipe", "pipe"], shell: process.platform === "win32" });
  procs.push(tunnel);
  let shown = false;
  const scan = (buf) => {
    const m = !shown && String(buf).match(/https:\/\/[a-z0-9-]+\.trycloudflare\.com/);
    if (m) {
      shown = true;
      console.log(`\n  Open this on your phone (https, installable):  ${m[0]}\n`);
    }
  };
  tunnel.stdout.on("data", scan);
  tunnel.stderr.on("data", scan);
}
