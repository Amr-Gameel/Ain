"""Tokens, the keyword table and identifier normalization for عين-٠.

This module is pure data plus three pure functions.  It is the single source of
truth shared by the lexer (which produces :class:`Token`), the parser (which
matches on :class:`TokenKind`) and the diagnostics (which print
:attr:`TokenKind.text`).

Contents
--------
* :class:`TokenKind` -- every token the لغة عين lexer can produce: the 41
  keywords of Part 2 §9 (40 reserved words plus the merged ``طول ما``), the
  literals, ``IDENT``, every operator and punctuation mark of Part 2 §6,
  ``NEWLINE`` and ``EOF``.  Each member carries the **canonical Arabic
  spelling** in :attr:`TokenKind.text`.
* :func:`normalize_identifier` -- the full normalization table of Part 2 §2.1.
* :func:`keyword_lookup` -- keyword recognition over a normalized string,
  including the "try a final ``ة`` as ``ه``" rule.
* :data:`KEYWORDS`, :data:`PUNCTUATION` -- the lookup tables, and
  :data:`PUNCTUATION_BY_LENGTH` for maximal-munch scanning.
* :data:`CONTINUES_LINE` / :data:`CONTINUES_PREVIOUS_LINE` -- the newline rule
  of Part 2 §8 as data, so the lexer does not re-derive it.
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
    "KEYWORDS",
    "KEYWORD_ALIASES",
    "STAGE1_KEYWORDS",
    "PUNCTUATION",
    "PUNCTUATION_BY_LENGTH",
    "MAX_PUNCTUATION_LEN",
    "CONTINUES_LINE",
    "CONTINUES_PREVIOUS_LINE",
    "ASSIGN_KINDS",
    "normalize_identifier",
    "keyword_lookup",
    "punctuation_lookup",
    "is_id_start",
    "is_id_continue",
    "digit_script",
    "digit_value",
    "fold_digits",
    "WHITESPACE",
    "REJECTED_CONTROLS",
    "DECIMAL_POINTS",
    "REJECTED_THOUSANDS_SEPARATOR",
    "CONTEXTUAL_MOSHKELA",
    "WHILE_FIRST_WORD",
    "WHILE_SECOND_WORD",
]


# --------------------------------------------------------------------------- #
# TokenKind                                                                    #
# --------------------------------------------------------------------------- #


class TokenKind(Enum):
    """Every token kind of عين-٠.

    Members carry two attributes beyond the enum value:

    ``text``      the canonical spelling (``"خلي"``, ``"،"``, ``"≠"``).  Empty for
                  kinds with no fixed spelling (``IDENT``, ``INT``, ``EOF``).
    ``category``  one of ``"keyword"``, ``"literal"``, ``"ident"``, ``"punct"``,
                  ``"structural"`` -- used by the formatter and by diagnostics.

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
    #: where a statement may end; newlines that continue a statement, and every
    #: newline inside ``(`` or ``[``, are plain whitespace and produce nothing.
    NEWLINE = ("\n", "structural")

    # -- identifiers and literals ------------------------------------------ #

    #: ``Token.text`` is the original spelling, ``Token.value`` the normalized key.
    IDENT = ("", "ident")
    INT = ("", "literal")
    FLOAT = ("", "literal")
    #: ``"…"`` with no interpolation, and ``"""…"""`` (stage 1).  ``value: str``.
    STRING = ("", "literal")
    #: ``"…{تعبير}…"``.  ``value: list[str | InterpHole]``.
    ISTRING = ("", "literal")
    #: ``سي"…"`` -- NUL-terminated bytes for FFI.  ``value: bytes`` (with the NUL).
    CSTRING = ("", "literal")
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
    KW_3ALA = ("على", "keyword")            # impl target; على مسؤوليتي
    KW_LELKOLL = ("للكل", "keyword")        # public visibility
    KW_HAAT = ("هات", "keyword")            # import
    KW_MEN = ("من", "keyword")              # selective import
    KW_BESM = ("باسم", "keyword")           # import alias
    KW_BARRA = ("بره", "keyword")           # extern block
    KW_MAS2OLEYTI = ("مسؤوليتي", "keyword")  # second word of على مسؤوليتي
    KW_BA3DEEN = ("بعدين", "keyword")       # defer / errdefer

    # -- keywords: control flow (Part 2 §9.2) ------------------------------- #

    KW_LAW = ("لو", "keyword")              # if; match guard
    KW_WALLA = ("والا", "keyword")          # else / else-if / or-else operator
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
    KW_MAFISH = ("مفيش", "keyword")         # none
    KW_WA = ("و", "keyword")                # logical and (must be space-separated)
    KW_AW = ("أو", "keyword")               # logical or
    KW_MESH = ("مش", "keyword")             # logical not
    KW_ZAYY = ("زي", "keyword")             # cast
    #: The merged ``طول ما`` (Part 2 §7).  ``طول`` alone stays an identifier.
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
    #: The wildcard.  Produced by the *identifier* scanner when the identifier is
    #: exactly ``_`` (so ``_اسم`` stays one IDENT), never by punctuation matching.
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
    """

    WESTERN = "0-9"
    ARABIC_INDIC = "٠-٩"
    EXTENDED_ARABIC_INDIC = "۰-۹"


class InterpHole(NamedTuple):
    """One ``{تعبير}`` or ``{تعبير:مواصفة}`` inside an ``ISTRING``.

    The lexer does **not** parse the expression (Part 2 §4.1 / Part 3 §7.9): it
    hands over the raw source text plus the span it occupied, and the parser
    re-lexes and parses that text with the ordinary expression grammar.

    ``expr_source``   the text between ``{`` and the format-spec ``:`` (or ``}``).
    ``format_spec``   the text after the first ``:`` at bracket depth zero, or
                      ``None`` when there is no specification.  In عين-٠ only
                      ``None`` and ``"x"`` are accepted (Part 6 §2.1).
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
#:     IDENT            str      the normalized key (Token.text keeps the spelling)
#:     INT              int
#:     FLOAT            float
#:     STRING           str      escapes already decoded
#:     ISTRING          list[InterpPart]
#:     CSTRING          bytes    UTF-8, NUL-terminated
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
               the normalized key, so the parser never re-normalizes.
    ``span``   where the token is, including any prefix (``سي"``, ``ب'``) and,
               for ``WHILE``, both words and the space between them.
    """

    kind: TokenKind
    text: str
    value: TokenValue
    span: Span

    def is_kind(self, *kinds: TokenKind) -> bool:
        return self.kind in kinds

    @property
    def key(self) -> str:
        """The normalized key of an ``IDENT`` (empty for any other kind)."""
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
# Character classes (Part 2 §1, §2)                                            #
# --------------------------------------------------------------------------- #

#: Whitespace outside string literals (Part 2 §1).  LRM/RLM are whitespace here
#: and rejected nowhere; the formatter emits RLM at the start of Latin-leading
#: lines.  ``\n`` is *not* in this set -- it is the NEWLINE token.
WHITESPACE = frozenset(" \t\r ‎‏")

#: Rejected everywhere in a source file, comments and strings included
#: (Part 1 §5.6, Part 2 §1): embeddings, overrides, isolates, ALM.
REJECTED_CONTROLS = frozenset(
    [chr(c) for c in range(0x202A, 0x202F)]  # 202A..202E
    + [chr(c) for c in range(0x2066, 0x206A)]  # 2066..2069
    + ["؜"]  # ARABIC LETTER MARK
)

#: Accepted decimal points (Part 1 §5.3).
DECIMAL_POINTS = frozenset(".٫")

#: U+066C ARABIC THOUSANDS SEPARATOR: rejected, it looks like ``،`` (Part 1 §5.3).
REJECTED_THOUSANDS_SEPARATOR = "٬"

# Arabic letter ranges of the IdStart table (Part 2 §2), plus the Arabic
# Presentation Forms.  The presentation forms are *not* in the specification's
# table, but step 1 of §2.1 exists to fold them, which is only reachable if the
# scanner accepts them first; see ARCHITECTURE.md, "Spec gaps".
_ID_LETTER_RANGES: tuple[tuple[int, int], ...] = (
    (0x0620, 0x064A),  # Arabic letters (includes ء..ي and tatweel U+0640)
    (0x066E, 0x06D3),  # Arabic letters continued (ٱ, Persian ک ی ھ, گ پ چ ژ ڤ)
    (0x06FA, 0x06FF),
    (0x0750, 0x077F),  # Arabic Supplement
    (0xFB50, 0xFDFF),  # Presentation Forms-A  (folded by normalization step 1)
    (0xFE70, 0xFEFF),  # Presentation Forms-B  (folded by normalization step 1)
)

#: Marks that normalization strips (step 2 of Part 2 §2.1).  They are accepted
#: *inside* an identifier so ``رجّع`` (with U+0651 SHADDA) scans as one word.
ID_MARKS = frozenset(
    [chr(c) for c in range(0x064B, 0x0656)]  # tashkeel 064B..0652 and 0653..0655
    + ["ٰ", "ـ", "‌", "‍"]  # superscript alef, tatweel, ZWNJ, ZWJ
)

_ARABIC_INDIC_ZERO = 0x0660
_EXTENDED_ARABIC_INDIC_ZERO = 0x06F0


def is_id_start(ch: str) -> bool:
    """May ``ch`` start an identifier (Part 2 §2)?"""
    if ch == "_" or ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
        return True
    code = ord(ch)
    return any(low <= code <= high for low, high in _ID_LETTER_RANGES)


def is_id_continue(ch: str) -> bool:
    """May ``ch`` continue an identifier (Part 2 §2, plus the strippable marks)?"""
    return is_id_start(ch) or digit_script(ch) is not None or ch in ID_MARKS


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
    """Step 7 of Part 2 §2.1: both Arabic digit scripts fold to ASCII."""
    return "".join(str(digit_value(ch)) if digit_script(ch) is not None else ch for ch in text)


# --------------------------------------------------------------------------- #
# Normalization (Part 2 §2.1)                                                  #
# --------------------------------------------------------------------------- #

_PRESENTATION_RANGES = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))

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

    General NFKC/NFKD is deliberately *not* applied (Part 2 §2.1): it would
    touch ligatures and symbols in surprising ways.  Only characters in
    U+FB50..U+FDFF and U+FE70..U+FEFF are decomposed, each on its own.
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
    """
    text = _decompose_presentation(text)                             # 1
    out: list[str] = []
    for ch in text:
        if ch in ID_MARKS:                                           # 2
            continue
        folded = _HAMZA_FOLD.get(ch)                                 # 3
        if folded is None:
            folded = _LETTER_FOLD.get(ch, ch)                        # 4, 5
        if folded and digit_script(folded) is not None:              # 7
            folded = str(digit_value(folded))
        out.append(folded)
    return "".join(out)                                              # 6: ة/ه kept apart


# --------------------------------------------------------------------------- #
# The keyword table                                                            #
# --------------------------------------------------------------------------- #

# The 40 reserved words of Part 2 §9 in their canonical spelling, plus the
# merged ``طول ما``.  Nothing else is a keyword: ``مشكلة`` is an ordinary prelude
# name that the parser recognizes positionally after ``بعدين لو`` (Part 2 §2.2),
# and the built-in type names (``ص٣٢``, ``نص``, …) live in the universe scope and
# may be shadowed.
_KEYWORD_KINDS: tuple[TokenKind, ...] = tuple(
    kind for kind in TokenKind if kind.category == "keyword" and kind is not TokenKind.WHILE
)

#: Extra spellings the lexer accepts for a keyword, beyond the fold of the
#: canonical spelling (Part 2 §2.1 note, §9.2 for ``ولا``).
KEYWORD_ALIASES: dict[str, TokenKind] = {}


def _register_aliases() -> None:
    # ولا is an accepted alias for والا; the formatter rewrites it (Part 2 §9.2).
    KEYWORD_ALIASES[normalize_identifier("ولا")] = TokenKind.KW_WALLA
    # وإلا folds to والا on its own, but spell it out for clarity.
    KEYWORD_ALIASES[normalize_identifier("وإلا")] = TokenKind.KW_WALLA
    # Part 2 §2.1: the lexer accepts the folded forms of مسؤوليتي, مسئوليتي and
    # مسوليتي.  They do NOT fold together (ؤ -> و gives a double waw, ئ -> ي gives
    # a yeh), so each spelling is registered; see ARCHITECTURE.md, "Spec gaps".
    for spelling in ("مسؤوليتي", "مسئوليتي", "مسوليتي"):
        KEYWORD_ALIASES[normalize_identifier(spelling)] = TokenKind.KW_MAS2OLEYTI


_register_aliases()

#: ``normalized spelling -> TokenKind`` for every canonical keyword and alias.
#: Use :func:`keyword_lookup`, which also applies the ``ة``/``ه`` rule.
KEYWORDS: dict[str, TokenKind] = {
    **{normalize_identifier(kind.text): kind for kind in _KEYWORD_KINDS},
    **KEYWORD_ALIASES,
}

#: Reserved in عين-٠ but rejected with «ده من المرحلة ١» (Part 6 §2.2).
STAGE1_KEYWORDS: frozenset[TokenKind] = frozenset(
    {TokenKind.KW_SIFA, TokenKind.KW_AYY, TokenKind.KW_ITTIHAD, TokenKind.KW_YAKHOD}
)

#: The two words the lexer merges into :attr:`TokenKind.WHILE` (Part 2 §7),
#: already normalized.  They must be adjacent on one line, any whitespace
#: between them; ``طول`` alone stays an identifier so ``.طول`` is the length field.
WHILE_FIRST_WORD = normalize_identifier("طول")
WHILE_SECOND_WORD = normalize_identifier("ما")

#: The contextual name the parser looks for after ``بعدين لو`` (Part 2 §2.2).
#: It is *not* a keyword: ``مشكلة`` stays an ordinary, shadowable prelude name.
CONTEXTUAL_MOSHKELA = normalize_identifier("مشكلة")


def keyword_lookup(normalized: str) -> TokenKind | None:
    """The keyword kind of an already-normalized word, or ``None``.

    Beyond the table, a final ``ة`` is also tried as ``ه`` and vice versa
    (Part 2 §2.1 step 6), because ``دالة`` is the one keyword ending in ``ة``::

        keyword_lookup(normalize_identifier("داله")) is TokenKind.KW_DALA

    ``طول`` is *not* looked up here -- the lexer merges ``طول ما`` into
    :attr:`TokenKind.WHILE` before keyword lookup runs (Part 2 §7).
    """
    kind = KEYWORDS.get(normalized)
    if kind is not None:
        return kind
    if normalized.endswith("ة"):
        return KEYWORDS.get(normalized[:-1] + "ه")
    if normalized.endswith("ه"):
        return KEYWORDS.get(normalized[:-1] + "ة")
    return None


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
    # one character -- ASCII twins and the neutral marks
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

#: Rule 2 of Part 2 §8: when the **last** token on a line has one of these
#: kinds, the newline is plain whitespace and no ``NEWLINE`` token is emitted.
#: It is every binary operator, plus ``،``, ``=`` and the compound assignments,
#: ``:``, ``زي``, ``والا``, ``يبقى``, and the opening brackets.
#:
#: (Rule 1 -- newlines inside an unclosed ``(`` or ``[``, but *not* ``{`` -- is
#: bracket depth, which the lexer tracks itself.)
CONTINUES_LINE: frozenset[TokenKind] = (
    frozenset(
        {
            # binary operators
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
            TokenKind.KW_WA,
            TokenKind.KW_AW,
            TokenKind.DOTDOT,
            TokenKind.DOTDOTEQ,
            # separators and the named continuations
            TokenKind.COMMA,
            TokenKind.COLON,
            TokenKind.KW_ZAYY,
            TokenKind.KW_WALLA,
            TokenKind.KW_YEB2A,
            # opening brackets
            TokenKind.LPAREN,
            TokenKind.LBRACKET,
            TokenKind.LBRACE,
        }
    )
    | ASSIGN_KINDS
)

#: Rule 3 of Part 2 §8: when the **first** token of the next non-blank,
#: non-comment line has one of these kinds, the preceding newline is plain
#: whitespace: a method chain (``.``), ``والا``, ``يبقى``, or a closing bracket.
CONTINUES_PREVIOUS_LINE: frozenset[TokenKind] = frozenset(
    {
        TokenKind.DOT,
        TokenKind.DOTDOT,
        TokenKind.DOTDOTEQ,
        TokenKind.KW_WALLA,
        TokenKind.KW_YEB2A,
        TokenKind.RPAREN,
        TokenKind.RBRACKET,
        TokenKind.RBRACE,
    }
)
