#!/usr/bin/env python3
"""Writes the IBM AT's CMOS settings into 86Box's saved CMOS file - what IBM's SETUP disk did:
two 1.2 MB drives, no hard disk, CGA 80 columns, 512 KB base memory, no 287. Without them the
BIOS stops with 161 (System Options Not Set) at every start and the screen comes up in 40 columns.

    tools/at_cmos.py NVR_FILE        (86Box: <vm>/nvr/ibm5170_111585.nvr, 64 bytes)
"""
import sys

path = sys.argv[1]
try:
    c = bytearray(open(path, "rb").read())
except FileNotFoundError:
    c = bytearray(64)
c = (c + bytearray(64))[:64]
c[0x0A], c[0x0B], c[0x0D], c[0x0E], c[0x0F] = 0x26, 0x02, 0x80, 0x00, 0x00
for i in range(0x10, 0x2E):
    c[i] = 0
c[0x10] = 0x22          # drive A and B: 1.2 MB (5.25" high density)
c[0x14] = 0x61          # 2 floppy drives, display 80x25 colour (CGA), no 287
c[0x15], c[0x16] = 0x00, 0x02   # base memory 512 KB
s = sum(c[0x10:0x2E])
c[0x2E], c[0x2F] = s >> 8, s & 0xFF
c[0x30] = c[0x31] = 0   # extended memory 0
c[0x32] = 0x20          # century (BCD)
open(path, "wb").write(bytes(c))
