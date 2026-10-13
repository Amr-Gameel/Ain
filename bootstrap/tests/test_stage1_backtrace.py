"""A program that stops on purpose prints the call chain by name (M7).

This is M7's stated acceptance test.  The trace is produced by walking the
``x29`` frame chain, which works because every ordinary عين function begins
``stp x29, x30, [sp, #-16]!`` then ``mov x29, sp`` -- so ``[x29]`` is the
caller's frame and ``[x29+8]`` its return address.  Nothing in the *walk* is
specific to Windows: no ``.pdata``, no ``RtlVirtualUnwind``, no loader help,
which is the reason it was built this way rather than on unwind tables.

Writing the trace goes through ``__ain_write``, which a freestanding build only
has once the program installs an output hook (``نظام.عند_الطباعة``); with one,
the same walker runs in a kernel -- that half is judged under QEMU in
``test_kernel_qemu.PrintHook``, and this file covers the hosted build.

The checks are about the *shape* of the trace, not just its presence:

* a known chain must come out innermost first, in exactly that order -- a walk
  that reversed the chain, or lost a link, or repeated one, would print the
  right set of names and fail here anyway;
* recursion ``ن`` levels deep must print ``ن`` frames, so a walker that stops
  after the first frame cannot pass;
* the trace has to disappear entirely without ``--رموز``;
* a frame *between* two named ones whose return address is not in the symbol
  table (C code that called back into عين) gets a marker line of its own, where
  it used to be skipped without a word -- the runtime's own frames before the
  first name and the entry stub after the last are still left out.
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
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: Must match ``حد_الإطارات`` in ``مترجم/بيئة_التشغيل.عين``.
FRAME_LIMIT = 64

HEADER = "سلسلة النداء:"
AT = "  عند "

#: Distinct names in a known nesting order.
CHAIN = """
دالة جوّه(ن: ص٦٤) {
    لو ن > 10 { وقّف("الرقم أكبر من المسموح") }
}

دالة وسط(ن: ص٦٤) { جوّه(ن) }

دالة فوق(ن: ص٦٤) { وسط(ن) }

دالة ابدأ() {
    اطبع("قبل الوقفة")
    فوق(42)
}
"""

#: A trap rather than an explicit ``وقّف``.  This one reaches ``__ain_panic``
#: through ``__ain_trap``, so it exercises the other entry into the walker and
#: puts two runtime frames between the walker and the first عين function.
TRAP = """
دالة اقسم(أ: ص٦٤، ب: ص٦٤): ص٦٤ { رجّع أ / ب }

دالة احسب(ن: ص٦٤): ص٦٤ { رجّع اقسم(100، ن) }

دالة ابدأ() {
    اطبع("قبل القسمة")
    اطبع("{احسب(0)}")
}
"""

#: ``qsort`` from libSystem calls back into عين, and the comparator traps: the chain has libc's frame
#: between ``قارن`` and ``رتّب``, and nothing in the symbol table for it.
FOREIGN = """
بره "libSystem" {
    @اسم("qsort") @نداء(سي)
    دالة رتّب_خام(
        أساس: *ص٦٤،
        عدد: مقاس،
        حجم: مقاس،
        مقارنة: مقاس)
}

حط حد: مقاس = ٢

@نداء(سي)
دالة قارن(أ: *ثابت ص٦٤، ب: *ثابت ص٦٤): ص٣٢ {
    _ = أ
    _ = ب
    خلي جدول: [٣]ص٣٢ = [١، ٢، ٣]
    حد += ٢
    رجّع جدول[حد]
}

دالة رتّب(أرقام: &[٤]ص٦٤) {
    على مسؤوليتي { رتّب_خام(&أرقام[٠] زي *ص٦٤، ٤، ٨، قارن زي مقاس) }
}

دالة ابدأ() {
    حط أرقام: [٤]ص٦٤ = [٤، ٣، ٢، ١]
    رتّب(&أرقام)
}
"""

UNKNOWN = "؟ (إطار مش في جدول الأسامي)"

#: One function, ``ن`` frames deep -- the count is the whole point.
DEEP = """
دالة انزل(ن: ص٦٤) {
    لو ن == 0 { وقّف("وصلنا القاع") }
    انزل(ن - 1)
}

دالة ابدأ() {
    انزل(%d)
}
"""


class Backtrace(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-backtrace-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_program(self, name: str, source: str, symbols: bool = True) -> str:
        """Builds and runs a program that stops, and returns what it wrote."""
        assert self._exe and self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        out = os.path.join(self._tmp.name, name + ".exe")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        argv = [self._exe, "ابني", src, "--مكتبة", LIBRARY, "--ناتج", out]
        if symbols:
            argv.append("--رموز")
        built = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(
            built.returncode, 0,
            "الترجمة وقعت:\n%s" % built.stderr.decode("utf-8", "replace"),
        )
        ran = subprocess.run([out], capture_output=True, timeout=RUN_TIMEOUT)
        # ``وقّف`` exits with the trap code; a zero here means it never stopped.
        self.assertNotEqual(ran.returncode, 0, "البرنامج ما وقفش")
        return ran.stderr.decode("utf-8", "replace")

    def frames(self, text: str) -> list[str]:
        return [
            line[len(AT):].strip()
            for line in text.splitlines()
            if line.startswith(AT)
        ]

    def test_the_chain_comes_out_innermost_first(self) -> None:
        text = self.run_program("سلسلة", CHAIN)
        self.assertIn(HEADER, text)
        # The module name is the source file's; the identifiers are stored
        # normalised, so ``ابدأ`` is written ``ابدا`` and ``جوّه`` is ``جوه``.
        self.assertEqual(
            self.frames(text),
            ["سلسلة.جوه", "سلسلة.وسط", "سلسلة.فوق", "سلسلة.ابدا"],
        )

    def test_a_trap_traces_the_same_way_an_explicit_stop_does(self) -> None:
        """Division by zero, which arrives via ``__ain_trap``.

        The runtime's own frames (``__ain_trap``, ``__ain_panic``) sit between
        the walker and the first عين function.  They are not in the symbol
        table, so they must be skipped rather than printed as garbage -- and
        the عين functions underneath them must still all come out.
        """
        text = self.run_program("قسمة", TRAP)
        self.assertIn("قسمة على صفر", text)
        self.assertEqual(
            self.frames(text), ["قسمة.اقسم", "قسمة.احسب", "قسمة.ابدا"]
        )

    @unittest.skipUnless(sys.platform == "darwin", "الاستيراد من libSystem: على ماك بس")
    def test_a_foreign_frame_in_the_middle_gets_a_marker(self) -> None:
        """A libc frame between two عين functions is one line, not a silent gap.

        Before this the chain read ``قارن``, ``رتب``, ``ابدا`` -- as if ``رتّب`` had called ``قارن``
        itself.  Nothing is printed for the runtime frames ahead of the first name or the entry stub
        after the last, so the other tests in this file still see exactly their own functions.
        """
        frames = self.frames(self.run_program("غريب", FOREIGN))
        self.assertEqual(frames[0], "غريب.قارن")
        self.assertEqual(frames[-2:], ["غريب.رتب", "غريب.ابدا"])
        middle = frames[1:-2]
        self.assertGreaterEqual(len(middle), 1, frames)
        self.assertEqual(set(middle), {UNKNOWN}, frames)

    def test_recursion_prints_one_frame_per_level(self) -> None:
        """Five recursive calls plus the one that stopped: six frames.

        A walker that read the same frame every time, or stopped after one,
        would still print a name -- this is the check that says how many.
        """
        text = self.run_program("عمق", DEEP % 5)
        got = self.frames(text)
        self.assertEqual(got, ["عمق.انزل"] * 6 + ["عمق.ابدا"])

    def test_a_runaway_chain_stops_at_the_limit(self) -> None:
        """The frame chain is not trusted: a bad ``x29`` must not loop forever."""
        text = self.run_program("كتير", DEEP % 200)
        self.assertEqual(len(self.frames(text)), FRAME_LIMIT)

    def test_no_flag_means_no_trace(self) -> None:
        text = self.run_program("ساكت", CHAIN, symbols=False)
        self.assertNotIn(HEADER, text)
        self.assertEqual(self.frames(text), [])
        # The stop message itself is unaffected.
        self.assertIn("الرقم أكبر من المسموح", text)

    def test_the_message_still_comes_before_the_trace(self) -> None:
        text = self.run_program("ترتيب", CHAIN)
        self.assertLess(
            text.index("الرقم أكبر من المسموح"), text.index(HEADER),
            "التتبّع اتكتب قبل سبب الوقفة",
        )
