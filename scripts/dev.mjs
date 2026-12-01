import { spawn } from 'node:child_process';
import { existsSync, readFileSync, watch } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:net';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const contract = JSON.parse(readFileSync(resolve(root, 'shared/backend-contract.json'), 'utf8'));
const windows = process.platform === 'win32';
process.env.PYTHONUTF8 ??= '1';
const python = resolve(root, windows ? '.venv/Scripts/python.exe' : '.venv/bin/python');
if (!existsSync(python)) { console.error('Create .venv and install backend/requirements.txt first. See README.md.'); process.exit(1); }
// Never quietly attach a new frontend to an older server already on port 8000.
async function requireFreePort(port) {
  await new Promise((resolvePort, reject) => {
    const server = createServer();
    server.once('error', () => reject(new Error(`Port ${port} is already in use. Stop the existing Paper2Lab process before running npm run lab. No existing process was terminated.`)));
    server.listen(port, '127.0.0.1', () => server.close(resolvePort));
  });
}
try { await requireFreePort(8000); await requireFreePort(5173); }
catch (error) { console.error(error.message); process.exit(1); }
const children = [];
const expectedExits = new WeakSet();
let stopping = false;
let watcher, reloadTimer;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  watcher?.close();
  clearTimeout(reloadTimer);
  for (const child of children) {
    if (windows && child.pid && child.exitCode === null) {
      // Windows venv launchers can have a Python child; terminate our own tree.
      spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
    } else child.kill();
  }
  setTimeout(() => process.exit(code), 1000);
}
function start(command, args, env = process.env) {
  const child = spawn(command, args, { cwd: root, env, stdio: 'inherit', windowsHide: true });
  children.push(child);
  child.on('error', err => { console.error(err.message); stop(1); });
  child.on('exit', (code, signal) => {
    if (!stopping && !expectedExits.has(child)) { console.error(`${command} exited (${signal || code}); stopping the development stack.`); stop(code || 1); }
  });
  return child;
}
process.on('SIGINT', () => stop()); process.on('SIGTERM', () => stop());
const backendArgs = ['-m', 'uvicorn', 'backend.web:app', '--host', '127.0.0.1', '--port', '8000'];
let backend = start(python, backendArgs);
async function waitForBackend() {
  const deadline = Date.now() + 30000;
  while (!stopping && Date.now() < deadline) {
    try {
      const response = await fetch('http://127.0.0.1:8000/api/health', { signal: AbortSignal.timeout(1000) });
      const health = await response.json();
      if (response.ok && health.status === 'ok' && health.schemaVersion === contract.schemaVersion && health.modelVersion === contract.modelVersion) return true;
    } catch { /* Wait for this launcher's worker to start. */ }
    await new Promise(resolveWait => setTimeout(resolveWait, 200));
  }
  return false;
}
async function terminateBackend(child) {
  expectedExits.add(child);
  if (child.exitCode !== null) return;
  const exited = new Promise(resolveExit => child.once('exit', resolveExit));
  if (windows) {
    // Uvicorn 0.32's Windows reloader broadcasts CTRL_C_EVENT to the console.
    // Restart only our backend tree; never broadcast into npm/Vite/the launcher.
    await new Promise((resolveKill, reject) => {
      const killer = spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
      killer.once('error', reject);
      killer.once('exit', code => code === 0 ? resolveKill() : reject(new Error('Could not stop the backend worker for reload.')));
    });
  } else child.kill('SIGTERM');
  await exited;
}
let reloading = false, reloadAgain = false;
async function reloadBackend() {
  if (stopping) return;
  if (reloading) { reloadAgain = true; return; }
  reloading = true;
  try {
    do {
      reloadAgain = false;
      console.log('Backend Python source changed; restarting the owned worker.');
      await terminateBackend(backend);
      if (stopping) return;
      backend = start(python, backendArgs);
      if (!await waitForBackend()) throw new Error('Reloaded backend did not become compatible within 30 seconds.');
      console.log(`Backend reloaded: schema ${contract.schemaVersion}, model ${contract.modelVersion}. Vite remains running.`);
    } while (reloadAgain && !stopping);
  } catch (error) { console.error(error.message); stop(1); }
  finally { reloading = false; }
}
const ready = await waitForBackend();
if (!stopping) {
  if (!ready) { console.error('Backend did not become compatible within 30 seconds. Vite was not started.'); stop(1); }
  else {
    console.log(`Paper2Lab ready: schema ${contract.schemaVersion}, model ${contract.modelVersion}. Backend Python reload enabled.`);
    watcher = watch(resolve(root, 'backend'), { recursive: true }, (_event, filename) => {
      if (filename?.endsWith('.py')) {
        clearTimeout(reloadTimer);
        reloadTimer = setTimeout(() => void reloadBackend(), 250);
      }
    });
    watcher.on('error', error => { console.error(error.message); stop(1); });
    start(process.execPath, [resolve(root, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', '5173', '--strictPort'], { ...process.env, PAPER2LAB_API_TARGET: 'http://127.0.0.1:8000' });
    }
}
