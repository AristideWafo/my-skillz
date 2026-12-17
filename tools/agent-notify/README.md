# agent-notify

macOS only, no dependencies (`python3` + `osascript`). Permission requests are summarised in French (action, permission, risk) by Haiku through your own `claude` CLI, which takes a few seconds and counts against your usage. If that call fails, the popup shows the raw command instead.

The summary is written by a model from untrusted input and can be wrong. Use `Terminal` to read the exact command when in doubt.

| Event | Result |
|---|---|
| Permission request | Popup: `Autoriser` / `Refuser` / `Terminal`. No answer in 30 s: normal prompt |
| Question or plan review | Notification only |
| Agent idle | Notification |
| Agent finished | Notification |

`Autoriser` is hidden when the request contains non-printable characters or is too long (4000 characters with a summary, 600 without).

## Support

| Tool | Notifications | Approve from popup | Setup |
|---|---|---|---|
| Claude Code | yes | yes | plugin, below |
| Gemini CLI | yes | no, its `Notification` hook cannot grant permissions | merge `adapters/gemini-settings.json` into `~/.gemini/settings.json`, fix the path |
| Codex | not tested | not tested | none yet |
| Antigravity | not tested | not tested | none yet |
| ChatGPT app | no hook system | no | none |

## Install (Claude Code)

```bash
claude plugin marketplace add AristideWafo/my-skillz
claude plugin install agent-notify@my-skillz
```

## Test

```bash
python3 -m unittest discover -s tools/agent-notify/tests
```
