import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";
import { initPerf } from "./lib/perf";
import { registerOffline } from "./lib/offline";
import { initObservability } from "./lib/observability";

initPerf();
initObservability();
registerOffline();

const Observability = lazy(() => import("./components/Observability"));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {location.pathname === "/observability" ? <Suspense fallback={<p role="status">Loading observability dashboard…</p>}><Observability /></Suspense> : <App />}
  </StrictMode>,
);
