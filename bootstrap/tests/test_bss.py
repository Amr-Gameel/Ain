"""ق-٢٥ (عويس): `@قسم(".bss")` — المتغيرات العامة اللي قيمتها صفر ما تتحطش في الصورة.

قبل كده القسم المسمّى `.bss` كان قسم بيانات عادي: مصفوفة صفر حجمها ميجا بتبقى ميجا أصفار جوّه الملف. دلوقتي `.bss`
قسم «أصفار» (`بدون_بيانات`): ELF بيعمله `NOBITS`، وPE وMach-O حجم في الذاكرة من غير بايتات في الملف، والصورة الخام
(`--خام`) بتخلص قبله — وبيتحط آخر الأقسام عشان كده. الرموز `__ain_sec_bss_start`/`_end` (ق-١٥) بتقول حدوده، والنواة
هي اللي بتصفّره في مقدمتها (زي أي نواة C). والقيمة لازم تبقى أصفار: غير كده بيترفض بالاسم.
"""

from __future__ import annotations

import os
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
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
MIB = 1 << 20

HOSTED = """\
@قسم(".bss")
حط كبير: [١٠٤٨٥٧٦]ط٨ = [٠؛ ١٠٤٨٥٧٦]
@قسم(".bss")
حط عدّاد: ط٦٤ = ٠
حط عادي: ط٦٤ = ٧

دالة ابدأ() {
    حط مجموع: ط٦٤ = ٠
    حط ي: مقاس = ٠
    طول ما ي < كبير.طول {
        مجموع += كبير[ي] زي ط٦٤
        ي += ٤٠٩٦
    }
    كبير[١٠٠٠٠٠٠] = ٩
    عدّاد += ٥
    اطبع("{مجموع} {كبير[١٠٠٠٠٠٠]} {عدّاد} {عادي}")
}
"""

RAW = """\
@قسم(".bss")
حط كبير: [١٠٤٨٥٧٦]ط٨ = [٠؛ ١٠٤٨٥٧٦]
حط عادي: ط٦٤ = ٧

@تصدير @اسم("_start")
دالة ابدأ() {
    كبير[٥] = عادي زي ط٨
}
"""

NONZERO = """\
@قسم(".bss")
حط غلط_: ط٦٤ = ٣

دالة ابدأ() {
    اطبع("{غلط_}")
}
"""


class Bss(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-bss-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:3000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, source: str, name: str, *flags: str) -> "tuple[subprocess.CompletedProcess, str]":
        assert self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(self._tmp.name, name)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        return done, out

    @unittest.skipUnless(can_run(), "محتاج يشغّل صور المضيف")
    def test_hosted_image_is_small_and_the_zeros_are_there(self) -> None:
        done, out = self.build(HOSTED, "مضيف")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-2000:])
        self.assertLess(os.path.getsize(out), MIB // 4, "الميجا الصفر لسه جوّه الملف")
        ran = subprocess.run([out], capture_output=True, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, "0 9 5 7\n"))

    def test_raw_image_ends_before_bss(self) -> None:
        done, out = self.build(RAW, "خام", "--هدف", "arm64", "--من_غير_نظام", "--خام", "--أساس_الصورة", "0x40080000")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-2000:])
        self.assertLess(os.path.getsize(out), MIB // 4, "الصورة الخام شايلة الميجا الصفر")

    def test_nonzero_initializer_is_refused_by_name(self) -> None:
        done, _ = self.build(NONZERO, "مش_صفر")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(".bss", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
