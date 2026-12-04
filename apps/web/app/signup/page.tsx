"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import AuthLayout from "@/components/AuthLayout";
import { auth } from "@/lib/api";

export default function SignUpPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.register(email, password, name);
      router.push("/app");
      router.refresh();
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  }

  const strong = password.length >= 10;
  return (
    <AuthLayout>
      <h1 className="text-2xl font-semibold tracking-tight text-ink">Create your free account</h1>
      <p className="mt-1.5 text-sm text-muted">Keep your workspaces and upload more documents.</p>
      <form onSubmit={submit} className="mt-8 space-y-4">
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-ink">Name</span>
          <input className="field" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={60} placeholder="Jane Smith" />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-ink">Work email</span>
          <input className="field" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@company.com" />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-ink">Password</span>
          <div className="relative">
            <input className="field pr-10" type={show ? "text" : "password"} required minLength={10} maxLength={128}
              value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
            <button type="button" onClick={() => setShow((s) => !s)} className="absolute inset-y-0 right-0 px-3 text-muted hover:text-ink" aria-label={show ? "Hide password" : "Show password"}>
              {show ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
          <span className={`mt-1.5 block text-xs ${password && !strong ? "text-warn" : "text-muted"}`}>At least 10 characters. A short phrase works well.</span>
        </label>
        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        <button disabled={busy} className="btn-primary w-full rounded-lg py-2.5 text-sm font-semibold text-white disabled:opacity-60">
          {busy ? "Creating account…" : "Create account"}
        </button>
        <p className="text-xs text-muted">If you&apos;ve been trying the demo as a guest, your private workspaces move to your new account.</p>
      </form>
      <p className="mt-8 text-sm text-muted">Already have an account? <Link href="/signin" className="font-semibold text-clay hover:underline">Sign in</Link></p>
    </AuthLayout>
  );
}
