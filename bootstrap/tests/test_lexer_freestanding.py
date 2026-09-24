"""ط-٢٦ (المحرر): المحلل اللفظي بتاع المترجم (`مترجم.محلل_لفظي` والمصدر والرموز والتشخيصات) بيتبني من غير نظام.

المحرر كتطبيق عويس بيهات المحلل اللفظي للتلوين جوّه العملية، والبناء كان بيقع في `مترجم/تشخيص.عين`: `اطبع_خطأ`
و`نظام.مخصص_عمومي`. دلوقتي التشخيصات بتترسم من غير نظام، والطباعة في `مترجم/تشخيص_مطبوع.عين` للأدوات. الحَكَم:
برنامج من غير نظام بيحلل نص بالمحلل ده بيتبني في الصورة الخام وفي صيغة عويس، بالمترجم كاعتمادية زي ما المحرر بيعمل.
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

from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
STAGE1 = os.path.join(PROJECT, "مترجم")

PROGRAM = """\
هات ذاكرة
هات من مترجم.مصدر { ملف_مصدر }
هات من مترجم.تشخيص { كيس_تشخيصات، ارسم }
هات من مترجم.محلل_لفظي { حلل }
هات مترجم.رموز

@تصدير @اسم("_start")
دالة ابدأ() {
    حط خام: [٦٥٥٣٦]بايت = [٠؛ ٦٥٥٣٦]
    حط مخ = ذاكرة.مخزن.على(خام[..])
    حط م = ملف_مصدر.جديد("س"، "خلي س = ١ + او"، ٠، "س"، &مخ) والا { رجّع }
    حط ك = كيس_تشخيصات.جديد(&مخ)
    حط ن = حلل(&م، &ك، &مخ) والا { رجّع }
    _ = ن.الرموز.طول
    _ = ك.عدد()
}
"""

FORMS = {
    "خام": ["--خام", "--أساس_الصورة", "0x40080000"],
    "عويس": ["--صيغة", "عويس", "--أساس_الصورة", "0x80000000"],
}


class LexerFreestanding(unittest.TestCase):

    def test_lexer_builds_without_an_os(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-lexer-free-", ignore_cleanup_errors=True) as d:
            exe = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, exe)
            self.assertTrue(ok, text[:3000])
            src = os.path.join(d, "ل.عين")
            with open(src, "w", encoding="utf-8") as handle:
                handle.write(PROGRAM)
            for tag, form in FORMS.items():
                with self.subTest(tag):
                    done = subprocess.run([exe, "ابني", src, "--مكتبة", LIBRARY, "--جذر", d, "--اعتمادية",
                                           "مترجم=" + STAGE1, "--هدف", "arm64", "--من_غير_نظام", *form,
                                           "--من_غير_مخزن", "--ناتج", os.path.join(d, "ل_" + tag)],
                                          capture_output=True, timeout=300)
                    self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])


if __name__ == "__main__":
    unittest.main()
