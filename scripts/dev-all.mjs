// Starts the FastAPI backend (port 8000) and the Vite frontend (port 5173) together.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const backendDir = path.join(root, "backend");
const venvUvicorn = path.join(
  backendDir,
  ".venv",
  process.platform === "win32" ? "Scripts" : "bin",
  process.platform === "win32" ? "uvicorn.exe" : "uvicorn",
);
const viteBin = path.join(root, "node_modules", "vite", "bin", "vite.js");

const backendProc = fs.existsSync(venvUvicorn)
  ? spawn(venvUvicorn, ["app.main:app", "--reload", "--port", "8000"], { cwd: backendDir, stdio: "inherit" })
  : spawn(
      process.platform === "win32" ? "python" : "python3",
      ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
      { cwd: backendDir, stdio: "inherit" },
    );

const frontendProc = fs.existsSync(viteBin)
  ? spawn(process.execPath, [viteBin], { cwd: root, stdio: "inherit" })
  : spawn("npx", ["vite"], { cwd: root, stdio: "inherit", shell: process.platform === "win32" });

const procs = [backendProc, frontendProc];
const stop = () => procs.forEach((p) => p.kill());
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
