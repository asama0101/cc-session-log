# claude-session-log

Claude Code プラグイン `cc-session-log`。本体は `plugins/cc-session-log/`、marketplace は `.claude-plugin/marketplace.json`。

## コマンド

- 準備: `python -m venv .venv` のあと `.venv/Scripts/pip install -r requirements-dev.txt`
- テスト: `.venv/Scripts/python -m pytest`
- lint: `.venv/Scripts/ruff check`、`.venv/Scripts/ruff format --check`
- 開発中の読み込み: `claude --plugin-dir ./plugins/cc-session-log`

## 守ること

- 動作の正本は `docs/spec/cc-session-log.md`。動作を変えたら直す。
- 版は `plugin.json` と `pyproject.toml` で一致させる。
- プラグイン名を `claude-` で始めない（予約されていて、検証で拒否される）。

詳細は `docs/development.md`。
