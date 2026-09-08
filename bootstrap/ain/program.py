"""The typed, monomorphized program: the contract between checker and codegen.

:func:`ain.check.check` produces exactly one :class:`Program`; the arm64 back
end reads it and produces bytes.  Nothing in a ``Program`` is generic, inferred
or ambiguous any more:

* every :class:`FnInstance` is concrete -- its type arguments are substituted in
  and its symbol is the mangled name;
* every expression inside a function body carries ``ty`` (an
  :class:`ain.types.Type`) and, where it names something, ``resolved``;
* every global carries a fully folded :class:`ConstValue`;
* every string and every interpolation piece already lives in the
  :class:`StringTable`;
* every ``بره`` function is listed with its DLL and its link name, ready for
  :func:`ain.backend.pe.link`.

The AST is still the body representation -- there is no second IR.  A generic
function is checked once **per instantiation over a ``copy.deepcopy`` of its
body**, so annotating nodes in place is safe even when two instantiations share
a declaration.  See ARCHITECTURE.md §5.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Union

from .source import Span
from .types import (
    FnType,
    IntType,
    StructType,
    Type,
    UnionType,
    UNIT,
    size_of,
)

__all__ = [
    "ConstValue",
    "ConstInt",
    "ConstFloat",
    "ConstBool",
    "ConstChar",
    "ConstStr",
    "ConstBytes",
    "ConstNone",
    "ConstZero",
    "ConstUndef",
    "ConstArray",
    "ConstStruct",
    "ConstUnion",
    "ConstFnPtr",
    "StringEntry",
    "StringTable",
    "LocalSlot",
    "FnInstance",
    "GlobalVar",
    "ExternFn",
    "FormatOp",
    "WritePiece",
    "WriteValue",
    "TrapKind",
    "TrapSite",
    "TrapTable",
    "EntryKind",
    "ENTRY_ERROR_TYPES",
    "entry_error_ok",
    "Program",
    "TRAP_STUB_SYMBOL",
    "TRAP_BRK_IMM",
    "TRAP_EXIT_CODE",
]

#: The symbol of the one compiler-emitted trap routine, ~40 instructions,
#: emitted once per program.  Part 4 §2.1 names it ``@اسم("__ain_trap")``, so
#: the symbol is ASCII and needs no :func:`ain.types.ascii_symbol` pass.  It
#: takes the :class:`TrapSite` id in ``w0``, prints
#: ``path:line:col: reason`` and a newline to standard error, and never returns.
TRAP_STUB_SYMBOL = "__ain_trap"

#: The ``brk`` immediate the trap routine executes **only when
#: ``IsDebuggerPresent()`` is true**, so a debugger stops at the faulting site
#: (Part 4 §2.1).  ``0xA1A`` is deliberately outside ``0xF000``-``0xF0FF``,
#: which Windows reserves for ``__debugbreak`` and ``__fastfail``.  On x64 the
#: same stop is ``int3``.
TRAP_BRK_IMM = 0xA1A

#: The process exit code of **every** trap, and of ``وقّف`` (Part 4 §2.1).
TRAP_EXIT_CODE = 3


# --------------------------------------------------------------------------- #
# Constant values (Part 4 §14)                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class ConstValue:
    """Base of a folded compile-time constant.

    ``ty`` is the type the value has been given; the byte encoding is the code
    generator's job (it needs endianness and, for :class:`ConstStr` and
    :class:`ConstFnPtr`, a relocation).
    """

    ty: Type

    @property
    def byte_size(self) -> int:
        return size_of(self.ty)


@dataclass
class ConstInt(ConstValue):
    """An integer, already range-checked against ``ty``."""

    value: int = 0


@dataclass
class ConstFloat(ConstValue):
    """``ع٣٢``/``ع٦٤``; materialized from ``.rdata`` at the use site (Part 6 §5)."""

    value: float = 0.0


@dataclass
class ConstBool(ConstValue):
    value: bool = False


@dataclass
class ConstChar(ConstValue):
    """A Unicode scalar, stored as a 32-bit value."""

    value: int = 0


@dataclass
class ConstStr(ConstValue):
    """A ``{ptr, len}`` blob in ``.rdata``: a ``نص`` or a ``ب"…"`` byte string.

    ``ty`` says which (``نص`` or ``[]ثابت بايت``); the representation is the
    same 16 bytes either way.  ``string_id`` indexes :class:`StringTable`.

    **In a global's initializer the pointer word is a base relocation.**  The
    code generator leaves those eight bytes zero and registers a
    ``pe.Fixup(kind=pe.DIR64, symbol=entry.symbol)`` for them; the linker stores
    ``ImageBase + RVA`` and emits the ``.reloc`` entry (Part 6 §5.1).  Inside a
    function body the pointer is materialized with ``adrp``/``add`` and needs no
    relocation at all.
    """

    string_id: int = 0
    length: int = 0


@dataclass
class ConstBytes(ConstValue):
    """A ``سي"…"`` literal -- ``*ثابت بايت`` at a ``.rdata`` symbol.

    One word, and in a global initializer a ``DIR64`` relocation like
    :class:`ConstStr`'s pointer.
    """

    string_id: int = 0


@dataclass
class ConstNone(ConstValue):
    """``مفيش``: address 0 for a niche optional, tag 0 otherwise."""


@dataclass
class ConstZero(ConstValue):
    """All-zero bytes of ``ty`` -- the initializer of an unwritten ``.bss`` global."""


@dataclass
class ConstUndef(ConstValue):
    """``@مش_مهيأ`` -- no store at all (debug builds fill ``0xAA``, Part 6 §5)."""


@dataclass
class ConstArray(ConstValue):
    """``[…]`` and ``[ق؛ ن]`` of constants; ``items`` is already expanded."""

    items: list[ConstValue] = field(default_factory=list)


@dataclass
class ConstStruct(ConstValue):
    """A struct literal of constants; ``fields`` follows the laid-out field order."""

    fields: list[ConstValue] = field(default_factory=list)


@dataclass
class ConstUnion(ConstValue):
    """A tagged-union value: the tag plus the payload fields of that variant."""

    tag: int = 0
    variant: str = ""
    payload: list[ConstValue] = field(default_factory=list)


@dataclass
class ConstFnPtr(ConstValue):
    """A function pointer constant -- a ``DIR64`` relocation against ``symbol``.

    Part 6 §5.1: an absolute address in data is written by the linker, never by
    the code generator.
    """

    symbol: str = ""


# --------------------------------------------------------------------------- #
# String table                                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class StringEntry:
    """One blob in ``.rdata``.

    ``data``      the exact bytes to emit.
    ``symbol``    the assembler symbol the blob is defined at.
    ``nul``       true for a ``سي"…"`` literal, whose ``data`` already ends in a
                  NUL byte.
    ``text``      the decoded text, for ``--dump-asm`` listings only.
    """

    string_id: int
    data: bytes
    symbol: str
    nul: bool = False
    text: str = ""


class StringTable:
    """Interns every string, ``سي`` literal and interpolation piece.

    Identical blobs share one entry, so ``"أهلا"`` written twice costs one
    allocation in ``.rdata`` (Part 4 §12: literals live in ``.rdata`` and have
    static lifetime).
    """

    def __init__(self, prefix: str = "نص$") -> None:
        self.prefix = prefix
        self.entries: list[StringEntry] = []
        self._index: dict[tuple[bytes, bool], int] = {}

    def intern(self, text: str) -> int:
        """Intern a ``نص`` literal (UTF-8, no NUL) and return its ``string_id``."""
        return self._intern(text.encode("utf-8"), False, text)

    def snapshot(self) -> int:
        """How many strings are interned right now.

        The checker types functions nothing calls, purely for diagnostics, and
        must not let the literals in their bodies reach the image; it takes a
        mark before that pass and rewinds to it after.
        """
        return len(self.entries)

    def restore(self, mark: int) -> None:
        """Drop every string interned since :meth:`snapshot`."""
        if mark >= len(self.entries):
            return
        del self.entries[mark:]
        self._index = {key: at for key, at in self._index.items() if at < mark}

    def intern_c(self, text: str) -> int:
        """Intern a ``سي"…"`` literal: UTF-8 plus a trailing NUL."""
        return self._intern(text.encode("utf-8") + b"\0", True, text)

    def intern_bytes(self, data: bytes, nul: bool = False) -> int:
        return self._intern(data, nul, "")

    def _intern(self, data: bytes, nul: bool, text: str) -> int:
        key = (data, nul)
        found = self._index.get(key)
        if found is not None:
            return found
        string_id = len(self.entries)
        self.entries.append(
            StringEntry(string_id, data, f"{self.prefix}{string_id}", nul, text)
        )
        self._index[key] = string_id
        return string_id

    def __getitem__(self, string_id: int) -> StringEntry:
        return self.entries[string_id]

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self) -> Iterable[StringEntry]:
        return iter(self.entries)


# --------------------------------------------------------------------------- #
# Functions                                                                    #
# --------------------------------------------------------------------------- #


@dataclass
class LocalSlot:
    """One frame slot: a parameter, a receiver, a local, or a compiler temporary.

    The checker allocates the slots and fills everything except ``offset``,
    which the code generator assigns when it lays out the frame (Part 6 §5:
    every local has a fixed frame slot, there is no register allocation).
    """

    index: int
    name: str
    ty: Type
    is_param: bool = False
    is_mut: bool = False
    is_receiver: bool = False
    is_temp: bool = False
    #: ``@محاذاة(ن)`` on the ``خلي``/``حط`` statement, if any (Part 2 §9.5).
    align_override: int | None = None
    #: Byte offset from ``x29``; filled by the code generator, ``None`` until then.
    offset: int | None = None
    span: Span | None = None

    @property
    def size(self) -> int:
        return size_of(self.ty)


@dataclass
class FnInstance:
    """One concrete function to emit.

    ``symbol``     the mangled name (:func:`ain.types.mangle`); unique in the
                   program and the deduplication key of monomorphization.
    ``type_args``  the substitution applied, in declaration order; empty for a
                   non-generic function.
    ``params``     receiver first (when there is one), then the declared
                   parameters; the same objects appear at the head of ``locals``.
    ``body``       the **private** (deep-copied for a generic) annotated AST.
                   ``None`` only for a ``بره`` item, which is an
                   :class:`ExternFn` instead.
    ``defers_ok``  false inside a deferred body, where ``رجّع`` is forbidden.
    """

    symbol: str
    module: str
    name: str
    sig: FnType
    decl: Any  # ast.FnDecl
    type_args: tuple[Type, ...] = ()
    params: list[LocalSlot] = field(default_factory=list)
    locals: list[LocalSlot] = field(default_factory=list)
    body: Any = None  # ast.Block | ast.Expr | None
    is_unsafe: bool = False
    is_entry: bool = False
    #: ``@تصدير`` -- appears in the PE export table under ``export_name``.
    is_export: bool = False
    export_name: str = ""
    #: ``@مش_بترجع`` -- the call has the diverging type.
    no_return: bool = False
    #: ``@بدون_فحص`` -- integer overflow wraps instead of trapping (Part 4 §2).
    unchecked_arith: bool = False
    #: ``@مدمج`` -- a body-less declaration in the shipped library whose machine
    #: code the code generator supplies (Part 6 §2.9).  It is the only kind of
    #: :class:`FnInstance` whose ``body`` may be ``None``.
    is_builtin: bool = False
    #: ``@قسم("…")`` -- the section this function goes in (default ``.text``).
    section: str = ".text"
    #: Filled by the code generator.
    frame_size: int = 0
    span: Span | None = None

    @property
    def ret(self) -> Type:
        return self.sig.ret

    def new_temp(self, ty: Type, name: str = "") -> LocalSlot:
        """Allocate a compiler temporary in this frame."""
        slot = LocalSlot(
            index=len(self.locals),
            name=name or f"$مؤقت{len(self.locals)}",
            ty=ty,
            is_temp=True,
        )
        self.locals.append(slot)
        return slot


@dataclass
class GlobalVar:
    """A top-level ``خلي`` / ``حط``, or an imported ``بره`` global.

    ``init`` is ``None`` only for an imported global.  ``section`` is ``.rdata``
    for an immutable global, ``.data`` for a mutable one, or whatever
    ``@قسم("…")`` said.
    """

    symbol: str
    module: str
    name: str
    ty: Type
    init: ConstValue | None = None
    is_mut: bool = False
    is_export: bool = False
    export_name: str = ""
    section: str = ".data"
    #: Set when the global is imported from a DLL rather than defined here.
    dll: str | None = None
    link_name: str = ""
    span: Span | None = None


@dataclass
class ExternFn:
    """A ``بره`` function: one IAT slot, called through ``adrp/ldr/blr``.

    ``symbol``     the name عين code refers to it by (the mangled عين name).
    ``dll``        the library, e.g. ``"kernel32"``; ``.dll`` is appended by the
                   PE writer if missing.
    ``link_name``  the real exported name -- ``@اسم("WriteFile")`` or the
                   identifier itself.
    ``is_safe``    ``@آمن``: callable without ``على مسؤوليتي`` (Part 4 §17).
    """

    symbol: str
    dll: str
    link_name: str
    sig: FnType
    is_safe: bool = False
    no_return: bool = False
    decl: Any = None  # ast.FnDecl
    span: Span | None = None

    @property
    def import_symbol(self) -> str:
        """The ``__imp_*`` symbol :func:`ain.backend.pe.link` defines for the slot."""
        return f"__imp_{self.link_name}"


# --------------------------------------------------------------------------- #
# Lowered interpolation (Part 2 §4.1, Part 4 §12)                              #
# --------------------------------------------------------------------------- #


@dataclass
class WritePiece:
    """Emit a fixed run of bytes from the string table."""

    string_id: int
    length: int


@dataclass
class WriteValue:
    """Emit one interpolated value.

    ``expr``    the (already typed) expression to evaluate.
    ``ty``      its type -- the code generator picks the routine from this: an
                integer, ``نص``, ``حرف``, ``منطقي`` or a pointer in عين-٠
                (Part 2 §4.1).
    ``radix``   10 or 16; ``x`` is the only format specification عين-٠ accepts.
    ``upper``   uppercase hex (``X``) -- reserved, stage 1.
    ``arabic``  render digits as ``٠-٩`` (the ``ع`` spec) -- reserved, stage 1.
    """

    expr: Any  # ast.Expr
    ty: Type
    radix: int = 10
    upper: bool = False
    arabic: bool = False


#: What :attr:`ain.ast.InterpolatedString.lowered` holds: the writes, in order.
FormatOp = Union[WritePiece, WriteValue]


# --------------------------------------------------------------------------- #
# Traps (Part 6 §5)                                                            #
# --------------------------------------------------------------------------- #


class TrapKind(Enum):
    """Why a trap site exists.  The message is chosen from this plus the span.

    The complete list Part 4 §2.1 enumerates -- overflow, division, shifts,
    bounds, null, ``أكيد``, ``اتأكد``, a non-exhaustive ``شوف`` reached through a
    guard and ``@فخ()`` -- plus the two checked conversions of Part 4 §3.
    """

    OVERFLOW = "فيض"
    DIVIDE_BY_ZERO = "قسمة على صفر"
    #: ``MIN / -1`` and ``MIN % -1``: they trap under ``@بدون_فحص`` too, because
    #: there is no meaningful wrapped result (Part 4 §2).
    DIVIDE_OVERFLOW = "قسمة بتفيض"
    SHIFT_OUT_OF_RANGE = "إزاحة بره المدى"
    INDEX_OUT_OF_BOUNDS = "فهرس بره المدى"
    SLICE_OUT_OF_RANGE = "شريحة بره المدى"
    UNWRAP_NONE = "أكيد على مفيش"
    UNWRAP_ERROR = "أكيد على مشكلة"
    #: A null ``*ت؟`` reached where a value was required.
    NULL_POINTER = "مؤشر فاضي"
    ASSERT = "اتأكد"
    PANIC = "وقّف"
    NARROW = "@ضيّق"
    FLOAT_TO_INT = "تحويل عشري لصحيح"
    #: ``ن زي حرف`` above U+10FFFF or in D800..DFFF (Part 4 §3).
    INT_TO_CHAR = "رقم مش حرف"
    #: A ``شوف`` whose arms are exhaustive only because of a ``لو`` guard, and
    #: every guard was false (Part 4 §2.1: guards do not count toward
    #: exhaustiveness, so the fall-through has to trap).
    NO_MATCH = "«شوف» موصلش لحاجة"
    UNREACHABLE = "@فخ"


@dataclass
class TrapSite:
    """One place that may trap, and the message the runtime prints.

    Stage 0 emits, at each site, ``mov w0, #trap_id; bl __ain_trap``
    (:data:`TRAP_STUB_SYMBOL`) and nothing after it: the routine is
    ``@مش_بترجع``, so there is no backstop instruction to emit.  It looks the id
    up in the emitted table, writes ``path:line:col: reason`` and a newline to
    the standard error handle, executes ``brk #0xA1A``
    (:data:`TRAP_BRK_IMM`) **only** when ``IsDebuggerPresent()`` says a debugger
    is attached, and exits with :data:`TRAP_EXIT_CODE` (3).  Nothing is unwound
    and no ``بعدين`` runs (Part 4 §2.1, §20).
    """

    trap_id: int
    kind: TrapKind
    span: Span | None = None
    #: The rendered ``path:line:col: reason`` line, interned in the string table.
    message_string_id: int = -1


@dataclass
class TrapTable:
    """Every trap site in the program, in emission order.

    The code generator emits it into ``.rdata`` as a table of message pointers
    indexed by ``trap_id``; entry *i* is
    ``program.strings[sites[i].message_string_id]``, which the checker built as
    ``path:line:col: reason`` in UTF-8 (Part 6 §5).
    """

    sites: list[TrapSite] = field(default_factory=list)

    def add(self, kind: TrapKind, span: Span | None = None) -> TrapSite:
        site = TrapSite(len(self.sites), kind, span)
        self.sites.append(site)
        return site

    def snapshot(self) -> int:
        """How many trap sites exist right now (see :meth:`StringTable.snapshot`)."""
        return len(self.sites)

    def restore(self, mark: int) -> None:
        """Drop every trap site recorded since :meth:`snapshot`."""
        if mark < len(self.sites):
            del self.sites[mark:]

    def __len__(self) -> int:
        return len(self.sites)


# --------------------------------------------------------------------------- #
# Program                                                                      #
# --------------------------------------------------------------------------- #


class EntryKind(Enum):
    """What ``دالة ابدأ()`` returns (Part 4 §19), which decides the entry stub."""

    #: ``فاضي`` -- exit code 0.
    UNIT = "فاضي"
    #: ``ص٣٢`` -- the value is the exit code.
    EXIT_CODE = "ص٣٢"
    #: ``فاضي والا غ`` -- an error is printed and the process exits 1.  In عين-٠
    #: the ``غ`` must be ``نص`` or a prelude error type; see
    #: :attr:`Program.entry_error_ty`.
    RESULT = "فاضي والا غ"


#: The only ``غ`` types the عين-٠ entry stub knows how to print, by
#: :meth:`ain.types.Type.key` (Part 4 §19, "Decision (stage 0)").  ``نص`` prints
#: as itself; a prelude error union prints its variant name and, when the
#: variant carries a payload, ``(payload)``.
ENTRY_ERROR_TYPES: frozenset[str] = frozenset({"نص", "مشكلة_ذاكرة", "مشكلة_ملف"})


def entry_error_ok(ty: Type) -> bool:
    """Is ``ty`` a ``غ`` the عين-٠ entry stub knows how to print (ruling 12)?

    A *nominal* prelude error is matched by its declared **name**: the library
    puts ``مشكلة_ملف`` in ``نظام.ملفات`` and ``مشكلة_ذاكرة`` in ``نواة``, so
    :meth:`ain.types.Type.key` gives ``نظام.ملفات.مشكلة_ملف`` while Part 4 §19
    and :data:`ENTRY_ERROR_TYPES` name the type the way the programmer writes
    it.  ``نص`` has no declaration and is matched by its key.
    """
    name = getattr(ty, "name", "")
    if isinstance(ty, (StructType, UnionType)) and name:
        return name in ENTRY_ERROR_TYPES
    return ty.key() in ENTRY_ERROR_TYPES


@dataclass
class Program:
    """Everything the back end needs, and nothing it does not.

    Invariants the checker guarantees (see :meth:`check_invariants`):

    1. ``functions`` contains no generic function and no duplicate symbol;
    2. every callee reachable from a body is in ``functions`` or ``externs``;
    3. every global has a folded ``init`` unless it is imported;
    4. ``entry`` is in ``functions`` and its signature matches ``entry_kind``;
    5. every ``ty`` on every reachable expression is set and contains no
       :class:`ain.types.TypeVar` and no untyped literal type.
    """

    functions: list[FnInstance] = field(default_factory=list)
    globals: list[GlobalVar] = field(default_factory=list)
    externs: list[ExternFn] = field(default_factory=list)
    strings: StringTable = field(default_factory=StringTable)
    #: Every instantiated aggregate, laid out -- for ``--dump-asm`` and ``@حجم``.
    types: list[Union[StructType, UnionType]] = field(default_factory=list)
    traps: TrapTable = field(default_factory=TrapTable)
    entry: FnInstance | None = None
    entry_kind: EntryKind = EntryKind.UNIT
    #: The ``غ`` of a :attr:`EntryKind.RESULT` entry, so the stub knows which
    #: printer to emit; ``None`` for the other two kinds.  The checker has
    #: already verified that its key is in :data:`ENTRY_ERROR_TYPES`.
    entry_error_ty: Type | None = None
    #: ``True`` for ``--بدون_نظام``: no entry stub is emitted (Part 4 §19); the
    #: kernel names its own entry with ``@تصدير @اسم("_start")``, the one place
    #: عين-٠ accepts ``@تصدير`` (Part 6 §3).
    freestanding: bool = False

    # -- views for the back end -------------------------------------------- #

    def imports(self) -> dict[str, list[str]]:
        """``dll -> [link name, …]`` in the shape :func:`ain.backend.pe.link` wants."""
        table: dict[str, list[str]] = {}
        for extern in self.externs:
            dll = extern.dll if extern.dll.lower().endswith(".dll") else extern.dll + ".dll"
            names = table.setdefault(dll, [])
            if extern.link_name not in names:
                names.append(extern.link_name)
        for glob in self.globals:
            if glob.dll:
                dll = glob.dll if glob.dll.lower().endswith(".dll") else glob.dll + ".dll"
                names = table.setdefault(dll, [])
                if glob.link_name not in names:
                    names.append(glob.link_name)
        return table

    def exports(self) -> list[tuple[str, str]]:
        """``(export name, defining symbol)`` for every ``@تصدير`` item."""
        out = [(f.export_name or f.name, f.symbol) for f in self.functions if f.is_export]
        out += [(g.export_name or g.name, g.symbol) for g in self.globals if g.is_export]
        return out

    def function(self, symbol: str) -> FnInstance | None:
        for fn in self.functions:
            if fn.symbol == symbol:
                return fn
        return None

    def extern(self, symbol: str) -> ExternFn | None:
        for extern in self.externs:
            if extern.symbol == symbol:
                return extern
        return None

    # -- self-check --------------------------------------------------------- #

    def check_invariants(self) -> list[str]:
        """Cheap structural checks; returns a list of problems (empty when sound).

        Used by the test suite and by ``--dump-asm`` to catch a checker bug
        before it becomes an unreadable code-generation failure.
        """
        problems: list[str] = []
        seen: set[str] = set()
        for fn in self.functions:
            if fn.symbol in seen:
                problems.append(f"duplicate function symbol {fn.symbol!r}")
            seen.add(fn.symbol)
            if fn.body is None and not fn.is_builtin:
                problems.append(f"{fn.symbol!r} has no body")
        for extern in self.externs:
            if extern.symbol in seen:
                problems.append(f"extern {extern.symbol!r} collides with a function")
            seen.add(extern.symbol)
        for glob in self.globals:
            if glob.init is None and glob.dll is None:
                problems.append(f"global {glob.symbol!r} has no initializer")
        if not self.freestanding:
            if self.entry is None:
                problems.append("no entry function")
            elif self.entry not in self.functions:
                problems.append("entry function is not in functions")
            elif self.entry_kind is EntryKind.UNIT and self.entry.ret != UNIT:
                problems.append("entry_kind says فاضي but the signature disagrees")
            elif self.entry_kind is EntryKind.RESULT:
                if self.entry_error_ty is None:
                    problems.append("a فاضي والا غ entry needs entry_error_ty")
                elif not entry_error_ok(self.entry_error_ty):
                    problems.append(
                        f"the عين-٠ entry stub cannot print {self.entry_error_ty.key()!r}"
                    )
        for site in self.traps.sites:
            if site.trap_id >= len(self.traps.sites):
                problems.append(f"trap id {site.trap_id} out of range")
        return problems


def tag_type_of(union: UnionType) -> IntType:
    """The laid-out tag type of a union (a tiny convenience for the back end)."""
    if union.tag_type is None:
        raise ValueError(f"{union.key()} has not been laid out")
    return union.tag_type


__all__.append("tag_type_of")
