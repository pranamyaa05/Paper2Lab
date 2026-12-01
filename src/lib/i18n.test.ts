import { afterEach, describe, expect, it, vi } from "vitest";
import { ensureTranslated, setUiLanguage, translateNow } from "./i18n";

function mockServer(translate: (texts: string[]) => string[]) {
  const calls: string[][] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes("/status")) return new Response(JSON.stringify({ gemini: true, elevenlabs: false }));
      const body = JSON.parse(String(init?.body)) as { texts: string[] };
      calls.push(body.texts);
      return new Response(JSON.stringify({ texts: translate(body.texts) }));
    }),
  );
  return calls;
}

afterEach(() => {
  setUiLanguage("en-IN");
  vi.unstubAllGlobals();
});

describe("interface translation", () => {
  it("shows English first, then the translation, and shares one translation across different numbers", async () => {
    const calls = mockServer((texts) => texts.map((t) => `KN(${t})`));
    setUiLanguage("kn-IN");
    expect(translateNow("Spins up to about 405 rpm")).toBe("Spins up to about 405 rpm");
    await ensureTranslated(["Spins up to about 405 rpm"], "kn-IN");
    expect(calls).toEqual([["Spins up to about {0} rpm"]]);
    expect(translateNow("Spins up to about 405 rpm")).toBe("KN(Spins up to about 405 rpm)".replace("405", "405"));
    expect(translateNow("Spins up to about 320 rpm")).toContain("320");
    await ensureTranslated(["Spins up to about 320 rpm"], "kn-IN");
    expect(calls).toHaveLength(1); // the second number needed no new request
  });

  it("drops a translation that lost a number placeholder", async () => {
    mockServer((texts) => texts.map(() => "ಅನುವಾದ"));
    setUiLanguage("ta-IN");
    await ensureTranslated(["Goal: more than 600 rpm"], "ta-IN");
    expect(translateNow("Goal: more than 600 rpm")).toBe("Goal: more than 600 rpm");
  });

  it("leaves English and non-latin text alone", () => {
    setUiLanguage("en-IN");
    expect(translateNow("Guided tour")).toBe("Guided tour");
    setUiLanguage("hi-IN");
    expect(translateNow("घिरनी")).toBe("घिरनी");
  });
});
