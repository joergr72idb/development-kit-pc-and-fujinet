# CLAUDE.md - Development kit for the IBM PC/AT and FujiNet

Toolchain only - real programs live in their own project folders and point to this kit
(e.g. quest-of-the-four/clients/dos).

- `tools/setup-linux.sh` builds into `opt/` (sources `src/`, downloads `src/dl/`, logs `build/logs/`).
  No sudo from the script: it prints the apt line and stops. The host has /usr etc. locked down.
- Open Watcom v2: `OWTOOLS=GCC OWDOCBUILD=0 OWNOWGML=1 OWGUINOBUILD=1 ./build.sh rel`, output
  `src/ow2/rel`; only binl64, h, lib286, eddat go to `opt/watcom`. Env: WATCOM, INCLUDE=$WATCOM/h,
  EDPATH, PATH=$WATCOM/binl64.
- `wcl` takes a `.a` library for C source: compile with `wcc`, link with
  `wlink SYSTEM dos ... LIBRARY libfujinet.msdos.a`.
- fujinet-lib `make msdos` -> `r2r/msdos/libfujinet.msdos.a`. It calls INT F5 = FUJINET.SYS.
  hello.c checks the vector with `FP_SEG < 0xA000` (the BIOS points unused vectors at its dummy).
- FujiNet-PC `build.sh` fails in a unit test with GCC 15 (-Werror): build `--target fujinet` then
  `--target dist`. fnconfig.ini [BOIP] enabled=1, 127.0.0.1:1987.
- 86Box from FujiNetWIFI/86Box `feat/fujinet`, `-DQT=OFF -DAUTOMATION=ON -DGDBSTUB=ON -DOPENAL=ON` (no FAudio).
  Without Qt it is an SDL window (scale/force_43 in dos/86box.cfg).
- 86Box rewrites its cfg on quit (mem_size became 512 = no start): tools/at.sh copies
  dos/86box.cfg every time. Empty CMOS = error 161 and 40 columns: tools/at_cmos.py writes it.
  86Box has 640 KB, the CMOS says 512 KB base memory: DOS's `mem` shows 512K (README says so).
- Under Wayland the SDL 3 window aborts in GTK (libdecor, gtkcssnode.c assertion, 2026-12-10):
  at.sh sets SDL_VIDEODRIVER=x11 when WAYLAND_DISPLAY and DISPLAY are set and it is unset.
- Automation socket (`--automation unix:SOCK`): `wait text` advances the clock without running
  the CPU - use `until` (500 ms `step` loops) in tools/at.py. Send all commands of one run over
  ONE connection: keys sent in a separate connection were lost.
- Key script core (2026-12-17, same in all 8 kits): tools/at.py `wait Nms`/`wait N` = `step N`, `key NAME`, `joy DIR`
  (cursor keys + Space). Cursor keys are E0 keys: 86Box takes them as code + 0x100 (0x148 = Up); plain 0x48 is
  keypad 8 with NumLock on (typed "8", 2026-12-17). Tested: echo with key SPACE/joy fire, joy up = FreeCOM history.
- `int86()` does not return the zero flag: INT 16h "key ready" needs `_bios_keybrd(_KEYBRD_READY)`.
- IBM AT ROMs (BIOS_5170_15NOV85_U27/U47.BIN, mda.rom) are IBM's: the kit must NOT download or
  commit them. The user puts own copies into roms/ (gitignored); setup-linux.sh roms copies them to
  opt/86box/roms/. Never add a download URL for them again.
- FujiNet sets the DOS time from FujiNet-PC: in UTC.
- **MCP (2026-12-09):** tools/at_mcp.py (stdio, stdlib only, `.mcp.json` name `pc-at`), `make mcp`
  (= at.sh mcp). 86Box has no MCP of its own. GDB stub (`-DGDBSTUB=ON`): upstream binds INADDR_ANY and
  **starts the CPU paused** until a client continues (gdbstub_init) - make run/shot hung; the kit patch
  (tools/patches/86box-gdbstub-kit.patch) binds 127.0.0.1 and starts running. Port 12345 (cfg
  gdbstub_port). Stub quirks: sends its first reply only after the client's initial `+`; a client
  connecting pauses the CPU; `c` takes effect at the next run cycle - keys typed before it are
  lost (at_mcp waits until `step 5` no longer says stopped:debugger, with real-time sleeps);
  breakpoints survive a disconnect (a stale one freezes the AT) - at_mcp clears them on exit and
  keeps build/vm/mcp-breakpoints.json; a duplicate Z1 is E22; hardware breakpoints compare
  CS base + IP (linear), no memory patching. Continuing from a breakpoint needs z1/s/Z1 first.
- DOS load segment: Watcom maps are relative to the load module; DOS gives the child an environment
  copy first, so "largest free block + 1 + 10h" was wrong by 0Ch paragraphs (a breakpoint then hit
  inside main by chance). run_program watches the MCB chain in 5 ms steps for a block owned by its own
  PSP. Watcom register convention: args in AX, DX, BX, CX (network_open: DS:AX = the URL).
- `make` writes build/samples/NAME.map (`OPTION map=`); the EXE is byte-identical with or without it.
- `build/shot.txt` = at.py `screen ascii` (2026-12-17): the BIOS text screen as plain ASCII like every kit -
  CP437 line characters as `-` `|` `+`, shades/blocks/symbols/accents as `#` (before: Unicode + control characters).
  `screen` (MCP screen_text, `until`) keeps the Unicode form. Graphics modes: 86Box's `text` fails, shot.txt stays empty.
  Tested with Quest's DOS client (CGA 40x25 text with tile characters).
- `breakpoint` watch `write:ADDR` (2026-12-29) = the form of the Atari XL and C64 kits, for the workbench's inspector: GDB's Z2/Z3/Z4 at the linear
  address; kept in `Gdb.watches` and in mcp-breakpoints.json as [type, address], removed like the breakpoints.
- `chips` + `set_register` (2026-12-30): tools/at_chips.py reads ports with the GDB stub's `monitor ib/ob PORT` (hex). Never read 3F8h, 3FAh, 3FDh, 3FEh: reading
  them takes the byte or clears a bit. The divisor: DLAB on for a moment; timers: 8254 read-back, status only. GDB's eip (register 8) is the LINEAR address
  in 86Box. TCP_NODELAY and TCP_QUICKACK are needed, else every packet takes 40 to 80 ms (chips: 4 s instead of 0.07). Test: `RWB_INSPECT=chips_pc tools/itest.sh`.
- `retrokit.json` (2026-12-17) describes the kit for tools that drive several kits (format 0.1, see README):
  keep it in step when targets, variables, ports, outputs, key commands or the MCP server change.
- `make new` (2026-12-22): `template/core/` is a copy of the Retro Workbench's `template/core/` (its `tools/sync-template.sh` writes it, its unit test checks it): change it there, not here. `template/platforms/*/` is this kit's own. Its wlink line has `OPTION statics` (2026-12-28): the map lists static variables too (`s` behind the address), for the workbench's inspector; the EXE is unchanged.
- `make new` layer, colours/own characters/sound (2026-12-28, from the example game Solder Bugs): `rp_colour`,
  `rp_shape`, `rp_tone`. Test: the workbench's `platform/test/show.c` (and `layer.c`) as core/main.c.
- `find_program` must not compare the first 16 bytes of the code: Watcom's startup changes them in the running program (fixed 2026-12-28).

## macOS (2026-12-26)

- `tools/setup-macos.sh` (Homebrew). Watcom: `OWTOOLS=CLANG`, host tools in `rel/armo64` (Intel: bino64);
  the Makefile has `WBIN` and calls `$(WCC)`/`$(WLINK)` by full path - Apple's make 3.81 execs simple
  recipe lines with the old PATH ("wcc: No such file"). The template's Makefile does the same (WBIN =
  first of binl64/armo64/bino64/binl). Projects built with the kit need the same (e.g. quest-of-the-four/clients/dos).
- 86Box: `-DCMAKE_PREFIX_PATH`/`-I` openal-soft (Apple's OpenAL.framework has OpenAL/al.h, 86Box wants AL/al.h).
  CMake builds 86Box.app and the binary must stay in it: getDefaultROMPath (unix/macOSXGlue.m) uses the bundle
  ID and throws NSInvalidArgumentException without one. opt/86box/86Box.app + bin/86Box = exec wrapper.
  It creates ~/Library/Application Support/<bundle id>/roms (empty; -R still wins).
- at.sh: `listening()` = ss on Linux, lsof on macOS (FujiNet-PC's BoIP port 1987).
- FujiNet-PC: build.sh passes on macOS (tests too); the extra `--target fujinet`/`dist` step needs the venv's
  bin on PATH (`python` in CMakeFiles/build_version). at.sh sets SDL_VIDEO_EXTERNAL_CONTEXT=1 on macOS.
- Tested on macOS 2026-12-26: make shot with HELLO and NETTEST (+ make echo). make run (window) not yet.

## Boot floppy for real PCs (2026-12-29)

- `tools/bootfloppy.sh IMAGE [EXE]` (BPS, COM): `src/freedos/144m/x86BOOT.img` without its installer + fujinet.sys + the
  fujinet-rs232 tools, built in a copy in `build/bootfloppy/` (delete `tools.ok` there after an update of the source).
  Tested in QEMU: `-cpu pentium2 -drive if=floppy -chardev serial,path=PTY`, FujiNet-PC built as RS232 on the
  other end of the pty pair; the text screen is `pmemsave 0xb8000 4000`.

- `make new` network (2026-12-29): `core/rp_net.h/.c/.mk`; `rp_net.mk` sets NETWORK when a core file includes rp_net.h and rewrites `build/network` when that changes. Test: the workbench's `platform/test/net.c` as core/main.c with `net_server.py`.
- at_mcp.py `step` over (2026-12-29): `call_length` reads the instruction's bytes (no disassembler here), then a temporary breakpoint behind it.
- `disassemble` (2026-12-31): tools/x86dis.py, compared with GNU objdump by `python3 tools/x86dis.py` (every opening of two bytes, about 15 s, no output but the count = all the same).
  86Box stops behind the instruction that hit a watch: `previous()` tries the openings that end at the pc and takes the one whose memory operand is the watched
  address; in an interrupt that came in between it looks from the return address. 86Box cannot save its state: no freeze. Test: `RWB_INSPECT=investigate_pc tools/itest.sh`.

## Reference library (local, never in git)

- Before stating registers, addresses, timings or ROM/BIOS/OS calls, search the private reference
  library first: `cd ../reference && _tools/find.sh PATTERN pc` (IBM PC AT Technical Reference with BIOS listing; FujiNet manuals: `fujinet`). Name the source with book
  and PDF page (e.g. "Programmierlexikon für den Atari ST p.90"). The text is OCR: check hex values
  and tables on the PDF page itself. If the library is missing (another computer) or has nothing,
  say so instead of guessing.
