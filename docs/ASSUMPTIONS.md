# Assumptions

The brief is under-specified deliberately. These are the places a choice had to
be made. Each says what was chosen, why, and what would change the answer.

---

## 1. "Late" = arriving 10+ minutes after scheduled arrival

**This is the load-bearing assumption in the repo.** Nothing in the brief, the
data guide, or Priya's handoff defines "late". So it is a parameter
(`late_threshold_min`) on every tool rather than a constant, and it can be
overruled in one call.

### Why 10

Not a round number picked for looking sensible. The arrival-delay distribution
across all 135 scored trips has a **gap**:

```
delay (min)   trips
  -6 … +9     126     continuous — every integer populated
  10, 11        0     nothing lands here
  12 … 41       9     12, 13, 14, 15, 16, 18, 19, 28, 41
```

Two populations with empty space between them. One is buses subject to traffic
and signals; the other is buses that are actually running late. Ten minutes
sits in the empty space.

The useful property: **any threshold from 10 to 12 gives the identical answer
on this data.** A threshold that can move two minutes without changing a
conclusion is not doing hidden work. Had the choice been 5 or 15, it would be
carrying the finding rather than describing it.

Reproduce with `python audit.py` — the histogram and the gap list are printed.

### What would change it

Cityflo's regional review almost certainly has a number already. If it is not
10, this is wrong and should match theirs — question 1 for Priya. The fix is
one argument, not a rewrite.

---

## 2. Arrival delay, not departure

Riders experience arrival. A bus can leave five minutes late and arrive on
time; that is a well-run service, not a failure.

Departure delay is still computed and returned per trip, because the
*comparison* carries information. On Route 12 every trip departed within two
minutes of schedule and still arrived 12–18 minutes late — which is what moves
the finding from "crew problem" to "the scheduled running time doesn't match
the road." That conclusion is only visible because both numbers are present.

**Risk:** if the regional review scores departure punctuality, this measures
the wrong thing. Question 2 for Priya.

---

## 3. Identical operational rows are one trip

Two rows sharing service date, route, vehicle, and all four timestamps are one
trip reported twice. Counted once; the twin is excluded and names its original.

**Risk:** a genuine repeated service at the identical scheduled minute on the
same vehicle would be wrongly merged. Not possible for one physical bus, so the
rule is safe here — but it is an assumption about the fleet, not about the CSV.

---

## 4. Missing ≠ corrupt

A blank cell means a reading never arrived. A malformed one means it arrived
wrong. They get different flag codes and different explanations, because they
imply different follow-ups: a gap points at the feed, a malformed value points
at the device.

---

## 5. Two defensible readings means score neither

Where a row supports two readings that disagree materially — the mis-tagged
timezone being the live example, at 333 minutes versus 3 — the tool returns
both and scores neither.

The alternative is picking one and presenting a guess as a measurement. On a
number destined for a regional review, that is the failure mode with the
highest cost and the lowest chance of being noticed.

---

## 6. A rate needs at least 3 trips to be called a rate

`MIN_TRIPS_FOR_RATE = 3`. Below it a route is flagged `low_sample` and sorts
below routes with a real week behind them.

Route 21 is the live case: one trip, 41 minutes late, a true 100% late rate
that means nothing. It is still reported — a 41-minute trip is exactly what ops
needs to see — but it cannot claim the worst-route slot.

**This one is a judgement, not a derivation.** Three is defensible and
arbitrary. The right value depends on how often ops asks about low-frequency
routes, which is question 5 for Priya.

---

## 7. Scope

One week (2026-06-15 → 19), Mumbai North, seven routes, 140 rows. Nothing here
extrapolates to other weeks, regions, or seasons, and no tool claims it does.
