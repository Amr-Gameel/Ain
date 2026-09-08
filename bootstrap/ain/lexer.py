"""The عين-٠ lexer: one :class:`~ain.source.SourceFile` in, ``list[Token]`` out.

Implements Part 2 of the specification in full (see ``docs/spec/02-lexical.md``)
and the contract of ``ain/ARCHITECTURE.md`` §3.1:

* the code-point table of §1 -- whitespace, the bidi controls that are rejected
  **everywhere** (comments and literals included), the code points rejected
  outside literals, the Persian digits with their fix-it, the BOM and the ``#!``
  first line;
* identifier scanning of §2: the longest run of ``IdRaw``, the seven-step fold
  of :func:`ain.tokens.normalize_identifier`, then keyword lookup;
* the two merged keywords of §7, ``طول ما`` -> :attr:`TokenKind.WHILE` and
  ``على مسؤوليتي`` -> :attr:`TokenKind.UNSAFE`;
* numeric literals of §3: two digit scripts (one per literal), ``_`` separators,
  ``0x``/``0b``/``0o``, floats with ``.`` or ``٫`` and exponents, and the
  "bare ``INT`` after a member-access ``.``" rule;
* the literals of §4: ``'ح'``, ``ب'a'``, ``"…"`` with escapes and ``\\u{…}``,
  ``سي"…"``, ``ب"…"``, and interpolated strings (§4.1) whose holes are recorded
  as :class:`~ain.tokens.InterpHole` -- source text, format specification and a
  span **into the original file**;
* comments (``//``, ``///``, ``//!`` and nested ``/* */``), which produce no
  tokens at all;
* the statement-termination rule of §8: a bracket *stack* (rule 1),
  :data:`ain.tokens.CONTINUES_LINE` on the last token of the line (rule 2) and
  :data:`ain.tokens.CONTINUES_PREVIOUS_LINE` on the first token of the next
  non-blank, non-comment line (rule 3).

Nothing here raises: every problem is recorded in the :class:`DiagnosticBag` and
the scanner keeps going, emitting a plausible token (an ``IDENT`` for a reserved
word, an ``INT`` of value 0 for a broken number) so the parser still sees a
stream it can work with.

Rule 3 needs the *next* line's first token, which this implementation gets
without any look-ahead over the text: a newline only sets a **pending** flag,
and the decision to turn it into a ``NEWLINE`` token is taken when the next real
token is about to be appended -- at which point both neighbours are known.

Two documented liberties, both of them wider than the grammar and so unable to
reject a legal program:

* ``_`` is accepted anywhere inside a digit run (the ``HEX`` production of §3
  allows exactly that; ``DEC`` says "between digits");
* a lone ``}`` inside a string is a literal ``}``; only ``{`` has to be doubled
  in practice, and doubling is of course still accepted.

A block comment that contains a newline terminates a statement, exactly as a
line comment does; a block comment inside one line is plain whitespace (this is
the Go rule, and §8's "a run of blank and comment-only lines produces at most
one ``NL``" is what it implements).
"""

from __future__ import annotations

from . import diagnostics as diag
from .diagnostics import Diagnostic, DiagnosticBag
from .source import BOM, SourceFile, Span
from .tokens import (
    ARABIC_DECIMAL_POINT,
    CONTINUES_LINE,
    CONTINUES_PREVIOUS_LINE,
    PUNCTUATION_BY_LENGTH,
    REJECTED_EVERYWHERE,
    REJECTED_OUTSIDE_LITERALS,
    REJECTED_THOUSANDS_SEPARATOR,
    RESERVED_NON_KEYWORDS,
    SIMPLE_ESCAPES,
    STRING_PREFIXES,
    UNSAFE_FIRST_WORD,
    UNSAFE_SECOND_WORD,
    WHILE_FIRST_WORD,
    WHILE_SECOND_WORD,
    WHITESPACE,
    DigitScript,
    InterpHole,
    InterpPart,
    Token,
    TokenKind,
    digit_script,
    fold_digits,
    is_id_raw,
    is_valid_identifier,
    keyword_lookup,
    normalize_identifier,
)

__all__ = ["lex", "lex_fragment", "Lexer"]


# --------------------------------------------------------------------------- #
# Small tables                                                                 #
# --------------------------------------------------------------------------- #

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_BIN_DIGITS = frozenset("01")
_OCT_DIGITS = frozenset("01234567")

#: ``0x`` / ``0b`` / ``0o`` -- the letter (either case) mapped to (base, digits).
_RADIX_PREFIXES: dict[str, tuple[int, frozenset[str]]] = {
    "x": (16, _HEX_DIGITS),
    "b": (2, _BIN_DIGITS),
    "o": (8, _OCT_DIGITS),
}

_OPENING_BRACKETS = frozenset({TokenKind.LPAREN, TokenKind.LBRACKET, TokenKind.LBRACE})
_CLOSING_BRACKETS = frozenset({TokenKind.RPAREN, TokenKind.RBRACKET, TokenKind.RBRACE})

#: The canonical spelling used in the «كلمة محجوزة» message for a bare
#: ``مسؤوليتي`` (Part 2 §2.2 *Decision*).
_UNSAFE_SPELLING = TokenKind.UNSAFE.text


# --------------------------------------------------------------------------- #
# The public entry points                                                      #
# --------------------------------------------------------------------------- #


def lex(source: SourceFile, diags: DiagnosticBag) -> list[Token]:
    """Tokenize a whole source file.

    The returned list always ends with exactly one :attr:`TokenKind.EOF` token
    whose span is empty at ``len(source.text)``.  Every other token's span
    satisfies ``source.text[span.start:span.end] == token.text``.
    """
    return Lexer(source.text, source.file_id, 0, diags).run()


def lex_fragment(text: str, origin: Span, diags: DiagnosticBag) -> list[Token]:
    """Lex an interpolation hole.

    ``origin`` is the hole's span in the real file (that is
    :attr:`InterpHole.span`), and ``text`` is the text it covers
    (:attr:`InterpHole.expr_source`).  Every produced token's span points into
    that file, not into ``text``, so a diagnostic from the re-parsed expression
    lands on the real characters.

    A hole never spans a line, so no ``NEWLINE`` token is produced here; the
    list is the expression's tokens followed by ``EOF`` at ``origin.end``.
    """
    return Lexer(text, origin.file_id, origin.start, diags, fragment=True).run()


# --------------------------------------------------------------------------- #
# The scanner                                                                  #
# --------------------------------------------------------------------------- #


class Lexer:
    """The scanner itself.  Use :func:`lex` / :func:`lex_fragment` instead.

    ``base`` is added to every offset before it becomes a :class:`Span`, which
    is what lets :func:`lex_fragment` scan a substring and still produce spans
    that point into the original file.
    """

    def __init__(
        self,
        text: str,
        file_id: int,
        base: int,
        diags: DiagnosticBag,
        *,
        fragment: bool = False,
    ) -> None:
        self.text = text
        self.file_id = file_id
        self.base = base
        self.diags = diags
        self.fragment = fragment

        self.pos = 0
        self.tokens: list[Token] = []
        #: Rule 1 of §8: the open brackets, innermost last.  Statement mode is
        #: on when this is empty or its innermost entry is ``{``.
        self.brackets: list[TokenKind] = []
        #: Offset of the newline that may still become a ``NEWLINE`` token.
        self.pending_newline: int | None = None

    # -- helpers ----------------------------------------------------------- #

    def span(self, start: int, end: int) -> Span:
        """A span in the *original* file for ``text[start:end]``."""
        return Span(self.file_id, self.base + start, self.base + end)

    def error(self, diagnostic: Diagnostic) -> None:
        self.diags.add(diagnostic)

    def statement_mode(self) -> bool:
        """§8 rule 1: may a newline terminate a statement right now?"""
        return not self.brackets or self.brackets[-1] is TokenKind.LBRACE

    def prev_kind(self) -> TokenKind | None:
        """Kind of the token immediately before the one being scanned.

        ``None`` when there is none, or when a newline sits in between (the
        pending newline has not been resolved yet, so the previous token is on
        an earlier line and is *not* "immediately before" anything).
        """
        if self.pending_newline is not None or not self.tokens:
            return None
        return self.tokens[-1].kind

    # -- token emission ---------------------------------------------------- #

    def emit(
        self,
        kind: TokenKind,
        start: int,
        end: int,
        value: object = None,
    ) -> Token:
        """Append one token, resolving a pending newline in front of it."""
        token = Token(kind, self.text[start:end], value, self.span(start, end))  # type: ignore[arg-type]
        self._resolve_pending_newline(kind)
        self.tokens.append(token)
        if kind in _OPENING_BRACKETS:
            self.brackets.append(kind)
        elif kind in _CLOSING_BRACKETS and self.brackets:
            self.brackets.pop()
        return token

    def _resolve_pending_newline(self, next_kind: TokenKind) -> None:
        """Turn the pending newline into a ``NEWLINE`` token, or drop it (§8)."""
        offset = self.pending_newline
        self.pending_newline = None
        if offset is None or not self.tokens:
            return
        if self.tokens[-1].kind in CONTINUES_LINE:  # rule 2
            return
        if next_kind in CONTINUES_PREVIOUS_LINE:  # rule 3
            return
        if self.tokens[-1].kind is TokenKind.NEWLINE:  # never two in a row
            return
        self.tokens.append(
            Token(TokenKind.NEWLINE, "\n", None, self.span(offset, offset + 1))
        )

    def _note_newline(self, offset: int) -> None:
        """Remember a newline; §8 decides later whether it ends a statement."""
        if self.fragment:
            return
        if self.pending_newline is None and self.statement_mode():
            self.pending_newline = offset

    # -- the main loop ----------------------------------------------------- #

    def run(self) -> list[Token]:
        text = self.text
        length = len(text)

        if not self.fragment:
            self._reject_bidi_controls()
            if text.startswith(BOM):
                self.pos = 1
            if text.startswith("#!", self.pos):
                end = text.find("\n", self.pos)
                self.pos = length if end < 0 else end

        while self.pos < length:
            self._scan_one()

        # A trailing newline still terminates the last statement (rule 3 has no
        # next token to look at, so only rule 2 can suppress it).
        offset = self.pending_newline
        self.pending_newline = None
        if (
            offset is not None
            and self.tokens
            and self.tokens[-1].kind not in CONTINUES_LINE
            and self.tokens[-1].kind is not TokenKind.NEWLINE
        ):
            self.tokens.append(
                Token(TokenKind.NEWLINE, "\n", None, self.span(offset, offset + 1))
            )
        self.tokens.append(Token(TokenKind.EOF, "", None, self.span(length, length)))
        return self.tokens

    def _reject_bidi_controls(self) -> None:
        """Part 2 §1: the Trojan-Source set is rejected *everywhere*.

        One pass over the whole file, so a control hidden inside a comment or a
        string literal is reported too.  The characters are then left in place
        and the scanner ignores them.
        """
        for index, char in enumerate(self.text):
            if char in REJECTED_EVERYWHERE:
                self.error(diag.bidi_control_rejected(char, self.span(index, index + 1)))

    def _scan_one(self) -> None:
        text = self.text
        length = len(text)
        start = self.pos
        char = text[start]

        # -- trivia -------------------------------------------------------- #
        if char == "\n":
            self._note_newline(start)
            self.pos = start + 1
            return
        if char in WHITESPACE:
            self.pos = start + 1
            return
        if char in REJECTED_EVERYWHERE:  # already reported by the pre-pass
            self.pos = start + 1
            return
        if text.startswith("//", start):
            end = text.find("\n", start)
            self.pos = length if end < 0 else end
            return
        if text.startswith("/*", start):
            self._skip_block_comment(start)
            return

        # -- rejected code points (Part 2 §1) ------------------------------ #
        script = digit_script(char)
        if script is DigitScript.EXTENDED_ARABIC_INDIC:
            self._scan_persian_digits(start)
            return
        if char in REJECTED_OUTSIDE_LITERALS:
            self.error(diag.rejected_code_point(char, self.span(start, start + 1)))
            self.pos = start + 1
            return
        if char == REJECTED_THOUSANDS_SEPARATOR:
            self.error(
                diag.rejected_code_point(
                    char, self.span(start, start + 1), "شبه «،»"
                )
            )
            self.pos = start + 1
            return

        # -- literals, words, operators ------------------------------------ #
        if script is not None:
            self._scan_number(start)
            return
        if is_id_raw(char):
            self._scan_word(start)
            return
        if char == '"':
            self._scan_double_quoted(start, start)
            return
        if char == "'":
            self._scan_char(start)
            return
        if char == ARABIC_DECIMAL_POINT:
            self.error(
                diag.lex_error(
                    "«٫» بتيجي بين رقمين بس — قصدك «،»؟", self.span(start, start + 1)
                )
            )
            self.pos = start + 1
            return

        for spelling, kind in PUNCTUATION_BY_LENGTH:  # maximal munch (§6)
            if text.startswith(spelling, start):
                self.pos = start + len(spelling)
                self.emit(kind, start, self.pos)
                return

        self.error(
            diag.lex_error(
                f"حرف مش معروف: {diag.quote(char)} (U+{ord(char):04X})",
                self.span(start, start + 1),
            )
        )
        self.pos = start + 1

    def _skip_block_comment(self, start: int) -> None:
        """``/* … */``, nested (Part 2 §5).  Produces no token."""
        text = self.text
        length = len(text)
        pos = start + 2
        depth = 1
        while pos < length and depth:
            if text.startswith("/*", pos):
                depth += 1
                pos += 2
            elif text.startswith("*/", pos):
                depth -= 1
                pos += 2
            else:
                if text[pos] == "\n":
                    # A comment that spans lines terminates a statement, like
                    # the line comment it could have been written as.
                    self._note_newline(pos)
                pos += 1
        if depth:
            self.error(diag.unterminated("التعليق", self.span(start, min(pos, length))))
        self.pos = pos

    # -- numbers (Part 2 §3) ----------------------------------------------- #

    def _scan_persian_digits(self, start: int) -> None:
        """``۰-۹`` are rejected with the fix-it of Part 2 §1; recover as an INT."""
        pos = start
        while pos < len(self.text) and digit_script(self.text[pos]) is not None:
            pos += 1
        self.error(diag.persian_digits(self.span(start, pos)))
        self.pos = pos
        self.emit(TokenKind.INT, start, pos, int(fold_digits(self.text[start:pos])))

    def _scan_number(self, start: int) -> None:
        text = self.text
        length = len(text)

        # 0x / 0b / 0o -- ASCII only, and only with a Western zero.
        if (
            text[start] == "0"
            and start + 1 < length
            and text[start + 1].lower() in _RADIX_PREFIXES
        ):
            self._scan_radix_number(start)
            return

        script = digit_script(text[start])
        state = _DigitRun(script)
        pos = self._eat_digits(start, state)

        # After the member-access «.» a number is always a bare INT, never a
        # FLOAT (§3), so «زوج.٠.١» is four tokens.
        after_dot = self.prev_kind() is TokenKind.DOT
        is_float = False

        if not after_dot and pos < length and text[pos] == ".":
            if pos + 1 < length and digit_script(text[pos + 1]) is not None:
                is_float = True
                pos = self._eat_digits(pos + 1, state)
        elif not after_dot and pos < length and text[pos] == ARABIC_DECIMAL_POINT:
            if pos + 1 < length and digit_script(text[pos + 1]) is not None:
                if (
                    script is not DigitScript.ARABIC_INDIC
                    or digit_script(text[pos + 1]) is not DigitScript.ARABIC_INDIC
                ):
                    self.error(
                        diag.lex_error(
                            "«٫» بين الأرقام العربية-الهندية بس؛ مع 0-9 استعمل «.»",
                            self.span(start, pos + 2),
                        )
                    )
                    state.reported = True
                is_float = True
                pos = self._eat_digits(pos + 1, state)
            else:
                self.error(
                    diag.lex_error(
                        "بعد «٫» لازم رقم — قصدك «،»؟", self.span(start, pos + 1)
                    )
                )
                state.reported = True
                pos += 1

        if not after_dot and pos < length and text[pos] in "eE":
            exponent = pos + 1
            if exponent < length and text[exponent] in "+-":
                exponent += 1
            if exponent < length and digit_script(text[exponent]) is not None:
                is_float = True
                pos = self._eat_digits(exponent, state)

        pos = self._reject_trailing_word(start, pos, state)
        body = _fold_number_text(text[start:pos])
        if is_float:
            try:
                value: object = float(body)
            except ValueError:  # pragma: no cover - defensive
                value = 0.0
            kind = TokenKind.FLOAT
        else:
            try:
                value = int(body) if body else 0
            except ValueError:  # pragma: no cover - defensive
                value = 0
            kind = TokenKind.INT
        self._report_digit_scripts(state, start, pos)
        self.pos = pos
        self.emit(kind, start, pos, value)

    def _scan_radix_number(self, start: int) -> None:
        text = self.text
        length = len(text)
        base, digits = _RADIX_PREFIXES[text[start + 1].lower()]
        pos = start + 2
        body_start = pos
        while pos < length and (text[pos] in digits or text[pos] == "_"):
            pos += 1
        body = text[body_start:pos].replace("_", "")
        state = _DigitRun(DigitScript.WESTERN)
        if not body or text[body_start] == "_":
            self.error(
                diag.lex_error(
                    f"بعد {diag.quote(text[start:start + 2])} لازم أرقام",
                    self.span(start, pos),
                )
            )
            state.reported = True
            value = 0
        else:
            value = int(body, base)
        pos = self._reject_trailing_word(start, pos, state)
        self.pos = pos
        self.emit(TokenKind.INT, start, pos, value)

    def _eat_digits(self, pos: int, state: "_DigitRun") -> int:
        """Consume digits (any script) and ``_`` separators, noting the scripts."""
        text = self.text
        length = len(text)
        seen = 0
        while pos < length:
            char = text[pos]
            script = digit_script(char)
            if script is None:
                if char == "_" and seen:
                    pos += 1
                    continue
                break
            if script is DigitScript.EXTENDED_ARABIC_INDIC:
                state.persian = True
            elif script is not state.script:
                state.mixed = True
            seen += 1
            pos += 1
        return pos

    def _reject_trailing_word(self, start: int, pos: int, state: "_DigitRun") -> int:
        """§3: ``١٢س`` is an error, not two tokens.  Swallow the word."""
        text = self.text
        length = len(text)
        if pos >= length or not is_id_raw(text[pos]):
            return pos
        end = pos
        while end < length and is_id_raw(text[end]):
            end += 1
        if not state.reported:
            self.error(
                diag.lex_error(
                    f"مش ينفع اسم لازق في رقم: {diag.quote(text[start:end])}",
                    self.span(start, end),
                )
            )
            state.reported = True
        return end

    def _report_digit_scripts(self, state: "_DigitRun", start: int, end: int) -> None:
        if state.persian:
            self.error(diag.persian_digits(self.span(start, end)))
        elif state.mixed:
            self.error(diag.mixed_digit_scripts(self.span(start, end)))

    # -- words: identifiers, keywords, prefixed literals -------------------- #

    def _scan_word(self, start: int) -> None:
        text = self.text
        length = len(text)
        pos = start
        while pos < length and is_id_raw(text[pos]):
            pos += 1
        raw = text[start:pos]
        folded = normalize_identifier(raw)

        # ب'a'  ب"…"  سي"…"  خام"…"  -- a literal prefix, no space allowed.
        prefix_kind = STRING_PREFIXES.get(folded)
        if prefix_kind is not None and pos < length:
            if text[pos] == '"':
                self._scan_prefixed_string(start, pos, prefix_kind)
                return
            if text[pos] == "'" and prefix_kind is TokenKind.BSTRING:
                self._scan_byte(start, pos)
                return

        self.pos = pos

        if folded == "_":
            self.emit(TokenKind.UNDERSCORE, start, pos)
            return
        if not is_valid_identifier(folded):
            # Part 2 §2: an empty fold («ـــ», a lone «ء») or a fold that starts
            # with a digit.  No plausible token to emit, so none is.
            self.error(diag.empty_identifier(self.span(start, pos)))
            return

        # The two merged keywords of §7.  «.طول» is never a while (that is the
        # length field), and neither is a «طول» that no «ما» follows.
        if folded == WHILE_FIRST_WORD and self.prev_kind() is not TokenKind.DOT:
            end = self._merged_second_word(pos, {WHILE_SECOND_WORD})
            if end is not None:
                self.pos = end
                self.emit(TokenKind.WHILE, start, end)
                return
        if folded == UNSAFE_FIRST_WORD and self.prev_kind() is not TokenKind.DOT:
            end = self._merged_second_word(pos, UNSAFE_SECOND_WORD)
            if end is not None:
                self.pos = end
                self.emit(TokenKind.UNSAFE, start, end)
                return

        if folded in RESERVED_NON_KEYWORDS:
            # Part 2 §2.2 *Decision*: a bare «مسؤوليتي» is reserved.  Recover
            # with an IDENT so the parser sees a plausible stream.
            self.error(diag.reserved_word(raw, _UNSAFE_SPELLING, self.span(start, pos)))
            self.emit(TokenKind.IDENT, start, pos, folded)
            return

        keyword = keyword_lookup(folded)
        if keyword is not None:
            self.emit(keyword, start, pos)
            return
        self.emit(TokenKind.IDENT, start, pos, folded)

    def _merged_second_word(self, pos: int, keys: frozenset[str] | set[str]) -> int | None:
        """End offset of ``ما`` / ``مسؤوليتي`` right after ``pos``, else ``None``.

        Only whitespace may sit between the two words and it may not contain a
        newline, so the merge is "adjacent on one line" exactly as §7 says.
        """
        text = self.text
        length = len(text)
        cursor = pos
        while cursor < length and text[cursor] in WHITESPACE:
            cursor += 1
        word_start = cursor
        while cursor < length and is_id_raw(text[cursor]):
            cursor += 1
        if cursor == word_start:
            return None
        if normalize_identifier(text[word_start:cursor]) not in keys:
            return None
        return cursor

    # -- strings (Part 2 §4) ----------------------------------------------- #

    def _scan_prefixed_string(self, start: int, quote: int, kind: TokenKind) -> None:
        """``سي"…"``, ``ب"…"`` or the stage-1 ``خام"…"``.  ``quote`` is the ``"``."""
        if kind is TokenKind.CSTRING:
            self._scan_byte_string(start, quote, nul=True, kind=TokenKind.CSTRING)
        elif kind is TokenKind.BSTRING:
            self._scan_byte_string(start, quote, nul=False, kind=TokenKind.BSTRING)
        else:  # خام"…" -- raw string, stage 1 (Part 6 §2.1)
            self._scan_raw_string(start, quote)

    def _scan_double_quoted(self, start: int, quote: int) -> None:
        """An unprefixed ``"…"`` (or the stage-1 ``\"\"\"…\"\"\"``)."""
        if self.text.startswith('"""', quote):
            self._scan_triple_quoted(start, quote)
            return
        self._scan_text_string(start, quote)

    def _scan_text_string(self, start: int, quote: int) -> None:
        """``"…"``: escapes and interpolation active, no raw newline."""
        text = self.text
        length = len(text)
        pos = quote + 1
        pieces: list[InterpPart] = []
        buffer: list[str] = []
        while True:
            if pos >= length or text[pos] == "\n":
                self.error(diag.unterminated("النص", self.span(start, pos)))
                break
            char = text[pos]
            if char == '"':
                pos += 1
                break
            if char == "\\":
                pos, value = self._escape(pos, allow_x=False)
                if isinstance(value, str):
                    buffer.append(value)
                continue
            if char == "{":
                if text.startswith("{{", pos):  # Part 2 §4: doubling, no «\{»
                    buffer.append("{")
                    pos += 2
                    continue
                if buffer:
                    pieces.append("".join(buffer))
                    buffer = []
                pos = self._scan_hole(pos, pieces)
                continue
            if char == "}" and text.startswith("}}", pos):
                buffer.append("}")
                pos += 2
                continue
            buffer.append(char)
            pos += 1

        self.pos = pos
        if pieces:
            if buffer:
                pieces.append("".join(buffer))
            self.emit(TokenKind.ISTRING, start, pos, pieces)
        else:
            self.emit(TokenKind.STRING, start, pos, "".join(buffer))

    def _scan_byte_string(self, start: int, quote: int, *, nul: bool, kind: TokenKind) -> None:
        """``سي"…"`` and ``ب"…"``: escapes including ``\\xNN``, no interpolation."""
        text = self.text
        length = len(text)
        pos = quote + 1
        out = bytearray()
        while True:
            if pos >= length or text[pos] == "\n":
                self.error(diag.unterminated("النص", self.span(start, pos)))
                break
            char = text[pos]
            if char == '"':
                pos += 1
                break
            if char == "\\":
                pos, value = self._escape(pos, allow_x=True)
                if isinstance(value, int):
                    out.append(value)
                else:
                    out.extend(value.encode("utf-8"))
                continue
            out.extend(char.encode("utf-8"))
            pos += 1
        if nul:
            out.append(0)
        self.pos = pos
        self.emit(kind, start, pos, bytes(out))

    def _scan_raw_string(self, start: int, quote: int) -> None:
        """``خام"…"`` -- no escapes, no interpolation.  Stage 1 (Part 6 §3)."""
        text = self.text
        length = len(text)
        pos = quote + 1
        while pos < length and text[pos] not in ('"', "\n"):
            pos += 1
        if pos >= length or text[pos] != '"':
            self.error(diag.unterminated("النص", self.span(start, pos)))
            value = text[quote + 1 : pos]
        else:
            value = text[quote + 1 : pos]
            pos += 1
        self.error(diag.not_in_subset('«خام"…"»', self.span(start, pos)))
        self.pos = pos
        self.emit(TokenKind.STRING, start, pos, value)

    def _scan_triple_quoted(self, start: int, quote: int) -> None:
        """``\"\"\"…\"\"\"`` -- stage 1 (Part 6 §3), lexed only to keep going.

        The three multi-line rules of §4 are applied to the text so the token
        carries something sensible; neither escapes nor interpolation are
        processed, because the construct is rejected anyway.
        """
        text = self.text
        length = len(text)
        body = quote + 3
        end = text.find('"""', body)
        if end < 0:
            self.error(diag.unterminated("النص", self.span(start, length)))
            inner, pos = text[body:], length
        else:
            inner, pos = text[body:end], end + 3
        self.error(diag.not_in_subset('«"""…"""»', self.span(start, pos)))
        self.pos = pos
        self.emit(TokenKind.STRING, start, pos, _dedent_multiline(inner))

    def _scan_hole(self, pos: int, pieces: list[InterpPart]) -> int:
        """Scan ``{تعبير[:مواصفة]}`` starting at the ``{``; return the offset after ``}``.

        Part 2 §4.1: a depth count over ``( [ {``, nested string, character and
        byte literals skipped whole, the expression ending at the first ``}`` at
        depth zero and the format specification starting at the first ``:``
        there.
        """
        text = self.text
        length = len(text)
        expr_start = pos + 1
        cursor = expr_start
        depth = 0
        colon = -1
        while cursor < length:
            char = text[cursor]
            if char == "\n":
                break
            if char in ('"', "'"):
                cursor = self._skip_nested_literal(cursor)
                continue
            if char in "([{":
                depth += 1
            elif char in ")]":
                depth = max(depth - 1, 0)
            elif char == "}":
                if depth == 0:
                    expr_end = colon if colon >= 0 else cursor
                    spec = text[colon + 1 : cursor] if colon >= 0 else None
                    pieces.append(
                        InterpHole(
                            text[expr_start:expr_end],
                            spec,
                            self.span(expr_start, expr_end),
                        )
                    )
                    return cursor + 1
                depth -= 1
            elif char == ":" and depth == 0 and colon < 0:
                colon = cursor
            cursor += 1

        self.error(diag.unterminated("الاستيفاء «{…}»", self.span(pos, cursor)))
        expr_end = colon if colon >= 0 else cursor
        pieces.append(
            InterpHole(
                text[expr_start:expr_end], None, self.span(expr_start, expr_end)
            )
        )
        return cursor

    def _skip_nested_literal(self, pos: int) -> int:
        """Skip a ``"…"`` or ``'…'`` inside an interpolation hole, whole."""
        text = self.text
        length = len(text)
        quote = text[pos]
        cursor = pos + 1
        while cursor < length and text[cursor] != "\n":
            if text[cursor] == "\\":
                cursor += 2
                continue
            if text[cursor] == quote:
                return cursor + 1
            cursor += 1
        return cursor

    # -- character and byte literals ---------------------------------------- #

    def _scan_char(self, start: int) -> None:
        """``'ح'`` -- one Unicode scalar value (Part 2 §4)."""
        text = self.text
        length = len(text)
        pos = start + 1
        value = ""
        if pos < length and text[pos] == "\\":
            pos, decoded = self._escape(pos, allow_x=False)
            value = decoded if isinstance(decoded, str) else chr(decoded)
        elif pos < length and text[pos] not in ("'", "\n"):
            value = text[pos]
            pos += 1

        if pos < length and text[pos] == "'":
            pos += 1
            if value == "":
                self.error(diag.lex_error("الحرف فاضي", self.span(start, pos)))
                value = "\0"
        else:
            cursor = pos
            while cursor < length and text[cursor] not in ("'", "\n"):
                cursor += 1
            if cursor < length and text[cursor] == "'":
                self.error(
                    diag.lex_error(
                        "الحرف لازم يكون حرف واحد بس", self.span(start, cursor + 1)
                    )
                )
                pos = cursor + 1
            else:
                self.error(diag.unterminated("الحرف", self.span(start, cursor)))
                pos = cursor
            if value == "":
                value = "\0"
        if len(value) > 1:
            # A rejected escape is kept literally, so it can be longer than one
            # scalar; CHAR.value is always exactly one.
            value = value[0]
        self.pos = pos
        self.emit(TokenKind.CHAR, start, pos, value)

    def _scan_byte(self, start: int, quote: int) -> None:
        """``ب'a'`` -- one ASCII character or one escape (Part 2 §4)."""
        text = self.text
        length = len(text)
        pos = quote + 1
        value = 0
        got = False
        if pos < length and text[pos] == "\\":
            pos, decoded = self._escape(pos, allow_x=True)
            got = True
            if isinstance(decoded, int):
                value = decoded
            elif len(decoded) == 1 and ord(decoded) < 0x100:
                value = ord(decoded)
            else:
                self.error(
                    diag.lex_error("«ب'…'» لازم بايت واحد", self.span(start, pos))
                )
        elif pos < length and text[pos] not in ("'", "\n"):
            char = text[pos]
            got = True
            pos += 1
            if ord(char) < 0x80:
                value = ord(char)
            else:
                self.error(
                    diag.lex_error(
                        "«ب'…'» لازم حرف ASCII واحد أو هروب", self.span(start, pos)
                    )
                )

        if pos < length and text[pos] == "'":
            pos += 1
            if not got:
                self.error(diag.lex_error("البايت فاضي", self.span(start, pos)))
        else:
            cursor = pos
            while cursor < length and text[cursor] not in ("'", "\n"):
                cursor += 1
            if cursor < length and text[cursor] == "'":
                self.error(
                    diag.lex_error("«ب'…'» لازم بايت واحد", self.span(start, cursor + 1))
                )
                pos = cursor + 1
            else:
                self.error(diag.unterminated("البايت", self.span(start, cursor)))
                pos = cursor
        self.pos = pos
        self.emit(TokenKind.BYTE, start, pos, value & 0xFF)

    # -- escapes ------------------------------------------------------------ #

    def _escape(self, pos: int, *, allow_x: bool) -> tuple[int, str | int]:
        """Decode the escape at ``pos`` (the backslash).

        Returns the offset just past it and either the decoded text or, for
        ``\\xNN``, a raw byte.  An unknown escape is reported and kept
        literally, so the rest of the literal still scans.
        """
        text = self.text
        length = len(text)
        start = pos
        pos += 1
        if pos >= length:
            self.error(diag.bad_escape("\\", self.span(start, length)))
            return length, "\\"
        char = text[pos]
        if char in SIMPLE_ESCAPES:
            return pos + 1, SIMPLE_ESCAPES[char]

        if char == "u":
            if pos + 1 < length and text[pos + 1] == "{":
                close = text.find("}", pos + 2, min(length, pos + 10))
                if close >= 0:
                    digits = text[pos + 2 : close]
                    if 1 <= len(digits) <= 6 and all(d in _HEX_DIGITS for d in digits):
                        code = int(digits, 16)
                        if code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF:
                            return close + 1, chr(code)
                    self.error(diag.bad_escape(text[start : close + 1], self.span(start, close + 1)))
                    return close + 1, text[start : close + 1]
            self.error(diag.bad_escape("\\u", self.span(start, pos + 1)))
            return pos + 1, "\\u"

        if char == "x":
            digits = text[pos + 1 : pos + 3]
            valid = len(digits) == 2 and all(d in _HEX_DIGITS for d in digits)
            if allow_x and valid:
                return pos + 3, int(digits, 16)
            end = pos + 3 if valid else pos + 1
            self.error(diag.bad_escape(text[start:end], self.span(start, end)))
            return end, text[start:end]

        self.error(diag.bad_escape(text[start : pos + 1], self.span(start, pos + 1)))
        return pos + 1, text[start : pos + 1]


# --------------------------------------------------------------------------- #
# Small helpers                                                                #
# --------------------------------------------------------------------------- #


class _DigitRun:
    """Mutable bookkeeping for one numeric literal's digit scripts."""

    __slots__ = ("script", "mixed", "persian", "reported")

    def __init__(self, script: DigitScript | None) -> None:
        self.script = script
        self.mixed = False
        self.persian = script is DigitScript.EXTENDED_ARABIC_INDIC
        #: True once this literal has produced a diagnostic, so it produces at
        #: most one.
        self.reported = False


def _fold_number_text(text: str) -> str:
    """The literal's text as ASCII: digits folded, ``_`` dropped, ``٫`` -> ``.``."""
    return fold_digits(text).replace("_", "").replace(ARABIC_DECIMAL_POINT, ".")


def _dedent_multiline(inner: str) -> str:
    """The three ``\"\"\"`` rules of Part 2 §4, applied leniently (stage 1)."""
    if inner.startswith("\r\n"):
        inner = inner[2:]
    elif inner.startswith("\n"):
        inner = inner[1:]
    lines = inner.split("\n")
    if len(lines) < 2:
        return inner
    closing = lines[-1]
    indent = len(closing) - len(closing.lstrip(" \t"))
    if indent == 0 or closing.strip():
        return inner
    out = [line[indent:] if line[:indent].strip() == "" else line.lstrip() for line in lines[:-1]]
    return "\n".join(out) + "\n"
