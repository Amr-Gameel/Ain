"""Saturating ``+| -| *|`` on every integer width, judged against the mathematics on every native path.

Found while bringing saturating arithmetic to the LIR (it was refused there): the old arm64 code generator
clamped with a signed 64-bit compare, so ``ط٣٢ *| ط٣٢`` past 2^63 came out 0, and its 64-bit multiply did not
saturate at all; x64 refused 64-bit saturation; the C backend had the same 2^63 clamp and refused 64-bit.
Each width gets its extremes and a few middle values, every ordered pair, all three operators; the expected
line is ``clamp(a op b)`` computed in Python. Paths: arm64 -O0/-O1, x64 -O0/-O1 (the host runs x64 images),
RV32 and Thumb-2 under QEMU semihosting, wasm32 under node (tree and -O1), and the C backend through clang.
"""

from __future__ import annotations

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

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
WASI_HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
SDK = r"C:\Program Files (x86)\Windows Kits\10\Lib\10.0.26100.0\um\arm64"

TYPES = {"ص٨": (8, True), "ط٨": (8, False), "ص١٦": (16, True), "ط١٦": (16, False),
         "ص٣٢": (32, True), "ط٣٢": (32, False), "ص٦٤": (64, True), "ط٦٤": (64, False)}


def values(bits: int, signed: bool) -> "list[int]":
    lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
    return sorted({lo, lo + 1, lo // 2 if signed else hi // 3, -1 if signed else 1, 0, 1, 2, hi // 2, hi - 1, hi})


def program() -> "tuple[str, str]":
    body, expected = [], []
    for i, (name, (bits, signed)) in enumerate(TYPES.items()):
        vals = values(bits, signed)
        lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
        literal = "، ".join(str(v) if v >= 0 else "-%d" % -v for v in vals)
        body.append("    حط قيم_%d: [%d]%s = [%s]" % (i, len(vals), name, literal))
        body.append('    لكل أ في قيم_%d { لكل ب في قيم_%d { اطبع("{أ +| ب} {أ -| ب} {أ *| ب}") } }' % (i, i))
        for a in vals:
            for b in vals:
                expected.append(" ".join(str(max(lo, min(hi, r))) for r in (a + b, a - b, a * b)))
    return "دالة ابدأ() {\n" + "\n".join(body) + "\n}\n", "\n".join(expected) + "\n"


class Saturating(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-sat-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        source, cls.expected = program()
        cls.src = os.path.join(cls._tmp.name, "مشبع.عين")
        with open(cls.src, "w", encoding="utf-8", newline="\n") as f:
            f.write(source)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, out: str, *flags: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, out)
        done = subprocess.run([self._exe, "ابني", self.src, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags,
                               "--ناتج", path], capture_output=True, timeout=600)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return path

    def check(self, output: bytes) -> None:
        self.assertEqual(self.expected, output.decode("utf-8").replace("\r\n", "\n"))

    def test_arm64(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                image = self.build("a%d.exe" % len(flags), *flags)
                self.check(subprocess.run([image], capture_output=True, timeout=60).stdout)

    def test_x64(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                image = self.build("x%d.exe" % len(flags), "--هدف", "x64", *flags)
                self.check(subprocess.run([image], capture_output=True, timeout=120).stdout)

    def run_qemu(self, binary: str, machine: "list[str]", elf: str) -> bytes:
        exe = qemu(binary)
        if not exe:
            self.skipTest("مفيش " + binary)
        return subprocess.run([exe, *machine, "-kernel", elf, "-display", "none", "-monitor", "none",
                               "-serial", "null", "-semihosting-config", "enable=on,target=native"],
                              capture_output=True, timeout=300).stdout

    def test_rv32(self) -> None:
        elf = self.build("r.elf", "--هدف", "ريسك٣٢", "-O1")
        self.check(self.run_qemu("qemu-system-riscv32", ["-M", "virt", "-bios", "none"], elf))

    def test_thumb2(self) -> None:
        elf = self.build("t.elf", "--هدف", "أرم٣٢")
        self.check(self.run_qemu("qemu-system-arm", ["-M", "mps2-an385"], elf))

    @unittest.skipUnless(shutil.which("node"), "مفيش node")
    def test_wasm(self) -> None:
        """واسم٣٢ تحت node: الشجرة (من غير ‎-O1) كانت بترفض المشبع ٦٤ بت وضرب ط٣٢ المشبع («واسم: مشبع ٦٤ لسه»)."""
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                module = self.build("w%d.wasm" % len(flags), "--هدف", "واسم٣٢", *flags)
                done = subprocess.run(["node", "--no-warnings", WASI_HOST, module], capture_output=True, timeout=120)
                self.assertEqual((0, b""), (done.returncode, done.stderr))
                self.check(done.stdout)

    @unittest.skipUnless(shutil.which("clang") and os.path.isdir(SDK), "مفيش clang وSDK ويندوز")
    def test_c_backend(self) -> None:
        assert self._tmp
        source = self.build("م.c", "--هدف", "سي")
        image = os.path.join(self._tmp.name, "c.exe")
        done = subprocess.run(["clang", "--target=aarch64-pc-windows-msvc", "-O1", "-nostdlib",
                               "-fno-sanitize=undefined", "-mno-stack-arg-probe", "-fuse-ld=lld",
                               "-Wl,/entry:ain_entry", "-Wl,/subsystem:console", source, "-L", SDK,
                               "-lkernel32", "-o", image], capture_output=True, timeout=300)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        self.check(subprocess.run([image], capture_output=True, timeout=60).stdout)


if __name__ == "__main__":
    unittest.main()
