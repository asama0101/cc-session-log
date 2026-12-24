# cc-session-log の動作

## 保存

- `Stop`（裏で実行）と `SessionEnd` で、transcript 全体から会話ログを作り直す。
- `Stop` の時点で transcript にない最後の返答は、hook の入力の `last_assistant_message` で補う。
- 保存先は `CLAUDE_PROJECT_DIR`（なければ `cwd`）の `claude-log/`。worktree なら本体のリポジトリの `claude-log/`。
- `claude-log/.gitignore`（中身は `*`）と `claude-log/.ignore`（中身は `!*`）がなければ作る。`.ignore` は、Claude の検索から会話ログが見えるようにするため。
- ファイル名は `YYYY-MM-DD_HHMM_<session_id 先頭8文字>_<題名>.md`。日時は最初の発言の時刻。
- 題名は `custom-title`、`ai-title`、最初の発言の順。
- 同じ `session_id` の別名の会話ログは削除する。ただし、名前が見出しの題名と合わないファイル（控え）と、より新しいファイルは残す。
- 一時ファイルに書き終えてから置き換える。
- どんな失敗でも、何も出力せず終了コード 0 で終わる。
- 入力は UTF-8 で読む。

## 残すもの

| 対象 | 扱い |
|---|---|
| ユーザーの発言、貼り付けた文章 | 残す |
| 作業中に送った発言（`queued_command`） | 残す。同じ文が直後に user にも記録されたら 1 回にする |
| プラグインが送ったメッセージ | 残す。定型の説明文は除く |
| スラッシュコマンド | 名前と引数 |
| Claude の返答 | 残す |
| AskUserQuestion | `❓ 質問 → 回答（補足）`。回答せずに返したときは `(回答なし)` |
| ツール実行 | 1 行要約。`Read`・`Grep`・`Glob` は省く |
| ユーザーの拒否、中断 | `⛔` の行。拒否に添えたコメントも残す |
| 通知、他のセッションからのメッセージ、圧縮の要約、`isMeta`、bash とコマンドの出力、画面の文脈 | 省く |
| 思考、ツールの結果、サブエージェントの会話、自動の拒否 | 省く |

## doctor

`session_log.py doctor` は、何も変更せず、Python の版（3.11 以上）とプラグインの版を表示する。`[NG]` があれば終了コード 3。
