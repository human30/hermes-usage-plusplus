#!/bin/sh
# Install the daily Usage+ price refresh + coverage audit as a systemd user timer.
# Idempotent: re-running replaces only units this plugin owns.
set -eu

PLUGIN_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHON=${PYTHON:-$(command -v python3 || true)}
AT=06:15
ENABLE=1

while [ $# -gt 0 ]; do
    case "$1" in
        --python) PYTHON=${2:?--python needs a path}; shift 2 ;;
        --at) AT=${2:?--at needs HH:MM}; shift 2 ;;
        --no-enable) ENABLE=0; shift ;;
        -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

[ -n "${PYTHON}" ] && [ -x "${PYTHON}" ] || { echo "python3 not found; pass --python" >&2; exit 2; }
case "${AT}" in
    [01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;;
    *) echo "--at must be HH:MM" >&2; exit 2 ;;
esac
[ -f "${PLUGIN_DIR}/pricing_maintenance.py" ] || { echo "not a usage-plus checkout: ${PLUGIN_DIR}" >&2; exit 2; }

UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
mkdir -p "${UNIT_DIR}"
SERVICE=${UNIT_DIR}/usage-plus-prices.service
TIMER=${UNIT_DIR}/usage-plus-prices.timer
TMP_SERVICE=$(mktemp "${UNIT_DIR}/.usage-plus-prices.service.XXXXXX")
TMP_TIMER=$(mktemp "${UNIT_DIR}/.usage-plus-prices.timer.XXXXXX")
trap 'rm -f "${TMP_SERVICE}" "${TMP_TIMER}"' EXIT INT HUP TERM

# Quote paths as systemd arguments, including literal specifiers and dollars.
"${PYTHON}" - "${PLUGIN_DIR}" "${SERVICE}" "${TIMER}" "${TMP_SERVICE}" "${PYTHON}" <<'PYTHON'
from pathlib import Path
import sys

root, service, timer, output, python = map(Path, sys.argv[1:])

def quote(path):
    text = str(path)
    if not path.is_absolute() or any(ord(c) < 32 for c in text):
        raise SystemExit('expected an absolute path without control characters')
    escaped = text.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"')
    return '"' + escaped.replace('%', '%%').replace('$', '$$') + '"'

script = root / 'pricing_maintenance.py'
if service.exists():
    commands = [line for line in service.read_text().splitlines() if line.startswith('ExecStart=')]
    if len(commands) != 1 or not any(commands[0].endswith(f' {path} --all-homes --json')
                                     for path in (str(script), quote(script))):
        raise SystemExit(f'refusing to overwrite foreign unit: {service}')
if timer.exists() and 'Unit=usage-plus-prices.service' not in timer.read_text().splitlines():
    raise SystemExit(f'refusing to overwrite foreign unit: {timer}')

template = (root / 'scripts/systemd/usage-plus-prices.service').read_text()
output.write_text(template.replace('@COMMAND@', quote(python.absolute()) + ' ' + quote(script)))
PYTHON
sed -e "s#@AT@#${AT}#g" \
    "${PLUGIN_DIR}/scripts/systemd/usage-plus-prices.timer" > "${TMP_TIMER}"
chmod 0644 "${TMP_SERVICE}" "${TMP_TIMER}"
mv "${TMP_SERVICE}" "${SERVICE}"
mv "${TMP_TIMER}" "${TIMER}"
trap - EXIT INT HUP TERM

if [ "${ENABLE}" -eq 1 ]; then
    systemctl --user daemon-reload
    systemctl --user enable --now usage-plus-prices.timer
    systemctl --user list-timers usage-plus-prices.timer --no-pager
fi
