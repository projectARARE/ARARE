#!/usr/bin/env python3
"""Snapshot a schedule's session assignments to JSON for disruption benchmarking."""
import argparse
import json
import requests

FIELDS = ("teacherId", "roomId", "timeslotId", "day", "subjectId",
          "batchId", "sectionId", "duration", "isLocked")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", type=int, required=True)
    ap.add_argument("--base", default="http://localhost:8080/api/v1")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    r = requests.get(f"{args.base}/schedules/{args.schedule}/sessions", timeout=60)
    r.raise_for_status()
    sessions = r.json()
    snap = {str(s["id"]): {k: s.get(k) for k in FIELDS} for s in sessions}
    with open(args.out, "w") as fh:
        json.dump(snap, fh, indent=2)
    print(f"wrote {len(snap)} sessions to {args.out}")


if __name__ == "__main__":
    main()
