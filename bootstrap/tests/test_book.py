"""كتاب عين والمرجع والدروس (``docs/كتاب/`` و``docs/مرجع/`` و``docs/دروس/``): كل مثال فيهم بيتبني وبيتشغّل هنا.

القاعدة: **مفيش مثال في الكتاب من غير ما يكون اتشغّل**. أي بلوك كود في الملفات دي بيبدأ بسطر
``// ملف: اسم.عين`` بيتاخد كبرنامج كامل، وسطور ``// يطلع:`` جواه هي الخرج المتوقع بالحرف (نفس
اصطلاح ``مترجم/اختبارات/``، واللي بيقرا الكتاب بيشوف الخرج جنب الكود). و``// كود: N`` بتقول كود
الخروج المتوقع، و``// يطلع_خطأ:`` سطر على الخطأ المعياري.

بلوك من غير ``// ملف:`` بيتعدّى: دي قصاصة بتشرح فكرة، مش برنامج كامل.

بيشتغل على arm64 بس (الجهاز اللي الكتاب بيتكتب عليه)؛ الأمثلة اللي محتاجة هدف تاني بتتكتب من
غير ``// ملف:`` أو بعلامة ``// أهداف:`` زي الحزم.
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
BOOK = os.path.join(PROJECT, "docs", "كتاب")
REFERENCE = os.path.join(PROJECT, "docs", "مرجع")
TUTORIALS = os.path.join(PROJECT, "docs", "دروس")
BUILD_TIMEOUT = 300
RUN_TIMEOUT = 60

FENCE = re.compile(r"^```(?:عين)?\n(.*?)^```", re.S | re.M)
#: الدروس بتخلط بلوكات ``bash`` و``powershell`` قبل البرامج، فبتتقري بلوك بلوك: كل بلوك بلغته، وبيتاخد اللي من غير
#: لغة أو بلغة «عين» بس. (``FENCE`` القديم بيبدأ من قفلة أي بلوك تاني، فبرنامج بعد ``bash`` كان بيضيع.)
FENCE_WITH_LANG = re.compile(r"^```([^\n`]*)\n(.*?)^```[ \t]*$", re.S | re.M)
FILE_LINE = re.compile(r"^//\s*ملف:\s*(\S+)", re.M)
OUT_LINE = re.compile(r"^//\s*يطلع:\s?(.*)$", re.M)
ERR_LINE = re.compile(r"^//\s*يطلع_خطأ:\s?(.*)$", re.M)
CODE_LINE = re.compile(r"^//\s*كود:\s*(\d+)\s*$", re.M)


def markdown_files() -> "list[str]":
    found = []
    for folder in (BOOK, REFERENCE, TUTORIALS):
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md"):
                found.append(os.path.join(folder, name))
    return found


def programs() -> "list[tuple[str, str, str]]":
    """(الملف، اسم البرنامج، الكود) لكل بلوك فيه «// ملف:»."""
    out = []
    for path in markdown_files():
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if os.path.dirname(path) == TUTORIALS:
            blocks = [b for lang, b in FENCE_WITH_LANG.findall(text) if lang.strip() in ("", "عين")]
        else:
            blocks = FENCE.findall(text)
        for block in blocks:
            name = FILE_LINE.search(block)
            if not name:
                continue
            out.append((os.path.basename(path), name.group(1), block))
    return out


class BookPrograms(unittest.TestCase):
    maxDiff = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isdir(BOOK) and not os.path.isdir(REFERENCE):
            raise unittest.SkipTest("مفيش كتاب لسه")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-book-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_every_example_builds_and_runs(self) -> None:
        found = programs()
        self.assertGreater(len(found), 0, "مفيش أمثلة في الكتاب")
        for doc, name, code in found:
            with self.subTest("%s: %s" % (doc, name)):
                source = os.path.join(self._tmp.name, name)
                with open(source, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(code)
                out = os.path.join(self._tmp.name, os.path.splitext(name)[0] + ".exe")
                built = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--ناتج", out],
                                       capture_output=True, timeout=BUILD_TIMEOUT)
                self.assertEqual(built.returncode, 0,
                                 "%s: ما اتبناش\n%s" % (name, built.stderr.decode("utf-8", "replace")[:2000]))
                ran = subprocess.run([out], capture_output=True, timeout=RUN_TIMEOUT)
                want_out = "".join(line + "\n" for line in OUT_LINE.findall(code))
                want_err = "".join(line + "\n" for line in ERR_LINE.findall(code))
                got_out = ran.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
                self.assertEqual(got_out, want_out, "%s: الخرج مش زي «// يطلع:»" % name)
                if want_err:
                    got_err = ran.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
                    for line in want_err.splitlines():
                        self.assertIn(line, got_err, "%s: مفيش السطر ده على الخطأ" % name)
                code_want = CODE_LINE.search(code)
                self.assertEqual(ran.returncode, int(code_want.group(1)) if code_want else 0,
                                 "%s: كود الخروج" % name)


if __name__ == "__main__":
    unittest.main()
