#!/usr/bin/env python3
"""Collate the judge panel across results/ and print the agreement figures.

Every results/<lang>.json carries the primary judge's scores at the top level
(`judged_by` / `aggregate` / per-string fields in `details`) plus any number
of additional judges under `judges[<model>]` (written by rejudge.py). This
script prints, per language: each judge's overall, the spread, and the
panel-agreement stats behind the README's claims — so the claims are
reproducible from the repo alone.

Usage:  python3 panel.py
"""
import json
import pathlib
import sys


def main():
    rows = []
    judge_names = set()
    for f in sorted(pathlib.Path("results").glob("*.json")):
        d = json.loads(f.read_text())
        entry = {"lang": d["language"], d["judged_by"]: d["aggregate"]["overall"]}
        judge_names.add(d["judged_by"])
        for model, j in d.get("judges", {}).items():
            entry[model] = j["aggregate"]["overall"]
            judge_names.add(model)
        rows.append(entry)

    judges = sorted(judge_names)
    short = {j: j.split("/")[-1] for j in judges}

    header = f"{'lang':<8}" + "".join(f"{short[j]:<18}" for j in judges) + "spread"
    print(header)
    print("-" * len(header))

    deltas, mins, incomplete = [], [], []
    for r in sorted(rows, key=lambda x: x["lang"]):
        scores = [r[j] for j in judges if j in r]
        complete = len(scores) == len(judges)
        if not complete:
            incomplete.append(r["lang"])
        else:
            # Aggregate stats over COMPLETE rows only — a mid-panel run must
            # not dilute the agreement figures with single-judge rows.
            deltas.append(max(scores) - min(scores))
            mins.append(min(scores))
        cells = "".join(f"{r.get(j, '—'):<18}" for j in judges)
        print(f"{r['lang']:<8}{cells}{(max(scores) - min(scores)):.2f}" if complete
              else f"{r['lang']:<8}{cells}(incomplete)")

    n = len(deltas)
    print(f"\n{n}/{len(rows)} languages complete · {len(judges)} judges: {', '.join(judges)}")
    if n:
        print(f"mean spread (max−min per language): {sum(deltas)/n:.3f}")
        print(f"max spread: {max(deltas):.2f}")
        print(f"lowest score any judge gave any complete language: {min(mins):.2f}")
        at_or_above = sum(1 for m in mins if m >= 4.8)
        print(f"languages ≥ 4.8 with EVERY judge: {at_or_above}/{n}")
    if incomplete:
        print(f"\nWARNING — missing judge passes: {incomplete}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
