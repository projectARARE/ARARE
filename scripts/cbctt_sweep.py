"""Run scope-controlled CB-CTT repair sweeps and persist trial-level JSON rows."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from cbctt_common import Lecture, parse_ectt, parse_solution, validate_ud2
from cbctt_repair import (
    baseline_from_solution,
    build_adjacency,
    build_scenarios,
    run_trial,
)

DEFAULT_INSTANCES = ["comp01", "comp03", "comp05", "comp18", "Udine4", "EA12", "test1", "test2"]
SCOPES = ("LOCAL", "IMPACTED", "FULL")


def find_instance(base: Path, name: str) -> Path:
    matches = list(base.glob(f"instances/**/{name}.ectt"))
    if len(matches) != 1:
        raise SystemExit(f"expected one instance for {name}, got {matches}")
    return matches[0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="data/benchmarks/cb-ctt")
    parser.add_argument("--out", default="target/cbctt-sweep.json")
    parser.add_argument("--instances", default=",".join(DEFAULT_INSTANCES))
    parser.add_argument("--seeds", default="12345,23456,34567")
    parser.add_argument("--budget", type=float, default=2.0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-events", type=int, default=0)
    args = parser.parse_args()

    base = Path(args.base)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    names = [n.strip() for n in args.instances.split(",") if n.strip()]
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    rows = []
    if args.resume and out_path.exists():
        existing = json.loads(out_path.read_text())
        rows = existing.get("trials", [])
        print(f"resumed {len(rows)} rows", flush=True)
    seen = {(r["instance"], r["event"], r["seed"], r["scope"]) for r in rows}

    metadata = {
        "budgetSeconds": args.budget,
        "seeds": seeds,
        "instances": names,
        "scopes": list(SCOPES),
        "trials": rows,
    }

    for name in names:
        inst = parse_ectt(find_instance(base, name))
        solution = parse_solution(base / "solutions" / f"{name}.sol")
        baseline = baseline_from_solution(inst, solution)
        adjacency, _ = build_adjacency(inst, baseline)
        baseline_report = validate_ud2(inst, [Lecture(l.course, l.pos[0], l.pos[1], l.pos[2]) for l in baseline])
        scenarios = build_scenarios(inst, baseline)
        if args.max_events > 0:
            scenarios = scenarios[: args.max_events]
        print(f"INSTANCE {name} lectures={len(baseline)} scenarios={len(scenarios)} baselineSoft={baseline_report['soft_total']}", flush=True)
        for ev in scenarios:
            for seed in seeds:
                key_base = (name, ev.name, seed)
                if all((*key_base, scope) in seen for scope in SCOPES):
                    continue
                results = {}
                for scope in SCOPES:
                    if (*key_base, scope) in seen:
                        continue
                    row_t0 = time.perf_counter()
                    result = run_trial(inst, baseline, adjacency, ev, scope, args.budget, seed)
                    row = {
                        "instance": name,
                        "family": find_instance(base, name).parent.name,
                        "event": ev.name,
                        "eventKind": ev.kind,
                        "eventDay": ev.day,
                        "eventTarget": ev.target,
                        "seed": seed,
                        "scope": scope,
                        "budgetSeconds": args.budget,
                        "solved": result.solved,
                        "satisfied": result.satisfied,
                        "hard": result.hard_total,
                        "hardLowerBound": result.hard_lower_bound,
                        "soft": result.soft_total,
                        "softDegradation": result.soft_total - baseline_report["soft_total"],
                        "changed": result.changed,
                        "scopeSize": result.scope_size,
                        "closureSize": result.closure_size,
                        "daySize": result.day_size,
                        "closureSaturated": result.closure_saturated,
                        "containmentOk": result.containment_ok,
                        "solveMs": round(result.solve_ms, 3),
                        "wallMs": round((time.perf_counter() - row_t0) * 1000.0, 3),
                        "structurallyInfeasible": result.hard_lower_bound > 0,
                    }
                    rows.append(row)
                    seen.add((*key_base, scope))
                    results[scope] = result
                if len(results) == len(SCOPES):
                    print(
                        f" {ev.name:26} seed={seed} "
                        + " ".join(
                            f"{s[:3]}={'Y' if results[s].solved else 'N'}"
                            f"/h{results[s].hard_total}"
                            f"/{int(results[s].solve_ms)}ms"
                            for s in SCOPES
                        ),
                        flush=True,
                    )
            metadata["trials"] = rows
            out_path.write_text(json.dumps(metadata, indent=2))
        metadata["trials"] = rows
        out_path.write_text(json.dumps(metadata, indent=2))
        print(f"CHECKPOINT {name} rows={len(rows)}", flush=True)

    metadata["trials"] = rows
    out_path.write_text(json.dumps(metadata, indent=2))
    print(f"DONE rows={len(rows)} out={out_path}", flush=True)


if __name__ == "__main__":
    main()
