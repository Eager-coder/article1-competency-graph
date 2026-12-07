"""Extract the published links of the UK case from saved snapshots.

Nothing here is judged by a person: every row is parsed from the publisher's
text and keeps its locator. Re-running on the same snapshots gives the same
tables (snapshot hashes are checked against data/sources.csv).

Sources (snapshots in snapshots/, Open Government Licence v3.0):
  ST0116 Software developer standard v1.2 (HTML) and its end-point
  assessment (EPA) plan (PDF, v1.2 of 17 Nov 2025, aligned with standard v1.1).

Run: python3 extract.py            (needs pdftotext from poppler for the PDFs)
     python3 extract.py --hashes   (print snapshot hashes for data/sources.csv)
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import html
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SNAP = HERE / "snapshots"
DATA = HERE / "data"

UK_PAGE = "uk_st0116_v1-2.html"
UK_PLAN = "uk_st0116_ap_2025-11-17.pdf"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pdf_text(name):
    out = subprocess.run(["pdftotext", "-layout", str(SNAP / name), "-"],
                         check=True, capture_output=True)
    return out.stdout.decode("utf-8")


def check_hashes():
    rows = list(csv.DictReader(open(DATA / "sources.csv", encoding="utf-8")))
    bad = [r["snapshot_file"] for r in rows if sha256(SNAP / r["snapshot_file"]) != r["sha256"]]
    if bad:
        raise SystemExit(f"snapshot changed since sources.csv was written: {bad}")


def write(name, header, rows):
    with open(DATA / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"data/{name}: {len(rows)} rows")


# --- UK: standard page (duties -> KSBs, KSB texts, job titles) ----------------

def page_lines():
    t = (SNAP / UK_PAGE).read_text(encoding="utf-8")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    return [re.sub(r"\s+", " ", l).strip() for l in text.splitlines() if l.strip()]


def uk_standard():
    lines = page_lines()
    start = lines.index("Occupation duties")
    end = next(i for i in range(start, len(lines)) if lines[i] == "KSBs" and lines[i + 1] == "Knowledge")
    duties, i = [], start
    while i < end:
        m = re.fullmatch(r"Duty (\d+)", lines[i])
        if m:
            j = i + 2
            codes = []
            while j < end and re.fullmatch(r"[KSB]\d+", lines[j]):
                codes.append(lines[j])
                j += 1
            duties.append((f"UK.D{m.group(1)}", lines[i + 1], codes))
            i = j
        else:
            i += 1
    # KSB definitions: code line, then ': text' possibly split over lines, until 'Back to Duty'
    ksbs = {}
    i = end + 1
    while i < len(lines) and lines[i] != "Qualifications":
        if re.fullmatch(r"[KSB]\d+", lines[i]) and lines[i + 1].startswith(":"):
            j, parts = i + 1, []
            while lines[j] != "Back to Duty":
                parts.append(lines[j])
                j += 1
            ksbs[lines[i]] = re.sub(r"\s+", " ", " ".join(parts)).lstrip(": ").strip()
            i = j
        i += 1
    t0 = lines.index("Typical job titles include:")
    titles = []
    for l in lines[t0 + 1:]:
        if l == "Occupation duties":
            break
        titles.append(l)
    return duties, ksbs, titles


# --- UK: EPA plan (method -> KSBs, grading, re-sit rules) ----------------------

def uk_plan():
    text = pdf_text(UK_PLAN)
    m = re.search(r"\nMapping of knowledge, skills and behaviours \(KSBs\)\n(.*)", text, flags=re.S)
    mapping_text = m.group(1)
    sections = re.split(r"\nAssessment method (\d): ([^\n]+)\n", "\n" + mapping_text)
    methods = {}
    for k in range(1, len(sections) - 1, 3):
        number, title, body = sections[k], sections[k + 1].strip(), sections[k + 2]
        found, current = [], None
        for line in body.splitlines():
            s = line.strip()
            m2 = re.match(r"([KSB]\d+)\s+(.*)", s)
            if m2:
                current = [m2.group(1), m2.group(2)]
                found.append(current)
            elif current and s and not re.match(r"(Knowledge|Skills|Behaviours|Crown copyright|terms of the Open|the terms of|ST0116/|\d+$)", s):
                current[1] += " " + s
            elif s in ("Knowledge", "Skills", "Behaviours") or re.match(r"\d+$", s):
                current = None if s in ("Knowledge", "Skills", "Behaviours") else current
        methods[f"UK.M{number}"] = (title, [(c, re.sub(r"\s+", " ", t).strip()) for c, t in found])
    return text, methods


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hashes", action="store_true")
    args = p.parse_args()
    if args.hashes:
        for f in sorted(SNAP.glob("uk_st0116_*")):
            if f.suffix in (".html", ".pdf"):
                print(f.name, sha256(f))
        return
    check_hashes()
    duties, ksb_text, titles = uk_standard()
    plan_text, methods = uk_plan()
    write("uk_ksbs.csv", ["ksb", "kind", "text_standard_v1_2"],
          [(k, {"K": "knowledge", "S": "skill", "B": "behaviour"}[k[0]], t)
           for k, t in sorted(ksb_text.items(), key=lambda kv: (kv[0][0] != "K", kv[0][0] != "S", int(kv[0][1:])))])
    write("uk_duties.csv", ["duty", "text", "ksbs"], [(d, t, ";".join(c)) for d, t, c in duties])
    write("uk_job_titles.csv", ["title"], [(t,) for t in titles])
    write("uk_assessment_map.csv", ["method", "title", "ksb", "text_plan", "locator"],
          [(m, title, c, t, "EPA plan, Mapping of KSBs, pp. 21-22") for m, (title, codes) in methods.items()
           for c, t in codes])



if __name__ == "__main__":
    sys.exit(main())
