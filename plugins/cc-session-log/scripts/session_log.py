"""会話を 1 セッション 1 ファイルの Markdown（会話ログ）にして残す hook。

hooks.json の Stop（応答のたび、裏で実行）と SessionEnd から呼ぶ。入力は stdin の JSON。
保存先は、セッションを開始したフォルダ（CLAUDE_PROJECT_DIR）の claude-log/。
ファイル名は YYYY-MM-DD_HHMM_<session_id 先頭8文字>_<題名>.md。
同じセッションの会話ログは 1 ファイルに保つ。
Claude Code を止めないため、hook は失敗しても何も出力せず、終了コード 0 で終わる。
hook の失敗は、CLAUDE_PLUGIN_DATA の last-error.txt に最後の 1 件だけ残す。
`session_log.py doctor <データのフォルダ>` は、何も変更せずに
動作環境、版、最後の保存の失敗を表示する。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

SUMMARY_LIMIT = 120
TITLE_LIMIT = 40
HIDDEN_TOOLS = {"Read", "Grep", "Glob", "AskUserQuestion"}
# ツールの入力のうち、要約として見せるキー（先に見つかったものを使う）
TOOL_KEYS = (
    "file_path",
    "command",
    "pattern",
    "description",
    "query",
    "url",
    "prompt",
    "skill",
)
BAD_FILENAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
# 発言の中に差し込まれる、ユーザーが打っていないブロック
INSERTED = re.compile(
    r"<(system-reminder|artifact-view-context|browser_instruction"
    r"|ide_opened_file|ide_selection)\b[^>]*>"
    r".*?</\1>",
    re.DOTALL,
)
# 発言の全体が自動挿入のときの書き出し
AUTO_PREFIXES = ("<bash-", "<local-command-", "<task-notification")
COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
PLUGIN_BOILERPLATE = "\n\nThis is how Claude Code surfaces"
INTERRUPTED = "[Request interrupted by user"
REJECTED = "The user doesn't want to proceed with this tool use"
REJECT_COMMENT = re.compile(r"the user said:\n(.*?)(?:\n\nNote:|$)", re.DOTALL)


def one_line(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def plain_text(content: object) -> str:
    if isinstance(content, list):
        content = "\n".join(
            b.get("text", "")
            for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return content if isinstance(content, str) else ""


def user_text(content: object) -> str:
    """ユーザー発言のテキスト。自動挿入は落とし、スラッシュコマンドは名前と引数にする。

    画像は 1 枚につき [画像] の行にする。
    """
    text = INSERTED.sub("", plain_text(content)).strip()
    if text.startswith(("<command-name>", "<command-message>")):
        name = COMMAND_NAME.search(text)
        args = COMMAND_ARGS.search(text)
        parts = [m.group(1).strip() for m in (name, args) if m]
        text = " ".join(p for p in parts if p)
    elif text.startswith(AUTO_PREFIXES):
        return ""
    blocks = content if isinstance(content, list) else []
    images = sum(isinstance(b, dict) and b.get("type") == "image" for b in blocks)
    return "\n".join([text, *["[画像]"] * images]).strip()


def without_images(text: str) -> str:
    """[画像] だけの行を除いた発言。"""
    return "\n".join(x for x in text.split("\n") if x != "[画像]").strip()


def is_rejection(block: dict) -> bool:
    """ツールの結果が、ユーザーの拒否か。"""
    text = plain_text(block.get("content"))
    return bool(block.get("is_error")) and text.startswith(REJECTED)


def tool_summary(block: dict) -> str:
    name = block.get("name", "?")
    data = block.get("input")
    for key in TOOL_KEYS:
        if (
            isinstance(data, dict)
            and isinstance(data.get(key), str)
            and data[key].strip()
        ):
            return f"{name}: {one_line(data[key], SUMMARY_LIMIT)}"
    return name


def answers(result: object) -> list[str]:
    """AskUserQuestion の結果（または入力）を「質問 → 回答」の行にする。"""
    if not isinstance(result, dict):
        return []
    given = result.get("answers") or {}
    notes = result.get("annotations") or {}
    lines = []
    for item in result.get("questions") or []:
        question = item.get("question", "") if isinstance(item, dict) else ""
        answer = str(given.get(question) or "(回答なし)")
        note = (notes.get(question) or {}).get("notes")
        if note:
            answer += f"（{note}）"
        lines.append(f"❓ {' '.join(question.split())} → {' '.join(answer.split())}")
    return lines


def tool_results(record: dict, calls: dict[str, dict]) -> list[tuple[str, str]]:
    """ツールの結果のうち残すもの（質問への回答と、ユーザーの拒否）。"""
    turns = []
    content = record.get("message", {}).get("content")
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        call = calls.get(block.get("tool_use_id"), {})
        text = plain_text(block.get("content"))
        rejected = is_rejection(block)
        if rejected and call.get("name") == "AskUserQuestion":
            # 「相談する」で返すと、拒否の扱いで定型の英文が付く。質問だけを残す
            turns += [("event", a) for a in answers(call.get("input"))]
        elif rejected:
            comment = REJECT_COMMENT.search(text)
            line = f"⛔ ユーザーが拒否: {tool_summary(call)}"
            if comment:
                line += f"（{one_line(comment.group(1), SUMMARY_LIMIT)}）"
            turns.append(("event", line))
        elif call.get("name") == "AskUserQuestion":
            turns += [("event", a) for a in answers(record.get("toolUseResult"))]
    return turns


def mark_failures(
    record: dict, turns: list[tuple[str, str]], lines: dict[str, int]
) -> None:
    """失敗したツールの行に印を付ける。ユーザーの拒否は ⛔ の行で分かるので除く。"""
    content = record.get("message", {}).get("content")
    for block in content if isinstance(content, list) else []:
        if (
            isinstance(block, dict)
            and block.get("type") == "tool_result"
            and block.get("is_error")
            and block.get("tool_use_id") in lines
            and not is_rejection(block)
        ):
            index = lines.pop(block["tool_use_id"])  # 印は 1 回だけ付ける
            turns[index] = ("tool", f"{turns[index][1]} → ❌ 失敗")


def local_time(stamp: object) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp).astimezone()
    except (ValueError, TypeError):
        return None


def parse(
    transcript: Path,
) -> tuple[list[tuple[str, str]], str, dict[int, datetime]]:
    """(発言の[(role, text)], 題名, 時刻) を返す。role は user/assistant/tool/event。

    時刻は、発言の位置から時刻への対応。
    """
    turns: list[tuple[str, str]] = []
    titles: dict[str, str] = {}
    times: dict[int, datetime] = {}
    calls: dict[str, dict] = {}
    tool_lines: dict[str, int] = {}  # tool_use の id → turns の位置
    queued: tuple[str, int] | None = None  # 直前の作業中の発言と、その時点の件数
    # splitlines() は JSON の文字列内の U+2028 でも切るので、改行だけで分ける
    for line in transcript.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        kind = rec.get("type")
        if kind in ("ai-title", "custom-title"):
            title = rec.get("aiTitle" if kind == "ai-title" else "customTitle")
            if title:
                titles[kind] = title
            continue
        if rec.get("isSidechain") or rec.get("isMeta") or rec.get("isCompactSummary"):
            continue
        added = len(turns)
        message = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        attachment = rec.get("attachment")
        if kind == "user":
            mark_failures(rec, turns, tool_lines)
            turns += tool_results(rec, calls)
            origin = (rec.get("origin") or {}).get("kind")
            text = user_text(message.get("content"))
            if origin == "plugin":
                text = text.split(PLUGIN_BOILERPLATE)[0]
            if origin in ("task-notification", "peer") or not text:
                pass
            elif text.startswith(INTERRUPTED):
                turns.append(("event", "⛔ ユーザーが中断"))
            elif queued == (text, len(turns)):
                queued = None  # 作業中の発言が、直後に user にも記録された
            elif (
                queued
                and queued[1] == len(turns)
                and without_images(text)
                and without_images(text) == without_images(queued[0])
            ):
                turns[-1] = ("user", text)  # 画像の印がある方を残す。時刻は送った時刻
                queued = None
            else:
                turns.append(("user", text))
        elif kind == "assistant":
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and block.get("text", "").strip():
                    turns.append(("assistant", block["text"].strip()))
                elif block.get("type") == "tool_use":
                    calls[block.get("id")] = block
                    if block.get("name") not in HIDDEN_TOOLS:
                        tool_lines[block.get("id")] = len(turns)
                        turns.append(("tool", f"🔧 {tool_summary(block)}"))
        elif (
            kind == "attachment"
            and isinstance(attachment, dict)
            and attachment.get("type") == "queued_command"
            and attachment.get("commandMode") == "prompt"
            and not attachment.get("isMeta")
            and (attachment.get("origin") or {}).get("kind", "human") == "human"
        ):
            text = user_text(attachment.get("prompt"))
            if text:
                turns.append(("user", text))
                queued = (text, len(turns))
        moment = local_time(rec.get("timestamp"))
        if moment:
            times.update(dict.fromkeys(range(added, len(turns)), moment))
    title = titles.get("custom-title") or titles.get("ai-title") or ""
    return turns, title, times


def render(
    turns: list[tuple[str, str]],
    title: str,
    times: dict[int, datetime],
    session_id: str,
    cwd: str,
    project: str,
) -> tuple[str, str]:
    """(ファイル名, 本文) を返す。"""
    moments = list(times.values())
    start, end = moments[0], moments[-1]
    said = (without_images(t) for r, t in turns if r == "user")
    title = title or next((t for t in said if t), "無題")
    title = BAD_FILENAME.sub(" ", one_line(title, TITLE_LIMIT)).strip()
    lines = [
        "---",
        f"date: {start:%Y-%m-%d}",
        f"start: {start:%H:%M}",
        f"end: {end:%Y-%m-%d %H:%M}",
        f"session_id: {session_id}",
        f"project: {project}",
        f"cwd: {json.dumps(cwd, ensure_ascii=False)}",
        "---",
        "",
        f"# {title}",
    ]
    previous = ""
    for index, (role, text) in enumerate(turns):
        if role in ("tool", "event"):
            if previous not in ("tool", "event"):
                lines.append("")  # 続く間は、1 つの箇条書きにまとめる
            lines.append(f"- {text}")
        elif role == "user":
            moment = times.get(index)
            stamp = f" {moment:%Y-%m-%d %H:%M}" if moment else ""
            lines += ["", f"## 🧑 ユーザー{stamp}", "", text]
        else:
            # Claude の返答は、ユーザー発言のあとの最初の 1 回だけ見出しを付ける
            lines += ["", "## 🤖 Claude", ""] if previous in ("", "user") else [""]
            lines.append(text)
        previous = role
    return f"{start:%Y-%m-%d_%H%M}_{session_id[:8]}_{title}.md", "\n".join(lines) + "\n"


def main_project(project: Path) -> Path:
    """worktree なら本体のリポジトリを返す（worktree の削除でログが消えないように）。"""
    try:
        pointer = (project / ".git").read_text(encoding="utf-8").strip()
    except OSError:
        return project
    # 相対パス（worktree.useRelativePaths）は project が起点
    gitdir = (project / pointer.removeprefix("gitdir:").strip()).resolve()
    if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
        return gitdir.parent.parent.parent
    return project


def save(out_dir: Path, name: str, text: str, session_id: str) -> None:
    out_dir.mkdir(exist_ok=True)
    # .gitignore で commit を防ぎ、.ignore で Claude の検索からは見えるようにする
    for filename, rule in ((".gitignore", "*\n"), (".ignore", "!*\n")):
        if not (out_dir / filename).exists():
            (out_dir / filename).write_text(rule, encoding="utf-8", newline="\n")
    # Stop と SessionEnd が重なっても壊れないように、書き終えてから置き換える
    temporary = out_dir / f".{os.getpid()}.tmp"
    try:
        temporary.write_text(text, encoding="utf-8", errors="replace", newline="\n")
        temporary.replace(out_dir / name)
    finally:
        temporary.unlink(missing_ok=True)
    remove_old_names(out_dir, name, session_id)


def remove_old_names(out_dir: Path, name: str, session_id: str) -> None:
    """題名が変わる前の、このプラグインが作った会話ログを消す。"""
    written = (out_dir / name).stat().st_mtime_ns
    marker = f"\nsession_id: {session_id}\n"
    for old in out_dir.glob(f"*_{session_id[:8]}_*.md"):
        if old.name == name:
            continue
        # 新しいログは保存できているので、失敗にしない。削除は次の保存でまた試みる
        with contextlib.suppress(OSError):
            body = old.read_text(encoding="utf-8", errors="replace")
            heading = re.search(r"\n---\n\n# (.*)\n", body)
            if (
                marker in body[:500]
                # 手で作った控えは名前が題名と合わないので残す
                and heading
                and old.name.endswith(f"_{session_id[:8]}_{heading.group(1)}.md")
                # 同時に走った保存が書いた、より新しいログは消さない
                and old.stat().st_mtime_ns <= written
            ):
                old.unlink()


def hook() -> None:
    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    transcript = Path(event["transcript_path"])
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd")
    if not project:
        return
    # 発言のないセッションは transcript が作られない。失敗ではないので記録しない
    if not transcript.is_file():
        return
    turns, title, times = parse(transcript)
    if not turns or not times:
        return
    # Stop の時点では、最後の返答が transcript に書かれていないことがある
    last = (event.get("last_assistant_message") or "").strip()
    if last and not any(r == "assistant" and t == last for r, t in turns[-5:]):
        turns.append(("assistant", last))
    session_id = event.get("session_id") or transcript.stem
    name, text = render(
        turns,
        title,
        times,
        session_id,
        event.get("cwd", ""),
        main_project(Path(project)).name,
    )
    save(main_project(Path(project)) / "claude-log", name, text, session_id)


def record_failure(error: Exception) -> None:
    """最後の失敗を CLAUDE_PLUGIN_DATA に 1 行で残す。"""
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not data:
        return
    # OSError の str() はファイル名を含み、ファイル名の題名は最初の発言のことがある
    reason = error.strerror if isinstance(error, OSError) else str(error)
    line = (
        f"{datetime.now():%Y-%m-%d %H:%M} {os.environ.get('CLAUDE_PROJECT_DIR', '')} "
        f"{type(error).__name__}: {' '.join(str(reason).split())}\n"
    )
    Path(data).mkdir(parents=True, exist_ok=True)
    (Path(data) / "last-error.txt").write_text(line, encoding="utf-8")


def latest_version(manifest: dict) -> tuple[str, list[str]]:
    """版の行に続ける文言と、対処の行を返す。"""
    name = manifest["name"]
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        known = config / "plugins" / "known_marketplaces.json"
        source = json.loads(known.read_text(encoding="utf-8"))[name]["source"]
        repo = source["repo"] if source["source"] == "github" else None
    except (OSError, ValueError, KeyError, TypeError):
        repo = None
    if not repo:
        return (
            "GitHub のマーケットプレイスに登録していないため、最新かは確認しません",
            [],
        )
    from urllib.request import urlopen  # hook の起動を遅くしないため、ここで読む

    url = (
        f"https://raw.githubusercontent.com/{repo}/HEAD/"
        f"plugins/{name}/.claude-plugin/plugin.json"
    )
    try:
        with urlopen(url, timeout=5) as response:  # noqa: S310  固定の https
            latest = json.load(response)["version"]
    except (OSError, ValueError, KeyError) as error:
        return f"最新のバージョンを確認できませんでした: {error}", [
            "ネットワークにつながっているか、"
            "github.com への通信を止めていないかを確認する"
        ]
    if latest == manifest["version"]:
        return "最新です", []
    return f"GitHub に v{latest} があります", [
        f"/plugin marketplace update {name} を実行する",
        f"/plugin update {name}@{name} を実行する",
        "Claude Code を開き直す",
    ]


def doctor(data: str = "") -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ok = sys.version_info >= (3, 11)
    version = ".".join(map(str, sys.version_info[:3]))
    print(f"{'[OK]' if ok else '[NG]'} 実行環境: Python {version}")
    if not ok:
        print("  → Python 3.11 以上を入れる")
    path = Path(__file__).resolve().parents[1] / ".claude-plugin" / "plugin.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    note, steps = latest_version(manifest)
    print(f"[情報] プラグインのバージョン: v{manifest['version']}（{note}）")
    for step in steps:
        print(f"  → {step}")
    if data:
        record = Path(data) / "last-error.txt"
        if record.is_file():
            last = record.read_text(encoding="utf-8", errors="replace").strip()
            print(f"[情報] 最後の保存の失敗: {last}")
            print(
                "  → 記録のプロジェクト（worktree なら本体）の claude-log/ に、"
                "この日時よりあとに更新された会話ログがあれば、直っている"
            )
        else:
            print("[OK] 保存の失敗の記録はありません")
    return 0 if ok else 3


def main() -> int:
    if sys.argv[1:2] == ["doctor"]:
        return doctor(*sys.argv[2:3])
    with contextlib.suppress(Exception):  # hook の失敗で Claude Code を止めない
        try:
            hook()
        except Exception as error:  # noqa: BLE001  理由を残すため、すべて受ける
            record_failure(error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
