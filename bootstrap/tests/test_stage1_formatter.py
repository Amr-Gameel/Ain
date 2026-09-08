"""Corpus-wide tests for ``عين نسّق``, the formatter written in عين.

``مترجم/أدوات/نسّق.عين`` is a thin CLI over ``مترجم/تنسيق.عين``.  Given a path it
prints the formatted file on stdout; ``--اكتب`` rewrites it in place and
``--افحص`` reports what is not formatted and exits 1.

Three properties are checked here, in the order they matter:

1. **Idempotence.**  Formatting formatted output changes nothing, over every
   ``.عين`` file in the corpus.  A formatter without this has no fixed point and
   cannot be run from an editor's save hook.

2. **Meaning preservation** -- the strong one.  The token stream of the
   formatted file must equal the token stream of the original, compared by
   *kind* (so ``رجع``/``رجّع``, ``,``/``،`` and ``!=``/``≠`` are equal, which is
   exactly what the canonicalization of Part 1 §5.4/§5.7 changes) and, for
   identifiers and literals, by value.  ``ain.lexer`` -- validated by
   ``test_lexer.py`` -- is the judge, so this is a differential check against
   stage 0 in the same spirit as ``test_stage1_lexer.py``.

   The one rewrite that legitimately changes the token count is ``وX`` -> ``و X``
   (Part 2 §6).  It fires nowhere in the corpus (a glued ``وX`` that names
   nothing would not compile), so the comparison here is strict; the golden
   program ``مترجم/اختبارات/70_منسّق.عين`` covers that rewrite instead.

3. **The corpus is already canonical.**  A handful of stable files must come
   back byte-identical, which is what catches a change to the inferred house
   style.

Building the tool needs stage 0; *running* it needs a Windows arm64 host, so
elsewhere the test compiles the tool (which still catches a stage-1 source that
stopped compiling) and skips the comparisons.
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

# تشغيل الملف ده لوحده (python -m unittest tests.test_stage1_formatter) مبيحطش
# مجلد الاختبارات في المسار، فبنحطه إحنا عشان يشتغل بالطريقتين
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "نسّق.عين")
ENGINE = os.path.join(STAGE1, "تنسيق.عين")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 120.0

#: Files that must already be in canonical form.  They are the ones whose style
#: the formatter's rules were inferred from, so a diff here means the rules
#: drifted away from the house style -- read the diff before touching the file.
CANONICAL = (
    os.path.join(BOOTSTRAP, "مكتبة٠", "قايمة.عين"),
    os.path.join(BOOTSTRAP, "مكتبة٠", "قاموس.عين"),
    os.path.join(BOOTSTRAP, "مكتبة٠", "ذاكرة.عين"),
    os.path.join(STAGE1, "مصدر.عين"),
    os.path.join(STAGE1, "تنسيق.عين"),
    TOOL,
)

#: Literal kinds: the formatter never touches the text of one, so it is
#: compared verbatim.
LITERALS = frozenset(
    {
        TokenKind.INT,
        TokenKind.FLOAT,
        TokenKind.STRING,
        TokenKind.ISTRING,
        TokenKind.CSTRING,
        TokenKind.BSTRING,
        TokenKind.CHAR,
        TokenKind.BYTE,
    }
)


def signature(path: str) -> tuple[tuple[object, ...], ...]:
    """The token stream of ``path``, with spelling folded out.

    Keywords and punctuation collapse to their kind, so every rewrite the
    formatter is allowed to make (``رجع``->``رجّع``, ``ولا``->``والا``,
    ``,``->``،``, ``<=``->``≤``) is invisible here while a rewrite that changes
    *which* token is there is not.  Identifiers compare on the normalized key of
    Part 2 §2.1 and literals on their source text.
    """
    smap = SourceMap()
    bag = DiagnosticBag()
    tokens = lex(smap.load(path), bag)
    out: list[tuple[object, ...]] = []
    for token in tokens:
        if token.kind is TokenKind.IDENT:
            out.append((token.kind, token.value))
        elif token.kind in LITERALS:
            out.append((token.kind, token.text))
        else:
            out.append((token.kind,))
    return tuple(out)


def lexes_clean(path: str) -> bool:
    """No lexical errors -- the formatter refuses anything else, on purpose."""
    smap = SourceMap()
    bag = DiagnosticBag()
    lex(smap.load(path), bag)
    return not bag.has_errors


def corpus() -> list[str]:
    """Every ``.عين`` file worth formatting, in a stable order."""
    roots = [
        os.path.join(BOOTSTRAP, "tests", "programs"),
        os.path.join(BOOTSTRAP, "مكتبة٠"),
        # The stage-1 library (decision D-13).  It is outside عين-٠ -- traits --
        # so the differential tests skip it, but the formatter is token level
        # and this is the only corpus that covers it.
        os.path.join(PROJECT, "مكتبة"),
        STAGE1,
        os.path.join(PROJECT, "examples"),
    ]
    found: list[str] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for directory, subdirs, names in os.walk(root):
            subdirs.sort()
            for name in sorted(names):
                if name.endswith(SOURCE_EXTENSIONS):
                    found.append(os.path.join(directory, name))
    return found


class Stage1Formatter(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-fmt-")
        exe = os.path.join(cls._tmp.name, "نسّق.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        import io

        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
        rendered = (
            result.diags.render_all(result.source_map) if len(result.diags) else ""
        )
        if result.diags.has_errors or not image:
            raise AssertionError(f"المنسّق مش بيترجم:\n{rendered}")
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # -- helpers ---------------------------------------------------------- #

    def _format(self, path: str) -> str:
        """The formatted text of ``path``, as the tool prints it."""
        assert self._exe
        done = subprocess.run(
            [self._exe, path], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            done.returncode,
            0,
            f"{path}: {done.stderr.decode('utf-8', 'replace')[:400]}",
        )
        return done.stdout.decode("utf-8")

    def _write(self, name: str, text: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        with open(path, "wb") as handle:
            handle.write(text.encode("utf-8"))
        return path

    # -- tests ------------------------------------------------------------ #

    def test_tool_builds(self) -> None:
        """The formatter and everything it imports still compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))
        self.assertTrue(os.path.isfile(ENGINE), "المحرك المفروض في «مترجم/تنسيق.عين»")

    def test_idempotent_over_the_corpus(self) -> None:
        """نسّق(نسّق(س)) == نسّق(س) for every file in the corpus."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        checked = 0
        for path in corpus():
            if not lexes_clean(path):
                continue
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                once = self._format(path)
                again = self._format(self._write("مرة.عين", once))
                self.assertEqual(again, once, f"{path}: التنسيق مش ثابت")
                checked += 1
        self.assertGreater(checked, 100)

    def test_preserves_the_token_stream(self) -> None:
        """The formatted file says exactly what the original said."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        checked = 0
        for path in corpus():
            if not lexes_clean(path):
                continue
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                formatted = self._write("منسّق.عين", self._format(path))
                self.assertEqual(
                    signature(formatted),
                    signature(path),
                    f"{path}: تيار الرموز اتغيّر — المنسّق غيّر معنى البرنامج",
                )
                self.assertTrue(
                    lexes_clean(formatted),
                    f"{path}: الناتج فيه غلط لفظي",
                )
                checked += 1
        self.assertGreater(checked, 100)

    def test_the_corpus_is_already_canonical(self) -> None:
        """The files the house style was read off come back untouched."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        for path in CANONICAL:
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                self.assertTrue(os.path.isfile(path), path)
                with open(path, "rb") as handle:
                    original = handle.read().decode("utf-8-sig")
                self.assertEqual(
                    self._format(path).split("\n"),
                    original.split("\n"),
                    f"{os.path.relpath(path, PROJECT)}: المنسّق عايز يغيّر ملف "
                    "أسلوبه هو المرجع",
                )

    def test_check_mode_reports_and_exits(self) -> None:
        """``--افحص`` is quiet and 0 on formatted input, loud and 1 otherwise."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        good = self._write("مظبوط.عين", "دالة ابدأ() {\n    خلي س = ١\n}\n")
        done = subprocess.run(
            [self._exe, "--افحص", good], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout.decode("utf-8").strip(), "")

        bad = self._write("مش_مظبوط.عين", "دالة ابدأ() {\n  خلي س = ١\n}\n")
        done = subprocess.run(
            [self._exe, "--افحص", bad], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("محتاج تنسيق", done.stdout.decode("utf-8"))

    def test_write_mode_rewrites_once(self) -> None:
        """``--اكتب`` reaches the fixed point and then leaves the file alone."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        path = self._write(
            "اكتب.عين", "دالة ابدأ() {\n  خلي س = ف(١,٢)\n  لو س != ٣ { رجع }\n}\n"
        )
        subprocess.run([self._exe, "--اكتب", path], capture_output=True, timeout=TIMEOUT)
        with open(path, "rb") as handle:
            after = handle.read().decode("utf-8")
        self.assertIn("ف(١، ٢)", after)
        self.assertIn("س ≠ ٣", after)
        self.assertIn("رجّع", after)
        done = subprocess.run(
            [self._exe, "--افحص", path], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(done.returncode, 0, done.stdout.decode("utf-8"))

    def test_refuses_a_file_it_cannot_lex(self) -> None:
        """A lexical error means the file is left exactly as it was, and exit 2."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        text = "دالة ابدأ() {\n    خلي س = ‮مقلوب\n}\n"
        path = self._write("باظ.عين", text)
        done = subprocess.run(
            [self._exe, "--اكتب", path], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(done.returncode, 2)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read().decode("utf-8"), text)

    def test_puts_an_rtl_mark_on_latin_first_lines(self) -> None:
        """The single most valuable thing it does (Part 1 §5.2)."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        path = self._write(
            "اتجاه.عين",
            "// UTF-8 دي أول كلمة لاتينية\nدالة ابدأ() {\n    خلي س = ٠\n}\n",
        )
        lines = self._format(path).split("\n")
        self.assertTrue(lines[0].startswith("‏"), repr(lines[0]))
        self.assertFalse(lines[1].startswith("‏"), repr(lines[1]))
        # and it is idempotent: the mark is not counted as content next time
        again = self._format(self._write("اتجاه٢.عين", "\n".join(lines)))
        self.assertEqual(again.split("\n"), lines)


if __name__ == "__main__":
    unittest.main()
