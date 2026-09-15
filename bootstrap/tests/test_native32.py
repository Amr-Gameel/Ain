"""M16-أ/ب — the native ``ريسك٣٢`` and ``أرم٣٢`` rows: ELF32 images with no C compiler and no linker.

``مترجم/خلفية/ريسك٣٢.عين`` lowers every function to the LIR (``بناء_منخفض``), splits 64-bit values
into pairs (``خفض_العرض``), allocates registers and selects RV32IM code (``منخفض_ريسك``) or Thumb-2
for ARMv7-M (``منخفض_ثمب``).  The runtime helpers are LIR too (``مساعدات_منخفض``), and output/exit
are semihosting calls inside the image -- the same contract as ``c32/rv32_crt.c`` and ``arm_crt.c``,
so the expectations of the C route (``EXPECTED_32``) apply unchanged.

The golden corpus and the feature suites are built for each row and run under
``qemu-system-riscv32 -M virt`` or ``qemu-system-arm -M mps2-an385`` (Cortex-M3), then compared
with native **arm64**: same stdout, same stderr, same exit code (modulo 256).  Three outcomes --
**agrees**, **refuses** (a line naming the reason), **differs** -- and only the last is a defect.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import re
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

from test_c_corpus import golden, suite_programs  # noqa: E402
from test_c32_corpus import EXPECTED_32, qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: row -> (emulator, machine arguments, (programs, suites) that must agree -- raise as slices land).
ROWS = {
    "ريسك٣٢": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none"], (52, 88)),
    "أرم٣٢": ("qemu-system-arm", ["-M", "mps2-an385"], (52, 88)),
}

REFUSAL = re.compile("خطأ: ((?:ريسك٣٢|أرم٣٢): [^\n]*|«[^»]+» مش متاحة على الهدف ده[^\n]*)")


def normalise(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


class _Native(unittest.TestCase):
    ROW = ""
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not cls.ROW:
            raise unittest.SkipTest("قاعدة")
        if not qemu(ROWS[cls.ROW][0]):
            raise unittest.SkipTest("مفيش %s" % ROWS[cls.ROW][0])
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-native32-", ignore_cleanup_errors=True)
        compiler = os.environ.get("AIN")
        if compiler:
            cls._exe = compiler
            return
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, target: str, out: str) -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        emulator, machine, _ = ROWS[self.ROW]
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        ok, _ = self.build(entry, "arm64", base + ".exe")
        if not ok:
            return "skip", ""
        ok, err = self.build(entry, self.ROW, base + ".elf")
        if not ok:
            found = REFUSAL.search(err)
            if not found:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (self.ROW, err[:400])
            return "refuses", found.group(1)
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT)
        try:
            got = subprocess.run([qemu(emulator)] + machine + ["-kernel", base + ".elf", "-display", "none",
                                  "-serial", "null", "-monitor", "none",
                                  "-semihosting-config", "enable=on,target=native"],
                                 capture_output=True, timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        want = EXPECTED_32[name][0] if name in EXPECTED_32 else normalise(ref.stdout)
        if (normalise(got.stdout) == want and normalise(got.stderr) == normalise(ref.stderr)
                and (got.returncode & 255) == (ref.returncode & 255)):
            return "agrees", ""
        return "differs", "rc %d/%d out %r err %r" % (got.returncode, ref.returncode, got.stdout[-160:],
                                                      got.stderr[-160:])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def report(self, what: str, tally: "dict[str, list[str]]") -> None:
        print("\n%s على %s: اتفق %d، اترفض %d، اختلف %d" % (
            self.ROW, what, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        for line in tally["refuses"]:
            print("  رفض: " + line)

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        self.report("المدوّنة", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), ROWS[self.ROW][2][0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        self.report("الحزم", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), ROWS[self.ROW][2][1])


class NativeRiscv32(_Native):
    ROW = "ريسك٣٢"


class NativeThumb2(_Native):
    ROW = "أرم٣٢"


del _Native

if __name__ == "__main__":
    unittest.main()
