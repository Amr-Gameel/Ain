"""The disassembler against Windows' own arm64 binaries.

Every other check in this project compares two implementations *we* wrote: two
A64 decoders, stage 0 against stage 1, the assembler's tables against the test
suite's.  That catches transcription slips, and it caught many.  What it cannot
catch is a **shared misconception** -- when both implementations were written
from the same wrong memory, they agree with each other and the differential
test stays silent.

One did slip through exactly that way: the ``PAC`` hint names were interleaved
(``paciaz, autiaz, paciasp, …``) in both decoders, where the architecture
groups them (``paciaz, paciasp, pacibz, pacibsp, autiaz, …``).  Both agreed.
Both were wrong.

So this module checks against something nobody here wrote: the ``.pdata``
unwind metadata Microsoft's compiler emitted for the system DLLs.  The unwind
data and our disassembler describe the same prologues by completely
independent routes, so they can only agree if both are right.
"""

from __future__ import annotations

import os
import platform
import re
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402

SYSTEM32 = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32")

#: Enough binaries that a single odd one cannot carry the whole test.
LIBRARIES = ("kernel32.dll", "ntdll.dll", "user32.dll", "advapi32.dll",
             "ole32.dll", "shell32.dll", "gdi32.dll")

#: ``CR`` in a packed unwind word: how the return address is handled.
CR_UNCHAINED_NO_LR = 0
CR_SIGNED_WITH_PACIBSP = 2
CR_CHAINED = 3


def packed_entries(path: str):
    """``(prologue words, unwind word)`` for every packed ``.pdata`` entry."""
    with open(path, "rb") as handle:
        data = handle.read()
    image = pe_inspect.parse_pe(data)
    if image.machine_name != "ARM64":
        return
    sections = {s.name: s for s in image.sections}
    if ".pdata" not in sections or ".text" not in sections:
        return
    pdata, text = sections[".pdata"], sections[".text"]
    text_end = text.virtual_address + text.virtual_size
    previous = -1
    for i in range(pdata.virtual_size // 8):
        begin, unwind = struct.unpack_from(
            "<II", data, pdata.pointer_to_raw_data + i * 8
        )
        # ``.pdata`` is sorted by address, so the first entry that does not
        # ascend is not part of the table.  These libraries are ARM64X -- they
        # carry x64 content beside the ARM64 code, and ``.pdata``'s virtual
        # size covers more than the ARM64 function table.  Reading past the
        # end yields entries that decode into plausible-looking nonsense
        # (a "function" 978 KB long, or eight bytes long), so stop here
        # rather than filter afterwards.
        if begin <= previous:
            break
        if not (text.virtual_address <= begin < text_end - 16):
            break
        previous = begin
        if unwind & 3 == 0:          # points at .xdata; not our concern here
            continue
        offset = text.pointer_to_raw_data + (begin - text.virtual_address)
        words = [
            struct.unpack_from("<I", data, offset + k * 4)[0] for k in range(4)
        ]
        yield words, unwind


def available() -> list[str]:
    return [
        os.path.join(SYSTEM32, name)
        for name in LIBRARIES
        if os.path.isfile(os.path.join(SYSTEM32, name))
    ]


class AgainstWindows(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        if platform.system() != "Windows":
            raise unittest.SkipTest("مش ويندوز")
        cls._libraries = available()
        if not cls._libraries:
            raise unittest.SkipTest("مفيش مكتبات نظام arm64")

    def test_signed_functions_start_with_pacibsp(self) -> None:
        """``CR=2`` means the return address was signed with ``pacibsp``.

        So every such function must literally begin with that instruction.
        This is the check that would have caught the interleaved hint table:
        with the old names, not one of these matched.
        """
        checked = 0
        for path in self._libraries:
            for words, unwind in packed_entries(path):
                if (unwind >> 21) & 3 != CR_SIGNED_WITH_PACIBSP:
                    continue
                checked += 1
                self.assertEqual(
                    arm64_decoder.disasm(words[0]), "pacibsp",
                    "%s: CR=2 مش بادئة بـpacibsp" % os.path.basename(path),
                )
        self.assertGreater(checked, 1000, "عدد الدوال اللي اتفحصت قليل")

    def test_chained_functions_set_up_a_frame(self) -> None:
        """``CR=3`` means the ``<x29,lr>`` pair is saved and ``x29`` set.

        Somewhere in the first few instructions there must be an ``stp`` of
        that pair and a ``mov x29, sp`` -- which is also the shape عين emits,
        so this doubles as a check on the encoding we are about to write.
        """
        checked = 0
        for path in self._libraries:
            for words, unwind in packed_entries(path):
                if (unwind >> 21) & 3 != CR_CHAINED:
                    continue
                text = [arm64_decoder.disasm(w) for w in words]
                self.assertTrue(
                    any(t.startswith("stp x29, x30, [sp,") for t in text),
                    "CR=3 من غير حفظ الزوج: %s" % text,
                )
                self.assertIn("mov x29, sp", text)
                checked += 1
        self.assertGreater(checked, 0, "مفيش ولا دالة CR=3 اتفحصت")

    def test_the_saved_register_count_matches_the_prologue(self) -> None:
        """``RegI`` counts the saved non-volatile integer registers.

        Counted two independent ways: the unwind word says how many, and the
        disassembled prologue shows them being stored.  We only look at the
        first few instructions, so the disassembly can undercount -- hence
        ``>=`` rather than ``==``.  It can never legitimately *over*count, so
        a violation means one side is misreading the same bytes.
        """
        saved = re.compile(r"^(?:stp|str) (x1[9]|x2[0-8])(?:, (x1[9]|x2[0-8]))?, ")
        checked = 0
        for path in self._libraries:
            for words, unwind in packed_entries(path):
                seen = set()
                for word in words:
                    match = saved.match(arm64_decoder.disasm(word))
                    if match:
                        seen.update(g for g in match.groups() if g)
                if not seen:
                    continue
                reg_i = (unwind >> 16) & 0xF
                self.assertGreaterEqual(
                    reg_i,
                    len(seen),
                    "%s: بيحفظ %s بس RegI=%d"
                    % (os.path.basename(path), sorted(seen), reg_i),
                )
                checked += 1
        self.assertGreater(checked, 500, "عدد قليل جدا للفحص")

    def test_unchained_functions_do_not_save_the_link_register(self) -> None:
        """``CR=0`` means the frame is unchained and ``lr`` is never stored.

        These are the leaf functions.  If our decoder were mangling the
        register fields of ``stp``/``str`` we would expect to see ``x30``
        stored here, in the one place the metadata says it cannot be.
        """
        checked = 0
        for path in self._libraries:
            for words, unwind in packed_entries(path):
                if (unwind >> 21) & 3 != CR_UNCHAINED_NO_LR:
                    continue
                for word in words:
                    text = arm64_decoder.disasm(word)
                    self.assertNotIn(
                        "x30, [sp", text, "CR=0 بس بيحفظ lr: %s" % text
                    )
                checked += 1
        self.assertGreater(checked, 100, "عدد قليل جدا للفحص")
