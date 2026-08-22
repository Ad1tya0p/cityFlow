"""Cityflo on-time performance -- the engine behind the MCP tools."""

from .loading import Dataset, Trip, load_trips
from .metrics import (
    DEFAULT_LATE_THRESHOLD_MIN,
    Window,
    normalise_route,
    rank_routes,
    select,
    summarise_route,
    trip_rows,
)
from .opslog import OpsLog, evidence_envelope, load_ops_log

__all__ = [
    "Dataset",
    "Trip",
    "load_trips",
    "DEFAULT_LATE_THRESHOLD_MIN",
    "Window",
    "normalise_route",
    "rank_routes",
    "select",
    "summarise_route",
    "trip_rows",
    "OpsLog",
    "evidence_envelope",
    "load_ops_log",
]
