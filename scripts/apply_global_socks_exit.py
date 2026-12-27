#!/usr/bin/env python3
"""Force sing-box-yg node traffic to exit via local WARP/Psiphon socks.

Why: yonggekkk/sing-box-yg starts sbwpph (optional --country XX) on 127.0.0.1:40000
but its catch-all rule sends everything to direct, so the exit IP stays the VPS.

This points route.final and the catch-all rule at socks-IPv4-out (1.10 template)
or socks-out (1.11+). --restore points them back at direct.

The edit is done on the text, never by re-serializing the JSON: sb.sh changes
ports, certs, WARP keys and split-routing domains with `sed -i "<line>s/..."`
and reads route.rules[1..6] by index, so line and rule positions must not move.

Note: patch_sb_sh.py embeds this file in sb.sh; re-run it after editing.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

SOCKS_TAGS = ("socks-IPv4-out", "socks-out")
# Line of the wireguard "reserved" key that sb.sh relies on (1.10 / 1.11+).
RESERVED_LINES = (165, 142)


class ConfigError(Exception):
    pass


def pick_socks_tag(cfg: dict[str, Any]) -> str | None:
    tags = [o.get("tag") for o in (cfg.get("outbounds") or [])]
    for cand in SOCKS_TAGS:
        if cand in tags:
            return cand
    return None


def _is_catch_all(rule: Any, outbounds: tuple[str, ...]) -> bool:
    """True for a rule matching all tcp+udp with no other condition."""
    if not isinstance(rule, dict) or rule.get("outbound") not in outbounds:
        return False
    if set(rule) - {"outbound", "network", "action"}:
        return False
    net = rule.get("network")
    parts = net.split(",") if isinstance(net, str) else net
    return isinstance(parts, list) and sorted(parts) == ["tcp", "udp"]


def _route_span(text: str, route: dict[str, Any]) -> tuple[int, int]:
    for m in re.finditer(r'"route"\s*:\s*(?=\{)', text):
        value, end = json.JSONDecoder().raw_decode(text, m.end())
        if value == route:
            return m.end(), end
    raise ConfigError("route object not found")


def fix_text(text: str, restore: bool = False) -> tuple[str, str]:
    """Return (new text, resulting final tag) with the line layout unchanged."""
    cfg = json.loads(text)
    route = cfg.get("route")
    if not isinstance(route, dict):
        raise ConfigError("no route object in config")
    if restore:
        old_tags, tag = SOCKS_TAGS, "direct"
        if tag not in [o.get("tag") for o in (cfg.get("outbounds") or [])]:
            raise ConfigError("no direct outbound in config")
        set_final = route.get("final") in SOCKS_TAGS
    else:
        old_tags, tag = ("direct",), pick_socks_tag(cfg)
        if not tag:
            raise ConfigError("no socks-out / socks-IPv4-out outbound in config")
        set_final = route.get("final") != tag

    expected = copy.deepcopy(cfg)
    for rule in expected["route"].get("rules") or []:
        if _is_catch_all(rule, old_tags):
            rule["outbound"] = tag
    if set_final:
        expected["route"]["final"] = tag

    def retarget(m: re.Match[str]) -> str:
        try:
            rule = json.loads(m.group(0))
        except ValueError:
            return m.group(0)
        if not _is_catch_all(rule, old_tags):
            return m.group(0)
        return re.sub(r'("outbound"\s*:\s*)"[^"]*"', rf'\g<1>"{tag}"', m.group(0))

    start, end = _route_span(text, route)
    body = re.sub(r"\{[^{}]*\}", retarget, text[start + 1 : end - 1])
    if set_final:
        if "final" in route:
            body = re.sub(r'("final"\s*:\s*)"[^"]*"', rf'\g<1>"{tag}"', body, count=1)
        else:
            body = f'"final": "{tag}"' + ("," if route else "") + body
    new_text = text[: start + 1] + body + text[end - 1 :]

    if json.loads(new_text) != expected:
        raise ConfigError("unsupported route layout; file left unchanged")
    return new_text, expected["route"].get("final", "(unset)")


def layout_ok(text: str) -> bool:
    lines = text.splitlines()
    return any(len(lines) >= n and '"reserved"' in lines[n - 1] for n in RESERVED_LINES)


def fix_file(path: Path, dry_run: bool = False, restore: bool = False) -> str:
    text = path.read_text(encoding="utf-8")
    new_text, final = fix_text(text, restore=restore)
    if not dry_run and new_text != text:
        path.write_text(new_text, encoding="utf-8")
    if not layout_ok(text):
        print(
            f"WARN: {path}: line layout differs from the sb.sh template (an older "
            "version of this fix reformatted it?); sb menu edits of ports, certs, "
            "WARP or split routing may be ignored or corrupt the file. Restore a "
            "backup made before that, or reinstall via sb.",
            file=sys.stderr,
        )
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description="Route sing-box-yg traffic via local socks")
    ap.add_argument(
        "--config",
        default="/etc/s-box/sb.json",
        help="active sing-box config (default: /etc/s-box/sb.json)",
    )
    ap.add_argument(
        "--also",
        action="append",
        default=[],
        help="extra template configs to keep in sync (repeatable)",
    )
    ap.add_argument(
        "--templates",
        action="store_true",
        help="also patch sb10.json and sb11.json next to --config if present",
    )
    ap.add_argument(
        "--restore",
        action="store_true",
        help="undo: send traffic back to direct (use when socks is stopped)",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    main_cfg = Path(args.config).expanduser()
    if not main_cfg.is_file():
        print(f"ERROR: missing {main_cfg}", file=sys.stderr)
        return 1
    paths = [main_cfg]
    if args.templates:
        paths.extend([main_cfg.parent / "sb10.json", main_cfg.parent / "sb11.json"])
    paths.extend(Path(extra).expanduser() for extra in args.also)

    failed = False
    seen: set[Path] = set()
    for path in paths:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            final = fix_file(path, dry_run=args.dry_run, restore=args.restore)
        except (ConfigError, ValueError, OSError) as exc:
            print(f"ERROR: {path}: {exc}", file=sys.stderr)
            failed = True
            continue
        print(f"{'[dry-run] ' if args.dry_run else ''}{path}: final -> {final}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
