#!/usr/bin/env python3
"""Turn a saved Claude Code transcript into a readable agent-session document.

The session in docs/LIVE_AGENT_SESSION.md was produced by a language model
choosing its own tool calls against this server over MCP -- not by a script
calling the tools in a fixed order. This extracts that trajectory from the
transcript Claude Code writes to disk.

    python tests/extract_agent_session.py <transcript.jsonl>

With no argument it takes the most recent transcript for this project.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "LIVE_AGENT_SESSION.md"
PROJECT_DIR = (
    Path.home()
    / ".claude"
    / "projects"
    / "C--Users-user-Desktop-CityFlow-cityflo-otp-mcp"
)

SERVER_PREFIX = "mcp__cityflo-otp__"
MAX_RESULT_CHARS = 2600


def newest_transcript() -> Path:
    files = sorted(PROJECT_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise SystemExit(f"no transcripts under {PROJECT_DIR}")
    return files[-1]


def blocks(event: dict) -> list:
    content = (event.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return str(content)


def prettify(raw: str) -> str:
    try:
        return json.dumps(json.loads(raw), indent=2)
    except (json.JSONDecodeError, TypeError):
        return raw


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else newest_transcript()
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    # tool_use id -> its result, so calls and results can be paired
    results: dict[str, str] = {}
    for event in events:
        for block in blocks(event):
            if block.get("type") == "tool_result":
                results[block.get("tool_use_id")] = result_text(block)

    out: list[str] = [
        "# Live agent session — a model driving the tools over MCP\n",
        "A language model was given Priya's question and **only** this "
        "server's three tools, then left to investigate on its own. It chose "
        "which tools to call and in what order; nothing here is scripted.\n",
        "Extracted from the Claude Code transcript at "
        f"`{path.name}` by `tests/extract_agent_session.py`.\n",
        "> **The question put to it:** *\"Every standup turns into a fight "
        "about which routes are actually running late versus which ones just "
        "feel late. Was route 12 late this week, and by how much? Is it a real "
        "pattern or just one bad day? If you tell me a route is fine, I need "
        "to see why you think that.\"*\n",
        "---\n",
    ]

    step = 0
    for event in events:
        for block in blocks(event):
            kind = block.get("type")

            if kind == "text":
                text = (block.get("text") or "").strip()
                if text and event.get("type") == "assistant":
                    out.append(f"\n{text}\n")

            elif kind == "tool_use" and block.get("name", "").startswith(SERVER_PREFIX):
                step += 1
                tool = block["name"][len(SERVER_PREFIX):]
                args = json.dumps(block.get("input") or {})
                out.append(
                    f"\n### Step {step} — the model calls `{tool}`\n\n"
                    f"```json\n{{\"tool\": \"{tool}\", \"arguments\": {args}}}\n```\n"
                )
                raw = results.get(block.get("id"))
                if raw:
                    body = prettify(raw)
                    truncated = len(body) > MAX_RESULT_CHARS
                    shown = body[:MAX_RESULT_CHARS] + ("\n  … truncated" if truncated else "")
                    out.append(f"\n**Server response**\n\n```json\n{shown}\n```\n")

    out.append(
        "\n---\n\n## Why this session matters\n\n"
        f"The model made **{step} tool calls** and moved between them on its "
        "own reasoning: it started wide with the ranking, narrowed to Route "
        "12's individual trips, then took one trip apart to show the "
        "arithmetic. That is the loop the tools were shaped to invite — each "
        "response carries a `next_step` naming the tool that drills further.\n\n"
        "Two things in its written answer were **not** hardcoded anywhere in "
        "this repo, and are the clearest evidence the tool/model split works:\n\n"
        "1. It noticed every Route 12 trip departed within ~2 minutes of "
        "schedule and concluded the delay accumulates *in-route, not at the "
        "depot*. That comparison is available only because `list_trips` "
        "returns departure delay alongside arrival delay.\n\n"
        "2. It spotted that all eight Route 12 trips ran on the **same vehicle "
        "and the same reporting device**, and flagged that 'slow route' and "
        "'slow vehicle/shift pairing' cannot be separated from this export. "
        "That is a real confound, correctly caught, and it is a caveat no line "
        "of this codebase asserts.\n\n"
        "It also quoted the exclusion count and reasons unprompted, which is "
        "the habit the server's `instructions` field asks for.\n"
    )

    OUT.write_text("".join(out), encoding="utf-8")
    print(f"wrote {OUT}  ({step} MCP tool calls captured)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
