"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import AppShell from "@/components/AppShell";
import { auth, ensureSession, type Me } from "@/lib/api";

export default function AccountPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { ensureSession().then(setMe); }, []);

  return (
    <AppShell actions={<span className="text-sm font-semibold text-ink">Account</span>} title="Account">
      {!me ? <p className="text-sm text-muted">Loading…</p> : me.is_demo ? (
        <div className="card max-w-xl p-6">
          <h2 className="font-semibold text-ink">You&apos;re browsing as a guest</h2>
          <p className="mt-1 text-sm text-muted">Create a free account to keep your private workspaces and upload up to 25 documents per workspace.</p>
          <div className="mt-4 flex gap-2">
            <Link href="/signup" className="btn-primary rounded-lg px-4 py-2 text-sm font-semibold text-white">Create free account</Link>
            <Link href="/signin" className="rounded-lg px-4 py-2 text-sm font-medium text-body hover:bg-soft">Sign in</Link>
          </div>
        </div>
      ) : (
        <div className="max-w-xl space-y-4">
          <div className="card p-6">
            <h2 className="text-sm font-semibold text-ink">Profile</h2>
            <dl className="mt-4 grid grid-cols-[120px_1fr] gap-y-3 text-sm">
              <dt className="text-muted">Name</dt><dd className="text-ink">{me.display_name}</dd>
              <dt className="text-muted">Email</dt><dd className="text-ink">{me.email}</dd>
              <dt className="text-muted">Plan</dt><dd className="text-ink">Free</dd>
            </dl>
          </div>
          <div className="card flex gap-3 p-6 text-sm">
            <ShieldCheck size={20} className="shrink-0 text-ok" />
            <div>
              <div className="font-semibold text-ink">Security</div>
              <p className="mt-1 text-muted">Your password is stored only as an Argon2id hash. Repeated failed sign-ins are paused for 15 minutes. Your private workspaces are separated from everyone else&apos;s by the database itself.</p>
            </div>
          </div>
          <button onClick={async () => { await auth.logout(); router.push("/"); }} className="rounded-lg border border-line bg-surface px-4 py-2 text-sm font-medium text-body hover:bg-soft">
            Sign out
          </button>
        </div>
      )}
    </AppShell>
  );
}
