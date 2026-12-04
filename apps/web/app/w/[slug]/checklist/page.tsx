"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import SandboxButtons from "@/components/SandboxButtons";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api, fmtUsd } from "@/lib/api";

type Doc = { id: string; title: string; security_flags: number };
type Item = {
  id: string; req_ref: string | null; level: "mandatory" | "desirable" | "info"; category: string; text: string;
  quote: string | null; page: number | null; char_start: number | null; char_end: number | null; verified: boolean;
  status: "todo" | "in_progress" | "done" | "not_applicable"; owner: string | null; response_note: string | null;
};
type Deadline = { id: string; kind: string; due_at: string | null; raw: string | null; quote: string | null; page: number | null; char_start: number | null; char_end: number | null; verified: boolean };
type Step = { agent: string; detail: string; ms: number; model?: string; ok?: boolean };
type Data = {
  document: { id: string; title: string };
  items: Item[]; deadlines: Deadline[];
  run: { status: string; steps: Step[]; cost_usd: string; error: string | null; created_at: string } | null;
  security_flags: { excerpt: string; page: number; char_start: number; char_end: number }[];
  can_edit: boolean;
};

const LEVELS: { key: Item["level"]; label: string }[] = [
  { key: "mandatory", label: "Mandatory (must)" },
  { key: "desirable", label: "Desirable (should)" },
  { key: "info", label: "For information" },
];
const STATUS_LABEL: Record<Item["status"], string> = { todo: "To do", in_progress: "In progress", done: "Done", not_applicable: "N/A" };

export default function ChecklistPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace } = useWorkspace();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [docId, setDocId] = useState<string | null>(null);
  const [data, setData] = useState<Data | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<SourceRef | null>(null);

  useEffect(() => {
    api.get<{ documents: Doc[] }>(`/w/${slug}/documents`).then((r) => {
      setDocs(r.documents);
      setDocId((cur) => cur ?? r.documents[0]?.id ?? null);
    });
  }, [slug]);

  const load = useCallback(() => {
    if (!docId) return;
    api.get<Data>(`/w/${slug}/documents/${docId}/checklist`).then(setData).catch((e) => setError(e.message));
  }, [slug, docId]);
  useEffect(load, [load]);

  async function runAgent() {
    if (!docId) return;
    setRunning(true);
    setError(null);
    try {
      await api.post(`/w/${slug}/documents/${docId}/checklist`);
      load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setRunning(false);
    }
  }

  async function update(item: Item, patch: Partial<Item>) {
    await fetch(`/api/v1/w/${slug}/checklist/${item.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch),
    });
    load();
  }

  const open = (title: string, x: { page: number | null; char_start: number | null; char_end: number | null; quote: string | null }, label: string) =>
    x.page && data && setSource({ documentId: data.document.id, title, page: x.page, charStart: x.char_start, charEnd: x.char_end, quote: x.quote, label });

  const done = data?.items.filter((i) => i.level === "mandatory" && (i.status === "done" || i.status === "not_applicable")).length ?? 0;
  const mandatory = data?.items.filter((i) => i.level === "mandatory").length ?? 0;

  return (
    <div className="space-y-5">
      {!workspace.can_edit && workspace.is_public_demo && <SandboxButtons template={slug} page="checklist" />}
      <section className="flex flex-wrap gap-2">
        {docs.map((d) => (
          <button key={d.id} onClick={() => { setDocId(d.id); setSource(null); }}
            className={`rounded-full border px-3 py-1.5 text-left text-xs ${docId === d.id ? "border-clay bg-clay/10 text-clay-dark" : "border-line bg-surface hover:border-clay"}`}>
            {d.title}{d.security_flags > 0 && <span className="ml-1 text-red-700" title="Contains text aimed at AI tools">⚠</span>}
          </button>
        ))}
      </section>
      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

      {data && (
        <div className={`grid gap-5 ${source ? "xl:grid-cols-[1fr_400px]" : ""}`}>
          <div className="min-w-0 space-y-5">
            {data.security_flags.length > 0 && (
              <div className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
                <b>Prompt-injection attempt detected in this document.</b> This text was removed before any AI saw it:
                {data.security_flags.map((f, i) => (
                  <button key={i} onClick={() => open(data.document.title, { page: f.page, char_start: f.char_start, char_end: f.char_end, quote: f.excerpt }, "Removed text")}
                    className="mt-2 block text-left italic hover:underline">“{f.excerpt}” (page {f.page})</button>
                ))}
              </div>
            )}

            <section className="rounded-2xl border border-line bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="font-semibold text-ink">Agent trace</div>
                  <div className="text-xs text-muted">
                    {data.run ? `${data.run.status} · ${fmtUsd(data.run.cost_usd)} · ${new Date(data.run.created_at).toLocaleString()}` : "The agent hasn't run on this tender yet."}
                  </div>
                </div>
                {data.can_edit && (
                  <button onClick={runAgent} disabled={running} className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                    {running ? "Agent working…" : data.run ? "Run the agent again" : "Run the checklist agent"}
                  </button>
                )}
              </div>
              {data.run && (
                <ol className="mt-4 space-y-2">
                  {data.run.steps.map((s, i) => (
                    <li key={i} className="flex gap-3 text-sm">
                      <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] font-bold text-white ${s.ok === false ? "bg-red-600" : "bg-clay"}`}>{i + 1}</span>
                      <span><b className="text-ink">{s.agent}</b> · {s.detail} <span className="text-xs text-muted">({(s.ms / 1000).toFixed(1)} s{s.model ? ` · ${s.model}` : ""})</span></span>
                    </li>
                  ))}
                </ol>
              )}
              {data.run?.error && <p className="mt-2 text-sm text-red-700">{data.run.error}</p>}
            </section>

            {data.deadlines.length > 0 && (
              <section className="rounded-2xl border border-line bg-surface p-4">
                <div className="mb-2 font-semibold text-ink">Deadlines</div>
                <div className="flex flex-wrap gap-3">
                  {data.deadlines.map((d) => (
                    <button key={d.id} onClick={() => open(data.document.title, d, d.kind)} className="rounded-xl border border-line bg-paper px-3 py-2 text-left text-sm hover:border-clay">
                      <div className="text-xs text-muted">{d.kind}</div>
                      <div className="font-semibold text-ink">{d.due_at ? new Date(d.due_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : d.raw || "–"}</div>
                    </button>
                  ))}
                </div>
              </section>
            )}

            {data.items.length > 0 && (
              <section>
                <div className="mb-2 flex flex-wrap items-center gap-3 text-sm">
                  <b className="text-ink">Compliance checklist</b>
                  <span>{done} of {mandatory} mandatory items done</span>
                  <span className="text-xs text-muted">✓ = wording found in the document · ? = not found, check manually</span>
                </div>
                {LEVELS.map(({ key, label }) => {
                  const rows = data.items.filter((i) => i.level === key);
                  if (!rows.length) return null;
                  return (
                    <div key={key} className="mb-4 overflow-hidden rounded-2xl border border-line bg-surface">
                      <div className="bg-soft px-4 py-2 text-xs font-semibold text-ink">{label} · {rows.length}</div>
                      {rows.map((i) => (
                        <div key={i.id} className={`grid gap-2 border-t border-line px-4 py-3 text-sm md:grid-cols-[1fr_auto] ${i.verified ? "" : "bg-warn/5"}`}>
                          <div>
                            <div className="flex items-start gap-2">
                              <span title={i.verified ? "Found word-for-word in the tender" : "Not found in the tender: check manually"}
                                className={`mt-0.5 font-bold ${i.verified ? "text-ok" : "text-warn"}`}>{i.verified ? "✓" : "?"}</span>
                              <span className="text-ink">
                                {i.req_ref && <b className="mr-1">{i.req_ref}</b>}{i.text}
                                <span className="ml-2 rounded bg-soft px-1.5 py-0.5 text-[10px] text-muted">{i.category}</span>
                              </span>
                            </div>
                            {i.quote && (
                              <button onClick={() => open(data.document.title, i, i.req_ref ?? "Requirement")} className="ml-5 mt-1 line-clamp-1 text-left text-xs text-muted hover:text-clay">
                                “{i.quote}”{i.page ? ` · p.${i.page}` : ""}
                              </button>
                            )}
                          </div>
                          {data.can_edit ? (
                            <div className="flex items-start gap-2">
                              <select value={i.status} onChange={(e) => update(i, { status: e.target.value as Item["status"] })}
                                className="rounded-lg border border-line bg-surface px-2 py-1 text-xs">
                                {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                              </select>
                              <input defaultValue={i.owner ?? ""} placeholder="Owner" onBlur={(e) => e.target.value !== (i.owner ?? "") && update(i, { owner: e.target.value })}
                                className="w-28 rounded-lg border border-line px-2 py-1 text-xs" />
                            </div>
                          ) : (
                            <span className="text-xs text-muted">{STATUS_LABEL[i.status]}</span>
                          )}
                        </div>
                      ))}
                    </div>
                  );
                })}
              </section>
            )}
          </div>
          {source && (
            <div className="h-[70vh] xl:sticky xl:top-20">
              <SourceViewer slug={slug} source={source} onClose={() => setSource(null)} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
