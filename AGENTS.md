# Project Agent Collaboration Protocol (AGENTS.md)

本書は各エージェントのグローバル指示（`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md`、`~/.claude/CLAUDE.md`）の共通制約のもとで、このプロジェクト固有の協調手順と検証コマンドを定義する。

## 1. プロジェクト固有の協調ルール
- 決定論的検証: 以下の標準検証コマンドが終了コード 0 で通過した実行ログを完了根拠とする。
- コンテキスト保護: ターミナルの生ログや長大な調査結果は会話セッションへダンプせず、要約のみを共有する。

## 2. 標準検証コマンド
- テスト: `python3 -m unittest discover -s scripts/tests`
