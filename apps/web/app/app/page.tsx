"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, FolderOpen, Gavel, ListChecks, Lock, Plus, Receipt, Shapes, Trash2, X } from "lucide-react";
import AppShell from "@/components/AppShell";
import { api, ensureSession, type Me, type WorkspaceSummary } from "@/lib/api";

const TEMPLATES = [
  { key: "contracts", label: "Contracts", icon: Gavel, blurb: "Ask about terms and extract parties, dates, renewals, liability and governing law." },
  { key: "invoices", label: "Invoices", icon: Receipt, blurb: "Extract supplier, totals and dates; checks catch mismatches and duplicates." },
  { key: "tenders", label: "Tenders / RFPs", icon: ListChecks, blurb: "An AI agent builds a verified compliance checklist and deadline timeline." },
  { key: "custom", label: "Any other document type", icon: Shapes, blurb: "Leases, CVs, purchase orders, reports… Define your own fields and checks, or let Claude suggest them." },
];
const ICON: Record<string, typeof Gavel> = { contracts: Gavel, invoices: Receipt, tenders: ListChecks, custom: Shapes };
const landing = (template: string | null) => (template === "tenders" ? "checklist" : template === "custom" ? "fields" : "documents");

export default function MyWorkspaces() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [open, setOpen] = useState(false);
  const [template, setTemplate] = useState("contracts");
  const [name, setName] = useState("");
  const [samples, setSamples] = useState(false);
  const [docType, setDocType] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    ensureSession().then((u) => { setMe(u); return api.get<{ workspaces: WorkspaceSummary[] }>("/workspaces"); })
      .then((r) => setWorkspaces(r.workspaces));
  }, []);
  useEffect(load, [load]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const custom = template === "custom";
      const r = await api.post<{ slug: string }>("/sandbox", {
        template, name: name || undefined, with_samples: custom ? false : samples, doc_type: custom ? docType || undefined : undefined,
      });
      router.push(`/w/${r.slug}/${custom ? "documents" : landing(template)}`);
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function remove(w: WorkspaceSummary) {
    if (!confirm(`Delete "${w.name}" and all its documents? This can't be undone.`)) return;
    await fetch(`/api/v1/workspaces/${w.slug}`, { method: "DELETE" });
    load();
  }

  const mine = workspaces.filter((w) => !w.is_public_demo);
  const samplesList = workspaces.filter((w) => w.is_public_demo);

  return (
    <AppShell actions={<span className="text-sm font-semibold text-ink">Workspaces</span>}
      title={me && !me.is_demo ? `Welcome, ${me.display_name.split(" ")[0]}` : "Workspaces"}
      subtitle="Each workspace holds one kind of document and its own fields. Private workspaces are visible only to you.">
      <section className="mb-10">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ink"><Lock size={14} /> Your private workspaces</h2>
          <button onClick={() => setOpen(true)} className="btn-primary flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold text-white">
            <Plus size={15} /> New workspace
          </button>
        </div>
        {mine.length === 0 ? (
          <div className="card flex flex-col items-center px-6 py-10 text-center">
            <FolderOpen size={28} className="text-muted" />
            <p className="mt-3 text-sm font-medium text-ink">No private workspaces yet</p>
            <p className="mt-1 max-w-sm text-sm text-muted">Create one for your own documents, or start from a copy of the samples to try every feature.</p>
            <button onClick={() => setOpen(true)} className="mt-4 text-sm font-semibold text-clay hover:underline">Create a workspace →</button>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {mine.map((w) => {
              const Icon = ICON[w.template ?? ""] ?? FolderOpen;
              return (
                <div key={w.slug} className="card group flex flex-col p-5">
                  <div className="flex items-start justify-between">
                    <span className="grid h-9 w-9 place-items-center rounded-lg bg-clay/10 text-clay-dark"><Icon size={18} /></span>
                    <button onClick={() => remove(w)} className="rounded-md p-1.5 text-muted opacity-0 hover:bg-soft hover:text-red-700 group-hover:opacity-100" aria-label="Delete workspace">
                      <Trash2 size={15} />
                    </button>
                  </div>
                  <div className="mt-4 font-semibold text-ink">{w.name}</div>
                  <div className="mt-0.5 text-xs text-muted">{w.doc_type} · created {new Date(w.created_at).toLocaleDateString()}</div>
                  <Link href={`/w/${w.slug}/${landing(w.template)}`} className="mt-4 flex items-center gap-1 text-sm font-semibold text-clay hover:underline">
                    Open <ArrowRight size={14} />
                  </Link>
                </div>
              );
            })}
          </div>
        )}
        {me?.is_demo && (
          <p className="mt-3 text-sm text-muted">
            You&apos;re a guest: these workspaces last for this browser session. <Link href="/signup" className="font-semibold text-clay hover:underline">Create a free account</Link> to keep them.
          </p>
        )}
      </section>

      <section>
        <h2 className="mb-3 text-sm font-semibold text-ink">Sample workspaces (read-only)</h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {samplesList.map((w) => {
            const Icon = ICON[w.slug] ?? FolderOpen;
            return (
              <Link key={w.slug} href={`/w/${w.slug}/${w.slug === "tenders" ? "checklist" : "ask"}`} className="card p-5 transition hover:border-clay/40 hover:shadow-md">
                <span className="grid h-9 w-9 place-items-center rounded-lg bg-soft text-ink"><Icon size={18} /></span>
                <div className="mt-4 font-semibold text-ink">{w.name}</div>
                <p className="mt-1 line-clamp-3 text-sm text-muted">{w.description}</p>
              </Link>
            );
          })}
        </div>
      </section>

      {open && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onClick={() => setOpen(false)}>
          <form onSubmit={create} onClick={(e) => e.stopPropagation()} className="card w-full max-w-lg p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-semibold text-ink">New workspace</h3>
              <button type="button" onClick={() => setOpen(false)} className="rounded-md p-1 text-muted hover:bg-soft"><X size={18} /></button>
            </div>
            <div className="mt-5 grid gap-2">
              {TEMPLATES.map((t) => (
                <button type="button" key={t.key} onClick={() => setTemplate(t.key)}
                  className={`flex gap-3 rounded-lg border p-3 text-left ${template === t.key ? "border-clay bg-clay/5 ring-2 ring-clay/15" : "border-line hover:bg-soft"}`}>
                  <t.icon size={18} className="mt-0.5 shrink-0 text-clay-dark" />
                  <span><span className="block text-sm font-semibold text-ink">{t.label}</span><span className="block text-xs text-muted">{t.blurb}</span></span>
                </button>
              ))}
            </div>
            {template === "custom" && (
              <label className="mt-4 block">
                <span className="mb-1.5 block text-sm font-medium text-ink">What kind of documents?</span>
                <input className="field" value={docType} onChange={(e) => setDocType(e.target.value)} maxLength={60} placeholder="e.g. Commercial leases" required />
                <span className="mt-1 block text-xs text-muted">Next: upload a sample, then set up fields on the Fields &amp; checks page (Claude can suggest them).</span>
              </label>
            )}
            <label className="mt-4 block">
              <span className="mb-1.5 block text-sm font-medium text-ink">Name <span className="font-normal text-muted">(optional)</span></span>
              <input className="field" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="e.g. Supplier contracts 2026" />
            </label>
            {template !== "custom" && <label className="mt-4 flex items-start gap-2 text-sm">
              <input type="checkbox" checked={samples} onChange={(e) => setSamples(e.target.checked)} className="mt-0.5" />
              <span><span className="font-medium text-ink">Start with a copy of the sample documents</span><span className="block text-xs text-muted">Great for trying review, compare and the agent. You can still upload your own.</span></span>
            </label>}
            {error && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
            <div className="mt-6 flex justify-end gap-2">
              <button type="button" onClick={() => setOpen(false)} className="rounded-lg px-4 py-2 text-sm font-medium text-body hover:bg-soft">Cancel</button>
              <button disabled={busy} className="btn-primary rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
                {busy ? "Creating…" : "Create workspace"}
              </button>
            </div>
          </form>
        </div>
      )}
    </AppShell>
  );
}
