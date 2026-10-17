"""Golden programs for M6's two big features -- run by the **stage-1** compiler.

``مترجم/اختبارات/كائنات/`` holds trait objects (``&أي صفة``: the fat pointer and
the per-(type, trait) vtable, Part 4 §1.2 and §7) and ``مترجم/اختبارات/أزواج/``
holds tuples (``(أ، ب)``, ``.٠``, destructuring and tuple patterns, Part 4 §1.2
and §11).  Stage 0 is frozen at the عين-٠ subset and parses neither, so the
differential tests that compare the two stages -- lexer, parser, types, checker,
end-to-end -- skip both directories, exactly as they already skip ``صفات`` and
``إغلاقات``.  This module is what covers them instead:

* every program is built with ``عين١`` (itself built from source by stage 0),
* run, and its stdout / exit code compared against the header inside the file,
* or, for a program whose header is ``// خطأ: <code>``, compiled and its
  **diagnostic codes** compared against the header.

:class:`Stage0StillRefuses` is the other half of the skip: it asserts that stage
0 really does reject a trait object and a tuple, so "stage 0 cannot read these"
stays a checked fact rather than becoming a silent divergence the day stage 0
learns the syntax.

The header format is exactly the one in ``bootstrap/tests/programs/README.md``
and it is parsed by the same :class:`test_programs.Expectations`.

The other half of the correctness argument is the fixed point:
``test_stage1_endtoend.py::test_fixed_point`` still requires عين١، عين٢ and عين٣
to be byte-identical, which is what catches a code-generation change that these
programs happen not to exercise.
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
#: The directories this module owns, and the floor under each one's size so a
#: shrunken corpus is a failure rather than a pass.
SUITES: list[tuple[str, int]] = [("كائنات", 11), ("أزواج", 10)]
#: The **stage-1** library (decision D-13): ``bootstrap/مكتبة٠`` is frozen at the
#: عين-٠ subset, and these programs are built by stage 1.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: ``…: خطأ: <message>`` -- the header line of one rendered diagnostic.
_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  The stage-1
#: driver renders the Arabic message only, so a golden ``// خطأ: <code>`` is
#: matched through this table.  Every entry is a **prefix-free** substring of
#: the rendered message after ``خطأ: ``.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("not-object-safe", " مش صالحة ككائن: "),
    ("no-such-method", " ده مفيهوش دالة اسمها "),
    ("no-such-field", " ده مفيهوش حقل اسمه "),
    ("wrong-arg-count", " وانت مديها "),
    ("type-mismatch", "النوع مش مظبوط"),
    ("unimplemented", ": لسه ما اتعملش"),
]


def discover(suite: str) -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in one suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, suite)
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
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


class Stage1ObjectsAndTuples(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-m6-")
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

    def run_suite(self, suite: str, floor: int) -> None:
        assert self._tmp
        programs = discover(suite)
        self.assertGreaterEqual(len(programs), floor, f"{suite}: الحزمة اتصغّرت")
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for name, entry in programs:
            expect = Expectations(entry)
            if expect.skip:
                continue
            out_path = os.path.join(
                self._tmp.name, f"{suite}_{len(failed)}_{compiled}.exe"
            )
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
            f"\n[{suite}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")

    def test_trait_object_programs(self) -> None:
        self.run_suite(*SUITES[0])

    def test_tuple_programs(self) -> None:
        self.run_suite(*SUITES[1])


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``كائنات`` and ``أزواج`` are excluded from the stage-0/stage-1 comparisons
    because stage 0 cannot read them at all.  If stage 0 ever learned either
    syntax, that exclusion would silently become a divergence nobody checks, so
    the refusal is asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_trait_objects(self) -> None:
        text = self.refuse(
            "صفة موصوف { دالة وصف(ده): نص }\n"
            "دالة خد(س: &أي موصوف) { }\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_tuple_values(self) -> None:
        text = self.refuse("دالة ابدأ() {\n    خلي ز = (١، ٢)\n    _ = ز.٠\n}\n")
        self.assertIn("الأزواج", text)

    def test_stage0_refuses_destructuring(self) -> None:
        text = self.refuse("دالة ابدأ() {\n    خلي (س، ص) = (١، ٢)\n}\n")
        self.assertIn("تفكيك القيم", text)

    def test_stage0_refuses_tuple_types(self) -> None:
        text = self.refuse("دالة ف(): (ص٦٤، ص٦٤) { رجّع (١، ٢) }\nدالة ابدأ() { }\n")
        self.assertIn("الأزواج", text)


if __name__ == "__main__":
    unittest.main()
