"use client";

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { AnswerBody, SourceList, type CiteRef } from "@/components/Answer";
import SourceViewer, { type SourceRef } from "@/components/SourceViewer";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api, askStream, fmtUsd, type Citation } from "@/lib/api";

type Turn = {
  question: string;
  answer: string;
  status: "streaming" | "answered" | "not_found" | "blocked" | "error";
  stage?: string;
  plan?: { question: string; document: string; sources: number }[];
  citations: Citation[];
  meta?: { answer_id?: string | null; cost_usd: number; timings: Record<string, number>; model?: string; provider?: string; saved?: boolean; original_cost_usd?: number };
  error?: string;
};

/** A hint in the question box of the shared samples. Other workspaces can hold anything, so they get a neutral one. */
const PLACEHOLDERS: Record<string, string> = {
  contracts: "Ask about renewals, liability, governing law…",
  invoices: "Ask about suppliers, amounts, due dates…",
  tenders: "Ask about deadlines, requirements, insurance…",
};

/** Was this answer useful? One rating per person; a thumbs down asks what was wrong (optional). */
function Feedback({ slug, answerId }: { slug: string; answerId: string }) {
  const [rating, setRating] = useState<"up" | "down" | null>(null);
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "asking" | "sent" | "error">("idle");

  async function send(r: "up" | "down", text?: string) {
    setRating(r);
    try {
      await api.post(`/w/${slug}/answers/${answerId}/feedback`, { rating: r, comment: text || null });
      setState(r === "down" && text === undefined ? "asking" : "sent");
    } catch {
      setState("error");
    }
  }

  const btn = (r: "up" | "down", Icon: typeof ThumbsUp, label: string) => (
    <button type="button" onClick={() => send(r)} aria-label={label} aria-pressed={rating === r} title={label}
      className={`rounded-md p-1 hover:bg-soft hover:text-ink ${rating === r ? "text-clay-dark" : "text-muted"}`}>
      <Icon size={14} fill={rating === r ? "currentColor" : "none"} />
    </button>
  );

  return (
    <div className="text-xs text-muted">
      <div className="flex items-center gap-1">
        <span className="mr-1">Was this helpful?</span>
        {btn("up", ThumbsUp, "Helpful")}
        {btn("down", ThumbsDown, "Not helpful")}
        {state === "sent" && <span className="ml-1">Thanks for the feedback.</span>}
        {state === "error" && <span className="ml-1 text-red-700">Couldn&apos;t save that. Please try again.</span>}
      </div>
      {state === "asking" && (
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); send("down", comment.trim()); }}>
          <input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} autoFocus
            placeholder="What was wrong or missing? (optional)"
            className="flex-1 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs text-ink outline-none focus:border-clay" />
          <button className="rounded-lg border border-line px-3 py-1.5 font-medium text-ink hover:border-clay">Send</button>
        </form>
      )}
    </div>
  );
}

export default function AskPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace } = useWorkspace();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState<SourceRef | null>(null);
  const [active, setActive] = useState<{ turn: number; n: number; nth: number } | null>(null);
  const lastRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // a new question goes to the top, and the answer is read from its start (newer browsers return a Promise here)
    lastRef.current?.scrollIntoView({ behavior: "smooth", block: turns.length > 1 ? "start" : "nearest" });
  }, [turns.length]);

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

  const openCitation = (turn: number) => (c: CiteRef) => {
    setActive({ turn, n: c.n, nth: c.nth });
    setSource({
      documentId: c.document_id, title: c.document_title, page: c.page, charStart: c.char_start,
      charEnd: c.char_end, quote: c.quote, label: `Source ${c.shown}`,
    });
  };

  return (
    <div className={`grid gap-5 ${source ? "lg:grid-cols-[1fr_420px]" : ""}`}>
      <section className="flex min-h-[60vh] flex-col rounded-2xl border border-line bg-surface">
        <div className="flex-1 space-y-6 overflow-y-auto p-5">
          {turns.length === 0 && (
            <p className="text-sm text-muted">
              {workspace.documents
                ? `Ask anything about the ${workspace.documents} document${workspace.documents === 1 ? "" : "s"} in this workspace. Answers cite the passages they come from.`
                : "Upload documents first, then ask about them here."}
            </p>
          )}
          {turns.map((t, i) => (
            <div key={i} ref={i === turns.length - 1 ? lastRef : undefined} className="scroll-mt-20 space-y-2">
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
                {t.answer && (
                  <AnswerBody text={t.answer} citations={t.citations} streaming={t.status === "streaming"}
                    active={active?.turn === i ? active : null} onCite={openCitation(i)} />
                )}
                {t.status === "not_found" && (
                  <div className="mt-2 text-xs text-muted">No supporting passage was found, so no answer was guessed.</div>
                )}
                {t.citations.length > 0 && t.status !== "streaming" && (
                  <div className="mt-4 border-t border-line pt-3">
                    <SourceList text={t.answer} citations={t.citations}
                      active={active?.turn === i ? active : null} onCite={openCitation(i)} />
                  </div>
                )}
                {t.meta && t.status !== "streaming" && (
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line pt-2 text-[11px] text-muted">
                    <span>
                      {t.meta.saved ? (
                        <>Saved sample answer, no AI cost now · first run: {t.meta.model ? `${t.meta.model}, ` : ""}
                          {fmtUsd(t.meta.original_cost_usd ?? 0)}, {((t.meta.timings?.total ?? 0) / 1000).toFixed(1)} s</>
                      ) : (
                        <>{t.meta.model ? `${t.meta.model} · ` : ""}
                          {fmtUsd(t.meta.cost_usd)} · {((t.meta.timings?.total ?? 0) / 1000).toFixed(1)} s</>
                      )}
                    </span>
                    {t.meta.answer_id && (t.status === "answered" || t.status === "not_found") && (
                      <Feedback slug={slug} answerId={t.meta.answer_id} />
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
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
            placeholder={(workspace.is_public_demo && PLACEHOLDERS[slug]) || "Ask a question about your documents…"}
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
