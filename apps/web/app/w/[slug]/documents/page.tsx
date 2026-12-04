"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import SandboxButtons from "@/components/SandboxButtons";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api } from "@/lib/api";

type Doc = {
  id: string;
  title: string;
  filename: string;
  page_count: number;
  status: string;
  licence: string | null;
  extracted: boolean;
  needs_review: number;
  visibility: string[] | null;
  security_flags: number;
};

export default function DocumentsPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace, fields, refresh } = useWorkspace();
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.get<{ documents: Doc[] }>(`/w/${slug}/documents`).then((r) => setDocs(r.documents));
  }, [slug]);
  useEffect(load, [load]);

  async function upload(file: File) {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.upload<{ pages: number; created: boolean }>(`/w/${slug}/documents`, file);
      setMsg({ ok: true, text: r.created ? `Added (${r.pages} pages). You can ask about it now.` : "Already uploaded." });
      load();
      refresh();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  return (
    <div className="space-y-4">
      {workspace.can_edit && fields.length === 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-clay/30 bg-clay/5 p-4 text-sm">
          <span className="text-body">
            <b className="text-ink">Ask</b> works on uploaded documents straight away. To build a data table, set up the fields to extract.
          </span>
          <Link href={`/w/${slug}/fields`} className="font-semibold text-clay hover:underline">Set up fields →</Link>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-4">
        {workspace.can_edit ? (
          <>
            <div className="text-sm">
              Upload PDF, Word or text files (up to 10 MB, 60 pages, 3 per demo session). Only you can see them.
            </div>
            <label className={`btn-primary cursor-pointer rounded-xl px-4 py-2 text-sm font-semibold text-white ${busy ? "opacity-50" : ""}`}>
              {busy ? "Reading and indexing…" : "Upload a document"}
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.docx,.txt"
                className="hidden"
                disabled={busy}
                onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
              />
            </label>
          </>
        ) : (
          <div className="w-full"><SandboxButtons template={slug} compact={false} /></div>
        )}
      </div>
      {msg && (
        <p className={`rounded-lg px-3 py-2 text-sm ${msg.ok ? "bg-green-50 text-green-800" : "bg-red-50 text-red-800"}`}>{msg.text}</p>
      )}
      <div className="overflow-hidden rounded-2xl border border-line bg-surface">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-soft text-xs text-ink">
            <tr>
              <th className="px-4 py-2.5 font-semibold">Document</th>
              <th className="px-4 py-2.5 font-semibold">Pages</th>
              <th className="px-4 py-2.5 font-semibold">Fields</th>
              <th className="px-4 py-2.5 font-semibold">Source</th>
            </tr>
          </thead>
          <tbody>
            {!docs && (
              <tr><td className="px-4 py-3 text-muted" colSpan={4}>Loading…</td></tr>
            )}
            {docs?.length === 0 && (
              <tr><td className="px-4 py-3 text-muted" colSpan={4}>No documents yet.</td></tr>
            )}
            {docs?.map((d) => (
              <tr key={d.id} className="border-t border-line">
                <td className="px-4 py-2.5 font-medium text-ink">
                  {d.title}
                  {d.visibility?.length ? (
                    <span className="ml-2 rounded bg-clay/10 px-1.5 py-0.5 text-[10px] font-semibold text-clay-dark" title="Only these groups can see this document">
                      🔒 {d.visibility.join(", ")} only
                    </span>
                  ) : null}
                  {d.security_flags > 0 && (
                    <span className="ml-2 rounded bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-700" title="Contains text aimed at AI tools; removed before analysis">
                      ⚠ prompt injection removed
                    </span>
                  )}
                </td>
                <td className="px-4 py-2.5">{d.page_count}</td>
                <td className="px-4 py-2.5">
                  {d.extracted ? (d.needs_review ? `${d.needs_review} to review` : "Extracted") : "–"}
                </td>
                <td className="px-4 py-2.5 text-xs text-muted">
                  {d.licence?.startsWith("CC") ? `CUAD · ${d.licence}` : d.licence ?? "Your upload"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
