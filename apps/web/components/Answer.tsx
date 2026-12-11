"use client";

import { useState } from "react";
import { FileText, Info } from "lucide-react";
import type { Citation } from "@/lib/api";

/** One cited passage: the source plus which of its places a marker points to. */
export type CiteRef = Citation & { nth: number; shown: number };

const MARKER = /(\[S\d{1,2}\])/g;
const LIST_OPENING = "Closest matches found:";
const LIST_CAVEAT = /^Other documents may match too\.?/;

const SHOWN_SOURCES = 6;

/** Documents numbered 1, 2, 3… in the order the answer first cites them. The model's own numbers jump about, and
 *  two of its sources can be the same document (a passage and its extracted fields). */
function citedDocuments(text: string, citations: Citation[]): { number: Map<string, number>; docs: Citation[][] } {
  const number = new Map<string, number>();
  const docs: Citation[][] = [];
  const cited = [...text.matchAll(/\[S(\d{1,2})\]/g)].map((m) => citations.find((c) => c.n === Number(m[1])));
  for (const c of [...cited, ...citations]) {
    if (!c) continue;
    if (!number.has(c.document_id)) number.set(c.document_id, docs.push([]));
    const group = docs[number.get(c.document_id)! - 1];
    if (!group.includes(c)) group.push(c);
  }
  return { number, docs };
}

/** **bold** in an answer, shown as bold. Redactions such as *** are left alone. */
function Formatted({ text }: { text: string }) {
  const parts = text.split(/\*\*([\w£$€₹][^*]*)\*\*/g);
  return <>{parts.map((p, i) => (i % 2 ? <strong key={i} className="font-semibold text-ink">{p}</strong> : p))}</>;
}

function Chip({ label, active, title, onClick }: { label: number; active: boolean; title: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-label={`Source ${label}: ${title}`}
      className={`mx-[1px] inline-flex h-[18px] min-w-[18px] -translate-y-[1px] items-center justify-center rounded-full px-1 align-middle text-[10.5px] font-semibold leading-none transition-colors ${
        active ? "bg-clay text-white" : "bg-clay/10 text-clay-dark hover:bg-clay hover:text-white"
      }`}
    >
      {label}
    </button>
  );
}

/** The different passages cited from one document, without repeats. */
function passages(group: Citation[]) {
  const seen = new Set<string>();
  return group
    .flatMap((c) => (c.places?.length ? c.places : [{}]).map((place, nth) => ({ ...c, ...place, nth })))
    .filter((p) => {
      const id = `${p.page}|${p.quote}`;
      return !seen.has(id) && seen.add(id);
    });
}

type Props = {
  text: string;
  citations: Citation[];
  streaming: boolean;
  active: { n: number; nth: number } | null;
  onCite: (c: CiteRef) => void;
};

/** The answer text: paragraphs, real bullet lists, and each [S#] as a numbered chip that opens its own passage. */
export function AnswerBody({ text, citations, streaming, active, onCite }: Props) {
  const { number } = citedDocuments(text, citations);
  const seen: Record<number, number> = {};
  let key = 0;

  const inline = (line: string) => {
    let previous = 0; // the document of the chip just before, to show "1" and not "1 1"
    return line.split(MARKER).map((part) => {
      const m = part.match(/^\[S(\d{1,2})\]$/);
      if (!m) {
        if (part.trim()) previous = 0;
        return <Formatted key={key++} text={part} />;
      }
      const n = Number(m[1]);
      const nth = (seen[n] = (seen[n] ?? -1) + 1);
      const source = citations.find((x) => x.n === n);
      if (!source) return null; // still streaming, or a marker the server dropped
      const place = { ...source, ...source.places?.[nth] };
      const shown = number.get(source.document_id)!;
      if (shown === previous) return null; // its passage is listed on the source card
      previous = shown;
      return (
        <Chip key={key++} label={shown} active={active?.n === n && active.nth === nth}
          title={`${source.document_title}, page ${place.page}`}
          onClick={() => onCite({ ...place, nth, shown })} />
      );
    });
  };

  // group lines into paragraphs and bullet lists
  const blocks: { kind: "p" | "ul" | "label" | "note"; lines: string[] }[] = [];
  for (const raw of text.replace(/\r/g, "").split("\n")) {
    const line = raw.trimEnd();
    if (!line.trim()) { blocks.push({ kind: "p", lines: [] }); continue; }
    const bullet = line.match(/^\s*(?:[-•*]|\d+[.)])\s+(.*)$/);
    const last = blocks[blocks.length - 1];
    if (bullet) {
      if (last?.kind === "ul") last.lines.push(bullet[1]);
      else blocks.push({ kind: "ul", lines: [bullet[1]] });
    } else if (line.trim() === LIST_OPENING) blocks.push({ kind: "label", lines: [line.trim()] });
    else if (LIST_CAVEAT.test(line.trim())) blocks.push({ kind: "note", lines: [line.trim()] });
    else if (last?.kind === "p" && last.lines.length) last.lines.push(line);
    else blocks.push({ kind: "p", lines: [line] });
  }
  const visible = blocks.filter((b) => b.lines.length);

  return (
    <div className="space-y-3">
      {visible.map((b, i) => {
        const caret = streaming && i === visible.length - 1 ? "caret" : "";
        if (b.kind === "ul")
          return (
            <ul key={i} className="space-y-1.5 pl-5">
              {b.lines.map((l, j) => (
                <li key={j} className={`list-disc marker:text-muted ${j === b.lines.length - 1 ? caret : ""}`}>{inline(l)}</li>
              ))}
            </ul>
          );
        if (b.kind === "label")
          return <p key={i} className="text-xs font-semibold uppercase tracking-wide text-muted">{b.lines[0].replace(/:$/, "")}</p>;
        if (b.kind === "note")
          return (
            <p key={i} className="flex items-start gap-1.5 rounded-lg bg-soft px-3 py-2 text-[13px] text-muted">
              <Info size={14} className="mt-0.5 shrink-0" /> {inline(b.lines[0])}
            </p>
          );
        return <p key={i} className={caret}>{b.lines.map((l, j) => <span key={j}>{j > 0 && <br />}{inline(l)}</span>)}</p>;
      })}
    </div>
  );
}

/** The documents an answer cites, numbered as in the text, each with the passages it rests on. */
export function SourceList({ text, citations, active, onCite }: Omit<Props, "streaming">) {
  const [all, setAll] = useState(false);
  const { docs } = citedDocuments(text, citations);
  // keep the card of an open citation visible
  const visible = docs.map((group, i) => ({ group, shown: i + 1 }))
    .filter(({ group, shown }) => all || shown <= SHOWN_SOURCES || group.some((c) => c.n === active?.n));
  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Sources</div>
      <div className="grid gap-2 sm:grid-cols-2">
        {visible.map(({ group, shown }) => {
          const on = group.some((x) => x.n === active?.n);
          return (
            <div
              key={shown}
              className={`flex min-w-0 gap-3 rounded-xl border bg-surface p-3 transition-colors ${
                on ? "border-clay ring-1 ring-clay/30" : "border-line hover:border-clay/60"
              }`}
            >
              <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                on ? "bg-clay text-white" : "bg-clay/10 text-clay-dark"}`}>
                {shown}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex items-start gap-1.5 text-[13px] font-medium leading-snug text-ink">
                  <FileText size={13} className="mt-[3px] shrink-0 text-muted" />
                  <span className="line-clamp-2">{group[0].document_title}</span>
                </div>
                {passages(group).map((p) => (
                  <button key={`${p.n}-${p.nth}`} type="button" onClick={() => onCite({ ...p, shown })}
                    className="group mt-1.5 block w-full text-left text-xs leading-relaxed">
                    <span className="line-clamp-2 text-body group-hover:text-ink">
                      <span className="font-medium text-clay-dark group-hover:underline">Page {p.page}</span>
                      {p.quote && <> · “{p.quote.replace(/\s+/g, " ").trim()}”</>}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      </div>
      {docs.length > SHOWN_SOURCES && (
        <button type="button" onClick={() => setAll(!all)} aria-expanded={all}
          className="mt-2 text-xs font-medium text-clay-dark hover:underline">
          {all ? "Show fewer sources" : `Show all ${docs.length} sources`}
        </button>
      )}
    </div>
  );
}
