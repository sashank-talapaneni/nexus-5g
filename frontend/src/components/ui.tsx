import type { CSSProperties, ReactNode } from "react";
import type { Prediction } from "../api/types";

type Tone = "rose" | "amber" | "teal" | "vio" | "gray";

export function GlassCard({
  children,
  className = "",
  style,
  "data-testid": testId,
}: {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  "data-testid"?: string;
}) {
  return (
    <div className={`glass ${className}`} style={style} data-testid={testId}>
      {children}
    </div>
  );
}

export function DenseCard({
  children,
  className = "",
  style,
  "data-testid": testId,
}: {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  "data-testid"?: string;
}) {
  return (
    <div className={`dense ${className}`} style={style} data-testid={testId}>
      {children}
    </div>
  );
}

/** Status never relies on colour alone: the label text is always present (DECISIONS 1.2). */
export function Chip({
  tone = "gray",
  mono,
  children,
}: {
  tone?: Tone;
  mono?: boolean;
  children: ReactNode;
}) {
  return <span className={`chip ${tone}${mono ? " mono" : ""}`}>{children}</span>;
}
export const StatusBadge = Chip;

export function riskTone(score: number | null | undefined): Tone {
  if (score == null) return "gray";
  if (score >= 0.8) return "rose";
  if (score >= 0.4) return "amber";
  return "teal";
}

export function MetricTile({
  label,
  value,
  unit,
  tone,
  badge,
  info,
}: {
  label: string;
  value: string;
  unit?: string;
  tone?: "bad" | "warn" | "ok";
  badge?: ReactNode;
  /** Stage 11: an (i) InfoTip shown after the label. */
  info?: ReactNode;
}) {
  return (
    <div className="tile">
      <div className="sub">{label}{info}</div>
      <div className={`big ${tone ?? ""}`}>
        {value}
        {unit && <span className="sub"> {unit}</span>}
      </div>
      {badge}
    </div>
  );
}

/** How a KPI value was obtained. Nothing derived or substituted is shown as measured. */
export const QUALITY_TONE = { measured: "teal", derived: "amber", substituted: "vio", unavailable: "gray" } as const;
export function QualityChip({ quality }: { quality: keyof typeof QUALITY_TONE }) {
  return <span data-quality={quality}><Chip tone={QUALITY_TONE[quality]}>{quality}</Chip></span>;
}

export function CardHeader({
  title,
  right,
  mono,
}: {
  title: ReactNode;
  right?: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="row between center" style={{ gap: 8 }}>
      <span className={`t${mono ? " mono" : ""}`}>{title}</span>
      {typeof right === "string" ? <span className="sub">{right}</span> : right}
    </div>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={value === t.id}
          className={`tab${value === t.id ? " on" : ""}`}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Pass({ ok, label }: { ok: boolean; label?: string }) {
  return ok ? (
    <span className="ok">✓ {label ?? "Pass"}</span>
  ) : (
    <span className="warn">✕ {label ?? "Fail"}</span>
  );
}

export function PageTitle({ children, sub }: { children: ReactNode; sub?: ReactNode }) {
  return (
    <div>
      <h1 style={{ fontSize: 44, fontWeight: 500, margin: 0, letterSpacing: "-.02em" }}>{children}</h1>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}

/** Small SVG polyline used by sparklines and charts. Values are 0..1. */
export function Line({
  values,
  w,
  h,
  color,
  dashed,
}: {
  values: number[];
  w: number;
  h: number;
  color: string;
  dashed?: boolean;
}) {
  const pts = values
    .map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${(h - v * h).toFixed(1)}`)
    .join(" ");
  return (
    <polyline
      points={pts}
      fill="none"
      stroke={color}
      strokeWidth={2.2}
      strokeDasharray={dashed ? "5 5" : undefined}
    />
  );
}

/** "90% interval 0.97 to 1.00", or null when the score has no interval. */
export function intervalText(p: Prediction | null | undefined): string | null {
  if (!p?.interval) return null;
  const pct = Math.round(p.interval.target_coverage * 100);
  return `${pct}% interval ${p.interval.lower.toFixed(2)} to ${p.interval.upper.toFixed(2)}`;
}

/** Calibration state beside every score: calibrated, stale (labels went missing) or unavailable. */
export function CalibrationChip({ pred }: { pred: Prediction | null | undefined }) {
  const status = pred?.calibration_status ?? "unavailable";
  if (status === "calibrated") return <Chip tone="teal">Calibrated</Chip>;
  if (status === "stale") return <Chip tone="amber">Calibration stale</Chip>;
  return <Chip tone="gray">Calibration unavailable</Chip>;
}
