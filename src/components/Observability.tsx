import { useEffect, useState } from "react";
import { Activity, ArrowLeft, Radio, RefreshCw } from "lucide-react";
import "./observability.css";

interface Snapshot {
  server_time: number; uptime_seconds: number; requests_per_minute: number; failed_requests: number; error_rate: number;
  average_ms: number | null; p95_ms: number | null; active_devices: number; in_flight: number;
  total_requests: number; total_failed: number; retention_limited: boolean;
  history: { at: number; requests: number; errors: number }[];
  routes: { route: string; requests: number; errors: number; average_ms: number }[];
  recent_requests: { at: number; method: string; path: string; status: number; duration_ms: number }[];
  recent_events: { at: number; action: string }[]; action_counts: Record<string, number>;
}
const time = (at: number) => new Date(at * 1000).toLocaleTimeString();
const ms = (n: number | null | undefined) => n == null ? "—" : `${n.toFixed(2)} ms`;
const label = (s: string) => s.replaceAll("_", " ");

export default function Observability() {
  useEffect(() => { document.title = "Paper2Lab · Live observability"; }, []);
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState(false);
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (paused) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController;
    const poll = async () => {
      controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      try {
        const response = await fetch("/api/v1/observability/snapshot", { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("unavailable");
        const snapshot = await response.json() as Snapshot;
        if (!Array.isArray(snapshot.history)) throw new Error("invalid response");
        if (!stopped) { setData(snapshot); setError(false); }
      } catch { if (!stopped) setError(true); }
      finally { clearTimeout(timeout); if (!stopped) timer = setTimeout(poll, 2000); }
    };
    void poll();
    return () => { stopped = true; clearTimeout(timer); controller?.abort(); };
  }, [paused]);
  const top = Math.max(1, ...(data?.history.map(b => b.requests) ?? []));
  const metrics = [
    ["Request traffic", data?.requests_per_minute, "requests · rolling 60 seconds"],
    ["Failed requests", data?.failed_requests, "HTTP 4xx + 5xx · last 60 seconds"],
    ["Error rate", data ? `${data.error_rate.toFixed(2)}%` : undefined, "failed / completed requests"],
    ["Average latency", data ? ms(data.average_ms) : undefined, "server response · last 60 seconds"],
    ["P95 latency", data ? ms(data.p95_ms) : undefined, "95th percentile · last 60 seconds"],
    ["Active devices", data?.active_devices, "unique browsers active in 60 seconds"],
  ];
  return <main className="observability"><div className="obs-wrap">
    <header className="obs-header"><div><a className="obs-back" href="/"><ArrowLeft size={16} /> Paper2Lab</a><p className="obs-eyebrow">APPLICATION OBSERVABILITY</p><h1>Inside the lab.</h1><p className="obs-muted">Live requests, real interactions, and the health of your application.</p></div><div className="obs-connection"><span className={`obs-badge ${error ? "obs-danger" : ""}`}><Radio size={16} /> {paused ? "Updates paused" : error ? "Backend unreachable" : data ? "Receiving live data" : "Connecting…"}</span><button onClick={() => setPaused(p => !p)}><RefreshCw size={15} /> {paused ? "Resume updates" : "Pause updates"}</button><p className="obs-muted">{data ? `Last received ${time(data.server_time)}` : "Waiting for the backend"} · every 2s</p></div></header>
    {error && <div role="alert" className="obs-alert">Cannot reach the monitoring API. {data ? "Values below are stale, from the last successful update." : "Start the backend to see application activity."} Retrying automatically when updates are running.</div>}
    {paused && <div className="obs-alert" role="status">Live updates are paused. The server continues collecting activity.</div>}
    <section className="obs-metrics" aria-label="Live application metrics">{metrics.map(([name, value, detail]) => <article className="obs-card" key={name}><p>{name}</p><strong>{value ?? "—"}</strong><span>{detail}</span></article>)}</section>
    <div className="obs-summary"><span><Activity size={16} /> {data ? `${data.total_requests} completed requests since server start` : "No snapshot yet"}</span><span>{data?.total_failed ?? "—"} total errors</span><span>{data?.in_flight ?? "—"} in flight</span><span>Uptime {data ? `${Math.floor(data.uptime_seconds / 60)}m ${data.uptime_seconds % 60}s` : "—"}</span></div>
    <section className="obs-panel" aria-label="Request traffic history"><div className="obs-panel-title"><div><h2>Traffic over time</h2><p>Requests per clock minute · last 15 minutes · current minute is partial</p></div><span>Blue: all requests · Coral: failed</span></div><div className="obs-chart">{data?.history.map(b => <div className="obs-column" key={b.at} title={`${time(b.at)}: ${b.requests} requests, ${b.errors} failed`}><div className="obs-bar-space"><span>{b.requests || ""}</span><div className="obs-bar" style={{ height: `${b.requests / top * 100}%` }}><div style={{ height: `${b.requests ? b.errors / b.requests * 100 : 0}%` }} /></div></div><span>{new Date(b.at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span></div>) ?? <p className="obs-empty">Waiting for real request data…</p>}</div></section>
    <div className="obs-grid"><section className="obs-panel"><div className="obs-panel-title"><div><h2>Application actions</h2><p>Real browser interactions · last 60 seconds</p></div></div><div className="obs-actions">{data && Object.entries(data.action_counts).map(([action, count]) => <div key={action}><span>{label(action)}</span><strong>{count}</strong></div>)}{!data || !Object.keys(data.action_counts).length ? <p className="obs-empty">Interact with a lab to see activity here.</p> : null}</div><div className="obs-event-list">{data?.recent_events.slice(0, 12).map((e, i) => <div key={`${e.at}-${i}`}><time>{time(e.at)}</time><span>{label(e.action)}</span></div>)}</div></section>
    <section className="obs-panel"><div className="obs-panel-title"><div><h2>Endpoint performance</h2><p>Completed HTTP requests · rolling 60 seconds</p></div></div><div className="obs-table-scroll"><table><thead><tr><th>Endpoint</th><th>Requests</th><th>Errors</th><th>Avg</th></tr></thead><tbody>{data?.routes.map(r => <tr key={r.route}><td><code>{r.route}</code></td><td>{r.requests}</td><td className={r.errors ? "obs-error-text" : ""}>{r.errors}</td><td>{ms(r.average_ms)}</td></tr>)}</tbody></table>{!data?.routes.length && <p className="obs-empty">No completed requests in this window.</p>}</div></section></div>
    <section className="obs-panel"><div className="obs-panel-title"><div><h2>Request stream</h2><p>Latest 50 requests · newest first · errors appear alongside successful calls</p></div></div><div className="obs-table-scroll obs-request-stream"><table><thead><tr><th>Time</th><th>Method</th><th>Endpoint</th><th>Status</th><th>Latency</th></tr></thead><tbody>{data?.recent_requests.map((r, i) => <tr key={`${r.at}-${i}`}><td>{time(r.at)}</td><td>{r.method}</td><td><code>{r.path}</code></td><td><span className={`obs-status ${r.status >= 400 ? "obs-danger" : ""}`}>{r.status}</span></td><td>{ms(r.duration_ms)}</td></tr>)}</tbody></table>{!data?.recent_requests.length && <p className="obs-empty">No application requests recorded yet. Open Paper2Lab in another tab.</p>}</div></section>
    <footer className="obs-footnote"><p>Measured by the Paper2Lab backend. Traffic includes real activity-collection requests for browser-only actions. Dashboard polling is excluded from all metrics and device activity. Latency measures HTTP response time, including activity collection; it does not measure browser rendering or simulation duration.</p><p>A device is an anonymous browser installation seen making a request or interaction in the last 60 seconds; this is not a signed-in user count. Idle devices expire without a heartbeat. Events and request details are held in memory for up to 15 minutes (100,000 requests / 10,000 events); counters reset when the backend restarts. Run one backend worker for judging.</p>{data?.retention_limited && <p className="obs-error-text">The request buffer is full. Window metrics may be truncated under this load.</p>}</footer>
  </div></main>;
}
