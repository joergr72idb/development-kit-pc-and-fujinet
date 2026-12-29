#!/bin/sh
# A bootable 1.44 MB floppy for a real PC with a FujiNet on its serial port: FreeDOS, FUJINET.SYS and the
# FujiNet DOS tools, and one program of yours.
#
#   tools/bootfloppy.sh IMAGE [PROGRAM.EXE]      -> IMAGE (1474560 bytes)
#   BPS=115200 COM=1                             the first choice of the boot menu: speed and COM port
#
# Needs a kit that is set up (Open Watcom, FreeDOS, fujinet.sys) and mtools. The tools are built in a copy of
# src/fujinet-rs232 in build/. Write the image to a floppy, e.g. dd if=IMAGE of=/dev/sdX bs=512 conv=fsync
# (check the device with lsblk first: dd overwrites it).
set -e
K="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$1"; PROG="${2:-}"; BPS="${BPS:-115200}"; COM="${COM:-1}"
[ -n "$OUT" ] || { sed -n '2,11p' "$0"; exit 1; }
[ -z "$PROG" ] || [ -f "$PROG" ] || { echo "no such program: $PROG"; exit 1; }
B="$K/build/bootfloppy"; T="$B/fujinet-rs232"; mkdir -p "$B"

# the DOS tools, once
TOOLS="fmount/fmount.exe fconfig/fconfig.com ncopy/ncopy.exe nget/nget.exe nput/nput.exe fnshare/fnshare.exe
       cfgtsr/cfgtsr.exe"
if [ ! -f "$B/tools.ok" ]; then
    [ -d "$T" ] || cp -R "$K/src/fujinet-rs232" "$T"
    export WATCOM="$K/opt/watcom" INCLUDE="$K/opt/watcom/h"
    export PATH="$WATCOM/binl64:$WATCOM/binl:$WATCOM/armo64:$WATCOM/bino64:$PATH"
    make -C "$T" $TOOLS > "$B/tools.log" 2>&1 || { tail -5 "$B/tools.log"; echo "the FujiNet DOS tools: see $B/tools.log"; exit 1; }
    touch "$B/tools.ok"
fi

cat > "$B/fdconfig.sys" <<END
!FILES=30
!BUFFERS=20
!LASTDRIVE=Z
MENU
MENU   FujiNet on the serial port COM$COM
MENU
MENU   1  $BPS baud
MENU   2  other speed: $([ "$BPS" = 19200 ] && echo 115200 || echo 19200) baud
MENU   3  without FujiNet
MENU
MENUDEFAULT=1,10
1?DEVICE=A:\\FUJINET.SYS FUJI_PORT=$COM FUJI_BPS=$BPS
2?DEVICE=A:\\FUJINET.SYS FUJI_PORT=$COM FUJI_BPS=$([ "$BPS" = 19200 ] && echo 115200 || echo 19200)
123?SHELL=A:\\FREEDOS\\BIN\\COMMAND.COM A:\\FREEDOS\\BIN /E:1024 /P=A:\\AUTOEXEC.BAT
END
NAME=$(basename "${PROG%.*}" | tr a-z A-Z)
cat > "$B/autoexec.bat" <<END
@ECHO OFF
SET DOSDIR=A:\\FREEDOS
SET PATH=A:\\;A:\\FUJINET;A:\\FREEDOS\\BIN
SET DIRCMD=/OGN
ECHO.
${PROG:+ECHO   $NAME     starts the program}
ECHO   FCONFIG  shows the FujiNet's network settings
ECHO   FMOUNT   mounts disk images, NCOPY copies files over the network
ECHO.
END
sed -i.bak 's/$/\r/' "$B/fdconfig.sys" "$B/autoexec.bat"

I="$B/boot.img"
cp "$K/src/freedos/144m/x86BOOT.img" "$I"
mdel -i "$I" ::/FDAUTO.BAT ::/SETUP.BAT
mcopy -o -i "$I" "$B/fdconfig.sys" ::/FDCONFIG.SYS
mcopy -i "$I" "$B/autoexec.bat" ::/AUTOEXEC.BAT
mcopy -i "$I" "$K/opt/fujinet-dos/fujinet.sys" ::/FUJINET.SYS
mmd -i "$I" ::/FUJINET
for t in $TOOLS; do mcopy -i "$I" "$T/$t" ::/FUJINET/; done
[ -z "$PROG" ] || mcopy -i "$I" "$PROG" "::/$NAME.EXE"
cp "$I" "$OUT"
echo "boot floppy: $OUT ($(mdir -i "$I" :: | sed -n 's/^ *\(.*\) bytes free/\1/p' | tail -1) bytes free)"
