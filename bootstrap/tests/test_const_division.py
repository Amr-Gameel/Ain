"""Division by a constant without ``div``: the x64 low-IR backend multiplies by the
divisor's reciprocal (``اقسم_على_ثابت`` in ``مترجم/خلفية/منخفض_س٦٤.عين``).

A generated program divides edge values and random ones by 70 constants (unsigned and
signed, 32 and 64 bit, powers of two, the largest values, the 65-bit-magic cases)
and hashes every quotient and remainder.  The hash at ``-O1`` must equal the one
Python computes, and the ``-O1`` image must not use ``div``/``idiv`` for positive
constant divisors.
"""

from __future__ import annotations

import os
import random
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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TYPES = {"ط٣٢": (32, False), "ص٣٢": (32, True), "ط٦٤": (64, False), "ص٦٤": (64, True)}
MASK = (1 << 64) - 1


def divisors(width: int, signed: bool) -> "list[int]":
    out = [1, 2, 3, 5, 7, 10, 16, 25, 60, 100, 641, 1000, 1 << (width - 2), (1 << (width - 1)) - 1, 0x7FF,
           6700417, 1000000007, 3 * (1 << 20) + 1]
    if not signed:
        out += [(1 << width) - 1, (1 << (width - 1)) + 1, (1 << width) - 3, 1 << (width - 1), 14, 0x5555,
                641 * 6700417 if width == 64 else 641 * 6700]
    return sorted({d for d in out if 0 < d < (1 << width)})


def values() -> "list[int]":
    rng = random.Random(7)
    vals = [0, 1, 2, 3, 5, 7, 9, 10, 11, 99, 100, 101, 999, 1000, 1001, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
            0x100000000, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, MASK, MASK - 1, 0x8000000000000001]
    vals += [rng.getrandbits(64) for _ in range(40)] + [rng.getrandbits(32) for _ in range(20)]
    return vals + [rng.getrandbits(12) for _ in range(10)]


def program() -> "tuple[str, int]":
    lines, calls, cases = [], [], []
    for name, (width, signed) in TYPES.items():
        for i, d in enumerate(divisors(width, signed)):
            fn = "ق_%d_%s" % (len(cases), "ب" if signed else "ط")
            lines.append("دالة %s(س: %s): (%s، %s) = (س / (0x%X زي %s)، س %% (0x%X زي %s))" % (fn, name, name, name, d, name, d, name))
            calls.append("        خلي ر%d = %s(ف زي %s)" % (len(cases), fn, name))
            calls.append("        ه = (ه *%% 1000003) ^ (ر%d.0 زي ط٦٤)" % len(cases))
            calls.append("        ه = (ه *%% 1000003) ^ (ر%d.1 زي ط٦٤)" % len(cases))
            cases.append((width, signed, d))
    vals = values()
    body = ["دالة ابدأ() {", "    حط ه: ط٦٤ = 0",
            "    حط ق: [%d]ط٦٤ = [%s]" % (len(vals), "، ".join("0x%X" % v for v in vals)),
            "    حط ي: مقاس = 0", "    طول ما ي < %d {" % len(vals), "        خلي ف = ق[ي]", *calls,
            "        ي += 1", "    }", '    اطبع("{ه}")', "}"]
    h = 0
    for v in vals:
        for width, signed, d in cases:
            x = v & ((1 << width) - 1)
            if signed and x >> (width - 1):
                x -= 1 << width
            q = abs(x) // d * (1 if x >= 0 else -1)
            r = x - q * d
            for part in (q, r):
                h = ((h * 1000003) & MASK) ^ (part & MASK)
    return "\n".join(lines + body) + "\n", h


@unittest.skipUnless(sys.platform.startswith("linux") and os.uname().machine == "x86_64", "صورة لينكس x64 بتشتغل هنا بس")
class ConstantDivision(unittest.TestCase):
    def test_reciprocal_division_matches_python(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-cdiv-", ignore_cleanup_errors=True) as tmp:
            exe = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            self.assertTrue(ok, text[:4000])
            source = os.path.join(tmp, "قسمة.عين")
            text, want = program()
            with open(source, "w", encoding="utf-8") as handle:
                handle.write(text)
            image = os.path.join(tmp, "قسمة")
            done = subprocess.run([exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", "لينكس-x64", "-O1", "--ناتج", image],
                                  capture_output=True, timeout=600)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            got = subprocess.run([image], capture_output=True, timeout=120)
            self.assertEqual(got.stdout.decode().strip(), str(want))
            dump = shutil.which("objdump") or shutil.which("llvm-objdump")
            if dump:
                listing = subprocess.run([dump, "-d", image], capture_output=True, text=True, errors="replace").stdout
                current, hits = "", []
                for line in listing.splitlines():
                    if line.endswith(">:"):
                        current = line
                    elif "ق_" in current and ("\tdiv" in line or "\tidiv" in line):
                        hits.append(current)
                self.assertEqual(hits, [], "قسمة على ثابت لسه بـdiv")


if __name__ == "__main__":
    unittest.main()
