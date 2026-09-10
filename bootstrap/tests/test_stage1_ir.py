"""AST → IR, checked through ``--اطبع_التمثيل`` (M8, decision D-19).

The IR is the layer that lets arm64 and x64 share everything above instruction
selection.  ``مترجم/اختبارات/52_تمثيل.عين`` and ``53_خفض_تحكم.عين`` cover the
data structure and the lowering pass on hand-built trees; this covers the part
that cannot be hand-built -- turning a **real checked program** into IR, which
needs the checker's name resolution and types.

What makes this testable at all is that the builder **counts what it does not
understand and names the first one**.  A builder that quietly emitted an empty
node for an unhandled construct would produce IR that looks plausible and is
missing a statement, and the loss would surface much later as wrong code.  So
the strongest assertion here is not on the tree shape -- it is
``عقد ما اتعرفتش: 0``.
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
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0

#: A loop, an accumulator, a comparison, a call and an ``if`` -- every
#: construct the builder claims to handle, and nothing it does not.
SOURCE = """
دالة اجمع(ن: ص٦٤): ص٦٤ {
    حط مجموع: ص٦٤ = ٠
    حط ي: ص٦٤ = ٠
    طول ما ي < ن {
        مجموع = مجموع + ي
        ي = ي + ١
    }
    رجّع مجموع
}

دالة ابدأ() {
    حط ن = اجمع(١٠)
    لو ن > ٠ { ن = ٠ }
}
"""

UNKNOWN = re.compile(r"؛ عقد ما اتعرفتش: (\d+)")
STRAY = re.compile(r"؛ قفزات تايهة: (\d+)")
ABOVE = re.compile(r"؛ عمليات فوق مستواها: (\d+)")


class IntermediateRepresentation(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None
    _dump: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-ir-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe
        src = os.path.join(cls._tmp.name, "بسيط.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(SOURCE)
        done = subprocess.run(
            [exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مكتبة",
             "--اطبع_التمثيل"],
            capture_output=True, timeout=BUILD_TIMEOUT,
        )
        if done.returncode != 0:
            raise AssertionError(
                "‏--اطبع_التمثيل وقع:\n%s" % done.stderr.decode("utf-8", "replace")
            )
        cls._dump = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_builder_understood_every_node(self) -> None:
        """The assertion that matters: nothing was silently dropped."""
        assert self._dump
        found = UNKNOWN.search(self._dump)
        self.assertIsNotNone(found, "التقرير مش موجود:\n%s" % self._dump)
        self.assertEqual(
            found.group(1), "0",
            "الباني ما عرفش عقد:\n%s" % self._dump,
        )

    def test_nothing_is_left_above_its_level(self) -> None:
        """The compiler's own check, not one written here.

        ``افحص_المستوى`` walks the lowered tree from its roots and reports any
        operation that should no longer exist.  It is what turns "a lowering
        pass forgot a case" from a mystery at instruction selection into a
        named operation at the pass that owed it -- and it caught exactly that:
        an ``if`` in statement position was wrapped in a ``جملة`` node, so the
        pass walked past it and left it in the tree.
        """
        assert self._dump
        found = ABOVE.search(self._dump)
        self.assertIsNotNone(found, "الفحص مش موجود: %s" % self._dump)
        self.assertEqual(found.group(1), "0", self._dump)

    def test_no_stray_jumps(self) -> None:
        """``اخرج``/``كمّل`` outside a loop would mean a lost jump."""
        assert self._dump
        found = STRAY.search(self._dump)
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), "0", self._dump)

    def test_the_loop_body_survived_into_the_ir(self) -> None:
        """Both assignments inside the loop, and the call, are present.

        An earlier version built the binding's slot from the wrong AST node and
        produced an **empty** loop body while reporting nothing wrong, because
        the failure was in resolution rather than in a missing case.
        """
        assert self._dump
        before = self._dump.split("؛ المستوى: متوسط")[0]
        self.assertIn("(طول_ما", before)
        self.assertEqual(before.count("(زائد"), 2, before)
        self.assertIn("(نداء", before)
        self.assertIn("(رجّع", before)

    def test_lowering_removes_the_structured_control_flow(self) -> None:
        """After the pass there is no ``طول_ما`` left, only labels and branches."""
        assert self._dump
        parts = self._dump.split("؛ المستوى: متوسط")
        self.assertEqual(len(parts), 2, "مفيش طبعة تانية بعد الخفض")
        after = parts[1]
        self.assertNotIn("(طول_ما", after)
        self.assertNotIn("(لو", after)
        self.assertIn("(لافتة", after)
        self.assertIn("(افرع_لو_لأ", after)

    def test_the_two_dumps_differ(self) -> None:
        """A lowering pass that did nothing would print the same tree twice."""
        assert self._dump
        parts = self._dump.split("؛ المستوى: متوسط")
        self.assertNotEqual(parts[0].split("؛ المستوى: عالي")[-1], parts[1])
