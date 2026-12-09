# Project Agent Collaboration Protocol (AGENTS.md)

本書は各エージェントのグローバル指示（`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md`、`~/.claude/CLAUDE.md`）の共通制約のもとで、このプロジェクト固有の協調手順と検証コマンドを定義する。

## 1. プロジェクト固有の協調ルール
- 仕様駆動の運用: 実装を伴うタスクでは `.specs/templates/task-spec.md` を雛形として `.specs/active/TASK-xxx.md` を作成し、受入条件（Acceptance Criteria）と検証コマンドを明記する。
- 決定論的検証: 以下の標準検証コマンドまたはタスク仕様書に記載したコマンドが終了コード 0 で通過した実行ログを完了根拠とする。
- コンテキスト保護: ターミナルの生ログや長大な調査結果は会話セッションへダンプせず、`.specs/active/` の証跡と要約のみを共有する。

## 2. 標準検証コマンド
- テスト: `python3 -m unittest discover -s scripts/tests && python3 evals/catalog-batch/self_check.py`
- サンドボックスの確認: `python3 evals/local-regression/run.py --verify-only`
- `evals/*/run*.py` の生成評価はローカル LLM（Ollama）を呼ぶため、マスターの事前承認なしに実行しない。
