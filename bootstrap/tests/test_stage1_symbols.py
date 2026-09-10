"""The function-name table emitted behind ``--رموز`` (M7).

A stack trace needs to turn a return address into a name, which needs the image
to carry a table of ``(address, length, name)`` for every function.  This tests
the table itself; walking the frame chain to *produce* a trace is the next
piece and is tested separately.

The table is checked against something the compiler did not put there: the code
itself.  Every address the table claims is a function start must actually have
a function prologue at it, and the extents must not overlap.  A table built
from the wrong offsets would still look internally consistent -- it is the
disassembly that says whether it describes the code that got emitted.
"""

from __future__ import annotations

import os
import struct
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
import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0

#: Four functions calling one another, so the table has a chain to describe.
#: ``وقّف`` drags a library function in as well, which is what makes the test
#: cover more than the file being compiled.
SOURCE = """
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

#: What the compiler stores is the normalised identifier -- hamza and shadda
#: folded -- so ``ابدأ`` is written ``ابدا`` and ``جوّه`` is written ``جوه``.
EXPECTED = {"تلات.ابدا", "تلات.فوق", "تلات.وسط", "تلات.جوه"}


class SymbolTable(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None
    _source: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-symbols-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe
        cls._source = os.path.join(cls._tmp.name, "تلات.عين")
        with open(cls._source, "w", encoding="utf-8") as handle:
            handle.write(SOURCE)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, symbols: bool) -> str:
        assert self._exe and self._tmp and self._source
        out = os.path.join(self._tmp.name, name)
        argv = [self._exe, "ابني", self._source, "--مكتبة", LIBRARY, "--ناتج", out]
        if symbols:
            argv.append("--رموز")
        done = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(
            done.returncode, 0,
            "الترجمة وقعت:\n%s" % done.stderr.decode("utf-8", "replace"),
        )
        return out

    def table(self, path: str):
        with open(path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        return data, image, ain_symbols.find_table(data, image)

    def test_the_table_names_every_function_in_the_program(self) -> None:
        _, _, found = self.table(self.build("معاها.exe", True))
        self.assertIsNotNone(found, "مفيش جدول أسامي مع «--رموز»")
        _, _, rows = found
        names = {name for _, _, name in rows}
        self.assertTrue(
            EXPECTED <= names, "ناقص من الجدول: %s" % sorted(EXPECTED - names)
        )
        # The library function the program reaches through ``وقّف`` is in the
        # table too: the table covers the image, not just the file.
        self.assertTrue(
            any(name.startswith("نواة.") for name in names),
            "مفيش ولا دالة من المكتبة في الجدول: %s" % sorted(names),
        )

    def test_every_address_in_the_table_starts_a_function(self) -> None:
        """The table against the code, not against itself."""
        data, image, found = self.table(self.build("مقدمات.exe", True))
        assert found
        base, _, rows = found
        text = {s.name: s for s in image.sections}[".text"]
        for address, _, name in rows:
            offset = text.pointer_to_raw_data + (address - base - text.virtual_address)
            words = [
                struct.unpack_from("<I", data, offset + i * 4)[0] for i in range(2)
            ]
            first, second = (arm64_decoder.disasm(w) for w in words)
            self.assertTrue(
                first.startswith("stp x29, x30, [sp,"),
                "%s: أول تعليمة مش حفظ الإطار: %s" % (name, first),
            )
            self.assertEqual(second, "mov x29, sp", "%s" % name)

    def test_the_extents_do_not_overlap_and_stay_inside_the_code(self) -> None:
        data, image, found = self.table(self.build("مدايات.exe", True))
        assert found
        base, _, rows = found
        text = {s.name: s for s in image.sections}[".text"]
        low = base + text.virtual_address
        high = low + text.virtual_size
        ordered = sorted(rows)
        for (a1, l1, n1), (a2, _, n2) in zip(ordered, ordered[1:]):
            self.assertLessEqual(a1 + l1, a2, "«%s» بتتداخل مع «%s»" % (n1, n2))
        last, length, name = ordered[-1]
        self.assertLessEqual(last + length, high, "«%s» بتخرج بره .text" % name)
        self.assertGreaterEqual(ordered[0][0], low)

    def test_without_the_flag_there_is_no_table(self) -> None:
        """``--رموز`` is opt-in, and has to stay that way.

        Stage 0 is frozen (D-12) and will never emit this table, so a stage 1
        that emitted it unconditionally would end byte-identical output between
        the two for every program at once.
        """
        _, _, found = self.table(self.build("من_غيرها.exe", False))
        self.assertIsNone(found, "الجدول اتطلّع من غير «--رموز»")

    def test_the_table_costs_exactly_what_it_should(self) -> None:
        """``.rdata`` grows by the table and by nothing else.

        File size is the wrong thing to measure -- it is rounded up to the file
        alignment, so a small table hides inside the padding and both builds
        come out the same size.  Virtual sizes are exact.

        ``.text`` grows too, but for a different reason: the flag also emits
        ``__ain_backtrace`` and ``__ain_symbolize``, which is what reads this
        table.  That growth is bounded here so the flag cannot start dragging
        in something larger unnoticed.
        """
        _, big, found = self.table(self.build("كبيرة.exe", True))
        _, small, _ = self.table(self.build("صغيرة.exe", False))
        assert found
        _, _, rows = found

        def sizes(image):
            return {s.name: s.virtual_size for s in image.sections}

        grew = sizes(big)[".rdata"] - sizes(small)[".rdata"]
        wanted = 8 + 16 * len(rows) + sum(
            4 + len(name.encode("utf-8")) for _, _, name in rows
        )
        # Alignment padding before the table can add up to 7 bytes.
        self.assertLessEqual(wanted, grew, "‏.rdata مكبرش بقد الجدول")
        self.assertLess(grew - wanted, 8, "‏.rdata كبر أكتر من الجدول")
        code = sizes(big)[".text"] - sizes(small)[".text"]
        self.assertGreater(code, 0, "المشّاية ما اتطلّعتش")
        self.assertLess(code, 1024, "«--رموز» ضيفت كود أكتر من المشّاية بكتير")
