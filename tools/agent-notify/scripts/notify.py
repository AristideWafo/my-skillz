#!/usr/bin/env python3
"""Hook handler: macOS notifications, plus an Allow/Deny popup on PermissionRequest.

Any failure, timeout or doubt prints nothing, so the agent shows its normal prompt.
"""

import json
import os
import subprocess
import sys

MAX_DETAIL = 600
GIVE_UP_SECONDS = 30
# These need a real answer or a plan review, which two buttons cannot give.
NOTIFY_ONLY_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
DONE_EVENTS = {"Stop", "AfterAgent"}


def osascript(script, *args):
    # Untrusted text goes through argv, never into the AppleScript source.
    result = subprocess.run(
        ["osascript", "-e", script, "--", *args], capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def notify(title, message, sound):
    osascript(
        "on run a\n"
        "display notification (item 2 of a) with title (item 1 of a) sound name (item 3 of a)\n"
        "end run",
        title, message[:250], sound,
    )


def ask(title, text, can_allow):
    buttons = '{"Terminal", "Refuser", "Autoriser"}' if can_allow else '{"Terminal", "Refuser"}'
    return osascript(
        "on run a\n"
        "set r to display dialog (item 2 of a) with title (item 1 of a) "
        f'buttons {buttons} default button "Refuser" with icon caution '
        f"giving up after {GIVE_UP_SECONDS}\n"
        'if gave up of r then return ""\n'
        "return button returned of r\n"
        "end run",
        title, text,
    )


def handle(event):
    cwd = event.get("cwd") or os.getcwd()
    project = os.path.basename(cwd) or cwd
    name = event.get("hook_event_name")

    if name in DONE_EVENTS:
        notify(project, "Terminé", "Glass")
    elif name == "Notification":
        notify(project, event.get("message") or "En attente de toi", "Ping")
    elif name == "PermissionRequest":
        tool = event.get("tool_name", "?")
        if tool in NOTIFY_ONLY_TOOLS:
            notify(project, "Une question t'attend", "Ping")
            return None
        tool_input = event.get("tool_input") or {}
        # Extra fields (dangerouslyDisableSandbox...) must be visible, so they force the full JSON view.
        plain = not set(tool_input) - {"command", "description", "timeout"}
        detail = tool_input.get("command") if tool == "Bash" and plain else None
        detail = detail or json.dumps(tool_input, indent=2, ensure_ascii=False)
        # Never offer to allow something that cannot be read in full.
        can_allow = (
            len(detail) <= MAX_DETAIL
            and detail.count("\n") <= 15
            and all(c.isprintable() or c in "\n\t" for c in detail)
        )
        if not can_allow:
            detail = detail[:MAX_DETAIL] + "\n\n[non affichable en entier : valider dans le terminal]"
        choice = ask(f"{project} : {tool}", f"{cwd}\n\n{detail}", can_allow)
        if choice == "Autoriser" and can_allow:
            decision = {"behavior": "allow"}
        elif choice == "Refuser":
            decision = {"behavior": "deny", "message": "Refusé depuis agent-notify"}
        else:
            return None
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}
    return None


if __name__ == "__main__":
    try:
        output = handle(json.load(sys.stdin))
    except Exception as exc:
        print(f"agent-notify: {exc}", file=sys.stderr)
    else:
        if output:
            print(json.dumps(output))
