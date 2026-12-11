"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { api, ensureSession, fmtUsd } from "@/lib/api";

type Costs = {
  by_model: { purpose: string; provider: string; model: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: string; p50_ms: number; p95_ms: number }[];
  per_day: { day: string; cost_usd: string; calls: number }[];
  answers: { answers: number; avg_cost_per_answer: string | null };
};
type Budget = { today_public_usd: number; daily_cap_usd: number; month_usd: number; monthly_cap_usd: number; session_daily_cap_usd: number };
type Call = { created_at: string; purpose: string; model: string; input_tokens: number; output_tokens: number; cost_usd: string; latency_ms: number; status: string; scope: string };
type Feedback = { workspace: string; name: string; up: number; down: number };
type Run = { id: string; label: string; metrics: Record<string, number>; cost_usd: string; created_at: string };

function Bar({ used, cap, label }: { used: number; cap: number; label: string }) {
  const pct = Math.min(100, (used / cap) * 100);
  return (
    <div className="rounded-2xl border border-line bg-surface p-4">
      <div className="flex justify-between text-sm">
        <span className="text-ink">{label}</span>
        <span>{fmtUsd(used, 2)} of {fmtUsd(cap, 2)}</span>
      </div>
      <div className="mt-2 h-2 rounded-full bg-soft">
        <div className="h-2 rounded-full bg-clay" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

const METRIC_LABELS: Record<string, string> = {
  retrieval_hit_rate: "Retrieval hit rate",
  citation_precision: "Citation precision",
  faithfulness: "Faithfulness",
  refusal_accuracy: "Refusal accuracy",
  field_accuracy: "Field accuracy",
  cost_per_answer_usd: "Cost / answer",
  p95_latency_ms: "P95 time",
};

export default function AdminPage() {
  const [costs, setCosts] = useState<Costs | null>(null);
  const [budget, setBudget] = useState<Budget | null>(null);
  const [calls, setCalls] = useState<Call[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [feedback, setFeedback] = useState<Feedback[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    ensureSession()
      .then(() =>
        Promise.all([
          api.get<Costs>("/admin/costs").then(setCosts),
          api.get<Budget>("/admin/budget").then(setBudget),
          api.get<{ calls: Call[] }>("/admin/ai-calls").then((r) => setCalls(r.calls)),
          api.get<{ runs: Run[] }>("/w/contracts/evals/runs").then((r) => setRuns(r.runs)),
          api.get<{ workspaces: Feedback[] }>("/admin/feedback").then((r) => setFeedback(r.workspaces)),
        ]),
      )
      .catch((e) => setError(e.message));
  }, []);

  const metricKeys = Array.from(new Set(runs.flatMap((r) => Object.keys(r.metrics)))).filter((k) => METRIC_LABELS[k]);

  return (
    <AppShell
      actions={<span className="text-sm font-semibold text-ink">Costs &amp; quality</span>}
      title="Costs, limits and quality"
      subtitle="Every AI call goes through one gateway that checks hard spending caps first, then records tokens, cost and response time. Quality is measured on a labelled test set built from the CUAD expert annotations."
    >
     <div className="space-y-8">
      {error && <p className="text-red-700">{error}</p>}

      {budget && (
        <section className="grid gap-4 sm:grid-cols-2">
          <Bar label="Today (public demo)" used={budget.today_public_usd} cap={budget.daily_cap_usd} />
          <Bar label="This month (everything)" used={budget.month_usd} cap={budget.monthly_cap_usd} />
        </section>
      )}

      <section>
        <h2 className="mb-3 font-semibold text-ink">Quality: measured, not claimed</h2>
        {runs.length === 0 ? (
          <p className="rounded-2xl border border-line bg-surface p-4 text-sm text-muted">No eval runs yet.</p>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-soft text-xs text-ink">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Run</th>
                  {metricKeys.map((k) => <th key={k} className="px-4 py-2.5 font-semibold">{METRIC_LABELS[k]}</th>)}
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id} className="border-t border-line">
                    <td className="px-4 py-2.5 font-medium text-ink">{r.label}</td>
                    {metricKeys.map((k) => {
                      const v = r.metrics[k];
                      const txt = v == null ? "–" : k.endsWith("_usd") ? fmtUsd(v) : k.endsWith("_ms") ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v * 100)}%`;
                      return <td key={k} className="px-4 py-2.5">{txt}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {feedback.length > 0 && (
        <section>
          <h2 className="mb-1 font-semibold text-ink">Answer feedback (last 90 days)</h2>
          <p className="mb-3 text-sm text-muted">Visitors rate answers with a thumbs up or down. Answers rated down are reviewed to find what to fix. Only the counts are shown here.</p>
          <div className="grid gap-4 sm:grid-cols-3">
            {feedback.map((f) => (
              <div key={f.workspace} className="rounded-2xl border border-line bg-surface p-4 text-sm">
                <div className="font-medium text-ink">{f.name}</div>
                <div className="mt-1 text-muted">
                  {f.up + f.down === 0 ? "No ratings yet" : <>{f.up} helpful · {f.down} not helpful</>}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="mb-3 font-semibold text-ink">Spend by model (last 30 days)</h2>
        <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-soft text-xs text-ink">
              <tr>
                {["Purpose", "Model", "Calls", "Tokens in / out", "Cost", "P50 / P95 time"].map((h) => (
                  <th key={h} className="px-4 py-2.5 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {costs?.by_model.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-3 text-muted">No AI calls yet.</td></tr>
              )}
              {costs?.by_model.map((r) => (
                <tr key={`${r.purpose}-${r.model}`} className="border-t border-line">
                  <td className="px-4 py-2.5 capitalize">{r.purpose}</td>
                  <td className="px-4 py-2.5 text-ink">{r.model}</td>
                  <td className="px-4 py-2.5">{r.calls}</td>
                  <td className="px-4 py-2.5">{Number(r.input_tokens).toLocaleString()} / {Number(r.output_tokens).toLocaleString()}</td>
                  <td className="px-4 py-2.5">{fmtUsd(r.cost_usd)}</td>
                  <td className="px-4 py-2.5">{(r.p50_ms / 1000).toFixed(1)} s / {(r.p95_ms / 1000).toFixed(1)} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {costs?.answers.avg_cost_per_answer && (
          <p className="mt-2 text-sm">Average cost per answer: <b className="text-ink">{fmtUsd(costs.answers.avg_cost_per_answer)}</b></p>
        )}
      </section>

      <section>
        <h2 className="mb-3 font-semibold text-ink">Latest AI calls</h2>
        <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="min-w-full text-left text-xs">
            <thead className="bg-soft text-ink">
              <tr>
                {["Time", "Purpose", "Model", "Tokens", "Cost", "Time taken", "Status"].map((h) => (
                  <th key={h} className="px-3 py-2 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {calls.map((c, i) => (
                <tr key={i} className="border-t border-line">
                  <td className="px-3 py-2">{new Date(c.created_at).toLocaleString()}</td>
                  <td className="px-3 py-2 capitalize">{c.purpose}{c.scope === "admin" ? " (eval)" : ""}</td>
                  <td className="px-3 py-2">{c.model}</td>
                  <td className="px-3 py-2">{c.input_tokens + c.output_tokens}</td>
                  <td className="px-3 py-2">{fmtUsd(c.cost_usd, 5)}</td>
                  <td className="px-3 py-2">{(c.latency_ms / 1000).toFixed(1)} s</td>
                  <td className={`px-3 py-2 ${c.status === "ok" ? "text-ok" : c.status === "blocked" ? "text-warn" : "text-red-700"}`}>{c.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
     </div>
    </AppShell>
  );
}
