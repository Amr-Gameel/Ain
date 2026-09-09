"""Diagnostics for the عين-٠ compiler: collection, the standard message set and
rendering.

Every stage takes a :class:`DiagnosticBag` and *records* problems in it rather
than raising, so one run reports many errors.  A stage stops early only when it
cannot produce a well-formed result; then it raises :class:`CompileError`,
which carries the single :class:`Diagnostic` that made recovery impossible.

Message language
----------------
Messages are Egyptian Arabic, in the voice of Part 1 §7 and Part 4 §22: short,
spoken, and pointing at one thing.  Where a term has a well-known English name
the message puts it in Latin in parentheses -- «النوع ده مش بيتطابق (type
mismatch)» -- so an engineer reading a stack of errors can search the web.
Use the helpers in this module rather than writing message strings inline: the
wording is part of the compiler's user interface and the golden tests match it.

Rendering and RTL
-----------------
:func:`render` prints ``path:line:col``, the message, the offending source line
verbatim and a caret line.  **The source line is never reordered, mirrored or
isolated**: the compiler prints the logical-order characters and lets the
terminal do whatever it does.  Caret columns are logical character counts, so
in a bidi-aware terminal the caret may not sit visually under the token -- that
is accepted for stage 0 (the language server, stage 1, wraps spans in
U+2066..U+2069 isolates instead).

Example::

    bag = DiagnosticBag()
    bag.add(unknown_identifier("وص", span, candidates=["و", "ص", "وصل"]))
    print(bag.render_all(source_map))
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Literal, Sequence

from .source import Span, SourceMap

__all__ = [
    "Severity",
    "Diagnostic",
    "DiagnosticBag",
    "CompileError",
    "render",
    "pronoun",
    "quote",
    "join_arabic",
    "suggest",
    # -- the standard message set -------------------------------------------
    "lex_error",
    "bidi_control_rejected",
    "rejected_code_point",
    "persian_digits",
    "empty_identifier",
    "reserved_word",
    "waw_split",
    "istring_not_allowed",
    "unterminated",
    "mixed_digit_scripts",
    "bad_escape",
    "unexpected_token",
    "expected_token",
    "stage1_feature",
    "not_in_subset",
    "unknown_identifier",
    "unknown_module",
    "unknown_field",
    "unknown_method",
    "unknown_variant",
    "duplicate_declaration",
    "shadowed_in_same_scope",
    "teh_marbuta_clash",
    "type_mismatch",
    "cannot_convert",
    "cast_not_allowed",
    "wrong_arg_count",
    "not_callable",
    "immutable_assignment",
    "immutable_borrow",
    "not_a_place",
    "definite_assignment",
    "literal_out_of_range",
    "read_only_outside_module",
    "non_exhaustive_match",
    "unreachable_arm",
    "unused_result",
    "unsafe_required",
    "propagate_type_mismatch",
    "no_iterator",
    "pair_binding_needs_map",
    "no_operator_for_type_argument",
    "builtin_body_not_allowed",
    "not_indexable",
    "index_out_of_bounds",
    "const_cycle",
    "not_constant",
    "missing_entry_point",
    "bad_entry_signature",
    "entry_takes_no_parameters",
    "bad_entry_error_type",
    "ffi_unsafe_type",
]

Severity = Literal["error", "warning", "note"]

#: How each severity is spelled in the rendered output.
SEVERITY_TEXT: dict[str, str] = {
    "error": "خطأ",
    "warning": "تحذير",
    "note": "ملحوظة",
}


# --------------------------------------------------------------------------- #
# Small text helpers                                                           #
# --------------------------------------------------------------------------- #


def quote(text: str) -> str:
    """Wrap a name in the Arabic quotation marks used throughout the messages."""
    return f"«{text}»"


def join_arabic(items: Iterable[str]) -> str:
    """Join names with the Arabic comma, as in «ناقصك: مثلث، نقطة»."""
    return "، ".join(items)


#: Endings that make an Egyptian type name feminine, so diagnostics say «دي»
#: instead of «ده» (Part 4 §22).
_FEMININE_ENDINGS = ("ة", "اء", "ى", "ية")


def pronoun(type_name: str) -> str:
    """«ده» or «دي» for a type name, so messages read as Egyptian (Part 4 §22)."""
    for ending in _FEMININE_ENDINGS:
        if type_name.endswith(ending):
            return "دي"
    return "ده"


def suggest(name: str, candidates: Sequence[str], limit: int = 1) -> list[str]:
    """Closest spellings of ``name`` among ``candidates``.

    Two Egyptian-specific rules beyond plain edit distance:

    * a name starting with ``و`` is also offered split in two (Part 2 §6: ``س وص``
      lexes as the identifier ``وص`` and the intended reading is ``س و ص``);
    * a trailing ``ة``/``ه`` swap is always offered, because the two letters stay
      distinct in identifiers (Part 2 §2.1 step 6).
    """
    pool = list(candidates)
    out: list[str] = []
    if len(name) > 1 and name.startswith("و") and name[1:] in pool:
        out.append(f"و {name[1:]}")
    for swapped in (
        name[:-1] + "ه" if name.endswith("ة") else "",
        name[:-1] + "ة" if name.endswith("ه") else "",
    ):
        if swapped and swapped in pool and swapped not in out:
            out.append(swapped)
    for match in difflib.get_close_matches(name, pool, n=limit + 2, cutoff=0.6):
        if match != name and match not in out:
            out.append(match)
    return out[:limit] if limit > 0 else out


# --------------------------------------------------------------------------- #
# Diagnostic                                                                   #
# --------------------------------------------------------------------------- #


@dataclass
class Diagnostic:
    """One message about one place in the program.

    ``severity``  ``'error'`` stops the build, ``'warning'`` does not, ``'note'``
                  is only ever attached to another diagnostic by hand.
    ``message``   a single Egyptian sentence, no trailing period.
    ``span``      where it happened; ``None`` only for whole-program problems
                  (a missing ``ابدأ``, a bad command line).
    ``notes``     extra lines rendered under the caret, each starting with
                  «ملحوظة:».  Use them for suggestions and for the "declared
                  here" half of a message.
    ``related``   optional ``(span, text)`` pairs rendered as their own snippet
                  blocks -- the second location of a duplicate declaration.
    ``code``      a short stable ASCII tag (``"E0001"``-style is *not* used; the
                  tag is a readable slug such as ``"unknown-identifier"``) so
                  tests can assert on a diagnostic without matching Arabic text.
    """

    severity: Severity
    message: str
    span: Span | None = None
    notes: list[str] = field(default_factory=list)
    related: list[tuple[Span, str]] = field(default_factory=list)
    code: str = ""

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    def with_note(self, note: str) -> Diagnostic:
        """Append a note and return ``self`` (chains nicely at a call site)."""
        self.notes.append(note)
        return self

    def with_related(self, span: Span, text: str) -> Diagnostic:
        self.related.append((span, text))
        return self

    def sort_key(self) -> tuple[int, int, int]:
        if self.span is None:
            return (-1, -1, -1)
        return (self.span.file_id, self.span.start, self.span.end)

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return f"{SEVERITY_TEXT[self.severity]}: {self.message}"


class CompileError(Exception):
    """Raised when a stage cannot continue.  Carries the fatal diagnostic.

    Stages record recoverable problems in the bag and keep going; they raise
    this only when no well-formed result can be produced (unreadable file,
    unbalanced braces that defeat recovery, an internal invariant broken).  The
    driver catches it, renders ``diagnostic`` and exits non-zero.
    """

    def __init__(self, diagnostic: Diagnostic) -> None:
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


# --------------------------------------------------------------------------- #
# DiagnosticBag                                                                #
# --------------------------------------------------------------------------- #


class DiagnosticBag:
    """Collects diagnostics for one compilation.

    The driver creates one and passes it to every stage.  ``limit`` caps the
    number of *errors* recorded; once reached, further errors are dropped and
    :attr:`truncated` is set, so a file of noise does not print ten thousand
    lines.  Warnings are never capped.
    """

    def __init__(self, limit: int = 100) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.limit = limit
        self.error_count = 0
        self.warning_count = 0
        self.truncated = False

    # -- recording --------------------------------------------------------- #

    def add(self, diagnostic: Diagnostic) -> Diagnostic:
        """Record ``diagnostic`` and return it (so notes can be chained)."""
        if diagnostic.severity == "error":
            if self.limit and self.error_count >= self.limit:
                self.truncated = True
                return diagnostic
            self.error_count += 1
        elif diagnostic.severity == "warning":
            self.warning_count += 1
        self.diagnostics.append(diagnostic)
        return diagnostic

    def error(
        self,
        message: str,
        span: Span | None = None,
        notes: Sequence[str] = (),
        code: str = "",
    ) -> Diagnostic:
        return self.add(Diagnostic("error", message, span, list(notes), [], code))

    def warning(
        self,
        message: str,
        span: Span | None = None,
        notes: Sequence[str] = (),
        code: str = "",
    ) -> Diagnostic:
        return self.add(Diagnostic("warning", message, span, list(notes), [], code))

    def note(
        self,
        message: str,
        span: Span | None = None,
        code: str = "",
    ) -> Diagnostic:
        return self.add(Diagnostic("note", message, span, [], [], code))

    def extend(self, other: Iterable[Diagnostic]) -> None:
        for diagnostic in other:
            self.add(diagnostic)

    # -- queries ----------------------------------------------------------- #

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]

    def codes(self) -> list[str]:
        """Every diagnostic's ``code``, in record order -- handy in tests."""
        return [d.code for d in self.diagnostics]

    def __iter__(self) -> Iterator[Diagnostic]:
        return iter(self.diagnostics)

    def __len__(self) -> int:
        return len(self.diagnostics)

    def __bool__(self) -> bool:
        return bool(self.diagnostics)

    def in_source_order(self) -> list[Diagnostic]:
        return sorted(self.diagnostics, key=Diagnostic.sort_key)

    # -- output ------------------------------------------------------------ #

    def render_all(self, source_map: SourceMap, source_order: bool = True) -> str:
        """Every diagnostic, rendered, separated by blank lines."""
        items = self.in_source_order() if source_order else self.diagnostics
        blocks = [render(d, source_map) for d in items]
        if self.truncated:
            blocks.append(f"{SEVERITY_TEXT['note']}: وقفنا عند {self.limit} خطأ، فيه كمان")
        return "\n".join(blocks)

    def raise_if_errors(self) -> None:
        """Raise :class:`CompileError` carrying the first error, if any."""
        for diagnostic in self.diagnostics:
            if diagnostic.severity == "error":
                raise CompileError(diagnostic)


# --------------------------------------------------------------------------- #
# Rendering                                                                    #
# --------------------------------------------------------------------------- #


def _caret_pad(line_text: str, column: int) -> str:
    """Padding that keeps the caret under column ``column`` (1-based).

    Tabs in the prefix are copied verbatim so a tab-indented line still lines
    up in a terminal with any tab width.
    """
    prefix = line_text[: max(column - 1, 0)]
    return "".join(ch if ch == "\t" else " " for ch in prefix)


def render(diagnostic: Diagnostic, source_map: SourceMap) -> str:
    """Render one diagnostic as a multi-line block.

    ::

        أهلا.عين:3:13: خطأ: مش عارف الاسم «وص»
          3 |     خلي س = وص + ١
            |             ^^
            = ملحوظة: قصدك «و ص»؟

    The source line is printed exactly as it appears in the file (Part 1 §5.1:
    logical order is the truth); caret positions are logical character columns.
    """
    label = SEVERITY_TEXT[diagnostic.severity]
    if diagnostic.span is None:
        head = f"{label}: {diagnostic.message}"
        lines = [head]
        lines.extend(f"    = {SEVERITY_TEXT['note']}: {note}" for note in diagnostic.notes)
        return "\n".join(lines)

    lines = [f"{source_map.format_location(diagnostic.span)}: {label}: {diagnostic.message}"]
    lines.extend(_snippet(diagnostic.span, source_map))
    lines.extend(f"    = {SEVERITY_TEXT['note']}: {note}" for note in diagnostic.notes)
    for span, text in diagnostic.related:
        lines.append(f"{source_map.format_location(span)}: {SEVERITY_TEXT['note']}: {text}")
        lines.extend(_snippet(span, source_map))
    return "\n".join(lines)


def _snippet(span: Span, source_map: SourceMap) -> list[str]:
    """The ``N | source`` and ``  | ^^^`` pair for one span."""
    src = source_map.file_of(span)
    line, column = src.line_col(span.start)
    text = src.line_text(line)
    gutter = str(line)
    pad = " " * len(gutter)

    end_line, end_column = src.line_col(span.end)
    if end_line == line:
        width = max(end_column - column, 1)
    else:  # a multi-line span: underline to the end of the first line only
        width = max(len(text) - (column - 1), 1)

    return [
        f"{gutter} | {text}",
        f"{pad} | {_caret_pad(text, column)}{'^' * width}",
    ]


# --------------------------------------------------------------------------- #
# The standard message set                                                     #
# --------------------------------------------------------------------------- #
#
# Every helper returns a Diagnostic; the caller records it in the bag.  The
# `code` is the stable, ASCII, test-visible identity of the message; the Arabic
# text may be reworded without breaking tests.


# -- lexer ------------------------------------------------------------------ #


def lex_error(message: str, span: Span) -> Diagnostic:
    return Diagnostic("error", message, span, code="lex")


def bidi_control_rejected(char: str, span: Span) -> Diagnostic:
    """Part 2 §1 / Part 1 §5.6: Trojan-Source characters are rejected anywhere."""
    return Diagnostic(
        "error",
        f"الحرف ده ممنوع في الملف: U+{ord(char):04X} (bidi control)",
        span,
        notes=[f"لو محتاجه جوه نص اكتبه كده: \\u{{{ord(char):04X}}}"],
        code="bidi-control",
    )


def rejected_code_point(char: str, span: Span, why: str = "") -> Diagnostic:
    """Part 2 §1: a code point that may not appear outside a string literal.

    Word joiner, soft hyphen, a stray BOM, the ornate parentheses, the Quranic
    symbols -- everything the code-point table marks "rejected".
    """
    tail = f" ({why})" if why else ""
    return Diagnostic(
        "error",
        f"الحرف U+{ord(char):04X} ممنوع بره النصوص{tail}",
        span,
        code="rejected-code-point",
    )


def persian_digits(span: Span) -> Diagnostic:
    """Part 2 §1: Extended Arabic-Indic digits ``۰-۹`` are rejected, with a fix-it."""
    return Diagnostic(
        "error",
        "أرقام فارسية: استخدم ٠–٩ أو 0–9",
        span,
        code="persian-digits",
    )


def empty_identifier(span: Span) -> Diagnostic:
    """Part 2 §2: a raw word that folds to nothing (``ـــ``, a lone ``ء``)."""
    return Diagnostic("error", "اسم فاضي بعد التطبيع", span, code="empty-identifier")


def reserved_word(word: str, keyword: str, span: Span) -> Diagnostic:
    """Part 2 §2.1: an identifier that folds onto a keyword's key.

    The message names the keyword and offers the trailing-underscore escape,
    exactly as the specification writes it: «`او` كلمة محجوزة (`أو`)؛ استخدم `او_`».
    """
    return Diagnostic(
        "error",
        f"{quote(word)} كلمة محجوزة ({quote(keyword)})؛ استخدم {quote(word + '_')}",
        span,
        code="reserved-word",
    )


def waw_split(name: str, span: Span) -> Diagnostic:
    """Part 2 §6: ``أ وب`` was almost certainly meant as ``أ و ب``."""
    rest = name[1:] if name.startswith("و") else name
    return Diagnostic(
        "error",
        f"مش عارف الاسم {quote(name)}",
        span,
        notes=[f"قصدك {quote('و ' + rest)}؟ «و» لازم تكون منفصلة بمسافة"],
        code="waw-split",
    )


def istring_not_allowed(span: Span) -> Diagnostic:
    """Part 2 §4: an ``ISTRING`` in a pattern, an attribute argument or after ``بره``."""
    return Diagnostic(
        "error",
        "النص ده فيه {…}، ومش مسموح هنا",
        span,
        code="istring-not-allowed",
    )


def unterminated(what: str, span: Span) -> Diagnostic:
    return Diagnostic("error", f"{what} مقفلش", span, code="unterminated")


def mixed_digit_scripts(span: Span) -> Diagnostic:
    """Part 2 §3: one literal uses one digit script throughout, exponent included."""
    return Diagnostic(
        "error",
        "الرقم ده خالط أكتر من نوع أرقام (digit scripts)",
        span,
        notes=["استعمل نوع واحد بس: ٠-٩ أو 0-9"],
        code="mixed-digits",
    )


def bad_escape(text: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"الهروب {quote(text)} مش معروف (escape)",
        span,
        notes=[
            r"المسموح: \n \t \r \0 \\ \" \' \u{…}"
            "، و\\xNN جوه ب'…' وسي\"…\" وب\"…\" بس؛ للأقواس اكتب {{ و }}"
        ],
        code="bad-escape",
    )


# -- parser ----------------------------------------------------------------- #


def unexpected_token(found: str, span: Span, expected: str = "") -> Diagnostic:
    message = f"مش متوقع {quote(found)} هنا"
    if expected:
        message += f"، مستني {expected}"
    return Diagnostic("error", message, span, code="unexpected-token")


def expected_token(expected: str, span: Span, found: str = "") -> Diagnostic:
    message = f"ناقص {expected}"
    if found:
        message += f"، لقيت {quote(found)}"
    return Diagnostic("error", message, span, code="expected-token")


def stage1_feature(word: str, span: Span) -> Diagnostic:
    """Part 6 §2.2 verbatim: reserved in عين-٠ but rejected."""
    return Diagnostic("error", f"{quote(word)}: ده من المرحلة ١", span, code="stage1-feature")


def not_in_subset(what: str, span: Span) -> Diagnostic:
    """A full-language construct that عين-٠ does not implement (Part 6 §3)."""
    return Diagnostic(
        "error",
        f"{what} مش موجود في عين-٠ (bootstrap subset)",
        span,
        code="not-in-subset",
    )


# -- name resolution -------------------------------------------------------- #


def unknown_identifier(name: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic("error", f"مش عارف الاسم {quote(name)}", span, code="unknown-identifier")
    for guess in suggest(name, candidates, limit=2):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def unknown_module(path: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic("error", f"مفيش وحدة اسمها {quote(path)} (module)", span, code="unknown-module")
    for guess in suggest(path, candidates, limit=1):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def unknown_field(type_name: str, field_name: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic(
        "error",
        f"النوع {quote(type_name)} {pronoun(type_name)} مفيهوش حقل اسمه {quote(field_name)}",
        span,
        code="unknown-field",
    )
    for guess in suggest(field_name, candidates, limit=1):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def unknown_method(type_name: str, method: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic(
        "error",
        f"النوع {quote(type_name)} {pronoun(type_name)} مفيهوش دالة اسمها {quote(method)}",
        span,
        code="unknown-method",
    )
    for guess in suggest(method, candidates, limit=1):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def unknown_variant(type_name: str, variant: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic(
        "error",
        f"النوع {quote(type_name)} مفيهوش حالة اسمها {quote(variant)} (variant)",
        span,
        code="unknown-variant",
    )
    for guess in suggest(variant, candidates, limit=1):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def duplicate_declaration(name: str, span: Span, first: Span | None = None) -> Diagnostic:
    diagnostic = Diagnostic("error", f"الاسم {quote(name)} معرّف مرتين", span, code="duplicate-declaration")
    if first is not None:
        diagnostic.with_related(first, "أول تعريف هنا")
    return diagnostic


def shadowed_in_same_scope(name: str, span: Span, first: Span | None = None) -> Diagnostic:
    """Part 4 §1.3: shadowing is allowed only in an inner scope."""
    diagnostic = Diagnostic(
        "error",
        f"{quote(name)} متعرّف تاني في نفس النطاق (shadowing)",
        span,
        notes=["الحجب مسموح جوه نطاق أعمق بس"],
        code="shadowed-in-same-scope",
    )
    if first is not None:
        diagnostic.with_related(first, "أول تعريف هنا")
    return diagnostic


def teh_marbuta_clash(name: str, other: str, span: Span) -> Diagnostic:
    """Part 2 §2.1 step 6: warn when two names differ only by ة/ه."""
    return Diagnostic(
        "warning",
        f"{quote(name)} و{quote(other)} مختلفين في التاء المربوطة بس",
        span,
        code="teh-marbuta-clash",
    )


# -- types ------------------------------------------------------------------ #


def type_mismatch(expected: str, found: str, span: Span, context: str = "") -> Diagnostic:
    where = f" في {context}" if context else ""
    return Diagnostic(
        "error",
        f"النوع مش مظبوط{where}: مستني {quote(expected)} ولقيت {quote(found)} (type mismatch)",
        span,
        code="type-mismatch",
    )


def cannot_convert(source: str, target: str, span: Span) -> Diagnostic:
    """Part 4 §3: no implicit conversion applies."""
    return Diagnostic(
        "error",
        f"مفيش تحويل تلقائي من {quote(source)} لـ {quote(target)}",
        span,
        notes=[f"جرّب «زي {target}» لو التحويل مقصود"],
        code="cannot-convert",
    )


def cast_not_allowed(
    source: str, target: str, span: Span, advice: str = ""
) -> Diagnostic:
    """Part 4 §3: the reader *wrote* the cast and it is still not allowed.

    :func:`cannot_convert` is worded for a failed **implicit** conversion and
    its note ("try ``زي T``") is useless here -- that is exactly what was
    written.  ``advice`` names the real remedy for the pair.
    """
    return Diagnostic(
        "error",
        f"مفيش تحويل بـ «زي» من {quote(source)} لـ {quote(target)}",
        span,
        notes=[advice] if advice else [],
        code="cast-not-allowed",
    )


def wrong_arg_count(name: str, expected: int, found: int, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"{quote(name)} بتاخد {expected} وسيط، وانت مديها {found}",
        span,
        code="wrong-arg-count",
    )


def not_callable(type_name: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"{quote(type_name)} مش دالة عشان تتنادى",
        span,
        code="not-callable",
    )


# -- mutability and flow ---------------------------------------------------- #


def immutable_assignment(name: str, span: Span, declared: Span | None = None) -> Diagnostic:
    """Part 4 §1.3: ``خلي`` bindings never change."""
    diagnostic = Diagnostic(
        "error",
        f"{quote(name)} معرّف بـ «خلي» فمش بيتغير",
        span,
        notes=["استعمل «حط» بدل «خلي» لو محتاج تغيّره"],
        code="immutable-assignment",
    )
    if declared is not None:
        diagnostic.with_related(declared, "اتعرّف هنا")
    return diagnostic


def read_only_outside_module(name: str, span: Span, declared: Span | None = None) -> Diagnostic:
    """Ruling 1 (02 §9.1, 04 §5/§18): ``عام(قراءة)`` is readable everywhere and
    writable only inside the module that declares it.

    Distinct from :func:`immutable_assignment`, whose fix-it ("write ``حط``")
    cannot be carried out here -- the declaration is already ``حط``.
    """
    diagnostic = Diagnostic(
        "error",
        f"{quote(name)} معرّف بـ «عام(قراءة)» فبيتقرا بس بره وحدته",
        span,
        notes=["التغيير بيحصل جوه الوحدة اللي معرّفاه"],
        code="read-only-outside-module",
    )
    if declared is not None:
        diagnostic.with_related(declared, "اتعرّف هنا")
    return diagnostic


def immutable_borrow(name: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"مينفعش تاخد مرجع بيتغيّر لـ {quote(name)} لإنه «خلي»",
        span,
        code="immutable-borrow",
    )


def not_a_place(span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        "الحاجة دي مش مكان يتكتب فيه (not an lvalue)",
        span,
        code="not-a-place",
    )


def definite_assignment(name: str, span: Span) -> Diagnostic:
    """Part 4 §1.3 / §13.1: ``حط س: ت`` must be written before it is read."""
    return Diagnostic(
        "error",
        f"{quote(name)} ممكن يتقرا قبل ما يتحط فيه قيمة (definite assignment)",
        span,
        code="definite-assignment",
    )


def literal_out_of_range(text: str, type_name: str, span: Span) -> Diagnostic:
    """Part 2 §3 / Part 4 §2: an untyped literal must fit the adopted type."""
    return Diagnostic(
        "error",
        f"الرقم {quote(text)} مش داخل في {quote(type_name)}",
        span,
        code="literal-out-of-range",
    )


# -- pattern matching ------------------------------------------------------- #


def non_exhaustive_match(missing: Sequence[str], span: Span) -> Diagnostic:
    """Part 4 §6, verbatim wording: «شوف مش شامل، ناقصك: …»."""
    return Diagnostic(
        "error",
        f"«شوف» مش شامل، ناقصك: {join_arabic(missing)}",
        span,
        code="non-exhaustive-match",
    )


def unreachable_arm(span: Span) -> Diagnostic:
    return Diagnostic(
        "warning",
        "الحالة دي مش هتتنفذ أبدا، اللي قبلها بيغطيها",
        span,
        code="unreachable-arm",
    )


# -- results, optionals, unsafe --------------------------------------------- #


def unused_result(type_name: str, span: Span) -> Diagnostic:
    """Part 4 §4: an unused ``ت والا غ`` is a compile error."""
    return Diagnostic(
        "error",
        f"النتيجة {quote(type_name)} لازم تتستعمل",
        span,
        notes=["لو مش عايزها اكتب «_ = …»"],
        code="unused-result",
    )


def unsafe_required(what: str, span: Span) -> Diagnostic:
    """Part 4 §15: the operation is only allowed inside ``على مسؤوليتي``."""
    return Diagnostic(
        "error",
        f"{what} محتاج «على مسؤوليتي» (unsafe)",
        span,
        code="unsafe-required",
    )


def propagate_type_mismatch(found: str, expected: str, span: Span) -> Diagnostic:
    """Part 6 §2.6: in عين-٠ the two error types must be identical."""
    return Diagnostic(
        "error",
        f"«؟» محتاج نفس نوع المشكلة: الدالة بترجع {quote(expected)} والتعبير بيرجع {quote(found)}",
        span,
        notes=["تحويل المشاكل («جاي_من») من المرحلة ١"],
        code="propagate-type-mismatch",
    )


# -- indexing --------------------------------------------------------------- #


def no_iterator(type_name: str, span: Span) -> Diagnostic:
    """Part 4 §10 / Part 6 §2.10: ``لكل`` over a struct needs ``بعده(&ده): ت؟``.

    عين-٠ has no ``لفّاف`` trait, so the loop is accepted structurally: ranges,
    arrays, slices, ``قاموس`` and any struct with that one method.
    """
    return Diagnostic(
        "error",
        f"النوع {quote(type_name)} {pronoun(type_name)} مالوش «بعده(&ده)» عشان «لكل» تلف عليه",
        span,
        notes=["«لكل» بتلف على مدى، مصفوفة، شريحة، قاموس، أو نوع فيه «دالة بعده(&ده): ت؟»"],
        code="no-iterator",
    )


def pair_binding_needs_map(span: Span) -> Diagnostic:
    """Part 6 §2.10: ``لكل (م، ق) في …`` binds a map's key and value, nothing else."""
    return Diagnostic(
        "error",
        "«لكل (م، ق)» مش بينفع غير مع قاموس",
        span,
        notes=["مفيش أزواج (tuples) في عين-٠؛ الشكل ده بيربط المفتاح والقيمة على طول"],
        code="pair-binding-needs-map",
    )


def no_operator_for_type_argument(type_name: str, operator: str, span: Span) -> Diagnostic:
    """Part 4 §8 / Part 6 §2.4, verbatim: «`نقطة` مفيهاش `==` في عين-٠».

    ``== ≠ < > ≤ ≥`` and ``@هاش`` are legal on a value of a type-parameter type
    and are resolved per instantiation; the error points at the *instantiation*
    site, not at the generic body.
    """
    return Diagnostic(
        "error",
        f"{quote(type_name)} مفيهاش {quote(operator)} في عين-٠",
        span,
        notes=["الصفات «متساوي»/«مقارن»/«هاش» من المرحلة ١"],
        code="no-operator-for-type-argument",
    )


def builtin_body_not_allowed(span: Span) -> Diagnostic:
    """Part 6 §2.9: ``@مدمج`` is only for the shipped library's own declarations."""
    return Diagnostic(
        "error",
        "«@مدمج» مسموح بس في مكتبة عين-٠ نفسها",
        span,
        code="builtin-body-not-allowed",
    )


def not_indexable(type_name: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"{quote(type_name)} مش بيتفهرس (indexing)",
        span,
        code="not-indexable",
    )


def index_out_of_bounds(index: int, length: int, span: Span) -> Diagnostic:
    """Part 5 §16: a constant index outside a fixed array is a compile error."""
    return Diagnostic(
        "error",
        f"الفهرس {index} بره المدى ٠..{length}",
        span,
        code="index-out-of-bounds",
    )


# -- constants and globals -------------------------------------------------- #


def const_cycle(names: Sequence[str], span: Span) -> Diagnostic:
    """Part 4 §14: cycles between ``ثابت`` initializers are errors."""
    return Diagnostic(
        "error",
        f"الثوابت دي بتلف على بعض: {join_arabic(names)}",
        span,
        code="const-cycle",
    )


def not_constant(span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        "القيمة دي لازم تتحسب وقت الترجمة (constant expression)",
        span,
        code="not-constant",
    )


# -- whole program ---------------------------------------------------------- #


def missing_entry_point() -> Diagnostic:
    """Part 4 §19: the program starts at ``دالة ابدأ()``."""
    return Diagnostic(
        "error",
        "مفيش «دالة ابدأ()» في البرنامج",
        None,
        code="missing-entry-point",
    )


def bad_entry_signature(found: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"«ابدأ» لازم ترجع «فاضي» أو «ص٣٢» أو «فاضي والا غ»، مش {quote(found)}",
        span,
        code="bad-entry-signature",
    )


def entry_takes_no_parameters(span: Span, generics: bool = False) -> Diagnostic:
    """Part 4 §19: ``ابدأ`` has no parameters and no type parameters.

    Its own message: :func:`bad_entry_signature` talks about the *return* type
    and would print a whole function type the reader never wrote.
    """
    what = "معاملات نوع" if generics else "معاملات"
    return Diagnostic(
        "error",
        f"«ابدأ» ماخدش {what}",
        span,
        notes=["الوسيطات بتيجي من «نظام.وسيطات»"],
        code="entry-takes-no-parameters",
    )


def bad_entry_error_type(found: str, span: Span) -> Diagnostic:
    """Part 4 §19: in عين-٠ the ``غ`` of ``ابدأ(): فاضي والا غ`` is printable.

    There is no ``مطبوع`` yet, so the stub only knows ``نص`` and the prelude
    error types (``مشكلة_ذاكرة``, ``مشكلة_ملف``).
    """
    return Diagnostic(
        "error",
        f"«ابدأ» بترجع مشكلة عين-٠ مش عارف يطبعها: {quote(found)}",
        span,
        notes=["المسموح: «نص»، «مشكلة_ذاكرة»، «مشكلة_ملف»"],
        code="bad-entry-error-type",
    )


def ffi_unsafe_type(type_name: str, span: Span) -> Diagnostic:
    """Part 4 §17: ``نص``, slices, references and non-pointer optionals/results
    are rejected at a ``بره`` boundary."""
    return Diagnostic(
        "error",
        f"{quote(type_name)} مينفعش على حدود «بره» (FFI-safe)",
        span,
        notes=["استعمل مؤشر وطول منفصلين"],
        code="ffi-unsafe-type",
    )


# --------------------------------------------------------------------------- #
# Checker additions (ain/check.py)                                             #
# --------------------------------------------------------------------------- #
#
# Added with the checker, in the same style and with the same rule: the ASCII
# `code` is the stable identity, the Arabic text may be reworded.


def not_a_type(span: Span) -> Diagnostic:
    """Part 3 §7.3: a bracket item or intrinsic argument that is not a type."""
    return Diagnostic("error", "مستني نوع هنا", span, code="not-a-type")


def not_generic(name: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"{quote(name)} مش عام، فمالوش وسائط أنواع (generic)",
        span,
        code="not-generic",
    )


def wrong_type_arg_count(name: str, expected: int, found: int, span: Span) -> Diagnostic:
    return Diagnostic(
        "error",
        f"{quote(name)} بتاخد {expected} نوع، وانت مديها {found}",
        span,
        code="wrong-type-arg-count",
    )


def recursive_type(name: str, span: Span) -> Diagnostic:
    """Part 4 §6: a type may only contain itself through a pointer."""
    return Diagnostic(
        "error",
        f"النوع {quote(name)} جواه نفسه من غير مؤشر",
        span,
        notes=["الرجوع على النوع نفسه بيكون بـ «*النوع؟»"],
        code="recursive-type",
    )


def private_item(name: str, module: str, span: Span) -> Diagnostic:
    """Part 4 §18: everything is private to its module unless ``عام``."""
    return Diagnostic(
        "error",
        f"{quote(name)} مش «عام» في وحدة {quote(module)}",
        span,
        notes=["زوّد «عام» قدام التعريف لو عايزه يبان بره وحدته"],
        code="private-item",
    )


def missing_field(type_name: str, names: Sequence[str], span: Span) -> Diagnostic:
    """Part 4 §5: a struct literal must supply every field without a default."""
    return Diagnostic(
        "error",
        f"ناقص حقول في {quote(type_name)}: {join_arabic(names)}",
        span,
        code="missing-field",
    )


def unknown_label(name: str, span: Span, candidates: Sequence[str] = ()) -> Diagnostic:
    diagnostic = Diagnostic(
        "error", f"مفيش حلقة اسمها {quote(name)}", span, code="unknown-label"
    )
    for guess in suggest(name, candidates, limit=1):
        diagnostic.with_note(f"قصدك {quote(guess)}؟")
    return diagnostic


def not_in_loop(word: str, span: Span) -> Diagnostic:
    return Diagnostic(
        "error", f"{quote(word)} بره أي حلقة", span, code="not-in-loop"
    )


def cannot_infer(what: str, span: Span) -> Diagnostic:
    """Part 4 §1.4: inference is local, so some places need an annotation."""
    return Diagnostic(
        "error",
        f"مش عارف أستنتج {what} هنا",
        span,
        notes=["اكتب النوع صريح"],
        code="cannot-infer",
    )


def unimplemented(what: str, span: Span | None = None) -> Diagnostic:
    """A عين-٠ construct the stage-0 checker has not implemented **yet**.

    Distinct from :func:`not_in_subset` (outside عين-٠) and
    :func:`stage1_feature` (deliberately deferred to stage 1): this one is a
    hole in the compiler, and every use is a line item in its status report.
    """
    return Diagnostic(
        "error",
        f"{what}: لسه ما اتعملش في مترجم عين-٠",
        span,
        code="unimplemented",
    )


# -- optionals, results, بعدين and instantiation (part 2 of the checker) ----- #


def return_in_defer(span: Span) -> Diagnostic:
    """Part 4 §13.1: a deferred statement may not ``رجّع``."""
    return Diagnostic(
        "error",
        "«بعدين» مايقدرش يعمل «رجّع»",
        span,
        notes=["الكود المؤجل بيتنسخ قبل كل خروج، فمفيش مكان يرجّع ليه"],
        code="return-in-defer",
    )


def propagate_optional_in_result(span: Span) -> Diagnostic:
    """Part 4 §4: ``؟`` on an optional inside a result-returning function."""
    return Diagnostic(
        "error",
        "«؟» على اختيار جوه دالة بترجع نتيجة",
        span,
        notes=["اكتب «والا رجّع مشكلة(…)»"],
        code="propagate-optional-in-result",
    )


def unused_optional(type_name: str, span: Span) -> Diagnostic:
    """Part 4 §4: an unused optional is a lint, not an error (a result is)."""
    return Diagnostic(
        "warning",
        f"الاختيار {quote(type_name)} اترمى من غير ما يتستعمل",
        span,
        notes=["لو ده مقصود اكتب «_ = …»"],
        code="unused-optional",
    )


def instantiation_too_deep(chain: Sequence[str], span: Span | None) -> Diagnostic:
    """Part 4 §8: instantiation is limited to 64 nested instantiations."""
    return Diagnostic(
        "error",
        f"التخصيص متداخل أكتر من اللازم: {' ← '.join(chain)}",
        span,
        notes=["الحد ٦٤ تخصيص متداخل (٠٤ §٨)"],
        code="instantiation-too-deep",
    )


def link_failed(reason: str) -> Diagnostic:
    """The PE writer refused the image ARCHITECTURE §3.4 handed it.

    Always an internal failure -- an undefined symbol, a fixup that does not
    fit -- but ARCHITECTURE §1 says a stage *records* problems, so it reaches
    the reader as a diagnostic rather than as a Python traceback.
    """
    return Diagnostic(
        "error",
        f"الربط فشل: {reason}",
        None,
        notes=["دي مشكلة جوّه المترجم نفسه، مش في الكود"],
        code="link-failed",
    )


def entry_outside_root(name: str, span: Span) -> Diagnostic:
    """Part 4 §19: ``ابدأ`` must live in the root module."""
    return Diagnostic(
        "error",
        f"{quote(name)} لازم تبقى في وحدة الجذر (الملف اللي في سطر الأوامر)",
        span,
        code="entry-outside-root",
    )


__all__ += [
    "not_a_type",
    "not_generic",
    "wrong_type_arg_count",
    "recursive_type",
    "private_item",
    "missing_field",
    "unknown_label",
    "not_in_loop",
    "cannot_infer",
    "unimplemented",
    "return_in_defer",
    "propagate_optional_in_result",
    "unused_optional",
    "instantiation_too_deep",
    "link_failed",
    "entry_outside_root",
]
