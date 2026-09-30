"""Differential test: the stage-1 parser (written in عين-٠) against the stage-0 one.

``مترجم/أدوات/اطبع_الشجرة.عين`` prints one S-expression for the whole module,
in exactly the shape :func:`ain.ast.dump` produces: fields in declaration
order, scalars inline as ``name=value``, and a field omitted when it still
holds its declared default, when it is a :class:`ain.source.Span` (or a
``*_span``/``*_spans`` field), or when it is a checker annotation.  This module
renders the stage-0 tree the same way and asserts the two agree **node for
node** over every ``.عين`` file in the corpus: the golden programs, the
adversarial ones, the عين-٠ library, and the stage-1 compiler's own source.

That is the strongest check available for a parser: the stage-0 parser is
validated by ``test_parser.py``, so agreeing with it over ~200 real files --
every declaration form, every statement, the whole expression precedence
table, patterns, attributes, ``بره`` blocks and interpolated strings -- is a
strong statement about the port.

Two normalizations, both applied to the **stage-0** side and both documented:

``IntLit.value``
    Stage 0 runs on Python integers, so a literal wider than ``ص٦٤`` keeps its
    exact value there and is range-checked by the checker.  The stage-1 lexer
    accumulates in ``ط٦٤`` and stores the bits in a ``ص٦٤`` field, so
    ``١٨٤٤٦٧٤٤٠٧٣٧٠٩٥٥١٦١٥`` reads back as ``-1`` -- the same 64 bits, which is
    what every consumer of the value actually looks at.  Beyond 64 bits the two
    genuinely differ, and no such literal is valid in any عين-٠ type.

``FloatLit.value``
    عين-٠ has neither float formatting nor a correctly-rounded decimal reader
    (Part 6 §3), so the stage-1 tool prints the node without its value, exactly
    as ``أدوات/اطبع_رموز.عين`` compares a ``FLOAT`` token by kind and span only.
    The value is dropped from the stage-0 rendering too; ``digits`` still
    compares.

Building the tool needs stage 0; *running* it needs a Windows arm64 host, so
elsewhere the test compiles the tool (which still catches a stage-1 source that
stopped compiling) and skips the comparison.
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
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
# ``python -m unittest tests.test_stage1_parser`` does not put this directory on
# the path the way ``unittest discover -s tests`` does; both must work.
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import ast  # noqa: E402
from ain import driver  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex  # noqa: E402
from ain.parser import parse  # noqa: E402
from ain.source import SourceMap  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطبع_الشجرة.عين")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 120.0

#: ``(FloatLit value=1e+31 …`` -> ``(FloatLit …`` -- see the module docstring.
_FLOAT_VALUE = re.compile(r"\(FloatLit value=[^ )\n]+")
_INT_VALUE = re.compile(r"\(IntLit value=(-?\d+)")


def wrap64(value: int) -> int:
    """The value as the stage-1 lexer keeps it: 64 bits, two's complement."""
    return ((value + (1 << 63)) % (1 << 64)) - (1 << 63)


def normalize(text: str) -> str:
    """Stage-0's dump, rendered the way stage 1 can render it."""
    text = _FLOAT_VALUE.sub("(FloatLit", text)
    return _INT_VALUE.sub(lambda m: "(IntLit value=%d" % wrap64(int(m.group(1))), text)


def stage0_dump(path: str) -> tuple[str, list[str]]:
    """``(dump, diagnostic codes)`` for one file, in the tool's format."""
    smap = SourceMap()
    bag = DiagnosticBag()
    source = smap.load(path)
    tokens = lex(source, bag)
    module = parse(tokens, source, bag)
    return normalize(ast.dump(module)), [d.code for d in bag if d.is_error]


def count_errors(stderr: str) -> int:
    """How many errors the stage-1 tool rendered (one header line each)."""
    return sum(
        1
        for line in stderr.replace("\r\n", "\n").split("\n")
        if ": خطأ: " in line or line.startswith("خطأ: ")
    )


#: ``مترجم/اختبارات/صفات/`` are stage-1 trait programs: they use `صفة`,
#: `طبّق … على`, bounds and `أي صفة`, which stage 0 does not parse at all.
#: Stage 1 owns them; ``test_stage1_traits.py`` is their runner.
#: ``مترجم/اختبارات/إغلاقات/`` are stage-1 closure programs: they use
#: ``ياخد`` and closures that capture, which stage 0 refuses outright.
#: Stage 1 owns them; ``test_stage1_closures.py`` is their runner.
#: ``مترجم/اختبارات/كائنات/`` and ``مترجم/اختبارات/أزواج/`` are stage-1 M6
#: programs: trait objects (``&أي صفة``) and tuples (``(أ، ب)``, ``.٠``,
#: destructuring), none of which stage 0 parses.  Stage 1 owns them;
#: ``test_stage1_objects_tuples.py`` is their runner, and it also asserts that
#: stage 0 still refuses both -- so this skip stays justified.
#: ``تجميع/`` is skipped here and not in the checker's list only: its programs
#: use ``"""…"""`` for multi-line assembly, which عين-٠ does not lex at all, so
#: stage 0 stops before it ever reaches ``@تجميع``.  ``حواجز/`` is *not* here:
#: ``@حاجز(كامل)`` lexes and parses identically in both stages, and only the
#: checker disagrees, so the two front-end comparisons still cover it.
#: ``مترجم/اختبارات/هدف/`` are M11 target programs (``مكتبة/هدف.عين``, ``@مدمج``
#: constants with no value, target branches): stage 0 has none of it.  Their runner
#: is ``test_target.py``, which builds each one per target.
SKIP_DIRS = {
    "صفات", "إغلاقات", "كائنات", "أزواج",
    "اتحادات", "تصدير", "وسائط",
    "مخصص", "تنسيق", "نصوص", "ربط", "اشتقاق", "استنتاج",
    "مكرّرات", "اختبر", "تجميع", "بدون_نظام", "هدف", "مستقبل_ثابت", "عقود", "ذرّيات", "علامات", "خيوط", "لوحات", "متجهات", "اصطلاح",
}


def corpus() -> list[str]:
    """Every ``.عين`` file worth parsing twice, in a stable order."""
    roots = [
        os.path.join(BOOTSTRAP, "tests", "programs"),
        os.path.join(BOOTSTRAP, "مكتبة٠"),
        STAGE1,
    ]
    found: list[str] = []
    for root in roots:
        for directory, subdirs, names in os.walk(root):
            subdirs[:] = sorted(d for d in subdirs if d not in SKIP_DIRS)
            for name in sorted(names):
                if name.endswith(SOURCE_EXTENSIONS):
                    found.append(os.path.join(directory, name))
    return found


def first_difference(expected: str, got: str) -> str:
    """The first line where the two dumps disagree, with its context."""
    left = expected.split("\n")
    right = got.split("\n")
    for index in range(max(len(left), len(right))):
        a = left[index] if index < len(left) else "<مفيش>"
        b = right[index] if index < len(right) else "<مفيش>"
        if a != b:
            start = max(0, index - 3)
            before = "\n".join("    " + line for line in left[start:index])
            return (
                "أول فرق في السطر %d\n%s\n  مرحلة ٠: %s\n  مرحلة ١: %s"
                % (index + 1, before, a, b)
            )
    return "الشجرتين زي بعض"


class Stage1Parser(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-")
        exe = os.path.join(cls._tmp.name, "اطبع_الشجرة.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        import io

        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
        rendered = (
            result.diags.render_all(result.source_map) if len(result.diags) else ""
        )
        if result.diags.has_errors or not image:
            raise AssertionError(f"أداة المرحلة ١ مش بتترجم:\n{rendered}")
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_tool_builds(self) -> None:
        """The stage-1 parser, the syntax tree, and everything they import compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_matches_stage0_over_the_corpus(self) -> None:
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        files = corpus()
        self.assertGreater(len(files), 50, "الفهرس المفروض فيه ملفات كتير")
        checked = 0
        for path in files:
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                expected, codes = stage0_dump(path)
                completed = subprocess.run(
                    [self._exe, path], capture_output=True, timeout=TIMEOUT
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{path}: {completed.stderr.decode('utf-8', 'replace')[:400]}",
                )
                # ``اطبع`` writes bytes through, so a ``\r`` inside a string
                # literal survives; only the one newline it appends is stripped.
                got = completed.stdout.decode("utf-8")
                if got.endswith("\n"):
                    got = got[:-1]
                self.assertEqual(
                    got,
                    expected,
                    f"{path}: الشجرة مختلفة\n{first_difference(expected, got)}",
                )
                stderr = completed.stderr.decode("utf-8", "replace")
                if not codes:
                    self.assertEqual(
                        stderr.strip(),
                        "",
                        f"{path}: المرحلة صفر مالهاش تشخيصات، والمرحلة ١ عندها",
                    )
                else:
                    # The wording is compared by the golden programs; here the
                    # question is only whether the two stages find the same
                    # number of problems in the same file.
                    self.assertEqual(
                        count_errors(stderr),
                        len(codes),
                        f"{path}: عدد الأخطاء مختلف\n{stderr[:600]}",
                    )
                checked += 1
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
