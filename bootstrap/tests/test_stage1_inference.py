"""Golden programs for the last three things ``٠٥ §13`` was waiting on.

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``استنتاج``
    Part 4 §9 promises that a function literal's parameter types "are inferred
    from the call site or from the assignment target when they are left out",
    and §13 of chapter 5 opens with ``خلي اضرب = دالة(س) = س * عامل`` -- bound
    to a ``خلي`` with no expected type at all, so neither source applies and
    the **body** has to be the third one.  Alongside it: ``أي دالة(…): ت`` and
    ``أي صفة`` in return position (Part 4 §7 and §9 -- an *opaque* type, read
    backwards out of the body and hidden from the caller, which is what lets a
    closure be returned), and ``دالة(أ): ب`` as a **bound** on a type parameter
    (Part 4 §8), which both accepts a capturing closure where a function
    pointer would not and hands the literal its parameter and return types.

    ``05_مقطع_١٣`` is chapter 5 §13 itself, byte for byte on the output the
    specification writes under it.

The three features share one mechanism that did not exist before: **checking a
function body inside another function body**.  The queue in ``مدقق.عين`` runs
bodies one after another because ``افحص_جسم`` resets the whole per-body state;
``افحص_جسم_متداخل`` moves that state aside and puts it back, so a closure's
call function (or an ``أي``-returning function) can be checked *at the point
it is created*, which is the only place its type is still wanted.

Stage 0 is frozen at عين-٠ and rejects all of it, so the differential tests
that compare the two stages skip this directory the same way they already skip
``صفات``, ``إغلاقات``, ``اشتقاق`` and the rest.  :class:`Stage0StillRefuses` is
the other half of that skip: it asserts the refusal really happens, so "stage 0
cannot read these" stays a checked fact rather than a silent divergence the day
stage 0 learns the syntax.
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
SUITE = "استنتاج"
FLOOR = 9
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("cannot-infer", "مش عارف أستنتج "),
    ("bound-not-callable", "ما ينفعش يتنادى بالشكل"),
    ("recursive-inference", "بيلف على نفسه"),
    ("trait-not-implemented", " ده مش بيطبّق "),
    ("closure-escapes", "الدالة اللي بتاخد بيئتها بالمرجع ما تقدرش تهرب"),
    ("closure-not-a-pointer", "الدالة اللي بتاخد بيئتها مش مؤشر دالة"),
    ("type mismatch", "(type mismatch)"),
    ("unknown-identifier", "مش عارف الاسم "),
    ("unimplemented", ": لسه ما اتعملش"),
    ("wrong-type-arg-count", " نوع، وانت مديها "),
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


class Stage1Inference(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``استنتاج``."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-inference-")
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

    def test_inference_programs(self) -> None:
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

    def test_the_chapter_5_sample_is_verbatim(self) -> None:
        """``05_مقطع_١٣`` really is §13's program, and its output is §13's.

        The point of that golden is that the *specification's own* sample runs,
        so it is worth checking it did not drift into an easier program: the
        four output lines are the four the chapter prints, and the three
        features are all still in the source.
        """
        entry = os.path.join(TESTS, SUITE, "05_مقطع_١٣.عين")
        self.assertTrue(os.path.isfile(entry), "مفيش برنامج المقطع ١٣")
        with open(entry, "r", encoding="utf-8") as handle:
            text = handle.read()
        expect = Expectations(entry)
        self.assertEqual(expect.stdout, ["20 7", "18 14", "11 12", "-4"])
        # الحد العام، والنوع المعتّم، والمعامل من غير نوع — التلاتة.
        self.assertIn("[د: دالة(ص٦٤): ص٦٤]", text)
        self.assertIn("أي دالة(): ص٦٤", text)
        self.assertIn("خلي اضرب = دالة(س) = س * عامل", text)


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``استنتاج`` is excluded from the stage-0/stage-1 comparisons because stage 0
    cannot compile it.  If stage 0 ever learned any of this, that exclusion
    would silently become a divergence nobody checks, so the refusal is
    asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-infer-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_inferring_a_parameter_from_the_body(self) -> None:
        """عين-٠ has no capture at all, so ``س * عامل`` cannot even be read."""
        text = self.refuse(
            "دالة ابدأ() {\n"
            "    خلي عامل = ٣\n"
            "    خلي اضرب = دالة(س) = س * عامل\n"
            "    اطبع(\"{اضرب(٤)}\")\n"
            "}\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")

    def test_stage0_refuses_an_opaque_return_type(self) -> None:
        """``أي`` is outside عين-٠ entirely (Part 6 §2)."""
        text = self.refuse(
            "دالة اعمل(ب: ص٦٤): أي دالة(): ص٦٤ {\n"
            "    حط ع = ب\n"
            "    رجّع دالة(): ص٦٤ ياخد(ع) { ع += ١؛ رجّع ع }\n"
            "}\n"
            "دالة ابدأ() { حط ف = اعمل(١) ؛ اطبع(\"{ف()}\") }\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")

    def test_stage0_refuses_a_function_shaped_bound(self) -> None:
        """Bounds need traits, and عين-٠ has none (Part 6 §2)."""
        text = self.refuse(
            "دالة اشتغل[د: دالة(ص٦٤): ص٦٤](ف: د): ص٦٤ = ف(١)\n"
            "دالة ابدأ() { اطبع(\"{اشتغل(دالة(س: ص٦٤): ص٦٤ = س)}\") }\n"
        )
        self.assertTrue(text.strip(), "المرحلة صفر رفضت من غير رسالة")


if __name__ == "__main__":
    unittest.main()
