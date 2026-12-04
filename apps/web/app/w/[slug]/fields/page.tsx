"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Lock, Plus, Sparkles, Trash2 } from "lucide-react";
import { useWorkspace } from "@/components/WorkspaceContext";
import { api, fmtUsd } from "@/lib/api";

type FieldType = "text" | "date" | "money" | "number" | "boolean" | "enum" | "duration";
type Field = {
  key: string; label: string; type: FieldType; instructions: string; required: boolean;
  enum_values: string[] | null; saved?: boolean;
};
type Rule = {
  rule: "date_order" | "sum_equals" | "unique" | "outlier"; label?: string;
  before?: string; after?: string; terms?: string[]; total?: string; fields?: string[]; field?: string; group_by?: string;
};
type Schema = { fields: Field[]; checks: Rule[]; can_configure: boolean; doc_type: string };
type Doc = { id: string; title: string; status: string };

const TYPES: { value: FieldType; label: string }[] = [
  { value: "text", label: "Text" }, { value: "date", label: "Date" }, { value: "money", label: "Money" },
  { value: "number", label: "Number" }, { value: "boolean", label: "Yes / no" }, { value: "enum", label: "Choice" },
  { value: "duration", label: "Duration" },
];
const RULES: { value: Rule["rule"]; label: string; help: string }[] = [
  { value: "date_order", label: "Dates in order", help: "One date must be on or before another (e.g. start before end)." },
  { value: "sum_equals", label: "Amounts add up", help: "Some amounts must add up to a total (e.g. subtotal + tax = total)." },
  { value: "unique", label: "No duplicates", help: "No two documents share the same identifying values (e.g. supplier + invoice number)." },
  { value: "outlier", label: "Unusual amount", help: "Flag an amount far above what is typical, optionally per group (e.g. per supplier)." },
];
const NUMERIC = new Set<FieldType>(["money", "number"]);
// survives the remount that refreshing the workspace causes, so the "Saved" message stays visible
let savedNotice: string | null = null;

function toKey(label: string, taken: Set<string>) {
  let key = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "field";
  if (!/^[a-z]/.test(key)) key = `f_${key}`.slice(0, 40);
  const base = key;
  for (let n = 2; taken.has(key); n++) key = `${base.slice(0, 37)}_${n}`;
  return key;
}

function describe(r: Rule, label: (k?: string) => string) {
  if (r.rule === "date_order") return `${label(r.before)} is on or before ${label(r.after)}`;
  if (r.rule === "sum_equals") return `${(r.terms ?? []).map(label).join(" + ")} = ${label(r.total)}`;
  if (r.rule === "unique") return `No two documents share the same ${(r.fields ?? []).map(label).join(" + ")}`;
  return `${label(r.field)} is not unusually high${r.group_by ? ` for its ${label(r.group_by)}` : ""}`;
}

const refs = (r: Rule) => [r.before, r.after, r.total, r.field, r.group_by, ...(r.terms ?? []), ...(r.fields ?? [])].filter(Boolean) as string[];

/** Does the rule still make sense with these fields (all exist, with suitable types)? */
function fits(r: Rule, byKey: Record<string, Field>) {
  if (!refs(r).every((k) => byKey[k])) return false;
  const is = (k: string | undefined, ok: (t: FieldType) => boolean) => !!k && ok(byKey[k].type);
  if (r.rule === "date_order") return is(r.before, (t) => t === "date") && is(r.after, (t) => t === "date");
  if (r.rule === "sum_equals") return is(r.total, (t) => NUMERIC.has(t)) && (r.terms ?? []).every((k) => is(k, (t) => NUMERIC.has(t)));
  if (r.rule === "outlier") return is(r.field, (t) => NUMERIC.has(t));
  return true;
}

export default function FieldsPage() {
  const { slug } = useParams<{ slug: string }>();
  const { workspace, refresh } = useWorkspace();
  const [schema, setSchema] = useState<Schema | null>(null);
  const [fields, setFields] = useState<Field[]>([]);
  const [rules, setRules] = useState<Rule[]>([]);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [suggestDoc, setSuggestDoc] = useState("");
  const [draft, setDraft] = useState<Rule | null>(null);
  const [busy, setBusy] = useState<"save" | "suggest" | null>(null);
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState<string | null>(() => { const n = savedNotice; savedNotice = null; return n; });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<Schema>(`/w/${slug}/schema`).then((s) => {
      setSchema(s);
      setFields(s.fields.map((f) => ({ ...f, instructions: f.instructions ?? "", saved: true })));
      setRules(s.checks);
    }).catch((e) => setError(e.message));
    api.get<{ documents: Doc[] }>(`/w/${slug}/documents`).then((r) => {
      const ready = r.documents.filter((d) => d.status === "ready");
      setDocs(ready);
      if (ready[0]) setSuggestDoc(ready[0].id);
    }).catch(() => {});
  }, [slug]);

  const byKey = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, f])), [fields]);
  const label = (k?: string) => (k && byKey[k]?.label) || k || "?";
  const editable = !!schema?.can_configure;

  function change(next: Field[]) {
    setFields(next);
    setDirty(true);
    setNotice(null);
  }

  function update(i: number, patch: Partial<Field>) {
    const next = fields.map((f, j) => (j === i ? { ...f, ...patch } : f));
    const f = next[i];
    if (!f.saved && patch.label !== undefined) {  // new fields take their key from the label until saved
      f.key = toKey(f.label, new Set(next.filter((_, j) => j !== i).map((x) => x.key)));
    }
    if (patch.type && patch.type !== "enum") f.enum_values = null;
    // a rule that no longer fits a field's type (or a renamed new field) is dropped
    const nextByKey = Object.fromEntries(next.map((x) => [x.key, x]));
    setRules((rs) => rs.filter((r) => fits(r, nextByKey)));
    change(next);
  }

  function move(i: number, d: -1 | 1) {
    const next = [...fields];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    change(next);
  }

  function remove(i: number) {
    const key = fields[i].key;
    setRules((rs) => rs.filter((r) => !refs(r).includes(key)));
    change(fields.filter((_, j) => j !== i));
  }

  function add() {
    const taken = new Set(fields.map((f) => f.key));
    change([...fields, { key: toKey("New field", taken), label: "New field", type: "text", instructions: "", required: false, enum_values: null }]);
  }

  async function suggest() {
    if (!suggestDoc) return;
    if (fields.length > 0 && !confirm("Replace the current fields with AI suggestions? Rules that use them will be removed. Nothing is saved until you press Save.")) return;
    setBusy("suggest");
    setError(null);
    try {
      const r = await api.post<{ doc_type: string; fields: Field[]; cost_usd: number }>(`/w/${slug}/schema/suggest`, { document_id: suggestDoc });
      setRules([]);
      change(r.fields.map((f) => ({ ...f, enum_values: f.enum_values ?? null })));
      setNotice(`Claude suggested ${r.fields.length} fields for “${r.doc_type || "this document"}” (cost ${fmtUsd(r.cost_usd)}). Review them, then press Save.`);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    setError(null);
    try {
      const body = {
        fields: fields.map(({ saved: _s, ...f }) => ({ ...f, enum_values: f.type === "enum" ? f.enum_values ?? [] : null })),
        checks: rules,
      };
      const r = await api.put<{ fields: number; rules: number; checks_failed: number }>(`/w/${slug}/schema`, body);
      savedNotice = `Saved ${r.fields} fields and ${r.rules} checks. Run Extract on your documents to fill in new or changed fields.`;
      setDirty(false);
      refresh();  // reloads the workspace (and this page) so every tab sees the new fields
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  if (!schema) return <p className="text-muted">{error ?? "Loading…"}</p>;

  const dateFields = fields.filter((f) => f.type === "date");
  const numFields = fields.filter((f) => NUMERIC.has(f.type));
  const draftOk = draft && (
    (draft.rule === "date_order" && draft.before && draft.after && draft.before !== draft.after) ||
    (draft.rule === "sum_equals" && draft.total && (draft.terms ?? []).length > 0 && !(draft.terms ?? []).includes(draft.total)) ||
    (draft.rule === "unique" && (draft.fields ?? []).length >= 1 && (draft.fields ?? []).length <= 3) ||
    (draft.rule === "outlier" && draft.field)
  );
  const pick = (opts: Field[], value: string | undefined, set: (v: string) => void, placeholder: string) => (
    <select className="field py-1.5 text-sm" value={value ?? ""} onChange={(e) => set(e.target.value)}>
      <option value="">{placeholder}</option>
      {opts.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
    </select>
  );
  const multi = (opts: Field[], value: string[] = [], set: (v: string[]) => void, max?: number) => (
    <div className="flex flex-wrap gap-2">
      {opts.map((f) => {
        const on = value.includes(f.key);
        return (
          <button key={f.key} type="button" disabled={!on && max !== undefined && value.length >= max}
            onClick={() => set(on ? value.filter((k) => k !== f.key) : [...value, f.key])}
            className={`rounded-full border px-2.5 py-1 text-xs disabled:opacity-40 ${on ? "border-clay bg-clay/10 font-medium text-clay-dark" : "border-line text-body hover:bg-soft"}`}>
            {f.label}
          </button>
        );
      })}
      {opts.length === 0 && <span className="text-xs text-muted">No suitable fields yet.</span>}
    </div>
  );

  return (
    <div className="max-w-5xl space-y-6">
      {!editable && (
        <div className="card flex flex-wrap items-center gap-3 p-4 text-sm">
          <Lock size={16} className="text-muted" />
          <span className="flex-1 text-body">
            This is how the <b className="text-ink">{workspace.name}</b> workspace is configured: no code, just fields and rules.
            {workspace.is_public_demo ? " Samples are read-only." : " Only the owner can change it."}
          </span>
          <Link href="/app" className="font-semibold text-clay hover:underline">Create your own workspace →</Link>
        </div>
      )}

      {editable && (
        <div className="card p-5">
          <div className="flex flex-wrap items-center gap-3">
            <Sparkles size={18} className="text-clay" />
            <div className="min-w-0 flex-1">
              <div className="text-sm font-semibold text-ink">Suggest fields from a sample document</div>
              <div className="text-xs text-muted">Claude reads the opening pages and proposes the fields worth extracting. You review before saving.</div>
            </div>
            {docs.length > 0 ? (
              <div className="flex w-full items-center gap-2 sm:w-auto">
                <div className="w-full sm:w-64">
                  <select className="field py-1.5 text-sm" value={suggestDoc} onChange={(e) => setSuggestDoc(e.target.value)} aria-label="Sample document">
                    {docs.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
                  </select>
                </div>
                <button onClick={suggest} disabled={busy !== null} className="btn-primary shrink-0 rounded-lg px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-60">
                  {busy === "suggest" ? "Reading…" : "Suggest fields"}
                </button>
              </div>
            ) : (
              <Link href={`/w/${slug}/documents`} className="text-sm font-semibold text-clay hover:underline">Upload a document first →</Link>
            )}
          </div>
        </div>
      )}

      {notice && <p className="rounded-lg bg-clay/10 px-3 py-2 text-sm text-clay-dark">{notice}</p>}
      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

      <section>
        <div className="mb-3 flex items-end justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink">Fields ({fields.length})</h2>
            <p className="text-xs text-muted">Each field becomes a column in Extract and Compare. Instructions tell the AI exactly what to return.</p>
          </div>
          {editable && (
            <button onClick={add} disabled={fields.length >= 25} className="flex items-center gap-1 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-semibold text-ink hover:border-clay disabled:opacity-50">
              <Plus size={15} /> Add field
            </button>
          )}
        </div>
        {fields.length === 0 ? (
          <div className="card px-6 py-10 text-center text-sm text-muted">
            No fields yet. {editable ? "Add them yourself, or upload a sample document and let Claude suggest them." : ""}
          </div>
        ) : (
          <div className="space-y-2">
            {fields.map((f, i) => (
              <div key={i} className="card p-4">
                <div className="grid gap-3 md:grid-cols-[1.2fr_140px_2fr_auto]">
                  <label className="block">
                    <span className="mb-1 block text-xs text-muted">Name</span>
                    <input className="field py-1.5 text-sm" value={f.label} disabled={!editable} maxLength={60}
                      onChange={(e) => update(i, { label: e.target.value })} />
                    <span className="mt-1 block font-mono text-[11px] text-muted">{f.key}</span>
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-xs text-muted">Type</span>
                    <select className="field py-1.5 text-sm" value={f.type} disabled={!editable}
                      onChange={(e) => update(i, { type: e.target.value as FieldType })}>
                      {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                    </select>
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-xs text-muted">Instructions for the AI</span>
                    <input className="field py-1.5 text-sm" value={f.instructions} disabled={!editable} maxLength={500}
                      placeholder="e.g. The landlord's company name, as written on the first page"
                      onChange={(e) => update(i, { instructions: e.target.value })} />
                    {f.type === "enum" && (
                      <input className="field mt-2 py-1.5 text-sm" disabled={!editable}
                        value={(f.enum_values ?? []).join(", ")} placeholder="Choices, separated by commas"
                        onChange={(e) => update(i, { enum_values: e.target.value.split(",").map((s) => s.trimStart()) })} />
                    )}
                  </label>
                  <div className="flex items-end gap-1 md:flex-col md:items-end md:justify-between">
                    <label className="flex items-center gap-1.5 text-xs text-body">
                      <input type="checkbox" checked={f.required} disabled={!editable} onChange={(e) => update(i, { required: e.target.checked })} />
                      Required
                    </label>
                    {editable && (
                      <div className="flex gap-0.5">
                        <button onClick={() => move(i, -1)} disabled={i === 0} className="rounded p-1 text-muted hover:bg-soft disabled:opacity-30" aria-label="Move up"><ArrowUp size={14} /></button>
                        <button onClick={() => move(i, 1)} disabled={i === fields.length - 1} className="rounded p-1 text-muted hover:bg-soft disabled:opacity-30" aria-label="Move down"><ArrowDown size={14} /></button>
                        <button onClick={() => remove(i)} className="rounded p-1 text-muted hover:bg-soft hover:text-red-700" aria-label="Remove field"><Trash2 size={14} /></button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section>
        <div className="mb-3 flex items-end justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink">Checks ({rules.length + (fields.some((f) => f.required) ? 1 : 0)})</h2>
            <p className="text-xs text-muted">Run after every extraction and review. A failing check sends the values involved to the review queue.</p>
          </div>
          {editable && !draft && (
            <button onClick={() => setDraft({ rule: "date_order" })} disabled={fields.length === 0 || rules.length >= 14}
              className="flex items-center gap-1 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-semibold text-ink hover:border-clay disabled:opacity-50">
              <Plus size={15} /> Add check
            </button>
          )}
        </div>
        <div className="space-y-2">
          {fields.some((f) => f.required) && (
            <div className="card flex items-center gap-3 px-4 py-3 text-sm">
              <span className="rounded bg-soft px-2 py-0.5 text-[11px] font-medium text-muted">Required</span>
              <span className="text-body">{fields.filter((f) => f.required).map((f) => f.label).join(", ")} must be present</span>
            </div>
          )}
          {rules.map((r, i) => (
            <div key={i} className="card flex items-center gap-3 px-4 py-3 text-sm">
              <span className="rounded bg-soft px-2 py-0.5 text-[11px] font-medium text-muted">{RULES.find((x) => x.value === r.rule)?.label}</span>
              <span className="flex-1 text-body">{describe(r, label)}</span>
              {editable && (
                <button onClick={() => { setRules(rules.filter((_, j) => j !== i)); setDirty(true); }} className="rounded p-1 text-muted hover:bg-soft hover:text-red-700" aria-label="Remove check">
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          ))}
          {rules.length === 0 && !fields.some((f) => f.required) && !draft && (
            <div className="card px-6 py-6 text-center text-sm text-muted">No checks yet.</div>
          )}
          {draft && (
            <div className="card space-y-3 p-4">
              <div className="flex flex-wrap gap-2">
                {RULES.map((r) => (
                  <button key={r.value} type="button" onClick={() => setDraft({ rule: r.value })}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${draft.rule === r.value ? "border-clay bg-clay/5 text-clay-dark" : "border-line text-body hover:bg-soft"}`}>
                    {r.label}
                  </button>
                ))}
              </div>
              <p className="text-xs text-muted">{RULES.find((r) => r.value === draft.rule)?.help}</p>
              {draft.rule === "date_order" && (
                <div className="grid gap-2 sm:grid-cols-2">
                  {pick(dateFields, draft.before, (v) => setDraft({ ...draft, before: v }), "Earlier date…")}
                  {pick(dateFields, draft.after, (v) => setDraft({ ...draft, after: v }), "Later date…")}
                </div>
              )}
              {draft.rule === "sum_equals" && (
                <div className="space-y-2">
                  <div className="text-xs text-muted">These amounts…</div>
                  {multi(numFields.filter((f) => f.key !== draft.total), draft.terms, (v) => setDraft({ ...draft, terms: v }))}
                  <div className="text-xs text-muted">…add up to</div>
                  {pick(numFields.filter((f) => !(draft.terms ?? []).includes(f.key)), draft.total, (v) => setDraft({ ...draft, total: v }), "Total…")}
                </div>
              )}
              {draft.rule === "unique" && multi(fields, draft.fields, (v) => setDraft({ ...draft, fields: v }), 3)}
              {draft.rule === "outlier" && (
                <div className="grid gap-2 sm:grid-cols-2">
                  {pick(numFields, draft.field, (v) => setDraft({ ...draft, field: v }), "Amount…")}
                  {pick(fields.filter((f) => f.key !== draft.field), draft.group_by, (v) => setDraft({ ...draft, group_by: v || undefined }), "Compare across all documents")}
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button onClick={() => setDraft(null)} className="rounded-lg px-3 py-1.5 text-sm text-body hover:bg-soft">Cancel</button>
                <button disabled={!draftOk} onClick={() => { setRules([...rules, draft!]); setDraft(null); setDirty(true); }}
                  className="btn-primary rounded-lg px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50">Add check</button>
              </div>
            </div>
          )}
        </div>
      </section>

      {editable && (dirty || busy === "save") && (
        <div className="sticky bottom-4 flex items-center justify-end gap-3">
          <span className="rounded-lg bg-surface px-2 py-1 text-xs text-muted shadow-sm">Unsaved changes</span>
          <button onClick={save} disabled={busy !== null} className="btn-primary rounded-lg px-5 py-2 text-sm font-semibold text-white shadow-md disabled:opacity-50">
            {busy === "save" ? "Saving…" : "Save fields & checks"}
          </button>
        </div>
      )}
    </div>
  );
}
