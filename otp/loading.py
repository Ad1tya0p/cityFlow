"""Load trips.csv into scored records, with every questionable row accounted for.

The rule this module exists to enforce: a row is never silently dropped and
never silently trusted. Each trip carries the raw strings it came from, the
parsed values, and a list of flags explaining what we found. Anything excluded
from the headline numbers says so, with a reason a human can argue with.

Every check here is a general rule keyed on the shape of the data, not on a
trip id. New rows from a future export get judged by the same rules.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

# Cityflo Mumbai runs on IST. Every well-formed timestamp in the export ends
# +05:30; anything else is a telemetry tagging problem, not a real 5.5h event.
IST = timedelta(hours=5, minutes=30)

# A Mumbai commuter route is scheduled at 45-95 min. A reported delay beyond
# this is not a late bus, it is a broken clock. Used as a backstop so a novel
# corruption we did not anticipate still cannot land in a headline number.
IMPLAUSIBLE_DELAY_MIN = 180

# Severity levels.
EXCLUDE = "exclude"  # row (or one metric of it) cannot be scored
WARN = "warn"  # row is scored, but a reviewer should know something


@dataclass(frozen=True)
class Flag:
    code: str
    severity: str
    detail: str

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "detail": self.detail}


@dataclass
class Trip:
    trip_id: str
    service_date: str
    route_id: str
    route_label: str
    vehicle_plate: str
    device_id: str
    raw: dict[str, str]

    sched_dep: datetime | None = None
    act_dep: datetime | None = None
    sched_arr: datetime | None = None
    act_arr: datetime | None = None

    arrival_delay_min: float | None = None
    departure_delay_min: float | None = None

    flags: list[Flag] = field(default_factory=list)

    def add(self, code: str, severity: str, detail: str) -> None:
        self.flags.append(Flag(code, severity, detail))

    @property
    def excluded(self) -> bool:
        """True when this row cannot back an arrival-punctuality number."""
        return self.arrival_delay_min is None or any(
            f.severity == EXCLUDE for f in self.flags
        )

    @property
    def exclusion_reasons(self) -> list[str]:
        return [f.detail for f in self.flags if f.severity == EXCLUDE]

    @property
    def warnings(self) -> list[str]:
        return [f.detail for f in self.flags if f.severity == WARN]

    def as_dict(self, include_raw: bool = False) -> dict:
        out = {
            "trip_id": self.trip_id,
            "service_date": self.service_date,
            "route_id": self.route_id,
            "route_label": self.route_label,
            "vehicle_plate": self.vehicle_plate,
            "device_id": self.device_id,
            "arrival_delay_min": self.arrival_delay_min,
            "departure_delay_min": self.departure_delay_min,
            "scored": not self.excluded,
            "flags": [f.as_dict() for f in self.flags],
        }
        if include_raw:
            out["raw_row"] = dict(self.raw)
            out["parsed"] = {
                "scheduled_departure": _iso(self.sched_dep),
                "actual_departure": _iso(self.act_dep),
                "scheduled_arrival": _iso(self.sched_arr),
                "actual_arrival": _iso(self.act_arr),
            }
        return out


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


# --------------------------------------------------------------------------
# timestamp parsing
# --------------------------------------------------------------------------


class TimestampProblem(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def parse_timestamp(value: str, field_name: str) -> datetime | None:
    """Parse one ISO 8601 cell.

    Returns None for a blank cell (a missing reading is different from a
    corrupt one). Raises TimestampProblem for anything present but unusable,
    so the caller decides what that costs the row.
    """
    text = (value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimestampProblem(
            "unparseable_timestamp",
            f"{field_name}={text!r} is not a valid ISO 8601 timestamp ({exc}).",
        ) from exc
    if dt.tzinfo is None:
        raise TimestampProblem(
            "naive_timestamp",
            f"{field_name}={text!r} carries no UTC offset; every other row in "
            "this export is offset-aware, so it cannot be placed on a timeline.",
        )
    return dt


def reinterpreted_as_ist(dt: datetime) -> datetime:
    """The same wall-clock reading, re-stamped as IST.

    Used only to show a reviewer the alternative reading of a mis-tagged
    timestamp. We never quietly substitute this for the value on file.
    """
    return dt.replace(tzinfo=None).replace(tzinfo=_ist_tz())


def _ist_tz():
    from datetime import timezone

    return timezone(IST)


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------

REQUIRED_COLUMNS = [
    "trip_id",
    "service_date",
    "route_id",
    "route_label",
    "vehicle_plate",
    "device_id",
    "scheduled_departure",
    "actual_departure",
    "scheduled_arrival",
    "actual_arrival",
]


@dataclass
class Dataset:
    trips: list[Trip]
    source_path: str
    source_sha256: str
    rows_read: int

    @property
    def scored(self) -> list[Trip]:
        return [t for t in self.trips if not t.excluded]

    @property
    def excluded(self) -> list[Trip]:
        return [t for t in self.trips if t.excluded]

    def by_id(self, trip_id: str) -> Trip | None:
        key = trip_id.strip().upper()
        for t in self.trips:
            if t.trip_id.upper() == key:
                return t
        return None

    def provenance(self) -> dict:
        """Attached to every tool result so a number can be traced to a file."""
        return {
            "source_file": self.source_path,
            "sha256": self.source_sha256,
            "rows_read": self.rows_read,
            "rows_scored": len(self.scored),
            "rows_excluded": len(self.excluded),
        }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def load_trips(path: str | Path) -> Dataset:
    path = Path(path)
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    missing = [c for c in REQUIRED_COLUMNS if rows and c not in rows[0]]
    if missing:
        raise ValueError(f"{path} is missing required columns: {missing}")

    trips = [_build_trip(r) for r in rows]
    _flag_duplicates(trips)
    _flag_device_reliability(trips)

    return Dataset(
        trips=trips,
        source_path=str(path),
        source_sha256=_sha256(path),
        rows_read=len(rows),
    )


def _build_trip(row: dict[str, str]) -> Trip:
    trip = Trip(
        trip_id=(row.get("trip_id") or "").strip(),
        service_date=(row.get("service_date") or "").strip(),
        route_id=(row.get("route_id") or "").strip(),
        route_label=(row.get("route_label") or "").strip(),
        vehicle_plate=(row.get("vehicle_plate") or "").strip(),
        device_id=(row.get("device_id") or "").strip(),
        raw={k: (v or "") for k, v in row.items()},
    )

    fields = {
        "scheduled_departure": "sched_dep",
        "actual_departure": "act_dep",
        "scheduled_arrival": "sched_arr",
        "actual_arrival": "act_arr",
    }
    for column, attr in fields.items():
        try:
            setattr(trip, attr, parse_timestamp(row.get(column, ""), column))
        except TimestampProblem as problem:
            # The whole row goes, not just the affected metric. A device that
            # emitted an impossible value on one field of a trip was not
            # keeping good time during that trip, so its other readings for the
            # same trip are not independent evidence. Scoring the arrival
            # because the arrival happened to parse would be trusting the same
            # faulty clock twice.
            trip.add(
                problem.code,
                EXCLUDE,
                f"{problem.detail} The trip is excluded entirely: the "
                "remaining timestamps come from the same reporting device on "
                "the same run, so they are not independently trustworthy.",
            )

    _check_offsets(trip)
    _compute_delays(trip)
    _check_ordering(trip)
    _check_plausibility(trip)
    return trip


def _check_offsets(trip: Trip) -> None:
    """Catch timestamps tagged with an offset other than IST.

    A wrong offset does not look like corruption -- it parses cleanly and
    produces a confident, enormous number. Read literally the row says the bus
    was hours late; read as a mis-stamped local clock it may be perfectly fine.
    Those two readings are too far apart to pick between without the telemetry
    team, so the row is quarantined rather than scored either way.
    """
    for column, attr in (
        ("scheduled_departure", "sched_dep"),
        ("actual_departure", "act_dep"),
        ("scheduled_arrival", "sched_arr"),
        ("actual_arrival", "act_arr"),
    ):
        dt: datetime | None = getattr(trip, attr)
        if dt is None or dt.utcoffset() == IST:
            continue
        offset = dt.utcoffset()
        trip.add(
            "non_ist_offset",
            EXCLUDE,
            f"{column} is tagged {_fmt_offset(offset)} while every other "
            f"timestamp in this export is +05:30 (IST). Cityflo Mumbai runs on "
            f"IST, so this is a device tagging fault, not a real event. "
            f"Quarantined: the literal reading and the "
            f"re-stamped-as-IST reading disagree by "
            f"{abs((IST - offset).total_seconds()) / 60:.0f} minutes, and "
            f"picking one without the telemetry team would be a guess.",
        )


def _fmt_offset(offset: timedelta | None) -> str:
    if offset is None:
        return "no offset"
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}"


def _compute_delays(trip: Trip) -> None:
    """Delay is computed here, in code, once. Nothing downstream re-derives it."""
    if trip.sched_arr and trip.act_arr:
        trip.arrival_delay_min = round(
            (trip.act_arr - trip.sched_arr).total_seconds() / 60.0, 1
        )
    elif trip.act_arr and not trip.sched_arr and not _has_code(trip, "unparseable_timestamp"):
        trip.add(
            "missing_scheduled_arrival",
            EXCLUDE,
            "scheduled_arrival is blank, so there is no baseline to measure "
            "arrival punctuality against. The trip ran; it cannot be scored.",
        )

    if trip.sched_dep and trip.act_dep:
        trip.departure_delay_min = round(
            (trip.act_dep - trip.sched_dep).total_seconds() / 60.0, 1
        )


def _has_code(trip: Trip, code: str) -> bool:
    return any(f.code == code for f in trip.flags)


def _check_ordering(trip: Trip) -> None:
    """A bus cannot arrive before it departs."""
    if trip.act_dep and trip.act_arr and trip.act_arr < trip.act_dep:
        gap = (trip.act_dep - trip.act_arr).total_seconds() / 60.0
        trip.add(
            "arrival_before_departure",
            EXCLUDE,
            f"actual_arrival is {gap:.0f} minutes before actual_departure, "
            "which is physically impossible. The reporting device's clock is "
            "unreliable for this trip.",
        )


def _check_plausibility(trip: Trip) -> None:
    """Backstop for corruption we did not specifically anticipate."""
    for label, value in (
        ("arrival", trip.arrival_delay_min),
        ("departure", trip.departure_delay_min),
    ):
        if value is None or abs(value) < IMPLAUSIBLE_DELAY_MIN:
            continue
        if _has_code(trip, "non_ist_offset"):
            continue  # already explained by a more specific rule
        trip.add(
            "implausible_delay",
            EXCLUDE,
            f"reported {label} delay of {value:.0f} minutes exceeds the "
            f"{IMPLAUSIBLE_DELAY_MIN}-minute plausibility bound for a route "
            "scheduled at well under two hours. Treated as a telemetry fault.",
        )


def _flag_duplicates(trips: list[Trip]) -> None:
    """Identical operational rows under different trip ids.

    Counting both would double-weight one real trip in every rate we report.
    We keep the first occurrence and exclude the rest, naming the twin so a
    reviewer can confirm the call rather than take it on faith.
    """
    seen: dict[tuple, str] = {}
    for trip in trips:
        signature = (
            trip.service_date,
            trip.route_id,
            trip.vehicle_plate,
            trip.raw.get("scheduled_departure", ""),
            trip.raw.get("actual_departure", ""),
            trip.raw.get("scheduled_arrival", ""),
            trip.raw.get("actual_arrival", ""),
        )
        if not trip.route_id:
            continue
        first = seen.get(signature)
        if first is None:
            seen[signature] = trip.trip_id
            continue
        trip.add(
            "duplicate_row",
            EXCLUDE,
            f"every operational field is identical to {first}. One trip "
            "reported twice; counted once so it does not double-weight the "
            f"rate. Retained under {first}.",
        )


# A device with several bad rows in one week is a hardware problem. Readings
# from it still count -- we have nothing better -- but a reviewer should see
# the context before leaning on them.
DEVICE_SUSPECT_THRESHOLD = 2


def _flag_device_reliability(trips: list[Trip]) -> None:
    faults: dict[str, list[str]] = {}
    for trip in trips:
        if not trip.device_id:
            continue
        if any(
            f.code in ("unparseable_timestamp", "arrival_before_departure", "naive_timestamp")
            for f in trip.flags
        ):
            faults.setdefault(trip.device_id, []).append(trip.trip_id)

    suspect = {d: ids for d, ids in faults.items() if len(ids) >= DEVICE_SUSPECT_THRESHOLD}
    for trip in trips:
        ids = suspect.get(trip.device_id)
        if not ids or trip.trip_id in ids:
            continue
        trip.add(
            "suspect_device",
            WARN,
            f"device {trip.device_id} produced malformed timestamps on "
            f"{len(ids)} other trips this week ({', '.join(ids)}). This "
            "reading parsed cleanly and is counted, but the unit is unreliable.",
        )


def device_fault_summary(dataset: Dataset) -> list[dict]:
    """Per-device fault counts, so 'the GPS was flaky' becomes a number."""
    stats: dict[str, dict] = {}
    for trip in dataset.trips:
        entry = stats.setdefault(
            trip.device_id, {"device_id": trip.device_id, "trips": 0, "faulty_trips": []}
        )
        entry["trips"] += 1
        hard = [
            f.code
            for f in trip.flags
            if f.severity == EXCLUDE and f.code != "duplicate_row"
        ]
        if hard:
            entry["faulty_trips"].append({"trip_id": trip.trip_id, "codes": hard})
    out = []
    for entry in stats.values():
        entry["faulty_trip_count"] = len(entry["faulty_trips"])
        if entry["faulty_trip_count"]:
            out.append(entry)
    return sorted(out, key=lambda e: -e["faulty_trip_count"])
