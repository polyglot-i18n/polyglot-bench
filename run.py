#!/usr/bin/env python3
"""
run.py — benchmark a model across the full Polyglot language catalog.

Reads languages.json (the 49 translation targets), then for each language runs
generate.py (translate the dataset through the production pipeline) + rejudge.py
(score it), writing regenerated/<slug>/<code>.json. Prints a per-language
summary and the mean against the ~4.9 bar at the end. Stdlib only.

This is the reproducible way to run the whole catalog — generate through the
backend (the production engine), then judge, then:

    export POLYGLOT_API_KEY=pg_...        # generate.py -> backend /translate
    export JUDGE_API_KEY=...              # rejudge.py -> judge provider

    # all 49 targets:
    python3 run.py --slug polyglot-i18n/polyglot \
        --judge deepseek-ai/DeepSeek-V4-Pro \
        --judge-endpoint https://your-provider/v1/chat/completions

    # only the 32 not yet in results/ (the new languages):
    python3 run.py --slug polyglot-i18n/polyglot --judge ... --judge-endpoint ... --new-only

    # resume after a transient failure (skips already-scored langs):
    python3 run.py --slug polyglot-i18n/polyglot --judge ... --judge-endpoint ... --only-missing
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_languages() -> list[dict]:
    return json.loads((ROOT / "languages.json").read_text())["languages"]


def has_score(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        return bool(json.loads(path.read_text()).get("aggregate"))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slug", required=True, help="folder under regenerated/ (e.g. polyglot-i18n/polyglot)")
    ap.add_argument("--judge", required=True, help="judge model id (out-of-family from the model under test)")
    ap.add_argument("--judge-endpoint", required=True, help="judge provider chat-completions URL")
    ap.add_argument("--backend", default="http://localhost:4000", help="Polyglot API base for generate.py")
    ap.add_argument("--langs", default=None, help="comma list of codes (default: all in languages.json)")
    ap.add_argument("--new-only", action="store_true", help="only languages not yet in results/ (published:false)")
    ap.add_argument("--only-missing", action="store_true", help="skip languages already scored for this slug (resume)")
    ap.add_argument("--judge-batch-size", type=int, default=None)
    ap.add_argument("--judge-max-tokens", type=int, default=None)
    args = ap.parse_args()

    all_langs = load_languages()
    if args.langs:
        want = {c.strip() for c in args.langs.split(",") if c.strip()}
        langs = [l for l in all_langs if l["code"] in want]
    elif args.new_only:
        langs = [l for l in all_langs if not l.get("published")]
    else:
        langs = all_langs

    out_dir = ROOT / "regenerated" / args.slug
    py = sys.executable
    done, skipped, failed = [], [], []
    print(f">> {args.slug}: {len(langs)} languages via {args.backend}, judge {args.judge}\n")

    for l in langs:
        code = l["code"]
        out = out_dir / f"{code}.json"
        if args.only_missing and has_score(out):
            skipped.append(code)
            continue
        try:
            subprocess.run(
                [py, str(ROOT / "generate.py"), code, "--endpoint", args.backend, "--out", str(out)],
                check=True)
            rj = [py, str(ROOT / "rejudge.py"), str(out),
                  "--model", args.judge, "--endpoint", args.judge_endpoint]
            if args.judge_batch_size:
                rj += ["--batch-size", str(args.judge_batch_size)]
            if args.judge_max_tokens:
                rj += ["--max-tokens", str(args.judge_max_tokens)]
            subprocess.run(rj, check=True)
            done.append(code)
        except subprocess.CalledProcessError as e:
            print(f"!! {code} failed ({e.returncode}) — continuing")
            failed.append(code)

    # ---- collate everything scored for this slug (full catalog, not just this run) ----
    rows = []
    for l in all_langs:
        f = out_dir / f"{l['code']}.json"
        if not has_score(f):
            continue
        a = json.loads(f.read_text())["aggregate"]
        rows.append((l["code"], a["overall"], a["variables"], a["distribution"]["pct_flawless"]))
    rows.sort()

    print(f"\n=== {args.slug}: {len(rows)}/{len(all_langs)} of the full catalog scored ===")
    for code, ov, va, fl in rows:
        flag = "  <-- below 4.9" if ov < 4.9 else ""
        print(f"{code:>6}  overall {ov:.2f}  variables {va:.2f}  flawless {fl}%{flag}")
    if rows:
        print(f"\nMEAN overall {sum(r[1] for r in rows) / len(rows):.2f}   (bar ~4.9)")
    if skipped:
        print(f"(skipped {len(skipped)} already scored)")
    if failed:
        print(f"!! failed: {', '.join(failed)} — re-run with --only-missing to retry just those")


if __name__ == "__main__":
    main()
