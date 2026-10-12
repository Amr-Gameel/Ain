"""Aggregate types in DWARF: structs, arrays, slices, enums, tagged unions, optionals and results.

``--معلومات_تصحيح`` used to describe base types and pointers only, so a variable of any other type was simply
missing from the debugger.  ``مترجم/دوارف_أنواع.عين`` now describes every type straight from the type table the
code generator lays memory out with, and ``مترجم/دوارف.عين`` writes it.  The judges are readers we did not write:

1. **llvm-dwarfdump --verify** finds no error in any row that carries variables: Mach-O, ELF (arm64 and x64),
   PE (arm64 and x64) and the Owais side file.
2. **Every row describes the program's types identically** (same members, offsets and sizes), read back through
   ``llvm-dwarfdump --debug-info``.
3. **The offsets are the program's own**: the image prints ``@حجم``/``@إزاحة`` for its struct, and those are the
   ``DW_AT_byte_size``/``DW_AT_data_member_location`` in the DIE.
4. **lldb, stopped at a breakpoint in a native macOS image, reads the fields**: a struct parameter and its nested
   struct, string, array and null pointer; a slice's length and its elements through the pointer; an enum by name;
   a tagged union by its tag and payload; ``ت؟`` and ``ت والا غ`` by tag and value; a tuple; a pointer to a struct.
   Only when Developer Mode is on (otherwise lldb waits for an authorization prompt).
5. **Unsigned integers are ``DW_ATE_unsigned``** -- they were ``DW_ATE_unsigned_char``, so lldb showed ``ط٨`` as a
   character and could not show a ``مقاس`` at all.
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
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
LLVM = "/opt/homebrew/opt/llvm/bin"

PROGRAM = """\
نوع نقطة {
    س: ص٣٢
    ص: ص٣٢
}

نوع سجل {
    رقم: ط٨
    مكان: نقطة
    وزن: ع٦٤
    اسم: نص
    أعداد: [٣]ص١٦
    بعده: *سجل؟
}

نوع لون {
    يا أحمر
    يا أخضر
    يا أزرق
}

نوع شكل {
    يا دايرة(ص٦٤)
    يا مستطيل(عرض: ص٣٢، طول: ص٣٢)
    يا نقطة_بس
}

اتحاد بتات {
    ك: ط٣٢
    ب: [٤]بايت
}

دالة قسمة(أ: ص٦٤، ب: ص٦٤): ص٦٤ والا نص {
    لو ب == ٠ { رجّع مشكلة("صفر") }
    رجّع تمام(أ / ب)
}

دالة شوف_ده(ن: نقطة، ر: سجل، ش: []ثابت ص٦٤): ص٦٤ {
    خلي مجموع = (ن.س زي ص٦٤) + (ر.رقم زي ص٦٤) + ش[٠]
    رجّع مجموع
}

دالة ابدأ() {
    خلي ن = نقطة { س: ٣، ص: -٤ }
    حط ر = سجل { رقم: ٧، مكان: ن، وزن: ٢٫٥، اسم: "عين"، أعداد: [١٠، ٢٠، ٣٠]، بعده: مفيش }
    خلي مصفوفة: [٤]ص٦٤ = [١١، ٢٢، ٣٣، ٤٤]
    خلي ش = مصفوفة[١..٣]
    خلي ل = لون.أخضر
    خلي د = شكل.دايرة(٩)
    خلي م = شكل.مستطيل(٥، ٦)
    خلي ب = بتات { ك: 0x01020304 }
    خلي ممكن: ص٣٢؟ = ٤٢
    خلي فاضي_: ص٣٢؟ = مفيش
    خلي مؤ: *سجل؟ = &ر
    خلي نت = قسمة(٨٤، ٢)
    خلي غل = قسمة(١، ٠)
    خلي زوج_ = (١٢ زي ص٣٢، صح)
    خلي مج = شوف_ده(ن، ر، ش)
    اطبع("{مج} {ل == لون.أخضر} {ممكن == مفيش} {فاضي_ == مفيش} {مؤ == مفيش} {زوج_.٠}")
    شوف د {
        دايرة(ق) يبقى اطبع("{ق}")
        مستطيل(عرض، طول) يبقى اطبع("{عرض} {طول}")
        نقطة_بس يبقى اطبع("")
    }
    شوف م {
        دايرة(ق) يبقى اطبع("{ق}")
        مستطيل(عرض، طول) يبقى اطبع("{عرض} {طول}")
        نقطة_بس يبقى اطبع("")
    }
    لو فيه ق = نت { اطبع("{ق}") }
    _ = غل
    _ = ب
    اطبع("{@حجم(سجل)} {@إزاحة(سجل، رقم)} {@إزاحة(سجل، مكان)} {@إزاحة(سجل، وزن)} {@إزاحة(سجل، اسم)} {@إزاحة(سجل، أعداد)} {@إزاحة(سجل، بعده)}")
    اطبع("{@حجم(نقطة)} {@حجم(شكل)} {@حجم(لون)} {@حجم(بتات)} {@حجم(ص٣٢؟)} {@حجم(نتيجة[ص٦٤، نص])} {@حجم([]ثابت ص٦٤)}")
}
"""

OUTPUT = "32 صح غلط صح غلط 12\n9\n5 6\n42\n"

# الصف → رايات الهدف. صورة عويس معلوماتها في ملف جنبها.
ROWS = {
    "mac": ["--هدف", "ماك-arm64"],
    "linux-arm64": ["--هدف", "لينكس-arm64"],
    "linux-x64": ["--هدف", "لينكس-x64"],
    "pe-arm64": ["--هدف", "arm64"],
    "pe-x64": ["--هدف", "x64"],
    "owais": ["--هدف", "عويس-arm64"],
}


def tool(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    path = os.path.join(LLVM, name)
    return path if os.path.isfile(path) else None


def unescape(text: str) -> str:
    """``llvm-dwarfdump`` بيكتب بايتات UTF-8 بالثماني (``\\331\\205``): رجّعها حروف."""
    return re.sub(r"(?:\\[0-7]{3})+", lambda m: bytes(int(o, 8) for o in m.group(0).split("\\")[1:]).decode("utf-8"),
                  text)


def parse_dies(dump: str) -> list[dict]:
    """شجرة DIE من خرج ``llvm-dwarfdump --debug-info``: كل DIE قاموس فيه الوسم والخصائص والأبناء."""
    roots: list[dict] = []
    stack: list[tuple[int, dict]] = []
    current: "dict | None" = None
    for line in unescape(dump).splitlines():
        head = re.match(r"0x[0-9a-f]+:(\s+)(DW_TAG_\w+|NULL)", line)
        if head:
            depth = len(head.group(1))
            if head.group(2) == "NULL":
                current = None
                continue
            current = {"tag": head.group(2), "attrs": {}, "children": []}
            while stack and stack[-1][0] >= depth:
                stack.pop()
            (stack[-1][1]["children"] if stack else roots).append(current)
            stack.append((depth, current))
            continue
        attr = re.match(r"\s+(DW_AT_\w+)\s+\((.*)\)\s*$", line)
        if attr and current is not None:
            current["attrs"][attr.group(1)] = attr.group(2)
    return roots


def type_ref(value: str) -> str:
    """``0x0000034c "ط٣٢"`` → ``ط٣٢``: العنوان بيفرق من صف لصف، والاسم لأ."""
    return re.sub(r"^0x[0-9a-f]+\s*", "", value).strip('"')


def shape(die: dict) -> tuple:
    """الـDIE من غير أي عنوان: الوسم والاسم والحجم، وكل ابن باسمه ونوعه ومكانه وقيمته."""
    a = die["attrs"]
    return (die["tag"], a.get("DW_AT_name", "").strip('"'), a.get("DW_AT_byte_size", ""),
            type_ref(a.get("DW_AT_type", "")), a.get("DW_AT_data_member_location", ""), a.get("DW_AT_const_value", ""),
            a.get("DW_AT_count", ""), a.get("DW_AT_encoding", ""), tuple(shape(c) for c in die["children"]))


def named_types(dump: str) -> dict[str, tuple]:
    """أنواع الوحدة اللي ليها اسم: الاسم → شكلها."""
    unit = parse_dies(dump)[0]
    out = {}
    for die in unit["children"]:
        name = die["attrs"].get("DW_AT_name", "").strip('"')
        if die["tag"] != "DW_TAG_subprogram" and name:
            out[name] = shape(die)
    return out


@unittest.skipUnless(sys.platform == "darwin", "ماك بس")
class DwarfTypes(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    dumps: dict[str, str] = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls.lldb = shutil.which("lldb")
        cls.dump = tool("llvm-dwarfdump")
        if not cls.dump:
            raise unittest.SkipTest("مفيش llvm-dwarfdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-types-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "t.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        cls.files = {}
        cls.dumps = {}
        for row, target in ROWS.items():
            os.makedirs(os.path.join(d, row))
            done = subprocess.run([cls.native, "ابني", "t.عين", "--مكتبة", LIBRARY, *target, "--من_غير_مخزن",
                                   "--معلومات_تصحيح", "--ناتج", os.path.join(row, "t")],
                                  capture_output=True, timeout=600, cwd=d)
            if done.returncode != 0:
                raise AssertionError(row + ": " + done.stderr.decode("utf-8", "replace")[-3000:])
            image = os.path.join(d, row, "t")
            cls.files[row] = image + ".dwarf" if row == "owais" else image
            cls.dumps[row] = subprocess.run([cls.dump, "--debug-info", cls.files[row]], capture_output=True,
                                            timeout=120).stdout.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, *names: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, *names)

    def test_every_row_verifies(self) -> None:
        for row, image in self.files.items():
            done = subprocess.run([self.dump, "--verify", image], capture_output=True, timeout=120)
            self.assertIn("No errors.", done.stdout.decode("utf-8", "replace"), row)

    def test_every_row_describes_the_same_types(self) -> None:
        mac = named_types(self.dumps["mac"])
        for name in ("t.نقطة", "t.سجل", "t.لون", "t.شكل", "t.شكل.علامة", "t.شكل.دايرة", "t.شكل.مستطيل", "t.بتات",
                     "نص", "[]ثابت ص٦٤", "ص٣٢؟", "علامة؟", "نتيجة[ص٦٤،نص]", "علامة_النتيجة", "(ص٣٢،منطقي)"):
            self.assertIn(name, mac, sorted(mac))
        for row in ROWS:
            other = named_types(self.dumps[row])
            for name, described in mac.items():
                if name.startswith("t.") or name in other:
                    self.assertEqual(other.get(name), described, "%s: %s" % (row, name))

    def test_the_shapes_are_the_spec_ones(self) -> None:
        """٠٤ §٦ و§١٦ بالرقم: الأحجام والإزاحات والعلامات اللي المواصفة بتقولها."""
        types = named_types(self.dumps["mac"])

        def members(name: str) -> list[tuple[str, str, str]]:
            return [(c[1], c[3], c[4]) for c in types[name][8]]

        self.assertEqual(types["t.نقطة"][:3], ("DW_TAG_structure_type", "t.نقطة", "8"))
        self.assertEqual(members("t.نقطة"), [("س", "ص٣٢", "0"), ("ص", "ص٣٢", "4")])
        self.assertEqual(types["t.لون"][:4], ("DW_TAG_enumeration_type", "t.لون", "1", "ط٨"))
        self.assertEqual([(c[1], c[5]) for c in types["t.لون"][8]], [("أحمر", "0"), ("أخضر", "1"), ("أزرق", "2")])
        self.assertEqual(types["t.شكل"][:3], ("DW_TAG_structure_type", "t.شكل", "16"))
        self.assertEqual(members("t.شكل"), [("علامة", "t.شكل.علامة", "0"), ("دايرة", "t.شكل.دايرة", "8"),
                                             ("مستطيل", "t.شكل.مستطيل", "8")])
        self.assertEqual(members("t.شكل.مستطيل"), [("عرض", "ص٣٢", "0"), ("طول", "ص٣٢", "4")])
        self.assertEqual(types["t.بتات"][:3], ("DW_TAG_union_type", "t.بتات", "4"))
        self.assertEqual([(m[0], m[2]) for m in members("t.بتات")], [("ك", "0"), ("ب", "0")])
        self.assertEqual(types["نص"][2], "16")
        self.assertEqual(members("نص"), [("مؤشر", "ط٨ *", "0"), ("طول", "مقاس", "8")])
        self.assertEqual(members("[]ثابت ص٦٤"), [("مؤشر", "ص٦٤ *", "0"), ("طول", "مقاس", "8")])
        self.assertEqual(types["ص٣٢؟"][2], "8")
        self.assertEqual(members("ص٣٢؟"), [("علامة", "علامة؟", "0"), ("قيمة", "ص٣٢", "4")])
        self.assertEqual([(c[1], c[5]) for c in types["علامة؟"][8]], [("مفيش", "0"), ("فيه", "1")])
        self.assertEqual(types["نتيجة[ص٦٤،نص]"][2], "24")
        self.assertEqual(members("نتيجة[ص٦٤،نص]"), [("علامة", "علامة_النتيجة", "0"), ("تمام", "ص٦٤", "8"),
                                                     ("مشكلة", "نص", "8")])
        self.assertEqual([(c[1], c[5]) for c in types["علامة_النتيجة"][8]], [("تمام", "0"), ("مشكلة", "1")])
        # المصفوفة من غير اسم: نوع عنصرها وعددها.
        numbers = [m for m in types["t.سجل"][8] if m[1] == "أعداد"][0]
        self.assertRegex(numbers[3], r"^ص١٦\[")
        self.assertTrue("DW_AT_count\t(3)" in self.dumps["mac"])
        # `*سجل؟` بالخانة الفاضية: هو المؤشر نفسه، مش هيكل بعلامة.
        self.assertIn(("بعده", "t.سجل *", "48"), members("t.سجل"))

    def test_the_offsets_are_the_ones_the_program_prints(self) -> None:
        done = subprocess.run([self.path("mac", "t")], capture_output=True, timeout=60)
        text = done.stdout.decode("utf-8")
        self.assertTrue(text.startswith(OUTPUT), text)
        first, second = [[int(n) for n in line.split()] for line in text[len(OUTPUT):].splitlines()]
        types = named_types(self.dumps["mac"])
        record = types["t.سجل"]
        self.assertEqual(int(record[2]), first[0])
        self.assertEqual([(c[1], int(c[4])) for c in record[8]],
                         list(zip(("رقم", "مكان", "وزن", "اسم", "أعداد", "بعده"), first[1:])))
        sizes = [int(types[name][2]) for name in ("t.نقطة", "t.شكل", "t.لون", "t.بتات", "ص٣٢؟", "نتيجة[ص٦٤،نص]",
                                                   "[]ثابت ص٦٤")]
        self.assertEqual(sizes, second)

    def test_unsigned_integers_are_not_characters(self) -> None:
        for row in ROWS:
            types = named_types(self.dumps[row])
            self.assertEqual(types["مقاس"][7], "DW_ATE_unsigned", row)
            self.assertEqual(types["ط٨"][7], "DW_ATE_unsigned", row)
            self.assertEqual(types["ص٣٢"][7], "DW_ATE_signed", row)

    def test_x64_aggregates_sit_where_the_code_keeps_them(self) -> None:
        """x64 مابيشتغلش هنا، فالحَكَم تركيبي (زي ط-٢٣): مكان المعامل في DWARF (`DW_OP_breg7`، من `rsp`) هو الخانة
        اللي مقدمة الدالة بتحط فيها رجيسترات الاصطلاح — `ن` (٨ بايت) من `rdi`، والشريحة `ش` كلمتين من `rsi` و`rdx`
        (System V)، والهيكل الكبير `ر` بيتنسخ من مكدس المنادي لخانته."""
        objdump = tool("llvm-objdump")
        if not objdump:
            self.skipTest("مفيش llvm-objdump")
        unit = parse_dies(self.dumps["linux-x64"])[0]
        function = [d for d in unit["children"] if d["attrs"].get("DW_AT_name") == '"t.شوف_ده"'][0]
        where = {}
        for child in function["children"]:
            found = re.match(r"DW_OP_breg7 RSP\+(\d+)$", child["attrs"].get("DW_AT_location", ""))
            self.assertTrue(found, child)
            where[child["attrs"]["DW_AT_name"].strip('"')] = int(found.group(1))
        code = subprocess.run([objdump, "-d", "--no-show-raw-insn", self.path("linux-x64", "t")], capture_output=True,
                              timeout=60).stdout.decode("utf-8", "replace")
        body = code.split("<t.شوف_ده>:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn("movq\t%%rdi, 0x%x(%%rsp)" % where["ن"], body)
        self.assertIn("movq\t%%rsi, 0x%x(%%rsp)" % where["ش"], body)
        self.assertIn("movq\t%%rdx, 0x%x(%%rsp)" % (where["ش"] + 8), body)
        self.assertIn("leaq\t0x%x(%%rsp), %%r11" % where["ر"], body)

    @unittest.skipUnless(developer_mode(), "Developer Mode مقفول: lldb بيستنّى إذن الواجهة (sudo DevToolsSecurity -enable)")
    def test_lldb_reads_the_fields_at_a_breakpoint(self) -> None:
        if not self.lldb:
            self.skipTest("مفيش lldb")
        # الأسامي العربية ما بتعدّيش من محلل `frame variable`، فالقراية بالاسم من واجهة بايثون بتاعة lldb.
        probe = ("script v = lldb.frame.FindVariable; s = v('ش'); p = s.GetChildMemberWithName('مؤشر'); "
                 "print('SLICE', s.GetChildMemberWithName('طول').GetValueAsUnsigned(), "
                 "p.Dereference().GetValueAsSigned(), "
                 "p.GetProcess().ReadUnsignedFromMemory(p.GetValueAsUnsigned() + 8, 8, lldb.SBError())); "
                 "q = v('مؤ').Dereference(); "
                 "print('DEREF', q.GetChildMemberWithName('وزن').GetValue(), "
                 "q.GetChildMemberWithName('مكان').GetChildMemberWithName('ص').GetValueAsSigned(), "
                 "q.GetChildMemberWithName('رقم').GetValueAsUnsigned())")
        argv = [self.lldb, "--batch", "-o", "breakpoint set -n t.شوف_ده", "-o", "run", "-o", "frame variable",
                "-o", "up", "-o", "frame variable", "-o", probe, "-o", "kill", "t"]
        done = subprocess.run(argv, capture_output=True, timeout=180, cwd=self.path("mac"))
        g = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
        callee, _, caller = g.partition("(lldb) up")
        # المعاملات في الدالة المندوهة: هيكل بالقيمة (٨ بايت)، وهيكل كبير (٦٤)، وشريحة.
        self.assertIn("(t.نقطة) ن = (س = 3, ص = -4)", callee)
        self.assertRegex(callee, r"\(t\.سجل\) ر = \{\n  رقم = [^\n]*\n  مكان = \(س = 3, ص = -4\)\n  وزن = 2\.5\n"
                                 r'  اسم = \(مؤشر = "عين", طول = 6\)\n'
                                 r"  أعداد = \(\[0\] = 10, \[1\] = 20, \[2\] = 30\)\n  بعده = (NULL|0x0+)\n\}", callee)
        self.assertRegex(callee, r"\(\[\]ثابت ص٦٤\) ش = \{\n  مؤشر = 0x[0-9a-f]+\n  طول = 2\n\}", callee)
        # وفي اللي نادت: كل شكل بقيمته.
        self.assertIn("مصفوفة = ([0] = 11, [1] = 22, [2] = 33, [3] = 44)", caller)
        self.assertIn("(t.لون) ل = أخضر", caller)
        self.assertRegex(caller, r"\(t\.شكل\) د = \{\n  علامة = دايرة\n  دايرة = \(0 = 9\)\n", caller)
        self.assertRegex(caller, r"\(t\.شكل\) م = \{\n  علامة = مستطيل\n[^\n]*\n  مستطيل = \(عرض = 5, طول = 6\)\n\}",
                         caller)
        self.assertIn("(ص٣٢؟) ممكن = (علامة = فيه, قيمة = 42)", caller)
        self.assertIn("(ص٣٢؟) فاضي_ = (علامة = مفيش, قيمة = ", caller)
        self.assertRegex(caller, r"\(t\.سجل \*\) مؤ = 0x[0-9a-f]+\n", caller)
        self.assertRegex(caller, r"\(نتيجة\[ص٦٤،نص\]\) نت = \{\n  علامة = تمام\n  تمام = 42\n", caller)
        self.assertRegex(caller, r'\(نتيجة\[ص٦٤،نص\]\) غل = \{\n  علامة = مشكلة\n[^\n]*\n  مشكلة = \(مؤشر = "صفر", '
                                 r"طول = 6\)\n\}", caller)
        self.assertIn("((ص٣٢،منطقي)) زوج_ = (0 = 12, 1 = true)", caller)
        self.assertIn("(t.بتات) ب = (ك = 16909060, ب = ", caller)
        # الشريحة `مصفوفة[١..٣]`: طولها ٢، ومؤشرها على ٢٢ وبعده ٣٣. والمؤشر `&ر` بيوصّل لحقول `ر`.
        self.assertIn("SLICE 2 22 33", caller)
        self.assertIn("DEREF 2.5 -4 7", caller)


if __name__ == "__main__":
    unittest.main()
