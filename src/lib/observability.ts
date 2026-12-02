/** Only real interactions emit events. Monitoring reads never count as application activity. */
export type Activity = "page_open" | "sample_open" | "image_upload" | "parameter_change" | "simulation_action" | "part_select" | "tutor_question" | "lab_close" | "template_select";

export function trackActivity(action: Activity) {
  void fetch("/api/v1/observability/activity", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }), keepalive: true,
    signal: AbortSignal.timeout(5000),
  }).catch(() => { /* Monitoring must never interrupt a student's experiment. */ });
}

export function initObservability() {
  let device: string;
  try {
    device = localStorage.getItem("paper2lab-device") || crypto.randomUUID();
    localStorage.setItem("paper2lab-device", device);
  } catch { device = crypto.randomUUID(); }
  const original = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input), location.href);
    if (url.origin === location.origin && url.pathname.startsWith("/api/") && url.pathname !== "/api/v1/observability/snapshot") {
      const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
      headers.set("X-Paper2Lab-Device", device);
      return original(input, { ...init, headers });
    }
    return original(input, init);
  };
  if (location.pathname !== "/observability") trackActivity("page_open");
}
