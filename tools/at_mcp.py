#!/usr/bin/env python3
"""MCP server (stdio) for the kit's IBM AT: lets an AI agent drive and debug the running 86Box.

    make mcp                     starts the AT (window) with its automation socket and GDB stub
    python3 tools/at_mcp.py      this server; Claude Code starts it from .mcp.json

Two connections, both to this computer only:
  - 86Box's automation socket (build/vm/at.sock): keys, screen, screenshots, memory, registers,
    emulated time, floppies. One connection for the whole session (keys sent over a second
    connection were lost).
  - 86Box's GDB stub (127.0.0.1:12345, kit patch: loopback only): hardware breakpoints at linear
    addresses (CS*16+IP), continue, single step, pause. Connecting pauses the CPU, so it is only
    opened when a breakpoint is set.

C names: Watcom's map files (make: build/samples/NAME.map) give addresses relative to the load
module. DOS loads a program at PSP+10h; `run_program` watches DOS's memory blocks after typing the
command and sees the program's block (and PSP) appear before DOS reads the program from the disk,
so breakpoints can be set before `main`.

Standard library only. Protocol: MCP over stdio, one JSON-RPC message per line.
"""
import base64
import json
import os
import re
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import at_chips  # noqa: E402  (what the chips' registers mean)
import x86dis  # noqa: E402
from at import KEYS, SHIFTED, LSHIFT  # noqa: E402  (the kit's own typing table)

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOCK = os.environ.get("AT_SOCK", os.path.join(KIT, "build", "vm", "at.sock"))
GDB_PORT = int(os.environ.get("AT_GDB_PORT", "12345"))
FN_LOG = os.path.join(KIT, "build", "logs", "fujinet-pc-run.log")
# breakpoints stay in 86Box after a client goes; a stale one would freeze the machine with no
# debugger attached. The set ones are kept here, and removed again by the next session.
BP_FILE = os.path.join(KIT, "build", "vm", "mcp-breakpoints.json")

NAMED_KEYS = {"enter": 0x1C, "return": 0x1C, "esc": 0x01, "escape": 0x01, "space": 0x39,
              "tab": 0x0F, "backspace": 0x0E, "up": 0x148, "down": 0x150, "left": 0x14B,
              "right": 0x14D, "home": 0x147, "end": 0x14F, "pgup": 0x149, "pgdn": 0x151,
              "ins": 0x152, "del": 0x153, "ctrl": 0x1D, "alt": 0x38, "shift": 0x2A,
              **{f"f{i}": 0x3A + i for i in range(1, 11)}}


def call_length(b):
    """length of the call, int or repeated string instruction (8086) at the start of b, 0 = another one"""
    i = 0
    while b[i] in (0x26, 0x2E, 0x36, 0x3E, 0xF0, 0xF2, 0xF3) and i < 4:
        i += 1
    if any(x in (0xF2, 0xF3) for x in b[:i]):
        return i + 1
    op = b[i]
    if op in (0xE8, 0x9A, 0xCD, 0xCC):                       # call near, call far, int n, int 3
        return i + {0xE8: 3, 0x9A: 5, 0xCD: 2, 0xCC: 1}[op]
    if op == 0xFF and (b[i + 1] >> 3 & 7) in (2, 3):         # call through a register or memory
        mod, rm = b[i + 1] >> 6, b[i + 1] & 7
        return i + 2 + (2 if mod == 2 or (mod == 0 and rm == 6) else 1 if mod == 1 else 0)
    return 0


class ToolError(Exception):
    pass


# ---- 86Box automation socket ---------------------------------------------------------------------
class Automation:
    def __init__(self):
        self.f = None

    def cmd(self, line):
        for attempt in (0, 1):
            if self.f is None:
                if not os.path.exists(SOCK):
                    raise ToolError(f"the AT is not running (no {SOCK}): start it with make mcp")
                s = socket.socket(socket.AF_UNIX)
                s.connect(SOCK)
                self.f = s.makefile("rw")
            try:
                self.f.write(line + "\n")
                self.f.flush()
                reply = self.f.readline()
                if reply:
                    r = json.loads(reply)
                    if not r.get("ok"):
                        raise ToolError(f"86Box: {r.get('error')} ({line.split()[0]})")
                    return r
            except (OSError, ValueError):
                pass
            self.f = None
        raise ToolError("lost the connection to 86Box (has the AT been closed?)")

    def key(self, code, down=True):
        self.cmd(f"key {'down' if down else 'up'} {code:#x}")

    def type(self, text):
        for ch in text:
            shift = ch.isupper() or ch in SHIFTED
            base = SHIFTED.get(ch, ch.lower())
            if base not in KEYS:
                raise ToolError(f"cannot type {ch!r}")
            if shift:
                self.key(LSHIFT)
            self.key(KEYS[base])
            self.key(KEYS[base], False)
            if shift:
                self.key(LSHIFT, False)

    def screen(self):
        try:
            r = self.cmd("text")
        except ToolError as e:
            if "not a text mode" in str(e):
                return ""                         # graphics mode, or the BIOS has not set a mode yet
            raise
        return "\n".join(bytes.fromhex(row).decode("cp437").rstrip() for row in r["chars"])

    def read(self, addr, n):
        out = b""
        while n > 0:
            k = min(n, 65536)
            out += bytes.fromhex(self.cmd(f"memr {addr:#x} {k}")["data"])
            addr += k
            n -= k
        return out


# ---- 86Box GDB stub (remote serial protocol) -----------------------------------------------------
class Gdb:
    def __init__(self):
        self.s = None
        self.buf = b""
        self.bps = {}            # linear address -> label
        self.watches = {}        # (GDB's type 2-4, linear address) -> name
        self.running = True      # as far as we know
        self.waiting = False     # a 'c' or 's' is waiting for its stop reply

    def connect(self):
        """-> True if this call connected (which pauses the CPU)"""
        if self.s:
            return False
        try:
            self.s = socket.create_connection(("127.0.0.1", GDB_PORT), timeout=5)
            self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)     # else every small packet waits 40 ms
        except OSError:
            raise ToolError(f"no GDB stub on 127.0.0.1:{GDB_PORT} (86Box built without -DGDBSTUB=ON? "
                            "run tools/setup-linux.sh 86box, macOS: setup-macos.sh)")
        self.buf = b""
        self.running = False     # connecting pauses the CPU
        self.s.sendall(b"+")     # as gdb does: 86Box's stub sends its first reply only after it
        self.packet("?")
        try:                     # left over from a session that ended without cleaning up
            for b in json.load(open(BP_FILE)):
                t, lin = b if isinstance(b, list) else (1, b)
                self.packet(f"z{int(t)},{int(lin):x},1")
        except (OSError, ValueError):
            pass
        self.save()
        return True

    def save(self):
        try:
            with open(BP_FILE, "w") as f:
                json.dump(list(self.bps) + [list(w) for w in self.watches], f)
        except OSError:
            pass

    def close(self):
        """remove our breakpoints and detach: the machine runs on freely"""
        if not self.s:
            return
        try:
            if self.waiting:
                self.interrupt()
                self.wait_stop(5)
            for lin in list(self.bps):
                self.packet(f"z1,{lin:x},1")
            for t, lin in list(self.watches):
                self.packet(f"z{t},{lin:x},1")
            self.bps.clear()
            self.watches.clear()
            self.save()
            self.packet("D")
        except (OSError, ToolError):
            pass
        self.s = None

    def _send(self, data):
        cs = sum(data.encode()) & 0xFF
        self.s.sendall(f"${data}#{cs:02x}".encode())

    def _read_packet(self, timeout):
        end = time.time() + timeout
        while True:
            self.buf = self.buf.lstrip(b"+-")            # acks of our own packets
            m = re.match(rb"\$([^#]*)#..", self.buf)
            if m:
                self.buf = self.buf[m.end():]
                self.s.sendall(b"+")
                return m.group(1).decode(errors="replace")
            left = end - time.time()
            if left <= 0:
                return None
            self.s.settimeout(left)
            if hasattr(socket, "TCP_QUICKACK"):              # the stub sends "+" and the answer apart: else 40 ms more
                self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
            try:
                chunk = self.s.recv(4096)
            except socket.timeout:
                return None
            if not chunk:
                self.s = None
                raise ToolError("the GDB stub closed the connection")
            self.buf += chunk

    def packet(self, data, timeout=5):
        if self.waiting:
            raise ToolError("the machine is running under the debugger: pause or wait_for_stop first")
        self._send(data)
        r = self._read_packet(timeout)
        if r is None:
            raise ToolError(f"no answer from the GDB stub to {data[:3]}")
        return r

    def resume(self, step=False):
        self._send("s" if step else "c")
        self.waiting = True
        self.running = True

    def wait_stop(self, timeout):
        if not self.waiting:
            return "not running under the debugger"
        r = self._read_packet(timeout)
        if r is None:
            return None
        self.waiting = False
        self.running = False
        return r

    def interrupt(self):
        self.s.sendall(b"\x03")


# ---- DOS: memory blocks, EXE images, Watcom maps ------------------------------------------------
def walk_mcbs(at, start, top):
    chain, seg = [], start
    while seg < top:
        raw = at.read(seg * 16, 5)
        sig, owner, size = raw[0], *struct.unpack("<HH", raw[1:5])
        if sig not in (0x4D, 0x5A):
            return None
        chain.append((seg, owner, size, sig == 0x5A))
        if sig == 0x5A:
            return chain if seg + 1 + size in (top, top - 1) else None
        seg += 1 + size
    return None


def mcb_chain(at, start=None):
    """DOS's memory control blocks: [(segment of the MCB, owner, size in paragraphs, last)]"""
    top = struct.unpack("<H", at.read(0x413, 2))[0] * 64          # BIOS: conventional memory, KB
    if start is not None:
        chain = walk_mcbs(at, start, top)
        if chain:
            return chain
    low = at.read(0, 0x30000)
    for first in range(0x40, 0x3000):
        if low[first * 16] != 0x4D:                                  # 'M'
            continue
        chain = walk_mcbs(at, first, top)
        if chain and len(chain) >= 3:
            return chain
    raise ToolError("found no DOS memory block chain (has DOS booted?)")


def exe_image(path):
    """-> (load module bytes, header paragraphs, relocation offsets in the image)"""
    data = open(path, "rb").read()
    if data[:2] != b"MZ":
        raise ToolError(f"{path} is not an MZ EXE")
    nreloc, hdr, _, _, _, _, _, _, _, reloc_off = struct.unpack("<HHHHHHHHHH", data[6:26])
    relocs = set()
    for i in range(nreloc):
        off, seg = struct.unpack("<HH", data[reloc_off + 4 * i:reloc_off + 4 * i + 4])
        relocs.update((seg * 16 + off, seg * 16 + off + 1))
    return data[hdr * 16:], relocs


def image_at(at, path, load_seg, n=256):
    """the program's code is where we think: compares bytes 10h.. (Watcom's startup patches the
    first ones, BEGTEXT) except the relocated words"""
    img, relocs = exe_image(path)
    n = min(n, len(img))
    mem = at.read(load_seg * 16, n)
    return all(mem[i] == img[i] for i in range(0x10, n) if i not in relocs)


def find_image(at, path):
    img, relocs = exe_image(path)
    # not the first 16 bytes: Watcom's startup has patched them in a running program (see image_at)
    probe = [(i, img[i]) for i in range(0x10, min(0x100, len(img))) if i not in relocs]
    top = struct.unpack("<H", at.read(0x413, 2))[0] * 64
    mem = at.read(0, top * 16)
    first_i, first_b = probe[0]
    for p in range(0x50, top):
        base = p * 16
        if mem[base + first_i] == first_b and all(mem[base + i] == b for i, b in probe):
            return p
    return None


def read_map(path):
    syms = {}
    for line in open(path, errors="replace"):
        m = re.match(r"^([0-9a-fA-F]{4}):([0-9a-fA-F]{4})[+*]?\s+(\S+)\s*$", line)
        if m:
            syms[m.group(3)] = (int(m.group(1), 16), int(m.group(2), 16))
    if not syms:
        raise ToolError(f"no symbols in {path} (a Watcom map file: wlink OPTION map=...)")
    return syms


# ---- the tools ----------------------------------------------------------------------------------
class Session:
    def __init__(self):
        self.at = Automation()
        self.gdb = Gdb()
        self.syms = {}           # name -> (seg, off) relative to the load module
        self.map_path = None
        self.exe_path = None
        self.load_seg = None
        self.mcb_start = None

    # addresses: "1234:0010" (segment:offset), "0x12345" / "12345h" (linear), or a map name
    def linear(self, a):
        a = str(a).strip()
        m = re.fullmatch(r"([0-9a-fA-F]{1,4}):([0-9a-fA-F]{1,4})", a)
        if m:
            return int(m.group(1), 16) * 16 + int(m.group(2), 16)
        m = re.fullmatch(r"(?:0x)?([0-9a-fA-F]+)h?", a, re.I)
        if m and (a.lower().startswith("0x") or a.lower().endswith("h") or a.isdigit()):
            return int(m.group(1), 16) if not a.isdigit() else int(a)
        for name in (a, a + "_", "_" + a):
            if name in self.syms:
                if self.load_seg is None:
                    raise ToolError("the program's load segment is not known yet: run_program, "
                                    "find_program or set_load_segment first")
                seg, off = self.syms[name]
                return (self.load_seg + seg) * 16 + off
        raise ToolError(f"unknown address {a!r} (segment:offset in hex, 0x linear, or a map name)")

    def label(self, lin):
        if self.load_seg is None or not self.syms:
            return ""
        best = None
        for name, (seg, off) in self.syms.items():
            a = (self.load_seg + seg) * 16 + off
            if a <= lin and (best is None or a > best[1]):
                best = (name, a)
        if best and lin - best[1] < 0x1000:
            return best[0] + (f"+{lin - best[1]:#x}" if lin != best[1] else "")
        return ""

    def regs(self):
        r = self.at.cmd("regs")
        r.pop("ok", None)
        try:
            cs = int(str(r.get("cs")), 0)
            ip = int(str(r.get("eip")), 0) & 0xFFFF
            r["linear_pc"] = f"{cs * 16 + ip:#07x}"
            lab = self.label(cs * 16 + ip)
            if lab:
                r["at"] = lab
        except (TypeError, ValueError):
            pass
        return r

    # -- tool implementations
    def t_status(self):
        s = self.at.cmd("status")
        s.pop("ok", None)
        s["debugger"] = ("not connected" if not self.gdb.s else
                         "running" if self.gdb.waiting else "stopped")
        s["breakpoints"] = {f"{a:#07x}": l for a, l in self.gdb.bps.items()}
        if self.exe_path:
            s["program"] = {"exe": self.exe_path, "map": self.map_path,
                            "load_segment": f"{self.load_seg:04X}" if self.load_seg is not None else None}
        return s

    def t_screen_text(self):
        return self.at.screen()

    def t_screenshot(self, path=None):
        path = os.path.abspath(path or os.path.join(KIT, "build", "mcp-shot.png"))
        self.at.cmd(f"screenshot {path}")
        return [{"type": "image", "data": base64.b64encode(open(path, "rb").read()).decode(),
                 "mimeType": "image/png"}, {"type": "text", "text": f"saved as {path}"}]

    def t_type_text(self, text):
        self.at.type(text)
        return "typed"

    def t_press_key(self, key, action="press"):
        k = str(key).lower()
        code = NAMED_KEYS.get(k) or KEYS.get(k) or int(k, 0)
        if action in ("press", "down"):
            self.at.key(code)
        if action in ("press", "up"):
            self.at.key(code, False)
        return f"{action} {code:#x}"

    def t_run_ms(self, ms=1000):
        r = self.at.cmd(f"step {int(ms)}")
        r.pop("ok", None)
        if r.get("stopped") == "debugger":
            r["note"] = "the debugger stopped the CPU: wait_for_stop for the reason"
        return r

    def t_wait_for_text(self, text, timeout_ms=30000):
        left = int(timeout_ms)
        while left > 0:
            if text in self.at.screen():
                return {"matched": True}
            r = self.at.cmd("step 500")
            if r.get("stopped") == "debugger":
                return {"matched": False, "stopped": "debugger"}
            left -= 500
        return {"matched": text in self.at.screen()}

    def t_registers(self):
        return self.regs()

    REGS = ("ax", "cx", "dx", "bx", "sp", "bp", "si", "di", "ip", "flags", "cs", "ss", "ds", "es")      # GDB's numbers
    FLAGS = {"C": 0, "Z": 6, "S": 7, "I": 9, "D": 10, "O": 11}

    def t_set_register(self, name, value):
        """while the CPU stands still; pc: a linear address or a name, it has to be in the code segment of now"""
        if not self.gdb.s or self.gdb.waiting:
            raise ToolError("the machine is running: pause first")
        now, flag = self.regs(), str(name).strip().upper()
        n = str(name).strip().lower()
        n = n[1:] if re.fullmatch(r"e[a-ds][xpi]", n) else n
        text = str(value).strip().replace("$", "0x")
        if n == "pc":
            v = self.linear(text) - int(now["cs"]) * 16
            if not 0 <= v <= 0xFFFF:
                raise ToolError(f"pc: {text} is not in the code segment {int(now['cs']):04X}: set cs and ip")
            n = "ip"
        else:
            if not re.fullmatch(r"0x[0-9a-fA-F]+|\d+", text):
                raise ToolError(f"{name}: a number, please, like 0x12 or 18")
            v = int(text, 0)
        if flag in self.FLAGS:
            if v not in (0, 1):
                raise ToolError(f"{flag} is a flag: 0 or 1")
            bit = 1 << self.FLAGS[flag]
            n, v = "flags", int(now["eflags"]) & ~bit | (bit if v else 0)
        if n not in self.REGS:
            raise ToolError(f"no register {name}: pc, {', '.join(self.REGS)}, or a flag {' '.join(self.FLAGS)}")
        if v > 0xFFFF:
            raise ToolError(f"{name}: 0 to 0xFFFF")
        if n == "ip":
            v += int(now["cs"]) * 16                 # GDB's program counter in 86Box is the linear address
        r = self.gdb.packet(f"P{self.REGS.index(n):x}={v.to_bytes(4, 'little').hex()}")
        if r != "OK":
            raise ToolError(f"the GDB stub refused it ({r})")
        return self.regs()

    def monitor(self, command):
        r = self.gdb.packet("qRcmd," + command.encode().hex())
        return "" if r == "OK" else bytes.fromhex(r).decode("ascii", "replace")

    def t_chips(self):
        was_running = self.gdb.connect() or self.gdb.waiting
        if self.gdb.waiting:                     # the stub takes packets only while stopped
            self.gdb.interrupt()
            hit = self.gdb.wait_stop(5)
            was_running = bool(hit) and not self.stop_reason(hit)
        try:
            chips = at_chips.chips(lambda p, n=1: [int(x, 16) for x in self.monitor(f"ib {p:x} {n}").split(":")[1].split()],
                                   lambda p, v: self.monitor(f"ob {p:x} {v:x}"), self.at.read(0x400, 0x100))
        finally:
            if was_running:
                self.go()
        return {"state": "running" if was_running else "stopped", "chips": chips}

    def t_read_memory(self, addr, length=64):
        lin = self.linear(addr)
        data = self.at.read(lin, int(length))
        lines = []
        for i in range(0, len(data), 16):
            chunk = data[i:i + 16]
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{lin + i:05X}  {chunk.hex(' '):<47}  {text}")
        return "\n".join(lines)

    def reader(self, lin):
        """rd(address) around lin, one read of the memory for all"""
        start = max(0, lin - 16)
        data = {start: self.at.read(start, 64)}

        def rd(a):
            for s, d in data.items():
                if 0 <= a - s < len(d):
                    return d[a - s]
            data[a] = self.at.read(a, 256)
            return data[a][0]
        return rd

    def t_disassemble(self, addr=None, count=16):
        """linear addresses, bytes, Intel syntax; without addr from the program counter on"""
        regs = self.regs()
        cs, pc = int(regs["cs"]), int(regs["linear_pc"], 16)
        a = pc if addr in (None, "") else self.linear(addr)
        rd, out = self.reader(a), []
        # offsets count from the code segment: the one of now, or the one of the function's name
        if not 0 <= a - cs * 16 <= 0xFFFF:
            cs = a >> 4 if self.load_seg is None else max([self.load_seg + s for s, _ in self.syms.values()
                                                            if 0 <= a - (self.load_seg + s) * 16 <= 0xFFFF] or [a >> 4])
        for _ in range(max(1, min(int(count), 500))):
            if a > 0xFFFFF:
                break
            i = x86dis.dis(rd, a, a - cs * 16)
            text = i.text
            if i.target is not None:
                to = cs * 16 + i.target
                name = self.label(to)
                text = f"{text.split(' ')[0]} {to:#07x}" + (f" ({name})" if name else "")
            out.append(f"{a:05X}  {' '.join(f'{rd(a + k):02X}' for k in range(i.n)):<21} {text}")
            a += i.n
        return "\n".join(out)

    def writer(self, reason, regs):
        """", by the instruction at $xxxxx" for a watch: the CPU stands behind it (or in an interrupt that came in between)"""
        m = re.search(r"(r|a|)watch:([0-9A-Fa-f]+);", reason)
        if not m:
            return ""
        r = {k: int(regs[k]) & 0xFFFF for k in ("cs", "ds", "es", "ss")}
        r.update({k: int(regs["e" + k]) & 0xFFFF for k in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp")}, flags=int(regs["eflags"]))
        kind = {"": "write", "r": "read", "a": "access"}[m[1]]
        pc = int(regs["linear_pc"], 16)
        at = x86dis.previous(self.reader(pc), pc, r["cs"], r, int(m[2], 16), kind)
        if at is None:
            ip, cs = struct.unpack("<HH", self.at.read(r["ss"] * 16 + r["sp"], 4))
            back = cs * 16 + ip
            if back > 16:
                at = x86dis.previous(self.reader(back), back, cs, dict(r, cs=cs, sp=(r["sp"] + 6) & 0xFFFF), int(m[2], 16), kind)
        return f", by the instruction at ${at:05X}" if at is not None else ""

    def t_write_memory(self, addr, hex):
        lin = self.linear(addr)
        self.at.cmd(f"memw {lin:#x} {hex.replace(' ', '')}")
        return f"wrote {len(hex.replace(' ', '')) // 2} bytes at {lin:#07x}"

    WATCH = {"write": 2, "read": 3, "access": 4}      # GDB's Z2, Z3, Z4

    def t_breakpoint(self, action, addr=None, watch=None):
        if action == "list":
            return {**{f"{a:#07x}": l for a, l in self.gdb.bps.items()},
                    **{f"{k}:{a:#07x}": l for (t, a), l in self.gdb.watches.items()
                       for k, v in self.WATCH.items() if v == t}} or "no breakpoints"
        if watch is not None and action in ("add", "remove"):
            m = re.match(r"\s*(read|write|access)\s*:\s*(.+?)\s*$", str(watch), re.I)
            if not m:
                raise ToolError("watch: read:ADDR, write:ADDR or access:ADDR")
            two = re.fullmatch(r"(.+)-((?:0x)?[0-9a-fA-F]+h?)", m[2])          # 0x44E-0x44F: a value of two bytes
            first = self.linear(two[1] if two else m[2])
            last = self.linear(two[2]) if two else first
            if not first <= last < first + 16:
                raise ToolError("watch: a range of 1 to 16 bytes, its first address first")
            kind, w = m[1].lower(), [(self.WATCH[m[1].lower()], a) for a in range(first, last + 1)]
        was_running = self.gdb.connect() or self.gdb.waiting
        if self.gdb.waiting:                     # the stub takes packets only while stopped
            self.gdb.interrupt()
            self.gdb.wait_stop(5)
        if watch is not None and action in ("add", "remove"):
            for t, a in w:
                self.gdb.packet(f"z{t},{a:x},1")
                self.gdb.watches.pop((t, a), None)
                if action == "add":
                    r = self.gdb.packet(f"Z{t},{a:x},1")
                    if r != "OK":
                        raise ToolError(f"the GDB stub refused it ({r})")
                    self.gdb.watches[(t, a)] = self.label(a) or m[2]
            self.gdb.save()
            out = f"{'stops at' if action == 'add' else 'removed'} {kind}:{first:#07x}{f'-{last:#07x}' if two else ''} ({self.label(first) or m[2]})"
        elif action == "add":
            lin = self.linear(addr)
            self.gdb.packet(f"z1,{lin:x},1")              # the stub refuses a duplicate (E22)
            r = self.gdb.packet(f"Z1,{lin:x},1")
            if r != "OK":
                raise ToolError(f"the GDB stub refused the breakpoint ({r})")
            self.gdb.bps[lin] = self.label(lin) or str(addr)
            self.gdb.save()
            out = f"breakpoint at {lin:#07x} ({self.gdb.bps[lin]})"
        elif action == "remove":
            lin = self.linear(addr)
            self.gdb.packet(f"z1,{lin:x},1")
            self.gdb.bps.pop(lin, None)
            self.gdb.save()
            out = f"removed {lin:#07x}"
        elif action == "clear":
            for lin in list(self.gdb.bps):
                self.gdb.packet(f"z1,{lin:x},1")
            for t, lin in list(self.gdb.watches):
                self.gdb.packet(f"z{t},{lin:x},1")
            self.gdb.bps.clear()
            self.gdb.watches.clear()
            self.gdb.save()
            out = "all breakpoints removed"
        else:
            raise ToolError("action: add, remove, clear or list")
        if was_running:
            self.go()                            # it was running: let it run on
        return out

    def stop_reason(self, r):
        """the stub's stop reply in words ("T05watch:449;..."); "" when it only did what the pause asked for"""
        m = re.search(r"(r|a|)watch:([0-9A-Fa-f]+);", r)
        if m:
            lin = int(m[2], 16)
            does = {"": "written", "r": "read", "a": "read or written"}[m[1]]
            return f"{at_chips.NAMES.get(lin) or self.label(lin) or 'memory'} ({lin:#07x}) is {does}"
        return "breakpoint" if "break:" in r else "" if r.startswith("T02") else r[:3]

    def go(self):
        """continue; first over a breakpoint at the current address (it would stop again at once)"""
        lin = int(self.regs()["linear_pc"], 16)
        if lin in self.gdb.bps:
            self.gdb.packet(f"z1,{lin:x},1")
            self.gdb.resume(step=True)
            self.gdb.wait_stop(5)
            self.gdb.packet(f"Z1,{lin:x},1")
        self.gdb.resume()
        # the continue takes effect when 86Box next runs the CPU; keys sent before that are lost
        for _ in range(40):                       # up to 2 s of real time
            if self.at.cmd("step 5").get("stopped") != "debugger":
                break
            time.sleep(0.05)

    def t_continue(self):
        if not self.gdb.s:
            return "the debugger is not connected: the machine runs freely"
        if self.gdb.waiting:
            return "already running"
        self.go()
        return "running"

    def t_pause(self):
        self.gdb.connect()
        if self.gdb.waiting:
            self.gdb.interrupt()
            self.gdb.wait_stop(5)
        return self.regs()

    def t_step(self, count=1, over=False):
        self.gdb.connect()
        if self.gdb.waiting:
            raise ToolError("the machine is running: pause first")
        for _ in range(int(count)):
            lin = int(self.regs()["linear_pc"], 16)
            n = call_length(self.at.read(lin, 8)) if over else 0
            if n:
                if not self.run_to(lin + n):
                    return {"note": "the call did not return within 5 s - paused", **self.regs()}
                continue
            on_bp = lin in self.gdb.bps
            if on_bp:
                self.gdb.packet(f"z1,{lin:x},1")
            self.gdb.resume(step=True)
            done = self.gdb.wait_stop(5)
            if on_bp:
                self.gdb.packet(f"Z1,{lin:x},1")
            if done is None:
                raise ToolError("the step did not finish")
        return self.regs()

    def run_to(self, lin):
        """runs to an address (or a breakpoint before it); False: not there after 5 s, stopped where it is"""
        had = lin in self.gdb.bps
        if not had:
            self.gdb.packet(f"z1,{lin:x},1")
            if self.gdb.packet(f"Z1,{lin:x},1") != "OK":
                raise ToolError("the GDB stub refused the breakpoint after the call")
        here = int(self.regs()["linear_pc"], 16)
        if here in self.gdb.bps:                 # a breakpoint on the call itself would stop again at once
            self.gdb.packet(f"z1,{here:x},1")
            self.gdb.resume(step=True)
            self.gdb.wait_stop(5)
            self.gdb.packet(f"Z1,{here:x},1")
        self.gdb.resume()                        # not go(): it waits up to 2 s when the call is back at once
        stopped = self.t_wait_for_stop(5000)["stopped"]
        if not stopped:
            self.gdb.interrupt()
            self.gdb.wait_stop(5)
        if not had:
            self.gdb.packet(f"z1,{lin:x},1")
        return stopped

    def t_wait_for_stop(self, timeout_ms=10000):
        if not self.gdb.s:
            raise ToolError("no breakpoint set (the debugger is not connected)")
        # the CPU only runs while 86Box's emulation loop runs: give it time in steps
        end = time.time() + int(timeout_ms) / 1000
        while time.time() < end:
            r = self.gdb.wait_stop(0.2)
            if r == "not running under the debugger":
                return {"stopped": True, "note": "already stopped", **self.regs()}
            if r is not None:
                regs = self.regs()
                lin = int(regs["linear_pc"], 16)
                why = self.stop_reason(r)
                if " is " in why:
                    why += self.writer(r, regs)
                return {"stopped": True, "reason": f"breakpoint {self.gdb.bps[lin]}" if lin in self.gdb.bps else why or "paused",
                        **({"watch": why} if " is " in why else {}), **regs}
        return {"stopped": False, "note": "timed out; still running"}

    def t_load_map(self, map_path, exe_path=None):
        self.syms = read_map(map_path)
        self.map_path = os.path.abspath(map_path)
        exe = exe_path or re.sub(r"\.map$", ".EXE", map_path, flags=re.I)
        self.exe_path = os.path.abspath(exe) if os.path.exists(exe) else None
        self.load_seg = None
        return f"{len(self.syms)} symbols from {map_path}" + \
            (f", program {self.exe_path}" if self.exe_path else " (no EXE found next to it)")

    def t_find_program(self, exe_path=None):
        exe = exe_path or self.exe_path
        if not exe:
            raise ToolError("which EXE? give exe_path or load_map first")
        seg = find_image(self.at, exe)
        if seg is None:
            return "not in memory (is it running?)"
        self.load_seg, self.exe_path = seg, os.path.abspath(exe)
        return f"{os.path.basename(exe)} is loaded at segment {seg:04X} (PSP {seg - 0x10:04X})"

    def t_set_load_segment(self, segment):
        self.load_seg = int(str(segment), 16)
        return f"load segment {self.load_seg:04X}"

    def t_dos_memory(self):
        return [{"mcb": f"{s:04X}", "owner": f"{o:04X}" + (" (free)" if o == 0 else ""),
                 "paragraphs": f"{n:04X}", "kb": round(n * 16 / 1024, 1), "last": last}
                for s, o, n, last in mcb_chain(self.at)]

    def t_run_program(self, command, map_path=None, breakpoints=None, timeout_ms=30000):
        """types the command, then runs in 5 ms steps until DOS has given the program its memory
        block (a block owned by its own PSP that was not there before): its image goes to PSP+10h.
        That is before DOS reads the program from the disk, so the breakpoints are in place in time."""
        if map_path:
            self.t_load_map(map_path)
        before = mcb_chain(self.at)
        self.mcb_start = before[0][0]
        known = {(seg, owner) for seg, owner, _, _ in before}
        self.at.type(command.rstrip("\n") + "\n")
        psp, left = None, 20000
        while psp is None and left > 0:
            self.at.cmd("step 5")
            left -= 5
            for seg, owner, size, _ in mcb_chain(self.at, self.mcb_start):
                if owner == seg + 1 and (seg, owner) not in known:
                    psp = owner
        if psp is None:
            raise ToolError("no new program appeared in DOS's memory within 20 s (typed correctly?)")
        self.load_seg = psp + 0x10
        set_ = [self.t_breakpoint("add", b) for b in (breakpoints or [])]
        out = {"psp": f"{psp:04X}", "load_segment": f"{self.load_seg:04X}", "breakpoints": set_}
        if breakpoints:
            stop = self.t_wait_for_stop(timeout_ms)
            out["stop"] = stop
            if self.exe_path and stop.get("stopped"):
                out["image_check"] = "the EXE's code is at the load segment" \
                    if image_at(self.at, self.exe_path, self.load_seg) else \
                    "the EXE's code is NOT at the load segment: use find_program"
        return out

    def t_fujinet_log(self, lines=40):
        if not os.path.exists(FN_LOG):
            return "no FujiNet-PC log (make mcp starts FujiNet-PC and writes it)"
        with open(FN_LOG, errors="replace") as f:
            return "".join(f.readlines()[-int(lines):])

    def t_quit(self):
        self.gdb.close()
        try:
            self.at.cmd("quit")
        except ToolError:
            pass                                  # 86Box closes the socket as it goes
        self.at.f = None
        self.gdb.s = None
        return "86Box is closing (FujiNet-PC stops with it)"

    def t_reset(self, kind="hard"):
        self.at.cmd("reset hard" if kind == "hard" else "reset cad")
        return f"reset ({kind}); DOS boots in about a minute: wait_for_text 'B:\\>' 180000"


S = {"type": "string"}
I = {"type": "integer"}
TOOLS = [
    ("status", "The AT: emulated time, frames, held/paused, debugger state, breakpoints, program.", {}, []),
    ("screen_text", "The text screen (CGA text mode) as lines.", {}, []),
    ("screenshot", "The screen as a PNG image (also saved; default build/mcp-shot.png).", {"path": S}, []),
    ("type_text", "Types on the AT's keyboard; \\n is Enter. Letters, digits, space and "
     "!\"#$%&'()*+,-./:;<=>?@\\_| .", {"text": S}, ["text"]),
    ("press_key", "One key: enter esc space tab backspace up down left right home end pgup pgdn ins "
     "del ctrl alt shift f1-f10, a character, or a set-1 scan code (0x1c). action: press, down or up.",
     {"key": S, "action": S}, ["key"]),
    ("run_ms", "Runs the AT for ms milliseconds of emulated time.", {"ms": I}, []),
    ("wait_for_text", "Runs until text is on the screen (at most timeout_ms of emulated time).",
     {"text": S, "timeout_ms": I}, ["text"]),
    ("registers", "CPU registers, the linear PC and, with a map, the function it is in.", {}, []),
    ("read_memory", "Memory as a hex dump. addr: segment:offset in hex (1234:0010), linear (0x12340) "
     "or a name from the map (main, network_open).", {"addr": S, "length": I}, ["addr"]),
    ("disassemble", "Disassembles 8086/286 code (real mode, Intel syntax; default: at the program counter): linear address, bytes, "
     "instruction; jumps and calls show the linear address they go to, with the map's name.", {"addr": S, "count": I}, []),
    ("set_register", "Sets a register or a flag (0 or 1) while the CPU stands still. pc takes a linear address or a map name in the code "
     "segment of now.", {"name": {"type": "string", "enum": ["pc", *Session.REGS, *Session.FLAGS]}, "value": S}, ["name", "value"]),
    ("chips", "What is in the chips, with its meaning (JSON): the BIOS's variables of the picture, the CGA's 6845, timer and speaker, the "
     "interrupt masks, COM1. Only ports whose reading changes nothing are read; a running CPU is stopped for a moment.", {}, []),
    ("write_memory", "Writes hex bytes at addr (forms as read_memory).", {"addr": S, "hex": S},
     ["addr", "hex"]),
    ("breakpoint", "Hardware breakpoints through 86Box's GDB stub. action: add, remove, clear, list; "
     "addr as read_memory; watch (read:ADDR, write:ADDR, access:ADDR, or FIRST-LAST, up to 16 bytes) stops when memory is read or written there.",
     {"action": S, "addr": S, "watch": S}, ["action"]),
    ("wait_for_stop", "Waits until a breakpoint stops the CPU (real time, timeout_ms); returns the "
     "registers.", {"timeout_ms": I}, []),
    ("continue", "Lets the CPU run on after a stop.", {}, []),
    ("pause", "Stops the CPU (through the debugger) and returns the registers.", {}, []),
    ("step", "Executes count instructions (CPU must be stopped); over: a call, int or rep string instruction runs to "
     "the next instruction.", {"count": I, "over": {"type": "boolean"}}, []),
    ("load_map", "Reads a Watcom map file (build/samples/NETTEST.map) for C names; the EXE next to it "
     "is used to find the program in memory.", {"map_path": S, "exe_path": S}, ["map_path"]),
    ("run_program", "Starts a DOS program at the prompt with breakpoints set before it runs: types "
     "the command, watches DOS's memory blocks until the program's own block appears (its load "
     "segment), sets the breakpoints (map names) before DOS has read it from the disk, and waits "
     "for the first stop. Example: command NETTEST, map_path "
     "build/samples/NETTEST.map, breakpoints [network_open].",
     {"command": S, "map_path": S, "breakpoints": {"type": "array", "items": S}, "timeout_ms": I},
     ["command"]),
    ("find_program", "Finds a running program's EXE image in memory and sets the load segment.",
     {"exe_path": S}, []),
    ("set_load_segment", "Sets the program's load segment (hex) for map names.", {"segment": S},
     ["segment"]),
    ("dos_memory", "DOS's memory control blocks (owner, size): where programs are.", {}, []),
    ("fujinet_log", "The last lines of FujiNet-PC's log (what the FujiNet on COM1 did).",
     {"lines": I}, []),
    ("quit", "Closes 86Box (ends make mcp).", {}, []),
    ("reset", "Resets the AT: hard (power cycle) or cad (Ctrl+Alt+Del).", {"kind": S}, []),
]


def serve():
    sess = Session()
    out = sys.stdout

    def send(msg):
        out.write(json.dumps(msg) + "\n")
        out.flush()

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        mid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
        if mid is None:
            continue                              # notifications
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "pc-at", "version": "0.1"},
                "instructions": "The kit's IBM AT (286, CGA, FreeDOS, FujiNet-PC on COM1) in 86Box. "
                "Start it first with make mcp in the PC kit. DOS boots in about a minute: "
                "wait_for_text 'B:\\>' 180000. For C names: load_map or run_program with map_path."}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [
                {"name": n, "description": d,
                 "inputSchema": {"type": "object", "properties": p, "required": r}}
                for n, d, p, r in TOOLS]}})
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            try:
                res = getattr(sess, "t_" + name)(**args)
                content = res if isinstance(res, list) and res and isinstance(res[0], dict) \
                    and "type" in res[0] else [{"type": "text", "text": res if isinstance(res, str)
                                                else json.dumps(res, indent=1)}]
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": content}})
            except ToolError as e:
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": str(e)}], "isError": True}})
            except Exception as e:                # a bug here should not end the session
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
    sess.gdb.close()                              # the agent has gone: leave the machine running


if __name__ == "__main__":
    serve()
