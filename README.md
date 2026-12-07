# Article 1: evidence selection for dynamic student competency profiles

Code and data for the paper *An Evidence-Selection Model for Dynamic Student
Competency Profiles over a Curriculum–Job Graph* (Sultan Turan and Akerke
Akanova, Astana IT University), submitted to IEEE DG 2027.

The repository contains the reference implementation of the typed graph and the
evidence-based profile, the checks reported in the paper, and the case study on
the published UK apprenticeship standard ST0116 (Software developer).

**Scope.** All student records are synthetic or systematically enumerated. The
results show that the implementation follows its specification and that the
graph can hold the links a published standard states. They are not evidence of
measurement validity, learning effects or employment outcomes.

## Requirements
Python 3.10 or later, standard library only. `case_study/extract.py` also needs
`pdftotext` (poppler) to read the assessment-plan PDF.

## Reproduce the paper's results

```sh
cd verification
python3 verify_models.py --output reproduced_verification.json
python3 figure2.py
python3 mutation_checks.py
python3 evaluate_audit.py
python3 aggregator_checks.py --output reproduced_aggregator.json
python3 design_comparison.py --output reproduced_designs.json
cd ../case_study
python3 extract.py
python3 case.py --output reproduced_results.json
```

| Script | Paper result | Expected output |
|---|---|---|
| `verification/verify_models.py` | Table V (scenarios S1–S14), property checks | 14/14 scenarios and 1,000 property-check iterations pass (977 with t ≠ τ, 481 with incomplete coverage); identical to `verification_results.json` |
| `verification/figure2.py` | Fig. 2 | `0.8 0.667 0.533 0.533 0.733 0.9` |
| `verification/mutation_checks.py` | ten modified profile functions | the faithful re-implementation passes; all 10 modified versions are caught |
| `verification/evaluate_audit.py` | SQL cross-check | 2,000/2,000 queries agree (seed 41, 200 ledgers); rewrites `audit_results.json` with identical content |
| `verification/aggregator_checks.py` | aggregator sensitivity (Section VII) | labels change in 14.9%, 11.8% and 6.8% of 221 states (weighted median, minimum, unweighted mean); identical to `aggregator_results.json` |
| `verification/design_comparison.py` | Table VI | identical to `design_comparison_results.json`. Columns R1–R6 are the paper's Rec, Ord, Rev, Ver, Adm, Miss; "drift" is the share of past decisions a design later reports differently (12.0% gradebook, 20.4% course grade) |
| `case_study/extract.py` | links of the case study | rebuilds `data/uk_*.csv` from `snapshots/` (hashes checked against `data/sources.csv`); the files do not change |
| `case_study/case.py` | Section V, Table III | 38 KSBs, 21 duties, methods 14/24, 396 enumerated histories; identical to `results.json` |

## Case study (`case_study/`)
- `snapshots/`: the ST0116 standard page (v1.2) and end-point assessment plan
  (v1.2, 17 Nov 2025) as downloaded on 2026-12-03 from Skills England. Crown
  copyright, Open Government Licence v3.0.
- `data/sources.csv`: URL, access date and SHA-256 of each snapshot.
- `data/uk_ksbs.csv`, `uk_duties.csv`, `uk_assessment_map.csv`,
  `uk_job_titles.csv`: every row parsed by `extract.py` from the publisher's
  text, with its locator. No item-to-skill link is assigned by a person or a
  tool; a KSB is used as both outcome and skill identifier.
- `case.py`: builds the graph under the paper's schema, reports its coverage
  findings, and compares the profile's decisions with the plan's re-sit rules
  on all 396 enumerated histories. Both sides implement the authors' reading of
  the plan, so agreement shows the rules are expressible, not that the reading
  is right.

## License
Code: MIT (see `LICENSE`). Snapshots and data derived from them: Crown
copyright, Open Government Licence v3.0.
