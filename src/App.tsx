import { useState } from "react";
import { useT } from "@/lib/i18n";
import { Footer, Header } from "@/components/sections/Chrome";
import { Hero } from "@/components/sections/Hero";
import { LabPicker } from "@/components/sections/LabPicker";
import { OpenRepositorySection } from "@/components/sections/OpenRepositorySection";
import { UnderTheHood } from "@/components/sections/UnderTheHood";
import { StorySection } from "@/components/story/StorySection";
import { Studio, type StudioRequest } from "@/components/studio/Studio";

/**
 * Page order is built around what a student came to do:
 * upload (hero) → their lab opens right below → explore ready-made labs → see how it works → details.
 */
export default function App() {
  const [request, setRequest] = useState<StudioRequest | null>(null);
  const tr = useT();
  return (
    <>
      <a href="#upload" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-white focus:px-4 focus:py-2">
        {tr("Skip to upload")}
      </a>
      <Header />
      <main>
        <Hero onImage={(img) => setRequest({ kind: "image", ...img, nonce: Date.now() })} onSample={(sampleId) => setRequest({ kind: "sample", sampleId, nonce: Date.now() })} />
        <Studio request={request} onClose={() => setRequest(null)} />
        <LabPicker onPick={(sampleId) => setRequest({ kind: "sample", sampleId, nonce: Date.now() })} />
        <OpenRepositorySection onOpenLab={(req) => setRequest(req)} />
        <StorySection />
        <UnderTheHood />
      </main>
      <Footer />
    </>
  );
}
