"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

export type SourceRef = {
  documentId: string;
  title: string;
  page: number;
  charStart?: number | null;
  charEnd?: number | null;
  quote?: string | null;
  label?: string;
};

type Page = { page_no: number; char_offset: number; text: string };

/** Shows the exact page a citation or extracted value came from, with the source passage highlighted. */
export default function SourceViewer({ slug, source, onClose }: { slug: string; source: SourceRef; onClose: () => void }) {
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState<string | null>(null);
  const markRef = useRef<HTMLElement>(null);

  useEffect(() => {
    setPage(null);
    setError(null);
    api
      .get<{ page: Page }>(`/w/${slug}/documents/${source.documentId}/pages/${source.page}`)
      .then((r) => setPage(r.page))
      .catch((e) => setError(e.message));
  }, [slug, source.documentId, source.page]);

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [page, source.charStart]);

  let before = "", hit = "", after = "";
  if (page) {
    const t = page.text;
    let s = source.charStart != null ? source.charStart - page.char_offset : -1;
    let e = source.charEnd != null ? source.charEnd - page.char_offset : -1;
    if ((s < 0 || s >= t.length) && source.quote) {
      const i = t.toLowerCase().indexOf(source.quote.slice(0, 60).toLowerCase());
      if (i >= 0) [s, e] = [i, i + source.quote.length];
    }
    if (s >= 0 && s < t.length) {
      e = Math.min(Math.max(e, s + 1), t.length);
      [before, hit, after] = [t.slice(0, s), t.slice(s, e), t.slice(e)];
    } else before = t;
  }

  return (
    <aside className="flex h-full flex-col rounded-2xl border border-line bg-surface">
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          {source.label && <div className="text-xs font-semibold uppercase tracking-wide text-clay">{source.label}</div>}
          <div className="font-medium text-ink">{source.title}</div>
          <div className="text-xs text-muted">Page {source.page}</div>
        </div>
        <button onClick={onClose} className="rounded-md px-2 py-1 text-sm text-muted hover:bg-soft" aria-label="Close source">
          ✕
        </button>
      </div>
      <div className="flex-1 overflow-y-auto whitespace-pre-wrap px-4 py-3 text-[13px] leading-relaxed text-body">
        {error && <p className="text-red-700">{error}</p>}
        {!page && !error && <p className="text-muted">Loading page…</p>}
        {page && (
          <>
            {before}
            {hit && (
              <mark ref={markRef} className="src">
                {hit}
              </mark>
            )}
            {after}
          </>
        )}
      </div>
    </aside>
  );
}
