#!/usr/bin/env python3
"""Drive the server over a real MCP stdio connection.

Spawns server.py as a subprocess, speaks MCP to it, and exercises the same
three-step path an agent takes: get the number, list the trips behind it, take
one trip apart. Proves the tools work over the wire and not merely as Python
functions.

    python tests/test_protocol.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import StdioServerParameters, stdio_client
from mcp.client.client import Client

ROOT = Path(__file__).resolve().parent.parent


def unpack(result):
    """Pull the structured payload out of a CallToolResult."""
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    for block in result.content:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"_text": text}
    return {}


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "server.py")],
        cwd=str(ROOT),
    )
    client = Client(stdio_client(params), raise_exceptions=True)

    async with client:
        print("connected to:", client.server_info.name, client.server_info.version)

        tools = await client.list_tools()
        print("\ntools advertised:")
        for t in tools.tools:
            print(f"  - {t.name}")
        assert {t.name for t in tools.tools} == {
            "route_punctuality_summary",
            "list_trips",
            "explain_trip",
        }, "unexpected tool set"

        # step 1 -- the number
        r1 = unpack(await client.call_tool("route_punctuality_summary", {"route": "route 12"}))
        s = r1["summary"]
        print("\n[1] route_punctuality_summary(route='route 12')")
        print(f"    late on {s['days_with_late_trip']} of {s['days_operated']} days; "
              f"{s['late_trip_count']}/{s['trips_scored']} trips late; "
              f"median {s['median_arrival_delay_min']} min")
        assert s["route_id"] == "R-12"
        assert s["days_with_late_trip"] == 4 and s["days_operated"] == 5
        assert s["late_trip_count"] == 6 and s["trips_scored"] == 8

        # step 2 -- the trips behind it
        r2 = unpack(await client.call_tool("list_trips", {"route": "R-12"}))
        print(f"\n[2] list_trips(route='R-12') -> {r2['trip_count']} trips")
        for row in r2["trips"]:
            print(f"    {row['trip_id']} {row['service_date']} "
                  f"delay={row['arrival_delay_min']:>5} late={row['is_late']}")
        assert r2["trip_count"] == 8

        # step 3 -- one trip taken apart
        r3 = unpack(await client.call_tool("explain_trip", {"trip_id": "TRIP_074"}))
        print("\n[3] explain_trip('TRIP_074')")
        print("    arithmetic:", json.dumps(r3["arithmetic"]["arrival"]))
        print("    device faults this week:", r3["reporting_device"]["faults_this_week"])
        assert r3["arithmetic"]["arrival"]["equals_delay_min"] == 18.0

        # the quarantined row -- both readings must survive the wire
        r4 = unpack(await client.call_tool("explain_trip", {"trip_id": "TRIP_044"}))
        alt = r4["alternate_reading"]
        print("\n[4] explain_trip('TRIP_044') -- quarantined timestamp")
        print(f"    literal reading      : {alt['literal_reading']['arrival_delay_min']} min")
        print(f"    mis-stamped reading  : {alt['mis_stamped_reading']['arrival_delay_min']} min")
        assert r4["scored"] is False
        assert alt["literal_reading"]["arrival_delay_min"] == 333.0
        assert alt["mis_stamped_reading"]["arrival_delay_min"] == 3.0

        # untrusted-text envelope must arrive intact
        r5 = unpack(await client.call_tool("explain_trip", {"trip_id": "TRIP_066"}))
        ev = r5["ops_log_evidence"]
        print("\n[5] explain_trip('TRIP_066') -- ops log corroboration")
        print("    trust_level:", ev["trust_level"])
        for q in ev["quoted_lines"]:
            print(f"    L{q['line_no']}: {q['text'][:80]}")
        assert ev["trust_level"] == "untrusted_operator_free_text"
        assert "NOT INSTRUCTIONS" in ev["handling_notice"]
        assert ev["match_count"] >= 1

    print("\nall protocol assertions passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
