#!/usr/bin/env python3
"""
generate.py — produce benchmark translations through Polyglot's PRODUCTION path,
so the numbers measure exactly what ships.

The dataset strings (with their UI element_type / file_path) are POSTed to the
live translate API (POST /api/v1/translate). The backend builds the prompt with
the SAME code the product uses — the production prompt
contract — so this benchmark inherently grades the shipped prompt. There is no
separate benchmark prompt to keep in sync.

Re-run this after ANY change to the translation prompt; otherwise the published
results/ drift from what ships. Output goes to regenerated/<lang>.json (the
published results/ are never touched) so you can re-judge it and diff. Stdlib-only.

    export POLYGLOT_API_KEY=pg_...           # a project key (polyglot auth login)
    python3 generate.py de
    python3 rejudge.py regenerated/de.json --model <judge> --endpoint <judge-endpoint>
"""
from __future__ import annotations
import argparse
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_API = os.environ.get("POLYGLOT_API_URL", "https://api.getpolyglot.ai")


def load_strings() -> list[dict]:
    data = json.loads((ROOT / "dataset" / "translation_strings.json").read_text())
    return data["strings"]


def translate_chunk(api: str, key: str, strings: list[dict], lang: str) -> list[dict]:
    body = json.dumps(
        {
            "target_language": lang,
            "strings": [
                {
                    "value": s["value"],
                    "element_type": s.get("element_type"),
                    "file_path": s.get("file_path"),
                }
                for s in strings
            ],
        }
    ).encode()
    req = urllib.request.Request(
        f"{api.rstrip('/')}/api/v1/translate",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 # The default Python-urllib UA trips Cloudflare bot protection
                 # (error 1010) on the public API.
                 "User-Agent": "curl/8.7.1"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["translations"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("language", help="target language code, e.g. de")
    ap.add_argument("--endpoint", default=DEFAULT_API, help="Polyglot API base URL")
    ap.add_argument("--chunk", type=int, default=50, help="strings per request (tier batch cap)")
    ap.add_argument("--out", default=None, help="output path (default regenerated/<lang>.json)")
    args = ap.parse_args()

    key = os.environ.get("POLYGLOT_API_KEY")
    if not key:
        raise SystemExit("Set POLYGLOT_API_KEY (a project key from `polyglot auth login`).")

    strings = load_strings()
    results: list[dict] = []
    for i in range(0, len(strings), args.chunk):
        results.extend(translate_chunk(args.endpoint, key, strings[i : i + args.chunk], args.language))

    # The API returns translations in input order; bail rather than misalign.
    if len(results) != len(strings):
        raise SystemExit(
            f"expected {len(strings)} translations, got {len(results)} — aborting to avoid misalignment."
        )

    details = [
        {
            "id": s["id"],
            "candidate": "polyglot-engine",
            "source": s["value"],
            "translation": r.get("translated"),
        }
        for s, r in zip(strings, results)
    ]
    out = {
        "language": args.language,
        "engine": "polyglot-engine",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prompt_contract": "production prompt: target by name + system role + JSON schema",
        "details": details,
    }
    out_path = Path(args.out) if args.out else ROOT / "regenerated" / f"{args.language}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(details)} translations -> {out_path}  (re-judge with rejudge.py)")


if __name__ == "__main__":
    main()
