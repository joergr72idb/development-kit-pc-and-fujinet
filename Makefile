# PC kit: Open Watcom C for DOS (8086, small model) + fujinet-lib for MS-DOS, an IBM AT in 86Box,
# FujiNet-PC on its COM1.
#
#   tools/setup-linux.sh                 builds the tools into opt/ (once)
#   make                                 the samples: build/samples.img (HELLO.EXE, NETTEST.EXE)
#   SHOT_MS=ms        how long make shot runs, in milliseconds (the unit every kit understands)
#   make check        is the kit ready? tools, ROMs, system programs: ok / MISSING + the fix
#   make run                             the AT in a window, samples disk in B:
#   make run DISK=/path/to/disk.img      another program disk in B: (1.2 MB image)
#   PROGRAM=/path/to/disk.img            the same as DISK=, for run, shot and mcp - the name every kit understands
#   make shot KEYS='type hello\n; step 3000'   headless, last screen -> build/shot.png + shot.txt
#   make new DIR=../my-game   a new C project from template/: my-game/core/ (the program, shared by the
#                     kits) + my-game/platforms/pc/ (this machine's layer + Makefile); NAME=name for the
#                     program (default: the folder's name). Another kit's make new adds its machine.
#   make disk PROGRAM=/path/GAME.EXE     a 1.2 MB disk image with the program (B: in the AT): IMAGE=path
#                                        (default: beside the program, .img); an .img as PROGRAM is copied
#   make echo                            a TCP echo server on 127.0.0.1:6800 for NETTEST
#   make ports                           can make shot start? fails while this kit's AT runs (make
#                                        run, make mcp) or another program holds FujiNet-PC's ports
#   make mcp                             the AT in a window for an AI agent: tools/at_mcp.py (MCP,
#                                        from .mcp.json) drives it - keys, screen, memory, breakpoints
#                                        (GDB stub on 127.0.0.1:12345). MCP_HIDDEN=1: no window

DARWIN := $(filter Darwin,$(shell uname -s))
SETUP  := tools/setup-$(if $(DARWIN),macos,linux).sh
# Open Watcom's host tools: binl64 on Linux, armo64 / bino64 on Apple Silicon / Intel Macs
WBIN   := $(if $(DARWIN),$(if $(filter arm64,$(shell uname -m)),armo64,bino64),binl64)
WATCOM := $(CURDIR)/opt/watcom
FNLIB  := $(CURDIR)/opt/fujinet-lib
export WATCOM
export INCLUDE := $(WATCOM)/h
export EDPATH := $(WATCOM)/eddat
export PATH := $(WATCOM)/$(WBIN):$(PATH)
# full paths: macOS's make 3.81 runs simple commands with the old PATH
WCC    := $(WATCOM)/$(WBIN)/wcc
WLINK  := $(WATCOM)/$(WBIN)/wlink

CFLAGS := -q -0 -bt=dos -ms -ox -s -I$(FNLIB)/include
DISK   ?= $(CURDIR)/build/samples.img
# PROGRAM=image: the disk under the name all kits share (DISK= still works and wins)
PROGRAM ?=
ifneq ($(PROGRAM),)
ifeq ($(origin DISK),file)
DISK   := $(abspath $(PROGRAM))
endif
endif
KEYS   ?=
# SHOT_MS=ms: how long make shot runs, in milliseconds - the unit all kits share; here the AT
# runs SHOT_MS of emulated time more after the DOS prompt and KEYS (a final 'step SHOT_MS')
SHOT_MS ?=
ifneq ($(SHOT_MS),)
ifneq ($(shell printf '%s' '$(SHOT_MS)' | grep -x '[0-9][0-9]*'),$(SHOT_MS))
$(error SHOT_MS=$(SHOT_MS): a number of milliseconds, e.g. SHOT_MS=5000)
endif
endif
# the keys make shot plays: KEYS, then the final step (KEYS given on the command line can't be changed here)
SHOT_KEYS = $(if $(SHOT_MS),$(if $(strip $(KEYS)),$(KEYS); )step $(SHOT_MS),$(KEYS))

.PHONY: all run shot echo mcp ports clean check disk new versions

all: build/samples.img

# one program per C file: samples/hello.c -> build/samples/HELLO.EXE
build/samples/%.obj: samples/%.c
	@mkdir -p build/samples
	$(WCC) $(CFLAGS) -fo=$@ $<

build/samples/HELLO.EXE: build/samples/hello.obj
build/samples/NETTEST.EXE: build/samples/nettest.obj
build/samples/HELLO.EXE build/samples/NETTEST.EXE:
	$(WLINK) OPTION quiet OPTION map=$(@:.EXE=.map) SYSTEM dos NAME $@ FILE $< LIBRARY $(FNLIB)/libfujinet.msdos.a

build/samples.img: build/samples/HELLO.EXE build/samples/NETTEST.EXE
	rm -f $@
	mformat -C -f 1200 -v SAMPLES -i $@ ::
	mcopy -i $@ $^ ::/

run: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	tools/at.sh run $(DISK)

shot: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	tools/at.sh shot $(DISK) '$(SHOT_KEYS)'

# the map (build/samples/NAME.map) gives the MCP server the C names; it does not change the EXE
MCP_HIDDEN ?=
# make ports: make shot starts a second AT next to one that runs (make run, make mcp) without an
# error, but both then share FujiNet-PC's one BoIP connection and the automation socket
# build/vm/at.sock: refused. FujiNet-PC's ports may be held by this kit's own FujiNet-PC (at.sh
# uses a running one again), not by another program.
ports:
	@python3 -I tools/portcheck.py --own '^$(CURDIR)/opt/fujinet-pc ' \
	  --refuse '^$(CURDIR)/opt/86box/bin/86Box ' 'this kit'"'"'s AT (make run or make mcp: close it first)' \
	  'tcp:1987:BoIP, the AT'"'"'s COM1 <-> FujiNet-PC' 'tcp:8012:FujiNet-PC web page'

mcp: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	MCP_HIDDEN=$(MCP_HIDDEN) tools/at.sh mcp $(DISK)

echo:
	python3 tools/echo.py 6800

# make check: is the kit ready? Every tool, ROM and system program the targets need: ok, MISSING
# (with the command that fixes it) or optional; it fails (make exits non-zero) when something required is missing
# make versions: what this kit has built on this computer, one "name: version" line per part
# (git checkouts in src/, versions in download names, tools from apt/brew) - for bug reports
versions:
	@tools/versions.sh 'FreeDOS=grep -m1 ^FREEDOS_VER= $(SETUP)'

check:
	@ok=1; \
	need() { if [ -n "$$1" ] && [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'MISSING   %s - %s\n' "$$2" "$$3"; ok=0; fi; }; \
	cmd()  { if command -v "$$1" >/dev/null 2>&1; then printf 'ok        %s\n' "$$1"; else printf 'MISSING   %s - %s\n' "$$1" "$$2"; ok=0; fi; }; \
	may()  { if [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'optional  %s - %s\n' "$$2" "$$3"; fi; }; \
	need '$(WATCOM)/$(WBIN)/wcc' 'Open Watcom wcc' '$(SETUP) watcom'; \
	need '$(WATCOM)/$(WBIN)/wlink' 'Open Watcom wlink' '$(SETUP) watcom'; \
	need '$(FNLIB)/libfujinet.msdos.a' 'fujinet-lib' '$(SETUP) fujinet-lib'; \
	need '$(CURDIR)/opt/fujinet-dos/fujinet.sys' 'FUJINET.SYS' '$(SETUP) fujinet-sys'; \
	need '$(CURDIR)/opt/fujinet-pc/fujinet' 'FujiNet-PC' '$(SETUP) fujinet-pc'; \
	need '$(CURDIR)/opt/86box/bin/86Box' '86Box' '$(SETUP) 86box'; \
	need '$(CURDIR)/opt/86box/roms/machines/ibmat/BIOS_5170_15NOV85_U27.BIN' 'IBM AT BIOS U27' 'put your own copy into roms/, then $(SETUP) roms'; \
	need '$(CURDIR)/opt/86box/roms/machines/ibmat/BIOS_5170_15NOV85_U47.BIN' 'IBM AT BIOS U47' 'put your own copy into roms/, then $(SETUP) roms'; \
	need '$(CURDIR)/opt/86box/roms/video/mda/mda.rom' 'MDA character ROM' 'put your own copy into roms/, then $(SETUP) roms'; \
	need '$(CURDIR)/opt/freedos/boot120.img' 'FreeDOS boot disk' '$(SETUP) freedos'; \
	cmd 'mformat' '$(if $(DARWIN),brew,sudo apt) install mtools'; \
	cmd 'mcopy' '$(if $(DARWIN),brew,sudo apt) install mtools'; \
	cmd 'python3' '$(if $(DARWIN),xcode-select --install,sudo apt install python3)'; \
	if [ $$ok = 1 ]; then echo "the kit is ready"; else echo "the kit is NOT ready: see MISSING above"; exit 1; fi

clean:
	rm -rf build/samples build/samples.img build/vm build/shot.png build/shot.txt

# make new: core/ only where a file is missing (a second kit keeps the project's own program);
# DIR and NAME only from the command line (WSL sets NAME in the environment: the computer's
# name; the QL kit has a DIR of its own)
NEW_MACHINE := pc
NEW_NAME     = $(shell printf %s '$(if $(filter command line,$(origin NAME)),$(NAME),$(notdir $(abspath $(DIR))))' | tr A-Z a-z | tr -cd a-z0-9)
new:
	@[ '$(origin DIR)' = 'command line' ] || { echo 'usage: make new DIR=../my-game [NAME=mygame]'; exit 2; }
	@[ ! -e '$(DIR)/platforms/$(NEW_MACHINE)' ] || { echo '$(DIR)/platforms/$(NEW_MACHINE) exists already'; exit 1; }
	@n='$(NEW_NAME)'; n=$${n:-hello}; t='$(DIR)/platforms/$(NEW_MACHINE)'; \
	mkdir -p '$(DIR)/core' "$$t" || exit 1; \
	sh template/update-core.sh '$(DIR)/core' || exit 1; \
	for f in template/core/*; do \
	    if cmp -s "$$f" '$(DIR)/core/'$${f##*/}; then :; \
	    elif [ -e '$(DIR)/core/'$${f##*/} ]; then echo "$(DIR)/core/$${f##*/} is there already: kept"; \
	    else cp "$$f" '$(DIR)/core/' || exit 1; fi; done; \
	for f in template/platforms/$(NEW_MACHINE)/* template/platforms/$(NEW_MACHINE)/.gitignore; do \
	    sed "s/@NAME@/$$n/g" "$$f" > "$$t/$${f##*/}" || exit 1; done; \
	echo "$$t: $$n for the $(NEW_MACHINE) - next: cd $$t && make run"; \
	case '$(abspath $(DIR))' in '$(abspath ..)'/*) ;; *) \
	    echo "(the project is not next to this kit: build there with make DEV=$(CURDIR))";; esac

# make disk: the program alone on a 1.2 MB disk (the AT's drive B:), for a real drive, a Gotek or
# a FujiNet. mtools write a DOS FAT12 disk; the name stays as it is (8.3, capitals).
IMAGE  ?= $(basename $(PROGRAM)).img
disk:
	@[ -f '$(PROGRAM)' ] || { echo "make disk: PROGRAM=file is missing or does not exist"; exit 2; }
	@mkdir -p '$(dir $(IMAGE))'
	@if [ '$(suffix $(PROGRAM))' = .img ]; then [ '$(abspath $(PROGRAM))' = '$(abspath $(IMAGE))' ] || cp '$(PROGRAM)' '$(IMAGE)'; else \
	  n=$$(basename '$(PROGRAM)' | tr a-z A-Z); \
	  rm -f '$(IMAGE)' && mformat -C -f 1200 -v "$$(printf '%.11s' "$${n%.*}")" -i '$(IMAGE)' :: && \
	  mcopy -i '$(IMAGE)' '$(PROGRAM)' "::/$$n"; fi
	@echo "disk image: $(IMAGE)"
