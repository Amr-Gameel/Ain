"""Differential test: the *rendered diagnostics* of stage 1 against stage 0.

``test_stage1_checker`` compares the ordered list of stable ASCII diagnostic
codes, and the golden programs compare exit codes and stdout.  Neither looks at
what a message actually **says**, where it points, or what the caret underlines
-- so stage 1 could word an error differently from stage 0, or blame the wrong
span, and every other test would stay green.

This module closes that gap.  For every ``.عين`` file in the corpus it runs

* stage 0's ``افحص`` through :func:`ain.driver.front_end` and renders the bag
  with :meth:`DiagnosticBag.render_all` (source order, snippets and all), and
* stage 1's ``عين افحص <file> --مكتبة …``, whose driver renders the same bag
  through ``تشخيص.ارسم`` in the same order,

and asserts the two texts are identical line for line.  That covers, for every
diagnostic: the severity word, the Egyptian message text, the file, the line,
the column, the source line quoted underneath, the caret run, every attached
``ملحوظة``, and every related "declared here" block with its own snippet.

The one thing deliberately **not** compared is the *spelling suggestion*
note, ``= ملحوظة: قصدك «…»؟``.  Stage 0 builds it from
:func:`difflib.get_close_matches` plus two Egyptian rules
(:func:`ain.diagnostics.suggest`); stage 1 has no suggestions at all yet
(``سجل-التكامل.md`` §8.2), and porting difflib's Ratcliff/Obershelp ratio --
along with the candidate pool of every one of the 28 call sites -- is its own
piece of work.  :func:`drop_suggestions` removes exactly that one note shape
from **both** sides and nothing else; when stage 1 grows suggestions, delete
the filter and this test starts checking them too.

The corpus is the one ``test_stage1_checker`` uses -- the golden programs, the
adversarial ones (which exist precisely to produce diagnostics), the عين-٠
library and the stage-1 compiler's own 30k lines.

Building the compiler needs stage 0; *running* it needs a Windows arm64 host,
so elsewhere the test only builds it and skips the comparison.
"""

from __future__ import annotations

import io
import os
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

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 300.0

#: ``لقيمات/`` holds deliberately broken lexer fixtures, and ``صفات/`` holds
#: stage-1-only programs stage 0 rejects wholesale -- neither is a comparison.
#: ``مترجم/اختبارات/إغلاقات/`` are stage-1 closure programs: they use
#: ``ياخد`` and closures that capture, which stage 0 refuses outright.
#: Stage 1 owns them; ``test_stage1_closures.py`` is their runner.
#: ``مترجم/اختبارات/كسور/`` are stage-1 float-formatting programs: printing
#: a ``ع٦٤`` is a type error in stage 0 (``مترجم/سجل-الكسور.md``), so the
#: two checkers disagree there by construction.
#: ``مترجم/اختبارات/كائنات/`` and ``مترجم/اختبارات/أزواج/`` are stage-1 M6
#: programs: trait objects (``&أي صفة``) and tuples (``(أ، ب)``, ``.٠``,
#: destructuring), none of which stage 0 parses.  Stage 1 owns them;
#: ``test_stage1_objects_tuples.py`` is their runner, and it also asserts that
#: stage 0 still refuses both -- so this skip stays justified.
#: ``مترجم/اختبارات/هدف/`` are M11 target programs (``مكتبة/هدف.عين``, ``@مدمج``
#: constants with no value, target branches): stage 0 has none of it.  Their runner
#: is ``test_target.py``, which builds each one per target.
#: ``مترجم/اختبارات/نواة/`` are QEMU kernels (``@تجميع("""…""")``, naked functions with
#: parameters, ``--خام``): stage 0 rejects ``"""…"""`` on line one, so the first
#: difference was always "stage 0 refuses the subset".  Their runner is
#: ``test_kernel_qemu.py``, which boots each one.
SKIP_DIRS = {
    "لقيمات", "صفات", "إغلاقات", "كسور", "كائنات", "أزواج",
    "اتحادات", "تصدير", "وسائط",
    "مخصص", "تنسيق", "نصوص", "ربط", "اشتقاق", "استنتاج",
    "مكرّرات", "اختبر", "حواجز", "تجميع", "بدون_نظام", "هدف", "مستقبل_ثابت", "عقود", "إثبات_العقود", "ذرّيات", "علامات", "خيوط", "لوحات", "متجهات", "اصطلاح",
    "نواة",
    # برامج مكتبة المرحلة ١ (`test_stage1_library`): صفات وأزواج و`ع٦٤.من_نص` — المرحلة صفر مش بتقراها.
    "مكتبة",
}

#: A floor under the exact assertion, so a shrunken corpus cannot pass silently.
MIN_FILES = 150
MIN_WITH_DIAGNOSTICS = 40


def corpus() -> list[str]:
    """Every ``.عين`` file worth checking twice, in a stable order."""
    roots = [
        os.path.join(BOOTSTRAP, "tests", "programs"),
        os.path.join(BOOTSTRAP, "مكتبة٠"),
        STAGE1,
        os.path.join(PROJECT, "examples"),
    ]
    found: list[str] = []
    for root in roots:
        for directory, subdirs, names in os.walk(root):
            subdirs[:] = sorted(d for d in subdirs if d not in SKIP_DIRS)
            for name in sorted(names):
                if name.endswith(SOURCE_EXTENSIONS):
                    found.append(os.path.join(directory, name))
    return found


#: The one documented exclusion -- see the module docstring.
SUGGESTION = "= ملحوظة: قصدك «"


def drop_suggestions(lines: list[str]) -> list[str]:
    """Every line except the ``قصدك «…»؟`` spelling suggestion."""
    return [line for line in lines if SUGGESTION not in line]


def normalize(text: str) -> list[str]:
    """Lines, without line-ending noise, a trailing blank, or a suggestion."""
    body = text.replace("\r\n", "\n").strip("\n")
    return drop_suggestions(body.split("\n")) if body else []


def stage0_render(path: str) -> str:
    """What ``ain0.py افحص <path>`` prints on stderr."""
    opts = driver.Options(verb=driver.CHECK, entry=path)
    result = driver.front_end(opts, out=io.StringIO())
    if not len(result.diags):
        return ""
    return result.diags.render_all(result.source_map)


def first_difference(expected: list[str], got: list[str]) -> str:
    for index in range(max(len(expected), len(got))):
        a = expected[index] if index < len(expected) else "<مفيش>"
        b = got[index] if index < len(got) else "<مفيش>"
        if a != b:
            return "أول فرق في السطر %d\n  مرحلة ٠: %s\n  مرحلة ١: %s" % (
                index + 1,
                a,
                b,
            )
    return "الرسايل زي بعضها"


class Stage1Diagnostics(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-diag-")
        # على ماك صورة المرحلة صفر مش بتشتغل: المترجم الجاهز (`AIN`) من نفس المصدر هو المرحلة ١.
        if sys.platform != "win32" and os.environ.get("AIN"):
            cls._exe = os.environ["AIN"]
            return
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        opts = driver.Options(verb=driver.BUILD, entry=ENTRY, out=exe)
        result, image = driver.compile_program(opts, out=io.StringIO())
        if result.diags.has_errors or not image:
            text = result.diags.render_all(result.source_map)
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_render(self, path: str) -> tuple[int, str]:
        assert self._exe
        done = subprocess.run(
            [self._exe, "افحص", path, "--مكتبة", LIBRARY],
            capture_output=True,
            timeout=TIMEOUT,
        )
        return done.returncode, done.stderr.decode("utf-8", "replace")

    def test_messages_match_the_python_checker_over_the_corpus(self) -> None:
        """Every message, span, caret and note, on every file, in both stages."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        files = corpus()
        self.assertGreater(len(files), MIN_FILES)

        with_diagnostics = 0
        disagreed: list[str] = []
        for path in files:
            expected = normalize(stage0_render(path))
            status, text = self.stage1_render(path)
            self.assertIn(
                status,
                (0, 1),
                "%s: المرحلة ١ خرجت بـ%d\n%s" % (path, status, text[:400]),
            )
            got = normalize(text)
            if expected or got:
                with_diagnostics += 1
            if expected != got:
                disagreed.append(
                    "%s\n%s"
                    % (os.path.relpath(path, PROJECT), first_difference(expected, got))
                )

        summary = "ملفات: %d، منهم %d بيطلّعوا تشخيصات، اختلف: %d" % (
            len(files),
            with_diagnostics,
            len(disagreed),
        )
        print("\n" + summary)
        self.assertGreaterEqual(with_diagnostics, MIN_WITH_DIAGNOSTICS, summary)
        self.assertEqual(disagreed, [], summary + "\n\n" + "\n\n".join(disagreed))


if __name__ == "__main__":
    unittest.main()
