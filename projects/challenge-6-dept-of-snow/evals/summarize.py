"""Print the latest adk eval result as a table: every case, every turn, every metric,
plus the judge's reasoning for each failed rubric.

    uv run python evals/summarize.py            # newest result
    uv run python evals/summarize.py path/to/x.evalset_result.json
"""

import json
import sys
from pathlib import Path

HISTORY = Path(__file__).resolve().parent.parent / "dept_of_snow" / ".adk" / "eval_history"
STATUS = {1: "PASS", 2: "FAIL", 3: "NOT EVALUATED"}  # adk's EvalStatus values
SHORT = {
    "tool_trajectory_avg_score": "trajectory",
    "rubric_based_tool_use_quality_v1": "tool_use",
    "rubric_based_final_response_quality_v1": "response",
}


def cell(score) -> str:
    """A score, or n/a when the metric produced none (e.g. every judge sample hit a 429)."""
    return f"{score:10.2f}" if score is not None else f"{'n/a':>10}"


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else max(HISTORY.glob("*.evalset_result.json"), key=lambda p: p.stat().st_mtime)
    result = json.loads(path.read_text())
    if isinstance(result, str):  # adk stores the result as a JSON string inside JSON
        result = json.loads(result)
    print(f"{path.name}\n")
    print(f"{'case / turn':32} " + " ".join(f"{s:>10}" for s in SHORT.values()) + "   status")
    failures = []
    for case in result["eval_case_results"]:
        overall = {m["metric_name"]: m["score"] for m in case["overall_eval_metric_results"]}
        status = STATUS.get(case["final_eval_status"], str(case["final_eval_status"]))
        print(f"{case['eval_id']:32} " + " ".join(cell(overall.get(m)) for m in SHORT) + f"   {status}")
        for n, turn in enumerate(case["eval_metric_result_per_invocation"], 1):
            scores = {m["metric_name"]: m for m in turn["eval_metric_results"]}
            if len(case["eval_metric_result_per_invocation"]) > 1:
                print(f"{'  turn ' + str(n):32} " + " ".join(cell(scores.get(m, {}).get("score")) for m in SHORT))
            for metric in scores.values():
                for rubric in ((metric.get("details") or {}).get("rubric_scores") or []):
                    if rubric["score"] is not None and rubric["score"] < 1:
                        failures.append((case["eval_id"], n, rubric["rubric_id"], rubric["rationale"]))
    if failures:
        print("\nFailed rubrics:")
        for case_id, n, rubric_id, rationale in failures:
            print(f"- {case_id} turn {n} [{rubric_id}]: {rationale}")


if __name__ == "__main__":
    main()
