#!/usr/bin/env python3
"""Block a small set of catastrophic local shell commands before execution."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional


def read_payload() -> dict:
    try:
        value = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def command_from(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    for key in ("command", "cmd"):
        value = tool_input.get(key)
        if isinstance(value, str):
            return value
    return ""


def repository_root(cwd: Path) -> Optional[Path]:
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip()).resolve()


SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
SEPARATORS = ";()|&\n"
SUBSTITUTION_RE = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
BROAD_LITERALS = {
    "/", "/*", ".", "./", "./*", "..", "../*", "~", "~/", "~/*",
    "$HOME", "$HOME/", "$HOME/*", "${HOME}", "${HOME}/", "${HOME}/*", "*",
}
FIND_FILTERS = {"-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-newer", "-mtime", "-mmin", "-empty"}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


def segments(command: str) -> list[list[str]]:
    """Split a command line into simple commands, keeping quoted text as one token."""
    text = command.replace("\\\n", " ")
    try:
        lexer = shlex.shlex(text, posix=os.name != "nt", punctuation_chars=SEPARATORS)
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: fall back to a cruder, stricter split
        tokens = re.findall(r"[;()|&\n]+|[^\s;()|&]+", text)
    result: list[list[str]] = [[]]
    for token in tokens:
        if token and all(char in SEPARATORS for char in token):
            result.append([])
        else:
            result[-1].append(token)
    return [segment for segment in result if segment]


def has_flag(args: list[str], short: str, long: str) -> bool:
    return any(
        arg == long or (arg.startswith("-") and not arg.startswith("--") and short in arg)
        for arg in args
    )


def protected_target(target: str, cwd: Path) -> bool:
    if target in BROAD_LITERALS:
        return True
    expanded = Path(os.path.expandvars(os.path.expanduser(target)))
    try:
        resolved = (cwd / expanded).resolve()
    except OSError:
        return False
    return resolved in {cwd, Path.home().resolve(), repository_root(cwd)}


def dangerous_rm(args: list[str], cwd: Path) -> bool:
    options = [arg for arg in args if arg.startswith("-")]
    recursive = has_flag(options, "r", "--recursive") or has_flag(options, "R", "--recursive")
    if not (recursive and has_flag(options, "f", "--force")):
        return False
    return any(protected_target(arg, cwd) for arg in args if not arg.startswith("-"))


def git_reason(args: list[str]) -> Optional[str]:
    index = 0
    while index < len(args) and args[index].startswith("-"):
        index += 2 if args[index] in GIT_OPTIONS_WITH_VALUE else 1
    if index >= len(args):
        return None
    subcommand, rest = args[index], args[index + 1 :]
    if subcommand == "reset" and "--hard" in rest:
        return "Blocked git reset --hard because it can discard uncommitted work."
    if subcommand == "clean" and has_flag(rest, "f", "--force") and has_flag(rest, "d", "--directories"):
        return "Blocked forced git clean because it can permanently remove untracked work."
    if subcommand == "push" and (
        has_flag(rest, "f", "--force") or any(arg.startswith("+") for arg in rest)
    ):
        return "Blocked a forced git push because it can overwrite remote history; use --force-with-lease."
    return None


def segment_reason(tokens: list[str], cwd: Path) -> Optional[str]:
    # Every token is examined as a possible program so that sudo, env or xargs prefixes do not hide it.
    for index, token in enumerate(tokens):
        name, args = Path(token).name.lower(), tokens[index + 1 :]
        if name == "rm" and dangerous_rm(args, cwd):
            return "Blocked recursive forced deletion of a home, repository, working, or filesystem root."
        if name == "find" and "-delete" in args and not FIND_FILTERS.intersection(args):
            roots = []
            for arg in args:
                if arg.startswith(("-", "!")):
                    break
                roots.append(arg)
            if any(protected_target(root, cwd) for root in roots or ["."]):
                return "Blocked an unfiltered find -delete on a home, repository, working, or filesystem root."
        if name == "git" and (reason := git_reason(args)):
            return reason
        if name == "docker" and args[:2] == ["system", "prune"] and (
            has_flag(args, "a", "--all") or "--volumes" in args
        ):
            return "Blocked broad Docker system pruning because it can remove images, caches, and volumes."
        if re.fullmatch(r"mkfs(\.[a-z0-9]+)?", name) or (
            name == "diskutil" and args[:1] and args[0].lower() == "erasedisk"
        ):
            return "Blocked a filesystem formatting command."
        if name == "dd" and any(re.match(r"of=/dev/(disk|rdisk|sd|nvme|vd)", arg) for arg in args):
            return "Blocked raw writes to a block device."
        if name in SHELLS:
            for position, arg in enumerate(args[:-1]):
                if re.fullmatch(r"-[a-z]*c", arg) and (reason := reason_for(args[position + 1], cwd)):
                    return reason
        if name == "eval" and args and (reason := reason_for(" ".join(args), cwd)):
            return reason
    return None


def reason_for(command: str, cwd: Path) -> Optional[str]:
    # shortcut: a text-level guard, not a shell parser (aliases, variables and scripts pass);
    # rely on sandbox and permission controls for real isolation.
    nested = [first or second for first, second in SUBSTITUTION_RE.findall(command)]
    for part in nested:
        if reason := reason_for(part, cwd):
            return reason
    for tokens in segments(command):
        if reason := segment_reason(tokens, cwd):
            return reason
    return None


def main() -> int:
    payload = read_payload()
    command = command_from(payload)
    if not command:
        return 0
    raw_cwd = payload.get("cwd")
    cwd = Path(raw_cwd).resolve() if isinstance(raw_cwd, str) else Path.cwd().resolve()
    reason = reason_for(command, cwd)
    if reason is None:
        return 0
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason
            + " Use a narrower recoverable operation, or have the user deliberately change the hook policy.",
        }
    }
    json.dump(output, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
