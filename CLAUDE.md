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
- 86Box from FujiNetWIFI/86Box `feat/fujinet`, `-DQT=OFF -DAUTOMATION=ON -DOPENAL=ON` (no FAudio).
  Without Qt it is an SDL window (scale/force_43 in dos/86box.cfg).
- 86Box rewrites its cfg on quit (mem_size became 512 = no start): tools/at.sh copies
  dos/86box.cfg every time. Empty CMOS = error 161 and 40 columns: tools/at_cmos.py writes it.
- Automation socket (`--automation unix:SOCK`): `wait text` advances the clock without running
  the CPU - use `until` (500 ms `step` loops) in tools/at.py. Send all commands of one run over
  ONE connection: keys sent in a separate connection were lost.
- `int86()` does not return the zero flag: INT 16h "key ready" needs `_bios_keybrd(_KEYBRD_READY)`.
- 86Box ROMs (ibmat 15NOV85 U27/U47, video/mda/mda.rom) come from 86Box/roms raw URLs and are
  never in git.
- FujiNet sets the DOS time from FujiNet-PC: in UTC.
