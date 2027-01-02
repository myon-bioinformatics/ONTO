# <img src="https://myon-bioinformatics.github.io/ONTO/icon.png" width="64" height="64" alt=""> ONTO

オントロジーに絡むリポジトリを紐付ける、索引と、横断して使う Python API。

[![概念図。TopOntoLogy・OnTautoLogy・TaxOntOy と ONTO の関係、共通 Python API、RDF・データベース連携](docs/assets/repository-concept.jpg)](docs/assets/repository-concept.jpg)

[アイコン（256×256 px）](https://myon-bioinformatics.github.io/ONTO/icon.png) · [<img src="https://myon-bioinformatics.github.io/ONTO/favicon.png" width="16" height="16" alt=""> ファビコン（32×32 px）](https://myon-bioinformatics.github.io/ONTO/favicon.png)

## 役割

- 語彙・データ・評価結果の一次情報は各リポジトリ側に置く。**ONTOは語彙・オントロジーの検証とグラフそのものの操作**に専念し、正本は [onto.py](onto.py)（操作と入口）、[ontolib/graph_algorithms.py](ontolib/graph_algorithms.py)（汎用演算）、[ontolib/ontology.py](ontolib/ontology.py)（語彙）に置く。**Cypher/SPARQLの生成・発行・データ取得は [QueRyu](https://github.com/myon-bioinformatics/QueRyu)** に委譲する。
- 更新は末端（孫）のリポジトリから。ONTO はそれを集めてリンクする

## 紐付け先

- [TopOntoLogy](https://github.com/myon-bioinformatics/TopOntoLogy) — Topology × Ontology の造語プロジェクト
- [OnTautoLogy](https://github.com/myon-bioinformatics/OnTautoLogy) — 規則・同値性・反例・事例と判断の照合
- [TaxOntOy](https://github.com/myon-bioinformatics/TaxOntOy) — Taxonomy × Ontology

[Aoi の共有ツール配布](https://github.com/myon-bioinformatics/Aoi) に合わせ、オントロジー固有の共通処理はここで検証し、利用側は採用したコミットとファイルを固定します。

汎用リンク欠落監査は[親リポジトリのtools/mottainai.py](https://github.com/myon-bioinformatics/myon-bioinformatics/blob/main/tools/mottainai.py)へ集約済み。グラフ操作にはクエリ言語や取得クライアントを持ち込まない。
語彙やグラフ構造の変更は ONTO、論理的に成立する条件や反例の変更は OTL で扱います。


### グラフ操作・型付き有向グラフ（stdlib-only）

[`onto.py`](onto.py) は、型付きノードと述語付きの有向辺を**挿入順を保って**構築する汎用APIです。ノードID衝突・参照先欠落は明示的に失敗します。
`Graph.add/link/validate/out/inc/reverse_index/traverse/of_type`、`aggregate`、`dependency_order` を公開します。
Python標準ライブラリだけを用いる単一ファイルで、利用側は固定コミットの同一内容を vendor し、独自のグラフ核を重複実装しません。
従来の `ontolib/knowledgegraph.py` は辞書構造の非破壊的加工・検索・Mermaidを提供し、`onto.py` は**構築中の可変グラフと挿入順付き照合**を担当します。
旧 `typed_graph.py` と改名候補 `graph.py` は残しません。

## 提供する CLI と Python API

入口と基本操作は `onto.py` に集約し、汎用演算を別に育てます。

- `onto.py` は唯一の CLI 入口であり、型付きグラフのデータ構造・基本操作と単一ファイル配布契約の正本です。Graph API は単独で動作し、専門 CLI の実装は必要時にだけ読み込みます。
- `ontolib/graph_algorithms.py` はグラフに対する読み取り専用の汎用演算を担当し、`onto.Graph` と基本操作を利用します。演算モジュールの eager import は行いません。
- 辞書形式のデータ変換・索引・描画等の既存 `knowledgegraph.py` は、独立した配布先の移行を検証するまで別契約として扱います。汎用演算の重複は今後の集約対象であり、今回の改名はその全廃を意味しません。



`onto.py` が唯一の CLI 入口です。Python API は `ontolib.knowledgegraph`（グラフ操作）、`ontolib.ontology`（語彙・同一性・RDF）、`onto`（型付きグラフ）、`ontolib.shacl`（任意依存を使う SHACL 検証）で提供します。ルートに旧モジュールや互換ラッパーを置きません。標準ライブラリだけで動くグラフ・語彙処理は、必要な実装ファイルを固定コミットから単独 vendor できます。

checkout を `uv pip install .` で導入すると、どのプロジェクトからも次の入口を使えます。

```python
from ontolib import ontology
from ontolib import knowledgegraph
from onto import Graph
```

[分類例](examples/shared_taxonomy.py) は同じグラフで語彙検査・循環検出・Mermaid 表示を行います。
共通処理を直すときは ONTO を更新し、利用側で採用する版を選びます。

[ontolib/onto_path.py](ontolib/onto_path.py) と隣の `checkout-roots.json` は、既存の checkout 利用を支える内部補助です。公開 API や新規 vendor の提供対象には含めません。上記の CLI・Python API は、この補助ファイルなしで利用できます。TaxOntOy・TopOntoLogy に残る既存コピーの `vendor.lock.json` は、採用した版の来歴を記録します。

### CI の検証と実行証跡

Python 3.12・3.15 の各環境で wheel を作り、独立した利用側環境へインストールして、全テストを一度だけ実行します。グラフ・語彙・CLI・型付きグラフの標準ライブラリだけの利用は、既存テストが起動する `-S`・`-I` の子プロセスで検証します。RDF・SHACL の任意依存を使うテストも同じ実行に含めます。

実行時に pytest が生成した `reports/consumer.xml` を `junit-py3.12`・`junit-py3.15` に保存します。JUnit を得る目的で同じテスト全体を再実行しません。準備中の失敗は既存の `producer-failed` で申し送りし、証跡欠落を成功やゼロ件へ置き換えません。
利用側環境の構築が成功すれば、RDF クエリ検証が失敗しても全テストを実行します。RDF クエリ検証が成功すれば、全テストの成否にかかわらず独立した OTL 委譲の検証も続けます。元の失敗はジョブの失敗として残ります。

🕸️ Mermaid の関係図（`onto.py mermaid`・`graph_mermaid`）は DRAgoWing の [`dragolib/relation_mermaid.py`](https://github.com/myon-bioinformatics/DRAgoWing/blob/main/dragolib/relation_mermaid.py) を `ontolib/relation_mermaid.py` に固定版で置いて使う（vendor.lock.json）。
Pages で Mermaid を描画するときは、ビルド時に `relation_mermaid.mermaid_renderer_js()` の戻り値を UTF-8 のモジュールとして一度書き出す。各画面はそのモジュールから `renderDiagram(id, source)` を import する。最初の描画時に固定版の Mermaid を CDN から読み込み、同じページの以後の描画でも使う。

### 📜 一つのTOON定義から構造グラフを生成する

定義の原本は実装・表示・検証と共通にし、グラフ用の別の定義を手で管理しない。Ironmateで読んだ同じ値を、`record_graph` に渡すとキー・配列順・型・値を保持した節点と関係になる。

```python
# record は Ironmate が原本の TOON を読み取った値。
# source の sha256 は原本バイトの SHA-256。id には原本のリポジトリ・パス等を指定する。
graph = knowledgegraph.record_graph(record, source=source)
assert knowledgegraph.record_from_graph(graph) == record
```

文書ごと、原本の版ごとに節点を分離する。`hasField` と `hasItem` は構造上の関係で、領域の意味や物理量の真偽を推論しない。`record_sha256` は読み取った値の整合性検査用で、原本バイトの SHA-256 とは別。部分グラフからの全体復元は拒否し、領域ごとの計算・検証は既存の正規提供元の責務とする。索引や可視化はこの派生グラフを使い、原本は二重管理しない。

### 🧮 ノードを言葉で引く（グラフ付随のベクトル索引）

モデル無しでも、言葉からノードへ辿れるようにする小さな仕組みです。標準ライブラリだけで、Pyodide でも動きます。

```python
index = knowledgegraph.vector_index({"ImportError": "ImportError cannot import name インポートできない", ...})
knowledgegraph.search(index, "module not found")   # [(id, score), ...] 近い順
```

- `vector_index`: 文字 n-gram の TF-IDF。`ModuleNotFoundError` は module・not・found・error にも分けるので、部分の言葉でも当たる。結果はそのまま JSON にでき、作るのは 1 回（ビルド時）、読むのはどこでも。
- `hybrid_search(index, query, keyword_ids=[...], eligible_ids=[...], k=5, vector_floor=0.0)`: 呼び出し側で確認したキーワード一致 ID をその順で優先し、同じ索引から近い候補を足します。出力は `id`・`keyword_match`・`vector_score`（語を索引に残せなかった場合は `None`）を区別。適用対象 ID は両経路に効くので、トピックで絞っても候補が外へ漏れません。候補に限る任意のスコア下限は実データで調整し、近さだけを事実・オントロジーの関係の証拠にはしません。
- `pack_vector` / `unpack_vector`: 埋め込み（別の所で動かしたモデルのベクトル）を int8 の短い文字列にする。
- `graph_algorithms.neighbors`: 埋め込みどうしの近い順の表。グラフに表を持たせておけば、読む側はモデル無しで「近いもの」へ辿れる。

### 📐 数値ベクトル：食品成分などの量を比較する

食品成分の kcal・タンパク質・脂質・炭水化物は、文章の埋め込みモデルを使わず **数値ベクトルとして直接索引化**できる。
数値ベクトルの索引と形式は `knowledgegraph`、距離計算と近傍探索は `graph_algorithms` が担当する。QueRyuは原データ取得とCypher/SPARQLの問い合わせ実行、ONTOはグラフの加工・オントロジーの語彙やRDFの相互運用を担当する。
`graph_algorithms.neighbors` はコサイン類似度によるベクトル用。`knowledgegraph.numeric_index` と `graph_algorithms.weighted_rms` / `numeric_search` は数値の大きさを残して比較する。
正規化コサインだけでは 100 kcal と 200 kcal の違いが消えてしまうため、食品の量の比較にはこちらを使う。

```python
from ontolib import graph_algorithms, knowledgegraph

index = knowledgegraph.numeric_index(
    {'mext:01088': [156, 2.5, 0.3, 37.1], 'mext:01110': [358, 6, 1, 78]},
    dimensions=['kcal', 'protein_g', 'fat_g', 'carbohydrate_g'],
    source_sha256='a' * 64,  # サンプル。実際には検証済み原本SHAを渡す。
)
hits = graph_algorithms.numeric_search(
    index, [156, 2.5, 0.3, 37.1], k=1, exclude=['mext:01088'],
    weights=[1, 1, 1, 1], scales=[100, 10, 10, 25],
    expected_source_sha256='a' * 64,
)
```

索引は `kg-numeric-vectors/1` 形式の JSON で保存・再利用可能。検索は標準ライブラリだけの O(N) 正確検索なので、約2,500食品程度では追加DBやANNライブラリを要求しない。
同じカロリー当たりの比較は入力側で100 kcalに換算し、`active=(1, 2, 3)` で固定エネルギー軸を除く。
未測定・微量・推定値は事実値とは別に入力側の方針で扱い、未測定をゼロ補完しない。
比較条件・重み・尺度・出典SHAを記録して初めて `SIMILAR_TO` 関係としてグラフに足す。近さだけでは同一性や食品の推奨を意味しない。

## 共通グラフアルゴリズム（標準ライブラリ）

`ontolib.graph_algorithms` は既存 `onto.Graph` とノードのベクトルを対象とする読み取り専用の
グラフ・類似度演算です。索引の構築・直列化は `knowledgegraph` に残し、演算の旧入口は設けません。BFS は既存 `Graph.traverse`、循環・トポロジカル順序は既存
`graph_algorithms.relation_cycles` / `graph_algorithms.topological_order` と既存の `dependency_order` を利用し、別のグラフ形式を増やしません。辞書形式の辺の循環・順序演算も単独の標準ライブラリ API として提供し、旧 knowledgegraph の入口を廃止します。
分析の分野別解釈は TopOntoLogy、分類・意味は TaxOntOy、論理的な根拠は OnTautoLogy、
DB・Cypher/SPARQL は QueRyu の責務です。

```python
from ontolib.graph_algorithms import centrality_ranking, dijkstra, pagerank, shortest_path, transitive_reduction
from onto import Graph

graph = Graph()
for node in ("A", "B", "C"):
    graph.add(node, "Concept")
graph.link("A", "narrower", "B")
graph.link("B", "narrower", "C")
graph.link("A", "narrower", "C")
paths = dijkstra(graph, "A", predicates=["narrower"])
route = shortest_path(graph, "A", "C", predicates=["narrower"])
scores = pagerank(graph, predicates=["narrower"])
ranked = centrality_ranking(scores["scores"], limit=2)
minimal = transitive_reduction(graph, "narrower")
```

`dijkstra_trace(graph, start, weights=...)` は同じ探索の投影済み辺・始点・実際の処理順と最終結果を返します。`settle`（確定）、`stale`（古いキュー項目）、`relax`（緩和の試行）を区別し、`improved` が真の場合だけ距離と先行ノードを更新します。同値経路では既存の先行ノードを保持し、未到達値は `None` です。通常の `dijkstra` はイベントを生成しません。再生・描画・保存は利用側の責務です。

`a_star_trace(graph, start, goal, heuristic=..., weights=...)` は同じ A* の
`settle` / `stale` / `relax` を返します。キューから取り出したイベントの
`cost` は g、`priority` は g+h、`heuristic` は検証済み h の辞書です。
ゴールの確定時点で終了し、到達した経路と距離は `a_star` と一致します。

`minimum_spanning_forest_trace(graph, weights=...)` は同じ Kruskal の処理順で
検討した無向辺を一度ずつ `accept`（採用）または `skip`（閉路により不採用）として返します。
各イベントの `components` は判断後の連結成分数で、孤立節点も含めます。
自己ループは従来どおり検討対象外、平行・逆向き辺は最小重みに集約します。
両 trace とも `nodes` / `edges` / `events` / `result` を持ち、通常 API の結果と
探索ロジックを維持し、通常 API はイベントを生成しません。

`breadth_first(graph, start)` は挿入順で隣をたどる BFS の訪問順（始点を除く）です。`breadth_first_trace` と `depth_first_trace` は同じ探索の投影済み辺と実際の処理順を返します。`visit`（BFS ではキューから取り出した節点、DFS では初めて到達した節点）、`discover`（BFS でキューに入れた未発見の隣）、`seen`（すでに訪れた・発見済みの隣で、たどり直さない）を区別し、`parent` はその節点を見つけた節点です。`result.order` は始点に続けて `breadth_first` / `depth_first` の結果です。通常の探索はイベントを生成しません。

`longest_selected_shortest_path(graph, nodes, direction="both")` は選んだノードの順序に沿う組の単位辺コスト最短経路を比較し、最長の経路を一つ返します。同じ長さなら先に現れた組と既存 Dijkstra の経路を維持し、到達できる組がなければ `None` です。投影は一回、探索は出発ノードごとに一回とし、グラフを変更せず結果の永続キャッシュも持ちません。

公開関数一覧は実装の `__all__` を正本とします。
方向・述語の投影、重みと容量の契約、非到達の None、反復の収束、
近似・スコアと論理的真偽の違いを明示します。推移簡約は選択した DAG の
到達可能性だけを保存し、元の主張・証跡を削除しません。
Neo4j GDS を参考にした小規模参照実装であり、同一スコア・性能・全仕様への準拠は未検証です。

### 型付き依存グラフの重複と迂回経路

`python -S onto.py dependencies graph.json --relation imports` または
`dependency_report(graph, relation="imports")` で、指定した関係だけを調べます。
標準入力にはファイル名の代わりに `-` を指定できます。
`nodes` に一意な `id` と `type`、`edges` に `source`、`relation`、`target` を渡してください。
同じ有向辺を観測した総回数を `duplicates` に、直接辺を除いても到達できる場合は
推移簡約後の経路を `redundant` に示します。選択した関係に循環があれば、
`cycle` に有向閉路を返し、`redundant` は `null` とします。
直接参照が必要な場合もあるため、削除の可否は利用側で検証してください。

### 共通祖先・系譜の構造（木・DAG）

`common_ancestors(graph, ["X", "Y"], predicate="parent")` は指定した
関係に限定し、全共通祖先・最下位共通祖先（LCA の集合）・最短辺数・
根からの最長深さを返します。既定は子→親で、親→子には
`parent_direction="in"` を指定します。自分自身を含め、循環は拒否し、
複数の最下位祖先を一つに決めません。共通祖先のない観測グラフは空集合です。
未観測の系譜、遺伝子重複・種分化、同祖性や実年代は推定しません。
意味的類似度は TaxOntOy、配列からの系統推定は SciSeqInfSuites に委ねます。

`tree_partitions(graph, predicates=["edge"], root=...)` は連結な木の非自明な葉クレードを返し、
根を指定しない場合は辺を除去した葉の二分割を小さい側（同数なら辞書順）で正規化します。
次数2の中間ノードによる重複、葉1個だけの分割を除外し、循環・自己ループ・非連結を拒否します。
方向を無視する単純投影の構造演算であり、生物学的根・配列再標本化・支持度は推定しません。

`rooted_tree(graph, predicate=..., root=...)` は選択した有向木の根・親子・葉・
子から親への処理順・深さを一度検証して返します。単一ノードも許容し、
複数親・孤立ノードを含む複数根・循環は拒否します。
`tree_lca(snapshot, nodes)` はそのスナップショットを再利用して一意な最下位共通祖先と
辺数距離を返します（一般DAGは従来の `common_ancestors` を使います）。
グラフ変更後はスナップショットを再作成してください。
`tree_partition_distance(left, right, ...)` は同じ葉ID集合・同じ根付き状態の木の
非自明なクレード／分割の対称差を返し、距離は双方の分割数の和で正規化します。
内部ID・枝長・生物学的意味には依存しません。

辺出現を保持する閉路基底・最短有向閉路と複数入口の直接支配点を提供します。
`cycle_basis` / `directed_cycle` / `immediate_dominators` は型付き Graph を使用し、
生の同一三つ組の複数出現を保持する場合も `ontolib.graph_algorithms` の
`edge_cycle_basis` / `edge_directed_cycle` / `edge_dominators` を使います。
閉路は元の辺位置を返し、証拠メタデータの並べ替えキーは呼び出し側が指定できます。
関節点の低リンク演算は両入力境界で同じ実装を使用します。
辺出現単位の8 API（`edge_cycle_basis`、`edge_directed_cycle`、`edge_dominators`、
`edge_articulation_points`、`edge_collapse_reciprocal`、`edge_transitivity_witness`、
`edge_potential_drops`、`edge_signed_balance`）は
`graph_algorithms.py` 単独の標準ライブラリ実行でも利用できます。型付き Graph の構築・
依存順序・ベクトル形式に必要な提供元は対応する関数から遅延 import します。
旧 `knowledgegraph` の演算入口は廃止し、辺の多重出現を失う Graph への変換は行いません。
支配点は選択した入口からの到達可能性に対する構造的な性質で、論理的真偽の証明ではありません。

相互辺の畳み込みは `collapse_reciprocal` / `edge_collapse_reciprocal`、
非自己端点間の欠落した推移辺の探索は `transitivity_witness` / `edge_transitivity_witness` が担当します。
前者は明示された相互・無向関係のみを畳み込み、後者は入力投影内の構造的な欠落を返します。
論理的な偽の証明ではなく、自己に戻る閉路は別演算で扱います。
元の辺番号を必要とする呼び出し側は出現単位の API を利用してください。

符号付きスカラーの出現単位演算には `edge_potential_drops(edges, potentials)`（始点値 − 終点値）と
`edge_signed_balance(edges, fluxes, nodes=...)`（各節点の正味流入）を使えます。
同一三つ組が複数ある場合も各出現の値を保持し、自己ループの正味流入はゼロです。
辺の向きを反転する際に符号も反転すれば正味流入は不変です。
これは電位・水圧・濃度等の共通グラフ演算であり、単位変換、物性則、流量の決定、
風のベクトル場を代行しません。電気回路や流体等の物理則は SSIS/FFSS 側の正規 API が担当します。


A* は整合的なヒューリスティックを検証し、Yen はループなしの複数最短経路、
PageRank は任意の personalization、HITS・固有ベクトル中心性は収束状況を返します。
Clique Counting は厳密な指定サイズのクリーク数、Katz は指定長までの歩道の和です。
Katz の無限級数や Neo4j GDS の実装一致を意味しません。

コミュニティ・類似度・流量の参照APIとして、Louvain（多段縮約と
modularity の改善、保証された大域最適解ではない）、modularity、conductance、
SimRank、対象IDを限定した Node Similarity の top-k、最小費用最大流
（非負整数の入力費用・容量、残余逆辺による費用改善）も提供します。
計算量・収束・未定義値の契約は各公開関数の docstring を正とします。

追加の汎用演算として、逐次 Delta-Stepping、ArticleRank、橋検出、
Speaker-Listener Label Propagation（重複所属）、近似最大 k-cut、
k-頂点全域木のヒューリスティック、CELF（固定 live-edge 標本上の貪欲選択）、
有向 Steiner 木・賞金収集 Steiner 木の小規模厳密解、
型・述語・方向を保つ同型／部分グラフ同型判定を提供します。

既知の頂点置換を検証する場合は、探索ではなく `graph_automorphism(graph, mapping)` を
使います。全頂点の全単射、型、述語、方向、自己ループ、辺の出現数を照合します。
生の `nodes` / `edges` レコードでは重複する同一述語の辺も数えますが、
`Graph` は追加時に同一トリプルを一件にするため、保持されたトリプルのみの検査です。
`direction="both"` は方向だけを明示的に忘れ、逆向きの二つの記録は二件のまま扱います。
`predicates` または `match_types=False` を指定した場合はその射影についてのみ成立します。
例として有向環の回転は自己同型、通常の鏡映は有向辺を反転するため自己同型ではありません。
不正な全単射は例外、型や辺を保持しない正しい置換は `False` です。
任意属性・証拠の意味同一性や全自己同型群の列挙、商グラフの構築はこの検査の対象外です。

`graph_anti_automorphism(graph, mapping)` は、すべての選択された矢印
`(s, p, t)` を `(mapping[t], p, mapping[s])` として同じ出現数で照合します。
`direction="both"` とは異なり、一部だけの方向反転は成立しません。
有向環では n≥3 の回転は自己同型、鏡映は反自己同型です。
n=1 の自己ループ、n=2 の相互辺などは両方成立し得ます。
これはグラフの向きに関する検査で、数値の流れの符号を自動で反転しません。
符号付き流量は向きを決めた別の観測値として扱い、電子の移動方向と慣用電流の向きを区別します。
順序を持つ局所近傍の偶奇、分子の鏡像異性や R/S 配置はこのグラフ検査だけでは決まりません。

Steiner の厳密探索は最大18投影辺、同型判定は状態数の上限を設け、
上限超過を解無しと混同しません。比較・予測は観測グラフを変更しません。
種・遺伝子系統の推定など分野固有の処理は別の担当へ委譲します。

全ノードの core number（`k_core` と同一の剥離演算）、単純投影の密度、
eccentricity・radius・diameter、同一コミュニティ指標も公開します。
到達不能な距離や空グラフの半径・直径をゼロと混同せず null にします。

次数の正本は `degree_counts`（並行関係と自己ループを含む入・出・合計次数）と
`degree_centrality`（必要時に正規化）、弱連結成分は
`weakly_connected_components`（孤立ノードを含む既存 Graph の探索）です。
同じ投影で近接・調和・媒介中心性を求める場合は `path_centralities` を利用すると、
各始点の幅優先探索を一度だけ実行し、個別 API と同じ値を返します。
`dag_longest_paths` は既存の依存順序と循環検査を使い、重み付きの最大距離と
前駆ノードを返します。TopOntoLogy などでは結果を専門的な構造分析・集計に利用します。
既存の消費側の生データ重複件数・ID型・循環証跡を変更する移行は行いません。

耐障害性の解析では `bridges`・`articulation_points`・
`biconnected_components` が同一の反復 Low-Link 計算を利用します。
二部グラフの `bipartite_partition` と Hopcroft–Karp による最大マッチング・
最小点被覆、Hierholzer による Euler trail（辺の出現を保持）、
負辺にも対応する Floyd–Warshall、Bron–Kerbosch の極大／最大クリークも提供します。
各関数の明示的な投影契約に従い、未定義・探索予算超過を成功扱いしません。

重み付き二部マッチング（最大要素数、その後に最小整数費用）は既存の
最小費用最大流を再利用します。Held–Karp 部分集合 DP を共有する Hamilton 経路・閉路と
巡回セールスマンの厳密解、全単純経路の列挙も提供します。指数探索は状態数・
結果数に上限を設け、上限超過を解なしと混同しません。
`graph_matrices` は隣接・次数・Laplacian・正規化 Laplacian 行列を返し、
固有値計算やクラスタリングそのものとは区別します。
Katz の有限和と無限級数の近似は同じ歩道展開を利用し、収縮条件と残差上界を明示します。


### クリティカルパスと最大独立集合

`critical_path(graph, durations={...}, predicates=[...], direction="out")` は
頂点の所要時間と finish-to-start・遅延なしの依存関係を使い、資源無制限時の
最短完了時間、最早開始・終了、余裕時間、全クリティカル頂点・辺と経路数を返します。
辺は既定で前提→後続（逆方向の表現は `direction="in"`）。
時間は非負有限数、未観測は明示的な `None` とし、未観測があれば全体の
完了時間・余裕・クリティカル判定を未確定にします。同値経路数は列挙せず数え、
10進表記に対する厳密計算で同点を判定します。返却時刻は float です。
NagoyAction の既存 `pipeline_xray` の汎用計算を分離したもので、実行証跡・待機・
資源制約・実測時間は扱いません。NagoyAction の呼び出し側移行は別途検証します。

`maximum_independent_set(graph, predicates=[...], max_states=100000)` は
選択した辺を無向の競合と解釈し、補グラフの最大クリークを既存の探索核で求めます。
自己ループのある頂点は候補から除き、同点は挿入順で決めます。
補グラフは二次の空間、探索は指数的な計算量を要し得ます。
状態上限を超えた場合は例外とし、近似結果を最適解と見なしません。
この集合は競合だけを扱い、依存関係の充足や資源の総量を保証しません。

推移的簡約は選択述語の正の長さの到達可能性を保存する投影です。
原本の直接関係、証拠、最短距離・経路数・任意の辺重みの最適値まで保存するとは
限りません。直接関係の保存が必要な利用先には原本を渡します。
削除前後の頂点集合と推移閉包を比較し、用途固有の命題・証拠も別に検証します。

### 汎用グラフ分析の12分類

分類は分析目的の整理であり、API一覧の正本は `graph_algorithms.__all__` です。
Neo4j GDS / NetworkX の同名 API との互換性や全手法の網羅を意味しません。

| 分類 | 主な既存の手法・入口 |
| --- | --- |
| 探索 | BFS (`Graph.traverse`), DFS, 複数起点 Dijkstra（単位重みでも利用可） |
| 経路 | Dijkstra, Bellman–Ford, A*, Yen, Floyd–Warshall |
| 中心性 | Degree, PageRank, Betweenness, HITS, Closeness, Harmonic |
| 連結性 | WCC, SCC |
| 耐障害性 | Bridges, Articulation Points, Dominators, 大域最小カット |
| 閉路・密集性 | Cycle Basis, Directed Cycle, Triangle, Clique, K-Core |
| 類似度 | Node Similarity, SimRank, top-k, `graph_algorithms.neighbors`（ベクトル KNN） |
| 集団検出 | Louvain, LPA, SLPA, Modularity |
| 最適化 | MST, Maximum Flow, Minimum Cost Maximum Flow, Matching, Steiner |
| 階層構造 | DAG Inventory, LCA, Common Ancestors, Tree Partitions |
| 照合・予測 | Graph Isomorphism, Subgraph Isomorphism, WL Hash, Link Scores |
| 埋め込み | FastRP（トポロジーのみの参照実装） |

`multi_source_dijkstra` は複数起点を一つの優先度キューに投入し、既存の
単一起点 Dijkstra と同じ緩和を用います。`global_minimum_cut` は既存の最大流から
全体の最小カットと分割を求め、無向モードでは逆向きの入力三つ組も別容量として加算します。
`weisfeiler_lehman_hash` は型・述語・方向を保つ候補絞り込みであり、
ハッシュ一致を同型の証明と扱いません。`fast_random_projection` は乱数射影・
隣接平均・正規化和を使う小規模の FastRP 参照実装です。ノード属性や次数補正、
学習は含まず、Neo4j の値との一致は未検証です。ベクトル KNN は既存の
`graph_algorithms.neighbors` を再利用します。

参照: [NetworkX algorithms](https://networkx.org/documentation/stable/reference/algorithms/index.html) /
[Neo4j GDS algorithms](https://neo4j.com/docs/graph-data-science/current/algorithms/) /
[FastRP](https://neo4j.com/docs/graph-data-science/current/machine-learning/node-embeddings/fastrp/)。
Leiden・Node2Vec・GraphSAGE などは未対応の代表例であり、近似の別手法を同名で公開しません。

## 🕸 グラフの作成・抽出・回転・マスク・負例

[ontolib/knowledgegraph.py](ontolib/knowledgegraph.py) はグラフの**データ操作**の正本です。DBやLLMなしで、
`nodes`/`edges` JSON を生成・絞り込み・回転・部分マスク・意図的な欠陥注入に利用できます。
関係の向きと描画の回転は異なり、`rotate_graph` は配置座標を回すだけで辺を逆転させません。
操作は入力を変更せずコピーを返し、`perturb_graph` はCIの負例を明示的に作るためのものです。
主語述語の論理的妥当性は別途 `ontolib/ontology.py` とOnTautoLogyで検証します。

```sh
python -S onto.py build graph.json
python -S onto.py focus graph.json food:11288 --depth 2 --direction out
python -S onto.py slice graph.json --seed food:a --seed food:b --relation SIMILAR_TO
python -S onto.py rotate positioned-graph.json --quarter-turns 1
python -S onto.py mask graph.json --node food:a --key name
python -S onto.py perturb graph.json --mode dangling-edge
python -S onto.py mermaid graph.json --focus food:a
python -S onto.py focus graph.toon food:a --format toon   # 📜 TOON 入出力（vendor/ironmate、source checkout のみ）
python onto.py build definition.toon --format turtle       # 🐢 Turtle を書き出す（読み戻しは .ttl を渡す。読む側だけ rdflib が要る）
# pipから入れた場合：onto focus graph.json food:a
```

### 🗂️ 定義の表をそのままグラフにする（二重に登録しない）

実装が読む TOON の定義に `graph` を1つ足すと、同じ表がそのままグラフになります。グラフ用の `nodes`・`edges` を別に書く必要はありません。
`graph` は「どの列が何か」を定義の種類ごとに1回だけ書くもので、行ごとの項目は増えません。
📜 `record_graph` は同じ原本を、意味を付けずに元へ戻せる木にします。こちらは列の意味を使い、「電流は P と V から求まる」のようにたどれるグラフにします。

```toon
title: 送電
symbols[2]{symbol,label,value,unit}:
  P,送る電力,1000,W
  V,電圧,100,V
graph:
  type: Calculation
  name: title
  nodes[1]{table,id,type,name}:
    symbols,symbol,Quantity,label
  edges[1]{table,column,relation,type}:
    symbols,unit,unit,Unit
```

| 書く所 | 意味 |
| --- | --- |
| `type`・`name` | 定義そのものを1つのノードにするときの型と、名前の項目。書くと、各行はそこへ `partOf` でつながる（省ける） |
| `nodes` の1行 | `table` の各行がノード。`id`・`name` は列の名前、`type` は型そのもの（空なら行の `type` 列） |
| `edges` の1行 | `column` のセル（1つでも並びでも）が指す先。`type` が `nodes` にある型ならその行の id、ほかの型なら値そのものが共有のノード（`Unit:V`）になる |
| `edges` の `split` | 1つのセルに並べて書いた値の区切り（`" "` や `"\|"`。要る表だけ） |
| `nodes` の `key` | `true` なら、その列は手がかりでなく本当の鍵。ノードは `型:値` になり、ほかの定義が値で指したノードと同じものになる |
| `nodes` の `relation` | 行の中の表（`faces.feelings` のように道筋で書く）を、持ち主の行へつなぐ関係（省くと `partOf`） |

- 書かなかった列は、列の名前のまま属性に残ります。行き先のない id、重なった id、場所の決まっていない `name`・`type` の列はエラーです。
- Python からは `knowledgegraph.table_graph(data, shape, scope="原稿の名前")`。形を定義の外に置くときは `shape` で渡します。
- 🔑 id は `scope/記号` の仮の名前です。別の定義の `V` は別のノードのままで、同じものかどうかは最後に `ontology.identity` で決めます。`join_graphs` も名前では混ぜません。
- 🗝️ 鍵だと分かっている列にだけ `key: true` を書きます。同じ鍵の行は表が違っても1つのノードに足し合わされ、食い違えばエラーです。まとめた根拠は、ノードの `key`（`tools.id`・`names.tool` のような列の並び）に残ります。
  別々のリポジトリの表も同じです。`join_graphs` は、鍵で1つになったノードを足し合わせます（QueRyu の絵文字の名前と、TaxOntOy の顔の表など）。鍵の無いノードが食い違えばエラーのままです。
  `⚙` と `⚙️` のように、見せ方の指定（U+FE0F・U+FE0E）だけが違う値は同じ鍵です。id からは指定を外し、名前の列が無ければ、最初に書かれた形を名前に使います。
- 🐢 `ontology.turtle(graph)` は標準ライブラリだけで Turtle を書き、`ontology.typed_graph` が同じ `nodes`・`edges` に読み戻します。根拠や日時の付いた関係は `rdf:Statement` にして、いつでも成り立つ事実と混ぜません。

### 概念を枢軸とする関係の表示用グラフ

`concept_view(graph)` は、既存の `nodes` / `edges` を、共通する概念と個別の関係記録を中心に表示できる形へ変換します。たとえばリポジトリ間の実行・テスト・証跡の関係に対して、呼び出し元が根拠のある概念IDを `topics` で指定します。

```python
from ontolib.knowledgegraph import concept_view

view = concept_view({
    "nodes": [
        {"id": "provider", "name": "提供元"},
        {"id": "consumer", "name": "利用側"},
        {"id": "command", "name": "コマンド実行"},
    ],
    "edges": [
        {"source": "provider", "relation": "vendor", "target": "consumer",
         "topics": ["command"], "asserted_by": "example/lock.json"},
    ],
})
```

```sh
python -S onto.py concept-view graph.json > view.json
```

元の関係1件ごとに独立した表示用statementノードを作り、元の辺（向き・根拠・状態など）を保存します。複数の概念を指定可能で、概念が未指定なら「未分類」に置きます。名前だけで概念や依存関係を推定しません。元の孤立ノードや重複観測も保持します。

返却された `spine` は DRAgoWing の既存 `graph_figure(..., spine=..., node_labels=..., edge_labels=...)` に渡せる枢軸IDです。これは表示用の変換であり、`view:source` / `view:target` / `view:about` を元の依存関係やOWL公理として扱わないでください。共通概念を持つ別々の関係から、存在しない直接依存を推論してはいけません。リポジトリの実際の関係と証跡は親の fleet records が所有し、取得・描画は既存の各担当APIに任せます。上記は架空例であり、実リポジトリの分類結果ではありません。

詳細な `concept_view` と同じ記録から、`concept_memberships(graph, topics=None)` は
概念と参加ノードの多対多（N:N）一覧を作ります。描画用の辺は概念・参加者の組ごとに1本、
`roles.source` / `roles.target` には元の関係記録ID、`count` には重複しない記録数が入ります。
`statements` に元の関係・根拠を保持するため、共通概念から架空の直接依存を作りません。
`topics` は明示的な表示範囲で、元データを変更しません。概要図ではこのAPI、詳細では
`concept_view` を使い、必要に応じて DRAgoWing に節点・辺を渡します。孤立ノードは
詳細ビューに残り、所属関係を持たないノードは概要ビューの対象外です。

```sh
python -S onto.py concept-memberships graph.json --topic command
```

## 🔎 クエリ言語の実行はQueRyu

ONTОの `ontolib/ontology.py` はRDFの型・語彙・N3字句の読み書きを担当します。
Cypherの生成、Neo4j・ArcadeDBへの送受信、SPARQL SELECTの実行は
[QueRyuのgraph_query.py](https://github.com/myon-bioinformatics/QueRyu/blob/main/queryulib/graph_query.py)に委譲します。
`ontology.transfer()` と `onto exchange` はRDF境界の入口として維持し、クエリ処理が必要なときだけQueRyuが必要です。

```sh
# 両方のチェックアウトがある場合（QueRyuの正規パッケージを明示）
PYTHONPATH=../QueRyu python -S onto.py exchange --help
PYTHONPATH=../QueRyu python -S onto.py exchange query graph.ttl 'SELECT ?s ?p ?o WHERE { ?s ?p ?o }'
(cd ../QueRyu && python -S queryu.py graph-query read trial)
```

通常のグラフ作成・変形の `python -S onto.py` にはQueRyu・rdflib・Neo4jは不要です。

## 🦉 OWL と SHACL の責務

- **OWL/RDFS公理の正本はONTOの `ontolib/ontology.py`**。`named_axioms(graph)` は `rdfs:subClassOf`、`owl:equivalentClass`、`owl:disjointWith` など名前付きIRI間の公理をRDFから抽出します。複雑な匿名クラス式は黙って捨てずエラーにします。**推論器でもOWL 2全仕様のパーサでもありません**。OWL importsは自動取得しません。
- **SHACLのCLI入口は `onto.py shacl`、検証実装は `ontolib/shacl.py`**。規格の検証ロジックを独自に再実装せず、必要なときだけ任意エンジンを使用。既定は `onto-shared[shacl]` の `pyshacl`（推論なし・importなし）。`--engine leanrdf` で LeanRDF（Volland/rdf-lean、MIT OR Apache-2.0）の配布バイナリ `leanrdf-shacl validate` をsubprocessで呼べます（版とtarballのSHA-256は `ontolib/shacl.py` にピン留め、Lake依存なし、Linux/macOSのみ）。未対応・綴りミスの制約（例: `sh:minCuont`）は、どちらのエンジンでも黙って無視されず入力エラーとして名前付きで報告されます。既定のpyshacl経路は、検証前にshapes中の `sh:` 用語をSHACL 1.0 Coreのallowlist（`PYSHACL_KNOWN_TERMS`）と照合し、SHACL 1.2ドラフト用語（例: `sh:uniqueValuesFor`）やSHACL-AF用語を含む未知用語を `input-error` として拒否します。レポートには実測したpyshaclの版（`engine_version`、ピンではありません）も記録されます。読めたが実行できない制約（壊れた `sh:pattern`、非負整数でないcount/length値、LeanRDFの `undetermined`）は `input-error` とは区別してレポートの `skipped` 配列に理由付きで載り、1件でもあれば `conforms` は真偽値ではなく `null`（判定なし）になってCLIは終了コード2を返します。どちらも未導入時は成功扱いにせず明示的に停止します（unverified）。LeanRDFのOWL/SPARQLは使わず、OWL/SWRLはOnTautoLogy、SPARQL/CypherはQueRyu、語彙はTaxOntOyのままです。
- **SHACL 1.2 User Interfaces（W3C Working Draft）は参照記録のみ**。shapesから表示・編集フォームを生成する描画モデルで、styling・保存・検証は範囲外。ONTOは[判定記録](docs/shacl-ui.md)を置くに留め、フォーム部品はPSWB、消費はPortfolio側の需要が出てからとする。
- **OWL/SWRLに基づく推論と反例の探索はOnTautoLogy**。既存の命題論理エンジンとOWL 2 DL/SWRLの完全実装は同じではありません。未対応規則を黙って論理的帰結と見なさない方針です。
- **Cypher/SPARQLのクエリ生成・発行と取得はQueRyu**。ONTOはRDFの語彙、字句・公理の表現とグラフの操作に専念します。

```sh
# 取得・推論を行わず、名前付きOWL/RDFS公理をJSONで列挙
python onto.py owl examples/food-ontology.ttl
# SHACLの規格検証はオプション（インストールされないと終了コード2）
uv pip install '.[shacl]'
python onto.py shacl examples/food-data.ttl examples/food-shapes.ttl
# 上記サンプルは負のタンパク質値を含むため、規格違反の終了コード1を期待
# LeanRDF任意エンジン（配布バイナリをPATHに置くか --leanrdf-bin / LEANRDF_SHACL_BIN で指定）
python onto.py shacl examples/food-data.ttl examples/food-shapes.ttl --engine leanrdf
# 終了コード対応: 適合0 / 違反1 / 入力エラー・証明書棄却・バイナリ不在2
# （LeanRDF側の 0適合・1不適合・2証明書棄却・3入力エラーはJSONの exit_code に保持）
```

食品値の欠測はOWLのオープンワールド推論だけでは違反と断定できません。必須値・非負値・型のような**データ品質のチェックはSHACL**で扱います。OWLの公理からの論理的帰結はOnTautoLogyに渡します。

## RDF・プロパティグラフの入出力

[ontolib/ontology.py](ontolib/ontology.py) はRDF字句を読み込み、エンコード・デコードを担当します。Cypher/SPARQLの生成・実行とDB送受信はQueRyuが担当します。
`uv pip install '.[exchange]'` で追加できます。保存済み RDF の照会は DB を起動せずに実行できます。

```sh
python onto.py exchange query graph.ttl 'SELECT ?s ?p ?o WHERE { ?s ?p ?o }' > answer.json
python onto.py exchange export neo4j demo > graph.ttl
python onto.py exchange export neo4j demo --format json > graph.json
```

OTL はこの実装に事例・判断を渡し、論理検証で使ったデータが DB 往復後も同じかを調べます。

### 🎚 変数の登録

[examples/variables.ttl](examples/variables.ttl) は、リポジトリをまたいで使う変数の登録です。値（`rdf:value`）は決め打ちではなく動かしてよい数で、値域（SHACL の `sh:minExclusive`・`sh:maxInclusive` など）の中に置きます。最初の登録は ε（`urn:onto:variable:epsilon`、0 < ε ≤ 1/100、既定 1e-9。Aoi の `research/epsilon-generality` で決めた値域）。FluidFullSpeedSimulation の TTL はこのファイルをそのまま読み、係数にこの IRI を名指しして使います（`ex:すぐ流す f:tau <urn:onto:variable:epsilon>`）。

### `onto` CLI

The `onto-shared` distribution installs `onto`. Help, version inspection,
and the shared Python modules need no RDF dependencies.
Python 3.12+ (✅ 3.12 confirmed by SHA comparison / 🧪 built and tested on the newest 3.x / ⭐ recommended: the newest 3.x).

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


[ONTO の利用ガイド](https://myon-bioinformatics.github.io/ONTO/)（🎞 GIF デモ / 🧩 機能一覧）は、データだけの `docs/guide.page.toon` を親の `reusable-pages-static.yml` が固定版の PySaiyanWeBoo で描きます。

![knowledgegraph の Mermaid 描画と graph_algorithms の順序・循環検査](docs/assets/graphs.gif)

GIF は BrowserTestKit の `evidence_gif.py` で撮りました（受領票 [`docs/assets/graphs.json`](docs/assets/graphs.json)）。

### 汎用リンク欠落検査

一般的な有向リンク欠落の検査・CLI・テストは、[親リポジトリのtools/mottainai.py](https://github.com/myon-bioinformatics/myon-bioinformatics/blob/main/tools/mottainai.py) に移管しました。ONTOのCLIからは削除し、オントロジー固有の制約・RDF処理を提供します。
