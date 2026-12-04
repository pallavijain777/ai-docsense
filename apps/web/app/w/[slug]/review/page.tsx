"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import SandboxButtons from "@/components/SandboxButtons";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api } from "@/lib/api";

type QueueValue = {
  id: string; document_id: string; document_title: string; key: string; label: string; type: string;
  value: unknown; confidence: number; page: number | null; quote: string | null; char_start: number | null;
  char_end: number | null; status: string;
};
type FailedCheck = {
  id: string; document_id: string; document_title: string; label: string; message: string; fields: string[];
  related_title: string | null; resolved: boolean;
};
type History = { created_at: string; action: string; old_value: unknown; new_value: unknown; note: string | null; label: string; document_title: string };
type Queue = { values: QueueValue[]; checks: FailedCheck[]; history: History[]; reviewed: number; can_edit: boolean };

const show = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : v == null || v === "" ? "–" : String(v));

function ValueCard({ slug, v, canEdit, onDone, onSource }: { slug: string; v: QueueValue; canEdit: boolean; onDone: () => void; onSource: () => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(show(v.value) === "–" ? "" : show(v.value));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function act(action: "approve" | "correct" | "reject") {
    setBusy(true);
    setErr(null);
    try {
      await api.post(`/w/${slug}/values/${v.id}/review`, {
        action, value: action === "correct" ? draft : undefined, note: note || undefined,
      });
      onDone();
    } catch (e: any) {
      setErr(e.message);
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-xs text-muted">{v.document_title}</div>
          <div className="font-medium text-ink">{v.label}</div>
        </div>
        <span className="rounded-full bg-warn/10 px-2 py-0.5 text-xs font-semibold text-warn">
          {Math.round(v.confidence * 100)}% confidence
        </span>
      </div>
      <div className="mt-2 text-lg text-ink">{show(v.value)}</div>
      {v.quote && (
        <button onClick={onSource} className="mt-1 line-clamp-2 text-left text-xs text-muted hover:text-clay">
          “{v.quote}” · page {v.page ?? "?"} →
        </button>
      )}
      {canEdit && (
        <div className="mt-3 space-y-2">
          {editing && (
            <div className="flex flex-wrap gap-2">
              <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Correct value"
                className="min-w-40 flex-1 rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus:border-clay" />
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)"
                className="min-w-40 flex-1 rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus:border-clay" />
            </div>
          )}
          <div className="flex flex-wrap gap-2 text-sm">
            <button disabled={busy} onClick={() => act("approve")} className="rounded-lg bg-ok px-3 py-1.5 font-semibold text-white disabled:opacity-50">Approve</button>
            {editing ? (
              <button disabled={busy || !draft.trim()} onClick={() => act("correct")} className="rounded-lg bg-navy px-3 py-1.5 font-semibold text-white disabled:opacity-50">Save correction</button>
            ) : (
              <button disabled={busy} onClick={() => setEditing(true)} className="rounded-lg border border-line px-3 py-1.5 font-semibold text-ink">Correct…</button>
            )}
            <button disabled={busy} onClick={() => act("reject")} className="rounded-lg border border-line px-3 py-1.5 text-red-700">Reject</button>
          </div>
          {err && <p className="text-xs text-red-700">{err}</p>}
        </div>
      )}
    </div>
  );
}

export default function ReviewPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace } = useWorkspace();
  const [q, setQ] = useState<Queue | null>(null);
  const [source, setSource] = useState<SourceRef | null>(null);

  const load = useCallback(() => {
    api.get<Queue>(`/w/${slug}/review`).then(setQ);
  }, [slug]);
  useEffect(load, [load]);

  if (!q) return <p className="text-muted">Loading…</p>;
  const openChecks = q.checks.filter((c) => !c.resolved);

  return (
    <div className="space-y-5">
      {!workspace.can_edit && workspace.is_public_demo && <SandboxButtons template={slug} page="review" />}
      <div className="flex flex-wrap gap-3 text-sm">
        <span className="rounded-full bg-surface px-3 py-1 ring-1 ring-line"><b className="text-ink">{q.values.length}</b> values to review</span>
        <span className="rounded-full bg-surface px-3 py-1 ring-1 ring-line"><b className="text-ink">{openChecks.length}</b> open check failures</span>
        <span className="rounded-full bg-surface px-3 py-1 ring-1 ring-line"><b className="text-ink">{q.reviewed}</b> decisions logged</span>
      </div>

      <div className={`grid gap-5 ${source ? "xl:grid-cols-[1fr_400px]" : ""}`}>
        <div className="min-w-0 space-y-5">
          {q.checks.length > 0 && (
            <section>
              <h2 className="mb-2 font-semibold text-ink">Checks that failed</h2>
              <div className="overflow-hidden rounded-2xl border border-line bg-surface">
                {q.checks.map((c) => (
                  <div key={c.id} className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-3 last:border-0">
                    <div>
                      <div className="text-sm font-medium text-ink">{c.label}</div>
                      <div className="text-xs text-muted">{c.document_title}{c.related_title ? ` · matches ${c.related_title}` : ""}</div>
                      <div className="mt-1 text-sm">{c.message}</div>
                    </div>
                    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${c.resolved ? "bg-ok/10 text-ok" : "bg-red-50 text-red-700"}`}>
                      {c.resolved ? "Reviewed" : "Open"}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section>
            <h2 className="mb-2 font-semibold text-ink">Values waiting for a person</h2>
            {q.values.length === 0 ? (
              <p className="rounded-2xl border border-line bg-surface p-4 text-sm text-muted">
                Nothing to review. {workspace.documents > 0 ? "Run extraction on documents to fill the queue." : ""}
              </p>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {q.values.map((v) => (
                  <ValueCard key={v.id} slug={slug} v={v} canEdit={q.can_edit} onDone={load}
                    onSource={() => v.page && setSource({ documentId: v.document_id, title: v.document_title, page: v.page,
                      charStart: v.char_start, charEnd: v.char_end, quote: v.quote, label: v.label })} />
                ))}
              </div>
            )}
          </section>

          {q.history.length > 0 && (
            <section>
              <h2 className="mb-2 font-semibold text-ink">Audit trail</h2>
              <div className="overflow-hidden rounded-2xl border border-line bg-surface text-sm">
                {q.history.map((h, i) => (
                  <div key={i} className="flex flex-wrap gap-x-3 border-b border-line px-4 py-2 last:border-0">
                    <span className="text-xs text-muted">{new Date(h.created_at).toLocaleString()}</span>
                    <span className="font-medium capitalize text-ink">{h.action}</span>
                    <span>{h.label} · {h.document_title}</span>
                    {h.action === "correct" && <span className="text-muted">{show(h.old_value)} → <b className="text-ink">{show(h.new_value)}</b></span>}
                    {h.note && <span className="italic text-muted">“{h.note}”</span>}
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
        {source && (
          <div className="h-[70vh] xl:sticky xl:top-20">
            <SourceViewer slug={slug} source={source} onClose={() => setSource(null)} />
          </div>
        )}
      </div>
    </div>
  );
}
