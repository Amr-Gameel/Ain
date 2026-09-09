"""Golden programs for closures -- compiled and run by the **stage-1** compiler.

``مترجم/اختبارات/إغلاقات/`` holds programs for the functions that take their
environment (Part 4 §9): closure literals that capture by reference, ``ياخد``
for capture by value, calling a closure, passing one to a function, and every
way a frame-bound closure must be refused when it tries to escape.

Stage 0 is frozen at the عين-٠ subset and rejects ``ياخد`` outright, so the
differential tests that compare the two stages -- lexer, parser, types, checker,
end-to-end -- skip that directory (exactly as they skip ``صفات/``), and this
module is what covers it instead:

* every program is built with ``عين١`` (itself built from source by stage 0),
* run, and its stdout / exit code compared against the header inside the file,
* or, for a program whose header is ``// خطأ: <code>``, compiled and its
  **diagnostic codes** compared against the header.

The header format is exactly the one in ``bootstrap/tests/programs/README.md``
and it is parsed by the same :class:`test_programs.Expectations`, so a closure
program reads like any other golden program.

The other half of the correctness argument is the fixed point:
``test_stage1_endtoend.py::test_fixed_point`` still requires عين١، عين٢ and عين٣
to be byte-identical, which is what catches a code-generation change that these
programs happen not to exercise -- and closures, unlike traits, do touch the
code generator (a capturing closure is a new value shape).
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
TESTS = os.path.join(STAGE1, "اختبارات", "إغلاقات")
#: The **stage-1** library (decision D-13): closures are outside عين-٠ too, so
#: these programs are compiled against the library that may use them.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: A floor under the exact assertion, so a shrunken corpus cannot pass silently.
MIN_PROGRAMS = 10

#: ``…: خطأ: <message>`` -- the header line of one rendered diagnostic.
_ERROR_LINE = re.compile(r": خطأ: ")


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every closure program, in listing order.

    A single ``NN_name.عين`` is one test; a directory holding ``main.عين`` is
    one test whose own package root is ``مترجم/`` (that is where ``عين.حزمة``
    lives).
    """
    found: list[tuple[str, str]] = []
    if not os.path.isdir(TESTS):
        return found
    for name in sorted(os.listdir(TESTS)):
        path = os.path.join(TESTS, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((os.path.splitext(name)[0], path))
        elif os.path.isdir(path):
            for extension in SOURCE_EXTENSIONS:
                entry = os.path.join(path, "main" + extension)
                if os.path.isfile(entry):
                    found.append((name, entry))
                    break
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


#: The checker's messages, by the ``Diagnostic.code`` they carry.  The stage-1
#: driver renders the Arabic text only, so a golden ``// خطأ: <code>`` is
#: matched through this table.  Every entry is a **prefix** of the rendered
#: message after ``خطأ: ``; they are all distinct.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("closure-escapes", "الدالة اللي بتاخد بيئتها بالمرجع ما تقدرش تهرب"),
    ("closure-not-a-pointer", "الدالة اللي بتاخد بيئتها مش مؤشر دالة"),
    ("cannot-infer", "مش عارف أستنتج "),
    ("unknown-identifier", "مش عارف الاسم "),
    ("unimplemented", ": لسه ما اتعملش"),
    ("stage1-feature", ": ده من المرحلة ١"),
]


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


class Stage1Closures(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-closures-")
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

    def test_corpus_is_there(self) -> None:
        """A shrunken corpus is a failure, not a pass."""
        self.assertGreaterEqual(len(discover()), MIN_PROGRAMS)

    def test_stage0_still_refuses(self) -> None:
        """``ياخد`` is a stage-1 keyword: stage 0 must keep refusing it.

        This is the other side of the differential skip -- the directory is
        skipped there because stage 0 genuinely cannot read it, and that has
        to stay true rather than become a silent divergence.
        """
        entry = os.path.join(TESTS, "04_ياخد_بالقيمة.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج «ياخد»")
        assert self._tmp
        out_path = os.path.join(self._tmp.name, "stage0.exe")
        ok, text = stage0_build(entry, out_path)
        self.assertFalse(ok, "المرحلة صفر المفروض ترفض «ياخد»")
        self.assertIn("المرحلة ١", text)

    def test_closure_programs(self) -> None:
        assert self._tmp
        programs = discover()
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for name, entry in programs:
            expect = Expectations(entry)
            if expect.skip:
                continue
            out_path = os.path.join(self._tmp.name, f"{len(failed)}_{compiled}.exe")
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
            run = subprocess.run(
                [out_path], capture_output=True, timeout=RUN_TIMEOUT
            )
            ran += 1
            got = normalize(run.stdout.decode("utf-8", "replace"))
            if got != expect.stdout:
                failed.append((name, f"الخرج: {got} مقابل {expect.stdout}"))
            elif run.returncode != expect.exit_code:
                failed.append(
                    (name, f"كود الخروج {run.returncode} مش {expect.exit_code}")
                )

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[إغلاقات] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")


if __name__ == "__main__":
    unittest.main()
