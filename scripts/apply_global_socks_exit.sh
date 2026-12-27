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
CFG_DIR="$(dirname "$CFG")"
FILES=("$CFG")
for f in "$CFG_DIR/sb10.json" "$CFG_DIR/sb11.json"; do
  if [[ -f "$f" && "$f" != "$CFG" ]]; then FILES+=("$f"); fi
done
for f in "${FILES[@]}"; do cp -a "$f" "$f.bak.global-socks.$TS"; done

rollback() {
  echo "$1; restoring backups, sing-box not restarted" >&2
  for f in "${FILES[@]}"; do cp -a "$f.bak.global-socks.$TS" "$f"; done
  exit 1
}

python3 "$PY" --config "$CFG" --templates || rollback "config edit failed"

if [[ -x /etc/s-box/sing-box ]]; then
  /etc/s-box/sing-box check -c "$CFG" || rollback "sing-box check failed"
  systemctl restart sing-box 2>/dev/null || service sing-box restart 2>/dev/null \
    || echo "WARN: could not restart sing-box, restart it manually" >&2
fi

# show quick status
if pgrep -f '[s]bwpph' >/dev/null; then
  echo "sbwpph: running"
  cat /etc/s-box/sbwpph.log 2>/dev/null || true
  PORT="$(awk '{print $3}' /etc/s-box/sbwpph.log 2>/dev/null | awk -F: '{print $NF}' || true)"
  PORT="${PORT:-40000}"
  echo "socks exit:"
  curl -4 -sS --max-time 15 --socks5-hostname "127.0.0.1:${PORT}" https://ipinfo.io || true
  echo
else
  echo "WARN: sbwpph not running — start multi-region Psiphon via sb first" >&2
fi

echo "done. reconnect client nodes and re-check public IP."
