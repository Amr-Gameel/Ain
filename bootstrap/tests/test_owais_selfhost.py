"""ق-٣٧ وق-٣٨ (عويس): الكومة على خريطة ٠٫٤، وتراكب عويس للمترجم نفسه.

* **ق-٣٨** — ``bootstrap/تراكب_عويس``: ``ابني مترجم/عين.عين --مكتبة bootstrap/مكتبة٠ --تراكب bootstrap/تراكب_عويس
  --هدف عويس-arm64`` بيطلّع المترجم نفسه صورة عويس. قبل التراكب ``مترجم/منصة.عين`` كان بيستورد من ``kernel32``
  والصورة الثابتة بترفضه؛ عويس كان شايل نسخة منه عنده (``أدوات/مترجم_عويس``).
* **ق-٣٧** — ``مكتبة/نظام/عويس.عين``: الكومة من ``0x1_0000_0000`` (خريطة ٠٫٤، ``Owais/واجهة/المواصفة.md`` §١٣.٦)
  مش من ``0xB000_0000``. الحَكَم بيفك تعليمات ``movz`` في الصورة: الثابت الجديد موجود والقديم مش موجود.
* نسخة التراكب من ``نظام/عويس.عين`` لازم تفضل هي نسخة المكتبة بلهجة ``مكتبة٠`` (``&مخصص``) و``قياس_تلقائي`` صح —
  اللي يغيّر واحدة وينسى التانية الاختبار ده بيمسكه.

التشغيل الحقيقي على عويس تحت QEMU بيتعمل بحَكَم عويس نفسه (``جرّب -- --مترجم`` في مستودعهم): المترجم المبني
بالتراكب ده بيبني برنامج جوّه عويس بنفس بايتات المضيف.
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

from test_programs import can_run  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
LIBRARY0 = os.path.join(BOOTSTRAP, "مكتبة٠")
OVERLAY = os.path.join(BOOTSTRAP, "تراكب_عويس")
LINUX_OVERLAY = os.path.join(BOOTSTRAP, "تراكب_لينكس")
SURFACE = os.path.join("مكتبة", "نظام", "عويس.عين")
MAGIC_IMG = 0x0031_5F53_4941_574F    # "OWAIS_1\0"
BUILD_TIMEOUT = 900.0

PROGRAM = """هات نظام

دالة ابدأ() {
    حط ق = قايمة[ط٦٤].جديد(&نظام.مخصص_عمومي)
    حط ي: ط٦٤ = ٠
    طول ما ي < ١٠٠٠ { ق.ضيف(ي) والا { رجّع } ؛ ي += ١ }
    اطبع("{ق.طول}")
}
"""


def movz_x(imm16: int, shift: int) -> set[int]:
    """كلمات ``movz xN, #imm16, lsl #shift`` لكل رجيستر."""
    return {0xD2800000 | ((shift // 16) << 21) | (imm16 << 5) | rd for rd in range(31)}


def movz_w(imm16: int, shift: int) -> set[int]:
    return {0x52800000 | ((shift // 16) << 21) | (imm16 << 5) | rd for rd in range(31)}


def words(data: bytes) -> set[int]:
    count = len(data) // 4
    return set(struct.unpack_from("<%dI" % count, data))


class OverlayInStep(unittest.TestCase):
    def read(self, *parts: str) -> str:
        with open(os.path.join(*parts), encoding="utf-8") as handle:
            return handle.read()

    def test_overlay_surface_is_the_library_surface(self) -> None:
        shipped = self.read(PROJECT, SURFACE)
        expected = shipped.replace("مخ: &أي مخصص)", "مخ: &مخصص)").replace(
            "عام ثابت قياس_تلقائي: منطقي = غلط", "عام ثابت قياس_تلقائي: منطقي = صح")
        self.assertNotEqual(expected, shipped)
        self.assertEqual(self.read(OVERLAY, SURFACE), expected)

    def test_the_rest_is_the_linux_overlay(self) -> None:
        """الوحدات اللي مش عارفة هي على أنهي نظام: نفس تراكب لينكس بعد سطور الترويسة."""
        for name in ("ذاكرة.عين", "نظام.عين", os.path.join("نظام", "ملفات.عين"), os.path.join("نظام", "علم_الخيوط.عين")):
            ours = self.read(OVERLAY, "مكتبة", name).partition("\n\n")[2]
            theirs = self.read(LINUX_OVERLAY, "مكتبة", name).partition("\n\n")[2]
            self.assertEqual(ours, theirs, name)
        ours = self.read(OVERLAY, "مكتبة", "نظام", "مضيف.عين").partition("\n\n")[2]
        theirs = self.read(LINUX_OVERLAY, "مكتبة", "نظام", "مضيف.عين").partition("\n\n")[2]
        self.assertEqual(ours, theirs.replace("@على(لينكس) هات نظام.لينكس", "@على(عويس) هات نظام.عويس"))


class OwaisSelfHost(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-self-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_compiler(self, *arguments: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *arguments], capture_output=True, timeout=BUILD_TIMEOUT)

    def test_the_compiler_builds_for_owais_with_the_overlay(self) -> None:
        assert self._tmp
        # ق-٣٨ على أرم٦٤، وق-٤٣ على س٦٤: نفس التراكب، والنداءات بجسمين (`@على`) في `نظام/عويس.عين`.
        for target in ("عويس-arm64", "عويس-x64"):
            with self.subTest(target=target):
                out = os.path.join(self._tmp.name, "عين-%s.صورة" % target[-5:].strip("-"))
                done = self.run_compiler(
                    "ابني", ENTRY, "--من_غير_مخزن", "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                    "--هدف", target, "--جدول_التموضع", "--ناتج", out)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:4000])
                with open(out, "rb") as handle:
                    data = handle.read()
                self.assertEqual(struct.unpack_from("<Q", data, 0)[0], MAGIC_IMG)
                self.assertGreater(len(data), 8_000_000)
                # سطر القياس اللي حَكَم عويس بيقراه بيتقال لوحده في المترجم (`قياس_تلقائي`).
                self.assertIn("عين على عويس: الكومة وصلت (كيبي) ".encode("utf-8"), data)
                # نداء النواة بتاع الآلة دي موجود، وبتاع التانية لأ: `svc #0` كلمة A64، و`66 90 0F 05` على س٦٤.
                stub = bytes([0x48, 0x89, 0xC8, 0x4C, 0x8B, 0x54, 0x24, 0x28, 0x66, 0x90, 0x0F, 0x05, 0xC3])
                self.assertEqual(stub in data, target.endswith("x64"))

    def test_without_the_overlay_the_platform_is_refused(self) -> None:
        assert self._tmp
        out = os.path.join(self._tmp.name, "من_غير_تراكب.صورة")
        done = self.run_compiler(
            "ابني", ENTRY, "--من_غير_مخزن", "--مكتبة", LIBRARY0, "--هدف", "عويس-arm64", "--ناتج", out)
        self.assertNotEqual(done.returncode, 0)

    def test_the_heap_is_on_the_0_4_map(self) -> None:
        assert self._tmp
        source = os.path.join(self._tmp.name, "كومة.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        out = os.path.join(self._tmp.name, "كومة.صورة")
        done = self.run_compiler("ابني", source, "--مكتبة", LIBRARY, "--هدف", "عويس-arm64", "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:4000])
        with open(out, "rb") as handle:
            found = words(handle.read())
        # `0x1_0000_0000` = `movz xN, #1, lsl #32`؛ والقديم `0xB000_0000` = `movz (w|x)N, #0xB000, lsl #16`.
        self.assertTrue(found & movz_x(1, 32), "الكومة مش من 0x1_0000_0000")
        self.assertFalse(found & (movz_x(0xB000, 16) | movz_w(0xB000, 16)), "لسه فيه 0xB000_0000 في الصورة")
        # والبرنامج العادي ما بيقولش سطر القياس لوحده.
        with open(out, "rb") as handle:
            self.assertNotIn("عين على عويس: الكومة وصلت".encode("utf-8"), handle.read())


DEBUG_PROGRAM = """دالة اجمع(أول: ص٦٤، تاني: ص٦٤): ص٦٤ {
    خلي مجموعهم = أول + تاني
    رجّع مجموعهم * ٢
}

دالة ابدأ() {
    خلي ناتج = اجمع(٢، ٥)
    اطبع("{ناتج}")
}
"""


def elf_sections(data: bytes) -> dict[str, bytes]:
    """قارئ ELF64 صغير مكتوب من الوصف: اسم كل قسم وبايتاته."""
    assert data[:4] == b"\x7fELF" and data[4] == 2 and data[5] == 1
    shoff = struct.unpack_from("<Q", data, 0x28)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    headers = []
    for index in range(shnum):
        name, kind, _flags, _addr, offset, size = struct.unpack_from("<IIQQQQ", data, shoff + index * shentsize)
        headers.append((name, kind, offset, size))
    names = data[headers[shstrndx][2]: headers[shstrndx][2] + headers[shstrndx][3]]
    out = {}
    for name, _kind, offset, size in headers[1:]:
        text = names[name: names.index(b"\0", name)].decode("ascii")
        out[text] = data[offset: offset + size]
    return out


class OwaisDebugInfo(OwaisSelfHost):
    """ق-٤٢: ``--معلومات_تصحيح`` مع ``--هدف عويس-arm64`` — ``DWARF`` في ملف جنب الصورة.

    صورة عويس مالهاش أقسام مش بتتحمّل، فالصورة بتفضل **زي ما هي بالبايت** والمعلومات في ``<الناتج>.dwarf``:
    ملف ELF64 فيه الأقسام الأربعة بس. قبل كده الراية كانت بتترفض على الهدف ده، ومصحّح عويس ما كانش عنده
    نهايات الدوال ولا أماكن المتغيرات. الحَكَم: قارئ ELF هنا، و``llvm-dwarfdump --verify`` لو موجود.
    """

    test_the_compiler_builds_for_owais_with_the_overlay = None  # type: ignore[assignment]
    test_without_the_overlay_the_platform_is_refused = None  # type: ignore[assignment]
    test_the_heap_is_on_the_0_4_map = None  # type: ignore[assignment]

    def build_pair(self) -> tuple[bytes, bytes, str]:
        assert self._tmp
        source = os.path.join(self._tmp.name, "تصحيح.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(DEBUG_PROGRAM)
        plain = os.path.join(self._tmp.name, "بلا.صورة")
        debug = os.path.join(self._tmp.name, "مع.صورة")
        for out, extra in ((plain, ()), (debug, ("--معلومات_تصحيح",))):
            done = self.run_compiler("ابني", source, "--مكتبة", LIBRARY, "--هدف", "عويس-arm64",
                                     "--جدول_التموضع", *extra, "--ناتج", out)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:4000])
        self.assertFalse(os.path.exists(plain + ".dwarf"), "من غير الراية مفيش ملف جنبي")
        with open(plain, "rb") as a, open(debug, "rb") as b:
            return a.read(), b.read(), debug + ".dwarf"

    def test_the_image_is_untouched_and_the_side_file_is_elf(self) -> None:
        plain, debug, side = self.build_pair()
        self.assertEqual(plain, debug, "الراية غيّرت الصورة نفسها")
        with open(side, "rb") as handle:
            data = handle.read()
        self.assertEqual(struct.unpack_from("<HH", data, 0x10), (2, 183), "ET_EXEC و EM_AARCH64")
        sections = elf_sections(data)
        for name in (".debug_abbrev", ".debug_info", ".debug_line"):
            self.assertGreater(len(sections.get(name, b"")), 0, name)
        # `DWARF` ٤، وحجم العنوان ٨.
        _length, version, _abbrev, address_size = struct.unpack_from("<IHIB", sections[".debug_info"], 0)
        self.assertEqual((version, address_size), (4, 8))
        # أسامي الدالتين والمتغير والمعامل موجودة بالبايت زي ما اتكتبت.
        for name in ("اجمع", "ابدا", "مجموعهم", "تاني"):
            self.assertIn(name.encode("utf-8"), sections[".debug_info"], name)

    def test_llvm_reads_functions_variables_and_lines(self) -> None:
        import shutil

        dump = shutil.which("llvm-dwarfdump") or "/opt/homebrew/opt/llvm/bin/llvm-dwarfdump"
        if not os.path.isfile(dump):
            self.skipTest("مفيش llvm-dwarfdump")
        _image, _same, side = self.build_pair()
        verify = subprocess.run([dump, "--verify", side], capture_output=True, timeout=120)
        self.assertEqual(verify.returncode, 0, verify.stdout.decode("utf-8", "replace")[-2000:])
        text = subprocess.run([dump, "--debug-info", "--debug-line", side], capture_output=True,
                              timeout=120).stdout.decode("utf-8", "replace")
        self.assertEqual(text.count("DW_TAG_subprogram"), 2)
        self.assertEqual(text.count("DW_TAG_formal_parameter"), 2)
        self.assertGreaterEqual(text.count("DW_OP_breg29"), 4)
        # كل دالة ليها بداية ونهاية جوّه مدى الصورة (`0x8000_0000` ولحد ٣٢ ميجا — الأقسام في الذاكرة
        # صفحات، فحجم الملف مش الحد)، والنهاية بعد البداية.
        import re

        lows = [int(x, 16) for x in re.findall(r"DW_AT_low_pc\s+\(0x([0-9a-f]+)\)", text)][1:]
        highs = [int(x, 16) for x in re.findall(r"DW_AT_high_pc\s+\(0x([0-9a-f]+)\)", text)]
        self.assertEqual(len(lows), 2)
        self.assertEqual(len(highs), 2)
        for low, high in zip(lows, highs):
            self.assertTrue(0x8000_0000 <= low < high <= 0x8200_0000, (hex(low), hex(high)))
        # السطور: سطر تعريف «اجمع» (١) وسطر الرجوع (٣) ليهم صفوف.
        rows = re.findall(r"^0x[0-9a-f]+\s+(\d+)\s", text, re.M)
        self.assertIn("1", rows)
        self.assertIn("3", rows)


if __name__ == "__main__":
    unittest.main()
