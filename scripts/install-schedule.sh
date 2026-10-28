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
    [0-2][0-9]:[0-5][0-9]) ;;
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

# Refuse to overwrite a unit that belongs to something else. The service names
# this checkout; the timer only names the service it drives.
if [ -f "${SERVICE}" ] && ! grep -qF -- "${PLUGIN_DIR}" "${SERVICE}"; then
    echo "refusing to overwrite foreign unit: ${SERVICE}" >&2
    exit 1
fi
if [ -f "${TIMER}" ] && ! grep -qF -- "Unit=usage-plus-prices.service" "${TIMER}"; then
    echo "refusing to overwrite foreign unit: ${TIMER}" >&2
    exit 1
fi

sed -e "s#@PYTHON@#${PYTHON}#g" -e "s#@PLUGIN@#${PLUGIN_DIR}#g" \
    "${PLUGIN_DIR}/scripts/systemd/usage-plus-prices.service" > "${TMP_SERVICE}"
sed -e "s#@AT@#${AT}#g" \
    "${PLUGIN_DIR}/scripts/systemd/usage-plus-prices.timer" > "${TMP_TIMER}"
chmod 0644 "${TMP_SERVICE}" "${TMP_TIMER}"
mv "${TMP_SERVICE}" "${SERVICE}"
mv "${TMP_TIMER}" "${TIMER}"
trap - EXIT INT HUP TERM

systemctl --user daemon-reload
if [ "${ENABLE}" -eq 1 ]; then
    systemctl --user enable --now usage-plus-prices.timer
else
    systemctl --user enable usage-plus-prices.timer
fi
systemctl --user list-timers usage-plus-prices.timer --no-pager
