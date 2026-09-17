"""المستودع متنسّق (M3، R2): كل ملف ‎.عين‎ في git بيعدّي ``عين نسّق --افحص``.

المنسّق كان موجود من M3 ومفيش حاجة بتمسك إن المستودع نفسه ماشي عليه — لحد ٢٠٢٦-٠٩-١٦ كان ٣٠٣ ملف من ٦٩٧
«محتاج تنسيق». الاستثناء الوحيد ملفات ``مترجم/اختبارات/لقيمات/``: دي أغلاط لفظية عن قصد، والمنسّق بيسيب
الملف اللي فيه غلط لفظي زي ما هو — وبرامج الغلط اللفظي في ``LEXER_ERROR_PROGRAMS``.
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

LEXER_FIXTURES = "مترجم/اختبارات/لقيمات/"
#: برامج تانية غلطها اللفظي هو الاختبار نفسه (المنسّق بيسيبها زي ما هي).
LEXER_ERROR_PROGRAMS = {"مترجم/اختبارات/نصوص/10_غلط_إزاحة.عين"}


def tracked_sources() -> "list[str]":
    done = subprocess.run(["git", "ls-files", "-z", "*.عين"], cwd=PROJECT, capture_output=True, check=True)
    names = [n for n in done.stdout.decode("utf-8").split("\0") if n]
    return [n for n in names if not n.startswith(LEXER_FIXTURES)]


class RepositoryIsFormatted(unittest.TestCase):
    def test_every_source_is_formatted(self) -> None:
        files = tracked_sources()
        self.assertGreater(len(files), 500, "قايمة الملفات اتصغّرت")
        with tempfile.TemporaryDirectory(prefix="ain-fmt-repo-") as tmp:
            exe = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
            needing: "list[str]" = []
            # دفعات، عشان سطر الأوامر على ويندوز ليه حد.
            for start in range(0, len(files), 100):
                batch = files[start:start + 100]
                done = subprocess.run([exe, "نسّق", "--افحص", *batch], cwd=PROJECT, capture_output=True, timeout=600)
                out = (done.stdout + done.stderr).decode("utf-8", "replace")
                needing += [line.split(":")[0] for line in out.splitlines() if line.endswith("محتاج تنسيق")]
                for line in out.splitlines():
                    if "غلط لفظي" in line:
                        path = line.split("«")[-1].rstrip("»")
                        self.assertIn(path, LEXER_ERROR_PROGRAMS, "غلط لفظي في ملف مش متوقّع: " + path)
        self.assertEqual(needing, [], "شغّل: عين نسّق --اكتب " + " ".join(needing[:20]))


if __name__ == "__main__":
    unittest.main()
