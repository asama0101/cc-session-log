"""配布物の形の検査。"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "cc-session-log"
ROOT_REF = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)")


def texts():
    return [PLUGIN / "hooks" / "hooks.json", *PLUGIN.glob("skills/*/SKILL.md")]


def test_skill_names_match_directories():
    for skill in PLUGIN.glob("skills/*/SKILL.md"):
        head = skill.read_text(encoding="utf-8").split("---")[1]
        assert f"name: {skill.parent.name}\n" in head
        assert "description:" in head


def test_referenced_files_exist_and_no_absolute_paths():
    for path in texts():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"[A-Za-z]:\\|CLAUDE_SKILL_DIR", text)
        for ref in ROOT_REF.findall(text):
            assert (PLUGIN / ref).is_file(), ref


def test_hooks_run_on_stop_in_background_and_on_session_end():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))[
        "hooks"
    ]
    assert hooks["Stop"][0]["hooks"][0]["async"] is True
    assert "async" not in hooks["SessionEnd"][0]["hooks"][0]


def run_doctor(tmp_path, *args):
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(tmp_path), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, str(PLUGIN / "scripts" / "session_log.py"), "doctor", *args],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )


def test_doctor_reports_environment_and_version(tmp_path):
    done = run_doctor(tmp_path)
    lines = done.stdout.decode("utf-8").splitlines()
    assert done.returncode == 0
    assert lines[0].startswith("[OK] 実行環境: Python ")
    assert lines[1].startswith("[情報] プラグインのバージョン: v0.3.0")
    # データのフォルダを渡さなければ、失敗の欄は出さない
    assert not any("保存の失敗" in line for line in lines)


def test_doctor_shows_the_last_failure(tmp_path):
    record = "2026-12-24 10:00 D:\\作業 PermissionError: x"
    (tmp_path / "last-error.txt").write_text(record + "\n", encoding="utf-8")
    done = run_doctor(tmp_path, str(tmp_path))
    assert done.returncode == 0
    output = done.stdout.decode("utf-8")
    assert f"[情報] 最後の保存の失敗: {record}" in output
    assert (
        "  → 記録のプロジェクト（worktree なら本体）の claude-log/ に、"
        "この日時よりあとに更新された会話ログがあれば、直っている"
    ) in output.splitlines()


def test_doctor_reports_no_failure(tmp_path):
    done = run_doctor(tmp_path, str(tmp_path))
    assert "[OK] 保存の失敗の記録はありません" in done.stdout.decode("utf-8")


def test_versions_match():
    manifest = json.loads(
        (PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    project = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{manifest["version"]}"' in project


@pytest.mark.skipif(not shutil.which("claude"), reason="claude CLI がない")
def test_manifest_is_valid():
    for target in (REPO, PLUGIN):
        done = subprocess.run(
            [shutil.which("claude"), "plugin", "validate", str(target), "--strict"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
        assert done.returncode == 0, done.stdout.decode("utf-8", "replace")
