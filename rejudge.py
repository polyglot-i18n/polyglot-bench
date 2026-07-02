#!/usr/bin/env python3
"""Re-judge Polyglot's published translations with any OpenAI-compatible LLM.

The published results include every source string, every translation our
engine produced, and the scores our judges assigned. This script lets you
re-score those exact translations with a judge of YOUR choosing and compare
against our published numbers.

Usage:
    export JUDGE_API_KEY=...
    python3 rejudge.py results/de.json \
        --model <judge-model-id> \
        --endpoint https://your-provider/v1/chat/completions

Works with any OpenAI-compatible chat-completions endpoint (OpenAI,
OpenRouter, a local vLLM, or any hosted inference provider). Stdlib only —
no dependencies.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BATCH_SIZE = 25

JUDGE_PROMPT = """You are an expert translation quality evaluator. Score each model's translation
of English UI strings to {language}.

For each (string, model) pair, score 1-5 on three dimensions:
- accuracy: Is the meaning correct? (5 = perfect, 1 = wrong)
- fluency: Does it read like native UI copy? (5 = native, 1 = obviously machine)
- variable_preservation: Are placeholders like {{name}}, %s, {{{{count}}}} preserved
  exactly? (5 = all preserved, 1 = mangled). Score 5 if the source has no
  placeholders.

Compute overall as the simple average of the three.

{items}

Respond with ONLY a JSON object of the form:
{{"scores": [{{"id": <int>, "candidate": "<model name>", "accuracy": <int>,
             "fluency": <int>, "variable_preservation": <int>,
             "overall": <number>}}, ...]}}

Include one entry per (string, model) pair. No prose, no markdown.
"""


def _extract_scores(text):
    """Pull the {"scores": [...]} object out of judge text. Handles markdown
    fences, prose preambles, and reasoning-model output by matching the outermost
    JSON object. Returns [] if nothing parseable is found."""
    if not text:
        return []
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return []
    try:
        return json.loads(text[start:end + 1]).get("scores", [])
    except (json.JSONDecodeError, AttributeError):
        return []


# JSON Schema for structured outputs (OpenAI-compatible "json_schema" mode) — guarantees
# parseable scores from models that support it; we still text-parse as a fallback.
SCORES_SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "candidate": {"type": "string"},
                    "accuracy": {"type": "integer"},
                    "fluency": {"type": "integer"},
                    "variable_preservation": {"type": "integer"},
                    "overall": {"type": "number"},
                },
                "required": ["id", "accuracy", "fluency", "variable_preservation", "overall"],
            },
        },
    },
    "required": ["scores"],
}


def _body(model, prompt, max_tokens, reasoning_off, schema):
    b = {"model": model, "max_tokens": max_tokens, "temperature": 0,
         "messages": [{"role": "user", "content": prompt}]}
    if reasoning_off:                 # turn thinking OFF so the JSON lands in `content`
        b["reasoning"] = {"enabled": False}
    if schema:                        # enforce the scores schema (structured outputs)
        b["response_format"] = {"type": "json_schema",
                                 "json_schema": {"name": "scores", "schema": SCORES_SCHEMA}}
    return json.dumps(b).encode()


def call_judge(endpoint, api_key, model, prompt, max_tokens=8000):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        # The default Python-urllib UA trips Cloudflare bot protection (error 1010).
        "User-Agent": "curl/8.7.1",
    }
    # Escalate on 4xx so this works whether the judge supports the params or not:
    #   reasoning-off + schema  ->  reasoning-off only  ->  plain
    variants = [(True, True), (True, False), (False, False)]
    vi = 0
    data = None
    last = ""
    for attempt in range(6):
        ro, sc = variants[vi]
        try:
            req = urllib.request.Request(
                endpoint, data=_body(model, prompt, max_tokens, ro, sc), headers=headers)
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:600]
            if e.code < 500:           # client error — maybe an unsupported param
                if vi < len(variants) - 1:
                    vi += 1
                    print(f"  judge rejected request params ({e.code}); retrying simpler...")
                    continue
                sys.exit(
                    f"\njudge API {e.code} {e.reason}\n  endpoint: {endpoint}\n  model: {model}\n"
                    f"  response: {detail}\n"
                    f"  → check JUDGE_API_KEY belongs to THIS endpoint's provider and that "
                    f"the judge model id is enabled on your account.")
            last = f"{e.code} {e.reason}: {detail[:120]}"
        except (urllib.error.URLError, TimeoutError) as e:   # transient network
            last = str(e)[:140]
        if attempt < 5:
            wait = 2 ** min(attempt, 4)
            print(f"  judge transient error ({last}); retry in {wait}s...")
            time.sleep(wait)
    if data is None:
        sys.exit(f"judge failed after retries: {last}")
    msg = data["choices"][0]["message"]
    # final answer is in content; reasoning models may leave content empty and put
    # everything in `reasoning` if truncated — fall back to it.
    scores = _extract_scores(msg.get("content") or "") or _extract_scores(msg.get("reasoning") or "")
    if not scores:
        fr = data["choices"][0].get("finish_reason")
        sys.exit(
            f"judge returned no parseable scores (finish_reason={fr}). If it's a "
            f"reasoning model that ran out of budget, raise max_tokens or use a "
            f"non-reasoning instruct judge (e.g. Qwen/Qwen3.5-397B-A17B).")
    return scores


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", help="A per-language results JSON from results/")
    ap.add_argument("--model", required=True, help="Judge model id")
    ap.add_argument(
        "--endpoint",
        required=True,
        help="OpenAI-compatible chat-completions endpoint for your judge provider",
    )
    ap.add_argument("--api-key-env", default="JUDGE_API_KEY")
    ap.add_argument("--batch-size", type=int, default=BATCH_SIZE,
                    help="strings per judge call (lower it for a reasoning judge)")
    ap.add_argument("--max-tokens", type=int, default=8000,
                    help="judge completion budget (raise it for a reasoning judge)")
    ap.add_argument("--no-save", action="store_true",
                    help="print the comparison only; do not persist this judge's "
                         "scores into the file's `judges` map")
    args = ap.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        sys.exit(f"Set {args.api_key_env} to your judge API key")

    with open(args.results) as f:
        published = json.load(f)

    language = published["language"]
    details = published["details"]
    print(f"Re-judging {len(details)} translations to {language} with {args.model}\n")

    new_scores = {}
    for i in range(0, len(details), args.batch_size):
        batch = details[i : i + args.batch_size]
        items = "\n".join(
            f'[{d["id"]}] Source: "{d["source"]}"\n    {d["candidate"]}: "{d["translation"]}"'
            for d in batch
        )
        prompt = JUDGE_PROMPT.format(language=language, items=items)
        for s in call_judge(args.endpoint, api_key, args.model, prompt, args.max_tokens):
            new_scores[s["id"]] = s
        print(f"  scored {min(i + args.batch_size, len(details))}/{len(details)}")

    sc = [new_scores[d["id"]] for d in details if d["id"] in new_scores]
    if not sc:
        sys.exit("judge returned no scores")

    def overall_of(x):
        return float(x.get("overall") or
                     (x["accuracy"] + x["fluency"] + x["variable_preservation"]) / 3)

    def aggregate_of(scores):
        n = len(scores)
        acc = sum(x["accuracy"] for x in scores) / n
        flu = sum(x["fluency"] for x in scores) / n
        var = sum(x["variable_preservation"] for x in scores) / n
        overall_mean = sum(overall_of(x) for x in scores) / n
        flawless = 100 * sum(x["accuracy"] == 5 and x["fluency"] == 5 and
                             x["variable_preservation"] == 5 for x in scores) / n
        minor = 100 * sum(overall_of(x) >= 4.0 for x in scores) / n
        var_perfect = 100 * sum(x["variable_preservation"] == 5 for x in scores) / n
        return {"accuracy": round(acc, 2), "fluency": round(flu, 2),
                "variables": round(var, 2), "overall": round(overall_mean, 2),
                "distribution": {"pct_flawless": round(flawless),
                                 "pct_minor_or_better": round(minor),
                                 "pct_variables_perfect": round(var_perfect)}}

    has_published = bool(details) and "accuracy" in details[0]
    if has_published:
        # DIFF MODE: re-score a published results/ file and compare to our numbers.
        dims = [("accuracy", "accuracy"), ("fluency", "fluency"), ("variables", "variable_preservation")]
        print(f"\n{'dimension':<12}{'published':<12}{'your judge':<12}delta")
        deltas = []
        for ours_key, theirs_key in dims:
            ours = [d[ours_key] for d in details if d["id"] in new_scores]
            theirs = [new_scores[d["id"]][theirs_key] for d in details if d["id"] in new_scores]
            if not ours:
                continue
            mo, mt = sum(ours) / len(ours), sum(theirs) / len(theirs)
            deltas.append(abs(mo - mt))
            print(f"{ours_key:<12}{mo:<12.2f}{mt:<12.2f}{mt - mo:+.2f}")
        if deltas:
            print(f"\nMean |delta| across dimensions: {sum(deltas) / len(deltas):.3f}")

        # PANEL PERSISTENCE: record this judge's scores under `judges[<model>]`
        # WITHOUT touching the primary (top-level) scores — non-destructive, so
        # any number of judges can accumulate in one results file and the panel
        # agreement is reproducible from the repo itself rather than a terminal
        # scroll-back. (--no-save restores the old print-only behavior.)
        if not args.no_save:
            from datetime import datetime, timezone
            judges = published.setdefault("judges", {})
            judges[args.model] = {
                "judged_at": datetime.now(timezone.utc).isoformat(),
                "aggregate": aggregate_of(sc),
                "scores": {x["id"]: {"accuracy": x["accuracy"], "fluency": x["fluency"],
                                     "variables": x["variable_preservation"],
                                     "overall": round(overall_of(x), 2)} for x in sc},
            }
            with open(args.results, "w") as f:
                json.dump(published, f, ensure_ascii=False, indent=2)
            print(f"saved under judges[{args.model!r}] in {args.results}")
        return

    # SCORE MODE: a freshly generated file (no scores yet) — emit the candidate's
    # own aggregate in the same shape as results/, and persist it for collation.
    n = len(sc)
    acc = sum(x["accuracy"] for x in sc) / n
    flu = sum(x["fluency"] for x in sc) / n
    var = sum(x["variable_preservation"] for x in sc) / n
    overall = sum(overall_of(x) for x in sc) / n
    flawless = 100 * sum(x["accuracy"] == 5 and x["fluency"] == 5 and x["variable_preservation"] == 5
                         for x in sc) / n
    minor = 100 * sum(overall_of(x) >= 4.0 for x in sc) / n
    var_perfect = 100 * sum(x["variable_preservation"] == 5 for x in sc) / n
    aggregate = {"accuracy": round(acc, 2), "fluency": round(flu, 2),
                 "variables": round(var, 2), "overall": round(overall, 2),
                 "distribution": {"pct_flawless": round(flawless),
                                  "pct_minor_or_better": round(minor),
                                  "pct_variables_perfect": round(var_perfect)}}
    by_id = {x["id"]: x for x in sc}
    for d in details:
        s = by_id.get(d["id"])
        if s:
            d.update({"accuracy": s["accuracy"], "fluency": s["fluency"],
                      "variables": s["variable_preservation"], "overall": round(overall_of(s), 2)})
    published["judged_by"] = args.model
    published["aggregate"] = aggregate
    with open(args.results, "w") as f:
        json.dump(published, f, ensure_ascii=False, indent=2)
    print(f"\n{language}: overall {overall:.2f}  (acc {acc:.2f}, fluency {flu:.2f}, "
          f"variables {var:.2f})  flawless {flawless:.0f}%, minor+ {minor:.0f}%, "
          f"vars-perfect {var_perfect:.0f}%   [your bar ~4.9]")


if __name__ == "__main__":
    main()
