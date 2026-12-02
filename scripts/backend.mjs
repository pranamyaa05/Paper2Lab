// Run the upstream Gemini backend on Windows, macOS, or Linux.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const localPython = path.join(root, "backend", ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.PAPER2LAB_PYTHON || (existsSync(localPython) ? localPython : process.platform === "win32" ? "python" : "python3");
const args = process.argv[2] === "test" ? ["-m", "pytest", "-q", ...process.argv.slice(3)] : ["-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"];
const child = spawn(python, args, { cwd: path.join(root, "backend"), stdio: "inherit" });
child.on("error", e => { console.error(`Cannot launch Python: ${e.message}. Set PAPER2LAB_PYTHON to your Python executable.`); process.exitCode = 1; });
child.on("exit", code => { process.exitCode = code ?? 1; });
process.on("SIGINT", () => child.kill("SIGINT"));
process.on("SIGTERM", () => child.kill("SIGTERM"));
