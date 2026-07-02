# Judge prompt

The exact prompt used to score translations, verbatim from the harness.
`{language}` is the target language name; the item list renders one block
per string with the candidate's translation.

```
You are an expert translation quality evaluator. Score each model's translation
of English UI strings to {language}.

For each (string, model) pair, score 1-5 on three dimensions:
- accuracy: Is the meaning correct? (5 = perfect, 1 = wrong)
- fluency: Does it read like native UI copy? (5 = native, 1 = obviously machine)
- variable_preservation: Are placeholders like {name}, %s, {{count}} preserved
  exactly? (5 = all preserved, 1 = mangled). Score 5 if the source has no
  placeholders.

Compute overall as the simple average of the three.

[<id>] Source: "<source string>"
    <candidate>: "<translation>"
...

Respond with ONLY a JSON object of the form:
{"scores": [{"id": <int>, "candidate": "<model name>", "accuracy": <int>,
             "fluency": <int>, "variable_preservation": <int>,
             "overall": <number>}, ...]}

Include one entry per (string, model) pair. No prose, no markdown.
```

## Judges used in the published runs

Three independent full passes, each judge from a different model family than
the translation engine under test (avoids same-family self-preference bias):

- `deepseek-ai/DeepSeek-V4-Pro` (primary — its per-string scores are the ones
  published in `results/`)
- `moonshotai/Kimi-K2.6` (independent full cross-check pass)
- `zai-org/GLM-5.2` (independent full cross-check pass)

The three judges agreed to a mean absolute delta of ~0.04 across all 49
languages; the largest cross-judge delta was on Thai.
