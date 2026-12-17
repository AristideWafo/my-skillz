# agent-notify

macOS only, no dependencies (`python3` + `osascript`).

| Event | Result |
|---|---|
| Permission request | Popup: `Autoriser` / `Refuser` / `Terminal`. No answer in 30 s: normal prompt |
| Question or plan review | Notification only |
| Agent idle | Notification |
| Agent finished | Notification |

`Autoriser` is hidden when the request is too long to display in full or contains non-printable characters.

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
