import { Chip } from "./ui";
import { InfoTip } from "./InfoTip";

/** Tick-level detection scores as stored by eval_model.py, run_benchmarks.py and eval_lab.py. */
export interface DetectionScores {
  precision: number;
  recall: number;
  f1: number;
  roc_auc: number;
  fpr: number;
}

type Methods = Partial<Record<string, DetectionScores>>;

export interface DetectionCompareProps {
  /** `detection` from results/benchmarks.json: threshold, heuristic, temporal_gru, and `hard` with the same keys. */
  detection: Record<string, unknown>;
  /** `methods` from results/lab_eval.json (each with a `tick` block), or null when no lab evaluation exists. */
  labMethods?: Record<string, { tick?: DetectionScores }> | null;
  labLiveMethod?: string | null;
}

const LABEL: Record<string, string> = {
  threshold: "Threshold baseline",
  heuristic: "Heuristic scorer",
  temporal_gru: "Temporal GRU",
  sim_gru: "Temporal GRU (simulation model)",
  lab_gru: "Temporal GRU (lab fine-tuned)",
};

function isScores(v: unknown): v is DetectionScores {
  if (!v || typeof v !== "object") return false;
  const o = v as Record<string, unknown>;
  return ["precision", "recall", "f1", "roc_auc", "fpr"].every((k) => typeof o[k] === "number");
}

function pick(src: Record<string, unknown> | undefined, keys: string[]): Methods {
  const out: Methods = {};
  for (const k of keys) if (src && isScores(src[k])) out[k] = src[k];
  return out;
}

const f3 = (v: number) => v.toFixed(3);
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

/**
 * Precision, recall, F1, ROC-AUC and false-positive rate of every detector beside the threshold baseline,
 * per evaluation set (slides 6 and 11, roadmap 8.3 and 16.3). Values are read from the result files only.
 */
export function DetectionCompare({ detection, labMethods, labLiveMethod }: DetectionCompareProps) {
  const order = ["threshold", "heuristic", "temporal_gru"];
  const sets: { name: string; methods: Methods; inUse?: string }[] = [
    { name: "Simulation (easy)", methods: pick(detection, order), inUse: "temporal_gru" },
    { name: "Simulation (hard)", methods: pick(detection.hard as Record<string, unknown> | undefined, order), inUse: "temporal_gru" },
  ];
  if (labMethods) {
    const lab: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(labMethods)) lab[k] = v?.tick;
    sets.push({
      name: "Lab data",
      methods: pick(lab, ["threshold", "heuristic", "sim_gru", "lab_gru"]),
      inUse: labLiveMethod ?? undefined,
    });
  }
  const shown = sets.filter((s) => Object.keys(s.methods).length > 0);
  if (shown.length === 0) {
    return <div className="note" data-testid="detection-compare-empty">No detection evaluation has been stored.</div>;
  }
  return (
    <table className="tbl" style={{ marginTop: 6 }} data-testid="detection-compare">
      <thead>
        <tr>
          <th>Set</th>
          <th>Detector</th>
          <th>Precision<InfoTip term="precision" /></th>
          <th>Recall<InfoTip term="recall" /></th>
          <th>F1<InfoTip term="f1" /></th>
          <th>ROC-AUC</th>
          <th>False positives</th>
        </tr>
      </thead>
      <tbody>
        {shown.flatMap((s) =>
          Object.entries(s.methods).map(([k, m], i) => (
            <tr key={`${s.name}-${k}`} data-set={s.name} data-method={k}>
              <td className="sub">{i === 0 ? s.name : ""}</td>
              <td>
                {LABEL[k] ?? k}
                {k === "threshold" && <> <Chip tone="gray">Baseline</Chip></>}
                {k === s.inUse && <> <Chip tone="vio">In use</Chip></>}
              </td>
              <td className="mono">{f3(m!.precision)}</td>
              <td className="mono">{f3(m!.recall)}</td>
              <td className="mono">{f3(m!.f1)}</td>
              <td className="mono">{f3(m!.roc_auc)}</td>
              <td className="mono">{pct(m!.fpr)}</td>
            </tr>
          )),
        )}
      </tbody>
    </table>
  );
}
