"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";

/** Shown in read-only sample workspaces: open a private copy (with samples) or an empty sandbox. */
export default function SandboxButtons({ template, page = "documents", compact = false }: { template: string; page?: string; compact?: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function open(withSamples: boolean) {
    setBusy(withSamples ? "copy" : "empty");
    setError(null);
    try {
      const r = await api.post<{ slug: string }>("/sandbox", { template, with_samples: withSamples });
      router.push(`/w/${r.slug}/${page}`);
    } catch (e: any) {
      setError(e.message);
      setBusy(null);
    }
  }

  return (
    <div className={`flex flex-wrap items-center gap-2 ${compact ? "" : "rounded-2xl border border-line bg-surface p-4"}`}>
      {!compact && (
        <div className="mr-auto text-sm">
          This sample workspace is read-only. Try it hands-on in your own private copy. Only you will see it.
        </div>
      )}
      <button onClick={() => open(true)} disabled={busy !== null} className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
        {busy === "copy" ? "Copying samples…" : "Try it in my own copy →"}
      </button>
      <button onClick={() => open(false)} disabled={busy !== null} className="rounded-xl border border-line bg-surface px-4 py-2 text-sm font-semibold text-ink hover:border-clay disabled:opacity-50">
        {busy === "empty" ? "Opening…" : "Upload my own documents"}
      </button>
      {error && <span className="text-sm text-red-700">{error}</span>}
    </div>
  );
}
