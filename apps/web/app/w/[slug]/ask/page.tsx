"use client";

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { api, askStream, fmtUsd, type Citation } from "@/lib/api";

type Turn = {
  question: string;
  answer: string;
  status: "streaming" | "answered" | "not_found" | "blocked" | "error";
  stage?: string;
  plan?: { question: string; document: string; sources: number }[];
  citations: Citation[];
  meta?: { cost_usd: number; timings: Record<string, number>; model?: string; provider?: string; saved?: boolean; original_cost_usd?: number };
  error?: string;
};

const SAMPLES: Record<string, string[]> = {
  contracts: [
    "Which agreements are governed by New York law?",
    "Which contracts renew automatically, and how much notice is needed to stop the renewal?",
    "What is the liability cap in the Pareteum hosting agreement?",
    "Can either party terminate the Bellring Brands manufacturing agreement for convenience?",
    "What exclusivity does the Fuse Medical distributor agreement grant?",
    "What is the CEO's salary at Audible?",
  ],
  invoices: [
    "Which invoices from Kestrel Logistics are due in September?",
    "What did we pay Quillon IT Solutions for managed IT support?",
    "What currency does Quillon IT Solutions invoice in?",
    "Was Tidewell Cleaning Services invoice TID-2026003 sent twice?",
  ],
  tenders: [
    "Which tenders require ISO 27001 or Cyber Essentials certification?",
    "Compare the submission deadlines of all four tenders",
    "What insurance does Riverside Borough Council require?",
    "Which supplier should win the Westlake website tender?",
  ],
};

/** **bold** in an answer, shown as bold. Redactions such as *** are left alone. */
function Formatted({ text }: { text: string }) {
  const parts = text.split(/\*\*([\w£$€][^*]*)\*\*/g);
  return <>{parts.map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : p))}</>;
}

/** Render answer text with [S1] markers as clickable chips. Each opens the passage behind its own sentence. */
function AnswerText({ text, citations, onCite }: { text: string; citations: Citation[]; onCite: (c: Citation) => void }) {
  const parts = text.split(/(\[S\d{1,2}\])/g);
  const seen: Record<number, number> = {};
  return (
    <>
      {parts.map((p, i) => {
        const m = p.match(/^\[S(\d{1,2})\]$/);
        if (!m) return <Formatted key={i} text={p} />;
        const n = Number(m[1]);
        const nth = (seen[n] = (seen[n] ?? -1) + 1);
        const source = citations.find((x) => x.n === n);
        const c = source && { ...source, ...source.places?.[nth] };
        return c ? (
          <button
            key={i}
            onClick={() => onCite(c)}
            className="mx-0.5 rounded-md bg-clay/10 px-1.5 py-0.5 align-baseline text-xs font-semibold text-clay-dark hover:bg-clay/20"
            title={`${c.document_title}, page ${c.page}`}
          >
            {m[1]}
          </button>
        ) : (
          <span key={i} className="text-xs text-muted">{p}</span>
        );
      })}
    </>
  );
}

export default function AskPage() {
  const { slug } = useParams<{ slug: string }>();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState<SourceRef | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); // newer browsers return a Promise here
  }, [turns]);

  const update = (fn: (t: Turn) => Turn) => setTurns((ts) => [...ts.slice(0, -1), fn(ts[ts.length - 1])]);

  async function submit(q: string) {
    q = q.trim();
    if (!q || busy) return;
    setBusy(true);
    setQuestion("");
    setTurns((ts) => [...ts, { question: q, answer: "", status: "streaming", stage: "searching", citations: [] }]);
    try {
      for await (const ev of askStream(slug, q)) {
        if (ev.event === "stage") update((t) => ({ ...t, stage: ev.data.stage }));
        else if (ev.event === "plan") update((t) => ({ ...t, plan: ev.data.steps }));
        else if (ev.event === "token") update((t) => ({ ...t, answer: t.answer + ev.data.text }));
        else if (ev.event === "citations") update((t) => ({ ...t, citations: ev.data.citations }));
        else if (ev.event === "error") update((t) => ({ ...t, error: ev.data.message }));
        else if (ev.event === "done")
          update((t) => ({
            ...t,
            status: ev.data.status,
            answer: ev.data.status === "answered" ? ev.data.answer : t.error ?? ev.data.answer,
            citations: ev.data.citations ?? t.citations,
            meta: ev.data,
          }));
      }
    } catch (e: any) {
      update((t) => ({ ...t, status: "error", error: e.message, answer: e.message }));
    } finally {
      setBusy(false);
    }
  }

  const openCitation = (c: Citation) =>
    setSource({
      documentId: c.document_id, title: c.document_title, page: c.page, charStart: c.char_start,
      charEnd: c.char_end, quote: c.quote, label: `Source ${c.n}`,
    });

  return (
    <div className={`grid gap-5 ${source ? "lg:grid-cols-[1fr_420px]" : ""}`}>
      <section className="flex min-h-[60vh] flex-col rounded-2xl border border-line bg-surface">
        <div className="flex-1 space-y-6 overflow-y-auto p-5">
          {turns.length === 0 && (
            <div>
              <p className="text-sm text-muted">Try a question, or write your own:</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {(SAMPLES[slug] ?? SAMPLES[slug.replace(/^my-([a-z]+)-.*$/, "$1")] ?? SAMPLES.contracts).map((s) => (
                  <button
                    key={s}
                    onClick={() => submit(s)}
                    className="rounded-full border border-line bg-paper px-3 py-1.5 text-left text-sm text-ink hover:border-clay"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {turns.map((t, i) => (
            <div key={i} className="space-y-2">
              <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-navy px-4 py-2 text-sm text-white">
                {t.question}
              </div>
              <div className="max-w-[92%] rounded-2xl rounded-bl-sm border border-line bg-paper px-4 py-3 text-[15px] leading-relaxed text-ink">
                {t.plan && (
                  <div className="mb-3 rounded-xl border border-line bg-surface px-3 py-2 text-xs">
                    <div className="mb-1 font-semibold text-ink">Plan: searched in {t.plan.length} steps</div>
                    <ol className="list-decimal space-y-0.5 pl-4 text-body">
                      {t.plan.map((p, j) => (
                        <li key={j}>{p.question} <span className="text-muted">({p.sources} source{p.sources === 1 ? "" : "s"})</span></li>
                      ))}
                    </ol>
                  </div>
                )}
                {t.status === "streaming" && !t.answer && (
                  <span className="text-sm text-muted">
                    {t.stage === "writing" ? "Writing the answer from the best sources…"
                      : t.stage === "planning" ? "Planning: splitting the question into searches…" : "Searching the documents…"}
                  </span>
                )}
                <span className={`whitespace-pre-wrap ${t.status === "streaming" && t.answer ? "caret" : ""}`}>
                  <AnswerText text={t.answer} citations={t.citations} onCite={openCitation} />
                </span>
                {t.status === "not_found" && (
                  <div className="mt-2 text-xs text-muted">No supporting passage was found, so no answer was guessed.</div>
                )}
                {t.citations.length > 0 && t.status !== "streaming" && (
                  <div className="mt-3 flex flex-wrap gap-2 border-t border-line pt-3">
                    {t.citations.map((c) => (
                      <button
                        key={c.n}
                        onClick={() => openCitation(c)}
                        className="rounded-lg border border-line bg-surface px-2.5 py-1 text-left text-xs hover:border-clay"
                      >
                        <span className="font-semibold text-clay">{c.n}</span> {c.document_title} · p.{c.page}
                      </button>
                    ))}
                  </div>
                )}
                {t.meta && t.status !== "streaming" && (
                  <div className="mt-2 text-[11px] text-muted">
                    {t.meta.saved ? (
                      <>Saved sample answer, no AI cost now · first run: {t.meta.model ? `${t.meta.model}, ` : ""}
                        {fmtUsd(t.meta.original_cost_usd ?? 0)}, {((t.meta.timings?.total ?? 0) / 1000).toFixed(1)} s</>
                    ) : (
                      <>{t.meta.model ? `${t.meta.model} · ` : ""}
                        {fmtUsd(t.meta.cost_usd)} · {((t.meta.timings?.total ?? 0) / 1000).toFixed(1)} s</>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={endRef} />
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit(question);
          }}
          className="flex gap-2 border-t border-line p-3"
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={600}
            placeholder="Ask about renewals, liability, governing law…"
            className="flex-1 rounded-xl border border-line bg-paper px-4 py-2.5 text-sm outline-none focus:border-clay"
          />
          <button disabled={busy} className="btn-primary rounded-xl px-5 text-sm font-semibold text-white disabled:opacity-50">
            {busy ? "…" : "Ask"}
          </button>
        </form>
      </section>
      {source && (
        <div className="h-[70vh] lg:sticky lg:top-20">
          <SourceViewer slug={slug} source={source} onClose={() => setSource(null)} />
        </div>
      )}
    </div>
  );
}
