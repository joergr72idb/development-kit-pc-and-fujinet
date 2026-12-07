#!/usr/bin/env python3
"""Talks to a running 86Box over its automation socket (doc/specifications/automation.md in 86Box).

    tools/at.py SOCKET command [command ...]     each command one request, replies printed (JSON)

Commands as in 86Box ('status', 'step 1000', 'wait text 20000 A>', 'screenshot /path.png',
'key down 0x1c', 'quit', ...), plus two of the kit's own:
    type TEXT        types TEXT (letters, digits, space, . : \\ - _ , = and Return as '\\n')
    screen           prints the text screen as lines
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

    def screen(self):
        r = self.cmd("text")
        if not r.get("ok"):
            return r
        return "\n".join(bytes.fromhex(row).decode("cp437").rstrip() for row in r["chars"])


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    at = AT(sys.argv[1])
    for c in sys.argv[2:]:
        if c.startswith("type "):
            at.type(c[5:].replace("\\n", "\n"))
        elif c == "screen":
            print(at.screen())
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
