# Development kit for the IBM PC/AT and FujiNet

C programs for DOS PCs that talk to the network through a **FujiNet on the serial port**, and an
emulated **IBM AT** to run them on, all on Linux.

![HELLO and NETTEST on the emulated IBM AT](docs/screenshot.png)

| Part | What it is |
|---|---|
| [Open Watcom v2](https://github.com/open-watcom/open-watcom-v2) | C compiler, assembler and linker for 16-bit DOS (8086 code, small model) |
| [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) (MS-DOS) | the FujiNet network calls (`network_open`, `network_read`, ...) over INT F5 |
| [fujinet-rs232](https://github.com/FujiNetWIFI/fujinet-rs232) | `FUJINET.SYS`, the DOS driver for a FujiNet on COM1 (provides INT F5) |
| [FujiNet-PC](https://github.com/FujiNetWIFI/fujinet-firmware) | the FujiNet firmware as a Linux program (RS232 build) |
| [86Box](https://github.com/FujiNetWIFI/86Box) (FujiNet's branch) | the PC emulator; its COM1 device `fujinet` talks to FujiNet-PC (BoIP, TCP 127.0.0.1:1987) |
| [FreeDOS 1.4](https://www.freedos.org/) | the DOS on the boot floppy |

The emulated machine is an **IBM AT 5170**: a 286 at 8 MHz with IBM's BIOS from 15 November 1985,
640 KB, CGA, and two 5.25" 1.2 MB floppy drives. A: is the FreeDOS boot disk with `FUJINET.SYS` in
its CONFIG.SYS, B: the program disk. It boots in about a minute of real time, like the real one.

## Setup (Debian/Ubuntu)

```sh
sudo apt install build-essential git curl unzip mtools cmake ninja-build pkg-config python3 python-is-python3 \
     libsdl3-dev libfreetype-dev libpng-dev libopenal-dev libsndfile1-dev libslirp-dev \
     libserialport-dev libevdev-dev libxkbcommon-dev
tools/setup-linux.sh
```

The script builds everything from source at pinned versions into `opt/` (sources in `src/`, logs
in `build/logs/`). Open Watcom takes the longest (about an hour). Only FreeDOS's floppy image
and three IBM ROM files (two BIOS halves and the character ROM, from the 86Box ROM collection) are
downloaded. The ROMs are not part of this repository. `tools/setup-linux.sh 86box` (or `watcom`,
`fujinet-lib`, `fujinet-sys`, `fujinet-pc`, `roms`, `freedos`) builds one part again.

## Use

```sh
make                                   # the samples -> build/samples.img (HELLO.EXE, NETTEST.EXE)
make run                               # the AT in a window, samples disk in B:
make run DISK=/path/to/program.img     # another 1.2 MB program disk in B:
make shot KEYS='type hello\n; step 3000'   # without a window: last screen -> build/shot.png + shot.txt
make echo                              # a TCP echo server on 127.0.0.1:6800, for NETTEST
```

`make run` and `make shot` start FujiNet-PC themselves when none is running (its web page is
http://127.0.0.1:8012) and stop it again at the end. If the program disk has an `AUTORUN.BAT`, the
boot disk calls it, so a program can start by itself.

KEYS are commands for `tools/at.py`, separated by `;`:

| Command | Does |
|---|---|
| `type TEXT` | types TEXT; `\n` is Return |
| `step MS` | runs the AT for MS milliseconds of emulated time |
| `until MS TEXT` | runs until TEXT is on the screen (at most MS ms) |
| `key down 0x48` / `key up 0x48` | a key by its scan code (set 1), here cursor up |

## Your own program

Compile with `wcc -0 -bt=dos -ms`, link with `wlink SYSTEM dos` and `LIBRARY
opt/fujinet-lib/libfujinet.msdos.a` (see the Makefile), and put the EXE on a 1.2 MB image:

```sh
mformat -C -f 1200 -i prog.img ::
mcopy -i prog.img PROG.EXE ::/
make run DISK=$PWD/prog.img
```

`samples/hello.c` shows how to check for the driver, `samples/nettest.c` a TCP connection.
[Quest of the Four](https://github.com/joergr72idb/quest-of-the-four)'s DOS client is built with
this kit too.

## On a real PC

Copy `FUJINET.SYS` (`opt/fujinet-dos/`) to the PC and load it in CONFIG.SYS:

```
DEVICE=C:\FUJINET.SYS FUJI_PORT=1 FUJI_BPS=115200
```

A FujiNet with the RS232 firmware goes on that serial port. An original AT has a 16450 UART
without a FIFO: if bytes get lost at 115200, try a lower `FUJI_BPS` (and the same speed in the
FujiNet's settings).

## Licence

The kit's own files (scripts, samples, Makefile): MIT, see [LICENSE](LICENSE). Each part it
builds keeps its own licence.
