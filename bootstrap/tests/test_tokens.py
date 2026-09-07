"""Tests for ``ain.tokens``: the normalization table of Part 2 §2.1, keyword
lookup, the punctuation table and the character classes.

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

from ain.source import Span  # noqa: E402
from ain.tokens import (  # noqa: E402
    ASSIGN_KINDS,
    CONTEXTUAL_3ALA,
    CONTEXTUAL_MOSHKELA,
    CONTINUES_LINE,
    CONTINUES_PREVIOUS_LINE,
    DigitScript,
    ID_MARKS,
    InterpHole,
    KEYWORDS,
    PUNCTUATION,
    PUNCTUATION_BY_LENGTH,
    REJECTED_EVERYWHERE,
    REJECTED_OUTSIDE_LITERALS,
    RESERVED_NON_KEYWORDS,
    STAGE1_KEYWORDS,
    Token,
    TokenKind,
    UNSAFE_FIRST_WORD,
    UNSAFE_SECOND_WORD,
    WHILE_FIRST_WORD,
    WHILE_SECOND_WORD,
    WHITESPACE,
    digit_script,
    digit_value,
    fold_digits,
    is_id_continue,
    is_id_raw,
    is_id_start,
    is_reserved,
    is_valid_identifier,
    keyword_lookup,
    normalize_identifier,
    punctuation_lookup,
)


def kw(text: str) -> TokenKind | None:
    """Normalize then look up, exactly as the lexer does."""
    return keyword_lookup(normalize_identifier(text))


# --------------------------------------------------------------------------- #
# Normalization (Part 2 §2.1)                                                  #
# --------------------------------------------------------------------------- #


class TestNormalizationSteps(unittest.TestCase):
    def test_step1_presentation_forms_decompose(self) -> None:
        # ﺩ ﺍ ﻟ ﺔ  (isolated/final/initial presentation forms) -> دالة
        self.assertEqual(normalize_identifier("ﺩﺎﻟﺔ"), "دالة")
        # the lam-alef ligature expands to two letters
        self.assertEqual(normalize_identifier("ﻻ"), "لا")
        # a presentation form of a hamza carrier still folds through step 3
        self.assertEqual(normalize_identifier("ﺃ"), "ا")  # ﺃ -> أ -> ا

    def test_step1_does_not_apply_general_nfkc(self) -> None:
        # U+2160 ROMAN NUMERAL ONE would become "I" under NFKC; it must not.
        self.assertEqual(normalize_identifier("Ⅰ"), "Ⅰ")
        # A Latin ligature outside the Arabic blocks is left alone too.
        self.assertEqual(normalize_identifier("ﬁ"), "ﬁ")  # ﬁ

    def test_step2_strips_the_combining_marks_and_tatweel(self) -> None:
        self.assertEqual(normalize_identifier("رجّع"), "رجع")  # shadda U+0651
        self.assertEqual(normalize_identifier("كمّل"), "كمل")
        self.assertEqual(normalize_identifier("طبّق"), "طبق")
        self.assertEqual(normalize_identifier("مُحَمَّد"), "محمد")  # damma/fatha/shadda
        self.assertEqual(normalize_identifier("رجـــع"), "رجع")  # tatweel U+0640
        self.assertEqual(normalize_identifier("رحمٰن"), "رحمن")  # superscript alef
        self.assertEqual(normalize_identifier("اۡب"), "اب")  # an Mn mark in 06D6..06ED
        for mark in ID_MARKS:
            self.assertEqual(normalize_identifier(f"ا{mark}ب"), "اب")

    def test_zwnj_and_zwj_are_separators_not_identifier_content(self) -> None:
        # Part 2 §1 as revised: خلي‌س is «خلي» then «س», not the identifier خليس.
        for joiner in ("‌", "‍"):
            self.assertIn(joiner, WHITESPACE, repr(joiner))
            self.assertNotIn(joiner, ID_MARKS, repr(joiner))
            self.assertFalse(is_id_raw(joiner), repr(joiner))

    def test_step3_hamza_carriers_fold(self) -> None:
        self.assertEqual(normalize_identifier("أنا"), "انا")
        self.assertEqual(normalize_identifier("إن"), "ان")
        self.assertEqual(normalize_identifier("آن"), "ان")
        self.assertEqual(normalize_identifier("ٱلله"), "الله")
        self.assertEqual(normalize_identifier("مؤمن"), "مومن")
        self.assertEqual(normalize_identifier("بئر"), "بير")
        # a standalone hamza is dropped entirely
        self.assertEqual(normalize_identifier("ماء"), "ما")
        # the spec's own examples: أكتب/اكتب and قائمة/قايمة are one word
        self.assertEqual(normalize_identifier("أكتب"), normalize_identifier("اكتب"))
        self.assertEqual(normalize_identifier("قائمة"), normalize_identifier("قايمة"))

    def test_step4_alef_maqsura_folds_everywhere(self) -> None:
        self.assertEqual(normalize_identifier("يبقى"), "يبقي")
        self.assertEqual(normalize_identifier("على"), normalize_identifier("علي"))
        self.assertEqual(normalize_identifier("ىىى"), "ييي")

    def test_step5_persian_forms_fold_but_loanword_letters_stay(self) -> None:
        self.assertEqual(normalize_identifier("کتاب"), "كتاب")  # ک -> ك
        self.assertEqual(normalize_identifier("یار"), "يار")  # ی -> ي
        self.assertEqual(normalize_identifier("ھو"), "هو")  # ھ -> ه
        for letter in "گپچژڤ":
            self.assertEqual(normalize_identifier(letter), letter)
        self.assertEqual(normalize_identifier("ڤولت"), "ڤولت")

    def test_step6_teh_marbuta_and_heh_stay_distinct(self) -> None:
        self.assertNotEqual(normalize_identifier("دالة"), normalize_identifier("داله"))
        self.assertNotEqual(normalize_identifier("فتحة"), normalize_identifier("فتحه"))
        self.assertEqual(normalize_identifier("دالة"), "دالة")

    def test_step7_arabic_indic_digits_fold_inside_identifiers(self) -> None:
        self.assertEqual(normalize_identifier("ص٣٢"), "ص32")
        self.assertEqual(normalize_identifier("ص32"), "ص32")
        self.assertEqual(normalize_identifier("ط٦٤"), "ط64")
        self.assertEqual(normalize_identifier("ع٦٤"), "ع64")

    def test_extended_arabic_indic_digits_are_rejected_not_folded(self) -> None:
        # Part 2 §1 as revised: ۰-۹ are rejected outside literals, with a fix-it.
        self.assertEqual(normalize_identifier("ص۳۲"), "ص۳۲")
        for ch in "۰۱۲۳۴۵۶۷۸۹":
            self.assertIn(ch, REJECTED_OUTSIDE_LITERALS, ch)
            self.assertFalse(is_id_raw(ch), ch)
            self.assertIs(digit_script(ch), DigitScript.EXTENDED_ARABIC_INDIC)

    def test_normalization_is_idempotent(self) -> None:
        for word in ("رجّع", "وإلا", "يبقى", "ص٣٢", "مسؤوليتي", "قائمة", "ڤولت", "دالة", "عام"):
            once = normalize_identifier(word)
            self.assertEqual(normalize_identifier(once), once, word)

    def test_latin_identifiers_stay_case_sensitive(self) -> None:
        self.assertEqual(normalize_identifier("WriteFile"), "WriteFile")
        self.assertNotEqual(normalize_identifier("buf"), normalize_identifier("BUF"))

    def test_spec_examples_of_differing_folded_forms(self) -> None:
        # Part 2 §2.1, the list of keywords whose folded form differs.
        self.assertEqual(normalize_identifier("رجّع"), "رجع")
        self.assertEqual(normalize_identifier("كمّل"), "كمل")
        self.assertEqual(normalize_identifier("طبّق"), "طبق")
        self.assertEqual(normalize_identifier("يبقى"), "يبقي")
        self.assertEqual(normalize_identifier("وإلا"), "والا")
        self.assertEqual(normalize_identifier("أو"), "او")
        self.assertEqual(normalize_identifier("أي"), "اي")
        self.assertEqual(normalize_identifier("على"), "علي")


# --------------------------------------------------------------------------- #
# Keyword lookup (Part 2 §2.1 step 6, §9)                                      #
# --------------------------------------------------------------------------- #


MERGED_OR_CONTEXTUAL = (TokenKind.WHILE, TokenKind.UNSAFE, TokenKind.KW_3ALA)


class TestKeywordLookup(unittest.TestCase):
    def test_every_plain_keyword_finds_its_own_kind(self) -> None:
        for kind in TokenKind:
            if kind.category != "keyword" or kind in MERGED_OR_CONTEXTUAL:
                continue
            self.assertIs(kw(kind.text), kind, kind.name)

    def test_there_are_exactly_41_keyword_kinds(self) -> None:
        # Part 2 §2.2: 38 plain reserved words, the contextual على, and the two
        # merged tokens طول ما (WHILE) and على مسؤوليتي (UNSAFE).
        keywords = [k for k in TokenKind if k.category == "keyword"]
        self.assertEqual(len(keywords), 41)
        self.assertEqual(len(set(KEYWORDS.values())), 38)
        for kind in MERGED_OR_CONTEXTUAL:
            self.assertNotIn(kind, set(KEYWORDS.values()), kind.name)

    def test_public_visibility_is_3aam(self) -> None:
        self.assertIs(kw("عام"), TokenKind.KW_3AAM)
        self.assertIsNone(kw("للكل"))  # replaced by عام in the revised Part 2 §9.1

    def test_shadda_is_documentation_not_data(self) -> None:
        self.assertIs(kw("رجّع"), TokenKind.KW_RAGGA3)
        self.assertIs(kw("رجع"), TokenKind.KW_RAGGA3)
        self.assertIs(kw("كمّل"), TokenKind.KW_KAMMEL)
        self.assertIs(kw("كمل"), TokenKind.KW_KAMMEL)
        self.assertIs(kw("طبّق"), TokenKind.KW_TABBA2)
        self.assertIs(kw("طبق"), TokenKind.KW_TABBA2)

    def test_teh_marbuta_is_forgiving_for_keywords_only(self) -> None:
        # a final ه is tried as ة ...
        self.assertIs(kw("دالة"), TokenKind.KW_DALA)
        self.assertIs(kw("داله"), TokenKind.KW_DALA)
        self.assertIs(kw("دالـة"), TokenKind.KW_DALA)  # with a tatweel too
        self.assertIs(kw("صفه"), TokenKind.KW_SIFA)
        # ... and a final ة as ه
        self.assertIs(kw("برة"), TokenKind.KW_BARRA)
        self.assertIs(kw("فية"), TokenKind.KW_FIH)
        # but ordinary identifiers keep the two letters apart, prelude names too
        self.assertIsNone(kw("فتحه"))
        self.assertIsNone(kw("فتحة"))
        self.assertIsNone(kw("قايمه"))

    def test_spelling_aliases(self) -> None:
        # Part 2 §2.2: ولا -> والا, مافيش -> مفيش, برا -> بره
        self.assertIs(kw("والا"), TokenKind.KW_WALLA)
        self.assertIs(kw("وإلا"), TokenKind.KW_WALLA)  # folds to والا
        self.assertIs(kw("ولا"), TokenKind.KW_WALLA)
        self.assertIs(kw("مفيش"), TokenKind.KW_MAFISH)
        self.assertIs(kw("مافيش"), TokenKind.KW_MAFISH)
        self.assertIs(kw("بره"), TokenKind.KW_BARRA)
        self.assertIs(kw("برا"), TokenKind.KW_BARRA)

    def test_masoleyti_is_reserved_but_never_a_token_of_its_own(self) -> None:
        # على مسؤوليتي is merged into one UNSAFE token (Part 2 §7), and the three
        # spellings fold apart, so all three folded keys are accepted.
        for spelling in ("مسؤوليتي", "مسئوليتي", "مسوليتي"):
            folded = normalize_identifier(spelling)
            self.assertIn(folded, RESERVED_NON_KEYWORDS, spelling)
            self.assertIn(folded, UNSAFE_SECOND_WORD, spelling)
            self.assertIsNone(keyword_lookup(folded), spelling)
            self.assertTrue(is_reserved(folded), spelling)
        self.assertEqual(len(RESERVED_NON_KEYWORDS), 3)
        self.assertEqual(TokenKind.UNSAFE.text, "على مسؤوليتي")
        # Part 2 §2.2 "Decision (stage 0)": on its own it is still reserved, so
        # «حط مسؤوليتي = ٥» is a named error and not a parse accident.
        self.assertTrue(is_reserved(normalize_identifier("مسؤوليتي")))
        self.assertFalse(is_reserved(normalize_identifier("مسؤولية")))

    def test_hamza_keywords(self) -> None:
        self.assertIs(kw("أو"), TokenKind.KW_AW)
        self.assertIs(kw("او"), TokenKind.KW_AW)
        self.assertIs(kw("أي"), TokenKind.KW_AYY)
        self.assertIs(kw("اي"), TokenKind.KW_AYY)
        self.assertIs(kw("يبقى"), TokenKind.KW_YEB2A)
        self.assertIs(kw("يبقي"), TokenKind.KW_YEB2A)

    def test_3ala_is_contextual_so_ali_stays_a_legal_name(self) -> None:
        # Part 2 §2.2: على is a keyword only as the first half of على مسؤوليتي
        # and in a طبّق header, so علي — which folds to the same key — is usable.
        self.assertIsNone(kw("على"))
        self.assertIsNone(kw("علي"))
        self.assertFalse(is_reserved(normalize_identifier("على")))
        self.assertFalse(is_reserved(normalize_identifier("علي")))
        self.assertEqual(CONTEXTUAL_3ALA, normalize_identifier("على"))
        self.assertEqual(UNSAFE_FIRST_WORD, CONTEXTUAL_3ALA)

    def test_toul_alone_is_not_a_keyword(self) -> None:
        # Part 2 §7: only the merged طول ما is a keyword, so .طول stays a field.
        self.assertIsNone(kw("طول"))
        self.assertFalse(is_reserved(normalize_identifier("طول")))
        self.assertEqual(WHILE_FIRST_WORD, normalize_identifier("طول"))
        self.assertEqual(WHILE_SECOND_WORD, normalize_identifier("ما"))
        self.assertIs(kw("ما"), TokenKind.KW_MA)
        self.assertEqual(TokenKind.WHILE.text, "طول ما")

    def test_moshkela_is_not_a_keyword(self) -> None:
        # Part 2 §2.2: مشكلة is an ordinary prelude name recognized positionally.
        self.assertIsNone(kw("مشكلة"))
        self.assertEqual(CONTEXTUAL_MOSHKELA, normalize_identifier("مشكلة"))

    def test_builtin_type_and_prelude_names_are_not_keywords(self) -> None:
        for name in ("ص٣٢", "ط٨", "مقاس", "نص", "فاضي", "منطقي", "حرف", "بايت"):
            self.assertIsNone(kw(name), name)
        for name in ("اطبع", "اكتب", "وقّف", "اتأكد", "أكيد", "نتيجة", "تمام", "قايمة", "قاموس"):
            self.assertIsNone(kw(name), name)

    def test_ordinary_identifiers_are_not_keywords(self) -> None:
        for name in ("س", "عداد", "كده", "موجود", "ضيف", "جيب", "buf", "_", "علي", "طول"):
            self.assertIsNone(kw(name), name)
            self.assertFalse(is_reserved(normalize_identifier(name)), name)

    def test_is_reserved(self) -> None:
        for name in ("خلي", "حط", "دالة", "رجع", "عام", "بره", "برا", "ولا", "مسؤوليتي"):
            self.assertTrue(is_reserved(normalize_identifier(name)), name)

    def test_stage1_keywords_are_reserved(self) -> None:
        self.assertEqual(
            STAGE1_KEYWORDS,
            {TokenKind.KW_SIFA, TokenKind.KW_AYY, TokenKind.KW_ITTIHAD, TokenKind.KW_YAKHOD},
        )
        for kind in STAGE1_KEYWORDS:
            self.assertIs(kw(kind.text), kind)


# --------------------------------------------------------------------------- #
# Character classes and digits (Part 2 §2, Part 1 §5.3)                        #
# --------------------------------------------------------------------------- #


class TestCharacterClasses(unittest.TestCase):
    """Part 2 §2: IdRaw is what the scanner takes; IdStart/IdCont judge the fold."""

    def test_id_start_after_folding(self) -> None:
        for ch in "اسمخبعزطصقلي_Az":
            self.assertTrue(is_id_start(ch), ch)
        for ch in "0٣۳،؛(){}+= ":
            self.assertFalse(is_id_start(ch), ch)
        # ء and tatweel never survive the fold, so they are not IdStart ...
        self.assertFalse(is_id_start("ء"))
        self.assertFalse(is_id_start("ـ"))
        # ... but the raw scanner must still swallow them
        self.assertTrue(is_id_raw("ء"))
        self.assertTrue(is_id_raw("ـ"))

    def test_id_continue_is_ascii_digits_only(self) -> None:
        for ch in "0123456789":
            self.assertTrue(is_id_continue(ch), ch)
            self.assertFalse(is_id_start(ch), ch)
        # Arabic-Indic digits are IdRaw and fold to ASCII; Persian digits are not.
        self.assertFalse(is_id_continue("٣"))
        self.assertTrue(is_id_raw("٣"))
        self.assertFalse(is_id_raw("۳"))

    def test_id_raw_swallows_what_the_fold_removes(self) -> None:
        self.assertTrue(is_id_raw("ّ"))  # shadda, so رجّع is one raw word
        self.assertTrue(is_id_raw("ﺔ"))  # a presentation form
        self.assertFalse(is_id_raw("﻿"))  # the BOM is not IdRaw (FE70..FEFE)
        self.assertFalse(is_id_raw("،"))

    def test_is_valid_identifier(self) -> None:
        self.assertTrue(is_valid_identifier("ص" + "32"))
        self.assertTrue(is_valid_identifier("_"))
        self.assertTrue(is_valid_identifier("buf_مؤقت"))
        self.assertFalse(is_valid_identifier(""))  # ـــ or a lone ء
        self.assertFalse(is_valid_identifier("32ص"))

    def test_rejected_code_points(self) -> None:
        for ch in "‪‫‬‭‮⁦⁧⁨⁩؜":
            self.assertIn(ch, REJECTED_EVERYWHERE, hex(ord(ch)))
            self.assertNotIn(ch, WHITESPACE, hex(ord(ch)))
        for ch in "⁠­﻿﴾﴿۝۞۩":
            self.assertIn(ch, REJECTED_OUTSIDE_LITERALS, hex(ord(ch)))
        # LRM/RLM are whitespace, not rejected
        for ch in "‎‏":
            self.assertIn(ch, WHITESPACE, hex(ord(ch)))
            self.assertNotIn(ch, REJECTED_EVERYWHERE, hex(ord(ch)))

    def test_digit_scripts(self) -> None:
        self.assertIs(digit_script("7"), DigitScript.WESTERN)
        self.assertIs(digit_script("٧"), DigitScript.ARABIC_INDIC)
        self.assertIs(digit_script("۷"), DigitScript.EXTENDED_ARABIC_INDIC)
        self.assertIsNone(digit_script("ا"))
        for ch in ("7", "٧", "۷"):
            self.assertEqual(digit_value(ch), 7)
        self.assertEqual(fold_digits("١_٠٠٠_٠٠٠"), "1_000_000")


# --------------------------------------------------------------------------- #
# Punctuation (Part 2 §6, Part 1 §5.4)                                         #
# --------------------------------------------------------------------------- #


class TestPunctuation(unittest.TestCase):
    def test_arabic_and_ascii_twins_share_one_kind(self) -> None:
        for arabic, ascii_form, kind in (
            ("،", ",", TokenKind.COMMA),
            ("؛", ";", TokenKind.SEMI),
            ("؟", "?", TokenKind.QUESTION),
            ("≠", "!=", TokenKind.NE),
            ("≤", "<=", TokenKind.LE),
            ("≥", ">=", TokenKind.GE),
        ):
            self.assertIs(PUNCTUATION[arabic], kind)
            self.assertIs(PUNCTUATION[ascii_form], kind)
            self.assertEqual(kind.text, arabic)

    def test_maximal_munch(self) -> None:
        for text, expected in (
            ("<<=", TokenKind.SHL_EQ),
            ("<<", TokenKind.SHL),
            ("<=", TokenKind.LE),
            ("<", TokenKind.LT),
            ("..=", TokenKind.DOTDOTEQ),
            ("...", TokenKind.ELLIPSIS),
            ("..", TokenKind.DOTDOT),
            (".", TokenKind.DOT),
            ("+%", TokenKind.PLUS_WRAP),
            ("+|", TokenKind.PLUS_SAT),
            ("+=", TokenKind.PLUS_EQ),
            ("+", TokenKind.PLUS),
        ):
            found = punctuation_lookup(text)
            self.assertIsNotNone(found, text)
            assert found is not None
            self.assertEqual(found[0], text, text)
            self.assertIs(found[1], expected, text)

    def test_table_is_sorted_longest_first(self) -> None:
        lengths = [len(spelling) for spelling, _ in PUNCTUATION_BY_LENGTH]
        self.assertEqual(lengths, sorted(lengths, reverse=True))

    def test_underscore_is_not_punctuation(self) -> None:
        # It comes out of the identifier scanner, so _اسم stays one IDENT.
        self.assertNotIn("_", PUNCTUATION)
        self.assertEqual(TokenKind.UNDERSCORE.text, "_")

    def test_no_and_or_not_ascii_aliases(self) -> None:
        # Part 2 §6: && || ! are not accepted; ! appears only inside !=.
        for spelling in ("&&", "||", "!"):
            self.assertNotIn(spelling, PUNCTUATION)

    def test_assign_kinds(self) -> None:
        self.assertIn(TokenKind.ASSIGN, ASSIGN_KINDS)
        self.assertIn(TokenKind.SHR_EQ, ASSIGN_KINDS)
        self.assertEqual(len(ASSIGN_KINDS), 11)
        self.assertTrue(ASSIGN_KINDS <= CONTINUES_LINE)


class TestLiteralPrefixes(unittest.TestCase):
    def test_the_three_prefixes_of_part_2_section_4(self) -> None:
        from ain.tokens import STRING_PREFIXES

        self.assertIs(STRING_PREFIXES[normalize_identifier("سي")], TokenKind.CSTRING)
        self.assertIs(STRING_PREFIXES[normalize_identifier("ب")], TokenKind.BSTRING)
        self.assertIs(STRING_PREFIXES[normalize_identifier("خام")], TokenKind.STRING)
        # they are ordinary words, so none of them may be reserved
        for prefix in ("سي", "ب", "خام"):
            self.assertFalse(is_reserved(normalize_identifier(prefix)), prefix)

    def test_byte_strings_are_in_the_subset(self) -> None:
        # Part 6 §2.1 lists ب"…" beside سي"…"; only خام"…" and """…""" are out.
        self.assertEqual(TokenKind.BSTRING.category, "literal")
        self.assertEqual(TokenKind.BSTRING.text, "")


class TestNewlineRuleTables(unittest.TestCase):
    def test_rule_two_kinds(self) -> None:
        for kind in (
            TokenKind.PLUS,
            TokenKind.SHL,
            TokenKind.KW_WA,
            TokenKind.KW_AW,
            TokenKind.KW_MESH,
            TokenKind.COMMA,
            TokenKind.COLON,
            TokenKind.KW_ZAYY,
            TokenKind.KW_WALLA,
            TokenKind.KW_YEB2A,
            TokenKind.PIPE,
            TokenKind.LPAREN,
            TokenKind.LBRACKET,
            TokenKind.LBRACE,
            TokenKind.ASSIGN,
        ):
            self.assertIn(kind, CONTINUES_LINE, kind.name)
        for kind in (TokenKind.IDENT, TokenKind.INT, TokenKind.RPAREN, TokenKind.KW_RAGGA3):
            self.assertNotIn(kind, CONTINUES_LINE, kind.name)

    def test_rule_three_kinds(self) -> None:
        # Part 2 §8 rule 3, exactly: «.», «والا», «يبقى», «)», «]», «}».
        self.assertEqual(
            CONTINUES_PREVIOUS_LINE,
            {
                TokenKind.DOT,
                TokenKind.KW_WALLA,
                TokenKind.KW_YEB2A,
                TokenKind.RPAREN,
                TokenKind.RBRACKET,
                TokenKind.RBRACE,
            },
        )
        # Part 2 §8: a line starting with -, * or & is never a continuation;
        # neither is one starting with a range, which begins a new statement.
        for kind in (
            TokenKind.MINUS,
            TokenKind.STAR,
            TokenKind.AMP,
            TokenKind.DOTDOT,
            TokenKind.DOTDOTEQ,
        ):
            self.assertNotIn(kind, CONTINUES_PREVIOUS_LINE, kind.name)

    def test_ranges_still_continue_a_line_that_ends_with_them(self) -> None:
        # Rule 2 counts every symbolic binary operator, «..» and «..=» included.
        for kind in (TokenKind.DOTDOT, TokenKind.DOTDOTEQ):
            self.assertIn(kind, CONTINUES_LINE, kind.name)


# --------------------------------------------------------------------------- #
# The Token dataclass                                                          #
# --------------------------------------------------------------------------- #


class TestToken(unittest.TestCase):
    def test_token_keeps_the_original_spelling(self) -> None:
        span = Span(0, 0, 1)
        token = Token(TokenKind.COMMA, ",", None, span)
        self.assertIs(token.kind, TokenKind.COMMA)
        self.assertEqual(token.text, ",")  # what was typed
        self.assertEqual(token.kind.text, "،")  # what the formatter writes
        self.assertEqual(token.describe(), ",")

    def test_ident_value_is_the_normalized_key(self) -> None:
        span = Span(0, 0, 3)
        token = Token(TokenKind.IDENT, "رجّعنا", normalize_identifier("رجّعنا"), span)
        self.assertEqual(token.key, "رجعنا")
        self.assertEqual(Token(TokenKind.INT, "٤٢", 42, span).key, "")

    def test_interp_hole_is_a_tuple(self) -> None:
        span = Span(0, 5, 8)
        hole = InterpHole("س + ١", "x", span)
        self.assertIsInstance(hole, tuple)
        self.assertEqual(hole, ("س + ١", "x", span))
        self.assertEqual(hole.expr_source, "س + ١")
        self.assertEqual(hole.format_spec, "x")
        self.assertIs(hole.span, span)

    def test_kind_text_and_category(self) -> None:
        self.assertEqual(TokenKind.KW_KHALLI.text, "خلي")
        self.assertEqual(TokenKind.KW_KHALLI.category, "keyword")
        self.assertTrue(TokenKind.KW_KHALLI.is_keyword)
        self.assertTrue(TokenKind.INT.is_literal)
        self.assertEqual(TokenKind.IDENT.text, "")
        self.assertEqual(str(TokenKind.NE), "≠")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
