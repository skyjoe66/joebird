#!/usr/bin/env bash
# Writes site.env - this board's location, Wi-Fi and address - into the system:
# BirdNET-Go's latitude/longitude, the frame's and the bot's detector address,
# and the Wi-Fi connection. Idempotent; re-run after every edit of site.env.
#
#   ./apply-site.sh              apply everything
#   ./apply-site.sh --no-network apply all but the Wi-Fi settings
#   ./apply-site.sh --check      validate site.env and say what would change
#
# The network goes last: changing the address of the connection you are logged
# in over ends the session, and by then everything else is done. Ethernet is
# never touched, so a board on a cable stays reachable throughout.
set -euo pipefail
export PATH="$HOME/.local/bin:/usr/sbin:/sbin:$PATH"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SITE="$REPO_ROOT/site.env"
CONFIG="$REPO_ROOT/detector/config/config.yaml"
FRAME_SETTINGS="$REPO_ROOT/detector/data/settings.json"
BOT_ENV="$REPO_ROOT/birdart/state/joebird.env"
NM_PROFILE="joebird-wifi"
NETPLAN_FILE="/etc/netplan/60-joebird-wifi.yaml"

DO_NETWORK=1
CHECK=0
for arg in "$@"; do
  case "$arg" in
    --no-network) DO_NETWORK=0 ;;
    --check) CHECK=1 ;;
    *) echo "unknown argument: $arg (accepts --no-network, --check)" >&2; exit 1 ;;
  esac
done

die() { echo "site.env: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

LATITUDE="" LONGITUDE="" WIFI_SSID="" WIFI_PASSWORD="" STATIC_IP="" GATEWAY="" DNS="" STATION_URL=""

# Parsed, not sourced: a Wi-Fi password may hold anything the shell would act on.
load_site() {
  [[ -f "$SITE" ]] || die "not found - cp site.env.example site.env and fill it in"
  local line key value
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    [[ "$line" == *=* ]] || die "not KEY=value: $line"
    key="${line%%=*}"; value="${line#*=}"
    key="${key//[[:space:]]/}"
    # One layer of matching quotes is tolerated, for anyone who writes it like shell.
    if [[ ${#value} -ge 2 && ( "$value" == \"*\" || "$value" == \'*\' ) ]]; then
      value="${value:1:${#value}-2}"
    fi
    case "$key" in
      LATITUDE|LONGITUDE|WIFI_SSID|WIFI_PASSWORD|STATIC_IP|GATEWAY|DNS|STATION_URL)
        printf -v "$key" '%s' "$value" ;;
      *) die "unknown setting: $key" ;;
    esac
  done < "$SITE"
}

is_ipv4() {
  local IFS=. o; local -a parts
  [[ "$1" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || return 1
  read -ra parts <<< "$1"
  for o in "${parts[@]}"; do ((10#$o <= 255)) || return 1; done
}

in_range() {  # $1 = value, $2 = limit; a decimal number within +-limit
  [[ "$1" =~ ^-?[0-9]+(\.[0-9]+)?$ ]] || return 1
  awk -v v="$1" -v l="$2" 'BEGIN { exit !(v >= -l && v <= l) }'
}

validate() {
  if [[ -n "$LATITUDE$LONGITUDE" ]]; then
    in_range "$LATITUDE" 90 || die "LATITUDE must be a number from -90 to 90, got '$LATITUDE'"
    in_range "$LONGITUDE" 180 || die "LONGITUDE must be a number from -180 to 180, got '$LONGITUDE'"
  fi
  if [[ -n "$WIFI_SSID" ]]; then
    ((${#WIFI_PASSWORD} >= 8 && ${#WIFI_PASSWORD} <= 63)) \
      || die "WIFI_PASSWORD must be 8 to 63 characters"
    if [[ -n "$STATIC_IP" ]]; then
      [[ "$STATIC_IP" == */* ]] || die "STATIC_IP needs its prefix length, e.g. $STATIC_IP/24"
      is_ipv4 "${STATIC_IP%/*}" || die "STATIC_IP is not an address: $STATIC_IP"
      local prefix="${STATIC_IP#*/}"
      if [[ ! "$prefix" =~ ^[0-9]+$ ]] || ((prefix < 8 || prefix > 30)); then
        die "STATIC_IP prefix length must be 8 to 30: $STATIC_IP"
      fi
      is_ipv4 "$GATEWAY" || die "GATEWAY is required with STATIC_IP, got '$GATEWAY'"
      is_ipv4 "$DNS" || die "DNS is required with STATIC_IP, got '$DNS'"
    fi
  fi
  if [[ -n "$STATION_URL" ]]; then
    [[ "$STATION_URL" =~ ^https?://[^/[:space:]]+ ]] || die "STATION_URL must start http:// or https://"
    STATION_URL="${STATION_URL%/}"
  fi
}

# BirdNET-Go rewrites its own config, so the indentation is whatever it last
# saved; only the two numbers inside the top-level birdnet: block are touched.
apply_location() {
  [[ -n "$LATITUDE" ]] || return 0
  if [[ ! -f "$CONFIG" ]]; then
    echo "==> location: no BirdNET-Go on this board, nothing to set"
    return 0
  fi
  echo "==> location: $LATITUDE, $LONGITUDE"
  [[ $CHECK == 1 ]] && return 0
  python3 - "$CONFIG" "$LATITUDE" "$LONGITUDE" <<'EOF'
import re, sys
path, lat, lon = sys.argv[1:]
lines = open(path).read().split("\n")
inside, done = False, set()
for i, line in enumerate(lines):
    if re.match(r"^\S", line):
        inside = line.startswith("birdnet:")
        continue
    if not inside:
        continue
    m = re.match(r"^(\s+)(latitude|longitude):", line)
    if m and m.group(2) not in done:
        lines[i] = f"{m.group(1)}{m.group(2)}: {lat if m.group(2) == 'latitude' else lon}"
        done.add(m.group(2))
if done != {"latitude", "longitude"}:
    sys.exit(f"{path}: no latitude/longitude under birdnet: - set them in BirdNET-Go's own settings")
open(path, "w").write("\n".join(lines))
EOF
}

set_env_line() {  # $1 = file, $2 = KEY, $3 = value; replaces the line, commented or not
  local file=$1 key=$2 value=$3 tmp
  tmp="$(mktemp)"
  awk -v k="$key" -v v="$value" '
    !done && $0 ~ "^#?[[:space:]]*" k "=" { print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }' "$file" > "$tmp"
  cat "$tmp" > "$file"   # keeps the file's owner and mode
  rm -f "$tmp"
}

# Three places name the detector: frame.env (what run.sh bakes into the unit),
# the admin page's settings.json (which wins once it exists) and the bot's env.
apply_station_url() {
  [[ -n "$STATION_URL" ]] || return 0
  if [[ $ROLE == station ]]; then
    echo "==> station address: ignored, this board is the station"
    return 0
  fi
  echo "==> station address: $STATION_URL"
  [[ $CHECK == 1 ]] && return 0
  set_env_line "$REPO_ROOT/frame.env" DETECTOR_MODE external
  set_env_line "$REPO_ROOT/frame.env" DETECTOR_URL "\"$STATION_URL\""
  if [[ -f "$FRAME_SETTINGS" ]]; then
    python3 - "$FRAME_SETTINGS" "$STATION_URL" <<'EOF'
import json, sys
path, url = sys.argv[1:]
data = json.load(open(path))
if "detector_url" in data:
    data["detector_url"] = url
    json.dump(data, open(path, "w"), indent=2)
EOF
  fi
  [[ -f "$BOT_ENV" ]] && set_env_line "$BOT_ENV" BIRDART_DETECTOR "$STATION_URL"
  return 0
}

wifi_iface() {
  local i
  for i in /sys/class/net/wl*; do
    [[ -e "$i" ]] && { basename "$i"; return 0; }
  done
  return 1
}

# Raspberry Pi OS. One profile of our own, preferred over whatever the imager
# left behind; reapply rather than reconnect when only the address changed.
apply_wifi_nm() {
  local iface=$1 ip4=(ipv4.method auto ipv4.addresses "" ipv4.gateway "" ipv4.dns "")
  [[ -n "$STATIC_IP" ]] && ip4=(ipv4.method manual ipv4.addresses "$STATIC_IP"
                                ipv4.gateway "$GATEWAY" ipv4.dns "$DNS")
  local had_ssid=""
  if nmcli -t -f connection.id con show "$NM_PROFILE" >/dev/null 2>&1; then
    had_ssid="$(nmcli -g 802-11-wireless.ssid con show "$NM_PROFILE")"
  else
    sudo nmcli con add type wifi ifname "$iface" con-name "$NM_PROFILE" ssid "$WIFI_SSID" >/dev/null
  fi
  sudo nmcli con modify "$NM_PROFILE" \
    connection.interface-name "$iface" connection.autoconnect yes connection.autoconnect-priority 10 \
    802-11-wireless.ssid "$WIFI_SSID" 802-11-wireless.powersave 2 \
    802-11-wireless-security.key-mgmt wpa-psk 802-11-wireless-security.psk "$WIFI_PASSWORD" \
    "${ip4[@]}"
  local active
  active="$(nmcli -t -f GENERAL.CONNECTION dev show "$iface" | cut -d: -f2-)"
  if [[ "$active" == "$NM_PROFILE" && "$had_ssid" == "$WIFI_SSID" ]]; then
    sudo nmcli device reapply "$iface" >/dev/null || sudo nmcli con up "$NM_PROFILE" >/dev/null
  elif ! sudo nmcli --wait 45 con up "$NM_PROFILE" >/dev/null 2>&1; then
    echo "   saved, but '$WIFI_SSID' did not connect - is it in range, and the password right?"
    echo "   The board joins it by itself once it can."
  fi
}

# Ubuntu Server. A file of our own; netplan merges it over the installer's.
apply_wifi_netplan() {
  local iface=$1 esc_ssid esc_psk tmp
  esc_ssid="${WIFI_SSID//\\/\\\\}"; esc_ssid="${esc_ssid//\"/\\\"}"
  esc_psk="${WIFI_PASSWORD//\\/\\\\}"; esc_psk="${esc_psk//\"/\\\"}"
  tmp="$(mktemp)"
  {
    echo "# Written by apply-site.sh from site.env - edit that, not this."
    echo "network:"
    echo "  version: 2"
    echo "  wifis:"
    echo "    $iface:"
    echo "      optional: true"
    if [[ -n "$STATIC_IP" ]]; then
      echo "      dhcp4: false"
      echo "      addresses: [$STATIC_IP]"
      echo "      routes:"
      echo "        - to: default"
      echo "          via: $GATEWAY"
      echo "          metric: 600"
      echo "      nameservers:"
      echo "        addresses: [$DNS]"
    else
      echo "      dhcp4: true"
      echo "      dhcp4-overrides:"
      echo "        route-metric: 600"
    fi
    echo "      access-points:"
    echo "        \"$esc_ssid\":"
    echo "          auth:"
    echo "            key-management: \"psk\""
    echo "            password: \"$esc_psk\""
  } > "$tmp"
  sudo install -m 600 -o root -g root "$tmp" "$NETPLAN_FILE"
  rm -f "$tmp"
  sudo netplan generate
  sudo netplan apply
}

apply_network() {
  if [[ $DO_NETWORK == 0 ]]; then
    echo "==> network (skipped: --no-network)"
    return 0
  fi
  if [[ -z "$WIFI_SSID" ]]; then
    echo "==> network: WIFI_SSID is empty, left alone"
    return 0
  fi
  local iface
  iface="$(wifi_iface)" || { echo "==> network: no Wi-Fi interface on this board"; return 0; }
  echo "==> network: $WIFI_SSID on $iface, ${STATIC_IP:-address from the router}"
  [[ $CHECK == 1 ]] && return 0
  if have nmcli && systemctl is-active --quiet NetworkManager; then
    apply_wifi_nm "$iface"
  elif have netplan; then
    apply_wifi_netplan "$iface"
  else
    echo "   neither NetworkManager nor netplan here - set the Wi-Fi by hand" >&2
    return 1
  fi
  echo "   done. If you were connected over Wi-Fi, reconnect at ${STATIC_IP%/*}"
}

converge() {
  [[ $CHECK == 1 ]] && return 0
  echo "==> restarting"
  "$REPO_ROOT/run.sh"
  local unit
  for unit in birdart-watcher birdart-overlay; do
    [[ -f "/etc/systemd/system/$unit.service" ]] && sudo systemctl restart "$unit"
  done
  return 0
}

ROLE=frame
if [[ -f "$REPO_ROOT/frame.env" ]]; then
  ROLE="$(sed -n 's/^ROLE=//p' "$REPO_ROOT/frame.env" | tail -1)"
  ROLE="${ROLE:-frame}"
fi

load_site
validate
[[ $CHECK == 1 ]] && echo "site.env is valid. This would set:"
apply_location
apply_station_url
converge
apply_network
[[ $CHECK == 1 ]] || echo "==> site applied"
