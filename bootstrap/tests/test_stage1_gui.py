"""``--رسومي``: النظام الفرعي في ترويسة PE.

ويندوز بيبص على الحقل ده وهو بيشغّل الصورة: لو ٣ (طرفية) بيفتح طرفية سودا ورا البرنامج لما
يتفتح من المستكشف، ولو ٢ (رسومي) لأ. محرر عين محتاج ٢، وده الحقل الوحيد اللي بيفرق بينهم —
الصورة بالظبط هي هي في كل حاجة تانية.

الاختبار ده بيبني **نفس البرنامج** مرتين، بالراية ومن غيرها، وبيتأكد من تلات حاجات:

* الصورة اللي بالراية نظامها الفرعي ٢، واللي من غيرها ٣ — مقروءين بـ``pe_inspect``، وهو
  قارئ PE مستقل مكتوب من غير ما يبص على الكاتب؛
* الاتنين بيعدّوا فحص ``pe_inspect`` من غير أخطاء ولا تحذيرات؛
* **الاتنين بيشتغلوا**: برنامج رسومي لسه بيقدر يكتب على الطرفية لو اتشغّل من صدفة، وده
  اللي بيخلّي أداة سطر الأوامر والمحرر يتبنوا من نفس المصدر.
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

import pe_inspect  # noqa: E402
from test_programs import can_run, can_run_pe  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: IMAGE_SUBSYSTEM_WINDOWS_GUI / _CUI
GUI = 2
CUI = 3

PROGRAM = 'دالة ابدأ() {\n    اطبع("رسومي")\n}\n'


class Stage1Gui(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-gui-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        source = os.path.join(cls._tmp.name, "برنامج.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        cls._source = source

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, *extra: str) -> str:
        assert self._tmp and self._exe
        out = os.path.join(self._tmp.name, name)
        done = subprocess.run(
            [self._exe, "ابني", self._source, "--مكتبة", LIBRARY, "--هدف", "arm64", "--ناتج", out, *extra],
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out

    def subsystem(self, path: str) -> int:
        with open(path, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        report = pe_inspect.validate_pe(image)
        self.assertEqual(report.errors, [], "أخطاء في الصورة")
        self.assertEqual(report.warnings, [], "تحذيرات في الصورة")
        return image.optional.subsystem

    def test_flag_sets_gui_subsystem(self) -> None:
        self.assertEqual(self.subsystem(self.build("رسومي.exe", "--رسومي")), GUI)

    def test_english_spelling_too(self) -> None:
        self.assertEqual(self.subsystem(self.build("gui.exe", "--gui")), GUI)

    def test_default_is_console(self) -> None:
        self.assertEqual(self.subsystem(self.build("طرفية.exe")), CUI)

    def test_gui_image_still_runs_and_prints(self) -> None:
        if not can_run_pe():
            self.skipTest("صورة ويندوز رسومية — بتشتغل على ويندوز بس")
        exe = self.build("شغال.exe", "--رسومي")
        done = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn("رسومي", done.stdout.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
