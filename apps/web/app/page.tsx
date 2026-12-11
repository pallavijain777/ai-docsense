import Link from "next/link";
import {
  ArrowRight, Bot, CheckCircle2, ClipboardCheck, FileSearch, Gauge, Gavel, ListChecks, Quote, Receipt, ShieldCheck,
  Table2, Upload,
} from "lucide-react";
import Brand from "@/components/Brand";
import ThemeToggle from "@/components/ThemeToggle";

const FEATURES = [
  { icon: Quote, title: "Answers with citations", body: "Every sentence links to the exact passage and page. When the documents don't say, it tells you instead of guessing." },
  { icon: Table2, title: "Configurable extraction", body: "Define the fields once per document type. Each value carries a confidence score and its source quote." },
  { icon: ClipboardCheck, title: "Human review and audit trail", body: "Business rules flag what doesn't add up. People approve, correct or reject, and every decision is logged." },
  { icon: Bot, title: "AI agents with a visible trace", body: "Multi-step agents show each step they took, and their output is checked against the document word for word." },
  { icon: ShieldCheck, title: "Security built in", body: "Data separated per workspace by the database, group-based access, and defence against prompt injection in documents." },
  { icon: Gauge, title: "Costs and quality you can see", body: "Hard spending caps on every AI call, cost per answer tracked, and quality measured on expert-labelled tests." },
];

const DEMOS = [
  { icon: Gavel, title: "Contracts", tag: "Ask · extract · compare", body: "39 public commercial contracts. Ask about renewals, liability caps and governing law; some are Legal-only.", href: "/w/contracts/ask" },
  { icon: Receipt, title: "Invoices", tag: "Extract · checks · review · export", body: "24 invoices with planted problems. Checks catch totals that don't add up, duplicates and missing details.", href: "/w/invoices/review" },
  { icon: ListChecks, title: "Tenders", tag: "AI agent · security", body: "An agent turns each RFP into a verified compliance checklist. One tender hides a prompt-injection attack.", href: "/w/tenders/checklist" },
];

const STATS = [
  { value: "95.6%", label: "of 113 expert-labelled contract questions find the right clause in the top 5 results" },
  { value: "6 of 6", label: "planted invoice problems flagged by the business-rule checks on correctly extracted data, with no false alarms on 18 clean invoices" },
  { value: "0", label: "false alarms from the prompt-injection detector across 63 real and synthetic documents" },
];

function ProductMock() {
  return (
    <div className="card overflow-hidden shadow-xl shadow-ink/5">
      <div className="flex items-center gap-1.5 border-b border-line bg-soft px-4 py-2.5">
        <span className="h-2.5 w-2.5 rounded-full bg-line" /><span className="h-2.5 w-2.5 rounded-full bg-line" /><span className="h-2.5 w-2.5 rounded-full bg-line" />
        <span className="ml-3 text-xs text-muted">Tenders · Ask</span>
        <span className="ml-auto text-[10px] uppercase tracking-wider text-muted">Illustration</span>
      </div>
      <div className="grid gap-0 sm:grid-cols-[1.25fr_1fr]">
        <div className="space-y-3 p-5 text-[13px]">
          <div className="ml-auto w-fit rounded-xl rounded-br-sm bg-navy px-3 py-2 text-white">What insurance does Riverside Borough Council require?</div>
          <div className="rounded-xl rounded-bl-sm border border-line bg-paper px-3 py-2.5 leading-relaxed text-ink">
            Bidders must hold professional indemnity insurance of at least £5 million
            <span className="mx-0.5 rounded bg-clay/10 px-1 text-[11px] font-semibold text-clay-dark">1</span>, and include their
            insurance certificates with the submission
            <span className="mx-0.5 rounded bg-clay/10 px-1 text-[11px] font-semibold text-clay-dark">2</span>.
            <div className="mt-2 flex gap-2 border-t border-line pt-2 text-[11px] text-muted">
              <span className="rounded border border-line bg-surface px-1.5 py-0.5"><b className="text-clay">1</b> Requirements · M5</span>
              <span className="rounded border border-line bg-surface px-1.5 py-0.5"><b className="text-clay">2</b> Submission</span>
            </div>
          </div>
          <div className="text-[11px] text-muted">Every claim links to its source passage</div>
        </div>
        <div className="border-t border-line bg-surface p-5 text-[12px] leading-relaxed sm:border-l sm:border-t-0">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-clay">Source 1</div>
          <div className="font-medium text-ink">Riverside Borough Council – Managed IT Services</div>
          <div className="mb-2 text-[11px] text-muted">Requirements table</div>
          <p className="text-body">
            M5 · MUST · Commercial:{" "}
            <mark className="src">The supplier must hold professional indemnity insurance of at least £5 million.</mark>
          </p>
          <p className="mt-2 text-[11px] text-muted">Synthetic sample tender, fictional buyer.</p>
        </div>
      </div>
    </div>
  );
}

export default function Home() {
  return (
    <div className="bg-surface">
      <header className="sticky top-0 z-30 border-b border-line bg-surface/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Brand />
          <nav className="hidden items-center gap-7 text-sm text-body md:flex">
            <a href="#features" className="hover:text-ink">Features</a>
            <a href="#demos" className="hover:text-ink">Live demos</a>
            <a href="#quality" className="hover:text-ink">Quality</a>
            <a href="https://pallavijain.com" className="hover:text-ink">About the builder</a>
          </nav>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link href="/signin" className="rounded-lg px-3 py-2 text-sm font-medium text-body hover:bg-soft">Sign in</Link>
            <Link href="/signup" className="btn-primary rounded-lg px-4 py-2 text-sm font-semibold text-white">Get started free</Link>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden border-b border-line">
        <div className="grid-bg absolute inset-0 [mask-image:linear-gradient(to_bottom,black,transparent)]" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-6 py-20 lg:grid-cols-[1fr_1.05fr]">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-xs font-medium text-body">
              <FileSearch size={13} className="text-clay" /> Document AI platform
            </span>
            <h1 className="mt-5 text-4xl font-semibold leading-[1.1] tracking-tight text-ink sm:text-[44px]">
              Answers you can verify.<br />Data you can trust.
            </h1>
            <p className="mt-5 max-w-lg text-[17px] leading-relaxed text-body">
              AI DocSense turns business documents into cited answers, reviewed data tables and agent-built
              checklists, with every source one click away. Works with any PDF or Word file.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/signup" className="btn-primary inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold text-white">
                Create free account <ArrowRight size={16} />
              </Link>
              <Link href="/w/contracts/ask" className="inline-flex items-center gap-2 rounded-lg border border-line bg-surface px-5 py-2.5 text-sm font-semibold text-ink hover:bg-soft">
                Try the live demo
              </Link>
            </div>
            <div className="mt-6 flex flex-wrap gap-x-5 gap-y-2 text-xs text-muted">
              {["Private workspaces", "Every answer cited"].map((t) => (
                <span key={t} className="flex items-center gap-1.5"><CheckCircle2 size={14} className="text-ok" />{t}</span>
              ))}
            </div>
          </div>
          <ProductMock />
        </div>
      </section>

      <section id="features" className="mx-auto max-w-6xl px-6 py-20">
        <div className="max-w-2xl">
          <div className="text-xs font-semibold uppercase tracking-wider text-clay">Built for production</div>
          <h2 className="mt-2 text-3xl font-semibold tracking-tight text-ink">Everything a team needs to rely on document AI</h2>
          <p className="mt-3 text-body">Not a chatbot bolted onto a folder: a platform with the controls businesses ask about first.</p>
        </div>
        <div className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.title}>
              <span className="grid h-10 w-10 place-items-center rounded-lg bg-clay/10 text-clay-dark"><f.icon size={19} /></span>
              <h3 className="mt-4 font-semibold text-ink">{f.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-body">{f.body}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="demos" className="border-y border-line bg-paper">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-2xl">
              <div className="text-xs font-semibold uppercase tracking-wider text-clay">Live demos</div>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight text-ink">One platform, configured per document type</h2>
            </div>
            <p className="max-w-sm text-sm text-muted">
              Three ready-made examples, no sign-up needed. Or create a workspace for any document type and define your own fields.
            </p>
          </div>
          <div className="mt-10 grid gap-5 md:grid-cols-3">
            {DEMOS.map((d) => (
              <Link key={d.title} href={d.href} className="card group flex flex-col p-6 transition hover:border-clay/40 hover:shadow-md">
                <span className="grid h-10 w-10 place-items-center rounded-lg bg-navy text-white"><d.icon size={19} /></span>
                <div className="mt-5 text-[11px] font-semibold uppercase tracking-wider text-muted">{d.tag}</div>
                <h3 className="mt-1 text-lg font-semibold text-ink">{d.title}</h3>
                <p className="mt-2 flex-1 text-sm leading-relaxed text-body">{d.body}</p>
                <span className="mt-5 inline-flex items-center gap-1 text-sm font-semibold text-clay group-hover:gap-2">Open demo <ArrowRight size={15} /></span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-6 py-20">
        <div className="text-xs font-semibold uppercase tracking-wider text-clay">How it works</div>
        <div className="mt-8 grid gap-8 md:grid-cols-3">
          {[
            { icon: Upload, title: "Upload", body: "PDF, Word or text. Documents are split into sections and indexed with local models, so indexing costs nothing." },
            { icon: FileSearch, title: "Search and verify", body: "Hybrid search with reranking finds the right passage; answers and extracted values must quote real text." },
            { icon: ClipboardCheck, title: "Review and act", body: "Rules flag issues, people review, agents build checklists, and you export the result." },
          ].map((s, i) => (
            <div key={s.title} className="flex gap-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-line text-sm font-semibold text-ink">{i + 1}</span>
              <div>
                <h3 className="flex items-center gap-2 font-semibold text-ink"><s.icon size={16} className="text-clay" />{s.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-body">{s.body}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section id="quality" className="bg-navy text-white">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="text-xs font-semibold uppercase tracking-wider text-blue-300">Measured, not claimed</div>
          <div className="mt-8 grid gap-10 md:grid-cols-3">
            {STATS.map((s) => (
              <div key={s.value}>
                <div className="text-4xl font-semibold tracking-tight">{s.value}</div>
                <p className="mt-2 text-sm leading-relaxed text-white/75">{s.label}</p>
              </div>
            ))}
          </div>
          <p className="mt-10 text-xs text-white/50">Measured on public CUAD contracts (expert labels) and synthetic invoice and tender sets. Answer-quality scores are added once the full evaluation has run.</p>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-6 py-20 text-center">
        <h2 className="text-3xl font-semibold tracking-tight text-ink">See it on your own documents</h2>
        <p className="mx-auto mt-3 max-w-xl text-body">Create a free account, open a private workspace and upload a contract, invoice or tender.</p>
        <div className="mt-8 flex justify-center gap-3">
          <Link href="/signup" className="btn-primary rounded-lg px-5 py-2.5 text-sm font-semibold text-white">Get started free</Link>
          <Link href="/w/tenders/checklist" className="rounded-lg border border-line px-5 py-2.5 text-sm font-semibold text-ink hover:bg-soft">Watch the agent</Link>
        </div>
      </section>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-8 text-xs text-muted">
          <Brand />
          <p>
            Built by <a href="https://pallavijain.com" className="font-medium text-ink hover:underline">Pallavi Jain</a>, AI Architect &amp; Engineer.
            Contracts: CUAD v1, The Atticus Project (CC BY 4.0). Invoices and tenders: synthetic, fictional companies. Not legal or accounting advice.
          </p>
        </div>
      </footer>
    </div>
  );
}
