# PC kit: Open Watcom C for DOS (8086, small model) + fujinet-lib for MS-DOS, an IBM AT in 86Box,
# FujiNet-PC on its COM1.
#
#   tools/setup-linux.sh                 builds the tools into opt/ (once)
#   make                                 the samples: build/samples.img (HELLO.EXE, NETTEST.EXE)
#   make run                             the AT in a window, samples disk in B:
#   make run DISK=/path/to/disk.img      another program disk in B: (1.2 MB image)
#   PROGRAM=/path/to/disk.img            the same as DISK=, for run, shot and mcp - the name every kit understands
#   make shot KEYS='type hello\n; step 3000'   headless, last screen -> build/shot.png + shot.txt
#   make echo                            a TCP echo server on 127.0.0.1:6800 for NETTEST
#   make mcp                             the AT in a window for an AI agent: tools/at_mcp.py (MCP,
#                                        from .mcp.json) drives it - keys, screen, memory, breakpoints
#                                        (GDB stub on 127.0.0.1:12345). MCP_HIDDEN=1: no window

WATCOM := $(CURDIR)/opt/watcom
FNLIB  := $(CURDIR)/opt/fujinet-lib
export WATCOM
export INCLUDE := $(WATCOM)/h
export EDPATH := $(WATCOM)/eddat
export PATH := $(WATCOM)/binl64:$(PATH)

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

.PHONY: all run shot echo mcp clean

all: build/samples.img

# one program per C file: samples/hello.c -> build/samples/HELLO.EXE
build/samples/%.obj: samples/%.c
	@mkdir -p build/samples
	wcc $(CFLAGS) -fo=$@ $<

build/samples/HELLO.EXE: build/samples/hello.obj
build/samples/NETTEST.EXE: build/samples/nettest.obj
build/samples/HELLO.EXE build/samples/NETTEST.EXE:
	wlink OPTION quiet OPTION map=$(@:.EXE=.map) SYSTEM dos NAME $@ FILE $< LIBRARY $(FNLIB)/libfujinet.msdos.a

build/samples.img: build/samples/HELLO.EXE build/samples/NETTEST.EXE
	rm -f $@
	mformat -C -f 1200 -v SAMPLES -i $@ ::
	mcopy -i $@ $^ ::/

run: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	tools/at.sh run $(DISK)

shot: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	tools/at.sh shot $(DISK) '$(KEYS)'

# the map (build/samples/NAME.map) gives the MCP server the C names; it does not change the EXE
MCP_HIDDEN ?=
mcp: $(if $(filter $(CURDIR)/build/samples.img,$(DISK)),build/samples.img)
	MCP_HIDDEN=$(MCP_HIDDEN) tools/at.sh mcp $(DISK)

echo:
	python3 tools/echo.py 6800

clean:
	rm -rf build/samples build/samples.img build/vm build/shot.png build/shot.txt
