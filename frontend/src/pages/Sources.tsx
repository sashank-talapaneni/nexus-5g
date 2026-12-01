import { Chip, DenseCard, GlassCard } from "../components/ui";
import { sources } from "../mocks";
import type { SourceStatus } from "../api/types";

const HEALTH: Record<SourceStatus["health"], { tone: "teal" | "gray" | "amber" | "rose"; text: string }> = {
  ok: { tone: "teal", text: "Available" },
  degraded: { tone: "amber", text: "Degraded" },
  down: { tone: "rose", text: "Down" },
  not_configured: { tone: "gray", text: "Not connected" },
};

const METRICS: [string, string, string, "teal" | "vio" | "gray", string][] = [
  ["CPU", "Simulated resource model", "fraction", "teal", "Measured"],
  ["Memory", "Simulated resource model", "fraction", "teal", "Measured"],
  ["Latency", "Simulated path delay", "ms", "teal", "Measured"],
  ["Packet loss", "Simulated link model", "fraction", "teal", "Measured"],
  ["Throughput", "ogstun rate (Open5GS mode)", "Mbps", "vio", "Derived"],
  ["PRB utilisation", "No radio source in lab", "fraction", "gray", "Unavailable"],
];

function Drop({ title, hint, note }: { title: string; hint: string; note: string }) {
  return (
    <DenseCard className="f1" style={{ borderStyle: "dashed" }}>
      <div className="t">{title}</div>
      <div className="drop" style={{ marginTop: 10 }}>
        <span className="t2">{hint}</span>
        <button className="btn2 sm" disabled title="Upload arrives in Stage 5">Choose file</button>
      </div>
      <div className="note" style={{ marginTop: 8 }}>{note}</div>
    </DenseCard>
  );
}

export default function Sources() {
  return (
    <>
      <div className="row">
        {sources.map((s) => {
          const h = s.active ? { tone: "teal" as const, text: "Active" } : HEALTH[s.health];
          const Card = s.active ? GlassCard : DenseCard;
          return (
            <Card key={s.source} className="f1" style={s.active ? { borderColor: "rgba(167,139,250,.6)" } : undefined}>
              <div className="row between"><span className="t">{s.label.replace(" data", "").replace(" session", "")}</span><Chip tone={s.source === "open5gs_recorded" && !s.active ? "vio" : h.tone}>{h.text}</Chip></div>
              <div className="note" style={{ marginTop: 8 }}>{s.detail}</div>
            </Card>
          );
        })}
      </div>
      <div className="row" style={{ minHeight: 290 }}>
        <Drop title="Upload telemetry" hint="Drop a CSV or JSON file" note="Checked for timestamps, node IDs, numeric values and units before anything is stored." />
        <Drop title="Upload topology" hint="Drop a topology JSON" note="Optional. The built-in 12-node blueprint is used otherwise." />
        <DenseCard className="f1">
          <div className="t">Source health</div>
          <table className="tbl" style={{ marginTop: 4 }}>
            <tbody>
              <tr><td>Collector loop</td><td className="ok">● Running, 5 s</td></tr>
              <tr><td>Frames stored</td><td className="mono">8,412</td></tr>
              <tr><td>Invalid frames rejected</td><td className="mono">0</td></tr>
              <tr><td>Last frame</td><td className="mono">14:00:12</td></tr>
              <tr><td>WebSocket clients</td><td className="mono">1</td></tr>
            </tbody>
          </table>
        </DenseCard>
      </div>
      <div className="row" style={{ minHeight: 540 }}>
        <DenseCard style={{ flex: 1.5 }}>
          <div className="row between"><span className="t">Metric availability</span><span className="sub">Nothing is hidden or invented</span></div>
          <table className="tbl" style={{ marginTop: 4 }}>
            <thead><tr><th>Metric</th><th>Source or derivation</th><th>Unit</th><th>Quality</th></tr></thead>
            <tbody>
              {METRICS.map(([m, src, unit, tone, q]) => (
                <tr key={m}><td>{m}</td><td className="sub">{src}</td><td className="mono">{unit}</td><td><Chip tone={tone}>{q}</Chip></td></tr>
              ))}
            </tbody>
          </table>
        </DenseCard>
        <DenseCard className="f1">
          <div className="row between"><span className="t">Observatory</span><Chip tone="teal">Low divergence 0.12</Chip></div>
          <div className="sub">Latency distribution: active versus shadow telemetry</div>
          <svg viewBox="0 0 330 190" width="100%" style={{ marginTop: 8 }} role="img" aria-label="Histogram of active versus shadow latency">
            <g fill="#a78bfa" opacity={0.6}>{[8, 20, 48, 84, 110, 92, 58, 28, 12, 5].map((v, i) => <rect key={i} x={i * 30 + 6} y={170 - v * 1.4} width={26} height={v * 1.4} />)}</g>
            <g fill="#fcd34d" opacity={0.45}>{[6, 16, 40, 76, 104, 98, 66, 34, 15, 6].map((v, i) => <rect key={i} x={i * 30 + 10} y={170 - v * 1.4} width={22} height={v * 1.4} />)}</g>
          </svg>
          <div className="row" style={{ gap: 14 }}>
            <span className="sub"><b style={{ color: "#a78bfa" }}>■</b> Active</span>
            <span className="sub"><b className="warn">■</b> Shadow</span>
          </div>
          <div className="note" style={{ marginTop: 8 }}>Divergence shows distribution differences. It does not prove predictions are valid or invalid.</div>
        </DenseCard>
      </div>
    </>
  );
}
