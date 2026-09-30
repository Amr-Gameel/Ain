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
import platform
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

#: دالة `_start` عارية بنص `@تجميع` واحد — قوالب اختبارات وضع ٣٢ بت.
ENTRY_STUB = '@تصدير @اسم("_start")\n@بدون_مقدمة\nعلى مسؤوليتي دالة ابدأ() { @تجميع("%s") }\n'
ALIGNED_STUB = ('@تصدير @اسم("_start")\n@محاذاة(٤)\n@بدون_مقدمة\n'
                'على مسؤوليتي دالة ابدأ() { @تجميع("%s") }\n')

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
BAD_FRAME = os.path.join(SOURCES, "23_إطار_مقاطعة_غلط.عين")
HOOK = os.path.join(SOURCES, "11_خطاف_التوقف.عين")
SYSTEM_OPS = os.path.join(SOURCES, "12_عمليات_النظام.عين")
GLOBAL_SECTION = os.path.join(SOURCES, "13_قسم_لمتغير.عين")
MIXED_SECTION = os.path.join(SOURCES, "14_قسم_متعارض.عين")
POINTER_SECTION = os.path.join(SOURCES, "15_قسم_بمؤشرات.عين")
BOOT_CALLS_AIN = os.path.join(SOURCES, "16_بداية_بتنده_عين.عين")
VECTOR_TABLE = os.path.join(SOURCES, "17_جدول_متجهات_كامل.عين")
PURE_RUNTIME = os.path.join(SOURCES, "18_روتينات_صافية.عين")
LIBRARY_OK = os.path.join(SOURCES, "20_المكتبة_شغّالة.عين")
PSTATE_FIELD = os.path.join(SOURCES, "21_حقل_حالة.عين")

SHADOW_SOURCE = """
@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ() { @تجميع("wfi") }
"""
EXTERN_CALL = os.path.join(SOURCES, "19_بره_من_غير_نظام.عين")

GLOBAL_LONG_SOURCE = """
@قسم(".text.vectors")
حط عداد: ص٦٤ = ٠

@تصدير @اسم("_start")
دالة ابدأ() { على مسؤوليتي { عداد = ١ } }
"""

#: ``TLBI``/``DC``/``IC``/``AT`` names to ``(op1, CRn, CRm, op2)``, transcribed
#: from the Arm ARM (C5.1) *independently of* the table in ``تجميع.عين``.  The
#: point of writing it twice is that a slip in one of them shows up here; a
#: shared table would only prove the assembler agrees with itself.
SYSTEM_OP_FIELDS: dict[str, tuple[int, int, int, int]] = {
    "tlbi vmalle1": (0, 8, 7, 0),
    "tlbi vae1is": (0, 8, 3, 1),
    "tlbi alle2": (4, 8, 7, 0),
    "dc civac": (3, 7, 14, 1),
    "dc zva": (3, 7, 4, 1),
    "ic iallu": (0, 7, 5, 0),
    "ic ivau": (3, 7, 5, 1),
    "at s1e1r": (0, 7, 8, 0),
}
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
# `معدن` والأهداف التانية في المكتبة الكاملة بس.
MAIN_LIBRARY = os.path.join(PROJECT, "مكتبة")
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
        # `AIN=...` بيستعمل مترجم متبني قبل كده بدل ما يبني المرحلة ١ من المرحلة صفر.
        exe = os.environ.get("AIN")
        if not exe:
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
        # الحزمة كلها بتقرا «PE»: الهدف صريح، عشان مضيف ماك هدفه الافتراضي `ماك-arm64` (خطة-ماك.md، م-٥).
        argv = [self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", "arm64", "--ناتج", out_path]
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
                "mrs x0, esr_el1",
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
        self.assertEqual(words, ["mrs x0, esr_el1", "eret"])
        # And the entry stays in .text, not in the section we just carved out.
        text = next(s for s in image.sections if s.name == ".text")
        entry = image.optional.address_of_entry_point
        self.assertTrue(
            text.virtual_address <= entry < text.virtual_address + text.virtual_size,
            "البداية مش في .text",
        )

    def test_the_system_operation_aliases_encode_what_the_manual_says(self) -> None:
        """``TLBI``/``DC``/``IC``/``AT`` are aliases of ``SYS`` (§15).

        The golden writes every operation twice: once by its short name and
        once as the raw ``sys #op1, cN, cM, #op2`` the manual gives for it.
        Two things are checked, and they are not the same thing:

        * the two spellings assemble to the *same word* -- so the name table
          in ``تجميع.عين`` cannot drift from the raw form; and
        * the fields that come back out of :mod:`tests.arm64_decoder` are the
          ones :data:`SYSTEM_OP_FIELDS` says, which is a second transcription
          of the manual.  A typo would have to be made twice, identically, to
          get past both.

        Without these there is no way to reach the MMU: ``msr`` sets
        ``TTBR0_EL1``, and ``tlbi`` is the very next instruction you need.
        """
        assert self._tmp
        if not os.path.isfile(SYSTEM_OPS):
            self.skipTest("مفيش برنامج عمليات النظام")
        out_path = os.path.join(self._tmp.name, "نظام.exe")
        done = self.build(SYSTEM_OPS, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        words = [
            struct.unpack_from("<I", data, start + i)[0]
            for i in range(0, text.virtual_size, 4)
        ]
        decoded = [arm64_decoder.decode(w) for w in words]

        # The pairs, in source order: every SYS in .text, two at a time.
        sys_at = [i for i, d in enumerate(decoded) if d and d.mnemonic == "sys"]
        self.assertEqual(
            len(sys_at), 2 * len(SYSTEM_OP_FIELDS),
            "عدد تعليمات «sys» مش زي عدد العمليات في الجدول",
        )
        for pair, (name, fields) in zip(
            zip(sys_at[0::2], sys_at[1::2]), SYSTEM_OP_FIELDS.items()
        ):
            alias_at, raw_at = pair
            with self.subTest(op=name):
                self.assertEqual(
                    words[alias_at], words[raw_at],
                    "«%s» مش بترمّز زي «sys» الخام اللي جنبها" % name,
                )
                got = decoded[alias_at]
                assert got is not None
                self.assertEqual(
                    (got.operands["op1"], got.operands["crn"],
                     got.operands["crm"], got.operands["op2"]),
                    fields,
                )

    def test_an_unknown_system_operation_is_named_as_such(self) -> None:
        """``tlbi vmalle9``: the mnemonic is right, the operation is not.

        Saying "unknown instruction" here would point at ``tlbi``, which is
        fine; the message has to point at what actually went wrong.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "عملية.عين")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("""
@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ() { @تجميع("tlbi vmalle9") }
""")
        out_path = os.path.join(self._tmp.name, "عملية.exe")
        done = self.build(source, out_path, True)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("مستني اسم عملية نظام", stderr)
        self.assertNotIn("مش تعليمة معروفة", stderr)

    def test_a_global_can_be_put_in_a_named_section(self) -> None:
        """``@قسم("…")`` on a *global*, not only on a function (§17).

        This was a silent no-op: the attribute was read for functions and
        ignored for globals, which went to ``.data``/``.rdata`` regardless --
        the name was not even length-checked.  Nothing failed; the variable
        just quietly landed somewhere else.

        The characteristics have to follow what is in the section, so this
        also checks that the mutable one is writable and the immutable one is
        not: getting that wrong is a fault at run time, not a build error.
        """
        assert self._tmp
        if not os.path.isfile(GLOBAL_SECTION):
            self.skipTest("مفيش برنامج قسم المتغير")
        out_path = os.path.join(self._tmp.name, "عام.exe")
        done = self.build(GLOBAL_SECTION, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        by_name = {s.name: s for s in image.sections}
        self.assertIn(".boot", by_name)
        self.assertIn(".tbl", by_name)
        # The counter is eight bytes; the table is four of them.
        self.assertGreaterEqual(by_name[".boot"].virtual_size, 8)
        self.assertGreaterEqual(by_name[".tbl"].virtual_size, 32)
        write = 0x80000000
        execute = 0x20000000
        self.assertTrue(by_name[".boot"].characteristics & write,
                        ".boot لازم تكون بتتكتب")
        self.assertFalse(by_name[".tbl"].characteristics & write,
                         ".tbl ما تتكتبش")
        self.assertFalse(by_name[".boot"].characteristics & execute,
                         "قسم بيانات ما ينفعش يبقى قابل للتنفيذ")

    def test_a_global_section_name_over_eight_bytes_is_refused(self) -> None:
        """The length rule reaches globals too -- it used to check functions only."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "طويل_عام.عين")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(GLOBAL_LONG_SOURCE)
        out_path = os.path.join(self._tmp.name, "طويل_عام.exe")
        done = self.build(source, out_path, True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("أطول من تمن بايتات",
                      done.stderr.decode("utf-8", "replace"))

    def test_code_and_writable_data_cannot_share_a_section(self) -> None:
        """One section, one set of permissions (§17).

        Allowing it would either produce a writable *and* executable section
        or put writable data somewhere that faults on the first store.  Both
        are worse than a message on the line.
        """
        assert self._tmp
        if not os.path.isfile(MIXED_SECTION):
            self.skipTest("مفيش برنامج القسم المتعارض")
        out_path = os.path.join(self._tmp.name, "متعارض.exe")
        done = self.build(MIXED_SECTION, out_path, True)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("صلاحيات واحدة", stderr)

    def test_a_named_data_section_keeps_its_relocations(self) -> None:
        """Pointers and stores inside a named section, built hosted and run.

        Named sections used to hold code only.  Now that data goes there too,
        the section's symbols *and its relocations* have to reach the linker:
        the array holds three pointers into ``.rdata``, and a lost relocation
        would not fail the build -- the program would print rubbish, which is
        worse.  The counter lives in a second named section and is written to,
        so read-only characteristics would fault at run time.
        """
        assert self._tmp
        if not os.path.isfile(POINTER_SECTION):
            self.skipTest("مفيش برنامج قسم المؤشرات")
        out_path = os.path.join(self._tmp.name, "مؤشرات.exe")
        done = self.build(POINTER_SECTION, out_path, False)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        names = [s.name for s in image.sections]
        self.assertIn(".ptr", names)
        self.assertIn(".rw", names)
        if sys.platform != "win32" or platform.machine().lower() not in ("arm64", "aarch64"):
            self.skipTest("صورة ويندوز arm64 — بتشتغل على ويندوز بس")
        ran = subprocess.run([out_path], capture_output=True, timeout=60.0)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        text = ran.stdout.decode("utf-8", "replace")
        got = [line.rstrip() for line in text.splitlines()]
        self.assertEqual(got[:2], ["واحد تلاتة 100", "101"])

    def test_a_naked_entry_can_branch_to_an_ain_function(self) -> None:
        """``b <عين function>`` inside ``@تجميع`` (§15).

        This is the shape every kernel needs: ``SP`` is zero when the CPU
        enters the image, so the entry must be ``@بدون_مقدمة`` -- and a naked
        function had no way at all to reach a عين function.  Labels are local
        to the block, and passing an address as an operand needs a frame to
        spill into, which a naked function does not have.

        What is checked is that the branch was *relocated*, not merely
        assembled: a lost relocation leaves the offset at zero, which is a
        branch to itself -- an infinite loop that no build error would catch.
        """
        assert self._tmp
        if not os.path.isfile(BOOT_CALLS_AIN):
            self.skipTest("مفيش برنامج البداية")
        out_path = os.path.join(self._tmp.name, "بداية.exe")
        done = self.build(BOOT_CALLS_AIN, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        entry_rva = image.optional.address_of_entry_point
        start = text.pointer_to_raw_data + (entry_rva - text.virtual_address)
        words = [
            struct.unpack_from("<I", data, start + i)[0] for i in range(0, 12, 4)
        ]
        decoded = [arm64_decoder.decode(w) for w in words]
        self.assertEqual([d.mnemonic for d in decoded], ["movz", "add", "b"])
        # The branch must go somewhere other than itself.
        offset = decoded[2].operands.get("imm26", decoded[2].operands.get("offset"))
        self.assertIsNotNone(offset, "مفيش إزاحة في التفرّع")
        self.assertNotEqual(offset, 0, "التفرّع ما اترقّعش: إزاحته صفر")

    def test_a_vector_table_lands_on_every_128_byte_boundary(self) -> None:
        """``.محاذاة`` puts each of the 16 entries where the CPU looks (§15).

        The architecture computes ``VBAR_EL1 + n * 128``.  An entry that lands
        anywhere else sends that exception into unrelated code, and nothing
        reports it -- the image builds, the table looks plausible, and the
        wrong handler runs.

        The padding is computed by the *generator*, against the real section
        offset, not by the assembler against the start of its block.  Here the
        two agree (``@محاذاة(٢٠٤٨)`` aligns the block itself); the point is
        that they must agree everywhere, and only one of them can.
        """
        assert self._tmp
        if not os.path.isfile(VECTOR_TABLE):
            self.skipTest("مفيش برنامج جدول المتجهات")
        out_path = os.path.join(self._tmp.name, "متجهات.exe")
        done = self.build(VECTOR_TABLE, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        vect = next(s for s in image.sections if s.name == ".vect")
        # The table itself must sit on a 2 KiB boundary, or VBAR_EL1 rejects it.
        self.assertEqual(vect.virtual_address % 2048, 0, "الجدول مش على ٢ كيبي")
        for entry in range(16):
            offset = entry * 128
            word = struct.unpack_from(
                "<I", data, vect.pointer_to_raw_data + offset
            )[0]
            with self.subTest(entry=entry):
                self.assertEqual(
                    arm64_decoder.decode(word).mnemonic, "b",
                    "المدخل %d مش تفرّع — الحشو غلط" % entry,
                )
        # And the padding really is padding, not silently dropped instructions.
        self.assertGreaterEqual(vect.virtual_size, 16 * 128 - 124)

    def test_the_pure_runtime_helpers_are_emitted(self) -> None:
        """``أ == ب`` on a string lowers to ``__ain_memeq`` (§19).

        Freestanding builds did not emit the compiler's own byte-loop helpers,
        so a plain string comparison failed **at link time** with an undefined
        symbol -- exactly the failure mode this project keeps eliminating.
        They need no operating system; they are loops over bytes.
        """
        assert self._tmp
        if not os.path.isfile(PURE_RUNTIME):
            self.skipTest("مفيش برنامج الروتينات")
        out_path = os.path.join(self._tmp.name, "صافية.exe")
        done = self.build(PURE_RUNTIME, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:600]
        )
        # And no imports crept in with it.
        self.assertEqual(import_count(out_path), 0, "الروتينات جرّت استيرادات")

    def test_calling_an_extern_without_an_operating_system_is_refused(self) -> None:
        """A freestanding image has no import table and no loader to fill one.

        Saying so on the line is what lets the library be loaded safely: the
        leaf that needs the OS is caught when something calls it.
        """
        assert self._tmp
        if not os.path.isfile(EXTERN_CALL):
            self.skipTest("مفيش برنامج «بره»")
        out_path = os.path.join(self._tmp.name, "بره.exe")
        done = self.build(EXTERN_CALL, out_path, True)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("مفيش استيراد في البناء من غير نظام", stderr)
        self.assertNotIn("رمز مش متعرّف", stderr)

    def test_the_standard_library_works_without_an_operating_system(self) -> None:
        """``--بدون_نظام`` no longer throws the whole library away (§19).

        It used to disable ``مكتبة`` wholesale, so even ``نص.بايتات()`` was
        gone and a kernel had to walk ``س.مؤشر`` by hand.  Only two leaves
        touch the OS -- UTF-16 conversion in ``نص`` and the default allocator
        in ``ذاكرة`` -- and both are caught where they are *used*, because
        calling a ``بره`` function freestanding is a compile error.

        Enabling it was blocked for a long time by what looked like a
        layout-sensitive memory bug.  It was not: the kernel's file was
        ``نواة/نواة.عين``, and ``مكتبة/نواة.عين`` is the prelude, so the
        loader's already-seen set made the kernel's own module vanish without
        a word.  See ``test_a_module_may_not_shadow_a_library_module``.
        """
        assert self._tmp
        if not os.path.isfile(LIBRARY_OK):
            self.skipTest("مفيش برنامج المكتبة")
        out_path = os.path.join(self._tmp.name, "مكتبة.exe")
        done = self.build(LIBRARY_OK, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:600]
        )
        self.assertEqual(import_count(out_path), 0, "المكتبة جرّت استيرادات")

    def test_a_module_may_not_shadow_a_library_module(self) -> None:
        """A file named after a library module used to be dropped in silence.

        The loader seeds its already-seen set with every library module path,
        then skips anything already in it -- including the user's own root
        module.  The result was a program with zero functions, no diagnostic,
        and a downstream message about a missing ``_start`` that was sitting
        right there in the file.

        Cost several hours across two sessions, chasing what looked like
        memory corruption because the symptom moved when anything nearby
        changed -- it moved because the *filename* was what mattered.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "نص.عين")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(SHADOW_SOURCE)
        out_path = os.path.join(self._tmp.name, "ظل.exe")
        done = self.build(source, out_path, True)
        self.assertNotEqual(done.returncode, 0)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertIn("زي اسم وحدة في المكتبة القياسية", stderr)

    def test_msr_writes_an_immediate_into_a_pstate_field(self) -> None:
        """``msr daifclr, #2`` -- unmasking interrupts in one instruction.

        This is a different encoding from ``msr <sysreg>, Xt``: ``op0`` is
        zero, the value sits in ``CRm``, and ``Rt`` is fixed at ``11111``.
        ``0xD50342FF`` is a well-known constant in arm64 boot code, which
        makes it a usable landmark -- but the word is still decoded rather
        than compared to a literal, by a disassembler written from the manual.
        """
        assert self._tmp
        if not os.path.isfile(PSTATE_FIELD):
            self.skipTest("مفيش برنامج حقل الحالة")
        out_path = os.path.join(self._tmp.name, "حالة.exe")
        done = self.build(PSTATE_FIELD, out_path, True)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        entry = image.optional.address_of_entry_point
        start = text.pointer_to_raw_data + (entry - text.virtual_address)
        words = [struct.unpack_from("<I", data, start + i)[0] for i in range(0, 8, 4)]
        self.assertEqual(
            [arm64_decoder.disasm(w) for w in words],
            ["msr daifset, #2", "msr daifclr, #2"],
        )
        self.assertEqual(words[1], 0xD50342FF)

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
        # ELR_EL1 is s3_0_c4_c0_1 and SPSR_EL1 is s3_0_c4_c0_0; the decoder names them
        # from the shared table (ق-١٩), so the words read as their names.
        self.assertEqual(words[17], "mrs x0, elr_el1")
        self.assertEqual(words[18], "mrs x1, spsr_el1")
        self.assertIn("msr elr_el1, x0", words)
        self.assertIn("msr spsr_el1, x1", words)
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

    def test_only_a_mutable_interrupt_frame_is_accepted(self) -> None:
        """``@نداء(مقاطعة)`` takes at most one parameter, ``&معدن.إطار_مقاطعة``.

        The frame is how a handler sets a syscall's return value or chooses where
        ``eret`` resumes, so only the mutable reference makes sense: a read-only
        frame and a second parameter are refused, and the correct form passes.
        The QEMU test in ``test_kernel_qemu.py`` proves the modification survives.
        """
        assert self._tmp
        done = subprocess.run([self._exe, "افحص", BAD_FRAME, "--مكتبة", MAIN_LIBRARY, "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0)
        errors = [line for line in done.stderr.decode("utf-8", "replace").splitlines() if "خطأ" in line]
        self.assertEqual(len(errors), 2, "\n".join(errors))
        self.assertTrue(all("بتاخد معاملات" in e for e in errors), errors)
        self.assertTrue(any(":6:" in e for e in errors) and any(":9:" in e for e in errors), errors)

    def test_an_interrupt_frame_is_refused_off_native_arm64(self) -> None:
        """The save-area layout is arm64's; a board row refuses the frame by name."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "إطار_على_لوحة.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("هات معدن\n\n@نداء(مقاطعة)\n"
                         "دالة معالج(إطار: &معدن.إطار_مقاطعة) { إطار.الرجوع += ٤ }\n\n"
                         "دالة ابدأ() {\n    خلي ف = معالج\n    _ = ف\n}\n")
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--لوحة", "sifive_e"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("منطقة الحفظ دي بتاعة arm64 وx64 وريسك٦٤ الأصليين بس", done.stderr.decode("utf-8", "replace"))

    def test_x64_takes_its_own_frame_and_an_optional_error_code(self) -> None:
        """On x64 the frame is ``&معدن.إطار_مقاطعة_س٦٤`` plus an optional ``كود: ط٦٤``; the arm64 frame is refused.

        The layout differs (15 pushed registers, the error code, then the CPU's own frame), so accepting the arm64
        type would read garbage.  ``test_target`` runs the accepted forms on real x64 Linux.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "إطار_x64.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("هات معدن\n\n"
                         "@نداء(مقاطعة)\nدالة سليم١(إطار: &معدن.إطار_مقاطعة_س٦٤) { إطار.الرجوع += ٢ }\n\n"
                         "@نداء(مقاطعة)\nدالة سليم٢(إطار: &معدن.إطار_مقاطعة_س٦٤، كود: ط٦٤) { _ = كود }\n\n"
                         "@نداء(مقاطعة)\nدالة غلط١(إطار: &معدن.إطار_مقاطعة) { إطار.الرجوع += ٤ }\n\n"
                         "دالة ابدأ() {\n    خلي أ = سليم١\n    خلي ب = سليم٢\n    خلي ج = غلط١\n"
                         "    _ = أ\n    _ = ب\n    _ = ج\n}\n")
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--هدف", "x64", "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        errors = [line for line in done.stderr.decode("utf-8", "replace").splitlines() if "خطأ" in line]
        self.assertEqual(len(errors), 1, "\n".join(errors))
        self.assertIn(":9:", errors[0])
        self.assertIn("إطار_مقاطعة_س٦٤", errors[0])

    def test_the_exception_level_is_el1_or_el2_and_arm64_only(self) -> None:
        """``@نداء(مقاطعة، EL2)`` picks ``ELR_EL2``/``SPSR_EL2``; any other level, a third argument, or a level on
        another row is refused.

        The compiler before it read only the first argument, so ``EL3`` or ``EL2`` on x64 passed in silence and an
        EL2 handler saved EL1's registers.  ``test_kernel_qemu`` runs the EL2 frame under QEMU.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "مستوى.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("هات معدن\n\n"
                         "@نداء(مقاطعة، EL2)\nدالة سليم١(إطار: &معدن.إطار_مقاطعة) { إطار.الرجوع += ٤ }\n\n"
                         "@نداء(مقاطعة، EL1)\nدالة سليم٢() { }\n\n"
                         "@نداء(مقاطعة، EL3)\nدالة غلط١() { }\n\n"
                         "@نداء(مقاطعة، EL2، EL1)\nدالة غلط٢() { }\n\n"
                         "دالة ابدأ() {\n    خلي أ = سليم١\n    خلي ب = سليم٢\n    خلي ج = غلط١\n    خلي د = غلط٢\n"
                         "    _ = أ\n    _ = ب\n    _ = ج\n    _ = د\n}\n")
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        errors = [line for line in done.stderr.decode("utf-8", "replace").splitlines() if "خطأ" in line]
        self.assertEqual(len(errors), 2, "\n".join(errors))
        self.assertIn(":9:", errors[0])
        self.assertIn("«EL1» أو «EL2»", errors[0])
        self.assertIn(":12:", errors[1])
        self.assertIn("وسيط واحد بعد «مقاطعة»", errors[1])

        other = os.path.join(self._tmp.name, "مستوى_x64.عين")
        with open(other, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("@نداء(مقاطعة، EL2)\nدالة م() { }\n\nدالة ابدأ() {\n    خلي ف = م\n    _ = ف\n}\n")
        for target in (["--هدف", "x64", "--من_غير_نظام"], ["--هدف", "ريسك٦٤"]):
            with self.subTest(target[1]):
                done = subprocess.run([self._exe, "افحص", other, "--مكتبة", MAIN_LIBRARY] + target,
                                      capture_output=True, timeout=BUILD_TIMEOUT)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("مستويات الاستثناء دي بتاعة arm64 الأصلي بس", done.stderr.decode("utf-8", "replace"))

    def test_x64_boot_mode_forms_are_refused_outside_code32(self) -> None:
        """The 32-bit boot forms are a mode (``.كود٣٢``), not a free-for-all: long mode still refuses them.

        A kernel's 32→64 trampoline needs 32-bit registers as memory bases, ``push``/``pop`` of them, and
        control-register moves through them; none of that exists in long mode, where those same spellings
        would have to mean something else.  Each of these assembles inside ``.كود٣٢`` -- the x64 kernel boots
        on exactly them -- and must be an error without it.
        """
        assert self._tmp
        for i, text in enumerate(("pop ebp", "mov dword ptr [edi], eax", "mov cr3, eax")):
            with self.subTest(text):
                source = os.path.join(self._tmp.name, "وضع%d.عين" % i)
                body = ENTRY_STUB % text
                with open(source, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(body)
                done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY,
                                       "--هدف", "x64", "--من_غير_نظام"],
                                      capture_output=True, timeout=BUILD_TIMEOUT)
                self.assertNotEqual(done.returncode, 0, "اتقبلت من غير «.كود٣٢»: " + text)
                self.assertIn("@تجميع", done.stderr.decode("utf-8", "replace"))
                # ونفس السطر جوّه الوضع بيعدّي.
                ok_source = os.path.join(self._tmp.name, "وضع_تمام%d.عين" % i)
                with open(ok_source, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(ENTRY_STUB % (".كود٣٢ ; " + text))
                fine = subprocess.run([self._exe, "افحص", ok_source, "--مكتبة", MAIN_LIBRARY,
                                       "--هدف", "x64", "--من_غير_نظام"],
                                      capture_output=True, timeout=BUILD_TIMEOUT)
                self.assertEqual(fine.returncode, 0, fine.stderr.decode("utf-8", "replace")[-800:])

    def test_x64_alignment_needs_the_function_to_be_aligned(self) -> None:
        """``.محاذاة`` pads where it stands, so the block itself must be aligned: ``@محاذاة`` on the function.

        The assembler pads to its own offset inside the block (x86 instructions vary in length, so leaving the
        padding to the generator would shift every label after it).  That is only the real alignment if the
        function starts aligned, and the refusal is what makes the directive mean what it says.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "محاذاة_من_غير.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(ENTRY_STUB % "nop ; .محاذاة 4 ; nop")
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--هدف", "x64",
                               "--من_غير_نظام"], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0, "«.محاذاة» اتقبلت من غير «@محاذاة» على الدالة")
        self.assertIn("@محاذاة", done.stderr.decode("utf-8", "replace"))
        source2 = os.path.join(self._tmp.name, "محاذاة_بمحاذاة.عين")
        with open(source2, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(ALIGNED_STUB % "nop ; .محاذاة 4 ; nop")
        done2 = subprocess.run([self._exe, "افحص", source2, "--مكتبة", MAIN_LIBRARY, "--هدف", "x64",
                                "--من_غير_نظام"], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done2.returncode, 0, done2.stderr.decode("utf-8", "replace")[-800:])

    def test_an_absolute_label_address_needs_a_naked_function(self) -> None:
        """``.long لافتة`` is a relocation against the function's own symbol, so the block must start at it.

        In a function with a prologue the block starts after it, and the address would be off by the
        prologue's length -- silently, in data a bootloader reads before any code runs.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "مطلق_بمقدمة.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('دالة ابدأ() {\n    على مسؤوليتي { @تجميع("jmp بعده ; .long بعده ; بعده: nop") }\n}\n')
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--هدف", "x64",
                               "--من_غير_نظام"], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0, "«.long لافتة» اتقبلت في دالة ليها مقدمة")
        self.assertIn("@بدون_مقدمة", done.stderr.decode("utf-8", "replace"))

    def test_a_freestanding_panic_message_must_be_a_literal(self) -> None:
        """``وقّف("…")`` freestanding puts the literal in the trap table; an interpolated one is refused.

        There is no output device to build a string on -- that is what a freestanding build *means* -- so the
        old behaviour (emit the same write calls as ``اطبع``) failed the link on ``__ain_write`` instead of
        saying so. A constant message now reaches ``نظام.عند_الوقف``; an interpolated one is a compile error.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "وقفة_مستوفاة.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('حط عدد: ص٦٤ = ٠\n\n@مش_بترجع\nدالة الرئيسية() {\n'
                         '    لو عدد == ٠ { وقّف("الليد {عدد} مش بيرد") }\n    لف {}\n}\n')
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0, "رسالة مستوفاة اتقبلت من غير نظام")
        self.assertIn("نص ثابت", done.stderr.decode("utf-8", "replace"))

    def test_a_naked_function_refuses_assembly_operands(self) -> None:
        """A naked function has no frame, so ``@تجميع`` operands (which need a slot) are refused by name.

        The parameters are still declarable -- they arrive in the convention's registers and the text reads
        them there. What cannot work is computing an operand into a spill slot that does not exist.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "عارية_بمدخلات.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('@بدون_مقدمة\nعلى مسؤوليتي دالة بدّل(أ: مقاس): مقاس {\n'
                         '    @تجميع("mov x0, {٠} ; ret"، مدخلات: [أ])\n}\n\n'
                         'دالة ابدأ() { على مسؤوليتي { _ = بدّل(١) } }\n')
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0, "«مدخلات» اتقبلت في دالة عارية")
        self.assertIn("@بدون_مقدمة", done.stderr.decode("utf-8", "replace"))

    def test_a_naked_function_may_take_parameters_and_return(self) -> None:
        """The accepted half of the same rule: declared parameters and a return type build fine.

        ``test_kernel_qemu.KernelRequests`` boots this shape and checks the arithmetic actually happened.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "عارية_بمعاملات.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('@بدون_مقدمة\nعلى مسؤوليتي دالة اجمع(أ: مقاس، ب: مقاس): مقاس {\n'
                         '    @تجميع("add x0, x0, x1 ; ret")\n}\n\n'
                         'دالة ابدأ() { على مسؤوليتي { _ = اجمع(١، ٢) } }\n')
        done = subprocess.run([self._exe, "افحص", source, "--مكتبة", MAIN_LIBRARY, "--من_غير_نظام"],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-800:])

    def test_a_raw_image_starts_with_the_targets_own_jump(self) -> None:
        """``--خام`` puts a jump to ``_start`` at offset zero -- in the target's instruction set.

        The stub used to be an arm64 ``b`` on every target, so an x64 raw image
        began with four bytes that mean nothing to an x64 CPU.  Each image is
        decoded with its own architecture: the first instruction must be an
        unconditional jump, and it must land on a function prologue (``_start``
        here is an ordinary function, so its first instruction is the frame setup).
        """
        assert self._tmp
        try:
            import capstone
        except ImportError:
            self.skipTest("capstone مش متسطّب")
        source = os.path.join(self._tmp.name, "بداية_خام.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("@تصدير @اسم(\"_start\")\n@مش_بترجع\n"
                         "دالة بداية() {\n    حط س: ص٦٤ = ٠\n    لف { س += ١ }\n}\n")
        base = 0x100000
        rows = [
            ("arm64", capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM, "b", "stp"),
            ("x64", capstone.CS_ARCH_X86, capstone.CS_MODE_64, "jmp", "push"),
        ]
        for target, arch, mode, jump, prologue in rows:
            with self.subTest(target=target):
                out = os.path.join(self._tmp.name, "خام_%s.bin" % target)
                done = subprocess.run(
                    [self._exe, "ابني", source, "--مكتبة", MAIN_LIBRARY, "--هدف", target,
                     "--من_غير_نظام", "--خام", "--أساس_الصورة", hex(base), "--ناتج", out],
                    capture_output=True, timeout=BUILD_TIMEOUT)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:1000])
                with open(out, "rb") as handle:
                    image = handle.read()
                md = capstone.Cs(arch, mode)
                first = next(md.disasm(image[:8], base), None)
                self.assertIsNotNone(first, "أول بايتات الصورة مش تعليمة %s" % target)
                self.assertEqual(first.address, base)
                self.assertEqual(first.mnemonic, jump, "%s %s" % (first.mnemonic, first.op_str))
                landing = int(first.op_str.lstrip("#"), 16) - base
                self.assertTrue(first.size <= landing < len(image), hex(landing))
                there = next(md.disasm(image[landing:landing + 8], base + landing), None)
                self.assertIsNotNone(there)
                self.assertEqual(there.mnemonic, prologue, "%s %s" % (there.mnemonic, there.op_str))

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
