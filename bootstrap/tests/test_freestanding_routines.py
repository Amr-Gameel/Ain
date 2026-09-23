"""ق-٢٦ وق-٢٧ (عويس): روتينات البيئة الصافية في البناء من غير نظام على arm64.

* **ق-٢٦:** `محتاج_روتين` بيكتب الروتين (`__ain_memcmp` وإخواته) في المجرى الحالي. غلاف `@مدمج` (`ذاكرة.قارن`/
  `انسخ`/`املا`/`صفّر`) بيكتب في المجرى بنفسه، فلو هو أول حد احتاج الروتين، الروتين كان بيتكتب **بعد مقدمة الغلاف**
  على طول: الغلاف بيقع فيه، و`ret` بتاعه بيرجع من غير ما يشيل إطار الغلاف (عويس: رجوع لعنوان ٣ جوّه `فهرس.لاقي`).
  الحَكَم تركيبي من مجمّع المترجم نفسه: **ولا روتين يتوصل له بالوقوع** — الكلمة اللي قبل لافتته `ret` أو `b`.
* **ق-٢٧:** `"{ن}"` من غير نظام كان بيقع عند الربط بـ«__ain_fmt_int مش متعرّف». دلوقتي بيتطلّع عند الحاجة.

الاتنين في الصورة الخام (`--خام`) وفي صيغة عويس (`--صيغة عويس`)، زي ما عويس بيبني النواة والتطبيقات.
"""

from __future__ import annotations

import os
import re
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
ROUTINES = ("__ain_memcpy", "__ain_memset", "__ain_memcmp", "__ain_memeq", "__ain_fmt_int", "__ain_fmt_u64")

#: أول حاجة بتعملها `ذاكرة.قارن` (من `نص.دوّر` جوّه `اقسم_مرة`)، وبعدين `املا` و`انسخ` من غير ما حد قبلهم يحتاجهم.
FIRST_CALL = """\
هات ذاكرة

@تصدير @اسم("_start")
دالة ابدأ() {
    خلي ق = "a.b".اقسم_مرة(".")
    _ = ق
    حط أ: [٣٢]بايت = [٠؛ ٣٢]
    حط ب: [٣٢]بايت = [٠؛ ٣٢]
    على مسؤوليتي {
        ذاكرة.املا(&أ[٠]، ٧، ٣٢)
        ذاكرة.انسخ(&ب[٠]، &أ[٠]، ٣٢)
    }
}
"""

#: الحشو من غير نظام بيروح مسودة (`م.ضيف("…{ن}…")`) — ده اللي تطبيقات عويس بتعمله (والمخصص مخزن ثابت).
FORMAT = """\
هات ذاكرة

@تصدير @اسم("_start")
دالة ابدأ() {
    حط خام: [٢٥٦]بايت = [٠؛ ٢٥٦]
    حط مخ = ذاكرة.مخزن.على(خام[..])
    حط م = مسودة.جديد(&مخ)
    حط ن: ص٦٤ = ٤٢
    م.ضيف("ن = {ن}")
    _ = م.نص()
}
"""

FORMS = {
    "خام": ["--خام", "--أساس_الصورة", "0x40080000"],
    "عويس": ["--صيغة", "عويس", "--أساس_الصورة", "0x80000000"],
}


def fallthrough_into_routines(listing: str) -> "list[str]":
    """الروتينات اللي الكلمة اللي قبل لافتتها مش `ret` ولا `b` (يعني ممكن يتوقع فيها)."""
    bad = []
    previous = ""
    for line in listing.splitlines():
        label = re.match(r"^(\S+):$", line)
        if label:
            if label.group(1) in ROUTINES and previous and not re.match(r"(ret|b)\b", previous):
                bad.append("%s بعد «%s»" % (label.group(1), previous))
            continue
        found = re.match(r"^\s+0x[0-9a-f]+\s+[0-9a-f]{8}\s+(.*)$", line)
        if found:
            previous = found.group(1).strip()
    return bad


class FreestandingRoutines(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-free-routines-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:3000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, source: str, name: str, form: "list[str]") -> subprocess.CompletedProcess:
        assert self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        return subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", "arm64", "--من_غير_نظام",
                               *form, "--من_غير_مخزن", "--اطبع_المجمع", "--ناتج", os.path.join(self._tmp.name, name)],
                              capture_output=True, timeout=300)

    def test_no_routine_is_reached_by_falling_through(self) -> None:
        for tag, form in FORMS.items():
            with self.subTest(tag):
                done = self.build(FIRST_CALL, "أول_" + tag, form)
                listing = (done.stdout + done.stderr).decode("utf-8", "replace")
                self.assertEqual(done.returncode, 0, listing[-2000:])
                emitted = [r for r in ROUTINES if re.search(r"^%s:$" % re.escape(r), listing, re.M)]
                self.assertIn("__ain_memcmp", emitted, "المرور ما وصلش للروتين أصلا")
                self.assertEqual(fallthrough_into_routines(listing), [])

    def test_interpolation_links_and_emits_fmt_int(self) -> None:
        for tag, form in FORMS.items():
            with self.subTest(tag):
                done = self.build(FORMAT, "حشو_" + tag, form)
                listing = (done.stdout + done.stderr).decode("utf-8", "replace")
                self.assertEqual(done.returncode, 0, listing[-2000:])
                self.assertRegex(listing, r"(?m)^__ain_fmt_int:$")
                self.assertEqual(fallthrough_into_routines(listing), [])


if __name__ == "__main__":
    unittest.main()
