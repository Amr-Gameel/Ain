"""M11 — the target is one value (``مترجم/خطة-الهدف.md``).

W-2, the driver:

* ``عين أهداف`` lists the built-in rows.
* Every shipped ``مترجم/أهداف/*.هدف`` file builds the **same bytes** as the
  built-in name it describes.  A descriptor file is a set of facts; one that
  reproduces a row the compiler already knows is the proof the reader reads
  every fact the way the table states it.
* A ``.هدف`` file with an unknown key, a bad value or an unsupported combination
  is refused, by file and line.
* ``شغّل``/``اختبر`` carry ``--هدف`` into the build (they used to drop it) and
  refuse a target this host cannot run, instead of building it and failing to
  start it.
"""

from __future__ import annotations

import hashlib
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
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TARGETS = os.path.join(PROJECT, "مترجم", "أهداف")
HELLO = os.path.join(PROJECT, "examples", "أهلا.عين")
FREESTANDING = os.path.join(PROJECT, "مترجم", "اختبارات", "بدون_نظام", "01_نواة_بتنام.عين")
BUILD_TIMEOUT = 600.0

BUILT_IN = ["arm64", "x64", "لينكس-arm64", "لينكس-x64", "سي", "سي-لينكس-arm64", "سي-لينكس-x64"]


_SHARED: "dict[str, object]" = {}


class _Compiler(unittest.TestCase):
    """المترجم بيتبني مرة واحدة بالمرحلة صفر للملف كله."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        if "exe" not in _SHARED:
            tmp = tempfile.TemporaryDirectory(prefix="ain-target-", ignore_cleanup_errors=True)
            exe = os.path.join(tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
            _SHARED["tmp"] = tmp
            _SHARED["exe"] = exe
        cls._tmp = _SHARED["tmp"]  # type: ignore[assignment]
        cls._exe = _SHARED["exe"]  # type: ignore[assignment]

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=BUILD_TIMEOUT)

    def build_bytes(self, source: str, library: str, *flags: str) -> bytes:
        assert self._tmp
        # اسم واحد لكل بناء: دليل التصدير في PE بيكتب اسم الملف الناتج، فاسمين
        # مختلفين بيطلّعوا صورتين مختلفتين لبرنامج فيه «@تصدير».
        out = os.path.join(self._tmp.name, "صورة")
        done = self.ain("ابني", source, "--مكتبة", library, "--ناتج", out, *flags)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        with open(out, "rb") as handle:
            data = handle.read()
        os.remove(out)
        return data


class TargetsVerb(_Compiler):
    def test_lists_every_built_in_row(self) -> None:
        done = self.ain("أهداف")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        text = done.stdout.decode("utf-8")
        for name in BUILT_IN:
            self.assertIn("  " + name + " ", text)


    def test_lists_the_package_targets(self) -> None:
        assert self._tmp
        package = os.path.join(self._tmp.name, "حزمة_أهداف")
        os.makedirs(package, exist_ok=True)
        with open(os.path.join(package, "عين.حزمة"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('اسم = "تجربة"\nأهداف = "arm64 لينكس-x64 مخصوص.هدف"\n')
        with open(os.path.join(package, "مخصوص.هدف"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('الاسم = "مخصوص"\nالآلة = س٦٤\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = خام\n')
        source = os.path.join(package, "ابدأ.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("دالة ابدأ() { }\n")
        done = self.ain("أهداف", source)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        text = done.stdout.decode("utf-8")
        package_part = text.split("أهداف الحزمة", 1)[1]
        self.assertIn("  arm64 ", package_part)
        self.assertIn("  لينكس-x64 ", package_part)
        self.assertRegex(package_part, r"  مخصوص +س٦٤ +من_غير_نظام +أصلية +خام")

    def test_an_unknown_package_target_fails(self) -> None:
        assert self._tmp
        package = os.path.join(self._tmp.name, "حزمة_غلط")
        os.makedirs(package, exist_ok=True)
        with open(os.path.join(package, "عين.حزمة"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('أهداف = "arm64 طير"\n')
        source = os.path.join(package, "ابدأ.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("دالة ابدأ() { }\n")
        done = self.ain("أهداف", source)
        self.assertEqual(done.returncode, 1)
        self.assertIn("«طير» في «أهداف» مش هدف معروف", done.stderr.decode("utf-8", "replace"))


class DescriptorFiles(_Compiler):
    def test_every_shipped_file_reproduces_its_row(self) -> None:
        shipped = sorted(n for n in os.listdir(TARGETS) if n.endswith(".هدف"))
        self.assertGreaterEqual(len(shipped), len(BUILT_IN) + 1)
        for name in shipped:
            stem = name[: -len(".هدف")]
            path = os.path.join(TARGETS, name)
            with self.subTest(stem):
                if stem.startswith("من_غير_نظام-"):
                    machine = stem.split("-", 1)[1]
                    by_file = self.build_bytes(FREESTANDING, LIBRARY, "--هدف", path)
                    by_name = self.build_bytes(FREESTANDING, LIBRARY, "--هدف", machine, "--من_غير_نظام")
                else:
                    self.assertIn(stem, BUILT_IN)
                    by_file = self.build_bytes(HELLO, LIBRARY0, "--هدف", path)
                    by_name = self.build_bytes(HELLO, LIBRARY0, "--هدف", stem)
                self.assertEqual(hashlib.sha256(by_file).hexdigest(), hashlib.sha256(by_name).hexdigest())

    def _refused(self, text: str, expected: str) -> None:
        assert self._tmp
        path = os.path.join(self._tmp.name, "غلط.هدف")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY0, "--هدف", path)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 2, err)
        self.assertIn(expected, err)

    def test_unknown_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظم = ويندوز\n", "غلط.هدف:2: مفتاح مش معروف: «النظم»")

    def test_duplicate_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالآلة = س٦٤\n", "غلط.هدف:2: المفتاح ده متكرر: «الآلة»")

    def test_bad_value(self) -> None:
        self._refused("الآلة = arm64\n", "«الآلة» واحدة من «أرم٦٤ س٦٤»، مش: «arm64»")

    def test_missing_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = ويندوز\nالخلفية = أصلية\n", "ناقص المفتاح: «الصيغة»")

    def test_unsupported_combination(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = لينكس\nالخلفية = أصلية\nالصيغة = خام\n", "لينكس صيغته «إلف»")

    def test_capability_contradicting_the_system(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = خام\nفيه_نظام = صح\n",
                      "«فيه_نظام» لازم يطابق «النظام»")

    def test_not_a_name_nor_a_file(self) -> None:
        done = self.ain("ابني", HELLO, "--هدف", "طير")
        self.assertEqual(done.returncode, 2)
        self.assertIn("«--هدف» عايز اسم هدف", done.stderr.decode("utf-8", "replace"))


class RunCarriesTheTarget(_Compiler):
    def test_run_refuses_a_linux_target_on_windows(self) -> None:
        done = self.ain("شغّل", HELLO, "--مكتبة", LIBRARY0, "--هدف", "لينكس-x64")
        self.assertEqual(done.returncode, 1)
        self.assertIn("الهدف «لينكس-x64» ما بيتشغّلش هنا", done.stderr.decode("utf-8", "replace"))

    def test_test_refuses_the_c_backend(self) -> None:
        suite = os.path.join(PROJECT, "مترجم", "اختبارات", "اختبر", "01_كلهم_تمام.عين")
        done = self.ain("اختبر", suite, "--هدف", "سي")
        self.assertEqual(done.returncode, 1)
        self.assertIn("خلفية سي بتكتب كود مش برنامج", done.stderr.decode("utf-8", "replace"))

    def test_run_builds_for_x64_when_asked(self) -> None:
        # كان «شغّل» بيسقّط «--هدف» ويبني arm64 في سكات. البرنامج بيطبع نفس السطر،
        # فالدليل إن الهدف وصل هو رفض «لينكس-x64» فوق — وهنا إن x64 بيتبني ويشتغل.
        done = self.ain("شغّل", HELLO, "--مكتبة", LIBRARY0, "--هدف", "x64")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(done.stdout.decode("utf-8").strip(), "أهلا يا دنيا")


if __name__ == "__main__":
    unittest.main()
