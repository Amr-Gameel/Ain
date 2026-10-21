"""Variable locations under ``-O1``: only what is certainly right.

Without optimisation every local has a stack slot for the whole function, and DWARF says so.  Under ``-O1`` the
low IR promotes a local to SSA values unless its address escapes, and the register allocator keeps no record of
which register holds which source variable over which range -- so a location list would be a guess.  What *is*
exact:

* a local that **keeps a frame slot** after every pass (an aggregate or scalar whose address reaches a call or a
  store: ``دالة_منخفضة.خانات_عايشة``) lives in that slot for the whole function -- stores are never removed, and
  the two passes that drop a slot's writes drop the whole slot.  It gets ``DW_OP_breg29``/``DW_OP_breg7``;
* a function the low selectors refused is emitted by the unoptimised generator: its locals are located as at -O0;
* every other local or parameter is still a DIE (name, type, declaration line) **without** ``DW_AT_location``:
  the debugger says «optimized out» instead of showing a slot that is not the variable.

The judges: ``llvm-dwarfdump --verify``; lldb stopped in a callee on a native macOS image reads the caller's
slot-resident struct and scalar at two different moments (values the program itself prints) and reports the
register-resident ones as unavailable; with the low path switched off (``--منخفض_لـ 0``) every local is read; and
on x64 the DWARF offset is the ``lea``'d ``rsp`` slot whose address the code passes to the callee (static -- x64
does not run here).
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

from test_dwarf_mac import developer_mode  # noqa: E402
from test_dwarf_types import parse_dies, tool  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")

# الدالتين المندوهتين كبار كفاية (طباعة) عشان ما يتضمّنوش — حتى بحد التضمين الأكبر للنداء اللي جوّه لفّة: عنوان
# «ع» و«هارب» بيهرب بجد.
PROGRAM = """\
نوع عدّاد {
    قيمة: ص٦٤
    خطوة: ص٦٤
}

دالة زوّد(ع: &عدّاد، كام: ص٦٤) {
    حط ي: ص٦٤ = ٠
    طول ما ي < كام {
        ع.قيمة += ع.خطوة
        ي += ١
    }
    اطبع("زوّد: {ع.قيمة} {ع.خطوة} {كام} {ي}")
    اطبع("تاني: {ع.قيمة + ١} {ع.خطوة + ١} {كام + ١} {ي + ١}")
    اطبع("تالت: {ع.قيمة + ٢} {ع.خطوة + ٢} {كام + ٢} {ي + ٢}")
    اطبع("رابع: {ع.قيمة + ٣} {ع.خطوة + ٣} {كام + ٣} {ي + ٣}")
}

دالة غيّر(م: *ص٦٤) {
    على مسؤوليتي {
        *م = *م * ٣
        اطبع("غيّر: {*م} {*م + ١} {*م + ٢} {*م + ٣}")
        اطبع("تاني: {*م + ٤} {*م + ٥} {*م + ٦} {*م + ٧}")
        اطبع("تالت: {*م + ٨} {*م + ٩} {*م + ١٠} {*م + ١١}")
        اطبع("رابع: {*م + ١٢} {*م + ١٣} {*م + ١٤} {*م + ١٥}")
    }
}

دالة شغل(بداية: ص٦٤): ص٦٤ {
    حط ع = عدّاد { قيمة: بداية، خطوة: ٥ }
    حط هارب: ص٦٤ = بداية + ١
    حط جمع: ص٦٤ = ٠
    لكل ي في ٠..٤ {
        زوّد(&ع، ٢)
        غيّر(&هارب)
        جمع += ع.قيمة
    }
    اطبع("{ع.قيمة} {هارب} {جمع}")
    رجّع جمع + هارب
}

دالة ابدأ() {
    خلي ن = شغل(١٠)
    اطبع("{ن}")
}
"""
LAST = "50 891 140\n1031\n"

ROWS = {
    "mac": ["--هدف", "ماك-arm64", "-O1"],
    "mac-old": ["--هدف", "ماك-arm64", "-O1", "--منخفض_من", "0", "--منخفض_لـ", "0"],
    "linux-arm64": ["--هدف", "لينكس-arm64", "-O1"],
    "linux-x64": ["--هدف", "لينكس-x64", "-O1"],
    "pe-x64": ["--هدف", "x64", "-O1"],
}


@unittest.skipUnless(sys.platform == "darwin", "ماك بس")
class DwarfO1(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    units: "dict[str, dict]" = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls.dump = tool("llvm-dwarfdump")
        if not cls.dump:
            raise unittest.SkipTest("مفيش llvm-dwarfdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-o1-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "o.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        cls.units = {}
        for row, flags in ROWS.items():
            os.makedirs(os.path.join(d, row))
            done = subprocess.run([cls.native, "ابني", "o.عين", "--مكتبة", LIBRARY, *flags, "--من_غير_مخزن",
                                   "--معلومات_تصحيح", "--ناتج", os.path.join(row, "o")],
                                  capture_output=True, timeout=600, cwd=d)
            if done.returncode != 0:
                raise AssertionError(row + ": " + done.stderr.decode("utf-8", "replace")[-3000:])
            text = subprocess.run([cls.dump, "--debug-info", os.path.join(d, row, "o")], capture_output=True,
                                  timeout=120).stdout.decode("utf-8", "replace")
            cls.units[row] = parse_dies(text)[0]

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, *names: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, *names)

    def locals_of(self, row: str, function: str) -> "dict[str, list[str]]":
        """اسم المتغير → أماكنه (فاضي = من غير مكان) لكل DIE بالاسم ده تحت الدالة."""
        die = [d for d in self.units[row]["children"] if d["attrs"].get("DW_AT_name") == '"o.%s"' % function][0]
        out: "dict[str, list[str]]" = {}
        for child in die["children"]:
            out.setdefault(child["attrs"]["DW_AT_name"].strip('"'), []).append(child["attrs"].get("DW_AT_location", ""))
        return out

    def test_every_row_verifies(self) -> None:
        for row in ROWS:
            done = subprocess.run([self.dump, "--verify", self.path(row, "o")], capture_output=True, timeout=120)
            self.assertIn("No errors.", done.stdout.decode("utf-8", "replace"), row)

    def test_only_the_slot_residents_have_a_location(self) -> None:
        for row, register in (("mac", r"DW_OP_breg29 W29-\d+"), ("linux-arm64", r"DW_OP_breg29 W29-\d+"),
                              ("linux-x64", r"DW_OP_breg7 RSP\+\d+"), ("pe-x64", r"DW_OP_breg7 RSP\+\d+")):
            with self.subTest(row=row):
                found = self.locals_of(row, "شغل")
                self.assertRegex(found["ع"][0], "^%s$" % register)
                self.assertRegex(found["هارب"][0], "^%s$" % register)
                # اللي قيمته في رجيستر: موجود باسمه ونوعه، ومن غير مكان.
                for name in ("بداية", "جمع", "ي"):
                    self.assertEqual(found[name], [""], name)
                self.assertEqual(self.locals_of(row, "غير"), {"م": [""]})

    def test_a_function_on_the_old_path_keeps_every_location(self) -> None:
        found = self.locals_of("mac-old", "شغل")
        for name in ("بداية", "ع", "هارب", "جمع", "ي"):
            self.assertRegex(found[name][0], r"^DW_OP_breg29 W29-\d+$", name)

    def test_x64_slot_is_the_address_the_code_passes(self) -> None:
        objdump = tool("llvm-objdump")
        if not objdump:
            self.skipTest("مفيش llvm-objdump")
        found = self.locals_of("linux-x64", "شغل")
        code = subprocess.run([objdump, "-d", "--no-show-raw-insn", self.path("linux-x64", "o")], capture_output=True,
                              timeout=60).stdout.decode("utf-8", "replace")
        body = code.split("<o.شغل>:\n", 1)[1].split("\n\n", 1)[0]
        for name in ("ع", "هارب"):
            offset = int(re.search(r"RSP\+(\d+)", found[name][0]).group(1))
            self.assertIn("leaq\t0x%x(%%rsp), " % offset, body, name)
        # الخانتين مش فوق بعض: «ع» ١٦ بايت.
        a = int(re.search(r"RSP\+(\d+)", found["ع"][0]).group(1))
        b = int(re.search(r"RSP\+(\d+)", found["هارب"][0]).group(1))
        self.assertTrue(b >= a + 16 or a >= b + 8, (a, b))

    def test_the_images_still_run(self) -> None:
        for row in ("mac", "mac-old"):
            done = subprocess.run([self.path(row, "o")], capture_output=True, timeout=60)
            self.assertTrue(done.stdout.decode("utf-8").endswith(LAST), row)

    def lldb(self, row: str) -> str:
        lldb = shutil.which("lldb")
        if not lldb:
            self.skipTest("مفيش lldb")
        argv = [lldb, "--batch", "-o", "breakpoint set -n o.غير", "-o", "run", "-o", "up", "-o", "frame variable",
                "-o", "continue", "-o", "up", "-o", "frame variable", "-o", "kill", "o"]
        done = subprocess.run(argv, capture_output=True, timeout=180, cwd=self.path(row))
        return done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")

    @unittest.skipUnless(developer_mode(), "Developer Mode مقفول: lldb بيستنّى إذن الواجهة (sudo DevToolsSecurity -enable)")
    def test_lldb_reads_the_slot_residents_and_calls_the_rest_optimized_out(self) -> None:
        g = self.lldb("mac")
        first, _, second = g.partition("(lldb) continue")
        # أول وقفة في «غيّر»: «زوّد» خلّصت لفّة (١٠ + ٢×٥)، و«هارب» لسه ما اتضربش.
        self.assertIn("(o.عداد) ع = (قيمة = 20, خطوة = 5)", first, g[-3000:])
        self.assertIn("(long) هارب = 11\n", first, g[-3000:])
        # تاني وقفة: لفّة كمان، و«هارب» اتضرب في ٣ مرة.
        self.assertIn("(o.عداد) ع = (قيمة = 30, خطوة = 5)", second, g[-3000:])
        self.assertIn("(long) هارب = 33\n", second, g[-3000:])
        for name in ("بداية", "جمع", "ي"):
            self.assertRegex(first, r"\(long\) %s = <no location, value may have been optimized out>" % name)

    @unittest.skipUnless(developer_mode(), "Developer Mode مقفول: lldb بيستنّى إذن الواجهة (sudo DevToolsSecurity -enable)")
    def test_lldb_reads_every_local_of_a_function_on_the_old_path(self) -> None:
        g = self.lldb("mac-old")
        first, _, second = g.partition("(lldb) continue")
        for line in ("(long) بداية = 10\n", "(o.عداد) ع = (قيمة = 20, خطوة = 5)", "(long) هارب = 11\n",
                     "(long) جمع = 0\n", "(long) ي = 0\n"):
            self.assertIn(line, first, g[-3000:])
        for line in ("(o.عداد) ع = (قيمة = 30, خطوة = 5)", "(long) هارب = 33\n", "(long) جمع = 20\n",
                     "(long) ي = 1\n"):
            self.assertIn(line, second, g[-3000:])


if __name__ == "__main__":
    unittest.main()
