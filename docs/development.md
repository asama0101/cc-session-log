# 開発

## 構成

| パス | 内容 |
|---|---|
| `plugins/cc-session-log/scripts/session_log.py` | 変換と保存。`doctor` サブコマンドもここ |
| `plugins/cc-session-log/hooks/hooks.json` | `Stop`（async）と `SessionEnd` の登録 |
| `plugins/cc-session-log/skills/doctor/` | 点検スキル |
| `tests/test_session_log.py` | hook を起動して会話ログを確かめる |
| `tests/test_plugin.py` | 配布物の形の検査（`claude plugin validate` を含む） |

## transcript の扱い

transcript の形式は Claude Code の内部仕様で、版が変わると変わる恐れがある。自動挿入が混ざる、または発言が抜けるときは、該当する記録の `type`・`origin`・フラグを調べ、テストに足してから直す。
