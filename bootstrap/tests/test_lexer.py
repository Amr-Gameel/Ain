"""Tests for ``ain.lexer``: Part 2 of the specification, end to end.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v

The last case in this file lexes every golden program under ``tests/programs``
and asserts that the corpus is lexically clean.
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

from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex, lex_fragment  # noqa: E402
from ain.source import SourceFile, SourceMap  # noqa: E402
from ain.tokens import (  # noqa: E402
    CONTINUES_LINE,
    CONTINUES_PREVIOUS_LINE,
    KEYWORDS,
    InterpHole,
    Token,
    TokenKind,
)

PROGRAMS = os.path.join(HERE, "programs")

#: Every keyword kind the *word* scanner can produce on its own.  The two
#: merged tokens and the contextual ``على`` are excluded: they never come out of
#: :func:`ain.tokens.keyword_lookup`.
PLAIN_KEYWORD_KINDS = [
    kind
    for kind in TokenKind
    if kind.category == "keyword"
    and kind not in (TokenKind.WHILE, TokenKind.UNSAFE, TokenKind.KW_3ALA)
]


class LexerCase(unittest.TestCase):
    """Base class: lex a snippet and assert on the result."""

    def lex(self, text: str, path: str = "اختبار.عين") -> tuple[list[Token], DiagnosticBag, SourceMap]:
        source_map = SourceMap()
        source = source_map.add(path, text)
        bag = DiagnosticBag()
        tokens = lex(source, bag)
        self.check_invariants(tokens, source.text, source.file_id)
        return tokens, bag, source_map

    def clean(self, text: str) -> list[Token]:
        """Lex ``text``, assert no diagnostics at all, return the tokens."""
        tokens, bag, source_map = self.lex(text)
        self.assertEqual(
            bag.diagnostics, [], msg=bag.render_all(source_map) if bag else ""
        )
        return tokens

    def kinds(self, text: str) -> list[TokenKind]:
        """Kinds of ``text``'s tokens, ``EOF`` dropped."""
        return [token.kind for token in self.clean(text)[:-1]]

    def one(self, text: str) -> Token:
        """The single token ``text`` must lex to."""
        tokens = self.clean(text)
        self.assertEqual(len(tokens), 2, msg=f"{text!r} -> {tokens}")
        return tokens[0]

    def codes(self, text: str) -> list[str]:
        _, bag, _ = self.lex(text)
        return bag.codes()

    def check_invariants(self, tokens: list[Token], text: str, file_id: int) -> None:
        """The guarantees of ARCHITECTURE §3.1 items 1-2, on every token list."""
        self.assertTrue(tokens, "the token list is never empty")
        self.assertIs(tokens[-1].kind, TokenKind.EOF)
        self.assertEqual(
            [t.kind for t in tokens].count(TokenKind.EOF), 1, "exactly one EOF"
        )
        self.assertEqual(tokens[-1].span.start, tokens[-1].span.end)
        previous = 0
        for token in tokens:
            self.assertEqual(token.span.file_id, file_id)
            self.assertGreaterEqual(token.span.start, previous)
            self.assertLessEqual(token.span.end, len(text))
            self.assertEqual(text[token.span.start : token.span.end], token.text)
            previous = token.span.start
        for first, second in zip(tokens, tokens[1:]):
            self.assertFalse(
                first.kind is TokenKind.NEWLINE and second.kind is TokenKind.NEWLINE,
                "never two NEWLINE tokens in a row",
            )


# --------------------------------------------------------------------------- #
# Structure: EOF, spans, BOM, shebang                                          #
# --------------------------------------------------------------------------- #


class TestStructure(LexerCase):
    def test_empty_file_is_just_eof(self) -> None:
        tokens = self.clean("")
        self.assertEqual(len(tokens), 1)
        self.assertIs(tokens[0].kind, TokenKind.EOF)
        self.assertEqual(tokens[0].span.start, 0)

    def test_eof_span_is_empty_at_end_of_text(self) -> None:
        text = "خلي س = ٥\n"
        tokens = self.clean(text)
        self.assertEqual(tokens[-1].span.start, len(text))
        self.assertEqual(tokens[-1].span.end, len(text))

    def test_token_text_is_the_original_spelling(self) -> None:
        token = self.one("رجع")
        self.assertIs(token.kind, TokenKind.KW_RAGGA3)
        self.assertEqual(token.text, "رجع")
        self.assertEqual(TokenKind.KW_RAGGA3.text, "رجّع")  # canonical, unchanged

    def test_ident_value_is_the_folded_key(self) -> None:
        token = self.one("ص٣٢")
        self.assertIs(token.kind, TokenKind.IDENT)
        self.assertEqual(token.text, "ص٣٢")
        self.assertEqual(token.value, "ص32")
        self.assertEqual(token.key, "ص32")

    def test_source_map_strips_the_bom(self) -> None:
        tokens = self.clean("﻿خلي س = ٥")
        self.assertIs(tokens[0].kind, TokenKind.KW_KHALLI)
        self.assertEqual(tokens[0].span.start, 0)

    def test_lexer_skips_a_bom_defensively(self) -> None:
        # A SourceFile built by hand keeps its BOM; the lexer ignores it anyway.
        source = SourceFile(path="ب.عين", text="﻿خلي س = ٥")
        bag = DiagnosticBag()
        tokens = lex(source, bag)
        self.assertEqual(bag.diagnostics, [])
        self.assertIs(tokens[0].kind, TokenKind.KW_KHALLI)
        self.assertEqual(tokens[0].span.start, 1)

    def test_bom_in_the_middle_is_rejected(self) -> None:
        self.assertEqual(self.codes("أ\ufeffب"), ["rejected-code-point"])

    def test_shebang_first_line_is_ignored(self) -> None:
        tokens = self.clean("#!/usr/bin/env عين\nخلي س = ٥\n")
        self.assertIs(tokens[0].kind, TokenKind.KW_KHALLI)

    def test_hash_is_not_a_comment_elsewhere(self) -> None:
        self.assertEqual(self.codes("خلي س = ٥ # تعليق"), ["lex"])

    def test_comments_produce_no_tokens(self) -> None:
        self.assertEqual(
            self.kinds("// سطر\n/// وثيقة\n//! ملف\n/* كتلة /* متداخلة */ */ س"),
            [TokenKind.IDENT],
        )

    def test_unterminated_block_comment(self) -> None:
        self.assertEqual(self.codes("/* أ /* ب */"), ["unterminated"])


# --------------------------------------------------------------------------- #
# Keywords (Part 2 §9) and normalization (§2.1)                                #
# --------------------------------------------------------------------------- #


class TestKeywords(LexerCase):
    def test_every_canonical_keyword_spelling(self) -> None:
        for kind in PLAIN_KEYWORD_KINDS:
            with self.subTest(keyword=kind.text):
                self.assertIs(self.one(kind.text).kind, kind)

    def test_every_folded_keyword_spelling(self) -> None:
        for folded, kind in KEYWORDS.items():
            with self.subTest(folded=folded):
                self.assertIs(self.one(folded).kind, kind)

    def test_shadda_and_hamza_and_alef_maqsura_variants(self) -> None:
        variants = {
            "رجّع": TokenKind.KW_RAGGA3,   # shadda
            "رجع": TokenKind.KW_RAGGA3,
            "كمّل": TokenKind.KW_KAMMEL,
            "كمل": TokenKind.KW_KAMMEL,
            "طبّق": TokenKind.KW_TABBA2,
            "طبق": TokenKind.KW_TABBA2,
            "يبقى": TokenKind.KW_YEB2A,    # ى -> ي
            "يبقي": TokenKind.KW_YEB2A,
            "وإلا": TokenKind.KW_WALLA,    # hamza carrier
            "والا": TokenKind.KW_WALLA,
            "ولا": TokenKind.KW_WALLA,     # alias
            "أو": TokenKind.KW_AW,
            "او": TokenKind.KW_AW,
            "أي": TokenKind.KW_AYY,
            "اي": TokenKind.KW_AYY,
            "مافيش": TokenKind.KW_MAFISH,  # alias
            "مفيش": TokenKind.KW_MAFISH,
            "برا": TokenKind.KW_BARRA,     # alias
            "بره": TokenKind.KW_BARRA,
            "برة": TokenKind.KW_BARRA,     # final ة tried as ه
            "دالة": TokenKind.KW_DALA,
            "داله": TokenKind.KW_DALA,     # final ه tried as ة
            "صفة": TokenKind.KW_SIFA,
            "صفه": TokenKind.KW_SIFA,
            "فية": TokenKind.KW_FIH,
            "فيه": TokenKind.KW_FIH,
            "اخرج": TokenKind.KW_OKHROG,
            "أخرج": TokenKind.KW_OKHROG,
            "ياخد": TokenKind.KW_YAKHOD,
            "ثابـت": TokenKind.KW_THABET,  # tatweel stripped
            "خَلِّي": TokenKind.KW_KHALLI,   # tashkeel stripped
        }
        for spelling, kind in variants.items():
            with self.subTest(spelling=spelling):
                self.assertIs(self.one(spelling).kind, kind)

    def test_stage1_keywords_still_lex_as_keywords(self) -> None:
        # The *parser* reports «ده من المرحلة ١»; the lexer just tokenizes.
        self.assertEqual(
            self.kinds("صفة أي اتحاد ياخد"),
            [TokenKind.KW_SIFA, TokenKind.KW_AYY, TokenKind.KW_ITTIHAD, TokenKind.KW_YAKHOD],
        )

    def test_teh_marbuta_forgiveness_does_not_reach_prelude_names(self) -> None:
        token = self.one("قايمه")
        self.assertIs(token.kind, TokenKind.IDENT)
        self.assertEqual(token.value, "قايمه")

    def test_ala_alone_is_an_identifier(self) -> None:
        tokens = self.clean("طبّق مطبوع على نقطة")
        self.assertEqual(
            [t.kind for t in tokens[:-1]],
            [TokenKind.KW_TABBA2, TokenKind.IDENT, TokenKind.IDENT, TokenKind.IDENT],
        )
        self.assertEqual(tokens[2].value, "علي")

    def test_ali_the_name_folds_onto_ala_and_stays_an_identifier(self) -> None:
        token = self.one("علي")
        self.assertIs(token.kind, TokenKind.IDENT)
        self.assertEqual(token.value, "علي")

    def test_bare_masuliyati_is_reserved(self) -> None:
        tokens, bag, _ = self.lex("حط مسؤوليتي = ٥")
        self.assertEqual(bag.codes(), ["reserved-word"])
        self.assertIn("مسؤوليتي_", bag.diagnostics[0].message)
        self.assertIs(tokens[1].kind, TokenKind.IDENT)  # recovery
        self.assertEqual(tokens[1].value, "مسووليتي")

    def test_all_three_folded_spellings_of_masuliyati_are_reserved(self) -> None:
        for spelling in ("مسؤوليتي", "مسئوليتي", "مسوليتي"):
            with self.subTest(spelling=spelling):
                self.assertEqual(self.codes(spelling), ["reserved-word"])

    def test_underscore_is_the_wildcard_but_names_may_start_with_one(self) -> None:
        self.assertIs(self.one("_").kind, TokenKind.UNDERSCORE)
        self.assertIs(self.one("_اسم").kind, TokenKind.IDENT)
        self.assertIs(self.one("__").kind, TokenKind.IDENT)
        self.assertIs(self.one("او_").kind, TokenKind.IDENT)

    def test_zwnj_separates_tokens(self) -> None:
        # Part 2 §1: «خلي‌س» is two tokens, never the identifier «خليس».
        self.assertEqual(
            self.kinds("خلي\u200cس"), [TokenKind.KW_KHALLI, TokenKind.IDENT]
        )

    def test_empty_identifier_after_folding(self) -> None:
        self.assertEqual(self.codes("خلي ـــ = ٥"), ["empty-identifier"])
        self.assertEqual(self.codes("ء"), ["empty-identifier"])

    def test_presentation_forms_fold_to_base_letters(self) -> None:
        self.assertIs(self.one("\ufee3\ufefb").kind, TokenKind.IDENT)  # ﻣﻻ

    def test_latin_identifiers_are_case_sensitive(self) -> None:
        self.assertNotEqual(self.one("Buf").value, self.one("buf").value)


# --------------------------------------------------------------------------- #
# The two merged keywords (Part 2 §7)                                          #
# --------------------------------------------------------------------------- #


class TestMergedKeywords(LexerCase):
    def test_while_merge(self) -> None:
        token = self.one("طول ما")
        self.assertIs(token.kind, TokenKind.WHILE)
        self.assertEqual(token.text, "طول ما")
        self.assertEqual(token.span.start, 0)
        self.assertEqual(token.span.end, 6)

    def test_while_merge_keeps_the_original_spelling_and_spacing(self) -> None:
        token = self.one("طول\t ما")
        self.assertIs(token.kind, TokenKind.WHILE)
        self.assertEqual(token.text, "طول\t ما")

    def test_while_is_not_merged_across_a_line(self) -> None:
        self.assertEqual(
            self.kinds("طول\nما"),
            [TokenKind.IDENT, TokenKind.NEWLINE, TokenKind.KW_MA],
        )

    def test_tool_alone_stays_an_identifier(self) -> None:
        tokens = self.clean("خلي طول = ٥")
        self.assertIs(tokens[1].kind, TokenKind.IDENT)
        self.assertEqual(tokens[1].value, "طول")

    def test_dot_tool_is_never_merged(self) -> None:
        # «.طول» is the length field even when «ما» follows it.
        self.assertEqual(
            self.kinds("س.طول ما"),
            [TokenKind.IDENT, TokenKind.DOT, TokenKind.IDENT, TokenKind.KW_MA],
        )

    def test_while_fih_is_two_tokens(self) -> None:
        self.assertEqual(
            self.kinds("طول ما فيه ع"),
            [TokenKind.WHILE, TokenKind.KW_FIH, TokenKind.IDENT],
        )

    def test_lehad_ma_is_not_merged(self) -> None:
        self.assertEqual(
            self.kinds("لحد ما س"),
            [TokenKind.KW_LAHAD, TokenKind.KW_MA, TokenKind.IDENT],
        )

    def test_unsafe_merge(self) -> None:
        token = self.one("على مسؤوليتي")
        self.assertIs(token.kind, TokenKind.UNSAFE)
        self.assertEqual(token.text, "على مسؤوليتي")

    def test_unsafe_merge_accepts_every_folded_second_spelling(self) -> None:
        for spelling in ("مسؤوليتي", "مسئوليتي", "مسوليتي"):
            with self.subTest(spelling=spelling):
                self.assertIs(self.one(f"على {spelling}").kind, TokenKind.UNSAFE)

    def test_unsafe_merge_accepts_ali_spelling_of_the_first_word(self) -> None:
        self.assertIs(self.one("علي مسؤوليتي").kind, TokenKind.UNSAFE)

    def test_unsafe_is_not_merged_across_a_line(self) -> None:
        _, bag, _ = self.lex("على\nمسؤوليتي")
        self.assertEqual(bag.codes(), ["reserved-word"])

    def test_unsafe_block_before_a_brace(self) -> None:
        self.assertEqual(
            self.kinds("على مسؤوليتي { }"),
            [TokenKind.UNSAFE, TokenKind.LBRACE, TokenKind.RBRACE],
        )


# --------------------------------------------------------------------------- #
# Numeric literals (Part 2 §3)                                                 #
# --------------------------------------------------------------------------- #


class TestNumbers(LexerCase):
    def test_both_digit_scripts(self) -> None:
        self.assertEqual(self.one("٤٢").value, 42)
        self.assertEqual(self.one("42").value, 42)
        self.assertIs(self.one("٤٢").kind, TokenKind.INT)

    def test_underscore_separators(self) -> None:
        self.assertEqual(self.one("١_٠٠٠_٠٠٠").value, 1000000)
        self.assertEqual(self.one("1_000").value, 1000)

    def test_radix_prefixes(self) -> None:
        self.assertEqual(self.one("0xFF_FF").value, 0xFFFF)
        self.assertEqual(self.one("0b1010").value, 0b1010)
        self.assertEqual(self.one("0o17").value, 0o17)
        self.assertEqual(self.one("0xFFFF_FFF5").value, 0xFFFFFFF5)

    def test_hex_is_one_token_not_a_digit_and_a_name(self) -> None:
        self.assertEqual(self.kinds("0x1F"), [TokenKind.INT])

    def test_floats_with_both_decimal_points(self) -> None:
        self.assertEqual(self.one("3.14").value, 3.14)
        self.assertEqual(self.one("٣٫١٤").value, 3.14)
        self.assertIs(self.one("٣٫١٤").kind, TokenKind.FLOAT)

    def test_exponents(self) -> None:
        self.assertEqual(self.one("1.5e10").value, 1.5e10)
        self.assertEqual(self.one("١٫٥e١٠").value, 1.5e10)
        self.assertEqual(self.one("2e-3").value, 2e-3)
        self.assertEqual(self.one("2E+3").value, 2e3)
        self.assertIs(self.one("2e3").kind, TokenKind.FLOAT)

    def test_mixed_digit_scripts_are_an_error(self) -> None:
        self.assertEqual(self.codes("١٫٥e10"), ["mixed-digits"])
        self.assertEqual(self.codes("١2"), ["mixed-digits"])

    def test_arabic_decimal_point_needs_arabic_indic_digits(self) -> None:
        self.assertEqual(self.codes("1٫5"), ["lex"])

    def test_arabic_decimal_point_without_a_digit(self) -> None:
        _, bag, _ = self.lex("١٫")
        self.assertEqual(bag.codes(), ["lex"])
        self.assertIn("قصدك «،»؟", bag.diagnostics[0].message)

    def test_range_after_an_integer(self) -> None:
        self.assertEqual(
            self.kinds("١..٣"), [TokenKind.INT, TokenKind.DOTDOT, TokenKind.INT]
        )
        self.assertEqual(
            self.kinds("4..=9"), [TokenKind.INT, TokenKind.DOTDOTEQ, TokenKind.INT]
        )

    def test_bare_int_after_a_member_dot(self) -> None:
        # Part 2 §3: «زوج.٠.١» is four tokens, never a FLOAT.
        self.assertEqual(
            self.kinds("زوج.٠.١"),
            [TokenKind.IDENT, TokenKind.DOT, TokenKind.INT, TokenKind.DOT, TokenKind.INT],
        )

    def test_identifier_glued_to_a_number_is_an_error(self) -> None:
        _, bag, _ = self.lex("١٢س")
        self.assertEqual(bag.codes(), ["lex"])

    def test_number_glued_to_a_name_recovers_with_an_int(self) -> None:
        tokens, _, _ = self.lex("خلي س = ١٢س\nخلي ص = ٣\n")
        self.assertIs(tokens[3].kind, TokenKind.INT)
        self.assertEqual(tokens[3].value, 0)  # ARCHITECTURE §3.1: a broken number is 0

    def test_persian_digits_are_rejected_with_a_fixit(self) -> None:
        _, bag, _ = self.lex("۱۲۳")
        self.assertEqual(bag.codes(), ["persian-digits"])
        self.assertIn("٠–٩", bag.diagnostics[0].message)

    def test_empty_radix_body(self) -> None:
        self.assertEqual(self.codes("0x"), ["lex"])
        self.assertEqual(self.codes("0xZZ"), ["lex"])  # one diagnostic, not two

    def test_leading_minus_is_a_separate_token(self) -> None:
        self.assertEqual(self.kinds("-٥"), [TokenKind.MINUS, TokenKind.INT])

    def test_zero_alone(self) -> None:
        self.assertEqual(self.one("0").value, 0)
        self.assertEqual(self.one("٠").value, 0)


# --------------------------------------------------------------------------- #
# Character, byte and string literals (Part 2 §4)                              #
# --------------------------------------------------------------------------- #


class TestLiterals(LexerCase):
    def test_char_literal(self) -> None:
        token = self.one("'ح'")
        self.assertIs(token.kind, TokenKind.CHAR)
        self.assertEqual(token.value, "ح")
        self.assertEqual(token.text, "'ح'")

    def test_char_escapes(self) -> None:
        self.assertEqual(self.one(r"'\t'").value, "\t")
        self.assertEqual(self.one(r"'\n'").value, "\n")
        self.assertEqual(self.one(r"'\''").value, "'")
        self.assertEqual(self.one(r"'\\'").value, "\\")
        self.assertEqual(self.one(r"'\u{0639}'").value, "ع")

    def test_char_with_an_arabic_indic_digit(self) -> None:
        self.assertEqual(self.one("'٠'").value, "٠")

    def test_byte_literal(self) -> None:
        token = self.one("ب'a'")
        self.assertIs(token.kind, TokenKind.BYTE)
        self.assertEqual(token.value, 97)
        self.assertEqual(token.text, "ب'a'")  # the prefix is inside the span

    def test_byte_escapes(self) -> None:
        self.assertEqual(self.one(r"ب'\n'").value, 10)
        self.assertEqual(self.one(r"ب'\xFF'").value, 255)
        self.assertEqual(self.one(r"ب'\x00'").value, 0)

    def test_byte_literal_rejects_non_ascii(self) -> None:
        self.assertEqual(self.codes("ب'ح'"), ["lex"])

    def test_plain_string(self) -> None:
        token = self.one('"أهلا يا دنيا"')
        self.assertIs(token.kind, TokenKind.STRING)
        self.assertEqual(token.value, "أهلا يا دنيا")

    def test_string_escapes(self) -> None:
        self.assertEqual(self.one(r'"سطر\nتاني"').value, "سطر\nتاني")
        self.assertEqual(self.one(r'"قال: \"أهلا\""').value, 'قال: "أهلا"')
        self.assertEqual(self.one(r'"مسار: C:\\عين"').value, "مسار: C:\\عين")
        self.assertEqual(self.one(r'"\0"').value, "\0")
        self.assertEqual(self.one(r'"\r\t"').value, "\r\t")

    def test_unicode_escape(self) -> None:
        token = self.one(r'"\u{0639}ين"')
        self.assertIs(token.kind, TokenKind.STRING)  # the braces belong to \u{…}
        self.assertEqual(token.value, "عين")

    def test_unicode_escape_bounds(self) -> None:
        self.assertEqual(self.one(r'"\u{7F}"').value, "\x7f")
        self.assertEqual(self.one(r'"\u{10FFFF}"').value, "\U0010ffff")
        self.assertEqual(self.codes(r'"\u{110000}"'), ["bad-escape"])
        self.assertEqual(self.codes(r'"\u{D800}"'), ["bad-escape"])
        self.assertEqual(self.codes(r'"\u{}"'), ["bad-escape"])
        self.assertEqual(self.codes(r'"\u0639"'), ["bad-escape"])

    def test_hex_escape_is_rejected_inside_a_text_string(self) -> None:
        self.assertEqual(self.codes(r'"\xFF"'), ["bad-escape"])

    def test_unknown_escape(self) -> None:
        _, bag, _ = self.lex(r'"\q"')
        self.assertEqual(bag.codes(), ["bad-escape"])

    def test_c_string(self) -> None:
        token = self.one('سي"hi"')
        self.assertIs(token.kind, TokenKind.CSTRING)
        self.assertEqual(token.value, b"hi\x00")
        self.assertEqual(token.text, 'سي"hi"')

    def test_c_string_allows_hex_escapes(self) -> None:
        self.assertEqual(self.one(r'سي"\x41\n"').value, b"A\n\x00")

    def test_c_string_encodes_utf8(self) -> None:
        self.assertEqual(self.one('سي"عين"').value, "عين".encode("utf-8") + b"\x00")

    def test_byte_string(self) -> None:
        token = self.one(r'ب"\x00\xFF"')
        self.assertIs(token.kind, TokenKind.BSTRING)
        self.assertEqual(token.value, b"\x00\xff")  # no NUL appended

    def test_byte_string_has_no_interpolation(self) -> None:
        token = self.one('ب"{س}"')
        self.assertIs(token.kind, TokenKind.BSTRING)
        self.assertEqual(token.value, b"{\xd8\xb3}")

    def test_prefix_needs_to_touch_the_quote(self) -> None:
        self.assertEqual(
            self.kinds('سي "hi"'), [TokenKind.IDENT, TokenKind.STRING]
        )

    def test_raw_string_is_out_of_the_subset(self) -> None:
        _, bag, _ = self.lex('خام"C:\\Users"')
        self.assertEqual(bag.codes(), ["not-in-subset"])

    def test_triple_quoted_string_is_out_of_the_subset(self) -> None:
        _, bag, _ = self.lex('"""\n  أ\n  """')
        self.assertEqual(bag.codes(), ["not-in-subset"])

    def test_unterminated_string_stops_at_the_line_end(self) -> None:
        tokens, bag, _ = self.lex('خلي س = "أهلا\nخلي ص = ٢\n')
        self.assertEqual(bag.codes(), ["unterminated"])
        self.assertIs(tokens[3].kind, TokenKind.STRING)
        self.assertIs(tokens[4].kind, TokenKind.NEWLINE)
        self.assertIs(tokens[5].kind, TokenKind.KW_KHALLI)  # recovered

    def test_unterminated_char(self) -> None:
        self.assertEqual(self.codes("'ا\nخلي"), ["unterminated"])

    def test_empty_and_overlong_char(self) -> None:
        self.assertEqual(self.codes("''"), ["lex"])
        self.assertEqual(self.codes("'اب'"), ["lex"])


# --------------------------------------------------------------------------- #
# Interpolation (Part 2 §4.1)                                                  #
# --------------------------------------------------------------------------- #


class TestInterpolation(LexerCase):
    def parts(self, text: str) -> list[object]:
        token = self.one(text)
        self.assertIs(token.kind, TokenKind.ISTRING)
        assert isinstance(token.value, list)
        return token.value

    def test_a_string_without_a_hole_is_a_plain_string(self) -> None:
        self.assertIs(self.one('"أهلا"').kind, TokenKind.STRING)

    def test_doubled_braces_are_literal_and_keep_it_a_string(self) -> None:
        token = self.one('"أقواس: {{عين}}"')
        self.assertIs(token.kind, TokenKind.STRING)
        self.assertEqual(token.value, "أقواس: {عين}")

    def test_parts_in_source_order(self) -> None:
        parts = self.parts('"{اسم} طوله {اسم.طول}"')
        self.assertEqual(len(parts), 3)
        self.assertIsInstance(parts[0], InterpHole)
        self.assertEqual(parts[0].expr_source, "اسم")
        self.assertEqual(parts[1], " طوله ")
        self.assertEqual(parts[2].expr_source, "اسم.طول")

    def test_no_empty_literal_pieces(self) -> None:
        parts = self.parts('"{أ}{ب}"')
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(isinstance(p, InterpHole) for p in parts))

    def test_nested_string_inside_a_hole(self) -> None:
        parts = self.parts('"{اسم == "عين"} تمام"')
        self.assertEqual(parts[0].expr_source, 'اسم == "عين"')
        self.assertEqual(parts[1], " تمام")

    def test_nested_call_and_propagate_inside_a_hole(self) -> None:
        parts = self.parts('"{جملة.دوّر("لغة")؟ والا ٩٩٩}"')
        self.assertEqual(parts[0].expr_source, 'جملة.دوّر("لغة")؟ والا ٩٩٩')
        self.assertIsNone(parts[0].format_spec)

    def test_char_literal_inside_a_hole(self) -> None:
        parts = self.parts("\"{ف('}')}\"")
        self.assertEqual(parts[0].expr_source, "ف('}')")

    def test_format_spec(self) -> None:
        parts = self.parts('"{عدد:x}"')
        self.assertEqual(parts[0].expr_source, "عدد")
        self.assertEqual(parts[0].format_spec, "x")

    def test_format_spec_after_a_cast(self) -> None:
        parts = self.parts('"{س زي ط٣٢:٠٤X}"')
        self.assertEqual(parts[0].expr_source, "س زي ط٣٢")
        self.assertEqual(parts[0].format_spec, "٠٤X")

    def test_colon_inside_a_call_is_not_a_format_spec(self) -> None:
        parts = self.parts('"{ف(اسم: ٣)}"')
        self.assertEqual(parts[0].expr_source, "ف(اسم: ٣)")
        self.assertIsNone(parts[0].format_spec)

    def test_colon_inside_a_nested_string_is_not_a_format_spec(self) -> None:
        parts = self.parts('"{ف("أ:ب")}"')
        self.assertEqual(parts[0].expr_source, 'ف("أ:ب")')
        self.assertIsNone(parts[0].format_spec)

    def test_braces_of_an_if_expression_inside_a_hole(self) -> None:
        parts = self.parts('"{لو س { أ } والا { ب }}"')
        self.assertEqual(parts[0].expr_source, "لو س { أ } والا { ب }")

    def test_hole_span_points_into_the_original_file(self) -> None:
        text = 'اطبع("العدد {عدد + ١}")\n'
        tokens, _, source_map = self.lex(text)
        istring = next(t for t in tokens if t.kind is TokenKind.ISTRING)
        hole = istring.value[1]
        self.assertIsInstance(hole, InterpHole)
        self.assertEqual(source_map.text_of(hole.span), hole.expr_source)
        self.assertEqual(text[hole.span.start : hole.span.end], "عدد + ١")

    def test_lex_fragment_produces_spans_in_the_original_file(self) -> None:
        text = 'اطبع("العدد {عدد + ١}")\n'
        tokens, _, source_map = self.lex(text)
        istring = next(t for t in tokens if t.kind is TokenKind.ISTRING)
        hole = istring.value[1]
        bag = DiagnosticBag()
        fragment = lex_fragment(hole.expr_source, hole.span, bag)
        self.assertEqual(bag.diagnostics, [])
        self.assertEqual(
            [t.kind for t in fragment],
            [TokenKind.IDENT, TokenKind.PLUS, TokenKind.INT, TokenKind.EOF],
        )
        for token in fragment:
            self.assertEqual(source_map.text_of(token.span), token.text)
        self.assertEqual(fragment[-1].span.start, hole.span.end)
        self.assertEqual(fragment[0].span.start, hole.span.start)

    def test_lex_fragment_emits_no_newline(self) -> None:
        bag = DiagnosticBag()
        source_map = SourceMap()
        source = source_map.add("f.عين", "أ")
        tokens = lex_fragment("أ", source.whole_span(), bag)
        self.assertEqual([t.kind for t in tokens], [TokenKind.IDENT, TokenKind.EOF])

    def test_unterminated_hole(self) -> None:
        codes = self.codes('"{س')
        self.assertIn("unterminated", codes)


# --------------------------------------------------------------------------- #
# The statement-termination rule (Part 2 §8)                                   #
# --------------------------------------------------------------------------- #


class TestNewlineRule(LexerCase):
    def newlines(self, text: str) -> int:
        return sum(1 for token in self.clean(text) if token.kind is TokenKind.NEWLINE)

    def test_negative_case_two_statements_are_separated(self) -> None:
        kinds = self.kinds("خلي س = ١\nخلي ص = ٢\n")
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 2)
        self.assertIs(kinds[4], TokenKind.NEWLINE)

    def test_negative_case_a_leading_range_starts_a_statement(self) -> None:
        # «..» is deliberately not in CONTINUES_PREVIOUS_LINE.
        kinds = self.kinds("س\n..٣\n")
        self.assertIs(kinds[1], TokenKind.NEWLINE)

    def test_rule1_inside_parentheses(self) -> None:
        self.assertEqual(self.newlines("ف(\nأ،\nب\n)\n"), 1)

    def test_rule1_inside_brackets(self) -> None:
        self.assertEqual(self.newlines("خلي س = [\n١،\n٢\n]\n"), 1)

    def test_rule1_a_brace_inside_a_paren_restores_statement_mode(self) -> None:
        kinds = self.kinds("ف(دالة() {\nأ()\nب()\n})\n")
        # one NEWLINE inside the block, one at the end of the file
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 2)
        self.assertIs(kinds[kinds.index(TokenKind.NEWLINE) - 1], TokenKind.RPAREN)
        self.assertIs(kinds[-1], TokenKind.NEWLINE)

    def test_rule1_stack_pops_back_to_paren_mode(self) -> None:
        # After the inner block closes we are inside «(» again: no NEWLINE.
        self.assertEqual(self.newlines("ف(دالة() {\nأ()\n}\n، ب)\n"), 1)

    def test_rule2_trailing_binary_operator(self) -> None:
        self.assertEqual(self.newlines("خلي س = أ +\nب\n"), 1)

    def test_rule2_every_continuation_kind(self) -> None:
        for text, kind in (
            ("أ و\nب\n", TokenKind.KW_WA),
            ("أ أو\nب\n", TokenKind.KW_AW),
            ("أ زي\nص٦٤\n", TokenKind.KW_ZAYY),
            ("أ والا\nب\n", TokenKind.KW_WALLA),
            ("مش\nأ\n", TokenKind.KW_MESH),
            ("ف(أ،\nب)\n", TokenKind.COMMA),
            ("خلي س:\nص٦٤ = ١\n", TokenKind.COLON),
            ("خلي س =\n١\n", TokenKind.ASSIGN),
            ("س +=\n١\n", TokenKind.PLUS_EQ),
            ("٠ يبقى\nأ\n", TokenKind.KW_YEB2A),
            ("أ |\nب\n", TokenKind.PIPE),
            ("أ ==\nب\n", TokenKind.EQ),
            ("أ ..\nب\n", TokenKind.DOTDOT),
        ):
            with self.subTest(text=text):
                self.assertIn(kind, CONTINUES_LINE)
                self.assertEqual(self.newlines(text), 1, msg=text)

    def test_rule2_opening_brace_at_end_of_line(self) -> None:
        kinds = self.kinds("دالة ابدأ() {\nاطبع(س)\n}\n")
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 1)

    def test_rule3_method_chain(self) -> None:
        kinds = self.kinds("خلي س = ق\n.شريحة()\n")
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 1)
        self.assertIs(kinds[4], TokenKind.DOT)

    def test_rule3_walla_on_the_next_line(self) -> None:
        kinds = self.kinds("لو س { أ }\nوالا { ب }\n")
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 1)
        self.assertIs(kinds[5], TokenKind.KW_WALLA)

    def test_rule3_yebqa_on_the_next_line(self) -> None:
        kinds = self.kinds("شوف س {\n٠\nيبقى أ\n}\n")
        self.assertEqual(kinds.count(TokenKind.NEWLINE), 1)

    def test_rule3_closing_brackets(self) -> None:
        for text in ("ف(أ\n)\n", "خلي س = [١\n]\n", "دالة ف() { أ\n}\n"):
            with self.subTest(text=text):
                self.assertEqual(self.newlines(text), 1, msg=text)

    def test_rule3_kinds_are_exactly_the_six(self) -> None:
        self.assertEqual(
            CONTINUES_PREVIOUS_LINE,
            frozenset(
                {
                    TokenKind.DOT,
                    TokenKind.KW_WALLA,
                    TokenKind.KW_YEB2A,
                    TokenKind.RPAREN,
                    TokenKind.RBRACKET,
                    TokenKind.RBRACE,
                }
            ),
        )

    def test_blank_and_comment_lines_produce_one_newline(self) -> None:
        self.assertEqual(self.newlines("أ\n\n\n// تعليق\n\n/* كتلة */\n\nب\n"), 2)

    def test_leading_blank_lines_produce_nothing(self) -> None:
        tokens = self.clean("\n\n\nأ\n")
        self.assertIs(tokens[0].kind, TokenKind.IDENT)

    def test_at_most_one_newline_before_eof(self) -> None:
        tokens = self.clean("أ\n\n\n")
        self.assertEqual([t.kind for t in tokens], [TokenKind.IDENT, TokenKind.NEWLINE, TokenKind.EOF])

    def test_no_newline_at_eof_without_one_in_the_file(self) -> None:
        self.assertEqual([t.kind for t in self.clean("أ")], [TokenKind.IDENT, TokenKind.EOF])

    def test_no_newline_after_a_trailing_operator_at_eof(self) -> None:
        self.assertEqual([t.kind for t in self.clean("أ +\n")], [TokenKind.IDENT, TokenKind.PLUS, TokenKind.EOF])

    def test_newline_token_span_is_the_newline_character(self) -> None:
        text = "أ\nب\n"
        tokens, _, _ = self.lex(text)
        newline = tokens[1]
        self.assertIs(newline.kind, TokenKind.NEWLINE)
        self.assertEqual(newline.text, "\n")
        self.assertEqual(text[newline.span.start : newline.span.end], "\n")

    def test_crlf_is_handled(self) -> None:
        self.assertEqual(
            self.kinds("أ\r\nب\r\n"),
            [TokenKind.IDENT, TokenKind.NEWLINE, TokenKind.IDENT, TokenKind.NEWLINE],
        )

    def test_block_comment_that_spans_lines_ends_a_statement(self) -> None:
        self.assertEqual(self.newlines("أ /* ج\nد */ ب\n"), 2)

    def test_inline_block_comment_does_not_end_a_statement(self) -> None:
        self.assertEqual(self.newlines("أ /* ج */ ب\n"), 1)

    def test_semicolon_is_its_own_token(self) -> None:
        self.assertEqual(
            self.kinds("أ ؛ ب"), [TokenKind.IDENT, TokenKind.SEMI, TokenKind.IDENT]
        )


# --------------------------------------------------------------------------- #
# Punctuation and operators (Part 2 §6)                                        #
# --------------------------------------------------------------------------- #


class TestPunctuation(LexerCase):
    def test_arabic_and_ascii_twins(self) -> None:
        self.assertEqual(
            self.kinds("، , ؛ ; ؟ ?"),
            [
                TokenKind.COMMA,
                TokenKind.COMMA,
                TokenKind.SEMI,
                TokenKind.SEMI,
                TokenKind.QUESTION,
                TokenKind.QUESTION,
            ],
        )
        tokens = self.clean("، ,")
        self.assertEqual(tokens[0].text, "،")  # the spelling is kept
        self.assertEqual(tokens[1].text, ",")

    def test_comparison_digraphs_and_their_arabic_forms(self) -> None:
        self.assertEqual(
            self.kinds("≠ != ≤ <= ≥ >="),
            [TokenKind.NE, TokenKind.NE, TokenKind.LE, TokenKind.LE, TokenKind.GE, TokenKind.GE],
        )

    def test_wrapping_and_saturating_operators(self) -> None:
        self.assertEqual(
            self.kinds("+% -% *% +| -| *|"),
            [
                TokenKind.PLUS_WRAP,
                TokenKind.MINUS_WRAP,
                TokenKind.STAR_WRAP,
                TokenKind.PLUS_SAT,
                TokenKind.MINUS_SAT,
                TokenKind.STAR_SAT,
            ],
        )

    def test_maximal_munch(self) -> None:
        self.assertEqual(self.kinds("<<="), [TokenKind.SHL_EQ])
        self.assertEqual(self.kinds("<<"), [TokenKind.SHL])
        self.assertEqual(self.kinds("..="), [TokenKind.DOTDOTEQ])
        self.assertEqual(self.kinds("..."), [TokenKind.ELLIPSIS])
        self.assertEqual(self.kinds(".."), [TokenKind.DOTDOT])
        self.assertEqual(self.kinds("+|"), [TokenKind.PLUS_SAT])
        self.assertEqual(self.kinds("+="), [TokenKind.PLUS_EQ])

    def test_bang_alone_is_not_a_token(self) -> None:
        self.assertEqual(self.codes("!س"), ["lex"])

    def test_at_and_pipe_and_brackets(self) -> None:
        self.assertEqual(
            self.kinds("@ | ( ) [ ] { }"),
            [
                TokenKind.AT,
                TokenKind.PIPE,
                TokenKind.LPAREN,
                TokenKind.RPAREN,
                TokenKind.LBRACKET,
                TokenKind.RBRACKET,
                TokenKind.LBRACE,
                TokenKind.RBRACE,
            ],
        )


# --------------------------------------------------------------------------- #
# The code-point table (Part 2 §1)                                             #
# --------------------------------------------------------------------------- #


class TestRejectedCodePoints(LexerCase):
    def test_bidi_controls_are_rejected_outside_literals(self) -> None:
        for char in ("\u202a", "\u202e", "\u2066", "\u2069", "\u061c"):
            with self.subTest(char=hex(ord(char))):
                self.assertIn("bidi-control", self.codes(f"أ{char}ب"))

    def test_bidi_controls_are_rejected_inside_strings(self) -> None:
        self.assertEqual(self.codes('"أ\u202eب"'), ["bidi-control"])

    def test_bidi_controls_are_rejected_inside_comments(self) -> None:
        self.assertEqual(self.codes("// \u202e\n"), ["bidi-control"])

    def test_word_joiner_and_soft_hyphen_outside_literals(self) -> None:
        self.assertEqual(self.codes("أ\u2060ب"), ["rejected-code-point"])
        self.assertEqual(self.codes("أ\u00adب"), ["rejected-code-point"])

    def test_ornate_parentheses_and_quranic_symbols(self) -> None:
        self.assertEqual(self.codes("\ufd3e"), ["rejected-code-point"])
        self.assertEqual(self.codes("\u06dd"), ["rejected-code-point"])

    def test_thousands_separator(self) -> None:
        _, bag, _ = self.lex("١٬٠٠٠")
        self.assertEqual(bag.codes(), ["rejected-code-point"])

    def test_invisibles_are_content_inside_a_string(self) -> None:
        self.assertEqual(self.one('"أ\u200fب"').value, "أ\u200fب")
        self.assertEqual(self.one('"أ\u00a0ب"').value, "أ\u00a0ب")

    def test_whitespace_forms_separate_tokens(self) -> None:
        for space in ("\u00a0", "\u2009", "\u202f", "\u3000", "\u200e", "\u200d"):
            with self.subTest(space=hex(ord(space))):
                self.assertEqual(
                    self.kinds(f"أ{space}ب"), [TokenKind.IDENT, TokenKind.IDENT]
                )

    def test_tatweel_and_marks_inside_an_identifier_are_stripped(self) -> None:
        self.assertEqual(self.one("عــين").value, "عين")
        self.assertEqual(self.one("عَيْن").value, "عين")


# --------------------------------------------------------------------------- #
# Error recovery (ARCHITECTURE §3.1 item 8)                                    #
# --------------------------------------------------------------------------- #


class TestRecovery(LexerCase):
    def test_lexing_continues_after_every_error_kind(self) -> None:
        text = "\n".join(
            [
                "خلي أ = ١٢س",
                "خلي ب = ۱۲۳",
                'خلي ج = "مش مقفول',
                "خلي د = ١2",
                "حط مسؤوليتي = ٥",
                "خلي ه = $",
                r'خلي و = "\q"',
                "خلي ز = ٧",
            ]
        )
        tokens, bag, _ = self.lex(text)
        self.assertGreaterEqual(bag.error_count, 7)
        last = [t for t in tokens if t.kind is TokenKind.INT][-1]
        self.assertEqual(last.value, 7)  # the last line still lexed
        self.assertIs(tokens[-1].kind, TokenKind.EOF)

    def test_broken_number_is_an_int(self) -> None:
        tokens, _, _ = self.lex("١٢س")
        self.assertIs(tokens[0].kind, TokenKind.INT)

    def test_reserved_word_recovers_as_an_identifier(self) -> None:
        tokens, _, _ = self.lex("مسؤوليتي")
        self.assertIs(tokens[0].kind, TokenKind.IDENT)

    def test_unknown_character_is_skipped(self) -> None:
        tokens, _, _ = self.lex("أ $ ب")
        self.assertEqual(
            [t.kind for t in tokens], [TokenKind.IDENT, TokenKind.IDENT, TokenKind.EOF]
        )

    def test_diagnostics_render(self) -> None:
        _, bag, source_map = self.lex("خلي س = ۱۲۳\n")
        rendered = bag.render_all(source_map)
        self.assertIn("اختبار.عين:1:9", rendered)
        self.assertIn("أرقام فارسية", rendered)


# --------------------------------------------------------------------------- #
# The golden corpus                                                            #
# --------------------------------------------------------------------------- #


def _program_files() -> list[str]:
    found: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(PROGRAMS):
        for name in sorted(filenames):
            if name.endswith(".عين") or name.endswith(".ain"):
                found.append(os.path.join(dirpath, name))
    return sorted(found)


class TestGoldenPrograms(LexerCase):
    """Every program in ``tests/programs`` must lex without a single error."""

    def test_the_corpus_is_not_empty(self) -> None:
        self.assertGreater(len(_program_files()), 20)

    def test_every_program_lexes_cleanly(self) -> None:
        for path in _program_files():
            with self.subTest(program=os.path.relpath(path, PROGRAMS)):
                source_map = SourceMap()
                source = source_map.load(path)
                bag = DiagnosticBag()
                tokens = lex(source, bag)
                self.assertEqual(
                    bag.error_count, 0, msg="\n" + bag.render_all(source_map)
                )
                self.assertEqual(bag.warning_count, 0)
                self.check_invariants(tokens, source.text, source.file_id)
                self.assertGreater(len(tokens), 1)

    def test_every_interpolation_hole_re_lexes(self) -> None:
        """Each hole's span really covers its own source, and lexes cleanly."""
        holes = 0
        for path in _program_files():
            source_map = SourceMap()
            source = source_map.load(path)
            bag = DiagnosticBag()
            for token in lex(source, bag):
                if token.kind is not TokenKind.ISTRING:
                    continue
                assert isinstance(token.value, list)
                for part in token.value:
                    if not isinstance(part, InterpHole):
                        continue
                    holes += 1
                    self.assertEqual(source_map.text_of(part.span), part.expr_source)
                    fragment_bag = DiagnosticBag()
                    fragment = lex_fragment(part.expr_source, part.span, fragment_bag)
                    self.assertEqual(
                        fragment_bag.error_count,
                        0,
                        msg=fragment_bag.render_all(source_map),
                    )
                    self.assertIs(fragment[-1].kind, TokenKind.EOF)
                    self.assertGreater(len(fragment), 1)
                    for tok in fragment:
                        self.assertEqual(source_map.text_of(tok.span), tok.text)
        self.assertGreater(holes, 30)

    def test_every_keyword_of_part_2_section_9_appears_in_the_corpus(self) -> None:
        """Part 6 §6 asks the corpus to exercise every keyword."""
        seen: set[TokenKind] = set()
        for path in _program_files():
            source_map = SourceMap()
            source = source_map.load(path)
            bag = DiagnosticBag()
            for token in lex(source, bag):
                if token.kind.is_keyword:
                    seen.add(token.kind)
                if token.kind is not TokenKind.ISTRING:
                    continue
                # keywords live inside interpolation holes too («مش أ == ب»)
                assert isinstance(token.value, list)
                for part in token.value:
                    if isinstance(part, InterpHole):
                        for inner in lex_fragment(part.expr_source, part.span, bag):
                            if inner.kind.is_keyword:
                                seen.add(inner.kind)
        expected = {
            TokenKind.KW_KHALLI,
            TokenKind.KW_HOTT,
            TokenKind.KW_THABET,
            TokenKind.KW_DALA,
            TokenKind.KW_RAGGA3,
            TokenKind.KW_NOU3,
            TokenKind.KW_YA,
            TokenKind.KW_TABBA2,
            TokenKind.KW_3AAM,
            TokenKind.KW_HAAT,
            TokenKind.KW_MEN,
            TokenKind.KW_BESM,
            TokenKind.KW_BARRA,
            TokenKind.KW_BA3DEEN,
            TokenKind.UNSAFE,
            TokenKind.KW_LAW,
            TokenKind.KW_WALLA,
            TokenKind.KW_MA,
            TokenKind.KW_LAHAD,
            TokenKind.KW_LEFF,
            TokenKind.KW_LEKOLL,
            TokenKind.KW_FI,
            TokenKind.KW_OKHROG,
            TokenKind.KW_KAMMEL,
            TokenKind.KW_SHOUF,
            TokenKind.KW_YEB2A,
            TokenKind.KW_FIH,
            TokenKind.KW_MAFISH,
            TokenKind.KW_WA,
            TokenKind.KW_AW,
            TokenKind.KW_MESH,
            TokenKind.KW_ZAYY,
            TokenKind.WHILE,
            TokenKind.KW_SAHH,
            TokenKind.KW_GHALAT,
            TokenKind.KW_DA,
        }
        self.assertEqual(expected - seen, set())


# --------------------------------------------------------------------------- #
# Odds and ends the parser depends on                                          #
# --------------------------------------------------------------------------- #


class TestWordOperatorAndNesting(LexerCase):
    def test_wa_alone_is_the_keyword(self) -> None:
        self.assertEqual(
            self.kinds("أ و ب"),
            [TokenKind.IDENT, TokenKind.KW_WA, TokenKind.IDENT],
        )

    def test_wa_glued_to_a_name_is_one_identifier(self) -> None:
        # Part 2 §6: the lexer cannot know that «وب» meant «و ب»;
        # it produces one IDENT and the parser offers the split.
        tokens = self.clean("أ وب")
        self.assertEqual(
            [t.kind for t in tokens[:-1]], [TokenKind.IDENT, TokenKind.IDENT]
        )
        self.assertEqual(tokens[1].value, "وب")

    def test_nested_interpolated_string_inside_a_hole(self) -> None:
        # Nesting is a *checker* error (ruling 31); the lexer still copes.
        token = self.one('"{ف("{س}")}"')
        self.assertIs(token.kind, TokenKind.ISTRING)
        hole = token.value[0]
        self.assertEqual(hole.expr_source, 'ف("{س}")')
        bag = DiagnosticBag()
        inner = lex_fragment(hole.expr_source, hole.span, bag)
        self.assertEqual(bag.diagnostics, [])
        self.assertIn(TokenKind.ISTRING, [t.kind for t in inner])

    def test_brace_inside_a_nested_string_does_not_close_the_hole(self) -> None:
        token = self.one('"{ف("}")}"')
        self.assertIs(token.kind, TokenKind.ISTRING)
        self.assertEqual(token.value[0].expr_source, 'ف("}")')

    def test_a_comment_marker_inside_a_string_is_content(self) -> None:
        self.assertEqual(self.one('"// مش تعليق"').value, "// مش تعليق")
        self.assertEqual(self.one('"/* أ */"').value, "/* أ */")

    def test_a_quote_inside_a_comment_is_content(self) -> None:
        self.assertEqual(self.kinds('// "أ\nب'), [TokenKind.IDENT])

    def test_lone_closing_brace_in_a_string_is_literal(self) -> None:
        token = self.one('"أ}ب"')
        self.assertIs(token.kind, TokenKind.STRING)
        self.assertEqual(token.value, "أ}ب")

    def test_prefixed_literal_span_covers_the_prefix(self) -> None:
        for text in ('سي"hi"', 'ب"hi"', "ب'a'"):
            with self.subTest(text=text):
                token = self.one(text)
                self.assertEqual(token.span.start, 0)
                self.assertEqual(token.span.end, len(text))
                self.assertEqual(token.text, text)

    def test_ba_is_an_ordinary_identifier_when_no_quote_follows(self) -> None:
        token = self.one("ب")
        self.assertIs(token.kind, TokenKind.IDENT)
        self.assertEqual(token.value, "ب")

    def test_intrinsic_and_attribute_sigil(self) -> None:
        self.assertEqual(
            self.kinds("@حجم(ص٣٢)"),
            [TokenKind.AT, TokenKind.IDENT, TokenKind.LPAREN, TokenKind.IDENT, TokenKind.RPAREN],
        )

    def test_generic_brackets_are_ordinary_brackets(self) -> None:
        self.assertEqual(
            self.kinds("قايمة[نص]"),
            [TokenKind.IDENT, TokenKind.LBRACKET, TokenKind.IDENT, TokenKind.RBRACKET],
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
