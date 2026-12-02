import { useState } from "react";
import { Chip, DenseCard, Line, Tabs } from "../components/ui";
import { DataState } from "../components/DataState";
import { useIncidentId } from "../components/Layout";
import { forecast001, getIncident } from "../mocks";

type Tab = "uncertainty" | "causal" | "forecast" | "provenance";
const TABS: { id: Tab; label: string }[] = [
  { id: "uncertainty", label: "Uncertainty" },
  { id: "causal", label: "Causal evidence" },
  { id: "forecast", label: "Forecast" },
  { id: "provenance", label: "Provenance" },
];

function Uncertainty({ lower, upper, score }: { lower: number; upper: number; score: number }) {
  return (
    <DenseCard style={{ minHeight: 420 }}>
      <div className="row between"><span className="t">Uncertainty</span><Chip tone="teal">Calibration active</Chip></div>
      <svg viewBox="0 0 420 110" width="100%" style={{ marginTop: 14 }} role="img" aria-label={`Risk ${score} with 90% interval ${lower} to ${upper}`}>
        <rect x={10} y={50} width={400} height={12} rx={6} fill="rgba(255,255,255,.12)" />
        <rect x={10 + lower * 400} y={44} width={(upper - lower) * 400} height={24} rx={6} fill="#fb7185" opacity={0.35} />
        <circle cx={10 + score * 400} cy={56} r={9} fill="#fb7185" />
        <g fontSize={11} fill="#b6b1d9" fontFamily="JetBrains Mono, monospace">
          <text x={10} y={90}>0</text><text x={198} y={90}>0.5</text><text x={396} y={90}>1</text>
          <text x={10 + lower * 400 - 16} y={30}>{lower}</text><text x={10 + upper * 400 - 8} y={30}>{upper}</text>
        </g>
      </svg>
      <table className="tbl">
        <tbody>
          <tr><td>Point estimate</td><td className="mono">{score.toFixed(2)}</td></tr>
          <tr><td>90% interval</td><td className="mono">{lower.toFixed(2)} to {upper.toFixed(2)}</td></tr>
          <tr><td>Calibration windows</td><td className="mono">Not measured</td></tr>
          <tr><td>Measured coverage (test)</td><td className="mono">Not measured (Stage 4)</td></tr>
        </tbody>
      </table>
      <div className="note" style={{ marginTop: 6 }}>Interval from calibration scores. Not a guarantee for the true probability of failure.</div>
    </DenseCard>
  );
}

function Causal() {
  return (
    <DenseCard style={{ minHeight: 420 }}>
      <div className="row between"><span className="t">Causal evidence</span><Chip tone="gray">Correlation plus prior</Chip></div>
      <svg viewBox="0 0 420 200" width="100%" style={{ marginTop: 6 }} role="img" aria-label="Metric chain CPU to latency to loss to throughput">
        <g stroke="#a78bfa" strokeWidth={2} fill="none"><path d="M96 100 L150 100" /><path d="M222 100 L276 100" /><path d="M348 100 L380 100" strokeDasharray="3 3" /></g>
        <g fontSize={12} fontFamily="JetBrains Mono, monospace" textAnchor="middle">
          <rect x={10} y={80} width={86} height={40} rx={12} fill="#2a2260" stroke="#c4b5fd" /><text x={53} y={105} fill="#e9e5ff">CPU</text>
          <rect x={150} y={80} width={72} height={40} rx={12} fill="#4a1226" stroke="#fb7185" /><text x={186} y={105} fill="#ffe4e6">Latency</text>
          <rect x={276} y={80} width={72} height={40} rx={12} fill="#3a2a10" stroke="#fcd34d" /><text x={312} y={105} fill="#fef3c7">Loss</text>
          <rect x={380} y={80} width={36} height={40} rx={12} fill="#2a2260" stroke="#c4b5fd" /><text x={398} y={105} fill="#e9e5ff">Tput</text>
        </g>
        <g fontSize={11} fill="#b6b1d9" fontFamily="JetBrains Mono, monospace" textAnchor="middle"><text x={123} y={76}>0.71</text><text x={249} y={76}>0.64</text></g>
      </svg>
      <div className="note">Edges are plausible relationships supported by correlation and direction priors, seen in 3 of 3 slices. They are not proof of causation.</div>
    </DenseCard>
  );
}

function ForecastCard() {
  const f = forecast001;
  const breach = (f.breaches ?? [])[0];
  return (
    <DenseCard style={{ minHeight: 420 }}>
      <div className="row between"><span className="t">Forecast</span><Chip tone="amber">{f.label}</Chip></div>
      <DataState status={f.available ? "ready" : "empty"} emptyText={f.unavailable_reason ?? "Forecast unavailable."} minHeight={160}>
        <svg viewBox="0 0 420 190" width="100%" style={{ marginTop: 6 }} role="img" aria-label="Latency history and projected values against the SLA line">
          <line x1={10} y1={50} x2={410} y2={50} stroke="#fcd34d" strokeDasharray="5 5" />
          <text x={14} y={44} fontSize={11} fill="#fde68a" fontFamily="JetBrains Mono, monospace">SLA {breach.limit} ms</text>
          <g transform="translate(10,10)">
            <Line values={[0.25, 0.27, 0.3, 0.36, 0.45, 0.55, 0.62]} w={220} h={150} color="#c4b5fd" />
            <g transform="translate(220,0)"><Line values={[0.62, 0.66, 0.7, 0.77]} w={170} h={150} color="#fb7185" dashed /></g>
          </g>
          <g fontSize={11} fill="#b6b1d9" fontFamily="JetBrains Mono, monospace"><text x={10} y={182}>now</text><text x={262} y={182}>+1 min</text><text x={330} y={182}>+3</text><text x={396} y={182}>+5</text></g>
        </svg>
        <table className="tbl">
          <tbody>
            <tr><td>Breach of slice SLA</td><td className="mono warn">~{Math.round((breach.time_to_breach_s ?? 0) / 60)} min</td></tr>
            <tr><td>Method</td><td>{f.method}</td></tr>
          </tbody>
        </table>
      </DataState>
    </DenseCard>
  );
}

function Provenance({ incidentId }: { incidentId: string }) {
  const steps: [string, string][] = [
    ["Telemetry", "Simulation, seed 42"],
    ["Normalised", "6 metrics, units checked"],
    ["Model input", "12 steps x 6 features"],
    ["Mechanism", "Sample only, no model yet"],
    ["Calibration", "Unavailable until Stage 4"],
    ["Evidence", "3 metrics, 2 edges"],
    ["Safety", "Permitted"],
  ];
  const rows = [
    ["CPU", "41%", "82%", "+41 pts", "Start of the chain", "bad"],
    ["Latency", "30 ms", "94 ms", "+213%", "CPU to latency edge (0.71)", "bad"],
    ["Packet loss", "0.5%", "8.0%", "+7.5 pts", "Latency to loss edge (0.64)", "warn"],
    ["Throughput", "80 Mbps", "38 Mbps", "-52%", "Loss to throughput edge", "bad"],
  ];
  return (
    <div className="row" style={{ minHeight: 385 }}>
      <DenseCard style={{ flex: 2 }}>
        <div className="row between"><span className="t">Signal provenance for {incidentId}</span><span className="sub">Where each result came from</span></div>
        <div className="row" style={{ marginTop: 14, gap: 6, alignItems: "stretch" }}>
          {steps.map(([a, b], i) => (
            <div className="tile f1" key={a} style={{ padding: 10 }}>
              <div className="mono" style={{ fontSize: 11, color: "#a5b4fc" }}>{i + 1}</div>
              <div style={{ fontSize: 13, fontWeight: 500, margin: "3px 0" }}>{a}</div>
              <div className="sub">{b}</div>
            </div>
          ))}
        </div>
        <div className="t" style={{ marginTop: 16, fontSize: 14 }}>What changed since baseline (13:50)</div>
        <table className="tbl" style={{ marginTop: 2 }}>
          <thead><tr><th>Metric</th><th>Baseline</th><th>Now</th><th>Change</th><th>Linked evidence</th></tr></thead>
          <tbody>
            {rows.map(([m, b, n, c, e, tone]) => (
              <tr key={m}><td>{m}</td><td className="mono">{b}</td><td className={`mono ${tone}`}>{n}</td><td className="mono">{c}</td><td className="sub">{e}</td></tr>
            ))}
          </tbody>
        </table>
        <div className="note" style={{ marginTop: 8 }}>Checkpoint hash 3fa9…c1, trained on 14 scenarios, scaler stored with checkpoint.</div>
      </DenseCard>
      <DenseCard className="f1">
        <div className="t">Attention over last 12 steps</div>
        <svg viewBox="0 0 300 80" width="100%" style={{ marginTop: 8 }} role="img" aria-label="Attention weights over the last 12 time steps">
          <g fill="#a78bfa">
            {[0.1, 0.1, 0.12, 0.12, 0.15, 0.18, 0.25, 0.4, 0.6, 0.8, 0.95, 1].map((v, i) => (
              <rect key={i} x={i * 25 + 2} y={70 - v * 64} width={19} height={v * 64} rx={3} />
            ))}
          </g>
        </svg>
        <div className="note">Attention is not a full explanation of the model. SHAP values explain the auxiliary random forest, not the GRU.</div>
      </DenseCard>
    </div>
  );
}

export default function Intelligence() {
  const [tab, setTab] = useState<Tab>("uncertainty");
  const { incidentId, select } = useIncidentId();
  const inc = getIncident(incidentId);
  const p = inc?.prediction;
  return (
    <>
      <div className="row between center">
        <Tabs label="Intelligence sections" tabs={TABS} value={tab} onChange={setTab} />
        <span className="sub">One section shows at a time. Mechanism and calibration are always labelled.</span>
      </div>
      {!inc || !p ? (
        <DenseCard>
          <DataState status="empty" emptyText="No incident selected, so there is no score to explain yet." emptyActionLabel="Open sample incident INC-001" onEmptyAction={() => select("INC-001")} minHeight={300}>
            {null}
          </DataState>
        </DenseCard>
      ) : (
        <>
          {tab === "uncertainty" && p.interval && <Uncertainty lower={p.interval.lower} upper={p.interval.upper} score={p.score} />}
          {tab === "uncertainty" && !p.interval && <DenseCard><div className="t">Calibration unavailable</div></DenseCard>}
          {tab === "causal" && <Causal />}
          {tab === "forecast" && <ForecastCard />}
          {tab === "provenance" && <Provenance incidentId={inc.id} />}
        </>
      )}
    </>
  );
}
