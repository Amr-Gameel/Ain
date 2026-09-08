"""The semantic type model of عين-٠: representation, layout, mangling, unification.

The checker turns :mod:`ain.ast` type syntax into the classes here; the code
generator asks them for sizes, alignments and field offsets and never looks at
the AST types again.

Identity
--------
Every type has a canonical string :meth:`Type.key`, and **two types are equal
exactly when their keys are equal**.  That makes types hashable and comparable
without deep structural walks, makes nominal types nominal (a struct's key is
``module.name[targs]``, so two instantiations of one generic struct compare
equal only for equal arguments), and lets aggregates be *mutable* -- a
:class:`StructType` exists before its fields are laid out, which is what makes
recursive types through pointers (``يا عقدة(بعده: *عقدة؟)``) work.

Layout
------
:func:`layout` implements Part 4 §16 exactly:

* C layout by default -- declaration order, natural alignment, tail padding,
  never reordered;
* ``@مضغوط`` -> alignment 1, no padding; ``@محاذاة(ن)`` raises the alignment;
  ``@تخطيط(شفاف)`` gives a one-field struct the ABI of its field;
* a tagged union is the tag at offset 0 (the smallest integer that fits, or
  ``@تمثيل(…)``, or ``ط٣٢`` under a written-out ``@تخطيط(سي)``) followed by the
  largest payload at the largest payload alignment;
* ``ت؟`` is the all-zero niche for pointers, references, slices, ``نص`` and
  function pointers, and ``{ط٨ tag, ت}`` otherwise; ``ت والا غ`` is
  ``{ط٨ tag, union{ت, غ}}``;
* ``نص`` and every slice are 16 bytes, ``منطقي`` 1, ``حرف`` 4, ``مقاس``/``فرق``
  8 on arm64.

Variant payload field offsets are **absolute** -- measured from the start of the
union value, tag included -- so the code generator never adds anything.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, Sequence

from .tokens import normalize_identifier

__all__ = [
    "Type",
    "IntType",
    "FloatType",
    "BoolType",
    "CharType",
    "UnitType",
    "NeverType",
    "ErrorType",
    "StrType",
    "PointerType",
    "RefType",
    "SliceType",
    "ArrayType",
    "OptionalType",
    "ResultType",
    "StructType",
    "UnionType",
    "FnType",
    "FnPtrType",
    "TypeVar",
    "UntypedIntType",
    "UntypedFloatType",
    "FieldInfo",
    "VariantInfo",
    "LayoutAttrs",
    "Layout",
    # singletons and tables
    "S8", "S16", "S32", "S64",
    "U8", "U16", "U32", "U64",
    "USIZE", "ISIZE",
    "F32", "F64",
    "BOOL", "CHAR", "UNIT", "NEVER", "ERROR", "STR",
    "UNTYPED_INT", "UNTYPED_FLOAT",
    "INT_TYPES",
    "BUILTIN_TYPES",
    "STAGE1_TYPE_NAMES",
    "PRELUDE_NAMES",
    "POINTER_SIZE",
    "POINTER_ALIGN",
    "TAG_TYPE",
    # queries
    "layout",
    "size_of",
    "align_of",
    "align_up",
    "is_integer",
    "is_signed",
    "is_float",
    "is_numeric",
    "is_pointer_like",
    "is_aggregate",
    "is_zero_sized",
    "is_untyped",
    "is_error",
    "default_type",
    "is_ffi_safe",
    "passes_indirect",
    "hfa_members",
    # layout computation
    "compute_struct_layout",
    "compute_union_layout",
    "optional_layout",
    "optional_is_niche",
    "optional_payload_offset",
    "result_layout",
    "result_payload_offset",
    "smallest_uint_for",
    "smallest_int_for",
    # generics
    "type_key",
    "mangle",
    "ascii_symbol",
    "unify",
    "substitute",
    "contains_typevar",
    "typevars_of",
]

#: arm64 and x64 are both LP64 for our purposes (Part 4 §1.1).
POINTER_SIZE = 8
POINTER_ALIGN = 8


def align_up(value: int, alignment: int) -> int:
    """Round ``value`` up to a multiple of ``alignment`` (which must be >= 1)."""
    if alignment <= 1:
        return value
    return (value + alignment - 1) // alignment * alignment


#: ``(size, align)`` in bytes.
Layout = tuple[int, int]


# --------------------------------------------------------------------------- #
# Base                                                                         #
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class Type:
    """Base of every semantic type.  Equality and hashing go through :meth:`key`."""

    def key(self) -> str:  # pragma: no cover - abstract
        raise NotImplementedError(f"{type(self).__name__}.key()")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Type) and self.key() == other.key()

    def __hash__(self) -> int:
        return hash(self.key())

    def __str__(self) -> str:
        return self.key()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} {self.key()}>"


# --------------------------------------------------------------------------- #
# Primitives                                                                   #
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class IntType(Type):
    """A fixed-width integer.

    ``مقاس`` and ``فرق`` are pointer-sized and are **distinct types** from
    ``ط٦٤``/``ص٦٤`` (Part 4 §1.1); they differ only in ``name``, which is what
    :meth:`key` returns, so the distinction survives every comparison.
    """

    name: str
    bits: int
    signed: bool

    def key(self) -> str:
        return self.name

    @property
    def size(self) -> int:
        return self.bits // 8

    @property
    def min_value(self) -> int:
        return -(1 << (self.bits - 1)) if self.signed else 0

    @property
    def max_value(self) -> int:
        return (1 << (self.bits - 1)) - 1 if self.signed else (1 << self.bits) - 1

    def fits(self, value: int) -> bool:
        return self.min_value <= value <= self.max_value


@dataclass(eq=False)
class FloatType(Type):
    """``ع٣٢`` / ``ع٦٤`` -- IEEE 754; there is no implicit int<->float."""

    bits: int

    def key(self) -> str:
        return "ع٣٢" if self.bits == 32 else "ع٦٤"


@dataclass(eq=False)
class BoolType(Type):
    """``منطقي`` -- one byte, only ``صح`` (1) and ``غلط`` (0)."""

    def key(self) -> str:
        return "منطقي"


@dataclass(eq=False)
class CharType(Type):
    """``حرف`` -- a Unicode scalar value, 32 bits, surrogates excluded."""

    def key(self) -> str:
        return "حرف"


@dataclass(eq=False)
class UnitType(Type):
    """``فاضي`` -- the unit type, size 0; its only value is ``()``."""

    def key(self) -> str:
        return "فاضي"


@dataclass(eq=False)
class NeverType(Type):
    """The diverging type of ``وقّف(…)``, ``رجّع``, ``اخرج`` and ``@مش_بترجع`` calls.

    It has no values, coerces to every type, and is size 0.  It is not
    spellable in source.
    """

    def key(self) -> str:
        return "أبدا"


@dataclass(eq=False)
class ErrorType(Type):
    """The **poison** type: "a diagnostic was already recorded here".

    ARCHITECTURE §1 says a stage records problems and keeps going, and Part 4
    §22 wants one message per mistake.  A sub-expression that failed returns
    this instead of ``فاضي``, and every consumer that would otherwise re-blame
    it (``coerce``, indexing, field access, a call, interpolation) stays quiet.
    It is size 0, not spellable in source, and never reaches the code
    generator -- a program that produces one has errors.
    """

    def key(self) -> str:
        return "?"


@dataclass(eq=False)
class StrType(Type):
    """``نص`` -- an immutable UTF-8 view, ``{*ثابت بايت، مقاس}``, 16 bytes."""

    def key(self) -> str:
        return "نص"


@dataclass(eq=False)
class UntypedIntType(Type):
    """The type of an integer literal before context gives it one (Part 4 §2).

    It adopts the type demanded by context, defaults to ``ص٦٤``, and must fit.
    It never reaches the code generator.
    """

    def key(self) -> str:
        return "#عدد"


@dataclass(eq=False)
class UntypedFloatType(Type):
    """The type of a float literal before context; defaults to ``ع٦٤``."""

    def key(self) -> str:
        return "#عشري"


# --------------------------------------------------------------------------- #
# Pointer-like and composite                                                   #
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class PointerType(Type):
    """``*ت`` / ``*ثابت ت`` -- non-null, dereferenced only in ``على مسؤوليتي``."""

    is_const: bool
    elem: Type

    def key(self) -> str:
        return f"*{'ثابت ' if self.is_const else ''}{self.elem.key()}"


@dataclass(eq=False)
class RefType(Type):
    """``&ت`` / ``&ثابت ت`` -- non-null, safe to dereference, auto-deref on ``.``."""

    is_const: bool
    elem: Type

    def key(self) -> str:
        return f"&{'ثابت ' if self.is_const else ''}{self.elem.key()}"


@dataclass(eq=False)
class SliceType(Type):
    """``[]ت`` / ``[]ثابت ت`` -- ``{*ت، مقاس}``, 16 bytes, bounds-checked."""

    is_const: bool
    elem: Type

    def key(self) -> str:
        return f"[]{'ثابت ' if self.is_const else ''}{self.elem.key()}"


@dataclass(eq=False)
class ArrayType(Type):
    """``[ن]ت`` -- a value type, copied on assignment, ``length`` already folded."""

    length: int
    elem: Type

    def key(self) -> str:
        return f"[{self.length}]{self.elem.key()}"


@dataclass(eq=False)
class OptionalType(Type):
    """``ت؟`` -- the all-zero niche for pointer-like ``ت``, else ``{ط٨ tag، ت}``."""

    inner: Type

    def key(self) -> str:
        return f"{self.inner.key()}؟"


@dataclass(eq=False)
class ResultType(Type):
    """``ت والا غ`` -- the prelude ``نتيجة[ت، غ]``; tag 0 = ``تمام``, 1 = ``مشكلة``."""

    ok: Type
    err: Type

    def key(self) -> str:
        return f"نتيجة[{self.ok.key()}،{self.err.key()}]"


@dataclass(eq=False)
class TypeVar(Type):
    """A generic parameter (``ت``, ``غ``, ``م``, ``ق``).

    عين-٠ has no bounds (Part 6 §2.4): a generic body is re-checked per
    instantiation and errors point at the instantiation site.  A ``TypeVar``
    never reaches :func:`layout`.
    """

    name: str

    def key(self) -> str:
        return f"#{self.name}"


# --------------------------------------------------------------------------- #
# Layout attributes and members                                                #
# --------------------------------------------------------------------------- #


@dataclass
class LayoutAttrs:
    """The layout-affecting attributes of a type or field (Part 4 §16).

    ``layout``    ``None`` when no ``@تخطيط`` was written, else ``"سي"``, ``"عين"``
                  (reorderable -- accepted and treated as C layout by stage 0)
                  or ``"شفاف"`` (newtype ABI).

                  ``None`` and ``"سي"`` lay a **struct** out identically, because
                  C layout is the default (Part 4 §16).  They differ for a
                  **tagged union**: written out, ``@تخطيط(سي)`` demands the
                  C-visible ``struct { tag: ط٣٢; union }``, while an unannotated
                  union takes the smallest integer that fits its tags -- ``ط٨``
                  in practice (Part 6 §5).
    ``packed``    ``@مضغوط``: alignment 1 and no padding.
    ``align``     ``@محاذاة(ن)``: raises the alignment (and the size) to ``ن``.
    ``repr_int``  ``@تمثيل(ط٨)``: forces the tag width of a tagged union.
    """

    layout: str | None = None
    packed: bool = False
    align: int | None = None
    repr_int: IntType | None = None

    @property
    def transparent(self) -> bool:
        return self.layout == "شفاف"

    @property
    def is_c_layout(self) -> bool:
        """C layout, whether written out or taken by default."""
        return self.layout in (None, "سي")


@dataclass
class FieldInfo:
    """One laid-out field of a struct or of a union variant's payload.

    ``offset`` is measured from the start of the *whole value*: for a struct
    field from the struct's first byte, for a variant payload field from the
    union's first byte (the tag included).
    """

    name: str
    type: Type
    offset: int = 0
    is_pub: bool = False
    align_override: int | None = None
    default: Any = None  # ast.Expr | None
    span: Any = None  # source.Span | None
    #: the first-seen source spelling (Part 2 §2.1).  ``name`` is the folded
    #: key, which comparison uses and a *message* must never print: the fold
    #: strips hamza carriers and maps ``ى`` to ``ي``, so ``رؤية`` folds to the
    #: non-word ``روية``.  Empty means "same as ``name``".
    spelling: str = ""

    @property
    def written(self) -> str:
        """What to print in a diagnostic."""
        return self.spelling or self.name


@dataclass
class VariantInfo:
    """One variant of a tagged union (Part 4 §6).

    ``tag``    the explicit ``= تعبير`` value, else the previous tag plus one,
               starting at 0.
    ``fields`` the payload, all named or all positional; a positional payload
               uses ``"٠"``, ``"١"``, … as field names.
    """

    name: str
    tag: int
    fields: list[FieldInfo] = field(default_factory=list)
    is_positional: bool = True
    payload_size: int = 0
    payload_align: int = 1
    #: the first-seen source spelling; see :attr:`FieldInfo.spelling`.
    spelling: str = ""
    span: Any = None  # source.Span | None

    @property
    def has_payload(self) -> bool:
        return bool(self.fields)

    @property
    def written(self) -> str:
        """What to print in a diagnostic."""
        return self.spelling or self.name


# --------------------------------------------------------------------------- #
# Nominal aggregates                                                           #
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class StructType(Type):
    """A ``نوع اسم { … }`` instantiation (Part 4 §5).

    Mutable on purpose: the checker creates the node, registers it, then lays
    out the fields, so a field may point back at the type being defined.
    ``laid_out`` says whether ``size``/``align``/offsets are valid.
    """

    name: str
    module: str = ""
    targs: tuple[Type, ...] = ()
    fields: list[FieldInfo] = field(default_factory=list)
    size: int = 0
    align: int = 1
    attrs: LayoutAttrs = field(default_factory=LayoutAttrs)
    laid_out: bool = False
    decl: Any = None  # ast.TypeDecl

    def key(self) -> str:
        base = f"{self.module}.{self.name}" if self.module else self.name
        if not self.targs:
            return base
        return base + "[" + "،".join(t.key() for t in self.targs) + "]"

    def field_named(self, name: str) -> FieldInfo | None:
        for info in self.fields:
            if info.name == name:
                return info
        return None

    def field_index(self, name: str) -> int:
        for index, info in enumerate(self.fields):
            if info.name == name:
                return index
        return -1


@dataclass(eq=False)
class UnionType(Type):
    """A ``نوع اسم { يا … }`` instantiation -- a tagged union (Part 4 §6).

    ``tag_type``       the integer at offset 0.
    ``payload_offset`` where the payload union starts.
    """

    name: str
    module: str = ""
    targs: tuple[Type, ...] = ()
    variants: list[VariantInfo] = field(default_factory=list)
    tag_type: IntType | None = None
    payload_offset: int = 0
    size: int = 0
    align: int = 1
    attrs: LayoutAttrs = field(default_factory=LayoutAttrs)
    laid_out: bool = False
    decl: Any = None  # ast.UnionDecl

    def key(self) -> str:
        base = f"{self.module}.{self.name}" if self.module else self.name
        if not self.targs:
            return base
        return base + "[" + "،".join(t.key() for t in self.targs) + "]"

    def variant_named(self, name: str) -> VariantInfo | None:
        for info in self.variants:
            if info.name == name:
                return info
        return None

    @property
    def is_payload_less(self) -> bool:
        """A payload-less union converts to and from its integer tag (Part 4 §6)."""
        return all(not v.has_payload for v in self.variants)


# --------------------------------------------------------------------------- #
# Functions                                                                    #
# --------------------------------------------------------------------------- #


@dataclass(eq=False)
class FnType(Type):
    """The signature of a function item.

    ``convention`` is ``"عين"`` (== ``"سي"`` in year one, Part 4 §17) or ``"سي"``.
    ``is_unsafe`` marks ``على مسؤوليتي دالة`` and a ``بره`` item without ``@آمن``.
    """

    params: tuple[Type, ...] = ()
    ret: Type = field(default_factory=lambda: UNIT)
    is_variadic: bool = False
    convention: str = "عين"
    is_unsafe: bool = False

    def key(self) -> str:
        args = "،".join(t.key() for t in self.params)
        if self.is_variadic:
            args = f"{args}،..." if args else "..."
        return f"دالة({args}):{self.ret.key()}"


@dataclass(eq=False)
class FnPtrType(Type):
    """``دالة(أ): ب`` as a **value** -- one word, C-compatible (Part 4 §1.2).

    A named function or a capture-free closure converts to it implicitly
    (Part 4 §3 rule 6); in عين-٠ that is the only closure form there is.
    """

    sig: FnType

    def key(self) -> str:
        return self.sig.key()

    @property
    def params(self) -> tuple[Type, ...]:
        return self.sig.params

    @property
    def ret(self) -> Type:
        return self.sig.ret


# --------------------------------------------------------------------------- #
# The built-in table (Part 2 §9.4, Part 4 §1.1)                                #
# --------------------------------------------------------------------------- #

# The exact width/sign table.  ص = صحيح (signed), ط = طبيعي (unsigned),
# مقاس = usize, فرق = isize, بايت = an alias of ط٨.
S8 = IntType("ص٨", 8, True)
S16 = IntType("ص١٦", 16, True)
S32 = IntType("ص٣٢", 32, True)
S64 = IntType("ص٦٤", 64, True)
U8 = IntType("ط٨", 8, False)
U16 = IntType("ط١٦", 16, False)
U32 = IntType("ط٣٢", 32, False)
U64 = IntType("ط٦٤", 64, False)
USIZE = IntType("مقاس", 64, False)
ISIZE = IntType("فرق", 64, True)

F32 = FloatType(32)
F64 = FloatType(64)

BOOL = BoolType()
CHAR = CharType()
UNIT = UnitType()
NEVER = NeverType()
#: The one poison value; see :class:`ErrorType`.
ERROR = ErrorType()
STR = StrType()

UNTYPED_INT = UntypedIntType()
UNTYPED_FLOAT = UntypedFloatType()

#: The tag of an optional and of a result is always ``ط٨`` (Part 6 §5).
TAG_TYPE = U8

#: Canonical spelling -> integer type, ``بايت`` included as an alias of ``ط٨``.
INT_TYPES: dict[str, IntType] = {
    t.name: t for t in (S8, S16, S32, S64, U8, U16, U32, U64, USIZE, ISIZE)
}
INT_TYPES["بايت"] = U8

#: Universe-scope type names, keyed by their **normalized** spelling
#: (``normalize_identifier("ص٣٢") == "ص32"``).  These are ordinary pre-declared
#: names, not keywords, and may be shadowed (Part 2 §2.2).
BUILTIN_TYPES: dict[str, Type] = {
    normalize_identifier(name): ty
    for name, ty in {
        **INT_TYPES,
        "ع٣٢": F32,
        "ع٦٤": F64,
        "منطقي": BOOL,
        "حرف": CHAR,
        "نص": STR,
        "فاضي": UNIT,
    }.items()
}

#: Built-in type names reserved for stage 1 (Part 2 §9.4), normalized.  Naming
#: one is «ده من المرحلة ١», never «مش عارف الاسم».
STAGE1_TYPE_NAMES: frozenset[str] = frozenset(
    normalize_identifier(name) for name in ("ص١٢٨", "ط١٢٨")
)

#: The prelude, imported into every module and shadowable (Part 2 §9.4,
#: Part 4 §18, Part 7 §1).  ``ain/prelude.py`` declares these; the checker
#: injects them into every module's universe scope.  Values are ``True`` when
#: the name exists in عين-٠ and ``False`` when it is pre-declared but stage 1.
PRELUDE_NAMES: dict[str, bool] = {
    normalize_identifier(name): in_subset
    for name, in_subset in {
        "اطبع": True,
        "اكتب": True,
        "اطبع_خطأ": True,
        "وقّف": True,
        "اتأكد": True,
        "أكيد": True,
        "نتيجة": True,
        "تمام": True,
        "مشكلة": True,
        "مشكلة_ذاكرة": True,
        "فيض": True,
        "ترتيب": False,   # needs مقارن
        "مدى": False,     # a range is a value only in index / لكل position
        "قايمة": True,
        "قاموس": True,
        "مسودة": True,
        "مخصص": True,
        "نظام": True,
        "ذاكرة": True,
    }.items()
}


# --------------------------------------------------------------------------- #
# Queries                                                                      #
# --------------------------------------------------------------------------- #


def is_integer(t: Type) -> bool:
    return isinstance(t, IntType)


def is_signed(t: Type) -> bool:
    """True for a signed integer (``ص*``, ``فرق``) -- False for anything else."""
    return isinstance(t, IntType) and t.signed


def is_float(t: Type) -> bool:
    return isinstance(t, FloatType)


def is_numeric(t: Type) -> bool:
    return isinstance(t, (IntType, FloatType, UntypedIntType, UntypedFloatType))


def is_error(t: Type) -> bool:
    """Has a diagnostic already been recorded for the expression of type ``t``?"""
    return isinstance(t, ErrorType)


def is_untyped(t: Type) -> bool:
    """An untyped literal type that still has to adopt a context type."""
    return isinstance(t, (UntypedIntType, UntypedFloatType))


def default_type(t: Type) -> Type:
    """The type an untyped literal falls back to: ``ص٦٤`` / ``ع٦٤`` (Part 2 §3)."""
    if isinstance(t, UntypedIntType):
        return S64
    if isinstance(t, UntypedFloatType):
        return F64
    return t


def is_pointer_like(t: Type) -> bool:
    """Has an all-zero niche, so ``ت؟`` costs nothing (Part 4 §1.2, §16).

    Exactly the list the specification gives: pointers, references, slices,
    ``نص`` and function pointers.  (``&أي صفة`` joins them at stage 1.)  A slice
    and a ``نص`` are two words, but the first word is a pointer that is never
    null -- not even for ``""`` or an empty slice, which carry the dangling
    alignment pointer of Part 4 §12 -- so the all-zero niche is sound.

    Only the *first* ``؟`` uses the niche: the inner type of ``(*ت؟)؟`` is an
    ``OptionalType``, which is not pointer-like, so the outer level falls back
    to the tag layout.
    """
    return isinstance(t, (PointerType, RefType, SliceType, StrType, FnPtrType))


def is_aggregate(t: Type) -> bool:
    """Lives in memory or in a register *pair* rather than in one register.

    Structs, arrays, unions, slices, ``نص`` and results always; an optional
    follows its payload when it uses the niche (``نص؟`` and ``[]ت؟`` are two
    words like the thing they wrap, ``*ت؟`` is one word) and is an aggregate
    whenever it carries a tag byte.
    """
    if isinstance(t, (StructType, UnionType, ArrayType, SliceType, StrType, ResultType)):
        return True
    if isinstance(t, OptionalType):
        return is_aggregate(t.inner) if optional_is_niche(t) else True
    return False


def is_zero_sized(t: Type) -> bool:
    return size_of(t) == 0


# --------------------------------------------------------------------------- #
# Layout                                                                       #
# --------------------------------------------------------------------------- #


def smallest_uint_for(max_value: int) -> IntType:
    """The narrowest unsigned integer that holds ``0..max_value`` (Part 4 §6)."""
    if max_value <= 0xFF:
        return U8
    if max_value <= 0xFFFF:
        return U16
    if max_value <= 0xFFFFFFFF:
        return U32
    return U64


def smallest_int_for(min_value: int, max_value: int) -> IntType:
    """The narrowest tag type that holds ``min_value..max_value`` (Part 4 §6).

    Unsigned while every tag is non-negative; **a negative explicit tag forces a
    signed tag type**, which is the one place a union's tag is not a ``ط*``.
    """
    if min_value >= 0:
        return smallest_uint_for(max_value)
    for candidate in (S8, S16, S32, S64):
        if candidate.fits(min_value) and candidate.fits(max_value):
            return candidate
    raise ValueError(f"no tag type holds {min_value}..{max_value}")


def layout(t: Type) -> Layout:
    """``(size, align)`` of ``t`` in bytes (Part 4 §1.1, §1.2, §16).

    An aggregate must have been laid out already (:func:`compute_struct_layout`
    / :func:`compute_union_layout`); asking for the layout of a
    :class:`TypeVar` or an untyped literal type is a compiler bug.
    """
    if isinstance(t, IntType):
        return t.size, t.size
    if isinstance(t, FloatType):
        return t.bits // 8, t.bits // 8
    if isinstance(t, BoolType):
        return 1, 1
    if isinstance(t, CharType):
        return 4, 4
    if isinstance(t, (UnitType, NeverType, ErrorType)):
        # ``ErrorType`` never reaches the code generator (a program that has one
        # has errors), but it must not blow up a layout query on the way there.
        return 0, 1
    if isinstance(t, (StrType, SliceType)):
        return 2 * POINTER_SIZE, POINTER_ALIGN
    if isinstance(t, (PointerType, RefType, FnPtrType)):
        return POINTER_SIZE, POINTER_ALIGN
    if isinstance(t, ArrayType):
        elem_size, elem_align = layout(t.elem)
        return elem_size * t.length, elem_align
    if isinstance(t, OptionalType):
        return optional_layout(t.inner)
    if isinstance(t, ResultType):
        return result_layout(t.ok, t.err)
    if isinstance(t, (StructType, UnionType)):
        if not t.laid_out:
            raise ValueError(f"layout of {t.key()} requested before it was laid out")
        return t.size, t.align
    if isinstance(t, FnType):
        raise ValueError("a function item has no layout; use FnPtrType for the value")
    raise ValueError(f"no layout for {t.key()}")


def size_of(t: Type) -> int:
    return layout(t)[0]


def align_of(t: Type) -> int:
    return layout(t)[1]


def compute_struct_layout(fields: Sequence[FieldInfo], attrs: LayoutAttrs) -> Layout:
    """Assign ``offset`` to every field and return the struct's ``(size, align)``.

    C layout by default (Part 4 §16): declaration order, natural alignment, tail
    padding, never reordered.  ``@مضغوط`` drops all padding, ``@محاذاة(ن)`` raises
    the alignment, ``@تخطيط(شفاف)`` copies the single field's ABI.
    """
    if attrs.transparent:
        if len(fields) != 1:
            raise ValueError("@تخطيط(شفاف) needs exactly one field")
        fields[0].offset = 0
        return layout(fields[0].type)

    offset = 0
    max_align = 1
    for info in fields:
        fsize, falign = layout(info.type)
        if attrs.packed:
            falign = 1
        elif info.align_override:
            falign = max(falign, info.align_override)
        offset = align_up(offset, falign)
        info.offset = offset
        offset += fsize
        max_align = max(max_align, falign)

    align = max(max_align, attrs.align or 1)
    return align_up(offset, align), align


def compute_union_layout(
    variants: Sequence[VariantInfo], attrs: LayoutAttrs
) -> tuple[IntType, int, int, int]:
    """Lay out a tagged union: ``(tag_type, payload_offset, size, align)``.

    The tag sits at offset 0 and is the smallest integer that fits the tag
    values, unless ``@تمثيل(…)`` forces a width or ``@تخطيط(سي)`` **written out**
    demands a C-visible ``ط٣٢`` (Part 4 §6 and the "Decision (stage 0)" of
    §16: the default C layout of *structs* never widens a union's tag, so an
    unannotated union gets ``ط٨``).  A negative explicit tag makes the tag
    signed.  Every variant's payload is laid out with C layout and given
    **absolute** offsets (payload_offset included).
    """
    max_tag = max((v.tag for v in variants), default=0)
    min_tag = min((v.tag for v in variants), default=0)
    if attrs.repr_int is not None:
        tag_type = attrs.repr_int
    elif attrs.layout == "سي":
        tag_type = U32
    else:
        tag_type = smallest_int_for(min_tag, max_tag)
    tag_size, tag_align = layout(tag_type)

    # Pass 1: relative payload layout, to learn the widest alignment.
    payload_align = 1
    payload_size = 0
    for variant in variants:
        offset = 0
        valign = 1
        for info in variant.fields:
            fsize, falign = layout(info.type)
            offset = align_up(offset, falign)
            info.offset = offset  # relative for now
            offset += fsize
            valign = max(valign, falign)
        variant.payload_size = align_up(offset, valign) if offset else 0
        variant.payload_align = valign
        payload_align = max(payload_align, valign)
        payload_size = max(payload_size, variant.payload_size)

    if payload_size == 0:
        payload_offset = tag_size
        align = max(tag_align, attrs.align or 1)
        return tag_type, payload_offset, align_up(tag_size, align), align

    payload_offset = align_up(tag_size, payload_align)
    align = max(tag_align, payload_align, attrs.align or 1)
    size = align_up(payload_offset + payload_size, align)

    # Pass 2: make the payload field offsets absolute.
    for variant in variants:
        for info in variant.fields:
            info.offset += payload_offset

    return tag_type, payload_offset, size, align


def optional_is_niche(t: OptionalType) -> bool:
    """Does ``ت؟`` use the all-zero niche instead of a tag byte (Part 4 §16)?"""
    return is_pointer_like(t.inner)


def optional_layout(inner: Type) -> Layout:
    """``(size, align)`` of ``ت؟``.

    Pointer-like ``ت``: exactly ``ت``, with ``مفيش`` as address 0, so ``*ت؟`` is a
    C nullable pointer.  Otherwise ``{تاج: ط٨, قيمة: ت}`` under C layout, so
    ``ص٣٢؟`` is 8 bytes and ``مقاس؟`` is 16.
    """
    if is_pointer_like(inner):
        return layout(inner)
    inner_size, inner_align = layout(inner)
    align = max(1, inner_align)
    return align_up(align_up(1, inner_align) + inner_size, align), align


def optional_payload_offset(inner: Type) -> int:
    """Where the payload of a non-niche ``ت؟`` starts (0 for the niche form)."""
    if is_pointer_like(inner):
        return 0
    return align_up(1, align_of(inner))


def result_layout(ok: Type, err: Type) -> Layout:
    """``(size, align)`` of ``ت والا غ`` = ``{ط٨ tag، union{ت, غ}}`` (Part 6 §5)."""
    ok_size, ok_align = layout(ok)
    err_size, err_align = layout(err)
    payload_size = max(ok_size, err_size)
    payload_align = max(ok_align, err_align, 1)
    if payload_size == 0:
        return 1, 1
    offset = align_up(1, payload_align)
    align = max(1, payload_align)
    return align_up(offset + payload_size, align), align


def result_payload_offset(ok: Type, err: Type) -> int:
    """Where the ``تمام``/``مشكلة`` payload of a result starts."""
    payload_align = max(align_of(ok), align_of(err), 1)
    return align_up(1, payload_align)


# --------------------------------------------------------------------------- #
# ABI helpers shared by the checker and the code generator (Part 4 §17)        #
# --------------------------------------------------------------------------- #


def passes_indirect(t: Type) -> bool:
    """Under AAPCS64, is ``t`` copied by the caller and passed by pointer?

    Aggregates of more than 16 bytes are; aggregates of 16 bytes or less go in
    up to two ``x`` registers, and HFAs of at most four members go in ``v``
    registers.
    """
    if not is_aggregate(t):
        return False
    if hfa_members(t) is not None:
        return False
    return size_of(t) > 16


def hfa_members(t: Type) -> int | None:
    """Number of members if ``t`` is a homogeneous float aggregate, else ``None``.

    An HFA of at most four ``ع٣٢`` or ``ع٦٤`` members is passed in ``v``
    registers (Part 4 §17).
    """
    kinds: list[Type] = []

    def collect(ty: Type) -> bool:
        if isinstance(ty, FloatType):
            kinds.append(ty)
            return True
        if isinstance(ty, ArrayType):
            return all(collect(ty.elem) for _ in range(ty.length))
        if isinstance(ty, StructType):
            return bool(ty.fields) and all(collect(f.type) for f in ty.fields)
        return False

    if not collect(t) or not kinds or len(kinds) > 4:
        return None
    if any(k != kinds[0] for k in kinds):
        return None
    return len(kinds)


def is_ffi_safe(t: Type) -> bool:
    """May ``t`` cross a ``بره`` / ``@تصدير`` boundary (Part 4 §17)?

    Fixed-width integers, ``مقاس``/``فرق``, floats, ``منطقي`` (as a byte), raw
    pointers, ``*ت؟``, C-layout structs, function pointers and payload-less
    ``@تمثيل`` unions are.  ``نص``, slices, references, and non-pointer
    optionals and results are not.
    """
    if isinstance(t, (IntType, FloatType, BoolType, CharType, UnitType)):
        return True
    if isinstance(t, PointerType):
        return True
    if isinstance(t, FnPtrType):
        return True
    if isinstance(t, OptionalType):
        return isinstance(t.inner, (PointerType, FnPtrType))
    if isinstance(t, ArrayType):
        return is_ffi_safe(t.elem)
    if isinstance(t, StructType):
        return (t.attrs.is_c_layout or t.attrs.transparent) and all(
            is_ffi_safe(f.type) for f in t.fields
        )
    if isinstance(t, UnionType):
        return t.is_payload_less and t.attrs.repr_int is not None
    return False


# --------------------------------------------------------------------------- #
# Mangling                                                                     #
# --------------------------------------------------------------------------- #


def type_key(t: Type) -> str:
    """The canonical string that identifies ``t`` -- also its mangling component.

    ``ص٣٢``, ``*ثابت بايت``, ``[]نص``, ``[5]ص٣٢``, ``ص٣٢؟``,
    ``نتيجة[فاضي،مشكلة_ملف]``, ``قايمة[نص]``, ``دالة(ص٦٤):ص٦٤``.  Generic
    arguments stay bracket-delimited so nesting can never be ambiguous.
    """
    return t.key()


def mangle(module: str, name: str, targs: Iterable[Type] = ()) -> str:
    """The symbol of a concrete function or type: ``مسار.اسم$arg$arg`` (Part 4 §8).

    Symbols stay in Arabic: they are dictionary keys inside the compiler and
    entries in :func:`ain.backend.pe.link`'s ``symbols`` map, never bytes in the
    image.  Only an ``@تصدير`` name reaches the PE export table, and that goes
    through :func:`ascii_symbol`.
    """
    base = f"{module}.{name}" if module else name
    suffix = "".join("$" + type_key(t) for t in targs)
    return base + suffix


def ascii_symbol(symbol: str, prefix: str = "ain_") -> str:
    """An ASCII-only name for a symbol that must appear in the image.

    ASCII symbols pass through unchanged (an ``@اسم("WriteFile")`` link name);
    anything else becomes ``prefix`` plus 16 hex digits of FNV-1a over the
    UTF-8 bytes, which is stable across runs and platforms (Part 4 §18: "hashed
    to ASCII for object files").
    """
    if symbol.isascii():
        return symbol
    # FNV-1a over the UTF-8 bytes, to the letter of what the stage-1 compiler
    # does (``أنواع.هاش_ثابت``).  It used to be BLAKE2b here, which no image
    # ever exposed because stage 0 rejects ``@تصدير`` outright -- but the two
    # compilers documenting one function and computing two different answers is
    # a trap for whoever reaches it first, so they now agree.
    digest = 0xCBF29CE484222325
    for byte in symbol.encode("utf-8"):
        digest = ((digest ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{prefix}{digest:016x}"


# --------------------------------------------------------------------------- #
# Generics: substitution and unification                                       #
# --------------------------------------------------------------------------- #


def typevars_of(t: Type) -> set[str]:
    """Names of every :class:`TypeVar` reachable from ``t``."""
    found: set[str] = set()
    for sub in _walk_type(t):
        if isinstance(sub, TypeVar):
            found.add(sub.name)
    return found


def contains_typevar(t: Type) -> bool:
    return any(isinstance(sub, TypeVar) for sub in _walk_type(t))


def _walk_type(t: Type) -> Iterator[Type]:
    yield t
    if isinstance(t, (PointerType, RefType, SliceType, ArrayType)):
        yield from _walk_type(t.elem)
    elif isinstance(t, OptionalType):
        yield from _walk_type(t.inner)
    elif isinstance(t, ResultType):
        yield from _walk_type(t.ok)
        yield from _walk_type(t.err)
    elif isinstance(t, (StructType, UnionType)):
        for arg in t.targs:
            yield from _walk_type(arg)
    elif isinstance(t, FnType):
        for param in t.params:
            yield from _walk_type(param)
        yield from _walk_type(t.ret)
    elif isinstance(t, FnPtrType):
        yield from _walk_type(t.sig)


def substitute(t: Type, subst: dict[str, Type]) -> Type:
    """Replace every :class:`TypeVar` in ``t`` according to ``subst``.

    Structural types are rebuilt; a :class:`StructType` / :class:`UnionType`
    with type arguments is rebuilt **as a shell** with substituted ``targs`` and
    no layout -- the checker's instantiation cache turns that key into the real,
    laid-out instance.  A type with no type variables is returned unchanged.
    """
    if not subst or not contains_typevar(t):
        return t
    if isinstance(t, TypeVar):
        return subst.get(t.name, t)
    if isinstance(t, PointerType):
        return PointerType(t.is_const, substitute(t.elem, subst))
    if isinstance(t, RefType):
        return RefType(t.is_const, substitute(t.elem, subst))
    if isinstance(t, SliceType):
        return SliceType(t.is_const, substitute(t.elem, subst))
    if isinstance(t, ArrayType):
        return ArrayType(t.length, substitute(t.elem, subst))
    if isinstance(t, OptionalType):
        return OptionalType(substitute(t.inner, subst))
    if isinstance(t, ResultType):
        return ResultType(substitute(t.ok, subst), substitute(t.err, subst))
    if isinstance(t, FnType):
        return FnType(
            tuple(substitute(p, subst) for p in t.params),
            substitute(t.ret, subst),
            t.is_variadic,
            t.convention,
            t.is_unsafe,
        )
    if isinstance(t, FnPtrType):
        return FnPtrType(substitute(t.sig, subst))  # type: ignore[arg-type]
    if isinstance(t, StructType):
        return StructType(
            name=t.name,
            module=t.module,
            targs=tuple(substitute(a, subst) for a in t.targs),
            attrs=t.attrs,
            decl=t.decl,
        )
    if isinstance(t, UnionType):
        return UnionType(
            name=t.name,
            module=t.module,
            targs=tuple(substitute(a, subst) for a in t.targs),
            attrs=t.attrs,
            decl=t.decl,
        )
    return t


def unify(pattern: Type, concrete: Type, subst: dict[str, Type] | None = None) -> dict[str, Type] | None:
    """Infer generic arguments by matching ``pattern`` against ``concrete``.

    ``pattern`` is a declared parameter type that may contain
    :class:`TypeVar`\\ s; ``concrete`` is an argument's inferred type.  Returns
    the substitution (including anything already in ``subst``) or ``None`` when
    the two do not match.  Only the outermost structure is unified, which is
    exactly what Part 4 §8 asks for: ``قايمة[ت]`` against ``قايمة[ص٣٢]`` binds
    ``ت``.

    An untyped literal on the ``concrete`` side binds a type variable to its
    default (``ص٦٤`` / ``ع٦٤``, Part 2 §3) and otherwise matches any numeric type
    of the right family, so ``أكبر(٣، س: ص٣٢)`` infers ``ت = ص٣٢`` from ``س``
    regardless of argument order.
    """
    bindings: dict[str, Type] = dict(subst or {})
    return bindings if _unify(pattern, concrete, bindings) else None


def _unify(pattern: Type, concrete: Type, subst: dict[str, Type]) -> bool:
    if isinstance(pattern, TypeVar):
        bound = subst.get(pattern.name)
        if bound is None:
            if is_untyped(concrete):
                concrete = default_type(concrete)
            subst[pattern.name] = concrete
            return True
        if is_untyped(concrete):
            return _compatible_untyped(concrete, bound)
        return bound == concrete

    if is_untyped(concrete):
        return _compatible_untyped(concrete, pattern)

    if isinstance(pattern, PointerType) and isinstance(concrete, PointerType):
        return pattern.is_const == concrete.is_const and _unify(pattern.elem, concrete.elem, subst)
    if isinstance(pattern, RefType) and isinstance(concrete, RefType):
        return pattern.is_const == concrete.is_const and _unify(pattern.elem, concrete.elem, subst)
    if isinstance(pattern, SliceType) and isinstance(concrete, SliceType):
        return pattern.is_const == concrete.is_const and _unify(pattern.elem, concrete.elem, subst)
    if isinstance(pattern, ArrayType) and isinstance(concrete, ArrayType):
        return pattern.length == concrete.length and _unify(pattern.elem, concrete.elem, subst)
    if isinstance(pattern, OptionalType) and isinstance(concrete, OptionalType):
        return _unify(pattern.inner, concrete.inner, subst)
    if isinstance(pattern, ResultType) and isinstance(concrete, ResultType):
        return _unify(pattern.ok, concrete.ok, subst) and _unify(pattern.err, concrete.err, subst)
    if isinstance(pattern, FnPtrType) and isinstance(concrete, FnPtrType):
        return _unify(pattern.sig, concrete.sig, subst)
    if isinstance(pattern, FnType) and isinstance(concrete, FnType):
        if len(pattern.params) != len(concrete.params) or pattern.is_variadic != concrete.is_variadic:
            return False
        return all(
            _unify(p, c, subst) for p, c in zip(pattern.params, concrete.params)
        ) and _unify(pattern.ret, concrete.ret, subst)
    if isinstance(pattern, (StructType, UnionType)) and type(pattern) is type(concrete):
        if pattern.name != concrete.name or pattern.module != concrete.module:
            return False
        if len(pattern.targs) != len(concrete.targs):
            return False
        return all(_unify(p, c, subst) for p, c in zip(pattern.targs, concrete.targs))

    return pattern == concrete


def _compatible_untyped(untyped: Type, other: Type) -> bool:
    """May an untyped literal adopt ``other``?  (Range checking is the checker's.)"""
    if isinstance(untyped, UntypedIntType):
        return isinstance(other, (IntType, UntypedIntType))
    return isinstance(other, (FloatType, UntypedFloatType))
