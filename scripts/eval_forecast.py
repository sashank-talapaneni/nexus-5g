"""Forecast evaluation against last-value persistence and time-to-breach accuracy (Stage 4).

Run:  cd backend; uv run python ../scripts/eval_forecast.py
All fit parameters were fixed on development seeds 1-8 (--dev). Held-out sets:
  fresh       seeds 9501-9503, first used for the Stage 8 numbers (the headline result)
  previous    seeds 9101-9103, the Stage 4 set, kept so old and new can be compared
  hard        seeds 29101-29103 seen through the hard family (noise, missing values, drift)
Each is made of:
  controlled: slow, gradual degradations (ramp 60-120 ticks) injected on every node. Time to
              breach is scored only where the degradation peaks at >= 1.25x the SLA limit (so the
              breach happens mid-ramp) and the forecast is issued with 24 samples of degradation
  mixed:      the standard held-out step-fault scenarios used for detection (abrupt faults), where
              a trend cannot anticipate a step; reported so the limit is visible
Forecast error is pooled over latency_ms, packet_loss and prb_utilization, each divided by the
node's slice SLA limit so units are comparable. Detection AUC is not used here.
"""

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_sla, load_topology  # noqa: E402
from app.detect.evalkit import INTERVAL_S, make_scenarios  # noqa: E402
from app.detect.windows import FEATURES  # noqa: E402
from app.ml import forecast as fc  # noqa: E402
from app.schemas.enums import FaultType  # noqa: E402
from app.sim.engine import Simulator  # noqa: E402
from app.sim.hard import HardProfile, HardSimulator  # noqa: E402

FRESH_SEEDS = [9501, 9502, 9503]
PREVIOUS_SEEDS = [9101, 9102, 9103]
HARD_SEEDS = [29101, 29102, 29103]

T0 = datetime(2026, 1, 1, tzinfo=UTC)
SLA_FIELDS = {m: f for m, (f, _a) in fc.SLA_METRICS.items()}
HORIZON_TICKS = {h: round(h / INTERVAL_S) for h in fc.HORIZONS_S}
PEAK_FACTOR = (
    1.25  # a controlled breach happens mid-ramp: the degradation peaks well above the limit
)
DEGRADATIONS = [  # (fault kind, severity range)
    ("latency_spike", (0.6, 1.0)),
    ("congestion", (0.7, 1.0)),
    ("packet_loss", (0.8, 1.0)),
]


def run_series(topo, seed, fault=None, ticks=200, hard=False):
    common = {"seed": seed, "interval_s": INTERVAL_S, "start": T0}
    if hard:
        import random

        rng = random.Random(f"hard-forecast|{seed}")
        profile = HardProfile(
            noise=rng.choice((2.0, 3.0)),
            drift=round(rng.uniform(0.05, 0.20), 3),
            burst_rate=round(rng.uniform(0.01, 0.04), 3),
        )
        sim = HardSimulator(topo, profile=profile, **common)
    else:
        sim = Simulator(topo, **common)
    if fault:
        sim.inject(
            FaultType(fault["kind"]),
            fault["node"],
            fault["severity"],
            fault["duration_ticks"] * INTERVAL_S,
            start_tick=fault["start"],
            ramp_up_ticks=fault.get("ramp"),
        )
    series = {n.id: {m: [] for m in FEATURES} for n in topo.nodes}
    for _ in range(ticks):
        for f in sim.step():
            for m in FEATURES:
                series[f.node_id][m].append(getattr(f.metrics, m).value)
    return series


def controlled_cases(topo, seeds):
    import random

    cases = []
    for seed in seeds:
        for kind, (lo, hi) in DEGRADATIONS:
            for node in topo.nodes:
                rng = random.Random(f"{seed}|{kind}|{node.id}")
                cases.append(
                    (
                        seed * 100 + len(cases) % 97,
                        {
                            "kind": kind,
                            "node": node.id,
                            "severity": round(rng.uniform(lo, hi), 3),
                            "start": rng.randint(30, 40),
                            "ramp": rng.randint(60, 120),
                            "duration_ticks": 300,
                        },
                    )
                )
    return cases


def ts_list(n):
    return [T0 + timedelta(seconds=INTERVAL_S * i) for i in range(n)]


def evaluate(cases, topo, sla, cfg, *, label, ticks, with_ttb, hard=False):
    slice_of = {n.id: n.slice_id for n in topo.nodes}
    err = {h: {"trend": [], "persist": []} for h in fc.HORIZONS_S}
    per_metric = {h: {m: {"trend": [], "persist": []} for m in FEATURES} for h in fc.HORIZONS_S}
    ttb_cases, within, old_within = 0, 0, 0
    by_metric: dict[str, list[int]] = {}
    ttb_detail = []
    for seed, fault in cases:
        series = run_series(topo, seed, fault, ticks, hard)
        nodes = [fault["node"]] if (fault and with_ttb) else list(series)
        for node in nodes:
            s = series[node]
            limits = sla.slices[slice_of[node]]
            ts = ts_list(ticks)
            for origin in range(35, ticks - max(HORIZON_TICKS.values()), 6):
                lo = origin - fc.FIT_POINTS + 1
                if lo < 0:
                    continue
                win = {m: s[m][lo : origin + 1] for m in FEATURES}
                f = fc.make_forecast(
                    node,
                    slice_of[node],
                    ts[lo : origin + 1],
                    win,
                    sla=sla,
                    cfg=cfg,
                    baseline=None,
                    generated_at=ts[origin],
                )
                if not f.available:
                    continue
                proj = {(p.horizon_s, p.metric): p.projected_value for p in f.points}
                for h, k in HORIZON_TICKS.items():
                    for m in FEATURES:
                        truth = s[m][origin + k]
                        last = s[m][origin]
                        if truth is None or last is None or (h, m) not in proj:
                            continue
                        per_metric[h][m]["trend"].append(abs(proj[(h, m)] - truth))
                        per_metric[h][m]["persist"].append(abs(last - truth))
                        if m in SLA_FIELDS:
                            lim = getattr(limits, SLA_FIELDS[m])
                            err[h]["trend"].append(abs(proj[(h, m)] - truth) / lim)
                            err[h]["persist"].append(abs(last - truth) / lim)
        if with_ttb:
            node = fault["node"]
            lim_all = sla.slices[slice_of[node]]
            for metric, field in SLA_FIELDS.items():
                limit = getattr(lim_all, field)
                v = [x if x is not None else 0.0 for x in series[node][metric]]
                raw = series[node][metric]
                breach = next(
                    (i for i in range(1, len(v)) if v[i] >= limit and v[i - 1] >= limit), None
                )
                base_ok = all(x < limit for x in v[: fault["start"]])
                if breach is None or not base_ok or max(v) < PEAK_FACTOR * limit:
                    continue
                for lead in (24, 36):  # forecast issued 120 s and 180 s before the breach
                    origin = breach - 1 - lead
                    if origin < fault["start"] + fc.FIT_POINTS:
                        continue
                    ts = ts_list(ticks)
                    lo = max(0, origin - fc.LONG_POINTS + 1)
                    win = {m: series[node][m][lo : origin + 1] for m in FEATURES}
                    f = fc.make_forecast(
                        node,
                        slice_of[node],
                        ts[lo : origin + 1],
                        win,
                        sla=sla,
                        cfg=cfg,
                        baseline=None,
                        generated_at=ts[origin],
                    )
                    b = next((x for x in f.breaches if x.metric == metric), None)
                    truth_s = (breach - 1 - origin) * INTERVAL_S
                    pred_s = b.time_to_breach_s if b else None
                    ok = pred_s is not None and abs(pred_s - truth_s) <= 60.0
                    ttb_cases += 1
                    within += int(ok)
                    by_metric.setdefault(metric, []).append(int(ok))
                    # the Stage 4 method on the same case, for the old-against-new comparison
                    lo = origin - fc.FIT_POINTS + 1
                    old_fit = fc.fit_trend(
                        np.array([(i - origin) * INTERVAL_S for i in range(lo, origin + 1)]),
                        np.array([np.nan if x is None else x for x in raw[lo : origin + 1]], float),
                    )
                    old = None if old_fit is None else fc.time_to_breach(old_fit, limit)
                    old_within += int(old is not None and abs(old - truth_s) <= 60.0)
                    ttb_detail.append(
                        {
                            "metric": metric,
                            "lead_s": lead * INTERVAL_S,
                            "truth_s": truth_s,
                            "pred_s": pred_s,
                            "ok": ok,
                        }
                    )
    out = {"set": label, "horizons": {}}
    for h in fc.HORIZONS_S:
        t, p = np.mean(err[h]["trend"]), np.mean(err[h]["persist"])
        out["horizons"][str(h)] = {
            "pooled_sla_normalised_mae_trend": float(t),
            "pooled_sla_normalised_mae_persistence": float(p),
            "improvement_vs_persistence_pct": float((p - t) / p * 100.0),
            "samples": len(err[h]["trend"]),
            "per_metric_mae": {
                m: {
                    "trend": float(np.mean(per_metric[h][m]["trend"])),
                    "persistence": float(np.mean(per_metric[h][m]["persist"])),
                }
                for m in FEATURES
                if per_metric[h][m]["trend"]
            },
        }
    if with_ttb:
        out["time_to_breach"] = {
            "cases": ttb_cases,
            "within_60s": within,
            "share_within_60s": within / ttb_cases if ttb_cases else None,
            "by_metric": {
                m: {"cases": len(v), "within_60s": sum(v)} for m, v in sorted(by_metric.items())
            },
            "stage4_method_within_60s": old_within,
            "stage4_method_share": old_within / ttb_cases if ttb_cases else None,
            "details_sample": ttb_detail[:12],
        }
    return out


def false_breaches(cases, topo, sla, ticks: int) -> dict:
    """On abrupt-fault and healthy runs: how often a breach within 5 minutes is projected although
    the series does not reach the limit in the following 10. Stage 4 method alongside."""
    slice_of = {n.id: n.slice_id for n in topo.nodes}
    new = old = total = 0
    for seed, fault in cases:
        series = run_series(topo, seed, fault, ticks)
        for node, s in series.items():
            for metric, field in SLA_FIELDS.items():
                limit = getattr(sla.slices[slice_of[node]], field)
                v = np.array(s[metric], float)
                for origin in range(65, ticks - 10, 17):
                    if (v[origin - 3 : origin + 1] >= limit).any():
                        continue
                    if (v[origin + 1 : origin + 121] >= limit).any():
                        continue
                    lo = origin - fc.LONG_POINTS + 1
                    t = np.arange(lo - origin, 1) * INTERVAL_S
                    y = v[lo : origin + 1]
                    recent = fc.fit_trend(t[-fc.FIT_POINTS :], y[-fc.FIT_POINTS :])
                    long = fc.breach_fit(metric, t, y)
                    a = fc.breach_eta(metric, long, recent, limit)
                    b = fc.time_to_breach(recent, limit)
                    total += 1
                    new += int(a is not None and a <= 300)
                    old += int(b is not None and b <= 300)
    return {"windows": total, "false_within_5min": new, "stage4_method_false_within_5min": old}


def mixed_cases(topo, seeds):
    scen = make_scenarios(seeds, topo, healthy_per_seed=1)
    return [
        (
            sc.seed,
            None
            if sc.fault is None
            else {
                "kind": sc.fault["fault_type"],
                "node": sc.fault["node_id"],
                "severity": sc.fault["severity"],
                "start": sc.fault["start_tick"],
                "duration_ticks": sc.fault["duration_ticks"],
            },
        )
        for sc in scen[::3]
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="development seeds 1-3 (tuning only)")
    ap.add_argument("--log", action="store_true")
    args = ap.parse_args()
    topo, sla, cfg = load_topology(), load_sla(), load_scoring()

    def controlled(seeds, label, hard=False):
        return evaluate(
            controlled_cases(topo, seeds),
            topo,
            sla,
            cfg,
            label=label,
            ticks=260,
            with_ttb=True,
            hard=hard,
        )

    seeds = [1, 2, 3] if args.dev else FRESH_SEEDS
    step = mixed_cases(topo, [1] if args.dev else [9001, 9002, 9003])
    result = {
        "seeds": seeds,
        "method": fc.METHOD,
        "params": {
            "fit_points": fc.FIT_POINTS,
            "t_min": fc.T_MIN,
            "damping_tau_s": fc.DAMPING_TAU_S,
            "long_points": fc.LONG_POINTS,
            "breach_t_min": fc.BREACH_T_MIN,
            "breach_fits": fc.BREACH_FITS,
        },
        "controlled": controlled(seeds, "controlled degradations"),
        "mixed": evaluate(
            step, topo, sla, cfg, label="mixed step faults", ticks=160, with_ttb=False
        ),
        "targets": {"improvement_pct": 10.0, "time_to_breach_within_60s_share": 0.70},
    }
    if not args.dev:
        result["previous_seeds"] = {
            "seeds": PREVIOUS_SEEDS,
            "controlled": controlled(PREVIOUS_SEEDS, "controlled degradations, Stage 4 seeds"),
        }
        result["hard"] = {
            "seeds": HARD_SEEDS,
            "controlled": controlled(HARD_SEEDS, "controlled degradations, hard", hard=True),
            "mixed": evaluate(
                mixed_cases(topo, [29101, 29102, 29103]),
                topo,
                sla,
                cfg,
                label="mixed step faults, hard measurement",
                ticks=160,
                with_ttb=False,
                hard=True,
            ),
        }
        result["false_breaches"] = false_breaches(step, topo, sla, 200)
    print(json.dumps(result, indent=2))
    if not args.dev or args.log:
        (ROOT / "results" / ("forecast_dev.json" if args.dev else "forecast_eval.json")).write_text(
            json.dumps(result, indent=2)
        )


if __name__ == "__main__":
    main()
