import { setLite, useLite } from "@/lib/perf";
import { ImageUp } from "lucide-react";
import { LinkButton } from "@/components/ui/Button";
import { useT, useUiLanguage } from "@/lib/i18n";

export function Header() {
  const tr = useT();
  return (
    <header className="pointer-events-none fixed inset-x-0 top-0 z-40 flex justify-center px-3 pt-3 md:pt-4">
      <nav aria-label="Main" className="glass-panel pointer-events-auto flex items-center gap-1 rounded-full py-1.5 pl-5 pr-1.5 text-[15px] font-bold text-ink">
        <a href="#top" className="mr-2 flex items-center gap-1.5 font-display text-lg font-extrabold">
          <img src="/logo.svg" alt="" width="28" height="28" className="size-7" />
          <span className="text-gradient-title">Paper2Lab</span>
        </a>
        <a href="#labs" className="hidden min-h-10 items-center rounded-full px-3.5 hover:bg-white/60 sm:flex">{tr("Labs")}</a>
        <a href="#story" className="hidden min-h-10 items-center rounded-full px-3.5 hover:bg-white/60 md:flex">{tr("How it works")}</a>
        <a href="/observability" target="_blank" rel="noreferrer" className="flex min-h-10 items-center rounded-full px-3 text-sm hover:bg-white/60">Monitor</a>
        <LinkButton href="#upload" variant="glassBlush" size="sm" className="min-h-10 px-4 text-sm">
          <ImageUp /> {tr("Upload")}
        </LinkButton>
      </nav>
    </header>
  );
}

export function Footer() {
  const tr = useT();
  const english = useUiLanguage().startsWith("en");
  const lite = useLite();
  return (
    <footer className="px-4 pb-16 pt-6 md:px-8">
      <div className="mx-auto max-w-7xl text-center">
        <p className="font-display text-3xl font-extrabold text-ink md:text-5xl">
          {english ? (
            <>
              Don't just read science. <span className="text-gradient-title">See it. Try it. Understand it.</span>
            </>
          ) : (
            tr("Don't just read science. See it. Try it. Understand it.")
          )}
        </p>
        <p className="mx-auto mt-4 max-w-2xl text-base text-ink/60">{tr("Paper2Lab is a free virtual science lab for every student, whatever their school, language or access to a real laboratory.")}</p>
        <button type="button" aria-pressed={lite} onClick={() => setLite(!lite)} className="mt-5 min-h-11 rounded-full bg-white/70 px-4 text-sm font-bold text-ink/70 hover:bg-white">
          {lite ? tr("Lighter mode: on (tap for full 3D)") : tr("Lighter mode: off (tap for a faster page)")}
        </button>
      </div>
    </footer>
  );
}
