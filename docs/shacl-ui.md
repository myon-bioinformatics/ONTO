# SHACL 1.2 User Interfaces の記録と判定

- 仕様: [SHACL 1.2 User Interfaces](https://www.w3.org/TR/2026/WD-shacl12-ui-20261222/)（W3C Working Draft、2026-12-22）
- 確認日: 2026-12-29

## 何を定めるか

SHACL shapes から RDF リソースの表示・編集フォームを生成するための、補完語彙
（`shui:` = `http://www.w3.org/ns/shacl-ui/`）と描画モデルを定める。
既存の shapes とデータだけでも機能するフォームを生成でき、`shui:editor` /
`shui:viewer` などの注釈で widget を固定したり、ラベル解決・言語交渉、
`sh:PropertyGroup` によるグループ化と順序付けを制御したりできる。
widget 選択はスコアリングで決まる（例: `xsd:date` → `shui:DatePickerEditor`、
`sh:in` の列挙 → `shui:EnumSelectEditor`、`sh:class` のインスタンス →
`shui:InstancesSelectEditor` / AutoComplete、入れ子リソース →
`shui:DetailsEditor`）。

範囲外なのは視覚的 styling、検索・絞り込み・ナビゲーション、データストア
更新プロトコル、フォーム送信・検証・エラー処理、アクセシビリティ要件。
つまり「どのフィールドを、どの widget で、どの順に並べるか」までの共通化で、
見た目と保存は実装側の責務のままである。

## 成熟度とリスク

- Working Draft であり、更新・置換・廃止があり得る。適合基準は仕様内でも
  TODO のまま（"TODO: define conformance criteria"）。
- RDF 1.2 も Working Draft。SHACL Renderer は RDF 1.1 対応が MUST、
  RDF 1.2 対応は SHOULD とされている。
- DASH 由来の概念（AutoComplete / ValueTable の値供給など）は取り込み途中で、
  動的ルックアップや検索クエリ周りはまだ揺れている。
- `rdf:HTML` リテラルを描画する viewer / editor は注入リスクが仕様内でも
  言及されており、採用時はサニタイズが前提になる。

## ONTO での判定

- **ONTO は参照・索引の記録に留める**（この文書）。ONTO の責務は語彙・
  オントロジーの検証とグラフ操作であり、フォーム描画そのものは持たない。
  SHACL 検証は既存どおり `ontolib/shacl.py`（既定 pyshacl、任意 LeanRDF）。
- **フォーム部品は PSWB**。widget の実体（text / number / date / enum select /
  details など）は共通 UI 部品として PSWB 側に置くのが既存の分担と一致する。
  styling が仕様の範囲外なのは、この分担と相性がよい。
- **消費側は Portfolio**。shapes を持つ画面が実際に必要になった時点で、
  property shape → widget の対応付けだけを小さく試す。
- 更新は末端から、という原則どおり、PSWB / Portfolio 側で採用が進んだら
  その結果をここへ集約する。逆に ONTO から UI 実装を先行させない。

## 使うなら最小の部分集合

全面準拠を狙わず、次だけでも実用になる。

1. property shape の列挙（`sh:path`、`sh:name` / ラベル解決、`sh:order`、
   `sh:group`）→ フィールド一覧と順序。
2. node kind と datatype からの widget 決定
   （`sh:nodeKind`、`sh:datatype`、`sh:in`、`sh:class`、`sh:minCount` /
   `sh:maxCount`）→ text / number / date / boolean / enum / details の振り分け。
3. `shui:editor` / `shui:viewer` による明示固定は、スコアリングで足りない
   場合の逃げ道として後から足す。

検証はフォーム生成と分離し、保存前に既存の SHACL 検証
（`onto.py shacl`）を通す。仕様も検証・送信を範囲外としているため、
この分離は仕様の想定と一致する。

## 未確認

- 参照実装の有無と品質、テストスイートの充実度は未確認。
- PSWB 既存部品との widget 対応表は未作成（消費側の需要が出てから）。
