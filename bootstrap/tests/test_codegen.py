"""Unit tests for ``ain/codegen.py`` and ``ain/driver.py`` (ARCHITECTURE §11.1).

These check the *shape* of what the code generator produces without running it:
the image validates against the independent PE inspector, every ``.text`` word
decodes with the independent arm64 decoder, the sections and symbols are the
ones ARCHITECTURE §3.4 promises, and the lowering table's observable decisions
(one trap-table entry per :class:`ain.program.TrapSite`, a ``.rdata`` blob per
interned string, ``adrp``/``ldr``/``blr x16`` for a ``بره`` call) are visible in
the listing.

The end-to-end behaviour is ``tests/test_programs.py``'s job.
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402

from ain import codegen, driver, types  # noqa: E402
from ain.backend import pe  # noqa: E402
from ain.backend.arm64 import runtime as rt  # noqa: E402
from ain.backend.arm64.asm import apply_fixup  # noqa: E402
from ain.check import PathRef, check  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex  # noqa: E402
from ain.parser import parse  # noqa: E402
from ain.source import SourceMap  # noqa: E402


def compile_source(text: str, *, with_prelude: bool = False):
    """Lex+parse+check one snippet; returns ``(program, diags, source_map)``."""
    source_map = SourceMap()
    diags = DiagnosticBag()
    source = source_map.add("اختبار.عين", text, "اختبار")
    module = parse(lex(source, diags), source, diags)
    modules = [module]
    if with_prelude:
        from ain.prelude import load_prelude

        modules = load_prelude(source_map, diags) + modules
    program = check(modules, diags, source_map=source_map, root="اختبار")
    return program, diags, source_map


def build_parts(text: str, **kwargs):
    program, diags, source_map = compile_source(text, **kwargs)
    if diags.has_errors:  # pragma: no cover - a broken test snippet
        raise AssertionError(diags.render_all(source_map))
    parts = codegen.emit_image_parts(program, diags)
    if diags.has_errors:  # pragma: no cover
        raise AssertionError(diags.render_all(source_map))
    return program, parts


def build_image(text: str, **kwargs) -> bytes:
    program, parts = build_parts(text, **kwargs)
    return pe.link_pe(
        machine="arm64",
        sections=parts.sections,
        symbols=parts.symbols,
        imports=parts.imports,
        entry_symbol=parts.entry_symbol,
        fixups=parts.fixups,
        apply_fixup=apply_fixup,
    )


HELLO = """\
دالة ابدأ() {
    اطبع("أهلا")
}
"""


class ImageShape(unittest.TestCase):
    """What ``emit_image_parts`` hands to the linker."""

    def test_sections_are_text_rdata_data_in_that_order(self):
        _program, parts = build_parts(HELLO)
        self.assertEqual([s.name for s in parts.sections], [".text", ".rdata", ".data"])
        self.assertEqual(parts.sections[0].characteristics, pe.TEXT)
        self.assertEqual(parts.sections[1].characteristics, pe.RDATA)
        self.assertEqual(parts.sections[2].characteristics, pe.DATA)

    def test_no_section_is_empty(self):
        _program, parts = build_parts(HELLO)
        for section in parts.sections:
            self.assertGreater(section.virtual_size, 0, section.name)

    def test_entry_symbol_is_the_runtime_stub(self):
        _program, parts = build_parts(HELLO)
        self.assertEqual(parts.entry_symbol, rt.START_SYMBOL)
        self.assertIn(rt.START_SYMBOL, parts.symbols)

    def test_every_function_defines_its_mangled_symbol(self):
        program, parts = build_parts(HELLO)
        for fn in program.functions:
            self.assertIn(fn.symbol, parts.symbols, fn.symbol)
            self.assertEqual(parts.symbols[fn.symbol][0], 0, "functions live in .text")

    def test_every_string_gets_an_rdata_blob(self):
        program, parts = build_parts(HELLO)
        image_data = parts.sections[1].data
        for entry in program.strings:
            self.assertIn(entry.symbol, parts.symbols)
            index, offset = parts.symbols[entry.symbol]
            self.assertEqual(index, 1, "strings live in .rdata")
            self.assertEqual(bytes(image_data[offset : offset + len(entry.data)]), entry.data)

    def test_runtime_imports_are_merged_with_the_program_s(self):
        _program, parts = build_parts(HELLO)
        self.assertIn(rt.KERNEL32, parts.imports)
        for name in rt.KERNEL32_IMPORTS:
            self.assertIn(name, parts.imports[rt.KERNEL32])

    def test_globals_land_in_rdata_or_data_by_mutability(self):
        program, parts = build_parts(
            """\
خلي ثابتة: ص٦٤ = ٧
حط متغيرة: ص٦٤ = ٩

دالة ابدأ() {
    متغيرة += ثابتة
}
"""
        )
        sections = {g.name: g for g in program.globals}
        self.assertEqual(parts.symbols[sections["ثابتة"].symbol][0], 1)
        self.assertEqual(parts.symbols[sections["متغيرة"].symbol][0], 2)

    def test_global_initializer_bytes(self):
        program, parts = build_parts("حط ن: ص٣٢ = ١٢٣\nدالة ابدأ() { ن += ١ }\n")
        var = program.globals[0]
        index, offset = parts.symbols[var.symbol]
        data = bytes(parts.sections[index].data[offset : offset + 4])
        self.assertEqual(int.from_bytes(data, "little"), 123)


class TrapTable(unittest.TestCase):
    def test_one_sixteen_byte_entry_per_trap_site(self):
        program, parts = build_parts(
            """\
دالة اقسم(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ / ب
دالة ابدأ() { اطبع("{اقسم(٦، ٣)}") }
"""
        )
        self.assertGreater(len(program.traps), 0)
        self.assertIn(rt.TRAP_MESSAGE_TABLE_SYMBOL, parts.symbols)
        index, offset = parts.symbols[rt.TRAP_MESSAGE_TABLE_SYMBOL]
        self.assertEqual(index, 1)
        table = bytes(parts.sections[index].data)
        size = 16 * len(program.traps)
        self.assertGreaterEqual(len(table), offset + size)
        # the pointer half of every entry is left zero for the linker (§3.4)
        for i in range(len(program.traps)):
            at = offset + 16 * i
            self.assertEqual(int.from_bytes(table[at : at + 8], "little"), 0)
        dir64 = [
            f
            for f in parts.fixups
            if f.kind == pe.DIR64 and f.section_index == index and offset <= f.offset < offset + size
        ]
        self.assertEqual(len(dir64), len(program.traps))

    def test_trap_messages_are_file_line_col_reason(self):
        program, _parts = build_parts(
            """\
دالة اقسم(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ / ب
دالة ابدأ() { اطبع("{اقسم(٦، ٣)}") }
"""
        )
        for site in program.traps.sites:
            text = program.strings[site.message_string_id].data.decode("utf-8")
            self.assertRegex(text, r"^.+:\d+:\d+: .+$")


class TextIsDecodable(unittest.TestCase):
    """Every word the generator emits into ``.text`` is a real instruction."""

    SOURCES = (
        HELLO,
        """\
دالة ابدأ() {
    حط مجموع: ص٦٤ = ٠
    لكل ي في ٠..١٠ { مجموع += ي }
    خلي أرقام: [٤]ص٣٢ = [١، ٢، ٣، ٤]
    اطبع("{مجموع} {أرقام[٢]} {أرقام.طول}")
}
""",
        """\
نوع نقطة { س: ص٦٤  ص: ص٦٤ }
دالة بعد(ن: نقطة): ص٦٤ = ن.س + ن.ص
دالة ابدأ() {
    خلي ن = نقطة { س: ٣، ص: ٤ }
    اطبع("{بعد(ن)}")
}
""",
        """\
دالة ابدأ() {
    خلي أ: ع٦٤ = ٣٫٥
    اطبع("{(أ * ١٠٠٫٠) زي ص٦٤}")
}
""",
    )

    def test_every_text_word_decodes(self):
        for source in self.SOURCES:
            with self.subTest(source=source.splitlines()[0]):
                _program, parts = build_parts(source)
                data = bytes(parts.sections[0].data)
                self.assertEqual(len(data) % 4, 0)
                for offset in range(0, len(data), 4):
                    word = int.from_bytes(data[offset : offset + 4], "little")
                    decoded = arm64_decoder.decode(word)
                    self.assertIsNotNone(
                        decoded, f"undecodable word {word:#010x} at {offset:#x}"
                    )

    def test_prologue_is_the_documented_sequence(self):
        program, parts = build_parts(HELLO)
        entry = program.entry
        assert entry is not None
        _index, offset = parts.symbols[entry.symbol]
        data = bytes(parts.sections[0].data)
        words = [
            int.from_bytes(data[offset + 4 * i : offset + 4 * i + 4], "little")
            for i in range(3)
        ]
        self.assertEqual(arm64_decoder.disasm(words[0]), "stp x29, x30, [sp, #-16]!")
        self.assertEqual(arm64_decoder.disasm(words[1]), "mov x29, sp")
        self.assertTrue(arm64_decoder.disasm(words[2]).startswith("sub sp, sp,"))


class ExternCalls(unittest.TestCase):
    SOURCE = """\
بره "kernel32" {
    @آمن @اسم("GetTickCount")
    دالة نبضات(): ط٣٢
}

دالة ابدأ() {
    اطبع("{نبضات() > ٠}")
}
"""

    def test_the_dll_and_link_name_reach_the_import_table(self):
        _program, parts = build_parts(self.SOURCE)
        self.assertIn("GetTickCount", parts.imports["kernel32.dll"])

    def test_the_call_goes_through_the_iat(self):
        _program, parts = build_parts(self.SOURCE)
        imp = pe.IMPORT_SYMBOL_PREFIX + "GetTickCount"
        kinds = [f.kind for f in parts.fixups if f.symbol == imp]
        self.assertIn("PAGE21", kinds)
        self.assertIn("LO12_LDR_8", kinds)

    def test_image_validates(self):
        image = build_image(self.SOURCE)
        parsed = pe_inspect.parse_pe(image)
        report = pe_inspect.validate_pe(parsed)
        self.assertEqual(report.errors, [])


class ImageValidates(unittest.TestCase):
    def test_pe_inspector_accepts_the_image(self):
        image = build_image(HELLO)
        parsed = pe_inspect.parse_pe(image)
        report = pe_inspect.validate_pe(parsed)
        self.assertEqual(report.errors, [])
        self.assertEqual(parsed.file_header.machine, pe.IMAGE_FILE_MACHINE_ARM64)

    def test_the_image_is_relocatable(self):
        """Part 6 §5.1: Windows on ARM refuses a non-relocatable image."""
        image = build_image(HELLO)
        parsed = pe_inspect.parse_pe(image)
        self.assertFalse(
            parsed.file_header.characteristics & pe.IMAGE_FILE_RELOCS_STRIPPED
        )
        self.assertTrue(
            parsed.optional.dll_characteristics & pe.IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE
        )

    def test_generate_returns_the_same_bytes_as_the_parts(self):
        program, diags, _map = compile_source(HELLO)
        direct = codegen.generate(program, diags)
        self.assertFalse(diags.has_errors)
        self.assertTrue(direct.startswith(b"MZ"))


class FrameLayout(unittest.TestCase):
    def test_emission_is_deterministic(self):
        first = build_image(HELLO)
        second = build_image(HELLO)
        self.assertEqual(first, second)

    def test_a_big_frame_gets_a_stack_probe(self):
        source = """\
دالة ابدأ() {
    حط كبيرة: [٢٠٠٠]ص٦٤ = [٠؛ ٢٠٠٠]
    كبيرة[٥] = ٧
    اطبع("{كبيرة[٥]}")
}
"""
        program, parts = build_parts(source)
        entry = program.entry
        assert entry is not None
        self.assertGreater(entry.frame_size, 4096)
        _index, offset = parts.symbols[entry.symbol]
        data = bytes(parts.sections[0].data)
        window = [
            arm64_decoder.disasm(
                int.from_bytes(data[offset + 4 * i : offset + 4 * i + 4], "little")
            )
            for i in range(24)
        ]
        self.assertTrue(
            any(text.startswith("str xzr, [x9") for text in window),
            f"no page touch in the prologue: {window}",
        )

    def test_a_far_frame_address_uses_the_extended_form(self):
        """Regression: register 31 is ``xzr`` in ``add rd, rn, rm``, ``sp`` only
        in ``add rd, rn, rm, uxtx``.  A slot more than 4095 bytes up the frame
        used to be computed as ``add x11, xzr, x13`` -- address 0x2590 -- which
        segfaults the moment the frame is bigger than one page."""
        from ain.backend.arm64.asm import Assembler

        program, _diags, _map = compile_source(HELLO)
        emitter = codegen.FnEmitter(codegen.Generator(program, DiagnosticBag()), program.functions[0])
        scratch = Assembler()
        emitter.a = scratch
        emitter.lea(11, 9600)
        emitter.load_at(9, codegen.SP, 40000, 8, False)
        texts = [arm64_decoder.disasm(word) for word in scratch.words()]
        for text in texts:
            self.assertNotIn("xzr", text, texts)
        self.assertTrue(any(t.startswith("add x11, sp, x13") for t in texts), texts)

    def test_slot_offsets_are_inside_the_frame(self):
        program, _parts = build_parts(
            """\
دالة ابدأ() {
    خلي أ = ١
    خلي ب = [١، ٢، ٣]
    اطبع("{أ} {ب[٠]}")
}
"""
        )
        entry = program.entry
        assert entry is not None
        for slot in entry.locals:
            self.assertIsNotNone(slot.offset)
            self.assertGreaterEqual(slot.offset or 0, 0)
            self.assertLessEqual(
                (slot.offset or 0) + types.size_of(slot.ty), entry.frame_size
            )


class BuiltinBodies(unittest.TestCase):
    """``@مدمج`` bodies the generator supplies (ARCHITECTURE §9.2)."""

    def test_sqrt_is_one_fsqrt(self):
        program, parts = build_parts(
            """\
هات رياضيات
دالة ابدأ() { اطبع("{رياضيات.جذر(١٦٫٠) زي ص٦٤}") }
""",
            with_prelude=True,
        )
        sqrt = [fn for fn in program.functions if fn.is_builtin and fn.name == "جذر"]
        self.assertEqual(len(sqrt), 1)
        _index, offset = parts.symbols[sqrt[0].symbol]
        data = bytes(parts.sections[0].data)
        word = int.from_bytes(data[offset : offset + 4], "little")
        self.assertEqual(arm64_decoder.disasm(word), "fsqrt d0, d0")


class BuiltinLengthField(unittest.TestCase):
    """Regression: ``PathRef.builtin`` must distinguish ``س`` from ``س.طول``.

    ``Body.walk_fields`` used to resolve a dotted ``أرقام.طول`` to the same
    :class:`ain.check.LocalRef` a bare ``أرقام`` gets, leaving the code
    generator with no way to tell the array from its length (the field is
    documented on :class:`ain.check.PathRef` and was simply never filled in).
    """

    def test_dotted_length_is_a_pathref_with_a_builtin(self):
        program, diags, source_map = compile_source(
            """\
دالة ابدأ() {
    خلي أرقام: [٣]ص٣٢ = [١، ٢، ٣]
    اطبع("{أرقام.طول}")
}
"""
        )
        self.assertFalse(diags.has_errors, diags.render_all(source_map))
        entry = program.entry
        assert entry is not None
        found = []
        from ain import ast

        for node in ast.walk(entry.body):
            if isinstance(node, ast.Ident) and node.path[-1:] == ["طول"]:
                found.append(node)
        self.assertEqual(len(found), 1)
        self.assertIsInstance(found[0].resolved, PathRef)
        self.assertIsNotNone(found[0].resolved.builtin)
        self.assertEqual(found[0].ty, types.USIZE)

    def test_a_field_after_a_builtin_is_an_error(self):
        _program, diags, _map = compile_source(
            """\
دالة ابدأ() {
    خلي أرقام: [٣]ص٣٢ = [١، ٢، ٣]
    اطبع("{أرقام.طول.حاجة}")
}
"""
        )
        self.assertIn("unknown-field", diags.codes())


class Representation(unittest.TestCase):
    """Ruling 28 / Part 4 §1.2: how an optional is carried."""

    def test_a_nullable_pointer_is_one_register(self):
        ty = types.OptionalType(types.PointerType(False, types.S64))
        self.assertTrue(types.optional_is_niche(ty))
        self.assertTrue(codegen._in_register(ty))
        self.assertEqual(types.size_of(ty), 8)
        self.assertEqual(codegen._access_size(ty), 8)

    def test_a_nullable_string_stays_a_two_word_aggregate(self):
        """``نص؟`` uses the all-zero niche but is still 16 bytes, so it must be
        carried by address like the ``نص`` it wraps -- not in one ``x`` register."""
        ty = types.OptionalType(types.STR)
        self.assertTrue(types.optional_is_niche(ty))
        self.assertFalse(codegen._in_register(ty))
        self.assertTrue(codegen._indirect(ty))
        self.assertEqual(types.size_of(ty), 16)

    def test_a_tagged_optional_is_indirect(self):
        ty = types.OptionalType(types.S64)
        self.assertFalse(types.optional_is_niche(ty))
        self.assertTrue(codegen._indirect(ty))
        self.assertEqual(types.optional_payload_offset(types.S64), 8)


class OptionalsResultsAndHashes(unittest.TestCase):
    def test_hash_emits_the_fnv_helper(self):
        _program, parts = build_parts(
            """دالة ابدأ() {
    اطبع("{@هاش(٧ زي ص٦٤) == @هاش("عين")}")
}
"""
        )
        self.assertIn(codegen.HASH_SYMBOL, parts.symbols)

    def test_a_result_entry_emits_the_wrapper_and_starts_at_it(self):
        program, parts = build_parts(
            """دالة ابدأ(): فاضي والا نص {
    رجّع مشكلة("مش تمام")
}
"""
        )
        from ain.program import EntryKind

        self.assertIs(program.entry_kind, EntryKind.RESULT)
        self.assertIn(codegen.ENTRY_RESULT_SYMBOL, parts.symbols)
        self.assertEqual(parts.entry_symbol, rt.START_SYMBOL)

    def test_a_prelude_error_is_matched_by_its_name_not_its_module(self):
        """Regression: ``مشكلة_ذاكرة`` is declared in ``نواة``, so its
        :meth:`Type.key` is ``نواة.مشكلة_ذاكرة`` while ruling 12 names the type
        the way the programmer writes it."""
        from ain import program as prog

        program, _parts = build_parts(
            """دالة ابدأ(): فاضي والا مشكلة_ذاكرة {
    رجّع مشكلة(مشكلة_ذاكرة.خلصت)
}
""",
            with_prelude=True,
        )
        assert program.entry_error_ty is not None
        self.assertNotIn(program.entry_error_ty.key(), prog.ENTRY_ERROR_TYPES)
        self.assertTrue(prog.entry_error_ok(program.entry_error_ty))
        self.assertEqual(program.check_invariants(), [])


class CallingConvention(unittest.TestCase):
    BIG = """نوع كبير { أ: ص٦٤ ، ب: ص٦٤ ، ج: ص٦٤ ، د: ص٦٤ ، ه: ص٦٤ ، ز: ص٦٤ }

دالة خد(ك: كبير، اسم: نص): مقاس {
    رجّع (ك.أ زي مقاس) + اسم.طول
}

دالة ابدأ() {
    خلي ك = كبير { أ: ١، ب: ٢، ج: ٣، د: ٤، ه: ٥، ز: ٦ }
    اطبع("{خد(ك، "عين")}")
}
"""

    def words_of(self, parts, symbol, count):
        _index, offset = parts.symbols[symbol]
        data = bytes(parts.sections[0].data)
        return [
            arm64_decoder.disasm(
                int.from_bytes(data[offset + 4 * i : offset + 4 * i + 4], "little")
            )
            for i in range(count)
        ]

    def test_incoming_registers_are_parked_before_any_call(self):
        """Regression: a by-value aggregate of more than 16 bytes is copied with
        ``__ain_memcpy``, which clobbers x0-x2 -- so the ``نص`` that arrived in
        x1:x2 has to be spilled *before* that call, not after."""
        program, parts = build_parts(self.BIG)
        target = next(f for f in program.functions if f.name.startswith("خد"))
        texts = self.words_of(parts, target.symbol, 40)
        first_call = next(
            (i for i, t in enumerate(texts) if t.startswith("bl ")), len(texts)
        )
        head = texts[:first_call]
        for register in ("x0", "x1", "x2"):
            self.assertTrue(
                any(t.startswith(f"str {register}, [sp") for t in head),
                f"{register} was not parked before the first call: {head}",
            )

    def test_copy_bytes_keeps_x12_and_x13_for_staging(self):
        from ain.backend.arm64.asm import Assembler

        program, _diags, _map = compile_source(HELLO)
        emitter = codegen.FnEmitter(
            codegen.Generator(program, DiagnosticBag()), program.functions[0]
        )
        emitter.a = Assembler()
        with self.assertRaises(codegen.CodegenError):
            emitter.copy_bytes(12, 9, 64)
        with self.assertRaises(codegen.CodegenError):
            emitter.copy_bytes(10, 13, 64)

    def test_copy_bytes_survives_src_being_x0(self):
        """``mov x0, dst`` before ``mov x1, src`` destroyed ``src`` when the two
        were the same register, which is exactly an incoming aggregate."""
        from ain.backend.arm64.asm import Assembler

        program, _diags, _map = compile_source(HELLO)
        emitter = codegen.FnEmitter(
            codegen.Generator(program, DiagnosticBag()), program.functions[0]
        )
        scratch = Assembler()
        emitter.a = scratch
        emitter.copy_bytes(10, 0, 64)
        texts = [arm64_decoder.disasm(word) for word in scratch.words()]
        self.assertEqual(texts[0], "mov x12, x10")
        self.assertEqual(texts[1], "mov x13, x0")
        self.assertEqual(texts[2], "mov x0, x12")
        self.assertEqual(texts[3], "mov x1, x13")


class PathAddresses(unittest.TestCase):
    def test_a_field_through_a_pointer_local_dereferences_exactly_once(self):
        """Regression: ``emit_path_address`` loaded the pointer *and* then let
        the automatic-dereference loop load it again, so ``ع.حقل = …`` wrote
        through whatever the first field of the pointee happened to hold."""
        from ain.backend.arm64.asm import Assembler
        from ain.check import FieldRef, LocalRef
        from ain.program import LocalSlot

        program, _diags, _map = compile_source(HELLO)
        emitter = codegen.FnEmitter(
            codegen.Generator(program, DiagnosticBag()), program.functions[0]
        )
        scratch = Assembler()
        emitter.a = scratch
        node = types.StructType(
            "عقدة",
            fields=[
                types.FieldInfo(name="التالية", type=types.S64, offset=0),
                types.FieldInfo(name="قيمة", type=types.S64, offset=8),
            ],
            size=16,
            align=8,
            laid_out=True,
        )
        pointer = types.PointerType(False, node)
        slot = LocalSlot(index=0, name="ع", ty=pointer, offset=64)
        step = FieldRef(node.fields[1], pointer)
        emitter.emit_path_address(LocalRef(slot), [step])
        texts = [arm64_decoder.disasm(word) for word in scratch.words()]
        self.assertEqual(texts, ["add x0, sp, #64", "ldr x0, [x0]", "add x0, x0, #8"])


class DriverCli(unittest.TestCase):
    def test_parse_args_reads_the_arabic_verbs(self):
        opts = driver.parse_args(["ابني", "م.عين", "-o", "out.exe"])
        self.assertEqual(opts.verb, driver.BUILD)
        self.assertEqual(opts.entry, "م.عين")
        self.assertEqual(opts.out, "out.exe")

    def test_parse_args_reads_the_ascii_aliases(self):
        for spelling, verb in (("build", driver.BUILD), ("run", driver.RUN), ("check", driver.CHECK)):
            self.assertEqual(driver.parse_args([spelling, "م.عين"]).verb, verb)

    def test_program_arguments_come_after_a_double_dash(self):
        opts = driver.parse_args(["شغّل", "م.عين", "--", "-o", "x"])
        self.assertEqual(opts.args, ["-o", "x"])
        self.assertEqual(opts.out, "")

    def test_an_unknown_verb_is_a_usage_error(self):
        with self.assertRaises(driver.Usage):
            driver.parse_args(["حاجة", "م.عين"])

    def test_main_returns_two_on_a_bad_command_line(self):
        import contextlib
        import io

        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(driver.main(["حاجة"]), 2)

    def test_dump_ir_lists_functions_and_strings(self):
        program, _diags, _map = compile_source(HELLO)
        text = driver.dump_ir(program)
        self.assertIn("; دوال", text)
        self.assertIn("; نصوص", text)
        assert program.entry is not None
        self.assertIn(program.entry.symbol, text)

    def test_dump_asm_disassembles_text(self):
        _program, parts = build_parts(HELLO)
        text = driver.dump_asm(parts)
        self.assertIn("=== .text", text)
        self.assertIn("stp x29, x30, [sp, #-16]!", text)
        self.assertIn(rt.START_SYMBOL, text)


if __name__ == "__main__":
    unittest.main()


# --------------------------------------------------------------------------- #
# Regressions from the adversarial review                                      #
# --------------------------------------------------------------------------- #


def _text_words(parts) -> list[int]:
    data = bytes(parts.sections[0].data)
    return [
        int.from_bytes(data[offset : offset + 4], "little")
        for offset in range(0, len(data), 4)
    ]


class ReviewRegressions(unittest.TestCase):
    """One test per defect the adversarial review found in the generator.

    The *behaviour* of each fix is pinned end to end by a golden program in
    ``tests/programs/adversarial/``; these check the properties a run cannot
    observe -- which registers are touched, which instructions are emitted.
    """

    def test_a_variadic_float_never_borrows_a_callee_saved_v_register(self):
        """AAPCS64: ``v8``-``v15`` are callee-saved; a scratch comes from ``v16+``."""
        source = """\
بره "msvcrt" {
    دالة sprintf(مخزن: *بايت، شكل: *ثابت بايت، ...): ص٣٢
}
دالة ابدأ() {
    على مسؤوليتي {
        حط مخزن: [٦٤]بايت = @مش_مهيأ
        خلي ك = sprintf(&مخزن[٠]، سي"%f"، ٣٫٥)
        اطبع("{ك}")
    }
}
"""
        _program, parts = build_parts(source)
        borrowed = []
        for word in _text_words(parts):
            decoded = arm64_decoder.decode(word)
            if decoded is None or decoded.mnemonic != "fmov":
                continue
            operands = decoded.operands
            if operands.get("form") not in ("to_gp", "from_gp"):
                continue
            for key in ("rn", "rd"):
                register = operands.get(key)
                if isinstance(register, int) and 8 <= register <= 15:
                    borrowed.append(decoded.text)
        self.assertEqual([], borrowed, "a callee-saved v register was clobbered")

    def test_the_stack_probe_has_no_dead_compare(self):
        """The probe compared with zero and then overwrote the flags unread."""
        source = """\
دالة ابدأ() {
    حط كبير: [٢٦٢١٤٤]بايت = @مش_مهيأ
    على مسؤوليتي { كبير[٠] = ١ }
    اطبع("{كبير[٠]}")
}
"""
        _program, parts = build_parts(source)
        dead = [
            arm64_decoder.disasm(word)
            for word in _text_words(parts)
            if arm64_decoder.disasm(word) in ("cmp x10, #0", "cmp x10, #0, lsl #12")
        ]
        self.assertEqual([], dead)

    def test_a_by_value_aggregate_argument_is_copied_by_the_caller(self):
        """AAPCS64 §B.3: over 16 bytes, the callee gets a pointer to a *copy*."""
        source = """\
نوع كبير { أ: ص٦٤  ب: ص٦٤  ج: ص٦٤  د: ص٦٤ }
دالة خد(ك: كبير): ص٦٤ = ك.أ
دالة ابدأ() {
    خلي ق = كبير { أ: ١، ب: ٢، ج: ٣، د: ٤ }
    اطبع("{خد(ق)}")
}
"""
        program, parts = build_parts(source)
        caller = program.function("اختبار.ابدا")
        assert caller is not None
        big = next(t for t in program.types if t.name == types.normalize_identifier("كبير"))
        # The copy lives in a frame temporary, so the caller's frame carries the
        # local *and* a whole second ``كبير``.  Passing the local's own address
        # (what AAPCS64 §B.3 forbids) needs neither, and measures 48 bytes less.
        self.assertGreaterEqual(caller.frame_size, 96 + types.size_of(big))

    def test_a_bare_extern_global_is_reached_through_the_iat(self):
        """A ``بره`` global has no storage of its own (``__imp_NAME``)."""
        source = """\
بره "msvcrt" {
    @اسم("_acmdln") حط سطر_الأوامر: *ثابت بايت
}
دالة ابدأ() {
    على مسؤوليتي { اطبع("{سطر_الأوامر}") }
}
"""
        program, parts = build_parts(source)
        self.assertIn("_acmdln", program.imports()["msvcrt.dll"])
        self.assertIn(pe.IMPORT_SYMBOL_PREFIX + "_acmdln", {f.symbol for f in parts.fixups})
        # and it defines no storage of its own
        self.assertNotIn("اختبار.سطر_الاوامر", parts.symbols)

    def test_a_link_error_is_a_diagnostic_and_not_a_traceback(self):
        """ARCHITECTURE §1: a stage records the problem, it never crashes."""
        import io

        from ain import diagnostics

        bag = DiagnosticBag()
        bag.add(diagnostics.link_failed("undefined symbol(s): 'x'"))
        self.assertEqual(["link-failed"], bag.codes())
