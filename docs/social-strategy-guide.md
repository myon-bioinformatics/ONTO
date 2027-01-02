# SNS攻略本の概念例（完全な架空例）

この教材は特定の投稿・会話・人物・案件からの引用ではなく、一般的な文章戦略を試すために新規作成した合成データである。実際の投稿の効果は未実測。実在するSNS利用者の観察結果でもない。

## 目標と戦略

- Goal: 短い文章を読みやすくする
- Context: 架空の短文投稿サービス
- Strategy: 対比、簡潔さ、オチ、語呂
- Constraint: 個人や居住地を推測させない、根拠のない断定を避ける
- Evaluation: 未実測（反応が増えるとの主張はしない）

架空の入力例：「自動販売機にお辞儀したら、先に商品が出てきた」。これはテキスト構造の動作例であり、現実の体験・引用・観測ではない。

## 匿名化と非再識別

元の私的な事例をマスキングして再利用するのではなく、**原文との対応を持たない独立した架空事例**を使う。固有名詞を消すだけでは、時系列・経歴・地名・交通・職種・所属・契約形態・独特な発言の組み合わせから人物や居住地域が推測され得る。ここではそのような属性を保存しない。原文、スクリーンショット、引用URL、アカウントID、正確な時刻、座標、IPアドレス、地域・タイムゾーン、組織・勤務情報、属性推定や隠れた対応表も保存しない。

このサンプルは完全な匿名性を形式的に証明するものではない。公開前には、他データとの突合を含めて目視点検する。

## 機構の分離

- ONTO: Goal / Context / Strategy / Constraint / Evaluation の語彙とグラフ整合性
- TaxOntOy: 戦略の階層分類（別途検討）
- TopOntoLogy: 関係・到達可能性・循環の分析（別途検討）
- OnTautoLogy: 有効性についての仮説・反例・判定（別途実測）
- Portfolio: 入力支援UI（将来の利用候補）

「面白い」「拡散する」は測定前に確定させない。評価は `unverified` とする。センシティブな話題を入力した場合は、属性の抽出・公開を避け、抽象的な手法だけ扱う。

## 検証

```sh
python -S -m unittest discover -s tests -p 'test_social_strategy.py'
python -S examples/social-strategy/build_guide.py
```

この例は既存の `ontolib/ontology.py` と `ontolib/knowledgegraph.py` を呼び、独自のグラフエンジンを増やさない。

## 添削攻略の判断規則（第2段階）

独立した合成教材のみを使用する。個人属性・地域・原文との対応情報は収集しない。

### 分解

目的、読者、文体、語彙、構文、情報構造、リズム、ユーモア、投稿構造、リスク、評価の11観点を分離する。観測→診断→操作選択→候補生成→評価の順に扱う。長所の維持も操作として扱う。

規則は特徴と条件から操作候補を選ぶ仮説であり、効果を保証しない。専門語は一般読者向けなら平易化、専門読者向けなら維持する反例を用意する。公開時の再識別リスクと根拠不足は効用の加点では相殺しない。公開可否は別途確認する。

[規則データ](../examples/social-strategy/editing-rules.toon) は11規則と3つの独立した操作例を持つ。実際の反応は未実測。数値評価を実測として扱わない。

### 分担案

TaxOntOy: 特徴・操作の分類。TopOntoLogy: 操作の依存・競合。OnTautoLogy: 条件・反例・未知。ONTO: 共通グラフの検証。Portfolio: 将来の対話UI。各利用側への移植は既存語彙との照合後に行う。

### 検証

`python -S -m unittest discover -s tests -p 'test_editing_rules.py'`

この段階では特徴を人が指定する。自動意味解析・文章生成・SNS効果測定は実装しない。

## 判定モデル・ローカルLLMとの接続

既存実装の参照:
- [Aoiの命題判定](https://github.com/myon-bioinformatics/Aoi/blob/f680d3c114e8463bbcbbbca516d78ce9dc73a75c/pythdragoras/core/propositions.py): judge は命題の各形式、反例、未確定、標本数等の結果を受け取る。文章の好みを直接採点するAPIではない。効果測定の命題と実測データが揃ってから接続する。
- [PortfolioのローカルLLM](https://github.com/myon-bioinformatics/myon-bioinformatics.github.io/blob/a25533922e1e140e8c1564e650b0dad29d860ed2/scripts/chat.py): wllamaによるブラウザ内推論。既存の実行機構を利用候補とし、別のモデル配布機構は作らない。

[editing_rules.py](../examples/social-strategy/editing_rules.py) は特徴抽出・候補順位付けのコールバック境界を提供する。モデル出力は語彙IDに制限し、未知IDは拒否する。制約違反は順位付けより優先する。モデルによる特徴抽出の漏れは検出できないため、公開は常に別途レビューする。順位は仮説であり効果の証明ではない。

比較計画: LLM単独、規則のみ、規則+判定モデル、規則+判定モデル+LLM。独立した合成教材で特徴抽出精度、未知拒否、制約遵守、順位の一致、時間、トークン数を比較する。実測前は unverified。個人情報や原文との対応は保存しない。

今回の実装は注入可能な接続境界と模擬コールバックのテストまで。Aoiの実モデル・wllamaの実呼び出し、実測、Portfolioへの組み込みは未実施。

検証: 上記の `test_editing_rules.py` に同梱。

## 攻略関係の語彙候補

13関係を適用・条件・戦略・順序・根拠・効果・評価・更新に分類する。定義は [relation-candidates.toon](../examples/social-strategy/relation-candidates.toon) を参照。

既存の case.toon の appliesTo は再利用し、assessedBy は evaluatedBy の別名候補とする。既存データは変更しない。TaxOntOy の [otl-relations.json](https://github.com/myon-bioinformatics/TaxOntOy/blob/b4f49d265bb944eb28e50c7fd189abd9a0f4dd0b/otl-relations.json) の現行分類に同名の13関係はない。requires と dependsOn、prevents と blocks は意味・端点が異なり得るので自動同一視しない。横断語彙への昇格は別途照合する。

エッジの conditions、confidence、evidence、counterexamples、status を保持する。未実測の効果は hypothesis、確信度は null とする。支持・反証の端点は Claim と Evidence とし、戦略の効果そのものと証跡を区別する。相互関係・推移性は未確定であり、自動推論しない。

例は独立した合成データのみ。部分グラフ取得は次段階。今回の検査は候補語彙と仮説属性の整合性に限定する。

検証: `python -S -m unittest discover -s tests -p 'test_guide_relations.py'`
