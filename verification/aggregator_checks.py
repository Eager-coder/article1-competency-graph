"""Aggregator independence: the selection rules of profile() fix the set Q of
contributing observations; the estimate m is one policy function of Q.

This script keeps the selection of profile() unchanged and replaces the weighted
mean with three alternatives (weighted median, minimum, unweighted mean). On the
same random ledgers as the property checks (seed 7, 1,000 iterations) it checks,
for every aggregator:
  P1  estimate within [min z, max z] of Q, hence in [0, 1];
  P2  undefined exactly when Q is empty;
  P3  revisions recorded after tau leave the estimate unchanged;
  P4  shuffled input with a duplicate record gives the same estimate.
It also reports how often the label at level r = 0.70 differs from the weighted
mean among states with two or more contributions. Scores are uniform synthetic
values, so these shares only show that the choice matters, not by how much in
practice.

Run from this folder: python3 aggregator_checks.py [--output aggregator_results.json]
"""
from __future__ import annotations
import argparse
import json
import math
import random
from dataclasses import replace

import verify_models as vm


def weighted_mean(q):
    W = math.fsum(e.weight for e in q)
    return math.fsum(e.weight * e.score for e in q) / W


def weighted_median(q):
    """Lower weighted median: smallest score whose cumulative weight reaches W/2."""
    W = math.fsum(e.weight for e in q)
    acc = 0.0
    for e in sorted(q, key=lambda e: (e.score, e.evidence_id)):
        acc += e.weight
        if acc >= W / 2 - 1e-12:
            return e.score
    raise AssertionError("unreachable")


def minimum(q):
    return min(e.score for e in q)


def unweighted_mean(q):
    return math.fsum(e.score for e in q) / len(q)


AGGREGATORS = {"weighted_mean": weighted_mean, "weighted_median": weighted_median,
               "minimum": minimum, "unweighted_mean": unweighted_mean}


def selected(records, student, skill, t, tau):
    """Q exactly as profile() selects it."""
    state = vm.profile(records, student, skill, t, tau)
    by_key = {(e.evidence_id, e.revision): e for e in vm.canonical(records)}
    return state, [by_key[(i, r)] for i, r in state["evidence"]]


def estimate(records, student, skill, t, tau, agg):
    _, q = selected(records, student, skill, t, tau)
    return AGGREGATORS[agg](q) if q else None


def label(value, level=0.70):
    return "meets" if value >= level else "below"


def run(seed=7, iterations=1000, level=0.70):
    rng = random.Random(seed)
    multi = 0
    differs = {a: 0 for a in AGGREGATORS if a != "weighted_mean"}
    for _ in range(iterations):
        records = vm.random_ledger(rng)
        student, skill = rng.choice(vm.STUDENTS), rng.choice(vm.SKILLS)
        t, tau = rng.randint(0, 25), rng.randint(0, 35)
        state, q = selected(records, student, skill, t, tau)
        shuffled = records[:]
        rng.shuffle(shuffled)
        shuffled.append(rng.choice(records))
        future = []
        for e in {e.evidence_id: e for e in records}.values():
            later = max(r.recorded for r in records if r.evidence_id == e.evidence_id)
            top = max(r.revision for r in records if r.evidence_id == e.evidence_id)
            future.append(replace(e, revision=top + 1, recorded=max(later, tau) + 1,
                                  score=rng.random(), status=rng.choice(["valid", "revoked"])))
        values = {}
        for agg, f in AGGREGATORS.items():
            m = f(q) if q else None
            assert (m is None) == (not q) == (state["estimate"] is None)  # P2
            if m is not None:
                lo, hi = min(e.score for e in q), max(e.score for e in q)
                assert lo - 1e-12 <= m <= hi + 1e-12 and 0 <= m <= 1  # P1
            assert estimate(shuffled, student, skill, t, tau, agg) == m  # P4
            assert estimate(records + future, student, skill, t, tau, agg) == m  # P3
            values[agg] = m
        assert values["weighted_mean"] is None or abs(values["weighted_mean"] - state["estimate"]) < 1e-12
        if len(q) >= 2:
            multi += 1
            for agg in differs:
                differs[agg] += label(values[agg], level) != label(values["weighted_mean"], level)
    return {"seed": seed, "iterations": iterations, "level": level,
            "aggregators": list(AGGREGATORS), "properties_P1_P4_passed_for_all": True,
            "states_with_two_or_more_contributions": multi,
            "label_differs_from_weighted_mean": differs,
            "label_differs_share": {a: round(v / multi, 4) for a, v in differs.items()},
            "note": "Uniform synthetic scores; shares show sensitivity to the aggregator, not a real-data rate."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="aggregator_results.json")
    args = p.parse_args()
    result = run()
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=1))
