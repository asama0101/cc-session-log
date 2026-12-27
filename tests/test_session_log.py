"""hook を実際に起動して、できる会話ログを確かめる。"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "plugins" / "cc-session-log" / "scripts" / "session_log.py"
SID = "abcdef12-0000-0000-0000-000000000000"


def user(content, **extra):
    return {
        "type": "user",
        "timestamp": "2026-12-24T01:00:00Z",
        "message": {"content": content},
        **extra,
    }


def assistant(*blocks):
    return {
        "type": "assistant",
        "timestamp": "2026-12-24T01:00:01Z",
        "message": {"content": list(blocks)},
    }


def say(text):
    return {"type": "text", "text": text}


def use(name, ident="t1", **data):
    return {"type": "tool_use", "id": ident, "name": name, "input": data}


def result(ident, content, error=False, **extra):
    block = {"type": "tool_result", "tool_use_id": ident, "content": content}
    if error:
        block["is_error"] = True
    return user([block], **extra)


@pytest.fixture(autouse=True)
def no_plugin_data(monkeypatch):
    """親の Claude Code のデータのフォルダに、テストの失敗を書かない。"""
    monkeypatch.delenv("CLAUDE_PLUGIN_DATA", raising=False)


@pytest.fixture
def run(tmp_path):
    project = tmp_path / "プロジェクト 進捗表"
    project.mkdir()
    transcript = tmp_path / "t.jsonl"

    def _run(records, project_dir=project, **event):
        escape = getattr(_run, "escape", False)
        transcript.write_text(
            "".join(json.dumps(r, ensure_ascii=escape) + "\n" for r in records),
            encoding="utf-8",
        )
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PYTHONUTF8", "PYTHONIOENCODING")
        }
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
        payload = {
            "transcript_path": str(transcript),
            "session_id": SID,
            "cwd": str(project_dir),
            **event,
        }
        # 起点の取り違えに気づけるよう、cwd は project と深さを変える。
        # 取り違えた実装が相対パスを 3 段さかのぼっても、tmp_path の中に収まる
        cwd = tmp_path / "a" / "b" / "c" / "d" / "e"
        cwd.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            env=env,
            cwd=cwd,
            capture_output=True,
            check=False,
        )
        assert done.returncode == 0
        assert done.stdout == b""
        files = sorted((project_dir / "claude-log").glob("*.md"))
        return [
            (f.name, f.read_text(encoding="utf-8"))
            for f in files
            if "コピー" not in f.name
        ]

    _run.project = project
    return _run


def body(logs):
    assert len(logs) == 1
    return logs[0][1]


def test_japanese_project_path_is_saved_intact(run):
    text = body(run([user("設計書を見せて")]))
    assert "設計書を見せて" in text
    assert f"cwd: {json.dumps(str(run.project), ensure_ascii=False)}" in text
    assert f"project: {run.project.name}" in text


def test_log_dir_is_ignored_by_git(run):
    run([user("a")])
    assert (run.project / "claude-log" / ".gitignore").read_text() == "*\n"


@pytest.mark.parametrize(
    "record",
    [
        user(
            "<task-notification>\nNOISE</task-notification>",
            origin={"kind": "task-notification"},
        ),
        user("NOISE from another session", origin={"kind": "peer"}),
        user("This session is being continued NOISE", isCompactSummary=True),
        user("<artifact-content-authored-by-others/>\nNOISE", isCompactSummary=True),
        user("<bash-input>NOISE</bash-input>"),
        user("<bash-stdout>NOISE</bash-stdout><bash-stderr></bash-stderr>"),
        user("<local-command-stdout>NOISE</local-command-stdout>"),
        user('<artifact-view-context artifact="x">NOISE</artifact-view-context>'),
        user("Base directory for this skill: NOISE", isMeta=True),
    ],
)
def test_auto_inserted_messages_are_dropped(run, record):
    text = body(run([user("本文"), record]))
    assert "NOISE" not in text
    assert "本文" in text


def test_pasted_and_plugin_messages_are_kept_without_boilerplate(run):
    plugin = user(
        "The sidekick plugin sent a message:\n掃除する\n\n"
        "This is how Claude Code surfaces a prompt a plugin submits. NOISE",
        origin={"kind": "plugin"},
    )
    text = body(
        run([user('<pasted_content id="1">貼付</pasted_content id="1">'), plugin])
    )
    assert "貼付" in text
    assert "sidekick" in text
    assert "掃除する" in text
    assert "NOISE" not in text


def test_slash_command_keeps_name_and_args(run):
    command = (
        "<command-message>grill</command-message>\n<command-name>/grill</command-name>\n"
        "<command-args>動作を確認したい</command-args>"
    )
    assert "/grill 動作を確認したい" in body(run([user(command)]))


def test_message_quoting_a_command_tag_is_kept_whole(run):
    text = body(run([user("これは <command-name>/x</command-name> の話")]))
    assert "の話" in text


def test_question_and_answer_are_kept(run):
    records = [
        user("始めて"),
        assistant(use("AskUserQuestion", "q", questions=[])),
        result(
            "q",
            "Your questions have been answered",
            toolUseResult={
                "questions": [{"question": "記録しますか？"}, {"question": "範囲は？"}],
                "answers": {"記録しますか？": "記録する"},
            },
        ),
    ]
    text = body(run(records))
    assert "❓ 記録しますか？ → 記録する" in text
    assert "❓ 範囲は？ → (回答なし)" in text
    assert "🔧 AskUserQuestion" not in text


def test_user_rejection_is_kept_with_comment(run):
    message = (
        "The user doesn't want to proceed with this tool use. "
        "The tool use was rejected. "
        "To tell you how to proceed, the user said:\nそれは消さないで\n\nNote: NOISE"
    )
    records = [
        assistant(use("Bash", command="rm a")),
        result("t1", message, error=True),
    ]
    text = body(run(records))
    assert "⛔ ユーザーが拒否: Bash: rm a" in text
    assert "それは消さないで" in text
    assert "NOISE" not in text


def test_automatic_denial_is_not_reported_as_user_rejection(run):
    records = [
        assistant(use("Bash", command="rm a")),
        result("t1", "Permission to use Bash has been denied", error=True),
    ]
    text = body(run(records))
    assert "⛔" not in text
    assert "🔧 Bash: rm a → ❌ 失敗" in text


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


def test_failure_of_a_hidden_tool_leaves_nothing(run):
    records = [
        assistant(use("Bash", "1", command="ls"), use("Read", "2", file_path="a")),
        result("2", "NOISE", error=True),
    ]
    text = body(run(records))
    assert "- 🔧 Bash: ls\n" in text
    assert "❌" not in text
    assert "NOISE" not in text


def test_failure_recorded_twice_is_marked_once(run):
    failed = result("t1", "Exit code 1", error=True)
    records = [assistant(use("Bash", command="ls")), failed, failed]
    assert body(run(records)).count(" → ❌ 失敗") == 1


def test_interrupt_is_kept(run):
    text = body(run([user("a"), user("[Request interrupted by user]")]))
    assert "⛔ ユーザーが中断" in text
    assert "Request interrupted" not in text


def queued(prompt, mode="prompt", kind="human"):
    return {
        "type": "attachment",
        "timestamp": "2026-12-24T01:00:02Z",
        "attachment": {
            "type": "queued_command",
            "commandMode": mode,
            "origin": {"kind": kind},
            "prompt": prompt,
        },
    }


def test_messages_sent_while_working_are_kept(run):
    records = [
        user("始め"),
        queued("やっぱり B 案で"),
        queued([{"type": "text", "text": "models は残す"}]),
        queued("NOISE", mode="task-notification", kind="task-notification"),
        queued("NOISE", kind="peer"),
    ]
    text = body(run(records))
    assert "やっぱり B 案で" in text
    assert "models は残す" in text
    assert "NOISE" not in text


def test_queued_message_also_recorded_as_user_appears_once(run):
    text = body(run([queued("続けて"), user("続けて")]))
    assert text.count("\n続けて\n") == 1


IMAGE = {"type": "image", "source": {"type": "base64", "data": "NOISE"}}


def test_queued_message_with_an_image_appears_once(run):
    sent = queued("見て") | {"timestamp": "2026-12-24T03:30:00Z"}
    text = body(run([user("始め"), sent, user([say("見て"), IMAGE])]))
    assert text.count("\n見て\n") == 1
    assert text.count("[画像]") == 1
    assert f"## 🧑 ユーザー {local('2026-12-24T03:30:00Z')}\n\n見て\n[画像]\n" in text


def test_image_mark_is_left_out_of_the_title(run):
    logs = run([user([IMAGE]), user([say("直して"), IMAGE])])
    assert "\n# 直して\n" in body(logs)
    assert logs[0][0].endswith("_直して.md")


def test_title_of_images_only_is_untitled(run):
    text = body(run([user([IMAGE])]))
    assert "\n# 無題\n" in text
    assert "\n[画像]\n" in text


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


def test_only_change_and_run_tool_lines_are_kept(run):
    records = [
        user("a"),
        assistant(
            use("Read", "1", file_path="READ"),
            use("Grep", "2", pattern="GREP"),
            use("Glob", "3", pattern="GLOB"),
            use("Edit", "4", file_path="EDITED"),
        ),
    ]
    text = body(run(records))
    assert "🔧 Edit: EDITED" in text
    assert not any(word in text for word in ("READ", "GREP", "GLOB"))


def test_custom_title_wins_and_old_file_is_replaced(run):
    ai = {"type": "ai-title", "aiTitle": "自動の題"}
    assert "自動の題" in run([user("a"), ai])[0][0]
    logs = run([user("a"), ai, {"type": "custom-title", "customTitle": "手で付けた名"}])
    assert len(logs) == 1
    assert "手で付けた名" in logs[0][0]


def test_other_sessions_files_are_not_deleted(run):
    out = run.project / "claude-log"
    out.mkdir()
    other = out / "2026-01-01_0000_abcdef12_別.md"
    other.write_text("---\nsession_id: abcdef12-ffff\n---\n", encoding="utf-8")
    run([user("a")])
    assert other.exists()


def test_stop_event_adds_reply_not_yet_in_transcript(run):
    text = body(run([user("a")], last_assistant_message="最後の返答"))
    assert "最後の返答" in text


def test_stop_event_does_not_duplicate_reply(run):
    records = [user("a"), assistant(say("返答です"))]
    assert body(run(records, last_assistant_message="返答です")).count("返答です") == 1


def test_broken_input_is_silent(tmp_path):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    done = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=b"not json",
        env=env,
        capture_output=True,
        check=False,
    )
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_line_separator_in_text_does_not_drop_the_message(run):
    assert "二行目" in body(run([user("一行目\u2028二行目")]))


def test_broken_characters_do_not_stop_saving(run):
    records = [user("\x1b[31m赤い出力"), assistant(say("壊れた\ud83d文字"))]
    # 孤立サロゲートは JSON のエスケープでしか書けない
    run.escape = True
    logs = run(records)
    assert "壊れた" in body(logs)
    assert not list((run.project / "claude-log").glob(".*.tmp"))


def test_log_is_visible_to_search_tools(run):
    run([user("a")])
    assert (run.project / "claude-log" / ".ignore").read_text() == "!*\n"


def test_same_text_sent_again_later_is_kept(run):
    records = [queued("続けて"), assistant(say("はい")), user("続けて")]
    assert body(run(records)).count("\n続けて\n") == 2


@pytest.mark.parametrize(
    "comment",
    [
        "",
        " To tell you how to proceed, the user said:\n"
        "The user wants to clarify these questions. NOISE",
    ],
)
def test_declined_question_keeps_the_question_only(run, comment):
    records = [
        assistant(
            use("AskUserQuestion", "q", questions=[{"question": "消しますか？"}])
        ),
        result(
            "q",
            "The user doesn't want to proceed with this tool use." + comment,
            error=True,
        ),
    ]
    text = body(run([user("a"), *records]))
    assert "❓ 消しますか？ → (回答なし)" in text
    assert "NOISE" not in text
    assert "⛔" not in text


def test_answer_notes_and_skill_name_are_kept(run):
    records = [
        user("a"),
        assistant(use("Skill", "s", skill="deploy"), use("AskUserQuestion", "q")),
        result(
            "q",
            "answered",
            toolUseResult={
                "questions": [{"question": "どれ？"}],
                "answers": {"どれ？": "A"},
                "annotations": {"どれ？": {"notes": "ただし来週"}},
            },
        ),
    ]
    text = body(run(records))
    assert "🔧 Skill: deploy" in text
    assert "❓ どれ？ → A（ただし来週）" in text


def test_browser_instruction_is_dropped(run):
    text = body(run([user("<browser_instruction>NOISE</browser_instruction>\n開いて")]))
    assert "開いて" in text
    assert "NOISE" not in text


def test_boilerplate_is_cut_only_from_plugin_messages(run):
    assert "残る" in body(run([user("引用\n\nThis is how Claude Code surfaces 残る")]))


def test_copy_of_a_log_is_not_deleted(run):
    name, text = run([user("a")])[0]
    copy = run.project / "claude-log" / name.replace(".md", " - コピー.md")
    copy.write_text(text, encoding="utf-8")
    run([user("a")])
    assert copy.exists()


def test_failure_to_remove_an_old_log_is_not_recorded(run, tmp_path, monkeypatch):
    # 旧名に当たるフォルダは、OS を問わず読み取りが OSError になる。
    # 名前の「コピー」は、run が会話ログとして読まないようにするため
    folder = run.project / "claude-log" / f"2026-01-01_0000_{SID[:8]}_コピー.md"
    folder.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "data"))
    assert "本文" in body(run([user("本文")]))
    assert not (tmp_path / "data" / "last-error.txt").exists()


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


def fail_to_save(tmp_path, data, blocking_folder=None):
    """保存できないプロジェクトで hook を動かす。

    blocking_folder を渡すと、そのパスをフォルダにして邪魔する。
    省くと、claude-log をファイルにする。
    """
    project = tmp_path / "p"
    project.mkdir()
    if blocking_folder:
        (project / blocking_folder).mkdir(parents=True)
    else:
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


def test_failure_record_has_no_log_file_name(tmp_path):
    # 題名がないと、ファイル名に最初の発言が入る
    start = datetime.fromisoformat("2026-12-24T01:00:00Z").astimezone()
    name = f"{start:%Y-%m-%d_%H%M}_{SID[:8]}_SECRET.md"
    fail_to_save(tmp_path, tmp_path / "data", f"claude-log/{name}")
    text = (tmp_path / "data" / "last-error.txt").read_text(encoding="utf-8")
    assert "Error: " in text
    assert "SECRET" not in text


def test_failure_to_record_is_silent(tmp_path):
    blocked = tmp_path / "data"
    blocked.write_text("x", encoding="utf-8")
    fail_to_save(tmp_path, blocked)


def test_session_without_transcript_keeps_the_last_failure(tmp_path):
    data = tmp_path / "data"
    project = fail_to_save(tmp_path, data)
    before = (data / "last-error.txt").read_bytes()
    (project / "claude-log").unlink()
    # 発言のないセッションは transcript が作られない
    payload = {"transcript_path": str(tmp_path / "none.jsonl"), "session_id": SID}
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
    assert (data / "last-error.txt").read_bytes() == before
    assert not (project / "claude-log").exists()
