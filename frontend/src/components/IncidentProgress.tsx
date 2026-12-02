import { Link } from "react-router-dom";
import type { Incident } from "../api/types";

type StepState = "done" | "now" | "todo" | "warn";

/** Where an incident is in its lifecycle, read from the real incident record (never invented). */
export function progressSteps(inc: Incident): { key: string; label: string; state: StepState }[] {
  const diagnosed = !!inc.diagnosis;
  const gated = !!inc.safety_result;
  const escalated = inc.safety_result?.decision === "escalated";
  const simulated = !!inc.simulation;
  const resolved = inc.status === "resolved" || inc.status === "closed";
  return [
    { key: "detected", label: "Detected", state: "done" },
    { key: "diagnosed", label: "Diagnosed", state: diagnosed ? "done" : "now" },
    { key: "gate", label: "Safety gate", state: gated ? "done" : diagnosed ? "now" : "todo" },
    {
      key: "outcome",
      label: escalated ? "Escalated to human review" : simulated ? "Action simulated" : "Outcome",
      state: escalated ? "warn" : simulated ? "done" : gated ? "now" : "todo",
    },
    { key: "cleared", label: "Cleared", state: resolved ? "done" : "todo" },
  ];
}

const MARK: Record<StepState, string> = { done: "✓", now: "…", todo: "○", warn: "!" };

export function IncidentProgress({ incident }: { incident: Incident }) {
  const steps = progressSteps(incident);
  return (
    <div className="row center" style={{ gap: 6, flexWrap: "wrap" }} aria-label="Incident progress" data-testid="incident-progress">
      {steps.map((s, i) => (
        <span key={s.key} className="row center" style={{ gap: 6 }} data-step={s.key} data-state={s.state}>
          {i > 0 && <span className="sub" aria-hidden="true">›</span>}
          <span className={`chip ${s.state === "done" ? "teal" : s.state === "warn" ? "amber" : s.state === "now" ? "vio" : "gray"}`}>
            {MARK[s.state]} {s.label}
          </span>
        </span>
      ))}
      <Link className="sub" to={`/diagnosis?incident=${incident.id}`} style={{ marginLeft: 6 }}>
        Open diagnosis
      </Link>
    </div>
  );
}
