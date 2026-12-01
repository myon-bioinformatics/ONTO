# <img src="https://myon-bioinformatics.github.io/ONTO/icon.png" width="64" height="64" alt=""> ONTO

オントロジーに絡むリポジトリを紐付ける、索引と、横断して使う Python API。

[![概念図。TopOntoLogy・OnTautoLogy・TaxOntOy と ONTO の関係、共通 Python API、RDF・データベース連携](docs/assets/repository-concept.jpg)](docs/assets/repository-concept.jpg)

[アイコン（256×256）](https://myon-bioinformatics.github.io/ONTO/icon.png) · [<img src="https://myon-bioinformatics.github.io/ONTO/favicon.png" width="16" height="16" alt=""> ファビコン（32×32）](https://myon-bioinformatics.github.io/ONTO/favicon.png)

## 役割

- 語彙・データ・評価結果の一次情報は各リポジトリ側に置く。**ONTOは語彙・オントロジーの検証とRDF/SPARQLの交換**に専念し、正本は [ontology.py](ontology.py) に置く。**取得・ベクトル化・汎用グラフ操作は [QueRyu](https://github.com/myon-bioinformatics/QueRyu)** が正本。
- 更新は末端（孫）のリポジトリから。ONTO はそれを集めてリンクする

## 紐付け先

- [TopOntoLogy](https://github.com/myon-bioinformatics/TopOntoLogy) — Topology × Ontology の造語プロジェクト
- [OnTautoLogy](https://github.com/myon-bioinformatics/OnTautoLogy) — 規則・同値性・反例・事例と判断の照合
- [TaxOntOy](https://github.com/myon-bioinformatics/TaxOntOy) — Taxonomy × Ontology

[Aoi の共有ツール配布](https://github.com/myon-bioinformatics/Aoi) に合わせ、オントロジー固有の共通処理はここで検証し、利用側は採用したコミットとファイルを固定します。

**移行中:** 既存の [knowledgegraph.py](knowledgegraph.py) と [mottainai.py](mottainai.py) は、まだ旧参照先（OnTautoLogy、TaxOntOy、TopOntoLogyなど）があるため暫定保持する。新しい汎用処理はONTOへ追加せず、[QueRyu #94](https://github.com/myon-bioinformatics/QueRyu/pull/94) に移した正本へ実装する。利用元の固定SHA・生成物を切り替えた後、旧ファイルを削除する。
語彙やグラフ構造の変更は ONTO、論理的に成立する条件や反例の変更は OTL で扱います。

## パス解決の正本

[onto_path.py](onto_path.py) は checkout の根を決める正本です。標準ライブラリだけで動きます。ONTO 自身を解決するときは、このファイルがあるディレクトリを親より先に見るので、親に同じマーカーがあっても、このリポジトリの根になります。

子リポジトリは、このファイルを vendors した複製を持ちます。正本と複製で差し替えるのは先頭の定数だけで、`ROOTS` と `FLAGS` の形は同じです。関数の本体も共通ですが、正本には `dirname` が `"."` の自己解決の枝があります。その枝は子の dirname では挙動を変えません。子リポジトリはこれを追わなくてよく、それぞれのテストが自分の複製をカバーします。

## 共通 Python API

checkout を `uv pip install .` で導入すると、どのプロジェクトからも次の入口を使えます。

```python
import ontology
import knowledgegraph
```

[分類例](examples/shared_taxonomy.py) は同じグラフで語彙検査・循環検出・Mermaid 表示を行います。
共通処理を直すときは ONTO を更新し、利用側で採用する版を選びます。

Pages で Mermaid を描画するときは、ビルド時に `knowledgegraph.mermaid_renderer_js()` の戻り値を UTF-8 のモジュールとして一度書き出す。各画面はそのモジュールから `renderDiagram(id, source)` を import する。最初の描画時に固定版の Mermaid を CDN から読み込み、同じページの以後の描画でも使う。

### 🧮 ノードを言葉で引く（現在の正本はQueRyu）

モデル無しでも、言葉からノードへ辿れるようにする小さな仕組みです。標準ライブラリだけで、Pyodide でも動きます。

```python
index = knowledgegraph.vector_index({"ImportError": "ImportError cannot import name インポートできない", ...})
knowledgegraph.search(index, "module not found")   # [(id, score), ...] 近い順
```

- `vector_index`: 文字 n-gram の TF-IDF。`ModuleNotFoundError` は module・not・found・error にも分けるので、部分の言葉でも当たる。結果はそのまま JSON にでき、作るのは 1 回（ビルド時）、読むのはどこでも。
- `pack_vector` / `unpack_vector`: 埋め込み（別の所で動かしたモデルのベクトル）を int8 の短い文字列にする。
- `neighbors`: 埋め込みどうしの近い順の表。グラフに表を持たせておけば、読む側はモデル無しで「近いもの」へ辿れる。

### 📐 数値ベクトル：食品成分などの量を比較する（現在の正本はQueRyu）

食品成分の kcal・タンパク質・脂質・炭水化物は、文章の埋め込みモデルを使わず **数値ベクトルとして直接索引化**できる。
取得・保存・検索・共通のベクトル索引とグラフ操作は QueRyu が担い、各原本の抽出や研究ごとの集計は入力側の責務とする。ONTOは語彙・制約とRDFの相互運用を担当する。
既存の `neighbors` はコサイン類似度による意味ベクトル用。新しい `numeric_index` / `weighted_rms` / `numeric_search` は数値の大きさを残して比較する。
正規化コサインだけでは 100 kcal と 200 kcal の違いが消えてしまうため、食品の量の比較にはこちらを使う。

```python
index = knowledgegraph.numeric_index(
    {'mext:01088': [156, 2.5, 0.3, 37.1], 'mext:01110': [358, 6, 1, 78]},
    dimensions=['kcal', 'protein_g', 'fat_g', 'carbohydrate_g'],
    source_sha256='a' * 64,  # サンプル。実際には検証済み原本SHAを渡す。
)
hits = knowledgegraph.numeric_search(
    index, [156, 2.5, 0.3, 37.1], k=1, exclude=['mext:01088'],
    weights=[1, 1, 1, 1], scales=[100, 10, 10, 25],
    expected_source_sha256='a' * 64,
)
```

索引は `kg-numeric-vectors/1` 形式の JSON で保存・再利用可能。検索は標準ライブラリだけの O(N) 正確検索なので、約2,500食品程度では追加DBやANNライブラリを要求しない。
同じカロリー当たりの比較は入力側で100 kcalに換算し、`active=(1, 2, 3)` で固定エネルギー軸を除く。
未測定・微量・推定値は事実値とは別に入力側の方針で扱い、未測定をゼロ補完しない。
比較条件・重み・尺度・出典SHAを記録して初めて `SIMILAR_TO` 関係としてグラフに足す。近さだけでは同一性や食品の推奨を意味しない。

## RDF・プロパティグラフの入出力

[ontology.py](ontology.py) は RDF の読み込み、SPARQL 照会、Neo4j・ArcadeDB への入出力を担当します。
`uv pip install '.[exchange]'` で追加できます。保存済み RDF の照会は DB を起動せずに実行できます。

```sh
python -m ontology query graph.ttl 'SELECT ?s ?p ?o WHERE { ?s ?p ?o }' > answer.json
python -m ontology export neo4j demo > graph.ttl
python -m ontology export neo4j demo --format json > graph.json
```

OTL はこの実装に事例・判断を渡し、論理検証で使ったデータが DB 往復後も同じかを調べます。

### 🎚 変数の登録

[examples/variables.ttl](examples/variables.ttl) は、リポジトリをまたいで使う変数の登録です。値（`rdf:value`）は決め打ちではなく動かしてよい数で、値域（SHACL の `sh:minExclusive`・`sh:maxInclusive` など）の中に置きます。最初の登録は ε（`urn:onto:variable:epsilon`、0 < ε ≤ 1/100、既定 1e-9。Aoi の `research/epsilon-generality` で決めた値域）。FluidFullSpeedSimulation の TTL はこのファイルをそのまま読み、係数にこの IRI を名指しして使います（`ex:すぐ流す f:tau <urn:onto:variable:epsilon>`）。

### `onto` CLI

The `onto-shared` distribution installs `onto`. Help, version inspection,
and the shared Python modules need no RDF dependencies.
Python 3.11+ (✅ 3.12 confirmed by SHA comparison / 🧪 built and tested on the newest 3.x / ⭐ recommended: the newest 3.x).

- `onto exchange export neo4j trial graph.json` writes JSON to a file.
  Use `graph.ttl` for a Turtle file, or omit the filename for Turtle on stdout.
  `onto exchange export neo4j trial --format json` sends JSON to stdout.
  Exchange commands use the `onto-shared[exchange]` extra.
- `onto otl …` forwards arguments and standard streams to the separately
  packaged OnTautoLogy CLI using uv. The child's `exchange` route and `entails --ttl` request
  its RDF dependencies. Set `UV_OFFLINE=1` to use only an existing uv cache.
- `onto versions --json` reports the pinned OnTautoLogy source. This launcher
  does not yet package or dispatch TOO or TOL.

### 分類規則を反例で点検する

`onto otl entails` は、明示した命題論理の前提をすべて満たし、結論だけを偽にできるかを調べます。
たとえば「猫なら哺乳類」を登録しても「哺乳類なら猫」とは限りません。

```sh
echo '{"premises":[["OR",["NOT","猫"],"哺乳類"],"哺乳類"],"conclusion":"猫"}' | onto otl entails -
```

この例では `counterexample` が返り、「哺乳類が真、猫が偽」が反例になります。
整合する前提から結論が従う場合は `entailed`、前提自体が矛盾する場合は
`inconsistent-premises` です。結果をTurtleで保存するには `--ttl -o result.ttl` を付けます。

## 検証

[グラフ投影の形式検証](docs/formal-verification.md)では、N3 形式の RDF 項を
JSON のノード・有向関係へ移す際の情報保持を Lean で証明し、実際の変換を Python
で検証します。RDF の字句正規化やパーサー全体は別の検証範囲として明示しています。

## GitHub Pages


[ONTO の利用ガイド](https://myon-bioinformatics.github.io/ONTO/)（🎞 GIF デモ / 🧩 機能一覧）は、データだけの `docs/guide.page.json` を親の `reusable-pages-static.yml` が固定版の PySaiyanWeBoo で描きます。

![knowledgegraph.py で分類を Mermaid の図にし、順序と循環を出す](docs/assets/graphs.gif)

GIF は BrowserTestKit の `evidence_gif.py` で撮りました（受領票 [`docs/assets/graphs.json`](docs/assets/graphs.json)）。

### 汎用リンク欠落検査（現在の正本はQueRyu）

[QueRyu `mottainai.py`](https://github.com/myon-bioinformatics/QueRyu/blob/main/mottainai.py) checks the explicit
`expected_links` triples in a JSON graph without inferring what should be
connected. Pipe a graph with `audit-links -`, or provide a separate JSON list
with `--expected expected.json`. With both endpoints present, a missing direct
edge is `unlinked`; a missing node is `missing-endpoint`; a node expressly
marked `"available": false` is `unavailable-endpoint`. These checks complement
vocabulary validation; they do not prove that existing edges are correct.
The exit codes are 0 for no gaps, 1 for findings, and 2 for invalid input.

Run the [small regression corpus](examples/mottainai/evidence-links.json):
```sh
python -S mottainai.py examples/mottainai/evidence-links.json
# Same command through the installed package:
onto audit-links examples/mottainai/evidence-links.json
```
Add new known cases to this corpus as the distinctions improve. Domain data
stays upstream: Err-o-RoadRunner generates its detailed graph from its existing
failure corpus, without replicating that corpus in ONTO.
