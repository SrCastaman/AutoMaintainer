"""Reconstruct local reports from the append-only experiment log."""

import csv
import json
from html import escape
from pathlib import Path
from statistics import mean, median, pstdev
from typing import Any

from .benchmark import MODES
from .grading import describes_square


def summarize(rows: list[dict[str, Any]], rate: float) -> dict[str, Any]:
    edits = [r for r in rows if r["category"] not in {"approval", "infeasible", "ambiguous"}]
    ranked = [r for r in edits if "rank" in r]
    judged = [r for r in rows if r.get("attempts") and "review_correct" in r]
    times = [r["elapsed_ms"] for r in rows]
    tokens = sum(r["input_tokens"] + r["output_tokens"] for r in rows)
    cost = tokens * rate / 1_000_000
    successes = sum(r["success"] for r in rows)
    return {
        "runs": len(rows),
        "successes": successes,
        "success_rate": successes / len(rows),
        "functional_rate": mean(int(r["success"]) for r in edits) if edits else None,
        "regression_rate": sum(bool(r.get("regression")) for r in edits) / len(edits)
        if edits
        else None,
        "human_rate": sum(bool(r.get("human")) for r in rows) / len(rows),
        "review_accuracy": mean(int(r["review_correct"]) for r in judged) if judged else None,
        "recall_at_3": mean(int(r["rank"] > 0) for r in ranked) if ranked else None,
        "attempts": sum(r["attempts"] for r in rows),
        "tokens": tokens,
        "estimated_cost": cost,
        "cost_per_success": cost / successes if successes else None,
        "median_ms": median(times),
        "mean_ms": mean(times),
        "stddev_ms": pstdev(times),
        "errors": sum(bool(r["error"]) for r in rows),
    }


def reports(output: Path, rate: float = 0) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in (output / "trials.jsonl").read_text(encoding="utf8").splitlines()
    ]
    # Keep original trial logs intact when replaying the initial documentation rubric.
    for row in rows:
        if (
            row["category"] == "documentation"
            and row["success"]
            and not describes_square(row["docstring"])
        ):
            row["success"] = False
            row["review_correct"] = not row["confidence"]
    summary = {
        mode: summarize(group, rate)
        for mode in MODES
        if (group := [r for r in rows if r["mode"] == mode])
    }
    result = {"rate_per_million": rate, "summary": summary, "trials": rows}
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    fields = sorted({key for row in rows for key in row})
    with (output / "trials.csv").open("w", newline="", encoding="utf8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: "'" + v
                    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for k, v in row.items()
                }
            )
    html = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Maintenance benchmark</title>
<style>body{font:17px system-ui;max-width:980px;margin:5% auto;padding:16px;background:#f6f5ef;color:#143538}meter{width:45%;accent-color:teal}td,th{padding:9px;text-align:left;border-bottom:1px solid #ccc}</style>
<h1>Maintenance benchmark</h1><p>Controlled expression selection and routing. Each seed repeats the same tasks. Scores include failed requests. Latency excludes initial indexing. Costs exclude embeddings and electricity.</p>"""
    for mode, s in summary.items():
        html += f'<p><strong>{mode}</strong> · {s["successes"]}/{s["runs"]} <meter value="{s["success_rate"]}"></meter> {s["median_ms"]:.0f} ms median · {s["tokens"]} tokens</p>'
    html += "<h2>Unsuccessful trials</h2><table><tr><th>Task</th><th>Seed</th><th>Mode</th><th>Decision or error</th><th>Target</th></tr>"
    for row in rows:
        if not row["success"]:
            html += (
                "<tr>"
                + "".join(
                    "<td>" + escape(str(v)) + "</td>"
                    for v in [
                        row["task"],
                        row["seed"],
                        row["mode"],
                        row["error"] or row.get("decision"),
                        row.get("path", ""),
                    ]
                )
                + "</tr>"
            )
    (output / "report.html").write_text(html + "</table></html>", encoding="utf8")
    return summary
