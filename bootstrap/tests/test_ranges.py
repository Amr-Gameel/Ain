"""مدى القيم (M17 ١٧-و): ``مترجم/اختبارات/مدى/`` — الفهرسة والحساب المفحوص اللي المدى بيثبتهم.

كل برنامج بيتبني ‎-O0‎ و‎-O1‎ ولازم يطلّع خرج ``// يطلع:`` بالحرف في الاتنين. وعشان الاختبار ما يعدّيش
والتحليل مش شغّال، بنعدّ في تفريغ التمثيل المنخفض (``--اطبع_المنخفض``) بعد ‎-O1‎: **مفيش ولا فخ حدود**
في برنامج الفهرسة، وعدد الحساب المفحوص في برنامج الحساب أقل من اللي جوّه الدوال المكتوبة على إيدينا،
وفحص ``أكيد`` فخ على المؤشر نفسه من غير مقارنة.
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

from test_programs import Expectations, can_run, normalize  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITE = os.path.join(PROJECT, "مترجم", "اختبارات", "مدى")


class Ranges(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("محتاج arm64 يشغّل الصور")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-ranges-")
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, name: str, *flags: str) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, name + ".exe")
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-1500:])
        return out

    def run_image(self, image: str) -> "list[str]":
        run = subprocess.run([image], capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace")[-800:])
        return normalize(run.stdout.decode("utf-8", "replace"))

    def low_ir(self, entry: str, name: str) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, name + ".exe")
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "-O1", "--ناتج", out,
                               "--اطبع_المنخفض"], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-1500:])
        return done.stdout.decode("utf-8", "replace")

    def test_programs_run(self) -> None:
        names = sorted(n for n in os.listdir(SUITE) if n.endswith(".عين"))
        self.assertGreaterEqual(len(names), 2)
        for i, name in enumerate(names):
            with self.subTest(name):
                entry = os.path.join(SUITE, name)
                expect = Expectations(entry)
                self.assertEqual(self.run_image(self.build(entry, f"{i}o0")), expect.stdout)
                self.assertEqual(self.run_image(self.build(entry, f"{i}o1", "-O1")), expect.stdout)

    def test_no_bounds_traps_left(self) -> None:
        """برنامج الفهرسة: كل فخاخ الحدود بتروح بالمدى (المترجم القديم بيسيب أربعة)."""
        text = self.low_ir(os.path.join(SUITE, "01_فهرسة_بالمدى.عين"), "ranges1")
        self.assertIn("؛ دالة", text, "مفيش تفريغ للتمثيل المنخفض")
        self.assertEqual(text.count("فخ_لو"), 0, "فضل فخ حدود المدى بيثبت إنه مابيقعش")

    def test_checked_arithmetic_folded(self) -> None:
        """برنامج الحساب: اللي مداه معروف بيبقى حساب عادي — أقل من خمسة مفحوصة في الصورة كلها."""
        text = self.low_ir(os.path.join(SUITE, "02_حساب_مفحوص.عين"), "ranges2")
        self.assertIn("؛ دالة", text, "مفيش تفريغ للتمثيل المنخفض")
        self.assertLess(text.count("_مفحوص"), 5, "الحساب المفحوص اللي المدى بيثبته ما اتحوّلش")

    def test_null_check_on_the_pointer(self) -> None:
        """فحص `أكيد(م)`: الفخ بقى على المؤشر نفسه، من غير مقارنة قبله (القديم بيسيب `قارن !=`)."""
        text = self.low_ir(os.path.join(SUITE, "03_أكيد.عين"), "ranges3")
        start = text.find(".اقرا\n")
        self.assertGreaterEqual(start, 0, "مفيش تفريغ لـ«اقرا»")
        body = text[start:text.find("؛", start)]
        self.assertEqual(body.count("فخ_لو == ر1 "), 1, body)
        self.assertNotIn("قارن", body)


if __name__ == "__main__":
    unittest.main()
