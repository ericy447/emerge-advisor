#!/bin/sh
# Install emerge-advisor under PREFIX.
set -eu

PREFIX="${PREFIX:-/usr/local}"
DESTDIR="${DESTDIR:-}"
LIB="${PREFIX}/lib/emerge-advisor"
BIN="${DESTDIR}${PREFIX}/bin"

if [ "${1:-}" = "uninstall" ]; then
    rm -rf "$DESTDIR$LIB" "$BIN/emerge-advisor" "$BIN/emadv"
    printf 'Removed %s\n' "$BIN/emerge-advisor"
    exit 0
fi

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHON="${PYTHON:-/usr/bin/python3}"

PYTHON=$(command -v "$PYTHON") || {
    echo "install.sh: python3 not found (Python >= 3.9 required)" >&2
    exit 1
}
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' || {
    echo "install.sh: Python >= 3.9 required" >&2
    exit 1
}

install -d "$DESTDIR$LIB" "$BIN"
install -m 0644 "$HERE/core.py" "$HERE/router.py" "$DESTDIR$LIB/"

cat > "$BIN/emerge-advisor" <<EOF
#!/bin/sh
exec "$PYTHON" -B "$LIB/router.py" "\$@"
EOF
chmod 0755 "$BIN/emerge-advisor"
ln -sf emerge-advisor "$BIN/emadv"
printf 'Installed %s (short: %s)\n' "$BIN/emerge-advisor" "$BIN/emadv"
