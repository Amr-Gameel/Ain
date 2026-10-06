"""The عين-٠ checker: resolution, type checking, constant folding, monomorphization.

``check(modules, diags, source_map=…)`` implements ARCHITECTURE.md §3.3 over the
shared model and returns one :class:`ain.program.Program`.  Nothing here raises
for a program error: every problem is recorded in the :class:`DiagnosticBag` and
the checker keeps going with a plausible type, so one run reports many errors.

Order of work (ARCHITECTURE §3.3)
--------------------------------
1. **Collect** every module's declarations into a symbol table; the library
   modules are collected first and the names of :data:`ain.types.PRELUDE_NAMES`
   are injected into every module's universe scope (Part 4 §18).
2. **Resolve imports** — ``هات``, ``هات … باسم``, ``هات من … { … }``.
3. **Lay out types** — on demand and memoized by
   :meth:`ain.types.Type.key`, so ``قايمة[نص]`` is one laid-out instance no
   matter how many modules name it, and a type may point back at itself through
   a pointer.
4. **Fold constants** — also on demand and memoized, with cycle detection, so a
   `ثابت` may be used in an array length above its own declaration.
5. **Check bodies from the roots.**  The root is ``ابدأ`` (or, freestanding, the
   ``@تصدير @اسم("_start")`` function).  Checking a body discovers calls; each
   call queues a concrete function or an *instantiation*.  Nothing
   uninstantiated is emitted.
6. **Emit the Program.**

Representation decisions this file owns
---------------------------------------
* **``لكل`` keeps its node.**  ARCHITECTURE §3.3 says the checker lowers ``لكل``
  to a ``While``; it cannot, because a range loop's increment has to run on
  ``كمّل`` as well as on fall-through, and a plain ``While`` puts it in the wrong
  place.  Instead the checker resolves the loop *structurally* — exactly the
  table of §3.3 — and leaves a :class:`ForEachPlan` in ``ForEach.body.resolved``
  saying which row matched, with every slot already allocated.  The code
  generator reads the plan and never re-derives the rule.  ``لحد ما`` likewise
  stays an :class:`ain.ast.Until` node: the parser deliberately keeps it so a
  diagnostic can name it, and the one-line lowering (``طول ما مش``) belongs to
  the code generator's loop emitter.
* **``resolved`` on a name-bearing node** holds one of the small dataclasses
  below (:class:`LocalRef`, :class:`GlobalRef`, :class:`ConstRef`,
  :class:`FnRef`, :class:`ModuleRef`, :class:`FieldRef`, :class:`VariantRef`,
  :class:`PathRef`, :class:`CallRef`, :class:`PrintCall`, :class:`SureCall`,
  :class:`ResultCtor`, :class:`OrElsePlan`, :class:`MatchPlan`,
  :class:`ListIndex`, :class:`StrCompare`); on an arithmetic, index or slice
  node it holds a :class:`ain.program.TrapSite` or ``None`` (§7: ``None`` means
  "emit no check").
* **``FnInstance.is_builtin``** was added to ``program.py`` with this stage (an
  additive field, default ``False``).  A ``@مدمج`` declaration has no body and
  the code generator supplies its machine code (§9.2), so it is the one
  instance whose ``body`` is ``None`` and ``Program.check_invariants`` needs to
  know which one that is.
* **``ast.Assign.resolved``** was added with part 2, by the same rule and for
  the same reason ``Expr`` has one: a compound assignment does the arithmetic of
  Part 4 §2 and needs a :class:`ain.program.TrapSite`, and ``Assign`` is the one
  statement that computes a value.  It is keyword-only with a ``None`` default,
  so ``ast.dump``, ``ast.walk`` and every existing construction are unchanged.
* **``بعدين`` carries no annotation.**  ARCHITECTURE §6 has the code generator
  keep the frame stack itself (``Block.defers`` is already on the node), so the
  checker only *checks* the deferred body and enforces the two rules of
  Part 4 §13.1 — no ``رجّع`` inside one, and the body belongs to its own block.

What is **not** implemented is listed in :data:`DEFERRED`; every use records
:func:`ain.diagnostics.unimplemented`, so a program that needs one fails loudly
instead of compiling to something wrong.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from . import ast
from . import diagnostics as diag
from . import prelude as prelude_module
from . import program
from . import types
from .diagnostics import DiagnosticBag
from .program import (
    ConstArray,
    ConstBool,
    ConstBytes,
    ConstChar,
    ConstFloat,
    ConstFnPtr,
    ConstInt,
    ConstNone,
    ConstStr,
    ConstStruct,
    ConstUndef,
    ConstUnion,
    ConstValue,
    ConstZero,
    EntryKind,
    ExternFn,
    FnInstance,
    GlobalVar,
    LocalSlot,
    Program,
    TrapKind,
    TrapSite,
    WritePiece,
    WriteValue,
)
from .source import Span, SourceMap
from .tokens import normalize_identifier as fold
from .types import Type

__all__ = [
    "check",
    "Checker",
    "LocalRef",
    "GlobalRef",
    "ConstRef",
    "FnRef",
    "ModuleRef",
    "FieldRef",
    "VariantRef",
    "PathRef",
    "CallRef",
    "PrintCall",
    "SureCall",
    "ResultCtor",
    "OrElsePlan",
    "MatchPlan",
    "DividePlan",
    "ListIndex",
    "MapPlan",
    "StrCompare",
    "ForEachPlan",
    "BuiltinField",
    "StructLitPlan",
    "MAX_INSTANTIATION_DEPTH",
    "DEFERRED",
]

#: The complete list of what still records :func:`ain.diagnostics.unimplemented`
#: — a hole in *this compiler*, as opposed to
#: :func:`ain.diagnostics.not_in_subset` (outside عين-٠) and
#: :func:`ain.diagnostics.stage1_feature` (deliberately deferred to stage 1).
#: Everything the bootstrap subset needs is implemented, so what is left is
#: stage 1 in disguise plus one catch-all.
DEFERRED: tuple[str, ...] = (
    "capturing closures — «دالة(…) ياخد(…)» (Part 4 §9, stage 1)",
    "«ثابت» and «نوع» members inside «طبّق» (Part 6 §3, stage 1)",
    "the catch-all for an AST node no rule matched",
)

#: Part 4 §8: instantiation is limited to a depth of 64 nested instantiations.
MAX_INSTANTIATION_DEPTH = 64


# --------------------------------------------------------------------------- #
# Names the compiler knows itself (Part 6 §2.10, ARCHITECTURE §9.2)            #
# --------------------------------------------------------------------------- #

ENTRY_NAME = fold("ابدأ")
PRINT = fold("اطبع")
WRITE = fold("اكتب")
PRINT_ERR = fold("اطبع_خطأ")
SURE = fold("أكيد")
OK_NAME = fold("تمام")
ERR_NAME = fold("مشكلة")
LEN = fold("طول")
PTR = fold("مؤشر")

#: ``وقّف`` / ``اتأكد``: declared in ``نواة.عين``, but the trap message and the
#: source location come from the compiler (ARCHITECTURE §9.2).
PANIC = fold("وقّف")
ASSERT = fold("اتأكد")

#: The compiler-known containers of Part 6 §2.10 and the fields it reads.
LIST_NAME = fold("قايمة")
MAP_NAME = fold("قاموس")
CAP = fold("سعة")
KEYS = fold("مفاتيح")
VALUES = fold("قيم")
STATES = fold("حالات")
SLICE_METHOD = fold("شريحة")
NEXT_METHOD = fold("بعده")

#: ``ذاكرة.قارن`` — what ``==``/``<`` on ``نص`` lowers to (ARCHITECTURE §9.2).
MEMORY_MODULE = fold("ذاكرة")
MEMCMP = fold("قارن")

#: ``قاموس`` slot states, mirrored from ``مكتبة٠/قاموس.عين`` so the code
#: generator's ``لكل (م، ق)`` scan can skip empty and tombstoned slots.
MAP_STATE_OCCUPIED = 1

#: ``@حجم`` / ``@محاذاة`` / ``@إزاحة`` — compile-time constants (Part 2 §9.5).
SIZE_OF = fold("حجم")
ALIGN_OF = fold("محاذاة")
OFFSET_OF = fold("إزاحة")
BITCAST = fold("فسّر")
NARROW = fold("ضيّق")
UNINIT = fold("مش_مهيأ")
TRAP = fold("فخ")
HASH = fold("هاش")

#: Attributes the checker interprets (ARCHITECTURE §4).
ATTR_LAYOUT = fold("تخطيط")
ATTR_ALIGN = fold("محاذاة")
ATTR_REPR = fold("تمثيل")
ATTR_NAME = fold("اسم")
ATTR_SAFE = fold("آمن")
ATTR_NORETURN = fold("مش_بترجع")
ATTR_CALLCONV = fold("نداء")
ATTR_UNCHECKED = fold("بدون_فحص")
ATTR_BUILTIN = fold("مدمج")
ATTR_EXPORT = fold("تصدير")
ATTR_PACKED = fold("مضغوط")

#: Interpreted attributes, so anything else can be reported as stage 1 (§4).
KNOWN_ATTRS = frozenset(
    {
        ATTR_LAYOUT,
        ATTR_ALIGN,
        ATTR_REPR,
        ATTR_NAME,
        ATTR_SAFE,
        ATTR_NORETURN,
        ATTR_CALLCONV,
        ATTR_UNCHECKED,
        ATTR_BUILTIN,
    }
)

LAYOUT_C = fold("سي")
LAYOUT_AIN = fold("عين")
LAYOUT_TRANSPARENT = fold("شفاف")

#: Bit intrinsics: one operand, result = the operand's integer type.
BIT_INTRINSICS = {
    fold("عدّ_أصفار_البداية"),
    fold("عدّ_أصفار_النهاية"),
    fold("عدّ_الواحدات"),
    fold("اقلب_بايتات"),
}
ROTATE_INTRINSICS = {fold("لف_شمال"), fold("لف_يمين")}
MULHI_INTRINSIC = fold("ضرب_عالي")
OVERFLOW_INTRINSICS = {
    fold("جمع_بفيض"): ast.BinaryOp.ADD,
    fold("طرح_بفيض"): ast.BinaryOp.SUB,
    fold("ضرب_بفيض"): ast.BinaryOp.MUL,
}
VOLATILE_READ = fold("اقرا_متقلب")
VOLATILE_WRITE = fold("اكتب_متقلب")

#: Which standard stream a compiler-known print writes to.
STREAM_OUT = "إخراج"
STREAM_ERR = "أخطاء"


# --------------------------------------------------------------------------- #
# What `resolved` holds                                                        #
# --------------------------------------------------------------------------- #


@dataclass
class LocalRef:
    """An :class:`ain.ast.Ident` that named a local, a parameter or the receiver."""

    slot: LocalSlot


@dataclass
class GlobalRef:
    """An :class:`ain.ast.Ident` that named a top-level ``خلي``/``حط``."""

    var: GlobalVar


@dataclass
class ConstRef:
    """An :class:`ain.ast.Ident` that named a ``ثابت``; the value is already folded."""

    value: ConstValue


@dataclass
class FnRef:
    """A function *item* used as a value (it converts to a function pointer)."""

    target: Any  # FnInstance | ExternFn


@dataclass
class ModuleRef:
    """A path prefix that named a module — never a value on its own."""

    path: str


@dataclass
class BuiltinField:
    """A compiler-known field: ``.طول`` / ``.مؤشر`` of ``نص``, a slice or an array."""

    name: str
    ty: Type


@dataclass
class FieldRef:
    """``س.حقل``: the laid-out field, plus how many derefs got to it."""

    info: types.FieldInfo
    owner: Type
    derefs: int = 0


@dataclass
class VariantRef:
    """``لون.أخضر`` / ``شكل.دايرة(…)`` — the variant of a tagged union."""

    union: types.UnionType
    info: types.VariantInfo


@dataclass
class PathRef:
    """A dotted :class:`ain.ast.Ident` whose tail turned into field accesses.

    ``fields`` is the chain in source order; each entry is the same
    :class:`FieldRef` a written ``س.حقل`` would carry, so the owner type of
    every step is available (a ``عام(قراءة)`` field has to know which module
    declared it, Part 4 §5).
    """

    base: Any
    fields: list["FieldRef"] = field(default_factory=list)
    #: the last segment when it was ``.طول`` / ``.مؤشر`` rather than a real field
    builtin: BuiltinField | None = None


@dataclass
class StructLitPlan:
    """A struct literal, field by field, in **laid-out** order.

    Each entry is either the written expression or, for a field that fell back
    to its ``= تعبير`` default, the already-folded
    :class:`ain.program.ConstValue` (Part 4 §5).
    """

    ty: types.StructType
    values: list[tuple[types.FieldInfo, Any]] = field(default_factory=list)


@dataclass
class CallRef:
    """How a :class:`ain.ast.Call` is made.

    ``target``     the :class:`ain.program.FnInstance` or
                   :class:`ain.program.ExternFn` to call, or ``None`` for an
                   indirect call through a function pointer (the callee
                   expression's value).
    ``receiver``   ``""`` for a free function, ``"value"`` when the receiver is
                   passed by value, ``"addr"`` when the call site takes its
                   address (a ``&ده`` method, ARCHITECTURE §5).
    ``self_expr``  the receiver expression, already typed, for a method call.
    ``trap``       the ``PANIC`` / ``ASSERT`` site of a ``وقّف`` / ``اتأكد``
                   call: those two are declared in ``نواة.عين`` like any other
                   function, but the message and the source location come from
                   the compiler (ARCHITECTURE §9.2).
    ``ops``        for such a call, the message argument lowered to the same
                   writes ``اطبع`` uses (:class:`WritePiece` / :class:`WriteValue`),
                   so an interpolated message works there too.
    """

    target: Any = None
    receiver: str = ""
    self_expr: Any = None
    indirect: bool = False
    trap: TrapSite | None = None
    ops: list[Any] | None = None


@dataclass
class PrintCall:
    """``اطبع`` / ``اكتب`` / ``اطبع_خطأ`` lowered to writes (ARCHITECTURE §8)."""

    ops: list[Any]
    stream: str = STREAM_OUT


class PreResolvedType(ast.NamedType):
    """A synthesized type expression whose ``resolved`` is already the answer.

    A *written* ``TypeExpr`` must be resolved again for every instantiation of
    the body it lives in (``ت`` means something different each time), so the
    checker never memoizes one.  The nodes it builds itself have no such
    freedom and carry their type directly; :func:`_type_expr` makes them.
    """


@dataclass
class SureCall:
    """``أكيد(س)`` — unwrap an optional or a result, or trap (ARCHITECTURE §9.2).

    ``kind`` is ``"optional"`` or ``"result"``; ``trap`` is the ``UNWRAP_NONE`` /
    ``UNWRAP_ERROR`` site, and ``value`` the type the unwrap produces.
    """

    kind: str
    value: Type
    trap: TrapSite


@dataclass
class ResultCtor:
    """``تمام(ق)`` / ``مشكلة(غ)`` — the built-in ``نتيجة`` constructors."""

    is_ok: bool
    result: types.ResultType


@dataclass
class OrElsePlan:
    """``س والا ق`` (Part 4 §4), left in ``OrElse.resolved``.

    ``kind``   ``"optional"`` or ``"result"``.
    ``value``  the type the whole expression produces (``ت``).
    ``catch``  the ``|غ|`` slot, or ``None`` for a value/block right-hand side.
    """

    kind: str
    value: Type
    catch: LocalSlot | None = None


@dataclass
class MatchPlan:
    """``شوف`` (Part 4 §6, §11), left in ``Match.resolved``.

    ``scrutinee``  the already-checked scrutinee type.
    ``slot``       a frame slot holding the scrutinee while the arms test it.
    ``trap``       a ``NO_MATCH`` site for the fall-through of a chain whose
                   last decisions are guards, or ``None`` when the compare
                   chain is provably total (ARCHITECTURE §7).
    """

    scrutinee: Type
    slot: LocalSlot
    trap: TrapSite | None = None


@dataclass
class DividePlan:
    """``/`` and ``%`` on integers — the two traps of ARCHITECTURE §7.

    ``zero``      the ``DIVIDE_BY_ZERO`` site;
    ``overflow``  the ``DIVIDE_OVERFLOW`` site for ``MIN / -1``, ``None`` for an
                  unsigned type, where that case cannot arise.

    Both survive ``@بدون_فحص`` (Part 4 §2), so they are allocated
    unconditionally; each one carries its own message, so the reader is never
    told «قسمة على صفر» about a division by -1.
    """

    zero: TrapSite
    overflow: TrapSite | None = None


@dataclass
class ListIndex:
    """``ق[ي]`` on a ``قايمة[ت]`` — a bounds-checked place (Part 6 §2.10).

    The element address is ``ptr + ي * @حجم(elem)``; ``length`` and ``pointer``
    are the laid-out fields the check and the address come from.
    """

    elem: Type
    pointer: types.FieldInfo
    length: types.FieldInfo
    trap: TrapSite | None = None


@dataclass
class MapPlan:
    """The three parallel arrays of a ``قاموس[م، ق]`` (Part 6 §2.10)."""

    key: Type
    value: Type
    keys: types.FieldInfo
    values: types.FieldInfo
    states: types.FieldInfo
    capacity: types.FieldInfo
    occupied: int = MAP_STATE_OCCUPIED


@dataclass
class StrCompare:
    """``==`` / ``<`` on ``نص`` — byte comparison through ``ذاكرة.قارن`` (§9.2).

    ``target`` is the already-instantiated ``@مدمج`` function the code
    generator calls (or inlines); ``op`` is the comparison to apply to its
    result and, for ``==``/``≠``, to the two lengths.
    """

    target: Any
    op: ast.BinaryOp


@dataclass
class ForEachPlan:
    """How one ``لكل`` loop runs, left in ``ForEach.body.resolved``.

    ``kind``      one row of the ARCHITECTURE §3.3 table: ``"range"``,
                  ``"array"``, ``"slice"``, ``"list"``, ``"map"`` or ``"iter"``.
    ``elem``      the element type bound to the value target.
    ``value``     the value slot (``None`` for ``_``).
    ``index``     the ``مقاس`` index slot of the ``ع، ي`` form, or ``None``.
    ``cursor``    the compiler's own loop counter slot.
    ``limit``     the slot holding the end bound / length.
    ``base``      the slot holding the array address or the slice pointer.
    ``by_ref``    ``لكل &ع`` — the value slot holds ``&ت``, not a copy.
    ``inclusive`` ``أ..=ب``.
    ``key``       the key slot of ``لكل (م، ق) في قاموس``.
    ``map``       the three parallel arrays of that ``قاموس``.
    ``iterator``  the ``حط لف_ = تعبير`` slot of the ``بعده`` row.
    ``next``      the ``بعده(&ده): ت؟`` instance that row calls.
    ``option``    the slot holding one ``ت؟`` returned by ``next``.
    """

    kind: str
    elem: Type
    value: LocalSlot | None = None
    index: LocalSlot | None = None
    cursor: LocalSlot | None = None
    limit: LocalSlot | None = None
    base: LocalSlot | None = None
    by_ref: bool = False
    inclusive: bool = False
    key: LocalSlot | None = None
    map: MapPlan | None = None
    iterator: LocalSlot | None = None
    next: Any = None
    option: LocalSlot | None = None


# --------------------------------------------------------------------------- #
# The symbol tables                                                            #
# --------------------------------------------------------------------------- #


@dataclass
class Item:
    """One named declaration of a module."""

    name: str
    kind: str  # "type" | "fn" | "const" | "global" | "extern-fn" | "extern-global"
    decl: Any
    module: "ModuleInfo"
    vis: ast.Visibility
    span: Span
    dll: str | None = None

    @property
    def is_public(self) -> bool:
        return self.vis.is_public


@dataclass
class MethodInfo:
    """One ``دالة`` inside a ``طبّق`` block."""

    name: str
    decl: ast.FnDecl
    impl: ast.ImplDecl
    module: "ModuleInfo"
    owner: str  # the type's base key
    #: impl generic name -> index into the target type's arguments
    targ_index: dict[str, int] = field(default_factory=dict)


@dataclass
class ModuleInfo:
    module: ast.Module
    path: str
    file_path: str
    is_library: bool
    items: dict[str, Item] = field(default_factory=dict)
    impls: list[ast.ImplDecl] = field(default_factory=list)
    #: bound name -> module (``هات`` / ``هات … باسم``)
    module_imports: dict[str, "ModuleInfo"] = field(default_factory=dict)
    #: bound name -> item (``هات من … { … }``)
    item_imports: dict[str, Item] = field(default_factory=dict)


@dataclass
class Scope:
    """Where a type expression is resolved: module, generics in scope, ``ده``."""

    module: ModuleInfo
    generics: dict[str, Type] = field(default_factory=dict)
    self_type: Type | None = None


# --------------------------------------------------------------------------- #
# The checker                                                                  #
# --------------------------------------------------------------------------- #


class Checker:
    """One compilation.  Use :func:`check`."""

    def __init__(
        self,
        modules: list[ast.Module],
        diags: DiagnosticBag,
        *,
        source_map: SourceMap,
        entry: str = ENTRY_NAME,
        freestanding: bool = False,
        root: str | None = None,
    ) -> None:
        self.diags = diags
        self.source_map = source_map
        self.entry_name = fold(entry)
        self.freestanding = freestanding
        #: Part 4 §19: the module ``ابدأ`` must live in — the file named on the
        #: command line.  ``None`` means "the caller did not say", and the rule
        #: falls back to the first non-library module of ``modules``, which is
        #: what :func:`ain.prelude.load_modules` puts there.
        self.root_path = root
        self.program = Program(freestanding=freestanding)

        self.modules: list[ModuleInfo] = []
        self.by_path: dict[str, ModuleInfo] = {}
        self.universe: dict[str, Any] = {}

        #: type key -> laid-out nominal type
        self.nominal: dict[str, types.StructType | types.UnionType] = {}
        #: type base key -> method name -> MethodInfo
        self.methods: dict[str, dict[str, MethodInfo]] = {}

        #: symbol -> FnInstance / ExternFn
        self.instances: dict[str, Any] = {}
        #: work list of (instance, scope) bodies still to check
        self.queue: list[tuple[FnInstance, Scope]] = []

        #: folded constants and globals, memoized by declaration identity
        self.const_values: dict[int, ConstValue] = {}
        self.global_vars: dict[int, GlobalVar] = {}
        #: ``id(GlobalVar)`` -> was it declared ``عام(قراءة)`` (Part 4 §18)?
        self.global_read_only: dict[int, bool] = {}
        #: ``(type base key, field name)`` of every ``عام(قراءة)`` field: readable
        #: everywhere, assignable only inside its own module (Part 4 §5).  This
        #: is what keeps user code from writing ``قايمة.طول`` behind the bounds
        #: check; ``types.FieldInfo`` records only "public", so it lives here.
        self.read_only_fields: set[tuple[str, str]] = set()
        self._folding: list[Item] = []
        self._laying_out: set[str] = set()
        #: the *type* instantiations currently being laid out, innermost last,
        #: as readable ``اسم[ن]`` labels.  ``instantiate_type`` recurses through
        #: ``_lay_out_struct`` → ``resolve_type``, so its own nesting is the
        #: depth Part 4 §8 caps at ``MAX_INSTANTIATION_DEPTH``.
        self._type_chain: list[str] = []
        #: spans already blamed for ``recursive-type``; see ``_recursive_type``.
        self._recursive_reported: set[tuple[int, int, int]] = set()
        #: symbol -> the call site that created it, for a generic body's errors (§5)
        self.blame_of: dict[str, Span] = {}
        self.pending_blame: Span | None = None
        #: symbol -> how many nested instantiations led here (Part 4 §8)
        self.depth_of: dict[str, int] = {}
        #: symbol -> the symbol that instantiated it, so the chain can be printed
        self.parent_of: dict[str, str] = {}
        #: readable ``اسم[عدد]`` label per instantiation symbol, for the chain
        #: ``instantiation_too_deep`` prints (a mangled symbol is unreadable).
        self.label_of: dict[str, str] = {}
        #: the instance whose body is being checked, or ``None`` between bodies
        self.current: FnInstance | None = None

        #: compiler-known prelude items, filled by :meth:`_build_universe`
        self.panic_item: Item | None = None
        self.assert_item: Item | None = None
        self.list_key: str = ""
        self.map_key: str = ""
        self._memcmp: Any = None

        self._collect(modules)

    # -- small helpers ----------------------------------------------------- #

    def error(self, diagnostic: Any) -> Any:
        return self.diags.add(diagnostic)

    def text(self, span: Span | None) -> str:
        if span is None:
            return ""
        try:
            return self.source_map.text_of(span)
        except (IndexError, ValueError):  # pragma: no cover - defensive
            return ""

    def spelling(self, name: str, span: Span | None) -> str:
        """What the programmer typed, falling back to the folded key."""
        written = self.text(span).strip()
        return written or name

    def todo(self, what: str, span: Span | None) -> Type:
        """Record a not-yet-implemented عين-٠ construct and keep going."""
        self.error(diag.unimplemented(what, span))
        return types.NEVER

    def trap(self, kind: TrapKind, span: Span | None, reason: str = "") -> TrapSite:
        """Allocate a trap site and intern its ``path:line:col: reason`` message.

        ``وقّف`` and ``اتأكد`` are the exception: the reason is a ``نص`` the
        caller builds at run time (Part 4 §2.1, Part 7 §1), so the table holds
        the ``path:line:col: `` prefix on its own and
        :data:`~ain.backend.arm64.runtime.PANIC_AT_SYMBOL` writes the caller's
        text after it.
        """
        site = self.program.traps.add(kind, span)
        where = self.source_map.format_trap_location(span)
        if kind in (TrapKind.PANIC, TrapKind.ASSERT) and not reason:
            text = f"{where}: "
        else:
            text = f"{where}: {reason or kind.value}"
        site.message_string_id = self.program.strings.intern(text)
        return site

    # ------------------------------------------------------------------ #
    # 1. Collect                                                          #
    # ------------------------------------------------------------------ #

    def _collect(self, modules: list[ast.Module]) -> None:
        for module in modules:
            try:
                path = self.source_map.file(module.file_id).path
            except (IndexError, ValueError):  # pragma: no cover - defensive
                path = ""
            info = ModuleInfo(
                module=module,
                path=module.path,
                file_path=path,
                is_library=prelude_module.is_library_path(path) if path else False,
            )
            if info.path in self.by_path:
                self.error(
                    diag.duplicate_declaration(info.path or path, module.span.at_start())
                )
            else:
                self.by_path[info.path] = info
            self.modules.append(info)
            self._collect_decls(info)
        self._build_universe()
        for info in self.modules:
            self._resolve_imports(info)
        for info in self.modules:
            for impl in info.impls:
                self._collect_impl(info, impl)

    def _declare(self, info: ModuleInfo, item: Item) -> None:
        found = info.items.get(item.name)
        if found is not None:
            self.error(
                diag.duplicate_declaration(
                    self.spelling(item.name, item.span), item.span, found.span
                )
            )
            return
        self.warn_teh_marbuta(item.name, item.span, info.items)
        info.items[item.name] = item

    def warn_teh_marbuta(self, name: str, span: Span, pool: Any) -> None:
        """Part 2 §2.1 step 6: two names that differ only by ``ة``/``ه``.

        Normalization keeps them apart (``مكتبة`` and ``مكتبه`` are two
        identifiers), which is exactly why declaring both in one scope is worth
        a warning rather than silence.
        """
        if "ة" not in name and "ه" not in name:
            return
        flat = name.replace("ة", "ه")
        for other in pool:
            if other != name and other.replace("ة", "ه") == flat:
                self.error(diag.teh_marbuta_clash(name, other, span))
                return

    def _collect_decls(self, info: ModuleInfo) -> None:
        for decl in info.module.decls:
            self._collect_decl(info, decl)

    def _read_only_place(self, decl: ast.Decl, ok: bool) -> None:
        """Part 3 §1: ``عام(قراءة)`` belongs on a field and on a ``حط`` global.

        "elsewhere it is an error" -- and on a ``خلي``/``ثابت`` global it would
        promise a write nobody can make.
        """
        if decl.vis is ast.Visibility.READ_ONLY and not ok:
            self.error(
                diag.not_in_subset(
                    "«عام(قراءة)» هنا (بتنفع على الحقول و«حط» العمومية بس)",
                    decl.name_span,
                )
            )

    def _collect_decl(self, info: ModuleInfo, decl: ast.Decl) -> None:
        if isinstance(decl, ast.FnDecl):
            self._check_attrs(info, decl.attrs)
            self._read_only_place(decl, False)
            self._declare(info, Item(decl.name, "fn", decl, info, decl.vis, decl.name_span))
        elif isinstance(decl, (ast.TypeDecl, ast.UnionDecl, ast.AliasDecl)):
            self._check_attrs(info, decl.attrs)
            self._read_only_place(decl, False)
            self._declare(info, Item(decl.name, "type", decl, info, decl.vis, decl.name_span))
        elif isinstance(decl, ast.ConstDecl):
            self._check_attrs(info, decl.attrs)
            self._read_only_place(decl, False)
            self._declare(info, Item(decl.name, "const", decl, info, decl.vis, decl.name_span))
        elif isinstance(decl, ast.GlobalDecl):
            self._check_attrs(info, decl.attrs)
            self._read_only_place(decl, decl.is_mut)
            self._declare(info, Item(decl.name, "global", decl, info, decl.vis, decl.name_span))
        elif isinstance(decl, ast.ExternBlock):
            self._check_attrs(info, decl.attrs)
            for item_decl in decl.items:
                self._collect_extern(info, decl, item_decl)
        elif isinstance(decl, ast.ImplDecl):
            self._check_attrs(info, decl.attrs)
            info.impls.append(decl)

    def _collect_extern(
        self, info: ModuleInfo, block: ast.ExternBlock, decl: ast.Decl
    ) -> None:
        dll = block.dll or ""
        if isinstance(decl, ast.FnDecl):
            self._check_attrs(info, decl.attrs)
            self._declare(
                info, Item(decl.name, "extern-fn", decl, info, decl.vis, decl.name_span, dll)
            )
        elif isinstance(decl, ast.GlobalDecl):
            self._check_attrs(info, decl.attrs)
            self._declare(
                info,
                Item(decl.name, "extern-global", decl, info, decl.vis, decl.name_span, dll),
            )

    def _check_attrs(self, info: ModuleInfo, attrs: list[ast.Attribute]) -> None:
        """ARCHITECTURE §4: interpret what عين-٠ knows, report the rest as stage 1."""
        for attr in attrs:
            if attr.name == ATTR_BUILTIN:
                if not info.is_library:
                    self.error(diag.builtin_body_not_allowed(attr.span))
                continue
            if attr.name in KNOWN_ATTRS:
                continue
            if attr.name == ATTR_EXPORT and self.freestanding:
                continue  # Part 6 §3: the one عين-٠ use of @تصدير
            self.error(
                diag.stage1_feature(self.spelling(attr.name, attr.name_span), attr.span)
            )

    # ------------------------------------------------------------------ #
    # 2. Universe scope and imports                                       #
    # ------------------------------------------------------------------ #

    def _build_universe(self) -> None:
        for name, builtin in types.BUILTIN_TYPES.items():
            self.universe[name] = builtin
        for info in self.modules:
            if not info.is_library:
                continue
            for name, item in info.items.items():
                if types.PRELUDE_NAMES.get(name) and item.is_public:
                    self.universe.setdefault(name, item)
        for info in self.modules:
            if not info.is_library:
                continue
            last = info.path.split(".")[-1] if info.path else ""
            if types.PRELUDE_NAMES.get(last):
                self.universe.setdefault(last, info)
        # the handful of library declarations the compiler itself knows about
        found = self.universe.get(PANIC)
        self.panic_item = found if isinstance(found, Item) else None
        found = self.universe.get(ASSERT)
        self.assert_item = found if isinstance(found, Item) else None
        for name, attr in ((LIST_NAME, "list_key"), (MAP_NAME, "map_key")):
            found = self.universe.get(name)
            if isinstance(found, Item) and found.kind == "type":
                setattr(self, attr, self.type_key_of(found))

    def memcmp(self, span: Span) -> Any:
        """``ذاكرة.قارن`` — instantiated once, on the first ``نص`` comparison.

        ``None`` when the library is not loaded (``--no-prelude``): the
        comparison is still well typed, and the code generator falls back to
        its own inline byte loop.
        """
        if self._memcmp is None:
            module = self.by_path.get(MEMORY_MODULE)
            item = module.items.get(MEMCMP) if module is not None else None
            if item is None or item.kind != "fn":
                return None
            self._memcmp = self.instantiate_fn_item(item, (), span)
        return self._memcmp

    def _resolve_imports(self, info: ModuleInfo) -> None:
        for imported in info.module.imports:
            target = self.by_path.get(imported.dotted)
            if target is None:
                self.error(
                    diag.unknown_module(
                        imported.dotted, imported.path_span, sorted(self.by_path)
                    )
                )
                continue
            if imported.is_selective:
                for entry in imported.items or []:
                    item = target.items.get(entry.name)
                    if item is None:
                        self.error(
                            diag.unknown_identifier(
                                self.spelling(entry.name, entry.span),
                                entry.span,
                                sorted(target.items),
                            )
                        )
                        continue
                    if not item.is_public:
                        self.error(
                            diag.private_item(
                                self.spelling(entry.name, entry.span),
                                target.path,
                                entry.span,
                            )
                        )
                        continue
                    info.item_imports[entry.name] = item
            else:
                info.module_imports[imported.bound_name] = target

    # ------------------------------------------------------------------ #
    # 3. Impl blocks and the method table                                 #
    # ------------------------------------------------------------------ #

    def _collect_impl(self, info: ModuleInfo, impl: ast.ImplDecl) -> None:
        if impl.trait is not None:
            self.error(diag.stage1_feature("طبق صفة على", impl.span.slice(4)))
            return
        owner = self._impl_owner_key(info, impl)
        if owner is None:
            return
        targ_index: dict[str, int] = {}
        target = impl.target
        if isinstance(target, ast.NamedType) and impl.generics:
            for position, arg in enumerate(target.targs):
                if isinstance(arg, ast.NamedType) and len(arg.path) == 1:
                    for gparam in impl.generics:
                        if gparam.name == arg.name:
                            targ_index[gparam.name] = position
            for gparam in impl.generics:
                if gparam.name not in targ_index:
                    self.error(diag.cannot_infer(diag.quote(gparam.name), gparam.span))
        table = self.methods.setdefault(owner, {})
        for member in impl.members:
            if not isinstance(member, ast.FnDecl):
                self.error(diag.unimplemented("«ثابت» أو «نوع» جوه «طبّق»", member.span))
                continue
            self._check_attrs(info, member.attrs)
            found = table.get(member.name)
            if found is not None:
                self.error(
                    diag.duplicate_declaration(
                        self.spelling(member.name, member.name_span),
                        member.name_span,
                        found.decl.name_span,
                    )
                )
                continue
            table[member.name] = MethodInfo(
                name=member.name,
                decl=member,
                impl=impl,
                module=info,
                owner=owner,
                targ_index=targ_index,
            )

    def _impl_owner_key(self, info: ModuleInfo, impl: ast.ImplDecl) -> str | None:
        """The method-table key of a ``طبّق … على ت`` target, without arguments."""
        target = impl.target
        if not isinstance(target, ast.NamedType):
            self.error(diag.not_a_type(target.span))
            return None
        if len(target.path) > 1:
            module = self._module_of_path(info, target.path[:-1])
            if module is not None:
                item = module.items.get(target.path[-1])
                if item is not None and item.kind == "type":
                    return self.type_key_of(item)
        else:
            found = self._lookup_name(info, target.path[0], target.span)
            if isinstance(found, Item) and found.kind == "type":
                return self.type_key_of(found)
            if isinstance(found, Type):
                return found.key()
        self.error(
            diag.unknown_identifier(
                self.spelling(target.name, target.span),
                target.span,
                self._name_pool(info),
            )
        )
        return None

    @staticmethod
    def type_key_of(item: Item) -> str:
        return f"{item.module.path}.{item.name}" if item.module.path else item.name

    def _module_of_path(self, info: ModuleInfo, segments: list[str]) -> ModuleInfo | None:
        if not segments:
            return None
        found = self._lookup_name(info, segments[0], None)
        module = found if isinstance(found, ModuleInfo) else None
        if module is None:
            return None
        for extra in segments[1:]:
            module = self.by_path.get(f"{module.path}.{extra}")
            if module is None:
                return None
        return module

    def _name_pool(self, info: ModuleInfo) -> list[str]:
        """Every name visible in ``info``, for the "did you mean" suggestion."""
        pool = set(info.items)
        pool |= set(info.item_imports)
        pool |= set(info.module_imports)
        pool |= set(self.universe)
        return sorted(pool)

    def _lookup_name(self, info: ModuleInfo, name: str, span: Span | None) -> Any:
        """Module-level lookup: own items, imports, then the universe scope."""
        found = info.items.get(name)
        if found is not None:
            return found
        found = info.item_imports.get(name)
        if found is not None:
            return found
        found = info.module_imports.get(name)
        if found is not None:
            return found
        return self.universe.get(name)

    def visible(self, item: Item, info: ModuleInfo, span: Span) -> bool:
        """Part 4 §18: everything is private to its module unless ``عام``."""
        if item.module is info or item.is_public:
            return True
        self.error(
            diag.private_item(self.spelling(item.name, span), item.module.path, span)
        )
        return False

    # ------------------------------------------------------------------ #
    # 4. Type expressions                                                 #
    # ------------------------------------------------------------------ #

    def resolve_type(self, node: ast.TypeExpr | None, scope: Scope) -> Type:
        """One ``ast.TypeExpr`` -> one :class:`ain.types.Type` (Part 3 §2)."""
        if node is None:
            return types.UNIT
        if isinstance(node, PreResolvedType):
            return node.resolved
        resolved = self._resolve_type(node, scope)
        node.resolved = resolved
        return resolved

    def instantiate_type_by_path(
        self, path: list[str], scope: Scope, span: Span
    ) -> Type | None:
        """``شكل`` / ``هندسة.شكل`` written as a pattern's qualifier (Part 3 §5)."""
        if not path:
            return None
        node = ast.NamedType(span, list(path))
        found = self._resolve_named_type(node, scope)
        return found

    def _resolve_type(self, node: ast.TypeExpr, scope: Scope) -> Type:
        if isinstance(node, ast.UnitType):
            return types.UNIT
        if isinstance(node, ast.SelfType):
            if scope.self_type is None:
                self.error(diag.unknown_identifier("ده", node.span))
                return types.UNIT
            return scope.self_type
        if isinstance(node, ast.PointerType):
            return types.PointerType(node.is_const, self.resolve_type(node.inner, scope))
        if isinstance(node, ast.RefType):
            return types.RefType(node.is_const, self.resolve_type(node.inner, scope))
        if isinstance(node, ast.SliceType):
            return types.SliceType(node.is_const, self.resolve_type(node.inner, scope))
        if isinstance(node, ast.ArrayType):
            length = self.const_int(node.length, scope, types.USIZE)
            if length is None or length < 0:
                length = 0
            return types.ArrayType(length, self.resolve_type(node.inner, scope))
        if isinstance(node, ast.OptionalType):
            return types.OptionalType(self.resolve_type(node.inner, scope))
        if isinstance(node, ast.ResultType):
            ok = self.resolve_type(node.ok, scope)
            err = self.resolve_type(node.err, scope)
            return types.ResultType(ok, err)
        if isinstance(node, ast.FnPtrType):
            params = tuple(self.resolve_type(p, scope) for p in node.params)
            ret = self.resolve_type(node.ret, scope) if node.ret is not None else types.UNIT
            return types.FnPtrType(types.FnType(params, ret))
        if isinstance(node, ast.NamedType):
            return self._resolve_named_type(node, scope)
        self.error(diag.not_a_type(node.span))
        return types.UNIT

    def _resolve_named_type(self, node: ast.NamedType, scope: Scope) -> Type:
        info = scope.module
        if len(node.path) == 1:
            name = node.path[0]
            bound = scope.generics.get(name)
            if bound is not None:
                if node.targs:
                    self.error(diag.not_generic(self.spelling(name, node.span), node.span))
                return bound
            if name in types.STAGE1_TYPE_NAMES:
                self.error(diag.stage1_feature(self.spelling(name, node.span), node.span))
                return types.S64
            found = self._lookup_name(info, name, node.span)
        else:
            module = self._module_of_path(info, node.path[:-1])
            if module is None:
                self.error(
                    diag.unknown_module(
                        ".".join(node.path[:-1]), node.span, sorted(self.by_path)
                    )
                )
                return types.UNIT
            found = module.items.get(node.path[-1])

        if isinstance(found, Type):
            if node.targs:
                self.error(diag.not_generic(self.spelling(node.name, node.span), node.span))
            return found
        if isinstance(found, Item) and found.kind == "type":
            if not self.visible(found, info, node.span):
                return types.UNIT
            targs = tuple(self.resolve_type(a, scope) for a in node.targs)
            return self.instantiate_type(found, targs, node.span)
        if types.PRELUDE_NAMES.get(node.name) is False:
            self.error(diag.stage1_feature(self.spelling(node.name, node.span), node.span))
            return types.UNIT
        self.error(
            diag.unknown_identifier(
                self.spelling(node.name, node.span), node.span, self._name_pool(info)
            )
        )
        return types.UNIT

    # -- nominal instantiation and layout ---------------------------------- #

    def instantiate_type(self, item: Item, targs: tuple[Type, ...], span: Span) -> Type:
        """A struct / union / alias with its arguments substituted and laid out."""
        decl = item.decl
        generics = list(getattr(decl, "generics", []))
        if len(targs) != len(generics):
            self.error(
                diag.wrong_type_arg_count(
                    self.spelling(item.name, span), len(generics), len(targs), span
                )
            )
            targs = tuple(list(targs)[: len(generics)]) + tuple(
                types.UNIT for _ in range(len(generics) - len(targs))
            )
        subst = {g.name: a for g, a in zip(generics, targs)}
        scope = Scope(item.module, dict(subst))

        if isinstance(decl, ast.AliasDecl):
            return self.resolve_type(decl.target, scope)

        module_path = item.module.path
        if isinstance(decl, ast.TypeDecl):
            shell: types.StructType | types.UnionType = types.StructType(
                name=item.name, module=module_path, targs=targs, decl=decl
            )
        else:
            shell = types.UnionType(
                name=item.name, module=module_path, targs=targs, decl=decl
            )
        key = shell.key()
        found = self.nominal.get(key)
        if found is not None:
            return found
        if key in self._laying_out:
            self.error(diag.recursive_type(self.spelling(item.name, span), span))
            return shell
        # the *declaration's* own name, not the source text of this use: the
        # chain has to stay readable, so it is «اسم[عدد الوسائط]», never a
        # mangled symbol (Part 4 §8 asks only that the chain be printed)
        written = self.spelling(item.name, getattr(decl, "name_span", None))
        label = f"{written}[{len(targs)}]" if targs else written
        if len(self._type_chain) >= MAX_INSTANTIATION_DEPTH:
            # Part 4 §8 caps *type* instantiation too: a generic whose field
            # re-instantiates it with a bigger argument is not structurally
            # recursive, so ``recursive_type`` never fires and the walk would
            # run until Python's own recursion limit (ARCHITECTURE §1: a stage
            # records the problem, it does not crash).
            self.error(
                diag.instantiation_too_deep(self._type_chain[-5:] + [label], span)
            )
            return types.UNIT
        self.nominal[key] = shell
        self._laying_out.add(key)
        self._type_chain.append(label)
        try:
            shell.attrs = self._layout_attrs(decl.attrs, scope)
            scope.self_type = shell
            if isinstance(decl, ast.TypeDecl):
                self._lay_out_struct(shell, decl, scope)  # type: ignore[arg-type]
            else:
                self._lay_out_union(shell, decl, scope)  # type: ignore[arg-type]
        finally:
            self._laying_out.discard(key)
            self._type_chain.pop()
        self.program.types.append(shell)
        return shell

    def _layout_attrs(self, attrs: list[ast.Attribute], scope: Scope) -> types.LayoutAttrs:
        out = types.LayoutAttrs()
        for attr in attrs:
            if attr.name == ATTR_LAYOUT:
                kind = attr.arg_name(0)
                if kind in (LAYOUT_C, LAYOUT_AIN, LAYOUT_TRANSPARENT):
                    out.layout = kind
                else:
                    self.error(diag.unexpected_token(str(kind), attr.span, "«سي» أو «عين» أو «شفاف»"))
            elif attr.name == ATTR_ALIGN:
                value = attr.arg_int(0)
                if value is None or value <= 0 or value & (value - 1):
                    self.error(diag.not_constant(attr.span))
                else:
                    out.align = value
            elif attr.name == ATTR_REPR:
                name = attr.arg_name(0)
                found = types.INT_TYPES.get(name or "") or types.BUILTIN_TYPES.get(name or "")
                if isinstance(found, types.IntType):
                    out.repr_int = found
                else:
                    self.error(diag.not_a_type(attr.span))
        return out

    def _ensure_laid_out(self, ty: Type, span: Span, what: str) -> Type:
        """A field/element type must have a layout; a bare recursion has none."""
        if isinstance(ty, (types.StructType, types.UnionType)) and not ty.laid_out:
            self._recursive_type(what, span)
            return types.UNIT
        if isinstance(ty, types.TypeVar):
            return ty
        try:
            types.layout(ty)
        except ValueError:
            self._recursive_type(what, span)
            return types.UNIT
        return ty

    def _recursive_type(self, what: str, span: Span) -> None:
        """``recursive-type`` at most once per field.

        A generic laid out again and again names the *same* field each time, so
        without this one declaration produces one diagnostic per instantiation
        and buries the error that matters.
        """
        seen = (span.file_id, span.start, span.end)
        if seen in self._recursive_reported:
            return
        self._recursive_reported.add(seen)
        self.error(diag.recursive_type(what, span))

    def _lay_out_struct(
        self, shell: types.StructType, decl: ast.TypeDecl, scope: Scope
    ) -> None:
        seen: dict[str, ast.FieldDecl] = {}
        for field_decl in decl.fields:
            if field_decl.name in seen:
                self.error(
                    diag.duplicate_declaration(
                        self.spelling(field_decl.name, field_decl.name_span),
                        field_decl.name_span,
                        seen[field_decl.name].name_span,
                    )
                )
                continue
            seen[field_decl.name] = field_decl
            self._check_attrs(scope.module, field_decl.attrs)
            ty = self.resolve_type(field_decl.type, scope)
            ty = self._ensure_laid_out(ty, field_decl.type.span, shell.key())
            align = None
            attr = ast.find_attr(field_decl.attrs, ATTR_ALIGN)
            if attr is not None:
                align = attr.arg_int(0)
            if field_decl.vis is ast.Visibility.READ_ONLY:
                self.read_only_fields.add((self.base_key(shell), field_decl.name))
            shell.fields.append(
                types.FieldInfo(
                    name=field_decl.name,
                    type=ty,
                    is_pub=field_decl.vis.is_public,
                    align_override=align,
                    default=field_decl.default,
                    span=field_decl.name_span,
                    spelling=self.spelling(field_decl.name, field_decl.name_span),
                )
            )
        try:
            shell.size, shell.align = types.compute_struct_layout(shell.fields, shell.attrs)
        except ValueError as error:
            self.error(diag.recursive_type(f"{shell.key()} ({error})", decl.name_span))
            shell.size, shell.align = 0, 1
        shell.laid_out = True

    def _lay_out_union(
        self, shell: types.UnionType, decl: ast.UnionDecl, scope: Scope
    ) -> None:
        next_tag = 0
        seen: dict[str, ast.Variant] = {}
        tags: dict[int, str] = {}
        has_payload = any(v.fields for v in decl.variants)
        for variant in decl.variants:
            if variant.name in seen:
                self.error(
                    diag.duplicate_declaration(
                        self.spelling(variant.name, variant.name_span),
                        variant.name_span,
                        seen[variant.name].name_span,
                    )
                )
                continue
            seen[variant.name] = variant
            tag = next_tag
            if variant.tag_value is not None:
                if has_payload:
                    self.error(diag.not_constant(variant.tag_value.span))
                folded = self.const_int(variant.tag_value, scope, types.S64)
                if folded is not None:
                    tag = folded
            if tag in tags:
                self.error(
                    diag.duplicate_declaration(
                        self.spelling(variant.name, variant.name_span), variant.name_span
                    )
                )
            tags[tag] = variant.name
            next_tag = tag + 1
            info = types.VariantInfo(
                name=variant.name,
                tag=tag,
                is_positional=variant.is_positional,
                spelling=self.spelling(variant.name, variant.name_span),
                span=variant.name_span,
            )
            for position, vfield in enumerate(variant.fields):
                ty = self.resolve_type(vfield.type, scope)
                ty = self._ensure_laid_out(ty, vfield.type.span, shell.key())
                info.fields.append(
                    types.FieldInfo(
                        name=vfield.name if vfield.name is not None else str(position),
                        type=ty,
                        span=vfield.name_span or vfield.span,
                        spelling=self.spelling(vfield.name, vfield.name_span)
                        if vfield.name is not None
                        else "",
                    )
                )
            shell.variants.append(info)
        try:
            tag_type, payload_offset, size, align = types.compute_union_layout(
                shell.variants, shell.attrs
            )
        except ValueError as error:  # pragma: no cover - defensive
            self.error(diag.recursive_type(f"{shell.key()} ({error})", decl.name_span))
            tag_type, payload_offset, size, align = types.U8, 1, 1, 1
        shell.tag_type = tag_type
        shell.payload_offset = payload_offset
        shell.size = size
        shell.align = align
        shell.laid_out = True

    # -- the §7.3 "expression that denotes a type" table -------------------- #

    def type_from_expr(self, node: Any) -> ast.TypeExpr | None:
        """Part 3 §7.3: reinterpret an expression node as a type expression."""
        if isinstance(node, ast.TypeExpr):
            return node
        if isinstance(node, ast.Ident):
            return ast.NamedType(node.span, list(node.path))
        if isinstance(node, ast.Index):
            base = self.type_from_expr(node.base)
            if not isinstance(base, ast.NamedType):
                return None
            items = (
                node.index.items if isinstance(node.index, ast.TupleExpr) else [node.index]
            )
            targs: list[ast.TypeExpr] = []
            for item in items:
                converted = self.type_from_expr(item)
                if converted is None:
                    return None
                targs.append(converted)
            return ast.NamedType(node.span, list(base.path), targs)
        if isinstance(node, ast.Unary) and node.op is ast.UnaryOp.DEREF:
            inner = self.type_from_expr(node.operand)
            return None if inner is None else ast.PointerType(node.span, False, inner)
        if isinstance(node, ast.Propagate):
            inner = self.type_from_expr(node.value)
            return None if inner is None else ast.OptionalType(node.span, inner)
        if isinstance(node, ast.Paren):
            return self.type_from_expr(node.inner)
        if isinstance(node, ast.TupleExpr) and not node.items:
            return ast.UnitType(node.span)
        if isinstance(node, ast.OrElse):
            ok = self.type_from_expr(node.lhs)
            err = self.type_from_expr(node.rhs)
            if ok is None or err is None:
                return None
            return ast.ResultType(node.span, ok, err)
        if isinstance(node, ast.SelfExpr):
            return ast.SelfType(node.span)
        return None

    def type_argument(self, node: Any, scope: Scope) -> Type | None:
        """One bracket item that must be a type."""
        as_type = self.type_from_expr(node)
        if as_type is None:
            self.error(diag.not_a_type(getattr(node, "span", None) or Span(0, 0, 0)))
            return None
        resolved = self.resolve_type(as_type, scope)
        if isinstance(node, ast.Expr):
            self.tag_type_denoting(node, resolved)
        return resolved

    @staticmethod
    def tag_type_denoting(node: ast.Expr, ty: Type) -> None:
        """``قايمة[نص]`` in expression position denotes a type, not a value.

        ARCHITECTURE §3.3 still wants every reachable expression to carry a
        type, so the whole subtree — the base name and each bracket item —
        takes the type it denotes.
        """
        for part in ast.walk(node):
            if isinstance(part, ast.Expr) and part.ty is None:
                part.ty = ty
                part.resolved = ty

    def names_a_generic(self, node: Any, scope: Scope, locals_: dict[str, Any] | None = None) -> bool:
        """Does ``base`` in ``base[…]`` name a generic type or function (Part 3 §7.3)?"""
        if not isinstance(node, ast.Ident):
            return False
        name = node.path[0]
        if locals_ and name in locals_:
            return False
        if len(node.path) == 1:
            if name in scope.generics:
                return False
            found = self._lookup_name(scope.module, name, None)
        else:
            module = self._module_of_path(scope.module, node.path[:-1])
            found = module.items.get(node.path[-1]) if module is not None else None
        if isinstance(found, Item) and found.kind in ("type", "fn"):
            return bool(getattr(found.decl, "generics", []))
        return False

    # ------------------------------------------------------------------ #
    # 5. Constant folding (Part 4 §14)                                    #
    # ------------------------------------------------------------------ #

    def const_int(self, node: ast.Expr, scope: Scope, expected: Type | None = None) -> int | None:
        """Fold ``node`` to an integer (an array length, a tag value, a count)."""
        value = self.fold(node, scope, expected)
        if isinstance(value, ConstInt):
            return value.value
        if isinstance(value, ConstChar):
            return value.value
        if value is not None:
            self.error(diag.not_constant(node.span))
        return None

    def item_const(self, item: Item) -> ConstValue | None:
        """The folded value of a ``ثابت``, memoized, with cycle detection."""
        key = id(item.decl)
        found = self.const_values.get(key)
        if found is not None:
            return found
        if item in self._folding:
            names = [self.spelling(i.name, i.span) for i in self._folding] + [
                self.spelling(item.name, item.span)
            ]
            self.error(diag.const_cycle(names, item.span))
            return None
        self._folding.append(item)
        try:
            decl = item.decl
            scope = Scope(item.module)
            expected = self.resolve_type(decl.type, scope) if decl.type is not None else None
            value = self.fold(decl.value, scope, expected)
            if value is None:
                return None
            value = self.materialize_const(value, expected, decl.value.span)
            decl.value.ty = value.ty
        finally:
            self._folding.pop()
        self.const_values[key] = value
        return value

    def item_global(self, item: Item) -> GlobalVar | None:
        """The :class:`ain.program.GlobalVar` of a top-level ``خلي``/``حط``."""
        key = id(item.decl)
        found = self.global_vars.get(key)
        if found is not None:
            return found
        decl: ast.GlobalDecl = item.decl
        scope = Scope(item.module)
        declared = self.resolve_type(decl.type, scope) if decl.type is not None else None
        symbol = types.mangle(item.module.path, item.name)

        if item.kind == "extern-global":
            ty = declared if declared is not None else types.UNIT
            var = GlobalVar(
                symbol=symbol,
                module=item.module.path,
                name=item.name,
                ty=ty,
                is_mut=True,
                dll=item.dll or "",
                link_name=self._link_name(decl.attrs, item.name),
                span=decl.name_span,
            )
            self.global_vars[key] = var
            self.program.globals.append(var)
            return var

        if item in self._folding:
            names = [self.spelling(i.name, i.span) for i in self._folding] + [
                self.spelling(item.name, item.span)
            ]
            self.error(diag.const_cycle(names, item.span))
            return None
        self._folding.append(item)
        try:
            value = None
            if decl.value is not None:
                value = self.fold(decl.value, scope, declared)
            if value is None:
                value = ConstZero(declared if declared is not None else types.UNIT)
            else:
                value = self.materialize_const(value, declared, decl.value.span)
                decl.value.ty = value.ty
        finally:
            self._folding.pop()
        ty = declared if declared is not None else value.ty
        if declared is not None:
            value.ty = declared
        align = None
        attr = ast.find_attr(decl.attrs, ATTR_ALIGN)
        if attr is not None:
            align = attr.arg_int(0)
        var = GlobalVar(
            symbol=symbol,
            module=item.module.path,
            name=item.name,
            ty=ty,
            init=value,
            is_mut=decl.is_mut,
            section=".data" if decl.is_mut else ".rdata",
            span=decl.name_span,
        )
        self.global_vars[key] = var
        # Part 4 §18 ruling 1: only ``عام(قراءة)`` restricts writes to the
        # declaring module; a plain ``عام حط`` is writable everywhere.  The
        # visibility itself is not in the shared model, so it stays here.
        self.global_read_only[id(var)] = item.vis is ast.Visibility.READ_ONLY
        self.program.globals.append(var)
        return var

    def materialize_const(
        self, value: ConstValue, expected: Type | None, span: Span
    ) -> ConstValue:
        """Give an untyped constant its final type and range-check it."""
        if expected is not None and not types.is_untyped(expected):
            if types.is_untyped(value.ty):
                if not self.const_fits(value, expected, span):
                    return value
                value.ty = expected
            return value
        if types.is_untyped(value.ty):
            target = types.default_type(value.ty)
            self.const_fits(value, target, span)
            value.ty = target
        return value

    def const_fits(self, value: ConstValue, target: Type, span: Span) -> bool:
        if isinstance(value, ConstInt) and isinstance(target, types.IntType):
            if not target.fits(value.value):
                self.error(
                    diag.literal_out_of_range(
                        self.spelling(str(value.value), span), target.key(), span
                    )
                )
                return False
            return True
        if isinstance(value, ConstInt) and isinstance(target, types.FloatType):
            return True
        if isinstance(value, ConstFloat) and isinstance(target, types.FloatType):
            return True
        if types.is_untyped(value.ty):
            self.error(diag.cannot_convert(value.ty.key(), target.key(), span))
            return False
        return True

    def fold(self, node: ast.Expr, scope: Scope, expected: Type | None) -> ConstValue | None:
        """Evaluate a constant expression (Part 4 §14); ``None`` when it is not one."""
        value = self._fold(node, scope, expected)
        if value is not None:
            node.ty = value.ty
        return value

    def _fold(self, node: ast.Expr, scope: Scope, expected: Type | None) -> ConstValue | None:
        want = expected
        if isinstance(node, ast.Paren):
            return self._fold(node.inner, scope, expected)
        if isinstance(node, ast.IntLit):
            ty: Type = types.UNTYPED_INT
            if isinstance(want, (types.IntType, types.FloatType)):
                ty = want
            if isinstance(ty, types.FloatType):
                return ConstFloat(ty, float(node.value))
            result = ConstInt(ty, node.value)
            if isinstance(ty, types.IntType):
                self.const_fits(result, ty, node.span)
            return result
        if isinstance(node, ast.FloatLit):
            ty = want if isinstance(want, types.FloatType) else types.UNTYPED_FLOAT
            return ConstFloat(ty, node.value)
        if isinstance(node, ast.BoolLit):
            return ConstBool(types.BOOL, node.value)
        if isinstance(node, ast.CharLit):
            return ConstChar(types.CHAR, ord(node.value[0]) if node.value else 0)
        if isinstance(node, ast.ByteLit):
            return ConstInt(types.U8, node.value)
        if isinstance(node, ast.StringLit):
            data = node.value.encode("utf-8")
            return ConstStr(types.STR, self.program.strings.intern(node.value), len(data))
        if isinstance(node, ast.CStringLit):
            string_id = self.program.strings.intern_bytes(node.value, True)
            return ConstBytes(types.PointerType(True, types.U8), string_id)
        if isinstance(node, ast.ByteStringLit):
            string_id = self.program.strings.intern_bytes(node.value)
            return ConstStr(
                types.SliceType(True, types.U8), string_id, len(node.value)
            )
        if isinstance(node, ast.NoneLit):
            if isinstance(want, types.OptionalType):
                return ConstNone(want)
            self.error(diag.cannot_infer("نوع «مفيش»", node.span))
            return None
        if isinstance(node, ast.Unary):
            return self._fold_unary(node, scope, expected)
        if isinstance(node, ast.Binary):
            return self._fold_binary(node, scope, expected)
        if isinstance(node, ast.Cast):
            target = self.resolve_type(node.type, scope)
            inner = self._fold(node.value, scope, None)
            if inner is None:
                return None
            inner = self.materialize_const(inner, None, node.value.span)
            return self._fold_cast(inner, target, node.span)
        if isinstance(node, ast.Intrinsic):
            return self._fold_intrinsic(node, scope, expected)
        if isinstance(node, ast.Ident):
            return self._fold_ident(node, scope, expected)
        if isinstance(node, ast.ArrayLit):
            return self._fold_array(node, scope, expected)
        if isinstance(node, ast.ArrayRepeat):
            return self._fold_repeat(node, scope, expected)
        if isinstance(node, ast.StructLit):
            return self._fold_struct(node, scope, expected)
        if isinstance(node, ast.Call):
            return self._fold_call(node, scope, expected)
        self.error(diag.not_constant(node.span))
        return None

    def _fold_unary(self, node: ast.Unary, scope: Scope, expected: Type | None) -> ConstValue | None:
        inner = self._fold(node.operand, scope, expected)
        if inner is None:
            return None
        if node.op is ast.UnaryOp.NEG:
            if isinstance(inner, ConstInt):
                if isinstance(inner.ty, types.IntType) and not inner.ty.signed:
                    self.error(diag.type_mismatch("عدد بإشارة", inner.ty.key(), node.span))
                    return None
                return ConstInt(inner.ty, -inner.value)
            if isinstance(inner, ConstFloat):
                return ConstFloat(inner.ty, -inner.value)
        elif node.op is ast.UnaryOp.BIT_NOT:
            if isinstance(inner, ConstInt):
                ty = inner.ty if isinstance(inner.ty, types.IntType) else types.S64
                return ConstInt(inner.ty, self._wrap(~inner.value, ty))
        elif node.op is ast.UnaryOp.NOT:
            if isinstance(inner, ConstBool):
                return ConstBool(types.BOOL, not inner.value)
        self.error(diag.not_constant(node.span))
        return None

    @staticmethod
    def _wrap(value: int, ty: types.IntType) -> int:
        bits = ty.bits
        value &= (1 << bits) - 1
        if ty.signed and value >= 1 << (bits - 1):
            value -= 1 << bits
        return value

    def _fold_binary(self, node: ast.Binary, scope: Scope, expected: Type | None) -> ConstValue | None:
        op = node.op
        hint = expected if op not in _COMPARISONS and op not in _LOGICALS else None
        left = self._fold(node.left, scope, hint)
        right = self._fold(node.right, scope, hint if op not in _SHIFTS else None)
        if left is None or right is None:
            return None
        if op in _LOGICALS:
            if isinstance(left, ConstBool) and isinstance(right, ConstBool):
                out = left.value and right.value if op is ast.BinaryOp.AND else left.value or right.value
                return ConstBool(types.BOOL, out)
            self.error(diag.not_constant(node.span))
            return None
        if isinstance(left, ConstStr) or isinstance(right, ConstStr):
            self.error(diag.not_constant(node.span))
            return None
        ty = left.ty if not types.is_untyped(left.ty) else right.ty
        if op in _COMPARISONS:
            a, b = _numeric(left), _numeric(right)
            if a is None or b is None:
                self.error(diag.not_constant(node.span))
                return None
            return ConstBool(types.BOOL, _compare(op, a, b))
        a, b = _numeric(left), _numeric(right)
        if a is None or b is None:
            self.error(diag.not_constant(node.span))
            return None
        if isinstance(a, float) or isinstance(b, float):
            if op in _INT_ONLY:
                self.error(diag.not_constant(node.span))
                return None
            try:
                out_f = _arith_float(op, float(a), float(b))
            except ZeroDivisionError:
                self.error(diag.not_constant(node.span))
                return None
            return ConstFloat(ty if isinstance(ty, types.FloatType) else types.UNTYPED_FLOAT, out_f)
        try:
            out_i = _arith_int(op, int(a), int(b))
        except ZeroDivisionError:
            self.error(diag.not_constant(node.span))
            return None
        if out_i is None:
            self.error(diag.not_constant(node.span))
            return None
        if isinstance(ty, types.IntType):
            if op in _WRAPPING:
                out_i = self._wrap(out_i, ty)
            elif not ty.fits(out_i):
                self.error(
                    diag.literal_out_of_range(str(out_i), ty.key(), node.span)
                )
        return ConstInt(ty, out_i)

    def _fold_cast(self, value: ConstValue, target: Type, span: Span) -> ConstValue | None:
        if isinstance(target, types.IntType):
            if isinstance(value, (ConstInt, ConstChar)):
                return ConstInt(target, self._wrap(value.value, target))
            if isinstance(value, ConstFloat):
                return ConstInt(target, self._wrap(int(value.value), target))
            if isinstance(value, ConstBool):
                return ConstInt(target, 1 if value.value else 0)
        if isinstance(target, types.FloatType):
            if isinstance(value, ConstInt):
                return ConstFloat(target, float(value.value))
            if isinstance(value, ConstFloat):
                return ConstFloat(target, value.value)
        if isinstance(target, types.CharType) and isinstance(value, ConstInt):
            if 0 <= value.value <= 0x10FFFF and not 0xD800 <= value.value <= 0xDFFF:
                return ConstChar(types.CHAR, value.value)
            self.error(diag.literal_out_of_range(str(value.value), "حرف", span))
            return None
        self.error(diag.not_constant(span))
        return None

    def _fold_intrinsic(
        self, node: ast.Intrinsic, scope: Scope, expected: Type | None
    ) -> ConstValue | None:
        if node.name in (SIZE_OF, ALIGN_OF):
            if len(node.args) != 1:
                self.error(diag.wrong_arg_count(node.name, 1, len(node.args), node.span))
                return None
            ty = self.type_argument(node.args[0].value, scope)
            if ty is None:
                return None
            try:
                size, align = types.layout(ty)
            except ValueError:
                self.error(diag.not_constant(node.span))
                return None
            return ConstInt(types.USIZE, size if node.name == SIZE_OF else align)
        if node.name == OFFSET_OF:
            if len(node.args) != 2:
                self.error(diag.wrong_arg_count(node.name, 2, len(node.args), node.span))
                return None
            ty = self.type_argument(node.args[0].value, scope)
            member = node.args[1].value
            name = member.path[-1] if isinstance(member, ast.Ident) else ""
            if isinstance(ty, types.StructType):
                info = ty.field_named(name)
                if info is None:
                    self.error(
                        diag.unknown_field(
                            ty.key(), name, member.span, [f.name for f in ty.fields]
                        )
                    )
                    return None
                # the field *name* is not a value; give it the field's own type
                # so no reachable expression is left without one (§3.3)
                member.ty = info.type
                member.resolved = FieldRef(info, ty)
                return ConstInt(types.USIZE, info.offset)
            self.error(diag.not_a_type(node.args[0].value.span))
            return None
        if node.name == UNINIT:
            return ConstUndef(expected if expected is not None else types.UNIT)
        self.error(diag.not_constant(node.span))
        return None

    def _fold_ident(self, node: ast.Ident, scope: Scope, expected: Type | None) -> ConstValue | None:
        info = scope.module
        if len(node.path) == 1:
            found = self._lookup_name(info, node.path[0], node.span)
        else:
            module = self._module_of_path(info, node.path[:-1])
            found = module.items.get(node.path[-1]) if module is not None else None
            if found is None:
                # a union variant, written النوع.الحالة
                head = self._lookup_name(info, node.path[0], node.span)
                if isinstance(head, Item) and head.kind == "type":
                    union = self.instantiate_type(head, (), node.span)
                    return self._fold_variant(union, node.path[-1], [], node, scope)
        if isinstance(found, Item):
            if not self.visible(found, info, node.span):
                return None
            if found.kind == "const":
                value = self.item_const(found)
                node.resolved = ConstRef(value) if value is not None else None
                return copy.copy(value) if value is not None else None
            if found.kind == "fn":
                instance = self.instantiate_fn_item(found, (), node.span)
                if instance is None:
                    return None
                node.resolved = FnRef(instance)
                return ConstFnPtr(types.FnPtrType(instance.sig), instance.symbol)
            if found.kind == "type":
                self.error(diag.not_constant(node.span))
                return None
        if isinstance(found, Item) and found.kind == "global":
            self.error(diag.not_constant(node.span))
            return None
        self.error(
            diag.unknown_identifier(
                self.spelling(node.name, node.span), node.span, self._name_pool(info)
            )
        )
        return None

    def _fold_variant(
        self,
        union: Type,
        name: str,
        payload: list[ConstValue],
        node: ast.Expr,
        scope: Scope,
    ) -> ConstValue | None:
        if not isinstance(union, types.UnionType):
            self.error(diag.not_constant(node.span))
            return None
        info = union.variant_named(name)
        if info is None:
            self.error(
                diag.unknown_variant(
                    union.key(), name, node.span, [v.name for v in union.variants]
                )
            )
            return None
        node.resolved = VariantRef(union, info)
        return ConstUnion(union, info.tag, info.name, payload)

    def _fold_array(self, node: ast.ArrayLit, scope: Scope, expected: Type | None) -> ConstValue | None:
        elem = expected.elem if isinstance(expected, types.ArrayType) else None
        items: list[ConstValue] = []
        for item in node.items:
            value = self._fold(item, scope, elem)
            if value is None:
                return None
            items.append(value)
        if elem is None:
            if not items:
                self.error(diag.cannot_infer("نوع المصفوفة", node.span))
                return None
            elem = types.default_type(items[0].ty)
        items = [self.materialize_const(v, elem, node.span) for v in items]
        return ConstArray(types.ArrayType(len(items), elem), items)

    def _fold_repeat(self, node: ast.ArrayRepeat, scope: Scope, expected: Type | None) -> ConstValue | None:
        elem = expected.elem if isinstance(expected, types.ArrayType) else None
        count = self.const_int(node.count, Scope(scope.module, scope.generics, scope.self_type), types.USIZE)
        value = self._fold(node.value, scope, elem)
        if value is None or count is None or count < 0:
            return None
        if elem is None:
            elem = types.default_type(value.ty)
        value = self.materialize_const(value, elem, node.value.span)
        return ConstArray(types.ArrayType(count, elem), [copy.deepcopy(value) for _ in range(count)])

    def _fold_struct(self, node: ast.StructLit, scope: Scope, expected: Type | None) -> ConstValue | None:
        ty = self._struct_lit_type(node, scope, expected)
        if not isinstance(ty, types.StructType):
            self.error(diag.not_constant(node.span))
            return None
        node.resolved = ty
        given = {f.name: f for f in node.fields}
        values: list[ConstValue] = []
        missing: list[str] = []
        for info in ty.fields:
            written = given.pop(info.name, None)
            if written is not None:
                value = self._fold(written.value, scope, info.type)
            elif info.default is not None:
                value = self._fold(info.default, Scope(scope.module, scope.generics, ty), info.type)
            else:
                missing.append(info.name)
                continue
            if value is None:
                return None
            values.append(self.materialize_const(value, info.type, node.span))
        for extra in given.values():
            self.error(
                diag.unknown_field(
                    ty.key(), extra.name, extra.name_span, [f.name for f in ty.fields]
                )
            )
        if missing:
            self.error(diag.missing_field(ty.key(), missing, node.span))
            return None
        return ConstStruct(ty, values)

    def _fold_call(self, node: ast.Call, scope: Scope, expected: Type | None) -> ConstValue | None:
        callee = node.callee
        if isinstance(callee, ast.Ident) and len(callee.path) >= 2:
            head = self._lookup_name(scope.module, callee.path[0], callee.span)
            if isinstance(head, Item) and head.kind == "type":
                union = self.instantiate_type(head, (), callee.span)
                if isinstance(union, types.UnionType):
                    info = union.variant_named(callee.path[-1])
                    if info is not None:
                        payload: list[ConstValue] = []
                        for argument, field_info in zip(node.args, info.fields):
                            value = self._fold(argument.value, scope, field_info.type)
                            if value is None:
                                return None
                            payload.append(
                                self.materialize_const(value, field_info.type, argument.span)
                            )
                        return self._fold_variant(union, info.name, payload, node, scope)
        self.error(diag.not_constant(node.span))
        return None

    def _struct_lit_type(self, node: ast.StructLit, scope: Scope, expected: Type | None) -> Type | None:
        if node.path is None:
            if scope.self_type is not None:
                return scope.self_type
            if expected is not None:
                return expected
            self.error(diag.cannot_infer("نوع «ده»", node.span))
            return None
        as_type = self.type_from_expr(node.path)
        if as_type is None:
            self.error(diag.not_a_type(node.path.span))
            return None
        return self.resolve_type(as_type, scope)

    # ------------------------------------------------------------------ #
    # 6. Signatures, instances and monomorphization (ARCHITECTURE §5)     #
    # ------------------------------------------------------------------ #

    def _link_name(self, attrs: list[ast.Attribute], fallback: str) -> str:
        attr = ast.find_attr(attrs, ATTR_NAME)
        if attr is not None:
            written = attr.arg_str(0)
            if written:
                return written
        return fallback

    def resolve_signature(
        self, decl: ast.FnDecl, scope: Scope, receiver_ty: Type | None
    ) -> tuple[types.FnType, list[LocalSlot]]:
        """The declared signature, receiver first, as slots the frame will hold."""
        slots: list[LocalSlot] = []
        params: list[Type] = []
        if receiver_ty is not None:
            slots.append(
                LocalSlot(
                    index=0,
                    name="ده",
                    ty=receiver_ty,
                    is_param=True,
                    is_mut=decl.receiver is ast.Receiver.MUT_VALUE,
                    is_receiver=True,
                    span=decl.receiver_span,
                )
            )
            params.append(receiver_ty)
        for param in decl.params:
            if param.default is not None:
                self.error(diag.not_in_subset("القيم الافتراضية للمعاملات", param.default.span))
            ty = self.resolve_type(param.type, scope)
            slots.append(
                LocalSlot(
                    index=len(slots),
                    name=param.name,
                    ty=ty,
                    is_param=True,
                    is_mut=param.is_mut,
                    span=param.name_span,
                )
            )
            params.append(ty)
        ret = self.resolve_type(decl.ret_type, scope) if decl.ret_type is not None else types.UNIT
        convention = "عين"
        attr = ast.find_attr(decl.attrs, ATTR_CALLCONV)
        if attr is not None and attr.arg_name(0) == LAYOUT_C:
            convention = "سي"
        sig = types.FnType(
            tuple(params), ret, decl.is_variadic, convention, decl.is_unsafe
        )
        return sig, slots

    def extern_fn(self, item: Item) -> ExternFn | None:
        """The :class:`ain.program.ExternFn` of a ``بره`` item, created once."""
        symbol = types.mangle(item.module.path, item.name)
        found = self.instances.get(symbol)
        if isinstance(found, ExternFn):
            return found
        decl: ast.FnDecl = item.decl
        scope = Scope(item.module)
        sig, _slots = self.resolve_signature(decl, scope, None)
        for position, ty in enumerate(sig.params):
            if not types.is_ffi_safe(ty):
                span = decl.params[position].type.span if position < len(decl.params) else decl.name_span
                self.error(diag.ffi_unsafe_type(ty.key(), span))
        if sig.ret is not types.UNIT and not types.is_ffi_safe(sig.ret):
            self.error(
                diag.ffi_unsafe_type(
                    sig.ret.key(), decl.ret_type.span if decl.ret_type else decl.name_span
                )
            )
        extern = ExternFn(
            symbol=symbol,
            dll=item.dll or "",
            link_name=self._link_name(decl.attrs, item.name),
            sig=sig,
            is_safe=ast.has_attr(decl.attrs, ATTR_SAFE),
            no_return=ast.has_attr(decl.attrs, ATTR_NORETURN),
            decl=decl,
            span=decl.name_span,
        )
        self.instances[symbol] = extern
        self.program.externs.append(extern)
        return extern

    def instantiate_fn_item(
        self, item: Item, targs: tuple[Type, ...], span: Span
    ) -> Any:
        """A free function (``item.kind == "fn"``) or a ``بره`` item as a callable."""
        if item.kind == "extern-fn":
            if targs:
                self.error(diag.not_generic(self.spelling(item.name, span), span))
            return self.extern_fn(item)
        decl: ast.FnDecl = item.decl
        return self.instantiate(
            decl,
            item.module,
            qualname=item.name,
            targs=targs,
            span=span,
        )

    def instantiate(
        self,
        decl: ast.FnDecl,
        module: ModuleInfo,
        *,
        qualname: str,
        targs: tuple[Type, ...] = (),
        outer: dict[str, Type] | None = None,
        self_type: Type | None = None,
        span: Span | None = None,
    ) -> FnInstance | None:
        """ARCHITECTURE §5: one concrete copy per instantiation, deduplicated."""
        generics = list(decl.generics)
        for gparam in generics:
            if gparam.bounds:
                self.error(diag.stage1_feature("الحدود على الأنواع العامة", gparam.span))
        where = span or decl.name_span
        if len(targs) != len(generics):
            self.error(
                diag.wrong_type_arg_count(
                    self.spelling(decl.name, decl.name_span), len(generics), len(targs), where
                )
            )
            return None
        subst: dict[str, Type] = dict(outer or {})
        subst.update({g.name: a for g, a in zip(generics, targs)})
        all_args = tuple(subst[g.name] for g in generics) if generics else ()
        outer_args = tuple((outer or {}).values())
        symbol = types.mangle(module.path, qualname, outer_args + all_args)
        found = self.instances.get(symbol)
        if isinstance(found, FnInstance):
            return found
        label = self.spelling(decl.name, decl.name_span)
        if all_args or outer_args:
            label += f"[{len(outer_args) + len(all_args)}]"
        if not self._depth_ok(symbol, where, label):
            return None

        scope = Scope(module, dict(subst), self_type)
        receiver_ty: Type | None = None
        if decl.receiver is not ast.Receiver.NONE:
            if self_type is None:
                self.error(diag.unknown_identifier("ده", decl.receiver_span or decl.name_span))
                return None
            receiver_ty = (
                types.RefType(False, self_type)
                if decl.receiver is ast.Receiver.REF
                else self_type
            )
        sig, slots = self.resolve_signature(decl, scope, receiver_ty)

        is_builtin = ast.has_attr(decl.attrs, ATTR_BUILTIN)
        body = decl.body
        if body is None and not is_builtin:
            # Part 6 §2.9: a body-less declaration is a ``بره`` item or a
            # ``@مدمج`` one inside the shipped library, and nothing else.
            self.error(diag.not_in_subset("دالة من غير جسم", decl.name_span))
            return None
        if body is not None and (all_args or outer_args):
            body = copy.deepcopy(body)

        instance = FnInstance(
            symbol=symbol,
            module=module.path,
            name=decl.name,
            sig=sig,
            decl=decl,
            type_args=outer_args + all_args,
            params=slots,
            locals=list(slots),
            body=body,
            is_unsafe=decl.is_unsafe,
            no_return=ast.has_attr(decl.attrs, ATTR_NORETURN),
            unchecked_arith=ast.has_attr(decl.attrs, ATTR_UNCHECKED),
            is_builtin=is_builtin,
            span=decl.name_span,
        )
        export = ast.find_attr(decl.attrs, ATTR_EXPORT)
        if export is not None and self.freestanding:
            instance.is_export = True
            instance.export_name = self._link_name(decl.attrs, decl.name)
        if self.pending_blame is not None:
            self.blame_of.setdefault(symbol, self.pending_blame)
        self.instances[symbol] = instance
        self.program.functions.append(instance)
        if body is not None:
            self.queue.append((instance, scope))
        return instance

    def _depth_ok(self, symbol: str, where: Span | None, label: str = "") -> bool:
        """Part 4 §8: at most 64 nested instantiations; the diagnostic prints the chain.

        The chain is printed as readable ``اسم[عدد]`` labels, never as mangled
        symbols: a self-nesting generic mangles to hundreds of characters per
        link and the message becomes unreadable.
        """
        parent = self.current.symbol if self.current is not None else ""
        depth = (self.depth_of.get(parent, 0) + 1) if parent else 0
        self.depth_of[symbol] = depth
        self.label_of[symbol] = label or symbol
        if parent:
            self.parent_of[symbol] = parent
        if depth <= MAX_INSTANTIATION_DEPTH:
            return True
        chain: list[str] = [self.label_of.get(symbol, symbol)]
        walk = symbol
        while len(chain) < 6:
            walk = self.parent_of.get(walk, "")
            if not walk:
                break
            chain.append(self.label_of.get(walk, walk))
        self.error(diag.instantiation_too_deep(list(reversed(chain)), where))
        return False

    def method_of(self, ty: Type, name: str) -> MethodInfo | None:
        """Look a method up by the receiver's type, not by an import (README §6.3)."""
        table = self.methods.get(self.base_key(ty))
        return table.get(name) if table is not None else None

    def methods_of(self, ty: Type) -> list[str]:
        table = self.methods.get(self.base_key(ty))
        return sorted(table) if table else []

    @staticmethod
    def base_key(ty: Type) -> str:
        """The method-table key of a type: its nominal name without arguments."""
        if isinstance(ty, (types.StructType, types.UnionType)):
            return f"{ty.module}.{ty.name}" if ty.module else ty.name
        return ty.key()

    def instantiate_method(
        self, method: MethodInfo, owner: Type, targs: tuple[Type, ...], span: Span
    ) -> FnInstance | None:
        """A ``طبّق`` member, with the owner's arguments bound to the impl generics."""
        outer: dict[str, Type] = {}
        owner_args = owner.targs if isinstance(owner, (types.StructType, types.UnionType)) else ()
        for gparam in method.impl.generics:
            position = method.targ_index.get(gparam.name)
            if position is not None and position < len(owner_args):
                outer[gparam.name] = owner_args[position]
        simple = owner.name if isinstance(owner, (types.StructType, types.UnionType)) else owner.key()
        return self.instantiate(
            method.decl,
            method.module,
            qualname=f"{simple}.{method.name}",
            targs=targs,
            outer=outer,
            self_type=owner,
            span=span,
        )

    # ------------------------------------------------------------------ #
    # 7. Entry point and the run loop                                     #
    # ------------------------------------------------------------------ #

    def run(self) -> Program:
        entry_item = self._find_entry()
        if entry_item is not None:
            instance = self.instantiate_fn_item(entry_item, (), entry_item.span)
            if isinstance(instance, FnInstance):
                instance.is_entry = True
                self.program.entry = instance
                self._entry_kind(entry_item, instance)
        self._drain()
        # Everything reachable from the entry point.  The next pass exists only
        # to produce diagnostics, so *nothing* it adds may survive: not the dead
        # functions themselves, and not the globals, strings, types or traps
        # their bodies drag in.  Restoring only ``functions`` left globals
        # holding ``ConstFnPtr``s to functions that had just been dropped, and
        # the link then failed on undefined symbols.
        keep_functions = list(self.program.functions)
        keep_globals = list(self.program.globals)
        keep_types = list(self.program.types)
        strings = self.program.strings.snapshot()
        traps = self.program.traps.snapshot()
        self._check_unreached()
        self.program.functions[:] = keep_functions
        self.program.globals[:] = keep_globals
        self.program.types[:] = keep_types
        self.program.strings.restore(strings)
        self.program.traps.restore(traps)
        # ``externs`` is deliberately NOT rewound.  A ``بره`` declaration is
        # cached in ``self.instances`` the first time it is used, so dropping it
        # from the list leaves the cache claiming it is present and the import
        # never comes back — which cost the entry stub its ``WriteFile``.  An
        # unused import is a spare entry in the import table, nothing worse.
        self._runtime_imports()
        return self.program

    def _check_unreached(self) -> None:
        """Type-check every ordinary function nothing happened to call.

        ``run`` walks outward from the entry point, which is what
        monomorphization needs: a generic body only means something once its
        type arguments are known.  But it also meant a *non-generic* function
        that no reachable code called was never checked at all, so a module
        full of type errors compiled clean as long as nobody used it.  That is
        how 14k lines of stage-1 عين were written against a checker that had
        never looked at most of them.

        So: after the reachable set is drained, instantiate every remaining
        non-generic free function once, with no type arguments, and drain
        again.  Generic functions are still skipped — there is nothing to
        check them *at* — and so are ``بره`` declarations, which have no body.

        Checking is not emitting: ``run`` restores the reachable function
        list afterwards, so a function nobody calls is still diagnosed and
        still left out of the image.
        """
        pending: list[Item] = []
        for info in self.modules:
            for item in info.items.values():
                if item.kind != "fn":
                    continue
                decl = item.decl
                if getattr(decl, "generics", None):
                    continue
                if decl.body is None:
                    continue
                # ``instantiate`` already deduplicates on the mangled symbol,
                # so calling it for an already-checked function is a no-op.
                pending.append(item)
        for item in pending:
            self.instantiate_fn_item(item, (), item.span)
            self._drain()

    def _drain(self) -> None:
        guard = 0
        while self.queue:
            guard += 1
            if guard > 100_000:  # pragma: no cover - a runaway instantiation
                self.error(diag.cannot_infer("عمق التخصيص", None))
                break
            instance, scope = self.queue.pop(0)
            previous = self.current
            self.current = instance
            try:
                Body(self, instance, scope).run()
            finally:
                self.current = previous

    def root_module(self) -> ModuleInfo | None:
        """Part 4 §19: the module the entry point must live in."""
        if self.root_path is not None:
            return self.by_path.get(self.root_path)
        for info in self.modules:
            if not info.is_library:
                return info
        return None

    def _find_entry(self) -> Item | None:
        found: list[Item] = []
        for info in self.modules:
            if info.is_library:
                continue
            item = info.items.get(self.entry_name)
            if item is not None and item.kind == "fn":
                found.append(item)
        if self.freestanding:
            return found[0] if found else None
        if not found:
            self.error(diag.missing_entry_point())
            return None
        root = self.root_module()
        if root is not None and self.root_path is not None:
            inside = [item for item in found if item.module is root]
            for stray in found:
                if stray.module is not root:
                    self.error(
                        diag.entry_outside_root(
                            self.spelling(stray.name, stray.span), stray.span
                        )
                    )
            if not inside:
                return None
            found = inside
        for extra in found[1:]:
            self.error(
                diag.duplicate_declaration(
                    self.spelling(extra.name, extra.span), extra.span, found[0].span
                )
            )
        return found[0]

    def _entry_kind(self, item: Item, instance: FnInstance) -> None:
        decl: ast.FnDecl = item.decl
        where = decl.ret_type.span if decl.ret_type is not None else decl.name_span
        if decl.params:
            self.error(diag.entry_takes_no_parameters(decl.params[0].span))
        elif decl.generics:
            self.error(
                diag.entry_takes_no_parameters(decl.generics[0].span, generics=True)
            )
        ret = instance.sig.ret
        if ret == types.UNIT:
            self.program.entry_kind = EntryKind.UNIT
        elif ret == types.S32:
            self.program.entry_kind = EntryKind.EXIT_CODE
        elif isinstance(ret, types.ResultType) and ret.ok == types.UNIT:
            self.program.entry_kind = EntryKind.RESULT
            self.program.entry_error_ty = ret.err
            if not program.entry_error_ok(ret.err):
                self.error(diag.bad_entry_error_type(ret.err.key(), where))
        else:
            self.error(diag.bad_entry_signature(ret.key(), where))

    def _runtime_imports(self) -> None:
        """README §6.5: the trap routine and the entry stub need these three."""
        if self.freestanding:
            return
        windows = self.by_path.get("نظام.ويندوز")
        if windows is None:
            return
        for link_name in ("WriteFile", "IsDebuggerPresent", "ExitProcess"):
            for item in windows.items.values():
                if item.kind != "extern-fn":
                    continue
                if self._link_name(item.decl.attrs, item.name) == link_name:
                    self.extern_fn(item)
                    break


# --------------------------------------------------------------------------- #
# Operator tables and constant arithmetic                                      #
# --------------------------------------------------------------------------- #

_COMPARISONS = frozenset(
    {
        ast.BinaryOp.EQ,
        ast.BinaryOp.NE,
        ast.BinaryOp.LT,
        ast.BinaryOp.GT,
        ast.BinaryOp.LE,
        ast.BinaryOp.GE,
    }
)
_ORDERINGS = frozenset(
    {ast.BinaryOp.LT, ast.BinaryOp.GT, ast.BinaryOp.LE, ast.BinaryOp.GE}
)
_LOGICALS = frozenset({ast.BinaryOp.AND, ast.BinaryOp.OR})
_SHIFTS = frozenset({ast.BinaryOp.SHL, ast.BinaryOp.SHR})
_BITWISE = frozenset({ast.BinaryOp.BIT_AND, ast.BinaryOp.BIT_OR, ast.BinaryOp.BIT_XOR})
_WRAPPING = frozenset(
    {ast.BinaryOp.ADD_WRAP, ast.BinaryOp.SUB_WRAP, ast.BinaryOp.MUL_WRAP}
)
_SATURATING = frozenset(
    {ast.BinaryOp.ADD_SAT, ast.BinaryOp.SUB_SAT, ast.BinaryOp.MUL_SAT}
)
#: Operators that need two integers (never floats).
_INT_ONLY = _SHIFTS | _BITWISE | _WRAPPING | _SATURATING | {ast.BinaryOp.REM}
#: Operators that can trap on overflow (Part 4 §2).
_MAY_OVERFLOW = frozenset({ast.BinaryOp.ADD, ast.BinaryOp.SUB, ast.BinaryOp.MUL})

_BASE_OF_WRAP = {
    ast.BinaryOp.ADD_WRAP: ast.BinaryOp.ADD,
    ast.BinaryOp.SUB_WRAP: ast.BinaryOp.SUB,
    ast.BinaryOp.MUL_WRAP: ast.BinaryOp.MUL,
    ast.BinaryOp.ADD_SAT: ast.BinaryOp.ADD,
    ast.BinaryOp.SUB_SAT: ast.BinaryOp.SUB,
    ast.BinaryOp.MUL_SAT: ast.BinaryOp.MUL,
}


def _numeric(value: ConstValue) -> int | float | None:
    if isinstance(value, (ConstInt, ConstChar)):
        return value.value
    if isinstance(value, ConstFloat):
        return value.value
    if isinstance(value, ConstBool):
        return int(value.value)
    return None


def _compare(op: ast.BinaryOp, a: Any, b: Any) -> bool:
    if op is ast.BinaryOp.EQ:
        return a == b
    if op is ast.BinaryOp.NE:
        return a != b
    if op is ast.BinaryOp.LT:
        return a < b
    if op is ast.BinaryOp.GT:
        return a > b
    if op is ast.BinaryOp.LE:
        return a <= b
    return a >= b


def _arith_int(op: ast.BinaryOp, a: int, b: int) -> int | None:
    op = _BASE_OF_WRAP.get(op, op)
    if op is ast.BinaryOp.ADD:
        return a + b
    if op is ast.BinaryOp.SUB:
        return a - b
    if op is ast.BinaryOp.MUL:
        return a * b
    if op is ast.BinaryOp.DIV:
        if b == 0:
            raise ZeroDivisionError
        return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    if op is ast.BinaryOp.REM:
        if b == 0:
            raise ZeroDivisionError
        return a - b * (abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1))
    if op is ast.BinaryOp.SHL:
        return a << b
    if op is ast.BinaryOp.SHR:
        return a >> b
    if op is ast.BinaryOp.BIT_AND:
        return a & b
    if op is ast.BinaryOp.BIT_OR:
        return a | b
    if op is ast.BinaryOp.BIT_XOR:
        return a ^ b
    return None


def _arith_float(op: ast.BinaryOp, a: float, b: float) -> float:
    if op is ast.BinaryOp.ADD:
        return a + b
    if op is ast.BinaryOp.SUB:
        return a - b
    if op is ast.BinaryOp.MUL:
        return a * b
    if op is ast.BinaryOp.DIV:
        if b == 0.0:
            raise ZeroDivisionError
        return a / b
    raise ZeroDivisionError


#: Part 4 §3 item 2, spelled out: what widens losslessly into what.
_WIDENS: dict[str, frozenset[str]] = {}


def _build_widening() -> None:
    signed = ["ص٨", "ص١٦", "ص٣٢", "ص٦٤"]
    unsigned = ["ط٨", "ط١٦", "ط٣٢", "ط٦٤"]
    for table in (signed, unsigned):
        for index, name in enumerate(table):
            _WIDENS.setdefault(name, set()).update(table[index + 1 :])  # type: ignore[arg-type]
    for index, name in enumerate(unsigned):  # طN -> صM for M > N
        for wider in signed[index + 1 :]:
            _WIDENS.setdefault(name, set()).add(wider)  # type: ignore[union-attr]
    for name in unsigned[:3]:
        _WIDENS.setdefault(name, set()).update({"مقاس", "فرق"})  # type: ignore[union-attr]
    for name in signed[:3]:
        _WIDENS.setdefault(name, set()).add("فرق")  # type: ignore[union-attr]
    _WIDENS.setdefault("ع٣٢", set()).add("ع٦٤")  # type: ignore[union-attr]
    _WIDENS.setdefault("حرف", set()).update({"ط٣٢", "ط٦٤", "مقاس"})  # type: ignore[union-attr]
    _WIDENS.setdefault("ط٨", set()).add("حرف")  # type: ignore[union-attr]
    for key, value in list(_WIDENS.items()):
        _WIDENS[key] = frozenset(value)


_build_widening()


def widens(source: Type, target: Type) -> bool:
    """Part 4 §3 item 2: is ``source`` -> ``target`` a lossless implicit widening?"""
    return target.key() in _WIDENS.get(source.key(), frozenset())


def _bound_names(node: ast.Node) -> set[str]:
    """Every name a subtree binds: ``خلي``/``حط``/``ثابت``, ``لكل``, patterns, ``|غ|``.

    Used by the capture check of a closure literal, which has to tell a real
    capture from a body-local name that happens to shadow one (Part 6 §2.5).
    """
    names: set[str] = set()
    for part in ast.walk(node):
        if isinstance(part, ast.BindTarget) and part.name:
            names.add(part.name)
        elif isinstance(part, ast.BindingPat):
            names.add(part.name)
        elif isinstance(part, ast.CatchBinding):
            names.add(part.name)
        elif isinstance(part, ast.ConstDecl):
            names.add(part.name)
        elif isinstance(part, ast.Closure):
            names.update(p.name for p in part.params)
    return names


def _type_expr(span: Span, ty: Type) -> ast.TypeExpr:
    """A ``TypeExpr`` node that already knows what it resolves to.

    Used where the checker *synthesizes* a declaration — a closure parameter
    whose type came from the expected function-pointer type, the ``زي`` of a C
    vararg promotion.  It is its own class so that
    :meth:`Checker.resolve_type` can tell it apart from a written type
    expression, which must be re-resolved per instantiation and therefore may
    never be memoized on the node.
    """
    node = PreResolvedType(span, [ty.key()])
    node.resolved = ty
    return node


# --------------------------------------------------------------------------- #
# Exhaustiveness (Part 4 §6, §11)                                              #
# --------------------------------------------------------------------------- #


class Coverage:
    """What a ``شوف``'s unguarded arms have matched so far.

    Part 4 §11: exhaustiveness is checked for unions, optionals, results, bools
    **and ranges of integers** -- so an integer or ``حرف`` scrutinee keeps an
    interval set and ``٠..=٢٥٥`` over a ``ط٨`` is total without a wildcard.
    Everything else (``نص``, floats, structs, pointers) still needs one.  Guards
    do not count, so :meth:`add` is called only for an arm without one.
    """

    def __init__(self, ty: Type) -> None:
        self.ty = ty
        self.wildcard = False
        self.cases: set[str] = set()
        self.needed: list[str] = []
        #: merged, sorted, disjoint closed intervals, for an integer/``حرف``
        #: scrutinee only; ``full`` is that type's whole range.
        self.intervals: list[tuple[int, int]] = []
        self.full: tuple[int, int] | None = None
        #: folded case name -> the spelling to print (Part 2 §2.1)
        self.labels: dict[str, str] = {}
        if isinstance(ty, types.UnionType):
            self.needed = [v.name for v in ty.variants]
            self.labels = {v.name: v.written for v in ty.variants}
        elif isinstance(ty, types.OptionalType):
            self.needed = ["مفيش", "فيه"]
        elif isinstance(ty, types.ResultType):
            self.needed = ["تمام", "مشكلة"]
        elif isinstance(ty, types.BoolType):
            self.needed = ["صح", "غلط"]
        elif isinstance(ty, types.IntType):
            self.full = (ty.min_value, ty.max_value)
        elif isinstance(ty, types.CharType):
            self.full = (0, 0x10FFFF)

    def add(self, patterns: list[ast.Pattern]) -> None:
        for pattern in patterns:
            if self.full is not None:
                span = self.interval_of(pattern)
                if span is not None:
                    self.cover(span[0], span[1])
                    continue
            name = self.case_of(pattern)
            if name is None:
                continue
            if name == "_":
                self.wildcard = True
                if self.full is not None:
                    self.cover(self.full[0], self.full[1])
            else:
                self.cases.add(name)

    def covers_nothing_new(self, patterns: list[ast.Pattern]) -> bool:
        """Would this arm match only values an earlier arm already claimed?"""
        claimed: list[bool] = []
        for pattern in patterns:
            if self.full is not None:
                span = self.interval_of(pattern)
                if span is not None:
                    claimed.append(self.contains(span[0], span[1]))
                    continue
            name = self.case_of(pattern)
            if name is None or name == "_":
                return False
            claimed.append(name in self.cases)
        return bool(claimed) and all(claimed)

    # -- the interval set (integers and ``حرف``) ---------------------------- #

    @staticmethod
    def literal_value(node: ast.Expr, negated: bool) -> int | None:
        while isinstance(node, ast.Paren):
            node = node.inner
        if isinstance(node, (ast.IntLit, ast.ByteLit)):
            return -node.value if negated else node.value
        if isinstance(node, ast.CharLit):
            return ord(node.value[0]) if node.value else 0
        return None

    def interval_of(self, pattern: ast.Pattern) -> tuple[int, int] | None:
        """The closed interval a literal or range pattern matches, if it is one."""
        if isinstance(pattern, ast.LiteralPat):
            value = self.literal_value(pattern.value, pattern.negated)
            return None if value is None else (value, value)
        if isinstance(pattern, ast.RangePat):
            low = self.literal_value(pattern.low, pattern.low_negated)
            high = self.literal_value(pattern.high, pattern.high_negated)
            if low is None or high is None:
                return None
            if not pattern.inclusive:
                high -= 1
            return None if high < low else (low, high)
        return None

    def cover(self, low: int, high: int) -> None:
        merged: list[tuple[int, int]] = []
        for start, end in sorted(self.intervals + [(low, high)]):
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        self.intervals = merged

    def contains(self, low: int, high: int) -> bool:
        return any(start <= low and high <= end for start, end in self.intervals)

    def case_of(self, pattern: ast.Pattern) -> str | None:
        """Which case an *irrefutable* pattern covers, or ``None`` for a refutable one."""
        if isinstance(pattern, ast.WildcardPat):
            return "_"
        if isinstance(pattern, ast.BindingPat):
            if isinstance(pattern.resolved, VariantRef):
                return pattern.resolved.info.name
            if isinstance(pattern.resolved, types.VariantInfo):
                return pattern.resolved.name
            return "_"
        if isinstance(pattern, ast.NonePat):
            return "مفيش"
        if isinstance(pattern, ast.SomePat):
            return "فيه" if self.irrefutable(pattern.inner) else None
        if isinstance(pattern, ast.LiteralPat):
            if isinstance(pattern.value, ast.BoolLit):
                return "صح" if pattern.value.value else "غلط"
            return None
        if isinstance(pattern, ast.VariantPat):
            if not all(self.irrefutable(f.pattern) for f in pattern.fields):
                return None
            if isinstance(pattern.resolved, VariantRef):
                return pattern.resolved.info.name
            if isinstance(pattern.resolved, types.VariantInfo):
                return pattern.resolved.name
            return None
        return None

    def irrefutable(self, pattern: ast.Pattern) -> bool:
        """Does this sub-pattern accept every value of its type?"""
        if isinstance(pattern, ast.WildcardPat):
            return True
        return isinstance(pattern, ast.BindingPat) and not isinstance(
            pattern.resolved, (VariantRef, types.VariantInfo)
        )

    def complete(self) -> bool:
        if self.wildcard:
            return True
        if self.full is not None:
            return self.contains(self.full[0], self.full[1])
        return bool(self.needed) and all(name in self.cases for name in self.needed)

    def missing(self) -> list[str]:
        """The cases still to cover, printed as the programmer spelled them."""
        if self.complete():
            return []
        if not self.needed:
            return ["_"]
        return [
            self.labels.get(name, name)
            for name in self.needed
            if name not in self.cases
        ]


# --------------------------------------------------------------------------- #
# One function body                                                            #
# --------------------------------------------------------------------------- #


@dataclass
class LoopFrame:
    label: str | None
    can_break_with_value: bool
    result: Type | None = None
    #: every ``اخرج قيمة`` of this ``لف``, so an untyped literal can adopt the
    #: loop's settled type once the body has been walked (Part 4 §1.4).
    values: list[Any] = field(default_factory=list)
    #: the definite-assignment set at each ``اخرج`` that leaves this loop.  A
    #: ``لف`` exits only through one of them, so their intersection is what
    #: survives the loop (Part 4 §1.3); every other loop form may run zero
    #: times, so nothing its body wrote survives.
    break_assigned: list[set[int]] = field(default_factory=list)
    #: the first ``اخرج`` with no value: a ``لف`` that must yield a value has a
    #: path without one (the function used to return whatever was in x0).
    bare_break: Any = None


class Body:
    """Checks one :class:`ain.program.FnInstance` body (ARCHITECTURE §3.3 step 5).

    Inference is local, bidirectional and one forward pass (Part 4 §1.4): an
    expression is checked *against* an expected type when there is one and
    infers bottom-up otherwise, and an untyped literal adopts the type its
    context demands.
    """

    def __init__(self, checker: Checker, instance: FnInstance, scope: Scope) -> None:
        self.c = checker
        self.fn = instance
        self.scope = scope
        self.ret = instance.sig.ret
        self.scopes: list[dict[str, LocalSlot]] = [{}]
        self.assigned: set[int] = set()
        self.loops: list[LoopFrame] = []
        self.unsafe = 1 if instance.is_unsafe else 0
        self.unchecked = 1 if instance.unchecked_arith else 0
        #: how many ``بعدين`` bodies enclose the statement being checked
        #: (Part 4 §13.1: a deferred body may not ``رجّع``)
        self.in_defer = 0
        #: how many closure literals are being checked, for the capture check
        self.closures = 0
        #: the ``وقّف`` / ``اتأكد`` message argument already lowered by
        #: :meth:`prelower_trap_message`, and the writes it lowered to
        self.trap_message: ast.Expr | None = None
        self.trap_ops: list[Any] = []
        self.rewrites: dict[int, ast.Expr] = {}
        #: the target of the assignment being checked -- writing it is not a read
        self.writing: ast.Expr | None = None
        #: slot id -> folded value, for a local ``ثابت``
        self.const_of: dict[int, ConstValue] = {}
        for slot in instance.params:
            self.scopes[0][slot.name] = slot
            self.assigned.add(id(slot))

    # -- plumbing ---------------------------------------------------------- #

    def error(self, diagnostic: Any) -> Any:
        """Record a diagnostic, blaming the **instantiation site** in a generic.

        Part 4 §8, Part 6 §2.4 and ARCHITECTURE §5: عين-٠ has no bounds, so a
        generic body is re-checked per instantiation and its errors point at
        the instantiation site.  The declaration's own line is right for every
        instantiation and wrong for this one, so it moves to a related note
        that names the generic and the arguments it was given.
        """
        blame = self.c.blame_of.get(self.fn.symbol) if self.fn.type_args else None
        span = getattr(diagnostic, "span", None)
        if blame is not None and span is not None and span != blame:
            args = "، ".join(a.key() for a in self.fn.type_args)
            diagnostic.span = blame
            diagnostic.with_related(span, f"جوه «{self.fn.name}[{args}]»")
        return self.c.error(diagnostic)

    def run(self) -> None:
        body = self.fn.body
        if body is None:
            return
        if isinstance(body, ast.Block):
            ty = self.block(body, self.ret if self.ret != types.UNIT else None)
            if self.ret != types.UNIT and ty != types.NEVER and body.tail is not None:
                self.coerce(body.tail, self.ret, "قيمة الدالة")
            elif (
                self.ret == types.UNIT
                and isinstance(ty, types.ResultType)
                and body.tail is not None
            ):
                self.error(diag.unused_result(ty.key(), body.tail.span))
            elif (
                self.ret == types.UNIT
                and isinstance(ty, types.OptionalType)
                and body.tail is not None
            ):
                self.error(diag.unused_optional(ty.key(), body.tail.span))
            elif (
                self.ret != types.UNIT
                and ty != types.NEVER
                and body.tail is None
                and not self.falls_off_as_unit()
            ):
                self.error(
                    diag.type_mismatch(
                        self.ret.key(), types.UNIT.key(), body.span.at_end(), "آخر الدالة"
                    )
                )
        else:
            self.expr(body, self.ret)
            self.coerce(body, self.ret, "قيمة الدالة")

    def falls_off_as_unit(self) -> bool:
        """Part 4 §4: a ``فاضي والا غ`` function may fall off the end (implicit ``تمام``)."""
        return isinstance(self.ret, types.ResultType) and self.ret.ok == types.UNIT

    def new_slot(self, name: str, ty: Type, *, is_mut: bool, span: Span | None) -> LocalSlot:
        slot = LocalSlot(
            index=len(self.fn.locals), name=name, ty=ty, is_mut=is_mut, span=span
        )
        self.fn.locals.append(slot)
        return slot

    def temp(self, ty: Type, name: str = "") -> LocalSlot:
        return self.fn.new_temp(ty, name)

    def declare(self, name: str, slot: LocalSlot, span: Span) -> None:
        found = self.scopes[-1].get(name)
        if found is not None:
            self.error(
                diag.shadowed_in_same_scope(
                    self.c.spelling(name, span), span, found.span
                )
            )
        else:
            self.c.warn_teh_marbuta(name, span, self.all_locals())
        self.scopes[-1][name] = slot

    def lookup_local(self, name: str) -> LocalSlot | None:
        for table in reversed(self.scopes):
            found = table.get(name)
            if found is not None:
                return found
        return None

    def all_locals(self) -> dict[str, LocalSlot]:
        out: dict[str, LocalSlot] = {}
        for table in self.scopes:
            out.update(table)
        return out

    def sub(self, owner: Any, attr: str, expected: Type | None = None, index: int | None = None) -> Type:
        """Check a child expression and swap in a rewrite (``Index`` -> slice…)."""
        node = getattr(owner, attr) if index is None else getattr(owner, attr)[index]
        ty = self.expr(node, expected)
        new = self.rewrites.pop(id(node), None)
        if new is not None:
            if index is None:
                setattr(owner, attr, new)
            else:
                getattr(owner, attr)[index] = new
            ty = new.ty or ty
        return ty

    # -- statements --------------------------------------------------------- #

    def block(self, node: ast.Block, expected: Type | None = None) -> Type:
        unchecked = ast.has_attr(node.attrs, ATTR_UNCHECKED)
        for attr in node.attrs:
            if attr.name != ATTR_UNCHECKED:
                self.error(diag.stage1_feature(attr.name, attr.span))
        if unchecked:
            self.unchecked += 1
        self.scopes.append({})
        diverges = False
        value: Type = types.UNIT
        try:
            for index, statement in enumerate(node.stmts):
                last = index == len(node.stmts) - 1
                if isinstance(statement, ast.ExprStmt) and last:
                    value = self.sub(statement, "expr", expected)
                    if value == types.NEVER:
                        diverges = True
                else:
                    if self.stmt(statement):
                        diverges = True
        finally:
            self.scopes.pop()
            if unchecked:
                self.unchecked -= 1
        node.ty = types.NEVER if (diverges and node.tail is None) else value
        return node.ty

    def stmt(self, node: ast.Stmt) -> bool:
        """Check one statement; ``True`` when control cannot fall out of it."""
        if isinstance(node, ast.ExprStmt):
            ty = self.sub(node, "expr")
            if isinstance(ty, types.ResultType):
                self.error(diag.unused_result(ty.key(), node.span))
            elif isinstance(ty, types.OptionalType):
                # Part 4 §4: an unused optional is only a lint
                self.error(diag.unused_optional(ty.key(), node.span))
            return ty == types.NEVER
        if isinstance(node, ast.Let):
            self.binding(node, node.value, is_mut=False)
            return False
        if isinstance(node, ast.Var):
            self.binding(node, node.value, is_mut=True)
            return False
        if isinstance(node, ast.ConstDecl):
            self.local_const(node)
            return False
        if isinstance(node, ast.Assign):
            return self.assign(node)
        if isinstance(node, ast.Return):
            if self.in_defer:
                self.error(diag.return_in_defer(node.span))
            if node.value is not None:
                self.sub(node, "value", self.ret if self.ret != types.UNIT else None)
                self.coerce(node.value, self.ret, "«رجّع»")
            elif self.ret != types.UNIT and not self.falls_off_as_unit():
                self.error(
                    diag.type_mismatch(self.ret.key(), types.UNIT.key(), node.span, "«رجّع»")
                )
            return True
        if isinstance(node, ast.Break):
            frame = self.loop_frame(node.label, node.label_span, node.span, "اخرج")
            if frame is not None:
                frame.break_assigned.append(set(self.assigned))
            if node.value is not None:
                ty = self.sub(node, "value", frame.result if frame else None)
                if frame is not None and not frame.can_break_with_value:
                    self.error(diag.not_in_subset("«اخرج بقيمة» من غير «لف»", node.span))
                elif frame is not None:
                    frame.result = ty if frame.result is None else frame.result
                    frame.values.append(node.value)
            elif frame is not None and frame.can_break_with_value and frame.bare_break is None:
                frame.bare_break = node.span
            return True
        if isinstance(node, ast.Continue):
            self.loop_frame(node.label, node.label_span, node.span, "كمّل")
            return True
        if isinstance(node, ast.While):
            return self.while_loop(node)
        if isinstance(node, ast.Until):
            self.sub(node, "cond", types.BOOL)
            self.coerce(node.cond, types.BOOL, "شرط «لحد ما»")
            self.loops.append(LoopFrame(node.label, False))
            self.loop_body(node.body)
            self.loops.pop()
            return False
        if isinstance(node, ast.ForEach):
            return self.for_each(node)
        if isinstance(node, ast.Defer):
            return self.defer(node)
        self.c.todo(type(node).__name__, node.span)
        return False

    # -- بعدين (ARCHITECTURE §6, Part 4 §13.1) ------------------------------ #

    def defer(self, node: ast.Defer) -> bool:
        """Check one deferred body; the code generator copies it before every exit.

        There is no runtime list and no landing pad, so nothing is recorded on
        the node: ``Block.defers`` already names the statements of a block in
        registration order, which is all ARCHITECTURE §6 asks for.  What the
        checker owes is the rule — a deferred body may not ``رجّع`` — and the
        types inside it.
        """
        self.in_defer += 1
        try:
            if isinstance(node.body, ast.Block):
                self.block(node.body)
            else:
                ty = self.sub(node, "body")
                self.settle(node.body)
                ty = node.body.ty or ty
                if isinstance(ty, types.ResultType):
                    self.error(diag.unused_result(ty.key(), node.body.span))
        finally:
            self.in_defer -= 1
        return False

    def binding(self, node: ast.Let | ast.Var, value: ast.Expr | None, *, is_mut: bool) -> None:
        for attr in node.attrs:
            if attr.name not in (ATTR_ALIGN, ATTR_UNCHECKED):
                self.error(diag.stage1_feature(attr.name, attr.span))
        if node.is_destructuring or len(node.binds) != 1:
            self.error(diag.not_in_subset("تفكيك القيم (destructuring)", node.span))
            return
        target = node.binds[0]
        declared = self.c.resolve_type(node.type, self.scope) if node.type is not None else None
        ty: Type | None = declared
        # Part 4 §2: ``@بدون_فحص`` is legal on a function, on a block **and on a
        # single ``خلي``/``حط``**; it covers the initializer's arithmetic.
        unchecked = ast.has_attr(node.attrs, ATTR_UNCHECKED)
        if unchecked:
            self.unchecked += 1
        try:
            if value is not None:
                found = self.sub(node, "value", declared)
                if declared is not None:
                    self.coerce(node.value, declared, "قيمة المتغير")
                else:
                    self.settle(node.value)
                    found = node.value.ty or found
                    if found == types.NEVER or types.is_untyped(found):
                        found = types.default_type(found)
                    ty = found
        finally:
            if unchecked:
                self.unchecked -= 1
        if ty is None:
            self.error(diag.cannot_infer("نوع المتغير", node.span))
            ty = types.UNIT
        align = None
        attr = ast.find_attr(node.attrs, ATTR_ALIGN)
        if attr is not None:
            align = attr.arg_int(0)
        if target.is_discard:
            return
        slot = self.new_slot(target.name or "_", ty, is_mut=is_mut or target.is_mut, span=target.span)
        slot.align_override = align
        target.resolved = slot
        self.declare(target.name or "_", slot, target.span)
        if value is not None:
            self.assigned.add(id(slot))

    def local_const(self, node: ast.ConstDecl) -> None:
        """A ``ثابت`` inside a body: folded once, then the name *is* the value."""
        item = Item(node.name, "const", node, self.scope.module, node.vis, node.name_span)
        value = self.c.item_const(item)
        if value is None:
            return
        slot = self.new_slot(node.name, value.ty, is_mut=False, span=node.name_span)
        slot.is_temp = True
        self.declare(node.name, slot, node.name_span)
        self.const_of[id(slot)] = value

    def assign(self, node: ast.Assign) -> bool:
        if node.target is None:  # ``_ = ف()``
            self.sub(node, "value")
            self.settle(node.value)
            return False
        target_ty = self.assign_target(
            node.target, reads=node.op is not ast.AssignOp.ASSIGN
        )
        if node.op is ast.AssignOp.ASSIGN:
            self.sub(node, "value", target_ty)
            self.coerce(node.value, target_ty, "الإسناد")
        else:
            op = node.op.binary
            self.sub(node, "value", target_ty if op not in _SHIFTS else None)
            if op not in _SHIFTS:
                self.settle(node.value)
            # a shift count settles inside ``binary_result``, which has to see
            # whether it was an untyped literal (Part 4 §2: the count is any
            # unsigned type **or a literal**)
            assert op is not None
            # ``ast.Assign.resolved`` is the trap slot of a compound assignment:
            # ``س += ١`` overflows exactly like ``س + ١`` (Part 4 §2).
            self.binary_result(
                op, node.target, node.value, node.span, target_ty, node
            )
        return False

    def loop_body(self, body: ast.Block) -> None:
        """Walk a loop body without letting its writes escape it.

        Part 4 §1.3 asks for a read before a write on **every** path, and a
        ``طول ما`` / ``لحد ما`` / ``لكل`` body may run zero times, so nothing
        it assigns is definitely assigned afterwards -- the same reasoning
        ``if_expr`` uses for an ``والا``-less chain.
        """
        before = set(self.assigned)
        self.block(body)
        self.assigned = before

    def while_loop(self, node: ast.While) -> bool:
        if isinstance(node.cond, ast.BindCond):
            self.scopes.append({})
            try:
                self.bind_cond(node.cond, "«طول ما فيه»")
                self.loops.append(LoopFrame(node.label, False))
                self.loop_body(node.body)
                self.loops.pop()
            finally:
                self.scopes.pop()
            return False
        assert isinstance(node.cond, ast.ExprCond)
        self.sub(node.cond, "expr", types.BOOL)
        self.coerce(node.cond.expr, types.BOOL, "شرط «طول ما»")
        self.loops.append(LoopFrame(node.label, False))
        self.loop_body(node.body)
        self.loops.pop()
        return False

    # -- لو فيه / طول ما فيه (Part 4 §4) ------------------------------------ #

    def bind_cond(self, cond: ast.BindCond, where: str) -> LocalSlot | None:
        """``فيه [س =] تعبير`` — unwrap an optional or a result into a fresh slot.

        The condition's own value expression keeps its type, so the code
        generator reads ``cond.value.ty`` to know whether to test a niche, an
        optional tag or a ``نتيجة`` tag; the payload lands in the slot this
        returns, which is ``cond.binds[0].resolved``.
        """
        ty = self.sub(cond, "value")
        self.settle(cond.value)
        ty = cond.value.ty or ty
        if isinstance(ty, types.OptionalType):
            inner: Type = ty.inner
        elif isinstance(ty, types.ResultType):
            inner = ty.ok  # Part 4 §4: the error is discarded here
        else:
            self.error(
                diag.type_mismatch("اختيار أو نتيجة", ty.key(), cond.value.span, where)
            )
            inner = types.UNIT
        if cond.is_destructuring or len(cond.binds) != 1:
            self.error(diag.not_in_subset("تفكيك القيم (destructuring)", cond.span))
            return None
        target = cond.binds[0]
        if target.is_discard:
            return None
        if isinstance(target.resolved, LocalSlot):  # re-checked (generic inference)
            return target.resolved
        slot = self.new_slot(
            target.name or "_", inner, is_mut=target.is_mut, span=target.span
        )
        target.resolved = slot
        self.declare(slot.name, slot, target.span)
        self.assigned.add(id(slot))
        return slot

    def loop_frame(
        self, label: str | None, label_span: Span | None, span: Span, word: str
    ) -> LoopFrame | None:
        if not self.loops:
            self.error(diag.not_in_loop(word, span))
            return None
        if label is None:
            return self.loops[-1]
        for frame in reversed(self.loops):
            if frame.label == label:
                return frame
        self.error(
            diag.unknown_label(
                self.c.spelling(label, label_span),
                label_span or span,
                [f.label for f in self.loops if f.label],
            )
        )
        return None

    # -- لكل (ARCHITECTURE §3.3) -------------------------------------------- #

    def for_each(self, node: ast.ForEach) -> bool:
        iterable = node.iterable
        plan: ForEachPlan | None = None
        if node.is_pair:
            plan = self.for_pair(node)
        elif isinstance(iterable, ast.Range):
            plan = self.for_range(node, iterable)
        else:
            ty = self.sub(node, "iterable")
            self.settle(node.iterable)
            ty = node.iterable.ty or ty
            base = self.deref_all(ty)
            const = self.sequence_is_const(node.iterable, ty)
            if isinstance(base, types.ArrayType):
                plan = self.for_sequence(node, base.elem, "array", is_const=const)
            elif isinstance(base, types.SliceType):
                plan = self.for_sequence(node, base.elem, "slice", is_const=const)
            elif isinstance(base, types.StructType):
                plan = self.for_struct(node, base)
            else:
                self.error(diag.no_iterator(base.key(), iterable.span))
        self.scopes.append({})
        try:
            if plan is not None:
                self.bind_for_targets(node, plan)
            else:
                self.poison_for_targets(node)
            self.loops.append(LoopFrame(node.label, False))
            self.loop_body(node.body)
            self.loops.pop()
        finally:
            self.scopes.pop()
        node.body.resolved = plan
        return False

    def for_struct(self, node: ast.ForEach, owner: types.StructType) -> ForEachPlan | None:
        """The two structural rows of ARCHITECTURE §3.3: ``قايمة[ت]`` then ``بعده``.

        A ``قايمة`` is rewritten to ``لكل … في ق.شريحة()`` (Part 4 §10 *Decision*)
        and is tried **before** the ``بعده`` row, exactly as the table says.
        """
        if self.c.base_key(owner) == self.c.list_key and self.c.list_key:
            call = ast.Call(
                node.iterable.span,
                ast.Field(
                    node.iterable.span, node.iterable, SLICE_METHOD, node.iterable.span
                ),
                [],
            )
            ty = self.expr(call)
            node.iterable = call
            if isinstance(ty, types.SliceType):
                return self.for_sequence(node, ty.elem, "list", is_const=ty.is_const)
            return None
        method = self.c.method_of(owner, NEXT_METHOD)
        if method is None:
            self.error(diag.no_iterator(owner.key(), node.iterable.span))
            return None
        return self.for_iterator(node, owner, method)

    def for_iterator(
        self, node: ast.ForEach, owner: types.StructType, method: MethodInfo
    ) -> ForEachPlan | None:
        """``حط لف_ = تعبير؛ طول ما فيه ع = لف_.بعده() { … }`` (Part 4 §10)."""
        instance = self.c.instantiate_method(method, owner, (), node.iterable.span)
        if instance is None:
            return None
        ret = instance.sig.ret
        if not isinstance(ret, types.OptionalType) or method.decl.receiver is not ast.Receiver.REF:
            self.error(diag.no_iterator(owner.key(), node.iterable.span))
            return None
        if node.by_ref:
            self.error(diag.not_in_subset("«لكل &ع» على نوع فيه «بعده»", node.span))
        iterator = self.temp(owner, "$لف")
        return ForEachPlan(
            "iter",
            ret.inner,
            iterator=iterator,
            option=self.temp(ret, "$بعده"),
            next=instance,
            cursor=self.temp(types.USIZE, "$فهرس"),
        )

    def for_pair(self, node: ast.ForEach) -> ForEachPlan | None:
        """``لكل (م، ق) في قاموس`` — a binding form, never a tuple (Part 6 §2.10)."""
        ty = self.sub(node, "iterable")
        self.settle(node.iterable)
        owner = self.deref_all(node.iterable.ty or ty)
        if not isinstance(owner, types.StructType) or self.c.base_key(owner) != self.c.map_key:
            self.error(diag.pair_binding_needs_map(node.span))
            return None
        if len(node.binds) != 2:
            self.error(diag.pair_binding_needs_map(node.span))
            return None
        wanted = (KEYS, VALUES, STATES, CAP)
        infos = [owner.field_named(name) for name in wanted]
        if any(info is None for info in infos) or len(owner.targs) != 2:
            self.error(diag.pair_binding_needs_map(node.span))
            return None
        keys, values, states, capacity = infos  # type: ignore[misc]
        key_ty, value_ty = owner.targs[0], owner.targs[1]
        plan = ForEachPlan(
            "map",
            value_ty,
            cursor=self.temp(types.USIZE, "$خانة"),
            limit=self.temp(types.USIZE, "$سعة"),
            map=MapPlan(key_ty, value_ty, keys, values, states, capacity),
        )
        return plan

    def for_range(self, node: ast.ForEach, rng: ast.Range) -> ForEachPlan | None:
        if rng.low is None or rng.high is None:
            self.error(diag.cannot_infer("حدود المدى", rng.span))
            return None
        low = self.sub(rng, "low")
        high = self.sub(rng, "high")
        elem = self.numeric_pair(rng.low, rng.high, rng.span)
        if elem is not None and types.is_untyped(elem):
            elem = types.default_type(elem)
            self.adopt(rng.low, elem)
            self.adopt(rng.high, elem)
        if elem is None or not types.is_integer(elem):
            self.error(diag.type_mismatch("عدد صحيح", (elem or low).key(), rng.span, "«لكل»"))
            return None
        rng.ty = elem
        plan = ForEachPlan(
            "range",
            elem,
            cursor=self.temp(elem, "$مدى"),
            limit=self.temp(elem, "$نهاية"),
            inclusive=rng.inclusive,
        )
        return plan

    def sequence_is_const(self, node: ast.Expr, ty: Type) -> bool:
        """May the elements of the sequence ``node`` be written through?

        Part 4 §1.3 forbids a ``&ت`` to a ``خلي`` binding and Part 4 §13.1
        rule 4 makes ``[]ثابت ت`` enforced read-only, so ``لكل &ع`` must bind a
        ``&ثابت ت`` unless the *source* itself is writable -- exactly the answer
        ``slice_expr`` and the ``&س`` route already give.
        """
        through_ref = False
        while isinstance(ty, (types.RefType, types.PointerType)):
            if ty.is_const:
                return True
            through_ref = True
            ty = ty.elem
        if isinstance(ty, (types.SliceType, types.StrType)):
            return getattr(ty, "is_const", True)
        if through_ref:
            return False  # a mutable reference to an array reaches its elements
        return not self.mutability(node)[0]

    def for_sequence(
        self, node: ast.ForEach, elem: Type, kind: str, *, is_const: bool = True
    ) -> ForEachPlan:
        value_ty = types.RefType(is_const, elem) if node.by_ref else elem
        return ForEachPlan(
            kind,
            value_ty,
            cursor=self.temp(types.USIZE, "$فهرس"),
            limit=self.temp(types.USIZE, "$طول"),
            base=self.temp(types.PointerType(False, elem), "$أساس"),
            by_ref=node.by_ref,
        )

    def poison_for_targets(self, node: ast.ForEach) -> None:
        """Declare a failed ``لكل``'s bindings so the body draws no new errors.

        Without this, one ``pair_binding_needs_map`` (or ``no_iterator``) is
        followed by an ``unknown-identifier`` for every name the loop header
        was going to introduce.
        """
        for target in node.binds:
            if target is None or target.is_discard or not target.name:
                continue
            slot = self.new_slot(
                target.name, types.ERROR, is_mut=target.is_mut, span=target.span
            )
            target.resolved = slot
            self.declare(slot.name, slot, target.span)
            self.assigned.add(id(slot))

    def bind_for_targets(self, node: ast.ForEach, plan: ForEachPlan) -> None:
        if node.is_pair and plan.map is not None:
            for target, ty, attr in (
                (node.binds[0], plan.map.key, "key"),
                (node.binds[1], plan.map.value, "value"),
            ):
                if target.is_discard:
                    continue
                slot = self.new_slot(
                    target.name or "_", ty, is_mut=target.is_mut, span=target.span
                )
                target.resolved = slot
                self.declare(slot.name, slot, target.span)
                self.assigned.add(id(slot))
                setattr(plan, attr, slot)
            return
        value_target = node.value_bind
        if value_target is not None and not value_target.is_discard:
            slot = self.new_slot(
                value_target.name or "_", plan.elem, is_mut=value_target.is_mut, span=value_target.span
            )
            value_target.resolved = slot
            self.declare(slot.name, slot, value_target.span)
            self.assigned.add(id(slot))
            plan.value = slot
        index_target = node.index_bind
        if index_target is not None and not index_target.is_discard:
            slot = self.new_slot(
                index_target.name or "_", types.USIZE, is_mut=False, span=index_target.span
            )
            index_target.resolved = slot
            self.declare(slot.name, slot, index_target.span)
            self.assigned.add(id(slot))
            plan.index = slot

    # -- untyped literals, coercion and places ------------------------------ #

    def settle(self, node: ast.Expr) -> Type:
        """Give an expression that is still untyped its default type (Part 2 §3)."""
        if node.ty is not None and types.is_untyped(node.ty):
            self.adopt(node, types.default_type(node.ty))
        return node.ty or types.UNIT

    def adopt(self, node: ast.Expr, ty: Type) -> None:
        """An untyped literal (and the tree of untyped operators over it) takes ``ty``."""
        if node.ty is not None and not types.is_untyped(node.ty):
            return
        if isinstance(node, ast.IntLit):
            if isinstance(ty, types.IntType) and not ty.fits(node.value):
                self.error(
                    diag.literal_out_of_range(
                        self.c.spelling(str(node.value), node.span), ty.key(), node.span
                    )
                )
            node.ty = ty
            return
        if isinstance(node, ast.FloatLit):
            node.ty = ty
            return
        if isinstance(node, ast.Paren):
            self.adopt(node.inner, ty)
        elif isinstance(node, ast.Unary):
            if node.op is ast.UnaryOp.NEG and isinstance(node.operand, ast.IntLit):
                self.adopt_negated(node.operand, ty)
            else:
                self.adopt(node.operand, ty)
        elif isinstance(node, ast.Binary):
            self.adopt(node.left, ty)
            if node.op not in _SHIFTS:
                self.adopt(node.right, ty)
        elif isinstance(node, ast.Block) and node.tail is not None:
            self.adopt(node.tail, ty)
        elif isinstance(node, ast.If):
            for branch in node.branches:
                if branch.body.tail is not None:
                    self.adopt(branch.body.tail, ty)
                branch.body.ty = ty
            if node.else_body is not None and node.else_body.tail is not None:
                self.adopt(node.else_body.tail, ty)
        elif isinstance(node, ast.Match):
            for arm in node.arms:
                self.adopt(arm.body, ty)
        elif isinstance(node, ast.OrElse):
            if isinstance(node.rhs, ast.Expr):
                self.adopt(node.rhs, ty)
        node.ty = ty

    def adopt_negated(self, literal: ast.IntLit, ty: Type) -> None:
        """Range-check ``-value`` rather than ``value`` (``-١٢٨`` fits ``ص٨``)."""
        if isinstance(ty, types.IntType) and not ty.fits(-literal.value):
            self.error(
                diag.literal_out_of_range(
                    self.c.spelling(str(literal.value), literal.span),
                    ty.key(),
                    literal.span,
                )
            )
        literal.ty = ty

    def coerce(self, node: ast.Expr, expected: Type | None, context: str = "") -> Type:
        """Check ``node`` against ``expected``, applying the Part 4 §3 conversions."""
        found = node.ty
        if expected is None or found is None:
            return self.settle(node)
        if types.is_error(found) or types.is_error(expected):
            return expected  # a diagnostic is already recorded for this subtree
        if found == types.NEVER:
            return expected
        if types.is_untyped(found):
            target = self.untyped_target(found, expected)
            if target is not None:
                self.adopt(node, target)
                return expected
            self.adopt(node, types.default_type(found))
            found = node.ty or found
        if found == expected or self.convertible(found, expected, place=node):
            return expected
        self.error(diag.type_mismatch(expected.key(), found.key(), node.span, context))
        return expected

    def untyped_target(self, untyped: Type, expected: Type) -> Type | None:
        """Which type an untyped literal should adopt to satisfy ``expected``.

        Part 4 §3 items 1 and 3 compose: ``رجّع ٠`` in a ``مقاس؟`` function makes
        the literal a ``مقاس`` and *then* lifts it, so the expectation has to be
        looked through before the literal settles on ``ص٦٤``.
        """
        if self.untyped_fits(untyped, expected):
            return expected
        if isinstance(expected, types.OptionalType):
            return self.untyped_target(untyped, expected.inner)
        if isinstance(expected, types.ResultType) and expected.ok != expected.err:
            return self.untyped_target(untyped, expected.ok) or self.untyped_target(
                untyped, expected.err
            )
        return None

    @staticmethod
    def untyped_fits(untyped: Type, expected: Type) -> bool:
        if isinstance(untyped, types.UntypedIntType):
            return isinstance(expected, (types.IntType, types.FloatType, types.UntypedIntType))
        return isinstance(expected, (types.FloatType, types.UntypedFloatType))

    def convertible(
        self, found: Type, expected: Type, *, place: ast.Expr | None = None
    ) -> bool:
        """Part 4 §3, items 1-4 and 6, composed into one implicit step.

        ``place`` is the expression the value came from, when there is one.
        Item 4 spells the array edge as ``[ن]ت`` **lvalue** → ``[]ت``, and
        Part 4 §1.2/§1.3 make the unqualified slice writable-through, so that
        edge needs to know whether the array itself may be written.
        """
        if found == expected or found == types.NEVER:
            return True
        if types.is_error(found) or types.is_error(expected):
            return True
        if widens(found, expected):
            return True
        if isinstance(expected, types.OptionalType) and self.convertible(
            found, expected.inner, place=place
        ):
            return True
        if isinstance(expected, types.ResultType) and expected.ok != expected.err:
            if self.convertible(found, expected.ok, place=place) or self.convertible(
                found, expected.err, place=place
            ):
                return True
        if isinstance(found, types.FnType) and isinstance(expected, types.FnPtrType):
            return found == expected.sig
        if isinstance(found, types.RefType):
            if isinstance(expected, types.RefType) and expected.is_const:
                return found.elem == expected.elem
            if isinstance(expected, types.PointerType) and (
                expected.is_const or not found.is_const
            ):
                return found.elem == expected.elem
            if isinstance(expected, types.SliceType) and isinstance(found.elem, types.ArrayType):
                return found.elem.elem == expected.elem and (
                    expected.is_const or not found.is_const
                )
        if isinstance(found, types.PointerType) and isinstance(expected, types.PointerType):
            return expected.is_const and found.elem == expected.elem
        if isinstance(found, types.ArrayType) and isinstance(expected, types.SliceType):
            if found.elem != expected.elem:
                return False
            if expected.is_const:
                return True
            # ``[]ت`` is writable *through*, so a ``خلي`` array may only produce
            # ``[]ثابت ت`` -- the same answer ``slice_expr`` gives for ``ق[..]``
            return place is not None and self.mutability(place)[0]
        if isinstance(found, types.SliceType) and isinstance(expected, types.SliceType):
            return expected.is_const and found.elem == expected.elem
        return False

    @staticmethod
    def deref_all(ty: Type) -> Type:
        """Strip references and pointers -- what ``.`` auto-dereferences through."""
        seen = 0
        while isinstance(ty, (types.RefType, types.PointerType)) and seen < 8:
            ty = ty.elem
            seen += 1
        return ty

    def is_place(self, node: ast.Expr) -> bool:
        if isinstance(node, ast.Paren):
            return self.is_place(node.inner)
        if isinstance(node, (ast.Field, ast.Index, ast.SelfExpr)):
            return True
        if isinstance(node, ast.Unary):
            return node.op is ast.UnaryOp.DEREF
        if isinstance(node, ast.Ident):
            return isinstance(node.resolved, (LocalRef, GlobalRef)) or (
                isinstance(node.resolved, PathRef)
                and isinstance(node.resolved.base, (LocalRef, GlobalRef))
            )
        return False

    def mutability(self, node: ast.Expr) -> tuple[bool, str, Span | None, str]:
        """Is this place writable, where was it declared, and *why* not?

        The fourth element is ``"read-only"`` when the answer is no because of
        ruling 1 (``عام(قراءة)``: readable everywhere, writable only inside the
        declaring module) and ``""`` for an ordinary ``خلي`` binding -- the two
        need different messages, because "write ``حط`` instead" is not a fix a
        reader of another module can carry out.
        """
        if isinstance(node, ast.Paren):
            return self.mutability(node.inner)
        if isinstance(node, ast.SelfExpr):
            slot = self.lookup_local("ده")
            if slot is None:
                return False, "ده", None, ""
            if isinstance(slot.ty, types.RefType):
                return not slot.ty.is_const, "ده", slot.span, ""
            return slot.is_mut, "ده", slot.span, ""
        if isinstance(node, ast.Ident):
            base = node.resolved
            if isinstance(base, PathRef):
                for ref in base.fields:
                    if not self.field_writable(ref):
                        return False, ref.info.written, ref.info.span, "read-only"
                base = base.base
            if isinstance(base, LocalRef):
                if isinstance(node.resolved, PathRef) and isinstance(
                    base.slot.ty, (types.RefType, types.PointerType)
                ):
                    return not base.slot.ty.is_const, base.slot.name, base.slot.span, ""
                return base.slot.is_mut, base.slot.name, base.slot.span, ""
            if isinstance(base, GlobalRef):
                if base.var.is_mut and not self._owns_global(base.var):
                    return False, base.var.name, base.var.span, "read-only"
                writable = base.var.is_mut
                return writable, base.var.name, base.var.span, ""
            return False, self.c.spelling(node.name, node.span), None, ""
        if isinstance(node, ast.Unary) and node.op is ast.UnaryOp.DEREF:
            ty = node.operand.ty
            if isinstance(ty, (types.RefType, types.PointerType)):
                # Named like stage 1 does: «*ع», not a bare «*».
                return not ty.is_const, "*" + self._place_name(node.operand, ""), node.span, ""
            # the operand is already broken; one diagnostic is enough
            return True, "*", node.span, ""
        if isinstance(node, ast.Field):
            info = node.resolved
            if isinstance(info, FieldRef) and not self.field_writable(info):
                return False, info.info.written, info.info.span, "read-only"
            base_ty = node.base.ty
            if isinstance(base_ty, (types.RefType, types.PointerType)):
                return not base_ty.is_const, "الحقل", node.span, ""
            return self.mutability(node.base)
        if isinstance(node, ast.Index):
            base_ty = node.base.ty
            # Named after the indexed binding like stage 1 («ش»), «العنصر» when it has no name.
            if isinstance(base_ty, (types.SliceType, types.PointerType)):
                return not base_ty.is_const, self._place_name(node.base, "العنصر"), node.span, ""
            if isinstance(base_ty, types.RefType):
                return not base_ty.is_const, self._place_name(node.base, "العنصر"), node.span, ""
            return self.mutability(node.base)
        return False, "", None, ""

    def _place_name(self, node: ast.Expr, fallback: str) -> str:
        """The name a mutability message quotes for a place reached through ``node``."""
        while isinstance(node, ast.Paren):
            node = node.inner
        if isinstance(node, ast.Ident):
            return self.c.spelling(node.name, node.span)
        return fallback

    def _owns_global(self, var: GlobalVar) -> bool:
        """``عام(قراءة)`` globals are writable only inside the declaring module."""
        if not self.c.global_read_only.get(id(var), False):
            return True
        return var.module == self.scope.module.path

    def assign_target(self, node: ast.Expr, reads: bool = True) -> Type:
        previous = self.writing
        self.writing = None if reads else node
        try:
            ty = self.expr(node)
        finally:
            self.writing = previous
        if not self.is_place(node):
            self.error(diag.not_a_place(node.span))
            return ty
        writable, name, declared, reason = self.mutability(node)
        if not writable:
            if reason == "read-only":
                self.error(diag.read_only_outside_module(name, node.span, declared))
            else:
                self.error(diag.immutable_assignment(name, node.span, declared))
        base = node.resolved
        if isinstance(node, ast.Ident) and isinstance(base, LocalRef):
            self.assigned.add(id(base.slot))
        return ty

    def as_value(self, argument: ast.Arg) -> ast.Expr:
        """An intrinsic argument the parser read as a *type* but that is a value.

        Part 3 §7.3 decides type-or-expression by the first token, so ``ده`` and
        a bare name before ``)`` arrive as :class:`ain.ast.TypeExpr`; the value
        positions of ``@فسّر``/``@ضيّق``/``@هاش`` put them back.
        """
        node = argument.value
        if isinstance(node, ast.SelfType):
            argument.value = ast.SelfExpr(node.span)
        elif isinstance(node, ast.NamedType) and not node.targs:
            argument.value = ast.Ident(
                node.span, list(node.path), [node.span] * len(node.path)
            )
        return argument.value

    # ------------------------------------------------------------------ #
    # Expressions                                                         #
    # ------------------------------------------------------------------ #

    def expr(self, node: ast.Expr, expected: Type | None = None) -> Type:
        ty = self._expr(node, expected)
        node.ty = ty
        return ty

    def _expr(self, node: ast.Expr, expected: Type | None) -> Type:
        if isinstance(node, ast.IntLit):
            if isinstance(expected, types.IntType):
                if not expected.fits(node.value):
                    self.error(
                        diag.literal_out_of_range(
                            self.c.spelling(str(node.value), node.span),
                            expected.key(),
                            node.span,
                        )
                    )
                return expected
            if isinstance(expected, types.FloatType):
                return expected
            return types.UNTYPED_INT
        if isinstance(node, ast.FloatLit):
            return expected if isinstance(expected, types.FloatType) else types.UNTYPED_FLOAT
        if isinstance(node, ast.BoolLit):
            return types.BOOL
        if isinstance(node, ast.CharLit):
            return types.CHAR
        if isinstance(node, ast.ByteLit):
            return types.U8
        if isinstance(node, ast.StringLit):
            node.resolved = self.c.program.strings.intern(node.value)
            return types.STR
        if isinstance(node, ast.CStringLit):
            node.resolved = self.c.program.strings.intern_bytes(node.value, True)
            return types.PointerType(True, types.U8)
        if isinstance(node, ast.ByteStringLit):
            node.resolved = self.c.program.strings.intern_bytes(node.value)
            return types.SliceType(True, types.U8)
        if isinstance(node, ast.InterpolatedString):
            # :meth:`prelower_trap_message` has already lowered this one: a
            # ``وقّف`` / ``اتأكد`` message is written piece by piece the way
            # ``اطبع``'s is, so it is the one place besides a print call where
            # ``{…}`` has somewhere to go (Part 2 §4).
            if node is not self.trap_message:
                self.error(diag.istring_not_allowed(node.span))
            return types.STR
        if isinstance(node, ast.NoneLit):
            return self.none_lit(node, expected)
        if isinstance(node, ast.Some):
            return self.some(node, expected)
        if isinstance(node, ast.Paren):
            return self.sub(node, "inner", expected)
        if isinstance(node, ast.Ident):
            return self.ident(node, expected)
        if isinstance(node, ast.SelfExpr):
            slot = self.lookup_local("ده")
            if slot is None:
                self.error(diag.unknown_identifier("ده", node.span))
                return types.UNIT
            node.resolved = LocalRef(slot)
            return slot.ty
        if isinstance(node, ast.Unary):
            return self.unary(node, expected)
        if isinstance(node, ast.Binary):
            return self.binary(node, expected)
        if isinstance(node, ast.Cast):
            return self.cast(node)
        if isinstance(node, ast.Call):
            return self.call(node, expected)
        if isinstance(node, ast.Index):
            return self.index(node, expected)
        if isinstance(node, ast.SliceExpr):
            return self.slice_expr(node)
        if isinstance(node, ast.Field):
            return self.field(node, expected)
        if isinstance(node, ast.StructLit):
            return self.struct_lit(node, expected)
        if isinstance(node, ast.ArrayLit):
            return self.array_lit(node, expected)
        if isinstance(node, ast.ArrayRepeat):
            return self.array_repeat(node, expected)
        if isinstance(node, ast.TupleExpr):
            if not node.items:
                return types.UNIT
            self.error(diag.not_in_subset("الأزواج (tuples)", node.span))
            return types.UNIT
        if isinstance(node, ast.Intrinsic):
            return self.intrinsic(node, expected)
        if isinstance(node, ast.Block):
            return self.block(node, expected)
        if isinstance(node, ast.If):
            return self.if_expr(node, expected)
        if isinstance(node, ast.Loop):
            return self.loop_expr(node, expected)
        if isinstance(node, ast.UnsafeBlock):
            self.unsafe += 1
            try:
                return self.block(node.body, expected)
            finally:
                self.unsafe -= 1
        if isinstance(node, ast.GenericInstance):
            self.error(diag.not_a_type(node.span))
            return types.UNIT
        if isinstance(node, ast.Range):
            self.error(diag.stage1_feature("مدى", node.span))
            return types.UNIT
        if isinstance(node, ast.Match):
            return self.match_expr(node, expected)
        if isinstance(node, ast.Propagate):
            return self.propagate(node)
        if isinstance(node, ast.OrElse):
            return self.or_else(node, expected)
        if isinstance(node, ast.Closure):
            return self.closure(node, expected)
        return self.c.todo(type(node).__name__, node.span)

    # -- names --------------------------------------------------------------- #

    def ident(self, node: ast.Ident, expected: Type | None) -> Type:
        head = node.path[0]
        slot = self.lookup_local(head)
        if slot is not None:
            folded = self.const_of.get(id(slot))
            base: Any = ConstRef(folded) if folded is not None else LocalRef(slot)
            if (
                folded is None
                and id(slot) not in self.assigned
                and node is not self.writing
            ):
                self.error(diag.definite_assignment(slot.name, node.span))
            ty = folded.ty if folded is not None else slot.ty
            return self.walk_fields(node, base, ty, node.path[1:])

        info = self.scope.module
        if head in self.scope.generics:
            self.error(diag.not_a_type(node.span))
            return types.UNIT
        found = self.c._lookup_name(info, head, node.span)
        rest = node.path[1:]
        if isinstance(found, ModuleInfo):
            module = found
            while rest and f"{module.path}.{rest[0]}" in self.c.by_path:
                module = self.c.by_path[f"{module.path}.{rest[0]}"]
                rest = rest[1:]
            if not rest:
                node.resolved = ModuleRef(module.path)
                self.error(diag.not_a_place(node.span))
                return types.UNIT
            item = module.items.get(rest[0])
            if item is None:
                self.error(
                    diag.unknown_identifier(
                        self.c.spelling(rest[0], node.span), node.span, sorted(module.items)
                    )
                )
                return types.ERROR
            if not self.c.visible(item, info, node.span):
                return types.UNIT
            return self.item_value(node, item, rest[1:], expected)
        if isinstance(found, Item):
            return self.item_value(node, found, rest, expected)
        if isinstance(found, Type):
            return self.type_member(node, found, rest, expected)
        if head in (PRINT, WRITE, PRINT_ERR, SURE, OK_NAME, ERR_NAME):
            self.error(diag.not_callable(self.c.spelling(head, node.span), node.span))
            return types.UNIT
        if types.PRELUDE_NAMES.get(head) is False:
            self.error(diag.stage1_feature(self.c.spelling(head, node.span), node.span))
            return types.UNIT
        pool = list(self.all_locals()) + self.c._name_pool(info)
        self.error(
            diag.unknown_identifier(self.c.spelling(head, node.span), node.span, pool)
        )
        # poison, not ``فاضي``: every consumer stays quiet from here on, so one
        # typo is one message (ARCHITECTURE §1, Part 4 §22)
        return types.ERROR

    def item_value(
        self, node: ast.Ident, item: Item, rest: list[str], expected: Type | None
    ) -> Type:
        # every ``return types.ERROR`` below follows a diagnostic that has
        # already been recorded (a private item, a const cycle, a bad global),
        # so the poison keeps this use from being blamed a second time
        if not self.c.visible(item, self.scope.module, node.span):
            return types.ERROR
        if item.kind == "const":
            value = self.c.item_const(item)
            if value is None:
                return types.ERROR
            return self.walk_fields(node, ConstRef(value), value.ty, rest)
        if item.kind in ("global", "extern-global"):
            var = self.c.item_global(item)
            if var is None:
                return types.ERROR
            return self.walk_fields(node, GlobalRef(var), var.ty, rest)
        if item.kind in ("fn", "extern-fn"):
            if rest:
                self.error(diag.unknown_field(item.name, rest[0], node.span))
                return types.UNIT
            target = self.c.instantiate_fn_item(item, (), node.span)
            if target is None:
                return types.UNIT
            node.resolved = FnRef(target)
            return types.FnPtrType(target.sig)
        if item.kind == "type":
            ty = self.c.instantiate_type(item, (), node.span)
            return self.type_member(node, ty, rest, expected)
        self.error(diag.not_a_place(node.span))
        return types.UNIT

    def type_member(
        self, node: ast.Ident, ty: Type, rest: list[str], expected: Type | None
    ) -> Type:
        """``لون.أحمر`` -- a payload-less variant used as a value."""
        if len(rest) == 1 and isinstance(ty, types.UnionType):
            info = ty.variant_named(rest[0])
            if info is not None:
                if info.has_payload:
                    self.error(
                        diag.wrong_arg_count(info.name, len(info.fields), 0, node.span)
                    )
                node.resolved = VariantRef(ty, info)
                return ty
            self.error(
                diag.unknown_variant(
                    ty.key(), rest[0], node.span, [v.name for v in ty.variants]
                )
            )
            return ty
        self.error(diag.not_a_place(node.span))
        return types.UNIT

    def walk_fields(self, node: ast.Ident, base: Any, ty: Type, rest: list[str]) -> Type:
        """The tail of a dotted path that turned out to be field accesses."""
        chain: list[FieldRef] = []
        for position, name in enumerate(rest):
            owner = self.deref_all(ty)
            if types.is_error(owner):
                return types.ERROR  # already reported further in
            if isinstance(owner, types.StructType):
                info = owner.field_named(name)
                if info is None:
                    self.error(
                        diag.unknown_field(
                            owner.key(), name, node.span, [f.name for f in owner.fields]
                        )
                    )
                    return types.UNIT
                if not self.field_visible(owner, info, node.span):
                    return types.UNIT
                chain.append(FieldRef(info, owner))
                ty = info.type
                continue
            builtin = self.builtin_field(owner, name)
            if builtin is not None:
                # ``PathRef.builtin`` is what tells the code generator that the
                # last segment was ``.طول``/``.مؤشر`` and not the value itself:
                # without it ``أرقام`` and ``أرقام.طول`` resolve identically.
                rest_after = rest[position + 1 :]
                if rest_after:
                    self.error(diag.unknown_field(builtin.ty.key(), rest_after[0], node.span))
                    return types.UNIT
                node.resolved = PathRef(base, chain, builtin)
                return builtin.ty
            self.error(diag.unknown_field(owner.key(), name, node.span))
            return types.UNIT
        node.resolved = PathRef(base, chain) if chain else base
        return ty

    def field_writable(self, ref: FieldRef) -> bool:
        """Part 4 §5: ``عام(قراءة)`` is assignable only inside the declaring module."""
        key = (self.c.base_key(ref.owner), ref.info.name)
        if key not in self.c.read_only_fields:
            return True
        module = (
            ref.owner.module
            if isinstance(ref.owner, (types.StructType, types.UnionType))
            else ""
        )
        return module == self.scope.module.path

    def field_visible(self, owner: Type, info: types.FieldInfo, span: Span) -> bool:
        if info.is_pub:
            return True
        module = owner.module if isinstance(owner, (types.StructType, types.UnionType)) else ""
        if module == self.scope.module.path:
            return True
        self.error(diag.private_item(info.name, module, span))
        return False

    def builtin_field(self, owner: Type, name: str) -> BuiltinField | None:
        """``.طول`` and ``.مؤشر`` of ``نص``, a slice and an array (Part 7 §3)."""
        if isinstance(owner, (types.StrType, types.SliceType)):
            if name == LEN:
                return BuiltinField(name, types.USIZE)
            if name == PTR:
                # Part 4 §1.1/§1.2: ``نص`` is ``*ثابت بايت`` + ``مقاس``; a slice
                # is ``{*ت, مقاس}`` and keeps its own constness.
                if isinstance(owner, types.StrType):
                    return BuiltinField(name, types.PointerType(True, types.U8))
                return BuiltinField(
                    name, types.PointerType(owner.is_const, owner.elem)
                )
        if isinstance(owner, types.ArrayType) and name == LEN:
            return BuiltinField(name, types.USIZE)
        return None

    def field(self, node: ast.Field, expected: Type | None) -> Type:
        if node.index is not None:
            self.error(diag.not_in_subset("عناصر الأزواج (tuples)", node.span))
            return types.UNIT
        name = node.name or ""
        as_type = self.type_of_expr_node(node.base)
        if as_type is not None:
            self.error(diag.not_a_place(node.span))
            return types.UNIT
        base_ty = self.sub(node, "base")
        owner = self.deref_all(base_ty)
        if isinstance(base_ty, types.PointerType) and self.unsafe == 0:
            self.error(diag.unsafe_required("فك المؤشر", node.span))
        if isinstance(owner, types.StructType):
            info = owner.field_named(name)
            if info is not None:
                if not self.field_visible(owner, info, node.span):
                    return types.UNIT
                node.resolved = FieldRef(info, owner)
                return info.type
        builtin = self.builtin_field(owner, name)
        if builtin is not None:
            node.resolved = builtin
            return builtin.ty
        if types.is_error(owner):
            return types.ERROR  # already reported further in
        candidates = (
            [f.written for f in owner.fields] if isinstance(owner, types.StructType) else []
        )
        self.error(
            diag.unknown_field(
                owner.key(), self.c.spelling(name, node.span), node.span, candidates
            )
        )
        return types.UNIT

    def type_of_expr_node(self, node: Any) -> Type | None:
        """Does this expression *denote a type* (``نقطة``, ``صندوق[ص٦٤]``)?"""
        if isinstance(node, ast.GenericInstance):
            return node.ty
        if isinstance(node, ast.Ident) and self.lookup_local(node.path[0]) is None:
            if len(node.path) == 1:
                bound = self.scope.generics.get(node.path[0])
                if bound is not None:
                    return bound
                found = self.c._lookup_name(self.scope.module, node.path[0], None)
            else:
                module = self.c._module_of_path(self.scope.module, node.path[:-1])
                found = module.items.get(node.path[-1]) if module is not None else None
            if isinstance(found, Type):
                return found
            if isinstance(found, Item) and found.kind == "type":
                return self.c.instantiate_type(found, (), node.span)
        if isinstance(node, ast.Index):
            as_type = self.c.type_from_expr(node)
            if as_type is not None and self.c.names_a_generic(
                node.base, self.scope, self.all_locals()
            ):
                return self.c.resolve_type(as_type, self.scope)
        return None

    # -- operators ---------------------------------------------------------- #

    def numeric_pair(self, left: ast.Expr, right: ast.Expr, span: Span) -> Type | None:
        """The common type of two operands (Part 4 §2: literals and widening only)."""
        lt, rt = left.ty or types.UNIT, right.ty or types.UNIT
        if lt == types.NEVER:
            return rt
        if rt == types.NEVER:
            return lt
        if types.is_untyped(lt) and types.is_untyped(rt):
            if isinstance(lt, types.UntypedFloatType) or isinstance(rt, types.UntypedFloatType):
                return types.UNTYPED_FLOAT
            return types.UNTYPED_INT
        if types.is_untyped(lt):
            self.adopt(left, rt)
            return rt
        if types.is_untyped(rt):
            self.adopt(right, lt)
            return lt
        if lt == rt:
            return lt
        if widens(lt, rt):
            return rt
        if widens(rt, lt):
            return lt
        return None

    def blame_span(self, span: Span) -> Span:
        """Where an error inside an instantiated generic body is reported (§5)."""
        found = self.c.blame_of.get(self.fn.symbol)
        return found if (found is not None and self.fn.type_args) else span

    def unary(self, node: ast.Unary, expected: Type | None) -> Type:
        op = node.op
        if op is ast.UnaryOp.NOT:
            self.sub(node, "operand", types.BOOL)
            self.coerce(node.operand, types.BOOL, "«مش»")
            return types.BOOL
        if op is ast.UnaryOp.ADDR:
            inner = self.expr(node.operand)
            if not self.is_place(node.operand):
                self.error(diag.not_a_place(node.operand.span))
                return types.RefType(True, inner)
            writable, _name, _span, _why = self.mutability(node.operand)
            return types.RefType(not writable, inner)
        if op is ast.UnaryOp.DEREF:
            inner = self.sub(node, "operand")
            if isinstance(inner, types.PointerType):
                if self.unsafe == 0:
                    self.error(diag.unsafe_required("فك المؤشر", node.span))
                return inner.elem
            if isinstance(inner, types.RefType):
                return inner.elem
            if isinstance(inner, types.OptionalType) and isinstance(
                inner.inner, types.PointerType
            ):
                # ARCHITECTURE §7: a null ``*ت؟`` where a value was required.
                # There is no implicit ``*ت؟ → *ت`` (Part 4 §3), so the null is
                # tested here and the trap says so.
                if self.unsafe == 0:
                    self.error(diag.unsafe_required("فك المؤشر", node.span))
                node.resolved = self.c.trap(TrapKind.NULL_POINTER, node.span)
                return inner.inner.elem
            self.error(diag.type_mismatch("مؤشر أو مرجع", inner.key(), node.span, "«*»"))
            return types.UNIT
        if op is ast.UnaryOp.NEG and isinstance(node.operand, ast.IntLit):
            # ``-١٢٨`` is one literal for range checking: ``١٢٨`` on its own
            # would not fit ``ص٨`` (Part 4 §2).
            target = expected if isinstance(expected, types.IntType) else None
            if target is not None:
                self.adopt_negated(node.operand, target)
                return target
            node.operand.ty = types.UNTYPED_INT
            return types.UNTYPED_INT
        inner = self.sub(node, "operand", expected)
        if op is ast.UnaryOp.NEG:
            if types.is_untyped(inner):
                return inner
            if types.is_float(inner):
                return inner
            if types.is_integer(inner):
                if not types.is_signed(inner):
                    self.error(
                        diag.type_mismatch("عدد بإشارة", inner.key(), node.span, "«-»")
                    )
                elif self.unchecked == 0:
                    node.resolved = self.c.trap(TrapKind.OVERFLOW, node.span)
                return inner
            self.error(diag.type_mismatch("رقم", inner.key(), node.span, "«-»"))
            return inner
        if op is ast.UnaryOp.BIT_NOT:
            if types.is_integer(inner) or types.is_untyped(inner):
                return inner
            self.error(diag.type_mismatch("عدد صحيح", inner.key(), node.span, "«~»"))
            return inner
        return inner

    def binary(self, node: ast.Binary, expected: Type | None) -> Type:
        op = node.op
        if op in (ast.BinaryOp.EQ, ast.BinaryOp.NE):
            # Part 4 §4: ``س == مفيش`` is defined for every optional type, in
            # عين-٠ too -- a tag test, or a null test for a niche layout.
            for side, other in (("left", "right"), ("right", "left")):
                none_lit = getattr(node, other)
                if not isinstance(none_lit, ast.NoneLit):
                    continue
                found = self.sub(node, side)
                self.settle(getattr(node, side))
                found = getattr(node, side).ty or found
                if not isinstance(found, types.OptionalType):
                    self.error(
                        diag.type_mismatch("اختيار", found.key(), node.span, "«== مفيش»")
                    )
                    found = types.OptionalType(found)
                none_lit.ty = found
                return types.BOOL
        if op in _LOGICALS:
            self.sub(node, "left", types.BOOL)
            self.coerce(node.left, types.BOOL, "«و»/«أو»")
            self.sub(node, "right", types.BOOL)
            self.coerce(node.right, types.BOOL, "«و»/«أو»")
            return types.BOOL
        hint = None if op in _COMPARISONS or op in _SHIFTS else expected
        self.sub(node, "left", hint)
        self.sub(node, "right", None if op in _SHIFTS else hint)
        return self.binary_result(op, node.left, node.right, node.span, None, node)

    def const_int(self, node: ast.Expr) -> int | None:
        """The value of ``node`` when it is a compile-time integer, else ``None``.

        Deliberately silent and deliberately small.  ``Checker.fold`` reports
        ``not_constant`` for anything it cannot evaluate, which is right for a
        ``ثابت`` initializer and wrong here: this only asks whether the two
        operands of a ``+ - *`` happen to be known.
        """
        while isinstance(node, ast.Paren):
            node = node.inner
        if isinstance(node, ast.IntLit):
            return node.value
        if isinstance(node, ast.ByteLit):
            return node.value
        if isinstance(node, ast.Unary) and node.op is ast.UnaryOp.NEG:
            inner = self.const_int(node.operand)
            return None if inner is None else -inner
        if isinstance(node, ast.Cast):
            inner = self.const_int(node.value)
            if inner is None or not isinstance(node.ty, types.IntType):
                return None
            return Checker._wrap(inner, node.ty)  # a cast truncates, never traps
        if isinstance(node, (ast.Ident, ast.Field)) and isinstance(node.resolved, ConstRef):
            value = node.resolved.value
            if isinstance(value, ConstInt):
                return value.value
            return None
        if isinstance(node, ast.Binary) and node.op in _MAY_OVERFLOW:
            left = self.const_int(node.left)
            right = self.const_int(node.right)
            if left is None or right is None:
                return None
            return _arith_int(node.op, left, right)
        return None

    def binary_result(
        self,
        op: ast.BinaryOp,
        left: ast.Expr,
        right: ast.Expr,
        span: Span,
        forced: Type | None = None,
        node: Any = None,  # ast.Expr | ast.Assign -- whatever carries ``resolved``
    ) -> Type:
        left_ty = left.ty or types.UNIT
        right_ty = right.ty or types.UNIT

        if op in _SHIFTS:
            if types.is_untyped(left_ty):
                self.adopt(left, forced or types.default_type(left_ty))
                left_ty = left.ty or left_ty
            # Part 4 §2 and the Part 3 §6 table: "the count may be any
            # **unsigned** type or an untyped literal".
            literal_count = types.is_untyped(right_ty)
            self.settle(right)
            right_ty = right.ty or right_ty
            if not types.is_integer(left_ty):
                self.error(diag.type_mismatch("عدد صحيح", left_ty.key(), span, "الإزاحة"))
            elif not types.is_integer(right_ty):
                self.error(diag.type_mismatch("عدد صحيح", right_ty.key(), span, "عدد الإزاحة"))
            elif types.is_signed(right_ty) and not literal_count:
                self.error(
                    diag.type_mismatch(
                        "عدد صحيح من غير إشارة", right_ty.key(), span, "عدد الإزاحة"
                    )
                )
            elif node is not None and self.unchecked == 0:
                node.resolved = self.c.trap(TrapKind.SHIFT_OUT_OF_RANGE, span)
            return left_ty

        # pointer arithmetic and difference (Part 4 §15)
        if isinstance(left_ty, types.PointerType) and op in (
            ast.BinaryOp.ADD,
            ast.BinaryOp.SUB,
        ):
            if self.unsafe == 0:
                self.error(diag.unsafe_required("حساب المؤشرات", span))
            if isinstance(right_ty, types.PointerType):
                if right_ty.elem != left_ty.elem:
                    self.error(diag.type_mismatch(left_ty.key(), right_ty.key(), span))
                return types.ISIZE
            self.settle(right)
            if not types.is_integer(right.ty or types.UNIT):
                self.error(diag.type_mismatch("عدد صحيح", right_ty.key(), span, "المؤشر"))
            return left_ty

        common = self.numeric_pair(left, right, span)
        if common is None:
            self.error(diag.type_mismatch(left_ty.key(), right_ty.key(), span))
            return types.BOOL if op in _COMPARISONS else left_ty

        if op in _COMPARISONS:
            if types.is_untyped(common):
                # ``٣ > ٥`` compares two literals: they settle on their default
                # types before the comparison, like any other operand pair.
                common = types.default_type(common)
                self.adopt(left, common)
                self.adopt(right, common)
            if not self.comparable(common, op):
                self.error(
                    diag.no_operator_for_type_argument(
                        common.key(), op.value, self.blame_span(span)
                    )
                )
            elif isinstance(common, types.PointerType) and op in _ORDERINGS and self.unsafe == 0:
                self.error(diag.unsafe_required("مقارنة المؤشرات", span))
            elif isinstance(common, types.StrType) and node is not None:
                # ARCHITECTURE §9.2: byte comparison through ``ذاكرة.قارن``.
                node.resolved = StrCompare(self.c.memcmp(span), op)
            return types.BOOL

        if op in _INT_ONLY and not (
            types.is_integer(common) or isinstance(common, types.UntypedIntType)
        ):
            self.error(diag.type_mismatch("عدد صحيح", common.key(), span))
            return common
        if not types.is_numeric(common):
            self.error(diag.type_mismatch("رقم", common.key(), span))
            return common
        if node is not None and types.is_integer(common):
            if op is ast.BinaryOp.DIV or op is ast.BinaryOp.REM:
                node.resolved = DividePlan(
                    self.c.trap(TrapKind.DIVIDE_BY_ZERO, span),
                    self.c.trap(TrapKind.DIVIDE_OVERFLOW, span)
                    if types.is_signed(common)
                    else None,
                )
            elif op in _MAY_OVERFLOW and self.unchecked == 0:
                # Part 4 §2: "a compile-time-known overflow (``(٢٥٥ زي ط٨) + ١``)
                # is a compile error" -- and a value proved to fit needs no
                # run-time check at all (ARCHITECTURE §7).
                left_value = self.const_int(left)
                right_value = self.const_int(right)
                known = (
                    None
                    if left_value is None or right_value is None
                    else _arith_int(op, left_value, right_value)
                )
                if known is None:
                    node.resolved = self.c.trap(TrapKind.OVERFLOW, span)
                elif isinstance(common, types.IntType) and not common.fits(known):
                    self.error(diag.literal_out_of_range(str(known), common.key(), span))
        return common

    def comparable(self, ty: Type, op: ast.BinaryOp) -> bool:
        """Part 4 §5 / Part 6 §2.4: what ``== ≠`` and ``< > ≤ ≥`` accept in عين-٠."""
        if types.is_numeric(ty) or isinstance(ty, (types.CharType, types.StrType)):
            return True
        if isinstance(ty, (types.PointerType, types.RefType)):
            return True
        if isinstance(ty, types.TypeVar):
            return True
        if op in _ORDERINGS:
            return False
        if isinstance(ty, types.BoolType):
            return True
        if isinstance(ty, types.UnionType):
            return ty.is_payload_less
        return False

    def cast(self, node: ast.Cast) -> Type:
        target = self.c.resolve_type(node.type, self.scope)
        source = self.sub(node, "value")
        if types.is_untyped(source) and isinstance(
            target, (types.PointerType, types.FnPtrType)
        ):
            # Part 4 §1.4: an untyped literal adopts the type its context
            # demands, and Part 4 §3 spells the pointer edge as ``مقاس`` --
            # so ``0x4000_0000 زي *ط٣٢`` (Part 4 §15, verbatim) must settle on
            # ``مقاس``, not on the ``ص٦٤`` default.
            if isinstance(source, types.UntypedIntType):
                self.adopt(node.value, types.USIZE)
        self.settle(node.value)
        source = node.value.ty or source
        if self.cast_ok(source, target, node):
            return target
        self.error(
            diag.cast_not_allowed(
                source.key(), target.key(), node.span, self.cast_advice(source, target)
            )
        )
        return target

    @staticmethod
    def cast_advice(source: Type, target: Type) -> str:
        """What Part 4 §3 says to write instead, for this pair."""
        if isinstance(target, types.BoolType):
            return "استعمل «≠ ٠»"
        if isinstance(target, types.CharType):
            return "حوّل لنوع من غير إشارة الأول، أو استعمل «حرف.من_رقم(ن)»"
        if isinstance(target, (types.PointerType, types.FnPtrType)):
            return "المؤشرات بتتحول من «مقاس» بس"
        if isinstance(source, types.UnionType):
            return "الاتحادات اللي من غير حمولة بس هي اللي بتتحول لعدد"
        if isinstance(target, types.UnionType):
            return "استعمل «النوع.من_رقم(ن)»"
        return ""

    def cast_ok(self, source: Type, target: Type, node: ast.Cast) -> bool:
        if source == target:
            return True
        int_like = (types.IntType, types.CharType, types.BoolType)
        if isinstance(source, types.IntType) and isinstance(target, types.IntType):
            return True
        if isinstance(source, types.IntType) and isinstance(target, types.FloatType):
            return True
        if isinstance(source, types.FloatType) and isinstance(target, types.IntType):
            node.resolved = self.c.trap(TrapKind.FLOAT_TO_INT, node.span)
            return True
        if isinstance(source, types.FloatType) and isinstance(target, types.FloatType):
            return True
        if isinstance(source, types.BoolType) and isinstance(target, types.IntType):
            return True
        if isinstance(source, types.CharType) and isinstance(target, types.IntType):
            return True
        if isinstance(source, types.IntType) and isinstance(target, types.CharType):
            if source.signed:
                self.error(
                    diag.cast_not_allowed(
                        source.key(),
                        target.key(),
                        node.span,
                        self.cast_advice(source, target),
                    )
                )
                return True
            node.resolved = self.c.trap(TrapKind.INT_TO_CHAR, node.span)
            return True
        if isinstance(source, types.UnionType) and isinstance(target, types.IntType):
            return source.is_payload_less
        pointerish = (types.PointerType, types.FnPtrType, types.RefType)
        if isinstance(source, pointerish) and isinstance(target, (types.PointerType, types.FnPtrType)):
            if self.unsafe == 0:
                self.error(diag.unsafe_required("تحويل المؤشرات", node.span))
            return True
        if isinstance(source, pointerish) and target == types.USIZE:
            if self.unsafe == 0:
                self.error(diag.unsafe_required("تحويل المؤشرات", node.span))
            return True
        if source == types.USIZE and isinstance(target, (types.PointerType, types.FnPtrType)):
            if self.unsafe == 0:
                self.error(diag.unsafe_required("تحويل المؤشرات", node.span))
            return True
        return False

    # -- indexing and slicing ------------------------------------------------ #

    def index(self, node: ast.Index, expected: Type | None) -> Type:
        if isinstance(node.index, ast.Range):
            sliced = ast.SliceExpr(node.span, node.base, node.index.low, node.index.high)
            if node.index.inclusive and node.index.high is not None:
                one = ast.IntLit(node.index.high.span.at_end(), 1)
                sliced.high = ast.Binary(
                    node.index.high.span, ast.BinaryOp.ADD, node.index.high, one
                )
            ty = self.slice_expr(sliced)
            sliced.ty = ty
            self.rewrites[id(node)] = sliced
            node.ty = ty
            return ty
        as_type = self.type_of_expr_node(node)
        if as_type is not None:
            self.error(diag.not_a_place(node.span))
            return types.UNIT
        base_ty = self.sub(node, "base")
        if types.is_error(base_ty):
            return types.ERROR  # already reported; the index is not blamed either
        self.sub(node, "index")
        self.settle(node.index)
        index_ty = node.index.ty or types.UNIT
        if types.is_error(index_ty):
            return types.ERROR
        if not types.is_integer(index_ty):
            self.error(diag.type_mismatch("عدد صحيح", index_ty.key(), node.index.span, "الفهرس"))
        owner = base_ty
        if isinstance(owner, types.RefType):
            owner = owner.elem
        if isinstance(owner, types.ArrayType):
            constant = node.index.value if isinstance(node.index, ast.IntLit) else None
            if constant is not None and 0 <= constant < owner.length:
                node.resolved = None
            elif constant is not None:
                self.error(diag.index_out_of_bounds(constant, owner.length, node.index.span))
            else:
                node.resolved = self.c.trap(TrapKind.INDEX_OUT_OF_BOUNDS, node.span)
            return owner.elem
        if isinstance(owner, types.SliceType):
            node.resolved = self.c.trap(TrapKind.INDEX_OUT_OF_BOUNDS, node.span)
            return owner.elem
        if isinstance(owner, types.PointerType):
            if self.unsafe == 0:
                self.error(diag.unsafe_required("فهرسة المؤشر", node.span))
            return owner.elem
        if isinstance(owner, types.StructType):
            return self.list_index(node, owner)
        self.error(diag.not_indexable(owner.key(), node.span))
        return types.UNIT

    def list_index(self, node: ast.Index, owner: types.StructType) -> Type:
        """``ق[ي]`` on a ``قايمة[ت]`` — a compiler-known place (Part 6 §2.10).

        Read, assigned, addressed, a field base or a receiver, bounds-checked
        against the ``عام(قراءة)`` field ``.طول``; the list must be mutable to
        be written through, exactly like an array element.
        """
        pointer = owner.field_named(PTR)
        length = owner.field_named(LEN)
        if (
            self.c.base_key(owner) != self.c.list_key
            or not self.c.list_key
            or pointer is None
            or length is None
            or len(owner.targs) != 1
        ):
            self.error(diag.not_indexable(owner.key(), node.span))
            return types.UNIT
        elem = owner.targs[0]
        trap = self.c.trap(TrapKind.INDEX_OUT_OF_BOUNDS, node.span)
        node.resolved = ListIndex(elem, pointer, length, trap)
        return elem

    def slice_expr(self, node: ast.SliceExpr) -> Type:
        base_ty = self.sub(node, "base")
        for attr in ("low", "high"):
            bound = getattr(node, attr)
            if bound is not None:
                self.sub(node, attr, types.USIZE)
                self.settle(bound)
                if not types.is_integer(getattr(node, attr).ty or types.UNIT):
                    self.error(diag.type_mismatch("عدد صحيح", "…", bound.span, "الشريحة"))
        owner = base_ty
        if isinstance(owner, types.RefType):
            owner = owner.elem
        node.resolved = self.c.trap(TrapKind.SLICE_OUT_OF_RANGE, node.span)
        if isinstance(owner, types.ArrayType):
            if not self.is_place(node.base):
                self.error(diag.not_a_place(node.base.span))
            writable, _n, _s, _why = self.mutability(node.base)
            return types.SliceType(not writable, owner.elem)
        if isinstance(owner, types.SliceType):
            return owner
        if isinstance(owner, types.StrType):
            return types.STR
        self.error(diag.not_indexable(owner.key(), node.span))
        return types.UNIT

    # -- literals ------------------------------------------------------------ #

    def array_lit(self, node: ast.ArrayLit, expected: Type | None) -> Type:
        elem: Type | None = expected.elem if isinstance(expected, types.ArrayType) else None
        if elem is None and isinstance(expected, types.SliceType):
            elem = expected.elem
        for index in range(len(node.items)):
            self.sub(node, "items", elem, index=index)
            if elem is not None:
                self.coerce(node.items[index], elem, "عنصر المصفوفة")
        if elem is None:
            if not node.items:
                self.error(diag.cannot_infer("نوع المصفوفة", node.span))
                return types.ArrayType(0, types.UNIT)
            elem = self.settle(node.items[0])
            for item in node.items[1:]:
                self.coerce(item, elem, "عنصر المصفوفة")
        if isinstance(expected, types.ArrayType) and expected.length != len(node.items):
            self.error(
                diag.wrong_arg_count(
                    "المصفوفة", expected.length, len(node.items), node.span
                )
            )
        return types.ArrayType(len(node.items), elem)

    def array_repeat(self, node: ast.ArrayRepeat, expected: Type | None) -> Type:
        elem = expected.elem if isinstance(expected, types.ArrayType) else None
        self.sub(node, "value", elem)
        if elem is None:
            elem = self.settle(node.value)
        else:
            self.coerce(node.value, elem, "عنصر المصفوفة")
        count = self.c.const_int(node.count, self.scope, types.USIZE)
        node.count.ty = types.USIZE
        if count is None or count < 0:
            count = 0
        return types.ArrayType(count, elem)

    def struct_lit(self, node: ast.StructLit, expected: Type | None) -> Type:
        if node.path is None:
            ty = self.scope.self_type
            if ty is None:
                self.error(diag.cannot_infer("نوع «ده»", node.span))
                return types.UNIT
        else:
            as_type = self.c.type_from_expr(node.path)
            if as_type is None:
                self.error(diag.not_a_type(node.path.span))
                return types.UNIT
            ty = self.c.resolve_type(as_type, self.scope)
        if not isinstance(ty, types.StructType):
            self.error(diag.not_in_subset("الحرفية دي", node.span))
            return ty
        given: dict[str, ast.FieldInit] = {}
        for written in node.fields:
            if written.name in given:
                self.error(
                    diag.duplicate_declaration(
                        written.name, written.name_span, given[written.name].name_span
                    )
                )
            given[written.name] = written
        values: list[tuple[types.FieldInfo, Any]] = []
        missing: list[str] = []
        for info in ty.fields:
            written = given.pop(info.name, None)
            if written is not None:
                if not self.field_visible(ty, info, written.name_span):
                    continue
                self.sub(written, "value", info.type)
                self.coerce(written.value, info.type, f"الحقل «{info.written}»")
                values.append((info, written.value))
            elif info.default is not None:
                folded = self.c.fold(
                    info.default, Scope(self.scope.module, {}, ty), info.type
                )
                if folded is None:
                    continue
                values.append((info, self.c.materialize_const(folded, info.type, node.span)))
            else:
                missing.append(info.written)
        for extra in given.values():
            self.error(
                diag.unknown_field(
                    ty.key(),
                    self.c.spelling(extra.name, extra.name_span),
                    extra.name_span,
                    [f.written for f in ty.fields],
                )
            )
        if missing:
            self.error(diag.missing_field(ty.key(), missing, node.span))
        node.resolved = StructLitPlan(ty, values)
        if node.path is not None:
            self.c.tag_type_denoting(node.path, ty)
        return ty

    # -- intrinsics (Part 2 §9.5, Part 6 §2.9) ------------------------------- #

    def intrinsic(self, node: ast.Intrinsic, expected: Type | None) -> Type:
        name = node.name
        if name in (SIZE_OF, ALIGN_OF, OFFSET_OF):
            value = self.c.fold(node, self.scope, types.USIZE)
            if value is None:
                return types.USIZE
            node.resolved = ConstRef(value)
            return types.USIZE
        if name == UNINIT:
            if expected is None:
                self.error(diag.cannot_infer("نوع «@مش_مهيأ»", node.span))
                return types.UNIT
            node.resolved = ConstUndef(expected)
            if self.unsafe == 0 and self.has_invalid_patterns(expected):
                self.error(diag.unsafe_required("«@مش_مهيأ» للنوع ده", node.span))
            return expected
        if name == TRAP:
            node.resolved = self.c.trap(TrapKind.UNREACHABLE, node.span)
            return types.NEVER
        args = [self.as_value(a) for a in node.args]
        if name == BITCAST:
            if len(args) != 2:
                self.error(diag.wrong_arg_count(name, 2, len(args), node.span))
                return types.UNIT
            target = self.c.type_argument(args[0], self.scope) or types.UNIT
            source = self.expr(args[1])
            self.settle(args[1])
            source = args[1].ty or source
            if self.unsafe == 0:
                self.error(diag.unsafe_required("«@فسّر»", node.span))
            try:
                if types.size_of(target) != types.size_of(source):
                    self.error(
                        diag.cast_not_allowed(
                            source.key(),
                            target.key(),
                            node.span,
                            "«@فسّر» بيشتغل بين نوعين بنفس الحجم بالظبط",
                        )
                    )
            except ValueError:
                self.error(diag.not_a_type(node.span))
            return target
        if name == NARROW:
            if len(args) != 2:
                self.error(diag.wrong_arg_count(name, 2, len(args), node.span))
                return types.UNIT
            target = self.c.type_argument(args[0], self.scope) or types.S64
            source = self.expr(args[1])
            self.settle(args[1])
            if not types.is_integer(target) or not types.is_integer(args[1].ty or types.UNIT):
                self.error(
                    diag.cast_not_allowed(
                        (args[1].ty or types.UNIT).key(),
                        target.key(),
                        node.span,
                        "«@ضيّق» بياخد عددين صحيحين بس",
                    )
                )
            node.resolved = self.c.trap(TrapKind.NARROW, node.span)
            return target
        if name == HASH:
            if len(args) != 1:
                self.error(diag.wrong_arg_count(name, 1, len(args), node.span))
                return types.U64
            ty = self.expr(args[0])
            self.settle(args[0])
            ty = args[0].ty or ty
            if not self.hashable(ty):
                self.error(
                    diag.no_operator_for_type_argument(
                        ty.key(), "@هاش", self.blame_span(node.span)
                    )
                )
            return types.U64
        if name in BIT_INTRINSICS or name in ROTATE_INTRINSICS or name == MULHI_INTRINSIC:
            want = 1 if name in BIT_INTRINSICS else 2
            if len(args) != want:
                self.error(diag.wrong_arg_count(name, want, len(args), node.span))
                return types.U64
            ty = self.expr(args[0])
            self.settle(args[0])
            ty = args[0].ty or ty
            if not types.is_integer(ty):
                self.error(diag.type_mismatch("عدد صحيح", ty.key(), node.span))
            for extra in args[1:]:
                self.expr(extra, ty if name == MULHI_INTRINSIC else types.U32)
                self.settle(extra)
            return ty
        if name in OVERFLOW_INTRINSICS:
            if len(args) != 2:
                self.error(diag.wrong_arg_count(name, 2, len(args), node.span))
                return types.UNIT
            left = self.expr(args[0])
            right = self.expr(args[1], left if not types.is_untyped(left) else None)
            common = self.numeric_pair(args[0], args[1], node.span)
            if common is None or not types.is_integer(self.settle(args[0])):
                self.error(diag.type_mismatch("عدد صحيح", (common or left).key(), node.span))
                return types.UNIT
            self.coerce(args[1], common, "«@جمع_بفيض»")
            return self.overflow_struct(common, node.span)
        if name in (VOLATILE_READ, VOLATILE_WRITE):
            if self.unsafe == 0:
                self.error(diag.unsafe_required("الوصول المتقلب", node.span))
            if not args:
                self.error(diag.wrong_arg_count(name, 1, 0, node.span))
                return types.UNIT
            pointer = self.expr(args[0])
            if not isinstance(pointer, types.PointerType):
                self.error(diag.type_mismatch("مؤشر", pointer.key(), node.span))
                return types.UNIT
            if name == VOLATILE_READ:
                return pointer.elem
            if len(args) == 2:
                self.expr(args[1], pointer.elem)
                self.coerce(args[1], pointer.elem, "«@اكتب_متقلب»")
            return types.UNIT
        self.error(diag.not_in_subset(f"@{name}", node.span))
        return types.UNIT

    def overflow_struct(self, elem: Type, span: Span) -> Type:
        """``فيض[ت]`` from the prelude -- what ``@جمع_بفيض`` and friends return."""
        item = self.c.universe.get(fold("فيض"))
        if not isinstance(item, Item):
            self.error(diag.unknown_identifier("فيض", span))
            return types.UNIT
        return self.c.instantiate_type(item, (elem,), span)

    @staticmethod
    def hashable(ty: Type) -> bool:
        return isinstance(
            ty,
            (
                types.IntType,
                types.CharType,
                types.BoolType,
                types.StrType,
                types.PointerType,
                types.TypeVar,
            ),
        ) or (isinstance(ty, types.UnionType) and ty.is_payload_less)

    @staticmethod
    def has_invalid_patterns(ty: Type) -> bool:
        """Part 4 §13.1 rule 6: types whose uninitialized bits are undefined."""
        if isinstance(ty, (types.BoolType, types.CharType, types.UnionType,
                           types.OptionalType, types.RefType, types.ResultType)):
            return True
        if isinstance(ty, types.ArrayType):
            return Body.has_invalid_patterns(ty.elem)
        if isinstance(ty, types.StructType):
            return any(Body.has_invalid_patterns(f.type) for f in ty.fields)
        return False

    # -- control flow -------------------------------------------------------- #

    def if_expr(self, node: ast.If, expected: Type | None) -> Type:
        """``لو`` as statement and expression, with the branch join of Part 4 §5.

        Definite assignment (Part 4 §1.3) merges the arms: a name counts as
        written after the chain only when every arm that can fall through wrote
        it, which is why an ``والا``-less chain adds nothing.
        """
        results: list[Type] = []
        before = set(self.assigned)
        survivors: list[set[int]] = []
        diverged = True
        for branch in node.branches:
            binding = isinstance(branch.cond, ast.BindCond)
            if binding:
                self.scopes.append({})
            try:
                self.assigned = set(before)
                if isinstance(branch.cond, ast.BindCond):
                    self.bind_cond(branch.cond, "«لو فيه»")
                else:
                    assert isinstance(branch.cond, ast.ExprCond)
                    self.sub(branch.cond, "expr", types.BOOL)
                    self.coerce(branch.cond.expr, types.BOOL, "شرط «لو»")
                ty = self.block(branch.body, expected)
            finally:
                if binding:
                    self.scopes.pop()
            results.append(ty)
            branch.body.ty = ty
            if ty != types.NEVER:
                diverged = False
                survivors.append(set(self.assigned))
        if node.else_body is not None:
            self.assigned = set(before)
            ty = self.block(node.else_body, expected)
            results.append(ty)
            node.else_body.ty = ty
            if ty != types.NEVER:
                diverged = False
                survivors.append(set(self.assigned))
        else:
            diverged = False
            results.append(types.UNIT)
            survivors.append(set(before))
        self.assigned = set(before)
        if survivors:
            common = set(survivors[0])
            for extra in survivors[1:]:
                common &= extra
            self.assigned |= common
        if diverged:
            return types.NEVER
        bodies: list[ast.Expr] = [b.body for b in node.branches]
        if node.else_body is not None:
            bodies.append(node.else_body)
        return self.join(results, node.span, expected, bodies)

    def join(
        self,
        branches: list[Type],
        span: Span,
        expected: Type | None,
        nodes: list[ast.Expr] | None = None,
        context: str = "",
    ) -> Type:
        """The type of an ``لو``/``شوف``/``لف`` used as an expression (Part 4 §5).

        ``nodes`` are the branch bodies, so an arm that produced an untyped
        literal (``_ يبقى ٠`` beside an arm that produced a ``مقاس``) adopts the
        joined type instead of defaulting to ``ص٦٤`` on its own.
        """
        real = [t for t in branches if t != types.NEVER]
        if not real:
            return types.NEVER
        result = expected
        if result is None:
            concrete = [t for t in real if not types.is_untyped(t)]
            result = concrete[0] if concrete else types.default_type(real[0])
            for other in concrete[1:]:
                if other == result:
                    continue
                if widens(result, other):
                    result = other
                elif not widens(other, result):
                    self.error(diag.type_mismatch(result.key(), other.key(), span))
                    return result
        for node in nodes or []:
            if node is None or node.ty is None:
                continue
            if types.is_untyped(node.ty):
                if self.untyped_fits(node.ty, result):
                    self.adopt(node, result)
                else:
                    self.error(
                        diag.type_mismatch(
                            result.key(), types.default_type(node.ty).key(), node.span
                        )
                    )
            elif expected is not None and node.ty != types.NEVER:
                # Part 4 §5: when the context hands down the type, every branch
                # must still *produce* it. Returning ``expected`` unchecked let
                # ``شوف``/``لو`` arms of the wrong type through, and the code
                # generator then read a value that was never there.
                self.coerce(node, result, context)
        return result

    def loop_expr(self, node: ast.Loop, expected: Type | None) -> Type:
        frame = LoopFrame(node.label, True, expected)
        before = set(self.assigned)
        self.loops.append(frame)
        self.block(node.body)
        self.loops.pop()
        # A ``لف`` is left only through an ``اخرج``, so what every one of them
        # had written is definitely assigned afterwards (Part 4 §1.3); a body
        # that falls off its own end just loops again.
        self.assigned = set(before)
        if frame.break_assigned:
            common = set(frame.break_assigned[0])
            for extra in frame.break_assigned[1:]:
                common &= extra
            self.assigned |= common
        result = frame.result if frame.result is not None else types.UNIT
        if types.is_untyped(result):
            # Nothing outside the loop can reach an ``اخرج ٧`` written inside
            # it, so the literal settles here rather than travelling untyped
            # into the code generator (Part 4 §1.4, ARCHITECTURE §3.3).
            result = types.default_type(result)
        if (
            frame.bare_break is not None
            and result is not types.UNIT
            and result is not types.NEVER
            and result is not types.ERROR
        ):
            self.error(
                diag.type_mismatch(
                    result.key(), types.UNIT.key(), frame.bare_break, "«اخرج» من غير قيمة"
                )
            )
        for value in frame.values:
            self.adopt(value, result)
        return result

    # ------------------------------------------------------------------ #
    # Optionals and results (Part 4 §4, Part 6 §2.5)                      #
    # ------------------------------------------------------------------ #

    def none_lit(self, node: ast.NoneLit, expected: Type | None) -> Type:
        """``مفيش`` — it has no type of its own; the context supplies one."""
        if isinstance(expected, types.OptionalType):
            return expected
        if expected is not None and not types.is_untyped(expected):
            self.error(
                diag.type_mismatch(expected.key(), "مفيش", node.span, "«مفيش»")
            )
            return expected
        self.error(diag.cannot_infer("نوع «مفيش»", node.span))
        return types.OptionalType(types.UNIT)

    def some(self, node: ast.Some, expected: Type | None) -> Type:
        """``فيه(س)`` — the optional constructor (Part 2 §9.2)."""
        want = expected.inner if isinstance(expected, types.OptionalType) else None
        found = self.sub(node, "value", want)
        if want is not None:
            self.coerce(node.value, want, "«فيه»")
            return expected
        self.settle(node.value)
        found = node.value.ty or found
        if found == types.NEVER or types.is_untyped(found):
            found = types.default_type(found)
        return types.OptionalType(found)

    def unwrapped(self, ty: Type) -> tuple[str, Type, Type | None]:
        """``(kind, value type, error type)`` of an optional or a result."""
        if isinstance(ty, types.OptionalType):
            return "optional", ty.inner, None
        if isinstance(ty, types.ResultType):
            return "result", ty.ok, ty.err
        return "", ty, None

    def propagate(self, node: ast.Propagate) -> Type:
        """Postfix ``؟`` (Part 4 §4): identical error types only in عين-٠."""
        found = self.sub(node, "value")
        self.settle(node.value)
        found = node.value.ty or found
        kind, value, err = self.unwrapped(found)
        ret = self.ret
        if kind == "result":
            assert err is not None
            if not isinstance(ret, types.ResultType):
                self.error(
                    diag.propagate_type_mismatch(err.key(), ret.key(), node.span)
                )
            elif ret.err != err:
                self.error(
                    diag.propagate_type_mismatch(err.key(), ret.err.key(), node.span)
                )
            return value
        if kind == "optional":
            if isinstance(ret, types.ResultType):
                self.error(diag.propagate_optional_in_result(node.span))
            elif not isinstance(ret, types.OptionalType):
                self.error(
                    diag.type_mismatch(ret.key(), found.key(), node.span, "«؟»")
                )
            return value
        self.error(
            diag.type_mismatch("اختيار أو نتيجة", found.key(), node.span, "«؟»")
        )
        return found

    def or_else(self, node: ast.OrElse, expected: Type | None) -> Type:
        """``س والا ق`` (Part 3 §6 level 15, Part 4 §4).

        The right-hand side is a value, a block, a diverging statement the
        parser already wrapped in a block, or a ``|غ| { … }`` catch binding; it
        must produce the left-hand side's payload type or diverge.
        """
        found = self.sub(node, "lhs")
        self.settle(node.lhs)
        found = node.lhs.ty or found
        kind, value, err = self.unwrapped(found)
        if not kind:
            self.error(
                diag.type_mismatch("اختيار أو نتيجة", found.key(), node.lhs.span, "«والا»")
            )
        previous = node.resolved if isinstance(node.resolved, OrElsePlan) else None
        catch: LocalSlot | None = None
        rhs = node.rhs
        if isinstance(rhs, ast.CatchBinding):
            if err is None:
                self.error(diag.not_in_subset("«والا |غ|» على اختيار", rhs.span))
                err = types.UNIT
            self.scopes.append({})
            try:
                catch = (
                    previous.catch
                    if previous is not None and previous.catch is not None
                    else self.new_slot(rhs.name, err, is_mut=False, span=rhs.name_span)
                )
                self.declare(rhs.name, catch, rhs.name_span)
                self.assigned.add(id(catch))
                self.block_value(rhs.body, value, "«والا»")
            finally:
                self.scopes.pop()
        else:
            self.sub(node, "rhs", value)
            if isinstance(node.rhs, ast.Block):
                self.block_value(node.rhs, value, "«والا»")
            else:
                self.coerce(node.rhs, value, "«والا»")
        if kind:
            node.resolved = OrElsePlan(kind, value, catch)
        return value

    def block_value(self, body: ast.Block, want: Type, context: str) -> None:
        """A block used as a value: it must produce ``want`` or diverge."""
        ty = body.ty if body.ty is not None else self.block(body, want)
        body.ty = ty
        if ty == types.NEVER:
            return
        if body.tail is not None:
            self.coerce(body.tail, want, context)
        elif want != types.UNIT:
            self.error(
                diag.type_mismatch(want.key(), types.UNIT.key(), body.span.at_end(), context)
            )

    def sure_call(self, node: ast.Call) -> Type:
        """``أكيد(س)`` — unwrap or trap with the source location (§9.2)."""
        if len(node.args) != 1:
            self.error(diag.wrong_arg_count("أكيد", 1, len(node.args), node.span))
            if not node.args:
                return types.UNIT
        found = self.sub(node.args[0], "value")
        self.settle(node.args[0].value)
        found = node.args[0].value.ty or found
        kind, value, _err = self.unwrapped(found)
        if not kind:
            self.error(
                diag.type_mismatch("اختيار أو نتيجة", found.key(), node.span, "«أكيد»")
            )
            return found
        # a node re-checked by generic argument inference keeps its first site
        if isinstance(node.resolved, SureCall):
            trap = node.resolved.trap
        else:
            trap = self.c.trap(
                TrapKind.UNWRAP_NONE if kind == "optional" else TrapKind.UNWRAP_ERROR,
                node.span,
            )
        node.resolved = SureCall(kind, value, trap)
        node.callee.ty = types.FnPtrType(types.FnType((found,), value))
        node.callee.resolved = node.resolved
        return value

    def result_ctor(self, node: ast.Call, which: str, expected: Type | None) -> Type:
        """``تمام(ق)`` / ``مشكلة(غ)`` — the built-in ``نتيجة`` constructors."""
        is_ok = which == OK_NAME
        if len(node.args) != 1:
            self.error(
                diag.wrong_arg_count(
                    "تمام" if is_ok else "مشكلة", 1, len(node.args), node.span
                )
            )
            if not node.args:
                return expected if isinstance(expected, types.ResultType) else types.UNIT
        want: Type | None = None
        if isinstance(expected, types.ResultType):
            want = expected.ok if is_ok else expected.err
        found = self.sub(node.args[0], "value", want)
        if want is not None:
            self.coerce(node.args[0].value, want, "تمام" if is_ok else "مشكلة")
        else:
            self.settle(node.args[0].value)
            found = node.args[0].value.ty or found
        if isinstance(expected, types.ResultType):
            result = expected
        else:
            self.error(diag.cannot_infer("نوع «نتيجة»", node.span))
            result = (
                types.ResultType(found, types.UNIT)
                if is_ok
                else types.ResultType(types.UNIT, found)
            )
        node.resolved = ResultCtor(is_ok, result)
        node.callee.ty = types.FnPtrType(
            types.FnType(((result.ok if is_ok else result.err),), result)
        )
        node.callee.resolved = node.resolved
        return result

    # ------------------------------------------------------------------ #
    # شوف: patterns, guards and exhaustiveness (Part 4 §6, §11)           #
    # ------------------------------------------------------------------ #

    def match_expr(self, node: ast.Match, expected: Type | None) -> Type:
        """``شوف`` as statement and as expression, with the branch join of §5."""
        found = self.sub(node, "scrutinee")
        self.settle(node.scrutinee)
        found = node.scrutinee.ty or found
        if types.is_untyped(found):
            found = types.default_type(found)

        results: list[Type] = []
        before = set(self.assigned)
        survivors: list[set[int]] = []
        cover = Coverage(found)
        guarded = False
        for arm in node.arms:
            if not arm.patterns:  # pragma: no cover - the parser always makes one
                continue
            complete_before = cover.complete()
            self.scopes.append({})
            try:
                self.assigned = set(before)
                binds: list[LocalSlot] = []
                for pattern in arm.patterns:
                    self.pattern(pattern, found, binds)
                if len(arm.patterns) > 1 and binds:
                    self.error(diag.not_in_subset("الربط جوه البدائل «|»", arm.span))
                if arm.guard is not None:
                    guarded = True
                    self.sub(arm, "guard", types.BOOL)
                    self.coerce(arm.guard, types.BOOL, "حارس «شوف»")
                ty = self.sub(arm, "body", expected)
            finally:
                self.scopes.pop()
            results.append(ty)
            if ty != types.NEVER:
                survivors.append(set(self.assigned))
            if complete_before:
                self.error(diag.unreachable_arm(arm.span))
            elif arm.guard is None and cover.covers_nothing_new(arm.patterns):
                # every value this arm names was already claimed by an earlier
                # one, so its body can never run (Part 4 §11)
                self.error(diag.unreachable_arm(arm.span))
            if arm.guard is None:
                cover.add(arm.patterns)

        self.assigned = set(before)
        if survivors:
            common = set(survivors[0])
            for extra in survivors[1:]:
                common &= extra
            self.assigned |= common

        missing = cover.missing()
        if missing:
            self.error(diag.non_exhaustive_match(missing, node.span))
        previous = node.resolved if isinstance(node.resolved, MatchPlan) else None
        slot = previous.slot if previous is not None else self.temp(found, "$مشوف")
        # Part 4 §2.1: guards do not count toward exhaustiveness, so a chain
        # whose last decision is a guard still needs somewhere to fall to.
        if previous is not None:
            trap = previous.trap
        else:
            trap = self.c.trap(TrapKind.NO_MATCH, node.span) if guarded else None
        node.resolved = MatchPlan(found, slot, trap)
        if not results:
            self.error(diag.non_exhaustive_match(["_"], node.span))
            return types.NEVER
        return self.join(results, node.span, expected, [a.body for a in node.arms])

    def pattern(self, pattern: ast.Pattern, ty: Type, binds: list[LocalSlot]) -> None:
        """Type one pattern against ``ty`` and declare whatever it binds.

        عين-٠ patterns are one level deep (Part 6 §2.7): a variant's
        sub-patterns may be ``_``, a binding or a literal, and nothing else.
        """
        pattern.ty = ty
        if isinstance(pattern, ast.WildcardPat):
            return
        if isinstance(pattern, ast.NonePat):
            if not isinstance(ty, types.OptionalType):
                self.error(diag.type_mismatch(ty.key(), "مفيش", pattern.span, "«شوف»"))
            return
        if isinstance(pattern, ast.LiteralPat):
            self.literal_pattern(pattern.value, pattern.negated, ty)
            return
        if isinstance(pattern, ast.RangePat):
            if not (types.is_integer(ty) or isinstance(ty, types.CharType)):
                self.error(
                    diag.type_mismatch("عدد صحيح أو حرف", ty.key(), pattern.span, "«شوف»")
                )
            self.literal_pattern(pattern.low, pattern.low_negated, ty)
            self.literal_pattern(pattern.high, pattern.high_negated, ty)
            return
        if isinstance(pattern, ast.SomePat):
            if not isinstance(ty, types.OptionalType):
                self.error(diag.type_mismatch(ty.key(), "فيه(…)", pattern.span, "«شوف»"))
                inner: Type = ty
            else:
                inner = ty.inner
            self.sub_pattern(pattern.inner, inner, binds)
            return
        if isinstance(pattern, ast.BindingPat):
            info = self.variant_of(ty, pattern.name)
            if info is not None and not pattern.is_mut:
                # Part 3 §5: a bare name is provisional -- it is the variant
                # when the scrutinee type has one of that name.
                union, variant = info
                if variant.has_payload:
                    self.error(
                        diag.wrong_arg_count(
                            variant.name, len(variant.fields), 0, pattern.span
                        )
                    )
                pattern.resolved = VariantRef(union, variant) if union is not None else variant
                return
            slot = self.new_slot(
                pattern.name, ty, is_mut=pattern.is_mut, span=pattern.span
            )
            pattern.resolved = slot
            self.declare(pattern.name, slot, pattern.span)
            self.assigned.add(id(slot))
            binds.append(slot)
            return
        if isinstance(pattern, ast.VariantPat):
            self.variant_pattern(pattern, ty, binds)
            return
        if isinstance(pattern, ast.TuplePat):
            return  # the parser already reported «الأزواج (tuples)»
        self.c.todo(type(pattern).__name__, pattern.span)

    def sub_pattern(self, pattern: ast.Pattern, ty: Type, binds: list[LocalSlot]) -> None:
        """One level down (Part 6 §2.7): ``_``, a binding, a literal or a range."""
        if isinstance(
            pattern,
            (ast.WildcardPat, ast.BindingPat, ast.LiteralPat, ast.RangePat),
        ):
            self.pattern(pattern, ty, binds)
            return
        self.error(diag.not_in_subset("الأنماط المتداخلة أكتر من مستوى", pattern.span))
        pattern.ty = ty

    def literal_pattern(self, value: ast.Expr, negated: bool, ty: Type) -> None:
        want = ty if not types.is_untyped(ty) else None
        if negated and isinstance(value, ast.IntLit) and isinstance(want, types.IntType):
            self.adopt_negated(value, want)
            return
        self.expr(value, want)
        if want is not None:
            self.coerce(value, want, "«شوف»")
        else:  # pragma: no cover - the scrutinee always has a settled type
            self.settle(value)

    def result_variant(self, ty: types.ResultType, name: str) -> types.VariantInfo:
        """``تمام``/``مشكلة`` as a variant: tag 0/1 and the one payload field.

        ``ain.types`` fixes the layout of ``نتيجة[ت، غ]`` (Part 4 §16), so the
        payload's offset is computed rather than laid out, and the code
        generator reads the same :class:`ain.types.VariantInfo` it reads for a
        written ``نوع … { يا … }``.
        """
        is_ok = name == OK_NAME
        payload = ty.ok if is_ok else ty.err
        offset = types.result_payload_offset(ty.ok, ty.err)
        return types.VariantInfo(
            name=name,
            tag=0 if is_ok else 1,
            fields=[types.FieldInfo(name="0", type=payload, offset=offset)],
            is_positional=True,
        )

    def variant_of(
        self, ty: Type, name: str
    ) -> tuple[types.UnionType | None, types.VariantInfo] | None:
        """The variant ``name`` of a union or of a result, if it has one."""
        if isinstance(ty, types.UnionType):
            info = ty.variant_named(name)
            return (ty, info) if info is not None else None
        if isinstance(ty, types.ResultType) and name in (OK_NAME, ERR_NAME):
            return None, self.result_variant(ty, name)
        return None

    def variant_pattern(
        self, pattern: ast.VariantPat, ty: Type, binds: list[LocalSlot]
    ) -> None:
        """``دايرة(نق)``, ``شكل.نقطة``, ``تمام(س)``, ``مشكلة(غ)`` (Part 3 §5)."""
        name = pattern.name
        payloads: list[tuple[str, Type]] = []
        if isinstance(ty, types.ResultType) and name in (OK_NAME, ERR_NAME):
            info = self.result_variant(ty, name)
            pattern.resolved = info
            payloads = [(f.name, f.type) for f in info.fields]
        elif isinstance(ty, types.UnionType):
            if len(pattern.path) > 1:
                owner = self.c.instantiate_type_by_path(pattern.path[:-1], self.scope, pattern.span)
                if owner is not None and self.c.base_key(owner) != self.c.base_key(ty):
                    self.error(diag.type_mismatch(ty.key(), owner.key(), pattern.span, "«شوف»"))
            info = ty.variant_named(name)
            if info is None:
                self.error(
                    diag.unknown_variant(
                        ty.key(),
                        self.c.spelling(name, pattern.span),
                        pattern.span,
                        [v.written for v in ty.variants],
                    )
                )
                return
            pattern.resolved = VariantRef(ty, info)
            payloads = [(f.name, f.type) for f in info.fields]
        elif isinstance(ty, types.OptionalType) and name == fold("فيه"):
            payloads = [("0", ty.inner)]
        else:
            self.error(diag.type_mismatch(ty.key(), name, pattern.span, "«شوف»"))
            return

        named = [f for f in pattern.fields if f.name is not None]
        if named and len(named) != len(pattern.fields):
            self.error(diag.not_in_subset("خلط الأسامي والمواضع في النمط", pattern.span))
        if not pattern.fields:
            if payloads:
                self.error(
                    diag.wrong_arg_count(name, len(payloads), 0, pattern.span)
                )
            return
        if named:
            table = {label: kind for label, kind in payloads}
            for entry in pattern.fields:
                assert entry.name is not None
                want = table.get(entry.name)
                if want is None:
                    self.error(
                        diag.unknown_field(
                            ty.key(),
                            self.c.spelling(entry.name, entry.name_span or entry.span),
                            entry.name_span or entry.span,
                            [label for label, _k in payloads],
                        )
                    )
                    want = types.UNIT
                self.sub_pattern(entry.pattern, want, binds)
            return
        if len(pattern.fields) != len(payloads):
            self.error(
                diag.wrong_arg_count(
                    name, len(payloads), len(pattern.fields), pattern.span
                )
            )
        for entry, (_label, want) in zip(pattern.fields, payloads):
            self.sub_pattern(entry.pattern, want, binds)

    # ------------------------------------------------------------------ #
    # Closures (Part 4 §9, Part 6 §2.5: capture-free only)                #
    # ------------------------------------------------------------------ #

    def closure(self, node: ast.Closure, expected: Type | None) -> Type:
        """``دالة(س) = س * ٢`` — a plain function pointer when it captures nothing."""
        if node.captures:
            return self.c.todo("الإغلاق اللي بياخد متغيرات (ياخد)", node.span)
        if node.body is None:
            return types.UNIT  # the parser already said «جسم الدالة»
        want = expected.sig if isinstance(expected, types.FnPtrType) else None
        if want is not None and len(want.params) != len(node.params):
            self.error(
                diag.wrong_arg_count(
                    "دالة", len(want.params), len(node.params), node.span
                )
            )
            want = None
        params: list[ast.Param] = []
        for position, param in enumerate(node.params):
            if param.type is None:
                if want is None:
                    self.error(diag.cannot_infer(diag.quote(param.name), param.span))
                    return types.UNIT
                param = ast.Param(
                    param.span,
                    param.is_mut,
                    param.name,
                    param.name_span,
                    _type_expr(param.span, want.params[position]),
                )
            params.append(param)
        ret_type = node.ret_type
        if ret_type is None and want is not None and want.ret != types.UNIT:
            ret_type = _type_expr(node.span, want.ret)
        if isinstance(node.resolved, FnRef):  # re-checked by argument inference
            return types.FnPtrType(node.resolved.target.sig)
        outer = self.all_locals()
        inner = {p.name for p in params} | _bound_names(node)
        for part in ast.walk(node):
            if (
                isinstance(part, ast.Ident)
                and part.path[0] in outer
                and part.path[0] not in inner
            ):
                # Part 6 §2.5: only the capture-free form exists in عين-٠, and
                # the enclosing frame is gone by the time the pointer is called.
                self.error(
                    diag.not_in_subset(
                        "الإغلاق اللي بياخد متغيرات من بره", part.span
                    )
                )
                return types.UNIT
        self.closures += 1
        decl = ast.FnDecl(
            node.span,
            f"{self.fn.name}$دالة{self.closures}",
            node.span,
            params=params,
            ret_type=ret_type,
            body=node.body,
        )
        instance = self.c.instantiate(
            decl, self.scope.module, qualname=decl.name, span=node.span
        )
        if instance is None:  # pragma: no cover - no generics on a closure
            return types.UNIT
        node.resolved = FnRef(instance)
        return types.FnPtrType(instance.sig)

    # -- calls --------------------------------------------------------------- #

    def call(self, node: ast.Call, expected: Type | None) -> Type:
        for argument in node.args:
            if argument.name is not None:
                self.error(
                    diag.not_in_subset("الوسائط بالاسم", argument.name_span or argument.span)
                )
        callee = node.callee

        if (
            isinstance(callee, ast.Ident)
            and len(callee.path) == 1
            and self.lookup_local(callee.path[0]) is None
            and not self._names_function(callee.path[0])
        ):
            head = callee.path[0]
            if head in (PRINT, WRITE, PRINT_ERR):
                return self.print_call(node, head)
            if head == SURE:
                return self.sure_call(node)
            if head in (OK_NAME, ERR_NAME):
                return self.result_ctor(node, head, expected)

        explicit: list[Type] = []
        if isinstance(callee, ast.Index) and self.brackets_are_type_arguments(callee):
            items = (
                callee.index.items
                if isinstance(callee.index, ast.TupleExpr)
                else [callee.index]
            )
            for item in items:
                resolved = self.c.type_argument(item, self.scope)
                explicit.append(resolved if resolved is not None else types.UNIT)
            instance = ast.GenericInstance(callee.span, callee.base, [])
            node.callee = instance
            callee = instance

        core = callee.base if isinstance(callee, ast.GenericInstance) else callee

        # النوع.دالة(…) / وحدة.دالة(…) / قيمة.دالة(…) written as one dotted name
        if isinstance(core, ast.Ident) and len(core.path) > 1:
            if self.splits_at_value(core.path):
                receiver = ast.Ident(
                    core.span, core.path[:-1], list(core.part_spans[:-1])
                )
                converted = ast.Field(
                    core.span, receiver, core.path[-1], core.part_spans[-1]
                )
                if isinstance(callee, ast.GenericInstance):
                    callee.base = converted
                else:
                    node.callee = converted
                core = converted

        if isinstance(core, ast.Ident):
            return self.call_by_name(node, core, explicit, expected)
        if isinstance(core, ast.Field):
            return self.call_member(node, core, explicit, expected)
        callee_ty = self.expr(callee)
        return self.call_indirect(node, callee_ty)

    def brackets_are_type_arguments(self, node: ast.Index) -> bool:
        """Part 3 §7.3, extended to methods: is ``base[…](…)`` an instantiation?

        The base names a generic type or function, **or** it is a member access
        (``مخ.احجز[ص٣٢](٤)``, ``ذاكرة.صفحات.سيب[بايت](ش)``) whose bracket items
        all name types.  Anything else is an ordinary index that happened to
        produce something callable.
        """
        base = node.base
        if self.c.names_a_generic(base, self.scope, self.all_locals()):
            return True
        member = isinstance(base, ast.Field) or (
            isinstance(base, ast.Ident) and len(base.path) > 1
        )
        if not member:
            return False
        items = node.index.items if isinstance(node.index, ast.TupleExpr) else [node.index]
        return all(self.looks_like_type(item) for item in items)

    def looks_like_type(self, node: Any) -> bool:
        """A quiet "is this a type?" -- it must not record a diagnostic."""
        if isinstance(node, ast.TypeExpr):
            return True
        if isinstance(node, ast.Paren):
            return self.looks_like_type(node.inner)
        if isinstance(node, ast.Propagate):
            return self.looks_like_type(node.value)
        if isinstance(node, ast.Unary) and node.op is ast.UnaryOp.DEREF:
            return self.looks_like_type(node.operand)
        if isinstance(node, ast.Index):
            return self.looks_like_type(node.base)
        if isinstance(node, ast.Ident):
            if self.lookup_local(node.path[0]) is not None:
                return False
            if len(node.path) == 1:
                if node.path[0] in self.scope.generics:
                    return True
                found = self.c._lookup_name(self.scope.module, node.path[0], None)
            else:
                module = self.c._module_of_path(self.scope.module, node.path[:-1])
                found = module.items.get(node.path[-1]) if module is not None else None
            return isinstance(found, Type) or (
                isinstance(found, Item) and found.kind == "type"
            )
        return False

    def _names_value(self, head: str) -> bool:
        found = self.c._lookup_name(self.scope.module, head, None)
        return isinstance(found, Item) and found.kind in ("global", "const", "extern-global")

    def _names_function(self, head: str) -> bool:
        """Part 4 §18: the prelude may be shadowed, so a real ``اطبع`` wins."""
        found = self.c._lookup_name(self.scope.module, head, None)
        return isinstance(found, Item) and found.kind in ("fn", "extern-fn")

    def resolve_dotted(self, path: list[str]) -> tuple[Any, list[str]]:
        """Split ``أ.ب.ج`` into what its longest resolvable prefix names, plus the rest.

        Module segments are consumed greedily (``نظام.ملفات.افتح`` is one
        module and one item), then one item; anything after that item is a
        field, a method or an associated function and comes back in the second
        element.
        """
        head = path[0]
        found = self.c._lookup_name(self.scope.module, head, None)
        if not isinstance(found, ModuleInfo):
            return found, list(path[1:])
        module = found
        index = 1
        while index < len(path):
            deeper = self.c.by_path.get(f"{module.path}.{path[index]}")
            if deeper is None:
                break
            module = deeper
            index += 1
        if index >= len(path):
            return module, []
        return module.items.get(path[index]), list(path[index + 1 :])

    def splits_at_value(self, path: list[str]) -> bool:
        """``ذاكرة.صفحات.احجز(…)`` — a value in the middle makes the tail a method."""
        if self.lookup_local(path[0]) is not None:
            return True
        found, rest = self.resolve_dotted(path)
        if not rest:
            return False
        return isinstance(found, Item) and found.kind in (
            "global",
            "const",
            "extern-global",
        )

    def call_by_name(
        self, node: ast.Call, core: ast.Ident, explicit: list[Type], expected: Type | None
    ) -> Type:
        head = core.path[0]
        slot = self.lookup_local(head)
        if slot is not None and len(core.path) == 1:
            core.resolved = LocalRef(slot)
            core.ty = slot.ty
            return self.call_indirect(node, slot.ty)
        if len(core.path) == 1:
            found = self.c._lookup_name(self.scope.module, head, core.span)
        else:
            found, rest = self.resolve_dotted(core.path)
            if len(rest) == 1:
                # ``شكل.دايرة(…)`` / ``ذاكرة.ساحة.جديد(…)`` -- a type, then a member
                if isinstance(found, Item) and found.kind == "type":
                    owner = self.c.instantiate_type(found, (), core.span)
                    return self.call_on_type(node, core, owner, rest[0], explicit)
                if isinstance(found, Type):
                    return self.call_on_type(node, core, found, rest[0], explicit)
            if found is None or rest:
                self.error(
                    diag.unknown_identifier(
                        self.c.spelling(core.path[-1], core.span),
                        core.span,
                        self.c._name_pool(self.scope.module),
                    )
                )
                return types.ERROR
        if isinstance(found, Item) and found.kind in ("fn", "extern-fn"):
            if not self.c.visible(found, self.scope.module, core.span):
                return types.UNIT
            if found.kind == "extern-fn":
                return self.call_extern(node, found, core)
            self.prelower_trap_message(node, found)
            result = self.invoke(
                node,
                found.decl,
                found.module,
                owner=None,
                method=None,
                receiver=None,
                explicit=explicit,
                name_span=core.span,
            )
            self.mark_trap_call(node, found)
            return result
        if isinstance(found, Item) and found.kind == "type":
            owner = self.c.instantiate_type(found, tuple(explicit), core.span)
            self.error(diag.not_callable(owner.key(), core.span))
            return owner
        if isinstance(found, Item) and found.kind in ("global", "const", "extern-global"):
            # A global (or a ``ثابت``) of function-pointer type is called the
            # way a function-pointer *field* is (ARCHITECTURE §9.1): resolve the
            # name as a value, then take the indirect path.
            callee_ty = self.expr(core)
            self.settle(core)
            return self.call_indirect(node, core.ty or callee_ty)
        if isinstance(found, Type):
            self.error(diag.not_callable(found.key(), core.span))
            return found
        pool = list(self.all_locals()) + self.c._name_pool(self.scope.module)
        self.error(
            diag.unknown_identifier(self.c.spelling(head, core.span), core.span, pool)
        )
        return types.ERROR

    def trap_kind_of(self, item: Item) -> TrapKind | None:
        """``PANIC`` for ``وقّف``, ``ASSERT`` for ``اتأكد``, ``None`` otherwise."""
        if item is self.c.panic_item:
            return TrapKind.PANIC
        if item is self.c.assert_item:
            return TrapKind.ASSERT
        return None

    def prelower_trap_message(self, node: ast.Call, item: Item) -> None:
        """Lower a ``{…}`` message of ``وقّف`` / ``اتأكد`` before the arguments are checked.

        An ``ISTRING`` is otherwise rejected everywhere except a print call
        (Part 2 §4), because عين-٠ has nowhere to build the ``نص``.  Here it
        does: the pieces are written one after another straight to the standard
        error handle, exactly as ``اطبع`` writes them.
        """
        kind = self.trap_kind_of(item)
        if kind is None:
            return
        index = 0 if kind is TrapKind.PANIC else 1
        if index >= len(node.args):
            return
        message = node.args[index].value
        if isinstance(message, ast.InterpolatedString):
            self.trap_ops = list(self.lower_interpolation(message))
            self.trap_message = message

    def mark_trap_call(self, node: ast.Call, item: Item) -> None:
        """``وقّف`` / ``اتأكد``: the library declares them, the compiler traps (§9.2)."""
        kind = self.trap_kind_of(item)
        if kind is None:
            return
        if isinstance(node.resolved, CallRef) and node.resolved.trap is None:
            site = self.c.trap(kind, node.span)
            node.resolved.trap = site
            node.resolved.ops = self.trap_message_ops(node, kind, site)

    def trap_message_ops(
        self, node: ast.Call, kind: TrapKind, site: TrapSite
    ) -> list[Any] | None:
        """The writes that print ``path:line:col: `` and then the caller's message.

        The prefix is the site's own table entry, so a trap that prints its
        reason through ``__ain_trap`` and one that prints it through these
        writes put the very same bytes on standard error.
        """
        index = 0 if kind is TrapKind.PANIC else 1
        if index >= len(node.args):
            return None
        message = node.args[index].value
        ops: list[Any] = [WritePiece(site.message_string_id, 0)]
        if isinstance(message, ast.InterpolatedString):
            # A trap call *inside* this call's own arguments has taken the slot
            # (it lowers its message the same way): then all that is left to
            # print is the location.  Both stages do this, so their images stay
            # identical; see سجل-الوقفة.md.
            if message is self.trap_message:
                ops.extend(self.trap_ops)
            self.trap_ops, self.trap_message = [], None
            return ops
        if isinstance(message, ast.StringLit):
            data = message.value.encode("utf-8")
            ops.append(WritePiece(self.c.program.strings.intern(message.value), len(data)))
            return ops
        if not isinstance(message.ty, types.StrType):
            return None
        ops.append(WriteValue(message, types.STR))
        return ops

    def call_member(
        self, node: ast.Call, core: ast.Field, explicit: list[Type], expected: Type | None
    ) -> Type:
        owner_ty = self.as_type_operand(core, "base")
        name = core.name or ""
        if owner_ty is not None:
            return self.call_on_type(node, core, owner_ty, name, explicit)
        receiver_ty = self.sub(core, "base")
        owner = self.deref_all(receiver_ty)
        if types.is_error(owner):
            return types.ERROR  # already reported further in
        if isinstance(owner, types.StructType):
            info = owner.field_named(name)
            if info is not None and isinstance(info.type, types.FnPtrType):
                # Part 3 §7.10: a function-pointer field wins over a method
                core.resolved = FieldRef(info, owner)
                core.ty = info.type
                return self.call_indirect(node, info.type)
        method = self.c.method_of(owner, name)
        if method is None:
            self.error(
                diag.unknown_method(owner.key(), name, core.span, self.c.methods_of(owner))
            )
            return types.UNIT
        if method.decl.receiver is ast.Receiver.NONE:
            self.error(
                diag.unknown_method(owner.key(), name, core.span, self.c.methods_of(owner))
            )
            return types.UNIT
        return self.invoke(
            node,
            method.decl,
            method.module,
            owner=owner,
            method=method,
            receiver=core.base,
            explicit=explicit,
            name_span=core.span,
        )

    def call_on_type(
        self, node: ast.Call, core: ast.Expr, owner: Type, name: str, explicit: list[Type]
    ) -> Type:
        if isinstance(owner, types.UnionType):
            info = owner.variant_named(name)
            if info is not None:
                return self.variant_call(node, core, owner, info)
        method = self.c.method_of(owner, name)
        if method is None:
            self.error(
                diag.unknown_method(owner.key(), name, core.span, self.c.methods_of(owner))
            )
            return types.UNIT
        receiver = None
        if method.decl.receiver is not ast.Receiver.NONE and node.args:
            receiver = node.args[0].value
        return self.invoke(
            node,
            method.decl,
            method.module,
            owner=owner,
            method=method,
            receiver=receiver,
            explicit=explicit,
            name_span=core.span,
            explicit_receiver=receiver is not None,
        )

    def variant_call(
        self,
        node: ast.Call,
        core: ast.Expr,
        owner: types.UnionType,
        info: types.VariantInfo,
    ) -> Type:
        if len(node.args) != len(info.fields):
            self.error(
                diag.wrong_arg_count(info.name, len(info.fields), len(node.args), node.span)
            )
        for argument, field_info in zip(node.args, info.fields):
            self.sub(argument, "value", field_info.type)
            self.coerce(argument.value, field_info.type, f"«{info.name}»")
        node.resolved = VariantRef(owner, info)
        core.ty = owner
        if core.resolved is None:
            core.resolved = node.resolved
        return owner

    def call_indirect(self, node: ast.Call, callee_ty: Type) -> Type:
        if not isinstance(callee_ty, (types.FnPtrType, types.FnType)):
            self.error(diag.not_callable(callee_ty.key(), node.callee.span))
            return types.UNIT
        sig = callee_ty.sig if isinstance(callee_ty, types.FnPtrType) else callee_ty
        if len(node.args) != len(sig.params) and not sig.is_variadic:
            self.error(
                diag.wrong_arg_count(
                    sig.key(), len(sig.params), len(node.args), node.span
                )
            )
        for index, argument in enumerate(node.args):
            want = sig.params[index] if index < len(sig.params) else None
            self.sub(argument, "value", want)
            self.coerce(argument.value, want, "الوسيط")
        node.resolved = CallRef(None, indirect=True)
        self.tag_callee(node, sig)
        return sig.ret

    def call_extern(self, node: ast.Call, item: Item, core: ast.Expr) -> Type:
        extern = self.c.extern_fn(item)
        if extern is None:
            return types.UNIT
        if not extern.is_safe and self.unsafe == 0:
            self.error(diag.unsafe_required(f"نداء «{item.name}»", node.span))
        params = extern.sig.params
        if len(node.args) < len(params) or (
            not extern.sig.is_variadic and len(node.args) != len(params)
        ):
            self.error(
                diag.wrong_arg_count(item.name, len(params), len(node.args), node.span)
            )
        for index, argument in enumerate(node.args):
            want = params[index] if index < len(params) else None
            self.sub(argument, "value", want)
            if want is not None:
                self.coerce(argument.value, want, "الوسيط")
            else:
                self.promote_vararg(argument)
        core.resolved = FnRef(extern)
        node.resolved = CallRef(extern)
        self.tag_callee(node, extern.sig, extern)
        return types.NEVER if extern.no_return else extern.sig.ret

    def promote_vararg(self, argument: ast.Arg) -> None:
        """Part 4 §17: C's default promotions at a ``...`` boundary.

        ``ص٨/ص١٦/ط٨/ط١٦/منطقي/حرف → ص٣٢``/``ط٣٢`` and ``ع٣٢ → ع٦٤``; a ``نص`` or a
        slice is rejected.  The promotion is written into the tree as the
        ``زي`` it is, so the code generator needs no vararg rule of its own.
        """
        found = self.settle(argument.value)
        target: Type | None = None
        if isinstance(found, types.IntType) and found.bits < 32:
            target = types.S32 if found.signed else types.U32
        elif isinstance(found, (types.BoolType, types.CharType)):
            target = types.S32 if isinstance(found, types.BoolType) else types.U32
        elif found == types.F32:
            target = types.F64
        elif isinstance(found, (types.StrType, types.SliceType)) or types.is_aggregate(found):
            self.error(diag.ffi_unsafe_type(found.key(), argument.value.span))
            return
        if target is None:
            return
        cast = ast.Cast(argument.value.span, argument.value, _type_expr(argument.value.span, target))
        cast.ty = target
        argument.value = cast

    def as_type_operand(self, owner: Any, attr: str) -> Type | None:
        """If a child denotes a type, rewrite ``Index`` -> ``GenericInstance`` (§7.3)."""
        node = getattr(owner, attr)
        ty = self.type_of_expr_node(node)
        if ty is None:
            return None
        if isinstance(node, ast.Index):
            instance = ast.GenericInstance(node.span, node.base, [])
            instance.ty = ty
            instance.resolved = ty
            instance.base.ty = ty
            instance.base.resolved = ty
            setattr(owner, attr, instance)
        else:
            node.ty = ty
            if node.resolved is None:
                node.resolved = ty
        return ty

    def invoke(
        self,
        node: ast.Call,
        decl: ast.FnDecl,
        module: ModuleInfo,
        *,
        owner: Type | None,
        method: MethodInfo | None,
        receiver: ast.Expr | None,
        explicit: list[Type],
        name_span: Span,
        explicit_receiver: bool = False,
    ) -> Type:
        generics = list(decl.generics)
        if explicit and len(explicit) != len(generics):
            self.error(
                diag.wrong_type_arg_count(
                    self.c.spelling(decl.name, decl.name_span),
                    len(generics),
                    len(explicit),
                    name_span,
                )
            )
            explicit = explicit[: len(generics)]
        outer: dict[str, Type] = {}
        if method is not None and isinstance(owner, (types.StructType, types.UnionType)):
            for gname, position in method.targ_index.items():
                if position < len(owner.targs):
                    outer[gname] = owner.targs[position]

        arguments = list(node.args)
        if explicit_receiver and arguments:
            arguments = arguments[1:]
        wanted = len(decl.params)
        if len(arguments) != wanted and not decl.is_variadic:
            self.error(
                diag.wrong_arg_count(
                    self.c.spelling(decl.name, decl.name_span), wanted, len(arguments), node.span
                )
            )

        subst: dict[str, Type] = dict(outer)
        if generics:
            if explicit:
                subst.update({g.name: a for g, a in zip(generics, explicit)})
            else:
                infer = Scope(
                    module,
                    {**outer, **{g.name: types.TypeVar(g.name) for g in generics}},
                    owner,
                )
                patterns = [self.c.resolve_type(p.type, infer) for p in decl.params]
                bindings: dict[str, Type] = {}
                for pattern, argument in zip(patterns, arguments):
                    found = self.expr(argument.value)
                    result = types.unify(pattern, found, bindings)
                    if result is not None:
                        bindings = result
                for gparam in generics:
                    if gparam.name not in bindings:
                        self.error(
                            diag.cannot_infer(diag.quote(gparam.name), node.span)
                        )
                        bindings[gparam.name] = types.S64
                subst.update({g.name: bindings[g.name] for g in generics})

        targs = tuple(subst[g.name] for g in generics)
        previous = self.c.pending_blame
        self.c.pending_blame = self.blame_span(node.span)
        try:
            if method is not None and owner is not None:
                instance = self.c.instantiate_method(method, owner, targs, name_span)
            else:
                instance = self.c.instantiate(
                    decl, module, qualname=decl.name, targs=targs, span=name_span
                )
        finally:
            self.c.pending_blame = previous
        if instance is None:
            # ``instantiate`` already reported why (a depth limit, a bad
            # signature); poison keeps the call site from being blamed too
            return types.ERROR
        if instance.is_unsafe and self.unsafe == 0:
            self.error(diag.unsafe_required(f"نداء «{decl.name}»", node.span))

        params = list(instance.sig.params)
        mode = ""
        if decl.receiver is not ast.Receiver.NONE:
            recv_ty = params[0] if params else types.UNIT
            params = params[1:]
            mode = self.bind_receiver(node, receiver, recv_ty, decl.receiver)
        for index, argument in enumerate(arguments):
            want = params[index] if index < len(params) else None
            self.sub(argument, "value", want)
            self.coerce(argument.value, want, "الوسيط")
        node.resolved = CallRef(instance, mode, receiver)
        self.tag_callee(node, instance.sig, instance)
        return types.NEVER if instance.no_return else instance.sig.ret

    def tag_callee(self, node: ast.Call, sig: types.FnType, target: Any = None) -> None:
        """Give the callee expression the function's own type.

        It names an *item*, not a value, but ARCHITECTURE §3.3 asks every
        reachable expression to carry a type, so it gets the function-pointer
        type the item converts to (Part 4 §3 rule 6).
        """
        callee = node.callee
        as_pointer = types.FnPtrType(sig)
        if isinstance(callee, ast.GenericInstance):
            callee.ty = as_pointer
            if callee.base.ty is None:
                callee.base.ty = as_pointer
            if target is not None and callee.base.resolved is None:
                callee.base.resolved = FnRef(target)
            callee = callee.base
        else:
            if callee.ty is None:
                callee.ty = as_pointer
        if target is not None and callee.resolved is None:
            callee.resolved = FnRef(target)

    def bind_receiver(
        self,
        node: ast.Call,
        receiver: ast.Expr | None,
        want: Type,
        kind: ast.Receiver,
    ) -> str:
        if receiver is None:
            self.error(diag.wrong_arg_count("ده", 1, 0, node.span))
            return ""
        found = receiver.ty if receiver.ty is not None else self.expr(receiver)
        if kind is ast.Receiver.REF:
            if isinstance(found, types.RefType):
                return "value"
            if isinstance(found, types.PointerType):
                if self.unsafe == 0:
                    self.error(diag.unsafe_required("فك المؤشر", receiver.span))
                return "value"
            if not self.is_place(receiver):
                self.error(diag.not_a_place(receiver.span))
                return "addr"
            writable, name, _span, _why = self.mutability(receiver)
            if not writable:
                self.error(diag.immutable_borrow(name, receiver.span))
            return "addr"
        return "value"

    # -- اطبع / اكتب / اطبع_خطأ (ARCHITECTURE §8) ---------------------------- #

    def print_call(self, node: ast.Call, which: str) -> Type:
        if len(node.args) != 1:
            self.error(diag.wrong_arg_count(which, 1, len(node.args), node.span))
            if not node.args:
                return types.UNIT
        argument = node.args[0].value
        ops: list[Any] = []
        if isinstance(argument, ast.InterpolatedString):
            ops = list(self.lower_interpolation(argument))
            argument.ty = types.STR
        elif isinstance(argument, ast.StringLit):
            self.expr(argument, types.STR)
            data = argument.value.encode("utf-8")
            ops = [WritePiece(self.c.program.strings.intern(argument.value), len(data))]
        else:
            self.expr(argument, types.STR)
            self.coerce(argument, types.STR, f"«{which}»")
            ops = [WriteValue(argument, types.STR)]
        if which in (PRINT, PRINT_ERR):
            ops.append(WritePiece(self.c.program.strings.intern("\n"), 1))
        node.resolved = PrintCall(ops, STREAM_ERR if which == PRINT_ERR else STREAM_OUT)
        # the callee names no real function, but every reachable expression
        # still carries a type (the Program invariant of ARCHITECTURE §3.3)
        node.callee.ty = types.FnPtrType(types.FnType((types.STR,), types.UNIT))
        node.callee.resolved = node.resolved
        return types.UNIT

    def lower_interpolation(self, node: ast.InterpolatedString) -> list[Any]:
        ops: list[Any] = []
        for piece in node.parts:
            if isinstance(piece, str):
                if not piece:
                    continue
                data = piece.encode("utf-8")
                ops.append(WritePiece(self.c.program.strings.intern(piece), len(data)))
                continue
            ty = self.expr(piece.expr)
            self.settle(piece.expr)
            ty = piece.expr.ty or ty
            # Part 6 §2.10 *Decision*: a pointer renders as ``0x`` plus
            # lowercase hex, so it needs no format specification -- and it
            # accepts ``:x``, which asks for exactly that.
            is_pointer = isinstance(ty, types.PointerType)
            radix = 16 if is_pointer else 10
            if piece.format_spec:
                if piece.format_spec != "x":
                    self.error(diag.not_in_subset(f"«:{piece.format_spec}»", piece.span))
                elif not (types.is_integer(ty) or is_pointer):
                    self.error(
                        diag.type_mismatch("عدد صحيح أو مؤشر", ty.key(), piece.span, "«:x»")
                    )
                else:
                    radix = 16
            if not self.printable(ty):
                self.error(diag.type_mismatch("نوع يتطبع", ty.key(), piece.span, "«{…}»"))
            if is_pointer:
                # the ``0x`` is an ordinary literal piece: interpolation is
                # lowered here and codegen never learns a new routine for it
                ops.append(WritePiece(self.c.program.strings.intern("0x"), 2))
            ops.append(WriteValue(piece.expr, ty, radix))
        node.lowered = ops
        return ops

    @staticmethod
    def printable(ty: Type) -> bool:
        """Part 6 §2.10 *Decision*: what ``{س}`` accepts in عين-٠."""
        if types.is_error(ty):
            return True  # already reported; do not blame the hole as well
        return isinstance(
            ty,
            (
                types.IntType,
                types.StrType,
                types.CharType,
                types.BoolType,
                types.PointerType,
            ),
        )


# --------------------------------------------------------------------------- #
# Public entry point                                                           #
# --------------------------------------------------------------------------- #


def check(
    modules: list[ast.Module],
    diags: DiagnosticBag,
    *,
    source_map: SourceMap,
    entry: str = "ابدأ",
    freestanding: bool = False,
    root: str | None = None,
) -> Program:
    """Resolve, type-check, fold and monomorphize ``modules`` into one Program.

    ``modules`` is every parsed module of the compilation, library first
    (:func:`ain.prelude.load_prelude`).  Problems are recorded in ``diags``; the
    returned :class:`ain.program.Program` is only meaningful when
    ``diags.has_errors`` is false.

    ``root`` is the dotted path of the **root module** — the file named on the
    command line.  Part 4 §19 requires ``ابدأ`` to live there; pass it and an
    ``ابدأ`` anywhere else is ``entry-outside-root``.  Omit it (the default) and
    the rule is not enforced, which is what the checker's own unit tests want.
    """
    checker = Checker(
        modules,
        diags,
        source_map=source_map,
        entry=entry,
        freestanding=freestanding,
        root=root,
    )
    return checker.run()
