#!/usr/bin/env python3
"""x86dis.py - a small disassembler for the 8086, 80186 and 80286 in real mode (Intel syntax), for at_mcp.py.

    dis(rd, lin, ip)     -> an instruction: .n bytes, .text, .mem = (segment register, offset, size) of the memory it uses,
                            .writes / .reads whether it stores or loads there, .target = the offset a jump or call goes to
rd(linear address) gives a byte; ip is the offset of the instruction in its code segment. Memory offsets need the registers:
Insn.address(regs). Opcodes: IBM PC AT Technical Reference 6280070, section 6 (PDF p. 371-389); compared with GNU objdump
(python3 tools/x86dis.py: every opening of two bytes, about 10 seconds). Protected mode and the coprocessor's instructions
are only named by their length ("esc", "(0f xx)").
"""
R8 = "al cl dl bl ah ch dh bh".split()
R16 = "ax cx dx bx sp bp si di".split()
SEG = "es cs ss ds".split()
ALU = "add or adc sbb and sub xor cmp".split()
TURN = "rol ror rcl rcr shl shr shl sar".split()         # /6 is SHL's twin
COND = "o no b ae e ne be a s ns p np l ge le g".split()
BASE = (("bx", "si"), ("bx", "di"), ("bp", "si"), ("bp", "di"), ("si",), ("di",), ("bp",), ("bx",))
ONE = {0x27: "daa", 0x2F: "das", 0x37: "aaa", 0x3F: "aas", 0x60: "pusha", 0x61: "popa", 0x90: "nop", 0x98: "cbw", 0x99: "cwd", 0x9B: "wait",
       0x9C: "pushf", 0x9D: "popf", 0x9E: "sahf", 0x9F: "lahf", 0xC3: "ret", 0xC9: "leave", 0xCB: "retf", 0xCC: "int 3", 0xCE: "into",
       0xCF: "iret", 0xD6: "salc", 0xD7: "xlat", 0xF1: "int1", 0xF4: "hlt", 0xF5: "cmc", 0xF8: "clc", 0xF9: "stc", 0xFA: "cli", 0xFB: "sti",
       0xFC: "cld", 0xFD: "std"}
STRING = {0x6C: "ins", 0x6E: "outs", 0xA4: "movs", 0xA6: "cmps", 0xAA: "stos", 0xAC: "lods", 0xAE: "scas"}


def h(v):
    return str(v) if v < 10 else f"0x{v:x}"


class Insn:
    def __init__(self):
        self.n, self.text, self.mem, self.reads, self.writes, self.target, self.string = 0, "", None, False, False, None, False

    def address(self, regs):
        """the linear address of its memory with these registers (names in lower case), or None"""
        if not self.mem:
            return None
        seg, base, disp, _ = self.mem
        return (regs[seg] * 16 + ((sum(regs[r] for r in base) + disp) & 0xFFFF)) & 0xFFFFF


def dis(rd, lin, ip=0):
    o, p, seg, rep, lock = Insn(), 0, None, "", ""

    def b():
        nonlocal p
        p += 1
        return rd(lin + p - 1)

    def w():
        return b() | b() << 8

    def s8():
        v = b()
        return v - 256 if v > 127 else v

    def rel(d):
        o.target = (ip + p + d) & 0xFFFF
        return f"0x{o.target:04x}"

    def modrm(size, show=True):
        """-> (the middle three bits, the operand's text)"""
        m = b()
        mod, rm = m >> 6, m & 7
        if mod == 3:
            return m >> 3 & 7, (R8 if size == 1 else R16)[rm]
        base = BASE[rm]
        if mod == 0 and rm == 6:
            base, disp = (), w()
        else:
            disp = s8() if mod == 1 else w() if mod == 2 else 0
            disp = disp - 65536 if mod == 2 and disp > 32767 else disp
        return m >> 3 & 7, memory(base, disp, size, show)

    def memory(base, disp, size, show=True):
        s = seg or ("ss" if "bp" in base else "ds")
        o.mem = (s, base, disp & 0xFFFF, size)
        inside = "+".join(base) + ("" if base and not disp else f"0x{disp:04x}" if not base else ("+" if disp > 0 else "-") + h(abs(disp)))
        return f"{ {1: 'byte ', 2: 'word ', 4: 'dword '}.get(size, '') if show else ''}[{seg + ':' if seg else ''}{inside}]"

    def uses(reads, writes):
        o.reads, o.writes = bool(o.mem) and reads, bool(o.mem) and writes

    while True:
        op = b()
        if op in (0x26, 0x2E, 0x36, 0x3E):
            seg = SEG[op >> 3 & 3]
        elif op in (0xF2, 0xF3):
            rep = "repne " if op == 0xF2 else "rep "
        elif op == 0xF0:
            lock = "lock "
        else:
            break
        if p > 6:
            o.n, o.text = 1, f"(prefix {rd(lin):02x})"
            return o
    size = 1 + (op & 1)
    imm = b if size == 1 else w
    acc = "al" if size == 1 else "ax"
    regs = R8 if size == 1 else R16
    t = None
    if op < 0x40 and op & 7 < 6:
        name = ALU[op >> 3]
        if op & 7 < 4:
            r, x = modrm(size, False)
            t = f"{name} {regs[r]},{x}" if op & 2 else f"{name} {x},{regs[r]}"
            uses(True, not op & 2 and name != "cmp")
        else:
            t = f"{name} {acc},{h(imm())}"
    elif op in (0x06, 0x0E, 0x16, 0x1E, 0x07, 0x17, 0x1F):
        t = f"{'pop' if op & 1 else 'push'} {SEG[op >> 3]}"
    elif op == 0x0F:
        x = b()
        if x in (0x00, 0x01, 0x02, 0x03):
            modrm(2)
            o.mem = None
        t = "clts" if x == 6 else f"(0f {x:02x})"
    elif op in ONE:
        t = ONE[op]
    elif op < 0x60:
        t = f"{('inc', 'dec', 'push', 'pop')[(op >> 3) - 8]} {R16[op & 7]}"
    elif op == 0x62:
        r, x = modrm(2, False)
        t = f"bound {R16[r]},{x}"
        uses(True, False)
    elif op == 0x63:
        r, x = modrm(2, False)
        t = f"arpl {x},{R16[r]}"
        uses(True, True)
    elif op in (0x68, 0x6A):
        t = f"push {h(w() if op == 0x68 else s8() & 0xFFFF)}"
    elif op in (0x69, 0x6B):
        r, x = modrm(2, False)
        t = f"imul {R16[r]},{x},{h(w() if op == 0x69 else s8() & 0xFFFF)}"
        uses(True, False)
    elif op & 0xFE in STRING:
        name = STRING[op & 0xFE]
        o.string = True
        if rep == "rep " and name in ("cmps", "scas"):
            rep = "repe "
        t = name + "bw"[size - 1]
        if seg and name in ("outs", "movs", "cmps", "lods"):
            t = f"{seg} {t}"
        o.reads, o.writes = name not in ("ins", "stos"), name in ("ins", "movs", "stos")
        t, rep = rep + t, ""
    elif 0x70 <= op < 0x80:
        t = f"j{COND[op & 15]} {rel(s8())}"
    elif 0x80 <= op < 0x84:
        r, x = modrm(size)
        v = w() if op == 0x81 else b() if op != 0x83 else s8() & 0xFFFF
        t = f"{ALU[r]} {x},{h(v)}"
        uses(True, r != 7)
    elif op in (0x84, 0x85, 0x86, 0x87):
        r, x = modrm(size, False)
        t = f"{'test' if op < 0x86 else 'xchg'} {x},{regs[r]}"
        uses(True, op > 0x85)
    elif 0x88 <= op < 0x8C:
        r, x = modrm(size, False)
        t = f"mov {regs[r]},{x}" if op & 2 else f"mov {x},{regs[r]}"
        uses(bool(op & 2), not op & 2)
    elif op in (0x8C, 0x8E):
        r, x = modrm(2, False)
        if r < 4:
            t = f"mov {SEG[r]},{x}" if op == 0x8E else f"mov {x},{SEG[r]}"
            uses(op == 0x8E, op == 0x8C)
    elif op == 0x8D:
        r, x = modrm(2, False)
        t = f"lea {R16[r]},{x}"
        o.mem = None
    elif op == 0x8F:
        r, x = modrm(2)
        t = f"pop {x}" if r == 0 else None
        uses(False, True)
    elif 0x91 <= op < 0x98:
        t = f"xchg ax,{R16[op & 7]}"
    elif op in (0x9A, 0xEA):
        off = w()
        t = f"{'call' if op == 0x9A else 'jmp'} 0x{w():04x}:0x{off:04x}"
    elif 0xA0 <= op < 0xA4:
        x = memory((), w(), size, False)
        t = f"mov {x},{acc}" if op & 2 else f"mov {acc},{x}"
        uses(not op & 2, bool(op & 2))
    elif op in (0xA8, 0xA9):
        t = f"test {acc},{h(imm())}"
    elif 0xB0 <= op < 0xC0:
        t = f"mov {R8[op & 7]},{h(b())}" if op < 0xB8 else f"mov {R16[op & 7]},{h(w())}"
    elif op in (0xC0, 0xC1, 0xD0, 0xD1, 0xD2, 0xD3):
        r, x = modrm(size)
        t = f"{TURN[r]} {x},{h(b()) if op < 0xD0 else 1 if op < 0xD2 else 'cl'}"
        uses(True, True)
    elif op in (0xC2, 0xCA):
        t = f"{'ret' if op == 0xC2 else 'retf'} {h(w())}"
    elif op in (0xC4, 0xC5):
        r, x = modrm(4, False)
        t = f"{'les' if op == 0xC4 else 'lds'} {R16[r]},{x}" if o.mem else None
        uses(True, False)
    elif op in (0xC6, 0xC7):
        r, x = modrm(size)
        v = imm()
        t = f"mov {x},{h(v)}" if r == 0 else None
        uses(False, True)
    elif op == 0xC8:
        v = w()
        t = f"enter {h(v)},{h(b())}"
    elif op == 0xCD:
        t = f"int 0x{b():02x}"
    elif op in (0xD4, 0xD5):
        v = b()
        t = ("aam" if op == 0xD4 else "aad") + ("" if v == 10 else f" {h(v)}")
    elif 0xD8 <= op < 0xE0:
        r, x = modrm(0)
        t = f"esc {(op & 7) << 3 | r},{x}"
        o.mem = None
    elif 0xE0 <= op < 0xE4:
        t = f"{('loopne', 'loope', 'loop', 'jcxz')[op & 3]} {rel(s8())}"
    elif op & 0xF4 == 0xE4 and op < 0xF0:
        port = "dx" if op & 8 else h(b())
        t = f"out {port},{acc}" if op & 2 else f"in {acc},{port}"
    elif op in (0xE8, 0xE9):
        t = f"{'call' if op == 0xE8 else 'jmp'} {rel(w())}"
    elif op == 0xEB:
        t = f"jmp {rel(s8())}"
    elif op in (0xF6, 0xF7):
        r, x = modrm(size)
        t = f"test {x},{h(imm())}" if r < 2 else f"{('not', 'neg', 'mul', 'imul', 'div', 'idiv')[r - 2]} {x}"
        uses(True, r in (2, 3))
    elif op in (0xFE, 0xFF):
        r, x = modrm(size if op == 0xFE or rd(lin + p) >> 3 & 7 not in (3, 5) else 4)
        if op == 0xFE and r > 1 or r == 7 or r in (3, 5) and not o.mem:
            t = None
        else:
            t = f"{('inc', 'dec', 'call', 'call', 'jmp', 'jmp', 'push')[r]} {x}"
        uses(True, r < 2)
    if t is None:
        o.mem, o.reads, o.writes = None, False, False
        t = f"(no instruction: {op:02x})"
    o.n, o.text = p, lock + (rep if not o.string else "") + t
    if seg and not o.string and f"{seg}:" not in o.text:
        o.text = f"{seg} {o.text}"
    return o


def previous(rd, pc, cs, regs, lin, kind):
    """The instruction before pc that has just written (or read) the byte lin, with the registers after it; None = not to be told.
    Of the openings that end at pc, those count whose memory is there; the longest one has its prefixes."""
    found = None
    for n in range(1, 9):
        i = dis(rd, pc - n, (pc - n - cs * 16) & 0xFFFF)
        if i.n != n:
            continue
        if i.string:                                # SI and DI have moved on (or back)
            size = 2 if rd(pc - 1) & 1 else 1
            d = size if regs["flags"] & 0x400 else -size
            places = ([("es", "di")] if i.writes else []) + ([("ds", "si"), ("es", "di")] if i.reads and "write" not in kind else [])
            hit = any(0 <= lin - ((regs[s] * 16 + ((regs[r] + d) & 0xFFFF)) & 0xFFFFF) < size for s, r in places)
        elif i.mem:
            a = i.address(regs)
            hit = 0 <= lin - a < i.mem[3] and (i.writes if kind == "write" else i.reads if kind == "read" else True)
        else:
            op = rd(pc - n)
            push = 0x50 <= op < 0x58 or op in (0x06, 0x0E, 0x16, 0x1E, 0x9C, 0x68, 0x6A)
            pop = 0x58 <= op < 0x60 or op in (0x07, 0x17, 0x1F, 0x9D)
            sp = regs["ss"] * 16 + regs["sp"]
            hit = push and kind != "read" and 0 <= lin - sp < 2 or pop and kind != "write" and 0 <= lin - (sp - 2) < 2
        if hit:
            found = pc - n
    return found


def _check():
    """compared with GNU objdump: lengths and texts of every opening of two bytes, twice (what follows differs)"""
    import os
    import re
    import subprocess
    import tempfile

    def norm(t):
        t = re.sub(r"\s+", " ", t.lower().split("#")[0].split("<")[0]).strip()
        t = re.sub(r"\b(byte|word|dword|fword) (ptr )?", "", t)
        t = re.sub(r"\b(es|cs|ss|ds):\[", r"[\1:", t)
        t = re.sub(r"(?<!\[)\b(es|cs|ss|ds):(0x[0-9a-f]+)", lambda m: f"[{'' if m[1] == 'ds' else m[1] + ':'}{m[2]}]", t)
        t = re.sub(r"0x0*([0-9a-f]+)", lambda m: str(int(m[1], 16)), t)
        t = re.sub(r"\bx(acquire|release) ", lambda m: "repne " if m[1] == "acquire" else "rep ", t).replace("fwait", "wait")
        t = re.sub(r"\bxchg (\w+),ax$", r"xchg ax,\1", t)
        t = re.sub(r"^((?:es |cs |ss |ds )?)(repz|repnz) ", lambda m: m[1] + {"repz": "rep ", "repnz": "repne "}[m[2]], t)
        for x, y in (("loopnz", "loopne"), ("loopz", "loope"), ("xlat [ds:bx]", "xlat"), ("xlat [es:bx]", "xlat"), ("xlat [cs:bx]", "xlat"), ("xlat [ss:bx]", "xlat"), ("[ds:", "["), ("bnd ret", "repne ret"), ("int3", "int 3"), ("aam 10", "aam"), ("aad 10", "aad")):
            t = t.replace(x, y)
        return t.replace("data16 ", "")
    fill = (bytes((0x34, 0x12, 0x78, 0x56)), bytes((0xF4, 0xFE, 0x05, 0x80)))
    data = b"".join(bytes((i >> 8, i & 255)) + f + b"\x90" * 10 for f in fill for i in range(65536))
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "all.bin"), "wb") as f:
            f.write(data)
        out = subprocess.run(["objdump", "-D", "-b", "binary", "-m", "i8086", "-M", "intel", "--insn-width=16", f.name],
                             capture_output=True, text=True, check=True).stdout
    other = {}
    for m in re.finditer(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*(.*)$", out, re.M):
        other[int(m[1], 16)] = (len(m[2].split()), m[3])
    PRE = b"\x26\x2e\x36\x3e\xf0\xf2\xf3\x64\x65\x66\x67"
    lengths, texts, same, skip = {}, {}, 0, 0
    for k in range(len(data) // 16):
        at = k * 16
        i, x = dis(lambda a: data[a] if a < len(data) else 0, at, at & 0xFFFF), other.get(at)
        if not x or "(bad)" in x[1] or re.search(r"\(|\besc\b|^wait", i.text) or data[at] in PRE and data[at + 1] in PRE + b"\x90\xc2\xc3\xd7":   # GNU: wait and the next as one, prefixes in their own order
            skip += 1
            continue
        if x[0] != i.n:
            lengths.setdefault(data[at], (data[at:at + 8].hex(), i.n, i.text, x))
        elif not i.string and i.target is None and (norm(i.text) != norm(x[1]) or any(
                z in i.text and z.upper() + " PTR" not in x[1] for z in (" byte", " word"))):
            texts.setdefault(data[at], (data[at:at + 8].hex(), norm(i.text), norm(x[1])))
        elif i.target is not None and i.target != int(re.search(r"0x([0-9a-f]+)", x[1])[1], 16) & 0xFFFF:
            texts.setdefault(data[at], (data[at:at + 8].hex(), i.text, x[1]))
        else:
            same += 1
    print(f"{same} the same, {skip} left out (coprocessor, protected mode, no instruction)")
    for what, d in (("length", lengths), ("text", texts)):
        for v in d.values():
            print(what, *v)
    return bool(lengths or texts)


if __name__ == "__main__":
    raise SystemExit(_check())
