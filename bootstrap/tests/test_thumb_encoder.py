"""The Thumb-2 encoder (``مترجم/خلفية/مشفر_ثمب.عين``) against ``llvm-objdump``, instruction by instruction.

``مترجم/أدوات/اطبع_ترميز_ثمب.عين`` reads one instruction specification per line (the encoder function's
name and decimal arguments) and prints each instruction as hex -- eight digits for a 32-bit one, four for a
16-bit one (names ending in ``_ن``).  This module generates operand combinations (registers at both ends,
immediates and displacements at the edges of their fields), wraps the words in ``.inst.w``/``.inst.n``
directives, assembles them with ``clang --target=thumbv7m-none-eabi`` (the directives copy bytes; clang
does not pick the encoding) and disassembles with ``llvm-objdump``, comparing each line with the text the
case was written to mean (M16-ب, W-27).

Skipped when clang or llvm-objdump is missing.  ``AIN`` (a compiler executable) builds the tool directly;
without it stage 0 does.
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

TOOL = os.path.join(PROJECT, "مترجم", "أدوات", "اطبع_ترميز_ثمب.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

REG = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "sp", "lr", "pc"]
LOW_HIGH = [(0, 1, 2), (12, 11, 10), (3, 14, 9), (8, 4, 7)]
CONDS = ["eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"]


def imm(v: int) -> str:
    return "#0x%x" % v if v >= 0 else "#-%d" % -v


def cases() -> "list[tuple[str, str, int]]":
    """``(spec line, expected text, size)``; targets are written ``TARGET<disp>`` from the pc + 4."""
    out: "list[tuple[str, str, int]]" = []

    def add(spec: str, text: str, size: int = 4) -> None:
        out.append((spec, text, size))

    for mn in ["add", "adds", "sub", "subs", "and", "orr", "eor"]:
        for rd, a, b in LOW_HIGH:
            text_mn = {"and": "and.w", "orr": "orr.w", "eor": "eor.w", "add": "add.w", "adds": "adds.w",
                       "sub": "sub.w", "subs": "subs.w"}[mn]
            add("%s %d %d %d" % (mn, rd, a, b), "%s\t%s, %s, %s" % (text_mn, REG[rd], REG[a], REG[b]))
    for rd, a, _ in LOW_HIGH:
        add("mov %d %d" % (rd, a), "mov.w\t%s, %s" % (REG[rd], REG[a]))
        add("mvn %d %d" % (rd, a), "mvn.w\t%s, %s" % (REG[rd], REG[a]))
        add("cmp %d %d" % (rd, a), "cmp.w\t%s, %s" % (REG[rd], REG[a]))
        add("rsb_صفر %d %d" % (rd, a), "rsb.w\t%s, %s, #0x0" % (REG[rd], REG[a]))
        add("clz %d %d" % (rd, a), "clz\t%s, %s" % (REG[rd], REG[a]))
        add("rbit %d %d" % (rd, a), "rbit\t%s, %s" % (REG[rd], REG[a]))
        add("rev %d %d" % (rd, a), "rev.w\t%s, %s" % (REG[rd], REG[a]))
    for mn, text_mn in [("lsl_ث", "lsl.w"), ("lsr_ث", "lsr.w"), ("asr_ث", "asr.w")]:
        for (rd, a, _), n in zip(LOW_HIGH, [1, 31, 5, 16]):
            add("%s %d %d %d" % (mn, rd, a, n), "%s\t%s, %s, #0x%x" % (text_mn, REG[rd], REG[a], n))
    for mn, text_mn in [("lsl", "lsl.w"), ("lsr", "lsr.w"), ("asr", "asr.w"), ("ror", "ror.w"),
                        ("mul", "mul"), ("sdiv", "sdiv"), ("udiv", "udiv")]:
        for rd, a, b in LOW_HIGH:
            add("%s %d %d %d" % (mn, rd, a, b), "%s\t%s, %s, %s" % (text_mn, REG[rd], REG[a], REG[b]))
    for rd, a, b in LOW_HIGH:
        c = (b + 1) % 13
        add("mls %d %d %d %d" % (rd, a, b, c), "mls\t%s, %s, %s, %s" % (REG[rd], REG[a], REG[b], REG[c]))
        add("umull %d %d %d %d" % (rd, a, b, c), "umull\t%s, %s, %s, %s" % (REG[rd], REG[a], REG[b], REG[c]))
        add("smull %d %d %d %d" % (rd, a, b, c), "smull\t%s, %s, %s, %s" % (REG[rd], REG[a], REG[b], REG[c]))
    for rd, v in [(0, 0), (12, 0xFFFF), (5, 0x1234), (14, 0x8001), (3, 0x0800)]:
        add("movw %d %d" % (rd, v), "movw\t%s, #0x%x" % (REG[rd], v))
        add("movt %d %d" % (rd, v), "movt\t%s, #0x%x" % (REG[rd], v))
    for (rd, rn), v in zip([(0, 13), (13, 13), (4, 11), (12, 1)], [0, 4095, 0x800, 300]):
        add("addw %d %d %d" % (rd, rn, v), "addw\t%s, %s, #0x%x" % (REG[rd], REG[rn], v))
        add("subw %d %d %d" % (rd, rn, v), "subw\t%s, %s, #0x%x" % (REG[rd], REG[rn], v))
    for rn, v in [(0, 0), (12, 255), (3, 1)]:
        add("cmp_ث %d %d" % (rn, v), "cmp.w\t%s, #0x%x" % (REG[rn], v))
    loads = [("str", "str.w", "str"), ("strb", "strb.w", "strb"), ("strh", "strh.w", "strh"),
             ("ldr", "ldr.w", "ldr"), ("ldrb", "ldrb.w", "ldrb"), ("ldrh", "ldrh.w", "ldrh"),
             ("ldrsb", "ldrsb.w", "ldrsb"), ("ldrsh", "ldrsh.w", "ldrsh")]
    for mn, pos, neg in loads:
        for (rt, rn), q in zip([(0, 13), (12, 1), (14, 11), (5, 0)], [0, 4095, 8, -255]):
            if q == 0:
                text = "%s\t%s, [%s]" % (pos, REG[rt], REG[rn])
            elif q > 0:
                text = "%s\t%s, [%s, #0x%x]" % (pos, REG[rt], REG[rn], q)
            else:
                text = "%s\t%s, [%s, #%d]" % (neg, REG[rt], REG[rn], q)
            add("%s %d %d %d" % (mn, rt, rn, q), text)
        add("%s 1 2 -1" % mn, "%s\tr1, [r2, #-1]" % neg)
    for q in [0, 0x100, -4, 0xFFFFFE, -0x1000000, 0x400000]:
        add("b %d" % q, "b.w\tTARGET%d" % q)
        add("bl %d" % q, "bl\tTARGET%d" % q)
    for cond, q in zip(CONDS, [0, 2, -2, 0xFFFFE, -0x100000, 0x800, 100, -100, 0x40000, 0x7FFFE, 6, 8, 10, 12]):
        add("bcc %d %d" % (CONDS.index(cond), q), "b%s.w\tTARGET%d" % (cond, q))
    for cond, q in zip(CONDS, [0, 2, -2, 254, -256, 8, 100, -100, 4, 6, 10, 12, 14, 16]):
        add("bcc_ن %d %d" % (CONDS.index(cond), q), "b%s\tTARGET%d" % (cond, q), 2)
    for r in [0, 12, 14, 3]:
        add("bx_ن %d" % r, "bx\t%s" % REG[r], 2)
        add("blx_ن %d" % r, "blx\t%s" % REG[r], 2)
    add("bkpt_ن 171", "bkpt\t#0xab", 2)
    add("udf_ن 1", "udf\t#0x1", 2)
    add("nop_ن", "nop", 2)

    # ── Thumb-1 (ARMv6-M, M16-ج) ──
    low = [(0, 1, 2), (7, 6, 5), (3, 4, 7)]
    for rd, v in [(0, 0), (7, 255), (3, 17)]:
        add("movs_ن %d %d" % (rd, v), "movs\t%s, #0x%x" % (REG[rd], v), 2)
        add("adds٨_ن %d %d" % (rd, v), "adds\t%s, #0x%x" % (REG[rd], v), 2)
        add("subs٨_ن %d %d" % (rd, v), "subs\t%s, #0x%x" % (REG[rd], v), 2)
        add("cmp٨_ن %d %d" % (rd, v), "cmp\t%s, #0x%x" % (REG[rd], v), 2)
    for rd, rm in [(0, 1), (8, 0), (0, 8), (13, 5), (5, 13), (12, 14), (7, 11)]:
        add("mov_ن %d %d" % (rd, rm), "mov\t%s, %s" % (REG[rd], REG[rm]), 2)
    for rd, a, b in low:
        add("adds_ن %d %d %d" % (rd, a, b), "adds\t%s, %s, %s" % (REG[rd], REG[a], REG[b]), 2)
        add("subs_ن %d %d %d" % (rd, a, b), "subs\t%s, %s, %s" % (REG[rd], REG[a], REG[b]), 2)
        add("adds٣_ن %d %d %d" % (rd, a, b), "adds\t%s, %s, #0x%x" % (REG[rd], REG[a], b), 2)
        add("subs٣_ن %d %d %d" % (rd, a, b), "subs\t%s, %s, #0x%x" % (REG[rd], REG[a], b), 2)
        for mn in ["ands", "eors", "lsls", "lsrs", "asrs", "rors", "orrs", "mvns"]:
            add("%s_ن %d %d" % (mn, rd, a), "%s\t%s, %s" % (mn, REG[rd], REG[a]), 2)
        add("cmp_ن %d %d" % (rd, a), "cmp\t%s, %s" % (REG[rd], REG[a]), 2)
        add("muls_ن %d %d" % (rd, a), "muls\t%s, %s, %s" % (REG[rd], REG[a], REG[rd]), 2)
        add("rsbs_ن %d %d" % (rd, a), "rsbs\t%s, %s, #0" % (REG[rd], REG[a]), 2)
        add("rev_ن %d %d" % (rd, a), "rev\t%s, %s" % (REG[rd], REG[a]), 2)
        add("lsls٥_ن %d %d 0" % (rd, a), "movs\t%s, %s" % (REG[rd], REG[a]), 2)
        for n in [1, 31]:
            add("lsls٥_ن %d %d %d" % (rd, a, n), "lsls\t%s, %s, #0x%x" % (REG[rd], REG[a], n), 2)
        for n in [1, 31]:
            add("lsrs٥_ن %d %d %d" % (rd, a, n), "lsrs\t%s, %s, #0x%x" % (REG[rd], REG[a], n), 2)
            add("asrs٥_ن %d %d %d" % (rd, a, n), "asrs\t%s, %s, #0x%x" % (REG[rd], REG[a], n), 2)
        for mn, width, q in [("ldr٥", "ldr", 124), ("str٥", "str", 4), ("ldrb٥", "ldrb", 31), ("strb٥", "strb", 1),
                             ("ldrh٥", "ldrh", 62), ("strh٥", "strh", 2)]:
            add("%s_ن %d %d %d" % (mn, rd, a, q), "%s\t%s, [%s, #0x%x]" % (width, REG[rd], REG[a], q), 2)
            add("%s_ن %d %d 0" % (mn, rd, a), "%s\t%s, [%s]" % (width, REG[rd], REG[a]), 2)
        for mn in ["str", "strh", "strb", "ldrsb", "ldr", "ldrh", "ldrb", "ldrsh"]:
            add("%s_ر_ن %d %d %d" % (mn, rd, a, b), "%s\t%s, [%s, %s]" % (mn, REG[rd], REG[a], REG[b]), 2)
    for rt, q in [(0, 0), (7, 1020), (3, 8)]:
        tail = "" if q == 0 else ", #0x%x" % q
        add("ldr_sp_ن %d %d" % (rt, q), "ldr\t%s, [sp%s]" % (REG[rt], tail), 2)
        add("str_sp_ن %d %d" % (rt, q), "str\t%s, [sp%s]" % (REG[rt], tail), 2)
        add("add_sp_ن %d %d" % (rt, q), "add\t%s, sp, #0x%x" % (REG[rt], q), 2)
    for q in [4, 508]:
        add("add_sp٧_ن %d" % q, "add\tsp, #0x%x" % q, 2)
        add("sub_sp٧_ن %d" % q, "sub\tsp, #0x%x" % q, 2)
    for r in [0, 3, 12]:
        add("mrs_primask %d" % r, "mrs\t%s, primask" % REG[r])
        add("msr_primask %d" % r, "msr\tprimask, %s" % REG[r])
    add("cpsid_ن", "cpsid\ti", 2)
    add("cpsie_ن", "cpsie\ti", 2)
    add("wfi_ن", "wfi", 2)
    add("push_ن %d" % 0x1F0, "push\t{r4, r5, r6, r7, lr}", 2)
    add("pop_ن %d" % 0x1F0, "pop\t{r4, r5, r6, r7, pc}", 2)
    add("push_ن %d" % 0x03, "push\t{r0, r1}", 2)
    for rd, rm, text in [(7, 13, "r7, sp, r7"), (13, 7, "sp, r7"), (0, 1, "r0, r1"), (8, 9, "r8, r9")]:
        add("add_ن %d %d" % (rd, rm), "add" + chr(9) + text, 2)
    for q in [0, -4, 2046, -2048]:
        add("b_ن %d" % q, "b\tTARGET%d" % q, 2)
    return out


LINE = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{4} ?){1,2})\s+(.*)$")


class ThumbEncoder(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _tool: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("clang") or not shutil.which("llvm-objdump"):
            raise unittest.SkipTest("مفيش clang أو llvm-objdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-thumbenc-", ignore_cleanup_errors=True)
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

    def test_llvm_objdump_reads_back_what_was_meant(self) -> None:
        assert self._tmp and self._tool
        cs = cases()
        spec = os.path.join(self._tmp.name, "specs.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("\n".join(s for s, _, _ in cs) + "\n")
        words = subprocess.run([self._tool, spec], capture_output=True, timeout=120, check=True).stdout.split()
        self.assertEqual(len(words), len(cs))
        source = os.path.join(self._tmp.name, "t.s")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(".syntax unified\n.thumb\n.text\n")
            for w, (_, _, size) in zip(words, cs):
                self.assertEqual(len(w), 2 * size, w)
                handle.write("%s 0x%s\n" % (".inst.w" if size == 4 else ".inst.n", w.decode()))
        obj = os.path.join(self._tmp.name, "t.o")
        subprocess.run(["clang", "--target=thumbv7m-none-eabi", "-c", source, "-o", obj], check=True,
                       capture_output=True, timeout=120)
        dump = subprocess.run(["llvm-objdump", "-d", obj], capture_output=True, timeout=120,
                              check=True).stdout.decode()
        got = {}
        for line in dump.splitlines():
            m = LINE.match(line)
            if m:
                got[int(m.group(1), 16)] = m.group(3).split("@")[0].strip()
        bad = []
        pc = 0
        for i, (s, want, size) in enumerate(cs):
            have = got.get(pc, "(missing)")
            if "TARGET" in want:
                disp = int(want.split("TARGET")[1])
                want = want.split("TARGET")[0] + "0x%x" % ((pc + 4 + disp) & 0xFFFFFFFF)
                have = re.sub(r"\s*<[^>]*>$", "", have)
            have = re.sub(r"\s+", "\t", have, count=1)
            if have != want:
                bad.append("%s: want %r got %r (%s)" % (s, want, have, words[i].decode()))
            pc += size
        self.assertEqual(bad, [], "\n".join(bad[:40]))
        print("\nThumb-2: %d تعليمة اتفق عليها llvm-objdump" % len(cs))


if __name__ == "__main__":
    unittest.main()
