#!/usr/bin/env bash
# One-shot: make sing-box-yg traffic exit via local Psiphon/WARP socks (sbwpph).
# Usage: sudo bash apply_global_socks_exit.sh
set -euo pipefail

CFG="${CFG:-/etc/s-box/sb.json}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${SCRIPT_DIR}/apply_global_socks_exit.py"

if [[ $EUID -ne 0 ]]; then
  echo "please run as root (sudo)" >&2
  exit 1
fi

if [[ ! -f "$CFG" ]]; then
  echo "missing $CFG" >&2
  exit 1
fi

if [[ ! -f "$PY" ]]; then
  echo "missing $PY" >&2
  exit 1
fi

TS="$(date +%Y%m%d%H%M%S)"
cp -a "$CFG" "${CFG}.bak.global-socks.${TS}"
[[ -f /etc/s-box/sb10.json ]] && cp -a /etc/s-box/sb10.json "/etc/s-box/sb10.json.bak.global-socks.${TS}" || true
[[ -f /etc/s-box/sb11.json ]] && cp -a /etc/s-box/sb11.json "/etc/s-box/sb11.json.bak.global-socks.${TS}" || true

python3 "$PY" --config "$CFG" --templates

if [[ -x /etc/s-box/sing-box ]]; then
  /etc/s-box/sing-box check -c "$CFG"
  systemctl restart sing-box 2>/dev/null || service sing-box restart 2>/dev/null || true
fi

# show quick status
if pgrep -f '[s]bwpph' >/dev/null; then
  echo "sbwpph: running"
  cat /etc/s-box/sbwpph.log 2>/dev/null || true
  PORT="$(awk '{print $3}' /etc/s-box/sbwpph.log 2>/dev/null | awk -F: '{print $NF}')"
  PORT="${PORT:-40000}"
  echo "socks exit:"
  curl -4 -sS --max-time 15 --socks5-hostname "127.0.0.1:${PORT}" https://ipinfo.io || true
  echo
else
  echo "WARN: sbwpph not running — start multi-region Psiphon via sb first" >&2
fi

echo "done. reconnect client nodes and re-check public IP."
