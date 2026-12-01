/** Small helpers over Cache Storage so voice clips and analysed diagrams survive a reload (instant second open). */
const FAKE = "https://p2l.local/";

async function open(name: string) {
  if (typeof caches === "undefined") return null;
  try {
    return await caches.open(name);
  } catch {
    return null;
  }
}

/** Plain hash for pages opened over http (crypto.subtle only exists on https or localhost). */
function fallbackHash(text: string): string {
  let a = 0xdeadbeef;
  let b = 0x41c6ce57;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761);
    b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return ((b >>> 0).toString(16).padStart(8, "0") + (a >>> 0).toString(16).padStart(8, "0")) + text.length.toString(16);
}

export async function sha(text: string): Promise<string> {
  if (!globalThis.crypto?.subtle) return fallbackHash(text);
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 40);
}

export async function cacheGet(name: string, key: string): Promise<Response | null> {
  const c = await open(name);
  return (await c?.match(FAKE + encodeURIComponent(key))) ?? null;
}

export async function cachePut(name: string, key: string, body: Blob | string, type: string) {
  const c = await open(name);
  if (!c) return;
  try {
    await c.put(FAKE + encodeURIComponent(key), new Response(body, { headers: { "content-type": type } }));
  } catch {
    /* storage full: ignore */
  }
}
