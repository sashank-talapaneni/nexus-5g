"""Puts the lab evaluation (results/lab_eval.json) beside the simulation pass marks (Stage 9).

The pass marks are the Part 4 ones, unchanged. A mark the lab evaluation does not measure stays
empty; lab and simulation numbers are never merged.
"""

from ..schemas.bench import BenchmarkTarget

Cell = tuple[str, bool]


def _n(v: float | None, digits: int = 3) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def _ge(v: float | None, mark: float) -> bool:
    return v is not None and v >= mark - 1e-9


def _le(v: float | None, mark: float) -> bool:
    return v is not None and v <= mark + 1e-9


def lab_cells(lab: dict) -> dict[str, Cell]:
    """Metric name prefix -> (text, meets the mark) for the model the app uses on lab data."""
    methods = lab["methods"]
    live = methods[lab["live_method"]]
    heur, thr = methods["heuristic"], methods["threshold"]
    tick, loc, dg = live["tick"], live["localisation"], live["diagnosis"]
    window = live.get("window", {})
    cov = window.get("coverage") or {}
    margin = tick["f1"] - max(heur["tick"]["f1"], thr["tick"]["f1"])
    fpr = tick["fpr"]
    cells: dict[str, Cell] = {
        "F1, temporal GRU": (_n(tick["f1"]), _ge(tick["f1"], 0.85)),
        "ROC-AUC": (_n(tick["roc_auc"]), _ge(tick["roc_auc"], 0.95)),
        "False-positive rate": ("n/a" if fpr is None else f"{fpr:.1%}", _le(fpr, 0.05)),
        "GRU vs best baseline": (f"{margin:+.3f}", _ge(margin, 0.03)),
        "Localisation Top-1 / Top-3": (
            f"{_n(loc['method_top1'], 2)} / {_n(loc['method_top3'], 2)}",
            _ge(loc["method_top1"], 0.80) and _ge(loc["method_top3"], 0.95),
        ),
        "Localisation beats": (
            f"{_n(loc['method_top1'], 2)}, baseline {_n(loc['highest_risk_top1'], 2)}",
            loc["method_top1"] > loc["highest_risk_top1"],
        ),
        "Correct cause": (
            f"{dg['cause_correct']}/{dg['n']}",
            _ge(dg["cause_correct"] / dg["n"] if dg["n"] else None, 0.80),
        ),
        "Action in catalogue": (
            f"{dg['action_valid']}/{dg['n']}",
            dg["n"] > 0 and dg["action_valid"] == dg["n"],
        ),
    }
    if cov:
        cells["Calibration windows"] = (
            f"{cov['calibration_windows']:,}",
            cov["calibration_windows"] >= 1000,
        )
        cells["Empirical coverage"] = (
            f"{cov['coverage']:.1%}",
            0.87 <= cov["coverage"] <= 0.93,
        )
    alert, base_alert = tick["fault_to_alert_median_s"], heur["tick"]["fault_to_alert_median_s"]
    if alert is not None:
        cells["Fault injection to alert"] = (
            f"{alert:g} s / {'n/a' if base_alert is None else f'{base_alert:g} s'}",
            _le(alert, 5),
        )
    if dg["injection_to_audit_p95_s"] is not None:
        p95 = dg["injection_to_audit_p95_s"]
        first = dg.get("injection_to_first_record_p95_s")
        cells["Injection to audit"] = (
            f"{p95:.0f} s"
            if first is None
            else f"{first:.0f} s first record, {p95:.0f} s decision",
            _le(p95 if first is None else first, 15),
        )
    return cells


def with_lab(targets: list[BenchmarkTarget], lab: dict) -> list[BenchmarkTarget]:
    cells = lab_cells(lab)
    out = []
    for t in targets:
        cell = next((v for k, v in cells.items() if t.metric.startswith(k)), None)
        if cell is None:
            out.append(t)
            continue
        text, ok = cell
        update = {"lab_value": text, "lab_status": "pass" if ok else "fail"}
        out.append(t.model_copy(update=update))
    return out
