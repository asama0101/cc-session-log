# cc-session-log

Claude Code の会話を、あとで Claude に読ませるための会話ログ（Markdown）にして残すプラグイン。動作確認の OS は Windows 11。

```bash
claude plugin install cc-session-log@cc-session-log --scope project
```

会話を残したいプロジェクトのフォルダで実行する。そのフォルダで開いたセッションだけが保存される。

![応答のたびと終了時に、hook が会話を claude-log/ の会話ログに保存する流れ](docs/images/overview.svg)

## 機能

- 応答のたびとセッションの終了時に、会話を 1 セッション 1 ファイルの会話ログにして保存する
- 過去の依頼の経緯と結果の確認、嗜好の分析、改善の提案に使う
- `claude-log/.gitignore` を作り、会話ログが git に commit されないようにする（`.ignore` も作り、Claude の検索からは見えるようにする）
- git の worktree で開いたセッションは、本体のリポジトリの `claude-log/` に保存する

| 項目 | 残す | 残さない |
|---|---|---|
| 発言 | ユーザーの発言（作業中に送った発言を含む）とその日時、Claude の返答、貼り付けた文章、プラグインが送ったメッセージ、画像があった印（`[画像]`） | 画像そのもの、思考、通知、圧縮の要約、他のセッションからのメッセージ、サブエージェントの会話 |
| 質問 | AskUserQuestion の質問と回答 | なし |
| 操作 | ツール実行の 1 行要約（`Read`・`Grep`・`Glob` 以外）と失敗の印、ユーザーの中断と拒否 | ツールの結果の本文、`Read`・`Grep`・`Glob`、自動の拒否の理由 |
| コマンド | スラッシュコマンドの名前と引数 | 展開された本文、`!` で実行したコマンドと出力 |

導入前の会話は変換しない。

## 導入方法

- OS: Windows 11（動作確認）
- 必要なソフト: Claude Code、Git for Windows（ないと hook が動かない）、Python 3.11 以上（`python`・`py`・`python3` のどれかで起動できること）
- ネットワーク: GitHub から導入するときと、`doctor` の版の確認に使う。保存には要らない

### 1. marketplace を登録する

```text
/plugin marketplace add asama0101/cc-session-log
```

### 2. 会話を残したいプロジェクトに導入する

そのプロジェクトのフォルダで、次のコマンドを実行する。`project` スコープは、そのフォルダだけで有効になり、設定は `.claude/settings.json` に書かれる。

> **注意:** `.claude/settings.json` を commit すると、そのリポジトリを使う人にも導入が勧められる。自分だけで使うときは、`--scope local` にする。

```bash
claude plugin install cc-session-log@cc-session-log --scope project
```

### 3. 確かめる

Claude Code を開き直し、1 回やり取りする。プロジェクト直下の `claude-log/` に Markdown ファイルができれば導入できている。

> `--scope project` を付けた導入と、オフラインの手順は未検証。

### オフラインで導入する

1. ネットワークのある環境で取得したリポジトリを、媒体で持ち込む。
2. `/plugin marketplace add <持ち込んだリポジトリのパス>` を実行する。
3. `/plugin install cc-session-log@cc-session-log` を実行する。

スコープに `user` を選ぶと、全プロジェクトで会話が保存される。`project` を選ぶ。

### 更新とアンインストール

```text
/plugin marketplace update cc-session-log
/plugin update cc-session-log@cc-session-log
```

```bash
claude plugin uninstall cc-session-log@cc-session-log --scope project
```

アンインストールしても、`claude-log/` は残る。

## 使い方

操作は要らない。過去の作業を確かめるときは、Claude に場所を伝えて頼む。

```text
claude-log/ を読んで、前に頼んだ会話ログ改善の経緯と結果を教えて
```

会話ログの例:

```markdown
# 会話ログの改善

## 🧑 ユーザー 2026-12-21 10:00

会話ログを改善したい

## 🤖 Claude

現状を確認します。

- 🔧 Bash: pytest → ❌ 失敗
- ❓ 記録しますか？ → 記録する
- ⛔ ユーザーが中断
```

ファイル名は `YYYY-MM-DD_HHMM_<session_id 先頭8文字>_<題名>.md`。題名は、手で付けた名前、Claude Code が付けた題名、最初の発言の順に使う。先頭には `date`・`start`・`end`・`session_id`・`project`・`cwd` が付く。`date` と `start` は始まり、`end`（日付と時刻）は終わりを表す。

> **警告: 使う前に**
>
> - **平文で残る**: 会話の全文、コマンドやパス、`cwd` の絶対パスが残る。秘密情報を入力した会話は、共有する前に確認する。
> - **上書きと削除**: 会話ログを手で編集しても、次の保存で上書きされる。題名が変わると、同じセッションの古いファイルは削除される（名前を変えた控えは残る）。戻せないので、残したい編集は別の場所へコピーする。

## 設定

設定ファイルはない。

## 困ったとき

| 症状 | 対処 |
|---|---|
| `claude-log/` ができない | `/cc-session-log:doctor` で Python の版と最後の保存の失敗を確かめる。hook は失敗しても何も表示せず、最後の 1 件だけをプラグインのデータのフォルダに記録する |
| 会話ログの末尾が欠ける | もう 1 回やり取りすると、次の保存で補われる。補われないときは、`/cc-session-log:doctor` で最後の保存の失敗を確かめる |
| 会話が 1 件も保存されない | 発言が 1 つもないセッションは保存しない |

## ライセンス

[MIT License](LICENSE)
