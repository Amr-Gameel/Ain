"""``.pdata`` checked against the unwinder that will actually consume it (M7).

Unwind data that is subtly wrong is worse than none: a debugger walks it and
believes the answer.  So this does not check our ``.pdata`` against a second
reading of the format by the same author -- it hands the data to **Windows'
own unwinder** and checks what comes back.

Two Windows entry points, and only one of them is a real witness:

* ``RtlCaptureStackBackTrace`` is **not** used here, deliberately.  It walks
  the ``x29`` chain and ignores ``.pdata`` entirely: it returns the identical,
  correct chain with right data, with deliberately wrong data, and with no
  ``.pdata`` at all.  It would have passed this feature before it was written.
* ``RtlVirtualUnwind`` takes the function entry and unwinds *with it*, so a
  wrong unwind word shows up immediately as a wrong ``sp``.

The witness program prints one line per unwind step.  What the checks below
rely on is that ``sp`` must rise monotonically -- a stack that unwinds
*downwards* is nonsense -- and that for عين's prologue the caller's ``sp`` is
exactly ``x29 + 16``.  Getting ``FrameSize`` wrong breaks both, which is how
the encoding was pinned down in the first place.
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

import ain_symbols  # noqa: E402
import pe_inspect  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: عين saves ``x29``/``x30`` and nothing else, and ``x29`` sits above the
#: locals -- so the caller's ``sp`` is always exactly this far above ``x29``.
PAIR = 16

STEP = re.compile(
    r"pc=([0-9a-f]+) sp=([0-9a-f]+) fp=([0-9a-f]+) مدخل=([0-9a-f]+)"
)

WITNESS = """
عام بره "ntdll" {
    @اسم("RtlCaptureContext") @نداء(سي)
    دالة اقبض_السياق(سياق: *مقاس)

    @اسم("RtlLookupFunctionEntry") @نداء(سي)
    دالة دوّر_على_مدخل(عنوان: مقاس، قاعدة: *مقاس، تاريخ: *فاضي؟): *فاضي؟

    @اسم("RtlVirtualUnwind") @نداء(سي)
    دالة فك_افتراضي(نوع_: ط٣٢، قاعدة: مقاس، عنوان: مقاس، مدخل: *فاضي،
        سياق: *مقاس، بيانات: *مقاس، إطار: *مقاس، مؤشرات: *فاضي؟): *فاضي؟
}

// السياق لازم يكون متحاذي، فهو عام مش على المكدس.
حط السياق: [١٢٨]مقاس = [٠؛ ١٢٨]

// أماكن `Sp` و`Pc` و`Fp` جوه `CONTEXT` بتاع arm64، بوحدات ٨ بايت.
// اتعرفوا بالتجربة: البرنامج بيقارنهم بعنوان متغير محلي وبعنوان الدالة.
خلي فهرس_الإطار: مقاس = ٣٠
خلي فهرس_المكدس: مقاس = ٣٢
خلي فهرس_العداد: مقاس = ٣٣

دالة جوّه() {
    حط علامة: مقاس = ٠
    حط قاعدة: مقاس = ٠
    حط إطار: مقاس = ٠
    حط بيانات: مقاس = ٠
    حط عنوان_محلي: مقاس = ٠
    على مسؤوليتي {
        عنوان_محلي = (&علامة) زي مقاس
        اقبض_السياق(&السياق[٠])
    }
    خلي مرجع: دالة() = جوّه
    حط مرساة: مقاس = ٠
    على مسؤوليتي { مرساة = مرجع زي مقاس }
    اطبع("مرساة: {مرساة:x}")
    اطبع("محلي: {عنوان_محلي:x}")

    حط عداد: مقاس = ٠
    حط مكدس: مقاس = ٠
    حط ف: مقاس = ٠
    على مسؤوليتي {
        عداد = السياق[فهرس_العداد]
        مكدس = السياق[فهرس_المكدس]
    }
    اطبع("تخطيط: عداد={عداد:x} مكدس={مكدس:x}")

    حط ي: مقاس = ٠
    طول ما ي < ١٢ {
        حط مدخل: مقاس = ٠
        على مسؤوليتي {
            لو فيه م = دوّر_على_مدخل(عداد، &قاعدة، مفيش) { مدخل = م زي مقاس }
            ف = السياق[فهرس_الإطار]
        }
        اطبع("pc={عداد:x} sp={مكدس:x} fp={ف:x} مدخل={مدخل:x}")
        لو مدخل == ٠ { اخرج }
        على مسؤوليتي {
            _ = فك_افتراضي(٠، قاعدة، عداد، مدخل زي *فاضي، &السياق[٠]،
                &بيانات، &إطار، مفيش)
            عداد = السياق[فهرس_العداد]
            مكدس = السياق[فهرس_المكدس]
        }
        لو عداد == ٠ { اخرج }
        ي += ١
    }
}

دالة وسط() { جوّه() }
دالة فوق() { وسط() }
دالة ابدأ() { فوق() }
"""

#: The same witness, but with a middle function too long for a packed word.
#: ``FunctionLength`` there is 11 bits of words -- 8188 bytes -- so anything
#: bigger needs an ``.xdata`` record with explicit unwind codes instead, and
#: the walk has to come out identical either way.
NEWLINE = chr(10)

#: Built by repetition rather than written out: the point is only that the
#: function comes out over 8188 bytes so it cannot use a packed word.
_FILLER = NEWLINE.join(
    "    ك += ن * %d" % (i % 97 + 1) for i in range(3000)
)

LONG = WITNESS.replace(
    "دالة وسط() { جوّه() }",
    NEWLINE.join([
        "دالة وسط() {",
        "    حط ك: ص٦٤ = ٠",
        "    حط ن: ص٦٤ = ٣",
        _FILLER,
        "    لو ك == ٩٩٩٩٩٩٩٩٩ { ك += ١ }",
        "    جوّه()",
        "}",
    ]),
)


class Pdata(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-pdata-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, unwind: bool) -> str:
        assert self._exe and self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        out = os.path.join(self._tmp.name, name + ".exe")
        source = LONG if name in ("طويلة", "تغطية") else WITNESS
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        argv = [self._exe, "ابني", src, "--مكتبة", LIBRARY, "--ناتج", out,
                "--رموز"]
        if unwind:
            argv.append("--فك_المكدس")
        done = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(
            done.returncode, 0,
            "الترجمة وقعت:\n%s" % done.stderr.decode("utf-8", "replace"),
        )
        return out

    def steps(self, exe: str):
        """``(pc, sp, fp, entry)`` per unwind step, innermost first."""
        ran = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        text = ran.stdout.decode("utf-8", "replace")
        self.assertEqual(ran.returncode, 0, text)
        rows = [
            tuple(int(g, 16) for g in m.groups())
            for m in (STEP.match(l) for l in text.splitlines())
            if m
        ]
        self.assertTrue(rows, "الشاهد ما طلّعش ولا خطوة:\n%s" % text)
        return rows, text

    def test_windows_finds_an_entry_for_every_ain_function(self) -> None:
        rows, _ = self.steps(self.build("شاهد", True))
        # The last row is the one that stopped the walk: the runtime's entry
        # stub, which is hand-written assembly and rightly has no entry.
        for pc, _, _, entry in rows[:-1]:
            self.assertNotEqual(entry, 0, "مفيش مدخل للعنوان 0x%x" % pc)
        self.assertEqual(rows[-1][3], 0)
        self.assertGreaterEqual(len(rows), 5, "السلسلة قصيرة أوي")

    def test_the_unwound_stack_pointer_only_ever_rises(self) -> None:
        """A stack that unwinds downwards is nonsense.

        This is what catches a wrong ``FrameSize``: an over-large one sends
        ``sp`` past the caller's frame and the next step comes back *below* it.
        """
        rows, text = self.steps(self.build("صاعد", True))
        pointers = [sp for _, sp, _, _ in rows]
        for before, after in zip(pointers, pointers[1:]):
            self.assertLess(
                before, after, "المكدس نزل وهو بيتفك:\n%s" % text
            )

    def test_the_callers_stack_pointer_is_the_frame_pointer_plus_the_pair(
        self,
    ) -> None:
        """عين saves only ``x29``/``x30``, above the locals -- so ``x29 + 16``.

        Windows computes the caller's ``sp`` as ``x29 + FrameSize``, which is
        why ``FrameSize`` is 16 here and not 16 plus the locals.  Checking the
        arithmetic directly pins that down: it fails for any other value.
        """
        rows, text = self.steps(self.build("إطار", True))
        for (_, _, fp, _), (_, sp, _, _) in zip(rows, rows[1:]):
            self.assertEqual(
                sp, fp + PAIR,
                "‏sp بتاع اللي نادى مش x29 + %d:\n%s" % (PAIR, text),
            )

    def test_the_chain_names_the_right_functions(self) -> None:
        exe = self.build("سلسلة", True)
        rows, _ = self.steps(exe)
        with open(exe, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        base, _, table = ain_symbols.find_table(data, image)
        anchor = next(a for a, _, n in table if n.endswith(".جوه"))
        # The program prints its own address for ``جوه``; ASLR moved the image.
        ran = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        text = ran.stdout.decode("utf-8", "replace")
        live = int(
            next(l for l in text.splitlines() if l.startswith("مرساة:"))
            .split(":", 1)[1].strip(), 16
        )
        shift = live - anchor
        names = []
        for pc, _, _, _ in rows:
            where = pc - shift
            names.append(
                next((n for a, l, n in table if a <= where < a + l), None)
            )
        self.assertEqual(
            names[:4],
            ["سلسلة.جوه", "سلسلة.وسط", "سلسلة.فوق", "سلسلة.ابدا"],
        )

    def test_a_function_too_long_to_pack_still_unwinds(self) -> None:
        """The ``.xdata`` path: explicit unwind codes instead of a packed word.

        The packed word carries the function length in 11 bits of words, so a
        function over 8188 bytes cannot use it.  Before ``.xdata`` those
        functions got no entry at all -- and a function with no entry is
        treated as a leaf, which silently truncates any stack walk that passes
        through it.  Here the walk has to come out with the same
        ``sp == x29 + 16`` arithmetic as every other frame.
        """
        exe = self.build("طويلة", True)
        with open(exe, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        sections = {s.name: s for s in image.sections}
        self.assertIn(".xdata", sections, "مفيش .xdata مع دالة طويلة")

        rows, text = self.steps(exe)
        for _, _, _, entry in rows[:-1]:
            self.assertNotEqual(entry, 0, "دالة من غير مدخل: %s" % text)
        for (_, _, fp, _), (_, sp, _, _) in zip(rows, rows[1:]):
            self.assertEqual(sp, fp + PAIR, "الفك غلط عبر .xdata: %s" % text)

    def test_every_function_gets_an_entry(self) -> None:
        """Coverage: an uncovered function truncates walks that cross it."""
        import struct

        exe = self.build("تغطية", True)
        with open(exe, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        _, _, table = ain_symbols.find_table(data, image)
        pdata = {s.name: s for s in image.sections}[".pdata"]
        entries = pdata.virtual_size // 8
        self.assertEqual(
            entries, len(table),
            "‏%d دالة و%d مدخل فك" % (len(table), entries),
        )
        # And at least one of them must be the extended kind, or this program
        # never exercised ``.xdata`` and the test above is the only cover.
        extended = sum(
            1 for i in range(entries)
            if struct.unpack_from(
                "<II", data, pdata.pointer_to_raw_data + i * 8)[1] & 3 == 0
        )
        self.assertGreater(extended, 0, "مفيش ولا مدخل ممتد")

    def test_without_the_flag_windows_has_nothing_to_find(self) -> None:
        """The control that makes the rest mean something.

        If ``RtlLookupFunctionEntry`` found entries here too, the checks above
        would be measuring somebody else's ``.pdata``, not ours.
        """
        rows, _ = self.steps(self.build("بلا", False))
        self.assertEqual(rows[0][3], 0, "لقى مدخل من غير «--فك_المكدس»")

    def test_the_section_is_sorted_and_well_formed(self) -> None:
        """Windows binary-searches ``.pdata``; an unsorted table breaks it."""
        import struct

        exe = self.build("مرتب", True)
        with open(exe, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        sections = {s.name: s for s in image.sections}
        self.assertIn(".pdata", sections, "مفيش قسم .pdata")
        pdata = sections[".pdata"]
        self.assertEqual(pdata.virtual_size % 8, 0)
        previous = -1
        seen = 0
        for i in range(pdata.virtual_size // 8):
            begin, word = struct.unpack_from(
                "<II", data, pdata.pointer_to_raw_data + i * 8
            )
            if begin == 0 and word == 0:
                continue
            self.assertGreater(begin, previous, "‏.pdata مش مرتّب")
            previous = begin
            self.assertEqual(word & 3, 1, "الكلمة مش مضغوطة")
            self.assertEqual((word >> 21) & 3, 3, "‏CR مش ٣")
            self.assertEqual((word >> 23) & 0x1FF, 1, "حجم الإطار مش ١٦")
            self.assertGreater((word >> 2) & 0x7FF, 0, "طول الدالة صفر")
            seen += 1
        self.assertGreater(seen, 3)
