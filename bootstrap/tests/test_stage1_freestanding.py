"""``عين ابني --بدون_نظام``: an image with no operating system under it.

Part 4 §19.  A freestanding build emits **no entry stub** (the kernel names its
own ``_start`` with ``@تصدير @اسم("_start")``), **no runtime routines** and
**no imports** -- there is no ``WriteFile`` to call.  The one thing that must
still exist is ``__ain_trap``, because every trap in the language branches to
it; freestanding it spins on ``brk``/``wfi``, which is what §19 says to do
until ``نظام.عند_الوقف`` installs a hook.

This is checked on the image rather than by running it: a freestanding image
is not a Windows program and will not start.

**Why the flag needed a test at all.**  It was accepted long before it did
anything.  A build with ``--بدون_نظام`` produced an ordinary Windows image --
the whole runtime in ``.text`` and nine ``kernel32`` imports -- and said
nothing.  That is worse than refusing, because it looks like it worked.
:meth:`Freestanding.test_the_flag_is_not_a_no_op` is the guard against it
sliding back: the same source is built both ways and the two images must
differ in exactly the ways the flag promises.
"""

from __future__ import annotations

import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
SOURCES = os.path.join(STAGE1, "اختبارات", "بدون_نظام")
KERNEL = os.path.join(SOURCES, "01_نواة_بتنام.عين")
PRINTING = os.path.join(SOURCES, "02_اطبع_ممنوعة.عين")
#: Has both entry points, so the very same file builds hosted and freestanding.
BOTH_WAYS = os.path.join(SOURCES, "03_نفس_المصدر_بالطريقتين.عين")
#: A 2 KiB-aligned function, declared *before* ``_start`` and exported too.
VECTORS = os.path.join(SOURCES, "04_جدول_متجهات.عين")
BAD_ALIGN = os.path.join(SOURCES, "05_محاذاة_غلط.عين")
#: A hand-written exception handler: save, read ``ESR_EL1``, restore, ``eret``.
HANDLER = os.path.join(SOURCES, "06_معالج_مقاطعة.عين")
NAMED_SECTION = os.path.join(SOURCES, "07_قسم_مسمّى.عين")
LONG_SECTION = os.path.join(SOURCES, "08_اسم_قسم_طويل.عين")
IRQ = os.path.join(SOURCES, "09_مقاطعة_تلقائية.عين")
BAD_IRQ = os.path.join(SOURCES, "10_مقاطعة_غلط.عين")
HOOK = os.path.join(SOURCES, "11_خطاف_التوقف.عين")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
BUILD_TIMEOUT = 300.0

#: ``__ain_trap`` spinning, then the kernel's own loop.  Nothing else.
EXPECTED_TEXT = ["brk #2586", "wfi", "b #-4", "wfi", "b #-4"]


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def text_words(path: str) -> list[str]:
    """Every instruction in ``.text``, trailing zero padding dropped."""
    with open(path, "rb") as handle:
        data = handle.read()
    image = pe_inspect.parse_pe(data)
    for section in image.sections:
        if section.name != ".text":
            continue
        start = section.pointer_to_raw_data
        end = min(start + section.size_of_raw_data, len(data))
        words = [
            struct.unpack_from("<I", data, offset)[0]
            for offset in range(start, end - 3, 4)
        ]
        while words and words[-1] == 0:
            words.pop()
        return [arm64_decoder.disasm(word) for word in words]
    return []


def import_count(path: str) -> int:
    with open(path, "rb") as handle:
        image = pe_inspect.parse_pe(handle.read())
    return sum(len(descriptor.functions) for descriptor in image.imports)


class Freestanding(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY) or not os.path.isfile(KERNEL):
            raise unittest.SkipTest("مفيش مترجم المرحلة ١ ولا مصادر النواة")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-freestanding-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(
        self, entry: str, out_path: str, freestanding: bool
    ) -> subprocess.CompletedProcess:
        assert self._exe
        argv = [self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out_path]
        if freestanding:
            argv.append("--بدون_نظام")
        return subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)

    def test_a_freestanding_image_has_nothing_under_it(self) -> None:
        assert self._tmp
        out_path = os.path.join(self._tmp.name, "نواة.exe")
        done = self.build(KERNEL, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        self.assertEqual(import_count(out_path), 0, "الصورة فيها استيرادات")
        self.assertEqual(text_words(out_path), EXPECTED_TEXT)

    def test_the_entry_point_is_the_kernels_own_start(self) -> None:
        """No ``__ain_start`` stub: execution begins at the exported symbol.

        ``__ain_trap`` is emitted first, so the entry must point *past* it --
        at the fourth word, the kernel's own ``wfi``.
        """
        assert self._tmp
        out_path = os.path.join(self._tmp.name, "نواة_بداية.exe")
        done = self.build(KERNEL, out_path, True)
        self.assertEqual(done.returncode, 0)
        with open(out_path, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        text = next(s for s in image.sections if s.name == ".text")
        entry = image.optional.address_of_entry_point
        self.assertEqual(
            entry - text.virtual_address,
            4 * 3,
            "نقطة البداية مش عند «_start» بتاعة النواة",
        )

    def test_the_flag_is_not_a_no_op(self) -> None:
        """Built without the flag, the same source pulls in a whole runtime.

        The flag was once accepted and ignored; this is what says it is not.
        """
        assert self._tmp
        free = os.path.join(self._tmp.name, "free.exe")
        hosted = os.path.join(self._tmp.name, "hosted.exe")
        if not os.path.isfile(BOTH_WAYS):
            self.skipTest("مفيش المصدر اللي بيتبني بالطريقتين")
        self.assertEqual(self.build(BOTH_WAYS, free, True).returncode, 0)
        self.assertEqual(self.build(BOTH_WAYS, hosted, False).returncode, 0)
        self.assertEqual(import_count(free), 0)
        self.assertGreater(import_count(hosted), 0, "البناء العادي من غير استيرادات؟")
        self.assertLess(
            len(text_words(free)),
            len(text_words(hosted)) // 10,
            "الصورتين قريبين من بعض؛ يعني الخيار مش بيعمل حاجة",
        )

    def test_a_function_can_be_aligned_for_a_vector_table(self) -> None:
        """``@محاذاة(٢٠٤٨)`` on a function: ``VBAR_EL1`` requires it (§15).

        The section is page-aligned, so an alignment inside the section is a
        real alignment in memory.  The padding between functions is ``nop``,
        not zeros, because it is code.
        """
        assert self._tmp
        if not os.path.isfile(VECTORS):
            self.skipTest("مفيش برنامج جدول المتجهات")
        out_path = os.path.join(self._tmp.name, "متجهات.exe")
        done = self.build(VECTORS, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        end = min(start + text.size_of_raw_data, len(data))
        found = []
        for offset in range(start, end - 3, 4):
            word = struct.unpack_from("<I", data, offset)[0]
            if arm64_decoder.decode(word).mnemonic == "mrs":
                found.append(text.virtual_address + (offset - start))
        self.assertEqual(len(found), 1, "الـ«mrs» مش مرة واحدة")
        self.assertEqual(found[0] % 2048, 0, "الجدول مش متحاذي على ٢٠٤٨")

    def test_the_entry_is_the_export_named_start_not_the_first_one(self) -> None:
        """§19 names the entry ``_start``; it is not "whichever export is first".

        ``04_جدول_متجهات`` declares and exports the aligned vector table
        **before** ``_start``, so the older "first export wins" rule would have
        started the kernel inside its own exception table.
        """
        assert self._tmp
        if not os.path.isfile(VECTORS):
            self.skipTest("مفيش برنامج جدول المتجهات")
        out_path = os.path.join(self._tmp.name, "متجهات_بداية.exe")
        done = self.build(VECTORS, out_path, True)
        self.assertEqual(done.returncode, 0)
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        entry = image.optional.address_of_entry_point
        word = struct.unpack_from(
            "<I", data, text.pointer_to_raw_data + (entry - text.virtual_address)
        )[0]
        self.assertEqual(arm64_decoder.disasm(word), "wfi", "البداية مش عند «_start»")
        self.assertNotEqual(entry % 2048, 0, "البداية وقعت على الجدول المتحاذي")

    def test_a_bad_alignment_is_refused(self) -> None:
        assert self._tmp
        if not os.path.isfile(BAD_ALIGN):
            self.skipTest("مفيش برنامج المحاذاة الغلط")
        out_path = os.path.join(self._tmp.name, "محاذاة.exe")
        done = self.build(BAD_ALIGN, out_path, False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(
            "محاذاة الدالة لازم قوة اتنين",
            done.stderr.decode("utf-8", "replace"),
        )

    def test_a_hand_written_exception_handler_assembles(self) -> None:
        """Save, read ``ESR_EL1``, restore, ``eret`` -- aligned for ``VBAR_EL1``.

        This is the shape a kernel actually needs, and it exercises the one
        rule that only holds inside ``@بدون_مقدمة``: ``stp x29, x30,
        [sp, #-16]!`` moves ``sp``, which an ordinary function may not do
        because every frame offset the generator emits is sp-relative.
        ``25_كتابة_راجعة_ممنوعة`` is the other half -- the same line refused in
        an ordinary function.
        """
        assert self._tmp
        if not os.path.isfile(HANDLER):
            self.skipTest("مفيش برنامج المعالج")
        out_path = os.path.join(self._tmp.name, "معالج.exe")
        done = self.build(HANDLER, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        want = "stp x29, x30, [sp, #-16]!"
        at = None
        for offset in range(start, start + text.size_of_raw_data - 3, 4):
            word = struct.unpack_from("<I", data, offset)[0]
            if arm64_decoder.disasm(word) == want:
                at = offset
                break
        self.assertIsNotNone(at, "مفيش حفظ في المعالج")
        assert at is not None
        rva = text.virtual_address + (at - start)
        self.assertEqual(rva % 2048, 0, "المعالج مش متحاذي لـVBAR_EL1")
        body = [
            arm64_decoder.disasm(struct.unpack_from("<I", data, at + 4 * i)[0])
            for i in range(6)
        ]
        self.assertEqual(
            body,
            [
                "stp x29, x30, [sp, #-16]!",
                "stp x0, x1, [sp, #-16]!",
                "mrs x0, s3_0_c5_c2_0",
                "ldp x0, x1, [sp], #16",
                "ldp x29, x30, [sp], #16",
                "eret",
            ],
        )

    def test_a_named_section_becomes_a_real_section(self) -> None:
        """``@قسم("…")`` puts the function in its own section (§17)."""
        assert self._tmp
        if not os.path.isfile(NAMED_SECTION):
            self.skipTest("مفيش برنامج القسم المسمّى")
        out_path = os.path.join(self._tmp.name, "قسم.exe")
        done = self.build(NAMED_SECTION, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        names = [s.name for s in image.sections]
        self.assertIn(".vect", names)
        vect = next(s for s in image.sections if s.name == ".vect")
        start = vect.pointer_to_raw_data
        words = [
            arm64_decoder.disasm(struct.unpack_from("<I", data, start + i)[0])
            for i in range(0, min(vect.virtual_size, 8), 4)
        ]
        self.assertEqual(words, ["mrs x0, s3_0_c5_c2_0", "eret"])
        # And the entry stays in .text, not in the section we just carved out.
        text = next(s for s in image.sections if s.name == ".text")
        entry = image.optional.address_of_entry_point
        self.assertTrue(
            text.virtual_address <= entry < text.virtual_address + text.virtual_size,
            "البداية مش في .text",
        )

    def test_a_section_name_over_eight_bytes_is_refused(self) -> None:
        """PE section headers hold eight bytes of name and no more.

        An image has no string table, so the specification's own example
        ``.text.vectors`` does not fit; this must be said on the line, not as
        a link failure after code generation.
        """
        assert self._tmp
        if not os.path.isfile(LONG_SECTION):
            self.skipTest("مفيش برنامج الاسم الطويل")
        out_path = os.path.join(self._tmp.name, "طويل.exe")
        done = self.build(LONG_SECTION, out_path, False)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("أطول من تمن بايتات", stderr)
        self.assertNotIn("الربط فشل", stderr)

    def test_an_interrupt_handler_saves_everything_and_erets(self) -> None:
        """``@نداء(مقاطعة)``: the compiler writes the save/restore (§15).

        Nothing calls a handler -- the hardware enters it -- so the state that
        was running has to come back exactly.  That means ``x0``–``x30`` plus
        ``ELR_EL1`` (where to resume) and ``SPSR_EL1`` (the flags), and ``eret``
        instead of ``ret``.

        The save happens *before* the ordinary prologue, so the normal frame
        sits above it and neither has to know about the other.
        """
        assert self._tmp
        if not os.path.isfile(IRQ):
            self.skipTest("مفيش برنامج المقاطعة")
        out_path = os.path.join(self._tmp.name, "مقاطعة.exe")
        done = self.build(IRQ, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        vect = next(s for s in image.sections if s.name == ".vect")
        start = vect.pointer_to_raw_data
        size = min(vect.virtual_size, vect.size_of_raw_data)
        words = [
            arm64_decoder.disasm(struct.unpack_from("<I", data, start + i)[0])
            for i in range(0, size - 3, 4)
        ]
        self.assertEqual(words[0], "sub sp, sp, #272")
        self.assertEqual(words[1], "stp x0, x1, [sp]")
        self.assertEqual(words[15], "stp x28, x29, [sp, #224]")
        self.assertEqual(words[16], "str x30, [sp, #240]")
        # ELR_EL1 is s3_0_c4_c0_1 and SPSR_EL1 is s3_0_c4_c0_0.
        self.assertEqual(words[17], "mrs x0, s3_0_c4_c0_1")
        self.assertEqual(words[18], "mrs x1, s3_0_c4_c0_0")
        self.assertIn("msr s3_0_c4_c0_1, x0", words)
        self.assertIn("msr s3_0_c4_c0_0, x1", words)
        self.assertEqual(words[-1], "eret")
        self.assertEqual(words[-2], "add sp, sp, #272")
        # x0/x1 hold ELR/SPSR during the restore, so they come back last.
        self.assertEqual(words[-3], "ldp x0, x1, [sp]")

    def test_a_handler_with_parameters_or_a_result_is_refused(self) -> None:
        assert self._tmp
        if not os.path.isfile(BAD_IRQ):
            self.skipTest("مفيش برنامج المقاطعة الغلط")
        out_path = os.path.join(self._tmp.name, "مقاطعة_غلط.exe")
        done = self.build(BAD_IRQ, out_path, False)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("بتاخد معاملات", stderr)
        self.assertIn("بترجّع قيمة", stderr)

    def test_a_kernel_can_install_a_panic_hook(self) -> None:
        """§19: freestanding, a trap calls the hook the kernel installed.

        The kernel defines an exported slot named ``__ain_panic_hook`` and puts
        its function's address in it.  ``__ain_trap`` reads the slot: zero
        means no hook and it spins on ``brk``/``wfi``; otherwise it fetches the
        trap message (pointer and length) and branches to the hook.

        Whether that path is emitted at all is decided at **compile** time, by
        whether the kernel defined the slot -- linking is by name, so with no
        slot there is no symbol to reference.  ``01_نواة_بتنام`` is the other
        side: no slot, and its trap is three instructions.
        """
        assert self._tmp
        if not os.path.isfile(HOOK):
            self.skipTest("مفيش برنامج الخطّاف")
        out_path = os.path.join(self._tmp.name, "خطاف.exe")
        done = self.build(HOOK, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        self.assertEqual(import_count(out_path), 0)
        words = text_words(out_path)
        # The hook path: read the slot, spin if it is zero, else tail-call it.
        self.assertEqual(words[0], "mov w19, w0")
        self.assertIn("ldr x21, [x21]", words[:6])
        self.assertTrue(
            any(w.startswith("cbz x21") for w in words[:8]), "مفيش فحص للخانة"
        )
        self.assertIn("br x21", words[:14])
        self.assertIn("brk #2586", words)
        # And without a slot the whole path is absent.
        plain = os.path.join(self._tmp.name, "بلا_خطاف.exe")
        self.assertEqual(self.build(KERNEL, plain, True).returncode, 0)
        self.assertEqual(text_words(plain), EXPECTED_TEXT)

    def test_printing_is_a_compile_error_not_a_link_error(self) -> None:
        """§19: ``اطبع`` freestanding is a *compile* error.

        Before the check it reached the linker and came back as «رمز مش متعرّف
        في التصحيحات», which names neither the call nor the line.
        """
        assert self._tmp
        if not os.path.isfile(PRINTING):
            self.skipTest("مفيش برنامج الطباعة")
        out_path = os.path.join(self._tmp.name, "اطبع.exe")
        done = self.build(PRINTING, out_path, True)
        self.assertNotEqual(done.returncode, 0, "«اطبع» عدّت في بناء من غير نظام")
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("مش موجودة في البناء من غير نظام تحتك", stderr)
        self.assertNotIn("رمز مش متعرّف", stderr)


if __name__ == "__main__":
    unittest.main()
