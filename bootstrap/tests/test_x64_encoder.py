"""The x64 encoder (written in عين) against capstone, instruction by instruction.

``مترجم/أدوات/اطبع_ترميز_س٦٤.عين`` reads a text file with one instruction
specification per line -- a name followed by decimal arguments -- and prints the
encoded bytes as lowercase hex::

    mov_reg 0 1 1     ->  4889c8
    lea_scaled 0 4 1 3 16  ->  488d44cc10

This module generates a large deterministic set of operand combinations, asks
the عين encoder for the bytes, and **disassembles every one of them with
capstone**, comparing against the instruction the case was written to mean.

Why a disassembler and not a second encoder.  On arm64 every instruction is one
32-bit word, so an encoder can be checked field by field against another
encoder.  x86-64 is variable-length with optional prefixes, ModRM, SIB,
displacement and immediate; a wrong byte does not produce a different
instruction, it shifts everything after it.  Two implementations written from
the same recollection of the manual would agree and both be wrong -- a failure
this project has already had once.  capstone was not written from this
project's notes, which is the whole point of using it.

Three things are checked for every case and all three matter:

* the mnemonic and operands capstone reads back are the ones intended;
* capstone consumes **exactly** the bytes produced -- a trailing byte that
  disassembles as a second instruction is a length bug, and the mnemonic check
  alone would not see it;
* nothing decodes as ``(bad)``.

``x64_smoke.py`` is the other half of the argument: it runs a hand-assembled
x64 image on this machine.  A decoder says the bytes mean what we meant; the
CPU says the meaning was the right one.
"""

from __future__ import annotations

import os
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

TOOL = os.path.join(PROJECT, "مترجم", "أدوات", "اطبع_ترميز_س٦٤.عين")
BUILD_TIMEOUT = 600.0

#: Register numbers and the names capstone prints for them, 64- and 32-bit.
R64 = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi",
       "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]
R32 = ["eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi",
       "r8d", "r9d", "r10d", "r11d", "r12d", "r13d", "r14d", "r15d"]
R8 = ["al", "cl", "dl", "bl", "spl", "bpl", "sil", "dil",
      "r8b", "r9b", "r10b", "r11b", "r12b", "r13b", "r14b", "r15b"]

#: The interesting registers: low, the two with special ModRM meanings
#: (rsp = "SIB follows", rbp = "no-displacement form is taken"), their upper
#: twins r12/r13 which carry the same meanings *and* need REX.B, and r15.
PICKS = [0, 1, 4, 5, 7, 8, 12, 13, 15]

#: Displacements that select each of the three ModRM forms and both edges of
#: the 8-bit one.
DISPS = [0, 1, -1, 127, -128, 128, -129, 4096, -4096]

CONDS = ["o", "no", "b", "ae", "e", "ne", "be", "a",
         "s", "ns", "p", "np", "l", "ge", "le", "g"]

ALU = {0: "add", 1: "or", 4: "and", 5: "sub", 6: "xor", 7: "cmp"}
SHIFTS = {4: "shl", 5: "shr", 7: "sar"}


def num(value: int) -> str:
    """How capstone prints an integer operand: decimal under ten, else hex.

    Not a detail worth guessing at -- an expectation written in the wrong
    spelling fails on every case at once and hides whatever real mismatch is
    underneath it.  This was read off capstone, not off the Intel manual.
    """
    if -10 < value < 10:
        return str(value)
    return ("-0x%x" % -value) if value < 0 else ("0x%x" % value)


def mem(base: int, disp: int, size: int = 0) -> str:
    """How capstone spells ``[base + disp]`` at a given operand size."""
    prefix = {1: "byte ptr ", 2: "word ptr ", 4: "dword ptr ",
              8: "qword ptr ", 0: ""}[size]
    if disp == 0:
        return "%s[%s]" % (prefix, R64[base])
    sign = "-" if disp < 0 else "+"
    return "%s[%s %s %s]" % (prefix, R64[base], sign, num(abs(disp)))


def target(length: int, disp: int) -> str:
    """A relative branch's operand: capstone prints the absolute target.

    The instruction is disassembled as if it sat at address 0, so the target
    is its own length plus the displacement -- and a negative one wraps to a
    64-bit address, which is how capstone shows a backward branch.
    """
    value = length + disp
    if value < 0:
        value += 1 << 64
    return num(value)


def cases() -> list[tuple[str, str, str]]:
    """``(spec line, mnemonic, operands)`` -- the operands written by intent."""
    out: list[tuple[str, str, str]] = []

    for dst in PICKS:
        for src in PICKS:
            out.append(("mov_reg %d %d 1" % (dst, src),
                        "mov", "%s, %s" % (R64[dst], R64[src])))
            out.append(("mov_reg %d %d 0" % (dst, src),
                        "mov", "%s, %s" % (R32[dst], R32[src])))

    # The three immediate forms: 32-bit zero-extending, 32-bit sign-extending,
    # and the full 64-bit one.  Which one comes out is a size decision, and the
    # operand capstone prints proves the value survived it.
    for reg in PICKS:
        for value, text in ((0, "0"), (1, "1"), (0x7FFFFFFF, "0x7fffffff"),
                            (0xFFFFFFFF, "0xffffffff")):
            out.append(("load_imm %d %d" % (reg, value),
                        "mov", "%s, %s" % (R32[reg], text)))
        out.append(("load_imm %d -1" % reg,
                    "mov", "%s, 0xffffffffffffffff" % R64[reg]))
        out.append(("load_imm %d -2147483648" % reg,
                    "mov", "%s, 0xffffffff80000000" % R64[reg]))
        out.append(("load_imm %d 4294967296" % reg,
                    "movabs", "%s, 0x100000000" % R64[reg]))

    for reg in PICKS:
        for base in PICKS:
            for disp in DISPS:
                out.append(("load %d %d %d 8 0" % (reg, base, disp),
                            "mov", "%s, %s" % (R64[reg], mem(base, disp, 8))))
                out.append(("load %d %d %d 4 0" % (reg, base, disp),
                            "mov", "%s, %s" % (R32[reg], mem(base, disp, 4))))
                out.append(("load %d %d %d 4 1" % (reg, base, disp),
                            "movsxd", "%s, %s" % (R64[reg], mem(base, disp, 4))))
                out.append(("load %d %d %d 1 0" % (reg, base, disp),
                            "movzx", "%s, %s" % (R64[reg], mem(base, disp, 1))))
                out.append(("load %d %d %d 2 1" % (reg, base, disp),
                            "movsx", "%s, %s" % (R64[reg], mem(base, disp, 2))))
                out.append(("store %d %d %d 8" % (reg, base, disp),
                            "mov", "%s, %s" % (mem(base, disp, 8), R64[reg])))
                out.append(("store %d %d %d 4" % (reg, base, disp),
                            "mov", "%s, %s" % (mem(base, disp, 4), R32[reg])))
                # The byte store is where spl/bpl/sil/dil need an empty REX:
                # without it registers 4-7 mean ah/ch/dh/bh and the store goes
                # to a different register entirely.
                out.append(("store %d %d %d 1" % (reg, base, disp),
                            "mov", "%s, %s" % (mem(base, disp, 1), R8[reg])))
                out.append(("lea %d %d %d" % (reg, base, disp),
                            "lea", "%s, %s" % (R64[reg], mem(base, disp))))

    for reg in PICKS:
        out.append(("load %d 100 0 8 0" % reg, "mov", "%s, qword ptr [rip]" % R64[reg]))
        out.append(("lea %d 100 16" % reg, "lea", "%s, [rip + 0x10]" % R64[reg]))
        out.append(("store %d 100 -4 8" % reg,
                    "mov", "qword ptr [rip - 4], %s" % R64[reg]))

    for dst in PICKS:
        for base in [0, 4, 5, 12, 13]:
            for index in [0, 1, 5, 13, 15]:
                for scale, mult in ((0, 1), (1, 2), (2, 4), (3, 8)):
                    disp = 16
                    # capstone drops a scale of one rather than printing «*1».
                    مقياس = "" if mult == 1 else "*%d" % mult
                    text = "%s, [%s + %s%s + 0x10]" % (
                        R64[dst], R64[base], R64[index], مقياس)
                    out.append(("lea_scaled %d %d %d %d %d"
                                % (dst, base, index, scale, disp), "lea", text))

    for op, name in ALU.items():
        for dst in PICKS:
            for src in [0, 4, 5, 12, 15]:
                out.append(("alu %d %d %d 1" % (op, dst, src),
                            name, "%s, %s" % (R64[dst], R64[src])))
                out.append(("alu %d %d %d 0" % (op, dst, src),
                            name, "%s, %s" % (R32[dst], R32[src])))
            for value in (1, 9, 10, 127, -1, -9, -10, -128, 128, -129,
                          2147483647, -2147483648):
                # capstone prints a negative immediate as a signed number for
                # the arithmetic operations and as the 64-bit pattern for the
                # bitwise ones.  Its choice, not ours -- but an expectation
                # that guessed would fail on half the cases and hide anything
                # real underneath.
                لو_نمطية = op in (1, 4, 6) and value < 0
                نص = num(value)
                if لو_نمطية:
                    نص = "0x%x" % (value + (1 << 64))
                out.append(("alu_imm %d %d %d 1" % (op, dst, value),
                            name, "%s, %s" % (R64[dst], نص)))

    for dst in PICKS:
        for src in [0, 4, 12]:
            out.append(("test %d %d 1" % (dst, src),
                        "test", "%s, %s" % (R64[dst], R64[src])))
            out.append(("imul %d %d 1" % (dst, src),
                        "imul", "%s, %s" % (R64[dst], R64[src])))
        out.append(("idiv %d 1 1" % dst, "idiv", R64[dst]))
        out.append(("idiv %d 1 0" % dst, "div", R64[dst]))
        out.append(("neg %d 1" % dst, "neg", R64[dst]))
        out.append(("not %d 1" % dst, "not", R64[dst]))
        out.append(("push %d" % dst, "push", R64[dst]))
        out.append(("pop %d" % dst, "pop", R64[dst]))
        out.append(("call_reg %d" % dst, "call", R64[dst]))
        out.append(("jmp_reg %d" % dst, "jmp", R64[dst]))

    out.append(("cqo 1", "cqo", ""))
    out.append(("cqo 0", "cdq", ""))
    out.append(("ret", "ret", ""))
    out.append(("int3", "int3", ""))
    out.append(("ud2", "ud2", ""))
    out.append(("nop", "nop", ""))

    for kind, name in SHIFTS.items():
        for dst in PICKS:
            out.append(("shift %d %d 1" % (kind, dst), name, "%s, cl" % R64[dst]))
            for amount in (1, 7, 31, 63):
                out.append(("shift_imm %d %d %d 1" % (kind, dst, amount),
                            name, "%s, %s" % (R64[dst], num(amount))))

    for index, cond in enumerate(CONDS):
        for dst in PICKS:
            out.append(("setcc %d %d" % (index, dst), "set" + cond, R8[dst]))
            out.append(("cmovcc %d %d 0 1" % (index, dst),
                        "cmov" + cond, "%s, rax" % R64[dst]))
        # A branch's operand is an absolute target: capstone is told the
        # instruction sits at 0, so it prints the displacement plus the length.
        for disp in (0, 32, -32, 2147483647, -2147483648):
            out.append(("jcc %d %d" % (index, disp),
                        "j" + cond, target(6, disp)))

    for disp in (0, 16, -16, 2147483647, -2147483648):
        out.append(("jmp %d" % disp, "jmp", target(5, disp)))
        out.append(("call %d" % disp, "call", target(5, disp)))
    for base in PICKS:
        out.append(("call_mem %d 8" % base,
                    "call", "%s" % mem(base, 8, 8)))
    out.append(("call_mem 100 0", "call", "qword ptr [rip]"))

    # SSE2.  ``xmm`` numbering is its own, so the register names differ.
    xmm = ["xmm%d" % i for i in range(16)]
    for dst in PICKS:
        for src in [0, 4, 12]:
            for double, suffix in ((1, "sd"), (0, "ss")):
                for name, spec in (("mov", "fmov"), ("add", "fadd"),
                                   ("sub", "fsub"), ("mul", "fmul"),
                                   ("div", "fdiv")):
                    out.append(("%s %d %d %d" % (spec, dst, src, double),
                                name + suffix, "%s, %s" % (xmm[dst], xmm[src])))
            out.append(("fcmp %d %d 1" % (dst, src),
                        "ucomisd", "%s, %s" % (xmm[dst], xmm[src])))
            out.append(("fcmp %d %d 0" % (dst, src),
                        "ucomiss", "%s, %s" % (xmm[dst], xmm[src])))
            out.append(("cvt_d2s %d %d" % (dst, src),
                        "cvtsd2ss", "%s, %s" % (xmm[dst], xmm[src])))
            out.append(("cvt_s2d %d %d" % (dst, src),
                        "cvtss2sd", "%s, %s" % (xmm[dst], xmm[src])))
        for base in [0, 4, 5, 12, 13]:
            for disp in (0, 16, -16):
                out.append(("fload %d %d %d 1" % (dst, base, disp),
                            "movsd", "%s, %s" % (xmm[dst], mem(base, disp, 8))))
                out.append(("fstore %d %d %d 1" % (dst, base, disp),
                            "movsd", "%s, %s" % (mem(base, disp, 8), xmm[dst])))
        out.append(("cvt_to_f %d 0 1 1" % dst, "cvtsi2sd", "%s, rax" % xmm[dst]))
        out.append(("cvt_to_f %d 0 1 0" % dst, "cvtsi2sd", "%s, eax" % xmm[dst]))
        out.append(("cvt_from_f %d 0 1 1" % dst, "cvttsd2si", "%s, xmm0" % R64[dst]))
        out.append(("movq_to_f %d 0" % dst, "movq", "%s, rax" % xmm[dst]))
        out.append(("movq_from_f %d 0" % dst, "movq", "%s, xmm0" % R64[dst]))

    return out


class X64Encoder(unittest.TestCase):
    """Every instruction the encoder can emit, read back by capstone."""

    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _tool: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest("مفيش %s" % TOOL)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-enc-")
        tool = os.path.join(cls._tmp.name, "ترميز.exe")
        ok, text = stage0_build(TOOL, tool)
        if not ok:
            raise AssertionError("أداة الترميز مش بتترجم:\n%s" % text)
        cls._tool = tool

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def test_capstone_reads_back_what_was_meant(self) -> None:
        try:
            from capstone import CS_ARCH_X86, CS_MODE_64, Cs
        except ImportError:
            # capstone lives in the 3.14 interpreter on this machine; the
            # suite may be running under another one.  Not having the oracle
            # is a reason to skip, not a reason to pass quietly -- so say so.
            raise unittest.SkipTest("مفيش capstone في المفسّر ده")

        assert self._tool and self._tmp
        rows = cases()
        self.assertGreater(len(rows), 1500, "الحالات المفروض تبقى كتير")

        spec = os.path.join(self._tmp.name, "حالات.txt")
        with open(spec, "w", encoding="utf-8", newline="\n") as handle:
            for line, _, _ in rows:
                handle.write(line + "\n")

        done = subprocess.run([self._tool, spec], capture_output=True,
                              timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0,
                         done.stderr.decode("utf-8", "replace")[:2000])
        got = done.stdout.decode("utf-8", "replace").split()
        self.assertEqual(len(got), len(rows), "عدد السطور الراجعة مختلف")

        md = Cs(CS_ARCH_X86, CS_MODE_64)
        bad: list[str] = []
        for (line, mnemonic, operands), hexed in zip(rows, got):
            raw = bytes.fromhex(hexed)
            read = list(md.disasm(raw, 0))
            if len(read) != 1 or read[0].size != len(raw):
                bad.append("%-28s %-20s ← اتفك لـ%d تعليمة من %d بايت"
                           % (line, hexed, len(read), len(raw)))
                continue
            one = read[0]
            if one.mnemonic != mnemonic or one.op_str != operands:
                bad.append("%-28s %-20s ← «%s %s»، والمقصود «%s %s»"
                           % (line, hexed, one.mnemonic, one.op_str,
                              mnemonic, operands))
        self.assertEqual(
            bad, [],
            "ترميزات مختلفة عن المقصود (%d من %d):\n  %s"
            % (len(bad), len(rows), "\n  ".join(bad[:40])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
