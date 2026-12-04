"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { api, fmtUsd } from "@/lib/api";

type Doc = { id: string; title: string; extracted: boolean };
type Cell = { value: unknown; status: string; page: number | null; quote: string | null; char_start: number | null; char_end: number | null; flags: string[] };
type Result = {
  documents: { id: string; title: string }[];
  fields: { key: string; label: string; type: string }[];
  cells: Record<string, Record<string, Cell>>;
  flag_count: number;
};

const FLAG_TEXT: Record<string, string> = {
  missing: "Not stated here",
  differs: "Differs",
  minority: "Differs from most",
  outlier: "Unusual amount",
};
const show = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : v == null || v === "" ? "–" : typeof v === "number" ? v.toLocaleString(undefined, { minimumFractionDigits: 2 }) : String(v));

export default function ComparePage() {
  const { slug } = useParams<{ slug: string }>();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const [summary, setSummary] = useState<{ text: string; cost: number; model: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<SourceRef | null>(null);

  useEffect(() => {
    api.get<{ documents: Doc[] }>(`/w/${slug}/documents`).then((r) => setDocs(r.documents.filter((d) => d.extracted)));
  }, [slug]);

  useEffect(() => {
    setSummary(null);
    if (picked.length < 2) return setResult(null);
    api.get<Result>(`/w/${slug}/compare?ids=${picked.join(",")}`).then(setResult).catch((e) => setError(e.message));
  }, [slug, picked]);

  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length >= 6 ? p : [...p, id]));

  async function explain() {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ summary: string; cost_usd: number; model: string }>(`/w/${slug}/compare/explain`, { ids: picked });
      setSummary({ text: r.summary, cost: r.cost_usd, model: r.model });
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`grid gap-5 ${source ? "xl:grid-cols-[1fr_400px]" : ""}`}>
      <div className="min-w-0 space-y-4">
        <section className="rounded-2xl border border-line bg-surface p-4">
          <div className="mb-2 text-sm text-ink">Pick 2 to 6 documents to compare ({picked.length} selected)</div>
          {docs.length === 0 && <p className="text-sm text-muted">No extracted documents yet. Run extraction first.</p>}
          <div className="flex max-h-48 flex-wrap gap-2 overflow-y-auto">
            {docs.map((d) => (
              <button key={d.id} onClick={() => toggle(d.id)}
                className={`rounded-full border px-3 py-1 text-left text-xs ${picked.includes(d.id) ? "border-clay bg-clay/10 text-clay-dark" : "border-line bg-paper hover:border-clay"}`}>
                {d.title}
              </button>
            ))}
          </div>
        </section>
        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        {result && (
          <>
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span><b className="text-ink">{result.flag_count}</b> values flagged</span>
              <button onClick={explain} disabled={busy} className="btn-primary rounded-xl px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50">
                {busy ? "Explaining…" : "Explain the differences"}
              </button>
            </div>
            {summary && (
              <div className="whitespace-pre-wrap rounded-2xl border border-line bg-surface p-4 text-sm text-ink">
                {summary.text}
                <div className="mt-2 text-[11px] text-muted">{summary.model} · {fmtUsd(summary.cost)}</div>
              </div>
            )}
            <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
              <table className="min-w-full text-left text-[13px]">
                <thead className="bg-soft text-xs text-ink">
                  <tr>
                    <th className="sticky left-0 bg-soft px-3 py-2.5 font-semibold">Field</th>
                    {result.documents.map((d) => <th key={d.id} className="min-w-44 px-3 py-2.5 font-semibold">{d.title}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {result.fields.map((f) => (
                    <tr key={f.key} className="border-t border-line align-top">
                      <td className="sticky left-0 bg-surface px-3 py-2.5 font-medium text-ink">{f.label}</td>
                      {result.documents.map((d) => {
                        const c = result.cells[f.key]?.[d.id];
                        const flagged = c && c.flags.length > 0;
                        return (
                          <td key={d.id} className={`px-3 py-2.5 ${flagged ? "bg-warn/10" : ""}`}>
                            {c ? (
                              <button disabled={!c.page}
                                onClick={() => c.page && setSource({ documentId: d.id, title: d.title, page: c.page, charStart: c.char_start, charEnd: c.char_end, quote: c.quote, label: f.label })}
                                className="text-left hover:text-clay">
                                <span className={c.value == null ? "text-muted" : "text-ink"}>{show(c.value)}</span>
                                {c.flags.map((fl) => (
                                  <span key={fl} className="ml-1 rounded bg-warn/20 px-1.5 py-0.5 text-[10px] font-semibold text-warn">{FLAG_TEXT[fl] ?? fl}</span>
                                ))}
                              </button>
                            ) : <span className="text-muted">–</span>}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
      {source && (
        <div className="h-[70vh] xl:sticky xl:top-20">
          <SourceViewer slug={slug} source={source} onClose={() => setSource(null)} />
        </div>
      )}
    </div>
  );
}
