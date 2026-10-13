"""Golden programs for the thread marker traits (``مترجم/خطة-الخيوط.md`` §1.5, W-7).

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler against
the **stage-1 library** ``مكتبة/``:

``علامات``
    ``مبعوت`` / ``مشترك`` / ``مستقل`` are computed from a type's structure
    (scalars, strings, arrays, structs, unions, closure environments), overridden
    by ``على مسؤوليتي طبّق مبعوت على ت { }`` whose own bounds are checked on the
    type arguments (M1), inherited by trait objects of a trait that requires the
    marker (M2), and refused with a message naming the offending component (M3).

Stage 0 is frozen at عين-٠ and cannot parse ``على مسؤوليتي طبّق``, so the
comparisons that pit the two stages against each other skip this directory;
:class:`Stage0StillRefuses` keeps that skip justified.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

from test_programs import (  # noqa: E402
    Expectations,
    can_run,
    normalize,
)

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات")
#: The directory this module owns, and the floor under its size so a shrunken
#: corpus is a failure rather than a pass.
SUITE = "علامات"
FLOOR = 16
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("parent-marker-missing", " بتطلبها من كل اللي بيطبّقها"),
    ("not-thread-safe", " مش «مبعوت»"),
    ("not-thread-safe", " مش «مشترك»"),
    ("not-thread-safe", " مش «مستقل»"),
    ("bad-marker-impl", " بالإيد محتاج «على مسؤوليتي»"),
    ("bad-marker-impl", "«مستقل» ما بتتطبّقش بالإيد"),
    ("bad-marker-impl", "«على مسؤوليتي» قبل «طبّق»"),
    ("type mismatch", "النوع مش مظبوط"),
]


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in the suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, SUITE)
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((os.path.splitext(name)[0], path))
    return found


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    """Compile with stage 0.  ``(succeeded, rendered diagnostics)``."""
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def codes_in(stderr: str) -> list[str]:
    """The diagnostic codes the stage-1 compiler reported, in order."""
    codes: list[str] = []
    for line in stderr.replace("\r\n", "\n").split("\n"):
        if not _ERROR_LINE.search(line) and not line.startswith("خطأ: "):
            continue
        for code, needle in MESSAGE_CODES:
            if needle in line:
                codes.append(code)
                break
        else:
            codes.append("?")
    return codes


class Stage1Markers(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``علامات``."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-markers-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )

    def test_marker_programs(self) -> None:
        assert self._tmp
        programs = discover()
        self.assertGreaterEqual(len(programs), FLOOR, f"{SUITE}: الحزمة اتصغّرت")
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for index, (name, entry) in enumerate(programs):
            expect = Expectations(entry)
            if expect.skip:
                continue
            out_path = os.path.join(self._tmp.name, f"{SUITE}_{index}.exe")
            done = self.stage1_build(entry, out_path)
            stderr = done.stderr.decode("utf-8", "replace")

            if expect.errors:
                got = codes_in(stderr)
                if got != expect.errors:
                    failed.append((name, f"الأكواد: {got} مقابل {expect.errors}"))
                else:
                    compiled += 1
                continue

            if done.returncode != 0 or not os.path.isfile(out_path):
                failed.append((name, f"ما اترجمش: {stderr[:400]}"))
                continue
            compiled += 1
            if not can_run():
                continue
            run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
            ran += 1
            got_out = normalize(run.stdout.decode("utf-8", "replace"))
            if got_out != expect.stdout:
                failed.append((name, f"الخرج: {got_out} مقابل {expect.stdout}"))
            elif run.returncode != expect.exit_code:
                failed.append(
                    (name, f"كود الخروج {run.returncode} مش {expect.exit_code}")
                )

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[{SUITE}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")


class WaitsInInterrupt(unittest.TestCase):
    """H1 (خطة-الخيوط.md §2): an ``@نداء(مقاطعة)`` handler must not reach an ``@بيستنى``
    function through resolved calls.  ``@بيستنى`` is library-only, so the test adds a
    module to a copy of ``مكتبة/``."""

    LIBRARY_MODULE = ("@بيستنى\nعام دالة نام_لحد_إشارة() { }\n\n"
                      "عام دالة وسيط() { نام_لحد_إشارة() }\nعام دالة مش_بيستنى() { }\n")
    PROGRAM = ("هات تجربة_استنى\n\n@نداء(مقاطعة)\nدالة معالج() {\n    تجربة_استنى.وسيط()\n}\n\n"
               "@نداء(مقاطعة)\nدالة معالج_سليم() {\n    تجربة_استنى.مش_بيستنى()\n}\n\n"
               "@تصدير @اسم(\"_start\")\nدالة ابدأ_النواة() {\n    على مسؤوليتي {\n"
               "        خلي أ = معالج زي مقاس\n        خلي ب = معالج_سليم زي مقاس\n    }\n"
               "    تجربة_استنى.نام_لحد_إشارة()\n    لف { }\n}\n")

    def test_a_handler_reaching_a_waiting_function_is_refused(self) -> None:
        import shutil
        with tempfile.TemporaryDirectory(prefix="ain-h1-") as tmp:
            exe = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            self.assertTrue(ok, text[:2000])
            library = os.path.join(tmp, "مكتبة")
            shutil.copytree(LIBRARY, library)
            with open(os.path.join(library, "تجربة_استنى.عين"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(self.LIBRARY_MODULE)
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(self.PROGRAM)
            done = subprocess.run([exe, "ابني", entry, "--مكتبة", library, "--من_غير_نظام",
                                   "--ناتج", os.path.join(tmp, "o.exe")], capture_output=True, timeout=BUILD_TIMEOUT)
            err = done.stderr.decode("utf-8", "replace")
            self.assertEqual(done.returncode, 1, err)
            errors = [ln for ln in err.splitlines() if ": خطأ: " in ln]
            self.assertEqual(len(errors), 1, err)
            self.assertIn(":4:6: خطأ: معالج المقاطعة ده بيوصل لـ«نام_لحد_إشارة» — وهي بتستنى", errors[0])
            user = os.path.join(tmp, "مستخدم.عين")
            with open(user, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("@بيستنى\nدالة س() { }\nدالة ابدأ() { س() }\n")
            done = subprocess.run([exe, "افحص", user, "--مكتبة", library], capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertIn("«@بيستنى» مسموحة في المكتبة بس", done.stderr.decode("utf-8", "replace"))


class SilentCopyOfSync(unittest.TestCase):
    """M3ب: capturing a sync object by value warns (and still builds)."""

    def test_copying_a_sync_object_warns_once(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-m3b-") as tmp:
            exe = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            self.assertTrue(ok, text[:2000])
            entry = os.path.join(TESTS, SUITE, "05_نسخ_كائن_تزامن.عين")
            done = subprocess.run([exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", os.path.join(tmp, "o.exe")],
                                  capture_output=True, timeout=BUILD_TIMEOUT)
            err = done.stderr.decode("utf-8", "replace")
            self.assertEqual(done.returncode, 0, err)
            warnings = [ln for ln in err.splitlines() if ": تحذير: " in ln]
            self.assertEqual(len(warnings), 1, err)
            self.assertIn("بيتنسخ هنا — والنسخة كائن تزامن تاني مستقل", warnings[0])

    def warnings_of(self, exe: str, tmp: str, name: str) -> "list[str]":
        entry = os.path.join(TESTS, SUITE, name)
        done = subprocess.run([exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", os.path.join(tmp, "o.exe")],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 0, err)
        # «ملف:سطر:عمود: تحذير: نص» ← «سطر:عمود نص»، والسطر محسوب من أول «دالة ابدأ» عشان رأس الملف ما يفرقش.
        with open(entry, encoding="utf-8") as handle:
            start = next(i for i, line in enumerate(handle, 1) if line.startswith("دالة ابدأ"))
        out = []
        for line in err.splitlines():
            if ": تحذير: " not in line:
                continue
            where, text = line.split(": تحذير: ", 1)
            row, column = where.rsplit(":", 2)[1:]
            out.append("%d:%s %s" % (int(row) - start, column, text))
        return out

    def test_assignment_binding_and_by_value_argument_warn(self) -> None:
        """M3ب on the other two copies the plan names: every copy of a **place** warns, exactly there."""
        copy = " بيتنسخ هنا — والنسخة كائن تزامن تاني مستقل"
        atom = "«%s» نوعه «ذريات.ذري[ص٦٤]»" + copy
        with tempfile.TemporaryDirectory(prefix="ain-m3b-") as tmp:
            exe = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            self.assertTrue(ok, text[:2000])
            self.assertEqual(self.warnings_of(exe, tmp, "06_نسخ_بالإسناد_وبالمعامل.عين"), [
                "2:15 " + atom % "المجموع",      # حط نسخة = المجموع
                "4:34 " + atom % "المجموع",      # حط تانية: ذرّي = المجموع
                "5:13 " + atom % "المجموع",      # تانية = المجموع
                "6:21 " + atom % "المجموع",      # بالقيمة(المجموع)
                "9:18 " + atom % "ح.عداد",       # خلي من_حقل = ح.عدّاد
                "10:18 " + atom % "عام_",        # خلي من_عام = عام_
                "11:21 " + atom % "ح.عداد",      # بالقيمة(ح.عدّاد)
                "14:20 «قفلي» نوعه «خيوط.قفل[ص٦٤]»" + copy,
            ])
            # اللي في المجلد من غير نسخ ما بيحذّرش: المرجع والقيمة الجديدة والنوع العادي.
            self.assertEqual(self.warnings_of(exe, tmp, "01_تركيبي.عين"), [])
            self.assertEqual(self.warnings_of(exe, tmp, "03_أنواع_التزامن.عين"), [])
            self.assertEqual(self.warnings_of(exe, tmp, "04_صفة_أم.عين"), [])


class Stage0StillRefuses(unittest.TestCase):
    """``علامات`` is excluded from the stage-0/stage-1 comparisons because stage 0
    cannot parse ``على مسؤوليتي طبّق``; the refusal is asserted, not assumed."""

    def test_stage0_refuses_an_unsafe_impl(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-marker-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write("نوع خلية { س: ص٦٤ }\n"
                             "على مسؤوليتي طبّق مبعوت على خلية { }\n"
                             "دالة ابدأ() { }\n")
            ok, _ = stage0_build(entry, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت «على مسؤوليتي طبّق»")


if __name__ == "__main__":
    unittest.main()
