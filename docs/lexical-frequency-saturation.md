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
  --require-pins --assert-fixed-gate --output reports/document-tf-cap.json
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
