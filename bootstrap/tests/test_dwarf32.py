"""M16 W-23 -- DWARF32 on the native 32-bit rows (``ريسك٣٢``, ``أرم٣٢``, ``أرم٣٢-م٠``).

``--معلومات_تصحيح`` on an ELF32 image adds ``.debug_abbrev/info/line/ranges`` with 4-byte addresses. Judged by
readers we did not write: ``llvm-dwarfdump --verify`` finds no errors, the line table names the source file and
starts each function at its declaration line, and ``llvm-symbolizer`` turns every function symbol (the Thumb bit
cleared) into that function's name and ``file:line``. The loadable bytes are the same with and without the flag,
so debugging information never changes the program.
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TOOLS = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Swift\Toolchains\6.3.3+Asserts\usr\bin")
EXE = ".exe"
if os.name != "nt":
    # على ماك: LLVM بتاع Homebrew (الحزمة كانت بتتخطّى كلها هناك من غير ما حد ياخد باله).
    TOOLS, EXE = "/opt/homebrew/opt/llvm/bin", ""
DWARFDUMP = os.path.join(TOOLS, "llvm-dwarfdump" + EXE)
SYMBOLIZER = os.path.join(TOOLS, "llvm-symbolizer" + EXE)
READELF = os.path.join(TOOLS, "llvm-readelf" + EXE)

SOURCE = """\
دالة ضعف(ن: ص٦٤): ص٦٤ {
    خلي س = ن * ٢
    رجّع س + ١
}

دالة ابدأ() {
    حط مجموع: ص٦٤ = ٠
    لكل ي في ٠..١٠ {
        مجموع = مجموع + ضعف(ي)
    }
    اطبع("{مجموع}")
}
"""
DECLARED = {"ضعف": 1, "ابدا": 6}


def loadable(image: bytes) -> bytes:
    """Bytes of every PT_LOAD segment, in order."""
    phoff, = struct.unpack_from("<I", image, 28)
    phnum, = struct.unpack_from("<H", image, 44)
    out = b""
    for i in range(phnum):
        p_type, p_offset, _va, _pa, p_filesz = struct.unpack_from("<IIIII", image, phoff + 32 * i)
        if p_type == 1:
            out += image[p_offset:p_offset + p_filesz]
    return out


@unittest.skipUnless(all(os.path.exists(t) for t in (DWARFDUMP, SYMBOLIZER, READELF)), "LLVM tools not installed")
class Dwarf32(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf32-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls.src = os.path.join(cls._tmp.name, "مصحّح.عين")
        with open(cls.src, "w", encoding="utf-8", newline="\n") as f:
            f.write(SOURCE)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, row: str, debug: bool) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, "%s%s.elf" % (row, "-g" if debug else ""))
        args = [self._exe, "ابني", self.src, "--مكتبة", LIBRARY, "--هدف", row, "--من_غير_مخزن", "--ناتج", out]
        if debug:
            args.insert(-2, "--معلومات_تصحيح")
        done = subprocess.run(args, capture_output=True, timeout=600)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return out

    def check_row(self, row: str) -> None:
        plain, debug = self.build(row, False), self.build(row, True)
        with open(plain, "rb") as f:
            plain_bytes = f.read()
        with open(debug, "rb") as f:
            debug_bytes = f.read()
        self.assertEqual(loadable(plain_bytes), loadable(debug_bytes))
        self.assertNotIn(b".debug_info", plain_bytes)
        verify = subprocess.run([DWARFDUMP, "--verify", debug], capture_output=True, text=True, timeout=120)
        self.assertEqual(0, verify.returncode, verify.stdout + verify.stderr)
        self.assertIn("No errors.", verify.stdout)
        info = subprocess.run([DWARFDUMP, "--debug-info", debug], capture_output=True, text=True,
                              encoding="utf-8", timeout=120).stdout
        self.assertIn("addr_size = 0x04", info)
        symbols = subprocess.run([READELF, "-s", debug], capture_output=True, text=True, encoding="utf-8",
                                 timeout=120).stdout
        for name, line in DECLARED.items():
            m = re.search(r"^\s*\d+:\s+([0-9a-f]+)\s+\d+\s+FUNC\s+\S+\s+\S+\s+\S+\s+\S+\.%s$" % name, symbols, re.M)
            self.assertIsNotNone(m, symbols)
            address = int(m.group(1), 16) & ~1
            where = subprocess.run([SYMBOLIZER, "--obj=" + debug, hex(address)], capture_output=True, text=True,
                                   encoding="utf-8", timeout=120).stdout.split("\n")
            self.assertTrue(where[0].endswith("." + name), where)
            self.assertTrue(where[1].endswith("مصحّح.عين:%d:0" % line), where)

    def test_rv32(self) -> None:
        self.check_row("ريسك٣٢")

    def test_thumb2(self) -> None:
        self.check_row("أرم٣٢")

    def test_armv6m(self) -> None:
        self.check_row("أرم٣٢-م٠")


if __name__ == "__main__":
    unittest.main()
