#!/usr/bin/env python3
"""
Controlled disruption-repair benchmark for ARARE.

Requires a running backend, an existing feasible DRAFT schedule, and a
baseline snapshot produced for that schedule. Before every trial the session
assignments are restored to the baseline (through psql, test-harness only),
all sessions are unlocked, the disruption is previewed, applied, and the
asynchronous solve job is polled to a terminal state. The script reports the
reachable dependency neighborhood and measured churn: sessions whose teacher,
room, or timeslot changed, split into impacted and non-impacted sets.

Usage:
    python scripts/disruption-benchmark.py --schedule 2 \
        --baseline target/clean-baseline-sessions.json \
        --dbname arare_eval \
        --out target/disruption-benchmark-metrics.json
"""

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import time

import requests

DEFAULT_BASE = "http://localhost:8080/api/v1"
DEFAULT_PSQL = os.environ.get("PSQL") or shutil.which("psql") or (
    r"C:\Program Files\PostgreSQL\18\bin\psql.exe" if os.name == "nt" else "psql"
)
TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}


def api(method, path, base, **kwargs):
    return requests.request(method, base + path, timeout=180, **kwargs)


def get(base, path):
    r = api("get", path, base)
    r.raise_for_status()
    return r.json() if r.content else None


def post(base, path, **kwargs):
    r = api("post", path, base, **kwargs)
    r.raise_for_status()
    return r.json() if r.content else None


def snapshot(schedule_id, base):
    return {s["id"]: s for s in get(base, f"/schedules/{schedule_id}/sessions")}


def unlock_all(schedule_id, base):
    r = api("patch", f"/sessions/schedule/{schedule_id}/lock", base,
            json={"locked": False, "sessionIds": []})
    r.raise_for_status()
    return r.json()


def sql_restore(baseline, psql, dbname, dbuser, password, schedule_id, score,
                host="localhost"):
    values = []
    for sid, s in baseline.items():
        t = "NULL" if s.get("teacherId") is None else int(s["teacherId"])
        r = "NULL" if s.get("roomId") is None else int(s["roomId"])
        ts = "NULL" if s.get("timeslotId") is None else int(s["timeslotId"])
        values.append(f"({int(sid)},{t},{r},{ts})")
    stmt = (
        "UPDATE class_sessions AS c "
        "SET teacher_id = v.teacher_id, room_id = v.room_id, "
        "timeslot_id = v.timeslot_id, is_locked = false "
        "FROM (VALUES " + ",".join(values) + ") AS v(id, teacher_id, room_id, timeslot_id) "
        "WHERE c.id = v.id;"
        "UPDATE schedules SET status = 'DRAFT', score = '"
        + score.replace("'", "''") + "', score_explanation = NULL "
        "WHERE id = " + str(int(schedule_id)) + ";"
    )
    env = dict(os.environ)
    env["PGPASSWORD"] = password
    subprocess.run(
        [psql, "-U", dbuser, "-h", host, "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q"],
        input=stmt, text=True, env=env, check=True, capture_output=True,
    )


def poll_job(job_id, base, timeout_s=240):
    start = time.perf_counter()
    while time.perf_counter() - start < timeout_s:
        job = get(base, f"/solve-jobs/{job_id}")
        if job.get("status") in TERMINAL:
            return job
        time.sleep(1)
    return get(base, f"/solve-jobs/{job_id}")


def conflicts(session_map):
    teacher_seen, room_seen, batch_seen = {}, {}, {}
    counts = {"teacher": 0, "room": 0, "batch": 0}
    for s in session_map.values():
        ts = s.get("timeslotId")
        if ts is None:
            continue
        for key, seen, field in (
            ((s.get("teacherId"), ts), teacher_seen, "teacher"),
            ((s.get("roomId"), ts), room_seen, "room"),
            ((s.get("batchId"), ts), batch_seen, "batch"),
        ):
            if key[0] is None:
                continue
            if key in seen:
                counts[field] += 1
            seen[key] = True
    return counts


def disruption_satisfied(request, after):
    kind = request["type"]
    if kind == "TIMESLOT_BLOCKED":
        return all(s.get("timeslotId") != request["affectedEntityId"] for s in after.values())
    if kind == "SESSION_CANCELLED":
        s = after.get(int(request["affectedEntityId"]))
        return s is not None and s.get("timeslotId") is None
    day = datetime.date.fromisoformat(request["date"]).strftime("%A").upper()
    if kind == "TEACHER_UNAVAILABLE":
        return all(s.get("day") != day or s.get("teacherId") != request["affectedEntityId"]
                   for s in after.values())
    if kind == "ROOM_UNAVAILABLE":
        return all(s.get("day") != day or s.get("roomId") != request["affectedEntityId"]
                   for s in after.values())
    if kind == "SPECIAL_EVENT":
        return all(s.get("day") != day for s in after.values())
    return None


def diff(before, after, impacted_ids):
    impacted = set(impacted_ids)
    changed = {"total": 0, "teacher": 0, "room": 0, "timeslot": 0}
    non_impacted_changed = 0
    impacted_changed = 0
    for sid, old in before.items():
        new = after.get(sid, {})
        t = old.get("teacherId") != new.get("teacherId")
        r = old.get("roomId") != new.get("roomId")
        ts = old.get("timeslotId") != new.get("timeslotId")
        if t or r or ts:
            changed["total"] += 1
            changed["teacher"] += int(t)
            changed["room"] += int(r)
            changed["timeslot"] += int(ts)
            if sid in impacted:
                impacted_changed += 1
            else:
                non_impacted_changed += 1
    return {
        "changed": changed,
        "nonImpactedChanged": non_impacted_changed,
        "impactedChanged": impacted_changed,
        "conflictsAfter": conflicts(after),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--schedule", type=int, required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--dbname", default="arare_eval")
    ap.add_argument("--dbuser", default="postgres")
    ap.add_argument("--dbpassword", default=os.environ.get("ARARE_DB_PASSWORD", "123456"))
    ap.add_argument("--psql", default=DEFAULT_PSQL)
    ap.add_argument("--out", default=None)
    ap.add_argument("--scenarios", default=None,
                    help="Optional JSON list of {name, request} scenarios")
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--cancel-session", type=int, default=None)
    ap.add_argument("--no-restore", action="store_true")
    ap.add_argument("--repair-scope", choices=("IMPACTED", "FULL"), default="IMPACTED",
                    help="Impacted sessions only, or full-schedule escalation")
    ap.add_argument("--solve-seconds", type=int, default=None,
                    help="Optional solve budget override (30..18000)")
    args = ap.parse_args()

    base = args.base
    sid = args.schedule
    raw_baseline = json.load(open(args.baseline))
    baseline_ids = {int(k): v for k, v in raw_baseline.items()}
    cancel_id = args.cancel_session or min(baseline_ids)
    metrics = {"scheduleId": sid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "sessionCount": len(baseline_ids), "repairScope": args.repair_scope,
               "solveSeconds": args.solve_seconds, "trials": []}
    apply_path = f"/schedules/{sid}/disruption/apply?scope={args.repair_scope}"
    if args.solve_seconds is not None:
        apply_path += f"&solvingTimeSeconds={args.solve_seconds}"

    sched = get(base, f"/schedules/{sid}")
    baseline_score = sched.get("score")
    metrics["scheduleBefore"] = {"status": sched.get("status"), "score": baseline_score}
    baseline_before = snapshot(sid, base)
    metrics["baselineConflicts"] = conflicts(baseline_before)

    scenarios = [
        {"name": "teacher_unavailable",
         "request": {"type": "TEACHER_UNAVAILABLE", "affectedEntityId": 10,
                     "date": "2026-12-21", "description": "Teacher absence on Monday"}},
        {"name": "room_unavailable",
         "request": {"type": "ROOM_UNAVAILABLE", "affectedEntityId": 6,
                     "date": "2026-12-21", "description": "Room closure on Monday"}},
        {"name": "timeslot_blocked",
         "request": {"type": "TIMESLOT_BLOCKED", "affectedEntityId": 4,
                     "description": "Monday first teaching slot blocked"}},
        {"name": "special_event",
         "request": {"type": "SPECIAL_EVENT", "date": "2026-12-21",
                     "description": "Monday special event"}},
        {"name": "session_cancelled",
         "request": {"type": "SESSION_CANCELLED", "affectedEntityId": cancel_id,
                     "description": "Single session cancelled"}},
    ]
    if args.scenarios:
        scenarios = json.load(open(args.scenarios))
    metrics["scenarioCount"] = len(scenarios)

    for sc in scenarios:
        if not args.no_restore:
            sql_restore(baseline_ids, args.psql, args.dbname, args.dbuser,
                        args.dbpassword, sid, baseline_score)
        unlock_all(sid, base)
        before = snapshot(sid, base)
        t0 = time.perf_counter()
        preview = post(base, f"/schedules/{sid}/disruption/preview", json=sc["request"])
        preview_ms = round((time.perf_counter() - t0) * 1000, 1)
        impacted_ids = preview.get("impactedSessionIds", [])
        trial = {
            "name": sc["name"],
            "request": sc["request"],
            "previewMs": preview_ms,
            "impactedCount": len(impacted_ids),
            "impactedIds": impacted_ids,
        }
        t1 = time.perf_counter()
        submitted = post(base, apply_path, json=sc["request"])
        if sc["request"]["type"] == "SESSION_CANCELLED":
            trial["submitMs"] = round((time.perf_counter() - t1) * 1000, 1)
            trial["job"] = submitted
            time.sleep(0.5)
        else:
            job = poll_job(submitted["id"], base, args.timeout)
            trial["submitMs"] = round((time.perf_counter() - t1) * 1000, 1)
            trial["job"] = job
        after = snapshot(sid, base)
        trial.update(diff(before, after, impacted_ids))
        trial["disruptionSatisfied"] = disruption_satisfied(sc["request"], after)
        sched_after = get(base, f"/schedules/{sid}")
        trial["scheduleAfter"] = {"status": sched_after.get("status"),
                                  "score": sched_after.get("score")}
        try:
            trial["scoreExplanation"] = get(base, f"/schedules/{sid}/score-explanation")
        except requests.RequestException:
            trial["scoreExplanation"] = None
        metrics["trials"].append(trial)
        print(f"{sc['name']}: impacted={trial['impactedCount']}/{len(before)} "
              f"changed={trial['changed']['total']} "
              f"(T={trial['changed']['teacher']},R={trial['changed']['room']},"
              f"TS={trial['changed']['timeslot']}) "
              f"nonImpactedChanged={trial['nonImpactedChanged']} "
              f"conflicts={trial['conflictsAfter']} "
              f"satisfied={trial['disruptionSatisfied']} "
              f"score={(trial['job'].get('bestScore') or trial['job'].get('score'))} "
              f"elapsed={trial['job'].get('elapsedMillis')}ms preview={preview_ms}ms",
              flush=True)

    if not args.no_restore:
        sql_restore(baseline_ids, args.psql, args.dbname, args.dbuser,
                    args.dbpassword, sid, baseline_score)
    sched_after = get(base, f"/schedules/{sid}")
    metrics["scheduleAfter"] = {"status": sched_after.get("status"),
                                "score": sched_after.get("score")}
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(metrics, fh, indent=2)
        print("Written:", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
