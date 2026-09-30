"""Differential test: the stage-1 type model (written in عين-٠) against stage 0.

``مترجم/أدوات/اطبع_الترتيب.عين`` reads one ``.عين`` file and prints, for every
type declared at its top level, one line::

    <canonical key>\\t<size>\\t<align>
    <canonical key>\\tمجهول

The second shape means "the tool could not resolve one of the field types".
Stage 1 has no parser and no checker yet, so the tool reads *type declarations
only* out of the token stream and resolves names **inside the same file**; a
field whose type comes from another module (``قايمة[حرف]``, ``مسودة``,
``&مخصص``) has no layout there.  Generic declarations and aliases are skipped on
both sides: a generic has no layout without arguments, and an alias's canonical
key is its target's, not its own.

This module renders the stage-0 checker's answer into the same shape and
asserts:

* the **ordered list of keys** is identical -- that alone checks declaration
  discovery, name folding, module qualification, generic and alias skipping;
* every line where the tool printed numbers agrees with ``ain.types.layout``
  for the same declaration, byte for byte.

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
# Robust under both ``unittest discover -s tests`` (cwd=bootstrap) and
# ``python -m unittest tests.test_stage1_types`` (cwd=bootstrap, package
# import): the sibling helper ``test_programs`` is imported by plain name.
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import ast, driver, prelude, types  # noqa: E402
from ain.check import Checker  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.source import SourceMap  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطبع_الترتيب.عين")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 120.0
UNKNOWN = "مجهول"


# --------------------------------------------------------------------------- #
# The stage-0 side                                                            #
# --------------------------------------------------------------------------- #


def type_items(info) -> list:
    """The module's top-level type declarations, in declaration order."""
    return [item for item in info.items.values() if item.kind == "type"]


def skipped(decl) -> bool:
    """Alias or generic: skipped on both sides (see the module docstring)."""
    if isinstance(decl, ast.AliasDecl):
        return True
    return bool(getattr(decl, "generics", []))


def stage0_dump(path: str) -> tuple[list[str], list[str]] | None:
    """``(lines, tool argv tail)`` for one file, or ``None`` when it cannot load.

    The argv tail is ``[target, module, other file, its module, …]`` -- exactly
    the module set the stage-0 checker saw, so the tool resolves the same names
    the checker did without discovering modules on its own.
    """
    root = prelude.package_root(path)
    module_path = prelude.module_path_for(root, path)
    source_map = SourceMap()
    diags = DiagnosticBag()
    try:
        modules, source_map, diags = prelude.load_modules(
            path, root=root, source_map=source_map, diags=diags, with_prelude=True
        )
    except (OSError, UnicodeDecodeError, RecursionError):
        return None
    if diags.has_errors:
        # A file that does not even parse has no declarations to compare; the
        # adversarial corpus is full of those on purpose.
        return None

    try:
        checker = Checker(modules, diags, source_map=source_map, root=module_path)
    except Exception:  # pragma: no cover - a checker crash is its own bug
        return None
    info = checker.by_path.get(module_path)
    if info is None:
        # A library file named as the entry: the prelude already loaded it
        # under its own dotted path (``نظام.ملفات``), so the path computed
        # from its own directory (``ملفات``) is not the one it lives at.
        target = os.path.abspath(path)
        for other in checker.by_path.values():
            if other.file_path and os.path.abspath(other.file_path) == target:
                info = other
                module_path = other.path
                break
    if info is None:
        return None

    lines: list[str] = []
    for item in type_items(info):
        if skipped(item.decl):
            continue
        try:
            ty = checker.instantiate_type(item, (), item.span)
            size, align = types.layout(ty)
            lines.append(f"{ty.key()}\t{size}\t{align}")
        except (ValueError, RecursionError):
            base = f"{module_path}.{item.name}" if module_path else item.name
            lines.append(f"{base}\t{UNKNOWN}")

    argv = [path, module_path]
    for other_path, other in sorted(checker.by_path.items()):
        if other_path == module_path or not other.file_path:
            continue
        argv += [other.file_path, other_path]
    return lines, argv


#: ``مترجم/اختبارات/صفات/`` are stage-1 trait programs: they use `صفة`,
#: `طبّق … على`, bounds and `أي صفة`, which stage 0 does not parse at all.
#: Stage 1 owns them; ``test_stage1_traits.py`` is their runner.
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
SKIP_DIRS = {
    "صفات", "إغلاقات", "كسور", "كائنات", "أزواج",
    "اتحادات", "تصدير", "وسائط",
    "مخصص", "تنسيق", "نصوص", "ربط", "اشتقاق", "استنتاج",
    "مكرّرات", "اختبر", "هدف", "مستقبل_ثابت", "عقود", "ذرّيات", "علامات", "خيوط", "لوحات", "متجهات", "اصطلاح",
}


def corpus() -> list[str]:
    """Every ``.عين`` file worth laying out twice, in a stable order."""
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


def key_of(line: str) -> str:
    return line.split("\t", 1)[0]


def has_numbers(line: str) -> bool:
    return not line.endswith("\t" + UNKNOWN)


class Stage1Types(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-types-")
        exe = os.path.join(cls._tmp.name, "اطبع_الترتيب.exe")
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
        """``مترجم/أنواع.عين``, ``مترجم/برنامج.عين`` and the tool still compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_matches_stage0_over_the_corpus(self) -> None:
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        files = corpus()
        self.assertGreater(len(files), 50, "الفهرس المفروض فيه ملفات كتير")

        checked_files = 0
        skipped_files = 0
        declarations = 0
        with_numbers = 0
        for path in files:
            answer = stage0_dump(path)
            if answer is None:
                skipped_files += 1
                continue
            expected, argv = answer
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                completed = subprocess.run(
                    [self._exe] + argv, capture_output=True, timeout=TIMEOUT
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{path}: {completed.stderr.decode('utf-8', 'replace')[:400]}",
                )
                got = completed.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
                while got and not got[-1]:
                    got.pop()

                self.assertEqual(
                    [key_of(line) for line in got],
                    [key_of(line) for line in expected],
                    f"{path}: قايمة الأنواع المصرّحة مختلفة",
                )
                for mine, theirs in zip(got, expected):
                    if has_numbers(mine):
                        self.assertEqual(
                            mine, theirs, f"{path}: الترتيب مختلف عن المرحلة صفر"
                        )
                        with_numbers += 1
                declarations += len(expected)
                checked_files += 1

        self.assertGreater(checked_files, 40, "الاختبار لازم يشوف ملفات كتير")
        self.assertGreater(declarations, 100, "الاختبار لازم يشوف تصريحات كتير")
        self.assertGreater(with_numbers, 80, "التغطية بالأرقام قليلة أوي")
        print(
            f"\n[اطبع_الترتيب] ملفات اتقارنت: {checked_files}، "
            f"اتخطت: {skipped_files}، تصريحات: {declarations}، "
            f"منها بأرقام مطابقة: {with_numbers}"
        )


class Stage0Regressions(unittest.TestCase):
    """A stage-0 bug this module's work uncovered.

    ``codegen.Generator.unsupported`` de-duplicated by ``span.file``; the field
    is ``span.file_id``, so the code generator **crashed with an
    AttributeError** at exactly the moment it was supposed to record a clean
    «لسه ما اتعملش» diagnostic.  ARCHITECTURE §1: a stage records the problem
    and keeps going.
    """

    def test_unsupported_reports_instead_of_crashing(self) -> None:
        from ain import codegen
        from ain.source import Span
        from ain.diagnostics import DiagnosticBag

        bag = DiagnosticBag()
        generator = codegen.Generator.__new__(codegen.Generator)
        generator.diags = bag
        generator._reported = set()
        codegen.Generator.unsupported(generator, "حاجة", Span(0, 1, 2))
        codegen.Generator.unsupported(generator, "حاجة", Span(0, 1, 2))
        self.assertEqual(len(bag), 1, "نفس الفجوة مالهاش غير تشخيص واحد")


if __name__ == "__main__":
    unittest.main()
