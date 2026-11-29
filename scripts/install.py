#!/usr/bin/env python3
"""Link this checkout's skills and agents into the user directories. Dry run unless --yes."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def plan(home: Path) -> list[tuple[Path, Path]]:
    links = [
        (home / parent / "skills" / skill.parent.name, skill.parent)
        for parent in (".claude", ".agents")
        for skill in sorted(ROOT.glob("skills/*/SKILL.md"))
    ]
    links.append((home / ".claude" / "agents", ROOT / "agents"))
    links.append((home / ".codex" / "agents", ROOT / "codex" / "agents"))
    return links


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="apply the changes")
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args(argv)
    failed = False
    for link, target in plan(args.home):
        if link.resolve() == target:
            continue
        # A symlinked skills directory would make us write links into whatever it points to.
        if link.parent.name == "skills" and link.parent.is_symlink():
            print(f"SKIP {link}: {link.parent} is itself a symlink; replace it with a directory first")
            failed = True
        elif link.exists() and not link.is_symlink():
            print(f"SKIP {link}: exists and is not a symlink")
            failed = True
        else:
            print(f"{'LINK' if args.yes else 'WOULD LINK'} {link} -> {target}")
            if args.yes:
                link.parent.mkdir(parents=True, exist_ok=True)
                if link.is_symlink():
                    link.unlink()
                link.symlink_to(target, target_is_directory=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
