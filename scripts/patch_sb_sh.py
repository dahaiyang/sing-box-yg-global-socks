#!/usr/bin/env python3
"""Patch yonggekkk sing-box-yg sb.sh to auto-enable global socks exit."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HELPER = r'''
# ===== global-socks-exit patch (fork) begin =====
# Upstream starts sbwpph socks but leaves route on direct (VPS IP).
# We set route.final -> socks after Psiphon/WARP-s5 succeeds and after core switch.
ensure_global_socks_exit(){
local cfg="/etc/s-box/sb.json"
[[ -f $cfg ]] || return 0
pgrep -f '[s]bwpph' >/dev/null 2>&1 || {
  yellow "global-socks: sbwpph 未运行，跳过（请先启用 WARP-plus/Psiphon）"
  return 0
}
python3 - <<'PY'
import json
from pathlib import Path

def pick(cfg):
    tags = [o.get("tag") for o in (cfg.get("outbounds") or [])]
    for c in ("socks-IPv4-out", "socks-out"):
        if c in tags:
            return c
    return None

def yg(v):
    return v == "yg_kkk" or v == ["yg_kkk"]

def fix(path: Path):
    if not path.is_file():
        return
    cfg = json.loads(path.read_text(encoding="utf-8"))
    tag = pick(cfg)
    if not tag:
        print(f"[global-socks] skip {path}: no socks outbound")
        return
    route = cfg.setdefault("route", {})
    kept = []
    had_sniff = False
    for r in list(route.get("rules") or []):
        if not isinstance(r, dict):
            continue
        act = r.get("action")
        if act == "sniff":
            if not had_sniff:
                kept.append({"action": "sniff"})
                had_sniff = True
            continue
        if act == "resolve" and yg(r.get("domain_suffix")):
            continue
        net = r.get("network")
        if r.get("outbound") == "direct" and net in ("udp,tcp", "tcp,udp", ["tcp", "udp"], ["udp", "tcp"]):
            continue
        if r.get("outbound") in ("socks-out", "socks-IPv4-out", "socks-IPv6-out"):
            continue
        if yg(r.get("domain_suffix")):
            continue
        if r.get("outbound") == "block" or act in ("reject", "hijack-dns"):
            kept.append(r)
            continue
        kept.append(r)
    route["rules"] = kept
    route["final"] = tag
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[global-socks] {path}: final -> {tag}")

root = Path("/etc/s-box")
fix(root / "sb.json")
for name in ("sb10.json", "sb11.json"):
    fix(root / name)
PY
if [[ -x /etc/s-box/sing-box ]]; then
  if /etc/s-box/sing-box check -c /etc/s-box/sb.json >/dev/null 2>&1; then
    systemctl restart sing-box 2>/dev/null || true
    green "已启用全局 Socks 落地（route.final → Psiphon/WARP socks）。换国家只需重开多地区Psiphon。"
  else
    red "global-socks: sing-box check 失败，未重启"
    /etc/s-box/sing-box check -c /etc/s-box/sb.json 2>&1 | head -20
  fi
fi
}
# ===== global-socks-exit patch (fork) end =====
'''


def patch(text: str) -> str:
    if "ensure_global_socks_exit(){" in text and "global-socks-exit patch (fork)" in text:
        print("already patched")
        return text

    if not text.startswith("#!/bin/bash"):
        raise SystemExit("unexpected sb.sh header")

    text = text.replace(
        "#!/bin/bash\n",
        "#!/bin/bash\n# fork: sing-box-yg-global-socks — auto route.final→socks when Psiphon/WARP-s5 enabled\n",
        1,
    )

    needle = "inssbwpph(){"
    if needle not in text:
        raise SystemExit("inssbwpph not found")
    text = text.replace(needle, HELPER + "\n" + needle, 1)

    success = 'green "WARP-plus-Socks5的IP获取成功，可进行Socks5代理分流"'
    if success not in text:
        raise SystemExit("success banner not found")
    text = text.replace(success + "\nfi", success + "\nensure_global_socks_exit\nfi")

    # kernel switch success line
    old_k = None
    for line in text.splitlines():
        if "成功升级/切换 Sing-box 内核版本" in line and "sleep 3" in line:
            old_k = line
            break
    if old_k:
        if "ensure_global_socks_exit" not in old_k:
            new_k = old_k.replace(
                "&& sleep 3 && sb",
                "&& ensure_global_socks_exit; sleep 3; sb",
            )
            if new_k == old_k:
                new_k = old_k.replace("; sb", "; ensure_global_socks_exit; sb")
            text = text.replace(old_k, new_k, 1)
    else:
        print("WARN: kernel success line not patched", file=sys.stderr)

    old_menu = (
        'yellow "1：重置启用WARP-plus-Socks5本地Warp代理模式"\n'
        'yellow "2：重置启用WARP-plus-Socks5多地区Psiphon代理模式"\n'
        'yellow "3：停止WARP-plus-Socks5代理模式"\n'
        'yellow "0：返回上层"\n'
        'readp "请选择【0-3】：" menu'
    )
    new_menu = (
        'yellow "1：重置启用WARP-plus-Socks5本地Warp代理模式"\n'
        'yellow "2：重置启用WARP-plus-Socks5多地区Psiphon代理模式"\n'
        'yellow "3：停止WARP-plus-Socks5代理模式"\n'
        'yellow "4：仅启用全局落地（route.final→socks，不重装Psiphon）"\n'
        'yellow "0：返回上层"\n'
        'readp "请选择【0-4】：" menu'
    )
    if old_menu not in text:
        raise SystemExit("socks menu block not found")
    text = text.replace(old_menu, new_menu, 1)

    m = re.search(
        r'elif \[ "\$menu" = "3" \]; then\n'
        r'unins && green "已停止WARP-plus-Socks5代理功能"\n'
        r"else\n"
        r"sb\n"
        r"fi\n"
        r"\}",
        text,
    )
    if not m:
        raise SystemExit("menu3 trailer not found")
    rep = (
        'elif [ "$menu" = "3" ]; then\n'
        'unins && green "已停止WARP-plus-Socks5代理功能"\n'
        'elif [ "$menu" = "4" ]; then\n'
        "ensure_global_socks_exit\n"
        "else\n"
        "sb\n"
        "fi\n"
        "}"
    )
    text = text[: m.start()] + rep + text[m.end() :]
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args()
    src = args.input.read_text(encoding="utf-8", errors="ignore")
    out = patch(src)
    args.output.write_text(out, encoding="utf-8")
    args.output.chmod(0o755)
    print(f"wrote {args.output} ({len(out)} bytes)")
    print("ensure_global_socks_exit count:", out.count("ensure_global_socks_exit"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
