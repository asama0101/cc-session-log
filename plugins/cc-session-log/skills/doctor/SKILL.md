---
name: doctor
description: cc-session-log の動作環境（Python の版）とプラグインの版を点検する。
disable-model-invocation: true
allowed-tools: Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/session_log.py" doctor), Bash(py "${CLAUDE_PLUGIN_ROOT}/scripts/session_log.py" doctor), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/session_log.py" doctor)
---

# doctor: 動作環境と版を点検する

会話ログを保存できる環境かと、プラグインが最新かを表示します。何も変更しません。

次のコマンドは、Python の版とプラグインの版を読んで表示します。版の確認では、GitHub の marketplace に登録しているときだけ GitHub から `plugin.json` を読みます。

```bash
py "${CLAUDE_PLUGIN_ROOT}/scripts/session_log.py" doctor
```

hook と同じ順で試します。`py` が見つからないときは `python3`、次に `python` に置き換えます。どれもなければ、Python 3.11 以上を入れるように案内します。

出力は、そのまま表示します。
