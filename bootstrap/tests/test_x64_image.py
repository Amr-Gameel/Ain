"""An x64 image built by the عين toolchain, disassembled and **run** (M8).

``مترجم/أدوات/اعمل_صورة_س٦٤.عين`` assembles a small Windows x64 program out of
``خلفية.مشفر_س٦٤`` (the encoder), ``مجمّع`` (labels, symbols and fixups) and
``ملف_تنفيذي`` (the PE writer), and writes it to disk.  Nothing in it is a
hand-written byte.

``test_x64_encoder.py`` checks single instructions against capstone.  This
checks the parts that only show up once instructions are put together and
given addresses:

* a RIP-relative displacement is measured from the **end of the instruction**,
  not from the field it sits in -- an off-by-four that a single-instruction
  test cannot see because there are no addresses in it;
* an imported function is *called through* its ``.idata`` slot, not called at
  it;
* the PE writer's x64 path produces an image Windows will actually load.

And the run is the point.  A wrong displacement does not produce a different
instruction -- it produces a jump into the middle of something else.  The only
check that catches that is the processor: this laptop is arm64 and runs x64
under emulation, so the program either prints its string and exits 42 or it
does neither.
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

TOOL = os.path.join(PROJECT, "مترجم", "أدوات", "اعمل_صورة_س٦٤.عين")
BUILD_TIMEOUT = 600.0

MESSAGE = "أهلا من x64\n".encode("utf-8")
EXIT_CODE = 42

#: What the program is meant to be, instruction by instruction.  Written from
#: the tool's source read as intent, not pasted back from its output -- an
#: expectation copied off the thing it checks proves nothing.
INTENDED = [
    ("sub", "rsp, 0x38"),
    ("mov", None),                      # ecx = STD_OUTPUT_HANDLE
    ("call", None),                     # [rip + __imp_GetStdHandle]
    ("mov", "rcx, rax"),
    ("lea", None),                      # rdx = &الرسالة
    ("mov", "r8d, 0x12"),
    ("lea", "r9, [rsp + 0x28]"),
    ("xor", "rax, rax"),
    ("mov", "qword ptr [rsp + 0x20], rax"),
    ("call", None),                     # [rip + __imp_WriteFile]
    ("mov", "ecx, 0x2a"),
    ("call", None),                     # [rip + __imp_ExitProcess]
    ("int3", ""),
]


class X64Image(unittest.TestCase):
    """The encoder, the assembler and the PE writer, end to end."""

    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _image: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest("مفيش %s" % TOOL)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-img-",
                                             ignore_cleanup_errors=True)
        tool = os.path.join(cls._tmp.name, "اعمل.exe")
        ok, text = stage0_build(TOOL, tool)
        if not ok:
            raise AssertionError("أداة الصورة مش بتترجم:\n%s" % text)
        image = os.path.join(cls._tmp.name, "أهلا.exe")
        done = subprocess.run([tool, image], capture_output=True,
                              timeout=BUILD_TIMEOUT)
        if not os.path.exists(image):
            raise AssertionError(
                "الصورة ما اتكتبتش: %s"
                % (done.stdout + done.stderr).decode("utf-8", "replace"))
        cls._image = image

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def test_the_image_is_a_well_formed_x64_pe(self) -> None:
        import pe_inspect

        assert self._image
        with open(self._image, "rb") as handle:
            raw = handle.read()
        image = pe_inspect.parse_pe(raw)
        self.assertEqual(image.machine_name, "AMD64")
        names = [section.name for section in image.sections]
        self.assertIn(".text", names)
        self.assertIn(".rdata", names)
        self.assertIn(".idata", names)

    def test_capstone_reads_the_program_that_was_meant(self) -> None:
        try:
            from capstone import CS_ARCH_X86, CS_MODE_64, Cs
        except ImportError:
            raise unittest.SkipTest("مفيش capstone في المفسّر ده")
        import pe_inspect

        assert self._image
        with open(self._image, "rb") as handle:
            raw = handle.read()
        image = pe_inspect.parse_pe(raw)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        code = raw[start:start + text.virtual_size]
        base = image.optional.image_base + text.virtual_address

        seen = [(one.mnemonic, one.op_str)
                for one in Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, base)]
        self.assertEqual(len(seen), len(INTENDED),
                         "عدد التعليمات مختلف: %s" % (seen,))
        for (want, operands), (got, got_operands) in zip(INTENDED, seen):
            self.assertEqual(got, want, "الاسم مختلف: %s" % (seen,))
            if operands is not None:
                self.assertEqual(got_operands, operands,
                                 "المعاملات مختلفة: %s" % (seen,))

    def test_it_prints_and_exits(self) -> None:
        """The addresses are right because the processor says so."""
        assert self._image
        try:
            done = subprocess.run([self._image], capture_output=True,
                                  timeout=60)
        except OSError as failure:
            # Not being able to *launch* an x64 image is a different thing
            # from launching it and getting the wrong answer.  Only the first
            # is a reason to skip; conflating them is how a test goes quiet
            # exactly when it should shout.
            raise unittest.SkipTest("الجهاز ده مش بيشغّل صور x64: %s" % failure)
        self.assertEqual(done.stdout, MESSAGE,
                         "الخرج مختلف: %r" % (done.stdout,))
        self.assertEqual(done.returncode, EXIT_CODE,
                         "كود الخروج مختلف: %d" % done.returncode)


if __name__ == "__main__":
    unittest.main(verbosity=2)
