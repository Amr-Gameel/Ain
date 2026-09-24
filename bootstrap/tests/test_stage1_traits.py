"""Golden programs for traits -- compiled and run by the **stage-1** compiler.

``مترجم/اختبارات/صفات/`` holds the first programs in the project that stage 0
cannot read at all: ``صفة`` declarations, ``طبّق صفة على``, generic bounds and
``أي صفة`` (Part 4 §7 and §8).  Stage 0 is frozen at the عين-٠ subset, so the
differential tests that compare the two stages -- lexer, parser, types, checker,
end-to-end -- skip that directory, and this module is what covers it instead:

* every program is built with ``عين١`` (itself built from source by stage 0),
* run, and its stdout / exit code compared against the header inside the file,
* or, for a program whose header is ``// خطأ: <code>``, compiled and its
  **diagnostic codes** compared against the header.

The header format is exactly the one in ``bootstrap/tests/programs/README.md``
and it is parsed by the same :class:`test_programs.Expectations`, so a trait
program reads like any other golden program.

The other half of the correctness argument for traits is the fixed point:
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
TESTS = os.path.join(STAGE1, "اختبارات", "صفات")
#: The **stage-1** library (decision D-13).  ``bootstrap/مكتبة٠`` is frozen at
#: the عين-٠ subset and cannot hold a single ``صفة``; the prelude traits these
#: programs exercise live in ``مكتبة/``.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: A floor under the exact assertion, so a shrunken corpus cannot pass silently.
MIN_PROGRAMS = 10

#: ``…: خطأ: <message>`` -- the header line of one rendered diagnostic.  The
#: stage-1 driver prints the Arabic message, not the code, so the codes are
#: matched by looking the message up: see :func:`codes_in`.
_ERROR_LINE = re.compile(r": خطأ: ")


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every trait program, in listing order.

    A single ``NN_name.عين`` is one test; a directory holding ``main.عين`` is
    one test whose own package root is ``مترجم/`` (that is where ``عين.حزمة``
    lives), which is what the orphan-rule program needs -- it must import the
    trait and the type from another module.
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


#: The checker's trait messages, by the ``Diagnostic.code`` they carry.  The
#: stage-1 driver renders the Arabic text only, so a golden ``// خطأ: <code>``
#: is matched through this table.  Every entry is a **prefix** of the rendered
#: message after ``خطأ: ``; they are all distinct.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("trait-not-implemented", " ده مش بيطبّق "),
    ("missing-trait-method", "التطبيق ده ناقصه من "),
    ("missing-assoc-type", "التطبيق ده ناقصه النوع المرتبط "),
    ("not-a-trait-member", " مش عضو في الصفة "),
    ("not-a-trait", " مش صفة"),
    ("orphan-rule", "مينفعش تطبّق "),
    ("duplicate-impl", " متطبّقة على "),
    ("not-object-safe", " مش صالحة ككائن: "),
    ("trait-signature-mismatch", " مش زي تعريفها في "),
    ("unimplemented", ": لسه ما اتعملش"),
    ("supertrait-missing", "، والصفة دي أمها"),
    ("any-trait-position", "«أي صفة» بتتكتب في معامل"),
    # التنضيف والنقل (٠٤ §١٣٫٢)
    ("use-after-move", " اتستخدم بعد ما اتنقل"),
    ("move-in-loop", " بيتنقل جوّه لفة"),
    ("discarded-owned-value", "القيمة دي بتتنضف ومحدش ماسكها"),
    ("owned-field-without-cleanup", " جوّاه قيمة بتتنضف، وهو نفسه ما بيطبّقش "),
    ("move-out-of-place", "مينفعش تنقل قيمة بتتنضف من جوّه مكان"),
    ("owned-capture", " بالقيمة: قيمته بتتنضف، والإغلاق مالوش"),
    # الملكية في المكتبة: «@لازم» بترفض نوع مملوك بالاسم (قاموس.جيب، ومفتاح القاموس)
    ("compile-time-assert", " (static assert)"),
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


class Stage1Traits(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-traits-")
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

    def test_trait_programs(self) -> None:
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
            f"\n[صفات] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")


if __name__ == "__main__":
    unittest.main()
