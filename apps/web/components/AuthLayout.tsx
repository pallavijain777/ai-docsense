import { CheckCircle2 } from "lucide-react";
import Brand from "@/components/Brand";
import ThemeToggle from "@/components/ThemeToggle";

const POINTS = [
  "Answers that cite the exact page, or say when the documents don't",
  "Extract key fields into a table your team reviews",
  "AI agents that show every step they took",
  "Your workspaces are private, enforced by the database",
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_minmax(420px,520px)]">
      <section className="relative hidden overflow-hidden bg-navy p-12 text-white lg:flex lg:flex-col">
        <div className="grid-bg absolute inset-0 opacity-[0.15]" />
        <div className="relative"><Brand dark /></div>
        <div className="relative my-auto max-w-md">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight">Document AI you can check, not just trust.</h2>
          <ul className="mt-8 space-y-4 text-[15px] text-white/85">
            {POINTS.map((p) => (
              <li key={p} className="flex gap-3"><CheckCircle2 size={20} className="mt-0.5 shrink-0 text-blue-300" />{p}</li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-white/50">A portfolio product by Pallavi Jain, AI Architect &amp; Engineer.</p>
      </section>
      <section className="relative flex items-center justify-center bg-surface px-6 py-12">
        <ThemeToggle className="absolute right-4 top-4" />
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Brand /></div>
          {children}
        </div>
      </section>
    </div>
  );
}
