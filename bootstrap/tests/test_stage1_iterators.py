"""Golden programs for the iterator adaptors and for ``عين اختبر``.

Two directories under ``مترجم/اختبارات/``, both run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``مكرّرات``
    Chapter 5 §21 -- ``حوّل`` / ``صفّي`` / ``راكم`` / ``لمّ`` on the ``لفّاف``
    trait.  ``راكم`` and ``لمّ`` are ordinary default methods; ``حوّل`` and
    ``صفّي`` return **lazy** adaptor types (``لفّاف_حوّل``, ``لفّاف_صفّي``)
    that hold the previous iterator and a function pointer, and pull one
    element at a time -- ``02_حوّل_وصفّي`` filters an *endless* counter, so a
    non-lazy implementation would hang rather than fail.  All four take ``ده``
    **by value**, which is why §21 can walk the same ``زوجي`` four times.

    ``03_مقطع_٢١`` is §21 itself, byte for byte on the output the chapter
    prints under it.

``اختبر``
    Part 4 §19 (``الدوال المتعلّم عليها @اختبار بيلمّها عين اختبر``) and §23,
    whose sample is a *test file*: it has no ``ابدأ`` and the output written
    under it is what the runner prints.  These are run with the verb, not with
    ``ابني``: the driver appends a generated ``ابدأ`` to the root file **in
    memory**, builds once, and then runs the image once per test -- ``اتأكد``
    and ``وقّف`` are traps that call ``ExitProcess(3)`` without unwinding
    (Part 4 §4), so one process per test is the only way a failing test does
    not take the rest with it.  ``02_فيهم_واقع`` is the proof: two tests trap,
    the two around them still run, and the verb exits 1.

The compiler change behind ``مكرّرات`` is small and precise: associated types
now enter the substitution ``استنتج_الوسائط`` builds, so ``عنصر`` resolves in a
**parameter** of a generic default method (``ف: دالة(عنصر): ب``) and not only
in its return type; and a parameter whose written type is a function pointer
hands the function literal its already-resolved parameter types while leaving
the still-unresolved ones to body inference.

Stage 0 is frozen at عين-٠ and rejects all of it -- traits, associated types,
``@اختبار`` -- so the differential tests that compare the two stages skip these
two directories the same way they already skip ``صفات`` and ``استنتاج``.
:class:`Stage0StillRefuses` is the other half of that skip: it asserts the
refusal really happens, so "stage 0 cannot read these" stays a checked fact.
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
#: The two directories this module owns, and the floor under each so a shrunken
#: corpus is a failure rather than a pass.
SUITE = "مكرّرات"
FLOOR = 5
TEST_SUITE = "اختبر"
TEST_FLOOR = 3
#: The **stage-1** library (decision D-13): the prelude traits live only here,
#: and so does ``فيض[ت]`` as a pair.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 60.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("cannot-infer", "مش عارف أستنتج "),
    ("trait-not-implemented", " ده مش بيطبّق "),
    ("no-such-method", " مفيهوش دالة اسمها "),
    ("type mismatch", "(type mismatch)"),
    ("unknown-identifier", "مش عارف الاسم "),
    ("unimplemented", ": لسه ما اتعملش"),
    ("pair-binding-needs-map", "مش بينفع غير مع قاموس"),
    ("wrong-arg-count", "«التفكيك» بتاخد "),
]


def discover(suite: str) -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in a suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, suite)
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


class Stage1Iterators(unittest.TestCase):
    """Builds ``عين١`` once, then runs both suites with it."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-iterators-")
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

    def test_iterator_programs(self) -> None:
        assert self._tmp
        programs = discover(SUITE)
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

    def test_the_test_verb(self) -> None:
        """``عين اختبر`` on each file in ``اختبر``: its stdout and its code.

        There is no ``ابني`` step here on purpose -- these files have no
        ``ابدأ``, so the verb is the only thing that can build them, and what it
        prints *is* the expectation.
        """
        assert self._exe
        programs = discover(TEST_SUITE)
        self.assertGreaterEqual(
            len(programs), TEST_FLOOR, f"{TEST_SUITE}: الحزمة اتصغّرت"
        )
        if not can_run():
            self.skipTest("«اختبر» بيشغّل الصورة، وده محتاج ويندوز arm64")
        ok = 0
        failed: list[tuple[str, str]] = []
        for name, entry in programs:
            expect = Expectations(entry)
            if expect.skip:
                continue
            done = subprocess.run(
                [self._exe, "اختبر", entry, "--مكتبة", LIBRARY],
                capture_output=True,
                timeout=BUILD_TIMEOUT + RUN_TIMEOUT,
            )
            got = normalize(done.stdout.decode("utf-8", "replace"))
            if got != expect.stdout:
                stderr = done.stderr.decode("utf-8", "replace")
                failed.append(
                    (name, f"الخرج: {got} مقابل {expect.stdout} — {stderr[:300]}")
                )
            elif done.returncode != expect.exit_code:
                failed.append(
                    (name, f"كود الخروج {done.returncode} مش {expect.exit_code}")
                )
            else:
                ok += 1

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(f"\n[{TEST_SUITE}] ملفات: {len(programs)}، تمام: {ok}، وقعت: {len(failed)}")
        self.assertEqual(failed, [], f"\n{report}")

    def test_the_chapter_5_sample_is_verbatim(self) -> None:
        """``03_مقطع_٢١`` really is §21's program, and its output is §21's.

        The point of that golden is that the *specification's own* sample runs,
        so it is worth checking it did not drift into an easier program: the
        four output lines are the four the chapter prints -- trailing space and
        all -- and all four adaptors are still called on the same iterator.
        """
        entry = os.path.join(TESTS, SUITE, "03_مقطع_٢١.عين")
        self.assertTrue(os.path.isfile(entry), "مفيش برنامج المقطع ٢١")
        with open(entry, "r", encoding="utf-8") as handle:
            text = handle.read()
        expect = Expectations(entry)
        self.assertEqual(expect.stdout, ["0 2 4 6 8 ", "16 36 64 ", "20", "5 8"])
        self.assertIn("زوجي.حوّل(دالة(س) = س * س).صفّي(دالة(س) = س > ١٠)", text)
        self.assertIn("زوجي.راكم(٠، دالة(مج، س) = مج + س)", text)
        self.assertIn("زوجي.لمّ(&نظام.مخصص_عمومي)", text)
        self.assertIn("لكل ي في زوجي", text)

    def test_the_chapter_5_test_file_is_verbatim(self) -> None:
        """``01_كلهم_تمام`` is §23's file, and its output is §23's three lines."""
        entry = os.path.join(TESTS, TEST_SUITE, "01_كلهم_تمام.عين")
        self.assertTrue(os.path.isfile(entry), "مفيش ملف المقطع ٢٣")
        with open(entry, "r", encoding="utf-8") as handle:
            text = handle.read()
        expect = Expectations(entry)
        self.assertEqual(
            expect.stdout,
            [
                "اختبار_الجمع … تمام",
                "اختبار_الفيضان_بيوقف … تمام",
                "٢ اختبار، ٢ تمام، ٠ مشكلة",
            ],
        )
        self.assertNotIn("دالة ابدأ(", text)
        self.assertIn("@اختبار", text)
        # ٠٤ §4 و٠٧ §1: الزوج، مش الهيكل — «.١» هي الحقل التاني.
        self.assertIn("@جمع_بفيض(٢٥٥ زي ط٨، ١).١", text)


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``مكرّرات`` and ``اختبر`` are excluded from the stage-0/stage-1 comparisons
    because stage 0 cannot compile them.  If stage 0 ever learned any of this,
    that exclusion would silently become a divergence nobody checks, so the
    refusal is asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-iter-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_the_iterator_trait(self) -> None:
        """عين-٠ has no ``صفة`` at all (Part 6 §2), so ``طبّق لفّاف على`` fails."""
        text = self.refuse(
            "نوع مدى_زوجي { حالي: ص٦٤ ، نهاية: ص٦٤ }\n"
            "طبّق لفّاف على مدى_زوجي {\n"
            "    نوع عنصر = ص٦٤\n"
            "    دالة بعده(&ده): ص٦٤؟ { رجّع مفيش }\n"
            "}\n"
            "دالة ابدأ() {\n"
            "    خلي ز = مدى_زوجي { حالي: ٠، نهاية: ٤ }\n"
            "    اطبع(\"{ز.راكم(٠، دالة(أ، ب) = أ + ب)}\")\n"
            "}\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")

    def test_stage0_refuses_the_test_attribute(self) -> None:
        """``@اختبار`` is a stage-1 attribute (Part 2 §7, Part 6 §2)."""
        text = self.refuse(
            "@اختبار\n"
            "دالة اختبار_الجمع() {\n"
            "    اتأكد(٢ + ٢ == ٤، \"٢ + ٢ لازم تساوي ٤\")\n"
            "}\n"
            "دالة ابدأ() { اختبار_الجمع() }\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")

    def test_stage0_refuses_the_overflow_pair(self) -> None:
        """``@جمع_بفيض`` gives a **struct** in عين-٠ (Part 4 §4), so ``.١``
        is not a field it has -- and pairs do not exist there either."""
        text = self.refuse(
            "دالة ابدأ() {\n"
            "    اطبع(\"{@جمع_بفيض(٢٥٥ زي ط٨، ١).١}\")\n"
            "}\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")


if __name__ == "__main__":
    unittest.main()
