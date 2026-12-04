"""Compare two saved eval runs, case by case and metric by metric.

    uv run python compare.py                          # results/baseline vs results/revised
    uv run python compare.py results/baseline.evalset_result.json      # one run on its own
    uv run python compare.py --explain                # also print each failing case's answer and rubric verdicts

Reads the EvalSetResult JSON that `adk eval` writes (copied into results/ by run_eval.sh).
"""

import argparse
import json
from pathlib import Path

# The metrics this project scores (set in test_config.json), with a short column label.
METRICS = {
    "final_response_match_v2": "match",
    "hallucinations_v1": "grounded",
    "rubric_based_final_response_quality_v1": "rubrics",
    "safety_v1": "safety",
    # Efficiency metrics: ADK reports these on every run, with no threshold. The ADK docs
    # suggest tracking them, since a better prompt can quietly cost more tokens or time.
    "token_usage_v1": "tokens",
    "invocation_duration_v1": "seconds",
}


def load(path: Path) -> dict:
    """{eval_id: {metric: {"score", "status"}, "_answer": str, "_rubrics": [...]}} for one run."""
    run = json.loads(path.read_text())
    cases = {}
    for case in run["eval_case_results"]:
        metrics = {}
        for m in case["overall_eval_metric_results"]:
            metrics[m["metric_name"]] = {
                "score": m.get("score"),
                # 1 = PASSED, 2 = FAILED, 3 = NOT_EVALUATED, 4 = no threshold (efficiency metrics)
                "status": m.get("eval_status"),
            }
        # The judge's reasoning lives per invocation (the overall result only says "aggregated").
        metrics["_answer"], metrics["_rubrics"] = "", []
        for inv in case.get("eval_metric_result_per_invocation") or []:
            response = inv["actual_invocation"].get("final_response") or {}
            metrics["_answer"] = "".join(p.get("text") or "" for p in response.get("parts") or [])
            for m in inv["eval_metric_results"]:
                metrics["_rubrics"] += (m.get("details") or {}).get("rubric_scores") or []
        cases[case["eval_id"]] = metrics
    return cases


def fmt(score) -> str:
    if score is None:
        return "-"
    return f"{score:.0f}" if score >= 100 else f"{score:.2f}"


def mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="*", type=Path,
                        default=[Path("results/baseline.evalset_result.json"),
                                 Path("results/revised.evalset_result.json")])
    parser.add_argument("--explain", action="store_true", help="print failing answers and rubric verdicts")
    args = parser.parse_args()

    runs = [p for p in args.runs if p.exists()]
    if not runs:
        raise SystemExit("No result files found. Run ./run_eval.sh baseline first.")
    names = [p.name.removesuffix(".evalset_result.json") for p in runs]
    data = [load(p) for p in runs]
    case_ids = list(data[0])

    # One column per (metric, run); with two runs, metrics show "before -> after".
    header = f"{'case':<26}" + "".join(f"{label:>16}" for label in METRICS.values())
    print(f"Runs: {' -> '.join(names)}\n")
    print(header)
    print("-" * len(header))
    for cid in case_ids:
        row = f"{cid:<26}"
        for metric in METRICS:
            scores = [d.get(cid, {}).get(metric, {}).get("score") for d in data]
            cell = " -> ".join(fmt(s).strip() for s in scores)
            failed = any(d.get(cid, {}).get(metric, {}).get("status") == 2 for d in data[-1:])
            row += f"{cell + (' ✗' if failed else '  '):>16}"
        print(row)
    print("-" * len(header))
    row = f"{'MEAN':<26}"
    for metric in METRICS:
        means = [mean(d[c].get(metric, {}).get("score") for c in d) for d in data]
        row += f"{' -> '.join(fmt(m).strip() for m in means) + '  ':>16}"
    print(row)
    print("\n✗ = below the metric's threshold in the latest run (test_config.json).")

    if args.explain:
        latest = data[-1]
        print(f"\nFailing cases in {names[-1]}:")
        for cid, metrics in latest.items():
            failed = [name for name, m in metrics.items()
                      if not name.startswith("_") and m.get("status") == 2]
            if not failed:
                continue
            print(f"\n[{cid}] failed: {', '.join(METRICS.get(f, f) for f in failed)}")
            print(f"  answer: {metrics['_answer'].strip()[:300] or '(empty)'}")
            for r in metrics["_rubrics"]:
                if r.get("score") is not None and r["score"] < 1:
                    print(f"  rubric {r['rubric_id']}: {(r.get('rationale') or '').strip()[:300]}")

if __name__ == "__main__":
    main()
