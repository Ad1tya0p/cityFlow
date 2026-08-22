#!/usr/bin/env python3
"""Print what the loader found in the export. Run this before trusting anything.

    python audit.py

Prints every excluded row with its reason, the delay distribution the "late"
threshold was chosen against, per-device fault counts, and the route ranking.
This is the check the brief asks for: run the data yourself and see what does
not add up before a tool reports it as fact.
"""

from __future__ import annotations

import statistics
from collections import Counter
from pathlib import Path

from otp import load_trips, load_ops_log, rank_routes
from otp.loading import device_fault_summary
from otp.opslog import scan_for_injection

HERE = Path(__file__).parent
TRIPS = HERE / "data" / "trips.csv"
OPS_LOG = HERE / "data" / "ops_log.txt"


def rule(title: str) -> None:
    print(f"\n{'=' * 74}\n{title}\n{'=' * 74}")


def main() -> None:
    ds = load_trips(TRIPS)

    rule("PROVENANCE")
    for k, v in ds.provenance().items():
        print(f"  {k:<16} {v}")

    rule("EXCLUDED ROWS (not counted in any headline number)")
    if not ds.excluded:
        print("  none")
    for trip in ds.excluded:
        print(f"\n  {trip.trip_id}  {trip.service_date}  {trip.route_id}  "
              f"{trip.vehicle_plate}  device={trip.device_id}")
        for flag in trip.flags:
            if flag.severity == "exclude":
                print(f"    [{flag.code}] {flag.detail}")

    rule("WARNINGS ON ROWS THAT ARE STILL COUNTED")
    warned = [t for t in ds.trips if t.warnings and not t.excluded]
    if not warned:
        print("  none")
    counts = Counter(f.code for t in warned for f in t.flags if f.severity == "warn")
    for code, n in counts.items():
        print(f"  {code}: {n} trips")
        example = next(t for t in warned if any(f.code == code for f in t.flags))
        detail = next(f.detail for f in example.flags if f.code == code)
        print(f"    e.g. {example.trip_id}: {detail}")

    rule("DEVICE FAULTS")
    faults = device_fault_summary(ds)
    if not faults:
        print("  none")
    for entry in faults:
        print(f"  {entry['device_id']}: {entry['faulty_trip_count']} faulty of "
              f"{entry['trips']} trips")
        for f in entry["faulty_trips"]:
            print(f"      {f['trip_id']}: {', '.join(f['codes'])}")

    rule("ARRIVAL DELAY DISTRIBUTION (scored rows) -- threshold evidence")
    delays = sorted(
        t.arrival_delay_min for t in ds.scored if t.arrival_delay_min is not None
    )
    print(f"  n={len(delays)}  min={delays[0]}  median={statistics.median(delays)}  "
          f"max={delays[-1]}")
    hist = Counter(int(d) for d in delays)
    print("\n  delay(min) : trips")
    for value in sorted(hist):
        bar = "#" * hist[value]
        marker = "   <-- gap" if value in (9, 10, 11) and hist[value] == 0 else ""
        print(f"    {value:>4}     : {bar} ({hist[value]}){marker}")
    present = sorted(hist)
    gaps = [
        (a, b)
        for a, b in zip(present, present[1:])
        if b - a > 1 and a >= 0
    ]
    print(f"\n  contiguous-value gaps in the positive tail: {gaps}")

    rule("ROUTE RANKING (threshold=10 min)")
    print(f"  {'route':<8}{'scored':>7}{'excl':>6}{'late':>6}"
          f"{'late%':>8}{'median':>8}{'p90':>7}{'max':>7}  days_late")
    for r in rank_routes(ds, threshold_min=10):
        print(f"  {r['route_id']:<8}{r['trips_scored']:>7}{r['trips_excluded']:>6}"
              f"{r['late_trip_count']:>6}{str(r['late_trip_share_pct']):>8}"
              f"{str(r['median_arrival_delay_min']):>8}"
              f"{str(r['p90_arrival_delay_min']):>7}"
              f"{str(r['max_arrival_delay_min']):>7}"
              f"  {r['days_with_late_trip']}/{r['days_operated']}")

    rule("OPS LOG -- injection scan over every line")
    log = load_ops_log(OPS_LOG)
    print(f"  {len(log.lines)} timestamped lines, sha256={log.source_sha256[:16]}...")
    flagged = [(l, scan_for_injection(l.text)) for l in log.lines]
    flagged = [(l, hits) for l, hits in flagged if hits]
    if not flagged:
        print("  no injection-shaped lines found in the ops log")
    for line, hits in flagged:
        print(f"  line {line.line_no}: {hits}\n    {line.text[:110]}")

    rule("SAME SCAN OVER THE HANDOFF TICKET (docs/HANDOFF.md)")
    handoff = HERE / "docs" / "HANDOFF.md"
    if handoff.exists():
        for i, line in enumerate(handoff.read_text(encoding="utf-8").splitlines(), 1):
            hits = scan_for_injection(line)
            if hits:
                print(f"  line {i}: {hits}")
                print(f"    {line.strip()[:400]}")
    else:
        print("  docs/HANDOFF.md not present")


if __name__ == "__main__":
    main()
