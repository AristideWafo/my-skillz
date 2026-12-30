#!/usr/bin/env python3
"""Find openly licensed sounds and pictures on Openverse, download them, and keep the credits. Standard library only."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = os.environ.get("OPENVERSE_API", "https://api.openverse.org/v1")
AGENT = "my-skillz-video/1.0 (+https://github.com/AristideWafo/my-skillz)"
LARGEST = 80_000_000


def fetch(url: str, limit: int = LARGEST) -> tuple:
    """Body and content type. A token, when set, is only ever sent to the API itself."""
    if not url.startswith("https://") and not url.startswith(API + "/"):
        sys.exit(f"{url}: only https addresses are downloaded.")
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    if os.environ.get("OPENVERSE_TOKEN") and url.startswith(API + "/"):
        request.add_unredirected_header("Authorization", "Bearer " + os.environ["OPENVERSE_TOKEN"])
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            body = answer.read(limit + 1)
            if len(body) > limit:
                sys.exit(f"{url} is larger than {limit // 1_000_000} MB.")
            return body, answer.headers.get_content_type()
    except urllib.error.HTTPError as error:
        if error.code == 429:
            sys.exit("Openverse limit reached (about 20 requests a minute and 200 a day without an account). Wait, or set OPENVERSE_TOKEN.")
        sys.exit(f"{url}: HTTP {error.code}")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        sys.exit(f"{url}: {getattr(error, 'reason', error)}")


def fetch_json(url: str) -> dict:
    try:
        return json.loads(fetch(url)[0])
    except ValueError:
        sys.exit(f"{url}: the answer could not be read. Try again later.")


def line_of(text) -> str:
    return " ".join(str(text or "unknown").split())


def cmd_search(args) -> None:
    query = {"q": args.query, "page_size": args.count}
    if not args.any_license:
        # Fits a monetised, edited video. Share-alike is left out: it could bind the licence of the whole video.
        query["license"] = args.license or "cc0,pdm,by"
    results = fetch_json(f"{API}/{args.kind}/?{urllib.parse.urlencode(query)}").get("results", [])
    for item in results:
        size = f"{item['duration'] / 1000:.1f}s" if item.get("duration") else f"{item.get('width')}x{item.get('height')}" if item.get("width") else ""
        print(f"{item['id']}  {item.get('license', '?'):8} {size:>10}  {item.get('title') or 'Untitled'} ({item.get('creator') or 'unknown'})")
    if not results:
        print("Nothing found. Openverse titles are mostly English and literal: try 'camera shutter' rather than 'photo effect'.")


def cmd_get(args) -> None:
    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    credits = folder / "CREDITS.md"
    known = credits.read_text(encoding="utf-8") if credits.exists() else "# Credits\n\n"
    for identifier in args.ids:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", identifier):
            sys.exit(f"{identifier!r} is not an Openverse id; copy it from search.")
        item = fetch_json(f"{API}/{args.kind}/{identifier}/")
        if not item.get("url"):
            sys.exit(f"{identifier}: no file address. Open {item.get('foreign_landing_url')} instead.")
        data, kind = fetch(item["url"])
        if kind.startswith("text/"):
            sys.exit(f"{identifier}: the source returned a page, not a file. Open {item.get('foreign_landing_url')} instead.")
        kinds = {"audio/mpeg": "mp3", "audio/ogg": "ogg", "application/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav", "audio/flac": "flac",
                 "image/jpeg": "jpg", "image/png": "png", "image/svg+xml": "svg", "image/webp": "webp"}
        suffix = kinds.get(kind) or str(item.get("filetype") or "").lower()
        if suffix not in {*kinds.values(), "aac", "m4a", "jpeg", "gif"}:
            sys.exit(f"{identifier}: {kind} is not a sound or picture this tool accepts.")
        name = re.sub(r"[^\w-]+", "-", item.get("title") or "untitled").strip("-").lower()[:50] or "untitled"
        path = folder / f"{name}-{identifier[:8]}.{suffix}"
        path.write_bytes(data)
        credit = item.get("attribution") or f"\"{item.get('title')}\" by {item.get('creator')} ({item.get('license')})"
        entry = f"- `{path.name}`: {line_of(credit)} Source: {line_of(item.get('foreign_landing_url'))}\n"
        if path.name not in known:
            known += entry
            credits.write_text(known, encoding="utf-8")
        print(path)
    print(f"Credits: {credits}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("search", help="list results that may be used and edited in a commercial video")
    p.add_argument("query")
    p.add_argument("--license", help="such as cc0, which needs no credit; default cc0, pdm and by")
    p.add_argument("--any-license", action="store_true", help="include licences that limit commercial use, editing or sharing")
    p.add_argument("--count", type=int, default=10, choices=range(1, 21), metavar="1-20")
    p.set_defaults(func=cmd_search)
    q = sub.add_parser("get", help="download results by id and record their credits")
    q.add_argument("ids", nargs="+")
    q.add_argument("-o", "--output", required=True, help="folder, such as sounds")
    q.set_defaults(func=cmd_get)
    for each in (p, q):
        each.add_argument("--kind", choices=("audio", "images"), default="audio")
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
