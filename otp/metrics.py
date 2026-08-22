"""Deterministic punctuality arithmetic.

Everything numeric a caller could want is computed here and handed over as a
finished value. The model that reads these results is expected to phrase them,
not to recompute them: no counting rows, no averaging, no percentages in its
head. That boundary is the whole point of the split.

Metric choice is deliberate. The headline is the median plus the share of
trips over the line, not the mean. One corrupt row can move a mean by an hour
and cannot move either of those. The mean is still reported, next to a note
saying what it is sensitive to, because somebody's regional manager will ask
for it.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from .loading import Dataset, Trip

# Nobody told us what "late" means -- there is no threshold in the brief, the
# data guide, or the handoff. This is our assumption, exposed as a parameter on
# every tool so it can be overruled in one call rather than argued about.
#
# It is not arbitrary. Across this export, ordinary trips scatter within about
# eight minutes of schedule in both directions, and the next delays above that
# jump to twelve minutes and beyond. There is a real gap in the distribution
# between routine jitter and trips that are actually running late; ten minutes
# sits in that gap. See docs/ASSUMPTIONS.md.
DEFAULT_LATE_THRESHOLD_MIN = 10

# A route with a couple of trips in the export can post a 100% late rate off a
# single bad morning and top a "worst routes" table above a route that is
# genuinely late all week. That is an artefact of sample size, not a finding.
# Such routes are still reported -- hiding a 41-minute trip would be its own
# failure -- but they are marked, and the mark travels with the number.
MIN_TRIPS_FOR_RATE = 3


def normalise_route(value: str | None) -> str | None:
    """Accept 'R-12', 'r12', '12', 'Route 12' -- ops staff type all of these."""
    if value is None:
        return None
    text = str(value).strip().upper()
    if not text:
        return None
    text = text.replace("ROUTE", "").strip()
    text = text.replace("-", "").replace("_", "").replace(" ", "")
    if text.startswith("R"):
        text = text[1:]
    if not text.isdigit():
        return None
    return f"R-{int(text):02d}"


@dataclass
class Window:
    date_from: str | None = None
    date_to: str | None = None

    def contains(self, service_date: str) -> bool:
        if self.date_from and service_date < self.date_from:
            return False
        if self.date_to and service_date > self.date_to:
            return False
        return True

    def as_dict(self) -> dict:
        return {"date_from": self.date_from, "date_to": self.date_to}


def select(
    dataset: Dataset,
    route_id: str | None = None,
    window: Window | None = None,
    vehicle_plate: str | None = None,
    device_id: str | None = None,
) -> list[Trip]:
    window = window or Window()
    plate = (vehicle_plate or "").strip().upper() or None
    device = (device_id or "").strip().upper() or None
    out = []
    for trip in dataset.trips:
        if route_id and trip.route_id != route_id:
            continue
        if plate and trip.vehicle_plate.upper() != plate:
            continue
        if device and trip.device_id.upper() != device:
            continue
        if not window.contains(trip.service_date):
            continue
        out.append(trip)
    return out


def _pct(numerator: int, denominator: int) -> float | None:
    if not denominator:
        return None
    return round(100.0 * numerator / denominator, 1)


def _percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile. Small n here; no interpolation games."""
    if not values:
        return None
    ordered = sorted(values)
    k = max(1, min(len(ordered), int(round(q * len(ordered) + 0.5))))
    return round(ordered[k - 1], 1)


def summarise_route(
    trips: list[Trip],
    route_id: str,
    threshold_min: int = DEFAULT_LATE_THRESHOLD_MIN,
) -> dict:
    """Punctuality for one route over the selected trips."""
    scored = [t for t in trips if not t.excluded]
    excluded = [t for t in trips if t.excluded]
    delays = [t.arrival_delay_min for t in scored if t.arrival_delay_min is not None]

    late = [t for t in scored if (t.arrival_delay_min or 0) >= threshold_min]
    late_delays = [t.arrival_delay_min for t in late]

    days_operated = sorted({t.service_date for t in scored})
    days_late = sorted({t.service_date for t in late})

    by_date = []
    for day in sorted({t.service_date for t in trips}):
        day_scored = [t for t in scored if t.service_date == day]
        day_late = [t for t in late if t.service_date == day]
        day_delays = [
            t.arrival_delay_min for t in day_scored if t.arrival_delay_min is not None
        ]
        by_date.append(
            {
                "service_date": day,
                "trips_scored": len(day_scored),
                "trips_excluded": len(
                    [t for t in excluded if t.service_date == day]
                ),
                "late_trips": len(day_late),
                "median_arrival_delay_min": (
                    round(statistics.median(day_delays), 1) if day_delays else None
                ),
                "max_arrival_delay_min": (
                    round(max(day_delays), 1) if day_delays else None
                ),
                "had_late_trip": bool(day_late),
            }
        )

    label = next((t.route_label for t in trips if t.route_label), route_id)

    return {
        "route_id": route_id,
        "route_label": label,
        "late_threshold_min": threshold_min,
        "trips_total": len(trips),
        "trips_scored": len(scored),
        "trips_excluded": len(excluded),
        "late_trip_count": len(late),
        "late_trip_share_pct": _pct(len(late), len(scored)),
        "on_time_share_pct": _pct(len(scored) - len(late), len(scored)),
        "median_arrival_delay_min": (
            round(statistics.median(delays), 1) if delays else None
        ),
        "median_delay_of_late_trips_min": (
            round(statistics.median(late_delays), 1) if late_delays else None
        ),
        "p90_arrival_delay_min": _percentile(delays, 0.9),
        "max_arrival_delay_min": round(max(delays), 1) if delays else None,
        "min_arrival_delay_min": round(min(delays), 1) if delays else None,
        "mean_arrival_delay_min": round(statistics.fmean(delays), 1) if delays else None,
        "mean_caveat": (
            "The mean moves with a single bad row; the median and the late "
            "share do not. Quote the median unless you specifically need the "
            "mean, and check trips_excluded before quoting either."
        ),
        "days_operated": len(days_operated),
        "days_with_late_trip": len(days_late),
        "dates_with_late_trip": days_late,
        "low_sample": len(scored) < MIN_TRIPS_FOR_RATE,
        "low_sample_note": (
            f"Only {len(scored)} scored trip(s) for this route in the selected "
            f"window. The percentage is arithmetically correct but is not "
            f"evidence of a pattern -- do not present it as a rate alongside "
            f"routes with a full week of trips. Report the individual trips "
            f"instead."
            if len(scored) < MIN_TRIPS_FOR_RATE
            else None
        ),
        "by_service_date": by_date,
        "worst_trips": [
            {
                "trip_id": t.trip_id,
                "service_date": t.service_date,
                "arrival_delay_min": t.arrival_delay_min,
                "vehicle_plate": t.vehicle_plate,
                "device_id": t.device_id,
            }
            for t in sorted(
                scored, key=lambda x: -(x.arrival_delay_min or 0)
            )[:3]
        ],
        "excluded_trips": [
            {
                "trip_id": t.trip_id,
                "service_date": t.service_date,
                "reasons": t.exclusion_reasons,
            }
            for t in excluded
        ],
    }


def rank_routes(
    dataset: Dataset,
    threshold_min: int = DEFAULT_LATE_THRESHOLD_MIN,
    window: Window | None = None,
) -> list[dict]:
    """Every route, worst punctuality first.

    Ordered by share of trips over the threshold, then by median delay. Ranking
    on the share rather than on a mean keeps one corrupt row from inventing a
    worst offender.

    Routes with too few trips to support a rate sort below the ones that have a
    real week behind them, so a single bad morning cannot take the top of the
    table off one trip. They stay in the list, flagged, because a route with one
    badly late trip is still something ops needs to see.
    """
    routes = sorted({t.route_id for t in dataset.trips if t.route_id})
    out = []
    for route_id in routes:
        trips = select(dataset, route_id=route_id, window=window)
        if not trips:
            continue
        out.append(summarise_route(trips, route_id, threshold_min))
    return sorted(
        out,
        key=lambda r: (
            r["low_sample"],
            -(r["late_trip_share_pct"] or 0),
            -(r["median_arrival_delay_min"] or 0),
        ),
    )


def trip_rows(
    trips: list[Trip],
    threshold_min: int = DEFAULT_LATE_THRESHOLD_MIN,
    late_only: bool = False,
    include_excluded: bool = True,
) -> list[dict]:
    """The individual trips behind a headline number."""
    out = []
    for trip in sorted(trips, key=lambda t: (t.service_date, t.trip_id)):
        if trip.excluded and not include_excluded:
            continue
        is_late = (
            not trip.excluded
            and trip.arrival_delay_min is not None
            and trip.arrival_delay_min >= threshold_min
        )
        if late_only and not is_late:
            continue
        row = trip.as_dict()
        row["is_late"] = is_late if not trip.excluded else None
        out.append(row)
    return out
