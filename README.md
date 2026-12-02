# claude-session-log

Claude Code を使う人向けに、セッションが終わるたびに、会話を Markdown（MD）ファイルとして `claude-log/` に保存するフック。

保存したログは、次のコマンドで読める。

```bash
cat claude-log/*.md
```

![セッション終了時に、フックが会話を claude-log/ の MD ファイルに保存する流れ](docs/images/overview.svg)

## 機能

- セッション終了時に、会話を 1 セッション 1 ファイルの MD にして保存する
- 同じセッションを再開して終了したときは、題名が変わらなければ同じファイルを上書きする（題名が変わると、別のファイルができる）
- ファイル名は `YYYY-MM-DD_HHMM_<session_id 先頭8文字>_<題名>.md`
- 題名は、Claude Code が付けた題名。なければ最初の発言の先頭 40 文字、それもなければ「無題」。`\ / : * ? " < > |` と改行・タブは空白に置き換える

| 項目 | 保存する | 保存しない |
|---|---|---|
| 発言 | ユーザーの発言、Claude の返答 | 思考、system・フックの通知 |
| ツール | 1 行の要約（例: `🔧 Read: a.md`） | ツールの結果 |
| スラッシュコマンド | コマンド名 | 引数、展開された本文 |
| サブエージェント | なし | サブエージェントの会話 |

## 導入方法

- OS: Windows（動作確認）。Python が動く環境なら動く想定（推測）
- 必要なソフト: Python 3.11 以上（動作確認: 3.14.3）。3.10 以前は、時刻の読み取りに失敗して何も保存しない（推測）。`py`・`python3`・`python` のどれかが使えること
- ネットワーク: 不要

### 1. フックを置く

保存したいプロジェクトの `.claude/hooks/` に、`session_log.py` をコピーする。次のコマンドは、このリポジトリの直下で実行する。置き場所は、必ず `<プロジェクト>/.claude/hooks/` にする（保存先が、ファイルの 2 つ上のフォルダで決まるため）。

```bash
mkdir -p <プロジェクト>/.claude/hooks
cp .claude/hooks/session_log.py <プロジェクト>/.claude/hooks/
```

### 2. フックを登録する

`<プロジェクト>/.claude/settings.json` に、次を追記する。`$CLAUDE_PROJECT_DIR` は、Claude Code がプロジェクトのフォルダに置き換える。

```json
{
  "hooks": {
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "py \"$CLAUDE_PROJECT_DIR/.claude/hooks/session_log.py\" || python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/session_log.py\" || python \"$CLAUDE_PROJECT_DIR/.claude/hooks/session_log.py\" || true",
            "timeout": 15
          }
        ]
      }
    ]
  }
}
```

`settings.json` に `hooks.SessionEnd` が既にあるときは、その配列に項目を足す。

### 3. 確かめる

Claude Code でセッションを 1 回開いて終了し、プロジェクト直下に `claude-log/` と MD ファイルができたことを確かめる。

### 更新とアンインストール

更新は、`session_log.py` を上書きコピーする。アンインストールは、`session_log.py` と `settings.json` の上の項目を消す。保存済みの `claude-log/` は残る。

> 手順 1〜3 は、実行して確かめていない（未検証）。

## 使い方

セッションを終了するだけで保存される。操作は要らない。保存先は、プロジェクト直下の `claude-log/`（なければ自動で作る）。

保存される MD の例:

```markdown
# こんにちは

## 🧑 ユーザー

こんにちは

## 🤖 Claude

はい

- 🔧 Read: a.md
```

先頭には、`date`・`start`・`end`・`session_id`・`project`・`cwd` を書いた frontmatter が付く。

## 設定

設定ファイルはない。変えたいときは、`session_log.py` の次の定数を書き換える。

| 項目 | 内容 |
|---|---|
| `OUT_DIR` | 保存先のフォルダ（既定: プロジェクト直下の `claude-log`） |
| `SUMMARY_LIMIT` | ツール要約の最大文字数（既定: 120） |
| `TITLE_LIMIT` | ファイル名に入れる題名の最大文字数（既定: 40） |

## 困ったとき

| 症状 | 対処 |
|---|---|
| `claude-log/` ができない | `py`・`python3`・`python` のどれかを実行できるか確かめる。フックは失敗しても何も表示しない |
| `claude-log/` が、プロジェクト直下以外にできる | `session_log.py` が `<プロジェクト>/.claude/hooks/` にない。置き直す |
| 登録しても動かない | `settings.json` の JSON の構文と、`hooks.SessionEnd` の位置を確かめる。Claude Code を再起動する（再起動の要否は未検証） |
| 会話が 1 件も保存されない | 発言が 1 つもないセッションは保存しない。1 回以上やり取りしてから終了する |

> **警告:**
>
> - **平文で残る**: 会話の全文、ツール要約（コマンドやパスの先頭 120 文字）、`cwd` の絶対パスが残る。秘密情報を入力したセッションは、確認してから共有する。Git に入れたくないときは、`.gitignore` に `claude-log/` を足す。
> - **上書きされる**: MD を手で編集しても、同じセッションを再開して終了すると上書きされ、戻せない。残したいときは、別の場所へコピーする。
