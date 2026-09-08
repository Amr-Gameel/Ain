"""The عين-٠ parser: ``list[Token]`` in, one :class:`ain.ast.Module` out.

Implements Part 3 of the specification (``docs/spec/03-grammar.md``) and the
contract of ``ain/ARCHITECTURE.md`` §3.2: recursive descent for declarations,
statements, types and patterns, with a Pratt loop over
:data:`ain.ast.SPEC_LEVEL` for expressions.

Nothing here raises out of :func:`parse`: every problem is recorded in the
:class:`DiagnosticBag` and the parser resynchronizes to the next statement or
declaration boundary.  A construct that could not be parsed is simply **absent**
from the tree -- there are no error nodes.

Design notes that the checker relies on
--------------------------------------
* **One pass.**  ARCHITECTURE §3.2 rules that the "declarations before bodies"
  two passes of Part 3 §7.1 live in the *checker*: parsing needs no names, so
  declarations may appear in any order simply because ``parse`` never looks
  anything up.
* **``base[…]`` is always an** :class:`ain.ast.Index` (ARCHITECTURE §3.2 guarantee
  5), even when the brackets hold a range (``س[١..٤]`` is
  ``Index(س, Range(١, ٤))``) or several items.  With **two or more** items --
  always a generic instantiation per Part 3 §7.3 -- ``Index.index`` is a
  :class:`ain.ast.TupleExpr` holding them in order, because that is the only
  list-carrying expression node in the shared model.  The checker rewrites the
  whole thing into a :class:`ain.ast.GenericInstance`;
  :class:`ain.ast.SliceExpr` (which has no ``inclusive`` flag and so cannot
  represent ``..=``) is produced there, not here.
* **Type-or-expression.**  Inside ``[ … ]`` and in intrinsic arguments the
  routine of Part 3 §7.3 decides item by item, so an ``Index.index`` or an
  ``Arg.value`` may hold a :class:`ain.ast.TypeExpr` (``@فسّر([]ثابت بايت، س)``).
  The checker reinterprets the expression forms with the table in §7.3.
* **``StructLit.path``** holds the :class:`ain.ast.Index` node when the literal
  follows a generic instantiation (``خام[ت] { مؤشر: م، طول: ن }``), and a plain
  :class:`ain.ast.Ident` otherwise; it is ``None`` for ``ده { … }``.
* **Desugarings the parser performs** (Part 3 §4, ARCHITECTURE §3.2.6):
  ``والا رجّع …`` / ``والا اخرج …`` / ``والا كمّل`` become
  ``OrElse(rhs=Block([Return|Break|Continue]))``; the same three forms as a
  whole ``شوف`` arm become ``Arm(body=Block([…]))``; ``لو فيه س`` becomes
  ``BindCond([س], Ident(س), implicit_rebind=True)``.  ``لحد ما`` is **not**
  desugared -- it stays an :class:`ain.ast.Until`.
* **Attributes are never interpreted** (ARCHITECTURE §4).  The parser attaches
  them and moves on; ``@مضغوط``/``@تصدير``/``@مدمج`` are the checker's business.

What the parser itself rejects: the four stage-1 keywords of
:data:`ain.tokens.STAGE1_KEYWORDS` (``صفة``, ``أي``, ``اتحاد``, ``ياخد``) and
tuple *types*, because none of them has a node in ``ast.py`` and the information
would otherwise be lost.  Everything else that is outside عين-٠ but has a node
(tuple expressions and patterns, named and default arguments, generic bounds,
destructuring) parses into that node and is the checker's to report.
"""

from __future__ import annotations

from . import ast
from . import diagnostics as diag
from .diagnostics import Diagnostic, DiagnosticBag
from .lexer import lex, lex_fragment
from .source import Span, SourceFile, SourceMap
from .tokens import (
    ASSIGN_KINDS,
    CONTEXTUAL_3ALA,
    CONTEXTUAL_MOSHKELA,
    CONTEXTUAL_QERA2A,
    STAGE1_KEYWORDS,
    DigitScript,
    InterpHole,
    Token,
    TokenKind,
    digit_script,
)

__all__ = [
    "parse",
    "parse_expr_fragment",
    "parse_file",
    "Parser",
    "LOWEST",
    "NO_ORELSE",
]


# --------------------------------------------------------------------------- #
# Small tables                                                                 #
# --------------------------------------------------------------------------- #

#: Binding power that lets the Pratt loop consume everything, ``والا`` included.
LOWEST = ast.ORELSE_PRECEDENCE - 1

#: Binding power that stops just before ``والا`` -- Part 3 §7.3, "an ``expr``
#: with ``والا`` allowed only inside parentheses".
NO_ORELSE = ast.ORELSE_PRECEDENCE

_OPEN_BRACKETS = frozenset({TokenKind.LPAREN, TokenKind.LBRACKET, TokenKind.LBRACE})
_CLOSE_BRACKETS = frozenset({TokenKind.RPAREN, TokenKind.RBRACKET, TokenKind.RBRACE})
_SEPARATORS = frozenset({TokenKind.NEWLINE, TokenKind.SEMI})

#: Literal token kinds that ``primary`` accepts directly.
_LITERALS = frozenset(
    {
        TokenKind.INT,
        TokenKind.FLOAT,
        TokenKind.STRING,
        TokenKind.ISTRING,
        TokenKind.CSTRING,
        TokenKind.BSTRING,
        TokenKind.CHAR,
        TokenKind.BYTE,
    }
)

#: Literal kinds a **pattern** accepts (Part 3 §5: no ``FLOAT``).
_PATTERN_LITERALS = frozenset(
    {TokenKind.INT, TokenKind.STRING, TokenKind.CHAR, TokenKind.BYTE}
)

#: Tokens that can never begin an expression, so an optional value
#: (``رجّع``, ``اخرج``, a half-open range) is absent when one of them is next.
_NOT_EXPR_START = frozenset(
    {
        TokenKind.EOF,
        TokenKind.NEWLINE,
        TokenKind.SEMI,
        TokenKind.COMMA,
        TokenKind.COLON,
        TokenKind.RPAREN,
        TokenKind.RBRACKET,
        TokenKind.RBRACE,
        TokenKind.KW_YEB2A,
        TokenKind.ASSIGN,
    }
)

#: Where a statement may resume after an error.
_STMT_STOPS = frozenset({TokenKind.NEWLINE, TokenKind.SEMI})

#: The prefix operators of Part 3 §6 level 2 (``مش`` is level 12, see below).
_PREFIX_OPS = frozenset(
    {TokenKind.MINUS, TokenKind.TILDE, TokenKind.AMP, TokenKind.STAR}
)

#: The first token of a bracket item that must be parsed as a *type*
#: (Part 3 §7.3).  ``*`` counts only when ``ثابت`` follows, and ``ده`` only when
#: the item ends immediately.
_TYPE_FIRST = frozenset(
    {TokenKind.LBRACKET, TokenKind.AMP, TokenKind.KW_DALA, TokenKind.KW_AYY}
)


class _ParseBail(Exception):
    """Thrown when the current construct cannot produce a node.

    Caught at every statement, declaration, arm, field and item boundary, which
    then resynchronizes.  The diagnostic has already been recorded.
    """


# --------------------------------------------------------------------------- #
# Public entry points                                                          #
# --------------------------------------------------------------------------- #


def parse(tokens: list[Token], source: SourceFile, diags: DiagnosticBag) -> ast.Module:
    """Parse one file's tokens into a :class:`ain.ast.Module`.

    Always returns a module, even after errors.
    """
    return Parser(tokens, diags, file_id=source.file_id).parse_module(source)


def parse_expr_fragment(tokens: list[Token], diags: DiagnosticBag) -> ast.Expr:
    """Parse one expression out of ``tokens`` (an interpolation hole).

    ``tokens`` comes from :func:`ain.lexer.lex_fragment`, so its spans already
    point into the real file.  On a parse error the diagnostic is recorded and
    an empty :class:`ain.ast.TupleExpr` (the unit value) is returned, because
    the signature promises an expression.
    """
    file_id = tokens[0].span.file_id if tokens else 0
    parser = Parser(tokens, diags, file_id=file_id)
    expr = parser.parse_whole_expression()
    if expr is None:
        span = tokens[0].span if tokens else Span(file_id, 0, 0)
        return ast.TupleExpr(span, [])
    return expr


def parse_file(
    path: str,
    *,
    source_map: SourceMap | None = None,
    module_path: str = "",
    diags: DiagnosticBag | None = None,
) -> tuple[ast.Module, DiagnosticBag]:
    """Read, lex and parse one ``.عين`` file -- the ``--dump-ast`` helper.

    ::

        module, bag = parse_file("أهلا.عين")
        print(ast.dump(module))

    Pass ``source_map``/``diags`` to join an existing compilation; otherwise a
    fresh pair is created and the bag is returned so the caller can render it.
    """
    smap = source_map if source_map is not None else SourceMap()
    bag = diags if diags is not None else DiagnosticBag()
    source = smap.load(path, module_path)
    tokens = lex(source, bag)
    return parse(tokens, source, bag), bag


# --------------------------------------------------------------------------- #
# The parser                                                                   #
# --------------------------------------------------------------------------- #


class Parser:
    """Recursive descent over a token list.  Use :func:`parse` instead."""

    def __init__(self, tokens: list[Token], diags: DiagnosticBag, *, file_id: int) -> None:
        self.tokens = tokens
        self.diags = diags
        self.file_id = file_id
        self.pos = 0
        #: Loop labels in scope, innermost last (Part 3 §7.6).
        self.labels: list[str] = []

    # -- token access ------------------------------------------------------ #

    def peek(self, ahead: int = 0) -> Token:
        index = self.pos + ahead
        if index >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[index]

    def at(self, *kinds: TokenKind) -> bool:
        return self.peek().kind in kinds

    def advance(self) -> Token:
        token = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return token

    def accept(self, kind: TokenKind) -> Token | None:
        if self.peek().kind is kind:
            return self.advance()
        return None

    def expect(self, kind: TokenKind, what: str) -> Token | None:
        """Consume ``kind`` or record «ناقص …» and return ``None`` (recoverable)."""
        token = self.accept(kind)
        if token is not None:
            return token
        found = self.peek()
        self.error(diag.expected_token(what, found.span.at_start(), found.describe()))
        return None

    def require(self, kind: TokenKind, what: str) -> Token:
        """Consume ``kind`` or give up on the current construct."""
        token = self.accept(kind)
        if token is not None:
            return token
        found = self.peek()
        self.bail(diag.expected_token(what, found.span.at_start(), found.describe()))
        raise AssertionError  # pragma: no cover - bail always raises

    # -- diagnostics ------------------------------------------------------- #

    def error(self, diagnostic: Diagnostic) -> Diagnostic:
        return self.diags.add(diagnostic)

    def bail(self, diagnostic: Diagnostic) -> None:
        self.diags.add(diagnostic)
        raise _ParseBail(diagnostic.message)

    def unexpected(self, expected: str = "") -> None:
        token = self.peek()
        self.bail(diag.unexpected_token(token.describe(), token.span, expected))

    # -- spans ------------------------------------------------------------- #

    def _end_span(self) -> Span:
        """Span of the last consumed token that is not a ``NEWLINE``."""
        index = self.pos - 1
        while index > 0 and self.tokens[index].kind is TokenKind.NEWLINE:
            index -= 1
        if index < 0:
            index = 0
        return self.tokens[index].span

    def span_from(self, first: Token) -> Span:
        return first.span.to(self._end_span())

    # -- trivia ------------------------------------------------------------ #

    def skip_newlines(self) -> None:
        while self.peek().kind is TokenKind.NEWLINE:
            self.advance()

    def skip_separators(self) -> None:
        while self.peek().kind in _SEPARATORS:
            self.advance()

    def at_separator(self) -> bool:
        return self.peek().kind in _SEPARATORS

    def at_expr_start(self) -> bool:
        return self.peek().kind not in _NOT_EXPR_START

    # -- recovery ---------------------------------------------------------- #

    def recover(self, stops: frozenset[TokenKind] = _STMT_STOPS) -> None:
        """Skip forward to a boundary, never past the enclosing ``}``.

        Brackets opened while scanning are matched, so a separator inside a
        nested group does not stop the scan.  Always terminates: every
        iteration consumes a token, and ``EOF`` ends it.
        """
        depth = 0
        while True:
            kind = self.peek().kind
            if kind is TokenKind.EOF:
                return
            if depth == 0:
                if kind in stops:
                    return
                if kind is TokenKind.RBRACE:
                    return
            if kind in _OPEN_BRACKETS:
                depth += 1
            elif kind in _CLOSE_BRACKETS:
                depth = max(depth - 1, 0)
            self.advance()

    # -- identifiers ------------------------------------------------------- #

    def require_ident(self, what: str) -> Token:
        """An ``IDENT`` token, with a keyword-aware message (Part 2 §2.1)."""
        token = self.peek()
        if token.kind is TokenKind.IDENT:
            return self.advance()
        if token.kind.is_keyword:
            self.advance()
            self.bail(diag.reserved_word(token.text, token.kind.text, token.span))
        self.bail(diag.expected_token(what, token.span.at_start(), token.describe()))
        raise AssertionError  # pragma: no cover - bail always raises

    @staticmethod
    def key_of(token: Token) -> str:
        return token.value if isinstance(token.value, str) else ""

    def at_3ala(self) -> bool:
        """Is the current token the contextual ``على`` (Part 3 §7.11)?"""
        token = self.peek()
        return token.kind is TokenKind.IDENT and token.key == CONTEXTUAL_3ALA

    # ------------------------------------------------------------------ #
    # Module                                                             #
    # ------------------------------------------------------------------ #

    def parse_module(self, source: SourceFile) -> ast.Module:
        module = ast.Module(source.whole_span(), source.module_path)
        self.skip_separators()
        while not self.at(TokenKind.EOF):
            before = self.pos
            try:
                if self.at(TokenKind.KW_HAAT):
                    imported = self.parse_import()
                    if imported is not None:
                        module.imports.append(imported)
                else:
                    declared = self.parse_decl()
                    if declared is not None:
                        module.decls.append(declared)
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
            if not self.at(TokenKind.EOF) and not self.at_separator():
                if self.pos != before:
                    token = self.peek()
                    self.error(
                        diag.unexpected_token(token.describe(), token.span, "آخر السطر")
                    )
                self.recover()
            self.skip_separators()
        return module

    # -- imports ----------------------------------------------------------- #

    def parse_import(self) -> ast.Import | None:
        first = self.require(TokenKind.KW_HAAT, "«هات»")
        if self.accept(TokenKind.KW_MEN) is not None:
            path, path_span = self.parse_dotted_path()
            self.require(TokenKind.LBRACE, "«{»")
            items: list[ast.ImportItem] = []
            while True:
                self.skip_separators()
                if self.at(TokenKind.RBRACE, TokenKind.EOF):
                    break
                name = self.require_ident("اسم")
                items.append(ast.ImportItem(name.span, self.key_of(name)))
                self.skip_separators()
                if self.accept(TokenKind.COMMA) is None:
                    break
            self.skip_separators()
            self.expect(TokenKind.RBRACE, "«}»")
            return ast.Import(self.span_from(first), path, path_span, items=items)

        path, path_span = self.parse_dotted_path()
        alias: str | None = None
        alias_span: Span | None = None
        if self.accept(TokenKind.KW_BESM) is not None:
            token = self.require_ident("اسم مستعار")
            alias, alias_span = self.key_of(token), token.span
        return ast.Import(self.span_from(first), path, path_span, alias, alias_span)

    def parse_dotted_path(self) -> tuple[list[str], Span]:
        first = self.require_ident("مسار الوحدة")
        parts = [self.key_of(first)]
        span = first.span
        while self.peek().kind is TokenKind.DOT and self.peek(1).kind is TokenKind.IDENT:
            self.advance()
            token = self.advance()
            parts.append(self.key_of(token))
            span = span.to(token.span)
        return parts, span

    # ------------------------------------------------------------------ #
    # Declarations                                                       #
    # ------------------------------------------------------------------ #

    def parse_decl(self) -> ast.Decl | None:
        first = self.peek()
        attrs = self.parse_attributes(allow_newline=True)
        if attrs and self.at(TokenKind.EOF):
            self.unexpected("تعريف")
        if not attrs:
            first = self.peek()
        vis = self.parse_visibility()
        return self.parse_decl_body(first, attrs, vis)

    def parse_decl_body(
        self, first: Token, attrs: list[ast.Attribute], vis: ast.Visibility
    ) -> ast.Decl | None:
        is_unsafe = self.accept(TokenKind.UNSAFE) is not None
        kind = self.peek().kind

        if kind is TokenKind.KW_DALA:
            return self.parse_fn_decl(first, attrs, vis, is_unsafe)
        if is_unsafe:
            self.unexpected("«دالة» بعد «على مسؤوليتي»")
        if kind is TokenKind.KW_NOU3:
            return self.parse_type_decl(first, attrs, vis)
        if kind is TokenKind.KW_TABBA2:
            return self.parse_impl_decl(first, attrs)
        if kind is TokenKind.KW_THABET:
            return self.parse_const_decl(first, attrs, vis)
        if kind in (TokenKind.KW_KHALLI, TokenKind.KW_HOTT):
            return self.parse_global_decl(first, attrs, vis)
        if kind is TokenKind.KW_BARRA:
            return self.parse_extern_block(first, attrs, vis)
        if kind in STAGE1_KEYWORDS:
            token = self.advance()
            self.error(diag.stage1_feature(token.text, token.span))
            self.skip_stage1_decl()
            return None
        self.unexpected("تعريف")
        return None

    def skip_stage1_decl(self) -> None:
        """Swallow a ``صفة``/``اتحاد`` declaration whole, braces matched."""
        while not self.at(TokenKind.EOF) and not self.at_separator():
            if self.at(TokenKind.LBRACE):
                depth = 0
                while not self.at(TokenKind.EOF):
                    kind = self.advance().kind
                    if kind in _OPEN_BRACKETS:
                        depth += 1
                    elif kind in _CLOSE_BRACKETS:
                        depth -= 1
                        if depth <= 0:
                            return
                return
            self.advance()

    def parse_visibility(self) -> ast.Visibility:
        """``vis = "عام" [ "(" "قراءة" ")" ]`` — Part 3 §1, one fixed word."""
        if self.accept(TokenKind.KW_3AAM) is None:
            return ast.Visibility.PRIVATE
        if self.accept(TokenKind.LPAREN) is None:
            return ast.Visibility.PUBLIC
        token = self.peek()
        if token.kind is TokenKind.IDENT and token.key == CONTEXTUAL_QERA2A:
            self.advance()
        else:
            self.error(diag.expected_token("«قراءة»", token.span.at_start(), token.describe()))
            if token.kind is TokenKind.IDENT:
                self.advance()
        self.expect(TokenKind.RPAREN, "«)»")
        return ast.Visibility.READ_ONLY

    # -- attributes -------------------------------------------------------- #

    def parse_attributes(self, *, allow_newline: bool) -> list[ast.Attribute]:
        attrs: list[ast.Attribute] = []
        while self.at(TokenKind.AT):
            at_token = self.advance()
            name_token = self.require_ident("اسم الصفة")
            args: list[ast.Expr] = []
            if self.accept(TokenKind.LPAREN) is not None:
                while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                    args.append(self.parse_attr_arg())
                    if self.accept(TokenKind.COMMA) is None:
                        break
                self.expect(TokenKind.RPAREN, "«)»")
            attrs.append(
                ast.Attribute(
                    at_token.span.to(self._end_span()),
                    self.key_of(name_token),
                    name_token.span,
                    args,
                )
            )
            if allow_newline:
                self.skip_newlines()
        return attrs

    def parse_attr_arg(self) -> ast.Expr:
        token = self.peek()
        if token.kind is TokenKind.IDENT:
            self.advance()
            return ast.Ident(token.span, [self.key_of(token)], [token.span])
        if token.kind is TokenKind.ISTRING:
            self.advance()
            self.error(diag.istring_not_allowed(token.span))
            return ast.StringLit(token.span, "")
        if token.kind in _LITERALS:
            return self.parse_literal()
        if token.kind is TokenKind.MINUS:
            self.advance()
            inner = self.parse_attr_arg()
            return ast.Unary(token.span.to(self._end_span()), ast.UnaryOp.NEG, inner)
        self.unexpected("اسم أو قيمة")
        raise AssertionError  # pragma: no cover - unexpected always bails

    # -- functions --------------------------------------------------------- #

    def parse_fn_decl(
        self,
        first: Token,
        attrs: list[ast.Attribute],
        vis: ast.Visibility,
        is_unsafe: bool,
        *,
        extern_dll: str | None = None,
    ) -> ast.FnDecl:
        self.require(TokenKind.KW_DALA, "«دالة»")
        name_token = self.require_ident("اسم الدالة")
        generics = self.parse_generics() if self.at(TokenKind.LBRACKET) else []

        receiver = ast.Receiver.NONE
        receiver_span: Span | None = None
        params: list[ast.Param] = []
        is_variadic = False

        self.require(TokenKind.LPAREN, "«(»")
        position = 0
        while not self.at(TokenKind.RPAREN, TokenKind.EOF):
            if self.at(TokenKind.ELLIPSIS):
                self.advance()
                is_variadic = True
                break
            found = self.receiver_kind()
            if found is not None:
                start = self.peek()
                self.consume_receiver()
                if position == 0 and extern_dll is None:
                    receiver = found
                    receiver_span = start.span.to(self._end_span())
                else:
                    self.error(
                        diag.unexpected_token(
                            "ده", start.span.to(self._end_span()), "أول معامل بس"
                        )
                    )
            else:
                params.append(self.parse_param(in_extern=extern_dll is not None))
            position += 1
            if self.accept(TokenKind.COMMA) is None:
                break
        self.expect(TokenKind.RPAREN, "«)»")

        ret_type: ast.TypeExpr | None = None
        if self.accept(TokenKind.COLON) is not None:
            ret_type = self.parse_type()

        body: ast.Block | ast.Expr | None = None
        if extern_dll is None:
            if self.at(TokenKind.LBRACE):
                body = self.parse_block()
            elif self.accept(TokenKind.ASSIGN) is not None:
                body = self.parse_expr()

        return ast.FnDecl(
            self.span_from(first),
            self.key_of(name_token),
            name_token.span,
            generics,
            receiver,
            receiver_span,
            params,
            ret_type,
            body,
            vis,
            is_unsafe,
            is_variadic,
            extern_dll,
            attrs,
        )

    def receiver_kind(self) -> ast.Receiver | None:
        kind = self.peek().kind
        if kind is TokenKind.KW_DA:
            return ast.Receiver.VALUE
        if kind is TokenKind.AMP and self.peek(1).kind is TokenKind.KW_DA:
            return ast.Receiver.REF
        if kind is TokenKind.KW_HOTT and self.peek(1).kind is TokenKind.KW_DA:
            return ast.Receiver.MUT_VALUE
        return None

    def consume_receiver(self) -> None:
        if self.peek().kind in (TokenKind.AMP, TokenKind.KW_HOTT):
            self.advance()
        self.require(TokenKind.KW_DA, "«ده»")

    def parse_param(self, *, in_extern: bool = False) -> ast.Param:
        first = self.peek()
        is_mut = self.accept(TokenKind.KW_HOTT) is not None
        name_token = self.require_ident("اسم المعامل")
        self.require(TokenKind.COLON, "«:» ونوع المعامل")
        param_type = self.parse_type()
        default: ast.Expr | None = None
        if self.accept(TokenKind.ASSIGN) is not None:
            default = self.parse_expr()
            if in_extern:
                self.error(
                    diag.not_in_subset("القيم الافتراضية جوه «بره»", default.span)
                )
        return ast.Param(
            self.span_from(first),
            is_mut,
            self.key_of(name_token),
            name_token.span,
            param_type,
            default,
        )

    def parse_generics(self) -> list[ast.GenericParam]:
        self.require(TokenKind.LBRACKET, "«[»")
        out: list[ast.GenericParam] = []
        while not self.at(TokenKind.RBRACKET, TokenKind.EOF):
            name_token = self.require_ident("اسم نوع عام")
            bounds: list[ast.TypeExpr] = []
            if self.accept(TokenKind.COLON) is not None:
                bounds.append(self.parse_type(walla=False))
                while self.accept(TokenKind.PLUS) is not None:
                    bounds.append(self.parse_type(walla=False))
            out.append(
                ast.GenericParam(
                    name_token.span.to(self._end_span()),
                    self.key_of(name_token),
                    name_token.span,
                    bounds,
                )
            )
            if self.accept(TokenKind.COMMA) is None:
                break
        self.expect(TokenKind.RBRACKET, "«]»")
        return out

    # -- types, unions and aliases ----------------------------------------- #

    def parse_type_decl(
        self, first: Token, attrs: list[ast.Attribute], vis: ast.Visibility
    ) -> ast.Decl:
        self.require(TokenKind.KW_NOU3, "«نوع»")
        name_token = self.require_ident("اسم النوع")
        generics = self.parse_generics() if self.at(TokenKind.LBRACKET) else []

        if self.accept(TokenKind.ASSIGN) is not None:
            target = self.parse_type()
            return ast.AliasDecl(
                self.span_from(first),
                self.key_of(name_token),
                name_token.span,
                target,
                generics,
                vis,
                attrs,
            )

        self.require(TokenKind.LBRACE, "«{» أو «=»")
        self.skip_separators()
        if self.at(TokenKind.KW_YA):
            variants = self.parse_variants()
            self.expect(TokenKind.RBRACE, "«}»")
            return ast.UnionDecl(
                self.span_from(first),
                self.key_of(name_token),
                name_token.span,
                generics,
                variants,
                vis,
                attrs,
            )
        fields = self.parse_field_list()
        self.expect(TokenKind.RBRACE, "«}»")
        return ast.TypeDecl(
            self.span_from(first),
            self.key_of(name_token),
            name_token.span,
            generics,
            fields,
            vis,
            attrs,
        )

    def parse_field_list(self) -> list[ast.FieldDecl]:
        fields: list[ast.FieldDecl] = []
        while True:
            self.skip_separators()
            while self.accept(TokenKind.COMMA) is not None:
                self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                fields.append(self.parse_field())
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        return fields

    def parse_field(self) -> ast.FieldDecl:
        first = self.peek()
        attrs = self.parse_attributes(allow_newline=True)
        if not attrs:
            first = self.peek()
        vis = self.parse_visibility()
        name_token = self.require_ident("اسم الحقل")
        self.require(TokenKind.COLON, "«:» ونوع الحقل")
        field_type = self.parse_type()
        default: ast.Expr | None = None
        if self.accept(TokenKind.ASSIGN) is not None:
            default = self.parse_expr()
        return ast.FieldDecl(
            self.span_from(first),
            self.key_of(name_token),
            name_token.span,
            field_type,
            default,
            vis,
            attrs,
        )

    def parse_variants(self) -> list[ast.Variant]:
        variants: list[ast.Variant] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                first = self.require(TokenKind.KW_YA, "«يا»")
                name_token = self.require_ident("اسم الحالة")
                fields: list[ast.VariantField] = []
                if self.accept(TokenKind.LPAREN) is not None:
                    while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                        fields.append(self.parse_variant_field())
                        if self.accept(TokenKind.COMMA) is None:
                            break
                    self.expect(TokenKind.RPAREN, "«)»")
                tag_value: ast.Expr | None = None
                if self.accept(TokenKind.ASSIGN) is not None:
                    tag_value = self.parse_expr()
                variants.append(
                    ast.Variant(
                        self.span_from(first),
                        self.key_of(name_token),
                        name_token.span,
                        fields,
                        tag_value,
                    )
                )
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        return variants

    def parse_variant_field(self) -> ast.VariantField:
        first = self.peek()
        name: str | None = None
        name_span: Span | None = None
        if first.kind is TokenKind.IDENT and self.peek(1).kind is TokenKind.COLON:
            self.advance()
            self.advance()
            name, name_span = self.key_of(first), first.span
        field_type = self.parse_type()
        return ast.VariantField(self.span_from(first), name, name_span, field_type)

    # -- طبّق --------------------------------------------------------------- #

    def parse_impl_decl(self, first: Token, attrs: list[ast.Attribute]) -> ast.ImplDecl:
        self.require(TokenKind.KW_TABBA2, "«طبّق»")
        generics = self.parse_generics() if self.at(TokenKind.LBRACKET) else []
        trait: ast.TypeExpr | None = None
        if self.at_3ala():
            self.advance()
        else:
            trait = self.parse_type(walla=False)
            if self.at_3ala():
                self.advance()
            else:
                token = self.peek()
                self.bail(
                    diag.expected_token("«على»", token.span.at_start(), token.describe())
                )
        target = self.parse_type(walla=False)
        self.require(TokenKind.LBRACE, "«{»")
        members: list[ast.Decl] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                member = self.parse_impl_member()
                if member is not None:
                    members.append(member)
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        self.expect(TokenKind.RBRACE, "«}»")
        return ast.ImplDecl(self.span_from(first), target, generics, trait, members, attrs)

    def parse_impl_member(self) -> ast.Decl | None:
        first = self.peek()
        attrs = self.parse_attributes(allow_newline=True)
        if not attrs:
            first = self.peek()
        vis = self.parse_visibility()
        if self.at(TokenKind.KW_NOU3):
            return self.parse_type_decl(first, attrs, vis)
        if self.at(TokenKind.KW_THABET):
            return self.parse_const_decl(first, attrs, vis)
        is_unsafe = self.accept(TokenKind.UNSAFE) is not None
        if self.at(TokenKind.KW_DALA):
            return self.parse_fn_decl(first, attrs, vis, is_unsafe)
        self.unexpected("«دالة» أو «نوع» أو «ثابت»")
        return None

    # -- constants, globals and extern blocks ------------------------------ #

    def parse_const_decl(
        self, first: Token, attrs: list[ast.Attribute], vis: ast.Visibility
    ) -> ast.ConstDecl:
        self.require(TokenKind.KW_THABET, "«ثابت»")
        name_token = self.require_ident("اسم الثابت")
        const_type: ast.TypeExpr | None = None
        if self.accept(TokenKind.COLON) is not None:
            const_type = self.parse_type()
        self.require(TokenKind.ASSIGN, "«=» وقيمة الثابت")
        value = self.parse_expr()
        return ast.ConstDecl(
            self.span_from(first),
            self.key_of(name_token),
            name_token.span,
            value,
            const_type,
            vis,
            attrs,
        )

    def parse_global_decl(
        self, first: Token, attrs: list[ast.Attribute], vis: ast.Visibility
    ) -> ast.GlobalDecl:
        keyword = self.advance()
        is_mut = keyword.kind is TokenKind.KW_HOTT
        name_token = self.require_ident("اسم المتغير")
        global_type: ast.TypeExpr | None = None
        if self.accept(TokenKind.COLON) is not None:
            global_type = self.parse_type()
        value: ast.Expr | None = None
        if self.accept(TokenKind.ASSIGN) is not None:
            value = self.parse_expr()
        else:
            token = self.peek()
            self.error(
                diag.expected_token("«=» وقيمة ثابتة", token.span.at_start(), token.describe())
            )
        return ast.GlobalDecl(
            self.span_from(first),
            is_mut,
            self.key_of(name_token),
            name_token.span,
            global_type,
            value,
            vis,
            None,
            attrs,
        )

    def parse_extern_block(
        self, first: Token, attrs: list[ast.Attribute], vis: ast.Visibility
    ) -> ast.ExternBlock:
        self.require(TokenKind.KW_BARRA, "«بره»")
        dll: str | None = None
        if self.at(TokenKind.STRING):
            token = self.advance()
            dll = token.value if isinstance(token.value, str) else ""
        elif self.at(TokenKind.ISTRING):
            token = self.advance()
            self.error(diag.istring_not_allowed(token.span))
        self.require(TokenKind.LBRACE, "«{»")
        items: list[ast.Decl] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                items.append(self.parse_extern_item(dll, vis))
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        self.expect(TokenKind.RBRACE, "«}»")
        return ast.ExternBlock(self.span_from(first), dll, items, attrs)

    def parse_extern_item(self, dll: str | None, vis: ast.Visibility) -> ast.Decl:
        first = self.peek()
        item_attrs = self.parse_attributes(allow_newline=True)
        if not item_attrs:
            first = self.peek()
        if self.at(TokenKind.KW_DALA):
            return self.parse_fn_decl(first, item_attrs, vis, False, extern_dll=dll)
        if self.at(TokenKind.KW_HOTT):
            self.advance()
            name_token = self.require_ident("اسم المتغير")
            self.require(TokenKind.COLON, "«:» ونوع المتغير")
            item_type = self.parse_type()
            return ast.GlobalDecl(
                self.span_from(first),
                True,
                self.key_of(name_token),
                name_token.span,
                item_type,
                None,
                vis,
                dll,
                item_attrs,
            )
        self.unexpected("«دالة» أو «حط»")
        raise AssertionError  # pragma: no cover - unexpected always bails

    # ------------------------------------------------------------------ #
    # Types (Part 3 §2)                                                  #
    # ------------------------------------------------------------------ #

    def parse_type(self, *, walla: bool = True) -> ast.TypeExpr:
        """``type`` when ``walla`` is true, ``type_nr`` when it is false.

        ``walla=False`` is the "no result" mode of Part 3 §2: after ``زي`` and
        inside ``[ … ]`` the type parser never consumes ``والا``, at any level.
        """
        inner = self.parse_opt_type(walla=walla)
        if walla and self.at(TokenKind.KW_WALLA):
            self.advance()
            err = self.parse_opt_type(walla=walla)
            return ast.ResultType(inner.span.to(self._end_span()), inner, err)
        return inner

    def parse_opt_type(self, *, walla: bool) -> ast.TypeExpr:
        inner = self.parse_prefix_type(walla=walla)
        while self.at(TokenKind.QUESTION):
            question = self.advance()
            inner = ast.OptionalType(inner.span.to(question.span), inner)
        return inner

    def parse_prefix_type(self, *, walla: bool) -> ast.TypeExpr:
        first = self.peek()
        kind = first.kind

        if kind is TokenKind.STAR:
            self.advance()
            is_const = self.accept(TokenKind.KW_THABET) is not None
            inner = self.parse_prefix_type(walla=walla)
            return ast.PointerType(self.span_from(first), is_const, inner)

        if kind is TokenKind.AMP:
            self.advance()
            is_const = self.accept(TokenKind.KW_THABET) is not None
            if self.at(TokenKind.KW_AYY):
                token = self.advance()
                self.error(diag.stage1_feature(token.text, token.span))
                inner = self.parse_core_type(walla=walla)
            else:
                inner = self.parse_prefix_type(walla=walla)
            return ast.RefType(self.span_from(first), is_const, inner)

        if kind is TokenKind.KW_AYY:
            self.advance()
            self.error(diag.stage1_feature(first.text, first.span))
            inner = self.parse_core_type(walla=walla)
            inner.span = self.span_from(first)
            return inner

        if kind is TokenKind.LBRACKET:
            self.advance()
            if self.accept(TokenKind.RBRACKET) is not None:
                is_const = self.accept(TokenKind.KW_THABET) is not None
                inner = self.parse_prefix_type(walla=walla)
                return ast.SliceType(self.span_from(first), is_const, inner)
            length = self.parse_expr(NO_ORELSE)
            self.expect(TokenKind.RBRACKET, "«]»")
            inner = self.parse_prefix_type(walla=walla)
            return ast.ArrayType(self.span_from(first), length, inner)

        return self.parse_core_type(walla=walla)

    def parse_core_type(self, *, walla: bool) -> ast.TypeExpr:
        first = self.peek()
        kind = first.kind

        if kind is TokenKind.KW_DA:
            self.advance()
            return ast.SelfType(first.span)

        if kind is TokenKind.LPAREN:
            self.advance()
            if self.accept(TokenKind.RPAREN) is not None:
                return ast.UnitType(self.span_from(first))
            items = [self.parse_type(walla=True)]
            while self.accept(TokenKind.COMMA) is not None:
                if self.at(TokenKind.RPAREN):
                    break
                items.append(self.parse_type(walla=True))
            self.expect(TokenKind.RPAREN, "«)»")
            if len(items) > 1:
                self.error(diag.not_in_subset("الأزواج (tuples)", self.span_from(first)))
            items[0].span = self.span_from(first)
            return items[0]

        if kind is TokenKind.AT or kind is TokenKind.KW_DALA:
            if kind is TokenKind.AT:
                self.parse_attributes(allow_newline=False)
            self.require(TokenKind.KW_DALA, "«دالة»")
            self.require(TokenKind.LPAREN, "«(»")
            params: list[ast.TypeExpr] = []
            while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                params.append(self.parse_type(walla=walla))
                if self.accept(TokenKind.COMMA) is None:
                    break
            self.expect(TokenKind.RPAREN, "«)»")
            ret: ast.TypeExpr | None = None
            if self.accept(TokenKind.COLON) is not None:
                ret = self.parse_type(walla=walla)
            return ast.FnPtrType(self.span_from(first), params, ret)

        if kind in STAGE1_KEYWORDS:
            self.advance()
            self.bail(diag.stage1_feature(first.text, first.span))

        path, _path_span = self.parse_dotted_path()
        targs: list[ast.TypeExpr] = []
        if self.at(TokenKind.LBRACKET):
            self.advance()
            while not self.at(TokenKind.RBRACKET, TokenKind.EOF):
                targs.append(self.parse_type(walla=False))
                if self.accept(TokenKind.COMMA) is None:
                    break
            self.expect(TokenKind.RBRACKET, "«]»")
        return ast.NamedType(self.span_from(first), path, targs)

    def parse_type_or_expr(self) -> ast.Node:
        """Part 3 §7.3: one bracket item, decided by its first token."""
        kind = self.peek().kind
        if kind in _TYPE_FIRST:
            return self.parse_type(walla=False)
        if kind is TokenKind.STAR and self.peek(1).kind is TokenKind.KW_THABET:
            return self.parse_type(walla=False)
        if kind is TokenKind.KW_DA and self.peek(1).kind in (
            TokenKind.RBRACKET,
            TokenKind.COMMA,
            TokenKind.RPAREN,
        ):
            return self.parse_type(walla=False)
        return self.parse_expr(NO_ORELSE)

    # ------------------------------------------------------------------ #
    # Blocks and statements (Part 3 §3)                                  #
    # ------------------------------------------------------------------ #

    def parse_block(self, attrs: list[ast.Attribute] | None = None) -> ast.Block:
        first = self.require(TokenKind.LBRACE, "«{»")
        stmts: list[ast.Stmt] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                statement = self.parse_stmt()
                if statement is not None:
                    stmts.append(statement)
                if not self.at(TokenKind.RBRACE, TokenKind.EOF) and not self.at_separator():
                    token = self.peek()
                    self.error(
                        diag.unexpected_token(token.describe(), token.span, "آخر الجملة")
                    )
                    self.recover()
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        end = self.expect(TokenKind.RBRACE, "«}»")
        if end is None:
            self.error(diag.unterminated("القوس «{»", first.span))
        return ast.Block(self.span_from(first), stmts, list(attrs or []))

    def parse_stmt(self) -> ast.Stmt | None:
        first = self.peek()
        attrs: list[ast.Attribute] = []

        if first.kind is TokenKind.AT:
            after = self.scan_attributes(self.pos)
            if after is not None and self.tokens[after].kind in (
                TokenKind.KW_KHALLI,
                TokenKind.KW_HOTT,
            ):
                attrs = self.parse_attributes(allow_newline=False)

        kind = self.peek().kind

        if kind is TokenKind.KW_THABET:
            return self.parse_const_decl(first, attrs, ast.Visibility.PRIVATE)
        if kind in (TokenKind.KW_KHALLI, TokenKind.KW_HOTT):
            return self.parse_binding_stmt(first, attrs)
        if kind is TokenKind.KW_RAGGA3:
            return self.parse_return()
        if kind is TokenKind.KW_OKHROG:
            return self.parse_break()
        if kind is TokenKind.KW_KAMMEL:
            return self.parse_continue()
        if kind is TokenKind.KW_BA3DEEN:
            return self.parse_defer()
        if kind in (TokenKind.WHILE, TokenKind.KW_LAHAD, TokenKind.KW_LEKOLL):
            return self.parse_loop(None, None)
        if (
            kind is TokenKind.IDENT
            and self.peek(1).kind is TokenKind.COLON
            and self.peek(2).kind
            in (TokenKind.WHILE, TokenKind.KW_LAHAD, TokenKind.KW_LEFF, TokenKind.KW_LEKOLL)
        ):
            label_token = self.advance()
            self.advance()
            return self.parse_loop(self.key_of(label_token), label_token.span, first)
        return self.parse_assign_or_expr()

    def scan_attributes(self, index: int) -> int | None:
        """Index just past a run of ``@اسم[(…)]`` starting at ``index``."""
        seen = False
        while index < len(self.tokens) and self.tokens[index].kind is TokenKind.AT:
            index += 1
            if index >= len(self.tokens) or self.tokens[index].kind is not TokenKind.IDENT:
                return None
            index += 1
            if index < len(self.tokens) and self.tokens[index].kind is TokenKind.LPAREN:
                depth = 0
                while index < len(self.tokens):
                    kind = self.tokens[index].kind
                    if kind is TokenKind.EOF:
                        return None
                    if kind in _OPEN_BRACKETS:
                        depth += 1
                    elif kind in _CLOSE_BRACKETS:
                        depth -= 1
                        if depth == 0:
                            index += 1
                            break
                    index += 1
            seen = True
        return index if seen else None

    def parse_binding_stmt(self, first: Token, attrs: list[ast.Attribute]) -> ast.Stmt:
        keyword = self.advance()
        is_mut = keyword.kind is TokenKind.KW_HOTT
        binds, destructuring = self.parse_bind_pattern()
        bind_type: ast.TypeExpr | None = None
        if self.accept(TokenKind.COLON) is not None:
            bind_type = self.parse_type()
        value: ast.Expr | None = None
        if self.accept(TokenKind.ASSIGN) is not None:
            value = self.parse_expr()
        if is_mut:
            return ast.Var(
                self.span_from(first), binds, value, bind_type, destructuring, attrs
            )
        if value is None:
            token = self.peek()
            self.bail(
                diag.expected_token("«=» وقيمة", token.span.at_start(), token.describe())
            )
        return ast.Let(self.span_from(first), binds, value, bind_type, destructuring, attrs)

    def parse_bind_pattern(self) -> tuple[list[ast.BindTarget], bool]:
        if self.at(TokenKind.LPAREN):
            self.advance()
            binds = [self.parse_bind()]
            while self.accept(TokenKind.COMMA) is not None:
                if self.at(TokenKind.RPAREN):
                    break
                binds.append(self.parse_bind())
            self.expect(TokenKind.RPAREN, "«)»")
            return binds, True
        return [self.parse_bind()], False

    def parse_bind(self) -> ast.BindTarget:
        first = self.peek()
        is_mut = self.accept(TokenKind.KW_HOTT) is not None
        if self.at(TokenKind.UNDERSCORE):
            token = self.advance()
            return ast.BindTarget(first.span.to(token.span), None, is_mut)
        name_token = self.require_ident("اسم")
        return ast.BindTarget(self.span_from(first), self.key_of(name_token), is_mut)

    def parse_return(self) -> ast.Return:
        first = self.advance()
        value = self.parse_expr() if self.at_expr_start() else None
        return ast.Return(self.span_from(first), value)

    def parse_break(self) -> ast.Break:
        first = self.advance()
        label: str | None = None
        label_span: Span | None = None
        token = self.peek()
        if token.kind is TokenKind.IDENT and token.key in self.labels:
            self.advance()
            label, label_span = token.key, token.span
        value = self.parse_expr() if self.at_expr_start() else None
        return ast.Break(self.span_from(first), label, label_span, value)

    def parse_continue(self) -> ast.Continue:
        first = self.advance()
        label: str | None = None
        label_span: Span | None = None
        token = self.peek()
        if token.kind is TokenKind.IDENT and token.key in self.labels:
            self.advance()
            label, label_span = token.key, token.span
        return ast.Continue(self.span_from(first), label, label_span)

    def parse_defer(self) -> ast.Defer:
        first = self.advance()
        is_errdefer = False
        if self.at(TokenKind.KW_LAW):
            self.advance()
            is_errdefer = True
            token = self.peek()
            if token.kind is TokenKind.IDENT and token.key == CONTEXTUAL_MOSHKELA:
                self.advance()
            else:
                self.error(
                    diag.expected_token("«مشكلة»", token.span.at_start(), token.describe())
                )
        body: ast.Block | ast.Expr
        if self.at(TokenKind.LBRACE):
            body = self.parse_block()
        else:
            body = self.parse_expr()
        return ast.Defer(self.span_from(first), is_errdefer, body)

    def parse_loop(
        self,
        label: str | None,
        label_span: Span | None,
        label_token: Token | None = None,
    ) -> ast.Stmt:
        first = label_token if label_token is not None else self.peek()
        kind = self.peek().kind
        if kind is TokenKind.WHILE:
            self.advance()
            cond = self.parse_cond()
            body = self.parse_labeled_body(label)
            return ast.While(self.span_from(first), cond, body, label, label_span)
        if kind is TokenKind.KW_LAHAD:
            self.advance()
            self.expect(TokenKind.KW_MA, "«ما» بعد «لحد»")
            cond_expr = self.parse_expr(nostruct=True)
            body = self.parse_labeled_body(label)
            return ast.Until(self.span_from(first), cond_expr, body, label, label_span)
        if kind is TokenKind.KW_LEFF:
            self.advance()
            body = self.parse_labeled_body(label)
            loop = ast.Loop(self.span_from(first), body, label, label_span)
            return ast.ExprStmt(loop.span, loop)
        self.require(TokenKind.KW_LEKOLL, "«لكل»")
        binds, by_ref, is_pair = self.parse_for_bind()
        self.require(TokenKind.KW_FI, "«في»")
        iterable = self.parse_expr(nostruct=True)
        body = self.parse_labeled_body(label)
        return ast.ForEach(
            self.span_from(first), binds, iterable, body, by_ref, is_pair, label, label_span
        )

    def parse_labeled_body(self, label: str | None) -> ast.Block:
        if label is not None:
            self.labels.append(label)
        try:
            return self.parse_block()
        finally:
            if label is not None:
                self.labels.pop()

    def parse_for_bind(self) -> tuple[list[ast.BindTarget], bool, bool]:
        if self.at(TokenKind.LPAREN):
            self.advance()
            binds = [self.parse_bind()]
            while self.accept(TokenKind.COMMA) is not None:
                if self.at(TokenKind.RPAREN):
                    break
                binds.append(self.parse_bind())
            self.expect(TokenKind.RPAREN, "«)»")
            return binds, False, True
        by_ref = self.accept(TokenKind.AMP) is not None
        binds = [self.parse_bind()]
        if self.accept(TokenKind.COMMA) is not None:
            binds.append(self.parse_bind())
        return binds, by_ref, False

    def parse_cond(self) -> ast.Cond:
        first = self.peek()
        if first.kind is TokenKind.KW_FIH and self.peek(1).kind is not TokenKind.LPAREN:
            # Part 3 §8: «فيه» followed by «(» is always the constructor, so the
            # binding form here takes exactly one `bind` and never a tuple.
            self.advance()
            bind = self.parse_bind()
            if self.accept(TokenKind.ASSIGN) is not None:
                value = self.parse_expr(nostruct=True)
                return ast.BindCond(self.span_from(first), [bind], value)
            if bind.name is None or bind.is_mut:
                token = self.peek()
                self.bail(
                    diag.expected_token(
                        "«=» وتعبير بعد «فيه»", token.span.at_start(), token.describe()
                    )
                )
            rebound = ast.Ident(bind.span, [bind.name or ""], [bind.span])
            return ast.BindCond(self.span_from(first), [bind], rebound, True)
        expr = self.parse_expr(nostruct=True)
        return ast.ExprCond(expr.span, expr)

    def parse_assign_or_expr(self) -> ast.Stmt:
        first = self.peek()
        if first.kind is TokenKind.UNDERSCORE and self.peek(1).kind in ASSIGN_KINDS:
            self.advance()
            op_token = self.advance()
            value = self.parse_expr()
            return ast.Assign(
                self.span_from(first), None, ast.ASSIGN_FROM_TOKEN[op_token.kind], value
            )
        expr = self.parse_expr()
        if self.peek().kind in ASSIGN_KINDS:
            op_token = self.advance()
            value = self.parse_expr()
            return ast.Assign(
                self.span_from(first), expr, ast.ASSIGN_FROM_TOKEN[op_token.kind], value
            )
        return ast.ExprStmt(expr.span, expr)

    # ------------------------------------------------------------------ #
    # Expressions (Part 3 §4, §6) -- Pratt over ast.SPEC_LEVEL           #
    # ------------------------------------------------------------------ #

    def parse_expr(self, min_bp: int = LOWEST, *, nostruct: bool = False) -> ast.Expr:
        """One expression whose operators all bind tighter than ``min_bp``.

        ``min_bp`` is a binding power from :data:`ain.ast.SPEC_LEVEL`; larger
        binds tighter.  :data:`LOWEST` accepts everything, :data:`NO_ORELSE`
        stops before ``والا``.
        """
        left = self.parse_prefix(min_bp, nostruct)
        return self.parse_infix(left, min_bp, nostruct)

    def parse_prefix(self, min_bp: int, nostruct: bool) -> ast.Expr:
        first = self.peek()
        kind = first.kind

        if kind is TokenKind.KW_MESH:  # level 12, below the comparisons
            self.advance()
            operand = self.parse_expr(ast.NOT_PRECEDENCE - 1, nostruct=nostruct)
            return ast.Unary(self.span_from(first), ast.UnaryOp.NOT, operand)

        if kind in _PREFIX_OPS:  # level 2, right-associative
            self.advance()
            operand = self.parse_expr(ast.UNARY_PRECEDENCE - 1, nostruct=nostruct)
            return ast.Unary(
                self.span_from(first), ast.UNARY_FROM_TOKEN[kind], operand
            )

        if kind in (TokenKind.DOTDOT, TokenKind.DOTDOTEQ):  # ``..ب`` / ``..``
            self.advance()
            inclusive = kind is TokenKind.DOTDOTEQ
            high: ast.Expr | None = None
            if self.at_expr_start():
                high = self.parse_expr(ast.RANGE_PRECEDENCE, nostruct=nostruct)
            elif inclusive:
                token = self.peek()
                self.error(
                    diag.expected_token("نهاية المدى", token.span.at_start(), token.describe())
                )
            return ast.Range(self.span_from(first), None, high, inclusive)

        return self.parse_primary(nostruct)

    def parse_infix(self, left: ast.Expr, min_bp: int, nostruct: bool) -> ast.Expr:
        while True:
            token = self.peek()
            kind = token.kind

            if ast.POSTFIX_PRECEDENCE > min_bp:
                if kind is TokenKind.LPAREN:
                    left = self.parse_call_suffix(left)
                    continue
                if kind is TokenKind.LBRACKET:
                    left = self.parse_index_suffix(left)
                    continue
                if kind is TokenKind.DOT:
                    left = self.parse_field_suffix(left)
                    continue
                if kind is TokenKind.QUESTION:
                    self.advance()
                    left = ast.Propagate(left.span.to(self._end_span()), left)
                    continue

            if kind is TokenKind.KW_ZAYY and ast.CAST_PRECEDENCE > min_bp:
                self.advance()
                cast_type = self.parse_type(walla=False)
                left = ast.Cast(left.span.to(self._end_span()), left, cast_type)
                continue

            if (
                kind in (TokenKind.DOTDOT, TokenKind.DOTDOTEQ)
                and ast.RANGE_PRECEDENCE > min_bp
            ):
                if isinstance(left, ast.Range):
                    self.error(
                        diag.unexpected_token(token.describe(), token.span).with_note(
                            "المديات ما بتتسلسلش"
                        )
                    )
                self.advance()
                inclusive = kind is TokenKind.DOTDOTEQ
                high = None
                if self.at_expr_start():
                    high = self.parse_expr(ast.RANGE_PRECEDENCE, nostruct=nostruct)
                elif inclusive:
                    found = self.peek()
                    self.error(
                        diag.expected_token(
                            "نهاية المدى", found.span.at_start(), found.describe()
                        )
                    )
                left = ast.Range(left.span.to(self._end_span()), left, high, inclusive)
                continue

            if kind is TokenKind.KW_WALLA and ast.ORELSE_PRECEDENCE > min_bp:
                self.advance()
                rhs = self.parse_orelse_rhs(nostruct)
                left = ast.OrElse(left.span.to(self._end_span()), left, rhs)
                continue

            op = ast.BINARY_FROM_TOKEN.get(kind)
            if op is None:
                break
            power = ast.BINARY_PRECEDENCE[op]
            if power <= min_bp:
                break
            if (
                op in ast.NON_ASSOCIATIVE
                and isinstance(left, ast.Binary)
                and left.op in ast.NON_ASSOCIATIVE
            ):
                self.error(
                    diag.unexpected_token(token.describe(), token.span).with_note(
                        "المقارنات ما بتتسلسلش: اكتب «(أ < ب) و (ب < ج)»"
                    )
                )
            self.advance()
            right = self.parse_expr(power, nostruct=nostruct)
            left = ast.Binary(left.span.to(self._end_span()), op, left, right)
        return left

    def parse_orelse_rhs(self, nostruct: bool) -> ast.Expr | ast.CatchBinding:
        """After ``والا``: ``|غ| { … }``, a diverging statement, or an expression."""
        if self.at(TokenKind.PIPE):
            first = self.advance()
            name_token = self.require_ident("اسم المشكلة")
            self.expect(TokenKind.PIPE, "«|»")
            body = self.parse_block()
            return ast.CatchBinding(
                self.span_from(first), self.key_of(name_token), name_token.span, body
            )
        diverging = self.parse_diverge()
        if diverging is not None:
            return ast.Block(diverging.span, [diverging])
        return self.parse_expr(LOWEST, nostruct=nostruct)

    def parse_diverge(self) -> ast.Stmt | None:
        """``رجّع …`` / ``اخرج …`` / ``كمّل …`` where a value is expected."""
        kind = self.peek().kind
        if kind is TokenKind.KW_RAGGA3:
            return self.parse_return()
        if kind is TokenKind.KW_OKHROG:
            return self.parse_break()
        if kind is TokenKind.KW_KAMMEL:
            return self.parse_continue()
        return None

    # -- postfix ----------------------------------------------------------- #

    def parse_call_suffix(self, callee: ast.Expr) -> ast.Call:
        self.require(TokenKind.LPAREN, "«(»")
        args: list[ast.Arg] = []
        while not self.at(TokenKind.RPAREN, TokenKind.EOF):
            args.append(self.parse_arg())
            if self.accept(TokenKind.COMMA) is None:
                break
        self.expect(TokenKind.RPAREN, "«)»")
        return ast.Call(callee.span.to(self._end_span()), callee, args)

    def parse_arg(self) -> ast.Arg:
        first = self.peek()
        name: str | None = None
        name_span: Span | None = None
        if first.kind is TokenKind.IDENT and self.peek(1).kind is TokenKind.COLON:
            self.advance()
            self.advance()
            name, name_span = self.key_of(first), first.span
        value = self.parse_expr()
        return ast.Arg(self.span_from(first), value, name, name_span)

    def parse_index_suffix(self, base: ast.Expr) -> ast.Index:
        first = self.require(TokenKind.LBRACKET, "«[»")
        items: list[ast.Node] = []
        while not self.at(TokenKind.RBRACKET, TokenKind.EOF):
            items.append(self.parse_type_or_expr())
            if self.accept(TokenKind.COMMA) is None:
                break
        self.expect(TokenKind.RBRACKET, "«]»")
        span = base.span.to(self._end_span())
        if not items:
            self.bail(diag.expected_token("فهرس أو نوع", first.span.at_end(), "]"))
        if len(items) == 1:
            index = items[0]
        else:
            index = ast.TupleExpr(items[0].span.to(items[-1].span), list(items))
        return ast.Index(span, base, index)  # type: ignore[arg-type]

    def parse_field_suffix(self, base: ast.Expr) -> ast.Field:
        self.require(TokenKind.DOT, "«.»")
        token = self.peek()
        if token.kind is TokenKind.INT:
            self.advance()
            value = token.value if isinstance(token.value, int) else 0
            return ast.Field(base.span.to(token.span), base, None, None, value)
        name_token = self.require_ident("اسم الحقل")
        return ast.Field(
            base.span.to(name_token.span), base, self.key_of(name_token), name_token.span
        )

    # -- primary ----------------------------------------------------------- #

    def parse_primary(self, nostruct: bool) -> ast.Expr:
        first = self.peek()
        kind = first.kind

        if kind in _LITERALS:
            return self.parse_literal()
        if kind is TokenKind.KW_MAFISH:
            self.advance()
            return ast.NoneLit(first.span)
        if kind in (TokenKind.KW_SAHH, TokenKind.KW_GHALAT):
            self.advance()
            return ast.BoolLit(first.span, kind is TokenKind.KW_SAHH)

        if kind is TokenKind.IDENT:
            node: ast.Expr = self.parse_path_expr()
            if self.at(TokenKind.LBRACKET):
                node = self.parse_index_suffix(node)
            if not nostruct and self.at(TokenKind.LBRACE):
                node = self.parse_struct_lit(node)
            return node

        if kind is TokenKind.KW_DA:
            self.advance()
            if not nostruct and self.at(TokenKind.LBRACE):
                return self.parse_struct_lit(None, first)
            return ast.SelfExpr(first.span)

        if kind is TokenKind.LPAREN:
            return self.parse_paren()

        if kind is TokenKind.LBRACKET:
            return self.parse_array_literal()

        if kind is TokenKind.KW_FIH:
            self.advance()
            self.require(TokenKind.LPAREN, "«(»")
            value = self.parse_expr()
            self.expect(TokenKind.RPAREN, "«)»")
            return ast.Some(self.span_from(first), value)

        if kind is TokenKind.AT:
            return self.parse_intrinsic()

        if kind is TokenKind.LBRACE:
            return self.parse_block()

        if kind is TokenKind.KW_LAW:
            return self.parse_if()

        if kind is TokenKind.KW_SHOUF:
            return self.parse_match()

        if kind is TokenKind.KW_LEFF:
            self.advance()
            body = self.parse_block()
            return ast.Loop(self.span_from(first), body)

        if kind is TokenKind.KW_DALA:
            return self.parse_closure()

        if kind is TokenKind.UNSAFE:
            self.advance()
            body = self.parse_block()
            return ast.UnsafeBlock(self.span_from(first), body)

        if kind in STAGE1_KEYWORDS:
            self.advance()
            self.bail(diag.stage1_feature(first.text, first.span))

        self.unexpected("تعبير")
        raise AssertionError  # pragma: no cover - unexpected always bails

    def parse_literal(self) -> ast.Expr:
        token = self.advance()
        kind = token.kind
        if kind is TokenKind.INT:
            value = token.value if isinstance(token.value, int) else 0
            return ast.IntLit(token.span, value, _digit_script(token.text), _base(token.text))
        if kind is TokenKind.FLOAT:
            number = token.value if isinstance(token.value, float) else 0.0
            return ast.FloatLit(token.span, number, _digit_script(token.text))
        if kind is TokenKind.STRING:
            return ast.StringLit(token.span, token.value if isinstance(token.value, str) else "")
        if kind is TokenKind.ISTRING:
            return self.parse_interpolated(token)
        if kind is TokenKind.CSTRING:
            return ast.CStringLit(token.span, token.value if isinstance(token.value, bytes) else b"")
        if kind is TokenKind.BSTRING:
            return ast.ByteStringLit(
                token.span, token.value if isinstance(token.value, bytes) else b""
            )
        if kind is TokenKind.CHAR:
            return ast.CharLit(token.span, token.value if isinstance(token.value, str) else "\0")
        return ast.ByteLit(token.span, token.value if isinstance(token.value, int) else 0)

    def parse_interpolated(self, token: Token) -> ast.InterpolatedString:
        """Re-lex and parse every hole of an ``ISTRING`` (Part 3 §7.9)."""
        parts: list[str | ast.InterpPart] = []
        pieces = token.value if isinstance(token.value, list) else []
        for piece in pieces:
            if isinstance(piece, str):
                parts.append(piece)
                continue
            assert isinstance(piece, InterpHole)
            fragment = lex_fragment(piece.expr_source, piece.span, self.diags)
            expr = Parser(
                fragment, self.diags, file_id=piece.span.file_id
            ).parse_whole_expression()
            if expr is not None:
                parts.append(ast.InterpPart(piece.span, expr, piece.format_spec))
        return ast.InterpolatedString(token.span, parts)

    def parse_whole_expression(self) -> ast.Expr | None:
        """One expression that must use up the whole (fragment) token list."""
        try:
            expr = self.parse_expr()
        except _ParseBail:
            return None
        if not self.at(TokenKind.EOF):
            token = self.peek()
            self.error(diag.unexpected_token(token.describe(), token.span, "آخر التعبير"))
        return expr

    def parse_path_expr(self) -> ast.Ident:
        first = self.require_ident("اسم")
        path = [self.key_of(first)]
        spans = [first.span]
        while self.peek().kind is TokenKind.DOT and self.peek(1).kind is TokenKind.IDENT:
            self.advance()
            token = self.advance()
            path.append(self.key_of(token))
            spans.append(token.span)
        return ast.Ident(first.span.to(spans[-1]), path, spans)

    def parse_struct_lit(self, path: ast.Expr | None, self_token: Token | None = None) -> ast.StructLit:
        start_span = path.span if path is not None else (self_token.span if self_token else self.peek().span)
        self.require(TokenKind.LBRACE, "«{»")
        fields: list[ast.FieldInit] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            name_token = self.require_ident("اسم الحقل")
            name = self.key_of(name_token)
            if self.accept(TokenKind.COLON) is not None:
                value = self.parse_expr()
                fields.append(
                    ast.FieldInit(
                        name_token.span.to(self._end_span()), name, name_token.span, value
                    )
                )
            else:
                shorthand = ast.Ident(name_token.span, [name], [name_token.span])
                fields.append(
                    ast.FieldInit(name_token.span, name, name_token.span, shorthand, True)
                )
            if self.accept(TokenKind.COMMA) is not None:
                continue
            if self.at_separator():
                continue
            break
        self.skip_separators()
        self.expect(TokenKind.RBRACE, "«}»")
        return ast.StructLit(start_span.to(self._end_span()), path, fields)  # type: ignore[arg-type]

    def parse_paren(self) -> ast.Expr:
        first = self.require(TokenKind.LPAREN, "«(»")
        if self.accept(TokenKind.RPAREN) is not None:
            return ast.TupleExpr(self.span_from(first), [])
        inner = self.parse_expr()
        if self.at(TokenKind.COMMA):
            items = [inner]
            while self.accept(TokenKind.COMMA) is not None:
                if self.at(TokenKind.RPAREN):
                    break
                items.append(self.parse_expr())
            self.expect(TokenKind.RPAREN, "«)»")
            return ast.TupleExpr(self.span_from(first), items)
        self.expect(TokenKind.RPAREN, "«)»")
        return ast.Paren(self.span_from(first), inner)

    def parse_array_literal(self) -> ast.Expr:
        first = self.require(TokenKind.LBRACKET, "«[»")
        if self.accept(TokenKind.RBRACKET) is not None:
            return ast.ArrayLit(self.span_from(first), [])
        head = self.parse_expr()
        if self.accept(TokenKind.SEMI) is not None:
            count = self.parse_expr()
            self.expect(TokenKind.RBRACKET, "«]»")
            return ast.ArrayRepeat(self.span_from(first), head, count)
        items = [head]
        while self.accept(TokenKind.COMMA) is not None:
            self.skip_newlines()
            if self.at(TokenKind.RBRACKET):
                break
            items.append(self.parse_expr())
        self.expect(TokenKind.RBRACKET, "«]»")
        return ast.ArrayLit(self.span_from(first), items)

    def parse_intrinsic(self) -> ast.Expr:
        first = self.require(TokenKind.AT, "«@»")
        name_token = self.require_ident("اسم العملية")
        name = self.key_of(name_token)
        if self.at(TokenKind.LPAREN):
            self.advance()
            args: list[ast.Arg] = []
            while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                start = self.peek()
                value = self.parse_type_or_expr()
                args.append(ast.Arg(start.span.to(self._end_span()), value))  # type: ignore[arg-type]
                if self.accept(TokenKind.COMMA) is None:
                    break
            self.expect(TokenKind.RPAREN, "«)»")
            return ast.Intrinsic(self.span_from(first), name, name_token.span, args)
        if self.at(TokenKind.LBRACE):
            attribute = ast.Attribute(self.span_from(first), name, name_token.span)
            return self.parse_block([attribute])
        return ast.Intrinsic(self.span_from(first), name, name_token.span, [])

    def parse_if(self) -> ast.If:
        first = self.require(TokenKind.KW_LAW, "«لو»")
        branches: list[ast.IfBranch] = []
        else_body: ast.Block | None = None
        while True:
            cond = self.parse_cond()
            body = self.parse_block()
            branches.append(ast.IfBranch(cond.span.to(body.span), cond, body))
            if not self.at(TokenKind.KW_WALLA):
                break
            self.advance()
            if self.accept(TokenKind.KW_LAW) is not None:
                continue
            else_body = self.parse_block()
            break
        return ast.If(self.span_from(first), branches, else_body)

    def parse_match(self) -> ast.Match:
        first = self.require(TokenKind.KW_SHOUF, "«شوف»")
        scrutinee = self.parse_expr(nostruct=True)
        self.require(TokenKind.LBRACE, "«{»")
        arms: list[ast.Arm] = []
        while True:
            self.skip_separators()
            if self.at(TokenKind.RBRACE, TokenKind.EOF):
                break
            before = self.pos
            try:
                arms.append(self.parse_arm())
            except _ParseBail:
                self.recover()
            if self.pos == before:
                self.advance()
        self.expect(TokenKind.RBRACE, "«}»")
        return ast.Match(self.span_from(first), scrutinee, arms)

    def parse_arm(self) -> ast.Arm:
        first = self.peek()
        patterns = [self.parse_pattern()]
        while self.accept(TokenKind.PIPE) is not None:
            patterns.append(self.parse_pattern())
        guard: ast.Expr | None = None
        if self.accept(TokenKind.KW_LAW) is not None:
            guard = self.parse_expr()
        self.require(TokenKind.KW_YEB2A, "«يبقى»")
        diverging = self.parse_diverge()
        if diverging is not None:
            body: ast.Expr = ast.Block(diverging.span, [diverging])
        else:
            body = self.parse_expr()
        return ast.Arm(self.span_from(first), patterns, body, guard)

    def parse_closure(self) -> ast.Closure:
        first = self.require(TokenKind.KW_DALA, "«دالة»")
        self.require(TokenKind.LPAREN, "«(»")
        params: list[ast.Param] = []
        while not self.at(TokenKind.RPAREN, TokenKind.EOF):
            start = self.peek()
            name_token = self.require_ident("اسم المعامل")
            param_type: ast.TypeExpr | None = None
            if self.accept(TokenKind.COLON) is not None:
                param_type = self.parse_type()
            params.append(
                ast.Param(
                    start.span.to(self._end_span()),
                    False,
                    self.key_of(name_token),
                    name_token.span,
                    param_type,
                )
            )
            if self.accept(TokenKind.COMMA) is None:
                break
        self.expect(TokenKind.RPAREN, "«)»")
        ret_type: ast.TypeExpr | None = None
        if self.accept(TokenKind.COLON) is not None:
            ret_type = self.parse_type()
        captures: list[str] = []
        capture_spans: list[Span] = []
        if self.at(TokenKind.KW_YAKHOD):
            token = self.advance()
            self.error(diag.stage1_feature(token.text, token.span))
            self.expect(TokenKind.LPAREN, "«(»")
            while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                name_token = self.require_ident("اسم")
                captures.append(self.key_of(name_token))
                capture_spans.append(name_token.span)
                if self.accept(TokenKind.COMMA) is None:
                    break
            self.expect(TokenKind.RPAREN, "«)»")
        body: ast.Block | ast.Expr | None = None
        if self.at(TokenKind.LBRACE):
            body = self.parse_block()
        elif self.accept(TokenKind.ASSIGN) is not None:
            body = self.parse_expr()
        else:
            token = self.peek()
            self.error(
                diag.expected_token("جسم الدالة", token.span.at_start(), token.describe())
            )
        return ast.Closure(
            self.span_from(first), params, ret_type, body, captures, capture_spans
        )

    # ------------------------------------------------------------------ #
    # Patterns (Part 3 §5)                                               #
    # ------------------------------------------------------------------ #

    def parse_pattern(self) -> ast.Pattern:
        first = self.peek()
        kind = first.kind

        if kind is TokenKind.UNDERSCORE:
            self.advance()
            return ast.WildcardPat(first.span)
        if kind is TokenKind.KW_MAFISH:
            self.advance()
            return ast.NonePat(first.span)
        if kind in (TokenKind.KW_SAHH, TokenKind.KW_GHALAT):
            self.advance()
            return ast.LiteralPat(
                first.span, ast.BoolLit(first.span, kind is TokenKind.KW_SAHH)
            )
        if kind is TokenKind.KW_FIH:
            self.advance()
            self.require(TokenKind.LPAREN, "«(»")
            inner = self.parse_pattern()
            self.expect(TokenKind.RPAREN, "«)»")
            return ast.SomePat(self.span_from(first), inner)
        if kind is TokenKind.KW_HOTT:
            self.advance()
            name_token = self.require_ident("اسم")
            return ast.BindingPat(self.span_from(first), self.key_of(name_token), True)
        if kind is TokenKind.LPAREN:
            self.advance()
            items = [self.parse_pattern()]
            while self.accept(TokenKind.COMMA) is not None:
                if self.at(TokenKind.RPAREN):
                    break
                items.append(self.parse_pattern())
            self.expect(TokenKind.RPAREN, "«)»")
            span = self.span_from(first)
            self.error(diag.not_in_subset("الأزواج (tuples)", span))
            return ast.TuplePat(span, items)
        if kind is TokenKind.MINUS or kind in _PATTERN_LITERALS:
            return self.parse_literal_pattern(first)
        if kind is TokenKind.FLOAT:
            self.advance()
            self.bail(diag.not_in_subset("الأرقام العشرية في الأنماط", first.span))
        if kind is TokenKind.IDENT:
            path, _span = self.parse_dotted_path()
            if self.at(TokenKind.LPAREN):
                self.advance()
                fields: list[ast.PatField] = []
                while not self.at(TokenKind.RPAREN, TokenKind.EOF):
                    fields.append(self.parse_pattern_field())
                    if self.accept(TokenKind.COMMA) is None:
                        break
                self.expect(TokenKind.RPAREN, "«)»")
                return ast.VariantPat(self.span_from(first), path, fields, True)
            if len(path) == 1:
                return ast.BindingPat(self.span_from(first), path[0])
            return ast.VariantPat(self.span_from(first), path)
        self.unexpected("نمط")
        raise AssertionError  # pragma: no cover - unexpected always bails

    def parse_literal_pattern(self, first: Token) -> ast.Pattern:
        low_negated = self.accept(TokenKind.MINUS) is not None
        low = self.parse_pattern_literal()
        if self.at(TokenKind.DOTDOT, TokenKind.DOTDOTEQ):
            inclusive = self.advance().kind is TokenKind.DOTDOTEQ
            high_negated = self.accept(TokenKind.MINUS) is not None
            high = self.parse_pattern_literal()
            return ast.RangePat(
                self.span_from(first), low, high, inclusive, low_negated, high_negated
            )
        return ast.LiteralPat(self.span_from(first), low, low_negated)

    def parse_pattern_literal(self) -> ast.Expr:
        token = self.peek()
        if token.kind not in _PATTERN_LITERALS:
            if token.kind is TokenKind.ISTRING:
                self.advance()
                self.bail(diag.istring_not_allowed(token.span))
            self.unexpected("رقم أو حرف أو نص")
        return self.parse_literal()

    def parse_pattern_field(self) -> ast.PatField:
        first = self.peek()
        name: str | None = None
        name_span: Span | None = None
        if first.kind is TokenKind.IDENT and self.peek(1).kind is TokenKind.COLON:
            self.advance()
            self.advance()
            name, name_span = self.key_of(first), first.span
        pattern = self.parse_pattern()
        return ast.PatField(self.span_from(first), pattern, name, name_span)


# --------------------------------------------------------------------------- #
# Literal helpers                                                              #
# --------------------------------------------------------------------------- #


def _digit_script(text: str) -> "DigitScript":
    """Which digit script a numeric literal was written in (Part 1 §5.3)."""
    for char in text:
        script = digit_script(char)
        if script is not None:
            return script
    return DigitScript.WESTERN


def _base(text: str) -> int:
    """10, 16, 2 or 8 -- the ``0x``/``0b``/``0o`` prefixes are ASCII only."""
    if len(text) > 1 and text[0] == "0":
        return {"x": 16, "b": 2, "o": 8}.get(text[1].lower(), 10)
    return 10
