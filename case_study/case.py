"""Case study on a published national competency standard (Article 1, Section V).

Every link in the graph comes from the publisher's documents through
extract.py; no item-to-skill mapping is made by a person or a tool.

  UK  ST0116 Software developer: occupation duties -> KSBs (standard v1.2);
      two end-point assessment methods -> KSBs; grading and re-sit rules (EPA plan).

The attempt rules are tested exhaustively on enumerated synthetic histories
(no student data): the official decision is computed from the plan's rules and
compared with the profile of ../verification/verify_models.py.

Run: python3 case.py [--output results.json]
"""
from __future__ import annotations
import argparse
import csv
import itertools
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "verification"))
from verify_models import Evidence, profile, alignment, validate_edge  # noqa: E402

DATA = HERE / "data"


def rows(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Graph:
    def __init__(self):
        self.types, self.edges, self.refs = {}, [], {}

    def node(self, key, kind):
        if self.types.setdefault(key, kind) != kind:
            raise ValueError(f"{key} has two types")

    def edge(self, u, rel, v, ref):
        validate_edge(self.types[u], rel, self.types[v], ref)  # schema of the paper (Table II, Fig. 1)
        self.edges.append((u, rel, v))
        self.refs[(u, rel, v)] = ref

    def out(self, u, rel):
        return {b for a, r, b in self.edges if a == u and r == rel}

    def into(self, v, rel):
        return {a for a, r, b in self.edges if b == v and r == rel}


# --- UK ------------------------------------------------------------------------

def uk_graph():
    g = Graph()
    ksbs = rows("uk_ksbs.csv")
    g.node("UK.ST0116", "Course")
    g.node("UK.ROLE", "Role")
    for k in ksbs:
        # The standard's KSBs are both its intended outcomes and the skill
        # identifiers, so outcome->skill links are identities, not judgments.
        g.node(f"UK.{k['ksb']}", "Skill")
        g.node(f"UK.LO.{k['ksb']}", "LearningOutcome")
        g.edge("UK.ST0116", "targets", f"UK.LO.{k['ksb']}", "UK_EPA: apprentices complete training to meet the KSBs")
        g.edge(f"UK.LO.{k['ksb']}", "addresses", f"UK.{k['ksb']}", "identity: KSB as outcome and skill")
    for m in sorted({r["method"] for r in rows("uk_assessment_map.csv")}):
        g.node(m, "Assessment")
        g.edge("UK.ST0116", "contains", m, "UK_EPA: assessment methods")
    for r in rows("uk_assessment_map.csv"):
        g.edge(r["method"], "assesses", f"UK.{r['ksb']}", f"UK_EPA: {r['locator']}")
    for d in rows("uk_duties.csv"):
        g.node(d["duty"], "Requirement")
        g.edge("UK.ROLE", "has_requirement", d["duty"], "UK_STD: occupation duties")
        for k in d["ksbs"].split(";"):
            g.edge(d["duty"], "requires", f"UK.{k}", f"UK_STD: {d['duty']}")
    return g, ksbs


def uk_findings(g, ksbs):
    skills = [f"UK.{k['ksb']}" for k in ksbs]
    methods = sorted(g.out("UK.ST0116", "contains"))
    by_method = {m: sorted(g.out(m, "assesses")) for m in methods}
    duties = sorted(g.out("UK.ROLE", "has_requirement"), key=lambda d: int(d.split("D")[1]))
    required = {s for d in duties for s in g.out(d, "requires")}
    assessed = {s for m in methods for s in by_method[m]}
    targeted = {s for lo in g.out("UK.ST0116", "targets") for s in g.out(lo, "addresses")}
    per_skill_methods = Counter(s for m in methods for s in by_method[m])
    method_of = {s: m for m in methods for s in by_method[m]}
    duty_methods = {d: sorted({method_of[s] for s in g.out(d, "requires")}) for d in duties}
    kind = {f"UK.{k['ksb']}": k["kind"] for k in ksbs}
    plan_text = {f"UK.{r['ksb']}": r["text_plan"] for r in rows("uk_assessment_map.csv")}
    page_text = {f"UK.{k['ksb']}": k["text_standard_v1_2"] for k in ksbs}

    def norm(t):
        return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    wording_differs = sorted(s for s in skills if norm(plan_text[s]) != norm(page_text[s]))
    return {
        "duties": len(duties), "ksbs": len(skills),
        "ksbs_by_kind": dict(Counter(kind.values())),
        "methods": {m: len(v) for m, v in by_method.items()},
        "ksbs_assessed_by_exactly_one_method": sum(1 for s in skills if per_skill_methods[s] == 1),
        "ksbs_required_by_no_duty": sorted(set(skills) - required),
        "targeted_not_assessed": sorted(targeted - assessed),
        "required_not_assessed": sorted(required - assessed),
        "behaviours_assessed": {m: [s for s in by_method[m] if kind[s] == "behaviour"] for m in methods},
        "duties_needing_both_methods": sum(1 for v in duty_methods.values() if len(v) == 2),
        # A method grade is recorded once for all its KSBs, so one failed method
        # leaves every duty that needs any of those KSBs unmet.
        "duties_unmet_if_method_fails": {m: sum(1 for v in duty_methods.values() if m in v) for m in methods},
        "duties_needing_only": {m: [d for d, v in duty_methods.items() if v == [m]] for m in methods},
        "plan_v1_1_wording_differs_from_standard_v1_2": wording_differs,
    }


# --- UK attempt rules, enumerated ----------------------------------------------

GRADE = {"F": 0.0, "P": 0.5, "D": 1.0}     # declared coding; merit exists only overall
OVERALL = {("P", "P"): "Pass", ("P", "D"): "Merit", ("D", "P"): "Merit", ("D", "D"): "Distinction"}
OVERALL_SCORE = {"Fail": 0.0, "Pass": 0.5, "Merit": 0.75, "Distinction": 1.0}
WINDOW = 183           # "all assessment methods must be taken within a six-month period"
PASS_LEVEL = 0.5       # requirement level r for every KSB: the pass grade


def official(attempts, methods):
    """Decision under the plan's rules, read literally:
    - only a failed method may be re-sat or re-taken (no attempt to improve a pass);
    - all methods must be taken within six months of the first attempt, otherwise
      the entire EPA is re-sat: earlier results lapse and the next attempt starts anew;
    - EPA passed when every method is passed; overall grade by the plan's table."""
    start, grades = None, {}
    for day, m, grade in sorted(attempts, key=lambda a: (a[0], a[1])):
        if start is not None and day > start + WINDOW and not all(grades.get(x) in ("P", "D") for x in methods):
            start, grades = None, {}
        if start is None:
            start = day
        if all(grades.get(x) in ("P", "D") for x in methods):
            break                                  # EPA complete; nothing later counts
        if grades.get(m) in ("P", "D"):
            continue                               # re-sit to improve is not offered
        grades[m] = grade
    if all(grades.get(x) in ("P", "D") for x in methods):
        return "pass", OVERALL[tuple(grades[x] for x in methods)]
    return "not passed", None


def ledger(attempts, ksbs_of, window=True, input_rule=True):
    """Evidence records for one apprentice: each method attempt gives its grade to
    every KSB the method assesses (grades are recorded per method, not per KSB).
    With input_rule, an attempt on an already passed method is rejected at input;
    with window, a lapsed six-month window is recorded as revocation of that EPA's
    records, recorded on the day after the window closes."""
    recs, start, passed, epa_ids = [], None, set(), []
    count = Counter()
    for day, m, grade in sorted(attempts, key=lambda a: (a[0], a[1])):
        if window or input_rule:
            if window and start is not None and day > start + WINDOW and passed != set(ksbs_of):
                close = start + WINDOW + 1
                for e in epa_ids:
                    recs.append(Evidence(e.evidence_id, 2, e.student, e.skill, e.assessment, e.attempt,
                                         e.occurred, max(close, e.recorded + 1), e.score, status="revoked"))
                start, passed, epa_ids = None, set(), []
            if start is None:
                start = day
            if input_rule and passed == set(ksbs_of):
                break
            if input_rule and m in passed:
                continue
            if grade in ("P", "D"):
                passed.add(m)
        count[m] += 1
        for s in ksbs_of[m]:
            e = Evidence(f"{m}-{count[m]}-{s}", 1, "u", s, m, count[m], day, day, GRADE[grade])
            recs.append(e)
            epa_ids.append(e)
    return recs


def estimate(records, skill, T, policy):
    """Alternative attempt rules on the same visible, non-revoked records."""
    latest_rev = {}
    for e in records:
        if e.skill == skill and e.occurred <= T and e.recorded <= T:
            if e.evidence_id not in latest_rev or e.revision > latest_rev[e.evidence_id].revision:
                latest_rev[e.evidence_id] = e
    by_assessment = defaultdict(list)
    for e in latest_rev.values():
        if e.status == "valid":
            by_assessment[e.assessment].append(e)
    values = []
    for attempts in by_assessment.values():
        attempts.sort(key=lambda e: (e.occurred, e.attempt))
        first, last = attempts[0].score, attempts[-1].score
        if policy == "best":
            values.append(max(e.score for e in attempts))
        elif policy == "average_if_improved":   # Berkeley INFO 253B, Spring 2025
            values.append(max(first, (first + last) / 2) if len(attempts) > 1 else first)
        else:
            raise ValueError(policy)
    return sum(values) / len(values)


def model(records, ksbs_of, policy, T):
    """Role decision from the profile: every KSB must meet the pass level.
    'latest' is the profile itself; 'best' and 'average_if_improved' replace only
    the attempt rule on the same visible records."""
    decisions, method_score = [], {}
    for m, skills in ksbs_of.items():
        for s in skills:
            state = profile(records, "u", s, T, T)
            if policy != "latest" and state["estimate"] is not None:
                state = dict(state, estimate=estimate(records, s, T, policy))
            decisions.append(alignment(state, PASS_LEVEL))
            method_score[m] = state["estimate"]
    ok = all(d == "meets configured threshold" for d in decisions)
    if not ok:
        return "not passed", None
    letter = {0.5: "P", 1.0: "D"}
    pair = tuple(letter.get(method_score[m]) for m in sorted(ksbs_of))
    return "pass", OVERALL.get(pair, "non-official grade")


def enumerate_histories(methods):
    sequences = {"P": ["P"], "D": ["D"], "FP": ["F", "P"], "FD": ["F", "D"], "FF": ["F", "F"],
                 "PD (not offered)": ["P", "D"]}
    for (n1, s1), (n2, s2), offset, delay in itertools.product(sequences.items(), sequences.items(),
                                                               (0, 30, 60), (30, 60, 120, 210)):
        attempts = []
        for m, seq, first in ((methods[0], s1, 0), (methods[1], s2, offset)):
            for i, grade in enumerate(seq):
                attempts.append((first + i * delay, m, grade))
        yield {"m1": n1, "m2": n2, "offset": offset, "delay": delay}, attempts


def attempt_experiment(g):
    methods = sorted(g.out("UK.ST0116", "contains"))
    ksbs_of = {m: sorted(g.out(m, "assesses")) for m in methods}
    seen, cases = set(), []
    for params, attempts in enumerate_histories(methods):
        key = tuple(sorted(attempts))
        if key in seen:
            continue
        seen.add(key)
        cases.append((params, attempts))
    T = 10**4
    variants = {
        "profile, both rules recorded": ("latest", True, True),
        "profile, no window revocation": ("latest", False, True),
        "profile, no input rule": ("latest", True, False),
        "profile, neither": ("latest", False, False),
        "best attempt, both rules recorded": ("best", True, True),
        "average if improved, both rules recorded": ("average_if_improved", True, True),
    }
    out = {"histories": len(cases), "variants": {}}
    for name, (policy, window, input_rule) in variants.items():
        agree_pass = agree_grade = 0
        examples = []
        for params, attempts in cases:
            off = official(attempts, methods)
            mod = model(ledger(attempts, ksbs_of, window, input_rule), ksbs_of, policy, T)
            agree_pass += off[0] == mod[0]
            agree_grade += off == mod
            if off != mod and len(examples) < 3:
                examples.append({**params, "official": off, "model": mod})
        out["variants"][name] = {"pass_fail_agree": agree_pass, "pass_fail_and_grade_agree": agree_grade,
                                 "examples_of_disagreement": examples}
    # The overall grade table as an aggregator g over the two method grades:
    within = all(min(GRADE[a], GRADE[b]) <= OVERALL_SCORE[OVERALL.get((a, b), "Fail")] <= max(GRADE[a], GRADE[b])
                 for a in GRADE for b in GRADE)
    mean_pass_but_official_fail = sorted(f"{a}+{b}" for a in GRADE for b in GRADE
                                         if (GRADE[a] + GRADE[b]) / 2 >= PASS_LEVEL and (a, b) not in OVERALL)
    out["overall_grade_table"] = {"coding": GRADE, "overall_coding": OVERALL_SCORE,
                                  "always_between_method_grades": within,
                                  "equal_weight_mean_passes_but_official_fails": mean_pass_but_official_fail}
    return out


def selftest():
    """Hand-checked cases of the plan's rules (official())."""
    M = ("UK.M1", "UK.M2")
    assert official([(0, M[0], "P"), (0, M[1], "P")], M) == ("pass", "Pass")
    assert official([(0, M[0], "D"), (10, M[1], "P")], M) == ("pass", "Merit")
    assert official([(0, M[0], "F"), (0, M[1], "D")], M) == ("not passed", None)
    assert official([(0, M[0], "P"), (0, M[1], "F"), (60, M[1], "D")], M) == ("pass", "Merit")
    assert official([(0, M[0], "P"), (0, M[1], "F"), (210, M[1], "P")], M) == ("not passed", None)
    assert official([(0, M[0], "P"), (0, M[1], "P"), (30, M[1], "D")], M) == ("pass", "Pass")
    assert official([(0, M[0], "F"), (0, M[1], "F"), (210, M[0], "P"), (210, M[1], "P")], M) == ("pass", "Pass")


def main():
    selftest()
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="results.json")
    args = p.parse_args()
    uk, ksbs = uk_graph()
    result = {
        "uk": {"graph": {"nodes": len(uk.types), "edges": len(uk.edges),
                         "edges_by_relation": dict(Counter(r for _, r, _ in uk.edges))},
               "findings": uk_findings(uk, ksbs),
               "attempt_rules": attempt_experiment(uk)},
    }
    (HERE / args.output).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
