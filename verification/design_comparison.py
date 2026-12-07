"""Comparison of five evidence designs on the same random ledgers (supervisor comment 2).

Designs (each returns an estimate and the rows that contribute to it):
  profile      - the specified selection and weighted mean (verify_models.profile).
  gradebook    - one current value per observation: corrections and revocations
                 overwrite, so only the event-time cutoff t applies (tau = inf).
  event_log    - every stored valid row with occurrence <= t and recording <= tau.
  course_proxy - in the manner of O4CM (Inkongngarm et al. 2026): the student's
                 course grade (gradebook value over all of the student's rows in
                 the course) is credited to every skill the course targets.
  zero_fill    - the missing-activity rule of Jovic et al. (2026, Sec 3.3) on top
                 of the specified selection: each available assessment of the
                 skill with no selected row adds a zero (weight 1).

Requirements, each stated without reference to the profile's rules:
  R1 snapshot     the answer at (t, tau) uses only what was recorded by tau:
                  f(L, t, tau) == f(L restricted to recorded <= tau, t, tau).
  R2 replay       shuffled input with one duplicated row gives the same answer.
  R3 revocation   no contributing row belongs to an observation whose latest
                  revision known by tau is a revocation.
  R4 one revision no observation contributes more than one revision.
  R5 admissible   every contributing row concerns the queried skill, from an
                  assessment the graph says assesses it.
  R6 missing      no contribution is invented for an activity without a record
                  (missing evidence is not scored as zero).

Ledgers: verify_models.random_ledger, the generator of the property checks
(seed 7, 1,000 iterations); the shuffle for R2 uses its own derived seed. Graph: one course; assessments A0-A3 assess skills s and k;
the course also targets skill d, which no assessment assesses. Each query picks
a student, a skill in {s, k, d} and cutoffs t, tau.

The profile satisfies all six by construction, so its row is a control, not
evidence of superiority.

Run: python3 design_comparison.py [--output design_comparison_results.json]
"""
from __future__ import annotations
import argparse
import json
import math
import random

import verify_models as vm

ASSESSES = {(f"A{i}", s) for i in range(4) for s in ("s", "k")}
TARGETED = {"s", "k", "d"}
SKILLS_QUERIED = ("s", "k", "d")
INF = math.inf


def _rows_of(records, state):
    by_key = {(e.evidence_id, e.revision): e for e in vm.canonical(records)}
    return [by_key[tuple(k)] for k in state["evidence"]]


def profile(records, u, s, t, tau):
    st = vm.profile(records, u, s, t, tau)
    return st["estimate"], _rows_of(records, st), 0


def gradebook(records, u, s, t, tau):
    st = vm.profile(records, u, s, t, INF)
    return st["estimate"], _rows_of(records, st), 0


def event_log(records, u, s, t, tau):
    rows = [e for e in records if e.student == u and e.skill == s and e.occurred <= t
            and e.recorded <= tau and e.status == "valid"]
    if not rows:
        return None, [], 0
    w = math.fsum(e.weight for e in rows)
    return math.fsum(e.weight * e.score for e in rows) / w, rows, 0


def course_proxy(records, u, s, t, tau):
    if s not in TARGETED:
        return None, [], 0
    mine = [vm.replace(e, skill="course") for e in vm.canonical(records) if e.student == u]
    st = vm.profile(mine, u, "course", t, INF)
    originals = {(e.evidence_id, e.revision): e for e in records}
    return st["estimate"], [originals[tuple(k)] for k in st["evidence"]], 0


def zero_fill(records, u, s, t, tau):
    st = vm.profile(records, u, s, t, tau)
    rows = _rows_of(records, st)
    available = {e.assessment for e in records if e.occurred <= t and e.recorded <= tau}
    missing = [a for a in sorted(available) if (a, s) in ASSESSES and a not in {e.assessment for e in rows}]
    pairs = [(e.weight, e.score) for e in rows] + [(1.0, 0.0)] * len(missing)
    if not pairs:
        return None, [], 0
    w = math.fsum(x for x, _ in pairs)
    return math.fsum(x * z for x, z in pairs) / w, rows, len(missing)


DESIGNS = {"profile": profile, "gradebook": gradebook, "event_log": event_log,
           "course_proxy": course_proxy, "zero_fill": zero_fill}
REQS = ("R1_snapshot", "R2_replay", "R3_revocation", "R4_one_revision", "R5_admissible", "R6_missing")


def same(a, b):
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) < 1e-12)


def label(m, level=0.70):
    return "unassessed" if m is None else ("meets" if m >= level else "below")


def decision_drift(f, records, u, s, t, tau):
    """Retroactive drift: the decision (label at r = 0.70) reported today for
    (t, tau) differs from the one computable from what was recorded by tau."""
    known = [e for e in records if e.recorded <= tau]
    return label(f(records, u, s, t, tau)[0]) != label(f(known, u, s, t, tau)[0])


def violations(f, records, u, s, t, tau, rng_copy):
    m, rows, invented = f(records, u, s, t, tau)
    known = [e for e in records if e.recorded <= tau]
    shuffled = records[:]
    rng_copy.shuffle(shuffled)
    shuffled.append(rng_copy.choice(records))
    latest = {}
    for e in vm.canonical(records):
        if e.occurred <= t and e.recorded <= tau:
            if e.evidence_id not in latest or e.revision > latest[e.evidence_id].revision:
                latest[e.evidence_id] = e
    revoked = {i for i, e in latest.items() if e.status == "revoked"}
    ids = [e.evidence_id for e in rows]
    return {
        "R1_snapshot": not same(m, f(known, u, s, t, tau)[0]),
        "R2_replay": not same(m, f(shuffled, u, s, t, tau)[0]),
        "R3_revocation": any(e.evidence_id in revoked for e in rows),
        "R4_one_revision": len(ids) != len(set(ids)),
        "R5_admissible": any(e.skill != s or (e.assessment, s) not in ASSESSES for e in rows),
        "R6_missing": invented > 0,
    }


def run(seed=7, iterations=1000):
    rng = random.Random(seed)
    counts = {d: {r: 0 for r in REQS} for d in DESIGNS}
    drift = {d: 0 for d in DESIGNS}
    for _ in range(iterations):
        records = vm.random_ledger(rng)
        u, s = rng.choice(vm.STUDENTS), rng.choice(SKILLS_QUERIED)
        t, tau = rng.randint(0, 25), rng.randint(0, 35)
        shuffle_seed = (seed, len(records), u, s, t, tau, records[0].score)
        for name, f in DESIGNS.items():
            r2 = random.Random(str(shuffle_seed))  # every design sees the same shuffle and duplicate
            for req, bad in violations(f, records, u, s, t, tau, r2).items():
                counts[name][req] += bad
            drift[name] += decision_drift(f, records, u, s, t, tau)
    share = {d: {r: round(v / iterations, 3) for r, v in c.items()} for d, c in counts.items()}
    assert all(v == 0 for v in counts["profile"].values()), counts["profile"]
    assert drift["profile"] == 0
    return {"seed": seed, "iterations": iterations, "skills_queried": SKILLS_QUERIED,
            "violations": counts, "violation_share": share,
            "decision_drift": drift, "decision_drift_share": {d: round(v / iterations, 3) for d, v in drift.items()},
            "note": "Profile satisfies all requirements by construction (control row)."}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="design_comparison_results.json")
    res = run()
    with open(ap.parse_args().output, "w") as fh:
        json.dump(res, fh, indent=2)
    print(f"{'design':13}" + "".join(f"{r.split('_')[0]:>6}" for r in REQS))
    for d, row in res["violation_share"].items():
        print(f"{d:13}" + "".join(f"{100 * v:6.1f}" for v in row.values())
              + f"   drift {100 * res['decision_drift_share'][d]:.1f}")
