"""ط-٧: ``&ده`` جوه طريقة مستقبِلها مرجع، متحوّل لمؤشر خام — تحذير، مش سكوت.

``ده`` في ``دالة ف(&ده)`` نوعه ``&نوعه``، فـ``&ده`` نوعها ``&&نوعه``: عنوان **خانة المرجع**
في إطار الدالة، مش عنوان الكائن. التحويل ``&ده زي *نوعه`` كان بيعدّي في سكات، ومحرر عين
(``WndProc``) كتب من خلاله في إطار خلص. دلوقتي تحذير ``address-of-reference`` بيقول الصح:
``ده زي *نوعه``.

الفحص ضيّق عن قصد: الصح (``ده زي *…``) ساكت، ومؤشر لمرجع صريح (``&ده زي *&…``) ساكت —
ده ممكن يكون مقصود.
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
WARNING = "ده عنوان المرجع نفسه"

TEMPLATE = """نوع شباك {{ القيمة: ط٣٢ }}

طبّق على شباك {{
    دالة عنوان(&ده): {نوع} {{
        على مسؤوليتي {{ رجّع {تعبير} }}
    }}
}}

دالة ابدأ() {{
    حط ش = شباك {{ القيمة: ٧ }}
    _ = ش.عنوان()
}}
"""


class ReferenceAddress(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-refaddr-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def check(self, kind: str, expr: str) -> str:
        assert self._tmp and self._exe
        path = os.path.join(self._tmp.name, "برنامج.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(TEMPLATE.format(نوع=kind, تعبير=expr))
        done = subprocess.run([self._exe, "افحص", path, "--مكتبة", LIBRARY], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return done.stderr.decode("utf-8", "replace")

    def test_address_of_the_reference_warns(self) -> None:
        err = self.check("*شباك", "&ده زي *شباك")
        self.assertIn(WARNING, err)
        self.assertIn("تحذير", err)

    def test_the_right_form_is_silent(self) -> None:
        self.assertNotIn(WARNING, self.check("*شباك", "ده زي *شباك"))

    def test_an_explicit_pointer_to_reference_is_silent(self) -> None:
        self.assertNotIn(WARNING, self.check("*&شباك", "&ده زي *&شباك"))


if __name__ == "__main__":
    unittest.main()
