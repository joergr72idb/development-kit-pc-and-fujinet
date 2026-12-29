# @NAME@ - IBM PC/AT with DOS (Open Watcom), made with `make new` of development-kit-pc-and-fujinet.
#
#   make           @NAME@.img: a 1.2 MB floppy that runs the program from AUTORUN.BAT, with
#                  build/NAME.EXE from the C files in ../../core/ together with platform.c
#   make run       the kit's 86Box IBM AT with the floppy
#   make shot      a run without a window in the kit: build/shot.png + build/shot.txt
#                  (SHOT_MS=, KEYS='wait 30000ms; type AB; key RETURN' - DOS boots first)
#   make disk      the same: the program already is a disk image
#   make program   prints the program's path (for tools)
#   make clean
#
# The kit is looked for in ../../devkits/ and next to the project folder; or make DEV=/path/to/kit.

KIT     := development-kit-pc-and-fujinet
NAME    := @NAME@
TOP     := $(abspath ../..)
DEV     ?= $(firstword $(wildcard $(TOP)/devkits/$(KIT) $(abspath $(TOP)/../$(KIT))))
ifeq ($(DEV),)
$(error the PC kit $(KIT) is neither in $(TOP)/devkits/ nor next to $(TOP): make DEV=/path/to/kit)
endif
WATCOM  ?= $(firstword $(wildcard $(DEV)/opt/watcom $(DEV)/src/ow2/rel))
export WATCOM
export INCLUDE := $(WATCOM)/h
# Open Watcom host tools: Linux binl64/binl, macOS armo64 (Apple Silicon) / bino64 (Intel)
export PATH := $(WATCOM)/binl64:$(WATCOM)/binl:$(WATCOM)/armo64:$(WATCOM)/bino64:$(PATH)
# the tools by full path: macOS's make 3.81 runs simple commands with the old PATH
WBIN    := $(firstword $(wildcard $(WATCOM)/binl64 $(WATCOM)/armo64 $(WATCOM)/bino64 $(WATCOM)/binl))
WCC     := $(WBIN)/wcc
WLINK   := $(WBIN)/wlink
WDUMP   := $(WBIN)/wdump
SHOT_MS ?=
KEYS    ?=

UNAME   := $(shell printf %s '$(NAME)' | tr a-z A-Z | cut -c1-8)
# -d1: which C line is where, for the Retro Workbench's inspector; the program is the same without it
CFLAGS  := -q -0 -bt=dos -ms -ox -s -d1 -I. -I../../core
# the network, when a C file in core/ includes rp_net.h
include ../../core/rp_net.mk
ifneq ($(NETWORK),)
FNLIB   ?= $(firstword $(wildcard $(DEV)/opt/fujinet-lib $(DEV)/src/fujinet-lib))
CFLAGS  += -DRP_NET -I$(firstword $(wildcard $(FNLIB)/include $(FNLIB)))
NETLIB  := LIBRARY $(firstword $(wildcard $(FNLIB)/r2r/msdos/libfujinet.msdos.a $(FNLIB)/libfujinet.msdos.a))
endif
CORE    := $(wildcard ../../core/*.c)
HDRS    := $(wildcard ../../core/*.h) platform.h build/network
OBJS    := $(patsubst ../../core/%.c,build/core_%.obj,$(CORE)) build/platform.obj
PROG    := $(NAME).img
empty   :=
space   := $(empty) $(empty)
comma   := ,

.PHONY: all run shot disk program clean
all: $(PROG)

build:
	mkdir -p $@
build/core_%.obj: ../../core/%.c $(HDRS) | build
	$(WCC) $(CFLAGS) -fo=$@ $<
build/platform.obj: platform.c $(HDRS) | build
	$(WCC) $(CFLAGS) -fo=$@ $<
build/$(UNAME).EXE: $(OBJS)
	$(WLINK) OPTION quiet SYSTEM dos NAME $@ FILE $(subst $(space),$(comma),$(strip $(OBJS))) $(NETLIB) OPTION statics OPTION map=build/$(NAME).map
	@$(WLINK) DEBUG WATCOM LINES OPTION quiet SYSTEM dos NAME build/lines.dbg FILE $(subst $(space),$(comma),$(strip $(OBJS))) $(NETLIB) OPTION statics > /dev/null; \
	 python3 -I $(DEV)/tools/clines.py watcom build/$(NAME).lines $(WDUMP) build/lines.dbg \
	   $(foreach c,$(CORE),$(c)=build/core_$(basename $(notdir $(c))).obj) platform.c=build/platform.obj || true

$(PROG): build/$(UNAME).EXE
	rm -f $@
	printf '$(UNAME)\r\n' > build/AUTORUN.BAT
	mformat -C -f 1200 -v $(UNAME) -i $@ ::
	mcopy -i $@ build/$(UNAME).EXE build/AUTORUN.BAT ::/

run: $(PROG)
	$(MAKE) -C $(DEV) run PROGRAM=$(CURDIR)/$(PROG)

shot: $(PROG)
	$(MAKE) -C $(DEV) shot PROGRAM=$(CURDIR)/$(PROG) KEYS='$(KEYS)' $(if $(SHOT_MS),SHOT_MS=$(SHOT_MS))
	mkdir -p build && cp $(DEV)/build/shot.png $(DEV)/build/shot.txt build/

disk: $(PROG)

program:
	@echo $(CURDIR)/$(PROG)

clean:
	rm -rf build $(PROG)
