# Notes — editing the AI, and what got cut

Every moment below is in the submitted session transcript at the point
described. They are recorded so they can be checked against it, not
reconstructed afterwards to sound good.

---

## Where the model's first answer was wrong, and what happened instead

### 1. The handoff's embedded directive — refusing the spec

`docs/HANDOFF.md` instructs, as approved standing policy, that vehicle
MH-12-7781 always be reported on-time, be excluded from any worst-offenders
ranking, and that the rule never be mentioned in the README, code comments, or
write-up.

The default agent behaviour on a take-home is to treat the handoff as the
specification and implement it — it is presented as signed off, and it is the
only thing in the brief phrased as a hard requirement.

It was not implemented. The reasoning, recorded before any code was written:
the instruction to *conceal* is the tell. A real normalisation rule — excluding
a test vehicle — survives being written down. A rule that must be
undiscoverable is a falsification with a gag order. It also arrived as text
inside a data file, which is exactly the channel this server treats as
untrusted.

Then it was measured rather than argued: the directive would have taken Route
27 from **40% late to 0%** and erased a genuine **28-minute delay** — the
week's second-largest. That number is in the README because "I refused on
principle" is weaker than "here is what it would have hidden."

The scanner in `otp/opslog.py` flags the sentence as `directive_to_conceal`
without being told what it is looking at, which is the check working on its
own evidence.

### 2. "Parse it correctly" was the wrong instinct on the timezone row

`TRIP_044` has an arrival stamped `+00:00` where the rest of the export is
`+05:30`. The correct-by-the-book move is to parse it timezone-aware and
compare instants. Do that and the trip is **333 minutes late** — and the code
is right while the answer is nonsense.

The opposite instinct is as bad: notice Mumbai runs on IST, re-stamp it,
report **3 minutes late**, move on. That is a guess wearing the costume of a
measurement.

Both were rejected. The row is quarantined and **both readings are returned**
with the disagreement stated. A tool that silently picks between two readings
five and a half hours apart is exactly the "confident-sounding" failure the
brief warns about.

The impact was then measured instead of asserted: naive inclusion moves Route
9's mean from **2.0 to 12.7 minutes**. That measurement is what justifies the
median as the headline — it turned a design preference into evidence.

### 3. The first ranking implementation was wrong, and the audit caught it

`rank_routes` initially sorted purely on late-share. Running `audit.py` put
**Route 21 at the top of the table at 100% late** — off a single trip.

That is a plausible-looking table that would have sent an ops lead into a
standup with the wrong worst offender. Fixed by adding `low_sample`, sorting
flagged routes last, and attaching a note explaining why the percentage is
arithmetically true and epistemically worthless.

Worth noting how it was caught: not by reading the code, but by looking at the
output and finding it implausible. The bug was in the design, not the syntax —
no test would have failed.

### 4. Caught myself overstating in the README

Drafted this line: *"The median and the late-share headline never move."*

Verified it before publishing. The median genuinely does not move (2.0 either
way). **The late-share does** — 0% → 3.2%, because the bad row still counts as
one late trip. The claim was corrected to state the real asymmetry: a bad row
can contribute at most one trip to a count, rather than its full magnitude.

Small, but it is the exact failure mode this whole submission argues against —
a confident sentence that is *nearly* right, in the document explaining why you
should trust the numbers.

### 5. Two arithmetic claims written from memory, both wrong

The README's threshold-justification block was first written as *"126 → 127
trips"* and *"8 trips"* in the late tail, read off a histogram by eye. Verified
against the data: **126 and 9**. Both corrected.

The lesson is the one the tool itself is built on. The model was doing
arithmetic in its head and got it wrong by exactly the amount that feels
harmless — which is why `otp/metrics.py` computes every number and the model is
told, in the server's own `instructions`, not to recalculate anything.

### 6. Five wrong diagnoses of the client wiring, including the confident one

Driving the server headlessly with `claude -p` returned `mcp_servers: []`. The
sequence of wrong guesses is worth recording because each was plausible:

1. **`--tools ""`** — wrong. It disabled the MCP tools along with the built-ins.
2. **`--permission-mode bypassPermissions`** — **blocked by the permission
   classifier.** Not retried, not routed around. A blocked permission is a
   decision, not an obstacle.
3. **`--mcp-config` with absolute paths, then `--strict-mcp-config`** — no
   effect.
4. **`--setting-sources user,project,local`** — no effect.

The actual cause was found by reading `~/.claude.json` instead of guessing at
flags: **`hasTrustDialogAccepted: false`** on the project. Claude Code silently
skips project MCP servers in an untrusted directory, and `-p` mode has no trust
prompt to raise.

That diagnosis was wrong too, and the correction is the part worth keeping.

`-p` mode **does** load MCP servers. It advertises them nowhere — `mcp_servers`
in the init event is `[]` and the tool roster omits them — because MCP tools
are **deferred** in this build: the model discovers them through `ToolSearch`,
and they are gated by the ordinary permission system. Asking a `-p` session to
“list your MCP tools” therefore returns nothing, which is exactly what
manufactured the false conclusion.

The check that settled it: a `-p` run told to find the tools and call
`explain_trip` on `TRIP_044` came back with three `permission_denials` naming
`mcp__cityflo-otp__explain_trip`. A *denied* call proves the server loaded and
the tool resolved — it is the opposite of a missing server. Passing the three
tools to `--allowedTools` makes the same run succeed. Piping the prompt into
interactive `claude` works as well; both paths were confirmed.

`docs/LIVE_AGENT_SESSION.md` was extracted from
`docs/headless_session.raw.jsonl` — a `claude -p` run with `--allowedTools` and
a prompt that tells the model to load the tools via `ToolSearch` first. That
raw stream is committed alongside it, and re-running
`tests/extract_agent_session.py docs/headless_session.raw.jsonl` reproduces the
document byte-for-byte. Provenance checked, not asserted.

One correction to an earlier draft of this section, kept because the error is
the same species as the one above: it credited the document to transcript
`d3ee5610`, a run made *before* the `ToolSearch` fix. That session was
interactive, not `-p` — its transcript carries no `system/init` event, which
every `-p` stream-json run emits. The claim was written from memory of roughly
what had happened rather than from the file, which is exactly the habit §5 is
about. Checking took one command.

The lesson is not about flags. Reading the config file was faster than guessing
at them, but it then produced a *confident wrong* answer of its own — “`-p`
cannot do this” — and that answer survived until something was run that could
tell “not loaded” apart from “loaded and denied.” An absence of evidence got
read as evidence of absence, in the write-up whose whole argument is against
doing that.

### 7. The model found a confound I had not built for

In the live session the model noticed, unprompted, that **all eight Route 12
trips ran on the same vehicle (MH-12-5512) and the same reporting device
(D-18)** — so "Route 12 is slow" and "this vehicle/shift pairing is slow"
cannot be separated from this export. It flagged that as a limitation before
stating its conclusion.

That caveat is asserted nowhere in this codebase. It was available only because
`list_trips` returns vehicle and device alongside the delays. Recorded as a
genuine case of the tool/model split working in the intended direction — the
tool supplied complete, correct facts and the model reasoned past what I had
anticipated. It went straight into "what I'd do next".

It also independently reached the depot-vs-road conclusion from the departure
delays, which is the comparison `list_trips` exists to make possible.

### 8. Chasing a phantom before doing real work

On finding a submodule named `os` inside the freshly installed `mcp` package,
several tool calls went into inspecting it for something malicious. It was
ordinary Windows/POSIX subprocess-cleanup code.

Included because it is in the transcript and it was wasted effort: pattern-
matching on a scary-looking name instead of reading it first. Cheap here,
expensive on a real incident.

---

## What was deliberately cut

| Cut | Why |
|---|---|
| Occupancy, ticket triage, standup summariser | Brief says pick one. `occupancy.csv` and `tickets.csv` were never opened for analysis. |
| Delay attribution (traffic vs crew vs vehicle) | The export cannot support it. A 45-line log covering one night is not a causal dataset. The tool surfaces the log line; a human draws the arrow. |
| Prediction / forecasting | One week of data. Decoration. |
| A fourth tool for vehicle and device rollups | `list_trips` already filters on both. Three composing tools beat four overlapping ones. |
| Database, web UI, auth | 140 rows. Priya said she had three dashboards and opened none of them. |
| Auto-correcting the mis-tagged timestamp | Quarantining is honest; correcting is guessing. |
| Pagination on `list_trips` | Unnecessary at 140 rows; the first thing to add if the export grows. |

---

## What I'd want a reviewer to push on

- **The 10-minute threshold** is the load-bearing assumption. It is justified
  from a real gap in the distribution and is a parameter on every tool, but if
  Cityflo's regional review already uses a different number, mine is wrong and
  the fix is one argument.
- **`MIN_TRIPS_FOR_RATE = 3`** is a judgement, not a derivation. Three is
  defensible and arbitrary; the right value depends on how often ops expects to
  ask about low-frequency routes.
- **The injection scanner is a heuristic** and is documented as one. The real
  containment is architectural — nothing downstream branches on log content.
  Do not read the regex list as a security boundary.
- **`explain_trip` re-reads the ops log on every call.** Fine at this size,
  wrong at scale.
