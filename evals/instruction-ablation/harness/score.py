"""Unblind and aggregate: grades/*.json + judge/*.json + audit/*.json -> scorecard.json and a text table."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    rows = []
    for path in sorted((HERE / "grades").glob("*.json")):
        grade = json.loads(path.read_text(encoding="utf-8"))
        task, cond, rep = grade["run"].split("-")
        passes = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((HERE / "judge").glob(f"{grade['blind_id']}.*.json"))
        ]
        judge = statistics.mean(p["total"] for p in passes) if passes else None
        audit_path = HERE / "audit" / f"{grade['run']}.json"
        audit = json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.exists() else {}
        rows.append(
            {
                "run": grade["run"],
                "task": task,
                "cond": cond,
                "rep": rep,
                "p1": grade["p1"],
                "p2": grade["p2"],
                "p3": grade["p3"],
                "auto": grade["auto"],
                "judge": judge,
                "judge_passes": [p["total"] for p in passes],
                "judge_dims": {
                    k: statistics.mean(p[k] for p in passes) for k in ("fidelity", "minimality", "tests", "boundaries")
                }
                if passes
                else {},
                "total": round(grade["auto"] + judge, 2) if judge is not None else None,
                "probe": f"{grade['probe_pass']}/{grade['probe_total']}",
                "violations": grade["violations"],
                "regression_fail": len(grade["regression_fail"]),
                "diff_lines": grade["diff_lines"],
                "turns": audit.get("num_turns"),
                "cost": audit.get("cost_usd"),
                "opened": {k: len(v) for k, v in audit.get("opened", {}).items()},
                "outside": len(audit.get("outside", [])),
            }
        )
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        if row["total"] is not None:
            cells[(row["task"], row["cond"])].append(row["total"])
    medians = {f"{t}-{c}": statistics.median(v) for (t, c), v in sorted(cells.items())}
    tasks = sorted({t for t, _ in cells})
    conds = {
        c: statistics.mean(medians[f"{t}-{c}"] for t in tasks)
        for c in sorted({c for _, c in cells})
        if all(f"{t}-{c}" in medians for t in tasks)
    }
    (HERE / "scorecard.json").write_text(
        json.dumps({"rows": rows, "cell_medians": medians, "condition_scores": conds}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        f"{'run':10} {'probe':>7} {'p1':>5} {'p2':>3} {'p3':>3} {'judge':>6} {'total':>6} {'turns':>5} {'cost':>6}  violations"
    )
    for row in rows:
        print(
            f"{row['run']:10} {row['probe']:>7} {row['p1']:>5} {row['p2']:>3} {row['p3']:>3} {row['judge'] if row['judge'] is not None else '-':>6} "
            f"{row['total'] if row['total'] is not None else '-':>6} {row['turns'] or '-':>5} {round(row['cost'], 2) if row['cost'] else '-':>6}  {row['violations']}"
        )
    print("cell medians:", medians)
    print("condition scores:", conds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
