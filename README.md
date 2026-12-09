# refactoring-skill

コーディングエージェントに、動きを変えずにコードを整えるリファクタリングを進めさせるためのスキルです。Claude Code などの、`SKILL.md` 形式のスキルを読み込むエージェントで使えます。

エージェントに「リファクタリングして」「この関数を分けて」「コードの臭いを探して」と頼むと、スキルが次の手順で作業を進めさせます。

1. 直す範囲と目的を決める。
2. テストかゴールデンマスターで、今の動きを固定する。
3. 直す場所を、コードの臭いの呼び名で挙げる。
4. 臭いごとに手法を選び、ユーザーとどこまで直すかを決める。
5. 手法を 1 つ当てるごとにテストを通す。
6. 直す前と後の動きを実際に比べ、差が残る案は採用しない。
7. 決まった形で報告する。確かめた内容は「実行して成功」「未実行」「失敗」に分けて書く。

## 特徴

- **100 項目のカタログ**：コードの臭い 25、関数とクラスの整理 25、条件分岐とループの整理 25、壊さずに進める原則と手順 25 を、番号と呼び名で引けます。「54 で直して」「ガード節にして」のように、番号や呼び名で頼むこともできます。
- **動きを変えないための決まり**：戻り値・例外・出力・公開している名前を勝手に変えない、見つけたバグを一緒に直さない、頼まれた範囲の外を広げない、といった決まりをスキルに書いています。
- **検査スクリプト**：機械で確かめられる所は、`scripts/` のスクリプトで調べます。スクリプトは Python の標準ライブラリだけで動きます。

## 導入

リポジトリを、エージェントがスキルを読み込むディレクトリに置きます。Claude Code の場合は次のとおりです。

```bash
git clone https://github.com/akihumi/refactoring-skill.git ~/.claude/skills/refactoring
```

別の場所に置いた場合は、スキルのディレクトリからシンボリックリンクを張ります。

```bash
ln -s /path/to/refactoring-skill ~/.claude/skills/refactoring
```

検査スクリプトを使うには、Python 3.11 以降が要ります。JavaScript の関数を比べるときは、Node.js も要ります。

## 構成

| パス | 中身 |
|---|---|
| `SKILL.md` | スキルの本体。作業の流れ、守ること、臭いと手法の対応表、報告の形 |
| `references/` | 100 項目のカタログ（`smells.md`、`functions-classes.md`、`conditionals-loops.md`、`safety.md`） |
| `scripts/` | 検査スクリプトと、その共通部品 `refkit/`、テスト |
| `evals/` | スキル自体の評価。評価の題材と、ローカル LLM で生成させて採点するランナー |

エージェントはカタログを全部は読まず、依頼やコードに合うファイルだけを読みます。

## 検査スクリプト

| スクリプト | 調べること | 対象 |
|---|---|---|
| `smell_scan.py` | 構造から分かるコードの臭い 15 種の場所と、最初に試す手法 | Python |
| `golden_master.py` | 決めた入力に対する戻り値・例外・引数の変化・出力が、直す前と同じか | Python、JavaScript |
| `api_diff.py` | 公開している関数の変更、範囲外の変更、原文のままの返却、当てた手法の形 | Python、JavaScript |
| `check_report.py` | 報告に決まった節と、確かめの 3 項目がそろっているか | Markdown |

使い方の例です。

```bash
# 臭いの場所を出す
python3 scripts/smell_scan.py src/

# 直す前の動きを記録し、直すたびに比べる
python3 scripts/golden_master.py record --module app/billing.py --function calc_invoice --inputs inputs.py --out golden.json
python3 scripts/golden_master.py verify --golden golden.json

# git の HEAD と比べて、公開している関数や範囲外の定義が変わっていないかを調べる
python3 scripts/api_diff.py --git HEAD app/billing.py --scope calc_invoice --technique 51

# 報告の形を確かめる
python3 scripts/check_report.py report.md
```

`golden_master.py` に `--sandbox` を付けると、macOS の `sandbox-exec` の中で関数を動かします。ネットワーク、ホームディレクトリの読み取り、作業用ディレクトリの外への書き込みを拒否します。

スクリプトの結果は判断の材料です。合格しても、良いリファクタリングだとは限りません。ゴールデンマスターは与えた入力でしか比べられず、手法の形は数の増減を見る目安にすぎません。詳しくは [scripts/README.md](scripts/README.md) と、各スクリプトの `--help` を見てください。

## テスト

```bash
python3 -m unittest discover -s scripts/tests
```

```bash
python3 evals/catalog-batch/self_check.py
```

Node.js が無いと JavaScript のテストを、`sandbox-exec` が無いとサンドボックスのテストを飛ばします。

## スキルの評価

`evals/` には、スキルを使ったエージェントの出来を確かめる評価を置いています。

- `refactor-without-tests/`、`named-techniques-with-tests/`、`find-smells-only/`：評価の題材です。依頼文、対象のファイル、採点の基準をまとめています。
- `local-regression/`：ローカル LLM（Ollama）にリファクタリング案を作らせ、元の実装と動きを比べて採点します。
- `catalog-batch/`：カタログの 100 項目を 1 つずつ、ローカル LLM に答えさせて採点します。

生成させる評価は、Ollama と対応するモデルが要ります。保存済みの結果を採点し直すだけなら、モデルは要りません。手順は各ディレクトリの README にあります。

## ライセンス

[MIT License](LICENSE)
