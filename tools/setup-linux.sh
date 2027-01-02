#!/bin/sh
# Builds the kit into opt/ (sources in src/, logs in build/logs/). Linux (Debian/Ubuntu x86_64).
#   tools/setup-linux.sh                    build everything that is missing
#   tools/setup-linux.sh 86box freedos ...  (re)build only the named parts:
#                                           watcom fujinet-lib fujinet-sys fujinet-pc 86box roms freedos
# Everything from source except FreeDOS (its own floppy images). The IBM AT ROMs are IBM's: the
# kit does not download them - put your own copies into roms/ (see README, never in git).
set -e
# not as root (or with sudo): everything made here would belong to root, and every later run as
# your own user fails with "Permission denied". RETRO_ALLOW_ROOT=1: a container with only root.
if [ "$(id -u)" = 0 ] && [ "${RETRO_ALLOW_ROOT:-}" != 1 ]; then
    echo "Please run this as your normal user, not as root or with sudo: files made as root block" >&2
    echo "every later run. Only the sudo lines this script prints (packages) need sudo." >&2
    echo "(A container that only has root: RETRO_ALLOW_ROOT=1.)" >&2
    exit 1
fi

K="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$K/src"; OPT="$K/opt"; LOG="$K/build/logs"; DL="$SRC/dl"
JOBS="$(nproc)"

# pinned versions (as tested 2026-12-08)
OW2_REV=0055e5e46ef6b0da5c4ce1ae773f10cc97b8e533          # open-watcom/open-watcom-v2
FNLIB_REV=7a54ad38e6d5bc0a2e79481389c9bba4847bd934        # FujiNetWIFI/fujinet-lib
FNRS232_REV=590bdb92fcd4ddd35049bb000a7c4e778351e9cc      # FujiNetWIFI/fujinet-rs232 (FUJINET.SYS)
FIRMWARE_REV=47b56c5c5acbf299f02d70dbd0dd89e52f800cf5     # FujiNetWIFI/fujinet-firmware (FujiNet-PC)
BOX_REV=024fe6e22ee762ca0b212a61a7921f4b445194a9          # FujiNetWIFI/86Box, branch feat/fujinet
FREEDOS_VER=1.4

mkdir -p "$SRC" "$OPT" "$LOG" "$DL"

apt_need() {  # no sudo from here - print the apt line and stop
    missing=""
    for p in "$@"; do
        dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'ok installed' || missing="$missing $p"
    done
    [ -z "$missing" ] || { echo "missing packages:$missing"; echo "  sudo apt install$missing"; exit 1; }
}
step() { echo "==> $1 (log: build/logs/$2.log)"; }
fetch() {  # fetch <url> <file>: once, into src/dl
    [ -s "$DL/$2" ] || { curl -sfL -o "$DL/$2.part" "$1" && mv -f "$DL/$2.part" "$DL/$2"; } || true
    [ -s "$DL/$2" ] || { echo "download failed: $1"; exit 1; }
}
checkout() {  # checkout <github repo> <dir> <commit>: the repository at exactly that commit
    if [ ! -d "$SRC/$2/.git" ]; then
        git init -q "$SRC/$2"
        git -C "$SRC/$2" remote add origin "https://github.com/$1.git"
    fi
    if [ "$(git -C "$SRC/$2" rev-parse HEAD 2>/dev/null)" != "$3" ]; then
        git -C "$SRC/$2" fetch -q --depth 1 origin "$3"
        git -C "$SRC/$2" checkout -q --force "$3"
    fi
}
watcom_env() {
    export WATCOM="$OPT/watcom" INCLUDE="$OPT/watcom/h" EDPATH="$OPT/watcom/eddat"
    export PATH="$OPT/watcom/binl64:$PATH"
}

prereqs() {
    apt_need build-essential git curl unzip mtools cmake ninja-build pkg-config python3 python-is-python3 \
             libsdl3-dev libfreetype-dev libpng-dev libopenal-dev libsndfile1-dev libslirp-dev \
             libserialport-dev libevdev-dev libxkbcommon-dev python3-venv libmbedtls-dev libssl-dev libexpat1-dev
}

build_watcom() {  # Open Watcom v2: the C compiler, assembler and linker for 16-bit DOS
    step watcom watcom
    checkout open-watcom/open-watcom-v2 ow2 "$OW2_REV"
    ( cd "$SRC/ow2" && export OWROOT="$SRC/ow2" OWTOOLS=GCC OWDOCBUILD=0 OWNOWGML=1 \
        OWGUINOBUILD=1 OWDISTRBUILD=0 && . ./cmnvars.sh >/dev/null && ./build.sh rel ) \
        >"$LOG/watcom.log" 2>&1
    # only what DOS work needs: the Linux tools, headers, 16-bit libraries
    rm -rf "$OPT/watcom" && mkdir -p "$OPT/watcom"
    for d in binl64 h lib286 eddat license.txt; do cp -a "$SRC/ow2/rel/$d" "$OPT/watcom/"; done
    "$OPT/watcom/binl64/wcc" 2>&1 | head -1
}

build_fujinet_lib() {  # fujinet-lib for MS-DOS: the network calls over INT F5 (FUJINET.SYS)
    step fujinet-lib fujinet-lib
    checkout FujiNetWIFI/fujinet-lib fujinet-lib "$FNLIB_REV"
    watcom_env
    ( cd "$SRC/fujinet-lib" && make msdos ) >"$LOG/fujinet-lib.log" 2>&1
    rm -rf "$OPT/fujinet-lib" && mkdir -p "$OPT/fujinet-lib"
    cp -a "$SRC/fujinet-lib/include" "$OPT/fujinet-lib/"
    cp "$SRC/fujinet-lib/r2r/msdos/libfujinet.msdos.a" "$OPT/fujinet-lib/"
    ls "$OPT/fujinet-lib"
}

build_fujinet_sys() {  # FUJINET.SYS (the DOS driver) and the FujiNet DOS tools
    step fujinet-sys fujinet-sys
    checkout FujiNetWIFI/fujinet-rs232 fujinet-rs232 "$FNRS232_REV"
    watcom_env
    ( cd "$SRC/fujinet-rs232" && make ) >"$LOG/fujinet-sys.log" 2>&1 || true
    rm -rf "$OPT/fujinet-dos" && mkdir -p "$OPT/fujinet-dos"
    for f in sys/fujinet.sys printer/fujiprn.sys fmount/fmount.exe ncopy/ncopy.exe nget/nget.exe \
             nput/nput.exe fnshare/fnshare.exe fconfig/fconfig.com freset/freset.com; do
        [ -f "$SRC/fujinet-rs232/$f" ] && cp "$SRC/fujinet-rs232/$f" "$OPT/fujinet-dos/"
    done
    ls "$OPT/fujinet-dos/fujinet.sys"
}

build_fujinet_pc() {  # FujiNet-PC, RS232 build: the FujiNet in the emulator, BoIP on 127.0.0.1:1987
    step fujinet-pc fujinet-pc
    checkout FujiNetWIFI/fujinet-firmware fujinet-firmware "$FIRMWARE_REV"
    git -C "$SRC/fujinet-firmware" submodule update -q --init --recursive
    # build.sh would also run the unit tests; one of them fails with GCC 15 (-Werror) - build the
    # program and its dist folder directly
    ( cd "$SRC/fujinet-firmware" && ./build.sh -c -y -p RS232 -V "$K/build/venv-fujinet" ) \
        >"$LOG/fujinet-pc.log" 2>&1 || true
    ( cd "$SRC/fujinet-firmware/build" && cmake --build . --target fujinet -j"$JOBS" \
        && cmake --build . --target dist ) >>"$LOG/fujinet-pc.log" 2>&1
    rm -rf "$OPT/fujinet-pc" && cp -R "$SRC/fujinet-firmware/build/dist" "$OPT/fujinet-pc"
    sed -i -e '/^\[BOIP\]/,/^\[/ s/^enabled=.*/enabled=1/' \
           -e '/^\[BOIP\]/,/^\[/ s/^host=.*/host=127.0.0.1/' \
           -e '/^\[BOIP\]/,/^\[/ s/^port=.*/port=1987/' "$OPT/fujinet-pc/fnconfig.ini"
    ls "$OPT/fujinet-pc/fujinet"
}

build_86box() {  # 86Box (FujiNet's version: a 'fujinet' serial device), no Qt, automation socket,
                 # GDB stub for make mcp (patched: 127.0.0.1 only, starts running, port 12345)
    step 86box 86box
    checkout FujiNetWIFI/86Box 86box "$BOX_REV"
    git -C "$SRC/86box" checkout -q -- src/gdbstub.c
    git -C "$SRC/86box" apply "$K/tools/patches/86box-gdbstub-kit.patch"
    rm -rf "$K/build/86box"
    ( cmake -S "$SRC/86box" -B "$K/build/86box" -G Ninja -DCMAKE_BUILD_TYPE=Release -DRELEASE=ON \
        -DQT=OFF -DOPENAL=ON -DRTMIDI=OFF -DFLUIDSYNTH=OFF -DMUNT=OFF -DSOUNDCANVAS=OFF \
        -DDISCORD=OFF -DAUTOMATION=ON -DGDBSTUB=ON && ninja -C "$K/build/86box" -j"$JOBS" ) >"$LOG/86box.log" 2>&1
    mkdir -p "$OPT/86box/bin"
    cp "$K/build/86box/src/86Box" "$OPT/86box/bin/"
    ls "$OPT/86box/bin/86Box"
}

ROMS="BIOS_5170_15NOV85_U27.BIN BIOS_5170_15NOV85_U47.BIN mda.rom"
build_roms() {  # the IBM AT's BIOS (15 Nov 1985, 8 MHz) and the IBM character ROM for CGA: IBM's
                # copyright, so not downloaded here - copied from roms/, where you put your own copies
    step roms roms
    missing=""
    for f in $ROMS; do [ -s "$K/roms/$f" ] || missing="$missing $f"; done
    if [ -n "$missing" ]; then
        echo "    IBM AT ROMs missing in roms/:$missing"
        echo "    They are IBM's and not part of the kit: get them yourself (see README, 'ROMs')."
        ROMS_MISSING=1; return 0
    fi
    mkdir -p "$OPT/86box/roms/machines/ibmat" "$OPT/86box/roms/video/mda"
    cp "$K/roms/BIOS_5170_15NOV85_U27.BIN" "$K/roms/BIOS_5170_15NOV85_U47.BIN" "$OPT/86box/roms/machines/ibmat/"
    cp "$K/roms/mda.rom" "$OPT/86box/roms/video/mda/"
    ls "$OPT/86box/roms/machines/ibmat"
}

build_freedos() {  # FreeDOS's 1.2 MB boot floppy (kernel, COMMAND.COM, tools)
    step freedos freedos
    f=FD14-FloppyEdition.zip
    fetch "https://www.ibiblio.org/pub/micro/pc-stuff/freedos/files/distributions/$FREEDOS_VER/$f" "$f"
    rm -rf "$SRC/freedos" && mkdir -p "$SRC/freedos" "$OPT/freedos"
    unzip -q -o "$DL/$f" -d "$SRC/freedos" >"$LOG/freedos.log" 2>&1
    cp "$SRC/freedos/120m/x86BOOT.img" "$OPT/freedos/boot120.img"
    ls "$OPT/freedos/boot120.img"
}

need() {  # need <part> <file that shows it is built>
    case " $PARTS " in *" $1 "*) return 0 ;; esac
    [ -z "$PARTS" ] && [ ! -e "$2" ]
}

PARTS="$*"
prereqs
need watcom      "$OPT/watcom/binl64/wcc"          && build_watcom
need fujinet-lib "$OPT/fujinet-lib/libfujinet.msdos.a" && build_fujinet_lib
need fujinet-sys "$OPT/fujinet-dos/fujinet.sys"    && build_fujinet_sys
need fujinet-pc  "$OPT/fujinet-pc/fujinet"         && build_fujinet_pc
need 86box       "$OPT/86box/bin/86Box"            && build_86box
need roms        "$OPT/86box/roms/machines/ibmat/BIOS_5170_15NOV85_U27.BIN" && build_roms
need freedos     "$OPT/freedos/boot120.img"        && build_freedos
if [ -n "${ROMS_MISSING:-}" ]; then
    echo "kit built, but without the IBM AT ROMs: put them into roms/, then tools/setup-linux.sh roms"
else
    echo "kit ready: make && make run"
fi
