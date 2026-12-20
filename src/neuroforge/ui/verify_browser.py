"""Browser check command used by transactional UI repair validation.

Exit 0 only when the real browser audit passes for every requested viewport.
"""

from __future__ import annotations

import argparse
import json
import sys

from ..testing.browser import DEFAULT_VIEWPORTS
from .browser_engine import BrowserEngineeringEngine


def _parse_viewports(raw: str | None) -> list[tuple[str, int, int]]:
    if not raw:
        return list(DEFAULT_VIEWPORTS)
    known = {name: (name, width, height) for name, width, height in DEFAULT_VIEWPORTS}
    result: list[tuple[str, int, int]] = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if token in known:
            result.append(known[token])
            continue
        if ":" in token and "x" in token:
            name, size = token.split(":", 1)
            width, height = size.lower().split("x", 1)
            result.append((name, int(width), int(height)))
            continue
        raise ValueError(f"invalid viewport token: {token}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a real browser UI audit; exit 0 only when it passes.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--viewports", default="")
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = BrowserEngineeringEngine().audit(args.url, viewports=_parse_viewports(args.viewports or None), authorized=args.authorized)
    except Exception as exc:
        print(json.dumps({"ok": False, "status": "blocked", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    payload = result.to_dict()
    payload["ok"] = result.status == "passed"
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if result.status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
