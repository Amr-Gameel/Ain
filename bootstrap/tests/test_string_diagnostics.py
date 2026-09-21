"""ط-١٥ وط-٨: ما يتكتبش في نص بالغلط، ومن غير ما حد يقول.

* **ط-١٥** — ``{`` في *أي* نص بيبدأ استيفاء، مش في ``اطبع`` بس. محرر عين كتب
  ``"… {…} …"`` وخد «حرف مش معروف «…»» من غير أي كلمة عن الأقواس. دلوقتي كل غلط
  جوه الفجوة عليه ملحوظة بتقول إن القوس بيبدأ تعبير، وإن الحرف نفسه ``{{`` و``}}``.
* **ط-٨** — حرف تحكم خام (``NUL`` مثلا) جوه نص كان بيتبني في سكات، ومش بيبان في المحرر.
  دلوقتي غلط بيقول الحرف ويقترح الهروب (``\\0``). والتاب الخام مسموح زي ما كان، و``\\r``
  كمان (بيجي مع كل سطر جوه ``\"\"\"…\"\"\"`` في ملف ويندوز).

والهروبين الموجودين بيتشغّلوا فعلا: ``\\0`` بايت صفر، و``{{``/``}}`` قوسين.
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

from test_stage1_asm import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BRACE_NOTE = "لو عايز القوس نفسه اكتبه «{{» و«}}»"


class StringDiagnostics(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-strings-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_ain(self, verb: str, source: str) -> subprocess.CompletedProcess:
        assert self._tmp and self._exe
        path = os.path.join(self._tmp.name, "برنامج.عين")
        with open(path, "wb") as handle:
            handle.write(source.encode("utf-8"))
        return subprocess.run([self._exe, verb, path, "--مكتبة", LIBRARY], capture_output=True, timeout=300)

    def test_an_error_inside_a_gap_explains_the_brace(self) -> None:
        done = self.run_ain("افحص", 'دالة ابدأ() {\n    خلي أ = "… {…} …"\n    اطبع(أ)\n}\n')
        err = done.stderr.decode("utf-8", "replace")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("حرف مش معروف", err)
        self.assertIn(BRACE_NOTE, err)

    def test_an_error_outside_any_gap_has_no_brace_note(self) -> None:
        done = self.run_ain("افحص", 'دالة ابدأ() {\n    خلي أ = "تمام" +\n}\n')
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn(BRACE_NOTE, done.stderr.decode("utf-8", "replace"))

    def test_a_raw_nul_in_a_string_is_refused(self) -> None:
        done = self.run_ain("افحص", 'دالة ابدأ() {\n    خلي أ = "قبل\x00بعد"\n    اطبع(أ)\n}\n')
        err = done.stderr.decode("utf-8", "replace")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("حرف تحكم خام جوه النص (U+0000)", err)
        self.assertIn("\\0 للصفر", err)

    def test_a_raw_escape_byte_in_a_triple_string_is_refused(self) -> None:
        done = self.run_ain("افحص", 'دالة ابدأ() {\n    اطبع("""\n        أ\x1bب\n        """)\n}\n')
        self.assertIn("(U+001B)", done.stderr.decode("utf-8", "replace"))

    def test_raw_tab_and_crlf_stay_allowed(self) -> None:
        source = 'دالة ابدأ() {\r\n    اطبع("أ\tب")\r\n    اطبع("""\r\n        ج\r\n        """)\r\n}\r\n'
        done = self.run_ain("افحص", source)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def test_the_escapes_work(self) -> None:
        done = self.run_ain("شغّل", 'دالة ابدأ() {\n    خلي ب = "أ\\0ب"\n    اطبع("{ب.طول} {{قوس}}")\n}\n')
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(done.stdout.decode("utf-8").strip(), "5 {قوس}")


if __name__ == "__main__":
    unittest.main()
