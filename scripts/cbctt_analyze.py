"""Summarize CB-CTT scope-repair sweeps."""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from scipy.stats import binomtest

SCOPES = ("LOCAL", "IMPACTED", "FULL")


def summarize(rows: list[dict], sensitivity: dict | None = None) -> dict:
    groups: dict[tuple[str, str, int], dict[str, dict]] = defaultdict(dict)
    for row in rows:
        groups[(row["instance"], row["event"], row["seed"])][row["scope"]] = row
    feasible_keys = [key for key, scopes in groups.items() if not scopes["FULL"]["structurallyInfeasible"]]

    def paired(first: str, second: str) -> dict:
        both = first_only = second_only = neither = 0
        for key in feasible_keys:
            a = groups[key][first]["solved"]
            b = groups[key][second]["solved"]
            if a and b:
                both += 1
            elif a:
                first_only += 1
            elif b:
                second_only += 1
            else:
                neither += 1
        discordant = first_only + second_only
        pvalue = binomtest(min(first_only, second_only), discordant, 0.5).pvalue if discordant else 1.0
        return {
            "bothSolved": both,
            "firstOnly": first_only,
            "secondOnly": second_only,
            "neither": neither,
            "discordant": discordant,
            "exactMcNemarP": float(pvalue),
        }

    by_scope = {}
    for scope in SCOPES:
        scoped = [row for row in rows if row["scope"] == scope]
        feasible = [row for row in scoped if not row["structurallyInfeasible"]]
        structural = [row for row in scoped if row["structurallyInfeasible"]]
        solved = [row for row in feasible if row["solved"]]
        by_scope[scope] = {
            "trials": len(scoped),
            "feasibleTrials": len(feasible),
            "feasibleSolved": len(solved),
            "feasibleSolvedPct": round(100.0 * len(solved) / len(feasible), 3) if feasible else 0.0,
            "structuralTrials": len(structural),
            "structuralSolved": sum(row["solved"] for row in structural),
            "structuralAtLowerBound": sum(row["hard"] == row["hardLowerBound"] for row in structural),
            "satisfiedTrials": sum(row["satisfied"] for row in scoped),
            "containmentTrials": sum(row["containmentOk"] for row in scoped),
            "closureSaturatedTrials": sum(row["closureSaturated"] for row in scoped),
            "feasibleSolvedContainment": sum(row["containmentOk"] for row in solved),
            "medianSolveMsSolved": round(statistics.median(row["solveMs"] for row in solved), 3) if solved else None,
            "medianChangedSolved": statistics.median(row["changed"] for row in solved) if solved else None,
            "meanChangedSolved": round(statistics.mean(row["changed"] for row in solved), 3) if solved else None,
            "maxChangedSolved": max(row["changed"] for row in solved) if solved else None,
            "medianSoftDegradationSolved": statistics.median(row["softDegradation"] for row in solved) if solved else None,
        }

    by_kind = {}
    for kind in ("teacher", "room", "slot", "special"):
        by_kind[kind] = {}
        for scope in SCOPES:
            feasible = [
                row
                for row in rows
                if row["scope"] == scope
                and row["eventKind"] == kind
                and not row["structurallyInfeasible"]
            ]
            solved = [row for row in feasible if row["solved"]]
            by_kind[kind][scope] = {
                "trials": len(feasible),
                "solved": len(solved),
                "solvedPct": round(100.0 * len(solved) / len(feasible), 3) if feasible else 0.0,
                "closureSaturated": sum(row["closureSaturated"] for row in feasible),
                "medianChangedSolved": statistics.median(row["changed"] for row in solved) if solved else None,
                "medianSolveMsSolved": round(statistics.median(row["solveMs"] for row in solved), 3) if solved else None,
            }

    events: dict[tuple[str, str], dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for key, scopes in groups.items():
        if scopes["FULL"]["structurallyInfeasible"]:
            continue
        event_key = (key[0], key[1])
        for scope in SCOPES:
            events[event_key][scope].append(scopes[scope])
        events[event_key]["staged"].append(
            scopes["IMPACTED"] if scopes["IMPACTED"]["solved"] else scopes["FULL"]
        )
    event_level = {}
    for label in SCOPES + ("staged",):
        all_solved = 0
        any_solved = 0
        for event_key, values in events.items():
            flags = [row["solved"] for row in values[label]]
            all_solved += int(all(flags))
            any_solved += int(any(flags))
        event_level[label] = {
            "feasibleEvents": len(events),
            "allSeedsSolved": all_solved,
            "anySeedSolved": any_solved,
        }
    event_level["closureSaturatedEvents"] = sum(
        1 for values in events.values() if any(row["closureSaturated"] for row in values["FULL"])
    )

    staged_reasons = Counter()
    staged_kind = defaultdict(lambda: Counter())
    staged_solved = []
    for key, scopes in groups.items():
        if scopes["FULL"]["structurallyInfeasible"]:
            continue
        impacted = scopes["IMPACTED"]
        full = scopes["FULL"]
        if impacted["solved"]:
            reason, used = "IMPACTED", impacted
        elif full["solved"]:
            reason, used = "FULL", full
        else:
            reason, used = "failed", full
        staged_reasons[reason] += 1
        staged_kind[key[1].split("_")[0]][reason] += 1
        if used["solved"]:
            staged_solved.append(
                {
                    "elapsedMs": (impacted["solveMs"] + (0.0 if impacted["solved"] else full["solveMs"])),
                    "changed": used["changed"],
                    "softDegradation": used["softDegradation"],
                }
            )
    staged = {
        "feasibleTrials": sum(staged_reasons.values()),
        "solved": sum(reason != "failed" for reason in staged_reasons.elements()),
        "reasons": dict(staged_reasons),
        "byKind": {kind: dict(counts) for kind, counts in staged_kind.items()},
        "medianElapsedMsSolved": round(statistics.median(item["elapsedMs"] for item in staged_solved), 3) if staged_solved else None,
        "medianChangedSolved": statistics.median(item["changed"] for item in staged_solved) if staged_solved else None,
        "medianSoftDegradationSolved": statistics.median(item["softDegradation"] for item in staged_solved) if staged_solved else None,
    }

    full_unresolved = [
        {
            "instance": key[0],
            "event": key[1],
            "seed": key[2],
            "hard": scopes["FULL"]["hard"],
            "hardLowerBound": scopes["FULL"]["hardLowerBound"],
            "changed": scopes["FULL"]["changed"],
        }
        for key, scopes in groups.items()
        if not scopes["FULL"]["structurallyInfeasible"] and not scopes["FULL"]["solved"]
    ]

    structural_events = sorted(
        {
            (row["instance"], row["event"])
            for row in rows
            if row["structurallyInfeasible"]
        }
    )

    summary = {
        "trials": len(rows),
        "trialGroups": len(groups),
        "instances": sorted({row["instance"] for row in rows}),
        "seeds": sorted({row["seed"] for row in rows}),
        "byScope": by_scope,
        "byKindFeasible": by_kind,
        "eventLevel": event_level,
        "staged": staged,
        "paired": {},
        "fullUnresolvedFeasible": full_unresolved,
        "structuralEvents": [{"instance": inst, "event": ev} for inst, ev in structural_events],
    }

    staged_flags = {}
    for key in feasible_keys:
        scopes = groups[key]
        staged_flags[key] = scopes["IMPACTED"]["solved"] or scopes["FULL"]["solved"]

    def paired_flags(first_flags: dict, second_flags: dict) -> dict:
        both = sum(1 for key in feasible_keys if first_flags[key] and second_flags[key])
        first_only = sum(1 for key in feasible_keys if first_flags[key] and not second_flags[key])
        second_only = sum(1 for key in feasible_keys if not first_flags[key] and second_flags[key])
        neither = sum(1 for key in feasible_keys if not first_flags[key] and not second_flags[key])
        discordant = first_only + second_only
        pvalue = binomtest(min(first_only, second_only), discordant, 0.5).pvalue if discordant else 1.0
        return {
            "bothSolved": both,
            "firstOnly": first_only,
            "secondOnly": second_only,
            "neither": neither,
            "discordant": discordant,
            "exactMcNemarP": float(pvalue),
        }

    summary["paired"] = {
        "LOCAL_vs_IMPACTED": paired("LOCAL", "IMPACTED"),
        "IMPACTED_vs_FULL": paired("IMPACTED", "FULL"),
        "LOCAL_vs_FULL": paired("LOCAL", "FULL"),
        "IMPACTED_vs_STAGED": paired_flags(
            {key: groups[key]["IMPACTED"]["solved"] for key in feasible_keys}, staged_flags
        ),
        "FULL_vs_STAGED": paired_flags(
            {key: groups[key]["FULL"]["solved"] for key in feasible_keys}, staged_flags
        ),
    }
    if sensitivity is not None:
        sensitivity_rows = sensitivity.get("trials", [])
        summary["sensitivity"] = {
            "budgetSeconds": sensitivity.get("budgetSeconds"),
            "unresolvedFullAt2s": len(sensitivity_rows),
            "resolvedAtBudget": sum(row["solved10s"] for row in sensitivity_rows),
            "remainingUnresolvedByInstance": dict(
                Counter(row["instance"] for row in sensitivity_rows if not row["solved10s"])
            ),
        }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sweep", default="target/cbctt-sweep-2s-3seeds.json")
    parser.add_argument("--sensitivity", default="target/cbctt-sensitivity-10s.json")
    parser.add_argument("--out", default="target/cbctt-summary.json")
    args = parser.parse_args()
    rows = json.loads(Path(args.sweep).read_text())["trials"]
    sensitivity = None
    sensitivity_path = Path(args.sensitivity)
    if sensitivity_path.exists():
        sensitivity = json.loads(sensitivity_path.read_text())
    summary = summarize(rows, sensitivity)
    Path(args.out).write_text(json.dumps(summary, indent=2))
    print(json.dumps({
        "byScope": {scope: {key: summary["byScope"][scope][key] for key in ("feasibleTrials", "feasibleSolved", "feasibleSolvedPct", "containmentTrials", "closureSaturatedTrials")} for scope in SCOPES},
        "staged": summary["staged"],
        "eventLevel": summary["eventLevel"],
        "paired": summary["paired"],
        "fullUnresolvedFeasible": len(summary["fullUnresolvedFeasible"]),
        "sensitivity": summary.get("sensitivity"),
    }, indent=2))


if __name__ == "__main__":
    main()
