#!/usr/bin/env python3
"""Patch yonggekkk sing-box-yg sb.sh to auto-enable global socks exit."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HELPER_TEMPLATE = r'''
# ===== global-socks-exit patch (fork) begin =====
# Upstream starts sbwpph socks but leaves route on direct (VPS IP).
# We point route.final at socks after Psiphon/WARP-s5 succeeds and after core
# switch, and back at direct when sbwpph is stopped.
# Embedded from scripts/apply_global_socks_exit.py by scripts/patch_sb_sh.py.
global_socks_edit(){
python3 - --config /etc/s-box/sb.json --templates "$@" <<'PY'
@APPLY_SCRIPT@PY
}
ensure_global_socks_exit(){
[[ -f /etc/s-box/sb.json ]] || return 0
pgrep -f '[s]bwpph' >/dev/null 2>&1 || {
  yellow "global-socks: sbwpph 未运行，跳过（请先启用 WARP-plus/Psiphon）"
  return 0
}
if ! global_socks_edit; then
  red "global-socks: 修改配置失败，未重启"
  return 1
fi
if ! /etc/s-box/sing-box check -c /etc/s-box/sb.json >/dev/null 2>&1; then
  red "global-socks: sing-box check 失败，已撤销，未重启"
  /etc/s-box/sing-box check -c /etc/s-box/sb.json 2>&1 | head -20
  global_socks_edit --restore
  return 1
fi
if restartsb >/dev/null 2>&1; then
  green "已启用全局 Socks 落地（route.final → Psiphon/WARP socks）。换国家只需重开多地区Psiphon。"
else
  red "global-socks: 配置已修改，但 sing-box 重启失败，请查看日志"
  return 1
fi
}
# Socks is gone: without this every node would keep dialing a dead local port.
restore_direct_exit(){
[[ -f /etc/s-box/sb.json ]] || return 0
local before after
before=$(cksum < /etc/s-box/sb.json)
global_socks_edit --restore || red "global-socks: 恢复直连出口失败，请检查 /etc/s-box/sb.json"
after=$(cksum < /etc/s-box/sb.json)
if [[ "$before" != "$after" ]]; then
  restartsb >/dev/null 2>&1 && yellow "global-socks: Socks 已停止，节点出口已恢复为 VPS 直连" || red "global-socks: sing-box 重启失败，请查看日志"
fi
return 0
}
# ===== global-socks-exit patch (fork) end =====
'''

APPLY_SCRIPT = Path(__file__).resolve().parent / "apply_global_socks_exit.py"


def build_helper() -> str:
    return HELPER_TEMPLATE.replace(
        "@APPLY_SCRIPT@", APPLY_SCRIPT.read_text(encoding="utf-8")
    )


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
    text = text.replace(needle, build_helper() + "\n" + needle, 1)

    success = 'green "WARP-plus-Socks5的IP获取成功，可进行Socks5代理分流"'
    if success not in text:
        raise SystemExit("success banner not found")
    text = text.replace(success + "\nfi", success + "\nensure_global_socks_exit\nfi")

    # stopping sbwpph (menu 3, or a failed start) must give nodes direct back
    stop_tail = "rm -rf /etc/local.d/alpinews5.start\n}"
    if text.count(stop_tail) != 1:
        raise SystemExit("sbwpph unins() trailer not found")
    text = text.replace(
        stop_tail, "rm -rf /etc/local.d/alpinews5.start\nrestore_direct_exit\n}"
    )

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
