#!/usr/bin/env python3
"""Force sing-box-yg node traffic to exit via local WARP/Psiphon socks.

Why: yonggekkk/sing-box-yg starts sbwpph (optional --country XX) on 127.0.0.1:40000
but leaves route.final / catch-all on direct. Domain分流 often keeps domain_suffix
placeholder "yg_kkk" ANDed with geosite, so nothing matches and exit IP stays the VPS.

This sets route.final to socks-IPv4-out (1.10 template) or socks-out (1.11+), and
strips placeholder / direct catch-all rules. Safe to re-run after kernel switch.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def pick_socks_tag(cfg: dict[str, Any]) -> str | None:
    tags = [o.get("tag") for o in (cfg.get("outbounds") or [])]
    for cand in ("socks-IPv4-out", "socks-out"):
        if cand in tags:
            return cand
    return None


def _is_yg_placeholder(val: Any) -> bool:
    if val == "yg_kkk":
        return True
    if val == ["yg_kkk"]:
        return True
    return False


def fix_config(cfg: dict[str, Any]) -> tuple[dict[str, Any], str]:
    tag = pick_socks_tag(cfg)
    if not tag:
        raise SystemExit("no socks-out / socks-IPv4-out outbound in config")

    route = cfg.setdefault("route", {})
    rules = list(route.get("rules") or [])
    kept: list[dict[str, Any]] = []
    had_sniff = False

    for r in rules:
        if not isinstance(r, dict):
            continue
        act = r.get("action")
        if act == "sniff":
            if not had_sniff:
                kept.append({"action": "sniff"})
                had_sniff = True
            continue

        # Drop 1.11 placeholder resolve rows
        if act == "resolve" and _is_yg_placeholder(r.get("domain_suffix")):
            continue

        # Drop direct catch-all that forces VPS IP
        net = r.get("network")
        if r.get("outbound") == "direct" and net in (
            "udp,tcp",
            "tcp,udp",
            ["tcp", "udp"],
            ["udp", "tcp"],
        ):
            continue

        # Drop socks rules; final owns global exit
        if r.get("outbound") in ("socks-out", "socks-IPv4-out", "socks-IPv6-out"):
            continue

        # Drop pure placeholder diversion rows
        if _is_yg_placeholder(r.get("domain_suffix")) and _is_yg_placeholder(
            r.get("geosite")
        ):
            continue
        if _is_yg_placeholder(r.get("domain_suffix")) and r.get("geosite") in (
            None,
            [],
        ):
            continue
        # domain_suffix yg_kkk AND real geosite still never matches domains
        if _is_yg_placeholder(r.get("domain_suffix")):
            continue

        if r.get("outbound") == "block" or act in ("reject", "hijack-dns"):
            kept.append(r)
            continue

        kept.append(r)

    route["rules"] = kept
    route["final"] = tag
    return cfg, tag


def fix_file(path: Path, dry_run: bool = False) -> str:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    new_cfg, tag = fix_config(cfg)
    if not dry_run:
        path.write_text(
            json.dumps(new_cfg, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return tag


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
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
        help="also patch /etc/s-box/sb10.json and sb11.json if present",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    paths = [Path(args.config)]
    if args.templates:
        paths.extend([Path("/etc/s-box/sb10.json"), Path("/etc/s-box/sb11.json")])
    for extra in args.also:
        paths.append(Path(extra))

    seen: set[Path] = set()
    for path in paths:
        path = path.expanduser()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        tag = fix_file(path, dry_run=args.dry_run)
        print(f"{'[dry-run] ' if args.dry_run else ''}{path}: final -> {tag}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
