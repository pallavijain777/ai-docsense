"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Lock, Users } from "lucide-react";
import AppShell from "@/components/AppShell";
import { WorkspaceContext } from "@/components/WorkspaceContext";
import { api, ensureSession, type FieldDef, type Workspace } from "@/lib/api";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const { slug } = useParams<{ slug: string }>();
  const [data, setData] = useState<{ workspace: Workspace; fields: FieldDef[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    ensureSession()
      .then(() => api.get<{ workspace: Workspace; fields: FieldDef[] }>(`/w/${slug}`))
      .then(setData)
      .catch((e) => setError(e.message));
  }, [slug, tick]);

  const ws = data?.workspace;
  const header = ws && (
    <div className="flex min-w-0 items-center gap-3">
      <span className="truncate text-sm font-semibold text-ink">{ws.name}</span>
      {ws.is_public_demo ? (
        <span className="rounded-full bg-soft px-2 py-0.5 text-[11px] font-medium text-muted ring-1 ring-line">Sample · read-only</span>
      ) : (
        <span className="flex items-center gap-1 rounded-full bg-clay/10 px-2 py-0.5 text-[11px] font-medium text-clay-dark"><Lock size={10} /> Private</span>
      )}
      {ws.personas?.length > 0 && ws.persona && (
        <div className="ml-2 hidden items-center gap-1 rounded-lg bg-soft p-0.5 text-xs md:flex" title="Some contracts are Legal-only; the database enforces it">
          <Users size={13} className="ml-1.5 text-muted" />
          <span className="mr-1 text-muted">Viewing as</span>
          {[...ws.personas].sort((a, b) => a.label.localeCompare(b.label)).reverse().map((p) => (
            <button key={p.key}
              onClick={() => api.post("/persona", { persona: p.key }).then(() => setTick((t) => t + 1))}
              className={`rounded-md px-2.5 py-1 font-medium ${ws.persona === p.key ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"}`}>
              {p.label.replace(/ team$/i, "")}
            </button>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <AppShell active={{ slug, agents: ws?.agents ?? [] }} actions={header}
      title={ws?.name} subtitle={ws && <>{ws.description}{ws.personas?.length > 0 && <span className="block pt-1 text-xs">Switch &ldquo;Viewing as&rdquo; above: Legal-only contracts disappear for Sales, enforced by the database.</span>}</>}>
      {error && <p className="card p-4 text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-muted">Loading workspace…</p>}
      {data && (
        <WorkspaceContext.Provider value={{ ...data, refresh: () => setTick((t) => t + 1) }}>
          <div key={`${ws?.persona ?? ""}-${tick}`}>{children}</div>
        </WorkspaceContext.Provider>
      )}
    </AppShell>
  );
}
