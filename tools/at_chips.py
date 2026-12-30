"""What is in the AT's chips with its meaning (at_mcp.py's tool "chips"): the CGA with its 6845, the timer and the speaker, the
interrupt controllers, COM1, and what the BIOS keeps of the picture.

The ports are read through 86Box's GDB stub ("monitor ib PORT"), as the CPU would read them, so only ports whose reading changes nothing
are read: not COM1's data, interrupt, line and modem status (3F8h, 3FAh, 3FDh, 3FEh: reading them takes the byte or clears a bit).
The CGA's mode and colour ports (3D8h, 3D9h) and the timers' start values cannot be read back; for the first two there is the BIOS's copy.
IBM PC AT Technical Reference PDF p.202 (the BIOS's variables), 204 (port 61h), 215-216 (3D8h, 3D9h), 255 (speaker), 440 (interrupt mask)."""
COLOURS = ("black", "blue", "green", "cyan", "red", "magenta", "brown", "light grey", "dark grey", "light blue", "light green", "light cyan",
           "light red", "light magenta", "yellow", "white")
RGB = ("000000", "0000AA", "00AA00", "00AAAA", "AA0000", "AA00AA", "AA5500", "AAAAAA", "555555", "5555FF", "55FF55", "55FFFF", "FF5555", "FF55FF", "FFFF55", "FFFFFF")
MODES = ("text 40 x 25, no colour burst", "text 40 x 25", "text 80 x 25, no colour burst", "text 80 x 25", "graphics 320 x 200, 4 colours",
         "graphics 320 x 200, no colour burst", "graphics 640 x 200, 2 colours", "text 80 x 25, monochrome adapter")
IRQ = ("timer (18.2 a second)", "keyboard", "IRQ8-15", "COM2", "COM1", "LPT2", "disk", "LPT1", "clock", "IRQ9", "IRQ10", "IRQ11", "IRQ12",
       "coprocessor", "hard disk", "IRQ15")
TIMER = ("one shot: OUT goes high at 0", "one shot, started by the gate", "a short pulse again and again", "a square wave", "one pulse, started by software",
         "one pulse, started by the gate")
CRTC = ("characters in a whole line, less 1", "characters shown in a line", "where the line's sync starts", "width of the syncs", "rows in the whole picture, less 1",
        "extra lines of the picture", "rows shown", "row where the picture's sync starts", "interlace", "lines of a row, less 1")

NAMES = {0x449: "CRT_MODE", 0x44A: "CRT_COLS", 0x44B: "CRT_COLS", 0x44E: "CRT_START", 0x44F: "CRT_START", 0x465: "CRT_MODE_SET",
         0x466: "CRT_PALETTE", **{0x46C + i: "TIMER" for i in range(4)}}


def port(name, p, value, means, digits=2, **more):
    return {"name": name, "address": p if isinstance(p, str) else f"{p:X}h", "value": f"0x{value:0{digits}X}", "means": means, "read": True, **more}


def var(name, a, size, value, means, **more):
    last = {"last": f"0x{a + size - 1:05X}"} if size > 1 else {}
    return {"name": name, "address": f"0x{a:05X}", **last, "value": f"0x{value:0{2 * size}X}", "means": means, "title": "a variable of the BIOS", **more}


def bios(b):
    """b: the bytes from 40:0 on"""
    word = lambda o: b[o] | b[o + 1] << 8
    ticks = word(0x6C) | word(0x6E) << 16
    mode, m, c = b[0x49], b[0x65], b[0x66]
    bits = ["graphics" if m & 2 else f"text, {80 if m & 1 else 40} columns"] + (["640 dots"] if m & 16 else []) + (["no colour burst"] if m & 4 else [])
    bits += [] if m & 8 else ["the picture is off"]
    if not m & 2:
        bits.append("attribute bit 7 blinks" if m & 0x20 else "16 background colours")
    n = c & 15
    if not m & 2:
        colour = f"border {COLOURS[n]}"
    elif m & 16:
        colour = f"dots {COLOURS[n]}"
    else:
        colour = f"background {COLOURS[n]}, palette {'cyan, magenta, white' if c & 32 else 'green, red, brown'}{', bright' if c & 16 else ''}"
    s = ticks * 65536 // 1193182
    return [var("CRT_MODE", 0x449, 1, mode, MODES[mode] if mode < 8 else "not a mode of the CGA"),
            var("CRT_COLS", 0x44A, 2, word(0x4A), f"{word(0x4A)} columns"),
            var("CRT_START", 0x44E, 2, word(0x4E), f"the picture starts at B800:{word(0x4E):04X}"),
            var("CRT_MODE_SET", 0x465, 1, m, ", ".join(bits), title="the BIOS's copy of port 3D8h, which cannot be read: a program that writes to the port itself does not change it"),
            var("CRT_PALETTE", 0x466, 1, c, colour, colour=f"#{RGB[n]}", title="the BIOS's copy of port 3D9h, which cannot be read: a program that writes to the port itself does not change it"),
            var("TIMER", 0x46C, 4, ticks, f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02} since midnight")]


def crtc(r):
    start, cursor = (r[12] << 8 | r[13]) & 0x3FFF, (r[14] << 8 | r[15]) & 0x3FFF
    cols = r[1] or 80
    out = [port(f"R{i}", f"3D5h R{i}", r[i], f"{r[i]}: {t}") for i, t in enumerate(CRTC)]
    hidden = r[10] >> 5 & 3 == 1 or r[10] & 31 > r[9]
    where = f"line {(cursor - start) // cols}, column {(cursor - start) % cols}" if start <= cursor < start + cols * max(r[6], 1) else "outside the picture"
    return [port("Start", "3D5h R12-13", start, f"the picture starts at B800:{start * 2 & 0x3FFF:04X}", 4),
            port("Cursor", "3D5h R14-15", cursor, where, 4),
            port("Cursor shape", "3D5h R10-11", r[10] << 8 | r[11], "no cursor" if hidden else f"lines {r[10] & 31} to {r[11] & 31} of the character", 4)] + out


def timers(status, p61):
    out = []
    for i, s in enumerate(status):
        does = ("the clock, IRQ 0", "the memory's refresh", "the speaker")[i]
        means = f"{does}: {TIMER[(s >> 1 & 7) % 4 if s >> 1 & 7 > 5 else s >> 1 & 7]}" + (", waits for its start value" if s & 0x40 else "")
        out.append(port(f"Timer {i}", 0x40 + i, s & 0x3F, means, title="the timer's control byte without its number; its start value, and so the pitch of a tone, cannot be read back"))
    heard = {0: "silent", 1: "silent: timer 2 runs, but it does not reach the speaker", 2: "no tone: timer 2 stands still", 3: "timer 2 sounds"}[p61 & 3]
    return out + [port("Port B", 0x61, p61 & 0x0F, f"speaker: {heard}", title="bit 0: timer 2 runs, bit 1: it reaches the speaker")]


def masks(a, b):
    on = lambda v, first: ", ".join(IRQ[first + i] for i in range(8) if not v >> i & 1) or "none"
    return [port("Mask 1", 0x21, a, f"allowed: {on(a, 0)}"), port("Mask 2", 0xA1, b, f"allowed: {on(b, 8)}")]


def serial(ier, lcr, mcr, divisor):
    baud = f"{115200 / divisor:g} baud" if divisor else "no speed set"
    parity = "none" if not lcr & 8 else ("odd", "even", "always 1", "always 0")[lcr >> 4 & 3]
    line = f"{5 + (lcr & 3)} data bits, parity {parity}, {2 if lcr & 4 else 1} stop bit{'s' if lcr & 4 else ''}"
    ints = [t for i, t in enumerate(("a byte came", "ready to send", "errors", "modem lines")) if ier >> i & 1]
    outs = [t for i, t in ((0, "DTR"), (1, "RTS"), (3, "interrupts reach the CPU"), (4, "loopback"))  if mcr >> i & 1]
    return [port("Divisor", "3F8h-3F9h", divisor, baud, 4, title="read with bit 7 of 3FBh set for a moment"),
            port("Line", 0x3FB, lcr, line), port("Interrupts", 0x3F9, ier, ", ".join(ints) or "none"),
            port("Modem", 0x3FC, mcr, ", ".join(outs) or "DTR and RTS are off")]


def chips(inb, outb, b):
    """inb(port, n) -> n bytes, outb(port, value), while the CPU stands still; b: the bytes from 40:0 on"""
    index, r = inb(0x3D4)[0], []
    for i in range(16):
        outb(0x3D4, i)
        r += inb(0x3D5)
    outb(0x3D4, index)
    status = []
    for i in range(3):
        outb(0x43, 0xE0 | 2 << i)           # 8254 read-back: the state only, the count goes on undisturbed
        status += inb(0x40 + i)
    ier, lcr, mcr = inb(0x3F9)[0], inb(0x3FB)[0], inb(0x3FC)[0]
    if lcr & 0x80:                          # a program is just setting the speed
        ier, divisor = 0, inb(0x3F8, 2)
    else:
        outb(0x3FB, lcr | 0x80)
        divisor = inb(0x3F8, 2)
        outb(0x3FB, lcr)
    return [{"name": "Picture", "does": "what the BIOS set", "registers": bios(b)},
            {"name": "CGA", "does": "the 6845: where the picture starts, the cursor", "registers": crtc(r)},
            {"name": "Timer and speaker", "does": "8254", "registers": timers(status, inb(0x61)[0])},
            {"name": "Interrupts", "does": "8259: what may interrupt", "registers": masks(inb(0x21)[0], inb(0xA1)[0])},
            {"name": "COM1", "does": "the serial port, the FujiNet's", "registers": serial(ier, lcr, mcr, divisor[0] | divisor[1] << 8)}]
