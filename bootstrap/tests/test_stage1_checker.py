"""Differential test: the stage-1 checker (written in عين-٠) against the stage-0 one.

``مترجم/أدوات/اطبع_البرنامج.عين`` checks a file — loading the library and every
module its ``هات`` reaches, exactly the way ``ain.prelude.load_modules`` does —
and prints the resulting :class:`ain.program.Program` as deterministic text:
every function instance with its mangled symbol and signature key, every global,
the extern imports, the interned string table, the trap table, the entry symbol
and kind, and the ordered list of diagnostic codes.  This module renders the
stage-0 ``Program`` the same way and asserts the two agree **line for line**.

That is the strongest check available for a checker: name resolution, layout,
constant folding, signatures, monomorphization and the whole expression
language all have to agree for the *set and order* of function instances,
strings and trap sites to come out the same.

What is deliberately **not** compared, and why:

``locals`` beyond their count
    Stage 1 allocates the compiler's own temporaries in a different order in a
    few places (a ``شوف`` scrutinee slot, the ``لكل`` cursors); the count is
    compared, the names are not.

diagnostic *wording*
    Only the stable ASCII ``code`` is compared here, in order.  The Egyptian
    text, the span, the caret and the notes are compared -- over this same
    corpus -- by ``test_stage1_diagnostics``.

Building the tool needs stage 0; *running* it needs a Windows arm64 host, so
elsewhere the test compiles the tool (which still catches a stage-1 source that
stopped compiling) and skips the comparison.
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
# ``python -m unittest tests.test_stage1_checker`` does not put this directory
# on the path the way ``unittest discover -s tests`` does; both must work.
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402
from ain import prelude as prelude_module  # noqa: E402
from ain import types as types_module  # noqa: E402
from ain.check import check  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.prelude import load_modules  # noqa: E402
from ain.source import SourceMap  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطبع_البرنامج.عين")
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 300.0

#: ``مترجم/اختبارات/لقيمات/`` holds deliberately broken lexer fixtures; they are
#: not programs and neither stage can load them as a root file.
SKIP_NAMES: set[str] = set()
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
    "لقيمات", "صفات", "إغلاقات", "كسور", "كائنات", "أزواج",
    "اتحادات", "تصدير", "وسائط",
    "مخصص", "تنسيق", "نصوص", "ربط", "اشتقاق", "استنتاج",
    "مكرّرات", "اختبر", "حواجز", "تجميع", "بدون_نظام", "هدف", "مستقبل_ثابت", "عقود", "ذرّيات", "علامات", "خيوط", "لوحات", "متجهات", "اصطلاح",
}
#: ``مترجم/اختبارات/صفات/`` are stage-1 trait programs: they use `صفة`,
#: `طبّق … على`, bounds and `أي صفة`, which stage 0 does not parse at all.
#: Stage 1 owns them; ``test_stage1_traits.py`` is their runner.
#: ``مترجم/اختبارات/اشتقاق/`` are the stage-1 programs for `@اشتق`, the
#: `جاي_من` conversion trait, `؟` widening a narrow error, patterns nested
#: more than one level, and inferring a generic type's arguments from a struct
#: literal -- none of which stage 0 accepts.  ``test_stage1_derive.py`` is
#: their runner, and its ``Stage0StillRefuses`` asserts every one of those
#: refusals so this skip stays justified.
#: ``مترجم/اختبارات/حواجز/`` are the ``@حاجز`` programs (Part 4 §15): stage 0
#: has no memory barriers at all and answers ``not-in-subset``, so the two
#: stages cannot agree here by construction.  ``test_stage1_barriers.py`` is
#: their runner, and its ``Stage0StillRefuses`` pins that refusal.
#: ``مترجم/اختبارات/تجميع/`` is the same story for ``@تجميع`` (Part 4 §15);
#: ``test_stage1_asm.py`` runs those and pins stage 0's refusal too.


def flag(value: object) -> str:
    return "1" if value else "0"


def render(program: object, bag: DiagnosticBag) -> str:
    """The stage-0 Program in the exact shape ``اطبع_البرنامج`` prints."""
    out = io.StringIO()
    out.write("== دوال ==\n")
    for fn in program.functions:
        flags = "".join(
            flag(x)
            for x in (
                fn.is_unsafe,
                fn.no_return,
                fn.is_builtin,
                fn.is_export,
                fn.is_entry,
            )
        )
        out.write(f"{fn.symbol}|{fn.sig.key()}|{flags}|{len(fn.locals)}\n")

    out.write("== عوام ==\n")
    for var in program.globals:
        out.write(
            "%s|%s|%s|%s|%s|%s\n"
            % (
                var.symbol,
                var.ty.key(),
                var.section,
                flag(var.is_mut),
                var.dll or "",
                var.link_name,
            )
        )

    out.write("== خارجيات ==\n")
    for ext in program.externs:
        out.write(
            "%s|%s|%s|%s|%s%s\n"
            % (
                ext.symbol,
                ext.dll,
                ext.link_name,
                ext.sig.key(),
                flag(ext.is_safe),
                flag(ext.no_return),
            )
        )

    out.write("== استيرادات ==\n")
    for dll, names in program.imports().items():
        out.write("%s|%s\n" % (dll, ",".join(names)))

    out.write("== نصوص ==\n")
    for entry in program.strings:
        out.write("%d|%s|%s\n" % (entry.string_id, flag(entry.nul), entry.data.hex().upper()))

    out.write("== فخاخ ==\n")
    for site in program.traps.sites:
        message = str(site.message_string_id) if site.message_string_id >= 0 else "-"
        out.write("%d|%s|%s\n" % (site.trap_id, site.kind.value, message))

    out.write("== بداية ==\n")
    if program.entry is not None:
        err = program.entry_error_ty.key() if program.entry_error_ty is not None else "-"
        out.write("%s|%s|%s\n" % (program.entry.symbol, program.entry_kind.value, err))

    out.write("== ثوابت ==\n")
    if not bag.has_errors:
        # The wording differs between the two stages; only the count compares.
        out.write("عدد=%d\n" % len(program.check_invariants()))

    out.write("== تشخيصات ==\n")
    for diagnostic in bag:
        kind = "خطأ" if diagnostic.is_error else "تحذير"
        out.write("%s|%s\n" % (kind, diagnostic.code))
    return out.getvalue()


def stage0_render(path: str) -> str:
    """Load, check and render one root file the way the tool does."""
    smap = SourceMap()
    bag = DiagnosticBag()
    modules, smap, bag = load_modules(path, source_map=smap, diags=bag)
    root = prelude_module.module_path_for(prelude_module.package_root(path), path)
    program = check(modules, bag, source_map=smap, root=root)
    return render(program, bag)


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
                if name.endswith(SOURCE_EXTENSIONS) and name not in SKIP_NAMES:
                    found.append(os.path.join(directory, name))
    return found


def first_difference(expected: str, got: str) -> str:
    left = expected.split("\n")
    right = got.split("\n")
    for index in range(max(len(left), len(right))):
        a = left[index] if index < len(left) else "<مفيش>"
        b = right[index] if index < len(right) else "<مفيش>"
        if a != b:
            start = max(0, index - 3)
            before = "\n".join("    " + line for line in left[start:index])
            return "أول فرق في السطر %d\n%s\n  مرحلة ٠: %s\n  مرحلة ١: %s" % (
                index + 1,
                before,
                a,
                b,
            )
    return "البرنامجين زي بعض"


class Stage1Checker(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-check-")
        exe = os.path.join(cls._tmp.name, "اطبع_البرنامج.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
        rendered = result.diags.render_all(result.source_map) if len(result.diags) else ""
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
        """The stage-1 checker and everything it imports still compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_matches_stage0_over_the_corpus(self) -> None:
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        files = corpus()
        self.assertGreater(len(files), 50, "الفهرس المفروض فيه ملفات كتير")
        checked = 0
        for path in files:
            with self.subTest(file=os.path.relpath(path, PROJECT)):
                expected = stage0_render(path)
                completed = subprocess.run(
                    [self._exe, path, LIBRARY], capture_output=True, timeout=TIMEOUT
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{path}: {completed.stderr.decode('utf-8', 'replace')[:400]}",
                )
                got = completed.stdout.decode("utf-8")
                self.assertEqual(
                    got,
                    expected,
                    f"{path}: البرنامج مختلف\n{first_difference(expected, got)}",
                )
                checked += 1
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
