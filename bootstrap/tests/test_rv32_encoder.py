"""The RV32 encoder (``مترجم/خلفية/مشفر_ريسك.عين``) against GNU objdump, instruction by instruction.

``مترجم/أدوات/اطبع_ترميز_ريسك.عين`` reads one instruction specification per line (the encoder
function's name and decimal arguments) and prints each 32-bit word as hex.  This module generates a
deterministic set of operand combinations -- every register at least once, immediates at both edges of
their fields, branch and jump displacements at their limits -- writes the words to a flat binary and
disassembles it with ``riscv32-esp-elf-objdump -M no-aliases``, comparing each line with the text the
case was written to mean.  objdump shares no ancestry with this project's notes, which is the point
(M16-أ, W-19).

Skipped when the ESP-IDF RISC-V toolchain is not installed.  ``AIN`` (a compiler executable) builds
the tool directly; without it stage 0 does.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402

TOOL = os.path.join(PROJECT, "مترجم", "أدوات", "اطبع_ترميز_ريسك.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
OBJDUMP = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Arduino15", "packages", "esp32", "tools",
                       "esp-rv32", "2601", "bin", "riscv32-esp-elf-objdump.exe")

REGS = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
        "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6"]
R3 = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and",
      "mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
IMM = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
LOADS = ["lb", "lh", "lw", "lbu", "lhu"]
STORES = ["sb", "sh", "sw"]
SHIFTS = ["slli", "srli", "srai"]
BRANCHES = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
IMM12 = [0, 1, -1, 2047, -2048, 100, -100]


def cases() -> "list[tuple[str, str]]":
    """``(spec line, expected objdump text)``; the pc of case ``i`` is ``4 * i``."""
    out: "list[tuple[str, str]]" = []

    def add(spec: str, text: str) -> None:
        out.append((spec, text))

    triples = [(10, 11, 12), (0, 1, 2), (31, 30, 29), (5, 8, 9), (17, 18, 27)]
    for mn in R3:
        for rd, a, b in triples:
            add("%s %d %d %d" % (mn, rd, a, b), "%s\t%s,%s,%s" % (mn, REGS[rd], REGS[a], REGS[b]))
    for mn in IMM:
        for (rd, a), q in zip([(10, 11), (1, 2), (31, 0), (8, 9), (15, 16), (5, 6), (28, 29)], IMM12):
            add("%s %d %d %d" % (mn, rd, a, q), "%s\t%s,%s,%d" % (mn, REGS[rd], REGS[a], q))
    for mn in SHIFTS:
        for rd, a, n in [(10, 11, 0), (1, 2, 31), (5, 6, 13)]:
            add("%s %d %d %d" % (mn, rd, a, n), "%s\t%s,%s,0x%x" % (mn, REGS[rd], REGS[a], n))
    for mn in LOADS:
        for (rd, base), q in zip([(10, 2), (1, 8), (31, 30), (5, 0)], [0, -2048, 2047, 12]):
            add("%s %d %d %d" % (mn, rd, base, q), "%s\t%s,%d(%s)" % (mn, REGS[rd], q, REGS[base]))
    for mn in STORES:
        for (rs, base), q in zip([(10, 2), (1, 8), (31, 30), (0, 9)], [0, -2048, 2047, 12]):
            add("%s %d %d %d" % (mn, rs, base, q), "%s\t%s,%d(%s)" % (mn, REGS[rs], q, REGS[base]))
    for rd, base, q in [(1, 5, 0), (0, 1, 0), (10, 11, -2048), (31, 2, 2047)]:
        add("jalr %d %d %d" % (rd, base, q), "jalr\t%s,%d(%s)" % (REGS[rd], q, REGS[base]))
    for rd, q in [(10, 0), (1, 1), (31, 0xFFFFF), (5, 0x80000)]:
        add("lui %d %d" % (rd, q), "lui\t%s,0x%x" % (REGS[rd], q))
        add("auipc %d %d" % (rd, q), "auipc\t%s,0x%x" % (REGS[rd], q))
    for mn in BRANCHES:
        for (a, b), q in zip([(10, 11), (0, 1), (31, 30), (5, 8)], [8, -4096, 4094, -2]):
            add("%s %d %d %d" % (mn, a, b, q), "%s\t%s,%s,TARGET%d" % (mn, REGS[a], REGS[b], q))
    for rd, q in [(1, 0), (0, 1048574), (10, -1048576), (5, -2)]:
        add("jal %d %d" % (rd, q), "jal\t%s,TARGET%d" % (REGS[rd], q))
    add("ecall", "ecall")
    add("ebreak", "ebreak")
    for mn in ["csrrw", "csrrs", "csrrc"]:
        for rd, csr, rs, name in [(10, 0x300, 11, "mstatus"), (0, 0x305, 5, "mtvec"), (10, 0x342, 0, "mcause"), (5, 0x304, 6, "mie")]:
            add("%s %d %d %d" % (mn, rd, csr, rs), "%s	%s,%s,%s" % (mn, REGS[rd], name, REGS[rs]))
    add("mret", "mret")
    add("wfi", "wfi")
    return out


LINE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)$")


class Rv32Encoder(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _tool: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(OBJDUMP):
            raise unittest.SkipTest("مفيش riscv32-esp-elf-objdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-rv32enc-", ignore_cleanup_errors=True)
        tool = os.path.join(cls._tmp.name, "tool.exe")
        compiler = os.environ.get("AIN")
        if compiler:
            done = subprocess.run([compiler, "ابني", TOOL, "--مكتبة", LIBRARY, "--ناتج", tool],
                                  capture_output=True, timeout=600)
            ok, text = done.returncode == 0 and os.path.exists(tool), done.stderr.decode("utf-8", "replace")
        else:
            ok, text = stage0_build(TOOL, tool)
        if not ok:
            raise AssertionError("الأداة ما اتبنتش:\n" + text[:3000])
        cls._tool = tool

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_objdump_reads_back_what_was_meant(self) -> None:
        assert self._tmp and self._tool
        cs = cases()
        spec = os.path.join(self._tmp.name, "specs.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("\n".join(s for s, _ in cs) + "\n")
        words = subprocess.run([self._tool, spec], capture_output=True, timeout=120, check=True).stdout.split()
        self.assertEqual(len(words), len(cs))
        binary = os.path.join(self._tmp.name, "words.bin")
        with open(binary, "wb") as handle:
            for w in words:
                handle.write(struct.pack("<I", int(w, 16)))
        dump = subprocess.run([OBJDUMP, "-D", "-b", "binary", "-m", "riscv:rv32", "-M", "no-aliases", binary],
                              capture_output=True, timeout=120, check=True).stdout.decode()
        got = {}
        for line in dump.splitlines():
            m = LINE.match(line)
            if m:
                got[int(m.group(1), 16)] = (m.group(2), m.group(3).strip())
        bad = []
        for i, (s, want) in enumerate(cs):
            pc = 4 * i
            if "TARGET" in want:
                disp = int(want.split("TARGET")[1])
                want = want.split("TARGET")[0] + "0x%x" % ((pc + disp) & 0xFFFFFFFF)
            have = got.get(pc, ("", "(missing)"))[1]
            have = re.sub(r"\s+", "\t", have.split(" #")[0].strip(), count=1)
            if have != want:
                bad.append("%s: want %r got %r (%s)" % (s, want, have, words[i].decode()))
        self.assertEqual(bad, [], "\n".join(bad[:40]))
        print("\nRV32: %d تعليمة اتفق عليها objdump" % len(cs))


if __name__ == "__main__":
    unittest.main()
