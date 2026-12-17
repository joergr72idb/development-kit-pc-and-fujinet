#!/usr/bin/env python3
"""Talks to a running 86Box over its automation socket (doc/specifications/automation.md in 86Box).

    tools/at.py SOCKET command [command ...]     each command one request, replies printed (JSON)

Commands as in 86Box ('status', 'step 1000', 'wait text 20000 A>', 'screenshot /path.png',
'key down 0x1c', 'quit', ...), plus the kit's own - the key script core every kit understands
(wait, type, key, joy) and two more:
    wait Nms         runs the AT for N milliseconds of emulated time (also 'wait N': the PC's
                     unit is the millisecond)
    type TEXT        types TEXT (letters, digits, space, . : \\ - _ , = and Return as '\\n')
    key NAME         one key pressed and let go: RETURN ENTER SPACE ESC TAB BACKSPACE UP DOWN LEFT
                     RIGHT F1-F10 or a character ('key down CODE' / 'key up CODE' go to 86Box as before)
    joy DIR          the kit's AT has no joystick: up down left right tap the cursor keys, fire Space
    screen           prints the text screen as lines (CP437 as Unicode)
    screen ascii     the same as plain ASCII (line characters - | +, other graphics #): shot.txt
    until MS TEXT    runs in 500 ms steps until TEXT is on the screen (at most MS ms of emulated
                     time); 86Box's own 'wait text' let the clock run without the CPU (7.0, 2026-12-07)
"""
import json
import socket
import sys

# set-1 scan codes of a US keyboard (what 86Box's IBM AT expects); shifted characters get Shift
KEYS = {}
for i, c in enumerate("1234567890-="):
    KEYS[c] = 0x02 + i
for row, start in (("qwertyuiop", 0x10), ("asdfghjkl;'", 0x1E), ("zxcvbnm,./", 0x2C)):
    for i, c in enumerate(row):
        KEYS[c] = start + i
KEYS.update({" ": 0x39, "\n": 0x1C, "\\": 0x2B, "\t": 0x0F})
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
           "(": "9", ")": "0", "_": "-", "+": "=", ":": ";", '"': "'", "<": ",", ">": ".", "?": "/",
           "|": "\\"}
LSHIFT = 0x2A
NAMES = {"RETURN": 0x1C, "ENTER": 0x1C, "SPACE": 0x39, "ESC": 0x01, "TAB": 0x0F, "BACKSPACE": 0x0E,
         "UP": 0x148, "DOWN": 0x150, "LEFT": 0x14B, "RIGHT": 0x14D}   # E0 keys: + 0x100 (86Box)
NAMES.update({"F%d" % n: 0x3A + n for n in range(1, 11)})
JOY = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT", "fire": "SPACE"}


class AT:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(path)
        self.f = self.s.makefile("rw")

    def cmd(self, line):
        self.f.write(line + "\n")
        self.f.flush()
        reply = self.f.readline()
        if not reply:
            raise SystemExit("86Box closed the connection")
        return json.loads(reply)

    def type(self, text):
        for ch in text:
            shift = ch.isupper() or ch in SHIFTED
            base = SHIFTED.get(ch, ch.lower())
            code = KEYS[base]
            if shift:
                self.cmd("key down %#x" % LSHIFT)
            self.cmd("key down %#x" % code)
            self.cmd("key up %#x" % code)
            if shift:
                self.cmd("key up %#x" % LSHIFT)

    def key(self, name):
        if name.upper() in NAMES:
            code = NAMES[name.upper()]
            self.cmd("key down %#x" % code)
            self.cmd("key up %#x" % code)
        elif len(name) == 1:
            self.type(name)
        else:
            raise SystemExit("at.py: unknown key %r" % name)

    def screen(self, ascii_only=False):
        r = self.cmd("text")
        if not r.get("ok"):
            return r
        rows = [bytes.fromhex(row) for row in r["chars"]]
        if not ascii_only:
            return "\n".join(row.decode("cp437").rstrip() for row in rows)
        # shot.txt, the same in every kit: plain ASCII, graphics characters as '#'
        lines = ["".join(map(ascii_char, row)).rstrip() for row in rows]
        while lines and not lines[-1]:
            lines.pop()
        return "\n".join(lines)


# CP437 line drawing (B3-DA): horizontal, vertical, the rest are corners and crossings
H_LINES = {0xC4, 0xCD}
V_LINES = {0xB3, 0xBA}


def ascii_char(b):
    if 0x20 <= b < 0x7F:
        return chr(b)
    if b in (0x00, 0xFF):           # blank cells
        return " "
    if b in H_LINES:
        return "-"
    if b in V_LINES:
        return "|"
    if 0xB3 <= b <= 0xDA:
        return "+"
    return "#"                      # shades, blocks, symbols, accented letters


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    at = AT(sys.argv[1])
    for c in sys.argv[2:]:
        if c.startswith("type "):
            at.type(c[5:].replace("\\n", "\n"))
        elif c.startswith("wait ") and c[5:].strip().removesuffix("ms").isdigit():
            print(json.dumps(at.cmd("step %s" % c[5:].strip().removesuffix("ms"))))
        elif c.startswith("key ") and c.split()[1] not in ("down", "up"):
            at.key(c[4:].strip())
        elif c.startswith("joy "):
            d = c[4:].strip().lower()
            if d not in JOY:
                raise SystemExit("at.py: joy up, down, left, right or fire, not %r" % d)
            at.key(JOY[d])
        elif c == "screen":
            print(at.screen())
        elif c == "screen ascii":
            print(at.screen(ascii_only=True))
        elif c.startswith("until "):
            _, ms, text = c.split(" ", 2)
            left = int(ms)
            while left > 0 and text not in at.screen():
                at.cmd("step 500")
                left -= 500
            print(json.dumps({"ok": True, "matched": text in at.screen(), "ms": at.cmd("status")["ms"]}))
        else:
            print(json.dumps(at.cmd(c)))


if __name__ == "__main__":
    main()
