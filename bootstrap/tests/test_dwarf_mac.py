"""DWARF in Mach-O images (خطة-ماك.md، م-٦), judged by readers we did not write: dwarfdump, otool, lldb.

``--معلومات_تصحيح`` on ``ماك-arm64`` used to be refused by name.  The image now carries the same four
DWARF sections as the Linux and Windows images, as ``__debug_*`` in a ``__DWARF`` segment of the executable
itself (as Go does) -- no dSYM and no ``dsymutil``.  The segment is file-only (no access) between ``__DATA``
and ``__LINKEDIT``; addresses are written at the link base (``0x100000000``) and lldb applies the ASLR slide.
The checks:

1. **The image still runs**, signature and all, with the extra segment inside what the signature covers.
2. **dwarfdump --verify** finds no error, and otool lists the four sections in ``__DWARF``.
3. **lldb, with no process**, resolves a breakpoint on the function to its source line, and ``image lookup``
   finds the function's line and its variables with their written names -- and the parameter's ``sp`` offset
   is the slot the code stores it in before that stop (otool's disassembly).
4. **lldb with a process** stops, steps and reads the locals -- only when Developer Mode is on
   (``DevToolsSecurity -status``); otherwise lldb blocks on an authorization prompt, so it is skipped by name.
5. **Without the flag nothing changes**: no ``__DWARF`` segment, and ``__text`` byte for byte the same.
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

from test_dwarf_windows import PROGRAM  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
SECTIONS = ("__debug_abbrev", "__debug_info", "__debug_line", "__debug_ranges")


def developer_mode() -> bool:
    """من غيره `lldb` بيستنّى إذن من الواجهة لحد ما يخلص وقته."""
    try:
        done = subprocess.run(["DevToolsSecurity", "-status"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "enabled" in done.stdout.decode("utf-8", "replace")


def text_section(otool: str, image: str) -> bytes:
    """بايتات `__text` بمكانها وحجمها من `otool -l` — قاري مش بتاعنا."""
    done = subprocess.run([otool, "-l", image], capture_output=True, timeout=60)
    listing = done.stdout.decode("utf-8", "replace")
    found = re.search(r"sectname __text\n\s+segname __TEXT\n\s+addr \S+\n\s+size (0x[0-9a-f]+)\n\s+offset (\d+)",
                      listing)
    assert found, listing[:3000]
    size, offset = int(found.group(1), 16), int(found.group(2))
    with open(image, "rb") as handle:
        handle.seek(offset)
        return handle.read(size)


@unittest.skipUnless(sys.platform == "darwin", "ماك بس")
class DwarfInMachO(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.lldb = shutil.which("lldb")
        cls.dwarfdump = shutil.which("dwarfdump")
        cls.otool = shutil.which("otool")
        if not (cls.lldb and cls.dwarfdump and cls.otool):
            raise unittest.SkipTest("مفيش أدوات سطر الأوامر (lldb وdwarfdump وotool)")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-macho-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "t.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        # كل صورة في مجلد لوحدها باسم `t`: التوقيع شايل الاسم، و`__text` بيتقارن بين الاتنين.
        for folder, extra in (("dwarf", ["--معلومات_تصحيح"]), ("bare", [])):
            os.makedirs(os.path.join(d, folder))
            done = subprocess.run([cls.native, "ابني", "t.عين", "--مكتبة", LIBRARY, "--هدف", "ماك-arm64",
                                   "--من_غير_مخزن", *extra, "--ناتج", os.path.join(folder, "t")],
                                  capture_output=True, timeout=600, cwd=d)
            if done.returncode != 0:
                raise AssertionError(done.stderr.decode("utf-8", "replace")[-3000:])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, *names: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, *names)

    def lldb_batch(self, *commands: str) -> str:
        argv = [self.lldb, "--batch"]
        for command in commands:
            argv += ["-o", command]
        done = subprocess.run([*argv, "t"], capture_output=True, timeout=180, cwd=self.path("dwarf"))
        return done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")

    def test_the_image_still_runs(self) -> None:
        done = subprocess.run([self.path("dwarf", "t")], capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.decode("utf-8")), (0, "42\nخلصنا\n"))

    def test_dwarfdump_verifies_and_otool_lists_the_segment(self) -> None:
        done = subprocess.run([self.dwarfdump, "--verify", self.path("dwarf", "t")], capture_output=True, timeout=60)
        self.assertIn("No errors.", done.stdout.decode("utf-8", "replace"))
        listing = subprocess.run([self.otool, "-l", self.path("dwarf", "t")], capture_output=True,
                                 timeout=60).stdout.decode("utf-8", "replace")
        found = set(re.findall(r"sectname (\S+)\n\s+segname __DWARF\n", listing))
        self.assertEqual(found, set(SECTIONS), listing[-3000:])

    def test_lldb_resolves_the_line_without_a_process(self) -> None:
        g = self.lldb_batch("breakpoint set -n t.ضعف", "image lookup -v -n t.ضعف")
        self.assertRegex(g, r"Breakpoint 1: where = t`t\.ضعف \+ \d+ at t\.عين:2(:\d+)?, address = 0x", g)
        self.assertRegex(g, r"LineEntry: \[0x[0-9a-f]+-0x[0-9a-f]+\): \S*t\.عين:1", g)
        self.assertRegex(g, r'Variable: id = \{0x[0-9a-f]+\}, name = "س", type = "ص٦٤"', g)
        self.assertRegex(g, r'Variable: id = \{0x[0-9a-f]+\}, name = "ن", type = "ص٦٤"', g)
        # ط-٢٥ (محرر عين): المتغير المحلي معاه سطر تعريفه، فالمصحح يخبّيه قبل السطر ده؛ والمعامل من غير.
        self.assertRegex(g, r'name = "ن", type = "ص٦٤", [^\n]*decl = t\.عين:2', g)

    def test_the_parameter_sits_where_the_code_keeps_it(self) -> None:
        """من غير عملية شغّالة الحَكَم تركيبي (زي x64 في ط-٢٣): مكان `س` في DWARF من `x29` (عشان المصحح يلاقيه في
        أي إطار من سلسلة الإطارات)، وبعد `sub sp, sp, #الإطار` في المقدمة هو خانة `sp` اللي الكود بيكتب فيها قبل
        العنوان اللي lldb اختاره للوقفة على السطر ٢."""
        g = self.lldb_batch("breakpoint set -n t.ضعف", "image lookup -v -n t.ضعف")
        stop = re.search(r"at t\.عين:2(?::\d+)?, address = (0x[0-9a-f]+)", g)
        where = re.search(r'name = "س", type = "ص٦٤", valid ranges = <block>, location = DW_OP_breg29 W29-(\d+)', g)
        self.assertTrue(stop and where, g)
        code = subprocess.run([self.otool, "-tvV", self.path("dwarf", "t")], capture_output=True,
                              timeout=60).stdout.decode("utf-8", "replace")
        body = code.split("\nt.ضعف:\n", 1)[1]
        frame = re.search(r"\tsub\tsp, sp, #(0x[0-9a-f]+)", body.split("\n\n", 1)[0])
        self.assertTrue(frame, body[:600])
        offset = int(frame.group(1), 16) - int(where.group(1))
        self.assertGreaterEqual(offset, 0)
        slot = "[sp]" if offset == 0 else "[sp, #0x%x]" % offset
        before = []
        for line in body.splitlines():
            address, _, instruction = line.partition("\t")
            if int(address, 16) >= int(stop.group(1), 16):
                break
            before.append(instruction)
        self.assertTrue([i for i in before if i.startswith("str\t") and i.endswith(", " + slot)], before)

    @unittest.skipUnless(developer_mode(), "Developer Mode مقفول: lldb بيستنّى إذن الواجهة (sudo DevToolsSecurity -enable)")
    def test_lldb_stops_steps_and_reads_the_locals(self) -> None:
        g = self.lldb_batch("breakpoint set -n t.ضعف", "run", "frame variable", "next", "frame variable", "up",
                            "frame variable", "kill")
        self.assertRegex(g, r"t\.ضعف\(س=21\) at t\.عين:2\n", g)
        self.assertRegex(g, r"t\.ضعف\(س=21\) at t\.عين:3\n", g)
        self.assertRegex(g, r"\) س = 21\n", g)
        self.assertRegex(g, r"\) ن = 42\n", g)
        self.assertRegex(g, r"frame #1: 0x[0-9a-f]+ t`t\.ابدا at t\.عين:8\n", g)
        self.assertRegex(g, r"\) أ = 21\n", g)

    def test_without_the_flag_nothing_changes(self) -> None:
        listing = subprocess.run([self.otool, "-l", self.path("bare", "t")], capture_output=True,
                                 timeout=60).stdout.decode("utf-8", "replace")
        self.assertNotIn("__DWARF", listing)
        self.assertEqual(text_section(self.otool, self.path("dwarf", "t")),
                         text_section(self.otool, self.path("bare", "t")))


if __name__ == "__main__":
    unittest.main()
