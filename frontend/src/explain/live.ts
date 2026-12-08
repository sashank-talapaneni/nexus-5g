/**
 * Live explainers (Stage 11, T101): plain sentences about the CURRENT value, built by templates from
 * data the backend already returns. No model, no new XAI method. Each result lists the figures the
 * text quotes (`numbers`), so a rephrase can be checked against them and tests can match the UI.
 */
import type { Diagnosis, Explanation, Forecast, Incident, Prediction, SafetyResult, SlaBreach } from "../api/types";

export interface Live {
  text: string;
  numbers: string[];
}

type Check = SafetyResult["checks"][number];

/** Limits from config/safety.yaml; used only when no gate result carries them. */
export const LIMITS = { confidence: 0.7, width: 0.3, blast: 4, downtime: 10 } as const;

const LABEL: Record<string, string> = {
  latency_ms: "latency",
  packet_loss: "packet loss",
  throughput_mbps: "throughput",
  cpu: "CPU",
  memory: "memory",
  prb_utilization: "PRB utilisation",
};
const name = (m: string) => LABEL[m.split(":")[0]] ?? m;
const f2 = (v: number) => v.toFixed(2);
const show = (v: number | string | boolean) => (typeof v === "boolean" ? (v ? "yes" : "no") : String(v));
/** Pull the number out of a limit such as "≤ 4" or "≥ 0.70". */
const limitNum = (limit: Check["limit"] | undefined): number | null => {
  const m = /-?\d+(\.\d+)?/.exec(String(limit ?? ""));
  return m ? Number(m[0]) : null;
};
const make = (parts: (string | false | null | undefined)[], numbers: (string | false | null | undefined)[]): Live => ({
  text: parts.filter(Boolean).join(" "),
  numbers: [...new Set(numbers.filter((n): n is string => !!n))],
});

export function intervalWidth(p: Pick<Prediction, "interval"> | null | undefined): number | null {
  return p?.interval ? p.interval.upper - p.interval.lower : null;
}

/** Risk score of a node right now. */
export function explainRisk(score: number | null | undefined, node: string | null | undefined, mechanism?: string | null): Live | null {
  if (score == null) return null;
  const s = f2(score);
  const level = score >= 0.6 ? "high: the recent window looks like a fault" : score >= 0.35 ? "elevated: worth watching" : "low: the recent window looks normal";
  return make(
    [`Risk ${s}${node ? ` on ${node}` : ""} is ${level}.`, mechanism ? `It was produced by ${mechanism}.` : null, "It describes the last window, not the future."],
    [s, node ?? null],
  );
}

/** Conformal interval of a score, its width against the 0.30 gate limit. */
export function explainInterval(p: Prediction | null | undefined, maxWidth: number = LIMITS.width): Live | null {
  if (!p?.interval) return null;
  const { lower, upper, target_coverage } = p.interval;
  const w = upper - lower;
  const pct = Math.round(target_coverage * 100);
  const ok = w <= maxWidth + 1e-9;
  return make(
    [
      `The ${pct}% interval runs from ${f2(lower)} to ${f2(upper)}, so its width is ${f2(w)}.`,
      ok ? `That is within the ${f2(maxWidth)} limit, so the uncertainty check passes.` : `That is wider than the ${f2(maxWidth)} limit, so the uncertainty check fails and a person decides.`,
      "Coverage is an average over held-out windows, not a guarantee for this one.",
    ],
    [`${pct}%`, f2(lower), f2(upper), f2(w), f2(maxWidth)],
  );
}

/** Reasoner confidence against the gate minimum. */
export function explainConfidence(d: Pick<Diagnosis, "confidence">, min: number = LIMITS.confidence): Live {
  const c = f2(d.confidence);
  const ok = d.confidence + 1e-9 >= min;
  return make(
    [
      `The reasoner reports confidence ${c}.`,
      ok ? `That meets the ${f2(min)} minimum, so the confidence check passes.` : `That is below the ${f2(min)} minimum, so the confidence check fails.`,
      "It is the reasoner's own estimate and is not calibrated.",
    ],
    [c, f2(min)],
  );
}

/** One safety check, in words, with its numbers. */
export function explainCheck(c: Check): Live {
  const v = show(c.value);
  const lim = show(c.limit);
  const verdict = c.passed ? "passes" : "fails";
  const n = limitNum(c.limit);
  let detail: string | null = null;
  if (c.name === "Blast radius" && typeof c.value === "number" && n != null)
    detail = c.passed
      ? `The action would touch ${c.value} components, within the limit of ${n}.`
      : `The action would touch ${c.value} components, more than the limit of ${n}, so it is escalated.`;
  else if (c.name === "Uncertainty" && typeof c.value === "number" && n != null)
    detail = c.passed ? `The interval width ${f2(c.value)} is within ${f2(n)}.` : `The interval width ${f2(c.value)} is wider than ${f2(n)}.`;
  else if (c.name === "Uncertainty") detail = "No calibrated interval exists, so the width was not evaluated.";
  else if (c.name === "Confidence" && typeof c.value === "number" && n != null)
    detail = c.passed ? `Confidence ${f2(c.value)} meets the minimum ${f2(n)}.` : `Confidence ${f2(c.value)} is below the minimum ${f2(n)}.`;
  return make(
    [`${c.name} ${verdict}: value ${v}, limit ${lim}.`, detail, c.reason ? `Gate says: ${c.reason}.` : null],
    [v, lim, n != null ? String(n) : null],
  );
}

/** Permitted or escalated, naming the failing checks and their numbers. */
export function explainDecision(g: SafetyResult): Live {
  const failing = g.checks.filter((c) => !c.passed);
  if (!failing.length)
    return make(
      [`All ${g.checks.length} safety checks passed for ${g.action}, so the action is permitted for simulation.`, "Nothing is applied to a real network."],
      [String(g.checks.length), g.action],
    );
  const parts = failing.map((c) => `${c.name} (value ${show(c.value)}, limit ${show(c.limit)})`);
  return make(
    [
      `Escalated to human review because ${failing.length === 1 ? "one check failed" : `${failing.length} checks failed`}: ${parts.join("; ")}.`,
      `${g.action} is not simulated; a person decides what happens next.`,
    ],
    [g.action, ...failing.flatMap((c) => [show(c.value), show(c.limit)])],
  );
}

/** Causal parents of the abnormal metrics, from the learned edges in the evidence or the explanation. */
export function causalParents(d: Diagnosis, e?: Explanation | null): string[] {
  const out: string[] = [];
  for (const x of d.evidence_items ?? []) {
    if (x.kind !== "causal") continue;
    const m = /Learned edge (.+?)\s*(?:->|→)\s*(.+?)(?: \(|:|$)/.exec(x.text);
    if (m) out.push(`${name(m[1])} → ${name(m[2])}`);
  }
  if (!out.length && e) {
    const abnormal = new Set((e.abnormal_metrics ?? []).map((m) => m.metric));
    for (const r of e.relevant_edges ?? []) if (abnormal.has(r.effect_metric)) out.push(`${name(r.cause_metric)} → ${name(r.effect_metric)}`);
  }
  return [...new Set(out)].slice(0, 3);
}

/** Index (1-based) and weight of the strongest attention step. */
export function attentionPeak(e?: Explanation | null): { step: number; weight: number; of: number } | null {
  const steps = e?.attention?.steps ?? [];
  if (!steps.length) return null;
  let best = 0;
  steps.forEach((s, i) => {
    if (s.weight > steps[best].weight) best = i;
  });
  return { step: best + 1, weight: steps[best].weight, of: steps.length };
}

export function topShap(e?: Explanation | null, k = 3) {
  return [...(e?.aux_model?.top_features ?? [])].sort((a, b) => Math.abs(b.shap) - Math.abs(a.shap)).slice(0, k);
}

/** The diagnosis card: what was found, from which metrics, and what backs it. */
export function explainDiagnosis(inc: Incident, d: Diagnosis, e?: Explanation | null): Live {
  const nums: string[] = [d.affected_node, f2(d.confidence)];
  const metrics = [...(d.abnormal_metrics ?? [])]
    .filter((m) => m.z != null)
    .sort((a, b) => Math.abs(b.z!) - Math.abs(a.z!))
    .slice(0, 3);
  const mtxt = metrics.map((m) => {
    const z = m.z!.toFixed(1);
    nums.push(z);
    return `${name(m.metric)} ${m.z! > 0 ? "up" : "down"} ${z} standard deviations`;
  });
  const shap = topShap(e);
  const stxt = shap.map((f) => {
    const s = `${f.shap > 0 ? "+" : ""}${f.shap.toFixed(3)}`;
    nums.push(s);
    return `${f.feature} (${s})`;
  });
  const peak = attentionPeak(e);
  if (peak) nums.push(String(peak.step), String(peak.of));
  const parents = causalParents(d, e);
  const who = d.provider === "llm" ? (d.provider_label ?? "the local model") : "the offline rules";
  return make(
    [
      `${who} points at ${d.affected_node}${d.fault_type ? ` with ${d.fault_type.replace("_", " ")}` : ""}, confidence ${f2(d.confidence)} (not calibrated).`,
      mtxt.length ? `Strongest symptoms: ${mtxt.join(", ")}.` : null,
      stxt.length ? `Top SHAP features of the auxiliary forest: ${stxt.join(", ")}.` : null,
      peak ? `GRU attention peaks at step ${peak.step} of ${peak.of}.` : null,
      parents.length ? `Learned edges behind it: ${parents.join(", ")} (plausible, not proven causal).` : null,
      inc.safety_result ? `The safety gate then ${inc.safety_result.decision === "permitted" ? "permitted" : "escalated"} ${d.recommended_action}.` : null,
    ],
    nums,
  );
}

const unit = (m: string, v: number) => (["packet_loss", "prb_utilization", "cpu", "memory"].includes(m) ? `${(v * 100).toFixed(1)}%` : `${v.toFixed(1)}${m === "latency_ms" ? " ms" : ""}`);

/** One SLA row: how long until the trend crosses the limit. */
export function explainBreach(b: SlaBreach): Live {
  const lim = unit(b.metric, b.limit);
  if (b.breached_now) {
    const now = b.current_value != null ? unit(b.metric, b.current_value) : null;
    return make([`${name(b.metric)} is ${now ? `${now} now, ` : ""}already beyond its SLA limit of ${lim}.`], [now, lim]);
  }
  if (b.time_to_breach_s == null)
    return make([`On the current trend ${name(b.metric)} stays inside its SLA limit of ${lim} for the forecast horizon.`], [lim]);
  const t = String(Math.round(b.time_to_breach_s));
  return make([`If the recent trend continues, ${name(b.metric)} crosses its SLA limit of ${lim} in about ${t} s.`, "This is an estimate from the trend, not a prediction of a fault."], [lim, t]);
}

/** Forecast card: method, data used, and the nearest projected breach. */
export function explainForecast(f: Forecast): Live {
  if (!f.available) return make([`No forecast for ${f.node_id}: ${f.unavailable_reason ?? "not enough regular samples"}.`], [f.node_id]);
  const pts = String(f.history_points);
  const soonest = [...(f.breaches ?? [])]
    .filter((b) => b.breached_now || b.time_to_breach_s != null)
    .sort((a, b) => (a.breached_now ? 0 : a.time_to_breach_s!) - (b.breached_now ? 0 : b.time_to_breach_s!))[0];
  const b = soonest ? explainBreach(soonest) : null;
  return make(
    [
      `Forecast for ${f.node_id} uses ${f.method} over the last ${pts} samples.`,
      b ? b.text : `No ${f.sla_slice ?? "slice"} SLA breach is projected in the next 5 minutes.`,
      "It extends the recent trend; it does not predict that a fault will happen.",
    ],
    [f.node_id, pts, ...(b?.numbers ?? [])],
  );
}

/** Attention strip on Intelligence. */
export function explainAttention(e: Explanation): Live | null {
  const p = attentionPeak(e);
  if (!p) return null;
  const w = p.weight.toFixed(3);
  return make([`The GRU put the most weight (${w}) on step ${p.step} of the last ${p.of}.`, p.step >= p.of - 2 ? "That is recent, so the change is fresh." : "That is earlier in the window, so the change started a while ago.", "Attention is a hint, not a full explanation."], [w, String(p.step), String(p.of)]);
}

/** SHAP table on Intelligence. */
export function explainShap(e: Explanation): Live | null {
  const top = topShap(e);
  if (!top.length || !e.aux_model) return null;
  const items = top.map((f) => `${f.feature} ${f.shap > 0 ? "+" : ""}${f.shap.toFixed(3)}`);
  const s = f2(e.aux_model.score);
  return make([`The auxiliary forest scores ${s}; the features that pushed it most are ${items.join(", ")}.`, "Positive pushes toward fault. This explains the forest, not the GRU."], [s, ...top.map((f) => `${f.shap > 0 ? "+" : ""}${f.shap.toFixed(3)}`)]);
}
