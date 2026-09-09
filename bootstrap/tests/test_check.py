"""Tests for ``ain.check`` -- part 1 of the عين-٠ checker.

Positive cases go through :func:`checked`, which parses one source string (plus
any extra modules) and returns the :class:`ain.program.Program`; negative cases
assert on :meth:`ain.diagnostics.DiagnosticBag.codes`, never on Arabic text.

Most tests run **without** the prelude (``prelude=False``), which is both faster
and sharper: the language core does not need the library.  The ones that do --
module resolution, visibility, ``وقّف``, ``@جمع_بفيض`` -- ask for it explicitly.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ain import ast, check, program, types  # noqa: E402
from ain.check import check as run_check  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex  # noqa: E402
from ain.parser import parse  # noqa: E402
from ain.prelude import load_prelude  # noqa: E402
from ain.source import SourceMap  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAMS = os.path.join(HERE, "programs")
LIBRARY = os.path.join(os.path.dirname(HERE), "مكتبة٠")


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


def checked(
    source: str,
    *,
    prelude: bool = False,
    others: dict[str, str] | None = None,
    entry: str = "ابدأ",
    freestanding: bool = False,
) -> tuple[program.Program, DiagnosticBag, SourceMap]:
    """Parse ``source`` (module ``""``) plus ``others`` and run the checker."""
    source_map = SourceMap()
    bag = DiagnosticBag()
    modules: list[ast.Module] = load_prelude(source_map, bag) if prelude else []
    for name, text in (others or {}).items():
        extra = source_map.add(name + ".عين", text, name)
        modules.append(parse(lex(extra, bag), extra, bag))
    main_file = source_map.add("رئيسي.عين", source, "")
    modules.append(parse(lex(main_file, bag), main_file, bag))
    result = run_check(
        modules, bag, source_map=source_map, entry=entry, freestanding=freestanding
    )
    return result, bag, source_map


def codes(source: str, **kwargs) -> list[str]:
    _prog, bag, _map = checked(source, **kwargs)
    return bag.codes()


def _trap_message_ok(site: program.TrapSite, text: str) -> bool:
    """Part 4 §2.1: ``path:line:col: reason`` -- and the two traps that name
    their own reason at run time end at the prefix (Part 7 §1)."""
    if ":" not in text:
        return False
    if site.kind in (program.TrapKind.PANIC, program.TrapKind.ASSERT):
        return text.endswith(": ")
    return site.kind.value in text


def wrap(body: str, extra: str = "") -> str:
    """A whole program whose ``ابدأ`` body is ``body``."""
    return f"{extra}\nدالة ابدأ() {{\n{body}\n}}\n"


class CheckerCase(unittest.TestCase):
    def assertClean(self, source: str, **kwargs) -> program.Program:
        result, bag, source_map = checked(source, **kwargs)
        self.assertEqual(
            bag.error_count, 0, msg="\n" + bag.render_all(source_map)
        )
        self.assertEqual([], result.check_invariants())
        return result

    def assertCode(self, source: str, code: str, **kwargs) -> None:
        found = codes(source, **kwargs)
        self.assertIn(code, found, msg=f"got {found}")

    def assertNoCode(self, source: str, code: str, **kwargs) -> None:
        found = codes(source, **kwargs)
        self.assertNotIn(code, found, msg=f"got {found}")

    def body_of(self, result: program.Program, symbol: str = "ابدا"):
        found = result.function(symbol)
        self.assertIsNotNone(found, msg=f"no function {symbol!r}")
        return found

    def local(self, result: program.Program, name: str, symbol: str = "ابدا"):
        fn = self.body_of(result, symbol)
        folded = types.normalize_identifier(name)
        for slot in fn.locals:
            if slot.name == folded:
                return slot
        self.fail(f"no local {name!r} in {symbol!r}: {[s.name for s in fn.locals]}")

    def type_of(self, source_body: str, name: str, extra: str = "") -> types.Type:
        result = self.assertClean(wrap(source_body, extra))
        return self.local(result, name).ty


# --------------------------------------------------------------------------- #
# 1. Modules, the prelude and visibility                                       #
# --------------------------------------------------------------------------- #


class TestModules(CheckerCase):
    def test_the_library_loads_collects_and_lays_out(self) -> None:
        result = self.assertClean(wrap('اطبع("أهلا")'), prelude=True)
        self.assertIsNotNone(result.entry)
        self.assertEqual(program.EntryKind.UNIT, result.entry_kind)

    def test_the_prelude_puts_its_public_names_in_every_module(self) -> None:
        source_map = SourceMap()
        bag = DiagnosticBag()
        modules = load_prelude(source_map, bag)
        main_file = source_map.add("رئيسي.عين", wrap(""), "")
        modules.append(parse(lex(main_file, bag), main_file, bag))
        checker = check.Checker(modules, bag, source_map=source_map)
        for name in ("مخصص", "قايمة", "قاموس", "مسودة", "نتيجة", "فيض", "مشكلة_ذاكرة"):
            self.assertIn(types.normalize_identifier(name), checker.universe, name)
        for name in ("نظام", "ذاكرة"):
            self.assertIn(types.normalize_identifier(name), checker.universe, name)
        # a builtin type name is never shadowed by the module of the same name
        self.assertIs(types.STR, checker.universe[types.normalize_identifier("نص")])

    def test_haat_binds_a_sibling_module(self) -> None:
        helper = "عام دالة ضعّف(ن: ص٦٤): ص٦٤ = ن * ٢\n"
        result = self.assertClean(
            "هات مساعد\n" + wrap("خلي س = مساعد.ضعّف(٢١)"),
            others={"مساعد": helper},
        )
        self.assertEqual(types.S64, self.local(result, "س").ty)
        self.assertIsNotNone(result.function("مساعد.ضعف"))

    def test_haat_besm_renames_the_module(self) -> None:
        helper = "عام دالة ضعّف(ن: ص٦٤): ص٦٤ = ن * ٢\n"
        self.assertClean(
            "هات مساعد باسم م\n" + wrap("خلي س = م.ضعّف(٢١)"), others={"مساعد": helper}
        )

    def test_haat_men_imports_items_unqualified(self) -> None:
        helper = "عام دالة اجمع(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ + ب\n"
        self.assertClean(
            "هات من حساب { اجمع }\n" + wrap("خلي س = اجمع(١، ٢)"),
            others={"حساب": helper},
        )

    def test_an_unknown_module_is_reported_at_the_path(self) -> None:
        self.assertCode("هات مش_موجودة\n" + wrap(""), "unknown-module")

    def test_a_private_item_is_not_visible_across_modules(self) -> None:
        helper = "دالة سري(): ص٦٤ = ٣\n"
        self.assertCode(
            "هات مساعد\n" + wrap("خلي س = مساعد.سري()"),
            "private-item",
            others={"مساعد": helper},
        )

    def test_a_private_item_is_not_importable_by_name(self) -> None:
        helper = "دالة سري(): ص٦٤ = ٣\n"
        self.assertCode(
            "هات من مساعد { سري }\n" + wrap(""),
            "private-item",
            others={"مساعد": helper},
        )

    def test_a_public_item_is_visible(self) -> None:
        helper = "عام دالة علني(): ص٦٤ = ٣\n"
        self.assertClean(
            "هات مساعد\n" + wrap("خلي س = مساعد.علني()"), others={"مساعد": helper}
        )

    def test_a_duplicate_declaration_is_reported_once(self) -> None:
        found = codes("دالة ف() {}\nدالة ف() {}\n" + wrap(""))
        self.assertEqual(1, found.count("duplicate-declaration"), found)


# --------------------------------------------------------------------------- #
# 2. The entry point                                                           #
# --------------------------------------------------------------------------- #


class TestEntry(CheckerCase):
    def test_a_missing_entry_is_reported(self) -> None:
        self.assertCode("دالة تاني() {}\n", "missing-entry-point")

    def test_a_unit_entry_is_the_default_kind(self) -> None:
        result = self.assertClean(wrap(""))
        self.assertEqual(program.EntryKind.UNIT, result.entry_kind)
        self.assertTrue(result.entry.is_entry)

    def test_an_s32_entry_is_an_exit_code(self) -> None:
        result = self.assertClean("دالة ابدأ(): ص٣٢ { رجّع ٤٢ }\n")
        self.assertEqual(program.EntryKind.EXIT_CODE, result.entry_kind)

    def test_a_result_entry_records_its_error_type(self) -> None:
        _prog, bag, _map = checked("دالة ابدأ(): فاضي والا نص { رجّع }\n")
        self.assertNotIn("bad-entry-error-type", bag.codes())

    def test_an_unprintable_entry_error_type_is_rejected(self) -> None:
        source = "نوع مشكلتي { يا حاجة }\nدالة ابدأ(): فاضي والا مشكلتي { رجّع }\n"
        self.assertCode(source, "bad-entry-error-type")

    def test_a_bad_entry_return_type_is_rejected(self) -> None:
        self.assertCode("دالة ابدأ(): ص٦٤ { رجّع ١ }\n", "bad-entry-signature")

    def test_two_entry_points_are_a_duplicate(self) -> None:
        helper = "عام دالة ابدأ() {}\n"
        self.assertCode(
            wrap(""), "duplicate-declaration", others={"تاني": helper}
        )

    def test_a_freestanding_build_names_its_own_entry(self) -> None:
        source = '@تصدير @اسم("_start")\nدالة يبدأ() {\nخلي س = ١\n}\n'
        result = self.assertClean(source, entry="يبدأ", freestanding=True)
        self.assertTrue(result.freestanding)
        self.assertTrue(result.entry.is_export)
        self.assertEqual("_start", result.entry.export_name)
        self.assertEqual([("_start", "يبدا")], result.exports())

    def test_export_outside_a_freestanding_build_is_stage_one(self) -> None:
        source = '@تصدير\nدالة تاني() {}\n' + wrap("")
        self.assertCode(source, "stage1-feature")


# --------------------------------------------------------------------------- #
# 3. Type expressions, layout and generics                                     #
# --------------------------------------------------------------------------- #


class TestTypes(CheckerCase):
    def test_the_builtin_scalar_types_resolve(self) -> None:
        body = """
        خلي أ: ص٨ = ١
        خلي ب: ط١٦ = ٢
        خلي ج: مقاس = ٣
        خلي د: فرق = ٤
        خلي هـ: ع٦٤ = ١٫٥
        خلي و_: منطقي = صح
        خلي ز: حرف = 'ح'
        خلي ح: نص = "س"
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.S8, self.local(result, "أ").ty)
        self.assertEqual(types.U16, self.local(result, "ب").ty)
        self.assertEqual(types.USIZE, self.local(result, "ج").ty)
        self.assertEqual(types.ISIZE, self.local(result, "د").ty)
        self.assertEqual(types.F64, self.local(result, "هـ").ty)
        self.assertEqual(types.BOOL, self.local(result, "و_").ty)
        self.assertEqual(types.CHAR, self.local(result, "ز").ty)
        self.assertEqual(types.STR, self.local(result, "ح").ty)

    def test_composite_type_expressions_resolve(self) -> None:
        body = """
        حط م: [٤]ص٣٢ = [١، ٢، ٣، ٤]
        خلي ش: []ثابت ص٣٢ = م[٠..٢]
        خلي ر: &ثابت [٤]ص٣٢ = &م
        """
        result = self.assertClean(wrap(body))
        self.assertEqual("[4]ص٣٢", self.local(result, "م").ty.key())
        self.assertEqual("[]ثابت ص٣٢", self.local(result, "ش").ty.key())
        self.assertEqual("&ثابت [4]ص٣٢", self.local(result, "ر").ty.key())

    def test_a_struct_is_laid_out_with_c_layout(self) -> None:
        extra = """
        نوع سجل {
            علم: منطقي
            عدد: ص٣٢
            بايتة: ط٨
        }
        """
        body = """
        اطبع("{@حجم(سجل)} {@محاذاة(سجل)} {@إزاحة(سجل، عدد)}")
        """
        result = self.assertClean(wrap(body, extra))
        record = next(t for t in result.types if t.name == "سجل")
        self.assertEqual(12, record.size)
        self.assertEqual(4, record.align)
        self.assertEqual(0, record.field_named("علم").offset)
        self.assertEqual(4, record.field_named("عدد").offset)
        self.assertEqual(8, record.field_named("بايتة").offset)

    def test_a_tagged_union_gets_the_smallest_tag(self) -> None:
        extra = "نوع لون { يا أحمر يا أخضر يا أزرق }"
        result = self.assertClean(wrap("خلي ل = لون.أخضر", extra))
        union = next(t for t in result.types if t.name == "لون")
        self.assertEqual(types.U8, union.tag_type)
        green = union.variant_named(types.normalize_identifier("أخضر"))
        self.assertIsNotNone(green)
        self.assertEqual(1, green.tag)
        self.assertTrue(union.is_payload_less)

    def test_explicit_tag_values_are_folded(self) -> None:
        extra = "نوع علم { يا واحد = ١ يا اتنين = ٢ يا اربعة = ٤ }"
        result = self.assertClean(wrap("خلي ع = علم.اربعة", extra))
        union = next(t for t in result.types if t.name == "علم")
        self.assertEqual(4, union.variant_named("اربعة").tag)
        self.assertEqual(2, union.variant_named("اتنين").tag)

    def test_a_union_with_a_payload_is_laid_out(self) -> None:
        extra = "نوع شكل { يا دايرة(نق: ص٦٤) يا نقطة }"
        result = self.assertClean(wrap("خلي ش = شكل.دايرة(٣)", extra))
        union = next(t for t in result.types if t.name == "شكل")
        self.assertEqual(8, union.align)
        self.assertEqual(16, union.size)
        self.assertFalse(union.is_payload_less)

    def test_an_alias_is_transparent(self) -> None:
        self.assertEqual(types.U8, self.type_of("خلي س: بايتاتي = ٥", "س", "نوع بايتاتي = ط٨"))

    def test_a_recursive_type_through_a_pointer_is_legal(self) -> None:
        extra = "نوع عقدة { قيمة: ص٦٤، بعده: *عقدة }"
        self.assertClean(wrap("اطبع(\"{@حجم(عقدة)}\")", extra))

    def test_a_directly_recursive_type_is_an_error(self) -> None:
        extra = "نوع عقدة { قيمة: ص٦٤، بعده: عقدة }"
        self.assertCode(wrap("اطبع(\"{@حجم(عقدة)}\")", extra), "recursive-type")

    def test_a_generic_struct_is_instantiated_per_argument(self) -> None:
        extra = """
        نوع صندوق[ت] { عام قيمة: ت }
        """
        body = """
        خلي أ = صندوق[ص٦٤] { قيمة: ١ }
        خلي ب = صندوق[نص] { قيمة: "س" }
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual("صندوق[ص٦٤]", self.local(result, "أ").ty.key())
        self.assertEqual("صندوق[نص]", self.local(result, "ب").ty.key())
        keys = {t.key() for t in result.types}
        self.assertIn("صندوق[ص٦٤]", keys)
        self.assertIn("صندوق[نص]", keys)

    def test_too_many_type_arguments_are_reported(self) -> None:
        extra = "نوع صندوق[ت] { عام قيمة: ت }"
        self.assertCode(
            wrap("خلي أ: صندوق[ص٦٤، نص] = صندوق[ص٦٤] { قيمة: ١ }", extra),
            "wrong-type-arg-count",
        )

    def test_a_function_pointer_type_resolves(self) -> None:
        extra = "دالة مربع(س: ص٣٢): ص٣٢ = س * س"
        result = self.assertClean(wrap("حط ف: دالة(ص٣٢): ص٣٢ = مربع", extra))
        self.assertEqual("دالة(ص٣٢):ص٣٢", self.local(result, "ف").ty.key())

    def test_an_unknown_type_name_is_reported(self) -> None:
        self.assertCode(wrap("خلي س: مش_نوع = ١"), "unknown-identifier")

    def test_a_stage1_type_name_says_so(self) -> None:
        self.assertCode(wrap("خلي س: ص١٢٨ = ١"), "stage1-feature")


# --------------------------------------------------------------------------- #
# 4. Constants                                                                 #
# --------------------------------------------------------------------------- #


class TestConstants(CheckerCase):
    def test_a_const_is_folded_and_typed(self) -> None:
        result = self.assertClean("ثابت حد = ١٠٢٤\n" + wrap("خلي س = حد"))
        self.assertEqual(types.S64, self.local(result, "س").ty)

    def test_a_const_may_be_an_array_length(self) -> None:
        source = "ثابت طوله: مقاس = ٣\n" + wrap("حط م: [طوله]ص٣٢ = [١، ٢، ٣]")
        result = self.assertClean(source)
        self.assertEqual("[3]ص٣٢", self.local(result, "م").ty.key())

    def test_size_align_offset_are_usize_constants(self) -> None:
        extra = "نوع سجل { أ: ص٣٢، ب: ص٦٤ }"
        body = """
        خلي ح = @حجم(سجل)
        خلي م = @محاذاة(سجل)
        خلي ز = @إزاحة(سجل، ب)
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.USIZE, self.local(result, "ح").ty)
        self.assertEqual(types.USIZE, self.local(result, "م").ty)
        self.assertEqual(types.USIZE, self.local(result, "ز").ty)

    def test_a_const_cycle_is_an_error(self) -> None:
        self.assertCode("ثابت أ = ب\nثابت ب = أ\n" + wrap("خلي س = أ"), "const-cycle")

    def test_a_non_constant_initializer_is_rejected(self) -> None:
        source = "دالة ف(): ص٦٤ = ٣\nثابت أ = ف()\n" + wrap("خلي س = أ")
        self.assertCode(source, "not-constant")

    def test_a_global_gets_a_folded_initializer(self) -> None:
        result = self.assertClean("عام حط عداد: ص٦٤ = ٧\n" + wrap("خلي س = عداد"))
        self.assertEqual(1, len(result.globals))
        var = result.globals[0]
        self.assertEqual(types.S64, var.ty)
        self.assertIsInstance(var.init, program.ConstInt)
        self.assertEqual(7, var.init.value)
        self.assertTrue(var.is_mut)
        self.assertEqual(".data", var.section)

    def test_an_immutable_global_lands_in_rdata(self) -> None:
        result = self.assertClean("خلي الأصل: ص٦٤ = ٣\n" + wrap("خلي س = الأصل"))
        self.assertEqual(".rdata", result.globals[0].section)

    def test_a_global_without_an_annotation_takes_its_initializer_type(self) -> None:
        result = self.assertClean("حط عداد = ٠\n" + wrap("خلي س = عداد"))
        self.assertEqual(types.S64, result.globals[0].ty)

    def test_a_global_struct_literal_folds_field_by_field(self) -> None:
        extra = "نوع نقطة { س: ص٦٤، ص: ص٦٤ }"
        source = extra + "\nخلي الأصل = نقطة { س: ١، ص: ٢ }\n" + wrap("خلي ن = الأصل")
        result = self.assertClean(source)
        init = result.globals[0].init
        self.assertIsInstance(init, program.ConstStruct)
        self.assertEqual(2, len(init.fields))


# --------------------------------------------------------------------------- #
# 5. Literals, inference and conversions                                       #
# --------------------------------------------------------------------------- #


class TestLiteralsAndConversions(CheckerCase):
    def test_an_untyped_integer_defaults_to_s64(self) -> None:
        self.assertEqual(types.S64, self.type_of("خلي س = ٣", "س"))

    def test_an_untyped_float_defaults_to_f64(self) -> None:
        self.assertEqual(types.F64, self.type_of("خلي س = ٣٫٥", "س"))

    def test_an_untyped_literal_adopts_the_annotation(self) -> None:
        self.assertEqual(types.U8, self.type_of("خلي س: ط٨ = ٢٥٥", "س"))

    def test_an_untyped_literal_out_of_range_is_an_error(self) -> None:
        self.assertCode(wrap("خلي س: ط٨ = ٢٥٦"), "literal-out-of-range")
        self.assertCode(wrap("خلي س: ص٨ = -١٢٩"), "literal-out-of-range")

    def test_a_literal_that_fits_is_accepted_at_the_edges(self) -> None:
        self.assertClean(wrap("خلي أ: ص٨ = -١٢٨\nخلي ب: ط٨ = ٢٥٥"))

    def test_lossless_widening_is_implicit(self) -> None:
        extra = "دالة ف(ن: ص٦٤): ص٦٤ = ن"
        self.assertClean(wrap("حط ص: ص٣٢ = ١\nخلي س = ف(ص)", extra))

    def test_narrowing_is_not_implicit(self) -> None:
        extra = "دالة ف(ن: ص٣٢): ص٣٢ = ن"
        self.assertCode(wrap("حط ص: ص٦٤ = ١\nخلي س = ف(ص)", extra), "type-mismatch")

    def test_mixing_integer_types_is_an_error(self) -> None:
        self.assertCode(
            wrap("حط أ: ص٣٢ = ١\nحط ب: ط٣٢ = ٢\nخلي ج = أ + ب"), "type-mismatch"
        )

    def test_a_literal_operand_takes_the_other_side_type(self) -> None:
        self.assertEqual(types.U8, self.type_of("حط أ: ط٨ = ١\nخلي ب = أ + ٢", "ب"))

    def test_a_string_literal_is_interned_once(self) -> None:
        result = self.assertClean(wrap('اطبع("أهلا")\nاطبع("أهلا")'))
        blobs = [entry for entry in result.strings if entry.text == "أهلا"]
        self.assertEqual(1, len(blobs))

    def test_a_c_string_is_a_const_byte_pointer(self) -> None:
        self.assertEqual("*ثابت ط٨", self.type_of('خلي س = سي"abc"', "س").key())

    def test_a_byte_string_is_a_const_byte_slice(self) -> None:
        self.assertEqual("[]ثابت ط٨", self.type_of('خلي س = ب"abc"', "س").key())

    def test_a_byte_literal_is_u8_and_a_char_is_char(self) -> None:
        self.assertEqual(types.U8, self.type_of("خلي س = ب'a'", "س"))
        self.assertEqual(types.CHAR, self.type_of("خلي س = 'ح'", "س"))


# --------------------------------------------------------------------------- #
# 6. Operators                                                                 #
# --------------------------------------------------------------------------- #


class TestOperators(CheckerCase):
    def test_arithmetic_keeps_the_operand_type(self) -> None:
        self.assertEqual(types.S32, self.type_of("حط أ: ص٣٢ = ٣\nخلي ب = أ * ٢", "ب"))

    def test_a_comparison_is_manteqi(self) -> None:
        self.assertEqual(types.BOOL, self.type_of("خلي س = ٣ < ٤", "س"))
        self.assertEqual(types.BOOL, self.type_of('خلي س = "أ" == "ب"', "س"))

    def test_logical_operators_need_manteqi(self) -> None:
        self.assertEqual(types.BOOL, self.type_of("خلي س = صح و غلط", "س"))
        self.assertCode(wrap("خلي س = ٣ و صح"), "type-mismatch")

    def test_mesh_needs_manteqi(self) -> None:
        self.assertEqual(types.BOOL, self.type_of("خلي س = مش صح", "س"))
        self.assertCode(wrap("خلي س = مش ٣"), "type-mismatch")

    def test_a_shift_keeps_the_left_type(self) -> None:
        self.assertEqual(types.U8, self.type_of("حط أ: ط٨ = ١\nخلي ب = أ << ٢", "ب"))

    def test_negating_an_unsigned_value_is_an_error(self) -> None:
        self.assertCode(wrap("حط أ: ط٨ = ١\nخلي ب = -أ"), "type-mismatch")

    def test_wrapping_and_saturating_operators_need_integers(self) -> None:
        self.assertEqual(types.U8, self.type_of("حط أ: ط٨ = ٢٥٥\nخلي ب = أ +% ١", "ب"))
        self.assertEqual(types.U8, self.type_of("حط أ: ط٨ = ٢٥٥\nخلي ب = أ +| ١", "ب"))
        self.assertCode(wrap("خلي س = ١٫٥ *% ٢٫٠"), "type-mismatch")

    def test_arithmetic_allocates_a_trap_site(self) -> None:
        result = self.assertClean(wrap("حط أ: ص٣٢ = ٣\nخلي ب = أ + ١\nخلي ج = أ / ٢"))
        kinds = {site.kind for site in result.traps.sites}
        self.assertIn(program.TrapKind.OVERFLOW, kinds)
        self.assertIn(program.TrapKind.DIVIDE_BY_ZERO, kinds)
        for site in result.traps.sites:
            self.assertGreaterEqual(site.message_string_id, 0)

    def test_bedoon_fahs_drops_the_overflow_trap(self) -> None:
        source = "@بدون_فحص دالة ابدأ() {\nحط أ: ص٣٢ = ٣\nخلي ب = أ + ١\n}\n"
        result = self.assertClean(source)
        self.assertNotIn(
            program.TrapKind.OVERFLOW, {s.kind for s in result.traps.sites}
        )

    def test_a_cast_between_integers_is_legal(self) -> None:
        self.assertEqual(types.U8, self.type_of("خلي س = ٣٠٠ زي ط٨", "س"))

    def test_a_cast_from_float_to_int_traps(self) -> None:
        result = self.assertClean(wrap("خلي س = ١٫٧ زي ص٣٢"))
        self.assertIn(
            program.TrapKind.FLOAT_TO_INT, {s.kind for s in result.traps.sites}
        )

    def test_a_cast_from_int_to_char_traps(self) -> None:
        result = self.assertClean(wrap("حط ن: ط٣٢ = ٦٥\nخلي ح = ن زي حرف"))
        self.assertIn(
            program.TrapKind.INT_TO_CHAR, {s.kind for s in result.traps.sites}
        )

    def test_a_cast_from_bool_to_int_is_legal_the_other_way_is_not(self) -> None:
        self.assertEqual(types.S32, self.type_of("خلي س = صح زي ص٣٢", "س"))
        # its own code, and a note that names the real remedy (Part 4 §3): the
        # reader already wrote «زي منطقي», so «try «زي منطقي»» would be useless
        _prog, bag, _map = checked(wrap("خلي س = ١ زي منطقي"))
        found = [d for d in bag if d.is_error]
        self.assertEqual(["cast-not-allowed"], [d.code for d in found])
        self.assertIn("≠ ٠", " ".join(found[0].notes))

    def test_a_payload_less_union_casts_to_its_tag(self) -> None:
        extra = "نوع لون { يا أحمر يا أخضر }"
        self.assertEqual(
            types.U8, self.type_of("خلي س = لون.أخضر زي ط٨", "س", extra)
        )


# --------------------------------------------------------------------------- #
# 7. Places, references and على مسؤوليتي                                       #
# --------------------------------------------------------------------------- #


class TestPlacesAndUnsafe(CheckerCase):
    def test_assigning_to_a_khalli_binding_is_an_error(self) -> None:
        self.assertCode(wrap("خلي س = ١\nس = ٢"), "immutable-assignment")

    def test_assigning_to_a_hott_binding_is_fine(self) -> None:
        self.assertClean(wrap("حط س = ١\nس = ٢\nس += ٣"))

    def test_assigning_to_a_field_of_a_khalli_struct_is_an_error(self) -> None:
        extra = "نوع نقطة { س: ص٦٤، ص: ص٦٤ }"
        self.assertCode(
            wrap("خلي ن = نقطة { س: ١، ص: ٢ }\nن.س = ٣", extra), "immutable-assignment"
        )

    def test_assigning_to_a_call_is_not_a_place(self) -> None:
        extra = "دالة ف(): ص٦٤ = ٣"
        self.assertCode(wrap("ف() = ٤", extra), "not-a-place")

    def test_a_reference_to_an_immutable_binding_is_const(self) -> None:
        self.assertEqual("&ثابت ص٦٤", self.type_of("خلي س = ١\nخلي ر = &س", "ر").key())

    def test_a_reference_to_a_mutable_binding_is_writable(self) -> None:
        self.assertEqual("&ص٦٤", self.type_of("حط س = ١\nخلي ر = &س", "ر").key())

    def test_writing_through_a_reference_works(self) -> None:
        self.assertClean(wrap("حط س = ١\nخلي ر = &س\n*ر = ٢"))

    def test_writing_through_a_const_reference_is_an_error(self) -> None:
        self.assertCode(wrap("خلي س = ١\nخلي ر = &س\n*ر = ٢"), "immutable-assignment")

    CALL_F = "حط ن = ٠\nعلى مسؤوليتي { خلي س = ف(&ن زي *ص٦٤) }"

    def test_dereferencing_a_raw_pointer_needs_unsafe(self) -> None:
        extra = "دالة ف(م: *ص٦٤): ص٦٤ { رجّع *م }"
        self.assertCode(wrap(self.CALL_F, extra), "unsafe-required")

    def test_dereferencing_a_raw_pointer_inside_unsafe_is_fine(self) -> None:
        extra = "دالة ف(م: *ص٦٤): ص٦٤ { على مسؤوليتي { رجّع *م } }"
        self.assertClean(wrap(self.CALL_F, extra))

    def test_pointer_arithmetic_needs_unsafe(self) -> None:
        extra = "دالة ف(م: *ص٦٤): ص٦٤ { خلي ب = م + ١\nعلى مسؤوليتي { رجّع *ب } }"
        self.assertCode(wrap(self.CALL_F, extra), "unsafe-required")

    def test_a_pointer_difference_is_farq(self) -> None:
        body = """
        حط م: [٤]ط٨ = [١، ٢، ٣، ٤]
        على مسؤوليتي {
            خلي أ: *ط٨ = &م[٠]
            خلي ب = أ + ٣
            خلي ف = ب - أ
        }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.ISIZE, self.local(result, "ف").ty)

    def test_writing_through_a_const_pointer_is_an_error(self) -> None:
        body = """
        حط ن = ١
        على مسؤوليتي {
            خلي م: *ثابت ص٦٤ = &ن
            *م = ٢
        }
        """
        self.assertCode(wrap(body), "immutable-assignment")

    def test_writing_through_a_mutable_pointer_is_fine(self) -> None:
        body = """
        حط ن = ١
        على مسؤوليتي {
            خلي م: *ص٦٤ = &ن
            *م = ٢
        }
        """
        self.assertClean(wrap(body))

    def test_an_unsafe_function_may_be_called_only_inside_unsafe(self) -> None:
        extra = "على مسؤوليتي دالة خطرة(): ص٦٤ = ١"
        self.assertCode(wrap("خلي س = خطرة()", extra), "unsafe-required")
        self.assertClean(wrap("على مسؤوليتي { خلي س = خطرة() }", extra))


# --------------------------------------------------------------------------- #
# 8. Aggregates                                                                #
# --------------------------------------------------------------------------- #


class TestAggregates(CheckerCase):
    def test_an_array_literal_infers_its_type(self) -> None:
        self.assertEqual("[3]ص٦٤", self.type_of("خلي م = [١، ٢، ٣]", "م").key())

    def test_an_array_repeat_uses_a_constant_count(self) -> None:
        self.assertEqual("[8]ص٦٤", self.type_of("خلي م = [٠؛ ٨]", "م").key())

    def test_indexing_an_array_yields_the_element(self) -> None:
        self.assertEqual(
            types.S32, self.type_of("حط م: [٣]ص٣٢ = [١، ٢، ٣]\nخلي س = م[١]", "س")
        )

    def test_a_constant_index_out_of_range_is_a_compile_error(self) -> None:
        self.assertCode(
            wrap("حط م: [٣]ص٣٢ = [١، ٢، ٣]\nخلي س = م[٧]"), "index-out-of-bounds"
        )

    def test_a_constant_index_in_range_emits_no_trap(self) -> None:
        result = self.assertClean(wrap("حط م: [٣]ص٣٢ = [١، ٢، ٣]\nخلي س = م[١]"))
        self.assertNotIn(
            program.TrapKind.INDEX_OUT_OF_BOUNDS, {s.kind for s in result.traps.sites}
        )

    def test_a_variable_index_allocates_a_bounds_trap(self) -> None:
        body = "حط م: [٣]ص٣٢ = [١، ٢، ٣]\nحط ي = ١\nخلي س = م[ي]"
        result = self.assertClean(wrap(body))
        self.assertIn(
            program.TrapKind.INDEX_OUT_OF_BOUNDS, {s.kind for s in result.traps.sites}
        )

    def test_indexing_something_unindexable_is_an_error(self) -> None:
        self.assertCode(wrap("خلي س = صح\nخلي ن = س[٠]"), "not-indexable")

    def test_slicing_an_array_gives_a_slice(self) -> None:
        self.assertEqual(
            "[]ص٣٢", self.type_of("حط م: [٤]ص٣٢ = [١، ٢، ٣، ٤]\nخلي ش = م[١..٣]", "ش").key()
        )

    def test_an_inclusive_slice_is_accepted(self) -> None:
        self.assertClean(wrap("حط م: [٤]ص٣٢ = [١، ٢، ٣، ٤]\nخلي ش = م[١..=٢]"))

    def test_slicing_allocates_a_range_trap(self) -> None:
        result = self.assertClean(wrap("حط م: [٤]ص٣٢ = [١، ٢، ٣، ٤]\nخلي ش = م[١..٣]"))
        self.assertIn(
            program.TrapKind.SLICE_OUT_OF_RANGE, {s.kind for s in result.traps.sites}
        )

    def test_a_slice_has_tool_and_moasher(self) -> None:
        body = """
        حط م: [٤]ص٣٢ = [١، ٢، ٣، ٤]
        خلي ش = م[..]
        خلي ط = ش.طول
        خلي ن = م.طول
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.USIZE, self.local(result, "ط").ty)
        self.assertEqual(types.USIZE, self.local(result, "ن").ty)

    def test_a_struct_literal_uses_shorthand_and_defaults(self) -> None:
        extra = """
        نوع نقطة { س: ص٦٤، ص: ص٦٤ }
        نوع مستطيل { أصل: نقطة، عرض: ص٦٤ = ١، ارتفاع: ص٦٤ = ١ }
        """
        body = """
        خلي س = ٣
        خلي ص = ٤
        خلي ن = نقطة { س، ص }
        خلي م = مستطيل { أصل: ن }
        خلي ع = م.عرض
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S64, self.local(result, "ع").ty)
        fn = self.body_of(result)
        literals = [
            node
            for node in ast.walk(fn.body)
            if isinstance(node, ast.StructLit) and node.resolved is not None
        ]
        self.assertEqual(2, len(literals))
        plan = literals[1].resolved
        self.assertIsInstance(plan, check.StructLitPlan)
        self.assertEqual(3, len(plan.values))

    def test_a_missing_field_is_reported(self) -> None:
        extra = "نوع نقطة { س: ص٦٤، ص: ص٦٤ }"
        self.assertCode(wrap("خلي ن = نقطة { س: ١ }", extra), "missing-field")

    def test_an_unknown_field_in_a_literal_is_reported(self) -> None:
        extra = "نوع نقطة { س: ص٦٤، ص: ص٦٤ }"
        self.assertCode(
            wrap("خلي ن = نقطة { س: ١، ص: ٢، ع: ٣ }", extra), "unknown-field"
        )

    def test_reading_an_unknown_field_suggests_a_name(self) -> None:
        extra = "نوع نقطة { س: ص٦٤، صاد: ص٦٤ }"
        _prog, bag, _map = checked(
            wrap("خلي ن = نقطة { س: ١، صاد: ٢ }\nخلي ق = ن.صاذ", extra)
        )
        found = [d for d in bag if d.code == "unknown-field"]
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].notes, msg="expected a «قصدك …؟» note")

    def test_a_private_field_is_not_readable_across_modules(self) -> None:
        helper = "عام نوع صندوق { جوه: ص٦٤ }\nعام دالة جديد(): صندوق = صندوق { جوه: ١ }\n"
        source = "هات علبة\n" + wrap("خلي ص = علبة.جديد()\nخلي ج = ص.جوه")
        self.assertCode(source, "private-item", others={"علبة": helper})

    def test_a_public_field_is_readable_across_modules(self) -> None:
        helper = "عام نوع صندوق { عام جوه: ص٦٤ }\nعام دالة جديد(): صندوق = صندوق { جوه: ١ }\n"
        source = "هات علبة\n" + wrap("خلي ص = علبة.جديد()\nخلي ج = ص.جوه")
        self.assertClean(source, others={"علبة": helper})


# --------------------------------------------------------------------------- #
# 9. Functions, methods and generics                                           #
# --------------------------------------------------------------------------- #


class TestFunctions(CheckerCase):
    def test_a_call_checks_arity(self) -> None:
        extra = "دالة اجمع(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ + ب"
        self.assertCode(wrap("خلي س = اجمع(١)", extra), "wrong-arg-count")
        self.assertCode(wrap("خلي س = اجمع(١، ٢، ٣)", extra), "wrong-arg-count")

    def test_a_call_checks_argument_types(self) -> None:
        extra = "دالة ف(س: نص): نص = س"
        self.assertCode(wrap("خلي س = ف(٣)", extra), "type-mismatch")

    def test_calling_a_non_function_is_reported(self) -> None:
        self.assertCode(wrap("خلي س = ٣\nخلي ن = س(١)"), "not-callable")

    def test_an_unknown_name_suggests_a_close_one(self) -> None:
        extra = "دالة مربع(س: ص٦٤): ص٦٤ = س * س"
        _prog, bag, _map = checked(wrap("خلي س = مربغ(٣)", extra))
        found = [d for d in bag if d.code == "unknown-identifier"]
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].notes, msg="expected a «قصدك …؟» note")

    def test_only_reachable_functions_are_emitted(self) -> None:
        extra = "دالة مستعملة(): ص٦٤ = ١\nدالة مهجورة(): ص٦٤ = ٢"
        result = self.assertClean(wrap("خلي س = مستعملة()", extra))
        symbols = {fn.symbol for fn in result.functions}
        self.assertIn("مستعملة", symbols)
        self.assertNotIn("مهجورة", symbols)

    def test_recursion_terminates(self) -> None:
        extra = "دالة عد(ن: ص٦٤): ص٦٤ { لو ن < ٢ { رجّع ن }\nرجّع عد(ن - ١) }"
        result = self.assertClean(wrap("خلي س = عد(٥)", extra))
        self.assertEqual(1, len([f for f in result.functions if f.name == "عد"]))

    def test_an_expression_body_is_checked_against_the_return_type(self) -> None:
        self.assertCode("دالة ف(): ص٦٤ = \"نص\"\n" + wrap("خلي س = ف()"), "type-mismatch")

    def test_a_missing_return_value_is_reported(self) -> None:
        self.assertCode("دالة ف(): ص٦٤ { رجّع }\n" + wrap("خلي س = ف()"), "type-mismatch")

    def test_a_mut_parameter_is_writable(self) -> None:
        extra = "دالة ف(حط ن: ص٣٢): ص٣٢ { ن += ١\nرجّع ن }"
        self.assertClean(wrap("خلي س = ف(١)", extra))

    def test_a_plain_parameter_is_immutable(self) -> None:
        extra = "دالة ف(ن: ص٣٢): ص٣٢ { ن += ١\nرجّع ن }"
        self.assertCode(wrap("خلي س = ف(١)", extra), "immutable-assignment")

    def test_a_value_receiver_method_is_called_on_a_value(self) -> None:
        extra = """
        نوع نقطة { س: ص٦٤، ص: ص٦٤ }
        طبّق على نقطة {
            دالة مجموع(ده): ص٦٤ = ده.س + ده.ص
        }
        """
        result = self.assertClean(
            wrap("خلي ن = نقطة { س: ١، ص: ٢ }\nخلي م = ن.مجموع()", extra)
        )
        self.assertEqual(types.S64, self.local(result, "م").ty)
        self.assertIsNotNone(result.function("نقطة.مجموع"))

    def test_a_ref_receiver_takes_the_address_at_the_call_site(self) -> None:
        extra = """
        نوع عداد { ن: ص٦٤ }
        طبّق على عداد {
            دالة زوّد(&ده) { ده.ن += ١ }
        }
        """
        result = self.assertClean(
            wrap("حط ع = عداد { ن: ٠ }\nع.زوّد()", extra)
        )
        fn = self.body_of(result)
        calls = [n for n in ast.walk(fn.body) if isinstance(n, ast.Call)]
        self.assertEqual(1, len(calls))
        self.assertIsInstance(calls[0].resolved, check.CallRef)
        self.assertEqual("addr", calls[0].resolved.receiver)

    def test_a_ref_receiver_on_an_immutable_binding_is_an_error(self) -> None:
        extra = """
        نوع عداد { ن: ص٦٤ }
        طبّق على عداد {
            دالة زوّد(&ده) { ده.ن += ١ }
        }
        """
        self.assertCode(wrap("خلي ع = عداد { ن: ٠ }\nع.زوّد()", extra), "immutable-borrow")

    def test_an_unknown_method_is_reported(self) -> None:
        extra = "نوع نقطة { س: ص٦٤ }"
        self.assertCode(
            wrap("خلي ن = نقطة { س: ١ }\nخلي م = ن.مش_موجودة()", extra), "unknown-method"
        )

    def test_a_generic_function_is_monomorphized_once_per_argument(self) -> None:
        extra = "دالة أكبر[ت](أ: ت، ب: ت): ت { لو أ > ب { رجّع أ }\nرجّع ب }"
        body = """
        خلي أ = أكبر(٣، ٩)
        خلي ب = أكبر("عين"، "مصر")
        خلي ج = أكبر[ص٦٤](٤٠، ٥)
        """
        result = self.assertClean(wrap(body, extra))
        symbols = {fn.symbol for fn in result.functions}
        # symbols are the folded keys (Part 2 §2.1): «أكبر» folds to «اكبر»
        stem = types.normalize_identifier("أكبر")
        self.assertEqual(f"{stem}$ص٦٤", types.mangle("", stem, (types.S64,)))
        self.assertIn(f"{stem}$ص٦٤", symbols)
        self.assertIn(f"{stem}$نص", symbols)
        self.assertEqual(types.S64, self.local(result, "أ").ty)
        self.assertEqual(types.STR, self.local(result, "ب").ty)
        self.assertEqual(2, len([s for s in symbols if s.startswith(stem + "$")]))

    def test_a_generic_body_is_a_private_copy_per_instantiation(self) -> None:
        extra = "دالة هوية[ت](س: ت): ت = س"
        result = self.assertClean(
            wrap("خلي أ = هوية(٣)\nخلي ب = هوية(\"س\")", extra)
        )
        first = result.function("هوية$ص٦٤")
        second = result.function("هوية$نص")
        self.assertIsNot(first.body, second.body)
        self.assertEqual(types.S64, first.body.ty)
        self.assertEqual(types.STR, second.body.ty)

    def test_a_bad_instantiation_is_blamed_on_the_call_site(self) -> None:
        extra = """
        نوع نقطة { س: ص٦٤ }
        دالة أكبر[ت](أ: ت، ب: ت): ت { لو أ > ب { رجّع أ }\nرجّع ب }
        """
        body = "خلي ن = نقطة { س: ١ }\nخلي م = أكبر(ن، ن)"
        _prog, bag, source_map = checked(wrap(body, extra))
        found = [d for d in bag if d.code == "no-operator-for-type-argument"]
        self.assertEqual(1, len(found))
        path, line, _column = source_map.location(found[0].span)
        self.assertEqual("رئيسي.عين", path)
        self.assertIn("أكبر(ن، ن)", source_map.file_of(found[0].span).line_text(line))

    def test_a_generic_method_on_a_generic_type(self) -> None:
        extra = """
        نوع صندوق[ت] { عام قيمة: ت }
        طبّق[ت] على صندوق[ت] {
            عام دالة جديد(ق: ت): ده = ده { قيمة: ق }
            عام دالة جوه(ده): ت = ده.قيمة
        }
        """
        body = """
        خلي أ = صندوق[ص٦٤].جديد(٧)
        خلي ب = أ.جوه()
        خلي ج = صندوق[نص].جديد("س")
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S64, self.local(result, "ب").ty)
        symbols = {fn.symbol for fn in result.functions}
        self.assertIn("صندوق.جديد$ص٦٤", symbols)
        self.assertIn("صندوق.جديد$نص", symbols)
        self.assertIn("صندوق.جوه$ص٦٤", symbols)

    def test_a_function_used_as_a_value_becomes_a_pointer(self) -> None:
        extra = "دالة مربع(س: ص٣٢): ص٣٢ = س * س"
        body = """
        حط ف: دالة(ص٣٢): ص٣٢ = مربع
        خلي ن = ف(٥)
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S32, self.local(result, "ن").ty)

    def test_generics_nest_without_ambiguity(self) -> None:
        extra = """
        نوع صندوق[ت] { عام قيمة: ت }
        طبّق[ت] على صندوق[ت] {
            عام دالة جديد(ق: ت): ده = ده { قيمة: ق }
            عام دالة جوه(ده): ت = ده.قيمة
        }
        """
        body = """
        خلي ج = صندوق[صندوق[ص٦٤]].جديد(صندوق[ص٦٤].جديد(٧))
        خلي د = ج.جوه().جوه()
        """
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S64, self.local(result, "د").ty)
        symbols = {fn.symbol for fn in result.functions}
        # bracket-delimited keys keep the nesting unambiguous (ARCHITECTURE §5)
        self.assertIn("صندوق.جديد$صندوق[ص٦٤]", symbols)
        self.assertIn("صندوق.جديد$ص٦٤", symbols)
        self.assertEqual(
            {"صندوق[ص٦٤]", "صندوق[صندوق[ص٦٤]]"}, {t.key() for t in result.types}
        )

    def test_a_variant_constructor_call_is_typed(self) -> None:
        extra = "نوع شكل { يا دايرة(نق: ص٦٤) يا نقطة }"
        result = self.assertClean(wrap("خلي ش = شكل.دايرة(٣)", extra))
        self.assertEqual("شكل", self.local(result, "ش").ty.key())

    def test_a_wrong_variant_name_is_reported(self) -> None:
        extra = "نوع شكل { يا دايرة(نق: ص٦٤) يا نقطة }"
        self.assertCode(wrap("خلي ش = شكل.مربع", extra), "unknown-variant")


# --------------------------------------------------------------------------- #
# 10. Statements and control flow                                              #
# --------------------------------------------------------------------------- #


class TestControlFlow(CheckerCase):
    def test_a_block_is_an_expression(self) -> None:
        self.assertEqual(types.S64, self.type_of("خلي س = { خلي أ = ٣\nأ + ١ }", "س"))

    def test_law_is_an_expression_and_joins_its_branches(self) -> None:
        self.assertEqual(
            types.S64, self.type_of("خلي س = لو صح { ١ } والا { ٢ }", "س")
        )

    def test_law_branches_must_agree(self) -> None:
        self.assertCode(wrap('خلي س = لو صح { ١ } والا { "نص" }'), "type-mismatch")

    def test_a_diverging_branch_takes_the_other_type(self) -> None:
        extra = "دالة ف(ن: ص٦٤): ص٦٤ { خلي س = لو ن > ٠ { ١ } والا { رجّع ٠ }\nرجّع س }"
        self.assertClean(wrap("خلي س = ف(١)", extra))

    def test_a_condition_must_be_manteqi(self) -> None:
        self.assertCode(wrap("لو ٣ { }"), "type-mismatch")

    def test_shadowing_in_the_same_scope_is_an_error(self) -> None:
        self.assertCode(wrap("خلي س = ١\nخلي س = ٢"), "shadowed-in-same-scope")

    def test_shadowing_in_an_inner_scope_is_allowed(self) -> None:
        self.assertClean(wrap("خلي س = ١\n{ خلي س = ٢\nاطبع(\"{س}\") }"))

    def test_definite_assignment_needs_every_path(self) -> None:
        good = """
        حط درجة: ص٣٢
        لو صح { درجة = ١٠ } والا { درجة = ٢٠ }
        اطبع("{درجة}")
        """
        self.assertClean(wrap(good))
        bad = """
        حط درجة: ص٣٢
        لو صح { درجة = ١٠ }
        اطبع("{درجة}")
        """
        self.assertCode(wrap(bad), "definite-assignment")

    def test_reading_an_unassigned_variable_is_an_error(self) -> None:
        self.assertCode(wrap("حط س: ص٣٢\nخلي ن = س + ١"), "definite-assignment")

    def test_while_and_until_check_their_condition(self) -> None:
        self.assertClean(wrap("حط ي = ٠\nطول ما ي < ٣ { ي += ١ }"))
        self.assertClean(wrap("حط ي = ٠\nلحد ما ي == ٣ { ي += ١ }"))
        self.assertCode(wrap("طول ما ٣ { }"), "type-mismatch")

    def test_leff_breaks_with_a_value(self) -> None:
        self.assertEqual(types.S64, self.type_of("خلي س = لف { اخرج ٤٢ }", "س"))

    def test_a_break_literal_settles_before_it_leaves_the_loop(self) -> None:
        """Regression: nothing outside a ``لف`` can reach an ``اخرج ٧`` written
        inside it, so the literal used to travel untyped all the way into the
        code generator, against the ARCHITECTURE §3.3 invariant."""
        source = "خلي س = لف { شوف ١ { ١ يبقى اخرج ٧" + chr(10) + "_ يبقى كمّل } }"
        result = self.assertClean(wrap(source))
        self.assertEqual(types.S64, self.local(result, "س").ty)
        for node in ast.walk(self.body_of(result).body):
            if isinstance(node, ast.IntLit):
                self.assertIsNotNone(node.ty, ast.dump(node))
                assert node.ty is not None
                self.assertFalse(types.is_untyped(node.ty), node.ty.key())


    def test_break_outside_a_loop_is_an_error(self) -> None:
        self.assertCode(wrap("اخرج"), "not-in-loop")
        self.assertCode(wrap("كمّل"), "not-in-loop")

    def test_an_unknown_loop_label_is_reported(self) -> None:
        # the parser only treats an IDENT after «اخرج» as a label when it is in
        # scope, so an unknown one arrives as the break *value*
        found = codes(wrap("خارجية: طول ما صح { اخرج تانية }"))
        self.assertTrue(
            "unknown-label" in found or "unknown-identifier" in found, found
        )

    def test_a_known_label_breaks_the_outer_loop(self) -> None:
        body = """
        خارجية: طول ما صح {
            طول ما صح { اخرج خارجية }
        }
        """
        self.assertClean(wrap(body))

    def test_lekol_over_a_range_binds_the_unified_bound_type(self) -> None:
        body = """
        حط مجموع = ٠
        لكل ي في ٠..٣ { مجموع += ي }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.S64, self.local(result, "ي").ty)

    def test_lekol_over_a_range_of_usize_bounds(self) -> None:
        body = """
        حط م: [٣]ص٣٢ = [١، ٢، ٣]
        حط مجموع = ٠
        لكل ي في ٠..م.طول { مجموع += ١ }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.USIZE, self.local(result, "ي").ty)

    def test_lekol_over_an_array_binds_the_element(self) -> None:
        body = """
        حط م: [٣]ص٣٢ = [١، ٢، ٣]
        حط مجموع: ص٣٢ = ٠
        لكل ر، ي في م { مجموع += ر }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.S32, self.local(result, "ر").ty)
        self.assertEqual(types.USIZE, self.local(result, "ي").ty)
        loops = [
            node
            for node in ast.walk(self.body_of(result).body)
            if isinstance(node, ast.ForEach)
        ]
        self.assertEqual(1, len(loops))
        plan = loops[0].body.resolved
        self.assertIsInstance(plan, check.ForEachPlan)
        self.assertEqual("array", plan.kind)
        self.assertIsNotNone(plan.cursor)

    def test_lekol_by_reference_binds_a_reference(self) -> None:
        body = """
        حط م: [٣]ص٣٢ = [١، ٢، ٣]
        لكل &خانة في م { *خانة *= ٢ }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual("&ص٣٢", self.local(result, "خانة").ty.key())

    def test_lekol_over_a_slice_binds_the_element(self) -> None:
        body = """
        حط م: [٣]ص٣٢ = [١، ٢، ٣]
        خلي ش = م[..]
        حط مجموع: ص٣٢ = ٠
        لكل ر في ش { مجموع += ر }
        """
        result = self.assertClean(wrap(body))
        self.assertEqual(types.S32, self.local(result, "ر").ty)

    def test_lekol_over_something_unloopable_is_reported(self) -> None:
        self.assertCode(wrap("لكل س في صح { }"), "no-iterator")

    def test_the_pair_form_needs_a_map(self) -> None:
        self.assertCode(
            wrap("حط م: [٣]ص٣٢ = [١، ٢، ٣]\nلكل (أ، ب) في م { }"),
            "pair-binding-needs-map",
        )


# --------------------------------------------------------------------------- #
# 11. Interpolation and the compiler-known writers                             #
# --------------------------------------------------------------------------- #


class TestPrinting(CheckerCase):
    def test_etba3_lowers_a_literal_to_one_piece_plus_a_newline(self) -> None:
        result = self.assertClean(wrap('اطبع("أهلا")'))
        calls = [
            node
            for node in ast.walk(self.body_of(result).body)
            if isinstance(node, ast.Call)
        ]
        self.assertEqual(1, len(calls))
        plan = calls[0].resolved
        self.assertIsInstance(plan, check.PrintCall)
        self.assertEqual(2, len(plan.ops))
        self.assertIsInstance(plan.ops[0], program.WritePiece)
        self.assertIsInstance(plan.ops[1], program.WritePiece)

    def test_ekteb_does_not_append_a_newline(self) -> None:
        result = self.assertClean(wrap('اكتب("أهلا")'))
        calls = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Call)
        ]
        self.assertEqual(1, len(calls[0].resolved.ops))

    def test_an_interpolated_string_is_lowered_to_format_ops(self) -> None:
        result = self.assertClean(wrap('خلي ن = ٥\nاطبع("قيمة {ن} خلاص")'))
        strings = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.InterpolatedString)
        ]
        self.assertEqual(1, len(strings))
        ops = strings[0].lowered
        self.assertEqual(3, len(ops), msg=[type(o).__name__ for o in ops])
        self.assertIsInstance(ops[0], program.WritePiece)
        self.assertIsInstance(ops[1], program.WriteValue)
        self.assertEqual(types.S64, ops[1].ty)
        self.assertEqual(10, ops[1].radix)

    def test_the_hex_specification_is_radix_sixteen(self) -> None:
        result = self.assertClean(wrap('خلي ن = ٢٥٥\nاطبع("{ن:x}")'))
        strings = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.InterpolatedString)
        ]
        self.assertEqual(16, strings[0].lowered[0].radix)

    def test_an_unprintable_type_in_a_hole_is_reported(self) -> None:
        extra = "نوع نقطة { س: ص٦٤ }"
        self.assertCode(
            wrap('خلي ن = نقطة { س: ١ }\nاطبع("{ن}")', extra), "type-mismatch"
        )

    def test_a_float_is_not_printable_in_ain_zero(self) -> None:
        self.assertCode(wrap('خلي ن = ١٫٥\nاطبع("{ن}")'), "type-mismatch")

    def test_an_interpolated_string_outside_a_writer_is_rejected(self) -> None:
        self.assertCode(wrap('خلي ن = ٥\nخلي ر = "قيمة {ن}"'), "istring-not-allowed")

    def test_etba3_takes_exactly_one_argument(self) -> None:
        self.assertCode(wrap('اطبع("أ"، "ب")'), "wrong-arg-count")

    def test_etba3_accepts_any_nass_expression(self) -> None:
        self.assertClean(wrap('خلي ر = "أهلا"\nاطبع(ر)'))
        self.assertCode(wrap("اطبع(٣)"), "type-mismatch")


# --------------------------------------------------------------------------- #
# 12. Extern blocks and attributes                                             #
# --------------------------------------------------------------------------- #


class TestExtern(CheckerCase):
    EXTERN = """
    عام بره "kernel32" {
        @اسم("ExitProcess") @مش_بترجع دالة اطلع(كود: ط٣٢)
        @اسم("GetLastError") @آمن دالة آخر_خطأ(): ط٣٢
    }
    """

    def test_an_extern_call_needs_unsafe(self) -> None:
        self.assertCode(wrap("اطلع(٠)", self.EXTERN), "unsafe-required")

    def test_a_safe_extern_needs_no_unsafe(self) -> None:
        result = self.assertClean(wrap("خلي ك = آخر_خطأ()", self.EXTERN))
        self.assertEqual(types.U32, self.local(result, "ك").ty)

    def test_an_extern_is_listed_with_its_dll_and_link_name(self) -> None:
        result = self.assertClean(wrap("خلي ك = آخر_خطأ()", self.EXTERN))
        found = [e for e in result.externs if e.link_name == "GetLastError"]
        self.assertEqual(1, len(found))
        self.assertEqual("kernel32", found[0].dll)
        self.assertTrue(found[0].is_safe)
        self.assertIn("kernel32.dll", result.imports())
        self.assertIn("GetLastError", result.imports()["kernel32.dll"])

    def test_a_noreturn_extern_call_diverges(self) -> None:
        source = wrap("على مسؤوليتي { اطلع(٠) }", self.EXTERN)
        self.assertClean(source)

    def test_an_ffi_unsafe_parameter_is_rejected(self) -> None:
        extern = 'بره "kernel32" { @آمن دالة سيئة(س: نص) }'
        self.assertCode(wrap("سيئة(\"أ\")", extern), "ffi-unsafe-type")

    def test_a_stage1_attribute_is_reported(self) -> None:
        self.assertCode("@اشتق(متساوي)\nنوع نقطة { س: ص٦٤ }\n" + wrap(""), "stage1-feature")

    def test_modmag_is_only_allowed_in_the_library(self) -> None:
        source = "@مدمج دالة جذر(س: ع٦٤): ع٦٤\n" + wrap("")
        self.assertCode(source, "builtin-body-not-allowed")

    def test_the_library_may_declare_modmag_bodies(self) -> None:
        result = self.assertClean(
            "هات رياضيات\n" + wrap("خلي ج = رياضيات.جذر(٤٫٠)"), prelude=True
        )
        found = result.function("رياضيات.جذر")
        self.assertIsNotNone(found)
        self.assertTrue(found.is_builtin)
        self.assertIsNone(found.body)

    def test_the_layout_attributes_reach_the_type(self) -> None:
        extra = "@تخطيط(سي) @محاذاة(١٦)\nنوع راس { أ: ط٨ }"
        result = self.assertClean(wrap('اطبع("{@حجم(راس)}")', extra))
        header = next(t for t in result.types if t.name == "راس")
        self.assertEqual("سي", header.attrs.layout)
        self.assertEqual(16, header.attrs.align)
        self.assertEqual(16, header.size)

    def test_tamtheel_forces_the_tag_width(self) -> None:
        extra = "@تمثيل(ط٣٢)\nنوع لون { يا أحمر يا أخضر }"
        result = self.assertClean(wrap("خلي ل = لون.أحمر", extra))
        union = next(t for t in result.types if t.name == "لون")
        self.assertEqual(types.U32, union.tag_type)


# --------------------------------------------------------------------------- #
# 13. Intrinsics                                                               #
# --------------------------------------------------------------------------- #


class TestIntrinsics(CheckerCase):
    def test_bit_intrinsics_keep_the_operand_type(self) -> None:
        body = """
        حط ن: ط٣٢ = ٨
        خلي أ = @عدّ_أصفار_البداية(ن)
        خلي ب = @عدّ_الواحدات(ن)
        خلي ج = @اقلب_بايتات(ن)
        """
        result = self.assertClean(wrap(body))
        for name in ("أ", "ب", "ج"):
            self.assertEqual(types.U32, self.local(result, name).ty)

    def test_overflow_intrinsics_return_fayd(self) -> None:
        body = """
        حط ن: ص٣٢ = ٢
        خلي ف = @جمع_بفيض(ن، ٣)
        خلي ق = ف.قيمة
        خلي ز = ف.فاض
        """
        result = self.assertClean(wrap(body), prelude=True)
        self.assertEqual("نواة.فيض[ص٣٢]", self.local(result, "ف").ty.key())
        self.assertEqual(types.S32, self.local(result, "ق").ty)
        self.assertEqual(types.BOOL, self.local(result, "ز").ty)

    def test_hash_accepts_the_key_types_of_qamoos(self) -> None:
        self.assertEqual(types.U64, self.type_of('خلي ه = @هاش("س")', "ه"))
        self.assertEqual(types.U64, self.type_of("خلي ه = @هاش(٣)", "ه"))

    def test_hash_of_a_struct_is_rejected(self) -> None:
        extra = "نوع نقطة { س: ص٦٤ }"
        self.assertCode(
            wrap("خلي ن = نقطة { س: ١ }\nخلي ه = @هاش(ن)", extra),
            "no-operator-for-type-argument",
        )

    def test_fassar_needs_unsafe_and_equal_sizes(self) -> None:
        self.assertCode(wrap("خلي س = @فسّر(ط٦٤، ٣ زي ص٦٤)"), "unsafe-required")
        self.assertClean(wrap("على مسؤوليتي { خلي س = @فسّر(ط٦٤، ٣ زي ص٦٤) }"))
        self.assertCode(
            wrap("على مسؤوليتي { خلي س = @فسّر(ط٨، ٣ زي ص٦٤) }"), "cast-not-allowed"
        )

    def test_dayya2_traps_and_returns_the_target_type(self) -> None:
        result = self.assertClean(wrap("حط ن: ص٦٤ = ٣\nخلي س = @ضيّق(ص٨، ن)"))
        self.assertEqual(types.S8, self.local(result, "س").ty)
        self.assertIn(program.TrapKind.NARROW, {s.kind for s in result.traps.sites})

    def test_fakh_diverges(self) -> None:
        extra = "دالة ف(): ص٦٤ { @فخ() }"
        result = self.assertClean(wrap("خلي س = ف()", extra))
        self.assertIn(
            program.TrapKind.UNREACHABLE, {s.kind for s in result.traps.sites}
        )

    def test_mesh_moheyya_needs_a_type_from_context(self) -> None:
        self.assertClean(wrap("حط م: [٤]ط٨ = @مش_مهيأ"))
        self.assertCode(wrap("خلي س = @مش_مهيأ"), "cannot-infer")

    def test_mesh_moheyya_of_a_tagged_type_needs_unsafe(self) -> None:
        self.assertCode(wrap("حط ب: منطقي = @مش_مهيأ"), "unsafe-required")


# --------------------------------------------------------------------------- #
# 14. Optionals (Part 4 §4, Part 6 §2.5)                                       #
# --------------------------------------------------------------------------- #


class TestOptionals(CheckerCase):
    OPT = "دالة دوّر(ن: ص٦٤): مقاس؟ {\n لو ن > ٠ { رجّع ٠ }\n رجّع مفيش\n}"

    def test_mafish_takes_the_expected_optional_type(self) -> None:
        ty = self.type_of("خلي س: ص٦٤؟ = مفيش", "س")
        self.assertIsInstance(ty, types.OptionalType)
        self.assertEqual(types.S64, ty.inner)

    def test_mafish_without_a_context_cannot_be_inferred(self) -> None:
        self.assertCode(wrap("خلي س = مفيش"), "cannot-infer")

    def test_mafish_against_a_non_optional_is_a_type_error(self) -> None:
        self.assertCode(wrap("خلي س: ص٦٤ = مفيش"), "type-mismatch")

    def test_fih_builds_an_optional(self) -> None:
        ty = self.type_of("خلي س = فيه(٥)", "س")
        self.assertEqual(types.OptionalType(types.S64), ty)

    def test_a_value_lifts_into_an_optional_at_a_return(self) -> None:
        self.assertClean(wrap("خلي س = دوّر(١)", self.OPT))

    def test_an_untyped_literal_adopts_the_payload_type_first(self) -> None:
        """``رجّع ٠`` in a ``مقاس؟`` function is a ``مقاس``, not a ``ص٦٤`` (Part 4 §3)."""
        result = self.assertClean(wrap("خلي س = دوّر(١)", self.OPT))
        found = result.function("دور")
        self.assertIsNotNone(found)
        returns = [
            node
            for node in ast.walk(found.body)
            if isinstance(node, ast.Return) and isinstance(node.value, ast.IntLit)
        ]
        self.assertTrue(returns)
        self.assertEqual(types.USIZE, returns[0].value.ty)

    def test_law_fih_binds_the_payload(self) -> None:
        result = self.assertClean(
            wrap("لو فيه م = دوّر(١) { خلي ك = م + ١ }", self.OPT)
        )
        self.assertEqual(types.USIZE, self.local(result, "م").ty)

    def test_law_fih_shorthand_rebinds_the_same_name(self) -> None:
        result = self.assertClean(
            wrap("خلي م = دوّر(١)\nلو فيه م { خلي ك = م + ١ }", self.OPT)
        )
        slots = [s for s in self.body_of(result).locals if s.name == "م"]
        self.assertEqual(2, len(slots), msg=[s.name for s in slots])
        self.assertEqual(types.USIZE, slots[1].ty)

    def test_the_binding_does_not_escape_the_branch(self) -> None:
        self.assertCode(
            wrap("لو فيه م = دوّر(١) { }\nخلي ك = م", self.OPT), "unknown-identifier"
        )

    def test_tul_ma_fih_loops_while_the_optional_has_a_value(self) -> None:
        extra = "نوع عداد { حالي: ص٦٤ }\n" + (
            "طبّق على عداد { دالة بعده(&ده): ص٦٤؟ {\n"
            " لو ده.حالي ≥ ٣ { رجّع مفيش }\n ده.حالي += ١\n رجّع ده.حالي\n} }"
        )
        result = self.assertClean(
            wrap("حط ع = عداد { حالي: ٠ }\nطول ما فيه ق = ع.بعده() { خلي ك = ق }", extra)
        )
        self.assertEqual(types.S64, self.local(result, "ق").ty)

    def test_law_fih_needs_an_optional_or_a_result(self) -> None:
        self.assertCode(wrap("خلي ن = ٥\nلو فيه م = ن { }"), "type-mismatch")

    def test_walla_with_a_value(self) -> None:
        result = self.assertClean(wrap("خلي ك = دوّر(١) والا ٩٩", self.OPT))
        self.assertEqual(types.USIZE, self.local(result, "ك").ty)

    def test_walla_with_a_block(self) -> None:
        self.assertClean(wrap("خلي ك = دوّر(١) والا { ٠ }", self.OPT))

    def test_walla_with_a_diverging_statement(self) -> None:
        self.assertClean(
            wrap("خلي ك = دوّر(١) والا رجّع\nخلي ت = ك + ١", self.OPT)
        )

    def test_walla_records_its_kind(self) -> None:
        result = self.assertClean(wrap("خلي ك = دوّر(١) والا ٩٩", self.OPT))
        found = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.OrElse)
        ]
        self.assertEqual(1, len(found))
        self.assertIsInstance(found[0].resolved, check.OrElsePlan)
        self.assertEqual("optional", found[0].resolved.kind)

    def test_walla_right_hand_side_must_produce_the_payload(self) -> None:
        self.assertCode(wrap('خلي ك = دوّر(١) والا "س"', self.OPT), "type-mismatch")

    def test_walla_on_a_plain_value_is_a_type_error(self) -> None:
        self.assertCode(wrap("خلي ن = ٥\nخلي ك = ن والا ٣"), "type-mismatch")

    def test_equality_against_mafish(self) -> None:
        self.assertClean(
            wrap("خلي م = دوّر(١)\nخلي ب = م == مفيش\nخلي ج = مفيش ≠ م", self.OPT)
        )

    def test_equality_against_mafish_needs_an_optional(self) -> None:
        self.assertCode(wrap("خلي ن = ٥\nخلي ب = ن == مفيش"), "type-mismatch")

    def test_a_nullable_pointer_is_the_zero_niche(self) -> None:
        body = "على مسؤوليتي {\n حط م: *ص٦٤؟ = مفيش\n خلي ب = م == مفيش\n}"
        self.assertClean(wrap(body))
        self.assertTrue(types.optional_is_niche(types.OptionalType(
            types.PointerType(False, types.S64)
        )))

    def test_a_reference_converts_into_a_nullable_pointer(self) -> None:
        body = "حط ن = ٥\nعلى مسؤوليتي { حط م: *ص٦٤؟ = &ن }"
        self.assertClean(wrap(body))

    def test_an_unused_optional_is_a_warning_not_an_error(self) -> None:
        result, bag, _map = checked(wrap("دوّر(١)\nخلي ن = ١", self.OPT))
        self.assertEqual(0, bag.error_count)
        self.assertIn("unused-optional", [d.code for d in bag])

    def test_akeed_on_an_optional_traps_with_unwrap_none(self) -> None:
        result = self.assertClean(wrap("خلي ك = أكيد(دوّر(١))", self.OPT))
        kinds = [s.kind for s in result.traps.sites]
        self.assertIn(program.TrapKind.UNWRAP_NONE, kinds)

    def test_akeed_needs_an_optional_or_a_result(self) -> None:
        self.assertCode(wrap("خلي س = أكيد(٣)"), "type-mismatch")

    def test_question_mark_on_an_optional_inside_an_optional_function(self) -> None:
        extra = self.OPT + "\nدالة ف(): مقاس؟ { خلي س = دوّر(١)؟\n رجّع فيه(س) }"
        self.assertClean(wrap("خلي ك = ف()", extra))

    def test_question_mark_on_an_optional_inside_a_result_function(self) -> None:
        extra = self.OPT + "\nدالة ف(): مقاس والا نص { خلي س = دوّر(١)؟\n رجّع تمام(س) }"
        self.assertCode(wrap("_ = ف()", extra), "propagate-optional-in-result")


# --------------------------------------------------------------------------- #
# 15. Results (Part 4 §4)                                                      #
# --------------------------------------------------------------------------- #


class TestResults(CheckerCase):
    ERR = "نوع مشكلة_حساب { يا قسمة_على_صفر يا فيضان }"
    DIV = (
        ERR
        + "\nدالة اقسم(أ: ص٦٤، ب: ص٦٤): ص٦٤ والا مشكلة_حساب {\n"
        " لو ب == ٠ { رجّع مشكلة(مشكلة_حساب.قسمة_على_صفر) }\n رجّع تمام(أ / ب)\n}"
    )

    def test_the_constructors_take_the_expected_result_type(self) -> None:
        result = self.assertClean(wrap("خلي ق = أكيد(اقسم(٦، ٣))", self.DIV))
        found = result.function("اقسم")
        calls = [
            n
            for n in ast.walk(found.body)
            if isinstance(n, ast.Call) and isinstance(n.resolved, check.ResultCtor)
        ]
        self.assertEqual(2, len(calls))
        self.assertEqual({True, False}, {c.resolved.is_ok for c in calls})

    def test_a_constructor_without_a_context_cannot_be_inferred(self) -> None:
        self.assertCode(wrap("خلي س = تمام(١)"), "cannot-infer")

    def test_a_value_lifts_into_a_result(self) -> None:
        extra = self.ERR + "\nدالة ف(): ص٦٤ والا مشكلة_حساب { رجّع ٥ }"
        self.assertClean(wrap("خلي ك = أكيد(ف())", extra))

    def test_an_error_lifts_into_a_result(self) -> None:
        extra = self.ERR + (
            "\nدالة ف(): ص٦٤ والا مشكلة_حساب { رجّع مشكلة_حساب.فيضان }"
        )
        self.assertClean(wrap("خلي ك = أكيد(ف())", extra))

    def test_a_result_returning_function_may_fall_off_the_end(self) -> None:
        extra = self.ERR + "\nدالة ف(): فاضي والا مشكلة_حساب {\n خلي ن = ١\n}"
        self.assertClean(wrap("_ = ف()", extra))

    def test_a_bare_ragga3_is_an_implicit_tamam(self) -> None:
        extra = self.ERR + "\nدالة ف(ن: ص٦٤): فاضي والا مشكلة_حساب { لو ن > ٠ { رجّع }\n}"
        self.assertClean(wrap("_ = ف(١)", extra))

    def test_propagation_needs_the_same_error_type(self) -> None:
        extra = self.DIV + (
            "\nنوع مشكلة_تانية { يا حاجة }\n"
            "دالة ف(): ص٦٤ والا مشكلة_تانية { خلي س = اقسم(١، ٢)؟\n رجّع تمام(س) }"
        )
        self.assertCode(wrap("_ = ف()", extra), "propagate-type-mismatch")

    def test_propagation_with_identical_error_types_is_clean(self) -> None:
        extra = self.DIV + (
            "\nدالة ف(): ص٦٤ والا مشكلة_حساب { خلي س = اقسم(١، ٢)؟\n رجّع تمام(س + ١) }"
        )
        self.assertClean(wrap("خلي ك = أكيد(ف())", extra))

    def test_propagation_outside_a_result_function_is_reported(self) -> None:
        self.assertCode(
            wrap("خلي س = اقسم(١، ٢)؟", self.DIV), "propagate-type-mismatch"
        )

    def test_walla_with_a_catch_binding(self) -> None:
        body = "خلي ر = اقسم(١، ٠) والا |غ| { ٠ }"
        result = self.assertClean(wrap(body, self.DIV))
        found = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.OrElse)
        ]
        self.assertEqual("result", found[0].resolved.kind)
        self.assertIsNotNone(found[0].resolved.catch)
        self.assertEqual("غ", found[0].resolved.catch.name)

    def test_the_catch_binding_has_the_error_type(self) -> None:
        body = "خلي ر = اقسم(١، ٠) والا |غ| { خلي ن = غ\n ٠ }"
        result = self.assertClean(wrap(body, self.DIV))
        self.assertEqual("مشكلة_حساب", self.local(result, "ن").ty.name)

    def test_a_catch_binding_on_an_optional_is_not_in_the_subset(self) -> None:
        extra = "دالة ف(): ص٦٤؟ { رجّع مفيش }"
        self.assertCode(wrap("خلي ك = ف() والا |غ| { ٠ }", extra), "not-in-subset")

    def test_an_unused_result_is_still_an_error(self) -> None:
        extra = "دالة ف(): ص٦٤ والا نص { @فخ() }"
        self.assertCode(wrap("ف()", extra), "unused-result")
        self.assertCode(wrap('ف()\nاطبع("خلاص")', extra), "unused-result")

    def test_discarding_a_result_is_allowed(self) -> None:
        extra = "دالة ف(): ص٦٤ والا نص { @فخ() }"
        self.assertClean(wrap("_ = ف()", extra))

    def test_akeed_on_a_result_traps_with_unwrap_error(self) -> None:
        result = self.assertClean(wrap("خلي ك = أكيد(اقسم(٦، ٣))", self.DIV))
        self.assertIn(
            program.TrapKind.UNWRAP_ERROR, [s.kind for s in result.traps.sites]
        )

    def test_law_fih_on_a_result_binds_the_success_value(self) -> None:
        result = self.assertClean(
            wrap("لو فيه ق = اقسم(٦، ٣) { خلي ك = ق + ١ }", self.DIV)
        )
        self.assertEqual(types.S64, self.local(result, "ق").ty)


# --------------------------------------------------------------------------- #
# 16. شوف: patterns and exhaustiveness (Part 4 §6, §11)                        #
# --------------------------------------------------------------------------- #


class TestMatch(CheckerCase):
    SHAPE = (
        "نوع نقطة { س: ص٦٤ ، ص: ص٦٤ }\n"
        "نوع شكل {\n يا دايرة(نق: ص٦٤)\n يا مستطيل(عرض: ص٦٤، ارتفاع: ص٦٤)\n"
        " يا عند(نقطة)\n يا فاضية\n}"
    )
    COLOR = "نوع لون { يا أحمر يا أخضر يا أزرق }"

    def test_integer_patterns_need_a_wildcard(self) -> None:
        self.assertCode(
            wrap("خلي ن = ٥\nخلي ك = شوف ن { ٠ يبقى ١\n ١ يبقى ٢ }"),
            "non-exhaustive-match",
        )

    def test_an_integer_match_with_a_wildcard_is_exhaustive(self) -> None:
        result = self.assertClean(
            wrap("خلي ن = ٥\nخلي ك = شوف ن { ٠ يبقى ١\n _ يبقى ٢ }")
        )
        self.assertEqual(types.S64, self.local(result, "ك").ty)

    def test_ranges_and_alternatives(self) -> None:
        body = (
            "خلي ن = ٥\n"
            "خلي ك = شوف ن { ٠ يبقى \"صفر\"\n ١ | ٢ | ٣ يبقى \"صغير\"\n"
            " ٤..=٩ يبقى \"رقم\"\n _ يبقى \"كبير\" }"
        )
        result = self.assertClean(wrap(body))
        self.assertEqual(types.STR, self.local(result, "ك").ty)

    def test_string_patterns(self) -> None:
        body = 'خلي س = "عين"\nخلي ك = شوف س { "عين" يبقى ١\n _ يبقى ٠ }'
        self.assertClean(wrap(body))

    def test_char_ranges(self) -> None:
        body = "خلي ح = 'ع'\nخلي ك = شوف ح { 'ا'..='ي' يبقى ١\n _ يبقى ٠ }"
        self.assertClean(wrap(body))

    def test_bool_is_exhaustive_without_a_wildcard(self) -> None:
        body = "خلي ب = صح\nخلي ك = شوف ب { صح يبقى ١\n غلط يبقى ٠ }"
        self.assertClean(wrap(body))

    def test_a_missing_bool_case_is_reported(self) -> None:
        body = "خلي ب = صح\nخلي ك = شوف ب { صح يبقى ١ }"
        self.assertCode(wrap(body), "non-exhaustive-match")

    def test_a_union_lists_the_missing_variants(self) -> None:
        body = "خلي ل = لون.أحمر\nخلي ك = شوف ل { أحمر يبقى ١ }"
        _prog, bag, _map = checked(wrap(body, self.COLOR))
        found = [d for d in bag if d.code == "non-exhaustive-match"]
        self.assertEqual(1, len(found))
        # Part 2 §2.1: the message prints the *source spelling*, not the folded
        # key -- the fold strips hamza carriers, so ``أخضر`` would come out as
        # the non-word ``اخضر`` that the reader cannot grep their own file for.
        self.assertIn("أخضر", found[0].message)
        self.assertIn("أزرق", found[0].message)
        self.assertNotIn(types.normalize_identifier("أخضر"), found[0].message)
        self.assertNotIn(types.normalize_identifier("أزرق"), found[0].message)

    def test_a_payload_less_variant_pattern_is_promoted_from_a_binding(self) -> None:
        body = "خلي ل = لون.أحمر\nخلي ك = شوف ل { أحمر يبقى ١\n أخضر | أزرق يبقى ٢ }"
        result = self.assertClean(wrap(body, self.COLOR))
        matches = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Match)
        ]
        first = matches[0].arms[0].patterns[0]
        self.assertIsInstance(first, ast.BindingPat)
        self.assertIsInstance(first.resolved, check.VariantRef)

    def test_positional_and_named_variant_patterns(self) -> None:
        body = (
            "خلي ش = شكل.دايرة(٢)\n"
            "خلي ك = شوف ش {\n دايرة(نق) يبقى نق\n"
            " مستطيل(عرض: ع، ارتفاع: ر) يبقى ع * ر\n عند(ن) يبقى ن.س\n فاضية يبقى ٠\n}"
        )
        result = self.assertClean(wrap(body, self.SHAPE))
        self.assertEqual(types.S64, self.local(result, "نق").ty)
        self.assertEqual(types.S64, self.local(result, "ع").ty)

    def test_an_unknown_field_name_in_a_pattern(self) -> None:
        body = (
            "خلي ش = شكل.دايرة(٢)\n"
            "خلي ك = شوف ش { مستطيل(طول: ع) يبقى ع\n _ يبقى ٠ }"
        )
        self.assertCode(wrap(body, self.SHAPE), "unknown-field")

    def test_a_wrong_payload_arity_is_reported(self) -> None:
        body = "خلي ش = شكل.دايرة(٢)\nخلي ك = شوف ش { دايرة(أ، ب) يبقى ٠\n _ يبقى ١ }"
        self.assertCode(wrap(body, self.SHAPE), "wrong-arg-count")

    def test_guards_do_not_count_toward_exhaustiveness(self) -> None:
        body = (
            "خلي ل = لون.أحمر\n"
            "خلي ك = شوف ل { أحمر لو صح يبقى ١\n أخضر يبقى ٢\n أزرق يبقى ٣ }"
        )
        self.assertCode(wrap(body, self.COLOR), "non-exhaustive-match")

    def test_a_guarded_chain_gets_a_no_match_trap(self) -> None:
        body = (
            "خلي ل = لون.أحمر\n"
            "خلي ك = شوف ل { أحمر لو صح يبقى ١\n أحمر يبقى ٤\n"
            " أخضر يبقى ٢\n أزرق يبقى ٣ }"
        )
        result = self.assertClean(wrap(body, self.COLOR))
        self.assertIn(program.TrapKind.NO_MATCH, [s.kind for s in result.traps.sites])

    def test_an_unguarded_chain_needs_no_trap(self) -> None:
        body = "خلي ل = لون.أحمر\nخلي ك = شوف ل { أحمر يبقى ١\n أخضر | أزرق يبقى ٢ }"
        result = self.assertClean(wrap(body, self.COLOR))
        self.assertNotIn(
            program.TrapKind.NO_MATCH, [s.kind for s in result.traps.sites]
        )

    def test_an_arm_after_a_wildcard_is_unreachable(self) -> None:
        body = "خلي ن = ٥\nخلي ك = شوف ن { _ يبقى ١\n ٠ يبقى ٢ }"
        _prog, bag, _map = checked(wrap(body))
        self.assertIn("unreachable-arm", [d.code for d in bag])
        self.assertEqual(0, bag.error_count)

    def test_optional_patterns(self) -> None:
        extra = "دالة ف(): ص٦٤؟ { رجّع مفيش }"
        body = "خلي ك = شوف ف() { فيه(ق) يبقى ق\n مفيش يبقى ٠ }"
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S64, self.local(result, "ق").ty)

    def test_a_missing_optional_case_is_reported(self) -> None:
        extra = "دالة ف(): ص٦٤؟ { رجّع مفيش }"
        self.assertCode(
            wrap("خلي ك = شوف ف() { مفيش يبقى ٠ }", extra), "non-exhaustive-match"
        )

    def test_result_patterns(self) -> None:
        extra = "دالة ف(): ص٦٤ والا نص { رجّع تمام(١) }"
        body = 'خلي ك = شوف ف() { تمام(ق) يبقى ق\n مشكلة(غ) يبقى ٠ }'
        result = self.assertClean(wrap(body, extra))
        self.assertEqual(types.S64, self.local(result, "ق").ty)
        self.assertEqual(types.STR, self.local(result, "غ").ty)

    def test_a_result_variant_pattern_needs_its_payload(self) -> None:
        extra = "دالة ف(): ص٦٤ والا نص { رجّع تمام(١) }"
        body = "شوف ف() { تمام يبقى ١\n مشكلة يبقى ٢ }"
        self.assertCode(wrap(body, extra), "wrong-arg-count")

    def test_a_binding_inside_alternatives_is_not_in_the_subset(self) -> None:
        body = "خلي ن = ٥\nخلي ك = شوف ن { ٠ | س يبقى ١\n _ يبقى ٢ }"
        self.assertCode(wrap(body), "not-in-subset")

    def test_a_nested_pattern_is_one_level_only(self) -> None:
        extra = "نوع علبة { يا جوه(ص٦٤؟) }"
        body = "خلي ع = علبة.جوه(مفيش)\nخلي ك = شوف ع { جوه(فيه(س)) يبقى س\n _ يبقى ٠ }"
        self.assertCode(wrap(body, extra), "not-in-subset")

    def test_shouf_as_a_statement_with_diverging_arms(self) -> None:
        body = (
            "خلي ل = لون.أحمر\n"
            "لف {\n شوف ل { أحمر يبقى اخرج\n أخضر | أزرق يبقى اخرج }\n}"
        )
        self.assertClean(wrap(body, self.COLOR))

    def test_the_plan_records_the_scrutinee_and_a_slot(self) -> None:
        body = "خلي ن = ٥\nخلي ك = شوف ن { _ يبقى ١ }"
        result = self.assertClean(wrap(body))
        matches = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Match)
        ]
        plan = matches[0].resolved
        self.assertIsInstance(plan, check.MatchPlan)
        self.assertEqual(types.S64, plan.scrutinee)
        self.assertIsNotNone(plan.slot)


# --------------------------------------------------------------------------- #
# 17. بعدين (Part 4 §13.1, ARCHITECTURE §6)                                    #
# --------------------------------------------------------------------------- #


class TestDefer(CheckerCase):
    def test_a_deferred_expression_is_checked(self) -> None:
        self.assertClean(wrap('بعدين اطبع("خلاص")'))

    def test_a_deferred_block_is_checked(self) -> None:
        self.assertClean(wrap('بعدين { خلي ن = ١\n اطبع("خلاص") }'))

    def test_a_deferred_body_may_not_return(self) -> None:
        self.assertCode(wrap("بعدين { رجّع }"), "return-in-defer")
        self.assertCode(wrap("بعدين { لو صح { رجّع } }"), "return-in-defer")

    def test_a_deferred_body_sees_the_enclosing_names(self) -> None:
        self.assertCode(wrap('بعدين اطبع("{ن}")'), "unknown-identifier")
        self.assertClean(wrap('خلي ن = ١\nبعدين اطبع("{ن}")'))

    def test_errdefer_is_accepted(self) -> None:
        extra = "نوع مشكلة_حساب { يا حاجة }"
        body = (
            "دالة ف(): فاضي والا مشكلة_حساب {\n"
            ' بعدين لو مشكلة اطبع("رجعنا")\n رجّع مشكلة(مشكلة_حساب.حاجة)\n}'
        )
        self.assertClean(wrap("_ = ف()", extra + "\n" + body))

    def test_the_block_lists_its_defers_in_registration_order(self) -> None:
        result = self.assertClean(
            wrap('بعدين اطبع("واحد")\nبعدين لو مشكلة اطبع("اتنين")')
        )
        defers = self.body_of(result).body.defers
        self.assertEqual(2, len(defers))
        self.assertFalse(defers[0].is_errdefer)
        self.assertTrue(defers[1].is_errdefer)

    def test_an_unused_result_inside_a_defer_is_an_error(self) -> None:
        extra = "دالة ف(): ص٦٤ والا نص { @فخ() }"
        self.assertCode(wrap("بعدين ف()", extra), "unused-result")


# --------------------------------------------------------------------------- #
# 18. Trap sites (Part 4 §2.1, ARCHITECTURE §7)                                #
# --------------------------------------------------------------------------- #


class TestTraps(CheckerCase):
    def kinds(self, source: str, **kwargs) -> list[program.TrapKind]:
        result = self.assertClean(source, **kwargs)
        return [site.kind for site in result.traps.sites]

    def test_waqqef_is_a_panic_site(self) -> None:
        found = self.kinds(wrap('وقّف("خلاص")'), prelude=True)
        self.assertIn(program.TrapKind.PANIC, found)

    def test_etaakked_is_an_assert_site(self) -> None:
        found = self.kinds(wrap('اتأكد(صح، "خلاص")'), prelude=True)
        self.assertIn(program.TrapKind.ASSERT, found)

    def test_the_panic_call_keeps_its_call_ref(self) -> None:
        result = self.assertClean(wrap('وقّف("خلاص")'), prelude=True)
        calls = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Call) and isinstance(n.resolved, check.CallRef)
        ]
        self.assertEqual(1, len(calls))
        self.assertIsNotNone(calls[0].resolved.trap)
        self.assertEqual(program.TrapKind.PANIC, calls[0].resolved.trap.kind)

    def test_a_compound_assignment_overflows_like_its_binary(self) -> None:
        result = self.assertClean(wrap("حط ن: ص٣٢ = ١\nن += ٢"))
        assigns = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Assign)
        ]
        self.assertEqual(1, len(assigns))
        self.assertIsInstance(assigns[0].resolved, program.TrapSite)
        self.assertEqual(program.TrapKind.OVERFLOW, assigns[0].resolved.kind)

    def test_bedoon_fahs_on_the_function_drops_the_compound_check(self) -> None:
        source = "@بدون_فحص\nدالة ابدأ() {\n حط ن: ص٣٢ = ١\n ن += ٢\n}"
        result = self.assertClean(source)
        assigns = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Assign)
        ]
        self.assertIsNone(assigns[0].resolved)

    def test_bedoon_fahs_on_a_block_drops_the_check(self) -> None:
        result = self.assertClean(wrap("حط ن: ص٣٢ = ١\n@بدون_فحص { ن += ٢ }"))
        assigns = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.Assign)
        ]
        self.assertIsNone(assigns[0].resolved)

    def test_bedoon_fahs_on_one_statement_drops_the_check(self) -> None:
        """Part 4 §2: the attribute is legal on a function, a block *and* a ``خلي``."""
        result = self.assertClean(
            wrap("حط أ: ص٣٢ = ١\n@بدون_فحص خلي ب = أ + ١")
        )
        adds = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Binary) and n.op is ast.BinaryOp.ADD
        ]
        self.assertEqual(1, len(adds))
        self.assertIsNone(adds[0].resolved)

    def test_without_the_attribute_the_same_statement_traps(self) -> None:
        result = self.assertClean(wrap("حط أ: ص٣٢ = ١\nخلي ب = أ + ١"))
        adds = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Binary) and n.op is ast.BinaryOp.ADD
        ]
        self.assertEqual(program.TrapKind.OVERFLOW, adds[0].resolved.kind)

    def test_division_traps_even_under_bedoon_fahs(self) -> None:
        source = ("@بدون_فحص\nدالة ابدأ() {\n حط أ: ص٣٢ = ١\n خلي ب = أ / ٢\n}")
        result = self.assertClean(source)
        self.assertIn(
            program.TrapKind.DIVIDE_BY_ZERO, [s.kind for s in result.traps.sites]
        )

    def test_dereferencing_a_nullable_pointer_is_a_null_check(self) -> None:
        body = ("حط ن: ص٦٤ = ٥\nعلى مسؤوليتي {\n حط م: *ص٦٤؟ = &ن\n خلي ق = *م\n}")
        result = self.assertClean(wrap(body))
        self.assertIn(
            program.TrapKind.NULL_POINTER, [s.kind for s in result.traps.sites]
        )

    def test_every_trap_message_carries_its_location_and_reason(self) -> None:
        result = self.assertClean(
            wrap("خلي ن = ٥\nوقّف(\"خلاص\")"), prelude=True
        )
        self.assertTrue(result.traps.sites)
        for site in result.traps.sites:
            text = result.strings[site.message_string_id].text
            self.assertTrue(_trap_message_ok(site, text), text)

    def test_a_panic_message_is_the_program_s_own_text(self) -> None:
        """``وقّف`` / ``اتأكد`` name their own reason (Part 4 §2.1, Part 7 §1).

        Their table entry is ``path:line:col: `` and nothing else; the words
        come from :attr:`ain.check.CallRef.ops`, which the code generator
        writes right after the prefix.
        """
        result = self.assertClean(
            wrap("خلي ن = ٥\nوقّف(\"خلاص\")"), prelude=True
        )
        site = next(s for s in result.traps.sites if s.kind is program.TrapKind.PANIC)
        text = result.strings[site.message_string_id].text
        self.assertTrue(text.endswith(": "), text)
        self.assertNotIn("خلاص", text)

    def test_dereferencing_a_nullable_pointer_still_needs_unsafe(self) -> None:
        body = ("حط ن: ص٦٤ = ٥\nحط م: *ص٦٤؟ = مفيش\nخلي ق = *م")
        self.assertCode(wrap(body), "unsafe-required")


# --------------------------------------------------------------------------- #
# 19. The compiler-known prelude forms (Part 6 §2.10, ARCHITECTURE §9.2)       #
# --------------------------------------------------------------------------- #


class TestPreludeForms(CheckerCase):
    LIST = "خلي مخ = &نظام.مخصص_عمومي\nحط ق = قايمة[ص٦٤].جديد(مخ)\n"

    def test_indexing_a_list_is_a_bounds_checked_place(self) -> None:
        result = self.assertClean(
            wrap(self.LIST + "أكيد(ق.ضيف(١))\nخلي ع = ق[٠]\nق[٠] = ٢"), prelude=True
        )
        indices = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Index) and isinstance(n.resolved, check.ListIndex)
        ]
        self.assertEqual(2, len(indices))
        self.assertEqual(types.S64, indices[0].resolved.elem)
        self.assertIsNotNone(indices[0].resolved.trap)
        self.assertEqual(
            program.TrapKind.INDEX_OUT_OF_BOUNDS, indices[0].resolved.trap.kind
        )

    def test_a_list_element_is_a_place_and_a_receiver(self) -> None:
        body = (
            "خلي مخ = &نظام.مخصص_عمومي\n"
            "حط ج = قايمة[قايمة[ص٦٤]].جديد(مخ)\n"
            "أكيد(ج.ضيف(قايمة[ص٦٤].جديد(مخ)))\n"
            "ج[٠].سيب()\n"
        )
        self.assertClean(wrap(body), prelude=True)

    def test_writing_through_an_immutable_list_is_rejected(self) -> None:
        body = (
            "خلي مخ = &نظام.مخصص_عمومي\nخلي ق = قايمة[ص٦٤].جديد(مخ)\nق[٠] = ٢\n"
        )
        self.assertCode(wrap(body), "immutable-assignment", prelude=True)

    def test_for_each_over_a_list_becomes_the_slice_loop(self) -> None:
        result = self.assertClean(
            wrap(self.LIST + "لكل ع في ق { خلي ك = ع }"), prelude=True
        )
        loops = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.ForEach)
        ]
        plan = loops[0].body.resolved
        self.assertIsInstance(plan, check.ForEachPlan)
        self.assertEqual("list", plan.kind)
        self.assertIsInstance(loops[0].iterable, ast.Call)

    def test_for_each_over_a_map_binds_the_pair(self) -> None:
        body = (
            "خلي مخ = &نظام.مخصص_عمومي\n"
            "حط ج = قاموس[نص، ص٦٤].جديد(مخ)\n"
            "لكل (م، ق) في ج { خلي ك = ق }\n"
        )
        result = self.assertClean(wrap(body), prelude=True)
        loops = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.ForEach)
        ]
        plan = loops[0].body.resolved
        self.assertEqual("map", plan.kind)
        self.assertIsNotNone(plan.map)
        self.assertEqual(types.STR, plan.map.key)
        self.assertEqual(types.S64, plan.map.value)
        self.assertIsNotNone(plan.key)

    def test_the_pair_form_over_anything_else_is_reported(self) -> None:
        self.assertCode(
            wrap("خلي ش: [٣]ص٦٤ = [١، ٢، ٣]\nلكل (م، ق) في ش { }"),
            "pair-binding-needs-map",
        )

    def test_for_each_over_a_struct_with_baado(self) -> None:
        extra = (
            "نوع عداد { حالي: ص٦٤ }\n"
            "طبّق على عداد { دالة بعده(&ده): ص٦٤؟ {\n"
            " لو ده.حالي ≥ ٣ { رجّع مفيش }\n ده.حالي += ١\n رجّع ده.حالي\n} }"
        )
        result = self.assertClean(
            wrap("حط ع = عداد { حالي: ٠ }\nلكل ق في ع { خلي ك = ق }", extra)
        )
        loops = [
            n for n in ast.walk(self.body_of(result).body) if isinstance(n, ast.ForEach)
        ]
        plan = loops[0].body.resolved
        self.assertEqual("iter", plan.kind)
        self.assertEqual(types.S64, plan.elem)
        self.assertIsNotNone(plan.next)
        self.assertIsNotNone(plan.iterator)

    def test_a_struct_without_baado_has_no_iterator(self) -> None:
        extra = "نوع نقطة { س: ص٦٤ }"
        self.assertCode(
            wrap("خلي ن = نقطة { س: ١ }\nلكل ق في ن { }", extra), "no-iterator"
        )

    def test_a_string_is_not_iterable_on_its_own(self) -> None:
        self.assertCode(wrap('لكل ح في "عين" { }'), "no-iterator")

    def test_string_equality_lowers_to_zakera_qaren(self) -> None:
        result = self.assertClean(
            wrap('خلي ب = "عين" == "مصر"\nخلي ج = "عين" < "مصر"'), prelude=True
        )
        found = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Binary) and isinstance(n.resolved, check.StrCompare)
        ]
        self.assertEqual(2, len(found))
        self.assertIsNotNone(found[0].resolved.target)
        self.assertIsNotNone(result.function(found[0].resolved.target.symbol))

    def test_a_read_only_field_is_not_writable_from_another_module(self) -> None:
        """Part 4 §5: ``قايمة.طول`` is readable everywhere, writable at home.

        Its own diagnostic, not ``immutable-assignment``: the field is an
        ordinary ``حط``-shaped one, so "write ``حط`` instead of ``خلي``" is not
        a fix the reader of another module could carry out (ruling 1).
        """
        _prog, bag, _map = checked(wrap(self.LIST + "ق.طول = ٥"), prelude=True)
        found = [d for d in bag if d.is_error]
        self.assertEqual(["read-only-outside-module"], [d.code for d in found])
        self.assertNotIn("خلي", found[0].message)
        self.assertNotIn("خلي", " ".join(found[0].notes))

    def test_a_read_only_field_is_still_readable(self) -> None:
        self.assertClean(wrap(self.LIST + "خلي ن = ق.طول"), prelude=True)

    def test_the_builtin_bodies_are_declared_not_hard_coded(self) -> None:
        result = self.assertClean(wrap('خلي ب = "عين" == "مصر"'), prelude=True)
        memcmp = result.function("ذاكرة.قارن")
        self.assertIsNotNone(memcmp)
        self.assertTrue(memcmp.is_builtin)
        self.assertIsNone(memcmp.body)

    def test_a_slice_pointer_keeps_its_constness(self) -> None:
        result = self.assertClean(
            wrap("حط ش: [٣]ص٦٤ = [١، ٢، ٣]\nخلي م = ش[..].مؤشر")
        )
        self.assertEqual(types.PointerType(False, types.S64), self.local(result, "م").ty)


# --------------------------------------------------------------------------- #
# 20. Entry rules, closures, instantiation depth and the lints                 #
# --------------------------------------------------------------------------- #


class TestEntryClosuresAndLints(CheckerCase):
    def test_ebda_must_live_in_the_root_module(self) -> None:
        source_map = SourceMap()
        bag = DiagnosticBag()
        other = source_map.add("مساعد.عين", wrap(""), "مساعد")
        modules = [parse(lex(other, bag), other, bag)]
        main_file = source_map.add("رئيسي.عين", "دالة تاني() { }\n", "رئيسي")
        modules.append(parse(lex(main_file, bag), main_file, bag))
        run_check(modules, bag, source_map=source_map, root="رئيسي")
        self.assertIn("entry-outside-root", bag.codes())

    def test_ebda_in_the_root_module_is_accepted(self) -> None:
        source_map = SourceMap()
        bag = DiagnosticBag()
        main_file = source_map.add("رئيسي.عين", wrap(""), "رئيسي")
        modules = [parse(lex(main_file, bag), main_file, bag)]
        run_check(modules, bag, source_map=source_map, root="رئيسي")
        self.assertEqual(0, bag.error_count, msg=bag.render_all(source_map))

    def test_a_capture_free_closure_is_a_function_pointer(self) -> None:
        result = self.assertClean(
            wrap("خلي ف: دالة(ص٣٢): ص٣٢ = دالة(س: ص٣٢): ص٣٢ = س * ٢\nخلي ن = ف(٢١)")
        )
        ty = self.local(result, "ف").ty
        self.assertIsInstance(ty, types.FnPtrType)
        self.assertEqual(types.S32, ty.ret)

    def test_a_closure_takes_its_parameter_types_from_the_target(self) -> None:
        self.assertClean(
            wrap("خلي ف: دالة(ص٣٢): ص٣٢ = دالة(س) = س * ٢\nخلي ن = ف(٢١)")
        )

    def test_a_closure_that_captures_is_not_in_the_subset(self) -> None:
        body = "خلي ك = ٢\nخلي ف: دالة(ص٣٢): ص٣٢ = دالة(س: ص٣٢): ص٣٢ = س * ك"
        self.assertCode(wrap(body), "not-in-subset")

    def test_a_closure_parameter_may_shadow_an_outer_name(self) -> None:
        body = (
            "خلي س = ١\n"
            "خلي ف: دالة(ص٣٢): ص٣٢ = دالة(س: ص٣٢): ص٣٢ = س * ٢\n"
            "خلي ن = ف(٢١) + س"
        )
        self.assertClean(wrap(body))

    def test_a_closure_local_may_shadow_an_outer_name(self) -> None:
        body = (
            "خلي ك = ١\n"
            "خلي ف: دالة(ص٣٢): ص٣٢ = دالة(ن) { خلي ك = ن + ١ ؛ ك }"
        )
        self.assertClean(wrap(body))

    def test_two_names_differing_only_in_teh_marbuta_warn(self) -> None:
        _prog, bag, _map = checked(wrap("خلي مكتبة = ١\nخلي مكتبه = ٢"))
        self.assertEqual(0, bag.error_count)
        self.assertIn("teh-marbuta-clash", [d.code for d in bag])

    def test_deep_instantiation_is_bounded(self) -> None:
        extra = (
            "نوع علبة[ت] { جوه: ت }\n"
            "دالة غلّف[ت](س: ت): ص٦٤ {\n خلي ج = علبة[ت] { جوه: س }\n"
            " رجّع غلّف[علبة[ت]](ج)\n}"
        )
        found = codes(wrap("خلي ن = غلّف[ص٦٤](١)", extra))
        self.assertIn("instantiation-too-deep", found)

    def test_a_vararg_is_promoted_the_way_c_does(self) -> None:
        extern = (
            'بره "msvcrt" {\n'
            '  @اسم("printf") @نداء(سي) @آمن دالة اطبع_سي(نسق: *ثابت بايت، ...): ص٣٢\n'
            "}\n"
        )
        result = self.assertClean(
            wrap('حط ن: ص٨ = ٥\n_ = اطبع_سي(سي"%d"، ن)', extern)
        )
        calls = [
            n
            for n in ast.walk(self.body_of(result).body)
            if isinstance(n, ast.Call) and isinstance(n.resolved, check.CallRef)
        ]
        promoted = calls[0].args[1].value
        self.assertIsInstance(promoted, ast.Cast)
        self.assertEqual(types.S32, promoted.ty)

    def test_a_slice_vararg_is_rejected(self) -> None:
        extern = (
            'بره "msvcrt" {\n'
            '  @اسم("printf") @نداء(سي) @آمن دالة اطبع_سي(نسق: *ثابت بايت، ...): ص٣٢\n'
            "}\n"
        )
        self.assertCode(
            wrap('_ = اطبع_سي(سي"%s"، "عين")', extern), "ffi-unsafe-type"
        )

    def test_the_deferred_list_is_documented(self) -> None:
        self.assertGreater(len(check.DEFERRED), 0)

    def test_mixing_digit_scripts_stays_a_lexer_error(self) -> None:
        """Not the checker's: Part 2 §3 is decided while scanning the literal."""
        found = codes(wrap("خلي س = ١23"))
        self.assertIn("mixed-digits", found)
        self.assertNotIn("literal-out-of-range", found)
        self.assertNotIn("type-mismatch", found)


# --------------------------------------------------------------------------- #
# 21. The corpus                                                               #
# --------------------------------------------------------------------------- #


def _entries() -> list[str]:
    found: list[str] = []
    for name in sorted(os.listdir(PROGRAMS)):
        path = os.path.join(PROGRAMS, name)
        if os.path.isfile(path) and name.endswith((".عين", ".ain")):
            found.append(path)
        elif os.path.isdir(path):
            main = os.path.join(path, "main.عين")
            if os.path.isfile(main):
                found.append(main)
    return found

class TestCorpus(CheckerCase):
    """Runs the real checker over every golden program and over the library.

    Part 6 §6 asks for the corpus to be the whole-compiler test, so the bar
    here is the one the task sets: **every** golden program checks with zero
    errors, and the ``Program`` it produces satisfies the invariants of
    ARCHITECTURE §3.3.
    """

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        from ain import prelude as prelude_module

        cls.results: dict[str, tuple[bool, list[str], str]] = {}
        cls.programs: dict[str, program.Program] = {}
        cls.warnings: dict[str, list[str]] = {}
        for path in _entries():
            label = os.path.relpath(path, PROGRAMS)
            modules, source_map, bag = prelude_module.load_modules(path)
            result = run_check(modules, bag, source_map=source_map)
            problems = [] if bag.has_errors else result.check_invariants()
            clean = not bag.has_errors and not problems
            cls.results[label] = (
                clean,
                [d.code for d in bag if d.is_error] + problems,
                bag.render_all(source_map) if bag.has_errors else "",
            )
            cls.warnings[label] = [d.code for d in bag if not d.is_error]
            if clean:
                cls.programs[label] = result

    def test_every_golden_program_checks_cleanly(self) -> None:
        self.assertGreaterEqual(len(self.results), 45)
        for label in sorted(self.results):
            with self.subTest(program=label):
                ok, found, rendered = self.results[label]
                self.assertTrue(ok, msg=f"{label}: {found}\n{rendered}")

    def test_no_golden_program_needs_an_unimplemented_construct(self) -> None:
        for label, (_ok, found, _rendered) in sorted(self.results.items()):
            with self.subTest(program=label):
                self.assertNotIn("unimplemented", found)

    def test_no_golden_program_trips_a_lint(self) -> None:
        for label, found in sorted(self.warnings.items()):
            with self.subTest(program=label):
                self.assertEqual([], found)

    def test_every_checked_expression_has_a_final_type(self) -> None:
        """ARCHITECTURE §3.3: no ``None``, no ``TypeVar``, no untyped literal."""
        for label, result in sorted(self.programs.items()):
            with self.subTest(program=label):
                for fn in result.functions:
                    if fn.body is None:
                        continue
                    for node in ast.walk(fn.body):
                        if not isinstance(node, ast.Expr):
                            continue
                        where = f"{label}: {type(node).__name__}"
                        self.assertIsNotNone(node.ty, msg=where)
                        self.assertFalse(types.is_untyped(node.ty), msg=where)
                        self.assertFalse(types.contains_typevar(node.ty), msg=where)
                    for slot in fn.locals:
                        self.assertFalse(types.is_untyped(slot.ty), msg=slot.name)
                        self.assertFalse(types.contains_typevar(slot.ty), msg=slot.name)

    def test_every_name_bearing_node_is_resolved(self) -> None:
        for label, result in sorted(self.programs.items()):
            with self.subTest(program=label):
                for fn in result.functions:
                    if fn.body is None:
                        continue
                    for node in ast.walk(fn.body):
                        if isinstance(
                            node, (ast.Ident, ast.Field, ast.Call, ast.StructLit)
                        ):
                            self.assertIsNotNone(
                                node.resolved,
                                msg=f"{label}: {type(node).__name__} @ {node.span}",
                            )

    def test_every_pattern_and_for_loop_is_resolved(self) -> None:
        """A ``شوف`` arm and a ``لكل`` row both hand codegen a finished plan."""
        for label, result in sorted(self.programs.items()):
            with self.subTest(program=label):
                for fn in result.functions:
                    if fn.body is None:
                        continue
                    for node in ast.walk(fn.body):
                        if isinstance(node, ast.Match):
                            self.assertIsInstance(node.resolved, check.MatchPlan)
                        elif isinstance(node, ast.ForEach):
                            self.assertIsInstance(
                                node.body.resolved, check.ForEachPlan, msg=label
                            )
                        elif isinstance(node, ast.OrElse):
                            self.assertIsInstance(node.resolved, check.OrElsePlan)
                        elif isinstance(node, ast.Pattern):
                            self.assertIsNotNone(node.ty, msg=label)

    def test_no_index_node_is_left_holding_a_range(self) -> None:
        """A slice is a :class:`ain.ast.SliceExpr` by the time codegen sees it."""
        for label, result in sorted(self.programs.items()):
            with self.subTest(program=label):
                for fn in result.functions:
                    if fn.body is None:
                        continue
                    for node in ast.walk(fn.body):
                        if isinstance(node, ast.Index):
                            self.assertNotIsInstance(node.index, ast.Range, msg=label)

    def test_every_trap_site_has_an_interned_message(self) -> None:
        for label, result in sorted(self.programs.items()):
            with self.subTest(program=label):
                for site in result.traps.sites:
                    self.assertGreaterEqual(site.message_string_id, 0)
                    text = result.strings[site.message_string_id].text
                    self.assertTrue(_trap_message_ok(site, text), f"{label}: {text}")

    def test_the_runtime_imports_are_always_present(self) -> None:
        """README §6.5: the trap routine and the entry stub need these three."""
        result = self.programs["01_hello.عين"]
        imports = result.imports()
        self.assertIn("kernel32.dll", imports)
        for name in ("WriteFile", "IsDebuggerPresent", "ExitProcess"):
            self.assertIn(name, imports["kernel32.dll"])

    def test_the_trap_programs_allocate_the_right_kind(self) -> None:
        wanted = {
            "38_trap_add.عين": program.TrapKind.OVERFLOW,
            "38_trap_div.عين": program.TrapKind.DIVIDE_BY_ZERO,
            "38_trap_index.عين": program.TrapKind.INDEX_OUT_OF_BOUNDS,
            "38_trap_akeed.عين": program.TrapKind.UNWRAP_NONE,
            "38_trap_waqqef.عين": program.TrapKind.PANIC,
        }
        for label, kind in wanted.items():
            with self.subTest(program=label):
                result = self.programs[label]
                self.assertIn(kind, [s.kind for s in result.traps.sites])

    def test_the_library_collects_and_lays_out_without_diagnostics(self) -> None:
        """Collection, imports, layout and folding over the whole library."""
        source_map = SourceMap()
        bag = DiagnosticBag()
        modules = load_prelude(source_map, bag)
        self.assertEqual(0, bag.error_count, msg="\n" + bag.render_all(source_map))
        main_file = source_map.add("رئيسي.عين", wrap(""), "")
        modules.append(parse(lex(main_file, bag), main_file, bag))
        checker = check.Checker(modules, bag, source_map=source_map)
        self.assertEqual(0, bag.error_count, msg="\n" + bag.render_all(source_map))
        self.assertEqual(9 + 1, len(checker.modules))
        # every declared type in the library lays out on demand
        for info in checker.modules:
            for item in info.items.values():
                if item.kind != "type" or getattr(item.decl, "generics", []):
                    continue
                resolved = checker.instantiate_type(item, (), item.span)
                if isinstance(resolved, (types.StructType, types.UnionType)):
                    self.assertTrue(resolved.laid_out, item.name)
        self.assertEqual(0, bag.error_count, msg="\n" + bag.render_all(source_map))

    def test_every_library_body_checks(self) -> None:
        """Part 6 §6: the core library's own signatures *and* bodies are a test.

        Bodies are only reached from a root, so this instantiates every
        declaration the library has — the non-generic ones directly, the
        generic ones over ``ص٦٤`` and ``نص`` — and drains the queue.
        """
        source_map = SourceMap()
        bag = DiagnosticBag()
        modules = load_prelude(source_map, bag)
        main_file = source_map.add("رئيسي.عين", wrap(""), "")
        modules.append(parse(lex(main_file, bag), main_file, bag))
        checker = check.Checker(modules, bag, source_map=source_map)
        checker.run()
        arguments = [types.S64, types.STR]

        def picked(count: int) -> tuple[types.Type, ...]:
            return tuple(arguments[i % 2] for i in range(count))

        instantiated = 0
        for info in checker.modules:
            if not info.is_library:
                continue
            for item in info.items.values():
                if item.kind != "fn":
                    continue
                checker.instantiate_fn_item(
                    item, picked(len(getattr(item.decl, "generics", []))), item.span
                )
                instantiated += 1
            for impl in info.impls:
                if not isinstance(impl.target, ast.NamedType):
                    continue
                owner_key = checker._impl_owner_key(info, impl)
                scope = check.Scope(
                    info,
                    {g.name: arguments[i % 2] for i, g in enumerate(impl.generics)},
                )
                owner = checker.resolve_type(impl.target, scope)
                for method in (checker.methods.get(owner_key) or {}).values():
                    checker.instantiate_method(
                        method,
                        owner,
                        picked(len(method.decl.generics)),
                        method.decl.name_span,
                    )
                    instantiated += 1
        checker._drain()
        self.assertGreater(instantiated, 100)
        self.assertEqual(0, bag.error_count, msg="\n" + bag.render_all(source_map))
        self.assertEqual([], [d.code for d in bag if not d.is_error])


# --------------------------------------------------------------------------- #
# Regressions from the adversarial review                                      #
# --------------------------------------------------------------------------- #


class ReviewRegressions(CheckerCase):
    """One test per defect the adversarial review found in the checker.

    Where a golden program in ``tests/programs/adversarial/`` already pins the
    behaviour end to end, the test here pins what the golden header cannot
    express: the *message*, the *place* it points at, and how many diagnostics
    one mistake produces.
    """

    # -- «لكل &ع» constness (Part 4 §1.3, §13.1 rule 4) ---------------------- #

    def test_for_by_ref_over_an_immutable_array_binds_a_const_reference(self):
        body = "خلي ق = [١، ٢، ٣]\nلكل &ع في ق { *ع = ٩ }"
        self.assertCode(wrap(body), "immutable-assignment")

    def test_for_by_ref_over_a_const_slice_binds_a_const_reference(self):
        body = "حط ق = [١، ٢، ٣]\nخلي ش: []ثابت ص٦٤ = ق\nلكل &ع في ش { *ع = ٧ }"
        self.assertCode(wrap(body), "immutable-assignment")

    def test_for_by_ref_over_a_mutable_array_still_writes(self):
        self.assertClean(wrap("حط ق = [١، ٢، ٣]\nلكل &ع في ق { *ع = ٩ }"))

    def test_for_by_ref_through_a_mutable_reference_parameter_writes(self):
        extra = "دالة اكتب(م: &[٣]ص٦٤) { لكل &ع في م { *ع = ٩ } }"
        self.assertClean(wrap("حط ق = [١، ٢، ٣]\nاكتب(&ق)", extra))

    # -- «[ن]ت» -> «[]ت» needs a writable array (Part 4 §1.2, §3 item 4) ----- #

    def test_an_immutable_array_only_converts_to_a_const_slice(self):
        extra = "دالة عدل(ش: []ص٦٤) { ش[٠] = ٩ }"
        self.assertCode(wrap("خلي ق = [١، ٢، ٣]\nعدل(ق)", extra), "type-mismatch")

    def test_a_mutable_array_converts_to_a_writable_slice(self):
        extra = "دالة عدل(ش: []ص٦٤) { ش[٠] = ٩ }"
        self.assertClean(wrap("حط ق = [١، ٢، ٣]\nعدل(ق)", extra))

    def test_an_immutable_array_still_converts_to_a_const_slice(self):
        extra = "دالة اقرا(ش: []ثابت ص٦٤): ص٦٤ = ش[٠]"
        self.assertClean(wrap("خلي ق = [١، ٢، ٣]\nخلي ن = اقرا(ق)", extra))

    # -- definite assignment does not leak out of a loop (Part 4 §1.3) ------- #

    def test_a_write_inside_a_while_body_is_not_definite(self):
        body = 'حط س: ص٦٤\nطول ما غلط { س = ٥ }\nاطبع("{س}")'
        self.assertCode(wrap(body), "definite-assignment")

    def test_a_write_inside_a_for_body_is_not_definite(self):
        body = 'حط س: ص٦٤\nلكل ي في ٠..٠ { س = ي }\nاطبع("{س}")'
        self.assertCode(wrap(body), "definite-assignment")

    def test_a_write_inside_an_until_body_is_not_definite(self):
        body = 'حط س: ص٦٤\nلحد ما صح { س = ٧ }\nاطبع("{س}")'
        self.assertCode(wrap(body), "definite-assignment")

    def test_a_loop_keeps_what_every_break_agreed_on(self):
        """A ``لف`` is left only through an ``اخرج``, so its writes do survive."""
        body = 'حط س: ص٦٤\nلف { س = ٥\n اخرج }\nاطبع("{س}")'
        self.assertClean(wrap(body))

    def test_a_loop_does_not_keep_a_write_after_the_break(self):
        body = 'حط س: ص٦٤\nلف { اخرج\n س = ٥ }\nاطبع("{س}")'
        self.assertCode(wrap(body), "definite-assignment")

    # -- compile-time-known overflow (Part 4 §2) ----------------------------- #

    def test_a_known_overflow_is_a_compile_error(self):
        self.assertCode(wrap('اطبع("{(٢٥٥ زي ط٨) + ١}")'), "literal-out-of-range")

    def test_a_known_result_that_fits_needs_no_run_time_check(self):
        result = self.assertClean(wrap('اطبع("{(٢٠٠ زي ط٨) + ٥٠}")'))
        self.assertEqual(
            [], [s for s in result.traps.sites if s.kind is program.TrapKind.OVERFLOW]
        )

    def test_unchecked_still_wraps_a_known_overflow(self):
        self.assertClean(wrap('@بدون_فحص { اطبع("{(٢٥٥ زي ط٨) + ١}") }'))

    # -- both division traps exist (ARCHITECTURE §7) ------------------------- #

    def test_a_signed_division_allocates_a_zero_and_an_overflow_trap(self):
        body = 'حط أ: ص٣٢ = -٥\nحط ب: ص٣٢ = ٢\nاطبع("{أ / ب}")'
        result = self.assertClean(wrap(body))
        kinds = {s.kind for s in result.traps.sites}
        self.assertIn(program.TrapKind.DIVIDE_BY_ZERO, kinds)
        self.assertIn(program.TrapKind.DIVIDE_OVERFLOW, kinds)

    def test_an_unsigned_division_needs_no_overflow_trap(self):
        body = 'حط أ: ط٣٢ = ٥\nحط ب: ط٣٢ = ٢\nاطبع("{أ / ب}")'
        result = self.assertClean(wrap(body))
        kinds = {s.kind for s in result.traps.sites}
        self.assertIn(program.TrapKind.DIVIDE_BY_ZERO, kinds)
        self.assertNotIn(program.TrapKind.DIVIDE_OVERFLOW, kinds)

    # -- shift counts are unsigned or a literal (Part 4 §2) ------------------ #

    def test_a_signed_shift_count_is_rejected(self):
        body = 'خلي س: ط٣٢ = ١\nحط ن: ص٣٢ = -١\nاطبع("{س << ن}")'
        self.assertCode(wrap(body), "type-mismatch")

    def test_a_literal_shift_count_is_accepted(self):
        self.assertClean(wrap('خلي س: ط٣٢ = ١\nاطبع("{س << ٣}")'))

    def test_an_unsigned_shift_count_is_accepted(self):
        body = 'خلي س: ط٣٢ = ١\nحط ن: ط٣٢ = ٢\nاطبع("{س << ن}")'
        self.assertClean(wrap(body))

    def test_a_compound_shift_by_a_literal_is_accepted(self):
        self.assertClean(wrap('حط س: ط٣٢ = ١\nس <<= ٢\nاطبع("{س}")'))

    # -- pointers print as «0x» plus hex (Part 6 §2.10) ---------------------- #

    POINTER = (
        "على مسؤوليتي {\nخلي ن: مقاس = ٤٠٩٦\nخلي م = ن زي *ط٣٢\n"
        'اطبع("{م}")\n}'
    )

    def test_a_pointer_prints_as_hex_behind_a_written_prefix(self):
        result = self.assertClean(wrap(self.POINTER))
        ops: list = []
        for fn in result.functions:
            if fn.body is None:
                continue
            for node in ast.walk(fn.body):
                if isinstance(node, ast.InterpolatedString):
                    ops.extend(node.lowered or [])
        pointers = [
            op
            for op in ops
            if isinstance(op, program.WriteValue)
            and isinstance(op.ty, types.PointerType)
        ]
        self.assertEqual(1, len(pointers))
        self.assertEqual(16, pointers[0].radix)
        prefixes = [
            result.strings[op.string_id].data
            for op in ops
            if isinstance(op, program.WritePiece)
        ]
        self.assertIn(b"0x", prefixes)

    def test_a_pointer_accepts_the_hex_specification(self):
        body = self.POINTER.replace('{م}', '{م:x}')
        self.assertClean(wrap(body))

    # -- an untyped literal casts to a pointer (Part 4 §1.4, §3, §15) -------- #

    def test_an_untyped_literal_casts_to_a_pointer(self):
        self.assertClean(wrap("على مسؤوليتي { خلي م = 0x4000_0000 زي *ط٣٢ }"))

    # -- «عام(قراءة)» (ruling 1, Part 3 §1) ---------------------------------- #

    def test_a_visibility_word_other_than_qeraa_is_rejected(self):
        self.assertCode("نوع ت { عام(كتابة) س: ص٦٤ }\n" + wrap(""), "expected-token")

    def test_read_only_is_rejected_outside_a_field_and_a_mutable_global(self):
        for decl in (
            "عام(قراءة) دالة ف(): ص٦٤ = ١",
            "عام(قراءة) نوع ت { س: ص٦٤ }",
            "عام(قراءة) ثابت ك: ص٦٤ = ٢",
            "عام(قراءة) خلي ج: ص٦٤ = ٣",
        ):
            with self.subTest(decl=decl):
                self.assertCode(decl + "\n" + wrap(""), "not-in-subset")

    def test_read_only_is_accepted_on_a_field_and_a_mutable_global(self):
        self.assertClean(
            "عام(قراءة) حط ج: ص٦٤ = ٣\nنوع ت { عام(قراءة) س: ص٦٤ }\n" + wrap("")
        )

    # -- messages print the source spelling, not the folded key (Part 2 §2.1) - #

    def test_a_missing_field_prints_the_written_spelling(self):
        extra = "نوع سجل { أسم: نص، رؤية: ص٦٤ }"
        _prog, bag, _map = checked(wrap('خلي س = سجل { أسم: "أ" }', extra))
        found = [d for d in bag if d.code == "missing-field"]
        self.assertEqual(1, len(found))
        self.assertIn("رؤية", found[0].message)
        self.assertNotIn(types.normalize_identifier("رؤية"), found[0].message)

    # -- one mistake, one message (the poison type) -------------------------- #

    def test_an_unknown_name_produces_exactly_one_diagnostic(self):
        _prog, bag, _map = checked(
            wrap('خلي ق = مفيهاش[ص٦٤].جديد(٣)\nاطبع("{ق.طول}")')
        )
        self.assertEqual(["unknown-identifier"], [d.code for d in bag if d.is_error])

    def test_a_failed_pair_loop_declares_its_bindings(self):
        _prog, bag, _map = checked(
            wrap('حط ق = [١، ٢، ٣]\nلكل (م، ق٢) في ق { اطبع("{م}") }')
        )
        self.assertEqual(
            ["pair-binding-needs-map"], [d.code for d in bag if d.is_error]
        )

    def test_a_const_cycle_is_not_re_blamed_at_every_use(self):
        source = (
            "ثابت أ: ص٦٤ = ب\nثابت ب: ص٦٤ = أ\n" + wrap('اطبع("{أ}")')
        )
        _prog, bag, _map = checked(source)
        self.assertEqual(["const-cycle"], [d.code for d in bag if d.is_error])

    # -- «ابدأ» takes no parameters (Part 4 §19) ----------------------------- #

    def test_an_entry_with_parameters_gets_its_own_message(self):
        _prog, bag, _map = checked('دالة ابدأ(س: ص٣٢) { اطبع("{س}") }\n')
        found = [d for d in bag if d.is_error]
        self.assertEqual(["entry-takes-no-parameters"], [d.code for d in found])
        self.assertNotIn("دالة(", found[0].message)

    # -- a duplicated arm is unreachable (Part 4 §11) ------------------------ #

    def test_a_duplicated_match_arm_warns(self):
        extra = "نوع شكل { يا دايرة يا مربع }"
        body = (
            "خلي ش = شكل.دايرة\n"
            "خلي ن = شوف ش { دايرة يبقى ١؛ دايرة يبقى ٢؛ مربع يبقى ٣ }"
        )
        _prog, bag, source_map = checked(wrap(body, extra))
        self.assertEqual(0, bag.error_count, msg=bag.render_all(source_map))
        self.assertEqual(["unreachable-arm"], [d.code for d in bag if not d.is_error])

    def test_an_integer_range_can_be_exhaustive(self):
        self.assertClean(wrap("خلي ن: ط٨ = ٣\nخلي م = شوف ن { ٠..=٢٥٥ يبقى ١ }"))

    def test_an_incomplete_integer_range_is_not_exhaustive(self):
        self.assertCode(
            wrap("خلي ن: ط٨ = ٣\nخلي م = شوف ن { ٠..=٢٥٤ يبقى ١ }"),
            "non-exhaustive-match",
        )

    # -- a generic body's errors point at the instantiation (Part 6 §2.4) ---- #

    def test_a_generic_error_points_at_the_instantiation_site(self):
        extra = "نوع نقطة { أ: ص٦٤ }\nدالة ضاعف[ت](س: ت): ت { رجّع س + س }"
        source = wrap("خلي ن = نقطة { أ: ١ }\nخلي م = ضاعف[نقطة](ن)", extra)
        _prog, bag, source_map = checked(source)
        found = [d for d in bag if d.is_error]
        self.assertEqual(1, len(found), msg=bag.render_all(source_map))
        assert found[0].span is not None
        self.assertIn("ضاعف[نقطة]", source_map.text_of(found[0].span))
        self.assertTrue(found[0].related)

    # -- a runaway generic *type* is a diagnostic, not a crash (Part 4 §8) --- #

    def test_a_runaway_generic_type_reports_instead_of_crashing(self):
        source = "نوع عقدة[ت] { ق: ت، بعده: *عقدة[عقدة[ت]]؟ }\n" + wrap(
            'اطبع("{@حجم(عقدة[ص٦٤])}")'
        )
        _prog, bag, _map = checked(source)
        codes_found = [d.code for d in bag if d.is_error]
        self.assertIn("instantiation-too-deep", codes_found)
        chain = [d for d in bag if d.code == "instantiation-too-deep"][0]
        self.assertLess(len(chain.message), 200, msg=chain.message)

    # -- a rejected «زي» names the real remedy ------------------------------- #

    def test_a_rejected_cast_does_not_suggest_the_cast_itself(self):
        _prog, bag, _map = checked(wrap("خلي ن = ١\nخلي ب = ن زي منطقي"))
        found = [d for d in bag if d.is_error]
        self.assertEqual(["cast-not-allowed"], [d.code for d in found])
        self.assertNotIn("جرّب «زي منطقي»", " ".join(found[0].notes))

    # -- a global function pointer is callable by name ----------------------- #

    def test_a_function_pointer_global_can_be_called_by_name(self):
        extra = "دالة ضعف(ن: ص٦٤): ص٦٤ = ن * ٢\nخلي مشير: دالة(ص٦٤): ص٦٤ = ضعف"
        self.assertClean(wrap('اطبع("{مشير(٤٢)}")', extra))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
