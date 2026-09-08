"""Tests for the shared data model: ``ain.source``, ``ain.diagnostics``,
``ain.ast``, ``ain.types`` and ``ain.program``.

Every layout assertion here is a number the specification states out loud, so
these tests are the executable half of Part 4 §16 and Part 6 §5.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from ain import ast, program as prog, types as T  # noqa: E402
from ain.diagnostics import (  # noqa: E402
    CompileError,
    Diagnostic,
    DiagnosticBag,
    non_exhaustive_match,
    pronoun,
    render,
    suggest,
    type_mismatch,
    unknown_identifier,
)
from ain.source import Span, SourceFile, SourceMap  # noqa: E402


SAMPLE = "دالة ابدأ() {\n    اطبع(\"أهلا يا دنيا\")\n}\n"


# --------------------------------------------------------------------------- #
# source                                                                       #
# --------------------------------------------------------------------------- #


class TestSource(unittest.TestCase):
    def setUp(self) -> None:
        self.smap = SourceMap()
        self.src = self.smap.add("أهلا.عين", SAMPLE)

    def test_line_starts_and_line_col(self) -> None:
        self.assertEqual(self.src.line_count, 4)  # three lines plus the empty tail
        self.assertEqual(self.src.line_col(0), (1, 1))
        self.assertEqual(self.src.line_col(4), (1, 5))
        start = SAMPLE.index("اطبع")
        self.assertEqual(self.src.line_col(start), (2, 5))
        self.assertEqual(self.src.line_text(2), '    اطبع("أهلا يا دنيا")')

    def test_offset_of_is_the_inverse(self) -> None:
        for offset in range(len(SAMPLE)):
            line, col = self.src.line_col(offset)
            self.assertEqual(self.src.offset_of(line, col), offset)

    def test_crlf_is_not_part_of_the_line(self) -> None:
        src = SourceMap().add("x.عين", "أ\r\nب\r\n")
        self.assertEqual(src.line_text(1), "أ")
        self.assertEqual(src.line_text(2), "ب")

    def test_span_helpers(self) -> None:
        a = Span(0, 5, 9)
        b = Span(0, 20, 24)
        self.assertEqual(a.to(b), Span(0, 5, 24))
        self.assertEqual(len(a), 4)
        self.assertEqual(a.at_start(), Span(0, 5, 5))
        self.assertTrue(a.contains(5))
        self.assertFalse(a.contains(9))
        with self.assertRaises(ValueError):
            Span(0, 9, 5)
        with self.assertRaises(ValueError):
            a.to(Span(1, 0, 1))

    def test_source_map_registry(self) -> None:
        self.assertIs(self.smap.file(0), self.src)
        self.assertIs(self.smap.by_path("أهلا.عين"), self.src)
        span = Span(self.src.file_id, SAMPLE.index("اطبع"), SAMPLE.index("اطبع") + 4)
        self.assertEqual(self.smap.text_of(span), "اطبع")
        self.assertEqual(self.smap.location(span), ("أهلا.عين", 2, 5))
        self.assertEqual(self.smap.format_location(span), "أهلا.عين:2:5")
        self.assertEqual(self.smap.format_location(None), "<مفيش موضع>")

    def test_bom_is_stripped_at_registration(self) -> None:
        src = SourceMap().add("b.عين", "﻿دالة")
        self.assertEqual(src.text, "دالة")
        self.assertEqual(src.line_col(0), (1, 1))

    def test_module_path_for(self) -> None:
        self.assertEqual(SourceMap.module_path_for(".", os.path.join("نظام", "ملفات.عين")), "نظام.ملفات")
        self.assertEqual(SourceMap.module_path_for(".", "ابدأ.ain"), "ابدأ")


# --------------------------------------------------------------------------- #
# diagnostics                                                                  #
# --------------------------------------------------------------------------- #


class TestDiagnostics(unittest.TestCase):
    def setUp(self) -> None:
        self.smap = SourceMap()
        self.src = self.smap.add("أهلا.عين", SAMPLE)

    def test_render_has_location_message_source_and_caret(self) -> None:
        start = SAMPLE.index("اطبع")
        span = Span(0, start, start + 4)
        text = render(unknown_identifier("اطبع", span, ["اطبع_خطأ", "اكتب"]), self.smap)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("أهلا.عين:2:5: خطأ:"))
        self.assertIn("«اطبع»", lines[0])
        self.assertIn('اطبع("أهلا يا دنيا")', lines[1])
        self.assertTrue(lines[1].startswith("2 | "), lines[1])
        self.assertTrue(lines[2].startswith("  | "), lines[2])
        self.assertEqual(lines[2].rstrip()[4:].strip(), "^^^^")
        # the caret sits under the token, counting logical characters
        self.assertEqual(lines[2].index("^"), lines[1].index("اطبع"))
        self.assertIn("ملحوظة", lines[3])

    def test_render_without_a_span(self) -> None:
        text = render(Diagnostic("error", "مفيش «دالة ابدأ()»"), self.smap)
        self.assertEqual(text, "خطأ: مفيش «دالة ابدأ()»")

    def test_bag_counts_and_order(self) -> None:
        bag = DiagnosticBag()
        bag.error("تاني", Span(0, 30, 31))
        bag.error("أول", Span(0, 2, 3))
        bag.warning("تحذير", Span(0, 1, 2))
        self.assertEqual(bag.error_count, 2)
        self.assertEqual(bag.warning_count, 1)
        self.assertTrue(bag.has_errors)
        self.assertEqual([d.message for d in bag.in_source_order()], ["تحذير", "أول", "تاني"])
        with self.assertRaises(CompileError) as ctx:
            bag.raise_if_errors()
        self.assertEqual(ctx.exception.diagnostic.message, "تاني")

    def test_bag_limit(self) -> None:
        bag = DiagnosticBag(limit=2)
        for _ in range(5):
            bag.error("خطأ")
        self.assertEqual(bag.error_count, 2)
        self.assertTrue(bag.truncated)
        self.assertIn("وقفنا عند", bag.render_all(self.smap))

    def test_suggestion_splits_a_leading_waw(self) -> None:
        # Part 2 §6: «س وص» lexes as the identifier وص; suggest «و ص».
        self.assertIn("و ص", suggest("وص", ["و", "ص", "وصل"], limit=3))

    def test_suggestion_offers_the_teh_marbuta_twin(self) -> None:
        self.assertIn("فتحة", suggest("فتحه", ["فتحة", "مفتاح"], limit=3))

    def test_gender_pronoun(self) -> None:
        self.assertEqual(pronoun("قايمة"), "دي")
        self.assertEqual(pronoun("نقطة"), "دي")
        self.assertEqual(pronoun("ملف"), "ده")
        self.assertEqual(pronoun("ص٣٢"), "ده")

    def test_standard_messages_carry_codes(self) -> None:
        span = Span(0, 0, 1)
        self.assertEqual(type_mismatch("ص٣٢", "نص", span).code, "type-mismatch")
        missing = non_exhaustive_match(["مثلث", "نقطة"], span)
        self.assertEqual(missing.code, "non-exhaustive-match")
        self.assertIn("ناقصك: مثلث، نقطة", missing.message)

    def test_the_subset_messages_of_the_rulings(self) -> None:
        from ain.diagnostics import (
            bad_entry_error_type,
            builtin_body_not_allowed,
            no_iterator,
            no_operator_for_type_argument,
            pair_binding_needs_map,
        )

        span = Span(0, 0, 1)
        # Part 6 §2.4, verbatim: «`نقطة` مفيهاش `==` في عين-٠».
        op = no_operator_for_type_argument("نقطة", "==", span)
        self.assertEqual(op.code, "no-operator-for-type-argument")
        self.assertIn("«نقطة» مفيهاش «==» في عين-٠", op.message)
        # Part 4 §10 / Part 6 §2.10: لكل needs بعده(&ده) on a struct.
        self.assertEqual(no_iterator("نقطة", span).code, "no-iterator")
        self.assertIn("بعده", no_iterator("نقطة", span).message)
        self.assertEqual(pair_binding_needs_map(span).code, "pair-binding-needs-map")
        # Part 6 §2.9: @مدمج only inside the shipped library.
        self.assertEqual(builtin_body_not_allowed(span).code, "builtin-body-not-allowed")
        # Part 4 §19: the عين-٠ entry stub can only print نص and prelude errors.
        entry = bad_entry_error_type("مشكلتي", span)
        self.assertEqual(entry.code, "bad-entry-error-type")
        self.assertIn("مشكلة_ذاكرة", " ".join(entry.notes))


# --------------------------------------------------------------------------- #
# ast                                                                          #
# --------------------------------------------------------------------------- #


class TestAst(unittest.TestCase):
    def setUp(self) -> None:
        self.span = Span(0, 0, 1)

    def build(self) -> ast.Module:
        s = self.span
        call = ast.Call(
            s,
            ast.Ident(s, ["اطبع"]),
            [ast.Arg(s, ast.StringLit(s, "أهلا يا دنيا"))],
        )
        body = ast.Block(s, [ast.ExprStmt(s, call)])
        fn = ast.FnDecl(s, "ابدأ", s, body=body)
        return ast.Module(s, "أهلا", [], [fn])

    def test_every_node_has_a_span_first(self) -> None:
        module = self.build()
        for node in ast.walk(module):
            self.assertIsInstance(node.span, Span, type(node).__name__)

    def test_walk_is_preorder_and_complete(self) -> None:
        module = self.build()
        names = [type(n).__name__ for n in ast.walk(module)]
        self.assertEqual(
            names,
            ["Module", "FnDecl", "Block", "ExprStmt", "Call", "Ident", "Arg", "StringLit"],
        )

    def test_dump_is_stable_and_quiet(self) -> None:
        self.assertEqual(
            ast.dump(self.build()),
            "\n".join(
                [
                    "(Module path=أهلا",
                    "  (FnDecl name=ابدأ",
                    "    (Block",
                    "      (ExprStmt",
                    "        (Call",
                    "          (Ident path=اطبع)",
                    "          (Arg",
                    "            (StringLit value=أهلا يا دنيا)))))))",
                ]
            ),
        )

    def test_annotations_are_keyword_only_and_not_children(self) -> None:
        node = ast.IntLit(self.span, 42)
        self.assertIsNone(node.ty)
        self.assertIsNone(node.resolved)
        node.ty = T.S64
        self.assertEqual(ast.children(node), [])
        self.assertNotIn("ty=", ast.dump(node))

    def test_const_decl_is_both_a_decl_and_a_statement(self) -> None:
        node = ast.ConstDecl(self.span, "حد", self.span, ast.IntLit(self.span, 1024))
        self.assertIsInstance(node, ast.Decl)
        self.assertIsInstance(node, ast.Stmt)

    def test_operator_tables_cover_the_token_kinds(self) -> None:
        from ain.tokens import TokenKind

        self.assertIs(ast.BINARY_FROM_TOKEN[TokenKind.PLUS_SAT], ast.BinaryOp.ADD_SAT)
        self.assertIs(ast.UNARY_FROM_TOKEN[TokenKind.KW_MESH], ast.UnaryOp.NOT)
        self.assertIs(ast.ASSIGN_FROM_TOKEN[TokenKind.SHL_EQ], ast.AssignOp.SHL)
        self.assertIs(ast.AssignOp.ADD.binary, ast.BinaryOp.ADD)
        self.assertIsNone(ast.AssignOp.ASSIGN.binary)

    def test_spec_levels_are_the_part_3_section_6_table(self) -> None:
        # Fifteen levels, strictly decreasing binding power, and every named
        # constant is the level the table gives it.
        levels = sorted(ast.SPEC_LEVEL)
        self.assertEqual(levels, list(range(1, 16)))
        powers = [ast.SPEC_LEVEL[n] for n in levels]
        self.assertEqual(powers, sorted(powers, reverse=True))
        self.assertEqual(len(set(powers)), 15)
        self.assertEqual(ast.POSTFIX_PRECEDENCE, ast.SPEC_LEVEL[1])
        self.assertEqual(ast.UNARY_PRECEDENCE, ast.SPEC_LEVEL[2])
        self.assertEqual(ast.CAST_PRECEDENCE, ast.SPEC_LEVEL[3])
        self.assertEqual(ast.RANGE_PRECEDENCE, ast.SPEC_LEVEL[10])
        self.assertEqual(ast.NOT_PRECEDENCE, ast.SPEC_LEVEL[12])
        self.assertEqual(ast.ORELSE_PRECEDENCE, ast.SPEC_LEVEL[15])
        P = ast.BINARY_PRECEDENCE
        by_level = {
            4: (ast.BinaryOp.MUL, ast.BinaryOp.DIV, ast.BinaryOp.REM,
                ast.BinaryOp.MUL_WRAP, ast.BinaryOp.MUL_SAT),
            5: (ast.BinaryOp.ADD, ast.BinaryOp.SUB, ast.BinaryOp.ADD_WRAP,
                ast.BinaryOp.SUB_WRAP, ast.BinaryOp.ADD_SAT, ast.BinaryOp.SUB_SAT),
            6: (ast.BinaryOp.SHL, ast.BinaryOp.SHR),
            7: (ast.BinaryOp.BIT_AND,),
            8: (ast.BinaryOp.BIT_XOR,),
            9: (ast.BinaryOp.BIT_OR,),
            11: (ast.BinaryOp.EQ, ast.BinaryOp.NE, ast.BinaryOp.LT,
                 ast.BinaryOp.GT, ast.BinaryOp.LE, ast.BinaryOp.GE),
            13: (ast.BinaryOp.AND,),
            14: (ast.BinaryOp.OR,),
        }
        for level, ops in by_level.items():
            for op in ops:
                self.assertEqual(P[op], ast.SPEC_LEVEL[level], f"{op.value} @ {level}")
        self.assertEqual(set(P), {op for ops in by_level.values() for op in ops})

    def test_precedence_matches_part_3_section_6(self) -> None:
        P = ast.BINARY_PRECEDENCE
        self.assertGreater(P[ast.BinaryOp.MUL], P[ast.BinaryOp.ADD])
        self.assertGreater(P[ast.BinaryOp.ADD], P[ast.BinaryOp.SHL])
        self.assertGreater(P[ast.BinaryOp.SHL], P[ast.BinaryOp.BIT_AND])
        # the C fix: & binds tighter than ==
        self.assertGreater(P[ast.BinaryOp.BIT_AND], P[ast.BinaryOp.EQ])
        self.assertGreater(P[ast.BinaryOp.BIT_AND], P[ast.BinaryOp.BIT_XOR])
        self.assertGreater(P[ast.BinaryOp.BIT_XOR], P[ast.BinaryOp.BIT_OR])
        self.assertGreater(P[ast.BinaryOp.BIT_OR], ast.RANGE_PRECEDENCE)
        self.assertGreater(ast.RANGE_PRECEDENCE, P[ast.BinaryOp.EQ])
        self.assertGreater(P[ast.BinaryOp.EQ], P[ast.BinaryOp.AND])
        self.assertGreater(P[ast.BinaryOp.AND], P[ast.BinaryOp.OR])
        self.assertGreater(P[ast.BinaryOp.OR], ast.ORELSE_PRECEDENCE)
        self.assertIn(ast.BinaryOp.LT, ast.NON_ASSOCIATIVE)
        # زي binds tighter than arithmetic; the prefix operators tighter still
        self.assertGreater(ast.CAST_PRECEDENCE, P[ast.BinaryOp.MUL])
        self.assertGreater(ast.UNARY_PRECEDENCE, ast.CAST_PRECEDENCE)
        self.assertGreater(ast.POSTFIX_PRECEDENCE, ast.UNARY_PRECEDENCE)

    def test_mesh_binds_just_below_the_comparisons(self) -> None:
        # Part 2 §6 as revised: مش س == ص negates the whole comparison.
        P = ast.BINARY_PRECEDENCE
        self.assertLess(ast.NOT_PRECEDENCE, P[ast.BinaryOp.EQ])
        self.assertGreater(ast.NOT_PRECEDENCE, P[ast.BinaryOp.AND])
        from ain.tokens import TokenKind

        self.assertIs(ast.UNARY_FROM_TOKEN[TokenKind.KW_MESH], ast.UnaryOp.NOT)

    def test_visibility(self) -> None:
        s = self.span
        self.assertIs(ast.FnDecl(s, "ف", s).vis, ast.Visibility.PRIVATE)
        self.assertFalse(ast.Visibility.PRIVATE.is_public)
        self.assertTrue(ast.Visibility.PUBLIC.is_public)
        self.assertTrue(ast.Visibility.READ_ONLY.is_public)
        self.assertTrue(ast.Visibility.PUBLIC.is_writable_outside)
        self.assertFalse(ast.Visibility.READ_ONLY.is_writable_outside)
        self.assertEqual(ast.Visibility.PUBLIC.value, "عام")

    def test_foreach_bind_forms(self) -> None:
        s = self.span
        value = ast.BindTarget(s, "ع")
        index = ast.BindTarget(s, "ي")
        loop = ast.ForEach(s, [value, index], ast.Ident(s, ["س"]), ast.Block(s, []))
        self.assertIs(loop.value_bind, value)
        self.assertIs(loop.index_bind, index)
        pair = ast.ForEach(s, [value, index], ast.Ident(s, ["ق"]), ast.Block(s, []), is_pair=True)
        self.assertIsNone(pair.value_bind)

    def test_block_tail_is_the_value(self) -> None:
        s = self.span
        tail = ast.IntLit(s, 1)
        block = ast.Block(s, [ast.ExprStmt(s, tail)])
        self.assertIs(block.tail, tail)
        self.assertIsNone(ast.Block(s, [ast.Return(s)]).tail)

    def test_byte_string_literal_is_its_own_node(self) -> None:
        # Part 2 §4 and Part 6 §2.1: ب"…" is in عين-٠, type []ثابت بايت, and is
        # not a نص (the bytes need not be valid UTF-8) nor a سي"…" (no NUL).
        s = self.span
        node = ast.ByteStringLit(s, b"\x89PNG")
        self.assertIsInstance(node, ast.Expr)
        self.assertEqual(node.value, b"\x89PNG")
        self.assertNotIsInstance(node, ast.CStringLit)
        self.assertNotIsInstance(node, ast.StringLit)
        self.assertIn("ByteStringLit", ast.dump(node))

    def test_attribute_accessors(self) -> None:
        s = self.span
        attrs = [
            ast.Attribute(s, "تخطيط", s, [ast.Ident(s, ["سي"])]),
            ast.Attribute(s, "محاذاة", s, [ast.IntLit(s, 4096)]),
            ast.Attribute(s, "اسم", s, [ast.StringLit(s, "WriteFile")]),
        ]
        self.assertEqual(ast.find_attr(attrs, "تخطيط").arg_name(), "سي")
        self.assertEqual(ast.find_attr(attrs, "محاذاة").arg_int(), 4096)
        self.assertEqual(ast.find_attr(attrs, "اسم").arg_str(), "WriteFile")
        self.assertTrue(ast.has_attr(attrs, "اسم"))
        self.assertIsNone(ast.find_attr(attrs, "مضغوط"))


# --------------------------------------------------------------------------- #
# types                                                                        #
# --------------------------------------------------------------------------- #


class TestPrimitiveLayout(unittest.TestCase):
    def test_integer_width_and_sign_table(self) -> None:
        table = {
            "ص٨": (8, True), "ص١٦": (16, True), "ص٣٢": (32, True), "ص٦٤": (64, True),
            "ط٨": (8, False), "ط١٦": (16, False), "ط٣٢": (32, False), "ط٦٤": (64, False),
            "مقاس": (64, False), "فرق": (64, True),
        }
        for name, (bits, signed) in table.items():
            t = T.INT_TYPES[name]
            self.assertEqual((t.bits, t.signed), (bits, signed), name)
            self.assertEqual(T.layout(t), (bits // 8, bits // 8), name)
        self.assertIs(T.INT_TYPES["بايت"], T.U8)  # بايت is an alias of ط٨

    def test_size_and_alignment_of_the_primitives(self) -> None:
        self.assertEqual(T.layout(T.BOOL), (1, 1))
        self.assertEqual(T.layout(T.CHAR), (4, 4))
        self.assertEqual(T.layout(T.UNIT), (0, 1))
        self.assertEqual(T.layout(T.STR), (16, 8))
        self.assertEqual(T.layout(T.F32), (4, 4))
        self.assertEqual(T.layout(T.F64), (8, 8))
        self.assertEqual(T.layout(T.SliceType(True, T.S32)), (16, 8))
        self.assertEqual(T.layout(T.PointerType(False, T.U8)), (8, 8))
        self.assertEqual(T.layout(T.RefType(True, T.S64)), (8, 8))

    def test_maqas_and_farq_are_distinct_from_the_64_bit_integers(self) -> None:
        self.assertNotEqual(T.USIZE, T.U64)
        self.assertNotEqual(T.ISIZE, T.S64)
        self.assertEqual(T.USIZE, T.IntType("مقاس", 64, False))

    def test_signedness_helpers(self) -> None:
        self.assertTrue(T.is_signed(T.S32))
        self.assertTrue(T.is_signed(T.ISIZE))
        self.assertFalse(T.is_signed(T.U32))
        self.assertFalse(T.is_signed(T.USIZE))
        self.assertFalse(T.is_signed(T.F64))
        self.assertTrue(T.is_integer(T.USIZE))
        self.assertTrue(T.is_float(T.F32))

    def test_int_range_checks(self) -> None:
        self.assertTrue(T.U8.fits(255))
        self.assertFalse(T.U8.fits(256))
        self.assertFalse(T.U8.fits(-1))
        self.assertTrue(T.S8.fits(-128))
        self.assertFalse(T.S8.fits(128))
        self.assertTrue(T.U64.fits(18446744073709551615))

    def test_untyped_literals_default(self) -> None:
        self.assertTrue(T.is_untyped(T.UNTYPED_INT))
        self.assertEqual(T.default_type(T.UNTYPED_INT), T.S64)
        self.assertEqual(T.default_type(T.UNTYPED_FLOAT), T.F64)
        self.assertEqual(T.default_type(T.S32), T.S32)


class TestCompositeLayout(unittest.TestCase):
    def test_arrays(self) -> None:
        self.assertEqual(T.layout(T.ArrayType(5, T.S32)), (20, 4))
        # Part 5 §16: @حجم([٣][٣]ص٣٢) == 36
        self.assertEqual(T.size_of(T.ArrayType(3, T.ArrayType(3, T.S32))), 36)

    def test_optionals(self) -> None:
        # Part 4 §17: ص٣٢؟ is 8 bytes, so it fits one register.
        self.assertEqual(T.layout(T.OptionalType(T.S32)), (8, 4))
        # Part 5 §11: مقاس؟ is a tag byte plus the value.
        self.assertEqual(T.layout(T.OptionalType(T.USIZE)), (16, 8))
        self.assertEqual(T.optional_payload_offset(T.USIZE), 8)
        self.assertEqual(T.layout(T.OptionalType(T.U8)), (2, 1))

    def test_pointer_like_optionals_use_the_niche(self) -> None:
        # Part 4 §1.2 and Part 5 §11: «نص؟ و *ت؟ cost nothing extra».
        for inner in (
            T.PointerType(False, T.U8),
            T.RefType(True, T.S64),
            T.SliceType(True, T.U8),
            T.STR,
            T.FnPtrType(T.FnType((), T.UNIT)),
        ):
            opt = T.OptionalType(inner)
            self.assertTrue(T.optional_is_niche(opt), inner.key())
            self.assertEqual(T.layout(opt), T.layout(inner), inner.key())
            self.assertEqual(T.optional_payload_offset(inner), 0)
        self.assertFalse(T.optional_is_niche(T.OptionalType(T.S32)))

    def test_only_the_first_question_mark_uses_the_niche(self) -> None:
        # Part 4 §1.2: (*ت؟)؟ and every further level use the tag layout, so
        # قاموس[م، ت؟].جيب returning ت؟؟ is representable.
        once = T.OptionalType(T.PointerType(False, T.U8))
        twice = T.OptionalType(once)
        self.assertTrue(T.optional_is_niche(once))
        self.assertFalse(T.optional_is_niche(twice))
        self.assertEqual(T.layout(once), (8, 8))
        self.assertEqual(T.layout(twice), (16, 8))

    def test_results(self) -> None:
        # {ط٨ tag، union{ت, غ}}
        self.assertEqual(T.layout(T.ResultType(T.UNIT, T.U32)), (8, 4))
        self.assertEqual(T.result_payload_offset(T.UNIT, T.U32), 4)
        self.assertEqual(T.layout(T.ResultType(T.UNIT, T.UNIT)), (1, 1))
        self.assertEqual(T.layout(T.ResultType(T.STR, T.U8)), (24, 8))

    def test_c_struct_layout(self) -> None:
        # Part 5 §15: @حجم(رأس_رزمة) == 8 and @إزاحة(رأس_رزمة، فحص) == 4
        fields = [
            T.FieldInfo("نوع_الرزمة", T.U16),
            T.FieldInfo("طول", T.U16),
            T.FieldInfo("فحص", T.U32),
        ]
        size, align = T.compute_struct_layout(fields, T.LayoutAttrs(layout="سي"))
        self.assertEqual((size, align), (8, 4))
        self.assertEqual([f.offset for f in fields], [0, 2, 4])

    def test_tail_padding_is_kept(self) -> None:
        fields = [T.FieldInfo("أ", T.U8), T.FieldInfo("ب", T.U32)]
        self.assertEqual(T.compute_struct_layout(fields, T.LayoutAttrs()), (8, 4))
        self.assertEqual([f.offset for f in fields], [0, 4])

    def test_packed_and_aligned(self) -> None:
        fields = [T.FieldInfo("أ", T.U8), T.FieldInfo("ب", T.U32)]
        self.assertEqual(T.compute_struct_layout(fields, T.LayoutAttrs(packed=True)), (5, 1))
        self.assertEqual([f.offset for f in fields], [0, 1])
        fields = [T.FieldInfo("أ", T.U8)]
        self.assertEqual(T.compute_struct_layout(fields, T.LayoutAttrs(align=4096)), (4096, 4096))

    def test_transparent_newtype(self) -> None:
        fields = [T.FieldInfo("جوه", T.U32)]
        self.assertEqual(T.compute_struct_layout(fields, T.LayoutAttrs(layout="شفاف")), (4, 4))
        self.assertEqual(fields[0].offset, 0)

    def test_tagged_union_layout(self) -> None:
        variants = [
            T.VariantInfo("دايرة", 0, [T.FieldInfo("نق", T.F64)]),
            T.VariantInfo("مستطيل", 1, [T.FieldInfo("عرض", T.F64), T.FieldInfo("ارتفاع", T.F64)]),
            T.VariantInfo("نقطة", 2),
        ]
        tag, payload_offset, size, align = T.compute_union_layout(variants, T.LayoutAttrs())
        self.assertIs(tag, T.U8)  # Part 6 §5: ط٨ unless @تمثيل
        self.assertEqual((payload_offset, size, align), (8, 24, 8))
        # payload field offsets are absolute
        self.assertEqual([f.offset for f in variants[1].fields], [8, 16])

    def test_payload_less_union_is_just_its_tag(self) -> None:
        variants = [T.VariantInfo("أحمر", 1), T.VariantInfo("أخضر", 2), T.VariantInfo("أزرق", 4)]
        tag, _, size, align = T.compute_union_layout(variants, T.LayoutAttrs())
        self.assertIs(tag, T.U8)
        self.assertEqual((size, align), (1, 1))

    def test_explicit_c_layout_widens_the_tag(self) -> None:
        variants = [T.VariantInfo("أ", 0, [T.FieldInfo("س", T.U8)]), T.VariantInfo("ب", 1)]
        tag, offset, size, align = T.compute_union_layout(variants, T.LayoutAttrs(layout="سي"))
        self.assertIs(tag, T.U32)
        self.assertEqual((offset, size, align), (4, 8, 4))

    def test_repr_attribute_forces_the_tag_width(self) -> None:
        variants = [T.VariantInfo("أ", 0), T.VariantInfo("ب", 1)]
        tag, _, size, _ = T.compute_union_layout(variants, T.LayoutAttrs(repr_int=T.U32))
        self.assertIs(tag, T.U32)
        self.assertEqual(size, 4)

    def test_tag_widens_when_the_values_demand_it(self) -> None:
        self.assertIs(T.smallest_uint_for(255), T.U8)
        self.assertIs(T.smallest_uint_for(256), T.U16)
        self.assertIs(T.smallest_uint_for(1 << 20), T.U32)
        self.assertIs(T.smallest_uint_for(1 << 40), T.U64)

    def test_a_negative_explicit_tag_forces_a_signed_tag(self) -> None:
        # Part 4 §6: "a negative value forces a signed tag type".
        self.assertIs(T.smallest_int_for(0, 255), T.U8)
        self.assertIs(T.smallest_int_for(-1, 1), T.S8)
        self.assertIs(T.smallest_int_for(-1, 200), T.S16)
        variants = [T.VariantInfo("مفيش_ملف", -1), T.VariantInfo("تمام", 0)]
        tag, _, size, _ = T.compute_union_layout(variants, T.LayoutAttrs())
        self.assertIs(tag, T.S8)
        self.assertEqual(size, 1)

    def test_an_unannotated_union_keeps_its_narrow_tag(self) -> None:
        # Part 4 §16 "Decision (stage 0)": the default C layout of structs does
        # not widen a union's tag; only a written-out @تخطيط(سي) does.
        variants = [T.VariantInfo("أ", 0, [T.FieldInfo("س", T.U8)]), T.VariantInfo("ب", 1)]
        tag, offset, size, align = T.compute_union_layout(variants, T.LayoutAttrs())
        self.assertIs(tag, T.U8)
        self.assertEqual((offset, size, align), (1, 2, 1))
        # ...and the tag of ت؟ / ت والا غ is ط٨ whatever happens.
        self.assertIs(T.TAG_TYPE, T.U8)

    def test_layout_of_an_unlaid_aggregate_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            T.layout(T.StructType("نقطة"))


class TestTypeIdentityAndGenerics(unittest.TestCase):
    def test_keys_are_identity(self) -> None:
        self.assertEqual(T.type_key(T.PointerType(True, T.U8)), "*ثابت بايت".replace("بايت", "ط٨"))
        self.assertEqual(T.type_key(T.SliceType(False, T.S32)), "[]ص٣٢")
        self.assertEqual(T.type_key(T.ArrayType(5, T.S32)), "[5]ص٣٢")
        self.assertEqual(T.type_key(T.OptionalType(T.S32)), "ص٣٢؟")
        self.assertEqual(T.type_key(T.ResultType(T.UNIT, T.U32)), "نتيجة[فاضي،ط٣٢]")
        self.assertEqual(T.type_key(T.StructType("قايمة", "", (T.STR,))), "قايمة[نص]")
        self.assertEqual(T.type_key(T.FnPtrType(T.FnType((T.S64,), T.S64))), "دالة(ص٦٤):ص٦٤")

    def test_equal_keys_mean_equal_types(self) -> None:
        a = T.StructType("قايمة", "قايمة", (T.STR,))
        b = T.StructType("قايمة", "قايمة", (T.STR,))
        c = T.StructType("قايمة", "قايمة", (T.S32,))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len({a, b, c}), 2)  # hashable, deduplicating

    def test_mangling(self) -> None:
        # Part 1 §6 / Part 7: every constructor is «جديد», never «جديدة».
        self.assertEqual(T.mangle("قايمة", "جديد", [T.STR]), "قايمة.جديد$نص")
        self.assertEqual(T.mangle("", "ابدأ"), "ابدأ")
        self.assertEqual(T.mangle("م", "ف", [T.StructType("قايمة", "", (T.STR,))]), "م.ف$قايمة[نص]")

    def test_ascii_symbol_is_stable(self) -> None:
        self.assertEqual(T.ascii_symbol("WriteFile"), "WriteFile")
        arabic = T.ascii_symbol("قايمة.جديد$نص")
        self.assertTrue(arabic.isascii())
        self.assertEqual(arabic, T.ascii_symbol("قايمة.جديد$نص"))
        self.assertNotEqual(arabic, T.ascii_symbol("قايمة.جديد$ص٣٢"))
        # The stage-1 compiler hashes export names too (أنواع.رمز_لاتيني), and
        # the two must agree or one exported symbol would have two names.  This
        # pins the shared answer: FNV-1a over the UTF-8 bytes, 16 lowercase hex
        # digits.  Verified against the عين implementation by running both.
        self.assertEqual(arabic, "ain_44afccdbce5fa772")

    def test_unify_outermost_structure(self) -> None:
        t = T.TypeVar("ت")
        self.assertEqual(T.unify(t, T.S32), {"ت": T.S32})
        self.assertEqual(T.unify(T.SliceType(True, t), T.SliceType(True, T.S32)), {"ت": T.S32})
        self.assertIsNone(T.unify(T.SliceType(True, t), T.SliceType(False, T.S32)))
        self.assertEqual(
            T.unify(T.StructType("قايمة", "", (t,)), T.StructType("قايمة", "", (T.STR,))),
            {"ت": T.STR},
        )
        self.assertIsNone(T.unify(T.StructType("قاموس", "", (t,)), T.StructType("قايمة", "", (T.STR,))))

    def test_unify_is_consistent_across_arguments(self) -> None:
        t = T.TypeVar("ت")
        subst = T.unify(t, T.S32)
        assert subst is not None
        self.assertEqual(T.unify(t, T.S32, subst), {"ت": T.S32})
        self.assertIsNone(T.unify(t, T.STR, subst))

    def test_unify_defaults_untyped_literals(self) -> None:
        t = T.TypeVar("ت")
        self.assertEqual(T.unify(t, T.UNTYPED_INT), {"ت": T.S64})
        # once ت is pinned by a real argument, a literal still matches
        self.assertEqual(T.unify(t, T.UNTYPED_INT, {"ت": T.S32}), {"ت": T.S32})
        self.assertIsNone(T.unify(t, T.UNTYPED_INT, {"ت": T.STR}))

    def test_substitute(self) -> None:
        t = T.TypeVar("ت")
        self.assertEqual(T.substitute(T.OptionalType(T.PointerType(False, t)), {"ت": T.S32}),
                         T.OptionalType(T.PointerType(False, T.S32)))
        self.assertEqual(T.substitute(T.S32, {"ت": T.STR}), T.S32)
        instance = T.substitute(T.StructType("قايمة", "قايمة", (t,)), {"ت": T.STR})
        self.assertEqual(instance.key(), "قايمة.قايمة[نص]")
        self.assertFalse(instance.laid_out)

    def test_typevar_detection(self) -> None:
        t = T.TypeVar("ت")
        self.assertTrue(T.contains_typevar(T.SliceType(True, t)))
        self.assertFalse(T.contains_typevar(T.SliceType(True, T.S32)))
        self.assertEqual(T.typevars_of(T.ResultType(t, T.TypeVar("غ"))), {"ت", "غ"})


class TestAbiHelpers(unittest.TestCase):
    def test_pointer_like(self) -> None:
        # Part 4 §1.2: pointers, references, slices, نص and function pointers.
        self.assertTrue(T.is_pointer_like(T.PointerType(False, T.U8)))
        self.assertTrue(T.is_pointer_like(T.SliceType(True, T.U8)))
        self.assertTrue(T.is_pointer_like(T.STR))
        self.assertTrue(T.is_pointer_like(T.RefType(True, T.S64)))
        self.assertTrue(T.is_pointer_like(T.FnPtrType(T.FnType((), T.UNIT))))
        self.assertFalse(T.is_pointer_like(T.S64))
        self.assertFalse(T.is_pointer_like(T.ArrayType(2, T.U8)))

    def test_indirect_passing(self) -> None:
        self.assertFalse(T.passes_indirect(T.S64))
        self.assertFalse(T.passes_indirect(T.STR))  # 16 bytes, two x registers
        self.assertTrue(T.passes_indirect(T.ArrayType(5, T.S32)))  # 20 bytes
        self.assertFalse(T.passes_indirect(T.ArrayType(4, T.F64)))  # an HFA

    def test_hfa(self) -> None:
        self.assertEqual(T.hfa_members(T.ArrayType(3, T.F64)), 3)
        self.assertIsNone(T.hfa_members(T.ArrayType(5, T.F64)))  # more than four
        self.assertIsNone(T.hfa_members(T.ArrayType(3, T.S32)))

    def test_ffi_safety(self) -> None:
        self.assertTrue(T.is_ffi_safe(T.U32))
        self.assertTrue(T.is_ffi_safe(T.PointerType(True, T.U8)))
        self.assertTrue(T.is_ffi_safe(T.OptionalType(T.PointerType(False, T.UNIT))))
        self.assertFalse(T.is_ffi_safe(T.STR))
        self.assertFalse(T.is_ffi_safe(T.SliceType(True, T.U8)))
        self.assertFalse(T.is_ffi_safe(T.RefType(True, T.S32)))
        self.assertFalse(T.is_ffi_safe(T.OptionalType(T.S32)))


class TestBuiltinTable(unittest.TestCase):
    def test_builtin_names_are_keyed_by_the_normalized_spelling(self) -> None:
        from ain.tokens import normalize_identifier

        self.assertIs(T.BUILTIN_TYPES[normalize_identifier("ص٣٢")], T.S32)
        self.assertIs(T.BUILTIN_TYPES["ص32"], T.S32)
        self.assertIs(T.BUILTIN_TYPES[normalize_identifier("بايت")], T.U8)
        self.assertIs(T.BUILTIN_TYPES[normalize_identifier("مقاس")], T.USIZE)
        self.assertIs(T.BUILTIN_TYPES[normalize_identifier("فاضي")], T.UNIT)

    def test_the_universe_scope_is_exactly_part_2_section_9_4(self) -> None:
        from ain.tokens import is_reserved, normalize_identifier

        expected = {
            "ص٨", "ص١٦", "ص٣٢", "ص٦٤", "ط٨", "ط١٦", "ط٣٢", "ط٦٤",
            "مقاس", "فرق", "بايت", "ع٣٢", "ع٦٤", "منطقي", "حرف", "نص", "فاضي",
        }
        self.assertEqual(set(T.BUILTIN_TYPES), {normalize_identifier(n) for n in expected})
        # ص١٢٨/ط١٢٨ are reserved names for stage 1, not types yet.
        for name in ("ص١٢٨", "ط١٢٨"):
            self.assertIn(normalize_identifier(name), T.STAGE1_TYPE_NAMES)
            self.assertNotIn(normalize_identifier(name), T.BUILTIN_TYPES)
        # None of the universe-scope names is a keyword: all are shadowable.
        for name in list(T.BUILTIN_TYPES) + list(T.PRELUDE_NAMES):
            self.assertFalse(is_reserved(name), name)

    def test_prelude_names_and_what_of_them_is_in_ain0(self) -> None:
        from ain.tokens import normalize_identifier

        expected = (
            "اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة مشكلة_ذاكرة "
            "فيض ترتيب مدى قايمة قاموس مسودة مخصص نظام ذاكرة"
        ).split()
        self.assertEqual(
            list(T.PRELUDE_NAMES), [normalize_identifier(n) for n in expected]
        )
        for name in ("اطبع", "أكيد", "نتيجة", "مشكلة_ذاكرة", "فيض", "قايمة", "قاموس"):
            self.assertTrue(T.PRELUDE_NAMES[normalize_identifier(name)], name)
        for name in ("ترتيب", "مدى"):  # pre-declared, stage 1
            self.assertFalse(T.PRELUDE_NAMES[normalize_identifier(name)], name)


# --------------------------------------------------------------------------- #
# program                                                                      #
# --------------------------------------------------------------------------- #


class TestProgram(unittest.TestCase):
    def test_string_table_interns(self) -> None:
        table = prog.StringTable()
        first = table.intern("أهلا")
        self.assertEqual(table.intern("أهلا"), first)
        second = table.intern_c("أهلا")
        self.assertNotEqual(first, second)  # the NUL makes it a different blob
        self.assertEqual(table[first].data, "أهلا".encode("utf-8"))
        self.assertTrue(table[second].data.endswith(b"\0"))
        self.assertEqual(len(table), 2)
        self.assertEqual(table[first].symbol, "نص$0")

    def test_imports_view_matches_the_pe_writer(self) -> None:
        p = prog.Program()
        sig = T.FnType((T.U32,), T.S32)
        p.externs.append(prog.ExternFn("و.اكتب", "kernel32", "WriteFile", sig))
        p.externs.append(prog.ExternFn("و.اطلع", "kernel32.dll", "ExitProcess", sig))
        self.assertEqual(p.imports(), {"kernel32.dll": ["WriteFile", "ExitProcess"]})
        self.assertEqual(p.externs[0].import_symbol, "__imp_WriteFile")

    def test_exports_view(self) -> None:
        p = prog.Program()
        fn = prog.FnInstance("م.اجمع", "م", "اجمع", T.FnType((), T.S32), None,
                             is_export=True, export_name="ain_add")
        p.functions.append(fn)
        self.assertEqual(p.exports(), [("ain_add", "م.اجمع")])

    def test_invariants_catch_a_missing_entry_and_a_duplicate_symbol(self) -> None:
        p = prog.Program()
        body = ast.Block(Span(0, 0, 1), [])
        for _ in range(2):
            p.functions.append(
                prog.FnInstance("م.ف", "م", "ف", T.FnType((), T.UNIT), None, body=body)
            )
        problems = p.check_invariants()
        self.assertTrue(any("duplicate" in msg for msg in problems))
        self.assertIn("no entry function", problems)

    def test_local_slots_and_temporaries(self) -> None:
        fn = prog.FnInstance("م.ف", "م", "ف", T.FnType((T.S32,), T.UNIT), None)
        param = prog.LocalSlot(0, "ن", T.S32, is_param=True)
        fn.params.append(param)
        fn.locals.append(param)
        temp = fn.new_temp(T.STR)
        self.assertEqual(temp.index, 1)
        self.assertTrue(temp.is_temp)
        self.assertEqual(temp.size, 16)
        self.assertIsNone(temp.offset)  # the code generator fills this in

    def test_trap_table(self) -> None:
        table = prog.TrapTable()
        site = table.add(prog.TrapKind.INDEX_OUT_OF_BOUNDS, Span(0, 3, 7))
        self.assertEqual(site.trap_id, 0)
        self.assertEqual(len(table), 1)
        self.assertEqual(table.add(prog.TrapKind.PANIC).trap_id, 1)

    def test_trap_routine_matches_part_4_section_2_1(self) -> None:
        # One routine named __ain_trap; brk #0xA1A only under a debugger (and
        # deliberately outside the 0xF000-0xF0FF Windows reserves); exit code 3.
        self.assertEqual(prog.TRAP_STUB_SYMBOL, "__ain_trap")
        self.assertTrue(prog.TRAP_STUB_SYMBOL.isascii())
        self.assertEqual(prog.TRAP_BRK_IMM, 0xA1A)
        self.assertFalse(0xF000 <= prog.TRAP_BRK_IMM <= 0xF0FF)
        self.assertEqual(prog.TRAP_EXIT_CODE, 3)

    def test_every_trap_of_part_4_section_2_1_has_a_kind(self) -> None:
        for name in (
            "OVERFLOW", "DIVIDE_BY_ZERO", "DIVIDE_OVERFLOW", "SHIFT_OUT_OF_RANGE",
            "INDEX_OUT_OF_BOUNDS", "SLICE_OUT_OF_RANGE", "NULL_POINTER",
            "UNWRAP_NONE", "UNWRAP_ERROR", "ASSERT", "PANIC",
            "NARROW", "FLOAT_TO_INT", "INT_TO_CHAR", "NO_MATCH", "UNREACHABLE",
        ):
            self.assertIn(name, prog.TrapKind.__members__, name)

    def test_entry_kinds_and_the_ain0_error_types(self) -> None:
        # Part 4 §19 "Decision (stage 0)": the عين-٠ stub prints نص and the
        # prelude error types, and nothing else.
        self.assertEqual(prog.ENTRY_ERROR_TYPES, {"نص", "مشكلة_ذاكرة", "مشكلة_ملف"})
        self.assertIn(T.STR.key(), prog.ENTRY_ERROR_TYPES)
        body = ast.Block(Span(0, 0, 1), [])
        ret = T.ResultType(T.UNIT, T.STR)
        entry = prog.FnInstance("ابدأ", "", "ابدأ", T.FnType((), ret), None, body=body,
                                is_entry=True)
        p = prog.Program(functions=[entry], entry=entry, entry_kind=prog.EntryKind.RESULT)
        self.assertTrue(any("entry_error_ty" in msg for msg in p.check_invariants()))
        p.entry_error_ty = T.STR
        self.assertEqual(p.check_invariants(), [])
        p.entry_error_ty = T.StructType("مشكلتي", "م")
        self.assertTrue(any("cannot print" in msg for msg in p.check_invariants()))

    def test_entry_error_ok_matches_a_prelude_error_by_name(self) -> None:
        # Regression: ``مشكلة_ذاكرة`` is declared in ``نواة`` and ``مشكلة_ملف`` in
        # ``نظام.ملفات``, so ``Type.key()`` carries the module while ruling 12
        # names the type the way the programmer writes it.
        self.assertTrue(prog.entry_error_ok(T.STR))
        memory = T.UnionType("مشكلة_ذاكرة", module="نواة")
        self.assertEqual(memory.key(), "نواة.مشكلة_ذاكرة")
        self.assertNotIn(memory.key(), prog.ENTRY_ERROR_TYPES)
        self.assertTrue(prog.entry_error_ok(memory))
        files = T.UnionType("مشكلة_ملف", module="نظام.ملفات")
        self.assertTrue(prog.entry_error_ok(files))
        self.assertFalse(prog.entry_error_ok(T.UnionType("مشكلتي", module="س")))
        self.assertFalse(prog.entry_error_ok(T.S32))

    def test_const_values_know_their_size(self) -> None:
        self.assertEqual(prog.ConstInt(T.S32, 7).byte_size, 4)
        self.assertEqual(prog.ConstStr(T.STR, 0, 4).byte_size, 16)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
