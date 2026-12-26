#!/usr/bin/env python3
"""Build the paper's 25-scenario disruption matrix from a schedule's sessions.

Selection rule (deterministic from the baseline):
- teacher unavailable: top 4 loaded teachers on Monday, top 3 on Tuesday
- room unavailable: top 3 loaded rooms on Monday and Tuesday
- timeslot blocked: top 3 loaded timeslots on Monday and Tuesday
- special event: Monday, Tuesday, Wednesday
- cancellation: first session by id on Monday, Tuesday, Wednesday
"""
import argparse
import collections
import json
import requests

DATES = {"MONDAY": "2026-12-21", "TUESDAY": "2026-12-22", "WEDNESDAY": "2026-12-23"}


def top(day_sessions, field, n):
    counts = collections.Counter(s[field] for s in day_sessions)
    return [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", type=int, required=True)
    ap.add_argument("--base", default="http://localhost:8080/api/v1")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    r = requests.get(f"{args.base}/schedules/{args.schedule}/sessions", timeout=60)
    r.raise_for_status()
    sessions = r.json()
    by_day = collections.defaultdict(list)
    for s in sessions:
        by_day[s.get("day")].append(s)

    scenarios = []
    for day, n in (("MONDAY", 4), ("TUESDAY", 3)):
        for tid in top(by_day[day], "teacherId", n):
            scenarios.append({
                "name": f"teacher_{day[:3].lower()}_t{tid}",
                "request": {"type": "TEACHER_UNAVAILABLE", "affectedEntityId": tid,
                            "date": DATES[day],
                            "description": f"Teacher {tid} unavailable on {day}"}})
    for day in ("MONDAY", "TUESDAY"):
        for rid in top(by_day[day], "roomId", 3):
            scenarios.append({
                "name": f"room_{day[:3].lower()}_r{rid}",
                "request": {"type": "ROOM_UNAVAILABLE", "affectedEntityId": rid,
                            "date": DATES[day],
                            "description": f"Room {rid} unavailable on {day}"}})
    for day in ("MONDAY", "TUESDAY"):
        for ts in top(by_day[day], "timeslotId", 3):
            scenarios.append({
                "name": f"timeslot_{day[:3].lower()}_ts{ts}",
                "request": {"type": "TIMESLOT_BLOCKED", "affectedEntityId": ts,
                            "description": f"Timeslot {ts} blocked on {day}"}})
    for day in ("MONDAY", "TUESDAY", "WEDNESDAY"):
        scenarios.append({
            "name": f"special_{day[:3].lower()}",
            "request": {"type": "SPECIAL_EVENT", "date": DATES[day],
                        "description": f"Special event on {day}"}})
    for day in ("MONDAY", "TUESDAY", "WEDNESDAY"):
        sid = min(s["id"] for s in by_day[day])
        scenarios.append({
            "name": f"cancel_{day[:3].lower()}_s{sid}",
            "request": {"type": "SESSION_CANCELLED", "affectedEntityId": sid,
                        "description": f"Cancelled session {sid} on {day}"}})

    with open(args.out, "w") as fh:
        json.dump(scenarios, fh, indent=2)
    print(f"wrote {len(scenarios)} scenarios to {args.out}")


if __name__ == "__main__":
    main()
