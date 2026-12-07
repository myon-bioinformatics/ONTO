# Optional document term-frequency saturation

The generic ONTO `knowledgegraph.vector_index()` interface keeps its legacy
`keep=48`, `sizes=(2,3)` and unchanged JSON/rank ordering when
`doc_tf_cap` is omitted.

Long repeated condition strings (for example, structured predicates appended
after natural-language descriptions) can consume the entire per-document
top-`keep` gram budget. A query then sees **no shared grams** even when its
words occur in the document. A single known issue in a downstream corpus
motivated this investigation, but no ID or domain-specific exception is
implemented.

## Optional indexing mode

```python
import knowledgegraph as kg

texts = {"id1": "説明 説明 説明 条件", "id2": "別の説明"}
original = kg.vector_index(texts)
capped = kg.vector_index(texts, keep=48, sizes=(2,), doc_tf_cap=1)
hits = kg.search(capped, "条件")
```

`doc_tf_cap` is `None` or a **positive integer**, not a flag; `True` is
rejected. For each document only, ONTO replaces a gram occurrence count
`n` with `min(n, doc_tf_cap)` before `1 + log(n)` TF weighting.
It then performs the **existing IDF, weight sorting, top-`keep`, L2
normalization, 4-place rounding, query scoring and tie ordering**.
Document frequency (IDF) and query-side term frequencies are not capped.
This is document saturation, **not** a new tokenizer, scorer, threshold,
or retrieval engine.

An explicitly capped index has `"doc_tf_cap": n` metadata in its
`kg-vectors/1` JSON. The metadata documents how it was built; the same
`search` accepts it without a new mode. Uncapped indexes are byte-for-byte
compatible with the prior serialized shape.

## Reproducible quality gate

The optional [pinned comparison workflow](../.github/workflows/lexical-tf-evaluation.yml)
uses the existing **QueRyu 35-question fixture and `suggest.load_docs`**
with the fixed Aoi 145-document snapshot. It compares several parameter
combinations, including the unchanged ONTO default and QueRyu's currently
opt-in bigram profile. It reports each original question's top five,
Top-1/Top-5 on the 14 target-present plain paraphrases, all nine
target-missing paraphrases, four explicit IDs, seven out-of-scope probes,
the mixed-ID mention, E25 rank, Python 3.15 build/search medians and complete
UTF-8 JSON size.

The workflow deliberately uses no new runtime dependencies. Run it with:

```sh
python -S -m unittest discover -s tests -p test_kg_vectors.py -v
python -S tests/evaluate_doc_tf_cap.py \
  --queryu-root .test-deps/queryu-retention \
  --aoi-root .test-deps/aoi-retention \
  --results .test-deps/aoi-retention/cycles/c001-chunichi/outputs \
  --verify-inputs --assert-fixed-gate --output reports/document-tf-cap.json
```

The evaluator does **not** fit a cutoff on these questions; a ranking hit
is never an answer. These are the same hand-written questions used to
identify the original problem, **not an independent holdout**.
A successful fixed-fixture gate means a strategy is worth a separate
evaluation, not that production or consumer parity is established.

**Ownership:** ONTO owns the generic document-weighting option; QueRyu
continues to own query acquisition, explicit ID handling, result semantics
and abstention policy. The QueRyu SVD float/binary implementations remain
untouched. A future migration requires independent negative examples and
all consumer paths to pass.

## Pinned Python 3.15 results — 2026-12-02

The fixed 145 Aoi records and the original QueRyu 35 questions were measured
in the [PR CI run](https://github.com/myon-bioinformatics/ONTO/actions/runs/46795659044);
the full per-question ranks, sizes and timings are in the
[JSON evidence artifact](https://github.com/myon-bioinformatics/ONTO/actions/runs/46795659044/artifacts/15564192671).

The measurements below are **medians from one CI host**, using five index builds
and five repeated passes over all 35 queries. They exclude source parsing, CLI
startup and JSON serialization. The complete index sizes use compact UTF-8
JSON (`ensure_ascii=False`, compact separators), including profile metadata.

| Index profile | Top-1/14 | Top-5/14 | E25 | Build median | Query median | JSON bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ONTO unchanged default: keep=48, 2/3-grams | 8 | 13 | absent | 30.18 ms | 0.4725 ms | 163,584 |
| QueRyu existing opt-in: keep=128, 2-grams | 11 | 14 | #2 | 21.10 ms | 0.8409 ms | 208,016 |
| Saturated keep=48, 2/3-grams, doc_tf_cap=1 | 9 | 14 | #1 | 31.00 ms | 0.4678 ms | 173,028 |
| **Saturated keep=48, 2-grams, doc_tf_cap=1** | **12** | **14** | **#1** | **19.45 ms** | **0.4915 ms** | **130,890** |
| Saturated keep=48, 2-grams, doc_tf_cap=2 | 11 | 14 | #2 | 19.27 ms | 0.5032 ms | 129,561 |

The fully measured capped-bigram index is **37.1% smaller** than the existing
uncapped `keep=128` bigram candidate, with a **41.6% shorter query median**
on this run. Other existing Top-5 hits are retained. All seven out-of-scope
questions are still evaluated separately: **six** return lexically overlapping
candidates even though they are not confirmed answers; an empty query and a
deliberately unmatched emoji probe produce no candidates.

**Decision:** enable the generic option in ONTO but **leave all defaults and
QueRyu's existing opt-in configuration unchanged**. Although the fixed
35-question corpus passes, it informed the design and cannot establish
unbiased effectiveness. Missing-target and abstention testing must precede
any downstream migration. The optional metadata is not a threshold.
