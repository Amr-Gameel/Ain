"""Tokens, the keyword table and identifier normalization for عين-٠.

This module is pure data plus a handful of pure functions.  It is the single
source of truth shared by the lexer (which produces :class:`Token`), the parser
(which matches on :class:`TokenKind`) and the diagnostics (which print
:attr:`TokenKind.text`).

It follows **Part 2 as revised** (the code-point table of §1, the raw-scan rule
of §2, the seven normalization steps of §2.1, the 41 keywords of §9).

Contents
--------
* :class:`TokenKind` -- every token the lexer can produce: the 41 keywords
  (38 plain reserved words, the contextual ``على``, the merged ``طول ما`` and the
  merged ``على مسؤوليتي``), the literals, ``IDENT``, every operator and
  punctuation mark of §6, ``NEWLINE`` and ``EOF``.  Each member carries its
  canonical Arabic spelling in :attr:`TokenKind.text`.
* :func:`normalize_identifier` -- the full fold of §2.1.
* :func:`keyword_lookup` -- keyword recognition over a folded string, including
  the "try a final ``ة`` as ``ه`` and a final ``ه`` as ``ة``" rule.
* :data:`KEYWORDS`, :data:`PUNCTUATION` (with
  :data:`PUNCTUATION_BY_LENGTH` for maximal-munch scanning).
* The character tables of §1 and §2: :data:`WHITESPACE`,
  :data:`REJECTED_EVERYWHERE`, :data:`REJECTED_OUTSIDE_LITERALS`,
  :func:`is_id_raw`, :func:`is_id_start`, :func:`is_id_continue`.
* :data:`CONTINUES_LINE` / :data:`CONTINUES_PREVIOUS_LINE` -- the newline rule
  of §8 as data, so the lexer does not re-derive it.
* :class:`Token` -- kind, original spelling, decoded value, span.

Arabic/ASCII twins map to **one** kind: ``،`` and ``,`` are both ``COMMA``, ``؛``
and ``;`` are ``SEMI``, ``؟`` and ``?`` are ``QUESTION``, ``≠ ≤ ≥`` and
``!= <= >=`` are ``NE LE GE``.  :attr:`Token.text` keeps whichever spelling the
programmer typed, so the formatter can rewrite to the canonical form.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, Union

from .source import Span

__all__ = [
    "TokenKind",
    "Token",
    "DigitScript",
    "InterpHole",
    "InterpPart",
    "TokenValue",
    # keyword tables
    "KEYWORDS",
    "KEYWORD_ALIASES",
    "RESERVED_NON_KEYWORDS",
    "STAGE1_KEYWORDS",
    "keyword_lookup",
    "normalize_identifier",
    "is_reserved",
    # multi-word and contextual keywords
    "WHILE_FIRST_WORD",
    "WHILE_SECOND_WORD",
    "UNSAFE_FIRST_WORD",
    "UNSAFE_SECOND_WORD",
    "CONTEXTUAL_3ALA",
    "CONTEXTUAL_MOSHKELA",
    "CONTEXTUAL_QERA2A",
    # punctuation
    "PUNCTUATION",
    "PUNCTUATION_BY_LENGTH",
    "MAX_PUNCTUATION_LEN",
    "punctuation_lookup",
    "ASSIGN_KINDS",
    "CONTINUES_LINE",
    "CONTINUES_PREVIOUS_LINE",
    # character classes
    "WHITESPACE",
    "REJECTED_EVERYWHERE",
    "REJECTED_OUTSIDE_LITERALS",
    "ID_MARKS",
    "is_id_raw",
    "is_id_start",
    "is_id_continue",
    "is_valid_identifier",
    "digit_script",
    "digit_value",
    "fold_digits",
    "DECIMAL_POINTS",
    "ARABIC_DECIMAL_POINT",
    "REJECTED_THOUSANDS_SEPARATOR",
    "SIMPLE_ESCAPES",
    "STRING_PREFIXES",
]


# --------------------------------------------------------------------------- #
# TokenKind                                                                    #
# --------------------------------------------------------------------------- #


class TokenKind(Enum):
    """Every token kind of عين-٠.

    Members carry two attributes beyond the enum value:

    ``text``      the canonical spelling (``"خلي"``, ``"،"``, ``"≠"``,
                  ``"على مسؤوليتي"``).  Empty for kinds with no fixed spelling
                  (``IDENT``, ``INT``, ``EOF``).
    ``category``  ``"keyword"``, ``"literal"``, ``"ident"``, ``"punct"`` or
                  ``"structural"`` -- used by the formatter and diagnostics.

    The enum *value* is an opaque auto-assigned integer; never depend on it.
    Compare kinds, print ``kind.text``.
    """

    text: str
    category: str

    def __new__(cls, *args: object) -> "TokenKind":
        obj = object.__new__(cls)
        obj._value_ = len(cls.__members__) + 1
        return obj

    def __init__(self, text: str, category: str) -> None:
        self.text = text
        self.category = category

    # -- structural --------------------------------------------------------- #

    EOF = ("", "structural")
    #: A statement-terminating newline.  Part 2 §8: the lexer emits one only
    #: where a statement may end, and a run of blank or comment-only lines
    #: produces at most one.
    NEWLINE = ("\n", "structural")

    # -- identifiers and literals ------------------------------------------ #

    #: ``Token.text`` is the original spelling, ``Token.value`` the folded key.
    IDENT = ("", "ident")
    INT = ("", "literal")
    FLOAT = ("", "literal")
    #: ``"…"``, ``خام"…"`` and ``"""…"""`` with **no** interpolation.  ``value: str``.
    STRING = ("", "literal")
    #: ``"…"`` / ``"""…"""`` with at least one ``{…}``.  ``value: list[InterpPart]``.
    ISTRING = ("", "literal")
    #: ``سي"…"`` -- NUL-terminated bytes for FFI.  ``value: bytes`` (NUL included).
    CSTRING = ("", "literal")
    #: ``ب"…"`` -- a byte string, ``[]ثابت بايت``, need not be valid UTF-8.
    #: **In** عين-٠ (Part 6 §2.1 lists it beside ``سي"…"``); the PE writer needs
    #: it.  ``value: bytes``, escapes decoded, ``\xNN`` allowed, no NUL appended.
    BSTRING = ("", "literal")
    #: ``'ح'`` -- one Unicode scalar.  ``value: str`` of length 1.
    CHAR = ("", "literal")
    #: ``ب'a'`` -- one byte.  ``value: int`` in 0..255.
    BYTE = ("", "literal")

    # -- keywords: declarations and bindings (Part 2 §9.1) ------------------ #

    KW_KHALLI = ("خلي", "keyword")          # immutable binding
    KW_HOTT = ("حط", "keyword")             # mutable binding / mutable copy
    KW_THABET = ("ثابت", "keyword")         # compile-time constant; const qualifier
    KW_DALA = ("دالة", "keyword")           # function, closure, fn-pointer type
    KW_RAGGA3 = ("رجّع", "keyword")          # return
    KW_NOU3 = ("نوع", "keyword")            # struct / tagged union / alias
    KW_YA = ("يا", "keyword")               # variant marker
    KW_ITTIHAD = ("اتحاد", "keyword")       # untagged union            [stage 1]
    KW_SIFA = ("صفة", "keyword")            # trait                     [stage 1]
    KW_TABBA2 = ("طبّق", "keyword")          # impl block
    #: ``على`` -- **contextual** (Part 2 §2.2).  The lexer never produces it on
    #: its own: ``على مسؤوليتي`` becomes :attr:`UNSAFE`, and in a ``طبّق`` header
    #: the parser recognizes the identifier whose key is
    #: :data:`CONTEXTUAL_3ALA` and re-labels it.  Everywhere else ``على`` is an
    #: ordinary identifier, which is what keeps the name ``علي`` usable.
    KW_3ALA = ("على", "keyword")
    KW_3AAM = ("عام", "keyword")            # public visibility; عام(قراءة) too
    KW_HAAT = ("هات", "keyword")            # import
    KW_MEN = ("من", "keyword")              # selective import
    KW_BESM = ("باسم", "keyword")           # import alias
    KW_BARRA = ("بره", "keyword")           # extern block (alias برا)
    KW_BA3DEEN = ("بعدين", "keyword")       # defer / errdefer
    #: The merged ``على مسؤوليتي`` (Part 2 §7) -- unsafe block or unsafe function.
    UNSAFE = ("على مسؤوليتي", "keyword")

    # -- keywords: control flow (Part 2 §9.2) ------------------------------- #

    KW_LAW = ("لو", "keyword")              # if; match guard
    KW_WALLA = ("والا", "keyword")          # else / else-if / or-else (alias ولا)
    KW_MA = ("ما", "keyword")               # particle of لحد ما (and طول ما)
    KW_LAHAD = ("لحد", "keyword")           # until (with ما)
    KW_LEFF = ("لف", "keyword")             # infinite loop, may yield a value
    KW_LEKOLL = ("لكل", "keyword")          # for each
    KW_FI = ("في", "keyword")               # "in", inside لكل
    KW_OKHROG = ("اخرج", "keyword")         # break
    KW_KAMMEL = ("كمّل", "keyword")          # continue
    KW_SHOUF = ("شوف", "keyword")           # match
    KW_YEB2A = ("يبقى", "keyword")          # match arm separator
    KW_FIH = ("فيه", "keyword")             # optional binding / constructor / pattern
    KW_MAFISH = ("مفيش", "keyword")         # none (alias مافيش)
    KW_WA = ("و", "keyword")                # logical and (must be space-separated)
    KW_AW = ("أو", "keyword")               # logical or
    KW_MESH = ("مش", "keyword")             # logical not, below the comparisons
    KW_ZAYY = ("زي", "keyword")             # cast
    #: The merged ``طول ما`` (Part 2 §7).  ``طول`` alone stays an identifier, so
    #: ``.طول`` is still the length field.
    WHILE = ("طول ما", "keyword")

    # -- keywords: values and types (Part 2 §9.3) --------------------------- #

    KW_SAHH = ("صح", "keyword")             # true
    KW_GHALAT = ("غلط", "keyword")          # false
    KW_DA = ("ده", "keyword")               # receiver, and Self in type position
    KW_AYY = ("أي", "keyword")              # trait object / opaque type [stage 1]
    KW_YAKHOD = ("ياخد", "keyword")         # by-value capture list     [stage 1]

    # -- separators and structure (Part 2 §6) ------------------------------- #

    COMMA = ("،", "punct")                  # ، and ,
    SEMI = ("؛", "punct")                   # ؛ and ;
    QUESTION = ("؟", "punct")               # ؟ and ? -- optional type / propagate
    COLON = (":", "punct")
    DOT = (".", "punct")
    DOTDOT = ("..", "punct")
    DOTDOTEQ = ("..=", "punct")
    ELLIPSIS = ("...", "punct")             # C varargs marker inside بره
    AT = ("@", "punct")                     # attribute / intrinsic sigil
    #: The wildcard.  Produced by the *identifier* scanner when the folded word
    #: is exactly ``_`` (so ``_اسم`` stays one IDENT), never by punctuation
    #: matching.
    UNDERSCORE = ("_", "punct")
    PIPE = ("|", "punct")                   # bitwise or; pattern alt; catch binding

    LPAREN = ("(", "punct")
    RPAREN = (")", "punct")
    LBRACKET = ("[", "punct")               # index, generics, arrays, slices
    RBRACKET = ("]", "punct")
    LBRACE = ("{", "punct")
    RBRACE = ("}", "punct")

    # -- operators (Part 2 §6) ---------------------------------------------- #

    PLUS = ("+", "punct")
    MINUS = ("-", "punct")
    STAR = ("*", "punct")                   # multiply, and prefix dereference
    SLASH = ("/", "punct")
    PERCENT = ("%", "punct")

    PLUS_WRAP = ("+%", "punct")
    MINUS_WRAP = ("-%", "punct")
    STAR_WRAP = ("*%", "punct")

    PLUS_SAT = ("+|", "punct")
    MINUS_SAT = ("-|", "punct")
    STAR_SAT = ("*|", "punct")

    AMP = ("&", "punct")                    # bitwise and, and prefix address-of
    CARET = ("^", "punct")
    TILDE = ("~", "punct")
    SHL = ("<<", "punct")
    SHR = (">>", "punct")

    EQ = ("==", "punct")
    NE = ("≠", "punct")                     # ≠ and !=
    LT = ("<", "punct")
    GT = (">", "punct")
    LE = ("≤", "punct")                     # ≤ and <=
    GE = ("≥", "punct")                     # ≥ and >=

    ASSIGN = ("=", "punct")
    PLUS_EQ = ("+=", "punct")
    MINUS_EQ = ("-=", "punct")
    STAR_EQ = ("*=", "punct")
    SLASH_EQ = ("/=", "punct")
    PERCENT_EQ = ("%=", "punct")
    AMP_EQ = ("&=", "punct")
    PIPE_EQ = ("|=", "punct")
    CARET_EQ = ("^=", "punct")
    SHL_EQ = ("<<=", "punct")
    SHR_EQ = (">>=", "punct")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"TokenKind.{self.name}"

    def __str__(self) -> str:
        return self.text or self.name

    @property
    def is_keyword(self) -> bool:
        return self.category == "keyword"

    @property
    def is_literal(self) -> bool:
        return self.category == "literal"


# --------------------------------------------------------------------------- #
# Token values                                                                 #
# --------------------------------------------------------------------------- #


class DigitScript(Enum):
    """Which digit script a numeric literal was written in (Part 1 §5.3).

    Kept on the token and on the AST literal so ``عين نضّف`` can round-trip a
    file without changing digit script.  It has no effect on the value.

    :attr:`EXTENDED_ARABIC_INDIC` (the Persian digits ``۰-۹``) is **rejected**
    outside string literals (Part 2 §1); the class exists so the lexer can name
    what it found in the fix-it «أرقام فارسية: استخدم ٠–٩ أو 0–9».
    """

    WESTERN = "0-9"
    ARABIC_INDIC = "٠-٩"
    EXTENDED_ARABIC_INDIC = "۰-۹"


class InterpHole(NamedTuple):
    """One ``{تعبير}`` or ``{تعبير:مواصفة}`` inside an ``ISTRING``.

    The lexer does **not** parse the expression (Part 2 §4.1, Part 3 §7.9): it
    hands over the raw source text plus the span it occupied, and the parser
    re-lexes and parses that text with the ordinary expression grammar.

    ``expr_source``   the text between ``{`` and the format-spec ``:`` (or ``}``);
                      the lexer finds the end by counting ``( [ {`` depth and
                      skipping nested string, char and byte literals whole.
    ``format_spec``   the text after the first ``:`` at depth zero, or ``None``
                      when there is none.  In عين-٠ only ``None`` and ``"x"``
                      are accepted (Part 6 §2.1).
    ``span``          the span of ``expr_source`` inside the *original* file, so
                      diagnostics from the re-parsed expression point at the
                      real characters.
    """

    expr_source: str
    format_spec: str | None
    span: Span


#: A piece of an interpolated string: literal text, or a hole.
InterpPart = Union[str, InterpHole]

#: What :attr:`Token.value` may hold, by kind::
#:
#:     IDENT            str      the folded key (Token.text keeps the spelling)
#:     INT              int
#:     FLOAT            float
#:     STRING           str      escapes already decoded
#:     ISTRING          list[InterpPart]
#:     CSTRING          bytes    UTF-8, NUL-terminated
#:     BSTRING          bytes    raw bytes, no NUL
#:     CHAR             str      exactly one Unicode scalar
#:     BYTE             int      0..255
#:     everything else  None
TokenValue = Union[int, float, str, bytes, list, None]


@dataclass
class Token:
    """One lexical token.

    ``kind``   what it is.
    ``text``   **the original spelling**, exactly as it appears in the source:
               ``","`` when the programmer typed a comma, ``"رجع"`` when the
               shadda was left out.  The formatter rewrites from this.
    ``value``  the decoded value; see :data:`TokenValue`.  For ``IDENT`` it is
               the folded key, so the parser never re-normalizes.
    ``span``   where the token is, including any prefix (``سي"``, ``ب'``) and,
               for :attr:`TokenKind.WHILE` and :attr:`TokenKind.UNSAFE`, both
               words and the whitespace between them.
    """

    kind: TokenKind
    text: str
    value: TokenValue
    span: Span

    def is_kind(self, *kinds: TokenKind) -> bool:
        return self.kind in kinds

    @property
    def key(self) -> str:
        """The folded key of an ``IDENT`` (empty for any other kind)."""
        return self.value if self.kind is TokenKind.IDENT and isinstance(self.value, str) else ""

    def describe(self) -> str:
        """How this token is named in a diagnostic."""
        if self.kind is TokenKind.EOF:
            return "آخر الملف"
        if self.kind is TokenKind.NEWLINE:
            return "آخر السطر"
        return self.text

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        if self.value is None:
            return f"Token({self.kind.name}, {self.text!r})"
        return f"Token({self.kind.name}, {self.text!r}, {self.value!r})"


# --------------------------------------------------------------------------- #
# The code-point table (Part 2 §1)                                             #
# --------------------------------------------------------------------------- #

#: Whitespace outside string literals.  ``\n`` is *not* here -- it is
#: :attr:`TokenKind.NEWLINE`.  ZWNJ and ZWJ are token separators, never part of
#: an identifier (``خلي‌س`` is ``خلي`` then ``س``).  LRM/RLM are whitespace, and
#: the formatter emits an RLM before a Latin-leading line.
WHITESPACE = frozenset(
    "\t\r  "
    + "".join(chr(c) for c in range(0x2000, 0x200B))  # U+2000..U+200A
    + "  　"
    + "‎‏"  # LRM, RLM
    + "‌‍"  # ZWNJ, ZWJ
)

#: Rejected **everywhere**, comments and string literals included: the
#: Trojan-Source set (Part 1 §5.6).  A string that genuinely needs one writes
#: ``\u{202E}``.
REJECTED_EVERYWHERE = frozenset(
    [chr(c) for c in range(0x202A, 0x202F)]  # 202A..202E embeddings/overrides
    + [chr(c) for c in range(0x2066, 0x206A)]  # 2066..2069 isolates
    + ["؜"]  # ARABIC LETTER MARK
)

#: Rejected outside string, character and byte literals (kept verbatim inside).
#: U+FEFF is only legal at offset 0, where it is the BOM the reader strips.
REJECTED_OUTSIDE_LITERALS = frozenset(
    ["⁠", "­", "﻿", "﴾", "﴿", "۝", "۞", "۩"]
    + [chr(c) for c in range(0x06F0, 0x06FA)]  # Extended Arabic-Indic digits
)

#: U+066C ARABIC THOUSANDS SEPARATOR: rejected, it looks like ``،`` (Part 1 §5.3).
REJECTED_THOUSANDS_SEPARATOR = "٬"

#: U+066B, the Arabic decimal point.  Accepted only between two Arabic-Indic
#: digits (Part 2 §3); ``.`` works with either script.
ARABIC_DECIMAL_POINT = "٫"
DECIMAL_POINTS = frozenset({".", ARABIC_DECIMAL_POINT})

#: The escapes valid in every literal form (Part 2 §4).  ``\u{…}`` takes 1-6 hex
#: digits; ``\xNN`` is valid only inside ``ب'…'``, ``سي"…"`` and ``ب"…"``; there
#: is no ``\{`` -- braces are escaped by doubling.
SIMPLE_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "0": "\0",
    "\\": "\\",
    '"': '"',
    "'": "'",
}

#: Literal prefixes, folded, mapped to the kind they introduce.  ``سي"…"`` and
#: ``ب"…"`` (and ``ب'…'``) are **in** عين-٠; ``خام"…"`` and ``"""…"""`` are
#: stage 1 (Part 6 §2.1), but the lexer still recognizes ``خام`` so the
#: diagnostic can be «مش موجود في عين-٠» instead of "unexpected identifier".
STRING_PREFIXES: dict[str, TokenKind] = {}


# --------------------------------------------------------------------------- #
# Identifier scanning and folding (Part 2 §2, §2.1)                            #
# --------------------------------------------------------------------------- #

# Marks stripped by step 2: the tashkeel block U+064B..U+065F, the superscript
# alef U+0670, the Mn marks in U+06D6..U+06ED, and tatweel U+0640.  The Mn set
# is computed rather than listed so U+06DD/U+06DE/U+06E9 (which are not Mn and
# are rejected outright by §1) can never slip in.
ID_MARKS = frozenset(
    [chr(c) for c in range(0x064B, 0x0660)]
    + ["ٰ", "ـ"]
    + [chr(c) for c in range(0x06D6, 0x06EE) if unicodedata.category(chr(c)) == "Mn"]
)

#: Letter ranges of ``IdStart`` **after** folding (Part 2 §2).  U+0621 (ء) and
#: U+0640 (tatweel) are absent on purpose: they never survive the fold.
_ID_START_RANGES: tuple[tuple[int, int], ...] = (
    (0x0622, 0x063A),  # آ أ ؤ إ ئ ا ب … غ
    (0x0641, 0x064A),  # ف … ي (including ى U+0649, which folds to ي)
    (0x066E, 0x066F),
    (0x0671, 0x06D3),  # ٱ, Persian ک ی ھ, and the loanword letters گ پ چ ژ ڤ
    (0x06FA, 0x06FF),
    (0x0750, 0x077F),  # Arabic Supplement
)

_PRESENTATION_RANGES = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFE))

_ARABIC_INDIC_ZERO = 0x0660
_EXTENDED_ARABIC_INDIC_ZERO = 0x06F0


def is_id_start(ch: str) -> bool:
    """May ``ch`` start an identifier **after folding** (Part 2 §2)?"""
    if ch == "_" or ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
        return True
    code = ord(ch)
    return any(low <= code <= high for low, high in _ID_START_RANGES)


def is_id_continue(ch: str) -> bool:
    """May ``ch`` continue an identifier **after folding**: ``IdStart`` or ``0-9``."""
    return is_id_start(ch) or ("0" <= ch <= "9")


def is_id_raw(ch: str) -> bool:
    """May ``ch`` be part of a **raw** identifier run (Part 2 §2, ``IdRaw``)?

    The lexer takes the longest run of these, folds it with
    :func:`normalize_identifier`, and only then asks whether the result is a
    keyword, an identifier or the error «اسم فاضي بعد التطبيع».  The class is
    wider than ``IdStart``/``IdCont`` because it must also swallow what the fold
    removes: the hamza ``ء``, tatweel, the combining marks, the Arabic
    Presentation Forms and the Arabic-Indic digits.
    """
    if is_id_continue(ch) or ch == "ء" or ch in ID_MARKS:
        return True
    code = ord(ch)
    if _ARABIC_INDIC_ZERO <= code <= _ARABIC_INDIC_ZERO + 9:
        return True
    return any(low <= code <= high for low, high in _PRESENTATION_RANGES)


def is_valid_identifier(folded: str) -> bool:
    """Does a folded word match ``IdStart IdCont*`` (Part 2 §2)?

    An empty result (``ـــ``, a lone ``ء``) and a result starting with a digit
    are both lexical errors, and this returns ``False`` for them.
    """
    if not folded:
        return False
    return is_id_start(folded[0]) and all(is_id_continue(c) for c in folded[1:])


def digit_script(ch: str) -> DigitScript | None:
    """Which digit script ``ch`` belongs to, or ``None`` if it is not a digit."""
    if "0" <= ch <= "9":
        return DigitScript.WESTERN
    code = ord(ch)
    if _ARABIC_INDIC_ZERO <= code <= _ARABIC_INDIC_ZERO + 9:
        return DigitScript.ARABIC_INDIC
    if _EXTENDED_ARABIC_INDIC_ZERO <= code <= _EXTENDED_ARABIC_INDIC_ZERO + 9:
        return DigitScript.EXTENDED_ARABIC_INDIC
    return None


def digit_value(ch: str) -> int | None:
    """The 0..9 value of a digit in any of the three scripts."""
    script = digit_script(ch)
    if script is None:
        return None
    if script is DigitScript.WESTERN:
        return ord(ch) - 48
    if script is DigitScript.ARABIC_INDIC:
        return ord(ch) - _ARABIC_INDIC_ZERO
    return ord(ch) - _EXTENDED_ARABIC_INDIC_ZERO


def fold_digits(text: str) -> str:
    """Fold every digit in ``text`` to ASCII.

    Step 7 of §2.1 folds only ``٠-٩`` inside identifiers; this helper also folds
    ``۰-۹`` so a numeric-literal scanner can reuse it after the lexer has
    reported the "Persian digits" error and decided to keep going.
    """
    return "".join(str(digit_value(ch)) if digit_script(ch) is not None else ch for ch in text)


# Step 3: hamza carriers.  A standalone ء (U+0621) is dropped, so it maps to "".
_HAMZA_FOLD = {
    "أ": "ا",  # أ -> ا
    "إ": "ا",  # إ -> ا
    "آ": "ا",  # آ -> ا
    "ٱ": "ا",  # ٱ -> ا
    "ؤ": "و",  # ؤ -> و
    "ئ": "ي",  # ئ -> ي
    "ء": "",        # ء dropped
}

# Steps 4 and 5.  گ پ چ ژ ڤ are deliberately absent: they stay distinct letters.
_LETTER_FOLD = {
    "ى": "ي",  # ى -> ي   (step 4, in every position)
    "ک": "ك",  # ک -> ك   (step 5, Persian/Urdu)
    "ی": "ي",  # ی -> ي
    "ھ": "ه",  # ھ -> ه
}


def _decompose_presentation(text: str) -> str:
    """Step 1: NFKD, restricted to the Arabic Presentation Forms blocks.

    General NFKC/NFKD is deliberately *not* applied (§2.1): it would touch
    ligatures and symbols in surprising ways.  Only characters in
    U+FB50..U+FDFF and U+FE70..U+FEFE are decomposed, each on its own.
    """
    if not any(low <= ord(ch) <= high for ch in text for low, high in _PRESENTATION_RANGES):
        return text
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if any(low <= code <= high for low, high in _PRESENTATION_RANGES):
            out.append(unicodedata.normalize("NFKD", ch))
        else:
            out.append(ch)
    return "".join(out)


def normalize_identifier(text: str) -> str:
    """The folded key of an identifier or keyword (Part 2 §2.1, all seven steps).

    ::

        normalize_identifier("رجّع")     == "رجع"       # shadda stripped
        normalize_identifier("وإلا")     == "والا"      # hamza folded
        normalize_identifier("يبقى")     == "يبقي"      # alef maqsura folded
        normalize_identifier("ص٣٢")      == "ص32"       # digits folded
        normalize_identifier("دالة")     != normalize_identifier("داله")  # ة stays

    The compiler stores the *first-seen spelling* of every identifier for
    diagnostics (that is :attr:`Token.text`); every comparison uses this key.
    ZWNJ and ZWJ are **not** handled here: they are whitespace and a token
    separator, so they never reach this function (Part 2 §1).
    """
    text = _decompose_presentation(text)                             # 1
    out: list[str] = []
    for ch in text:
        if ch in ID_MARKS:                                           # 2
            continue
        folded = _HAMZA_FOLD.get(ch)                                 # 3
        if folded is None:
            folded = _LETTER_FOLD.get(ch, ch)                        # 4, 5
        if folded and _ARABIC_INDIC_ZERO <= ord(folded) <= _ARABIC_INDIC_ZERO + 9:
            folded = str(ord(folded) - _ARABIC_INDIC_ZERO)           # 7
        out.append(folded)
    return "".join(out)                                              # 6: ة/ه kept apart


# --------------------------------------------------------------------------- #
# The keyword table (Part 2 §9)                                                #
# --------------------------------------------------------------------------- #

# 41 keyword kinds: 38 plain reserved words, the contextual ``على``, and the two
# merged tokens ``طول ما`` (WHILE) and ``على مسؤوليتي`` (UNSAFE).  Part 2 §2.2
# counts the same 41 as "39 reserved words (the 38 plain ones plus the merged
# ``على مسؤوليتي``) plus the two contextual keywords ``طول ما`` and ``على``".
# Nothing else is
# a keyword: ``مشكلة`` is an ordinary prelude name the parser recognizes only in
# ``بعدين لو مشكلة``, and the built-in type names (``ص٣٢``, ``نص``, …) live in the
# universe scope and may be shadowed (Part 2 §2.2).
_MERGED_OR_CONTEXTUAL = (TokenKind.WHILE, TokenKind.UNSAFE, TokenKind.KW_3ALA)

_PLAIN_KEYWORDS: tuple[TokenKind, ...] = tuple(
    kind
    for kind in TokenKind
    if kind.category == "keyword" and kind not in _MERGED_OR_CONTEXTUAL
)

#: Extra spellings the lexer accepts for a keyword, beyond the fold of the
#: canonical spelling (Part 2 §2.2).  The formatter rewrites them.
KEYWORD_ALIASES: dict[str, TokenKind] = {}


def _register_aliases() -> None:
    for spelling, kind in (
        ("ولا", TokenKind.KW_WALLA),   # after } or an expression it cannot mean "nor"
        ("وإلا", TokenKind.KW_WALLA),  # folds to والا on its own; spelled out for clarity
        ("مافيش", TokenKind.KW_MAFISH),
        ("برا", TokenKind.KW_BARRA),
    ):
        KEYWORD_ALIASES[normalize_identifier(spelling)] = kind


_register_aliases()

#: ``folded spelling -> TokenKind`` for every plain keyword and alias.  Use
#: :func:`keyword_lookup`, which also applies the ``ة``/``ه`` rule.
#:
#: ``على`` is **not** in this table (it is contextual, §2.2) and neither are the
#: two merged tokens: the lexer produces those itself.
KEYWORDS: dict[str, TokenKind] = {
    **{normalize_identifier(kind.text): kind for kind in _PLAIN_KEYWORDS},
    **KEYWORD_ALIASES,
}

#: Words that may never be an identifier but never produce a token of their own.
#:
#: ``مسؤوليتي`` only ever appears as the second half of :attr:`TokenKind.UNSAFE`;
#: on its own it is a reserved word (Part 2 §2.2, "Decision (stage 0)"), and the
#: lexer rejects it with :func:`ain.diagnostics.reserved_word`.  All three folded
#: keys are listed because the three spellings ``مسؤوليتي``/``مسئوليتي``/
#: ``مسوليتي`` fold apart (§2.1: ``ؤ`` gives a double waw, ``ئ`` gives a yeh).
RESERVED_NON_KEYWORDS: frozenset[str] = frozenset(
    normalize_identifier(s) for s in ("مسؤوليتي", "مسئوليتي", "مسوليتي")
)

#: Reserved in عين-٠ but rejected with «ده من المرحلة ١» (Part 6 §2.2).
STAGE1_KEYWORDS: frozenset[TokenKind] = frozenset(
    {TokenKind.KW_SIFA, TokenKind.KW_AYY, TokenKind.KW_ITTIHAD, TokenKind.KW_YAKHOD}
)

#: The two words the lexer merges into :attr:`TokenKind.WHILE`, folded.  They
#: must be adjacent on one line; ``طول`` alone stays an identifier.
WHILE_FIRST_WORD = normalize_identifier("طول")
WHILE_SECOND_WORD = normalize_identifier("ما")

#: The two words the lexer merges into :attr:`TokenKind.UNSAFE`, folded.  The
#: second word has three folded spellings, all accepted -- see
#: :data:`RESERVED_NON_KEYWORDS`.
UNSAFE_FIRST_WORD = normalize_identifier("على")
UNSAFE_SECOND_WORD = RESERVED_NON_KEYWORDS

#: The folded key of ``على``.  The lexer uses it for the ``على مسؤوليتي`` merge;
#: the parser uses it to recognize the ``طبّق [صفة] على نوع`` header.  Note that
#: ``علي`` folds to the same key and is a perfectly ordinary name everywhere
#: else (Part 2 §2.2).
CONTEXTUAL_3ALA = UNSAFE_FIRST_WORD

#: The folded key of ``مشكلة``.  It is *not* a keyword: the parser recognizes it
#: only in the fixed sequence ``بعدين لو مشكلة`` (Part 2 §2.2, Part 3 §3).
CONTEXTUAL_MOSHKELA = normalize_identifier("مشكلة")

#: The folded key of ``قراءة``.  Not a keyword either: it is the one word the
#: grammar allows inside ``عام( … )`` (Part 3 §1, ``vis``).
CONTEXTUAL_QERA2A = normalize_identifier("قراءة")


def keyword_lookup(folded: str) -> TokenKind | None:
    """The keyword kind of an already-folded word, or ``None``.

    Beyond the table, a final ``ه`` is also tried as ``ة`` and a final ``ة`` as
    ``ه`` (Part 2 §2.1 step 6), because only ``دالة``/``صفة`` end in ``ة`` and
    only ``بره``/``فيه`` end in ``ه``::

        keyword_lookup(normalize_identifier("داله")) is TokenKind.KW_DALA
        keyword_lookup(normalize_identifier("برة"))  is TokenKind.KW_BARRA

    Prelude names get no such forgiveness -- ``قايمه`` is not ``قايمة`` -- because
    they are ordinary identifiers.

    Three kinds never come out of here: ``طول`` and ``على`` are merged or
    contextual, and ``مسؤوليتي`` is in :data:`RESERVED_NON_KEYWORDS`.
    """
    kind = KEYWORDS.get(folded)
    if kind is not None:
        return kind
    if folded.endswith("ة"):
        return KEYWORDS.get(folded[:-1] + "ه")
    if folded.endswith("ه"):
        return KEYWORDS.get(folded[:-1] + "ة")
    return None


def is_reserved(folded: str) -> bool:
    """May a folded word **not** be used as an identifier (Part 2 §2.2)?

    True for the 38 plain keywords and their aliases, and for
    :data:`RESERVED_NON_KEYWORDS`.

    Explicitly **False** for the two contextual first words, which the spec
    keeps usable as names:

    * ``طول`` -- so ``.طول`` is the length field and ``خلي طول = ٥`` compiles;
    * ``على`` -- so ``علي``, which folds to the same key and is the commonest
      Egyptian given name, stays a legal variable and field name.
    """
    if folded in RESERVED_NON_KEYWORDS:
        return True
    if folded in (WHILE_FIRST_WORD, CONTEXTUAL_3ALA):
        return False
    return keyword_lookup(folded) is not None


# --------------------------------------------------------------------------- #
# Punctuation and operators (Part 2 §6)                                        #
# --------------------------------------------------------------------------- #

#: Every accepted spelling of every operator and punctuation mark.  Arabic and
#: ASCII twins map to the same kind.  ``_`` is deliberately absent: it comes out
#: of the identifier scanner (see :attr:`TokenKind.UNDERSCORE`).
PUNCTUATION: dict[str, TokenKind] = {
    # three characters
    "<<=": TokenKind.SHL_EQ,
    ">>=": TokenKind.SHR_EQ,
    "...": TokenKind.ELLIPSIS,
    "..=": TokenKind.DOTDOTEQ,
    # two characters
    "..": TokenKind.DOTDOT,
    "==": TokenKind.EQ,
    "!=": TokenKind.NE,
    "<=": TokenKind.LE,
    ">=": TokenKind.GE,
    "<<": TokenKind.SHL,
    ">>": TokenKind.SHR,
    "+=": TokenKind.PLUS_EQ,
    "-=": TokenKind.MINUS_EQ,
    "*=": TokenKind.STAR_EQ,
    "/=": TokenKind.SLASH_EQ,
    "%=": TokenKind.PERCENT_EQ,
    "&=": TokenKind.AMP_EQ,
    "|=": TokenKind.PIPE_EQ,
    "^=": TokenKind.CARET_EQ,
    "+%": TokenKind.PLUS_WRAP,
    "-%": TokenKind.MINUS_WRAP,
    "*%": TokenKind.STAR_WRAP,
    "+|": TokenKind.PLUS_SAT,
    "-|": TokenKind.MINUS_SAT,
    "*|": TokenKind.STAR_SAT,
    # one character -- Arabic canonical forms
    "،": TokenKind.COMMA,
    "؛": TokenKind.SEMI,
    "؟": TokenKind.QUESTION,
    "≠": TokenKind.NE,
    "≤": TokenKind.LE,
    "≥": TokenKind.GE,
    # one character -- ASCII twins and the bidi-neutral marks
    ",": TokenKind.COMMA,
    ";": TokenKind.SEMI,
    "?": TokenKind.QUESTION,
    ":": TokenKind.COLON,
    ".": TokenKind.DOT,
    "=": TokenKind.ASSIGN,
    "@": TokenKind.AT,
    "|": TokenKind.PIPE,
    "(": TokenKind.LPAREN,
    ")": TokenKind.RPAREN,
    "[": TokenKind.LBRACKET,
    "]": TokenKind.RBRACKET,
    "{": TokenKind.LBRACE,
    "}": TokenKind.RBRACE,
    "+": TokenKind.PLUS,
    "-": TokenKind.MINUS,
    "*": TokenKind.STAR,
    "/": TokenKind.SLASH,
    "%": TokenKind.PERCENT,
    "&": TokenKind.AMP,
    "^": TokenKind.CARET,
    "~": TokenKind.TILDE,
    "<": TokenKind.LT,
    ">": TokenKind.GT,
}

MAX_PUNCTUATION_LEN = max(len(spelling) for spelling in PUNCTUATION)

#: The same table sorted longest spelling first, for maximal-munch scanning::
#:
#:     for spelling, kind in PUNCTUATION_BY_LENGTH:
#:         if text.startswith(spelling, pos): ...
PUNCTUATION_BY_LENGTH: tuple[tuple[str, TokenKind], ...] = tuple(
    sorted(PUNCTUATION.items(), key=lambda item: -len(item[0]))
)


def punctuation_lookup(text: str, pos: int = 0) -> tuple[str, TokenKind] | None:
    """Longest punctuation spelling at ``text[pos:]``, or ``None``."""
    for spelling, kind in PUNCTUATION_BY_LENGTH:
        if text.startswith(spelling, pos):
            return spelling, kind
    return None


#: Compound and plain assignment operators (statements only, Part 3 §3).
ASSIGN_KINDS: frozenset[TokenKind] = frozenset(
    {
        TokenKind.ASSIGN,
        TokenKind.PLUS_EQ,
        TokenKind.MINUS_EQ,
        TokenKind.STAR_EQ,
        TokenKind.SLASH_EQ,
        TokenKind.PERCENT_EQ,
        TokenKind.AMP_EQ,
        TokenKind.PIPE_EQ,
        TokenKind.CARET_EQ,
        TokenKind.SHL_EQ,
        TokenKind.SHR_EQ,
    }
)

# --------------------------------------------------------------------------- #
# The newline rule (Part 2 §8) as data                                         #
# --------------------------------------------------------------------------- #

#: Rule 2: when the **last** token on a line has one of these kinds, the newline
#: is plain whitespace and no ``NEWLINE`` is emitted.  It is every binary
#: operator (symbolic, and the words ``و أو زي والا``), the prefix ``مش``, ``،``,
#: ``=`` and the compound assignments, ``:``, ``يبقى``, ``|`` and the opening
#: brackets.
#:
#: (Rule 1 -- newlines inside an unclosed ``(`` or ``[``, with a ``{`` opened
#: inside one restoring statement mode until its ``}`` -- is a bracket *stack*
#: the lexer keeps itself.)
CONTINUES_LINE: frozenset[TokenKind] = (
    frozenset(
        {
            # symbolic binary operators
            TokenKind.PLUS,
            TokenKind.MINUS,
            TokenKind.STAR,
            TokenKind.SLASH,
            TokenKind.PERCENT,
            TokenKind.PLUS_WRAP,
            TokenKind.MINUS_WRAP,
            TokenKind.STAR_WRAP,
            TokenKind.PLUS_SAT,
            TokenKind.MINUS_SAT,
            TokenKind.STAR_SAT,
            TokenKind.AMP,
            TokenKind.PIPE,
            TokenKind.CARET,
            TokenKind.SHL,
            TokenKind.SHR,
            TokenKind.EQ,
            TokenKind.NE,
            TokenKind.LT,
            TokenKind.GT,
            TokenKind.LE,
            TokenKind.GE,
            TokenKind.DOTDOT,
            TokenKind.DOTDOTEQ,
            # word operators
            TokenKind.KW_WA,
            TokenKind.KW_AW,
            TokenKind.KW_ZAYY,
            TokenKind.KW_WALLA,
            TokenKind.KW_MESH,
            # separators and the named continuations
            TokenKind.COMMA,
            TokenKind.COLON,
            TokenKind.KW_YEB2A,
            # opening brackets
            TokenKind.LPAREN,
            TokenKind.LBRACKET,
            TokenKind.LBRACE,
        }
    )
    | ASSIGN_KINDS
)

#: Rule 3: when the **first** token of the next non-blank, non-comment line has
#: one of these kinds, the preceding newline is plain whitespace: a method chain
#: (``.``), ``والا``, ``يبقى``, or a closing bracket ``)`` ``]`` ``}``.
#:
#: These six and no others.  ``..`` and ``..=`` are deliberately **absent**: §8
#: names the member-access ``.`` only, and maximal munch means a line that opens
#: with ``..ب`` starts a range expression, i.e. a new statement.
CONTINUES_PREVIOUS_LINE: frozenset[TokenKind] = frozenset(
    {
        TokenKind.DOT,
        TokenKind.KW_WALLA,
        TokenKind.KW_YEB2A,
        TokenKind.RPAREN,
        TokenKind.RBRACKET,
        TokenKind.RBRACE,
    }
)

# Literal prefixes, folded (they are ordinary Arabic words in source).
STRING_PREFIXES.update(
    {
        normalize_identifier("سي"): TokenKind.CSTRING,
        normalize_identifier("ب"): TokenKind.BSTRING,  # also ب'…' -> BYTE
        normalize_identifier("خام"): TokenKind.STRING,  # raw: no escapes  [stage 1]
    }
)
