"""M11 W-9 — ``عين افحص --كل_الأهداف`` (``مترجم/خطة-الهدف.md``, E-8).

One check per target descriptor: the package's ``أهداف`` list when ``عين.حزمة`` has
one, every built-in row otherwise.  Each pass loads, parses and checks from scratch on
its own arena, so no tree is shared between passes.  Its diagnostics sit under
``[name]``, a coverage summary follows, and the exit status is non-zero when any pass
failed.

What is asserted is always the **exact set**, never just the status: a pass that
fails for a different reason, or a target that silently stops being checked, has to
show up here.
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

from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
HELLO = os.path.join(PROJECT, "examples", "أهلا.عين")
GOLDENS = os.path.join(PROJECT, "مترجم", "اختبارات", "هدف")
PROGRAMS = os.path.join(HERE, "programs")
SHIPPED = os.path.join(PROJECT, "مترجم", "أهداف")
TIMEOUT = 600.0

BUILT_IN = ["arm64", "x64", "لينكس-arm64", "لينكس-x64", "ماك-arm64", "سي", "سي-لينكس-arm64", "سي-لينكس-x64",
            "سي-ماك-arm64", "سي-واسم٣٢", "سي-أرم٣٢", "سي-ريسك٣٢", "واسم٣٢", "ريسك٣٢", "ريسك٣٢-إ", "أرم٣٢", "أرم٣٢-م٠",
            "عويس-arm64", "ريسك٦٤", "عويس-x64", "واسم٦٤"]
ROWS_32 = ["سي-واسم٣٢", "سي-أرم٣٢", "سي-ريسك٣٢", "واسم٣٢", "ريسك٣٢", "ريسك٣٢-إ", "أرم٣٢", "أرم٣٢-م٠"]
LINUX_ROWS = ["لينكس-arm64", "لينكس-x64", "سي-لينكس-arm64", "سي-لينكس-x64"]

#: Golden programs whose check fails on **some** targets and not others.  A program
#: failing on every row is not target code -- it is written for ``مكتبة٠``'s
#: interfaces -- and is not the business of this test.
KNOWN_TARGET_REFUSALS = {
    # «بره "kernel32"» مباشرة: طريق سي على لينكس صورة ثابتة مفيهاش استيراد (R-1). لينكس الأصلية
    # بقت بتستورد من M15 W-9 (والمكتبة نفسها بتتدوّر عليها وقت التحميل).
    # وعويس (ق-٢٨) مفيهوش استيراد خالص: `بره` غير خطّافات المضيف بيترفض وقت الفحص.
    "31_ffi_writefile": {"سي-لينكس-arm64", "سي-لينكس-x64", "عويس-arm64", "عويس-x64"},
}

SUMMARY = re.compile(r"^  \[(.+)\] (تمام|فيه أغلاط)$", re.M)
HEADER = re.compile(r"^\[(.+)\]$", re.M)


class CheckAllTargets(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-all-targets-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def check(self, path: str, *extra: str) -> "tuple[int, str]":
        assert self._exe
        done = subprocess.run([self._exe, "افحص", path, "--مكتبة", LIBRARY, "--كل_الأهداف", *extra],
                              capture_output=True, timeout=TIMEOUT)
        return done.returncode, done.stderr.decode("utf-8", "replace")

    def summary(self, err: str) -> "dict[str, str]":
        return dict(SUMMARY.findall(err))

    def package(self, name: str, targets: str, main: str) -> str:
        assert self._tmp
        root = os.path.join(self._tmp.name, name)
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "عين.حزمة"), "w", encoding="utf-8") as handle:
            handle.write('اسم = "%s"\nأهداف = "%s"\n' % (name, targets))
        path = os.path.join(root, "main.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(main)
        return path

    def test_every_built_in_row_in_order(self) -> None:
        rc, err = self.check(HELLO)
        self.assertEqual(rc, 0, err)
        self.assertEqual(HEADER.findall(err), BUILT_IN)
        self.assertEqual(self.summary(err), {row: "تمام" for row in BUILT_IN})

    def test_the_failing_rows_are_exactly_the_target_ones(self) -> None:
        rc, err = self.check(os.path.join(GOLDENS, "12_مش_مدعوم_موصولة.عين"))
        self.assertEqual(rc, 1, err)
        failed = {row for row, state in self.summary(err).items() if state == "فيه أغلاط"}
        # الآلة مش أرم٦٤ على صفوف ٣٢ بت كمان (M13)، وعلى ريسك٦٤ (ق-١٠)، وعلى واسم٦٤ (آلة واسم بعرض ٨).
        self.assertEqual(failed, {"x64", "لينكس-x64", "سي-لينكس-x64", *ROWS_32, "ريسك٦٤", "عويس-x64", "واسم٦٤"})
        # كل غلط تحت الهدف بتاعه.
        self.assertIn("[x64]\n", err)
        self.assertEqual(err.count("مش متاحة على الهدف ده (x64)"), 1)

    def test_the_package_list_decides_the_passes(self) -> None:
        main = self.package("قايمة_الحزمة", "arm64 لينكس-x64", 'دالة ابدأ() { اطبع("أهلا") }\n')
        rc, err = self.check(main)
        self.assertEqual(rc, 0, err)
        self.assertEqual(HEADER.findall(err), ["arm64", "لينكس-x64"])

    def test_build_checks_everything_then_builds_one(self) -> None:
        assert self._exe and self._tmp
        main = self.package("ابني_الكل", "arm64 x64",
                            'هات هدف\ndالة ابدأ() {\n    لو هدف.الآلة == هدف.آلة.س٦٤ { @مش_مدعوم("لسه") }\n'
                            '    اطبع("أهلا")\n}\n'.replace("dالة", "دالة"))
        out = os.path.join(self._tmp.name, "ابني_الكل.exe")
        done = subprocess.run([self._exe, "ابني", main, "--مكتبة", LIBRARY, "--كل_الأهداف", "--ناتج", out],
                              capture_output=True, timeout=TIMEOUT)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertFalse(os.path.exists(out), "البناء كمّل رغم إن فحص x64 وقع")
        self.assertEqual(self.summary(err), {"arm64": "تمام", "x64": "فيه أغلاط"})

    def test_coverage_names_the_surfaces_a_row_lacks(self) -> None:
        """على صف من غير نظام «نظام.مضيف» مالوش بديل، والملخّص بيقول كده بالاسم."""
        import shutil
        main = self.package("تغطية", "arm64 من_غير_نظام-arm64.هدف",
                            'دالة ابدأ() { }\n\n@تصدير @اسم("_start")\nدالة ابدأ_النواة() {\n    خلي س: مقاس = ١\n    _ = س\n}\n')
        shutil.copyfile(os.path.join(SHIPPED, "من_غير_نظام-arm64.هدف"),
                        os.path.join(os.path.dirname(main), "من_غير_نظام-arm64.هدف"))
        rc, err = self.check(main)
        self.assertEqual(rc, 0, err)
        sections = re.split(r"^\[(.+)\]$", err, flags=re.M)
        passes = dict(zip(sections[1::2], sections[2::2]))
        self.assertEqual(list(passes), ["arm64", "من_غير_نظام-arm64"])
        self.assertNotIn("السطوح المش متاحة", passes["arm64"])
        self.assertIn("  السطوح المش متاحة هنا: نظام.مضيف", passes["من_غير_نظام-arm64"])

    def test_an_unknown_name_in_the_list_is_refused(self) -> None:
        main = self.package("اسم_غلط", "arm64 طير", 'دالة ابدأ() { }\n')
        rc, err = self.check(main)
        self.assertEqual(rc, 2, err)
        self.assertIn("«طير» في «أهداف» مش هدف معروف", err)

    def test_the_corpus_refuses_only_the_known_target_set(self) -> None:
        entries = []
        for name in sorted(os.listdir(PROGRAMS)):
            path = os.path.join(PROGRAMS, name)
            if name.endswith(".عين"):
                entries.append((name[: -len(".عين")], path))
            elif os.path.isdir(path):
                for main in ("main.عين", "ابدأ.عين"):
                    if os.path.isfile(os.path.join(path, main)):
                        entries.append((name, os.path.join(path, main)))
        self.assertGreater(len(entries), 50)
        partial = {}
        for name, path in entries:
            rc, err = self.check(path)
            summary = self.summary(err)
            self.assertEqual(set(summary), set(BUILT_IN), "%s: الملخّص ناقص صفوف:\n%s" % (name, err[-1500:]))
            failed = {row for row, state in summary.items() if state == "فيه أغلاط"}
            self.assertEqual(rc, 1 if failed else 0, name)
            if failed and failed != set(BUILT_IN):
                partial[name] = failed
        self.assertEqual(partial, KNOWN_TARGET_REFUSALS)


if __name__ == "__main__":
    unittest.main()
