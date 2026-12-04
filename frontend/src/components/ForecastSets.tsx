/** Held-out forecast results per evaluation set (results/forecast_eval.json), used by two pages. */
interface ForecastSet {
  horizons: Record<string, { improvement_vs_persistence_pct: number }>;
  time_to_breach?: { share_within_60s: number; within_60s: number; cases: number };
}
interface ForecastPair {
  controlled?: ForecastSet;
  mixed?: ForecastSet;
}
export interface ForecastEval extends ForecastPair {
  previous_seeds?: ForecastPair;
  hard?: ForecastPair;
}

const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(0)}%`;
const HORIZONS = [["60", "+1 min"], ["180", "+3 min"], ["300", "+5 min"]] as const;

export function ForecastSetsTable({ forecast }: { forecast: ForecastEval }) {
  const sets: { label: string; set?: ForecastSet; breach: boolean }[] = [
    { label: "Easy, fresh seeds", set: forecast.controlled, breach: true },
    { label: "Easy, Stage 4 seeds", set: forecast.previous_seeds?.controlled, breach: true },
    { label: "Hard", set: forecast.hard?.controlled, breach: true },
    { label: "Lab data", breach: false },
    { label: "Abrupt faults", set: forecast.mixed, breach: false },
  ];
  const abrupt = Object.values(forecast.mixed?.horizons ?? {}).map((h) => h.improvement_vs_persistence_pct);
  return (
    <>
      <table className="tbl" style={{ marginTop: 6 }} data-testid="forecast-sets">
        <thead>
          <tr>
            <th>Horizon</th>
            {sets.map((s) => <th key={s.label}>{s.label}</th>)}
            <th>Target</th>
          </tr>
        </thead>
        <tbody>
          {HORIZONS.map(([h, label]) => (
            <tr key={h}>
              <td>{label}</td>
              {sets.map((s) => {
                const gain = s.set?.horizons[h]?.improvement_vs_persistence_pct;
                return <td key={s.label} className="mono">{gain == null ? "n/a" : signed(gain)}</td>;
              })}
              <td className="mono">≥ 10%</td>
            </tr>
          ))}
          <tr>
            <td>Time to breach within 60 s</td>
            {sets.map((s) => {
              const ttb = s.breach ? s.set?.time_to_breach : undefined;
              return (
                <td key={s.label} className="mono">
                  {ttb ? (
                    <>
                      {(ttb.share_within_60s * 100).toFixed(0)}%
                      <div className="sub">{ttb.within_60s}/{ttb.cases}</div>
                    </>
                  ) : "n/a"}
                </td>
              );
            })}
            <td className="mono">≥ 70%</td>
          </tr>
        </tbody>
      </table>
      <div className="note" style={{ marginTop: 6 }}>
        MAE improvement over holding the last value. All columns but the last are gradual degradations.{" "}
        {abrupt.length > 0 &&
          `On abrupt faults the forecast is ${signed(Math.min(...abrupt))} to ${signed(Math.max(...abrupt))} against that baseline: a step cannot be anticipated. `}
        Lab data: the forecast has not been measured.
      </div>
    </>
  );
}
