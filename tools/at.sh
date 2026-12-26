#!/bin/sh
# Starts the IBM AT (86Box: 286 at 8 MHz, IBM BIOS 1985, CGA, two 1.2 MB drives) with FujiNet-PC
# on COM1. A: is FreeDOS with FUJINET.SYS, B: the program disk.
#
#   tools/at.sh run  [DISK]           the AT in a window; ends when the window is closed
#   tools/at.sh shot [DISK] [KEYS]    headless: boot, type KEYS, last screen -> build/shot.png + .txt
#   tools/at.sh mcp  [DISK]           as run, for tools/at_mcp.py (MCP_HIDDEN=1: no window); the
#                                     GDB stub listens on 127.0.0.1:12345 (kit patch)
#
# DISK: a 1.2 MB image for B: (default build/samples.img). If it has AUTORUN.BAT, it starts by
# itself. KEYS: commands for tools/at.py, separated by ';' (e.g. 'type hello\n; step 3000').
# FujiNet-PC (opt/fujinet-pc, BoIP on 127.0.0.1:1987, web page http://127.0.0.1:8012) is started
# here if it is not running yet, and stopped again at the end.
set -e

# macOS: SDL3 (behind sdl2-compat) gives every window OpenGL by default, which SDL's offscreen
# driver cannot create - SDL_VIDEO_EXTERNAL_CONTEXT=1 turns that default off
if [ "$(uname -s)" = Darwin ]; then export SDL_VIDEO_EXTERNAL_CONTEXT=1; fi
K="$(cd "$(dirname "$0")/.." && pwd)"
OPT="$K/opt"; VM="$K/build/vm"; S="$VM/at.sock"
MODE="${1:-run}"; DISK="${2:-$K/build/samples.img}"; KEYS="${3:-}"
BPS="${BPS:-115200}"
[ -f "$DISK" ] || { echo "no disk image: $DISK (make first)"; exit 1; }
[ -s "$OPT/86box/roms/machines/ibmat/BIOS_5170_15NOV85_U27.BIN" ] || {
    echo "no IBM AT ROMs: put your own copies into roms/, then tools/setup-linux.sh roms (macOS: setup-macos.sh) (see README)"; exit 1; }
mkdir -p "$VM/nvr" "$K/build/logs"

# A: FreeDOS's boot floppy without its installer, with our CONFIG/AUTOEXEC and FUJINET.SYS
cp "$OPT/freedos/boot120.img" "$VM/boot.img"
mdel -i "$VM/boot.img" ::/FDAUTO.BAT ::/SETUP.BAT 2>/dev/null || true
sed "s/@BPS@/$BPS/" "$K/dos/fdconfig.sys" > "$VM/fdconfig.sys"
mcopy -o -i "$VM/boot.img" "$VM/fdconfig.sys" ::/FDCONFIG.SYS
mcopy -o -i "$VM/boot.img" "$K/dos/autoexec.bat" ::/AUTOEXEC.BAT
mcopy -o -i "$VM/boot.img" "$OPT/fujinet-dos/fujinet.sys" ::/FUJINET.SYS
# B: a copy, so the emulator never writes into the build's image
cp "$DISK" "$VM/disk.img"
# 86Box writes its config back when it ends: start from the kit's copy every time
cp "$K/dos/86box.cfg" "$VM/86box.cfg"
# the CMOS settings IBM's SETUP disk would make (drives, CGA, memory)
python3 "$K/tools/at_cmos.py" "$VM/nvr/ibm5170_111585.nvr"

# FujiNet-PC, unless one is already listening
FNPID=""
listening() {   # is FujiNet-PC's BoIP port open? (ss on Linux, lsof on macOS)
    if command -v ss >/dev/null; then ss -ltn | grep -q '127.0.0.1:1987 '
    else lsof -nP -iTCP@127.0.0.1:1987 -sTCP:LISTEN >/dev/null 2>&1; fi
}
if ! listening; then
    ( cd "$OPT/fujinet-pc" && exec ./fujinet -u http://127.0.0.1:8012 -c fnconfig.ini ) \
        > "$K/build/logs/fujinet-pc-run.log" 2>&1 &
    FNPID=$!
    for i in 1 2 3 4 5 6 7 8 9 10; do listening && break; sleep 0.5; done
fi
stop_fn() { [ -n "$FNPID" ] && kill "$FNPID" 2>/dev/null; true; }
trap stop_fn EXIT INT TERM

rm -f "$S"
BOX="$OPT/86box/bin/86Box -N -R $OPT/86box/roms -P $VM --automation unix:$S $VM/86box.cfg"
# Under Wayland the SDL 3 window crashes at once in GTK (libdecor: "gtkcssnode.c ... node->cache ==
# NULL", 2026-12-10, Debian 13): open it through XWayland instead. The windowless runs set their own.
if [ -n "${WAYLAND_DISPLAY:-}" ] && [ -n "${DISPLAY:-}" ] && [ -z "${SDL_VIDEODRIVER:-}" ]; then
    export SDL_VIDEODRIVER=x11
fi
case "$MODE" in
run)
    echo "IBM AT starts (FreeDOS boots in about a minute, like the real one)"
    ( cd "$VM" && $BOX ) > "$K/build/logs/86box-run.log" 2>&1
    ;;
mcp)
    echo "IBM AT starts for MCP (automation $S, GDB 127.0.0.1:12345); close it with its window or the quit tool"
    if [ -n "${MCP_HIDDEN:-}" ]; then
        ( cd "$VM" && SDL_VIDEODRIVER=offscreen SDL_AUDIODRIVER=dummy exec $BOX ) > "$K/build/logs/86box-mcp.log" 2>&1
    else
        ( cd "$VM" && $BOX ) > "$K/build/logs/86box-mcp.log" 2>&1
    fi
    ;;
shot)
    ( cd "$VM" && SDL_VIDEODRIVER=offscreen SDL_AUDIODRIVER=dummy exec $BOX ) \
        > "$K/build/logs/86box-shot.log" 2>&1 &
    for i in $(seq 40); do [ -S "$S" ] && break; sleep 0.5; done
    # one connection for everything: boot, KEYS (split at ';'), the picture, the text
    OLDIFS=$IFS; IFS=';'; set -- $KEYS; IFS=$OLDIFS
    n=$#
    set -- "$@" 'until 180000 B:\>'
    while [ $n -gt 0 ]; do                     # move the boot wait to the front
        c=$(printf '%s' "$1" | sed 's/^ *//; s/ *$//'); shift; n=$((n - 1))
        [ -n "$c" ] && set -- "$@" "$c"
    done
    set -- "$@" "screenshot $K/build/shot.png" "screen ascii"
    python3 "$K/tools/at.py" "$S" "$@" | sed -n '/^{/!p' > "$K/build/shot.txt"
    python3 "$K/tools/at.py" "$S" quit > /dev/null 2>&1 || true
    sleep 1
    echo "build/shot.png, build/shot.txt"
    ;;
*)
    echo "usage: tools/at.sh run|shot|mcp [DISK] [KEYS]"; exit 1 ;;
esac
