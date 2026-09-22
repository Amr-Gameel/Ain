"""DWARF in Windows images (ط-٢٠), judged by readers we did not write: lldb, llvm-objdump, llvm-dwarfdump.

``--معلومات_تصحيح`` used to be Linux-only.  A PE image now carries the same four ``.debug_*`` sections as
MinGW images do, appended after the last section once the image is linked: long names through the COFF string
table (``/4`` in the header), discardable and read-only, and addresses at the preferred base with no base
relocation -- when ASLR moves the image, lldb applies the slide itself.  The checks:

1. **lldb stops on a function and reads everything back**: the frame line with the argument, ``next`` to the
   following line, ``frame variable`` with the values, and one frame up the caller's locals by their written
   names (``أ``, not the folded ``ا``).
2. **llvm-objdump names the sections** from the string table, and **llvm-dwarfdump --verify** finds no error
   in the arm64 image or the x64 one.
3. **Without the flag nothing changes**: no ``.debug_*``, no string table, and ``.text`` byte for byte the same.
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

import pe_inspect  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402
from test_sysregs import find_llvm  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")

PROGRAM = """\
دالة ضعف(س: ص٦٤): ص٦٤ {
    خلي ن = س * ٢
    رجّع ن
}

دالة ابدأ() {
    خلي أ = ٢١
    خلي ب = ضعف(أ)
    لو ب > ٤٠ {
        اطبع("{ب}")
    }
    اطبع("خلصنا")
}
"""


def find_lldb() -> "str | None":
    found = shutil.which("lldb")
    if found:
        return found
    llvm = find_llvm()
    if llvm:
        candidate = os.path.join(os.path.dirname(llvm[1]), "lldb.exe")
        if os.path.isfile(candidate):
            return candidate
    return None


@unittest.skipUnless(os.name == "nt", "ويندوز بس")
class DwarfInPE(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.lldb = find_lldb()
        if cls.lldb is None:
            raise unittest.SkipTest("مفيش lldb")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-pe-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين.exe")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "t.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        for out, extra in (("t.exe", ["--معلومات_تصحيح"]), ("bare.exe", []),
                           ("t64.exe", ["--هدف", "x64", "--معلومات_تصحيح"])):
            done = subprocess.run([cls.native, "ابني", "t.عين", "--مكتبة", LIBRARY, *extra, "--ناتج", out],
                                  capture_output=True, timeout=600, cwd=d)
            if done.returncode != 0:
                raise AssertionError(done.stderr.decode("utf-8", "replace")[-3000:])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, name: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, name)

    def test_the_image_still_runs(self) -> None:
        done = subprocess.run([self.path("t.exe")], capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.decode("utf-8").replace("\r\n", "\n")), (0, "42\nخلصنا\n"))

    def test_lldb_stops_steps_and_reads_the_locals(self) -> None:
        assert self.lldb
        done = subprocess.run(
            [self.lldb, "--batch", "-o", "breakpoint set -n t.ضعف", "-o", "run", "-o", "frame variable",
             "-o", "next", "-o", "frame variable", "-o", "up", "-o", "frame variable", "-o", "kill", "t.exe"],
            capture_output=True, timeout=180, cwd=self._tmp.name if self._tmp else None)
        g = done.stdout.decode("utf-8", "replace")
        self.assertRegex(g, r"t\.ضعف\(س=21\) at t\.عين:2\n", g)
        self.assertRegex(g, r"t\.ضعف\(س=21\) at t\.عين:3\n", g)
        self.assertRegex(g, r"\) س = 21\n", g)
        self.assertRegex(g, r"\) ن = 42\n", g)
        self.assertRegex(g, r"frame #1: 0x[0-9a-f]+ t\.exe`t\.ابدا at t\.عين:8\n", g)
        self.assertRegex(g, r"\) أ = 21\n", g)

    def test_llvm_objdump_names_the_debug_sections(self) -> None:
        llvm = find_llvm()
        if llvm is None:
            self.skipTest("مفيش llvm-objdump")
        done = subprocess.run([llvm[1], "-h", self.path("t.exe")], capture_output=True, timeout=60)
        names = set(re.findall(r"^\s*\d+\s+(\S+)", done.stdout.decode("utf-8", "replace"), re.M))
        self.assertTrue({".debug_abbrev", ".debug_info", ".debug_line", ".debug_ranges"} <= names, names)

    def test_llvm_dwarfdump_verifies_arm64_and_x64(self) -> None:
        """قاري تالت: `llvm-dwarfdump --verify` على الصورتين — والـx64 بتشتغل (بمحاكاة على arm64)."""
        llvm = find_llvm()
        if llvm is None:
            self.skipTest("مفيش llvm")
        dump = os.path.join(os.path.dirname(llvm[1]), "llvm-dwarfdump.exe")
        if not os.path.isfile(dump):
            self.skipTest("مفيش llvm-dwarfdump")
        for image in ("t.exe", "t64.exe"):
            done = subprocess.run([dump, "--verify", self.path(image)], capture_output=True, timeout=60)
            self.assertIn("No errors.", done.stdout.decode("utf-8", "replace"), image)
        ran = subprocess.run([self.path("t64.exe")], capture_output=True, timeout=60)
        self.assertEqual(ran.stdout.decode("utf-8").replace("\r\n", "\n"), "42\nخلصنا\n")

    def test_x64_variables_sit_where_the_code_keeps_them(self) -> None:
        """ط-٢٣: المتغيرات على x64 كمان، بمكان `DW_OP_breg7` (`rsp`). lldb بتاع arm64 مابيعرفش يصحّح عملية x64
        تحت المحاكاة، فالحَكَم هنا تركيبي: إزاحة المعامل `س` في DWARF هي هي الخانة اللي الكود بيحط فيها `rcx`
        (أول معامل في اصطلاح ويندوز x64) في أول الدالة."""
        llvm = find_llvm()
        if llvm is None:
            self.skipTest("مفيش llvm")
        dump = os.path.join(os.path.dirname(llvm[1]), "llvm-dwarfdump.exe")
        info = subprocess.run([dump, "--debug-info", self.path("t64.exe")], capture_output=True,
                              timeout=60).stdout.decode("utf-8", "replace")
        found = re.search(r'DW_AT_name\s+\("\\330\\263"\)\s+DW_AT_type[^\n]*\n\s+DW_AT_location\s+\(DW_OP_breg7 RSP\+(\d+)\)',
                          info)
        self.assertTrue(found, info[-3000:])
        offset = int(found.group(1))
        code = subprocess.run([llvm[1], "-d", "--no-show-raw-insn", self.path("t64.exe")], capture_output=True,
                              timeout=60).stdout.decode("utf-8", "replace")
        self.assertIn("movq\t%%rcx, 0x%x(%%rsp)" % offset, code)

    def test_without_the_flag_nothing_changes(self) -> None:
        with open(self.path("t.exe"), "rb") as handle:
            with_dwarf = pe_inspect.parse_pe(handle.read())
        with open(self.path("bare.exe"), "rb") as handle:
            bare = pe_inspect.parse_pe(handle.read())
        self.assertEqual(bare.file_header.pointer_to_symbol_table, 0)
        self.assertNotEqual(with_dwarf.file_header.pointer_to_symbol_table, 0)
        self.assertFalse([s for s in bare.sections if s.name.startswith("/")])

        def text(image: "pe_inspect.PEImage") -> bytes:
            s = [s for s in image.sections if s.name == ".text"][0]
            return image.data[s.pointer_to_raw_data:s.pointer_to_raw_data + s.virtual_size]

        self.assertEqual(text(with_dwarf), text(bare))


if __name__ == "__main__":
    unittest.main()
