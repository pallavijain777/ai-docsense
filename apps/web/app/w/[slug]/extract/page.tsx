"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import SandboxButtons from "@/components/SandboxButtons";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api, type ExtractedValue, type FieldDef } from "@/lib/api";

type Row = { document_id: string; title: string; pages: number; values: Record<string, ExtractedValue>; failed_checks?: string[] };

const STATUS: Record<string, { dot: string; label: string }> = {
  auto_accepted: { dot: "bg-ok", label: "Accepted" },
  approved: { dot: "bg-ok", label: "Approved" },
  corrected: { dot: "bg-ok", label: "Corrected" },
  needs_review: { dot: "bg-warn", label: "Needs review" },
  not_found: { dot: "bg-line", label: "Not in document" },
  rejected: { dot: "bg-red-600", label: "Rejected" },
};

function show(v: unknown): string {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (v == null) return "";
  return String(v);
}

export default function ExtractPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace } = useWorkspace();
  const [data, setData] = useState<{ fields: FieldDef[]; rows: Row[] } | null>(null);
  const [source, setSource] = useState<SourceRef | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.get<{ fields: FieldDef[]; rows: Row[] }>(`/w/${slug}/extractions/table`).then(setData).catch((e) => setError(e.message));
  }, [slug]);
  useEffect(load, [load]);

  async function extract(docId: string) {
    setRunning(docId);
    setError(null);
    try {
      await api.post(`/w/${slug}/documents/${docId}/extract`);
      load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setRunning(null);
    }
  }

  if (!data) return <p className="text-muted">{error ?? "Loading…"}</p>;
  if (data.fields.length === 0) {
    return (
      <div className="card max-w-xl p-8 text-center">
        <p className="font-semibold text-ink">No fields defined yet</p>
        <p className="mt-1 text-sm text-muted">Tell AI DocSense what to pull out of these documents: add fields yourself, or let Claude suggest them from a sample document.</p>
        <Link href={`/w/${slug}/fields`} className="btn-primary mt-5 inline-block rounded-lg px-4 py-2 text-sm font-semibold text-white">Set up fields</Link>
      </div>
    );
  }
  const extracted = data.rows.filter((r) => Object.keys(r.values).length > 0);
  const reviewCount = data.rows.reduce(
    (n, r) => n + Object.values(r.values).filter((v) => v.status === "needs_review").length, 0);

  return (
    <div className={`grid gap-5 ${source ? "xl:grid-cols-[1fr_400px]" : ""}`}>
      <section className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center gap-4 text-sm">
          <span>
            <b className="text-ink">{extracted.length}</b> of {data.rows.length} documents extracted
          </span>
          <span>
            <b className="text-ink">{reviewCount}</b> values need review
          </span>
          <span className="flex items-center gap-3 text-xs text-muted">
            {["auto_accepted", "needs_review", "not_found"].map((k) => (
              <span key={k} className="flex items-center gap-1">
                <i className={`inline-block h-2 w-2 rounded-full ${STATUS[k].dot}`} /> {STATUS[k].label}
              </span>
            ))}
          </span>
          {extracted.length > 0 && (
            <a href={`/api/v1/w/${slug}/extractions/export.csv`} className="ml-auto rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-ink hover:border-clay">
              Export CSV ↓
            </a>
          )}
        </div>
        {!workspace.can_edit && workspace.is_public_demo && (
          <div className="mb-3"><SandboxButtons template={slug} page="extract" /></div>
        )}
        {error && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="min-w-full text-left text-[13px]">
            <thead className="bg-soft text-xs text-ink">
              <tr>
                <th className="sticky left-0 z-10 min-w-56 bg-soft px-3 py-2.5 font-semibold">Document</th>
                {data.fields.map((f) => (
                  <th key={f.key} className="min-w-40 px-3 py-2.5 font-semibold">{f.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => {
                const has = Object.keys(r.values).length > 0;
                return (
                  <tr key={r.document_id} className="border-t border-line align-top">
                    <td className="sticky left-0 z-10 bg-surface px-3 py-2.5 font-medium text-ink">
                      {r.title}
                      {r.failed_checks?.map((c) => (
                        <span key={c} className="mt-1 block w-fit rounded bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">✕ {c}</span>
                      ))}
                      {!has && workspace.can_edit && (
                        <button
                          onClick={() => extract(r.document_id)}
                          disabled={running !== null}
                          className="mt-1 block text-xs font-semibold text-clay disabled:opacity-50"
                        >
                          {running === r.document_id ? "Extracting…" : "Extract fields →"}
                        </button>
                      )}
                    </td>
                    {data.fields.map((f) => {
                      const v = r.values[f.key];
                      if (!v) return <td key={f.key} className="px-3 py-2.5 text-muted">{has ? "" : "–"}</td>;
                      const st = STATUS[v.status] ?? STATUS.not_found;
                      const clickable = v.status !== "not_found" && v.page;
                      return (
                        <td key={f.key} className="px-3 py-2.5">
                          <button
                            disabled={!clickable}
                            onClick={() =>
                              setSource({
                                documentId: r.document_id, title: r.title, page: v.page!, charStart: v.char_start,
                                charEnd: v.char_end, quote: v.quote, label: f.label,
                              })
                            }
                            className={`flex w-full items-start gap-2 text-left ${clickable ? "hover:text-clay" : "cursor-default"}`}
                            title={`${st.label}${v.confidence ? ` · confidence ${Math.round(v.confidence * 100)}%` : ""}`}
                          >
                            <i className={`mt-1.5 inline-block h-2 w-2 shrink-0 rounded-full ${st.dot}`} />
                            <span className={`line-clamp-3 ${v.status === "not_found" ? "text-muted" : "text-ink"}`}>
                              {v.status === "not_found" ? "Not stated" : show(v.value)}
                            </span>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {!workspace.can_edit && extracted.length === 0 && (
          <p className="mt-3 text-sm text-muted">Extractions for the sample documents are being prepared.</p>
        )}
      </section>
      {source && (
        <div className="h-[70vh] xl:sticky xl:top-20">
          <SourceViewer slug={slug} source={source} onClose={() => setSource(null)} />
        </div>
      )}
    </div>
  );
}
