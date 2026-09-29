"""The RISC-V encoder (``مترجم/خلفية/مشفر_ريسك.عين``) under RV64, against ``llvm-mc``, word by word (ق-١٠).

``مترجم/أدوات/اطبع_ترميز_ريسك.عين`` reads one instruction specification per line (the encoder
function's name and decimal arguments) and prints each 32-bit word as hex.  This module generates
operand combinations for every RV64I/RV64M instruction the encoder knows -- the RV32 base (which
RV64 keeps, with ``slli``/``srli``/``srai`` widened to 6-bit amounts) plus ``ld``/``lwu``/``sd`` and
the ``*w`` word family -- and hands the words to ``llvm-mc --disassemble --triple=riscv64 -M
no-aliases``, comparing each line with the text the case was written to mean.  LLVM shares no
ancestry with this project's notes.

Skipped when ``llvm-mc`` is not installed (Homebrew's ``llvm`` on the Mac).  ``AIN`` (a compiler
executable built from these sources) builds the tool; without it stage 0 does.
"""

from __future__ import annotations

import os
import re
import shutil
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


def llvm_mc() -> "str | None":
    for candidate in ("/opt/homebrew/opt/llvm/bin/llvm-mc", "/usr/local/opt/llvm/bin/llvm-mc"):
        if os.path.isfile(candidate):
            return candidate
    return shutil.which("llvm-mc")


REGS = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
        "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6"]
R3 = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and",
      "mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu",
      "addw", "subw", "sllw", "srlw", "sraw", "mulw", "divw", "divuw", "remw", "remuw"]
IMM = ["addi", "slti", "sltiu", "xori", "ori", "andi", "addiw"]
LOADS = ["lb", "lh", "lw", "lbu", "lhu", "lwu", "ld"]
STORES = ["sb", "sh", "sw", "sd"]
# (spec name, mnemonic, largest amount)
SHIFTS = [("slli", "slli", 31), ("srli", "srli", 31), ("srai", "srai", 31),
          ("slli64", "slli", 63), ("srli64", "srli", 63), ("srai64", "srai", 63),
          ("slliw", "slliw", 31), ("srliw", "srliw", 31), ("sraiw", "sraiw", 31)]
BRANCHES = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
IMM12 = [0, 1, -1, 2047, -2048, 100, -100]


def cases() -> "list[tuple[str, str]]":
    """``(spec line, expected llvm-mc text)`` with every number in decimal."""
    out: "list[tuple[str, str]]" = []

    def add(spec: str, text: str) -> None:
        out.append((spec, text))

    triples = [(10, 11, 12), (0, 1, 2), (31, 30, 29), (5, 8, 9), (17, 18, 27)]
    for mn in R3:
        for rd, a, b in triples:
            add("%s %d %d %d" % (mn, rd, a, b), "%s %s, %s, %s" % (mn, REGS[rd], REGS[a], REGS[b]))
    for mn in IMM:
        for (rd, a), q in zip([(10, 11), (1, 2), (31, 0), (8, 9), (15, 16), (5, 6), (28, 29)], IMM12):
            add("%s %d %d %d" % (mn, rd, a, q), "%s %s, %s, %d" % (mn, REGS[rd], REGS[a], q))
    for spec, mn, top in SHIFTS:
        for rd, a, n in [(10, 11, 0), (1, 2, top), (5, 6, 13), (31, 30, top // 2 + 1)]:
            add("%s %d %d %d" % (spec, rd, a, n), "%s %s, %s, %d" % (mn, REGS[rd], REGS[a], n))
    for mn in LOADS:
        for (rd, base), q in zip([(10, 2), (1, 8), (31, 30), (5, 0)], [0, -2048, 2047, 12]):
            add("%s %d %d %d" % (mn, rd, base, q), "%s %s, %d(%s)" % (mn, REGS[rd], q, REGS[base]))
    for mn in STORES:
        for (rs, base), q in zip([(10, 2), (1, 8), (31, 30), (0, 9)], [0, -2048, 2047, 12]):
            add("%s %d %d %d" % (mn, rs, base, q), "%s %s, %d(%s)" % (mn, REGS[rs], q, REGS[base]))
    for rd, base, q in [(1, 5, 0), (0, 1, 0), (10, 11, -2048), (31, 2, 2047)]:
        add("jalr %d %d %d" % (rd, base, q), "jalr %s, %d(%s)" % (REGS[rd], q, REGS[base]))
    for rd, q in [(10, 0), (1, 1), (31, 0xFFFFF), (5, 0x80000)]:
        add("lui %d %d" % (rd, q), "lui %s, %d" % (REGS[rd], q))
        add("auipc %d %d" % (rd, q), "auipc %s, %d" % (REGS[rd], q))
    for mn in BRANCHES:
        for (a, b), q in zip([(10, 11), (0, 1), (31, 30), (5, 8)], [8, -4096, 4094, -2]):
            add("%s %d %d %d" % (mn, a, b, q), "%s %s, %s, %d" % (mn, REGS[a], REGS[b], q))
    for rd, q in [(1, 0), (0, 1048574), (10, -1048576), (5, -2)]:
        add("jal %d %d" % (rd, q), "jal %s, %d" % (REGS[rd], q))
    add("ecall", "ecall")
    add("ebreak", "ebreak")
    for mn in ["csrrw", "csrrs", "csrrc"]:
        for rd, csr, rs, name in [(10, 0x300, 11, "mstatus"), (0, 0x305, 5, "mtvec"), (10, 0x342, 0, "mcause"),
                                  (5, 0x304, 6, "mie")]:
            add("%s %d %d %d" % (mn, rd, csr, rs), "%s %s, %s, %s" % (mn, REGS[rd], name, REGS[rs]))
    add("mret", "mret")
    add("wfi", "wfi")
    return out


def normalise(text: str) -> str:
    text = text.split("#")[0].strip()
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"0x[0-9a-fA-F]+", lambda m: str(int(m.group(0), 16)), text)


class Rv64Encoder(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _tool: "str | None" = None
    _mc: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._mc = llvm_mc()
        if cls._mc is None:
            raise unittest.SkipTest("مفيش llvm-mc")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-rv64enc-", ignore_cleanup_errors=True)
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

    def test_llvm_reads_back_what_was_meant(self) -> None:
        assert self._tmp and self._tool and self._mc
        cs = cases()
        spec = os.path.join(self._tmp.name, "specs.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("\n".join(s for s, _ in cs) + "\n")
        done = subprocess.run([self._tool, spec], capture_output=True, timeout=120)
        words = done.stdout.split()
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        self.assertEqual(len(words), len(cs))
        hexes = []
        for w in words:
            v = int(w, 16)
            hexes.append(" ".join("0x%02x" % ((v >> (8 * k)) & 0xFF) for k in range(4)))
        dump = subprocess.run([self._mc, "--disassemble", "--triple=riscv64", "-mattr=+m", "-M", "no-aliases"],
                              input="\n".join(hexes) + "\n", capture_output=True, text=True, timeout=120)
        got = [normalise(line) for line in dump.stdout.splitlines()
               if line.strip() and not line.strip().startswith(".text")]
        self.assertEqual(len(got), len(cs), dump.stderr[:2000])
        bad = []
        for (s, want), have, w in zip(cs, got, words):
            if have != want:
                bad.append("%s: want %r got %r (%s)" % (s, want, have, w.decode()))
        self.assertEqual(bad, [], "\n".join(bad[:40]))
        print("\nRV64: %d تعليمة اتفق عليها llvm-mc" % len(cs))

    def test_li64_reaches_every_value(self) -> None:
        """``li`` for a 64-bit value: the words ``llvm-mc`` reads back, executed by hand, give the value."""
        assert self._tmp and self._tool and self._mc
        values = [0, 1, -1, 2047, -2048, 2048, -2049, 0x7FFFF7FF, 0x7FFFF800, 0x7FFFFFFF, -0x80000000,
                  0x80000000, 0xFFFFFFFF, 0x100000000, 0x123456789ABCDEF0, -0x123456789ABCDEF0,
                  0x7FFFFFFFFFFFFFFF, -0x8000000000000000, 0x5555555555555555, 0x0101010101010101,
                  0x88000000, 0x80000000_00000000 - 1, 1 << 40, -(1 << 40), 0xFFF, 0x800, 0x7FF_FFFF_F800]
        values = [v - (1 << 64) if v >= (1 << 63) else v for v in values]
        spec = os.path.join(self._tmp.name, "li.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("\n".join("li64 10 %d" % v for v in values) + "\n")
        done = subprocess.run([self._tool, spec], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        lines = done.stdout.decode().split()
        self.assertEqual(len(lines), len(values))
        bad = []
        for v, line in zip(values, lines):
            words = [int(w, 16) for w in line.split(",")]
            hexes = "\n".join(" ".join("0x%02x" % ((w >> (8 * k)) & 0xFF) for k in range(4)) for w in words)
            dump = subprocess.run([self._mc, "--disassemble", "--triple=riscv64", "-M", "no-aliases"],
                                  input=hexes + "\n", capture_output=True, text=True, timeout=60).stdout
            reg = 0
            for text in [normalise(x) for x in dump.splitlines() if x.strip() and not x.strip().startswith(".text")]:
                mn, _, ops = text.partition(" ")
                args = [a.strip() for a in ops.split(",")]
                imm = int(args[-1])
                src = 0 if args[1] == "zero" else reg
                if mn == "addi":
                    reg = (src + imm) & MASK
                elif mn == "addiw":
                    reg = sext32((src + imm) & 0xFFFFFFFF)
                elif mn == "lui":
                    reg = sext32((imm << 12) & 0xFFFFFFFF)
                elif mn == "slli":
                    reg = (src << imm) & MASK
                else:
                    bad.append("%d: %r" % (v, text))
            if reg != v & MASK:
                bad.append("%d: got %#x from %s" % (v, reg, line))
        self.assertEqual(bad, [], "\n".join(bad[:20]))
        print("\nRV64 li: %d قيمة وصلت صح" % len(values))


MASK = (1 << 64) - 1


def sext32(x: int) -> int:
    return (x | ~0xFFFFFFFF) & MASK if x & 0x80000000 else x


if __name__ == "__main__":
    unittest.main()
