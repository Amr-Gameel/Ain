"""Differential test: the stage-1 lexer (written in عين-٠) against the stage-0 one.

``مترجم/أدوات/اطبع_رموز.عين`` prints one line per token::

    <kind label>\\t<start offset>\\t<end offset>\\t<value>

Offsets are character (code point) offsets, exactly the unit ``ain.source.Span``
uses, so the two implementations are directly comparable.  This module renders
the stage-0 token list into the same shape and asserts the two agree, token for
token, over every ``.عين`` file in the corpus: the golden programs, the
adversarial ones, the عين-٠ library, and the stage-1 compiler's own source.

That is the strongest check available before stage 1 can compile anything: the
stage-0 lexer is validated by ``test_lexer.py``'s 1200-odd assertions, so
agreeing with it token for token over ~200 real files is a strong statement
about the port.

Building the tool needs stage 0; *running* it needs a Windows arm64 host, so
elsewhere the test compiles the tool (which still catches a stage-1 source that
stopped compiling) and skips the comparison.
"""

from __future__ import annotations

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

from ain import driver  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex  # noqa: E402
from ain.source import SourceMap  # noqa: E402
from ain.tokens import InterpHole, TokenKind  # noqa: E402

# تشغيل الملف ده لوحده (python -m unittest tests.test_stage1_lexer) مبيحطش
# مجلد الاختبارات في المسار، فبنحطه إحنا عشان يشتغل بالطريقتين
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطبع_رموز.عين")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 60.0
UNIT_SEPARATOR = "\x1f"

#: Kinds whose label is not simply ``kind.text`` -- they must match
#: ``رموز.اسم_الصنف`` in ``مترجم/رموز.عين``.
SPECIAL_LABELS: dict[TokenKind, str] = {
    TokenKind.EOF: "آخر الملف",
    TokenKind.NEWLINE: "آخر السطر",
    TokenKind.IDENT: "اسم",
    TokenKind.INT: "رقم",
    TokenKind.FLOAT: "رقم عشري",
    TokenKind.STRING: "نص",
    TokenKind.ISTRING: "نص فيه {…}",
    TokenKind.CSTRING: "نص سي",
    TokenKind.BSTRING: "نص بايتات",
    TokenKind.CHAR: "حرف",
    TokenKind.BYTE: "بايت",
}


def label(kind: TokenKind) -> str:
    return SPECIAL_LABELS.get(kind, kind.text)


def escape(text: str) -> str:
    """What the tool's ``ضيف_مهروب`` writes: one token stays one line."""
    return (
        text.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def wrap64(value: int) -> int:
    """The value as the stage-1 lexer keeps it: 64 bits, two's complement.

    Stage 0 runs on Python integers, so a literal wider than ``ص٦٤`` keeps its
    exact value there and is range-checked by the checker.  The stage-1 lexer
    accumulates in ``ط٦٤`` and stores the bits in the token's ``ص٦٤`` field, so
    ``١٨٤٤٦٧٤٤٠٧٣٧٠٩٥٥١٦١٥`` reads back as ``-1`` -- the same 64 bits, which is
    what every consumer of the value actually looks at.  Beyond 64 bits the two
    genuinely differ, and no such literal is valid in any عين-٠ type.
    """
    return ((value + (1 << 63)) % (1 << 64)) - (1 << 63)


def render_value(token) -> str:
    """The stage-1 tool's rendering of one token's value."""
    kind = token.kind
    if kind is TokenKind.IDENT:
        return escape(token.value or "")
    if kind in (TokenKind.INT, TokenKind.BYTE):
        return str(wrap64(int(token.value)))
    if kind is TokenKind.STRING:
        return escape(token.value or "")
    if kind is TokenKind.CHAR:
        return str(ord(token.value)) if token.value else "0"
    if kind in (TokenKind.CSTRING, TokenKind.BSTRING):
        return bytes(token.value or b"").hex()
    if kind is TokenKind.ISTRING:
        parts: list[str] = []
        for piece in token.value or []:
            if isinstance(piece, InterpHole):
                text = "H:" + escape(piece.expr_source)
                if piece.format_spec is not None:
                    text += ":" + escape(piece.format_spec)
                parts.append(text)
            else:
                parts.append("L:" + escape(piece))
        return UNIT_SEPARATOR.join(parts)
    # FLOAT carries no value here: عين-٠ has no float formatting, so the tool
    # compares the kind and the span only (Part 6 §3).
    return ""


def stage0_dump(path: str) -> tuple[list[str], list[str]]:
    """``(lines, diagnostic codes)`` for one file, in the tool's format."""
    smap = SourceMap()
    bag = DiagnosticBag()
    source = smap.load(path)
    tokens = lex(source, bag)
    lines = [
        f"{label(t.kind)}\t{t.span.start}\t{t.span.end}\t{render_value(t)}"
        for t in tokens
    ]
    return lines, [d.code for d in bag if d.is_error]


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
    "مخصص", "تنسيق", "نصوص", "ربط", "اشتقاق", "استنتاج",
    "مكرّرات", "اختبر", "تجميع", "بدون_نظام", "هدف", "مستقبل_ثابت", "عقود", "ذرّيات", "علامات", "خيوط", "لوحات", "متجهات", "اصطلاح",
}


def corpus() -> list[str]:
    """Every ``.عين`` file worth lexing twice, in a stable order."""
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


class Stage1Lexer(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-")
        exe = os.path.join(cls._tmp.name, "اطبع_رموز.exe")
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
        """The stage-1 lexer and everything it imports still compile."""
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
                got = completed.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
                while got and not got[-1]:
                    got.pop()
                self.assertEqual(got, expected, f"{path}: تيار الرموز مختلف")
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
