# 検査スクリプト

refactoring スキルの流れのうち、機械で確かめられる所を受け持つ。Python 3.11 以降の標準ライブラリだけで動く。JavaScript の関数を比べるときは Node.js も要る。

## 構成

| パス | 中身 |
|---|---|
| `smell_scan.py` | 改善候補の場所を出す（流れ 3） |
| `golden_master.py` | 今の動きを記録し、直したあとと比べる（流れ 2・5・6） |
| `api_diff.py` | 直す前と後の定義を比べる（流れ 6） |
| `check_report.py` | 報告の形を確かめる（流れ 7） |
| `refkit/` | 上の 4 本と `evals/` が共有する検査の本体 |
| `refkit/runners/` | 関数を呼んで結果を JSON にする実行役。サンドボックスへ複製して使うため、標準ライブラリだけに依存する |
| `tests/` | `refkit` と 4 本のテスト |

`evals/` の評価ランナーも `refkit` を使う。スキルが勧める検査と、評価で採点する検査は同じコードである。

## smell_scan.py

```sh
python3 scripts/smell_scan.py src/
python3 scripts/smell_scan.py --only 4 5 --nesting 3 app/billing.py
python3 scripts/smell_scan.py --json src/ > smells.json
```

Python のソースから、構造で決まる改善候補の場所を出す。各行には、場所、カタログの番号と呼び名、測った値、SKILL.md の対応表にある「最初に試す手法」が並ぶ。

| 番号 | 見つけ方 | 既定のしきい値 |
|---|---|---|
| 01 長すぎる関数 | 関数の文の数か行数 | 文 20 個か 50 行 |
| 02 重複したコード | 名前と値を消すと同じ形になる文 | 構文木の節点 12 個以上 |
| 03 不可思議な名前 | `tmp`・`data` などの名前と、ループ変数以外の 1 文字の名前 | なし |
| 04 深いネスト | 制御文の入れ子（`elif` は数えない） | 4 段 |
| 05 マジックナンバー | 0 と 1 以外の数値（大文字の定数への代入は除く）を関数ごとに集める | なし |
| 06 巨大なクラス | メソッドの数 | 10 個 |
| 07 長すぎるパラメータリスト | 引数の数（`self`・`cls` は除く） | 5 個 |
| 08 デッドコード | `return` の後の文、常に偽の分岐、読まれない変数、参照されない非公開の定義 | なし |
| 12 グローバル変数 | 関数の中の `global` 文 | なし |
| 14 データの群れ | 2 つの関数に共通する引数の組 | 3 個 |
| 16 Switch文 | 同じ値で分ける `if` の連鎖や `match` が 2 か所以上。1 か所でも長い連鎖は「繰り返しはない」と添えて出す | 4 分岐 |
| 17 一時的属性 | `__init__` の外でだけ設定する属性と、普段は `None` で処理中だけ値が入る属性 | なし |
| 18 メッセージの連鎖 | `.` でたどる段数（呼び出しをはさんでも数える） | 4 段 |
| 19 仲介人 | メソッドの半分以上が別のオブジェクトへ渡すだけのクラス | なし |
| 22 データクラス | 値と getter・setter だけのクラス、振る舞いのない dataclass | なし |

しきい値は `--nesting 3` のように変えられる（`--help` に全部ある）。

ディレクトリか複数のファイルを渡すと、読んだファイル全体で参照を集め、どこからも使われない公開の関数やクラスも 08 として出す。外部のパッケージや文字列からの呼び出しは見えないので、消す前に確かめる。外から呼ばれる入口は `--entry-points main cli` のように渡す。

09、10、11、13、15、20、21、23、24、25 は、変更の履歴や値の意味を読まないと決まらないので探さない。

## golden_master.py

```sh
# 直す前に記録する
python3 scripts/golden_master.py record --module app/billing.py --function calc_invoice --inputs inputs.py --out golden.json
# 1 歩直すたびに比べる
python3 scripts/golden_master.py verify --golden golden.json
# 2 つのファイルを直接比べる
python3 scripts/golden_master.py compare --original old/billing.py --candidate app/billing.py --function calc_invoice --cases cases.json
```

関数を入力ごとに呼び、次の 4 つを記録して比べる。

- 戻り値。型まで区別する（`1`・`1.0`・`True` は別、タプルとリストも別）。
- 例外の型とメッセージ
- 呼んだあとの引数。引数を書き換えたかが分かる。
- 標準出力（JavaScript では `console.*`）

入力の渡し方は 2 通りある。

- `--cases cases.json`：ケースのリスト。1 件は引数のリスト（`[order, "gold"]`）か `{"args": [...], "kwargs": {...}}`。
- `--inputs inputs.py`（または `.js`）：`inputs()` がケースのリストを返すモジュール。日付やオブジェクトのように JSON にできない値はこちらで作る。ケースを引数なしの関数にすると、呼ぶたびに新しい引数を作る。関数やクラスのインスタンスを含む引数に使う。

ケースは呼ぶ前に複製するので、関数が引数を書き換えても次のケースに影響しない。入力は毎回同じものを作る必要がある（乱数は seed を固定する）。`verify` は記録したときの入力ファイルのハッシュを確かめ、入力が変わっていれば比べずに止まる。

記録した結果がすべて同じか、すべて例外のときは警告を出す。分岐の違いを捉える入力を足す。

`--sandbox` を付けると macOS の `sandbox-exec` の中で動かす。ネットワーク、`/Users` 以下の読み取り、作業用ディレクトリの外への書き込みを拒否する。対象のモジュールが同じディレクトリのほかのファイルを読み込むときは `--support` で渡す。

比べられるのは与えた入力だけである。入力にない分岐、時刻・外部 I/O・並行実行に依存する動きは保証しない。

## api_diff.py

```sh
python3 scripts/api_diff.py old/billing.py app/billing.py --scope calc_invoice
python3 scripts/api_diff.py --git HEAD app/billing.py --scope calc_invoice --technique 51
```

直す前と後を定義ごとに比べ、次のどれかがあれば終了コード 1 を返す。

- 公開している関数・メソッドのシグネチャが変わった。型注釈だけの変更は呼び出し方が変わらないので、別の行に出すだけで失敗にしない。
- 公開している定義が消えた
- `--scope` の外にある既存の定義が変わった。新しい定義が足されるのは、関数の抽出で起こるので許す。クラス名を渡すと、そのメソッドも範囲に入る。
- ファイルが原文のまま（`--allow-unchanged` で外せる）
- `--technique N` の手法の形が現れていない

`--technique` は手法 26〜75 の一部に構造の目安を持つ。たとえば 51 ガード節は入れ子が浅くなったか、60 ルックアップテーブルは `if` が減って辞書が増えたかを見る。数の増減を見るだけの目安で、変更が良いかどうかは読んで決める。目安のない番号は「判定できない」と出る。

JavaScript は、トップレベルの `function` と、`const`・`let`・`var` に代入した関数を定義として扱う。クラスの中身やその他の書き方は、モジュール直下のコードとしてまとめて比べる。`module.exports` や `export` に出ている名前を公開とみなし、どちらもなければすべて公開とみなす。

## check_report.py

```sh
python3 scripts/check_report.py report.md
python3 scripts/check_report.py --mode smells findings.md
pbpaste | python3 scripts/check_report.py -
```

既定のモードでは、SKILL.md の「報告の形」を確かめる。

- 4 つの節がその順にあるか
- 空の節がないか（当てはまらなければ「なし」と書く）
- 確かめの節に「実行して成功」「未実行」「失敗」の 3 行があるか
- 「実行して成功」がないのに、動きが変わっていないと書いていないか

「直した所」の行に「ファイル:行」や「→」がなければ注意を出す。`--mode smells` では、改善候補を探すだけの依頼への回答として、各項目に場所・カタログ番号・手間（小・中・大）があるかと、どれから直すかの勧めがあるかを確かめる。エラーがあれば終了コード 1、注意だけなら 0 を返す。

## テスト

```sh
python3 -m unittest discover -s scripts/tests
```

Node.js がなければ JavaScript のテストを、`sandbox-exec` がなければサンドボックスのテストを飛ばす。
