# Development kit for the IBM PC/AT and FujiNet

> **Made with AI:** most of this project was built together with Claude, Anthropic's AI assistant:
> much of the code, the documentation and the texts. The idea, the testing and the decisions about
> what goes in are mine. If you'd rather not spend your time on AI-assisted work, that's completely
> fine - thanks for stopping by!

C programs for DOS PCs that talk to the network through a **FujiNet on the serial port**, and an
emulated **IBM AT** to run them on, on Linux or macOS.

![HELLO and NETTEST on the emulated IBM AT](docs/screenshot.png)

**Vibe coded:** this kit - the setup script, Makefile, tools, samples and docs - was generated with
[Claude Code](https://claude.com/claude-code), Anthropic's AI coding assistant, from prompts; every commit
carries a `Co-Authored-By: Claude` line. The tools it builds are other people's work (see below).

| Part | What it is |
|---|---|
| [Open Watcom v2](https://github.com/open-watcom/open-watcom-v2) | C compiler, assembler and linker for 16-bit DOS (8086 code, small model) |
| [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) (MS-DOS) | the FujiNet network calls (`network_open`, `network_read`, ...) over INT F5 |
| [fujinet-rs232](https://github.com/FujiNetWIFI/fujinet-rs232) | `FUJINET.SYS`, the DOS driver for a FujiNet on COM1 (provides INT F5) |
| [FujiNet-PC](https://github.com/FujiNetWIFI/fujinet-firmware) | the FujiNet firmware as a Linux program (RS232 build) |
| [86Box](https://github.com/FujiNetWIFI/86Box) (FujiNet's branch of [86Box](https://github.com/86Box/86Box)) | the PC emulator; its COM1 device `fujinet` talks to FujiNet-PC (BoIP, TCP 127.0.0.1:1987) |
| [FreeDOS 1.4](https://www.freedos.org/) | the DOS on the boot floppy |

The emulated machine is an **IBM AT 5170**: a 286 at 8 MHz with IBM's BIOS from 15 November 1985,
512 KB, CGA, and two 5.25" 1.2 MB floppy drives. (86Box is given 640 KB - with 512 it doesn't start - but
the CMOS says 512 KB base memory, like an AT with 512 KB on its board, so the BIOS and DOS see 512 KB.) A: is the FreeDOS boot disk with `FUJINET.SYS` in
its CONFIG.SYS, B: the program disk. It boots in about a minute of real time, like the real one.

## Setup (Debian/Ubuntu)

```sh
sudo apt install build-essential git curl unzip mtools cmake ninja-build pkg-config python3 python-is-python3 \
     libsdl3-dev libfreetype-dev libpng-dev libopenal-dev libsndfile1-dev libslirp-dev \
     libserialport-dev libevdev-dev libxkbcommon-dev
tools/setup-linux.sh
```

The script builds everything from source at pinned versions into `opt/` (sources in `src/`, logs
in `build/logs/`). Open Watcom takes the longest (about an hour). Only FreeDOS's floppy image is
downloaded. `tools/setup-linux.sh 86box` (or `watcom`, `fujinet-lib`, `fujinet-sys`, `fujinet-pc`,
`roms`, `freedos`) builds one part again.

On macOS (Apple Silicon, macOS 27, tested 2026-12-26) run `tools/setup-macos.sh` instead: it installs
the Homebrew packages itself and builds the same pinned versions. Differences: Open Watcom's host tools
are in `opt/watcom/armo64` (Intel Macs: `bino64`; the Makefile picks the folder and calls `wcc`/`wlink` by
full path, because macOS's make 3.81 ignores a changed PATH for simple commands), 86Box uses Homebrew's
openal-soft and stays in the app bundle CMake makes (`opt/86box/bin/86Box` starts it; on its first
start 86Box creates an empty `~/Library/Application Support/<its bundle id>/roms`), and FujiNet-PC's
last build step runs with its own venv on PATH (macOS has no `python`). Tested: `make`, `make shot`
with HELLO and with NETTEST against `make echo` (open, send, answer, close).

### ROMs: you must get them yourself

The emulated AT needs IBM's ROMs. They are copyrighted by IBM, so the kit neither contains nor
downloads them: you have to provide your own copies (for example read from your own IBM AT). Put
these three files into the folder `roms/` of the kit (it is in `.gitignore`, never commit it):

| File | What it is |
|---|---|
| `BIOS_5170_15NOV85_U27.BIN` | IBM 5170 BIOS, 15 Nov 1985, even bytes (U27) |
| `BIOS_5170_15NOV85_U47.BIN` | IBM 5170 BIOS, 15 Nov 1985, odd bytes (U47) |
| `mda.rom` | IBM MDA/CGA character ROM |

The names are the ones 86Box uses. Then `tools/setup-linux.sh roms` (macOS: `setup-macos.sh roms`) copies them to
`opt/86box/roms/`. Without them the setup builds everything else, and `make run`/`make shot`
stop with a message.

## Use

```sh
make                                   # the samples -> build/samples.img (HELLO.EXE, NETTEST.EXE)
make run                               # the AT in a window, samples disk in B:
make run DISK=/path/to/program.img     # another 1.2 MB program disk in B:
make shot KEYS='type hello\n; step 3000'   # without a window: last screen -> build/shot.png + shot.txt
make echo                              # a TCP echo server on 127.0.0.1:6800, for NETTEST
make ports                             # can make shot start? names what holds its ports or the AT
make mcp                               # the AT for an AI agent (see "Debugging with an AI agent")
make shot PROGRAM=/path/to/program.img # PROGRAM= = DISK=, the name all kits share
```

`PROGRAM=file` names the program for `run`, `shot` and `mcp` the same way in every kit, for scripts
and tools that drive several kits; here it is the same as `DISK=` (if both are given, `DISK=` wins). Use an absolute path when the program is not in the kit folder (`make -C` changes into the kit first).

`make check` tells whether the kit is ready: every tool, ROM and system program the targets need,
as `ok`, `MISSING` (with the command that fixes it) or `optional`. It fails (make exits non-zero) when
something required is missing, so scripts and tools can test a kit before they use it.

`make versions` lists what the kit has really built on this computer, one `name: version` line
per part: the kit's own commit, every source checkout in `src/` with its tag or commit
(`(patched)` where the kit applies a patch), versions in download names, tools from the system's
packages. The setup builds pinned versions only; paste this list into a bug report.

Tags (`v1.0`, `v1.1`, ...) mark tested sets: the kit with exactly the tool versions its setup
pins, checked with `make check` and a shot. `git checkout v1.0` gives the kit as it was tested;
the tag's message lists the versions (`git show v1.0`). `main` may be newer and not tested yet.

`SHOT_MS=ms` sets how long `make shot` runs, in milliseconds, the same way in every kit (for scripts
and tools that drive several kits). Here it becomes emulated time *after* the DOS prompt and `KEYS` (a final `step`). Each kit keeps its own
starting point, and `KEYS` keep their own syntax and units.

`make run` and `make shot` start FujiNet-PC themselves when none is running (its web page is
http://127.0.0.1:8012) and stop it again at the end. If the program disk has an `AUTORUN.BAT`, the
boot disk calls it, so a program can start by itself.

KEYS are commands for `tools/at.py`, separated by `;`:

| Command | Does |
|---|---|
| `wait Nms` | runs the AT for N milliseconds of emulated time (`wait N` too: the PC counts in ms) |
| `type TEXT` | types TEXT; `\n` is Return |
| `key NAME` | one key: RETURN ENTER SPACE ESC TAB BACKSPACE UP DOWN LEFT RIGHT F1-F10, or a character |
| `joy DIR` | up, down, left, right, fire: the kit's AT has no joystick, so the cursor keys and Space |
| `step MS` | runs the AT for MS milliseconds of emulated time (as `wait`) |
| `until MS TEXT` | runs until TEXT is on the screen (at most MS ms) |
| `key down 0x148` / `key up 0x148` | a key by its scan code (set 1; E0 keys + 0x100), here cursor up |

`wait`, `type`, `key` and `joy` are the key script core: they mean the same in every kit
(`wait 500ms` is half a second everywhere; a bare `wait N` keeps each kit's own unit).

## Debugging with an AI agent (MCP)

`tools/at_mcp.py` is an [MCP](https://modelcontextprotocol.io) server (stdio, Python standard library
only) that lets an AI agent such as Claude Code drive the running AT and debug a program in it. It
talks to 86Box's automation socket (keys, screen, memory, registers, emulated time) and to 86Box's GDB
stub (hardware breakpoints, single steps). Both are on this computer only: the socket is
owner-only, and the kit patches the GDB stub to listen on 127.0.0.1 (port 12345) instead of every
network interface, and to start the CPU running (`tools/patches/86box-gdbstub-kit.patch`).

```sh
make mcp                               # the AT in a window; MCP_HIDDEN=1: no window
make echo                              # in another terminal, for NETTEST
```

The kit's `.mcp.json` registers the server as `pc-at` for Claude Code started in this folder (it
asks once whether to use it). The AT has to be running (`make mcp`) before the agent uses the
tools. While it runs, `make run` and `make shot` cannot open their own GDB stub (same port).

| Tools | |
|---|---|
| `screen_text`, `screenshot`, `type_text`, `press_key`, `run_ms`, `wait_for_text` | the AT as a user sees it |
| `registers`, `read_memory`, `write_memory` | addresses as `segment:offset` (hex), `0x` linear, or a C name |
| `set_register` | a 16-bit register or a flag (`C` `Z` `S` `I` `D` `O`), while stopped; `pc` = a linear address or a C name in the code segment of now |
| `chips` | the CGA's 6845, timer and speaker, interrupt masks, COM1 and the BIOS's variables of the picture, with their meaning, as JSON. Only ports whose reading changes nothing are read; a running AT stops for less than a tenth of a second. Not to be had: the CGA's mode and colour ports (there is the BIOS's copy) and the timers' start values |
| `disassemble` | 8086/286 code in real mode (`tools/x86dis.py`, the kit's own, compared with GNU objdump): linear address, bytes, instruction, the map's names at jumps and calls. A stop at a watch says which instruction it was |
| `breakpoint`, `wait_for_stop`, `continue`, `pause`, `step` | hardware breakpoints at linear addresses (CS*16+IP); `watch`: `write:ADDR`, `read:ADDR`, `access:ADDR` stop when memory is written or read; `step` with `over`: a call or `int` as one step |
| `load_map`, `run_program`, `find_program`, `set_load_segment` | C names from Watcom's map files (`make` writes `build/samples/NAME.map`) |
| `dos_memory`, `fujinet_log`, `status`, `reset`, `quit` | DOS's memory blocks, FujiNet-PC's log, the machine |

**C names.** Watcom's map gives addresses relative to the program's load segment, which DOS only
decides when it starts the program. `run_program` types the command and runs the AT in 5 ms steps
until the program's own memory block appears among DOS's memory blocks: its load segment is its
PSP + 10h. That is before DOS reads the program from the disk, so the breakpoints are in place
before `main`.

A session that stops in fujinet-lib's `network_open` and reads its URL (tested 2026-12-09 on
Debian 13):

| Tool call | Answer |
|---|---|
| `wait_for_text` text=`B:\>` timeout_ms=180000 | DOS has booted |
| `run_program` command=`NETTEST` map_path=`build/samples/NETTEST.map` breakpoints=[`network_open`] | PSP 25F9, load segment 2609, stopped at `network_open_` (2609:012B) |
| `read_memory` addr=`286B:0022` (DS:AX) | `N:TCP://127.0.0.1:6800/`: Watcom passes the first argument in AX (then DX, BX, CX) |
| `step` count=3 | in `__STK`, Watcom's stack check |
| `continue`, `wait_for_text` text=`closed` | NETTEST ends normally; `fujinet_log` shows the TCP close |

Breakpoints stay inside 86Box when a debugger goes, and one left behind would stop the AT with no
debugger to continue it. The server removes its breakpoints and detaches when the agent ends the
session or calls `quit`, and a later session removes any left in `build/vm/mcp-breakpoints.json`.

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

**A boot floppy for a PC with a 3.5" drive** - FreeDOS, the driver, the FujiNet DOS tools and one program of yours, so
nothing has to be installed on the PC:

```sh
tools/bootfloppy.sh pc.img ../my-game/platforms/pc/build/MYGAME.EXE    # the program is optional
BPS=19200 COM=2 tools/bootfloppy.sh pc.img                             # the menu's first choice
```

It makes a 1.44 MB image; the script's first lines show how to write it to a disk. The PC then offers a menu: FujiNet at that speed (by
itself after 10 seconds), at another speed (115200, or 19200), or no FujiNet. If no FujiNet answers, the driver gives up
after about a minute. Tested in QEMU (Pentium II, 19200 baud, with FujiNet-PC's RS232 build on the serial line), on a real
PC not yet. `FRESET` is not on it: it needs NASM to build.

## A new project: `make new`

```sh
make new DIR=../my-game              # NAME=mygame for the program (default: the folder's name)
cd ../my-game/platforms/pc && make run
```

writes a small C project that builds, runs and shoots at once:

- `my-game/core/` - the program (`main.c`: says hello, counts keys until RETURN) and
  `retro_platform.h`, the calls it may use: `rp_init`, `rp_clear`, `rp_print`, `rp_text`
  (text at a fixed place), `rp_clock` (a clock, `RP_HZ` counts a second), `rp_key`, `rp_wait_key`,
  `rp_stick` and `rp_fire` (joystick: the game port, or the cursor keys and SPACE held), `rp_exit`,
  and for games `rp_colour` (six colours), `rp_shape` (own characters) and `rp_tone` (sound).
  Here: no own characters with CGA, sound: the loudspeaker.
  The rules for portable C on all the kits' compilers are in that file.
- `my-game/platforms/pc/` - this machine's layer (`platform.c`, `platform.h`) and a `Makefile` with
  `make`, `make run`, `make shot`, `make disk`, `make clean` and `make program` (prints the program's path).

**The network** is there when a C file in `core/` says `#include "rp_net.h"`: `rp_net_get(host, path, answer, size)` fetches a
text from a web server; `rp_net_open`, `rp_net_send`, `rp_net_read` and `rp_net_close` are one TCP connection for a protocol
of your own. The same calls work on all nine machines; the rules are in `core/rp_net.h`. Without that line the
program stays as small as before. Here it uses fujinet-lib, FUJINET.SYS and FujiNet-PC, all from this kit.
Plain HTTP only. The network code is GPL-3, so a program that you pass on with it has to be GPL-3 too.

`core/` is the same in every kit with `make new`. Run `make new DIR=../my-game` in another kit (e.g.
`development-kit-c64-and-fujinet`) and `platforms/c64/` joins the project around the same core; files
already in `core/` are kept (only a `retro_platform.h` from an older kit that you did not change is
brought up to date, because the new machine needs its new calls). The project's Makefiles find the kit in `my-game/devkits/` or next to
the project folder; from anywhere else: `make DEV=/path/to/this/kit`.

The program is a 1.2 MB floppy (`NAME.img`) whose `AUTORUN.BAT` starts `NAME.EXE`. Text goes through
DOS, keys through the BIOS (cursor keys and Del by their scan codes); 80 x 25 columns.

`make` also writes Open Watcom's map, `build/NAME.map`, with static variables (`OPTION statics`). The Retro
Workbench's inspector reads it; for an agent on `make mcp`: `load_map` with that file.

`build/NAME.lines` (since 2026-12-29) says which C line every address of the program belongs to: the Retro Workbench's
inspector shows the line and takes `main.c:24` as a breakpoint. `tools/clines.py` writes it at every build, from `wcc -d1` and a second link;
the program itself is the same without it.

## Disk images: `make disk`

```sh
make disk PROGRAM=/path/to/GAME.EXE                # -> /path/to/GAME.img     # IMAGE=path: somewhere else
```

The program alone on a 1.2 MB DOS disk (mtools), drive B: in the AT: `B:` then `GAME`. An `.img` as `PROGRAM` is copied. Tested: `HELLO.EXE` -> `make shot` with the image types `B:` and `HELLO`, the program runs.
The Retro Workbench runs it after every good build when the project file says `"disk": true`.

## The kit for tools: `retrokit.json`

`retrokit.json` describes this kit for scripts and tools that drive several kits the same way
(format version 0.1): the machine and its screen, the languages and network library, the setup
script and its parts, the program formats and how a program is given (`PROGRAM=`), the commands
(`make check`, `make`, `make run`, `make shot`, `make mcp`, `make stop`), what a shot writes and how
long it runs (`SHOT_MS=`), the key script commands (with the core `wait Nms`, `type`, `key`, `joy`
that every kit understands), the MCP server and the ports. In a command, `{file}`, `{ms}` and
`{keys}` stand for the values a tool fills in. Every kit of the family has one in its top folder.

## The other kits

The same kind of kit - toolchain, emulator, headless `make shot` and an MCP server for AI agents - for other machines:

| Kit | Built on |
|---|---|
| [Atari 8-bit (XL/XE) and FujiNet](https://github.com/joergr72idb/development-kit-atari-xl-and-fujinet) | cc65, fujinet-lib, FastBasic, atari800 |
| [Commodore 64 and FujiNet](https://github.com/joergr72idb/development-kit-c64-and-fujinet) | cc65, fujinet-lib, VICE with FujiNet |
| [Amstrad CPC and the M4 board](https://github.com/joergr72idb/development-kit-cpc-and-m4) | SDCC, RASM, CPCSyntaxError with M4 |
| [Apple II and FujiNet](https://github.com/joergr72idb/development-kit-apple2-and-fujinet) | cc65, fujinet-lib, FujiNet Go Apple II |
| [Atari ST and STinG](https://github.com/joergr72idb/development-kit-atari-st-and-sting) | GCC (m68k-atari-mintelf), Hatari, EmuTOS |
| [Sinclair QL (FujiNet planned)](https://github.com/joergr72idb/development-kit-ql-and-fujinet) | C68, GNU as, sQLux |
| [ZX Spectrum and the Spectranet](https://github.com/joergr72idb/development-kit-zx-spectrum-and-spectranet) | z88dk, Fuse |

## Built on the work of others

This kit is only glue: a setup script that downloads and builds other people's software at fixed
versions, plus a Makefile and settings that wire it together; the additions are the AT scripts, the
MCP server and a small patch to 86Box's GDB stub. **A warm thank you to all their maintainers and
contributors!**

- [Open Watcom v2](https://github.com/open-watcom/open-watcom-v2) - the C compiler, assembler and
  linker (Sybase Open Watcom Public License)
- [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) - the FujiNet network calls (GPL-3.0)
- [fujinet-rs232](https://github.com/FujiNetWIFI/fujinet-rs232) - `FUJINET.SYS` and the FujiNet DOS
  tools (GPL-3.0)
- [FujiNet firmware](https://github.com/FujiNetWIFI/fujinet-firmware) - built here as FujiNet-PC (GPL-3.0)
- [FujiNet's 86Box branch](https://github.com/FujiNetWIFI/86Box) with its `fujinet` serial device, and
  [86Box](https://github.com/86Box/86Box) itself (GPL-2.0) by the 86Box team, based on PCem
- [FreeDOS](https://www.freedos.org/) - the DOS on the boot floppy (GPL and other free licences)
- the [FujiNet project](https://fujinet.online) as a whole - the hardware this kit is about

The IBM AT's BIOS and character ROM are IBM's and are not part of the kit (see "ROMs" above).

**Underneath:** Debian/Ubuntu packages, [SDL](https://github.com/libsdl-org/SDL),
[CMake](https://github.com/Kitware/CMake), [Ninja](https://github.com/ninja-build/ninja) and
[mtools](https://www.gnu.org/software/mtools/).

## Build your own reference library

The manuals of the time - programmer's references, technical guides, ROM listings, the
datasheets of the chips - are the best source for registers, addresses, timings and ROM or
operating system calls: better than memory, and much better than an AI's guess. This repository
cannot ship them, because most are still under copyright. **Everyone has to build their own
library.** Many IBM PC/AT books and manuals are scanned on the Internet Archive
([archive.org](https://archive.org)); check the rights for each one before you download it.

Keep the PDFs next to the repositories, outside git, for example `../reference/<machine>/`, with a
text version of each (OCR, e.g. `ocrmypdf` and `pdftotext`) so that `grep` finds a register in
seconds. This repository's `CLAUDE.md` tells an AI agent to search that folder before it states a
hardware fact, and to name book and page; without the folder it says so instead of guessing.

## Licence

The kit's own files (scripts, samples, Makefile, MCP server): MIT, see [LICENSE](LICENSE). Each part
it builds keeps its own licence. `tools/patches/86box-gdbstub-kit.patch` changes 86Box and is under
86Box's licence (GPL-2.0). fujinet-lib is GPL-3.0: keep that in mind when you give away a program
linked with it.
