"""M13 — 32-bit through C (``مترجم/خطة-اللوحات.md`` W-1, W-2, W-5).

The golden corpus (``tests/programs/``) and the compiler's feature suites
(``مترجم/اختبارات/``) are built three more times, for the three 32-bit rows
of the C route, and compared against the native **arm64** build of the same
program: same stdout, same stderr, same exit code (modulo 256).

=============  ==========================================  ==========================
row            C compiler                                   runs under
=============  ==========================================  ==========================
سي-واسم٣٢      clang ``--target=wasm32``, wasm-ld           node (``c32/wasm_host.mjs``)
سي-ريسك٣٢      ``riscv32-esp-elf-gcc`` (Arduino ESP32 core)  QEMU ``virt``, semihosting
سي-أرم٣٢       clang ``thumbv7em-none-eabihf``, lld         QEMU ``mps2-an500``, semihosting
=============  ==========================================  ==========================

The row has no operating system: the emitted C calls three hooks the host
provides (``ain_host_write``/``ain_host_exit``/``ain_host_alloc``, B-9), and
``نظام.مضيف`` resolves to ``نظام.معدن`` over them.  ``c32/`` holds the hosts:
a node shim for wasm32, and a startup file per QEMU machine that plays the part
of "the user's C toolchain" -- vector table, ``.bss``, semihosting, and for Arm
the handful of AEABI 64-bit helpers compiler-rt would have supplied (there is
no compiler-rt for Thumb on this laptop, and zig segfaults building one).

Why Cortex-M7 and not the plan's M3: without compiler-rt there is no soft
float either, and ``mps2-an500``'s M7 has a double-precision FPU, so ``ع٦٤`` is
hardware.  The M3 row comes back with a real ``libgcc`` or the native Thumb
backend (M16-ب).

Three outcomes, as in every corpus: **agrees**, **refuses** (a line saying why),
**differs** -- only the last is a defect.  A program whose output is *meant* to
differ on a 32-bit machine with no OS (``@حجم(نص)`` is 8, there are no
arguments and no files) carries its 32-bit stdout in :data:`EXPECTED_32` with
the reason, so the comparison stays exact instead of being skipped.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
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
from test_c_corpus import golden, suite_programs  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
HOSTS = os.path.join(HERE, "c32")
BUILD_TIMEOUT = 600.0
#: بيمسك التعليق، مش بيقيس السرعة: «كسور/فرق_الكسور» على صف armv7 تحت QEMU عدّى ٦٠ ثانية والجهاز محمّل (زي
#: `test_c_corpus` و`test_native32`) — الحد القديم كان بيحكم على الحِمل.
RUN_TIMEOUT = 600.0

QEMU_DIR = r"C:\Program Files\qemu"
ESP_GCC = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Arduino15", "packages", "esp32", "tools",
                       "esp-rv32", "2601", "bin", "riscv32-esp-elf-gcc.exe")

#: Output that is correct *because* the row is 32-bit with no OS.
EXPECTED_32: "dict[str, tuple[bytes, str]]" = {
    "28_pointers": (b"20 20\n8 8 1 4 8\n12 4\n0 4 8\n10 20 40\n99\n3\n",
                    "@حجم(نص) كلمتين = ٨ على ٣٢ بت"),
    "40_args_count": ("عدد الوسيطات: 0\n".encode("utf-8"),
                      "من غير نظام مفيش سطر أوامر: نظام.معدن بيرجّع صفر وسيطات"),
    "41_file_io": ("فشلت الكتابة\n".encode("utf-8"),
                   "من غير نظام مفيش ملفات: نظام.معدن بيرجّع «مش متعمل»"),
    "مكتبة/11_ملف_روح_ل": ("مفيش ملفات\n".encode("utf-8"),
                           "من غير نظام مفيش ملفات: نظام.معدن بيرجّع «مش متعمل»"),
    "صفات/05_تطبيق_عام": ("واحد\nأهلا\nعلبة فيها واحد\n8\n8\nواحد\n".encode("utf-8"),
                          "@حجم(علبة[نص]) = نص = كلمتين = ٨ على ٣٢ بت"),
}

#: Floors per row (programs, suites); raise as slices land.
FLOORS = {
    "سي-واسم٣٢": (55, 93),
    "سي-ريسك٣٢": (55, 93),
    "سي-أرم٣٢": (55, 93),
}


def qemu(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    path = os.path.join(QEMU_DIR, name + ".exe")
    return path if os.path.isfile(path) else None


class _Row(unittest.TestCase):
    """One 32-bit row against native arm64."""

    ROW = ""
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not cls.ROW:
            raise unittest.SkipTest("قاعدة")
        missing = cls.missing_tools()
        if missing:
            raise unittest.SkipTest("مفيش %s" % missing)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-c32-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    @classmethod
    def missing_tools(cls) -> str:
        return ""

    def build(self, entry: str, target: str, out: str) -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def compile_and_run(self, source: str, base: str) -> "tuple[int, bytes, bytes]":
        raise NotImplementedError

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        """``(outcome, detail)``; outcome is agrees / refuses / differs / skip."""
        assert self._tmp
        # أسامي لاتيني: `riscv32-esp-elf-gcc` على ويندوز ما بيفتحش مسار عربي.
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        # المرجع الأصلي للمضيف: arm64 لويندوز، و`ماك-arm64` على الماك (صورة ويندوز ما بتشتغلش هناك).
        ok, _ = self.build(entry, "ماك-arm64" if sys.platform == "darwin" else "arm64", base + ".exe")
        if not ok:
            return "skip", ""        # arm64 itself rejects it: an error fixture, or a عين-٠-only program
        ok, err = self.build(entry, self.ROW, base + ".c")
        if not ok:
            lines = refusal_reasons(err, "خطأ: سي", self.ROW)
            if not lines:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (self.ROW, err[:400])
            return "refuses", lines[0]
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT)
        try:
            got = self.compile_and_run(base + ".c", base)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        except AssertionError as failed:
            return "differs", "سي المطلّعة ما اتبنتش: %s" % str(failed)[:600]
        want_out = ref.stdout.replace(b"\r\n", b"\n")
        if name in EXPECTED_32:
            want_out = EXPECTED_32[name][0]
        same = (got[1].replace(b"\r\n", b"\n") == want_out
                and got[2].replace(b"\r\n", b"\n") == ref.stderr.replace(b"\r\n", b"\n")
                and (got[0] & 255) == (ref.returncode & 255))
        if same:
            return "agrees", ""
        return "differs", "rc %d/%d out %r err %r" % (got[0], ref.returncode, got[1][:160], got[2][:160])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        print("\n%s على المدوّنة: اتفق %d، اترفض %d، اختلف %d" % (
            self.ROW, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        for line in tally["refuses"]:
            print("  رفض: " + line)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[self.ROW][0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        print("\n%s على الحزم: اتفق %d، اترفض %d، اختلف %d" % (
            self.ROW, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[self.ROW][1])


class Wasm32(_Row):
    ROW = "سي-واسم٣٢"

    @classmethod
    def missing_tools(cls) -> str:
        if not shutil.which("clang"):
            return "clang"
        if not shutil.which("node"):
            return "node"
        # clang بيربط wasm32 بـ`wasm-ld` (من lld)؛ clang بتاع آبل مالوش.
        if not shutil.which("wasm-ld"):
            return "wasm-ld"
        return ""

    def compile_and_run(self, source: str, base: str) -> "tuple[int, bytes, bytes]":
        wasm = base + ".wasm"
        done = subprocess.run(["clang", "--target=wasm32", "-nostdlib", "-O1", "-w", "-Wl,--no-entry",
                               "-Wl,--export=ain_entry", "-Wl,--allow-undefined", "-Wl,-z,stack-size=8388608",
                               source, "-o", wasm], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        ran = subprocess.run(["node", os.path.join(HOSTS, "wasm_host.mjs"), wasm], capture_output=True,
                             timeout=RUN_TIMEOUT)
        return ran.returncode, ran.stdout, ran.stderr


class Riscv32(_Row):
    ROW = "سي-ريسك٣٢"

    @classmethod
    def missing_tools(cls) -> str:
        if not os.path.isfile(ESP_GCC):
            return "riscv32-esp-elf-gcc"
        if not qemu("qemu-system-riscv32"):
            return "qemu-system-riscv32"
        return ""

    def compile_and_run(self, source: str, base: str) -> "tuple[int, bytes, bytes]":
        elf = base + ".rv.elf"
        done = subprocess.run([ESP_GCC, "-march=rv32imac_zicsr_zifencei", "-mabi=ilp32", "-nostdlib",
                               "-ffreestanding", "-O1", "-w", "-T", os.path.join(HOSTS, "rv32.ld"),
                               os.path.join(HOSTS, "rv32_crt.c"), source, "-lgcc", "-o", elf],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        ran = subprocess.run([qemu("qemu-system-riscv32"), "-M", "virt", "-bios", "none", "-kernel", elf,
                              "-display", "none", "-serial", "null", "-monitor", "none",
                              "-semihosting-config", "enable=on,target=native"],
                             capture_output=True, timeout=RUN_TIMEOUT)
        return ran.returncode, ran.stdout, ran.stderr


class Arm32(_Row):
    ROW = "سي-أرم٣٢"

    @classmethod
    def missing_tools(cls) -> str:
        if not shutil.which("clang"):
            return "clang"
        if not qemu("qemu-system-arm"):
            return "qemu-system-arm"
        return ""

    def compile_and_run(self, source: str, base: str) -> "tuple[int, bytes, bytes]":
        elf = base + ".arm.elf"
        done = subprocess.run(["clang", "--target=thumbv7em-none-eabihf", "-mcpu=cortex-m7", "-mfpu=fpv5-d16",
                               "-mfloat-abi=hard", "-nostdlib", "-ffreestanding", "-fno-builtin", "-O1", "-w",
                               "-fuse-ld=lld", "-Wl,-T," + os.path.join(HOSTS, "arm.ld"),
                               os.path.join(HOSTS, "arm_crt.c"), source, "-o", elf],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        ran = subprocess.run([qemu("qemu-system-arm"), "-M", "mps2-an500", "-kernel", elf,
                              "-display", "none", "-serial", "null", "-monitor", "none",
                              "-semihosting-config", "enable=on,target=native"],
                             capture_output=True, timeout=RUN_TIMEOUT)
        return ran.returncode, ran.stdout, ran.stderr


del _Row

if __name__ == "__main__":
    unittest.main()
