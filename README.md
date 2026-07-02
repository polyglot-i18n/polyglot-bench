# Polyglot translation quality benchmark

Everything needed to independently verify [Polyglot's published translation
quality numbers](https://getpolyglot.ai/blog/translation-quality-benchmark):
the dataset, the scoring rubric, the exact judge prompts, the per-string
results — and a script to re-judge our outputs with any LLM you choose.

## What's here

| Path | Contents |
|---|---|
| `dataset/translation_strings.json` | The 100 English UI strings (12 categories: labels, errors, interpolated variables, plurals, long copy, edge cases) |
| `languages.json` | The 49 translation targets (the 50-language catalog minus English, the source). `published: true` marks all 49, each scored in `results/`. Mirrors the backend / CLI catalog. |
| `judge-prompt.md` | The verbatim scoring prompt and rubric |
| `results/<lang>.json` | Per-language results: every translation our engine produced, with the primary judge's per-string accuracy / fluency / variable-preservation scores and aggregate stats — plus the full panel's scores under `judges[<model>]` (see `panel.py`) |
| `generate.py` | Regenerate translations for a language through the production pipeline (`POST /api/v1/translate`) |
| `rejudge.py` | Re-score translations with **your** judge (any OpenAI-compatible endpoint, stdlib-only) |
| `panel.py` | Collate every judge's scores across `results/` and print the panel-agreement figures behind the claims below |
| `run.py` | Run the whole catalog — `generate` + `rejudge` every language in `languages.json`, with a per-language summary and mean |

## Verify it yourself

```bash
export JUDGE_API_KEY=...   # any provider with an OpenAI-compatible API

python3 rejudge.py results/de.json \
  --model deepseek-ai/DeepSeek-V4-Pro \
  --endpoint https://your-provider/v1/chat/completions
```

This re-scores the exact translations behind our published numbers and
prints your judge's means next to ours, with deltas — and records your
judge's scores under `judges[<model>]` in the file (non-destructively; the
published primary scores are never touched — pass `--no-save` to skip).
Try a judge we didn't use — that's the point. Run `python3 panel.py`
afterwards and your judge appears in the agreement table alongside ours. For reference, our three-judge panel (DeepSeek-V4-Pro
published as primary; Kimi-K2.6 and GLM-5.2 as full cross-check passes)
agreed to a mean absolute delta of 0.03 vs the primary across all 49
languages (max per-language spread 0.18), with every language landing at 4.8
or higher with all three judges. Every judge's per-string scores are in
`results/` — run `python3 panel.py` to reproduce these figures from the repo
alone.

You can also regenerate the translations themselves: run the same dataset
through `polyglot translate` with your own account and re-judge your fresh
outputs, or use the helper:

```bash
export POLYGLOT_API_KEY=pg_...        # a project key (polyglot auth login)
python3 generate.py de                # -> regenerated/de.json
python3 rejudge.py regenerated/de.json --model <judge> --endpoint <endpoint>
```

`generate.py` POSTs the dataset to `POST /api/v1/translate`, so the prompt is
built by the **same production code the product uses** (the prompt *contract*) —
this benchmark grades the shipped prompt, not a copy that could drift. There is
no separate benchmark translation prompt. Because of that, after **any** change
to the translation prompt the published `results/` must be regenerated to stay
accurate (the helper writes to `regenerated/` so it never overwrites them).

## Score any translator against us (DeepL, Google, your own model)

`rejudge.py` is candidate-agnostic: it scores whatever translations are in
the file you give it, with the same rubric and judge prompt. To benchmark a
different translator on our exact dataset, produce its translations for a
language and write a results-shaped file:

```jsonc
{
  "language": "de",
  "engine": "deepl",            // any label you like
  "details": [
    { "id": "s001", "source": "Save changes", "candidate": "deepl", "translation": "Änderungen speichern" }
    // …one entry per string in dataset/translation_strings.json
  ]
}
```

Then score it and compare:

```bash
python3 rejudge.py my-deepl-de.json --model <judge> --endpoint <endpoint>
```

Same strings, same rubric, same judges if you want them — apples to apples
against every number we publish.

## What we don't publish

The identity of the underlying model. The engine is a pipeline — model,
prompting, glossary enforcement, output validation — that we tune and
re-benchmark as a unit, and the model component changes over time. The
results files name it `polyglot-engine`. Everything needed to *verify the
quality claims* is here; knowing the model name adds nothing to that
verification.

## Methodology summary

- 100 strings × the 49-language catalog (`languages.json`); all 49 scored in
  `results/` span nine language families (Germanic, Romance, Slavic,
  Baltic/Finnic/Hellenic, East Asian, South Asian, Middle Eastern/RTL,
  Southeast Asian, Turkic & African). Regenerate any of them with `run.py`.
- Translations produced by the production pipeline (same prompts, schema,
  and batching as the live product)
- Scored 1–5 per string on accuracy, fluency, and variable preservation by
  LLM judges from **different model families** than the engine (avoids
  same-family self-preference bias)
- Three independent full passes by judges from **different model families**;
  only the primary judge's (DeepSeek-V4-Pro) per-string scores appear in
  `results/`, while the Kimi-K2.6 and GLM-5.2 passes are summarized by their
  aggregate agreement (mean absolute delta ~0.04 across all 49 languages)
- License: dataset and scripts MIT, like everything in `open-source/`
