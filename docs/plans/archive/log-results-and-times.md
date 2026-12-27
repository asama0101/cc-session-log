状態: 完了

# 会話ログに結果と日時を残す Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目的:** 会話ログから「成功したか」「いつか」「画像があったか」が分かり、保存の失敗にも気づけるようにする。

**方針:** 変換と保存は、今の `session_log.py` 1 ファイルのまま直す。保存の失敗は、更新しても残る `${CLAUDE_PLUGIN_DATA}` に最後の 1 件だけ書き、`doctor` が表示する。

**技術:** Python 3.11 以上（標準ライブラリだけ）、pytest、ruff

**SPEC:** `docs/spec/cc-session-log.md`（今の動作。Task 6 で、この計画の動作に合わせる）

## 全体の制約

- hook は、どんな失敗でも標準出力と標準エラーに何も出さず、終了コード 0 で終わる。
- ツールの結果の本文は、会話ログに残さない。
- 失敗の記録に、会話の内容を書かない。
- 対象は次の 5 件だけ。巻き戻した依頼の印と、省くツールの追加はしない。版も上げない（リリースのときに別の PR で上げる）。

| 件 | 変更後の動作 | Task |
|---|---|---|
| ツールの失敗 | `- 🔧 Bash: pytest → ❌ 失敗` | 1 |
| 日時 | 見出しは `## 🧑 ユーザー 2026-12-21 10:00`、先頭の項目は `end: 2026-12-23 11:00`。`date` と `start` は変えない | 2 |
| 画像 | 画像 1 枚につき `[画像]` を 1 行残す | 3 |
| worktree | `.git` が相対パスでも、本体の `claude-log/` に保存する | 4 |
| 保存の失敗 | `doctor` が、最後の失敗の日時・プロジェクト・理由を表示する | 5 |

## 前提の確認結果

手元の transcript 286 件と、公式ドキュメント、実際の git で確かめた。

- 失敗したツールの結果には `is_error: true` が付く。結果 41,492 件のすべてで、呼び出しが先に記録されていた。
- 画像は、`content` に `{"type": "image"}` だけを持つ user の記録になる（2 件）。本文と同じ記録に入る形は見つからなかったが、同じ処理で扱える。
- 日をまたぐ transcript は 24 件ある。
- `CLAUDE_PLUGIN_DATA` は hook の環境変数に入る。Bash ツールの環境には入らないが、スキルの本文に書いた `${CLAUDE_PLUGIN_DATA}` は置き換わる（[Plugins reference](https://code.claude.com/docs/en/plugins-reference)）。
- `worktree.useRelativePaths=true` で作った `.git` の中身は `gitdir: ../../../.git/worktrees/w`（git 2.52.0）。
- 変更前は、テスト 43 件と lint がすべて通る。

## 仮定

- 自動の拒否（権限や hook による拒否）も `→ ❌ 失敗` にする。操作は実行されていないので、印がないと成功と読めるため。拒否の理由は、今と同じく残さない。
- ユーザーの拒否は、今の `⛔` の行だけにして、`❌` は付けない。
- 省いているツール（`Read` など）の失敗は残さない。
- 失敗の記録は、保存に成功しても消さない。複数のプロジェクトで記録を共有するので、別のプロジェクトの成功で消えるのを防ぐ。直ったかどうかは、日時で判断する。
- `SessionEnd` の時間切れで打ち切られたときと、Python が起動しないときは、記録できない。
- 既存の会話ログは、そのセッションを再開しない限り、古い形式のまま残る。

## 見落としやすい入力

| 入力 | 期待する動作 | Task |
|---|---|---|
| 同時に実行したツールの片方だけが失敗 | 失敗した行だけに印が付く | 1 |
| ユーザーが拒否したツール | `❌` が付かない | 1 |
| 作業中に送った発言 | 見出しに、送った時刻が付く | 2 |
| ツールの結果に含まれる画像 | `[画像]` にならない | 3 |
| 失敗の記録も書けない | 何も出力せず、終了コード 0 | 5 |

## グラフ

| タスク | 担当 | 先に必要なタスク | 完了条件 | 不合格のとき |
|---|---|---|---|---|
| 1. ツールの失敗の印 | 実装役 | なし | 追加したテストと既存のテスト、lint が通る | 1 をやり直す |
| 2. 発言の日時 | 実装役 | なし | 追加したテストと既存のテスト、lint が通る | 2 をやり直す |
| 3. 画像の印 | 実装役 | なし | 追加したテストと既存のテスト、lint が通る | 3 をやり直す |
| 4. 相対パスの worktree | 実装役 | なし | 追加したテストと既存のテスト、lint が通る | 4 をやり直す |
| 5. 失敗の記録と doctor | 実装役 | なし | 追加したテストと既存のテスト、lint が通る | 5 をやり直す |
| 6. 文書と計画の完了 | 実装役 | 1、2、3、4、5 | SPEC・README・台帳が実装と一致し、計画が archive にある | 6 をやり直す。動作の誤りなら、該当する 1〜5 に戻す |

依存はないが、同じファイルを編集するので、実装は番号の順に 1 つずつ行う。

## 共通の確認コマンド

各タスクの「全体を確かめる」では、Git Bash で次を実行する。互いに依存しないので、同時に走らせる。

```bash
P=.venv/Scripts
$P/python -m pytest -q tests/test_session_log.py & a=$!
$P/python -m pytest -q tests/test_plugin.py & b=$!
$P/ruff check & c=$!
$P/ruff format --check & d=$!
r=0; for p in $a $b $c $d; do wait $p || r=1; done; echo "結果: $r"
```

期待する結果: `結果: 0`

---

### Task 1: ツールの失敗の印

**対象ファイル:**
- 変更: `plugins/cc-session-log/scripts/session_log.py`（`parse`）
- テスト: `tests/test_session_log.py`

**Interfaces:**
- 受け取るもの: なし
- 渡すもの: ツールの行の形式 `🔧 <要約> → ❌ 失敗`

- [x] **Step 1: 失敗するテストを書く**

```python
def test_only_the_failed_tool_is_marked(run):
    records = [
        assistant(use("Bash", "1", command="pytest"), use("Bash", "2", command="ls")),
        result("2", "ok"),
        result("1", "Exit code 1\nNOISE", error=True),
    ]
    text = body(run(records))
    assert "- 🔧 Bash: pytest → ❌ 失敗\n" in text
    assert "- 🔧 Bash: ls\n" in text
    assert "NOISE" not in text


def test_user_rejection_is_not_marked_as_failure(run):
    message = "The user doesn't want to proceed with this tool use."
    records = [
        assistant(use("Bash", command="rm a")),
        result("t1", message, error=True),
    ]
    assert "❌" not in body(run(records))
```

既存の `test_automatic_denial_is_not_reported_as_user_rejection` に、`"🔧 Bash: rm a → ❌ 失敗"` が本文にあることの確認を足す。

- [x] **Step 2: 失敗を確かめる**

実行: `.venv/Scripts/python -m pytest -q tests/test_session_log.py -k "failed_tool or rejection"`
期待: `test_only_the_failed_tool_is_marked` と `test_automatic_denial_...` が FAIL。`test_user_rejection_is_not_marked_as_failure` は、変更前から PASS（退行を防ぐためのテスト）。

- [x] **Step 3: `parse` を直す**

ツールの行を足すときに、`tool_use` の `id` と `turns` の位置を `dict[str, int]` に控える。user の記録に `is_error` の `tool_result` があり、本文が `REJECTED` で始まらなければ、控えた位置の行の末尾に ` → ❌ 失敗` を付ける。位置を控えていないツールは、何もしない。

- [x] **Step 4: 全体を確かめる**（共通の確認コマンド）

- [x] **Step 5: commit**

`git commit -m "feat: 失敗したツールに印を付ける"`（変更した 2 ファイル）

---

### Task 2: 発言の日時

**対象ファイル:**
- 変更: `plugins/cc-session-log/scripts/session_log.py`（`parse`・`render`・`hook`）
- テスト: `tests/test_session_log.py`

**Interfaces:**
- 受け取るもの: なし
- 渡すもの: `parse(transcript: Path) -> tuple[list[tuple[str, str]], str, dict[int, datetime]]`。3 つ目は `turns` の位置から時刻への対応で、記録の順に入る。`render` の引数 `times` も同じ型にする

- [x] **Step 1: 失敗するテストを書く**

時刻はローカル時刻で表示するので、期待値もテスト内で変換する。`from datetime import datetime` を import に足す。

```python
def local(stamp):
    return f"{datetime.fromisoformat(stamp).astimezone():%Y-%m-%d %H:%M}"


def test_messages_and_end_have_date_and_time(run):
    later = "2026-12-26T02:00:00Z"
    records = [user("始め"), assistant(say("はい")), user("再開", timestamp=later)]
    text = body(run(records))
    first = local("2026-12-24T01:00:00Z")
    assert f"## 🧑 ユーザー {first}\n\n始め\n" in text
    assert f"## 🧑 ユーザー {local(later)}\n\n再開\n" in text
    assert f"\ndate: {first[:10]}\nstart: {first[11:]}\nend: {local(later)}\n" in text


def test_message_sent_while_working_has_its_own_time(run):
    sent = queued("B 案で") | {"timestamp": "2026-12-24T03:30:00Z"}
    text = body(run([user("始め"), sent]))
    assert f"## 🧑 ユーザー {local('2026-12-24T03:30:00Z')}\n\nB 案で\n" in text


def test_message_without_time_is_kept(run):
    text = body(run([user("始め"), user("時刻なし", timestamp=None)]))
    assert "## 🧑 ユーザー\n\n時刻なし\n" in text
```

- [x] **Step 2: 失敗を確かめる**

実行: `.venv/Scripts/python -m pytest -q tests/test_session_log.py -k "time"`
期待: 上の 2 件が FAIL。`test_message_without_time_is_kept` は、変更前から PASS。

- [x] **Step 3: `parse`・`render` を直す**

`parse` は、記録が `turns` に足したすべての位置に、その記録の時刻を入れる。`render` は、`times` の最初と最後の値を開始と終了に使い、`end` を `%Y-%m-%d %H:%M` で書く。ユーザーの見出しは、時刻があれば同じ書式で付け、なければ今の `## 🧑 ユーザー` のままにする。Claude の見出しと、ファイル名は変えない。

- [x] **Step 4: 全体を確かめる**（共通の確認コマンド）

- [x] **Step 5: commit**

`git commit -m "feat: ユーザーの発言と終了に日時を付ける"`（変更した 2 ファイル）

---

### Task 3: 画像の印

**対象ファイル:**
- 変更: `plugins/cc-session-log/scripts/session_log.py`（`user_text`）
- テスト: `tests/test_session_log.py`

**Interfaces:**
- 受け取るもの: なし
- 渡すもの: `user_text(content: object) -> str`（型は変えない）。本文のあとに、画像の数だけ `[画像]` の行が付く

- [x] **Step 1: 失敗するテストを書く**

```python
IMAGE = {"type": "image", "source": {"type": "base64", "data": "NOISE"}}


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ([IMAGE], "\n[画像]\n"),
        ([say("これを直して"), IMAGE, IMAGE], "\nこれを直して\n[画像]\n[画像]\n"),
    ],
)
def test_image_in_a_message_leaves_a_mark(run, content, expected):
    text = body(run([user("始め"), user(content)]))
    assert expected in text
    assert "NOISE" not in text


def test_image_in_a_tool_result_is_not_a_message(run):
    records = [assistant(use("Read", file_path="a.png")), result("t1", [IMAGE])]
    assert "[画像]" not in body(run([user("始め"), *records]))
```

- [x] **Step 2: 失敗を確かめる**

実行: `.venv/Scripts/python -m pytest -q tests/test_session_log.py -k "image"`
期待: `test_image_in_a_message_leaves_a_mark` の 2 件が FAIL。もう 1 件は、変更前から PASS。

- [x] **Step 3: `user_text` を直す**

`content` がリストのとき、直下の `type` が `image` のブロックを数える。`tool_result` の中は見ない。

- [x] **Step 4: 全体を確かめる**（共通の確認コマンド）

- [x] **Step 5: commit**

`git commit -m "fix: 画像だけの発言が消えないようにする"`（変更した 2 ファイル）

---

### Task 4: 相対パスの worktree

**対象ファイル:**
- 変更: `plugins/cc-session-log/scripts/session_log.py`（`main_project`）
- テスト: `tests/test_session_log.py`（`test_worktree_session_is_saved_in_the_main_project`）

**Interfaces:**
- 受け取るもの: なし
- 渡すもの: `main_project(project: Path) -> Path`（型は変えない）。worktree なら絶対パスを返す

- [x] **Step 1: 既存のテストを、絶対パスと相対パスの 2 通りにする**

先に、`run` の `subprocess.run` に `cwd=project_dir` を足す。足さないと、変更前のコードがリポジトリの外に `claude-log/` を作る恐れがある。

```python
@pytest.mark.parametrize("relative", [False, True])
def test_worktree_session_is_saved_in_the_main_project(run, tmp_path, relative):
    main = tmp_path / "main"
    tree = main / ".claude" / "worktrees" / "w"
    tree.mkdir(parents=True)
    gitdir = main / ".git" / "worktrees" / "w"
    gitdir.mkdir(parents=True)
    # 相対パスは git の worktree.useRelativePaths で作られる
    pointer = "../../../.git/worktrees/w" if relative else gitdir.as_posix()
    (tree / ".git").write_text(f"gitdir: {pointer}\n", encoding="utf-8")
    run([user("a")], project_dir=tree)
    logs = list((main / "claude-log").glob("*.md"))
    assert len(logs) == 1
    assert "\nproject: main\n" in logs[0].read_text(encoding="utf-8")
    assert not (tree / "claude-log").exists()
```

- [x] **Step 2: 失敗を確かめる**

実行: `.venv/Scripts/python -m pytest -q tests/test_session_log.py -k "worktree"`
期待: `[True]` だけが、`project: ..` になって FAIL。

- [x] **Step 3: `main_project` を直す**

`gitdir` を `project` からの相対として解決し、絶対パスにする（`(project / <パス>).resolve()`。元が絶対パスなら、そのまま使われる）。

- [x] **Step 4: 全体を確かめる**（共通の確認コマンド）

- [x] **Step 5: commit**

`git commit -m "fix: 相対パスの worktree でも本体に保存する"`（変更した 2 ファイル）

---

### Task 5: 失敗の記録と doctor

**対象ファイル:**
- 変更: `plugins/cc-session-log/scripts/session_log.py`（`main`・`doctor`、関数の追加、先頭の説明）
- 変更: `plugins/cc-session-log/skills/doctor/SKILL.md`
- テスト: `tests/test_session_log.py`、`tests/test_plugin.py`

**Interfaces:**
- 受け取るもの: なし
- 渡すもの:
  - `record_failure(error: Exception) -> None`: `CLAUDE_PLUGIN_DATA` の `last-error.txt` に 1 行で上書きする。環境変数がなければ何もしない
  - 記録の書式: `YYYY-MM-DD HH:MM <CLAUDE_PROJECT_DIR> <例外の型>: <例外の文>`。`OSError` は、文の代わりに理由（`strerror`）だけ
  - `doctor(data: str = "") -> int`: コマンドは `session_log.py doctor <データのフォルダ>`

- [x] **Step 1: 失敗するテストを書く**

`tests/test_session_log.py`:

```python
def fail_to_save(tmp_path, data):
    """claude-log がファイルで、保存できないプロジェクトで hook を動かす。"""
    project = tmp_path / "p"
    project.mkdir()
    (project / "claude-log").write_text("x", encoding="utf-8")
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(json.dumps(user("SECRET")), encoding="utf-8")
    payload = {"transcript_path": str(transcript), "session_id": SID}
    done = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(payload).encode("utf-8"),
        env={
            **os.environ,
            "CLAUDE_PROJECT_DIR": str(project),
            "CLAUDE_PLUGIN_DATA": str(data),
        },
        capture_output=True,
        check=False,
    )
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    return project


def test_save_failure_is_recorded_without_the_conversation(tmp_path):
    project = fail_to_save(tmp_path, tmp_path / "data")
    text = (tmp_path / "data" / "last-error.txt").read_text(encoding="utf-8")
    assert str(project) in text
    assert "FileExistsError" in text
    assert "SECRET" not in text


def test_failure_to_record_is_silent(tmp_path):
    blocked = tmp_path / "data"
    blocked.write_text("x", encoding="utf-8")
    fail_to_save(tmp_path, blocked)
```

`tests/test_plugin.py`: 今の `test_doctor_reports_environment_and_version` の起動部分を、`run_doctor(tmp_path, *args)` に切り出して使い回す。

```python
def test_doctor_shows_the_last_failure(tmp_path):
    record = "2026-12-24 10:00 D:\\作業 PermissionError: x"
    (tmp_path / "last-error.txt").write_text(record + "\n", encoding="utf-8")
    done = run_doctor(tmp_path, str(tmp_path))
    assert done.returncode == 0
    assert f"[情報] 最後の保存の失敗: {record}" in done.stdout.decode("utf-8")


def test_doctor_reports_no_failure(tmp_path):
    done = run_doctor(tmp_path, str(tmp_path))
    assert "[OK] 保存の失敗の記録はありません" in done.stdout.decode("utf-8")
```

- [x] **Step 2: 失敗を確かめる**

実行: `.venv/Scripts/python -m pytest -q -k "failure"`
期待: `test_failure_to_record_is_silent` 以外の、新しい 3 件が FAIL。

- [x] **Step 3: `session_log.py` を直す**

- `main` は、`hook()` の例外を `record_failure` に渡す。`record_failure` の失敗は握りつぶす。フォルダがなければ作る。
- `main` は、最初の引数が `doctor` なら、2 つ目の引数（なければ空）を `doctor` に渡す。
- `doctor` は、版の行のあとに、記録があれば `[情報] 最後の保存の失敗: <記録>` と、`  → この日時よりあとの会話ログがあれば、直っている` を表示する。なければ `[OK] 保存の失敗の記録はありません` を表示する。引数が空なら、どちらも表示しない。終了コードは、今と同じく Python の版だけで決める。

- [x] **Step 4: `SKILL.md` を直す**

コマンドと `allowed-tools` の 3 つを、`... session_log.py" doctor "${CLAUDE_PLUGIN_DATA}"` にそろえる。説明に、最後の保存の失敗も表示することを足す。

- [x] **Step 5: 全体を確かめる**（共通の確認コマンド）

- [x] **Step 6: commit**

`git commit -m "feat: 保存の失敗を記録し doctor で表示する"`（変更した 4 ファイル）

---

### Task 6: 文書と計画の完了

**対象ファイル:**
- 変更: `docs/spec/cc-session-log.md`、`README.md`、`docs/README.md`
- 移動: `docs/plans/log-results-and-times.md` → `docs/plans/archive/`

**Interfaces:**
- 受け取るもの: Task 1〜5 の動作
- 渡すもの: なし

- [x] **Step 1: 実物で確かめる**

この計画を実行しているセッションの transcript を、scratchpad を `CLAUDE_PROJECT_DIR` にして変換する。日時の付いた見出しがあり、`❌` の行が transcript の `is_error`（省くツールとユーザーの拒否を除く）と同じ件数になることを確かめる。

- [x] **Step 2: SPEC を合わせる**

「残すもの」に失敗の印と画像を、「保存」に日時の書式と失敗の記録を、「doctor」に失敗の表示を書く。自動の拒否は、「理由は省き、ツールの行に失敗の印を付ける」に直す。

- [x] **Step 3: README を合わせる**

機能の表、会話ログの例、先頭の項目の説明、「困ったとき」（`doctor` で最後の失敗が分かること）を直す。

- [x] **Step 4: ADR の要否を確かめる**

この計画に、戻しにくい決定はない。実装中に出たときだけ追加する。

- [x] **Step 5: 計画を閉じる**

先頭を `状態: 完了` にして `docs/plans/archive/` へ移し、台帳から「実装計画」の節を消す。

- [x] **Step 6: 全体を確かめて commit**

共通の確認コマンドのあと、`git commit -m "docs: 結果と日時の記録に文書を合わせる"`
