"""The عين-٠ abstract syntax tree.

One dataclass per production of Part 3.  The parser builds these and nothing
else; the checker annotates them in place and the code generator reads them.

Conventions
-----------
**Every node's first field is ``span``** (:class:`ain.source.Span`), so the
constructor always reads ``Node(span, …)``.  A node's span covers all of its
source text, including any attributes and leading keyword.

**Names are normalized keys.**  Every ``name: str`` in this tree is
:func:`ain.tokens.normalize_identifier` applied to what the programmer typed;
the original spelling is recoverable with ``source_map.text_of(node.name_span)``
and is what diagnostics and the formatter print.

**Checker annotations.**  :class:`Expr` and :class:`Pattern` carry ``ty`` and
``resolved``; :class:`TypeExpr` carries ``resolved``.  They are keyword-only,
default ``None``, excluded from equality and from :func:`walk`, and are filled
by the checker.  ``resolved`` holds whatever the checker needs for that node --
see the per-node documentation.

**Generic bodies are copied, not shared.**  A generic function is checked once
per instantiation over a ``copy.deepcopy`` of its body, so in-place annotation
is safe.  See ARCHITECTURE.md §5.

Two nodes are deliberately *provisional* and are rewritten by the checker:

* :class:`Index` -- ``اسم[…]`` is always parsed as an index; if ``اسم`` resolves
  to a generic type or function the checker reinterprets it as a
  :class:`GenericInstance` (Part 3 §7.3).
* :class:`BindingPat` -- a bare single-segment identifier pattern becomes a
  payload-less :class:`VariantPat` when the scrutinee type has a variant with
  that name (Part 3 §5).
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterator, Union, TYPE_CHECKING

from .source import Span
from .tokens import DigitScript, TokenKind

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .types import Type

__all__ = [
    # infrastructure
    "Node",
    "Decl",
    "Stmt",
    "Expr",
    "TypeExpr",
    "Pattern",
    "walk",
    "children",
    "dump",
    # enums and tables
    "UnaryOp",
    "BinaryOp",
    "AssignOp",
    "Visibility",
    "Receiver",
    "UNARY_FROM_TOKEN",
    "BINARY_FROM_TOKEN",
    "ASSIGN_FROM_TOKEN",
    "SPEC_LEVEL",
    "BINARY_PRECEDENCE",
    "NON_ASSOCIATIVE",
    "POSTFIX_PRECEDENCE",
    "UNARY_PRECEDENCE",
    "CAST_PRECEDENCE",
    "RANGE_PRECEDENCE",
    "NOT_PRECEDENCE",
    "ORELSE_PRECEDENCE",
    # module level
    "Module",
    "Import",
    "ImportItem",
    "Attribute",
    "GenericParam",
    "Param",
    "FieldDecl",
    "VariantField",
    "Variant",
    "FnDecl",
    "TypeDecl",
    "UnionDecl",
    "AliasDecl",
    "ImplDecl",
    "ConstDecl",
    "GlobalDecl",
    "ExternBlock",
    # types
    "NamedType",
    "PointerType",
    "RefType",
    "SliceType",
    "ArrayType",
    "OptionalType",
    "ResultType",
    "FnPtrType",
    "SelfType",
    "UnitType",
    # statements
    "BindTarget",
    "Let",
    "Var",
    "Assign",
    "Return",
    "Break",
    "Continue",
    "Defer",
    "Cond",
    "ExprCond",
    "BindCond",
    "While",
    "Until",
    "ForEach",
    "ExprStmt",
    # expressions
    "IntLit",
    "FloatLit",
    "StringLit",
    "InterpPart",
    "InterpolatedString",
    "CStringLit",
    "ByteStringLit",
    "CharLit",
    "ByteLit",
    "BoolLit",
    "NoneLit",
    "Ident",
    "SelfExpr",
    "FieldInit",
    "StructLit",
    "ArrayLit",
    "ArrayRepeat",
    "TupleExpr",
    "Paren",
    "Unary",
    "Binary",
    "Cast",
    "Arg",
    "Call",
    "Index",
    "SliceExpr",
    "Field",
    "Propagate",
    "CatchBinding",
    "OrElse",
    "Some",
    "Intrinsic",
    "Block",
    "IfBranch",
    "If",
    "Arm",
    "Match",
    "Loop",
    "LoopExpr",
    "Closure",
    "UnsafeBlock",
    "Range",
    "GenericInstance",
    # patterns
    "WildcardPat",
    "NonePat",
    "LiteralPat",
    "RangePat",
    "BindingPat",
    "SomePat",
    "PatField",
    "VariantPat",
    "TuplePat",
]


def _annot() -> Any:
    """A keyword-only, non-comparing, non-child annotation field."""
    return field(default=None, kw_only=True, compare=False, repr=False)


#: Field names that :func:`walk` and :func:`dump` never descend into.
_NON_CHILD_FIELDS = frozenset({"span", "ty", "resolved", "lowered"})


# --------------------------------------------------------------------------- #
# Bases                                                                        #
# --------------------------------------------------------------------------- #


@dataclass
class Node:
    """Base of every AST node.  ``span`` is always the first constructor field."""

    span: Span


@dataclass
class Decl(Node):
    """Marker base for the top-level declarations of Part 3 §1."""


@dataclass
class Stmt(Node):
    """Marker base for the statements of Part 3 §3."""


@dataclass
class TypeExpr(Node):
    """Base of the type syntax of Part 3 §2.

    ``resolved`` -- the :class:`ain.types.Type` the checker resolved this to.
    """

    resolved: "Type | None" = _annot()


@dataclass
class Expr(Node):
    """Base of the expressions of Part 3 §4.

    ``ty``        the :class:`ain.types.Type` the checker inferred.
    ``resolved``  the checker's resolution of a name-bearing node; see each
                  node's documentation (a local slot, an ``FnInstance``, a
                  ``FieldInfo``, a ``VariantInfo``, …).
    """

    ty: "Type | None" = _annot()
    resolved: Any = _annot()


@dataclass
class Pattern(Node):
    """Base of the patterns of Part 3 §5.

    ``ty``        the type the pattern matches against.
    ``resolved``  a ``VariantInfo`` for :class:`VariantPat`, a local slot for
                  :class:`BindingPat`.
    """

    ty: "Type | None" = _annot()
    resolved: Any = _annot()


# --------------------------------------------------------------------------- #
# Operators                                                                    #
# --------------------------------------------------------------------------- #


class UnaryOp(Enum):
    """Prefix operators.

    ``NEG``/``BIT_NOT``/``ADDR``/``DEREF`` are Part 3 §6 level 2; ``NOT`` is
    level 12 (:data:`NOT_PRECEDENCE`) and is produced by ``not_expr``, not by
    ``unary_expr``.  They share one node because the checker and the code
    generator treat them alike.
    """

    NEG = "-"
    NOT = "مش"
    BIT_NOT = "~"
    #: ``&س``.  Whether the result is ``&ت`` or ``&ثابت ت`` is decided by the
    #: checker from the mutability of the operand (Part 4 §1.2).
    ADDR = "&"
    DEREF = "*"


class BinaryOp(Enum):
    """Infix operators.  ``..``/``..=`` are :class:`Range`, not a BinaryOp."""

    ADD = "+"
    SUB = "-"
    MUL = "*"
    DIV = "/"
    REM = "%"
    ADD_WRAP = "+%"
    SUB_WRAP = "-%"
    MUL_WRAP = "*%"
    ADD_SAT = "+|"
    SUB_SAT = "-|"
    MUL_SAT = "*|"
    SHL = "<<"
    SHR = ">>"
    BIT_AND = "&"
    BIT_OR = "|"
    BIT_XOR = "^"
    EQ = "=="
    NE = "≠"
    LT = "<"
    GT = ">"
    LE = "≤"
    GE = "≥"
    AND = "و"
    OR = "أو"


class AssignOp(Enum):
    """Assignment operators (statements only, Part 3 §6)."""

    ASSIGN = "="
    ADD = "+="
    SUB = "-="
    MUL = "*="
    DIV = "/="
    REM = "%="
    BIT_AND = "&="
    BIT_OR = "|="
    BIT_XOR = "^="
    SHL = "<<="
    SHR = ">>="

    @property
    def binary(self) -> BinaryOp | None:
        """The arithmetic operation of a compound assignment (``None`` for ``=``)."""
        return _COMPOUND_TO_BINARY.get(self)


_COMPOUND_TO_BINARY: dict[AssignOp, BinaryOp] = {
    AssignOp.ADD: BinaryOp.ADD,
    AssignOp.SUB: BinaryOp.SUB,
    AssignOp.MUL: BinaryOp.MUL,
    AssignOp.DIV: BinaryOp.DIV,
    AssignOp.REM: BinaryOp.REM,
    AssignOp.BIT_AND: BinaryOp.BIT_AND,
    AssignOp.BIT_OR: BinaryOp.BIT_OR,
    AssignOp.BIT_XOR: BinaryOp.BIT_XOR,
    AssignOp.SHL: BinaryOp.SHL,
    AssignOp.SHR: BinaryOp.SHR,
}


class Visibility(Enum):
    """Item visibility (Part 2 §9.1, ``عام``).

    Everything is private to its module unless marked (Part 4 §18).
    ``عام(قراءة)`` on a field or a global means readable everywhere, writable
    only in the declaring module.
    """

    PRIVATE = ""
    PUBLIC = "عام"
    READ_ONLY = "عام(قراءة)"

    @property
    def is_public(self) -> bool:
        """Visible outside the declaring module."""
        return self is not Visibility.PRIVATE

    @property
    def is_writable_outside(self) -> bool:
        return self is Visibility.PUBLIC


class Receiver(Enum):
    """How a method takes its receiver (Part 3 §1 ``receiver``, Part 4 §1.3)."""

    NONE = "none"
    #: ``ده`` -- an immutable copy.
    VALUE = "ده"
    #: ``&ده`` -- a mutable reference; the call site takes the address for you.
    REF = "&ده"
    #: ``حط ده`` -- a mutable copy (a consuming move in year two).
    MUT_VALUE = "حط ده"


UNARY_FROM_TOKEN: dict[TokenKind, UnaryOp] = {
    TokenKind.MINUS: UnaryOp.NEG,
    TokenKind.KW_MESH: UnaryOp.NOT,
    TokenKind.TILDE: UnaryOp.BIT_NOT,
    TokenKind.AMP: UnaryOp.ADDR,
    TokenKind.STAR: UnaryOp.DEREF,
}

BINARY_FROM_TOKEN: dict[TokenKind, BinaryOp] = {
    TokenKind.PLUS: BinaryOp.ADD,
    TokenKind.MINUS: BinaryOp.SUB,
    TokenKind.STAR: BinaryOp.MUL,
    TokenKind.SLASH: BinaryOp.DIV,
    TokenKind.PERCENT: BinaryOp.REM,
    TokenKind.PLUS_WRAP: BinaryOp.ADD_WRAP,
    TokenKind.MINUS_WRAP: BinaryOp.SUB_WRAP,
    TokenKind.STAR_WRAP: BinaryOp.MUL_WRAP,
    TokenKind.PLUS_SAT: BinaryOp.ADD_SAT,
    TokenKind.MINUS_SAT: BinaryOp.SUB_SAT,
    TokenKind.STAR_SAT: BinaryOp.MUL_SAT,
    TokenKind.SHL: BinaryOp.SHL,
    TokenKind.SHR: BinaryOp.SHR,
    TokenKind.AMP: BinaryOp.BIT_AND,
    TokenKind.PIPE: BinaryOp.BIT_OR,
    TokenKind.CARET: BinaryOp.BIT_XOR,
    TokenKind.EQ: BinaryOp.EQ,
    TokenKind.NE: BinaryOp.NE,
    TokenKind.LT: BinaryOp.LT,
    TokenKind.GT: BinaryOp.GT,
    TokenKind.LE: BinaryOp.LE,
    TokenKind.GE: BinaryOp.GE,
    TokenKind.KW_WA: BinaryOp.AND,
    TokenKind.KW_AW: BinaryOp.OR,
}

ASSIGN_FROM_TOKEN: dict[TokenKind, AssignOp] = {
    TokenKind.ASSIGN: AssignOp.ASSIGN,
    TokenKind.PLUS_EQ: AssignOp.ADD,
    TokenKind.MINUS_EQ: AssignOp.SUB,
    TokenKind.STAR_EQ: AssignOp.MUL,
    TokenKind.SLASH_EQ: AssignOp.DIV,
    TokenKind.PERCENT_EQ: AssignOp.REM,
    TokenKind.AMP_EQ: AssignOp.BIT_AND,
    TokenKind.PIPE_EQ: AssignOp.BIT_OR,
    TokenKind.CARET_EQ: AssignOp.BIT_XOR,
    TokenKind.SHL_EQ: AssignOp.SHL,
    TokenKind.SHR_EQ: AssignOp.SHR,
}

#: Binding power for the Pratt loop; **larger binds tighter**.
#:
#: :data:`SPEC_LEVEL` is the authority: it maps each numbered level of the
#: Part 3 §6 table to the binding power used here, and every constant below is
#: read out of it, so the two can never drift.  Levels are numbered *loosest
#: last* in the specification and bind *tighter* the smaller they are.
SPEC_LEVEL: dict[int, int] = {
    1: 130,   # ف(…) س[…] س.حقل س.٠ س؟          postfix
    2: 120,   # - ~ & * (prefix)                 right-associative
    3: 110,   # زي                               cast
    4: 100,   # * / % *% *|
    5: 90,    # + - +% -% +| -|
    6: 80,    # << >>
    7: 70,    # &                                tighter than == (fixes C)
    8: 60,    # ^
    9: 50,    # |
    10: 40,   # .. ..=                           non-associative
    11: 30,   # == ≠ < > ≤ ≥                     non-associative, no chaining
    12: 25,   # مش (prefix)                      below the comparisons
    13: 20,   # و                                short-circuit
    14: 10,   # أو                               short-circuit
    15: 0,    # والا                             right-associative, lowest
}

BINARY_PRECEDENCE: dict[BinaryOp, int] = {
    BinaryOp.MUL: SPEC_LEVEL[4],
    BinaryOp.DIV: SPEC_LEVEL[4],
    BinaryOp.REM: SPEC_LEVEL[4],
    BinaryOp.MUL_WRAP: SPEC_LEVEL[4],
    BinaryOp.MUL_SAT: SPEC_LEVEL[4],
    BinaryOp.ADD: SPEC_LEVEL[5],
    BinaryOp.SUB: SPEC_LEVEL[5],
    BinaryOp.ADD_WRAP: SPEC_LEVEL[5],
    BinaryOp.SUB_WRAP: SPEC_LEVEL[5],
    BinaryOp.ADD_SAT: SPEC_LEVEL[5],
    BinaryOp.SUB_SAT: SPEC_LEVEL[5],
    BinaryOp.SHL: SPEC_LEVEL[6],
    BinaryOp.SHR: SPEC_LEVEL[6],
    BinaryOp.BIT_AND: SPEC_LEVEL[7],
    BinaryOp.BIT_XOR: SPEC_LEVEL[8],
    BinaryOp.BIT_OR: SPEC_LEVEL[9],
    # ranges are level 10, see RANGE_PRECEDENCE
    BinaryOp.EQ: SPEC_LEVEL[11],
    BinaryOp.NE: SPEC_LEVEL[11],
    BinaryOp.LT: SPEC_LEVEL[11],
    BinaryOp.GT: SPEC_LEVEL[11],
    BinaryOp.LE: SPEC_LEVEL[11],
    BinaryOp.GE: SPEC_LEVEL[11],
    # مش is level 12, see NOT_PRECEDENCE
    BinaryOp.AND: SPEC_LEVEL[13],
    BinaryOp.OR: SPEC_LEVEL[14],
}

#: Ranges and comparisons do not chain: ``أ < ب < ج`` is a compile error
#: (Part 3 §6).
NON_ASSOCIATIVE: frozenset[BinaryOp] = frozenset(
    {BinaryOp.EQ, BinaryOp.NE, BinaryOp.LT, BinaryOp.GT, BinaryOp.LE, BinaryOp.GE}
)

#: Postfix: ``ف(…)`` ``س[…]`` ``س.حقل`` ``س؟`` (Part 3 §6 level 1).
POSTFIX_PRECEDENCE = SPEC_LEVEL[1]

#: Prefix ``-`` ``~`` ``&`` ``*`` (Part 3 §6 level 2, right-associative).
#: ``مش`` is **not** here -- see :data:`NOT_PRECEDENCE`.
UNARY_PRECEDENCE = SPEC_LEVEL[2]

#: ``زي`` (Part 3 §6 level 3): binds tighter than arithmetic, so
#: ``س زي ص٦٤ * ٢`` casts ``س`` and then multiplies.
CAST_PRECEDENCE = SPEC_LEVEL[3]

#: ``..`` and ``..=`` (Part 3 §6 level 10, non-associative).
RANGE_PRECEDENCE = SPEC_LEVEL[10]

#: ``مش`` -- a **prefix** operator parsed at Part 3 §6 **level 12** by
#: ``not_expr``, not in ``unary_expr`` (Part 3 §4, §7.12).  It binds just
#: *below* the comparisons, so ``مش س == ص`` is ``مش (س == ص)``, the way an
#: Egyptian says it; ``(مش س) == ص`` needs the parentheses.  Looser than ``==``
#: (level 11), tighter than ``و`` (level 13), and its operand must be ``منطقي``.
NOT_PRECEDENCE = SPEC_LEVEL[12]

#: ``والا`` (Part 3 §6 level 15, right-associative, the lowest), so
#: ``ف() والا |غ| { }`` covers the whole call.
ORELSE_PRECEDENCE = SPEC_LEVEL[15]


# --------------------------------------------------------------------------- #
# Module level                                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class Attribute(Node):
    """``@اسم`` or ``@اسم(وسيط، …)`` before a declaration or field (Part 2 §9.5).

    ``name``  normalized, without the ``@``.
    ``args``  restricted by the grammar to :class:`Ident` and literal nodes.
    """

    name: str
    name_span: Span
    args: list[Expr] = field(default_factory=list)

    def arg_name(self, index: int = 0) -> str | None:
        """The identifier of positional argument ``index`` (``None`` if it is a literal)."""
        if index < len(self.args) and isinstance(self.args[index], Ident):
            return self.args[index].name
        return None

    def arg_int(self, index: int = 0) -> int | None:
        if index < len(self.args) and isinstance(self.args[index], IntLit):
            return self.args[index].value
        return None

    def arg_str(self, index: int = 0) -> str | None:
        if index < len(self.args) and isinstance(self.args[index], StringLit):
            return self.args[index].value
        return None


def find_attr(attrs: list[Attribute], name: str) -> Attribute | None:
    """The last attribute called ``name`` (normalized), or ``None``."""
    found = None
    for attr in attrs:
        if attr.name == name:
            found = attr
    return found


def has_attr(attrs: list[Attribute], name: str) -> bool:
    return find_attr(attrs, name) is not None


__all__ += ["find_attr", "has_attr"]


@dataclass
class ImportItem(Node):
    """One name inside ``هات من مسار { … }``."""

    name: str


@dataclass
class Import(Node):
    """``هات مسار``, ``هات مسار باسم اسم``, ``هات من مسار { أ، ب }`` (Part 3 §1).

    ``path``   the dotted module path, already split and normalized.
    ``alias``  the ``باسم`` name, or ``None``.
    ``items``  the selective list, or ``None`` for a whole-module import.
    """

    path: list[str]
    path_span: Span
    alias: str | None = None
    alias_span: Span | None = None
    items: list[ImportItem] | None = None

    @property
    def is_selective(self) -> bool:
        return self.items is not None

    @property
    def bound_name(self) -> str:
        """The name the module is reachable under: the alias, else its last segment."""
        return self.alias or (self.path[-1] if self.path else "")

    @property
    def dotted(self) -> str:
        return ".".join(self.path)


@dataclass
class Module(Node):
    """One file = one module (Part 4 §18).

    ``path``  the dotted module path (``"نظام.ملفات"``); ``""`` for a standalone
              file compiled by name.
    """

    path: str
    imports: list[Import] = field(default_factory=list)
    decls: list[Decl] = field(default_factory=list)

    @property
    def file_id(self) -> int:
        return self.span.file_id


@dataclass
class GenericParam(Node):
    """``ت`` or ``ت: مقارن`` in ``[ … ]`` (Part 3 §1).

    ``bounds`` is always empty in عين-٠ (Part 6 §2.4: bounds do not exist; a
    generic body is re-checked per instantiation).  A non-empty list is a
    "stage 1" diagnostic, not a parse error, so the parser records it.
    """

    name: str
    name_span: Span
    bounds: list[TypeExpr] = field(default_factory=list)


@dataclass
class Param(Node):
    """One function parameter (Part 3 §1 ``param``).

    ``is_mut``   ``حط ن: ت`` -- a mutable copy (Part 4 §1.3).
    ``default``  a default argument; parsed everywhere, rejected by the checker
                 in عين-٠ (Part 6 §3) and forbidden by the grammar inside ``بره``.
    """

    is_mut: bool
    name: str
    name_span: Span
    type: TypeExpr | None
    default: Expr | None = None


@dataclass
class FieldDecl(Node):
    """A struct field, or a ``حط`` item inside a ``بره`` block."""

    name: str
    name_span: Span
    type: TypeExpr
    default: Expr | None = None
    vis: Visibility = Visibility.PRIVATE
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class VariantField(Node):
    """One payload field of a tagged-union variant; ``name`` is ``None`` when the
    payload is positional (Part 4 §6: all named or all positional)."""

    name: str | None
    name_span: Span | None
    type: TypeExpr


@dataclass
class Variant(Node):
    """``يا دايرة(نق: ع٦٤)`` / ``يا أحمر = ١`` (Part 3 §1 ``variant``).

    ``fields``     ``[]`` for a payload-less variant.
    ``tag_value``  the explicit ``= تعبير`` tag, or ``None`` (then the tag is the
                   previous tag plus one, starting at 0).
    """

    name: str
    name_span: Span
    fields: list[VariantField] = field(default_factory=list)
    tag_value: Expr | None = None

    @property
    def is_positional(self) -> bool:
        return bool(self.fields) and self.fields[0].name is None


@dataclass
class FnDecl(Decl):
    """``دالة`` -- a free function, a method inside ``طبّق``, or a ``بره`` item.

    ``body``        a :class:`Block`, an :class:`Expr` (the ``= تعبير`` form), or
                    ``None`` for a ``بره`` declaration and a ``صفة`` requirement.
    ``receiver``    :class:`Receiver.NONE` unless the first parameter was
                    ``ده`` / ``&ده`` / ``حط ده``; the receiver is **not** in
                    ``params``.
    ``is_variadic`` the trailing ``...`` of a C-varargs ``بره`` declaration.
    ``extern_dll``  set by the parser on items inside a ``بره "dll"`` block.
    """

    name: str
    name_span: Span
    generics: list[GenericParam] = field(default_factory=list)
    receiver: Receiver = Receiver.NONE
    receiver_span: Span | None = None
    params: list[Param] = field(default_factory=list)
    ret_type: TypeExpr | None = None
    body: Union["Block", Expr, None] = None
    vis: Visibility = Visibility.PRIVATE
    is_unsafe: bool = False
    is_variadic: bool = False
    extern_dll: str | None = None
    attrs: list[Attribute] = field(default_factory=list)

    @property
    def is_method(self) -> bool:
        return self.receiver is not Receiver.NONE

    @property
    def is_extern(self) -> bool:
        return self.body is None and self.extern_dll is not None

    @property
    def is_generic(self) -> bool:
        return bool(self.generics)


@dataclass
class TypeDecl(Decl):
    """``نوع اسم { حقل: ت، … }`` -- a struct (Part 4 §5)."""

    name: str
    name_span: Span
    generics: list[GenericParam] = field(default_factory=list)
    fields: list[FieldDecl] = field(default_factory=list)
    vis: Visibility = Visibility.PRIVATE
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class UnionDecl(Decl):
    """``نوع اسم { يا … }`` -- a tagged union (Part 4 §6).

    The untagged ``اتحاد`` of Part 3 §1 is stage 1 and has no node: the parser
    rejects the keyword with «ده من المرحلة ١».
    """

    name: str
    name_span: Span
    generics: list[GenericParam] = field(default_factory=list)
    variants: list[Variant] = field(default_factory=list)
    vis: Visibility = Visibility.PRIVATE
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class AliasDecl(Decl):
    """``نوع بايت = ط٨``."""

    name: str
    name_span: Span
    target: TypeExpr
    generics: list[GenericParam] = field(default_factory=list)
    vis: Visibility = Visibility.PRIVATE
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class ImplDecl(Decl):
    """``طبّق [generics] على نوع { … }`` (inherent) or ``طبّق صفة على نوع`` (stage 1).

    ``trait`` is ``None`` for the inherent form, which is the only form عين-٠
    implements (Part 6 §2.3).
    """

    target: TypeExpr
    generics: list[GenericParam] = field(default_factory=list)
    trait: TypeExpr | None = None
    members: list[Decl] = field(default_factory=list)
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class ConstDecl(Decl, Stmt):
    """``ثابت اسم [: نوع] = تعبير``.

    A ``ثابت`` is both a declaration and a statement (Part 3 §3), so this class
    inherits from both markers.
    """

    name: str
    name_span: Span
    value: Expr
    type: TypeExpr | None = None
    vis: Visibility = Visibility.PRIVATE
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class GlobalDecl(Decl):
    """A top-level ``خلي`` / ``حط``, or a ``حط`` item inside ``بره``.

    ``value`` must be a constant expression (Part 4 §14) and is ``None`` only
    for an imported ``بره`` global.
    """

    is_mut: bool
    name: str
    name_span: Span
    type: TypeExpr | None = None
    value: Expr | None = None
    vis: Visibility = Visibility.PRIVATE
    extern_dll: str | None = None
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class ExternBlock(Decl):
    """``بره "kernel32" { … }`` (Part 4 §17).

    ``dll``    the library name; ``None`` when the block has no string (the
               driver then supplies the default import library).
    ``items``  :class:`FnDecl` (with ``body=None``) and :class:`GlobalDecl`.
    """

    dll: str | None
    items: list[Decl] = field(default_factory=list)
    attrs: list[Attribute] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Type expressions (Part 3 §2)                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class NamedType(TypeExpr):
    """``نص``, ``نقطة``, ``قايمة[نص]``, ``هندسة.أشكال.نقطة``."""

    path: list[str]
    targs: list[TypeExpr] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.path[-1] if self.path else ""

    @property
    def dotted(self) -> str:
        return ".".join(self.path)


@dataclass
class PointerType(TypeExpr):
    """``*ت`` / ``*ثابت ت`` -- a raw pointer, non-null, unsafe to dereference."""

    is_const: bool
    inner: TypeExpr


@dataclass
class RefType(TypeExpr):
    """``&ت`` / ``&ثابت ت`` -- a reference, non-null, safe to dereference."""

    is_const: bool
    inner: TypeExpr


@dataclass
class SliceType(TypeExpr):
    """``[]ت`` / ``[]ثابت ت`` -- ``{ptr, len}``, bounds-checked."""

    is_const: bool
    inner: TypeExpr


@dataclass
class ArrayType(TypeExpr):
    """``[ن]ت`` -- ``length`` is a constant expression (Part 4 §14)."""

    length: Expr
    inner: TypeExpr


@dataclass
class OptionalType(TypeExpr):
    """``ت؟``.  ``*ت؟`` parses as ``OptionalType(PointerType(…))`` (Part 3 §2)."""

    inner: TypeExpr


@dataclass
class ResultType(TypeExpr):
    """``ت والا غ`` -- sugar for the prelude ``نتيجة[ت، غ]`` (Part 4 §4)."""

    ok: TypeExpr
    err: TypeExpr


@dataclass
class FnPtrType(TypeExpr):
    """``دالة(أ، ب): ج`` -- a C-compatible function pointer, one word."""

    params: list[TypeExpr] = field(default_factory=list)
    ret: TypeExpr | None = None


@dataclass
class SelfType(TypeExpr):
    """``ده`` in type position -- the implementing type inside ``طبّق``."""


@dataclass
class UnitType(TypeExpr):
    """``()`` and the elided return type; the type ``فاضي`` written as parentheses.

    ``فاضي`` written by name is a :class:`NamedType`; both resolve to
    :data:`ain.types.UNIT`.
    """


# --------------------------------------------------------------------------- #
# Statements (Part 3 §3)                                                       #
# --------------------------------------------------------------------------- #


@dataclass
class BindTarget(Node):
    """One ``bind`` of Part 3 §3: ``[حط] IDENT`` or ``_``.

    ``name`` is ``None`` for ``_`` (a discard).  ``resolved`` holds the local
    slot the checker allocated.
    """

    name: str | None
    is_mut: bool = False
    resolved: Any = _annot()

    @property
    def is_discard(self) -> bool:
        return self.name is None


@dataclass
class Let(Stmt):
    """``خلي bind_pat [: نوع] = تعبير`` -- an immutable binding (Part 4 §1.3)."""

    binds: list[BindTarget]
    value: Expr
    type: TypeExpr | None = None
    #: ``خلي (س، ص) = زوج`` -- tuple destructuring, stage 1 (Part 6 §3).
    is_destructuring: bool = False
    #: Attributes are allowed on a ``خلي``/``حط`` statement (Part 2 §9.5):
    #: ``@محاذاة(٦٤)`` on a local, ``@بدون_فحص`` on the statement.
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class Var(Stmt):
    """``حط bind_pat [: نوع] [= تعبير]`` -- a mutable binding.

    ``value`` may be ``None``; a definite-assignment check then rejects any read
    before a write on every path (Part 4 §1.3).
    """

    binds: list[BindTarget]
    value: Expr | None = None
    type: TypeExpr | None = None
    is_destructuring: bool = False
    attrs: list[Attribute] = field(default_factory=list)


@dataclass
class Assign(Stmt):
    """``مكان op= قيمة``.  ``target`` is ``None`` for the discard form ``_ = ف()``.

    Assignment is a statement, never an expression (Part 3 §6).

    ``resolved`` is the one annotation a statement carries: a compound
    assignment (`+=`, `<<=`, …) performs the arithmetic of Part 4 §2 and so may
    need a :class:`ain.program.TrapSite` exactly like the :class:`Binary` it
    stands for.  The checker puts that site here (``None`` means "emit no
    check", the same convention as :attr:`Expr.resolved`); like every other
    annotation it is keyword-only, non-comparing and skipped by
    :func:`walk`/:func:`dump`.
    """

    target: Expr | None
    op: AssignOp
    value: Expr
    resolved: Any = _annot()


@dataclass
class Return(Stmt):
    """``رجّع [تعبير]``."""

    value: Expr | None = None


@dataclass
class Break(Stmt):
    """``اخرج [اسم_الحلقة] [قيمة]``.  Only ``لف`` may break with a value."""

    label: str | None = None
    label_span: Span | None = None
    value: Expr | None = None


@dataclass
class Continue(Stmt):
    """``كمّل [اسم_الحلقة]``."""

    label: str | None = None
    label_span: Span | None = None


@dataclass
class Defer(Stmt):
    """``بعدين …`` and ``بعدين لو مشكلة …`` (Part 4 §13.1).

    ``body`` is a :class:`Block` or a single expression.  The code generator
    copies it inline before every exit of the enclosing block, LIFO; an
    ``is_errdefer`` body is copied only on the ``مشكلة`` exits.  A deferred
    statement may not ``رجّع``.
    """

    is_errdefer: bool
    body: Union["Block", Expr]


@dataclass
class Cond(Node):
    """Base of ``cond`` (Part 3 §3): a plain condition or an unwrapping binding."""


@dataclass
class ExprCond(Cond):
    """A plain ``منطقي`` condition."""

    expr: Expr


@dataclass
class BindCond(Cond):
    """``فيه [bind_pat =] تعبير`` -- unwraps an optional or a result.

    ``لو فيه س`` (no ``=``) is sugar for ``لو فيه س = س``; the parser expands it
    and sets ``implicit_rebind`` so diagnostics can say which form was written.
    """

    binds: list[BindTarget]
    value: Expr
    implicit_rebind: bool = False
    is_destructuring: bool = False


@dataclass
class While(Stmt):
    """``طول ما شرط { … }`` and ``طول ما فيه ع = تعبير { … }``."""

    cond: Cond
    body: "Block"
    label: str | None = None
    label_span: Span | None = None


@dataclass
class Until(Stmt):
    """``لحد ما شرط { … }`` -- loops while the condition is false.

    Lowered by the front end to ``طول ما مش شرط`` (Part 6 §2.6).
    """

    cond: Expr
    body: "Block"
    label: str | None = None
    label_span: Span | None = None


@dataclass
class ForEach(Stmt):
    """``لكل …  في تعبير { … }`` (Part 3 §3 ``for_bind``, Part 4 §10).

    Four bind forms, all held in ``binds``:

    ===========================  ==========  =========  ===================
    source                       ``binds``   ``by_ref`` ``is_pair``
    ===========================  ==========  =========  ===================
    ``لكل ع في س``               [ع]         False      False
    ``لكل ع، ي في س``            [ع, ي]      False      False
    ``لكل &ع في س``              [ع]         True       False
    ``لكل (م، ق) في قاموس``      [م, ق]      False      True
    ===========================  ==========  =========  ===================

    In the plain form ``binds[0]`` is the value and ``binds[1]`` (if present) is
    the index; in the ``is_pair`` form every bind destructures one element.
    """

    binds: list[BindTarget]
    iterable: Expr
    body: "Block"
    by_ref: bool = False
    is_pair: bool = False
    label: str | None = None
    label_span: Span | None = None

    @property
    def value_bind(self) -> BindTarget | None:
        return self.binds[0] if self.binds and not self.is_pair else None

    @property
    def index_bind(self) -> BindTarget | None:
        return self.binds[1] if len(self.binds) > 1 and not self.is_pair else None


@dataclass
class ExprStmt(Stmt):
    """An expression used as a statement.

    The value of a :class:`Block` is the value of its last statement when that
    statement is an ``ExprStmt`` (Part 3 §3).
    """

    expr: Expr


# --------------------------------------------------------------------------- #
# Expressions (Part 3 §4)                                                      #
# --------------------------------------------------------------------------- #


@dataclass
class IntLit(Expr):
    """An integer literal.  Untyped until the checker gives it a type (Part 4 §2).

    ``digits``  which digit script it was written in, for the formatter.
    ``base``    10, 16, 2 or 8 -- the ``0x``/``0b``/``0o`` prefixes are ASCII only.
    """

    value: int
    digits: DigitScript = DigitScript.WESTERN
    base: int = 10


@dataclass
class FloatLit(Expr):
    """A float literal; adopts ``ع٣٢``/``ع٦٤`` from context, defaults to ``ع٦٤``."""

    value: float
    digits: DigitScript = DigitScript.WESTERN


@dataclass
class StringLit(Expr):
    """``"…"`` with no interpolation.  Type ``نص``; the bytes live in ``.rdata``."""

    value: str


@dataclass
class InterpPart(Node):
    """One ``{تعبير[:مواصفة]}`` hole of an interpolated string, already parsed.

    ``format_spec`` is the raw specification text; in عين-٠ only ``None`` and
    ``"x"`` are accepted (Part 6 §2.1).
    """

    expr: Expr
    format_spec: str | None = None


@dataclass
class InterpolatedString(Expr):
    """``"أهلا يا {اسم}"`` (Part 2 §4.1).

    ``parts`` interleaves literal ``str`` pieces with :class:`InterpPart` holes,
    in source order.  ``lowered`` is filled by the checker with the
    ``list[ain.program.FormatOp]`` the code generator emits (Part 4 §12:
    interpolation never allocates and there is no runtime formatter).
    """

    parts: list[Union[str, InterpPart]]
    lowered: Any = _annot()


@dataclass
class CStringLit(Expr):
    """``سي"…"`` -- NUL-terminated bytes, type ``*ثابت بايت`` (Part 2 §4)."""

    value: bytes


@dataclass
class ByteStringLit(Expr):
    """``ب"\\x89PNG"`` -- a byte string, type ``[]ثابت بايت`` (Part 2 §4).

    In عين-٠ (Part 6 §2.1).  The bytes need not be valid UTF-8, there is no
    trailing NUL and no interpolation; the value is ``{ptr, len}`` over a
    ``.rdata`` blob with static lifetime, exactly like a :class:`StringLit`
    but with the slice type instead of ``نص``.
    """

    value: bytes


@dataclass
class CharLit(Expr):
    """``'ح'`` -- one Unicode scalar, type ``حرف`` (4 bytes)."""

    value: str


@dataclass
class ByteLit(Expr):
    """``ب'a'`` -- one byte, type ``بايت`` = ``ط٨``."""

    value: int


@dataclass
class BoolLit(Expr):
    """``صح`` / ``غلط``."""

    value: bool


@dataclass
class NoneLit(Expr):
    """``مفيش`` -- the none value of an optional, and the null of ``*ت؟``."""


@dataclass
class Ident(Expr):
    """A path in expression position: ``س``, ``أشكال.نقطة``, ``شكل.دايرة``.

    The parser consumes ``IDENT { "." IDENT }`` greedily into one node
    (Part 3 §4 ``primary`` takes a ``path``).  The checker splits it: the longest
    prefix that names a module, type or value wins and any remaining segments
    become :class:`Field` accesses or a variant/method name.  ``resolved`` then
    holds the resolution of the whole node.
    """

    path: list[str]
    part_spans: list[Span] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.path[-1] if self.path else ""

    @property
    def dotted(self) -> str:
        return ".".join(self.path)

    @property
    def is_qualified(self) -> bool:
        return len(self.path) > 1


@dataclass
class SelfExpr(Expr):
    """``ده`` -- the receiver inside a method."""


@dataclass
class FieldInit(Node):
    """``حقل: قيمة`` or the shorthand ``حقل`` inside a struct literal."""

    name: str
    name_span: Span
    value: Expr
    #: ``نقطة { س، ص }`` -- ``value`` is then a synthesized ``Ident`` for ``س``.
    is_shorthand: bool = False


@dataclass
class StructLit(Expr):
    """``نقطة { س: ١، ص: ٢ }``, ``ده { … }``, and the one-field ``اتحاد`` literal.

    ``path`` is ``None`` for the ``ده { … }`` form.  The struct-literal
    alternative is disabled at the top level of a condition or ``شوف`` scrutinee
    (the ``nostruct`` flag, Part 3 §7.5).
    """

    path: Ident | None
    fields: list[FieldInit] = field(default_factory=list)


@dataclass
class ArrayLit(Expr):
    """``[١، ٢، ٣]``."""

    items: list[Expr] = field(default_factory=list)


@dataclass
class ArrayRepeat(Expr):
    """``[قيمة؛ عدد]`` -- ``count`` is a constant expression."""

    value: Expr
    count: Expr


@dataclass
class TupleExpr(Expr):
    """``(أ، ب)``, and ``()`` (the unit value) when ``items`` is empty.

    Tuples are stage 1 (Part 6 §2.5); the empty form is always legal.
    """

    items: list[Expr] = field(default_factory=list)


@dataclass
class Paren(Expr):
    """``(تعبير)`` -- kept so the formatter can preserve deliberate grouping.

    It also re-enables struct literals inside a ``nostruct`` context.
    """

    inner: Expr


@dataclass
class Unary(Expr):
    """``-س``, ``مش س``, ``~س``, ``&س``, ``*س``."""

    op: UnaryOp
    operand: Expr


@dataclass
class Binary(Expr):
    """Any infix operator except ``..``/``..=`` and ``والا``."""

    op: BinaryOp
    left: Expr
    right: Expr


@dataclass
class Cast(Expr):
    """``تعبير زي نوع``.  Binds tighter than arithmetic (Part 3 §6 level 3)."""

    value: Expr
    type: TypeExpr


@dataclass
class Arg(Node):
    """One call argument, optionally named (``ف(اسم: ٣)``).

    Named arguments are stage 1 (Part 6 §3) but always parse, because
    ``IDENT ":"`` inside an argument list can never be anything else
    (Part 3 §8).
    """

    value: Expr
    name: str | None = None
    name_span: Span | None = None


@dataclass
class Call(Expr):
    """``ف(…)``.

    A method call is a ``Call`` whose ``callee`` is a :class:`Field` or a
    qualified :class:`Ident`; the checker rewrites ``س.م(أ)`` to
    ``النوع.م(&س أو س، أ)`` and records the resolution in ``resolved``
    (Part 3 §7.10).  There is no separate MethodCall node.
    """

    callee: Expr
    args: list[Arg] = field(default_factory=list)


@dataclass
class Index(Expr):
    """``س[ي]``.

    Always produced for ``base [ … ]``.  When ``base`` resolves to a generic type
    or function the checker rewrites this into a :class:`GenericInstance`
    (Part 3 §7.3); the bracket contents are parsed by the type-or-expression
    routine, so ``index`` may be an expression that denotes a type.
    """

    base: Expr
    index: Expr


@dataclass
class SliceExpr(Expr):
    """``س[أ..ب]``, ``س[..ب]``, ``س[أ..]``, ``س[..]`` -- both bounds optional."""

    base: Expr
    low: Expr | None = None
    high: Expr | None = None


@dataclass
class Field(Expr):
    """``س.حقل`` or ``س.٠`` (a tuple element).  Exactly one of ``name``/``index``.

    ``.`` auto-dereferences pointers and references (Part 3 §6 level 1).
    """

    base: Expr
    name: str | None = None
    name_span: Span | None = None
    index: int | None = None


@dataclass
class Propagate(Expr):
    """Postfix ``؟`` -- early-returns ``مفيش`` or ``مشكلة(…)`` (Part 4 §4).

    In عين-٠ the two error types must be identical; the ``جاي_من`` conversion is
    stage 1.
    """

    value: Expr


@dataclass
class CatchBinding(Node):
    """The ``|غ| { … }`` right-hand side of ``والا`` (Part 3 §4).

    The bars appear nowhere else in expression syntax.
    """

    name: str
    name_span: Span
    body: "Block"


@dataclass
class OrElse(Expr):
    """``س والا ق`` -- or-else on an optional or a result (Part 3 §6 level 15).

    ``rhs`` is either an :class:`Expr` (a value or a :class:`Block`) or a
    :class:`CatchBinding`.  ``والا رجّع …`` / ``والا اخرج …`` / ``والا كمّل`` are
    sugar for ``والا { رجّع … }`` (Part 3 §4), so the parser wraps the diverging
    statement in a synthesized :class:`Block` and there is no separate node.
    Right-associative.
    """

    lhs: Expr
    rhs: Union[Expr, CatchBinding]


@dataclass
class Some(Expr):
    """``فيه(س)`` -- constructs an optional (Part 2 §9.2)."""

    value: Expr


@dataclass
class Intrinsic(Expr):
    """``@اسم(…)`` in expression position (Part 2 §9.5).

    عين-٠ implements ``@حجم @محاذاة @إزاحة @فسّر @ضيّق @مش_مهيأ @فخ @هاش``
    ``@جمع_بفيض @طرح_بفيض @ضرب_بفيض @اقرا_متقلب @اكتب_متقلب`` and the seven bit
    intrinsics ``@عدّ_أصفار_البداية @عدّ_أصفار_النهاية @عدّ_الواحدات @لف_شمال``
    ``@لف_يمين @اقلب_بايتات @ضرب_عالي`` (Part 6 §2.9).  Arguments that denote
    types arrive as expressions the checker reinterprets, exactly as for
    :class:`Index`.
    """

    name: str
    name_span: Span
    args: list[Arg] = field(default_factory=list)


@dataclass
class Block(Expr):
    """``{ … }`` -- a sequence of statements that is itself an expression.

    Its value is the value of the last statement when that statement is an
    :class:`ExprStmt`, otherwise ``فاضي`` (Part 3 §3).
    """

    stmts: list[Stmt] = field(default_factory=list)
    #: ``@بدون_فحص { … }`` -- an attributed block (Part 2 §9.5).
    attrs: list[Attribute] = field(default_factory=list)

    @property
    def tail(self) -> Expr | None:
        """The trailing expression that gives the block its value, if any."""
        if self.stmts and isinstance(self.stmts[-1], ExprStmt):
            return self.stmts[-1].expr
        return None

    @property
    def defers(self) -> list[Defer]:
        """The ``بعدين`` statements of this block, in registration order."""
        return [s for s in self.stmts if isinstance(s, Defer)]


@dataclass
class IfBranch(Node):
    """One ``لو``/``والا لو`` arm of an if-chain."""

    cond: Cond
    body: Block


@dataclass
class If(Expr):
    """``لو … { } والا لو … { } والا { }`` -- statement and expression (Part 4 §5).

    Inside an if-chain ``والا`` is always ``else``: the if-parser consumes it
    greedily (Part 3 §4).
    """

    branches: list[IfBranch]
    else_body: Block | None = None


@dataclass
class Arm(Node):
    """One ``شوف`` arm: ``نمط | نمط [لو حارس] يبقى تعبير``.

    ``patterns`` holds the ``|`` alternatives -- there is no OrPat node
    (Part 3 §5).  A guard does not count toward exhaustiveness (Part 4 §6).
    """

    patterns: list[Pattern]
    body: Expr
    guard: Expr | None = None


@dataclass
class Match(Expr):
    """``شوف قيمة { … }`` -- an expression; must be exhaustive (Part 4 §6, §11).

    The scrutinee is parsed with the ``nostruct`` flag.
    """

    scrutinee: Expr
    arms: list[Arm] = field(default_factory=list)


@dataclass
class Loop(Expr):
    """``لف { … }`` -- the only loop that produces a value (``اخرج قيمة``).

    It is an :class:`Expr` because ``primary`` accepts it (Part 3 §4); a labeled
    ``اسم: لف { … }`` is this node wrapped in an :class:`ExprStmt`.
    """

    body: Block
    label: str | None = None
    label_span: Span | None = None


#: The task-facing alias; ``لف`` has exactly one node.
LoopExpr = Loop


@dataclass
class Closure(Expr):
    """``دالة(س) = س * ٢`` / ``دالة(س: ص٣٢): ص٣٢ { … }`` (Part 4 §9).

    In عين-٠ only the capture-free form exists, and its type is a plain
    function pointer (Part 6 §2.5).  ``captures`` records a ``ياخد(…)`` list,
    which is stage 1 and rejected by the checker.
    """

    params: list[Param] = field(default_factory=list)
    ret_type: TypeExpr | None = None
    body: Union[Block, Expr, None] = None
    captures: list[str] = field(default_factory=list)
    capture_spans: list[Span] = field(default_factory=list)


@dataclass
class UnsafeBlock(Expr):
    """``على مسؤوليتي { … }`` -- an expression (Part 4 §15).

    Front-end permission only; it generates no code (Part 6 §5).
    """

    body: Block


@dataclass
class Range(Expr):
    """``أ..ب`` / ``أ..=ب``.  Either bound may be absent inside ``[ ]``."""

    low: Expr | None
    high: Expr | None
    inclusive: bool = False


@dataclass
class GenericInstance(Expr):
    """``قايمة[نص]``, ``أكبر[ص٦٤]`` -- produced **by the checker**, not the parser.

    The parser always emits :class:`Index`; name resolution rewrites it here
    when the base names a generic type or function (Part 3 §7.3).  A local
    variable that shadows a generic name keeps the node an :class:`Index`.
    """

    base: Expr
    targs: list[TypeExpr] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Patterns (Part 3 §5)                                                         #
# --------------------------------------------------------------------------- #


@dataclass
class WildcardPat(Pattern):
    """``_`` -- the only default arm."""


@dataclass
class NonePat(Pattern):
    """``مفيش``."""


@dataclass
class LiteralPat(Pattern):
    """An integer, char, string or bool literal, possibly with a leading ``-``."""

    value: Expr
    negated: bool = False


@dataclass
class RangePat(Pattern):
    """``أ..ب`` / ``أ..=ب`` over integers or chars."""

    low: Expr
    high: Expr
    inclusive: bool = False
    low_negated: bool = False
    high_negated: bool = False


@dataclass
class BindingPat(Pattern):
    """A fresh binding, ``اسم`` or ``حط اسم``.

    A single-segment, unqualified, non-``حط`` binding is *provisional*: the
    checker turns it into a payload-less :class:`VariantPat` when the scrutinee
    type has a variant of that name (Part 3 §5).  ``resolved`` then holds the
    ``VariantInfo``; otherwise it holds the local slot.
    """

    name: str
    is_mut: bool = False


@dataclass
class SomePat(Pattern):
    """``فيه(نمط)``."""

    inner: Pattern


@dataclass
class PatField(Node):
    """One sub-pattern of a variant pattern, optionally named
    (``مستطيل(عرض: ع، ارتفاع: _)``)."""

    pattern: Pattern
    name: str | None = None
    name_span: Span | None = None


@dataclass
class VariantPat(Pattern):
    """``دايرة(نق)``, ``شكل.نقطة``, ``تمام(س)``, ``مشكلة(غ)``.

    ``fields`` is empty and ``has_parens`` false for a payload-less variant.  In
    عين-٠ the sub-patterns are one level deep: ``_``, a binding or a literal
    (Part 6 §2.7).  In patterns the type qualifier is optional because the
    scrutinee type is known (Part 4 §6).
    """

    path: list[str]
    fields: list[PatField] = field(default_factory=list)
    has_parens: bool = False

    @property
    def name(self) -> str:
        return self.path[-1] if self.path else ""


@dataclass
class TuplePat(Pattern):
    """``(أ، ب)`` -- stage 1, but it parses so the diagnostic is precise."""

    items: list[Pattern] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Traversal and printing                                                       #
# --------------------------------------------------------------------------- #


def children(node: Node) -> list[Node]:
    """Direct child nodes of ``node``, in field-declaration (source) order.

    Checker annotations (``ty``, ``resolved``, ``lowered``) and ``span`` are
    never followed.
    """
    out: list[Node] = []
    for f in dataclasses.fields(node):
        if f.name in _NON_CHILD_FIELDS:
            continue
        value = getattr(node, f.name, None)
        if isinstance(value, Node):
            out.append(value)
        elif isinstance(value, (list, tuple)):
            out.extend(item for item in value if isinstance(item, Node))
    return out


def walk(node: Node) -> Iterator[Node]:
    """Yield ``node`` and every descendant, pre-order, in source order.

    ::

        for n in walk(module):
            if isinstance(n, Call): ...
    """
    yield node
    for child in children(node):
        yield from walk(child)


def _scalar(value: Any) -> str:
    if isinstance(value, Enum):
        return value.value if isinstance(value.value, str) else value.name
    if isinstance(value, bool):
        return "صح" if value else "غلط"
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return repr(value)
    return str(value)


_MISSING = object()


def _default_of(f: "dataclasses.Field[Any]") -> Any:
    """The declared default of a dataclass field, or :data:`_MISSING`."""
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
        return f.default_factory()  # type: ignore[misc]
    return _MISSING


def dump(node: Node, indent: int = 0) -> str:
    """An S-expression rendering of a subtree, for ``--dump-ast`` and golden tests.

    ::

        (Module path=أهلا
          (FnDecl name=ابدأ
            (Block
              (ExprStmt
                (Call
                  (Ident path=اطبع)
                  (Arg
                    (StringLit value=أهلا يا دنيا)))))))

    The output is deterministic and quiet: fields appear in declaration order,
    scalar fields print inline as ``name=value``, and a field is omitted when it
    still holds its declared default, when it is a :class:`Span` (or a
    ``*_span``/``*_spans`` field), or when it is a checker annotation.  Golden
    files therefore change only when the tree's shape or a meaningful value
    changes.
    """
    pad = "  " * indent
    if not isinstance(node, Node):  # a plain str piece inside InterpolatedString
        return f"{pad}{_scalar(node)}"

    head = type(node).__name__
    inline: list[str] = []
    child_blocks: list[str] = []

    for f in dataclasses.fields(node):
        if f.name in _NON_CHILD_FIELDS or f.name.endswith(("_span", "_spans")):
            continue
        value = getattr(node, f.name, None)
        if value is None or isinstance(value, Span):
            continue
        default = _default_of(f)
        if default is not _MISSING and value == default:
            continue
        if isinstance(value, Node):
            child_blocks.append(dump(value, indent + 1))
        elif isinstance(value, (list, tuple)):
            if not value:
                continue
            if all(isinstance(item, str) for item in value):
                inline.append(f"{f.name}={'.'.join(value)}")
            else:
                for item in value:
                    child_blocks.append(dump(item, indent + 1))
        else:
            inline.append(f"{f.name}={_scalar(value)}")

    line = pad + "(" + head
    if inline:
        line += " " + " ".join(inline)
    if not child_blocks:
        return line + ")"
    return line + "\n" + "\n".join(child_blocks) + ")"
