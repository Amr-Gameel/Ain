"""ق-١٠ — the native ``ريسك٦٤`` row: ELF64 images for QEMU ``virt`` with no C compiler and no linker.

``مترجم/خلفية/ريسك٦٤.عين`` lowers every function to the LIR (``بناء_منخفض``), turns floating point into calls
on ``عشري_برمجي``, allocates registers with the RV32 file and selects RV64IM code (``منخفض_ريسك٦٤``).  The runtime
helpers are the same LIR as the 32-bit rows (``مساعدات_منخفض``) with a 64-bit word, and output/exit are
semihosting calls inside the image with 8-byte parameter blocks.

The golden corpus and the feature suites are built for the row and run under ``qemu-system-riscv64 -M virt
-bios none``, then compared with a native build for this machine (``ماك-arm64``, ``لينكس-…`` or Windows):
same stdout, same stderr, same exit code (modulo 256).  Three outcomes -- **agrees**, **refuses** (a line
naming the reason), **differs** -- and only the last is a defect.  ``RV64_FLAGS`` adds compiler flags to the
RV64 build only (``-O1``, ``-O1 --مرورات_مقفولة …``).  ``RV64_WORKERS`` limits parallel QEMU instances.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import platform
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

from test_c_corpus import golden, suite_programs  # noqa: E402
from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 900.0
ROW = "ريسك٦٤"
MACHINE = ["-M", "virt", "-bios", "none", "-m", "128M"]

#: Bare metal has no command line and no files (the same contract as the 32-bit rows).
EXPECTED_64: "dict[str, bytes]" = {
    "40_args_count": "عدد الوسيطات: 0\n".encode("utf-8"),
    "41_file_io": "فشلت الكتابة\n".encode("utf-8"),
    "مكتبة/11_ملف_روح_ل": "مفيش ملفات\n".encode("utf-8"),
}

#: (programs, suites) that must agree -- raise as slices land.
FLOOR = (57, 134)

REFUSAL = re.compile("خطأ: (ريسك٦٤: [^\n]*|«[^»]+» مش متاحة على الهدف ده[^\n]*)")


def host_target() -> "tuple[str, str]":
    """The native row for this machine and its output suffix."""
    arch = platform.machine().lower()
    if sys.platform == "darwin":
        return "ماك-arm64", ""
    if sys.platform.startswith("linux"):
        return ("لينكس-arm64" if arch in ("arm64", "aarch64") else "لينكس-x64"), ""
    return ("arm64" if arch in ("arm64", "aarch64") else "x64"), ".exe"


def normalise(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


class NativeRiscv64(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not qemu("qemu-system-riscv64"):
            raise unittest.SkipTest("مفيش qemu-system-riscv64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-rv64-", ignore_cleanup_errors=True)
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

    def build(self, entry: str, target: str, out: str, extra: "list[str]") -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out] + extra,
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        host, suffix = host_target()
        ok, _ = self.build(entry, host, base + "_ref" + suffix, [])
        if not ok:
            return "skip", ""
        ok, err = self.build(entry, ROW, base + ".elf", os.environ.get("RV64_FLAGS", "").split())
        if not ok:
            found = REFUSAL.search(err)
            if not found:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (ROW, err[:400])
            return "refuses", found.group(1)
        ref = subprocess.run([base + "_ref" + suffix], capture_output=True, timeout=RUN_TIMEOUT)
        try:
            got = subprocess.run([qemu("qemu-system-riscv64")] + MACHINE + ["-kernel", base + ".elf", "-display", "none",
                                  "-serial", "null", "-monitor", "none",
                                  "-semihosting-config", "enable=on,target=native"],
                                 capture_output=True, timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        want = EXPECTED_64[name] if name in EXPECTED_64 else normalise(ref.stdout)
        if (normalise(got.stdout) == want and normalise(got.stderr) == normalise(ref.stderr)
                and (got.returncode & 255) == (ref.returncode & 255)):
            return "agrees", ""
        return "differs", "rc %d/%d out %r err %r" % (got.returncode, ref.returncode, got.stdout[-160:],
                                                      got.stderr[-160:])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": []}
        workers = int(os.environ.get("RV64_WORKERS", "3"))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def report(self, what: str, tally: "dict[str, list[str]]") -> None:
        print("\n%s على %s: اتفق %d، اترفض %d، اختلف %d" % (
            ROW, what, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        for line in tally["refuses"]:
            print("  رفض: " + line)
        for line in tally["differs"]:
            print("  اختلف: " + line)

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        self.report("المدوّنة", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOOR[0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        self.report("الحزم", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOOR[1])


class NativeRiscv64Interrupts(NativeRiscv64):
    """``@نداء(مقاطعة)`` على ريسك٦٤: روتين بيحفظ كل حاجة و``mret``، والإطار بيرجع (``data/مقاطعات_ريسك٦٤.عين``)."""

    PROGRAM = os.path.join(HERE, "data", "مقاطعات_ريسك٦٤.عين")
    EXPECTED = "ecall: 42 (1)\nنبضات: 1\n".encode("utf-8")

    # الحزم الكبيرة في الفئة الأب؛ هنا البرنامج ده بس.
    test_the_golden_corpus = None  # type: ignore[assignment]
    test_the_feature_suites = None  # type: ignore[assignment]

    def test_ecall_and_timer_interrupts(self) -> None:
        assert self._tmp
        for flags in ([], ["-O1"]):
            with self.subTest(flags=flags):
                out = os.path.join(self._tmp.name, "مقاطعات%s.elf" % "".join(flags))
                ok, err = self.build(self.PROGRAM, ROW, out, flags)
                self.assertTrue(ok, err[:2000])
                got = subprocess.run([qemu("qemu-system-riscv64")] + MACHINE + ["-kernel", out, "-display", "none",
                                      "-serial", "null", "-monitor", "none",
                                      "-semihosting-config", "enable=on,target=native"],
                                     capture_output=True, timeout=120)
                self.assertEqual(normalise(got.stdout), self.EXPECTED, got.stderr[-400:])
                self.assertEqual(got.returncode & 255, 0)


if __name__ == "__main__":
    unittest.main()
