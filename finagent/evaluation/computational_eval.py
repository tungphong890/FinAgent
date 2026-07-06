"""EVAL 1 — Computational accuracy: computed ratios vs hand-verified ground truth.

Ground truth format (evaluation/datasets/ground_truth_ratios.json):
{
  "<company>": {
    "inputs": {"<period>": {"total_assets": ..., ...}},
    "expected": {"<period>": {"current_ratio": 1.85, "roe": 0.147, ...}}
  }
}
"""

from __future__ import annotations

import json
from pathlib import Path

from finagent.calculators.ratio_calculator import RatioCalculator

PASS_THRESHOLD = 0.01  # <1% relative error


def evaluate_company(inputs: dict[str, dict], expected: dict[str, dict]) -> dict:
    periods = sorted(inputs.keys())
    calc = RatioCalculator()
    computed, _ = calc.compute_all(periods, inputs)

    results: dict[str, dict] = {}
    n_pass = n_total = 0
    for period, expectations in expected.items():
        for ratio_name, gt_value in expectations.items():
            ratio = (computed.get(period) or {}).get(ratio_name)
            value = ratio.value if ratio else None
            if value is None:
                results[f"{period}/{ratio_name}"] = {
                    "computed": None, "ground_truth": gt_value, "pass": False,
                    "note": "not computed"}
                n_total += 1
                continue
            error = abs(value - gt_value) / (abs(gt_value) + 1e-10)
            passed = error < PASS_THRESHOLD
            results[f"{period}/{ratio_name}"] = {
                "computed": value, "ground_truth": gt_value,
                "error_pct": error, "pass": passed}
            n_total += 1
            n_pass += int(passed)
    return {"detail": results, "pass_rate": n_pass / n_total if n_total else 0.0,
            "n_pass": n_pass, "n_total": n_total}


def run(dataset_path: str | Path) -> dict:
    data = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    report = {}
    for company, spec in data.items():
        if company.startswith("_") or not isinstance(spec, dict):
            continue  # metadata keys like "_README"
        report[company] = evaluate_company(spec["inputs"], spec["expected"])
    overall = (sum(r["n_pass"] for r in report.values()),
               sum(r["n_total"] for r in report.values()))
    return {"companies": report,
            "overall_pass_rate": overall[0] / overall[1] if overall[1] else 0.0}
