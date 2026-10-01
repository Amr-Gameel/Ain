"""M10-B -- the content-addressed build cache behind ``عين ابني``.

A rebuild with the same compiler, the same arguments and the same loaded sources is served from the
cache (``عين_مخزن``): proven by planting marker bytes in the entry and getting them back as the output,
while ``--من_غير_مخزن`` still builds for real. The output path is not part of the key (a copy to another
name hits), but its extension is; editing a source, changing a flag, or changing ``عين.حزمة`` misses; a
build that printed a warning is never stored, so a rebuild prints the warning again.
"""

from __future__ import annotations

import glob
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

MAIN = 'دالة ابدأ() {\n    اطبع("أهلا {٤٠ + ٢}")\n}\n'
WARNS = 'دالة ابدأ() {\n    خلي ن = ٥\n    خلي ك = شوف ن { _ يبقى ١\n ٠ يبقى ٢ }\n    اطبع("{ك}")\n}\n'


class BuildCache(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-cache-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def setUp(self) -> None:
        assert self._tmp
        self.dir = tempfile.mkdtemp(dir=self._tmp.name)
        self.store = os.path.join(self.dir, "مخزن")
        os.makedirs(self.store)
        self.env = dict(os.environ)
        self.env["عين_مخزن"] = self.store

    @staticmethod
    def read(path: str) -> bytes:
        with open(path, "rb") as f:
            return f.read()

    def entries(self) -> list[str]:
        return sorted(glob.glob(os.path.join(self.store, "عين-مخزن-*")))

    def build(self, source: str, out: str, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, env=self.env, timeout=600)

    def write(self, name: str, text: str) -> str:
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def test_hit_miss_and_bypass(self) -> None:
        src = self.write("برنامج.عين", MAIN)
        # المخزن بيفرّق باسم الناتج (هوية التوقيع في Mach-O من اسم الملف)، فالتلاتة بنفس الاسم في مجلدات مختلفة.
        for n in ("ب", "ج"):
            os.makedirs(os.path.join(self.dir, n), exist_ok=True)
        a, b, c = (os.path.join(self.dir, n) for n in ("أ.exe", os.path.join("ب", "أ.exe"), os.path.join("ج", "أ.exe")))
        self.assertEqual(0, self.build(src, a).returncode)
        self.assertEqual(1, len(self.entries()))
        real = self.read(a)
        # نفس البناء في مكان تاني: من المخزن، ومفيش مدخل جديد.
        self.assertEqual(0, self.build(src, b).returncode)
        self.assertEqual(real, self.read(b))
        self.assertEqual(1, len(self.entries()))
        # الإثبات: بايتات علامة في المدخل بترجع هي الناتج.
        entry = self.entries()[0]
        with open(entry, "wb") as f:
            f.write(b"MARKER")
        self.assertEqual(0, self.build(src, c).returncode)
        self.assertEqual(b"MARKER", self.read(c))
        # من غير مخزن: بناء حقيقي.
        self.assertEqual(0, self.build(src, c, "--من_غير_مخزن").returncode)
        self.assertEqual(real, self.read(c))
        with open(entry, "wb") as f:
            f.write(real)
        # علم مختلف: مدخل جديد.
        self.assertEqual(0, self.build(src, c, "-O1").returncode)
        self.assertEqual(2, len(self.entries()))
        # مصدر اتغيّر: مدخل جديد وصورة مختلفة.
        self.write("برنامج.عين", MAIN.replace("٤٠", "٤١"))
        self.assertEqual(0, self.build(src, c).returncode)
        self.assertEqual(3, len(self.entries()))
        self.assertNotEqual(real, self.read(c))
        out = subprocess.run([c], capture_output=True, timeout=60).stdout.decode("utf-8").strip()
        self.assertEqual("أهلا 43", out)

    def test_manifest_is_part_of_the_key(self) -> None:
        src = self.write("برنامج.عين", MAIN)
        out = os.path.join(self.dir, "أ.exe")
        self.assertEqual(0, self.build(src, out).returncode)
        self.write("عين.حزمة", 'الاسم = "برنامج"\n')
        self.assertEqual(0, self.build(src, out).returncode)
        self.assertEqual(2, len(self.entries()))

    def test_warnings_are_not_stored(self) -> None:
        src = self.write("تحذير.عين", WARNS)
        out = os.path.join(self.dir, "أ.exe")
        for _ in range(2):
            done = self.build(src, out)
            self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
            self.assertIn("مش هتتنفذ أبدا", done.stderr.decode("utf-8", "replace"))
        self.assertEqual([], self.entries())


if __name__ == "__main__":
    unittest.main()
