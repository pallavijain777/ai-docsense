"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, LayoutGrid, LogOut, UserRound } from "lucide-react";
import { auth, type Me } from "@/lib/api";

export default function UserMenu({ me }: { me: Me | null }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  if (!me || me.is_demo) {
    return (
      <div className="flex items-center gap-2">
        <Link href="/signin" className="rounded-lg px-3 py-1.5 text-sm font-medium text-body hover:bg-soft">Sign in</Link>
        <Link href="/signup" className="btn-primary rounded-lg px-3 py-1.5 text-sm font-semibold text-white">Create free account</Link>
      </div>
    );
  }

  const initials = me.display_name.split(" ").map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 rounded-lg px-2 py-1 hover:bg-soft">
        <span className="grid h-7 w-7 place-items-center rounded-full bg-navy text-[11px] font-semibold text-white">{initials}</span>
        <span className="hidden text-sm font-medium text-ink sm:inline">{me.display_name}</span>
        <ChevronDown size={14} className="text-muted" />
      </button>
      {open && (
        <div className="card absolute right-0 z-30 mt-1 w-56 p-1 text-sm shadow-lg">
          <div className="border-b border-line px-3 py-2">
            <div className="font-medium text-ink">{me.display_name}</div>
            <div className="truncate text-xs text-muted">{me.email}</div>
          </div>
          <Link href="/app" className="flex items-center gap-2 rounded-md px-3 py-2 hover:bg-soft"><LayoutGrid size={15} /> My workspaces</Link>
          <Link href="/account" className="flex items-center gap-2 rounded-md px-3 py-2 hover:bg-soft"><UserRound size={15} /> Account</Link>
          <button
            onClick={async () => { await auth.logout(); router.push("/"); router.refresh(); }}
            className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left hover:bg-soft"
          >
            <LogOut size={15} /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}
