"""セッション終了時に、会話を 1 セッション 1 ファイルの MD にして残す Hook。

settings.json の hooks.SessionEnd から呼ぶ（入力は stdin の JSON: transcript_path, session_id, cwd）。
保存先は、このファイルの 2 つ上（プロジェクトルート）の claude-log/。
ファイル名は YYYY-MM-DD_HHMM_<session_id 先頭8文字>_<題名>.md。同じセッションを再開して終了しても、同じファイルを上書きする。
本文は、ユーザー発言・Claude の返答・ツール実行の 1 行要約。思考・ツールの結果・Hook や system の通知は入れない。
Claude Code の動作を止めないため、どんな失敗でも何も出力せず、終了コード 0 で終わる。
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "claude-log"
SUMMARY_LIMIT = 120
TITLE_LIMIT = 40
TAGS = re.compile(
    r"<(system-reminder|command-message|command-args|local-command-\w+)>.*?</\1>",
    re.DOTALL,
)
COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
BAD_FILENAME = re.compile(r'[\\/:*?"<>|\r\n\t]+')
# ツールの入力のうち、要約として見せるキー（先に見つかったものを使う）
TOOL_KEYS = ("file_path", "command", "pattern", "description", "query", "url", "prompt")


def one_line(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def user_text(content: object) -> str:
    """ユーザー発言のテキスト。スラッシュコマンドは名前だけにし、system-reminder などは落とす。"""
    if isinstance(content, list):
        content = "\n".join(
            b.get("text", "")
            for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    if not isinstance(content, str):
        return ""
    command = COMMAND_NAME.search(content)
    if command:
        return command.group(1).strip()
    return TAGS.sub("", content).strip()


def tool_summary(block: dict) -> str:
    name = block.get("name", "?")
    data = block.get("input")
    for key in TOOL_KEYS:
        if (
            isinstance(data, dict)
            and isinstance(data.get(key), str)
            and data[key].strip()
        ):
            return f"🔧 {name}: {one_line(data[key], SUMMARY_LIMIT)}"
    return f"🔧 {name}"


def local_time(stamp: object) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp).astimezone()
    except (ValueError, AttributeError):
        return None


def parse(transcript: Path) -> tuple[list[tuple[str, str]], str, list[datetime]]:
    """(発言のリスト[(role, text)], 題名, 時刻のリスト) を返す。role は user / assistant / tool。"""
    turns: list[tuple[str, str]] = []
    title = ""
    times: list[datetime] = []
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        kind = rec.get("type")
        if kind == "ai-title" and rec.get("aiTitle"):
            title = rec["aiTitle"]
            continue
        if (
            kind not in ("user", "assistant")
            or rec.get("isSidechain")
            or rec.get("isMeta")
        ):
            continue
        message = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        added = len(turns)
        if kind == "user":
            text = user_text(message.get("content"))
            if text:
                turns.append(("user", text))
        else:
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and block.get("text", "").strip():
                    turns.append(("assistant", block["text"].strip()))
                elif block.get("type") == "tool_use":
                    turns.append(("tool", tool_summary(block)))
        moment = local_time(rec.get("timestamp"))
        if moment and len(turns) > added:
            times.append(moment)
    return turns, title, times


def render(
    turns: list[tuple[str, str]],
    title: str,
    times: list[datetime],
    session_id: str,
    cwd: str,
) -> tuple[str, str]:
    """(ファイル名, 本文) を返す。"""
    start, end = times[0], times[-1]
    title = title or next((t for r, t in turns if r == "user"), "") or "無題"
    title = BAD_FILENAME.sub(" ", one_line(title, TITLE_LIMIT)).strip()
    lines = [
        "---",
        f"date: {start:%Y-%m-%d}",
        f"start: {start:%H:%M}",
        f"end: {end:%H:%M}",
        f"session_id: {session_id}",
        f"project: {ROOT.name}",
        f"cwd: {json.dumps(cwd, ensure_ascii=False)}",
        "---",
        "",
        f"# {title}",
    ]
    previous = ""
    for role, text in turns:
        if role == "tool":
            if previous != "tool":
                lines.append("")  # ツール行が続く間は、1 つの箇条書きにまとめる
            lines.append(f"- {text}")
        elif role == "user":
            lines += ["", "## 🧑 ユーザー", "", text]
        else:
            # Claude の返答は、ユーザー発言のあとの最初の 1 回だけ見出しを付ける
            lines += ["", "## 🤖 Claude", ""] if previous in ("", "user") else [""]
            lines.append(text)
        previous = role
    return f"{start:%Y-%m-%d_%H%M}_{session_id[:8]}_{title}.md", "\n".join(lines) + "\n"


def main() -> None:
    event = json.load(sys.stdin)
    transcript = Path(event["transcript_path"])
    turns, title, times = parse(transcript)
    if not turns or not times:
        return
    name, text = render(
        turns,
        title,
        times,
        event.get("session_id") or transcript.stem,
        event.get("cwd", ""),
    )
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001, S110  Hook の失敗で Claude Code を止めない
        pass
    sys.exit(0)
