"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BarChart3, ClipboardCheck, Columns3, FileText, Gavel, LayoutGrid, ListChecks, Lock, Menu, MessageSquareText,
  Receipt, Shapes, SlidersHorizontal, Table2, X, FolderOpen,
} from "lucide-react";
import Brand from "@/components/Brand";
import UserMenu from "@/components/UserMenu";
import ThemeToggle from "@/components/ThemeToggle";
import { api, ensureSession, type Me, type WorkspaceSummary } from "@/lib/api";

const TEMPLATE_ICON: Record<string, typeof FileText> = { contracts: Gavel, invoices: Receipt, tenders: ListChecks, custom: Shapes };

export type WorkspaceNav = { slug: string; agents: string[] };

function wsIcon(w: WorkspaceSummary) {
  return TEMPLATE_ICON[w.template ?? w.slug] ?? FolderOpen;
}

export default function AppShell({
  children, active, title, subtitle, actions,
}: {
  children: React.ReactNode;
  active?: WorkspaceNav;
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    ensureSession()
      .then((u) => { setMe(u); return api.get<{ workspaces: WorkspaceSummary[] }>("/workspaces"); })
      .then((r) => setWorkspaces(r.workspaces))
      .catch(() => {});
  }, [pathname]);

  const samples = workspaces.filter((w) => w.is_public_demo);
  const mine = workspaces.filter((w) => !w.is_public_demo);

  const wsTabs = active
    ? [
        { href: `/w/${active.slug}/ask`, label: "Ask", icon: MessageSquareText },
        ...(active.agents.includes("checklist") ? [{ href: `/w/${active.slug}/checklist`, label: "Checklist agent", icon: ListChecks }] : []),
        { href: `/w/${active.slug}/extract`, label: "Extract", icon: Table2 },
        { href: `/w/${active.slug}/review`, label: "Review", icon: ClipboardCheck },
        { href: `/w/${active.slug}/compare`, label: "Compare", icon: Columns3 },
        { href: `/w/${active.slug}/documents`, label: "Documents", icon: FileText },
        { href: `/w/${active.slug}/fields`, label: "Fields & checks", icon: SlidersHorizontal },
      ]
    : [];

  const sidebar = (
    <nav className="flex h-full flex-col gap-6 overflow-y-auto px-3 py-4 text-sm">
      <div className="px-2"><Brand href="/" /></div>

      <div>
        <Link href="/app" className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 font-medium ${pathname === "/app" ? "bg-soft text-ink" : "text-body hover:bg-soft"}`}>
          <LayoutGrid size={16} /> All workspaces
        </Link>
      </div>

      {active && (
        <div>
          <div className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted">This workspace</div>
          {wsTabs.map((t) => {
            const on = pathname === t.href;
            return (
              <Link key={t.href} href={t.href} onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 ${on ? "bg-clay/10 font-medium text-clay-dark" : "text-body hover:bg-soft"}`}>
                <t.icon size={16} /> {t.label}
              </Link>
            );
          })}
        </div>
      )}

      <div>
        <div className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted">Sample workspaces</div>
        {samples.map((w) => {
          const Icon = wsIcon(w);
          const on = active?.slug === w.slug;
          return (
            <Link key={w.slug} href={`/w/${w.slug}/ask`} onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 ${on ? "bg-soft font-medium text-ink" : "text-body hover:bg-soft"}`}>
              <Icon size={16} /> {w.name}
            </Link>
          );
        })}
      </div>

      {mine.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted">
            <Lock size={11} /> Private workspaces
          </div>
          {mine.map((w) => {
            const Icon = wsIcon(w);
            const on = active?.slug === w.slug;
            return (
              <Link key={w.slug} href={`/w/${w.slug}/${w.template === "tenders" ? "checklist" : w.template === "custom" ? "fields" : "documents"}`} onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 truncate rounded-lg px-2.5 py-2 ${on ? "bg-soft font-medium text-ink" : "text-body hover:bg-soft"}`}>
                <Icon size={16} className="shrink-0" /> <span className="truncate">{w.name}</span>
              </Link>
            );
          })}
        </div>
      )}

      <div className="mt-auto border-t border-line pt-3">
        <Link href="/admin" className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 ${pathname === "/admin" ? "bg-soft font-medium text-ink" : "text-body hover:bg-soft"}`}>
          <BarChart3 size={16} /> Costs &amp; quality
        </Link>
        {me?.is_demo && (
          <div className="mt-3 rounded-lg border border-line bg-soft p-3 text-xs">
            <div className="font-semibold text-ink">You&apos;re browsing as a guest</div>
            <p className="mt-1">Create a free account to keep your workspaces and upload more documents.</p>
            <Link href="/signup" className="mt-2 inline-block font-semibold text-clay hover:underline">Create free account →</Link>
          </div>
        )}
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-line bg-surface lg:block">{sidebar}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-surface shadow-xl">{sidebar}</aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-surface/90 px-4 backdrop-blur sm:px-6">
          <button className="rounded-md p-1.5 hover:bg-soft lg:hidden" onClick={() => setMobileOpen((o) => !o)} aria-label="Menu">
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
          <div className="min-w-0 flex-1">{actions}</div>
          <ThemeToggle />
          <UserMenu me={me} />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          {(title || subtitle) && (
            <div className="mb-6">
              {title && <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>}
              {subtitle && <div className="mt-1 max-w-3xl text-sm text-muted">{subtitle}</div>}
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
