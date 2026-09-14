"""M12-أ W-1 — the five atomic built-ins (``مترجم/خطة-الخيوط.md`` §1.1).

``@ذرّي_اقرا`` / ``@ذرّي_اكتب`` / ``@ذرّي_زوّد`` / ``@ذرّي_بدّل`` / ``@ذرّي_بدّل_لو``
take a pointer to the cell, the values, and an ordering that is a bare name
(``مرتاح اكتساب إطلاق اكتساب_إطلاق متتابع``).  They lower to one instruction or
an LL/SC loop on arm64, ``lock``-prefixed instructions on x64 and ``__sync_*``
builtins on the C route.

* :class:`AtomicGoldens` runs ``مترجم/اختبارات/ذرّيات/`` on every target with the
  per-target golden runner of ``test_target.py`` -- arm64, x64, Linux arm64
  (WSL), Linux x64 (``ainbox``) and C.
* :class:`ArmOrderings` is the independent check that the ordering picks the
  instruction the Arm manual names: ``.text`` is walked word by word through
  :mod:`arm64_decoder`, which was written from the manual and not from the
  encoder (the pattern of ``test_stage1_barriers.py``).
* :class:`X64Lock` does the same for x64 with capstone: every ``xadd`` and
  ``cmpxchg`` is ``lock``-prefixed and every width is the cell's width.
* :class:`CInline` compiles the C output with ``clang -S`` for the three C rows
  and asserts nothing is called: the builtins inline, so a freestanding image
  never needs ``libatomic``.
* :class:`Stage0StillRefuses` keeps the ``SKIP_DIRS`` entry for ``ذرّيات``
  justified.
"""

from __future__ import annotations

import os
import re
import shutil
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

import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402
import test_target  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
GOLDENS = os.path.join(PROJECT, "مترجم", "اختبارات", "ذرّيات")
#: A floor, so a directory that quietly loses programs is a failure.
FLOOR = 22

OPS = [
    ("ذرّي_اقرا", ["مرتاح", "اكتساب", "متتابع"]),
    ("ذرّي_اكتب", ["مرتاح", "إطلاق", "متتابع"]),
    ("ذرّي_زوّد", ["مرتاح", "اكتساب", "إطلاق", "اكتساب_إطلاق", "متتابع"]),
    ("ذرّي_بدّل", ["مرتاح", "اكتساب", "إطلاق", "اكتساب_إطلاق", "متتابع"]),
    ("ذرّي_بدّل_لو", ["مرتاح", "اكتساب", "إطلاق", "اكتساب_إطلاق", "متتابع"]),
]


def every_combination() -> str:
    """One call per (operation, allowed ordering) on a ``ط٣٢`` cell, in order."""
    lines = ["دالة ابدأ() {", "    حط س: ط٣٢ = ٠", "    على مسؤوليتي {", "        خلي م = &س زي *ط٣٢"]
    for op, orders in OPS:
        for order in orders:
            if op == "ذرّي_اقرا":
                lines.append("        _ = @%s(م، %s)" % (op, order))
            elif op == "ذرّي_اكتب":
                lines.append("        @%s(م، ١، %s)" % (op, order))
            elif op == "ذرّي_بدّل_لو":
                lines.append("        _ = @%s(م، ١، ٢، %s)" % (op, order))
            else:
                lines.append("        _ = @%s(م، ١، %s)" % (op, order))
    lines += ["    }", '    اطبع("{س}")', "}", ""]
    return "\n".join(lines)


def arm_expected() -> "list[str]":
    """The exclusive/ordered words each call must emit, in source order.

    Relaxed read and write are a plain ``ldr``/``str`` and are not listed.  The
    loops load with ``ldaxr`` when the ordering acquires and store with
    ``stlxr`` when it releases; a failed compare-and-swap ends in ``clrex``.
    """
    acquires = {"اكتساب", "اكتساب_إطلاق", "متتابع"}
    releases = {"إطلاق", "اكتساب_إطلاق", "متتابع"}
    out: "list[str]" = []
    for op, orders in OPS:
        for order in orders:
            if op == "ذرّي_اقرا":
                if order != "مرتاح":
                    out.append("ldar")
            elif op == "ذرّي_اكتب":
                if order != "مرتاح":
                    out.append("stlr")
            else:
                out.append("ldaxr" if order in acquires else "ldxr")
                out.append("stlxr" if order in releases else "stxr")
                if op == "ذرّي_بدّل_لو":
                    out.append("clrex")
    return out


class AtomicGoldens(test_target.TargetGoldens):
    GOLDENS_DIR = GOLDENS

    def test_the_directory_keeps_its_programs(self) -> None:
        count = len([n for n in os.listdir(GOLDENS) if n.endswith(".عين")])
        self.assertGreaterEqual(count, FLOOR)


class _Built(test_target._Compiler):
    def build(self, *flags: str, suffix: str = ".exe") -> str:
        assert self._tmp
        entry = os.path.join(self._tmp.name, "كل_الترتيبات.عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(every_combination())
        out = os.path.join(self._tmp.name, "كل_الترتيبات" + "_".join(flags).replace(" ", "") + suffix)
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out, *flags)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:3000])
        return out

    @staticmethod
    def text_of(path: str) -> "tuple[bytes, int]":
        with open(path, "rb") as handle:
            raw = handle.read()
        image = pe_inspect.parse_pe(raw)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        return raw[start:start + text.virtual_size], image.optional.image_base + text.virtual_address


class ArmOrderings(_Built):
    def test_the_ordering_picks_the_instruction(self) -> None:
        code, _ = self.text_of(self.build())
        wanted = {"ldar", "stlr", "ldaxr", "ldxr", "stlxr", "stxr", "clrex"}
        seen = []
        for offset in range(0, len(code) - 3, 4):
            decoded = arm64_decoder.decode(struct.unpack_from("<I", code, offset)[0])
            if decoded is not None and decoded.mnemonic in wanted:
                seen.append(decoded.mnemonic)
        self.assertEqual(seen, arm_expected())

    def test_a_32_bit_cell_uses_w_registers(self) -> None:
        code, _ = self.text_of(self.build())
        for offset in range(0, len(code) - 3, 4):
            word = struct.unpack_from("<I", code, offset)[0]
            decoded = arm64_decoder.decode(word)
            if decoded is not None and decoded.mnemonic in ("ldaxr", "ldxr", "stlxr", "stxr", "ldar", "stlr"):
                self.assertEqual(decoded.operands["size"], 4, arm64_decoder.disasm(word))


class X64Lock(_Built):
    def test_every_exchange_is_locked_and_cell_wide(self) -> None:
        try:
            from capstone import CS_ARCH_X86, CS_MODE_64, Cs
        except ImportError:
            raise unittest.SkipTest("مفيش capstone في المفسّر ده")
        code, base = self.text_of(self.build("--هدف", "x64"))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.skipdata = True
        seen = [(one.mnemonic, one.op_str) for one in decoder.disasm(code, base)
                if "[r11]" in one.op_str and ("xadd" in one.mnemonic or "cmpxchg" in one.mnemonic
                                             or "xchg" in one.mnemonic)]
        cell = "dword ptr [r11], r10d"
        expected = [("xchg", cell)]                     # كتابة متتابعة
        expected += [("lock xadd", cell)] * 5
        expected += [("xchg", cell)] * 5
        expected += [("lock cmpxchg", cell)] * 5
        self.assertEqual(seen, expected)


class CInline(_Built):
    ROWS = [("سي", "aarch64-pc-windows-msvc"), ("سي-لينكس-arm64", "aarch64-linux-gnu"),
            ("سي-لينكس-x64", "x86_64-linux-gnu")]

    def test_the_builtins_inline_on_every_c_row(self) -> None:
        clang = shutil.which("clang")
        if not clang:
            raise unittest.SkipTest("مفيش clang")
        for row, triple in self.ROWS:
            with self.subTest(row):
                source = self.build("--هدف", row, suffix=".c")
                with open(source, encoding="utf-8") as handle:
                    text = handle.read()
                self.assertIn("__sync_val_compare_and_swap", text)
                done = subprocess.run([clang, "--target=" + triple, "-ffreestanding", "-fno-sanitize=undefined",
                                       "-w", "-S", "-o", "-", source], capture_output=True, timeout=300)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
                asm = done.stdout.decode("utf-8", "replace")
                calls = re.findall(r"\b(?:bl|call[lq]?|b)\s+\S*(?:sync|atomic|cas|xchg)\S*", asm)
                self.assertEqual(calls, [])


class Stage0StillRefuses(unittest.TestCase):
    """``ذرّيات`` is skipped by the stage-0/stage-1 comparisons; stage 0 must still refuse it."""

    def test_stage0_refuses_an_atomic(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-atomic-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write("دالة ابدأ() {\n    حط س: ص٦٤ = ٠\n    على مسؤوليتي {\n"
                             "        خلي م = &س زي *ص٦٤\n        _ = @ذرّي_زوّد(م، ١، متتابع)\n    }\n}\n")
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت «@ذرّي_زوّد»")
        self.assertIn("مش موجود في عين-٠", text)


if __name__ == "__main__":
    unittest.main()
