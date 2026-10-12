"""ق-٢ وق-٧ وق-٣: ``--صيغة عويس`` — صورة برنامج بصيغة نظام عويس.

الصيغة بتاعة عويس (``صيغة/صورة.عين`` في مستودعه): ترويسة ٤٨ بايت (السحر، والنسخة، والدخول، وعدد
الأقسام، وعنوان الرموز، وعنوان السطور — الخانة الأخيرة كانت «محجوز»)، ولكل قسم ٣٢ بايت (مكانه في
الملف، وعنوانه، وحجمه، وصلاحياته). الحَكَم ده **قارئ مستقل** مكتوب من الوصف ده، مش من الكاتب:

* الترويسة والأقسام: السحر والنسخة، وكل قسم جوه الملف ومتحاذي على ٨، ومفيش قسم بيتكتب
  ويتنفّذ (ق-٧)، والدخول جوه قسم بيتنفّذ.
* الصورة **هي الصورة الخام بالظبط**: كل قسم برنامج بايتاته زي ``--خام`` في نفس العنوان،
  والدخول هو اللي كعب القفز في الخام بينط له — يعني الصيغة لفّة حوالين نفس الربط، مش ربط تاني.
* الرموز (ق-٢): مترتّبة بالعنوان، وكل واحد في قسم كود، وأسامي الدوال اللي في البرنامج موجودة.
* السطور (ق-٣): مترتّبة، وصفوف الدالة ``اكتب`` بتبدأ عند سطر تعريفها، والكتابة في الكود
  (``خرّب``) عند سطرها بالظبط — ده اللي مصحّح عويس هيقوله لما البرنامج يقع.

ق-٤٥: الصورة اللي مفيهاش ``_start`` مصدَّرة مدخلها كعب المترجم بيطلّعه — نداء لـ«ابدأ» ووراه فخ، من غير
تجميع في البرنامج. البايتات بتتفك هنا بالإيد من دليل Arm ودليل Intel، وهدف النداء لازم يبقى عنوان «ابدأ» في
جدول الرموز (:class:`OwaisEntryStub`).

و«و^ت» ما ينفعش تتكسر من المصدر (القسم المسمّى باسمه، والمتغيّر بيروح ``.data``)، فالرفض اتشاف
بتوسيع الشرط مرة (``مترجم/صيغة_عويس.عين``).
"""

from __future__ import annotations

import os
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

from test_stage1_asm import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BASE = 0x8000_0000
MAGIC_IMG = 0x0031_5F53_4941_574F   # "OWAIS_1\0"
MAGIC_SYM = 0x0031_4D55_4F52_574F   # "OWROUM1\0"
MAGIC_LIN = 0x0031_5254_5341_574F   # "OWASTR1\0"
R, W, X = 1, 2, 4

PROGRAM = """ثابت نداء_اكتب: ط٦٤ = ١

@قسم(".udata")
حط علامة: ط٦٤ = ٧

دالة اكتب(الحرف: ط٦٤): ط٦٤ {
    حط الرد: ط٦٤ = ٠
    على مسؤوليتي {
        @تجميع("mov x0, {١} ; mov x1, {٢} ; svc #0 ; mov {٠}, x0"، مخرجات: [الرد]، مدخلات: [نداء_اكتب، الحرف]،
            يبوظ: ["x0"، "x1"])
    }
    رجّع الرد
}

دالة خرّب() {
    على مسؤوليتي {
        خلي مكان = اكتب زي مقاس
        *(مكان زي *ط٣٢) = ٠
    }
}

@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة بداية() {
    @تجميع("b شغّال")
}

دالة شغّال() {
    _ = اكتب(علامة)
    خرّب()
}
"""


def read(data: bytes) -> dict:
    magic, ver, entry, n, syms, lines = struct.unpack_from("<6Q", data, 0)
    header = 56 if ver == 2 else 48          # النسخة ٢ (ق-٣٥): خانة جدول التموضع بعد السطور
    secs = [struct.unpack_from("<4Q", data, header + 32 * i) for i in range(n)]

    def at(va: int) -> int:
        for off, sva, size, _ in secs:
            if sva <= va < sva + size:
                return off + va - sva
        raise KeyError(hex(va))

    o = at(syms)
    m, count = struct.unpack_from("<2Q", data, o)
    sym = [(struct.unpack_from("<Q", data, o + 16 + 32 * i)[0],
            data[o + 24 + 32 * i: o + 48 + 32 * i].rstrip(b"\0").decode("utf-8")) for i in range(count)]
    o2 = at(lines)
    m2, rows, files = struct.unpack_from("<3Q", data, o2)
    rs = [struct.unpack_from("<QII", data, o2 + 24 + 16 * i) for i in range(rows)]
    p = o2 + 24 + 16 * rows
    names = []
    for _ in range(files):
        ln = struct.unpack_from("<Q", data, p)[0]
        names.append(data[p + 8: p + 8 + ln].decode("utf-8"))
        p += 8 + (ln + 7) // 8 * 8
    return {"magic": magic, "version": ver, "entry": entry, "sections": secs, "sym_magic": m,
            "symbols": sym, "line_magic": m2, "rows": rs, "files": names}


class OwaisFormat(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe
        cls._src = os.path.join(cls._tmp.name, "برنامج.عين")
        with open(cls._src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        cls._img = cls.build("--صيغة", "عويس", out="برنامج.صورة")
        cls._raw = cls.build("--خام", out="برنامج.خام")
        cls._info = read(cls._img)

    @classmethod
    def build(cls, *flags: str, out: str) -> bytes:
        assert cls._tmp and cls._exe
        path = os.path.join(cls._tmp.name, out)
        done = subprocess.run([cls._exe, "ابني", cls._src, "--مكتبة", LIBRARY, *flags,
                               "--أساس_الصورة", hex(BASE), "--ناتج", path], capture_output=True, timeout=300)
        if done.returncode != 0:
            raise AssertionError(done.stderr.decode("utf-8", "replace"))
        with open(path, "rb") as handle:
            return handle.read()

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_header_and_sections(self) -> None:
        info = self._info
        self.assertEqual((info["magic"], info["version"]), (MAGIC_IMG, 1))
        for off, va, size, perm in info["sections"]:
            self.assertLessEqual(off + size, len(self._img))
            self.assertEqual(off % 8, 0)
            self.assertFalse(perm & W and perm & X, "قسم بيتكتب ويتنفّذ (ق-٧)")
            self.assertTrue(perm & R)
        perms = [p for _, _, _, p in info["sections"]]
        self.assertIn(R | X, perms)
        self.assertIn(R | W, perms, "الـ.udata بتاعة البرنامج")
        self.assertTrue(any(va <= info["entry"] < va + size and perm & X
                            for _, va, size, perm in info["sections"]), "الدخول مش في كود")

    def test_program_sections_are_the_raw_image(self) -> None:
        program = self._info["sections"][:-2]      # آخر اتنين: الرموز والسطور
        for off, va, size, _ in program:
            self.assertEqual(self._img[off:off + size], self._raw[va - BASE: va - BASE + size], hex(va))
        word = struct.unpack_from("<I", self._raw, 0)[0]
        imm = word & 0x3FFFFFF
        if imm & (1 << 25):
            imm -= 1 << 26
        self.assertEqual(BASE + imm * 4, self._info["entry"], "الدخول مش هو هدف كعب الخام")

    def test_symbols(self) -> None:
        info = self._info
        self.assertEqual(info["sym_magic"], MAGIC_SYM)
        addrs = [a for a, _ in info["symbols"]]
        self.assertEqual(addrs, sorted(addrs))
        names = {n for _, n in info["symbols"]}
        for want in ("اكتب", "خرب", "شغال", "بداية"):        # الأسامي بعد التسوية (الشدّة بتتشال)
            self.assertIn(want, names)
        for a in addrs:
            self.assertTrue(any(va <= a < va + size and perm & X for _, va, size, perm in info["sections"]))

    def test_lines_point_at_the_source(self) -> None:
        info = self._info
        self.assertEqual(info["line_magic"], MAGIC_LIN)
        rows = info["rows"]
        self.assertEqual([r[0] for r in rows], sorted(r[0] for r in rows))
        self.assertTrue(info["files"] and info["files"][0].endswith("برنامج.عين"))
        lines = PROGRAM.split("\n")
        sym = dict((n, a) for a, n in info["symbols"])
        after = sorted(a for a, _ in info["symbols"])

        def rows_of(name: str) -> list[int]:
            a = sym[name]
            end = min([x for x in after if x > a] + [a + 0x1000])
            return [r[1] for r in rows if a <= r[0] < end and r[2] == 0]

        decl = next(i + 1 for i, l in enumerate(lines) if l.startswith("دالة اكتب("))
        self.assertEqual(rows_of("اكتب")[0], decl)
        store = next(i + 1 for i, l in enumerate(lines) if "*(مكان زي *ط٣٢) = ٠" in l)
        self.assertIn(store, rows_of("خرب"), "سطر الكتابة في الكود مش في جدول السطور")

    def test_unknown_format_is_refused(self) -> None:
        assert self._tmp and self._exe
        done = subprocess.run([self._exe, "ابني", self._src, "--مكتبة", LIBRARY, "--صيغة", "elf",
                               "--أساس_الصورة", hex(BASE)], capture_output=True, timeout=300)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("«--صيغة» بتاخد «عويس» أو «uefi»", done.stderr.decode("utf-8", "replace"))


#: ق-٤٥: برنامج من غير ``_start`` ومن غير تجميع — «ابدأ» وبس.
NO_ASM = """حط عداد: ط٦٤ = ٠

دالة زوّد(س: ط٦٤): ط٦٤ {
    عداد = عداد + س
    رجّع عداد
}

دالة ابدأ() {
    طول ما صح { _ = زوّد(١) }
}
"""

#: نفس البرنامج ومعاه ``_start`` بإيده: المصدَّرة هي المدخل، و«ابدأ» دالة زي أي دالة.
BOTH = NO_ASM + """
@تصدير @اسم("_start")
دالة بداية() {
    طول ما صح {}
}
"""

NEITHER = '@تصدير @اسم("حاجة")\nدالة شغّال(): ط٦٤ = ٧\n'


class OwaisEntryStub(unittest.TestCase):
    """ق-٤٥ (عويس): مدخل ``--صيغة عويس`` من غير تجميع في التطبيق."""

    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-entry-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_build(self, text: str, *flags: str) -> "tuple[int, bytes, str]":
        assert self._tmp and self._exe
        src = os.path.join(self._tmp.name, "تطبيق.عين")
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        out = os.path.join(self._tmp.name, "تطبيق.صورة")
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, *flags, "--أساس_الصورة", hex(BASE),
                               "--ناتج", out], capture_output=True, timeout=300)
        data = b""
        if done.returncode == 0:
            with open(out, "rb") as handle:
                data = handle.read()
        return done.returncode, data, done.stderr.decode("utf-8", "replace")

    def image(self, text: str, *flags: str) -> "tuple[bytes, dict, dict]":
        rc, data, err = self.run_build(text, *flags)
        self.assertEqual(rc, 0, err)
        info = read(data)
        return data, info, dict((n, a) for a, n in info["symbols"])

    def code_at(self, data: bytes, info: dict, va: int, size: int) -> bytes:
        for off, sva, ssize, perm in info["sections"]:
            if sva <= va and va + size <= sva + ssize:
                self.assertTrue(perm & X, "المدخل مش في قسم بيتنفّذ")
                return data[off + va - sva: off + va - sva + size]
        self.fail("%#x مش جوّه قسم" % va)

    def test_arm64_entry_calls_the_start_function(self) -> None:
        for flags in ((), ("-O1",), ("--جدول_التموضع",)):
            with self.subTest(flags=flags):
                data, info, sym = self.image(NO_ASM, "--صيغة", "عويس", *flags)
                entry = info["entry"]
                self.assertEqual(sym.get("_start"), entry, "الكعب لازم يتسمّى في جدول الرموز")
                bl, brk = struct.unpack("<2I", self.code_at(data, info, entry, 8))
                # C6.2.33 BL: ‎100101 imm26؛ الهدف = عنوان التعليمة + imm26 × ٤ (بإشارة).
                self.assertEqual(bl >> 26, 0b100101, hex(bl))
                imm = bl & 0x3FF_FFFF
                if imm & (1 << 25):
                    imm -= 1 << 26
                self.assertEqual(entry + imm * 4, sym["ابدا"])
                # C6.2.40 BRK #0.
                self.assertEqual(brk, 0xD420_0000)

    def test_x64_entry_calls_the_start_function(self) -> None:
        for flags in ((), ("-O1",), ("--جدول_التموضع",)):
            with self.subTest(flags=flags):
                data, info, sym = self.image(NO_ASM, "--هدف", "x64", "--صيغة", "عويس", *flags)
                entry = info["entry"]
                self.assertEqual(sym.get("_start"), entry)
                code = self.code_at(data, info, entry, 10)
                # النواة بتدخل بـrsp متحاذي على ١٦ ومن غير عنوان رجوع: ‎sub rsp, 0x20‎ (REX.W 83 /5 ib) منطقة الظل،
                # و‎call rel32‎ (E8) بيخلّي rsp ≡ ٨ عند الدالة، و‎int3‎ (CC) لو رجعت.
                self.assertEqual(code[:4], bytes([0x48, 0x83, 0xEC, 0x20]), code.hex())
                self.assertEqual(code[4], 0xE8, code.hex())
                rel = struct.unpack_from("<i", code, 5)[0]
                self.assertEqual(entry + 9 + rel, sym["ابدا"])
                self.assertEqual(code[9], 0xCC, code.hex())

    def test_an_exported_start_still_wins(self) -> None:
        for target in ((), ("--هدف", "x64")):
            with self.subTest(target=target):
                _, info, sym = self.image(BOTH, *target, "--صيغة", "عويس")
                self.assertEqual(info["entry"], sym["بداية"])
                self.assertNotIn("_start", sym)
                self.assertIn("ابدا", sym)

    def test_no_entry_at_all_is_refused_by_name(self) -> None:
        for target in ((), ("--هدف", "x64")):
            with self.subTest(target=target):
                rc, _, err = self.run_build(NEITHER, *target, "--صيغة", "عويس")
                self.assertEqual(rc, 1, err)
                self.assertIn("خطأ: «--صيغة عويس» من غير دالة «ابدأ» ولا «@تصدير @اسم(\"_start\")»", err)

    def test_other_freestanding_images_still_want_start(self) -> None:
        # الكعب لصورة عويس بس: هناك عقد الدخول معروف. الخام والنواة لسه بيسمّوا بدايتهم بإيدهم.
        for flags in (("--خام",), ("--من_غير_نظام",), ("--هدف", "x64", "--خام")):
            with self.subTest(flags=flags):
                rc, _, err = self.run_build(NO_ASM, *flags)
                self.assertEqual(rc, 1, err)
                self.assertIn("خطأ: «--بدون_نظام» من غير «@تصدير @اسم(\"_start\")»", err)


if __name__ == "__main__":
    unittest.main()
