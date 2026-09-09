"""arm64 code generation: :class:`ain.program.Program` -> a Windows PE image.

A naive stack machine, exactly as Part 6 §5 describes it.  Every expression
leaves its value in a fixed place decided by its type:

============================================ =================================
``ص*``/``ط*``/``مقاس``/``فرق``/``منطقي``/    ``x0``, **canonically extended**:
``حرف``/``*ت``/``&ت``/``دالة(..)``           a signed type is sign-extended to
                                             64 bits, an unsigned one is
                                             zero-extended, so a widening
                                             conversion costs nothing
``ع٣٢`` / ``ع٦٤``                            ``d0`` (``s0`` for ``ع٣٢``)
``نص``, slices, arrays, structs, unions,     ``x0`` = the **address** of the
optionals, results                           value's storage
``فاضي`` / ``أبدا``                          nothing at all
============================================ =================================

Keeping every aggregate behind an address (rather than in ``x0:x1`` for the
16-byte ones) is what makes the generator small: one rule for loading, one for
storing, one for copying.  The ABI is honoured where it is observable -- at a
call boundary, where an aggregate of 16 bytes or less is loaded into one or two
``x`` registers and a larger one is passed as a pointer to a caller-owned copy,
and on return, where ``x8`` carries the indirect result address (Part 6 §5.2).

Locals, parameters and compiler temporaries all live at fixed ``sp``-relative
offsets; ``sp`` never moves inside a function body, so no offset ever depends on
what the code is doing.  Because the frame size is not known until the body has
been emitted, each function is emitted twice: once into a scratch assembler to
measure it, then for real.  Emission is idempotent (string blobs, float
constants and helper routines are interned), so the measuring pass is free of
side effects.

Sections are ``.text``, ``.rdata`` and ``.data`` in that order; ``.idata`` and
``.reloc`` are synthesised by :mod:`ain.backend.pe`.  Code is position
independent (``bl``, ``b.cond``, ``adrp``+``add``/``ldr``); the only absolute
addresses are 64-bit pointers stored in data, which are left zero and registered
as ``pe.DIR64`` fixups (Part 6 §5.1).

**Optionals, results and unions** all live behind an address, and every helper
that inspects one takes a *location* -- a frame offset where the value itself
lives, exactly like a :class:`ain.program.LocalSlot`.  ``materialize`` turns the
accumulator into one.  ``ت؟`` uses the all-zero niche when ``ت`` is pointer-like
(ruling 28), so ``*ت؟`` is one register while ``نص؟`` stays a two-word aggregate
whose first word is the never-null pointer; everything else is
``{tag: ط٨, payload}``.  ``ت والا غ`` is always ``{tag: ط٨, union{ت, غ}}`` with
tag 0 = ``تمام``.

``بعدين`` is replayed inline before every exit (ARCHITECTURE §6).  A ``رجّع``
therefore parks its value in a fixed frame slot (:attr:`FnEmitter.ret_slot`)
*before* the deferred bodies run, because those are ordinary code that clobbers
every register.

**The ABI** is AAPCS64 as Part 6 §5.2 states it: ``x0``-``x7`` / ``v0``-``v7``,
``x8`` for an indirect result, an aggregate of 16 bytes or less in one or two
``x`` registers, a larger one copied by the caller and passed by pointer, and a
homogeneous float aggregate of at most four members in consecutive ``v``
registers -- in **and** out, even when it is larger than 16 bytes.  Variadic
arguments always travel in ``x`` registers (the Microsoft rule).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import ast
from . import diagnostics as diag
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
    LocalSlot,
    Program,
    TrapSite,
    WritePiece,
    WriteValue,
)
from .source import Span
from .types import Type, align_of, align_up, size_of

from .backend import pe
from .backend.arm64 import encoder as enc
from .backend.arm64 import runtime as rt
from .backend.arm64.asm import Assembler, Label, apply_fixup

# What the checker leaves in ``Expr.resolved`` (ARCHITECTURE §3.3).
from .check import (
    BuiltinField,
    CallRef,
    ConstRef,
    DividePlan,
    FieldRef,
    FnRef,
    ForEachPlan,
    GlobalRef,
    ListIndex,
    LocalRef,
    MapPlan,
    MatchPlan,
    OrElsePlan,
    PathRef,
    PrintCall,
    ResultCtor,
    StrCompare,
    StructLitPlan,
    SureCall,
    VariantRef,
    STREAM_ERR,
)

__all__ = ["ImageParts", "generate", "emit_image_parts", "CodegenError"]


# --------------------------------------------------------------------------- #
# Registers and small helpers                                                  #
# --------------------------------------------------------------------------- #

X0, X1, X2, X3, X4 = 0, 1, 2, 3, 4
X8 = 8
X9, X10, X11, X12, X13 = 9, 10, 11, 12, 13
SP = enc.SP
FP = enc.FP
LR = enc.LR
IP0 = enc.IP0

#: A floating-point scratch register.  ``v0``–``v7`` carry arguments and the
#: accumulator and ``v8``–``v15`` are callee-saved under AAPCS64, so anything
#: this generator borrows for a moment has to come from ``v16``–``v31``.
FP_SCRATCH = 16

#: Bytes of stack the ``اطبع`` lowering hands to ``__ain_fmt_int``.
FMT_BUFFER = rt.FMT_INT_BUFFER

#: Page size used by the stack-probe loop of a big frame (Part 6 §5).
PAGE = 4096

#: ``.rdata`` symbols the generator makes up for itself.
BOOL_TRUE_TEXT = "صح"
BOOL_FALSE_TEXT = "غلط"

#: ``@مدمج`` bodies the generator supplies (ARCHITECTURE §9.2).
BUILTIN_MEMCPY = "انسخ"
BUILTIN_MEMSET = "املا"
BUILTIN_MEMZERO = "صفّر"
BUILTIN_MEMCMP = "قارن"
BUILTIN_SQRT = "جذر"

#: The compiler-emitted helper that writes one ``حرف`` as UTF-8.
CHAR_UTF8_SYMBOL = "__ain_char_utf8"

#: The wrapper that turns ``ابدأ(): فاضي والا غ`` into an exit code (§10).
ENTRY_RESULT_SYMBOL = "__ain_entry_result"

#: The compiler-emitted ``@هاش`` (ruling 16): FNV-1a over a byte range.
HASH_SYMBOL = "__ain_hash"
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


class CodegenError(Exception):
    """An internal inconsistency the code generator cannot work around."""


def _fold(name: str) -> str:
    """The folded key of a library name (the checker already folded everything)."""
    from .tokens import normalize_identifier

    return normalize_identifier(name)


_BUILTIN_KEYS = {
    _fold(BUILTIN_MEMCPY): "memcpy",
    _fold(BUILTIN_MEMSET): "memset",
    _fold(BUILTIN_MEMZERO): "memzero",
    _fold(BUILTIN_MEMCMP): "memcmp",
    _fold(BUILTIN_SQRT): "sqrt",
}


def _is_float(ty: Type) -> bool:
    return isinstance(ty, types.FloatType)


def _is_double(ty: Type) -> bool:
    return isinstance(ty, types.FloatType) and ty.bits == 64


def _is_void(ty: Type) -> bool:
    return isinstance(ty, (types.UnitType, types.NeverType)) or size_of(ty) == 0


def _in_register(ty: Type) -> bool:
    """Is a value of ``ty`` carried *in* ``x0``/``d0`` rather than by address?"""
    if isinstance(
        ty,
        (
            types.IntType,
            types.FloatType,
            types.BoolType,
            types.CharType,
            types.PointerType,
            types.RefType,
            types.FnPtrType,
        ),
    ):
        return True
    if isinstance(ty, types.OptionalType):
        # A niche optional is carried exactly like the thing it wraps, so
        # ``*ت؟`` is one register while ``نص؟`` and ``[]ت؟`` stay two-word
        # aggregates behind an address (Part 4 §1.2, ruling 28).
        return types.optional_is_niche(ty) and _in_register(ty.inner)
    return False


def _indirect(ty: Type) -> bool:
    """Does a value of ``ty`` live in memory, with its address in ``x0``?"""
    return not _in_register(ty) and not _is_void(ty)


def _first_float(ty: Type) -> Optional[types.FloatType]:
    if isinstance(ty, types.FloatType):
        return ty
    if isinstance(ty, types.ArrayType):
        return _first_float(ty.elem)
    if isinstance(ty, types.StructType):
        for info in ty.fields:
            found = _first_float(info.type)
            if found is not None:
                return found
    return None


def _hfa_info(ty: Type) -> Optional[Tuple[int, bool]]:
    """``(member count, is double)`` when ``ty`` is a homogeneous float aggregate.

    An HFA of at most four ``ع٣٢``/``ع٦٤`` members travels in consecutive ``v``
    registers rather than in ``x`` ones, and comes back the same way even when
    it is larger than 16 bytes (Part 6 §5.2).  Its members are laid out at
    ``i * size`` -- identical types under C layout leave no padding -- so the
    aggregate's bytes and the register sequence are the same thing.
    """
    if not types.is_aggregate(ty) or isinstance(ty, (types.SliceType, types.StrType)):
        return None
    count = types.hfa_members(ty)
    if count is None:
        return None
    member = _first_float(ty)
    if member is None:  # pragma: no cover - hfa_members already proved there is one
        return None
    return count, member.bits == 64


def _returns_indirect(ty: Type) -> bool:
    """Does ``ty`` come back through the caller's buffer in ``x8``?"""
    return _indirect(ty) and size_of(ty) > 16 and _hfa_info(ty) is None


def _int_bits(ty: Type) -> int:
    if isinstance(ty, types.IntType):
        return ty.bits
    if isinstance(ty, types.BoolType):
        return 8
    if isinstance(ty, types.CharType):
        return 32
    return 64


def _int_signed(ty: Type) -> bool:
    return isinstance(ty, types.IntType) and ty.signed


def _access_size(ty: Type) -> int:
    """Bytes one load/store of ``ty`` moves (only for register-carried types)."""
    if isinstance(ty, types.BoolType):
        return 1
    if isinstance(ty, types.CharType):
        return 4
    if isinstance(ty, types.IntType):
        return ty.size
    if isinstance(ty, types.FloatType):
        return ty.bits // 8
    if isinstance(ty, types.OptionalType) and types.optional_is_niche(ty):
        return _access_size(ty.inner)
    return 8


def _uncast(node: ast.Expr) -> ast.Expr:
    while isinstance(node, ast.Paren):
        node = node.inner
    return node


# --------------------------------------------------------------------------- #
# The parts handed to the linker                                               #
# --------------------------------------------------------------------------- #


@dataclass
class ImageParts:
    """What :func:`generate` hands to :func:`ain.backend.pe.link_pe`."""

    sections: List[pe.Section]
    symbols: Dict[str, Tuple[int, int]]
    imports: Dict[str, List[str]]
    fixups: List[Any]
    entry_symbol: str
    listing: str = ""


# --------------------------------------------------------------------------- #
# Frame layout                                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class LoopCtx:
    """One open loop, so ``اخرج``/``كمّل`` know where to branch."""

    label: Optional[str]
    break_label: Label
    continue_label: Label
    result_off: Optional[int] = None
    result_ty: Optional[Type] = None
    defer_depth: int = 0


# --------------------------------------------------------------------------- #
# The generator                                                                #
# --------------------------------------------------------------------------- #


class Generator:
    """Emits every section of one :class:`ain.program.Program`."""

    def __init__(self, program: Program, diags: DiagnosticBag) -> None:
        self.program = program
        self.diags = diags
        self.text = Assembler(section_index=0)
        self.rdata = Assembler(section_index=1)
        self.data = Assembler(section_index=2)
        #: float bit pattern -> ``.rdata`` symbol
        self.floats: Dict[Tuple[int, int], str] = {}
        #: helper routines already emitted into ``.text``
        self.helpers: set[str] = set()
        #: symbols already defined for aggregate constants in ``.rdata``
        self.const_blobs: Dict[str, str] = {}
        #: what :meth:`unsupported` has already said, so a measuring pass does
        #: not repeat it
        self._reported: set[Any] = set()
        self.true_id = program.strings.intern(BOOL_TRUE_TEXT)
        self.false_id = program.strings.intern(BOOL_FALSE_TEXT)
        self._next_id = 0

    # -- diagnostics --------------------------------------------------------- #

    def unsupported(self, what: str, span: Span | None) -> None:
        # Every function body is emitted two or three times to measure its
        # frame, so the same hole would otherwise be reported once per pass.
        key = (what, None if span is None else (span.file_id, span.start, span.end))
        if key in self._reported:
            return
        self._reported.add(key)
        self.diags.add(diag.unimplemented(what, span))

    def unique(self, prefix: str) -> str:
        self._next_id += 1
        return f"{prefix}${self._next_id}"

    # -- .rdata -------------------------------------------------------------- #

    def emit_strings(self) -> None:
        for entry in self.program.strings:
            self.rdata.align(8, fill_nop=False)
            self.rdata.define_symbol(entry.symbol)
            self.rdata.emit_bytes(entry.data)

    def emit_trap_table(self) -> None:
        sites = self.program.traps.sites
        messages: List[Tuple[str, int]] = []
        for site in sites:
            entry = self.program.strings[site.message_string_id]
            messages.append((entry.symbol, len(entry.data)))
        rt.emit_trap_message_table(self.rdata, messages)

    def float_symbol(self, value: float, is_double: bool) -> str:
        if is_double:
            bits = int.from_bytes(struct.pack("<d", value), "little")
        else:
            bits = int.from_bytes(struct.pack("<f", value), "little")
        key = (bits, 8 if is_double else 4)
        found = self.floats.get(key)
        if found is not None:
            return found
        symbol = f"عشري${len(self.floats)}"
        self.floats[key] = symbol
        self.rdata.align(8, fill_nop=False)
        self.rdata.define_symbol(symbol)
        if is_double:
            self.rdata.emit_u64(bits)
        else:
            self.rdata.emit_u32(bits)
        return symbol

    # -- globals ------------------------------------------------------------- #

    def emit_globals(self) -> None:
        for var in self.program.globals:
            if var.dll:  # imported through the IAT; no storage of our own
                continue
            target = self.data if var.is_mut else self.rdata
            align = max(align_of(var.ty), 1)
            target.align(max(align, 8), fill_nop=False)
            target.define_symbol(var.symbol)
            init = var.init if var.init is not None else ConstZero(var.ty)
            self.emit_const(target, init, var.ty)

    def emit_const(self, out: Assembler, value: ConstValue, ty: Type) -> None:
        """Append the bytes of a folded constant, registering ``DIR64`` fixups."""
        start = out.offset
        size = size_of(ty)
        self._emit_const_bytes(out, value, ty)
        written = out.offset - start
        if written < size:
            out.emit_bytes(bytes(size - written))
        elif written > size:  # pragma: no cover - defensive
            raise CodegenError(f"constant of {ty.key()} wrote {written} > {size} bytes")

    def _emit_const_bytes(self, out: Assembler, value: ConstValue, ty: Type) -> None:
        if isinstance(value, (ConstZero, ConstUndef, ConstNone)):
            out.emit_bytes(bytes(size_of(ty)))
            return
        if isinstance(value, ConstInt):
            width = _access_size(ty) if _in_register(ty) else size_of(ty)
            out.emit_bytes((value.value & ((1 << (width * 8)) - 1)).to_bytes(width, "little"))
            return
        if isinstance(value, ConstBool):
            out.emit_u8(1 if value.value else 0)
            return
        if isinstance(value, ConstChar):
            out.emit_u32(value.value)
            return
        if isinstance(value, ConstFloat):
            if _is_double(ty):
                out.emit_bytes(struct.pack("<d", value.value))
            else:
                out.emit_bytes(struct.pack("<f", value.value))
            return
        if isinstance(value, ConstStr):
            entry = self.program.strings[value.string_id]
            slot = out.emit_u64(0)
            out.fixups.append(pe.Fixup(out.section_index, slot, pe.DIR64, entry.symbol, 0))
            out.emit_u64(value.length or len(entry.data))
            return
        if isinstance(value, ConstBytes):
            entry = self.program.strings[value.string_id]
            slot = out.emit_u64(0)
            out.fixups.append(pe.Fixup(out.section_index, slot, pe.DIR64, entry.symbol, 0))
            return
        if isinstance(value, ConstFnPtr):
            slot = out.emit_u64(0)
            out.fixups.append(pe.Fixup(out.section_index, slot, pe.DIR64, value.symbol, 0))
            return
        if isinstance(value, ConstArray):
            elem = ty.elem if isinstance(ty, types.ArrayType) else value.ty
            step = size_of(elem)
            base = out.offset
            for index, item in enumerate(value.items):
                pad = base + index * step - out.offset
                if pad > 0:
                    out.emit_bytes(bytes(pad))
                self.emit_const(out, item, elem)
            return
        if isinstance(value, ConstStruct):
            struct_ty = ty if isinstance(ty, types.StructType) else value.ty
            if not isinstance(struct_ty, types.StructType):  # pragma: no cover
                raise CodegenError("struct constant without a struct type")
            base = out.offset
            for info, item in zip(struct_ty.fields, value.fields):
                pad = base + info.offset - out.offset
                if pad > 0:
                    out.emit_bytes(bytes(pad))
                self.emit_const(out, item, info.type)
            return
        if isinstance(value, ConstUnion):
            union = ty if isinstance(ty, types.UnionType) else value.ty
            if not isinstance(union, types.UnionType):  # pragma: no cover
                raise CodegenError("union constant without a union type")
            base = out.offset
            tag_ty = union.tag_type or types.U8
            self.emit_const(out, ConstInt(tag_ty, value.tag), tag_ty)
            info = union.variant_named(value.variant)
            if info is not None:
                for field_info, item in zip(info.fields, value.payload):
                    pad = base + field_info.offset - out.offset
                    if pad > 0:
                        out.emit_bytes(bytes(pad))
                    self.emit_const(out, item, field_info.type)
            return
        raise CodegenError(f"cannot emit constant {type(value).__name__}")

    def const_blob(self, value: ConstValue, ty: Type) -> str:
        """A ``.rdata`` symbol holding ``value``; interned by its bytes."""
        probe = Assembler(section_index=self.rdata.section_index)
        self.emit_const(probe, value, ty)
        key = probe.finalize().hex() + "|" + "|".join(
            f"{f.offset}:{f.symbol}" for f in probe.fixups
        )
        found = self.const_blobs.get(key)
        if found is not None:
            return found
        symbol = self.unique("ثابت")
        self.const_blobs[key] = symbol
        self.rdata.align(max(align_of(ty), 8), fill_nop=False)
        self.rdata.define_symbol(symbol)
        self.emit_const(self.rdata, value, ty)
        return symbol

    # -- .text --------------------------------------------------------------- #

    def emit_runtime(self) -> None:
        runtime = rt.Runtime(
            text=self.text,
            data=self.data,
            trap_message_count=len(self.program.traps),
            emit_trap=True,
        )
        runtime.emit_data()
        runtime.emit_text()

    def emit_entry_stub(self) -> str:
        program = self.program
        if program.freestanding:
            for fn in program.functions:
                if fn.is_export and fn.export_name:
                    return fn.symbol
            self.unsupported("«--بدون_نظام» من غير «@تصدير @اسم(\"_start\")»", None)
            return rt.START_SYMBOL
        entry = program.entry
        if entry is None:  # pragma: no cover - Program invariant
            raise CodegenError("no entry function")
        runtime = rt.Runtime(text=self.text, data=self.data)
        kind = program.entry_kind
        if kind is EntryKind.RESULT:
            # The wrapper turns ``فاضي والا غ`` into an exit code, so the runtime
            # stub keeps its simple ``bl entry; ExitProcess(w0)`` shape.
            runtime.emit_start(self.emit_result_entry(entry), EntryKind.EXIT_CODE)
            return rt.START_SYMBOL
        runtime.emit_start(entry.symbol, kind)
        return rt.START_SYMBOL

    def raw_text(self, text: str) -> Tuple[str, int]:
        """A ``.rdata`` blob of ``text`` in UTF-8, interned by its bytes."""
        data = text.encode("utf-8")
        key = "نص:" + data.hex()
        found = self.const_blobs.get(key)
        if found is None:
            found = self.unique("رسالة")
            self.const_blobs[key] = found
            self.rdata.align(8, fill_nop=False)
            self.rdata.define_symbol(found)
            self.rdata.emit_bytes(data)
        return found, len(data)

    def write_blob(self, text: str) -> None:
        """``__ain_write(STD_ERROR, blob, len)`` for one compile-time string."""
        symbol, length = self.raw_text(text)
        a = self.text
        a.adrp_sym(X1, symbol)
        a.add_lo12_sym(X1, X1, symbol)
        a.emit_words(enc.mov_imm(X2, length))
        a.emit_words(enc.mov_imm(X0, rt.STD_ERROR))
        a.bl_sym(rt.WRITE_SYMBOL)

    def emit_result_entry(self, entry: FnInstance) -> str:
        """``دالة ابدأ(): فاضي والا غ`` -- print one line, then exit 1 (Part 4 §19).

        Written by hand rather than through :class:`FnEmitter`: it has no عين
        body, and it is the one place that has to know how a *prelude* error
        prints (ruling 12).
        """
        ret = entry.ret
        symbol = ENTRY_RESULT_SYMBOL
        a = self.text
        a.align(4)
        a.define_symbol(symbol)
        if not isinstance(ret, types.ResultType):  # pragma: no cover - invariant
            a.emit_words(enc.mov_imm(X0, 0, False))
            a.emit(enc.ret())
            return symbol
        size = size_of(ret)
        payload = types.result_payload_offset(ret.ok, ret.err)
        buf = 0
        scratch = align_up(max(size, 16), 8)
        frame = align_up(scratch + FMT_BUFFER + 16, 16)
        a.emit(enc.stp(FP, LR, SP, -16, "pre"))
        a.emit(enc.mov_sp(FP, SP))
        a.emit(enc.sub_imm(SP, SP, frame))
        if size > 16:
            a.emit(enc.add_imm(X8, SP, buf))
        a.bl_sym(entry.symbol)
        if size <= 16:
            a.emit(enc.str_imm(X0, SP, buf, 8))
            if size > 8:
                a.emit(enc.str_imm(X1, SP, buf + 8, 8))
        ok = a.new_label()
        done = a.new_label()
        a.emit(enc.ldr_imm(X9, SP, buf, 1))
        a.cbz(X9, ok)
        self.emit_error_line(ret.err, buf + payload, scratch)
        a.emit_words(enc.mov_imm(X0, 1, False))
        a.b(done)
        a.bind(ok)
        a.emit_words(enc.mov_imm(X0, 0, False))
        a.bind(done)
        a.emit(enc.add_imm(SP, SP, frame))
        a.emit(enc.ldp(FP, LR, SP, 16, "post"))
        a.emit(enc.ret())
        return symbol

    def emit_error_line(self, err: Type, off: int, scratch: int) -> None:
        """Write the ``غ`` at ``[sp, off]`` to standard error, plus a newline."""
        a = self.text
        if isinstance(err, types.StrType):
            a.emit(enc.ldr_imm(X1, SP, off, 8))
            a.emit(enc.ldr_imm(X2, SP, off + 8, 8))
            a.emit_words(enc.mov_imm(X0, rt.STD_ERROR))
            a.bl_sym(rt.WRITE_SYMBOL)
            self.write_blob("\n")
            return
        if isinstance(err, types.UnionType):
            tag_ty = err.tag_type or types.U8
            after = a.new_label()
            size = _access_size(tag_ty)
            for info in err.variants:
                nxt = a.new_label()
                # a negative explicit tag makes the tag type signed (Part 4 §6)
                if _int_signed(tag_ty) and size == 1:
                    a.emit(enc.ldrsb(X9, SP, off, True))
                elif _int_signed(tag_ty) and size == 2:
                    a.emit(enc.ldrsh(X9, SP, off, True))
                elif _int_signed(tag_ty) and size == 4:
                    a.emit(enc.ldrsw(X9, SP, off))
                else:
                    a.emit(enc.ldr_imm(X9, SP, off, size))
                a.emit_words(enc.mov_imm(X10, info.tag))
                a.emit(enc.cmp_reg(X9, X10))
                a.b_cond("ne", nxt)
                self.write_blob(info.name)
                if info.fields:
                    self.write_blob("(")
                    self.emit_error_payload(info.fields[0], off, scratch)
                    self.write_blob(")")
                a.b(after)
                a.bind(nxt)
            a.bind(after)
            self.write_blob("\n")
            return
        self.write_blob("مشكلة\n")  # pragma: no cover - ENTRY_ERROR_TYPES guards this

    def emit_error_payload(
        self, info: types.FieldInfo, union_off: int, scratch: int
    ) -> None:
        """One payload value of a prelude error variant, عين-٠ formatting."""
        a = self.text
        # ``info.offset`` counts from the union's first byte
        at = union_off + info.offset
        ty = info.type
        if isinstance(ty, types.StrType):
            a.emit(enc.ldr_imm(X1, SP, at, 8))
            a.emit(enc.ldr_imm(X2, SP, at + 8, 8))
            a.emit_words(enc.mov_imm(X0, rt.STD_ERROR))
            a.bl_sym(rt.WRITE_SYMBOL)
            return
        if types.is_integer(ty):
            width = _access_size(ty)
            if _int_signed(ty):
                if width == 1:
                    a.emit(enc.ldrsb(X1, SP, at, True))
                elif width == 2:
                    a.emit(enc.ldrsh(X1, SP, at, True))
                elif width == 4:
                    a.emit(enc.ldrsw(X1, SP, at))
                else:
                    a.emit(enc.ldr_imm(X1, SP, at, 8))
            else:
                a.emit(enc.ldr_imm(X1, SP, at, width))
            a.emit(enc.add_imm(X0, SP, scratch))
            a.emit_words(enc.mov_imm(X2, 1 if _int_signed(ty) else 0))
            a.emit_words(enc.mov_imm(X3, 10))
            a.emit_words(enc.mov_imm(X4, 0))
            a.bl_sym(rt.FMT_INT_SYMBOL)
            a.emit(enc.mov_reg(X2, X0))
            a.emit(enc.add_imm(X1, SP, scratch))
            a.emit_words(enc.mov_imm(X0, rt.STD_ERROR))
            a.bl_sym(rt.WRITE_SYMBOL)
            return
        self.write_blob("…")

    def emit_functions(self) -> None:
        for fn in self.program.functions:
            if fn.is_builtin:
                self.emit_builtin(fn)
                continue
            if fn.body is None:  # pragma: no cover - Program invariant
                self.unsupported(f"دالة من غير جسم: {fn.name}", fn.span)
                continue
            FnEmitter(self, fn).run()

    def emit_builtin(self, fn: FnInstance) -> None:
        """The ``@مدمج`` bodies of ARCHITECTURE §9.2."""
        kind = _BUILTIN_KEYS.get(fn.name)
        a = self.text
        a.align(4)
        a.define_symbol(fn.symbol)
        if kind == "sqrt":
            a.emit(enc.fsqrt(0, 0, True))
            a.emit(enc.ret())
            return
        if kind is None:
            self.unsupported(f"@مدمج {fn.name}", fn.span)
            a.emit(enc.ret())
            return
        # the three memory routines are thin wrappers over the runtime's
        a.emit(enc.stp(FP, LR, SP, -16, "pre"))
        a.emit(enc.mov_sp(FP, SP))
        if kind == "memcpy":
            a.bl_sym(rt.MEMCPY_SYMBOL)
        elif kind == "memset":
            a.bl_sym(rt.MEMSET_SYMBOL)
        elif kind == "memzero":
            a.emit(enc.mov_reg(X2, X1))
            a.emit(enc.mov_imm(X1, 0)[0])
            a.bl_sym(rt.MEMSET_SYMBOL)
        elif kind == "memcmp":
            a.bl_sym(rt.MEMCMP_SYMBOL)
        a.emit(enc.ldp(FP, LR, SP, 16, "post"))
        a.emit(enc.ret())

    def need_hash_bytes(self) -> str:
        """``__ain_hash(ptr, len) -> ط٦٤`` -- FNV-1a, the compiler's ``@هاش``."""
        if HASH_SYMBOL in self.helpers:
            return HASH_SYMBOL
        self.helpers.add(HASH_SYMBOL)
        a = self.text
        a.align(4)
        a.define_symbol(HASH_SYMBOL)
        loop = a.new_label()
        done = a.new_label()
        a.emit_words(enc.mov_imm(X9, FNV_OFFSET))
        a.emit_words(enc.mov_imm(X10, FNV_PRIME))
        a.emit_words(enc.mov_imm(X11, 0))
        a.bind(loop)
        a.emit(enc.cmp_reg(X11, X1))
        a.b_cond("hs", done)
        a.emit(enc.ldr_reg(X12, X0, X11, 1))
        a.emit(enc.eor_reg(X9, X9, X12))
        a.emit(enc.mul(X9, X9, X10))
        a.emit(enc.add_imm(X11, X11, 1))
        a.b(loop)
        a.bind(done)
        a.emit(enc.mov_reg(X0, X9))
        a.emit(enc.ret())
        return HASH_SYMBOL

    def need_char_utf8(self) -> str:
        """``__ain_char_utf8(buf, scalar) -> length`` -- one ``حرف`` as UTF-8."""
        if CHAR_UTF8_SYMBOL in self.helpers:
            return CHAR_UTF8_SYMBOL
        self.helpers.add(CHAR_UTF8_SYMBOL)
        a = self.text
        a.align(4)
        a.define_symbol(CHAR_UTF8_SYMBOL)
        one = a.new_label()
        two = a.new_label()
        three = a.new_label()
        four = a.new_label()
        done = a.new_label()
        a.emit(enc.cmp_imm(X1, 0x80))
        a.b_cond("lo", one)
        a.emit_words(enc.mov_imm(X9, 0x800))
        a.emit(enc.cmp_reg(X1, X9))
        a.b_cond("lo", two)
        a.emit_words(enc.mov_imm(X9, 0x10000))
        a.emit(enc.cmp_reg(X1, X9))
        a.b_cond("lo", three)
        a.b(four)

        a.bind(one)
        a.emit(enc.str_imm(X1, X0, 0, 1))
        a.emit_words(enc.mov_imm(X0, 1))
        a.b(done)

        a.bind(two)
        a.emit(enc.lsr_imm(X9, X1, 6))
        a.emit(enc.orr_imm(X9, X9, 0xC0))
        a.emit(enc.str_imm(X9, X0, 0, 1))
        a.emit(enc.and_imm(X9, X1, 0x3F))
        a.emit(enc.orr_imm(X9, X9, 0x80))
        a.emit(enc.str_imm(X9, X0, 1, 1))
        a.emit_words(enc.mov_imm(X0, 2))
        a.b(done)

        a.bind(three)
        a.emit(enc.lsr_imm(X9, X1, 12))
        a.emit(enc.orr_imm(X9, X9, 0xE0))
        a.emit(enc.str_imm(X9, X0, 0, 1))
        a.emit(enc.lsr_imm(X9, X1, 6))
        a.emit(enc.and_imm(X9, X9, 0x3F))
        a.emit(enc.orr_imm(X9, X9, 0x80))
        a.emit(enc.str_imm(X9, X0, 1, 1))
        a.emit(enc.and_imm(X9, X1, 0x3F))
        a.emit(enc.orr_imm(X9, X9, 0x80))
        a.emit(enc.str_imm(X9, X0, 2, 1))
        a.emit_words(enc.mov_imm(X0, 3))
        a.b(done)

        a.bind(four)
        a.emit(enc.lsr_imm(X9, X1, 18))
        a.emit(enc.orr_imm(X9, X9, 0xF0))
        a.emit(enc.str_imm(X9, X0, 0, 1))
        for shift, at in ((12, 1), (6, 2)):
            a.emit(enc.lsr_imm(X9, X1, shift))
            a.emit(enc.and_imm(X9, X9, 0x3F))
            a.emit(enc.orr_imm(X9, X9, 0x80))
            a.emit(enc.str_imm(X9, X0, at, 1))
        a.emit(enc.and_imm(X9, X1, 0x3F))
        a.emit(enc.orr_imm(X9, X9, 0x80))
        a.emit(enc.str_imm(X9, X0, 3, 1))
        a.emit_words(enc.mov_imm(X0, 4))

        a.bind(done)
        a.emit(enc.ret())
        return CHAR_UTF8_SYMBOL

    # -- the whole image ------------------------------------------------------ #

    def build(self) -> ImageParts:
        self.emit_strings()
        self.emit_trap_table()
        self.emit_globals()
        self.emit_runtime()
        self.emit_functions()
        entry_symbol = self.emit_entry_stub()

        # every section must be non-empty (the loader rejects a zero-size one)
        for a in (self.text, self.rdata, self.data):
            if len(a) == 0:
                a.emit_bytes(bytes(8))
        self.rdata.align(16, fill_nop=False)
        self.data.align(16, fill_nop=False)

        sections: List[pe.Section] = []
        symbols: Dict[str, Tuple[int, int]] = {}
        fixups: List[Any] = []
        specs = (
            (".text", self.text, pe.TEXT),
            (".rdata", self.rdata, pe.RDATA),
            (".data", self.data, pe.DATA),
        )
        for index, (name, a, characteristics) in enumerate(specs):
            data = bytearray(a.finalize())
            sections.append(pe.Section(name, data, characteristics, align=16))
            for symbol, offset in a.symbols_defined.items():
                if symbol in symbols:  # pragma: no cover - defensive
                    raise CodegenError(f"symbol {symbol!r} defined twice")
                symbols[symbol] = (index, offset)
            fixups.extend(a.fixups)
        imports = rt.merge_imports(self.program.imports())
        return ImageParts(
            sections=sections,
            symbols=symbols,
            imports=imports,
            fixups=fixups,
            entry_symbol=entry_symbol,
            listing=self.listing(sections, symbols),
        )

    def listing(
        self, sections: Sequence[pe.Section], symbols: Dict[str, Tuple[int, int]]
    ) -> str:
        lines: List[str] = []
        by_section: Dict[int, List[Tuple[int, str]]] = {}
        for symbol, (index, offset) in symbols.items():
            by_section.setdefault(index, []).append((offset, symbol))
        for index, section in enumerate(sections):
            lines.append(f"; قسم {section.name}  ({len(section.data)} بايت)")
            for offset, symbol in sorted(by_section.get(index, [])):
                lines.append(f";   {offset:#08x}  {symbol}")
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# One function                                                                 #
# --------------------------------------------------------------------------- #


class FnEmitter:
    """Emits one :class:`ain.program.FnInstance` into ``.text``."""

    def __init__(self, gen: Generator, fn: FnInstance) -> None:
        self.gen = gen
        self.fn = fn
        self.program = gen.program
        self.a: Assembler = gen.text
        self.trial = False
        self.outgoing = 0
        self.frame = 0
        self.temp_base = 0
        self.temp_top = 0
        self.max_temp = 0
        self.max_outgoing = 0
        self.ret_label: Label = gen.text.new_label()
        self.loops: List[LoopCtx] = []
        self.defers: List[List[ast.Defer]] = []
        self.indirect_ret_off: Optional[int] = None
        self.ret_slot = 0
        self.unchecked = fn.unchecked_arith

    # -- driving the two passes ---------------------------------------------- #

    def run(self) -> None:
        """Measure the frame in a scratch assembler, then emit it for real.

        No slot or temporary offset depends on the frame size (they are all
        ``sp``-relative and ``sp`` never moves inside a body), so the only thing
        the measuring pass decides is the prologue's ``sub sp`` and the size of
        the outgoing-argument area.  Both estimates only ever grow, so the loop
        settles after two or three rounds.
        """
        outgoing = 0
        frame = 0
        for _ in range(6):
            scratch = Assembler(section_index=self.gen.text.section_index)
            self.emit_pass(scratch, outgoing, frame, trial=True)
            need_frame = max(frame, align_up(self.max_temp, 16))
            need_out = max(outgoing, align_up(self.max_outgoing, 16))
            if need_frame == frame and need_out == outgoing:
                break
            frame, outgoing = need_frame, need_out
        self.emit_pass(self.gen.text, outgoing, frame, trial=False)
        if self.max_temp > frame or self.max_outgoing > outgoing:  # pragma: no cover
            raise CodegenError(f"frame of {self.fn.symbol!r} did not settle")

    def emit_pass(self, out: Assembler, outgoing: int, frame: int, trial: bool) -> None:
        self.a = out
        self.trial = trial
        self.outgoing = outgoing
        self.frame = frame
        self.loops = []
        self.defers = []
        self.max_outgoing = 0
        self.ret_label = out.new_label()
        self.layout_slots()
        out.align(4)
        if not trial:
            out.define_symbol(self.fn.symbol)
        self.fn.frame_size = frame
        self.prologue()
        self.spill_params()
        body = self.fn.body
        if isinstance(body, ast.Block):
            self.emit_block_value(body, self.fn.ret)
        else:
            self.defers.append([])
            self.emit_return_value(body, 1)
            self.defers.pop()
        self.emit_epilogue()

    def layout_slots(self) -> None:
        off = self.outgoing
        if _returns_indirect(self.fn.ret):
            off = align_up(off, 8)
            self.indirect_ret_off = off
            off += 8
        else:
            self.indirect_ret_off = None
        for slot in self.fn.locals:
            align = max(slot.align_override or align_of(slot.ty), 1)
            off = align_up(off, align)
            slot.offset = off
            off += max(size_of(slot.ty), 1)
        # A fixed home for the value of a ``رجّع``: the deferred bodies run
        # between computing it and placing it in the ABI's register, and they
        # are ordinary code that clobbers everything (ARCHITECTURE §6).
        ret = self.fn.ret
        if _is_void(ret):
            self.ret_slot = 0
        else:
            off = align_up(off, max(align_of(ret), 1))
            self.ret_slot = off
            off += max(size_of(ret), 1)
        self.temp_base = align_up(off, 16)
        self.temp_top = self.temp_base
        self.max_temp = self.temp_top

    # -- temporaries ---------------------------------------------------------- #

    def temp(self, size: int, align: int = 8) -> int:
        self.temp_top = align_up(self.temp_top, max(align, 1))
        off = self.temp_top
        self.temp_top += max(size, 1)
        if self.temp_top > self.max_temp:
            self.max_temp = self.temp_top
        return off

    def temp_for(self, ty: Type) -> int:
        return self.temp(max(size_of(ty), 1), max(align_of(ty), 1))

    # -- prologue / epilogue --------------------------------------------------- #

    def prologue(self) -> None:
        a = self.a
        a.emit(enc.stp(FP, LR, SP, -16, "pre"))
        a.emit(enc.mov_sp(FP, SP))
        if self.frame:
            if self.frame > PAGE:
                self.stack_probe(self.frame)
            self.sub_sp(self.frame)

    def stack_probe(self, size: int) -> None:
        """Touch every page of a big frame before ``sp`` moves (Part 6 §5)."""
        a = self.a
        a.emit(enc.mov_sp(X9, SP))
        a.emit_words(enc.mov_imm(X10, size))
        loop = a.new_label()
        done = a.new_label()
        a.bind(loop)
        a.emit_words(enc.mov_imm(X11, PAGE))
        a.emit(enc.cmp_reg(X10, X11))
        a.b_cond("lo", done)
        a.emit(enc.sub_imm(X9, X9, 1, True))  # x9 -= 4096
        a.emit(enc.str_imm(enc.XZR, X9, 0, 8))
        a.emit(enc.sub_imm(X10, X10, 1, True))
        a.b(loop)
        a.bind(done)

    def sub_sp(self, size: int) -> None:
        a = self.a
        if size <= 4095:
            a.emit(enc.sub_imm(SP, SP, size))
        elif size % PAGE == 0 and (size >> 12) <= 4095:
            a.emit(enc.sub_imm(SP, SP, size >> 12, True))
        else:
            a.emit_words(enc.mov_imm(X9, size))
            a.emit(enc.sub_ext(SP, SP, X9, "UXTX", 0))

    def add_sp(self, size: int) -> None:
        a = self.a
        if size <= 4095:
            a.emit(enc.add_imm(SP, SP, size))
        elif size % PAGE == 0 and (size >> 12) <= 4095:
            a.emit(enc.add_imm(SP, SP, size >> 12, True))
        else:
            a.emit_words(enc.mov_imm(X9, size))
            a.emit(enc.add_ext(SP, SP, X9, "UXTX", 0))

    def emit_epilogue(self) -> None:
        a = self.a
        a.bind(self.ret_label)
        if self.frame:
            self.add_sp(self.frame)
        a.emit(enc.ldp(FP, LR, SP, 16, "post"))
        a.emit(enc.ret())

    def spill_params(self) -> None:
        """Move the incoming arguments from ``x0``-``x7``/``d0``-``d7`` to slots.

        In two phases on purpose: copying a by-value aggregate calls
        ``__ain_memcpy``, which clobbers ``x0``-``x2``, so **every** incoming
        register is parked in a scratch word first and only then unpacked.
        """
        if self.indirect_ret_off is not None:
            self.store_at(SP, self.indirect_ret_off, X8, 8)
        ngrn = 0
        nsrn = 0
        stack = self.frame + 16  # arguments the caller pushed sit above our frame
        jobs: List[Tuple[LocalSlot, str, int]] = []
        for slot in self.fn.params:
            ty = slot.ty
            if _is_void(ty):
                continue
            if _is_float(ty):
                scratch = self.temp(8, 8)
                if nsrn < 8:
                    self.store_fp_at(SP, scratch, nsrn, _is_double(ty))
                    nsrn += 1
                else:
                    self.load_at(X9, SP, stack, 8, False)
                    self.store_at(SP, scratch, X9, 8)
                    stack += 8
                jobs.append((slot, "float", scratch))
                continue
            hfa = _hfa_info(ty)
            if hfa is not None and nsrn + hfa[0] <= 8:
                count, is_double = hfa
                step = 8 if is_double else 4
                scratch = self.temp(align_up(count * step, 8), 8)
                for index in range(count):
                    self.store_fp_at(SP, scratch + index * step, nsrn + index, is_double)
                nsrn += count
                jobs.append((slot, "aggregate", scratch))
                continue
            if hfa is not None:
                nsrn = 8
                scratch = self.temp(align_up(size_of(ty), 8), 8)
                for index in range((size_of(ty) + 7) // 8):
                    self.load_at(X9, SP, stack, 8, False)
                    self.store_at(SP, scratch + index * 8, X9, 8)
                    stack += 8
                jobs.append((slot, "aggregate", scratch))
                continue
            if _indirect(ty):
                size = size_of(ty)
                if size > 16:
                    scratch = self.temp(8, 8)
                    if ngrn < 8:
                        self.store_at(SP, scratch, ngrn, 8)
                        ngrn += 1
                    else:
                        self.load_at(X9, SP, stack, 8, False)
                        self.store_at(SP, scratch, X9, 8)
                        stack += 8
                    jobs.append((slot, "pointer", scratch))
                    continue
                words = (size + 7) // 8
                scratch = self.temp(16, 8)
                if ngrn + words <= 8:
                    for i in range(words):
                        self.store_at(SP, scratch + i * 8, ngrn + i, 8)
                    ngrn += words
                else:
                    ngrn = 8
                    for i in range(words):
                        self.load_at(X9, SP, stack, 8, False)
                        self.store_at(SP, scratch + i * 8, X9, 8)
                        stack += 8
                jobs.append((slot, "aggregate", scratch))
                continue
            scratch = self.temp(8, 8)
            if ngrn < 8:
                self.store_at(SP, scratch, ngrn, 8)
                ngrn += 1
            else:
                self.load_at(X9, SP, stack, 8, False)
                self.store_at(SP, scratch, X9, 8)
                stack += 8
            jobs.append((slot, "scalar", scratch))
        for slot, kind, scratch in jobs:
            ty = slot.ty
            if kind == "float":
                self.load_fp_at(0, SP, scratch, _is_double(ty))
                self.store_fp_at(SP, slot.offset or 0, 0, _is_double(ty))
            elif kind == "scalar":
                self.load_at(X9, SP, scratch, 8, False)
                self.store_at(SP, slot.offset or 0, X9, _access_size(ty))
            elif kind == "aggregate":
                self.lea(X10, slot.offset or 0)
                self.lea(X9, scratch)
                self.copy_bytes(X10, X9, size_of(ty))
            else:  # a pointer to the caller's copy
                self.load_at(X9, SP, scratch, 8, False)
                self.lea(X10, slot.offset or 0)
                self.copy_bytes(X10, X9, size_of(ty))
        self.temp_top = self.temp_base

    # -- raw memory access ----------------------------------------------------- #

    def add_offset(self, reg: int, base: int, scratch: int) -> None:
        """``reg = base + scratch``, correct when ``base`` is ``sp``.

        Register 31 is ``xzr`` in the shifted-register form of ``add`` and
        ``sp`` only in the extended-register one, so an ``sp`` base **must**
        take ``add rd, sp, rm, uxtx #0``.
        """
        self.a.emit(enc.add_ext(reg, base, scratch, "UXTX", 0))

    def lea(self, reg: int, offset: int, base: int = SP) -> None:
        """``reg = base + offset``."""
        a = self.a
        if 0 <= offset <= 4095:
            a.emit(enc.add_imm(reg, base, offset))
        else:
            a.emit_words(enc.mov_imm(X13, offset))
            self.add_offset(reg, base, X13)

    def _addr(self, base: int, offset: int, size: int) -> Tuple[int, int]:
        """A (base, offset) pair a scaled load/store can encode."""
        if 0 <= offset and offset % size == 0 and offset // size <= 4095:
            return base, offset
        self.a.emit_words(enc.mov_imm(X13, offset))
        self.add_offset(X13, base, X13)
        return X13, 0

    def load_at(self, dst: int, base: int, offset: int, size: int, signed: bool) -> None:
        a = self.a
        rn, off = self._addr(base, offset, size)
        if signed and size == 1:
            a.emit(enc.ldrsb(dst, rn, off, True))
        elif signed and size == 2:
            a.emit(enc.ldrsh(dst, rn, off, True))
        elif signed and size == 4:
            a.emit(enc.ldrsw(dst, rn, off))
        else:
            a.emit(enc.ldr_imm(dst, rn, off, size))

    def store_at(self, base: int, offset: int, src: int, size: int) -> None:
        rn, off = self._addr(base, offset, size)
        self.a.emit(enc.str_imm(src, rn, off, size))

    def load_fp_at(self, dst: int, base: int, offset: int, is_double: bool) -> None:
        size = 8 if is_double else 4
        rn, off = self._addr(base, offset, size)
        self.a.emit(enc.ldr_fp(dst, rn, off, is_double))

    def store_fp_at(self, base: int, offset: int, src: int, is_double: bool) -> None:
        size = 8 if is_double else 4
        rn, off = self._addr(base, offset, size)
        self.a.emit(enc.str_fp(src, rn, off, is_double))

    def copy_bytes(self, dst: int, src: int, size: int) -> None:
        """Copy ``size`` bytes from ``[src]`` to ``[dst]``.

        ``dst`` and ``src`` may be any registers **except** ``x12``/``x13``,
        which this routine keeps for staging: moving them into ``x0``/``x1``
        one at a time would destroy ``src`` whenever ``src`` is ``x0`` (which
        is exactly what an incoming by-value aggregate parameter looks like).
        """
        a = self.a
        if size <= 0:
            return
        if dst in (X12, X13) or src in (X12, X13):  # pragma: no cover - internal
            raise CodegenError("copy_bytes needs x12/x13 as scratch")
        if size <= 32:
            offset = 0
            for step in (8, 4, 2, 1):
                while size - offset >= step:
                    a.emit(enc.ldr_imm(X12, src, offset, step))
                    a.emit(enc.str_imm(X12, dst, offset, step))
                    offset += step
            return
        a.emit(enc.mov_reg(X12, dst))
        a.emit(enc.mov_reg(X13, src))
        a.emit(enc.mov_reg(X0, X12))
        a.emit(enc.mov_reg(X1, X13))
        a.emit_words(enc.mov_imm(X2, size))
        a.bl_sym(rt.MEMCPY_SYMBOL)

    def zero_bytes(self, dst: int, size: int) -> None:
        a = self.a
        if size <= 0:
            return
        if size <= 32:
            offset = 0
            for step in (8, 4, 2, 1):
                while size - offset >= step:
                    a.emit(enc.str_imm(enc.XZR, dst, offset, step))
                    offset += step
            return
        a.emit(enc.mov_reg(X12, dst))
        a.emit(enc.mov_reg(X0, X12))
        a.emit_words(enc.mov_imm(X1, 0))
        a.emit_words(enc.mov_imm(X2, size))
        a.bl_sym(rt.MEMSET_SYMBOL)

    # -- the accumulator ------------------------------------------------------- #

    def save(self, ty: Type) -> int:
        """Park the current value (``x0``/``d0``/an address) in an 8-byte temp."""
        off = self.temp(8, 8)
        if _is_float(ty):
            self.store_fp_at(SP, off, 0, True) if _is_double(ty) else self.store_fp_at(
                SP, off, 0, False
            )
        else:
            self.store_at(SP, off, X0, 8)
        return off

    def restore(self, off: int, ty: Type, reg: int = X0) -> None:
        if _is_float(ty):
            self.load_fp_at(reg, SP, off, _is_double(ty))
        else:
            self.load_at(reg, SP, off, 8, False)

    def mov_const(self, reg: int, value: int) -> None:
        self.a.emit_words(enc.mov_imm(reg, value & 0xFFFFFFFFFFFFFFFF if value < 0 else value))

    def set_int(self, reg: int, value: int) -> None:
        """``reg = value`` for any 64-bit pattern (negatives included)."""
        self.a.emit_words(enc.mov_imm(reg, value))

    # -- traps ----------------------------------------------------------------- #

    def trap_now(self, site: TrapSite) -> None:
        a = self.a
        a.emit_words(enc.mov_imm(X0, site.trap_id, False))
        a.bl_sym(rt.TRAP_SYMBOL)

    def trap_if(self, cond: str, site: Optional[TrapSite]) -> None:
        """Branch to a trap when ``cond`` holds (nothing when the site is None)."""
        if site is None:
            return
        a = self.a
        skip = a.new_label()
        a.b_cond(enc.invert_cond(cond), skip)
        self.trap_now(site)
        a.bind(skip)

    def trap_if_nz(self, reg: int, site: Optional[TrapSite]) -> None:
        if site is None:
            return
        a = self.a
        skip = a.new_label()
        a.cbz(reg, skip)
        self.trap_now(site)
        a.bind(skip)

    def trap_if_z(self, reg: int, site: Optional[TrapSite]) -> None:
        if site is None:
            return
        a = self.a
        skip = a.new_label()
        a.cbnz(reg, skip)
        self.trap_now(site)
        a.bind(skip)

    # ---------------------------------------------------------------------- #
    # Statements                                                             #
    # ---------------------------------------------------------------------- #

    def emit_block_value(self, block: ast.Block, want: Optional[Type]) -> None:
        """Emit a block that is the body of a function: its tail is the result."""
        self.defers.append([])
        base = self.temp_top
        tail = block.tail
        for index, stmt in enumerate(block.stmts):
            self.temp_top = base
            if index == len(block.stmts) - 1 and tail is not None:
                if want is not None and not _is_void(want):
                    self.emit_return_value(tail, 1)
                else:
                    self.emit_expr_discard(tail)
                    self.run_defers(1)
                self.defers.pop()
                self.a.b(self.ret_label)
                return
            self.emit_stmt(stmt)
        self.emit_default_return(1)
        self.defers.pop()
        self.a.b(self.ret_label)

    def emit_default_return(self, depth: int) -> None:
        """Falling off the end, or a bare ``رجّع``, in a non-``فاضي`` function.

        Part 4 §3 lets ``فاضي`` stand for ``تمام(فاضي)``, so ``دالة ف(): فاضي والا غ``
        may simply run out of statements; the tag still has to be written.
        """
        want = self.fn.ret
        if _is_void(want):
            self.run_defers(depth)
            return
        self.coerce_value(types.UNIT, want, self.fn.span)
        self.store_element(self.ret_slot, want)
        self.run_exit_defers(depth)
        self.load_element(self.ret_slot, want)
        self.place_return(want)

    def emit_return_value(self, node: ast.Expr, depth: int = 0) -> None:
        """Evaluate a ``رجّع`` value, replay ``depth`` defer frames, then place it."""
        want = self.fn.ret
        if _is_void(want):
            self.emit_expr_discard(node)
            self.run_defers(depth)
            return
        self.emit_coerced(node, want)
        self.store_element(self.ret_slot, want)
        self.run_exit_defers(depth)
        self.load_element(self.ret_slot, want)
        self.place_return(want)

    def place_return(self, want: Type) -> None:
        """Put the value now in the accumulator where the ABI wants the result."""
        if _is_void(want):
            return
        if _is_float(want) or _in_register(want):
            return
        hfa = _hfa_info(want)
        if hfa is not None:
            count, is_double = hfa
            step = 8 if is_double else 4
            self.a.emit(enc.mov_reg(X9, X0))
            for index in range(count):
                self.load_fp_at(index, X9, index * step, is_double)
            return
        size = size_of(want)
        if _returns_indirect(want):
            if self.indirect_ret_off is None:  # pragma: no cover - defensive
                raise CodegenError("indirect return without an x8 slot")
            self.a.emit(enc.mov_reg(X9, X0))
            self.load_at(X10, SP, self.indirect_ret_off, 8, False)
            self.copy_bytes(X10, X9, size)
            self.load_at(X0, SP, self.indirect_ret_off, 8, False)
            return
        # 16 bytes or less: the value goes back in x0(:x1)
        self.a.emit(enc.mov_reg(X9, X0))
        self.load_at(X0, X9, 0, 8, False)
        if size > 8:
            self.load_at(X1, X9, 8, 8, False)

    def emit_block(self, block: ast.Block) -> None:
        """A nested block used as a statement or as an expression."""
        self.defers.append([])
        base = self.temp_top
        for index, stmt in enumerate(block.stmts):
            if index:
                self.temp_top = base
            self.emit_stmt(stmt)
        self.run_defers(1)
        self.defers.pop()

    def emit_block_expr(
        self, block: ast.Block, result_off: Optional[int], result_ty: Optional[Type] = None
    ) -> None:
        """A block whose tail value is stored to ``result_off`` (if any).

        ``result_ty`` is the type the *caller* wants (the join of an ``لو`` or a
        ``شوف``); the tail is coerced to it, and the slot at ``result_off`` is
        sized for it, so an aggregate result is copied rather than aliased.
        """
        want = result_ty if result_ty is not None else block.ty
        self.defers.append([])
        base = self.temp_top
        tail = block.tail
        for index, stmt in enumerate(block.stmts):
            if index:
                self.temp_top = base
            if index == len(block.stmts) - 1 and tail is not None:
                if result_off is None or want is None or _is_void(want):
                    self.emit_expr_discard(tail)
                else:
                    self.emit_coerced(tail, want)
                    self.store_element(result_off, want)
                break
            self.emit_stmt(stmt)
        if tail is None and result_off is not None and want is not None and not _is_void(want):
            # Part 3 §3: a block whose last statement is not an expression is
            # ``فاضي``, which Part 4 §3 may still have to wrap (``تمام(فاضي)``).
            self.temp_top = base
            self.coerce_value(types.UNIT, want, block.span)
            self.store_element(result_off, want)
        self.run_defers(1)
        self.defers.pop()

    def store_saved(self, off: int, ty: Type) -> None:
        if _is_float(ty):
            self.store_fp_at(SP, off, 0, _is_double(ty))
        else:
            self.store_at(SP, off, X0, 8)

    def has_errdefer(self, depth: int) -> bool:
        """Does any of the innermost ``depth`` frames hold a ``بعدين لو مشكلة``?"""
        for frame in self.defers[len(self.defers) - depth :]:
            for deferred in frame:
                if deferred.is_errdefer:
                    return True
        return False

    def run_exit_defers(self, depth: int) -> None:
        """Replay ``depth`` defer frames for a ``رجّع`` whose value is in ``ret_slot``.

        Part 4 §13.1 runs ``بعدين لو مشكلة`` whenever the function exits with
        ``مشكلة(…)``, and Part 4 §20 is explicit that this is a **run-time**
        test of the tag of the returned value, not a static property of the
        ``رجّع``.  So when the function returns a result and any frame being
        replayed carries an errdefer, the tag at ``ret_slot`` picks between two
        inline copies of the replay.
        """
        ret = self.fn.ret
        if not isinstance(ret, types.ResultType) or not self.has_errdefer(depth):
            self.run_defers(depth)
            return
        a = self.a
        plain = a.new_label()
        joined = a.new_label()
        self.load_at(X9, SP, self.ret_slot, 1, False)
        a.cbz(X9, plain)  # tag 0 = تمام
        self.run_defers(depth, errdefer=True)
        a.b(joined)
        a.bind(plain)
        self.run_defers(depth)
        a.bind(joined)

    def run_defers(self, depth: int, *, errdefer: bool = False) -> None:
        """Emit the deferred bodies of the innermost ``depth`` frames, reversed.

        ``errdefer`` is the ``مشكلة`` exit of ``؟`` (ARCHITECTURE §6): there and
        only there a ``بعدين لو مشكلة`` body runs too.
        """
        for frame in reversed(self.defers[len(self.defers) - depth :]):
            for deferred in reversed(frame):
                if deferred.is_errdefer and not errdefer:
                    continue
                mark = self.temp_top
                if isinstance(deferred.body, ast.Block):
                    self.emit_block(deferred.body)
                else:
                    self.emit_expr_discard(deferred.body)
                self.temp_top = mark

    def emit_stmt(self, node: ast.Stmt) -> None:
        if isinstance(node, ast.ExprStmt):
            self.emit_expr_discard(node.expr)
            return
        if isinstance(node, (ast.Let, ast.Var)):
            self.emit_binding(node)
            return
        if isinstance(node, ast.ConstDecl):
            return  # folded by the checker; the name *is* the value
        if isinstance(node, ast.Assign):
            self.emit_assign(node)
            return
        if isinstance(node, ast.Return):
            if node.value is not None:
                self.emit_return_value(node.value, len(self.defers))
            else:
                self.emit_default_return(len(self.defers))
            self.a.b(self.ret_label)
            return
        if isinstance(node, ast.Break):
            self.emit_break(node)
            return
        if isinstance(node, ast.Continue):
            self.emit_continue(node)
            return
        if isinstance(node, ast.While):
            self.emit_while(node)
            return
        if isinstance(node, ast.Until):
            self.emit_until(node)
            return
        if isinstance(node, ast.ForEach):
            self.emit_foreach(node)
            return
        if isinstance(node, ast.Defer):
            if self.defers:
                self.defers[-1].append(node)
            return
        self.gen.unsupported(type(node).__name__, node.span)

    def emit_binding(self, node: ast.Let | ast.Var) -> None:
        if not node.binds:
            return
        slot = node.binds[0].resolved
        if not isinstance(slot, LocalSlot):
            if node.value is not None:
                self.emit_expr_discard(node.value)
            return
        if node.value is None:
            return
        self.emit_coerced(node.value, slot.ty)
        self.store_to_slot(slot)

    def store_to_slot(self, slot: LocalSlot) -> None:
        ty = slot.ty
        off = slot.offset or 0
        if _is_void(ty):
            return
        if _is_float(ty):
            self.store_fp_at(SP, off, 0, _is_double(ty))
            return
        if _in_register(ty):
            self.store_at(SP, off, X0, _access_size(ty))
            return
        self.a.emit(enc.mov_reg(X9, X0))
        self.lea(X10, off)
        self.copy_bytes(X10, X9, size_of(ty))

    def emit_assign(self, node: ast.Assign) -> None:
        target = node.target
        if target is None:
            self.emit_expr_discard(node.value)
            return
        ty = target.ty or types.UNIT
        simple = self.simple_slot(target)
        if node.op is ast.AssignOp.ASSIGN:
            if simple is not None:
                self.emit_coerced(node.value, ty)
                self.store_to_slot(simple)
                return
            self.emit_address(target)
            addr = self.save(types.USIZE)
            self.emit_coerced(node.value, ty)
            self.store_through(addr, ty)
            return
        op = node.op.binary
        assert op is not None
        if simple is not None:
            addr = None
        else:
            self.emit_address(target)
            addr = self.save(types.USIZE)
        # load the current value
        if addr is None:
            assert simple is not None
            self.load_from_slot(simple)
        else:
            self.load_at(X9, SP, addr, 8, False)
            self.load_indirect(X9, ty)
        left = self.save(ty)
        self.emit_coerced(node.value, node.value.ty or ty)
        self.binary_from(op, ty, node.value.ty or ty, left, node.resolved, node.span)
        if addr is None:
            assert simple is not None
            self.store_to_slot(simple)
        else:
            self.store_through(addr, ty)

    def store_through(self, addr_off: int, ty: Type) -> None:
        """Store the accumulator to the address parked at ``addr_off``."""
        if _is_void(ty):
            return
        if _is_float(ty):
            self.load_at(X9, SP, addr_off, 8, False)
            self.store_fp_at(X9, 0, 0, _is_double(ty))
            return
        if _in_register(ty):
            self.load_at(X9, SP, addr_off, 8, False)
            self.store_at(X9, 0, X0, _access_size(ty))
            return
        self.a.emit(enc.mov_reg(X9, X0))
        self.load_at(X10, SP, addr_off, 8, False)
        self.copy_bytes(X10, X9, size_of(ty))

    def simple_slot(self, node: ast.Expr) -> Optional[LocalSlot]:
        """A target that is exactly one local slot -- no address needed."""
        node = _uncast(node)
        if isinstance(node, ast.Ident) and isinstance(node.resolved, LocalRef):
            if len(node.path) == 1:
                return node.resolved.slot
        return None

    def load_from_slot(self, slot: LocalSlot) -> None:
        ty = slot.ty
        off = slot.offset or 0
        if _is_void(ty):
            return
        if _is_float(ty):
            self.load_fp_at(0, SP, off, _is_double(ty))
            return
        if _in_register(ty):
            self.load_at(X0, SP, off, _access_size(ty), _int_signed(ty))
            return
        self.lea(X0, off)

    def load_indirect(self, base: int, ty: Type) -> None:
        """Load the value at ``[base]`` into the accumulator."""
        if _is_void(ty):
            return
        if _is_float(ty):
            self.load_fp_at(0, base, 0, _is_double(ty))
            return
        if _in_register(ty):
            self.load_at(X0, base, 0, _access_size(ty), _int_signed(ty))
            return
        if base != X0:
            self.a.emit(enc.mov_reg(X0, base))

    # -- loops ----------------------------------------------------------------- #

    def find_loop(self, label: Optional[str], span: Span) -> Optional[LoopCtx]:
        if not self.loops:
            self.gen.unsupported("«اخرج»/«كمّل» بره حلقة", span)
            return None
        if label is None:
            return self.loops[-1]
        for ctx in reversed(self.loops):
            if ctx.label == label:
                return ctx
        return self.loops[-1]

    def emit_break(self, node: ast.Break) -> None:
        ctx = self.find_loop(node.label, node.span)
        if ctx is None:
            return
        if node.value is not None and ctx.result_off is not None and ctx.result_ty:
            self.emit_coerced(node.value, ctx.result_ty)
            self.store_element(ctx.result_off, ctx.result_ty)
        elif node.value is not None:
            self.emit_expr_discard(node.value)
        self.run_defers(len(self.defers) - ctx.defer_depth)
        self.a.b(ctx.break_label)

    def emit_continue(self, node: ast.Continue) -> None:
        ctx = self.find_loop(node.label, node.span)
        if ctx is None:
            return
        self.run_defers(len(self.defers) - ctx.defer_depth)
        self.a.b(ctx.continue_label)

    def emit_while(self, node: ast.While) -> None:
        a = self.a
        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        base = self.temp_top
        if isinstance(node.cond, ast.ExprCond):
            self.emit_expr(node.cond.expr)
            self.temp_top = base
            a.cbz(X0, end)
        else:
            assert isinstance(node.cond, ast.BindCond)
            self.emit_bind_cond(node.cond, end)
            self.temp_top = base
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        a.b(top)
        a.bind(end)

    def emit_until(self, node: ast.Until) -> None:
        a = self.a
        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        base = self.temp_top
        self.emit_expr(node.cond)
        self.temp_top = base
        a.cbnz(X0, end)
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        a.b(top)
        a.bind(end)

    def emit_loop_expr(self, node: ast.Loop, result_off: Optional[int]) -> None:
        a = self.a
        top = a.new_label()
        end = a.new_label()
        result_ty = node.ty if node.ty is not None and not _is_void(node.ty) else None
        a.bind(top)
        self.loops.append(
            LoopCtx(
                node.label,
                end,
                top,
                result_off=result_off if result_ty is not None else None,
                result_ty=result_ty,
                defer_depth=len(self.defers),
            )
        )
        self.emit_block(node.body)
        self.loops.pop()
        a.b(top)
        a.bind(end)
        if result_off is not None and result_ty is not None:
            self.load_element(result_off, result_ty)

    # -- لكل ------------------------------------------------------------------- #

    def emit_foreach(self, node: ast.ForEach) -> None:
        plan = node.body.resolved
        if not isinstance(plan, ForEachPlan):
            self.gen.unsupported("«لكل»", node.span)
            return
        if plan.kind == "range":
            self.foreach_range(node, plan)
        elif plan.kind in ("array", "slice", "list"):
            self.foreach_sequence(node, plan)
        elif plan.kind == "map":
            self.foreach_map(node, plan)
        elif plan.kind == "iter":
            self.foreach_iter(node, plan)
        else:
            self.gen.unsupported(f"«لكل» على {plan.kind}", node.span)

    def foreach_map(self, node: ast.ForEach, plan: ForEachPlan) -> None:
        """``لكل (م، ق) في قاموس`` -- a scan of the three parallel arrays (§3.3)."""
        table = plan.map
        cursor = plan.cursor
        limit = plan.limit
        if table is None or cursor is None or limit is None:  # pragma: no cover
            self.gen.unsupported("«لكل» على قاموس", node.span)
            return
        a = self.a
        self.emit_expr(node.iterable)
        owner = node.iterable.ty or types.UNIT
        while isinstance(owner, (types.RefType, types.PointerType)):
            self.load_at(X0, X0, 0, 8, False)
            owner = owner.elem
        base = self.temp(8, 8)
        self.store_at(SP, base, X0, 8)
        self.load_at(X9, SP, base, 8, False)
        self.load_at(X0, X9, table.capacity.offset, 8, False)
        self.store_to_slot(limit)
        self.set_int(X0, 0)
        self.store_to_slot(cursor)

        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        self.load_from_slot(cursor)
        a.emit(enc.mov_reg(X9, X0))
        self.load_from_slot(limit)
        a.emit(enc.cmp_reg(X9, X0))
        a.b_cond("hs", end)
        # حالات[ي] == مشغولة ?
        self.load_at(X9, SP, base, 8, False)
        self.load_at(X10, X9, table.states.offset, 8, False)
        self.load_from_slot(cursor)
        a.emit(enc.ldr_reg(X11, X10, X0, 1))
        self.set_int(X12, table.occupied)
        a.emit(enc.cmp_reg(X11, X12))
        a.b_cond("ne", cont)
        for slot, info, elem in (
            (plan.key, table.keys, table.key),
            (plan.value, table.values, table.value),
        ):
            if slot is None:
                continue
            self.load_at(X9, SP, base, 8, False)
            self.load_at(X10, X9, info.offset, 8, False)
            self.load_from_slot(cursor)
            self.set_int(X11, max(size_of(elem), 1))
            a.emit(enc.madd(X10, X0, X11, X10))
            self.load_indirect(X10, elem)
            self.store_to_slot(slot)
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        self.load_from_slot(cursor)
        a.emit(enc.add_imm(X0, X0, 1))
        self.store_to_slot(cursor)
        a.b(top)
        a.bind(end)

    def foreach_iter(self, node: ast.ForEach, plan: ForEachPlan) -> None:
        """``لكل ع في س`` where ``س`` has ``بعده(&ده): ت؟`` (Part 4 §10)."""
        iterator = plan.iterator
        option = plan.option
        target = plan.next
        if iterator is None or option is None or target is None:  # pragma: no cover
            self.gen.unsupported("«لكل» على لفّاف", node.span)
            return
        a = self.a
        self.emit_coerced(node.iterable, iterator.ty)
        self.store_to_slot(iterator)
        if plan.index is not None:
            self.set_int(X0, 0)
            self.store_to_slot(plan.index)

        ret = target.sig.ret
        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        mark = self.temp_top
        ret_off = self.temp_for(ret) if _returns_indirect(ret) else None
        self.lea(X0, iterator.offset or 0)
        if ret_off is not None:
            self.lea(X8, ret_off)
        a.bl_sym(target.symbol)
        self.receive_result(ret, ret_off)
        self.store_to_slot(option)
        self.temp_top = mark
        self.test_present(option.ty, option.offset or 0)
        a.cbz(X0, end)
        if plan.value is not None:
            self.load_payload(option.ty, option.offset or 0)
            self.store_to_slot(plan.value)
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        if plan.index is not None:
            self.load_from_slot(plan.index)
            a.emit(enc.add_imm(X0, X0, 1))
            self.store_to_slot(plan.index)
        a.b(top)
        a.bind(end)

    def foreach_range(self, node: ast.ForEach, plan: ForEachPlan) -> None:
        rng = node.iterable
        if not isinstance(rng, ast.Range) or rng.low is None or rng.high is None:
            self.gen.unsupported("«لكل» على مدى", node.span)
            return
        elem = plan.elem
        cursor = plan.cursor
        limit = plan.limit
        assert cursor is not None and limit is not None
        self.emit_coerced(rng.low, elem)
        self.store_to_slot(cursor)
        self.emit_coerced(rng.high, elem)
        self.store_to_slot(limit)
        if plan.index is not None:
            self.a.emit_words(enc.mov_imm(X0, 0))
            self.store_to_slot(plan.index)

        a = self.a
        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        self.load_from_slot(cursor)
        a.emit(enc.mov_reg(X9, X0))
        self.load_from_slot(limit)
        a.emit(enc.cmp_reg(X9, X0))
        unsigned = isinstance(elem, types.IntType) and not elem.signed
        if plan.inclusive:
            a.b_cond("hi" if unsigned else "gt", end)
        else:
            a.b_cond("hs" if unsigned else "ge", end)
        if plan.value is not None:
            self.load_from_slot(cursor)
            self.store_to_slot(plan.value)
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        if plan.inclusive:
            # ``أ..=ب`` with ``ب`` at the element type's maximum: the increment
            # below wraps and ``cursor <= limit`` would be true forever, so the
            # last iteration exits from the *bottom* of the loop instead.
            self.load_from_slot(cursor)
            a.emit(enc.mov_reg(X9, X0))
            self.load_from_slot(limit)
            a.emit(enc.cmp_reg(X9, X0))
            a.b_cond("eq", end)
        self.load_from_slot(cursor)
        a.emit(enc.add_imm(X0, X0, 1))
        self.store_to_slot(cursor)
        if plan.index is not None:
            self.load_from_slot(plan.index)
            a.emit(enc.add_imm(X0, X0, 1))
            self.store_to_slot(plan.index)
        a.b(top)
        a.bind(end)

    def foreach_sequence(self, node: ast.ForEach, plan: ForEachPlan) -> None:
        cursor = plan.cursor
        limit = plan.limit
        base = plan.base
        assert cursor is not None and limit is not None and base is not None
        elem = plan.elem.elem if plan.by_ref and isinstance(plan.elem, types.RefType) else plan.elem
        step = max(size_of(elem), 1)
        source_ty = node.iterable.ty or types.UNIT
        target = source_ty
        while isinstance(target, (types.RefType, types.PointerType)):
            target = target.elem
        self.emit_expr(node.iterable)
        if isinstance(target, types.ArrayType):
            self.store_to_slot(base)
            self.set_int(X0, target.length)
            self.store_to_slot(limit)
        elif isinstance(target, (types.SliceType, types.StrType)):
            self.a.emit(enc.mov_reg(X9, X0))
            self.load_at(X10, X9, 0, 8, False)
            self.load_at(X11, X9, 8, 8, False)
            self.store_at(SP, base.offset or 0, X10, 8)
            self.store_at(SP, limit.offset or 0, X11, 8)
        elif isinstance(target, types.StructType):  # قايمة, already rewritten
            self.a.emit(enc.mov_reg(X9, X0))
            self.load_at(X10, X9, 0, 8, False)
            self.load_at(X11, X9, 8, 8, False)
            self.store_at(SP, base.offset or 0, X10, 8)
            self.store_at(SP, limit.offset or 0, X11, 8)
        else:
            self.gen.unsupported(f"«لكل» على {target.key()}", node.span)
            return
        self.a.emit_words(enc.mov_imm(X0, 0))
        self.store_to_slot(cursor)
        if plan.index is not None:
            self.store_to_slot(plan.index)

        a = self.a
        top = a.new_label()
        cont = a.new_label()
        end = a.new_label()
        a.bind(top)
        self.load_from_slot(cursor)
        a.emit(enc.mov_reg(X9, X0))
        self.load_from_slot(limit)
        a.emit(enc.cmp_reg(X9, X0))
        a.b_cond("hs", end)
        # element address = base + cursor * step
        self.load_from_slot(base)
        a.emit(enc.mov_reg(X10, X0))
        self.load_from_slot(cursor)
        self.set_int(X11, step)
        a.emit(enc.madd(X10, X0, X11, X10))
        if plan.value is not None:
            if plan.by_ref:
                a.emit(enc.mov_reg(X0, X10))
                self.store_to_slot(plan.value)
            else:
                self.load_indirect(X10, elem)
                self.store_to_slot(plan.value)
        if plan.index is not None:
            self.load_from_slot(cursor)
            self.store_to_slot(plan.index)
        self.loops.append(LoopCtx(node.label, end, cont, defer_depth=len(self.defers)))
        self.emit_block(node.body)
        self.loops.pop()
        a.bind(cont)
        self.load_from_slot(cursor)
        a.emit(enc.add_imm(X0, X0, 1))
        self.store_to_slot(cursor)
        a.b(top)
        a.bind(end)

    # ---------------------------------------------------------------------- #
    # Expressions                                                            #
    # ---------------------------------------------------------------------- #

    def emit_expr_discard(self, node: ast.Expr) -> None:
        mark = self.temp_top
        self.emit_expr(node)
        self.temp_top = mark

    def emit_coerced(self, node: ast.Expr, want: Type) -> None:
        """Evaluate ``node`` and apply the Part 4 §3 conversion to ``want``."""
        self.emit_expr(node, want)
        found = node.ty or want
        self.coerce_value(found, want, node.span)

    def coerce_value(self, found: Type, want: Type, span: Span | None) -> None:
        if found == want or _is_void(want):
            return
        if isinstance(found, types.NeverType):
            return
        if types.is_integer(found) and types.is_integer(want):
            return  # canonical extension already did it
        if isinstance(want, types.SliceType):
            target = found
            while isinstance(target, (types.RefType, types.PointerType)):
                target = target.elem
            if isinstance(target, types.ArrayType):
                off = self.temp(16, 8)
                self.store_at(SP, off, X0, 8)
                self.set_int(X9, target.length)
                self.store_at(SP, off + 8, X9, 8)
                self.lea(X0, off)
                return
            if isinstance(target, (types.SliceType, types.StrType)):
                return
        if isinstance(want, types.OptionalType):
            if isinstance(found, types.OptionalType):
                return
            self.coerce_value(found, want.inner, span)
            self.lift_optional(want)
            return
        if isinstance(want, types.ResultType):
            if isinstance(found, types.ResultType):
                return
            is_ok = self.result_side(found, want)
            inner = want.ok if is_ok else want.err
            self.coerce_value(found, inner, span)
            self.lift_result(want, is_ok)
            return
        if _is_float(found) and _is_float(want) and found != want:
            self.a.emit(
                enc.fcvt_s2d(0, 0) if _is_double(want) else enc.fcvt_d2s(0, 0)
            )
            return
        # every remaining Part 4 §3 conversion is representation-preserving
        return

    def lift_optional(self, want: types.OptionalType) -> None:
        """``ت -> ت؟``: the niche keeps the value, otherwise ``{tag, payload}``."""
        if types.optional_is_niche(want):
            return
        inner = want.inner
        off = self.temp_for(want)
        payload = types.optional_payload_offset(inner)
        if _is_float(inner):
            self.store_fp_at(SP, off + payload, 0, _is_double(inner))
        elif _in_register(inner):
            self.store_at(SP, off + payload, X0, _access_size(inner))
        else:
            self.a.emit(enc.mov_reg(X9, X0))
            self.lea(X10, off + payload)
            self.copy_bytes(X10, X9, size_of(inner))
        self.set_int(X9, 1)
        self.store_at(SP, off, X9, 1)
        self.lea(X0, off)

    # -- optionals and results ------------------------------------------------ #

    def result_side(self, found: Type, want: types.ResultType) -> bool:
        """Does ``found`` land in the ``تمام`` half of ``want`` or the ``مشكلة`` one?"""
        if found == want.ok:
            return True
        if found == want.err:
            return False
        if isinstance(found, types.NeverType):
            return True
        for is_ok, side in ((True, want.ok), (False, want.err)):
            if _is_void(found) and _is_void(side):
                return is_ok
            if types.is_integer(found) and types.is_integer(side):
                return is_ok
            if isinstance(side, types.OptionalType) and found == side.inner:
                return is_ok
            if isinstance(side, types.SliceType) and isinstance(
                found, (types.SliceType, types.ArrayType, types.RefType)
            ):
                return is_ok
            if isinstance(side, (types.PointerType, types.RefType)) and isinstance(
                found, (types.PointerType, types.RefType)
            ):
                return is_ok
        return True

    def lift_result(self, want: types.ResultType, is_ok: bool) -> None:
        """``ت -> ت والا غ`` / ``غ -> ت والا غ``: tag plus the payload (Part 4 §3)."""
        inner = want.ok if is_ok else want.err
        saved = None if _is_void(inner) else self.save(inner)
        off = self.temp_for(want)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(want), 1))
        if saved is not None:
            self.restore(saved, inner)
            self.store_element(off + types.result_payload_offset(want.ok, want.err), inner)
        self.set_int(X9, 0 if is_ok else 1)
        self.store_at(SP, off, X9, 1)
        self.lea(X0, off)

    def materialize(self, ty: Type) -> int:
        """Park the accumulator in a frame temporary sized for ``ty``.

        The result is a *location* -- the value itself lives there, exactly as
        it would in a :class:`ain.program.LocalSlot` -- which is what every
        optional / result / pattern helper below expects.
        """
        off = self.temp_for(ty)
        self.store_element(off, ty)
        return off

    def load_element(self, offset: int, ty: Type) -> None:
        """The mirror of :meth:`store_element`: read a frame slot into ``x0``/``d0``."""
        if _is_void(ty):
            return
        if _is_float(ty):
            self.load_fp_at(0, SP, offset, _is_double(ty))
            return
        if _in_register(ty):
            self.load_at(X0, SP, offset, _access_size(ty), _int_signed(ty))
            return
        self.lea(X0, offset)

    def unwrap_kind(self, ty: Type) -> str:
        if isinstance(ty, types.OptionalType):
            return "optional"
        if isinstance(ty, types.ResultType):
            return "result"
        return ""

    def payload_offset(self, ty: Type) -> int:
        """Where the payload of an optional or a result sits inside its storage."""
        if isinstance(ty, types.OptionalType):
            return types.optional_payload_offset(ty.inner)
        if isinstance(ty, types.ResultType):
            return types.result_payload_offset(ty.ok, ty.err)
        return 0  # pragma: no cover - defensive

    def test_present(self, ty: Type, off: int) -> None:
        """``x0 = 1`` when the value at frame offset ``off`` is ``فيه``/``تمام``."""
        a = self.a
        if isinstance(ty, types.OptionalType):
            if types.optional_is_niche(ty):
                # One word either way: the value itself for ``*ت؟``, and for
                # ``نص؟`` / ``[]ت؟`` the first word, which is the never-null
                # pointer of Part 4 §12 (ruling 28).
                self.load_at(X9, SP, off, 8, False)
                a.emit(enc.cmp_imm(X9, 0))
                a.emit(enc.cset(X0, "ne"))
                return
            self.load_at(X9, SP, off, 1, False)
            a.emit(enc.cmp_imm(X9, 0))
            a.emit(enc.cset(X0, "ne"))
            return
        if isinstance(ty, types.ResultType):
            self.load_at(X9, SP, off, 1, False)
            a.emit(enc.cmp_imm(X9, 0))
            a.emit(enc.cset(X0, "eq"))  # tag 0 = تمام
            return
        self.set_int(X0, 1)  # pragma: no cover - defensive

    def load_payload(self, ty: Type, off: int, *, error: bool = False) -> None:
        """Load the payload of the optional/result at ``off`` into the accumulator."""
        if isinstance(ty, types.OptionalType):
            if types.optional_is_niche(ty):
                self.load_element(off, ty.inner)
                return
            self.load_element(off + types.optional_payload_offset(ty.inner), ty.inner)
            return
        if isinstance(ty, types.ResultType):
            inner = ty.err if error else ty.ok
            self.load_element(off + types.result_payload_offset(ty.ok, ty.err), inner)
            return

    def emit_expr(self, node: ast.Expr, want: Optional[Type] = None) -> None:
        ty = node.ty or types.UNIT
        if isinstance(node, ast.Paren):
            self.emit_expr(node.inner, want)
            return
        if isinstance(node, ast.IntLit):
            self.set_int(X0, node.value)
            return
        if isinstance(node, ast.ByteLit):
            self.set_int(X0, node.value)
            return
        if isinstance(node, ast.CharLit):
            self.set_int(X0, ord(node.value) if node.value else 0)
            return
        if isinstance(node, ast.BoolLit):
            self.set_int(X0, 1 if node.value else 0)
            return
        if isinstance(node, ast.FloatLit):
            self.load_float_const(node.value, _is_double(ty) or not _is_float(ty))
            return
        if isinstance(node, ast.StringLit):
            self.make_str(node.resolved if isinstance(node.resolved, int) else 0)
            return
        if isinstance(node, ast.ByteStringLit):
            self.make_str(node.resolved if isinstance(node.resolved, int) else 0)
            return
        if isinstance(node, ast.CStringLit):
            entry = self.program.strings[node.resolved]
            self.a.adrp_sym(X0, entry.symbol)
            self.a.add_lo12_sym(X0, X0, entry.symbol)
            return
        if isinstance(node, ast.NoneLit):
            self.emit_none(ty)
            return
        if isinstance(node, (ast.Ident, ast.SelfExpr, ast.Closure)):
            # A عين-٠ closure captures nothing (Part 6 §2.5), so the checker
            # left an ordinary ``FnRef`` in it: it *is* a function pointer.
            self.emit_name(node)
            return
        if isinstance(node, ast.Field):
            self.emit_field(node)
            return
        if isinstance(node, ast.Index):
            self.emit_index(node)
            return
        if isinstance(node, ast.SliceExpr):
            self.emit_slice(node)
            return
        if isinstance(node, ast.Unary):
            self.emit_unary(node)
            return
        if isinstance(node, ast.Binary):
            self.emit_binary(node)
            return
        if isinstance(node, ast.Cast):
            self.emit_cast(node)
            return
        if isinstance(node, ast.Call):
            self.emit_call(node)
            return
        if isinstance(node, ast.Intrinsic):
            self.emit_intrinsic(node)
            return
        if isinstance(node, ast.ArrayLit):
            self.emit_array_lit(node)
            return
        if isinstance(node, ast.ArrayRepeat):
            self.emit_array_repeat(node)
            return
        if isinstance(node, ast.StructLit):
            self.emit_struct_lit(node)
            return
        if isinstance(node, ast.Block):
            off = None if _is_void(ty) else self.temp_for(ty)
            self.emit_block_expr(node, off, ty)
            if off is not None:
                self.load_element(off, ty)
            return
        if isinstance(node, ast.If):
            self.emit_if(node)
            return
        if isinstance(node, ast.Match):
            self.emit_match(node)
            return
        if isinstance(node, ast.Propagate):
            self.emit_propagate(node)
            return
        if isinstance(node, ast.OrElse):
            self.emit_or_else(node)
            return
        if isinstance(node, ast.Loop):
            off = None if _is_void(ty) else self.temp_for(ty)
            self.emit_loop_expr(node, off)
            return
        if isinstance(node, ast.UnsafeBlock):
            off = None if _is_void(ty) else self.temp_for(ty)
            self.emit_block_expr(node.body, off, ty)
            if off is not None:
                self.load_element(off, ty)
            return
        if isinstance(node, ast.GenericInstance):
            self.emit_expr(node.base, want)
            return
        if isinstance(node, ast.Some):
            self.emit_coerced(node.value, ty)
            return
        self.gen.unsupported(type(node).__name__, node.span)

    def load_float_const(self, value: float, is_double: bool, dest: int = 0) -> None:
        word = enc.fmov_imm(dest, value, is_double)
        if word is not None:
            self.a.emit(word)
            return
        # ``Assembler.ldr_lo12_sym`` only encodes an *integer* load, so the
        # address is formed first and the constant read through it.
        symbol = self.gen.float_symbol(value, is_double)
        self.a.adrp_sym(X9, symbol)
        self.a.add_lo12_sym(X9, X9, symbol)
        self.a.emit(enc.ldr_fp(dest, X9, 0, is_double))

    def make_str(self, string_id: int) -> None:
        """Build a ``{مؤشر، طول}`` pair for a literal in a frame temporary."""
        entry = self.program.strings[string_id]
        off = self.temp(16, 8)
        self.a.adrp_sym(X9, entry.symbol)
        self.a.add_lo12_sym(X9, X9, entry.symbol)
        self.store_at(SP, off, X9, 8)
        self.set_int(X10, len(entry.data))
        self.store_at(SP, off + 8, X10, 8)
        self.lea(X0, off)

    def emit_none(self, ty: Type) -> None:
        if _in_register(ty):
            self.set_int(X0, 0)
            return
        off = self.temp_for(ty)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(ty), 1))
        self.lea(X0, off)

    # -- names ---------------------------------------------------------------- #

    def emit_name(self, node: ast.Expr) -> None:
        ref = node.resolved
        if isinstance(ref, ConstRef):
            self.emit_const_value(ref.value)
            return
        if isinstance(ref, FnRef):
            target = ref.target
            symbol = getattr(target, "symbol", "")
            if isinstance(target, ExternFn):
                imp = pe.IMPORT_SYMBOL_PREFIX + target.link_name
                self.a.adrp_sym(X0, imp)
                self.a.ldr_lo12_sym(X0, X0, imp, 8)
            else:
                self.a.adrp_sym(X0, symbol)
                self.a.add_lo12_sym(X0, X0, symbol)
            return
        if isinstance(ref, VariantRef):
            self.emit_variant_value(ref, node.ty or types.UNIT)
            return
        ty = node.ty or types.UNIT
        base, chain, builtin = self.split_path(ref)
        if base is None:
            self.gen.unsupported("اسم", node.span)
            return
        if builtin is None and not chain and isinstance(base, LocalRef):
            self.load_from_slot(base.slot)
            return
        self.emit_path_address(base, chain)
        if builtin is not None:
            self.emit_builtin_field(builtin, self.path_type(base, chain))
            return
        self.load_indirect(X0, ty)

    def split_path(self, ref: Any) -> Tuple[Any, List[FieldRef], Optional[BuiltinField]]:
        if isinstance(ref, PathRef):
            return ref.base, list(ref.fields), ref.builtin
        if isinstance(ref, (LocalRef, GlobalRef, ConstRef)):
            return ref, [], None
        return None, [], None

    def path_type(self, base: Any, chain: Sequence[FieldRef]) -> Type:
        if chain:
            return chain[-1].info.type
        if isinstance(base, LocalRef):
            return base.slot.ty
        if isinstance(base, GlobalRef):
            return base.var.ty
        if isinstance(base, ConstRef):
            return base.value.ty
        return types.UNIT

    def emit_path_address(self, base: Any, chain: Sequence[FieldRef]) -> None:
        """The address of ``base`` plus every field step of ``chain``."""
        if isinstance(base, LocalRef):
            # Always the address of the *slot*: the loop below performs every
            # automatic dereference the chain needs, so loading the pointer
            # here as well would dereference it twice.
            self.lea(X0, base.slot.offset or 0)
        elif isinstance(base, GlobalRef):
            if base.var.dll:
                # A ``بره`` global has no storage of our own: the IAT slot the
                # linker builds from ``Program.imports()`` *holds* its address,
                # so one load through ``__imp_NAME`` is the address of the datum.
                imp = pe.IMPORT_SYMBOL_PREFIX + (base.var.link_name or base.var.name)
                self.a.adrp_sym(X0, imp)
                self.a.ldr_lo12_sym(X0, X0, imp, 8)
            else:
                self.a.adrp_sym(X0, base.var.symbol)
                self.a.add_lo12_sym(X0, X0, base.var.symbol)
        elif isinstance(base, ConstRef):
            value = base.value
            if _in_register(value.ty) or _is_float(value.ty):
                self.emit_const_value(value)
                off = self.temp_for(value.ty)
                if _is_float(value.ty):
                    self.store_fp_at(SP, off, 0, _is_double(value.ty))
                else:
                    self.store_at(SP, off, X0, _access_size(value.ty))
                self.lea(X0, off)
            else:
                symbol = self.gen.const_blob(value, value.ty)
                self.a.adrp_sym(X0, symbol)
                self.a.add_lo12_sym(X0, X0, symbol)
        else:  # pragma: no cover - defensive
            raise CodegenError(f"cannot take the address of {type(base).__name__}")
        owner = self.path_type(base, [])
        for step in chain:
            while isinstance(owner, (types.RefType, types.PointerType)):
                self.load_at(X0, X0, 0, 8, False)
                owner = owner.elem
            if step.info.offset:
                self.lea(X0, step.info.offset, X0)
            owner = step.info.type

    def emit_builtin_field(self, builtin: BuiltinField, owner: Type) -> None:
        """``.طول`` / ``.مؤشر`` with the owner's **address** already in ``x0``."""
        target = owner
        while isinstance(target, (types.RefType, types.PointerType)):
            self.load_at(X0, X0, 0, 8, False)
            target = target.elem
        if isinstance(target, types.ArrayType):
            # ``.طول`` is the only builtin an array has (``Body.builtin_field``)
            self.set_int(X0, target.length)
            return
        if builtin.ty == types.USIZE:
            self.load_at(X0, X0, 8, 8, False)
        else:
            self.load_at(X0, X0, 0, 8, False)

    def emit_const_value(self, value: ConstValue) -> None:
        ty = value.ty
        if isinstance(value, ConstInt):
            self.set_int(X0, value.value)
            return
        if isinstance(value, ConstBool):
            self.set_int(X0, 1 if value.value else 0)
            return
        if isinstance(value, ConstChar):
            self.set_int(X0, value.value)
            return
        if isinstance(value, ConstFloat):
            self.load_float_const(value.value, _is_double(ty))
            return
        if isinstance(value, ConstStr):
            self.make_str(value.string_id)
            return
        if isinstance(value, ConstBytes):
            entry = self.program.strings[value.string_id]
            self.a.adrp_sym(X0, entry.symbol)
            self.a.add_lo12_sym(X0, X0, entry.symbol)
            return
        if isinstance(value, ConstFnPtr):
            self.a.adrp_sym(X0, value.symbol)
            self.a.add_lo12_sym(X0, X0, value.symbol)
            return
        if isinstance(value, ConstUndef):
            if _indirect(ty):
                self.lea(X0, self.temp_for(ty))
            return
        if isinstance(value, (ConstZero, ConstNone)) and _in_register(ty):
            self.set_int(X0, 0)
            return
        if _is_void(ty):
            return
        symbol = self.gen.const_blob(value, ty)
        if _indirect(ty):
            self.a.adrp_sym(X0, symbol)
            self.a.add_lo12_sym(X0, X0, symbol)
        else:
            self.a.adrp_sym(X9, symbol)
            self.a.ldr_lo12_sym(X0, X9, symbol, _access_size(ty))

    def emit_variant_value(self, ref: VariantRef, ty: Type) -> None:
        union = ref.union
        off = self.temp_for(union)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(union), 1))
        self.set_int(X10, ref.info.tag)
        self.lea(X9, off)
        self.store_at(X9, 0, X10, _access_size(union.tag_type or types.U8))
        self.lea(X0, off)

    # -- places ---------------------------------------------------------------- #

    def emit_address(self, node: ast.Expr) -> None:
        """Leave the address of an lvalue in ``x0``."""
        node = _uncast(node)
        if isinstance(node, (ast.Ident, ast.SelfExpr)):
            ref = node.resolved
            base, chain, builtin = self.split_path(ref)
            if base is None or builtin is not None:
                self.gen.unsupported("عنوان", node.span)
                return
            self.emit_path_address(base, chain)
            return
        if isinstance(node, ast.Field):
            self.emit_field_address(node)
            return
        if isinstance(node, ast.Index):
            self.emit_index_address(node)
            return
        if isinstance(node, ast.Unary) and node.op is ast.UnaryOp.DEREF:
            self.emit_expr(node.operand)
            operand = node.operand.ty
            if isinstance(operand, types.OptionalType):
                self.trap_if_z(X0, node.resolved if isinstance(node.resolved, TrapSite) else None)
            return
        if isinstance(node, ast.Block) or isinstance(node, ast.If):
            # a value expression used where an address is wanted: materialize
            ty = node.ty or types.UNIT
            self.emit_expr(node)
            if _indirect(ty):
                return
            off = self.temp_for(ty)
            if _is_float(ty):
                self.store_fp_at(SP, off, 0, _is_double(ty))
            else:
                self.store_at(SP, off, X0, _access_size(ty))
            self.lea(X0, off)
            return
        ty = node.ty or types.UNIT
        self.emit_expr(node)
        if _indirect(ty):
            return
        off = self.temp_for(ty)
        if _is_float(ty):
            self.store_fp_at(SP, off, 0, _is_double(ty))
        else:
            self.store_at(SP, off, X0, _access_size(ty))
        self.lea(X0, off)

    def emit_field(self, node: ast.Field) -> None:
        ref = node.resolved
        if isinstance(ref, BuiltinField):
            self.emit_address(node.base)
            self.emit_builtin_field(ref, node.base.ty or types.UNIT)
            return
        self.emit_field_address(node)
        self.load_indirect(X0, node.ty or types.UNIT)

    def emit_field_address(self, node: ast.Field) -> None:
        ref = node.resolved
        if not isinstance(ref, FieldRef):
            self.gen.unsupported("حقل", node.span)
            return
        self.emit_address(node.base)
        owner = node.base.ty or types.UNIT
        while isinstance(owner, (types.RefType, types.PointerType)):
            self.load_at(X0, X0, 0, 8, False)
            owner = owner.elem
        if ref.info.offset:
            self.lea(X0, ref.info.offset, X0)

    def emit_index(self, node: ast.Index) -> None:
        self.emit_index_address(node)
        self.load_indirect(X0, node.ty or types.UNIT)

    def deref_refs(self, ty: Type) -> Type:
        """With the *address of a place* of type ``ty`` in ``x0``, load through
        every reference layer so ``x0`` holds the address of the referent.

        ``emit_address`` of a ``&ت`` place yields the address of the frame slot
        that holds the pointer, never the pointer itself; every caller that
        wants to reach *through* the reference emits the loads itself, exactly
        as :meth:`emit_field_address` does.
        """
        while isinstance(ty, (types.RefType, types.PointerType)):
            self.load_at(X0, X0, 0, 8, False)
            ty = ty.elem
        return ty

    def emit_index_address(self, node: ast.Index) -> None:
        base_ty = node.base.ty or types.UNIT
        owner = base_ty
        while isinstance(owner, types.RefType):
            owner = owner.elem
        trap = node.resolved if isinstance(node.resolved, TrapSite) else None
        if isinstance(owner, types.ArrayType):
            self.emit_address(node.base)
            self.deref_refs(base_ty)
            addr = self.save(types.USIZE)
            self.emit_expr(node.index)
            if trap is not None:
                self.set_int(X9, owner.length)
                self.a.emit(enc.cmp_reg(X0, X9))
                self.trap_if("hs", trap)
            self.scaled_address(addr, max(size_of(owner.elem), 1))
            return
        if isinstance(owner, (types.SliceType, types.StrType)):
            elem = owner.elem if isinstance(owner, types.SliceType) else types.U8
            self.emit_expr(node.base)
            pair = self.save(types.USIZE)
            self.emit_expr(node.index)
            index = self.save(types.USIZE)
            self.load_at(X9, SP, pair, 8, False)
            self.load_at(X10, X9, 8, 8, False)  # length
            self.load_at(X0, SP, index, 8, False)
            self.a.emit(enc.cmp_reg(X0, X10))
            self.trap_if("hs", trap)
            self.load_at(X9, SP, pair, 8, False)
            self.load_at(X9, X9, 0, 8, False)  # pointer
            base_off = self.temp(8, 8)
            self.store_at(SP, base_off, X9, 8)
            self.load_at(X0, SP, index, 8, False)
            self.scaled_address(base_off, max(size_of(elem), 1))
            return
        if isinstance(owner, types.PointerType):
            self.emit_expr(node.base)
            addr = self.save(types.USIZE)
            self.emit_expr(node.index)
            self.scaled_address(addr, max(size_of(owner.elem), 1))
            return
        if isinstance(node.resolved, ListIndex):
            plan = node.resolved
            self.emit_address(node.base)
            self.deref_refs(base_ty)
            obj = self.save(types.USIZE)
            self.emit_expr(node.index)
            index = self.save(types.USIZE)
            self.load_at(X9, SP, obj, 8, False)
            self.load_at(X10, X9, plan.length.offset, 8, False)
            self.load_at(X0, SP, index, 8, False)
            self.a.emit(enc.cmp_reg(X0, X10))
            self.trap_if("hs", plan.trap)
            self.load_at(X9, SP, obj, 8, False)
            self.load_at(X9, X9, plan.pointer.offset, 8, False)
            base_off = self.temp(8, 8)
            self.store_at(SP, base_off, X9, 8)
            self.load_at(X0, SP, index, 8, False)
            self.scaled_address(base_off, max(size_of(plan.elem), 1))
            return
        self.gen.unsupported(f"الفهرسة على {owner.key()}", node.span)

    def scaled_address(self, base_off: int, step: int) -> None:
        """``x0 = [base_off] + x0 * step``."""
        self.load_at(X9, SP, base_off, 8, False)
        if step == 1:
            self.a.emit(enc.add_reg(X0, X9, X0))
            return
        self.set_int(X10, step)
        self.a.emit(enc.madd(X0, X0, X10, X9))

    def emit_slice(self, node: ast.SliceExpr) -> None:
        base_ty = node.base.ty or types.UNIT
        owner = base_ty
        while isinstance(owner, types.RefType):
            owner = owner.elem
        trap = node.resolved if isinstance(node.resolved, TrapSite) else None
        if isinstance(owner, types.ArrayType):
            elem = owner.elem
            self.emit_address(node.base)
            self.deref_refs(base_ty)
            ptr = self.save(types.USIZE)
            self.set_int(X0, owner.length)
            length = self.save(types.USIZE)
        elif isinstance(owner, (types.SliceType, types.StrType)):
            elem = owner.elem if isinstance(owner, types.SliceType) else types.U8
            self.emit_expr(node.base)
            self.a.emit(enc.mov_reg(X9, X0))
            self.load_at(X10, X9, 0, 8, False)
            self.load_at(X11, X9, 8, 8, False)
            ptr = self.temp(8, 8)
            length = self.temp(8, 8)
            self.store_at(SP, ptr, X10, 8)
            self.store_at(SP, length, X11, 8)
        else:
            self.gen.unsupported(f"الشريحة على {owner.key()}", node.span)
            return
        step = max(size_of(elem), 1)
        if node.low is not None:
            self.emit_expr(node.low)
        else:
            self.set_int(X0, 0)
        low = self.save(types.USIZE)
        if node.high is not None:
            self.emit_expr(node.high)
        else:
            self.load_at(X0, SP, length, 8, False)
        high = self.save(types.USIZE)
        # low <= high <= length
        self.load_at(X9, SP, low, 8, False)
        self.load_at(X10, SP, high, 8, False)
        self.a.emit(enc.cmp_reg(X9, X10))
        self.trap_if("hi", trap)
        self.load_at(X11, SP, length, 8, False)
        self.a.emit(enc.cmp_reg(X10, X11))
        self.trap_if("hi", trap)
        off = self.temp(16, 8)
        self.load_at(X9, SP, ptr, 8, False)
        self.load_at(X10, SP, low, 8, False)
        self.set_int(X11, step)
        self.a.emit(enc.madd(X9, X10, X11, X9))
        self.store_at(SP, off, X9, 8)
        self.load_at(X9, SP, high, 8, False)
        self.load_at(X10, SP, low, 8, False)
        self.a.emit(enc.sub_reg(X9, X9, X10))
        self.store_at(SP, off + 8, X9, 8)
        self.lea(X0, off)

    # -- aggregates ------------------------------------------------------------ #

    def emit_array_lit(self, node: ast.ArrayLit) -> None:
        ty = node.ty
        if not isinstance(ty, types.ArrayType):
            self.gen.unsupported("مصفوفة حرفية", node.span)
            return
        off = self.temp_for(ty)
        step = max(size_of(ty.elem), 1)
        for index, item in enumerate(node.items):
            self.emit_coerced(item, ty.elem)
            self.store_element(off + index * step, ty.elem)
        self.lea(X0, off)

    def store_element(self, offset: int, ty: Type) -> None:
        if _is_void(ty):
            return
        if _is_float(ty):
            self.store_fp_at(SP, offset, 0, _is_double(ty))
        elif _in_register(ty):
            self.store_at(SP, offset, X0, _access_size(ty))
        else:
            self.a.emit(enc.mov_reg(X9, X0))
            self.lea(X10, offset)
            self.copy_bytes(X10, X9, size_of(ty))

    def emit_array_repeat(self, node: ast.ArrayRepeat) -> None:
        ty = node.ty
        if not isinstance(ty, types.ArrayType):
            self.gen.unsupported("[قيمة؛ عدد]", node.span)
            return
        off = self.temp_for(ty)
        step = max(size_of(ty.elem), 1)
        self.emit_coerced(node.value, ty.elem)
        if ty.length <= 8:
            saved = self.save(ty.elem)
            for index in range(ty.length):
                self.restore(saved, ty.elem)
                self.store_element(off + index * step, ty.elem)
        else:
            saved = self.save(ty.elem)
            cursor = self.temp(8, 8)
            self.set_int(X0, 0)
            self.store_at(SP, cursor, X0, 8)
            a = self.a
            top = a.new_label()
            end = a.new_label()
            a.bind(top)
            self.load_at(X9, SP, cursor, 8, False)
            self.set_int(X10, ty.length)
            a.emit(enc.cmp_reg(X9, X10))
            a.b_cond("hs", end)
            self.restore(saved, ty.elem)
            self.load_at(X9, SP, cursor, 8, False)
            self.set_int(X10, step)
            self.lea(X11, off)
            a.emit(enc.madd(X11, X9, X10, X11))
            self.store_through_reg(X11, ty.elem)
            self.load_at(X9, SP, cursor, 8, False)
            a.emit(enc.add_imm(X9, X9, 1))
            self.store_at(SP, cursor, X9, 8)
            a.b(top)
            a.bind(end)
        self.lea(X0, off)

    def store_through_reg(self, addr: int, ty: Type) -> None:
        if _is_void(ty):
            return
        if _is_float(ty):
            self.store_fp_at(addr, 0, 0, _is_double(ty))
        elif _in_register(ty):
            self.store_at(addr, 0, X0, _access_size(ty))
        else:
            self.a.emit(enc.mov_reg(X9, X0))
            self.copy_bytes(addr, X9, size_of(ty))

    def emit_struct_lit(self, node: ast.StructLit) -> None:
        plan = node.resolved
        if not isinstance(plan, StructLitPlan):
            self.gen.unsupported("قيمة هيكل", node.span)
            return
        off = self.temp_for(plan.ty)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(plan.ty), 1))
        for info, value in plan.values:
            if isinstance(value, ConstValue):
                self.emit_const_value(value)
                self.coerce_value(value.ty, info.type, node.span)
            else:
                self.emit_coerced(value, info.type)
            self.store_element(off + info.offset, info.type)
        self.lea(X0, off)

    # -- لو ------------------------------------------------------------------- #

    def emit_if(self, node: ast.If) -> None:
        ty = node.ty or types.UNIT
        result = None if _is_void(ty) else self.temp_for(ty)
        a = self.a
        end = a.new_label()
        for branch in node.branches:
            nxt = a.new_label()
            mark = self.temp_top
            if isinstance(branch.cond, ast.ExprCond):
                self.emit_expr(branch.cond.expr)
                self.temp_top = mark
                a.cbz(X0, nxt)
            else:
                assert isinstance(branch.cond, ast.BindCond)
                self.emit_bind_cond(branch.cond, nxt)
                self.temp_top = mark
            self.emit_block_expr(branch.body, result, ty)
            self.temp_top = mark
            a.b(end)
            a.bind(nxt)
        mark = self.temp_top
        if node.else_body is not None:
            self.emit_block_expr(node.else_body, result, ty)
        elif result is not None:
            # An ``والا``-less chain contributes ``فاضي`` (Part 4 §5); when the
            # join type is a result or an optional that still needs a tag.
            self.coerce_value(types.UNIT, ty, node.span)
            self.store_element(result, ty)
        self.temp_top = mark
        a.bind(end)
        if result is not None:
            self.load_element(result, ty)

    def emit_bind_cond(self, cond: ast.BindCond, fail: Label) -> None:
        """``فيه [س =] تعبير`` -- test the tag, bind the payload, else branch away.

        The payload slot lives in the frame, so nothing here depends on the
        temporary cursor; the caller may reset it right after.
        """
        found = cond.value.ty or types.UNIT
        self.emit_expr(cond.value)
        off = self.materialize(found)
        self.test_present(found, off)
        self.a.cbz(X0, fail)
        slot = cond.binds[0].resolved if cond.binds else None
        if isinstance(slot, LocalSlot):
            self.load_payload(found, off)
            self.store_to_slot(slot)

    # -- ؟ / والا -------------------------------------------------------------- #

    def emit_propagate(self, node: ast.Propagate) -> None:
        """Postfix ``؟`` (Part 4 §4): unwrap, or replay every ``بعدين`` and return.

        The ``مشكلة`` exit is the one place a ``بعدين لو مشكلة`` body runs
        (ARCHITECTURE §6), and it runs *after* the plain ones in LIFO order,
        interleaved exactly as they were registered.
        """
        found = node.value.ty or types.UNIT
        kind = self.unwrap_kind(found)
        if not kind:
            self.gen.unsupported("«؟»", node.span)
            return
        a = self.a
        self.emit_expr(node.value)
        off = self.materialize(found)
        self.test_present(found, off)
        ok = a.new_label()
        a.cbnz(X0, ok)
        self.run_defers(len(self.defers), errdefer=True)
        ret = self.fn.ret
        if isinstance(found, types.ResultType) and isinstance(ret, types.ResultType):
            self.load_payload(found, off, error=True)
            self.coerce_value(found.err, ret.err, node.span)
            self.lift_result(ret, False)
        else:
            self.emit_none(ret)
        self.place_return(ret)
        a.b(self.ret_label)
        a.bind(ok)
        self.load_payload(found, off)

    def emit_or_else(self, node: ast.OrElse) -> None:
        """``س والا ق`` (Part 4 §4), including ``والا |غ| { … }``."""
        plan = node.resolved
        if not isinstance(plan, OrElsePlan):
            self.gen.unsupported("«والا»", node.span)
            return
        ty = plan.value
        found = node.lhs.ty or types.UNIT
        result = None if _is_void(ty) else self.temp_for(ty)
        a = self.a
        other = a.new_label()
        end = a.new_label()
        self.emit_expr(node.lhs)
        off = self.materialize(found)
        self.test_present(found, off)
        a.cbz(X0, other)
        self.load_payload(found, off)
        if result is not None:
            self.store_element(result, ty)
        a.b(end)
        a.bind(other)
        if plan.catch is not None:
            self.load_payload(found, off, error=True)
            self.store_to_slot(plan.catch)
        rhs = node.rhs
        body = rhs.body if isinstance(rhs, ast.CatchBinding) else rhs
        if isinstance(body, ast.Block):
            self.emit_block_expr(body, result, ty)
        else:
            self.emit_coerced(body, ty)
            if result is not None:
                self.store_element(result, ty)
        a.bind(end)
        if result is not None:
            self.load_element(result, ty)

    # -- شوف ------------------------------------------------------------------- #

    def emit_match(self, node: ast.Match) -> None:
        """``شوف`` (Part 4 §6, §11): a compare chain, bindings, then the body."""
        plan = node.resolved
        if not isinstance(plan, MatchPlan):
            self.gen.unsupported("«شوف»", node.span)
            return
        ty = node.ty or types.UNIT
        result = None if _is_void(ty) else self.temp_for(ty)
        scrutinee = plan.scrutinee
        self.emit_coerced(node.scrutinee, scrutinee)
        self.store_to_slot(plan.slot)
        off = plan.slot.offset or 0
        a = self.a
        end = a.new_label()
        outer = self.temp_top
        for arm in node.arms:
            if not arm.patterns:  # pragma: no cover - the parser always makes one
                continue
            nxt = a.new_label()
            body = a.new_label()
            self.temp_top = outer
            for pat in arm.patterns[:-1]:
                alt = a.new_label()
                self.pattern_test(pat, scrutinee, off, alt)
                a.b(body)
                a.bind(alt)
                self.temp_top = outer
            self.pattern_test(arm.patterns[-1], scrutinee, off, nxt)
            a.bind(body)
            self.temp_top = outer
            if len(arm.patterns) == 1:
                self.bind_pattern(arm.patterns[-1], scrutinee, off)
                self.temp_top = outer
            if arm.guard is not None:
                self.emit_expr(arm.guard)
                self.temp_top = outer
                a.cbz(X0, nxt)
            if isinstance(arm.body, ast.Block):
                self.emit_block_expr(arm.body, result, ty)
            elif result is None or _is_void(ty):
                self.emit_expr_discard(arm.body)
            else:
                self.emit_coerced(arm.body, ty)
                self.store_element(result, ty)
            self.temp_top = outer
            a.b(end)
            a.bind(nxt)
        if plan.trap is not None:
            self.trap_now(plan.trap)
        a.bind(end)
        if result is not None:
            self.load_element(result, ty)

    def variant_payload(self, ty: Type, pat: ast.VariantPat) -> List[Tuple[int, Type]]:
        """``(offset from the value's first byte, type)`` for each payload slot."""
        ref = pat.resolved
        info = ref.info if isinstance(ref, VariantRef) else ref
        if isinstance(info, types.VariantInfo):
            return [(f.offset, f.type) for f in info.fields]
        if isinstance(ty, types.OptionalType):  # ``فيه(نمط)`` written out
            return [(self.optional_slot_offset(ty), ty.inner)]
        return []

    def optional_slot_offset(self, ty: types.OptionalType) -> int:
        return 0 if types.optional_is_niche(ty) else types.optional_payload_offset(ty.inner)

    def variant_tag(self, ty: Type, pat: ast.VariantPat) -> Optional[int]:
        ref = pat.resolved
        info = ref.info if isinstance(ref, VariantRef) else ref
        if isinstance(info, types.VariantInfo):
            return info.tag
        return None

    def pattern_fields(
        self, ty: Type, pat: ast.VariantPat
    ) -> List[Tuple[ast.Pattern, int, Type]]:
        """Pair each written sub-pattern with the payload slot it matches."""
        payload = self.variant_payload(ty, pat)
        ref = pat.resolved
        info = ref.info if isinstance(ref, VariantRef) else ref
        out: List[Tuple[ast.Pattern, int, Type]] = []
        named = [f for f in pat.fields if f.name is not None]
        if named and isinstance(info, types.VariantInfo):
            table = {f.name: (f.offset, f.type) for f in info.fields}
            for entry in pat.fields:
                found = table.get(entry.name or "")
                if found is not None:
                    out.append((entry.pattern, found[0], found[1]))
            return out
        for entry, (offset, kind) in zip(pat.fields, payload):
            out.append((entry.pattern, offset, kind))
        return out

    def tag_branch_ne(self, ty: Type, off: int, tag: int, fail: Label) -> None:
        """Branch to ``fail`` unless the union/result at ``off`` carries ``tag``."""
        a = self.a
        if isinstance(ty, types.UnionType):
            tag_ty = ty.tag_type or types.U8
            self.load_at(X9, SP, off, _access_size(tag_ty), _int_signed(tag_ty))
        elif isinstance(ty, types.ResultType):
            self.load_at(X9, SP, off, 1, False)
        else:  # pragma: no cover - defensive
            return
        self.set_int(X10, tag)
        a.emit(enc.cmp_reg(X9, X10))
        a.b_cond("ne", fail)

    def pattern_test(
        self, pat: ast.Pattern, ty: Type, off: int, fail: Label
    ) -> None:
        """Fall through when ``pat`` matches the value at ``off``, else branch."""
        a = self.a
        if isinstance(pat, ast.WildcardPat):
            return
        if isinstance(pat, ast.BindingPat):
            ref = pat.resolved
            if isinstance(ref, LocalSlot) or ref is None:
                return  # an irrefutable binding
            info = ref.info if isinstance(ref, VariantRef) else ref
            if isinstance(info, types.VariantInfo):
                self.tag_branch_ne(ty, off, info.tag, fail)
            return
        if isinstance(pat, ast.NonePat):
            self.test_present(ty, off)
            a.cbnz(X0, fail)
            return
        if isinstance(pat, ast.SomePat):
            self.test_present(ty, off)
            a.cbz(X0, fail)
            if isinstance(ty, types.OptionalType):
                self.pattern_test(
                    pat.inner, ty.inner, off + self.optional_slot_offset(ty), fail
                )
            return
        if isinstance(pat, ast.LiteralPat):
            self.literal_test(pat, ty, off, fail)
            return
        if isinstance(pat, ast.RangePat):
            self.range_test(pat, ty, off, fail)
            return
        if isinstance(pat, ast.VariantPat):
            if isinstance(ty, types.OptionalType):
                self.test_present(ty, off)
                a.cbz(X0, fail)
            else:
                tag = self.variant_tag(ty, pat)
                if tag is not None:
                    self.tag_branch_ne(ty, off, tag, fail)
            for sub, offset, kind in self.pattern_fields(ty, pat):
                self.pattern_test(sub, kind, off + offset, fail)
            return
        self.gen.unsupported(type(pat).__name__, pat.span)

    def literal_value(self, node: ast.Expr, negated: bool, ty: Type) -> None:
        """Leave one pattern literal in the accumulator."""
        self.emit_coerced(node, ty)
        if negated:
            self.a.emit(enc.neg(X0, X0))
            self.narrow(ty)

    def literal_test(
        self, pat: ast.LiteralPat, ty: Type, off: int, fail: Label
    ) -> None:
        a = self.a
        if isinstance(ty, types.StrType):
            self.literal_value(pat.value, False, ty)
            lit = self.save(types.USIZE)
            self.load_at(X9, SP, lit, 8, False)
            self.load_at(X10, X9, 8, 8, False)  # literal length
            self.load_at(X11, SP, off + 8, 8, False)  # scrutinee length
            a.emit(enc.cmp_reg(X10, X11))
            a.b_cond("ne", fail)
            self.load_at(X9, SP, lit, 8, False)
            self.load_at(X2, X9, 8, 8, False)
            self.load_at(X0, X9, 0, 8, False)
            self.load_at(X1, SP, off, 8, False)
            a.bl_sym(rt.MEMEQ_SYMBOL)
            a.cbz(X0, fail)
            return
        self.literal_value(pat.value, pat.negated, ty)
        a.emit(enc.mov_reg(X9, X0))
        self.load_element(off, ty)
        a.emit(enc.cmp_reg(X0, X9))
        a.b_cond("ne", fail)

    def range_test(self, pat: ast.RangePat, ty: Type, off: int, fail: Label) -> None:
        a = self.a
        unsigned = not _int_signed(ty)
        self.literal_value(pat.low, pat.low_negated, ty)
        low = self.save(ty)
        self.literal_value(pat.high, pat.high_negated, ty)
        high = self.save(ty)
        self.load_element(off, ty)
        value = self.save(ty)
        self.load_at(X9, SP, low, 8, False)
        self.load_at(X0, SP, value, 8, False)
        a.emit(enc.cmp_reg(X0, X9))
        a.b_cond("lo" if unsigned else "lt", fail)
        self.load_at(X9, SP, high, 8, False)
        a.emit(enc.cmp_reg(X0, X9))
        if pat.inclusive:
            a.b_cond("hi" if unsigned else "gt", fail)
        else:
            a.b_cond("hs" if unsigned else "ge", fail)

    def bind_pattern(self, pat: ast.Pattern, ty: Type, off: int) -> None:
        """Write whatever ``pat`` binds out of the value at ``off``."""
        if isinstance(pat, ast.BindingPat):
            slot = pat.resolved
            if isinstance(slot, LocalSlot):
                self.load_element(off, ty)
                self.store_to_slot(slot)
            return
        if isinstance(pat, ast.SomePat) and isinstance(ty, types.OptionalType):
            self.bind_pattern(pat.inner, ty.inner, off + self.optional_slot_offset(ty))
            return
        if isinstance(pat, ast.VariantPat):
            for sub, offset, kind in self.pattern_fields(ty, pat):
                self.bind_pattern(sub, kind, off + offset)
            return

    # -- operators ------------------------------------------------------------- #

    def emit_unary(self, node: ast.Unary) -> None:
        op = node.op
        ty = node.ty or types.UNIT
        if op is ast.UnaryOp.ADDR:
            self.emit_address(node.operand)
            return
        if op is ast.UnaryOp.DEREF:
            self.emit_address(node)
            self.load_indirect(X0, ty)
            return
        if op is ast.UnaryOp.NOT:
            self.emit_expr(node.operand)
            self.a.emit(enc.eor_imm(X0, X0, 1))
            return
        self.emit_expr(node.operand)
        if op is ast.UnaryOp.BIT_NOT:
            self.a.emit(enc.mvn(X0, X0))
            self.narrow(ty)
            return
        if op is ast.UnaryOp.NEG:
            if _is_float(ty):
                self.a.emit(enc.fneg(0, 0, _is_double(ty)))
                return
            site = node.resolved if isinstance(node.resolved, TrapSite) else None
            bits = _int_bits(ty)
            if bits == 64:
                self.a.emit(enc.negs(X0, X0))
                self.trap_if("vs", site)
            else:
                self.a.emit(enc.neg(X0, X0))
                self.range_check(ty, site)
            return
        self.gen.unsupported(f"«{op.value}»", node.span)

    def narrow(self, ty: Type) -> None:
        """Bring ``x0`` back to the canonical extension of ``ty``."""
        bits = _int_bits(ty)
        if bits >= 64:
            return
        if isinstance(ty, types.IntType) and ty.signed:
            if bits == 8:
                self.a.emit(enc.sxtb(X0, X0))
            elif bits == 16:
                self.a.emit(enc.sxth(X0, X0))
            elif bits == 32:
                self.a.emit(enc.sxtw(X0, X0))
            return
        if bits == 8:
            self.a.emit(enc.uxtb(X0, X0))
        elif bits == 16:
            self.a.emit(enc.uxth(X0, X0))
        elif bits == 32:
            self.a.emit(enc.mov_reg(X0, X0, False))

    def range_check(
        self, ty: Type, site: Optional[TrapSite], *, source: Optional[Type] = None
    ) -> None:
        """Trap when ``x0`` is outside ``ty``; then re-extend it canonically.

        ``source`` is the type the value came *from*.  At 64 bits there is no
        narrowing left to do, but a change of signedness still loses values --
        ``@ضيّق(ط٦٤، -١ زي ص٦٤)`` is not representable -- and only the source
        type says whether the sign bit means "negative" or "very large".
        """
        if site is None:
            self.narrow(ty)
            return
        bits = _int_bits(ty)
        if bits >= 64:
            if source is not None and _int_signed(source) != _int_signed(ty):
                self.a.emit(enc.cmp_imm(X0, 0))
                self.trap_if("lt", site)
            return
        signed = _int_signed(ty)
        low = -(1 << (bits - 1)) if signed else 0
        high = (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1
        self.set_int(X9, high)
        self.a.emit(enc.cmp_reg(X0, X9))
        self.trap_if("gt", site)
        self.set_int(X9, low)
        self.a.emit(enc.cmp_reg(X0, X9))
        self.trap_if("lt", site)

    def float_to_int_check(
        self, source: Type, target: Type, site: Optional[TrapSite]
    ) -> None:
        """Trap unless ``d0`` truncates into ``target`` (Part 4 §3).

        The test has to happen *before* the conversion: ``fcvtzs``/``fcvtzu``
        saturate, so at 64 bits an overflow is indistinguishable from the
        type's own extreme, and both map NaN to zero, which passes any integer
        range check.  Truncation toward zero means a value converts exactly
        when it lies in ``(low - 1, high + 1)``, i.e.

            ``low_f <= d < high_f``   with  ``low_f = -2**(bits-1)``, ``high_f = 2**(bits-1)``   (signed)
            ``-1 < d < high_f``       with  ``high_f = 2**bits``                                 (unsigned)

        Every one of those bounds is a power of two (or -1), so it is exact in
        both ``ع٣٢`` and ``ع٦٤``.
        """
        if site is None:
            return
        a = self.a
        is_double = _is_double(source)
        bits = _int_bits(target)
        signed = _int_signed(target)
        # NaN is unordered with everything, so one compare with itself finds it.
        a.emit(enc.fcmp(0, 0, is_double))
        self.trap_if("vs", site)
        high = float(1 << (bits - 1)) if signed else float(1 << bits)
        self.load_float_const(high, is_double, FP_SCRATCH)
        a.emit(enc.fcmp(0, FP_SCRATCH, is_double))
        self.trap_if("ge", site)
        self.load_float_const(-high if signed else -1.0, is_double, FP_SCRATCH)
        a.emit(enc.fcmp(0, FP_SCRATCH, is_double))
        self.trap_if("mi" if signed else "ls", site)

    def emit_binary(self, node: ast.Binary) -> None:
        op = node.op
        if op in (ast.BinaryOp.AND, ast.BinaryOp.OR):
            self.emit_shortcircuit(node)
            return
        if op in (ast.BinaryOp.EQ, ast.BinaryOp.NE):
            # ``س == مفيش`` is a tag (or null) test for every optional (Part 4 §4).
            for side, other in ((node.left, node.right), (node.right, node.left)):
                if not isinstance(_uncast(other), ast.NoneLit):
                    continue
                found = side.ty or types.UNIT
                self.emit_expr(side)
                off = self.materialize(found)
                self.test_present(found, off)
                if op is ast.BinaryOp.EQ:  # ``== مفيش`` is "not present"
                    self.a.emit(enc.eor_imm(X0, X0, 1))
                return
        if isinstance(node.resolved, StrCompare):
            self.emit_str_compare(node)
            return
        left_ty = node.left.ty or types.UNIT
        right_ty = node.right.ty or types.UNIT
        if isinstance(left_ty, types.PointerType) and op in (
            ast.BinaryOp.ADD,
            ast.BinaryOp.SUB,
        ):
            self.emit_pointer_arith(node)
            return
        common = self.common_type(node, left_ty, right_ty)
        self.emit_coerced(node.left, common if op not in _SHIFT_OPS else left_ty)
        left = self.save(common if op not in _SHIFT_OPS else left_ty)
        if op in _SHIFT_OPS:
            self.emit_expr(node.right)
        else:
            self.emit_coerced(node.right, common)
        self.binary_from(
            op,
            common if op not in _SHIFT_OPS else left_ty,
            right_ty,
            left,
            node.resolved,
            node.span,
        )

    def common_type(self, node: ast.Binary, left: Type, right: Type) -> Type:
        if left == right:
            return left
        if types.is_integer(left) and types.is_integer(right):
            return left if _int_bits(left) >= _int_bits(right) else right
        if _is_float(left):
            return left
        if _is_float(right):
            return right
        return left

    def emit_shortcircuit(self, node: ast.Binary) -> None:
        a = self.a
        done = a.new_label()
        base = self.temp_top
        self.emit_expr(node.left)
        self.temp_top = base
        if node.op is ast.BinaryOp.AND:
            a.cbz(X0, done)
        else:
            a.cbnz(X0, done)
        self.emit_expr(node.right)
        self.temp_top = base
        a.bind(done)

    def emit_pointer_arith(self, node: ast.Binary) -> None:
        left_ty = node.left.ty
        assert isinstance(left_ty, types.PointerType)
        step = max(size_of(left_ty.elem), 1)
        self.emit_expr(node.left)
        left = self.save(types.USIZE)
        self.emit_expr(node.right)
        right_ty = node.right.ty or types.UNIT
        a = self.a
        if isinstance(right_ty, types.PointerType):
            self.load_at(X9, SP, left, 8, False)
            a.emit(enc.sub_reg(X0, X9, X0))
            if step != 1:
                self.set_int(X10, step)
                a.emit(enc.sdiv(X0, X0, X10))
            return
        self.load_at(X9, SP, left, 8, False)
        if step == 1:
            if node.op is ast.BinaryOp.ADD:
                a.emit(enc.add_reg(X0, X9, X0))
            else:
                a.emit(enc.sub_reg(X0, X9, X0))
            return
        self.set_int(X10, step)
        if node.op is ast.BinaryOp.ADD:
            a.emit(enc.madd(X0, X0, X10, X9))
        else:
            a.emit(enc.msub(X0, X0, X10, X9))

    def emit_str_compare(self, node: ast.Binary) -> None:
        plan = node.resolved
        assert isinstance(plan, StrCompare)
        self.emit_expr(node.left)
        left = self.save(types.USIZE)
        self.emit_expr(node.right)
        right = self.save(types.USIZE)
        a = self.a
        op = plan.op
        if op in (ast.BinaryOp.EQ, ast.BinaryOp.NE):
            done = a.new_label()
            self.load_at(X9, SP, left, 8, False)
            self.load_at(X10, SP, right, 8, False)
            self.load_at(X11, X9, 8, 8, False)
            self.load_at(X12, X10, 8, 8, False)
            a.emit(enc.cmp_reg(X11, X12))
            self.set_int(X0, 0)
            a.b_cond("ne", done)
            self.load_at(X9, SP, left, 8, False)
            self.load_at(X10, SP, right, 8, False)
            self.load_at(X2, X9, 8, 8, False)
            self.load_at(X0, X9, 0, 8, False)
            self.load_at(X1, X10, 0, 8, False)
            a.bl_sym(rt.MEMEQ_SYMBOL)
            a.bind(done)
            if op is ast.BinaryOp.NE:
                a.emit(enc.eor_imm(X0, X0, 1))
            return
        # Ordered comparison: ``ذاكرة.قارن`` over the common prefix, then the
        # lengths -- plain byte lexicographic order (Part 7 §6, ruling 41).
        shorter = a.new_label()
        have = a.new_label()
        self.load_at(X9, SP, left, 8, False)
        self.load_at(X10, SP, right, 8, False)
        self.load_at(X2, X9, 8, 8, False)
        self.load_at(X11, X10, 8, 8, False)
        a.emit(enc.cmp_reg(X2, X11))
        a.b_cond("ls", shorter)
        a.emit(enc.mov_reg(X2, X11))
        a.bind(shorter)
        self.load_at(X0, X9, 0, 8, False)
        self.load_at(X1, X10, 0, 8, False)
        a.bl_sym(rt.MEMCMP_SYMBOL)
        a.emit(enc.cmp_imm(X0, 0))
        a.b_cond("ne", have)
        self.load_at(X9, SP, left, 8, False)
        self.load_at(X10, SP, right, 8, False)
        self.load_at(X9, X9, 8, 8, False)
        self.load_at(X10, X10, 8, 8, False)
        a.emit(enc.sub_reg(X0, X9, X10))
        a.bind(have)
        a.emit(enc.cmp_imm(X0, 0))
        a.emit(enc.cset(X0, _SIGNED_COND[op]))

    def binary_from(
        self,
        op: ast.BinaryOp,
        ty: Type,
        right_ty: Type,
        left_off: int,
        resolved: Any,
        span: Span | None,
    ) -> None:
        """``x0 = [left_off] <op> x0``, with the trap in ``resolved`` if any."""
        site = resolved if isinstance(resolved, TrapSite) else None
        a = self.a
        if _is_float(ty):
            is_double = _is_double(ty)
            self.load_fp_at(1, SP, left_off, is_double)
            if op is ast.BinaryOp.ADD:
                a.emit(enc.fadd(0, 1, 0, is_double))
            elif op is ast.BinaryOp.SUB:
                a.emit(enc.fsub(0, 1, 0, is_double))
            elif op is ast.BinaryOp.MUL:
                a.emit(enc.fmul(0, 1, 0, is_double))
            elif op is ast.BinaryOp.DIV:
                a.emit(enc.fdiv(0, 1, 0, is_double))
            elif op in _COMPARE_OPS:
                a.emit(enc.fcmp(1, 0, is_double))
                a.emit(enc.cset(X0, _FLOAT_COND[op]))
            else:
                self.gen.unsupported(f"«{op.value}» على عشري", span)
            return
        self.load_at(X1, SP, left_off, 8, False)
        if op in _COMPARE_OPS:
            if isinstance(ty, types.UnionType):
                # a payload-less union compares by tag (Part 4 §6); both sides
                # arrived as addresses
                width = _access_size(ty.tag_type or types.U8)
                self.load_at(X0, X0, 0, width, False)
                self.load_at(X1, X1, 0, width, False)
            unsigned = self.unsigned_compare(ty)
            a.emit(enc.cmp_reg(X1, X0))
            a.emit(enc.cset(X0, _UNSIGNED_COND[op] if unsigned else _SIGNED_COND[op]))
            return
        if op in _SHIFT_OPS:
            self.emit_shift(op, ty, site)
            return
        if op in (ast.BinaryOp.BIT_AND, ast.BinaryOp.BIT_OR, ast.BinaryOp.BIT_XOR):
            if op is ast.BinaryOp.BIT_AND:
                a.emit(enc.and_reg(X0, X1, X0))
            elif op is ast.BinaryOp.BIT_OR:
                a.emit(enc.orr_reg(X0, X1, X0))
            else:
                a.emit(enc.eor_reg(X0, X1, X0))
            return
        if op in (ast.BinaryOp.DIV, ast.BinaryOp.REM):
            plan = resolved if isinstance(resolved, DividePlan) else None
            self.emit_divide(
                op,
                ty,
                plan.zero if plan is not None else site,
                plan.overflow if plan is not None else site,
            )
            return
        if op in (ast.BinaryOp.ADD_WRAP, ast.BinaryOp.SUB_WRAP, ast.BinaryOp.MUL_WRAP):
            if op is ast.BinaryOp.ADD_WRAP:
                a.emit(enc.add_reg(X0, X1, X0))
            elif op is ast.BinaryOp.SUB_WRAP:
                a.emit(enc.sub_reg(X0, X1, X0))
            else:
                a.emit(enc.mul(X0, X1, X0))
            self.narrow(ty)
            return
        if op in (ast.BinaryOp.ADD_SAT, ast.BinaryOp.SUB_SAT, ast.BinaryOp.MUL_SAT):
            self.emit_saturating(op, ty)
            return
        if op in (ast.BinaryOp.ADD, ast.BinaryOp.SUB, ast.BinaryOp.MUL):
            self.emit_checked(op, ty, site)
            return
        self.gen.unsupported(f"«{op.value}»", span)

    def unsigned_compare(self, ty: Type) -> bool:
        if isinstance(ty, types.IntType):
            return not ty.signed
        if isinstance(ty, (types.PointerType, types.RefType, types.BoolType, types.CharType)):
            return True
        return False

    def emit_checked(self, op: ast.BinaryOp, ty: Type, site: Optional[TrapSite]) -> None:
        a = self.a
        bits = _int_bits(ty)
        signed = _int_signed(ty)
        if site is None:
            if op is ast.BinaryOp.ADD:
                a.emit(enc.add_reg(X0, X1, X0))
            elif op is ast.BinaryOp.SUB:
                a.emit(enc.sub_reg(X0, X1, X0))
            else:
                a.emit(enc.mul(X0, X1, X0))
            self.narrow(ty)
            return
        if bits == 64:
            if op is ast.BinaryOp.ADD:
                a.emit(enc.adds_reg(X0, X1, X0))
                self.trap_if("vs" if signed else "hs", site)
            elif op is ast.BinaryOp.SUB:
                a.emit(enc.subs_reg(X0, X1, X0))
                self.trap_if("vs" if signed else "lo", site)
            else:
                if signed:
                    a.emit(enc.smulh(X9, X1, X0))
                    a.emit(enc.mul(X0, X1, X0))
                    a.emit(enc.cmp_reg(X9, X0, "ASR", 63))
                    self.trap_if("ne", site)
                else:
                    a.emit(enc.umulh(X9, X1, X0))
                    a.emit(enc.mul(X0, X1, X0))
                    self.trap_if_nz(X9, site)
            return
        if op is ast.BinaryOp.ADD:
            a.emit(enc.add_reg(X0, X1, X0))
        elif op is ast.BinaryOp.SUB:
            a.emit(enc.sub_reg(X0, X1, X0))
        else:
            a.emit(enc.mul(X0, X1, X0))
        self.range_check(ty, site)

    def emit_saturating(self, op: ast.BinaryOp, ty: Type) -> None:
        a = self.a
        bits = _int_bits(ty)
        signed = _int_signed(ty)
        low = -(1 << (bits - 1)) if signed else 0
        high = (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1
        if bits < 64:
            if op is ast.BinaryOp.ADD_SAT:
                a.emit(enc.add_reg(X0, X1, X0))
            elif op is ast.BinaryOp.SUB_SAT:
                a.emit(enc.sub_reg(X0, X1, X0))
            else:
                a.emit(enc.mul(X0, X1, X0))
            self.set_int(X9, high)
            a.emit(enc.cmp_reg(X0, X9))
            a.emit(enc.csel(X0, X9, X0, "gt"))
            self.set_int(X9, low)
            a.emit(enc.cmp_reg(X0, X9))
            a.emit(enc.csel(X0, X9, X0, "lt"))
            return
        if op is ast.BinaryOp.ADD_SAT and not signed:
            a.emit(enc.adds_reg(X0, X1, X0))
            a.emit(enc.csinv(X0, X0, enc.XZR, "lo"))
            return
        if op is ast.BinaryOp.SUB_SAT and not signed:
            a.emit(enc.subs_reg(X0, X1, X0))
            a.emit(enc.csel(X0, X0, enc.XZR, "hs"))
            return
        if op in (ast.BinaryOp.ADD_SAT, ast.BinaryOp.SUB_SAT):
            if op is ast.BinaryOp.ADD_SAT:
                a.emit(enc.adds_reg(X9, X1, X0))
            else:
                a.emit(enc.subs_reg(X9, X1, X0))
            a.emit(enc.asr_imm(X10, X1, 63))
            self.set_int(X11, (1 << 63) - 1)
            a.emit(enc.eor_reg(X10, X10, X11))
            a.emit(enc.csel(X0, X10, X9, "vs"))
            return
        a.emit(enc.mul(X0, X1, X0))

    def emit_shift(self, op: ast.BinaryOp, ty: Type, site: Optional[TrapSite]) -> None:
        a = self.a
        bits = _int_bits(ty)
        if site is not None:
            self.set_int(X9, bits)
            a.emit(enc.cmp_reg(X0, X9))
            self.trap_if("hs", site)
        else:
            a.emit(enc.and_imm(X0, X0, bits - 1))
        if op is ast.BinaryOp.SHL:
            a.emit(enc.lslv(X0, X1, X0))
            self.narrow(ty)
            return
        if _int_signed(ty):
            a.emit(enc.asrv(X0, X1, X0))
        else:
            a.emit(enc.lsrv(X0, X1, X0))
        self.narrow(ty)

    def emit_divide(
        self,
        op: ast.BinaryOp,
        ty: Type,
        site: Optional[TrapSite],
        overflow: Optional[TrapSite] = None,
    ) -> None:
        """``/`` and ``%``: the zero test, then ``MIN / -1`` (ARCHITECTURE §7).

        The two traps carry different messages, so each branch goes to its own
        site; ``overflow`` is ``None`` for an unsigned type.
        """
        a = self.a
        signed = _int_signed(ty)
        bits = _int_bits(ty)
        self.trap_if_z(X0, site)
        if signed and overflow is not None:
            skip = a.new_label()
            self.set_int(X9, -1)
            a.emit(enc.cmp_reg(X0, X9))
            a.b_cond("ne", skip)
            self.set_int(X9, -(1 << (bits - 1)))
            a.emit(enc.cmp_reg(X1, X9))
            self.trap_if("eq", overflow)
            a.bind(skip)
        if op is ast.BinaryOp.DIV:
            a.emit(enc.sdiv(X0, X1, X0) if signed else enc.udiv(X0, X1, X0))
        else:
            a.emit(enc.sdiv(X9, X1, X0) if signed else enc.udiv(X9, X1, X0))
            a.emit(enc.msub(X0, X9, X0, X1))
        self.narrow(ty)

    # -- زي --------------------------------------------------------------------- #

    def emit_cast(self, node: ast.Cast) -> None:
        source = node.value.ty or types.UNIT
        target = node.ty or types.UNIT
        self.emit_expr(node.value)
        self.convert(source, target, node.resolved, node.span)

    def convert(self, source: Type, target: Type, resolved: Any, span: Span | None) -> None:
        site = resolved if isinstance(resolved, TrapSite) else None
        a = self.a
        if isinstance(source, types.UnionType) and types.is_integer(target):
            # A negative explicit tag forces a *signed* tag type (Part 4 §6),
            # and the cast has to read it the way the tag type says.
            tag_ty = source.tag_type or types.U8
            self.load_at(X0, X0, 0, _access_size(tag_ty), _int_signed(tag_ty))
            self.narrow(target)
            return
        if _is_float(source) and _is_float(target):
            if source != target:
                a.emit(enc.fcvt_s2d(0, 0) if _is_double(target) else enc.fcvt_d2s(0, 0))
            return
        if _is_float(source) and types.is_integer(target):
            is_double = _is_double(source)
            self.float_to_int_check(source, target, site)
            if _int_signed(target):
                a.emit(enc.fcvtzs(X0, 0, True, is_double))
            else:
                a.emit(enc.fcvtzu(X0, 0, True, is_double))
            self.narrow(target)
            return
        if types.is_integer(source) and _is_float(target):
            is_double = _is_double(target)
            if _int_signed(source):
                a.emit(enc.scvtf(0, X0, is_double, True))
            else:
                a.emit(enc.ucvtf(0, X0, is_double, True))
            return
        if isinstance(target, types.CharType):
            if site is not None:
                self.set_int(X9, 0x10FFFF)
                a.emit(enc.cmp_reg(X0, X9))
                self.trap_if("hi", site)
                skip = a.new_label()
                self.set_int(X9, 0xD800)
                a.emit(enc.cmp_reg(X0, X9))
                a.b_cond("lo", skip)
                self.set_int(X9, 0xDFFF)
                a.emit(enc.cmp_reg(X0, X9))
                self.trap_if("ls", site)
                a.bind(skip)
            return
        if types.is_integer(target) or isinstance(target, types.BoolType):
            self.narrow(target)
            return
        # pointer <-> integer and pointer <-> pointer: nothing to do

    # -- intrinsics -------------------------------------------------------------- #

    def emit_intrinsic(self, node: ast.Intrinsic) -> None:
        ref = node.resolved
        ty = node.ty or types.UNIT
        if isinstance(ref, ConstRef):
            self.emit_const_value(ref.value)
            return
        if isinstance(ref, ConstUndef):
            self.emit_const_value(ref)
            return
        if isinstance(ref, TrapSite):
            name = node.name
            if not node.args:
                self.trap_now(ref)
                return
            # @ضيّق(ت، س): checked narrowing
            value = node.args[-1].value
            self.emit_expr(value)
            self.range_check(ty, ref, source=value.ty or types.UNIT)
            return
        args = [arg.value for arg in node.args]
        name = node.name
        a = self.a
        if name == _fold("فسّر"):
            if len(args) == 2:
                source = args[1].ty or types.UNIT
                self.emit_expr(args[1])
                self.emit_bitcast(source, ty)
            return
        if name in (_fold("عدّ_أصفار_البداية"), _fold("عدّ_أصفار_النهاية"), _fold("عدّ_الواحدات"), _fold("اقلب_بايتات")):
            self.emit_expr(args[0])
            bits = _int_bits(ty)
            if name == _fold("عدّ_أصفار_البداية"):
                if bits < 64:
                    a.emit(enc.lsl_imm(X0, X0, 64 - bits))
                a.emit(enc.clz(X0, X0))
                if bits < 64:
                    # a zero operand leaves ``clz`` at 64; the answer is the
                    # type's own width, exactly as @عدّ_أصفار_النهاية clamps it
                    self.set_int(X9, bits)
                    a.emit(enc.cmp_reg(X0, X9))
                    a.emit(enc.csel(X0, X9, X0, "hi"))
            elif name == _fold("عدّ_أصفار_النهاية"):
                a.emit(enc.rbit(X0, X0))
                a.emit(enc.clz(X0, X0))
                if bits < 64:
                    self.set_int(X9, bits)
                    a.emit(enc.cmp_reg(X0, X9))
                    a.emit(enc.csel(X0, X9, X0, "hi"))
            elif name == _fold("اقلب_بايتات"):
                a.emit(enc.rev(X0, X0))
                if bits < 64:
                    a.emit(enc.lsr_imm(X0, X0, 64 - bits))
            else:
                self.popcount(bits)
            self.narrow(ty)
            return
        if name == _fold("هاش"):
            self.emit_hash(args[0])
            return
        if name in _OVERFLOW_OPS:
            self.emit_overflow(node, name, ty)
            return
        if name in (_fold("لف_شمال"), _fold("لف_يمين")):
            # A rotate wraps inside the *type's own* width, so the 64-bit
            # ``rorv`` is only right at 64 bits: below that the bits that
            # should come round the end are pushed into (or out of) the high
            # half of the register.  Two shifts inside the width instead.
            self.emit_expr(args[0])
            left = self.save(ty)
            self.emit_expr(args[1])
            bits = _int_bits(ty)
            self.load_at(X1, SP, left, 8, False)
            if bits < 64:
                a.emit(enc.and_imm(X1, X1, (1 << bits) - 1))  # the raw width
            a.emit(enc.and_imm(X0, X0, bits - 1))  # k = n mod bits
            self.set_int(X9, bits)
            a.emit(enc.sub_reg(X9, X9, X0))  # bits - k
            if name == _fold("لف_شمال"):
                a.emit(enc.lslv(X10, X1, X0))
                a.emit(enc.lsrv(X11, X1, X9))
            else:
                a.emit(enc.lsrv(X10, X1, X0))
                a.emit(enc.lslv(X11, X1, X9))
            a.emit(enc.orr_reg(X0, X10, X11))
            # ``k == 0`` leaves the second shift at ``bits``: below 64 that is
            # a real shift the mask throws away, and at 64 ``lslv``/``lsrv``
            # take the count mod 64, so it degenerates to the identity.  Both
            # give back the operand, which is what a rotation by zero means.
            self.narrow(ty)
            return
        if name == _fold("ضرب_عالي"):
            self.emit_expr(args[0])
            left = self.save(ty)
            self.emit_expr(args[1])
            self.load_at(X1, SP, left, 8, False)
            bits = _int_bits(ty)
            if bits >= 64:
                if _int_signed(ty):
                    a.emit(enc.smulh(X0, X1, X0))
                else:
                    a.emit(enc.umulh(X0, X1, X0))
                return
            # Below 64 bits the whole 2w-bit product fits in one register, so
            # ``smulh``/``umulh`` would only ever see zero; the wanted half is
            # bits [2w-1 : w] of the ordinary product.
            a.emit(enc.mul(X0, X1, X0))
            if _int_signed(ty):
                a.emit(enc.asr_imm(X0, X0, bits))
            else:
                a.emit(enc.lsr_imm(X0, X0, bits))
            self.narrow(ty)
            return
        if name == _fold("اقرا_متقلب"):
            self.emit_expr(args[0])
            self.load_indirect(X0, ty)
            return
        if name == _fold("اكتب_متقلب"):
            self.emit_expr(args[0])
            addr = self.save(types.USIZE)
            value_ty = args[1].ty or types.UNIT
            self.emit_expr(args[1])
            self.store_through(addr, value_ty)
            return
        self.gen.unsupported(f"@{name}", node.span)

    def emit_bitcast(self, source: Type, ty: Type) -> None:
        """``@فسّر(ت، س)``: reinterpret the accumulator's bits as ``ت``.

        The checker has already proved the two sizes agree, so this is only
        about *where* the bits are: an address for an aggregate, ``x0`` for an
        integer-like value, ``d0`` for a float.  Two same-bank register types
        still need work -- an integer target wants its own canonical extension,
        and a value crossing between the general-purpose and the floating-point
        bank has to be moved with ``fmov``.
        """
        a = self.a
        src_indirect = _indirect(source)
        dst_indirect = _indirect(ty)
        if src_indirect and dst_indirect:
            return  # both are addresses; the bytes are already in place
        if src_indirect:
            self.load_indirect(X0, ty)
            return
        if dst_indirect:
            off = self.temp_for(ty)
            if _is_float(source):
                self.store_fp_at(SP, off, 0, _is_double(source))
            else:
                self.store_at(SP, off, X0, _access_size(source))
            self.lea(X0, off)
            return
        src_float = _is_float(source)
        dst_float = _is_float(ty)
        if src_float and dst_float:
            return  # same size, same bank
        if src_float:
            a.emit(enc.fmov_to_gp(X0, 0, _is_double(source)))
            self.narrow(ty)
            return
        if dst_float:
            a.emit(enc.fmov_from_gp(0, X0, _is_double(ty)))
            return
        # both integer-like: the accumulator must carry the *target*'s canonical
        # extension, not the source's (``@فسّر(ص٨، ٢٠٠ زي ط٨)`` is -56).
        self.narrow(ty)

    def popcount(self, bits: int) -> None:
        """``@عدّ_الواحدات`` -- the SWAR sequence; the encoder has no ``cnt``."""
        a = self.a
        if bits < 64:
            self.set_int(X9, (1 << bits) - 1)
            a.emit(enc.and_reg(X0, X0, X9))
        # x0 -= (x0 >> 1) & 0x5555...
        a.emit(enc.lsr_imm(X9, X0, 1))
        a.emit(enc.and_imm(X9, X9, 0x5555555555555555))
        a.emit(enc.sub_reg(X0, X0, X9))
        # x0 = (x0 & 0x3333...) + ((x0 >> 2) & 0x3333...)
        a.emit(enc.and_imm(X9, X0, 0x3333333333333333))
        a.emit(enc.lsr_imm(X0, X0, 2))
        a.emit(enc.and_imm(X0, X0, 0x3333333333333333))
        a.emit(enc.add_reg(X0, X0, X9))
        # x0 = (x0 + (x0 >> 4)) & 0x0f0f...
        a.emit(enc.lsr_imm(X9, X0, 4))
        a.emit(enc.add_reg(X0, X0, X9))
        a.emit(enc.and_imm(X0, X0, 0x0F0F0F0F0F0F0F0F))
        # x0 = (x0 * 0x0101...) >> 56
        self.set_int(X9, 0x0101010101010101)
        a.emit(enc.mul(X0, X0, X9))
        a.emit(enc.lsr_imm(X0, X0, 56))

    def emit_hash(self, arg: ast.Expr) -> None:
        """``@هاش(س)`` -- FNV-1a over the value's bytes (ruling 16, Part 6 §2.9)."""
        ty = arg.ty or types.UNIT
        a = self.a
        self.emit_expr(arg)
        if isinstance(ty, types.StrType):
            symbol = self.gen.need_hash_bytes()
            a.emit(enc.mov_reg(X9, X0))
            self.load_at(X0, X9, 0, 8, False)
            self.load_at(X1, X9, 8, 8, False)
            a.bl_sym(symbol)
            return
        if isinstance(ty, types.UnionType):
            tag_ty = ty.tag_type or types.U8
            self.load_at(X0, X0, 0, _access_size(tag_ty), False)
        width = 8 if isinstance(ty, (types.PointerType, types.UnionType)) else _access_size(ty)
        symbol = self.gen.need_hash_bytes()
        off = self.temp(8, 8)
        self.store_at(SP, off, X0, 8)
        self.lea(X0, off)
        self.set_int(X1, max(width, 1))
        a.bl_sym(symbol)

    def emit_overflow(self, node: ast.Intrinsic, name: str, ty: Type) -> None:
        """``@جمع_بفيض`` and friends -- ``فيض[ت]`` = ``{قيمة، فاض}`` (Part 7 §1)."""
        struct_ty = ty if isinstance(ty, types.StructType) else None
        if struct_ty is None or len(struct_ty.fields) < 2:
            self.gen.unsupported(f"@{name}", node.span)
            return
        elem = struct_ty.fields[0].type
        op = _OVERFLOW_OPS[name]
        a = self.a
        self.emit_coerced(node.args[0].value, elem)
        left = self.save(elem)
        self.emit_coerced(node.args[1].value, elem)
        self.load_at(X1, SP, left, 8, False)
        bits = _int_bits(elem)
        signed = _int_signed(elem)
        flag = self.temp(8, 8)
        if bits == 64:
            if op is ast.BinaryOp.ADD:
                a.emit(enc.adds_reg(X0, X1, X0))
                a.emit(enc.cset(X9, "vs" if signed else "hs"))
            elif op is ast.BinaryOp.SUB:
                a.emit(enc.subs_reg(X0, X1, X0))
                a.emit(enc.cset(X9, "vs" if signed else "lo"))
            else:
                if signed:
                    a.emit(enc.smulh(X10, X1, X0))
                    a.emit(enc.mul(X0, X1, X0))
                    a.emit(enc.cmp_reg(X10, X0, "ASR", 63))
                    a.emit(enc.cset(X9, "ne"))
                else:
                    a.emit(enc.umulh(X10, X1, X0))
                    a.emit(enc.mul(X0, X1, X0))
                    a.emit(enc.cmp_imm(X10, 0))
                    a.emit(enc.cset(X9, "ne"))
            self.store_at(SP, flag, X9, 8)
        else:
            if op is ast.BinaryOp.ADD:
                a.emit(enc.add_reg(X0, X1, X0))
            elif op is ast.BinaryOp.SUB:
                a.emit(enc.sub_reg(X0, X1, X0))
            else:
                a.emit(enc.mul(X0, X1, X0))
            low = -(1 << (bits - 1)) if signed else 0
            high = (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1
            self.set_int(X9, high)
            a.emit(enc.cmp_reg(X0, X9))
            a.emit(enc.cset(X10, "gt"))
            self.set_int(X9, low)
            a.emit(enc.cmp_reg(X0, X9))
            a.emit(enc.cset(X11, "lt"))
            a.emit(enc.orr_reg(X10, X10, X11))
            self.store_at(SP, flag, X10, 8)
            self.narrow(elem)
        value = self.save(elem)
        off = self.temp_for(struct_ty)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(struct_ty), 1))
        self.restore(value, elem)
        self.store_element(off + struct_ty.fields[0].offset, elem)
        self.load_at(X0, SP, flag, 8, False)
        self.store_element(off + struct_ty.fields[1].offset, struct_ty.fields[1].type)
        self.lea(X0, off)

    # -- calls -------------------------------------------------------------------- #

    def emit_call(self, node: ast.Call) -> None:
        ref = node.resolved
        if isinstance(ref, PrintCall):
            self.emit_print(ref)
            return
        if isinstance(ref, CallRef):
            self.emit_call_ref(node, ref)
            return
        if isinstance(ref, SureCall):
            self.emit_sure(node, ref)
            return
        if isinstance(ref, ResultCtor):
            self.emit_result_ctor(node, ref)
            return
        if isinstance(ref, VariantRef):
            self.emit_variant_call(node, ref)
            return
        self.gen.unsupported("نداء", node.span)

    def emit_variant_call(self, node: ast.Call, ref: VariantRef) -> None:
        """``شكل.دايرة(٢)`` -- the tag plus one store per payload field (Part 4 §6)."""
        union = ref.union
        off = self.temp_for(union)
        self.lea(X9, off)
        self.zero_bytes(X9, max(size_of(union), 1))
        for arg, info in zip(node.args, ref.info.fields):
            self.emit_coerced(arg.value, info.type)
            self.store_element(off + info.offset, info.type)
        tag_ty = union.tag_type or types.U8
        self.set_int(X9, ref.info.tag)
        self.store_at(SP, off, X9, _access_size(tag_ty))
        self.lea(X0, off)

    def emit_sure(self, node: ast.Call, ref: SureCall) -> None:
        """``أكيد(س)`` -- unwrap an optional or a result, or trap (§9.2)."""
        if not node.args:
            return
        arg = node.args[0].value
        found = arg.ty or types.UNIT
        self.emit_expr(arg)
        off = self.materialize(found)
        self.test_present(found, off)
        self.trap_if_z(X0, ref.trap)
        self.load_payload(found, off)

    def emit_panic_with_message(self, ref: CallRef, site: TrapSite) -> None:
        """Trap at ``site`` and print the ``نص`` the caller gave, after it.

        ``وقّف`` and ``اتأكد`` are the only two traps whose reason the compiler
        does not know: it is a value the program builds (Part 4 §2.1, Part 7
        §1).  So the trap table entry of the site is the ``path:line:col: ``
        prefix on its own, and the message is written right after it by the
        very same machinery ``اطبع`` uses -- which is what lets an interpolated
        message work here at all.  ``__ain_panic`` with an empty string then
        adds the newline, the debugger break and ``ExitProcess(3)``.
        """
        if ref.ops is None:
            self.trap_now(site)  # no message: the call was already reported
            return
        mark = self.temp_top
        self.emit_print(PrintCall(list(ref.ops), STREAM_ERR))
        self.set_int(X0, 0)
        self.set_int(X1, 0)
        self.a.bl_sym(rt.PANIC_SYMBOL)
        self.temp_top = mark

    def emit_result_ctor(self, node: ast.Call, ref: ResultCtor) -> None:
        """``تمام(ق)`` / ``مشكلة(غ)`` -- build ``{tag, payload}`` (Part 4 §16)."""
        result = ref.result
        inner = result.ok if ref.is_ok else result.err
        if node.args:
            self.emit_coerced(node.args[0].value, inner)
        self.lift_result(result, ref.is_ok)

    def emit_call_ref(self, node: ast.Call, ref: CallRef) -> None:
        from .program import TrapKind

        if ref.trap is not None:
            if ref.trap.kind is TrapKind.PANIC:
                self.emit_panic_with_message(ref, ref.trap)
                return
            if ref.trap.kind is TrapKind.ASSERT:
                if node.args:
                    a = self.a
                    self.emit_expr(node.args[0].value)
                    skip = a.new_label()
                    a.cbnz(X0, skip)
                    # The message is rendered only when the check fails: it is
                    # the cold path, and ``اتأكد`` is on in every build mode
                    # (Part 4 §2.1), so it would otherwise cost every call.
                    self.emit_panic_with_message(ref, ref.trap)
                    a.bind(skip)
                return
        target = ref.target
        sig = None
        if isinstance(target, (FnInstance, ExternFn)):
            sig = target.sig
        elif ref.indirect:
            callee_ty = node.callee.ty
            if isinstance(callee_ty, types.FnPtrType):
                sig = callee_ty.sig
            elif isinstance(callee_ty, types.FnType):
                sig = callee_ty
        if sig is None:
            self.gen.unsupported("نداء", node.span)
            return

        callee_off: Optional[int] = None
        if ref.indirect:
            self.emit_expr(node.callee)
            callee_off = self.save(types.USIZE)

        params = list(sig.params)
        values: List[Tuple[Type, int, bool]] = []  # (type, temp offset, is_float)
        index = 0
        if ref.receiver and ref.self_expr is not None:
            want = params[0] if params else types.UNIT
            if ref.receiver == "addr":
                self.emit_address(ref.self_expr)
            else:
                self.emit_coerced(ref.self_expr, want)
            values.append((want, self.save(want), _is_float(want)))
            index = 1
        for position, arg in enumerate(node.args):
            slot_index = position + index
            want = params[slot_index] if slot_index < len(params) else (arg.value.ty or types.UNIT)
            self.emit_coerced(arg.value, want)
            values.append((want, self.save(want), _is_float(want)))

        ret = sig.ret
        ret_off: Optional[int] = None
        if _returns_indirect(ret):
            ret_off = self.temp_for(ret)

        self.load_arguments(values, len(params))
        if ret_off is not None:
            self.lea(X8, ret_off)
        if ref.indirect and callee_off is not None:
            self.load_at(IP0, SP, callee_off, 8, False)
            self.a.emit(enc.blr(IP0))
        elif isinstance(target, ExternFn):
            imp = pe.IMPORT_SYMBOL_PREFIX + target.link_name
            self.a.adrp_sym(IP0, imp)
            self.a.ldr_lo12_sym(IP0, IP0, imp, 8)
            self.a.emit(enc.blr(IP0))
        else:
            self.a.bl_sym(target.symbol)
        self.receive_result(ret, ret_off)

    def load_arguments(self, values: Sequence[Tuple[Type, int, bool]], fixed: int) -> None:
        """Move the parked argument values into ``x0``-``x7``/``d0``-``d7``."""
        ngrn = 0
        nsrn = 0
        stack = 0
        plan: List[Tuple[str, int, int, Any]] = []

        def slot(ty: Type) -> int:
            """The next outgoing stack offset, aligned for ``ty`` (AAPCS64 §B.4)."""
            nonlocal stack
            stack = align_up(stack, max(8, align_of(ty)))
            return stack

        for position, (ty, off, is_float) in enumerate(values):
            variadic = position >= fixed
            if _is_void(ty):
                continue
            if is_float and not variadic:
                if nsrn < 8:
                    plan.append(("v", nsrn, off, ty))
                    nsrn += 1
                else:
                    plan.append(("stack-v", slot(ty), off, ty))
                    stack += 8
                continue
            if is_float and variadic:
                if ngrn < 8:
                    plan.append(("xv", ngrn, off, ty))
                    ngrn += 1
                else:
                    plan.append(("stack-xv", slot(ty), off, ty))
                    stack += 8
                continue
            hfa = None if variadic else _hfa_info(ty)
            if hfa is not None:
                count, is_double = hfa
                if nsrn + count <= 8:
                    plan.append(("hfa", nsrn, off, (ty, count, is_double)))
                    nsrn += count
                else:
                    nsrn = 8
                    words = (size_of(ty) + 7) // 8
                    plan.append(("stack-agg", slot(ty), off, (ty, words)))
                    stack += 8 * words
                continue
            if _indirect(ty):
                size = size_of(ty)
                if size > 16:
                    if ngrn < 8:
                        plan.append(("x", ngrn, off, ty))
                        ngrn += 1
                    else:
                        plan.append(("stack", slot(types.USIZE), off, ty))
                        stack += 8
                    continue
                words = (size + 7) // 8
                if ngrn + words <= 8:
                    plan.append(("agg", ngrn, off, (ty, words)))
                    ngrn += words
                else:
                    ngrn = 8
                    plan.append(("stack-agg", slot(ty), off, (ty, words)))
                    stack += 8 * words
                continue
            if ngrn < 8:
                plan.append(("x", ngrn, off, ty))
                ngrn += 1
            else:
                plan.append(("stack", slot(ty), off, ty))
                stack += 8
        if stack > self.max_outgoing:
            self.max_outgoing = stack
        a = self.a
        # AAPCS64 §B.3: an aggregate of more than 16 bytes travels as a pointer
        # to a copy the **caller** makes.  Handing over the address the argument
        # expression produced would give a C callee a pointer straight into this
        # frame's own local (or into read-only ``.rdata`` for a ``ثابت``).
        for index, entry in enumerate(plan):
            kind, where, off, extra = entry
            if kind not in ("x", "stack") or not isinstance(extra, types.Type):
                continue
            if not _indirect(extra) or size_of(extra) <= 16:
                continue
            copy = self.temp_for(extra)
            self.load_at(X9, SP, off, 8, False)
            self.lea(X10, copy)
            self.copy_bytes(X10, X9, size_of(extra))
            self.lea(X9, copy)
            moved = self.temp(8, 8)
            self.store_at(SP, moved, X9, 8)
            plan[index] = (kind, where, moved, extra)
        # stack arguments first: they may use x9 as scratch
        for kind, where, off, extra in plan:
            if not kind.startswith("stack"):
                continue
            if kind == "stack-agg":
                ty, words = extra
                self.load_at(X9, SP, off, 8, False)
                for i in range(words):
                    self.load_at(X10, X9, i * 8, 8, False)
                    self.store_at(SP, where + i * 8, X10, 8)
            else:
                self.load_at(X9, SP, off, 8, False)
                self.store_at(SP, where, X9, 8)
        for kind, where, off, extra in plan:
            if kind == "v":
                self.load_fp_at(where, SP, off, _is_double(extra))
            elif kind == "xv":
                # A float argument past a «...» travels in an *x* register.
                # ``v8``-``v15`` are callee-saved under AAPCS64, so the hop goes
                # through ``FP_SCRATCH``; the width is the one ``save`` wrote.
                is_double = _is_double(extra)
                self.load_fp_at(FP_SCRATCH, SP, off, is_double)
                a.emit(enc.fmov_to_gp(where, FP_SCRATCH, is_double))
            elif kind == "agg":
                ty, words = extra
                self.load_at(X9, SP, off, 8, False)
                for i in range(words):
                    self.load_at(where + i, X9, i * 8, 8, False)
            elif kind == "hfa":
                ty, count, is_double = extra
                step = 8 if is_double else 4
                self.load_at(X9, SP, off, 8, False)
                for i in range(count):
                    self.load_fp_at(where + i, X9, i * step, is_double)
        for kind, where, off, extra in plan:
            if kind == "x":
                self.load_at(where, SP, off, 8, False)

    def receive_result(self, ret: Type, ret_off: Optional[int]) -> None:
        if _is_void(ret):
            return
        if _is_float(ret) or _in_register(ret):
            return
        hfa = _hfa_info(ret)
        if hfa is not None:
            count, is_double = hfa
            step = 8 if is_double else 4
            off = self.temp_for(ret)
            for index in range(count):
                self.store_fp_at(SP, off + index * step, index, is_double)
            self.lea(X0, off)
            return
        size = size_of(ret)
        if _returns_indirect(ret):
            assert ret_off is not None
            self.lea(X0, ret_off)
            return
        # x0(:x1) carries whole words, so the landing area is whole words too:
        # a 2-byte ``فاضي والا غ`` still arrives as one 8-byte register.
        off = self.temp(16, 8)
        self.store_at(SP, off, X0, 8)
        if size > 8:
            self.store_at(SP, off + 8, X1, 8)
        self.lea(X0, off)

    # -- اطبع / اكتب / اطبع_خطأ ---------------------------------------------------- #

    def emit_print(self, call: PrintCall) -> None:
        """``اطبع``/``اكتب``/``اطبع_خطأ`` (ARCHITECTURE §8).

        Every piece is turned into a ``{مؤشر، طول}`` pair **first** and written
        afterwards, so a trap while an interpolated value is being computed
        prints nothing of the line it was part of -- which is what the golden
        header of a ``// كود: يوقّف`` test asserts.
        """
        stream = rt.STD_ERROR if call.stream == STREAM_ERR else rt.STD_OUTPUT
        pairs: List[Tuple[int, int]] = []
        for op in call.ops:
            if isinstance(op, WritePiece):
                entry = self.program.strings[op.string_id]
                pairs.append(
                    self.pair_of_literal(entry.symbol, op.length or len(entry.data))
                )
            elif isinstance(op, WriteValue):
                pair = self.emit_write_value(op)
                if pair is not None:
                    pairs.append(pair)
        for ptr_off, len_off in pairs:
            self.load_at(X1, SP, ptr_off, 8, False)
            self.load_at(X2, SP, len_off, 8, False)
            self.set_int(X0, stream)
            self.a.bl_sym(rt.WRITE_SYMBOL)

    def pair_of_literal(self, symbol: str, length: int) -> Tuple[int, int]:
        ptr_off = self.temp(8, 8)
        len_off = self.temp(8, 8)
        self.a.adrp_sym(X9, symbol)
        self.a.add_lo12_sym(X9, X9, symbol)
        self.store_at(SP, ptr_off, X9, 8)
        self.set_int(X9, length)
        self.store_at(SP, len_off, X9, 8)
        return ptr_off, len_off

    def emit_write_value(self, op: WriteValue) -> Optional[Tuple[int, int]]:
        ty = op.ty
        a = self.a
        if isinstance(ty, types.StrType):
            ptr_off = self.temp(8, 8)
            len_off = self.temp(8, 8)
            self.emit_expr(op.expr)
            a.emit(enc.mov_reg(X9, X0))
            self.load_at(X10, X9, 0, 8, False)
            self.load_at(X11, X9, 8, 8, False)
            self.store_at(SP, ptr_off, X10, 8)
            self.store_at(SP, len_off, X11, 8)
            return ptr_off, len_off
        if isinstance(ty, types.BoolType):
            ptr_off = self.temp(8, 8)
            len_off = self.temp(8, 8)
            self.emit_expr(op.expr)
            yes = a.new_label()
            done = a.new_label()
            a.cbnz(X0, yes)
            entry = self.program.strings[self.gen.false_id]
            a.adrp_sym(X9, entry.symbol)
            a.add_lo12_sym(X9, X9, entry.symbol)
            self.set_int(X10, len(entry.data))
            a.b(done)
            a.bind(yes)
            entry = self.program.strings[self.gen.true_id]
            a.adrp_sym(X9, entry.symbol)
            a.add_lo12_sym(X9, X9, entry.symbol)
            self.set_int(X10, len(entry.data))
            a.bind(done)
            self.store_at(SP, ptr_off, X9, 8)
            self.store_at(SP, len_off, X10, 8)
            return ptr_off, len_off
        if isinstance(ty, types.CharType):
            symbol = self.gen.need_char_utf8()
            buf = self.temp(8, 8)
            ptr_off = self.temp(8, 8)
            len_off = self.temp(8, 8)
            self.emit_expr(op.expr)
            a.emit(enc.mov_reg(X1, X0))
            self.lea(X0, buf)
            a.bl_sym(symbol)
            self.store_at(SP, len_off, X0, 8)
            self.lea(X9, buf)
            self.store_at(SP, ptr_off, X9, 8)
            return ptr_off, len_off
        if types.is_integer(ty) or isinstance(ty, types.PointerType):
            buf = self.temp(FMT_BUFFER, 8)
            ptr_off = self.temp(8, 8)
            len_off = self.temp(8, 8)
            self.emit_expr(op.expr)
            signed = _int_signed(ty) and op.radix == 10
            if op.radix == 16 and _int_bits(ty) < 64:
                bits = _int_bits(ty)
                self.set_int(X9, (1 << bits) - 1)
                a.emit(enc.and_reg(X0, X0, X9))
            a.emit(enc.mov_reg(X1, X0))
            self.lea(X0, buf)
            self.set_int(X2, 1 if signed else 0)
            self.set_int(X3, 16 if op.radix == 16 else 10)
            self.set_int(X4, 0)
            a.bl_sym(rt.FMT_INT_SYMBOL)
            self.store_at(SP, len_off, X0, 8)
            self.lea(X9, buf)
            self.store_at(SP, ptr_off, X9, 8)
            return ptr_off, len_off
        self.gen.unsupported(f"طباعة {ty.key()}", getattr(op.expr, "span", None))
        return None


#: ``@جمع_بفيض`` / ``@طرح_بفيض`` / ``@ضرب_بفيض`` -> the operation they wrap.
_OVERFLOW_OPS = {
    _fold("جمع_بفيض"): ast.BinaryOp.ADD,
    _fold("طرح_بفيض"): ast.BinaryOp.SUB,
    _fold("ضرب_بفيض"): ast.BinaryOp.MUL,
}

_SHIFT_OPS = (ast.BinaryOp.SHL, ast.BinaryOp.SHR)
_COMPARE_OPS = (
    ast.BinaryOp.EQ,
    ast.BinaryOp.NE,
    ast.BinaryOp.LT,
    ast.BinaryOp.GT,
    ast.BinaryOp.LE,
    ast.BinaryOp.GE,
)
_SIGNED_COND = {
    ast.BinaryOp.EQ: "eq",
    ast.BinaryOp.NE: "ne",
    ast.BinaryOp.LT: "lt",
    ast.BinaryOp.GT: "gt",
    ast.BinaryOp.LE: "le",
    ast.BinaryOp.GE: "ge",
}
_UNSIGNED_COND = {
    ast.BinaryOp.EQ: "eq",
    ast.BinaryOp.NE: "ne",
    ast.BinaryOp.LT: "lo",
    ast.BinaryOp.GT: "hi",
    ast.BinaryOp.LE: "ls",
    ast.BinaryOp.GE: "hs",
}
_FLOAT_COND = {
    ast.BinaryOp.EQ: "eq",
    ast.BinaryOp.NE: "ne",
    ast.BinaryOp.LT: "mi",
    ast.BinaryOp.GT: "gt",
    ast.BinaryOp.LE: "ls",
    ast.BinaryOp.GE: "ge",
}


# --------------------------------------------------------------------------- #
# Public entry points                                                          #
# --------------------------------------------------------------------------- #


def emit_image_parts(program: Program, diags: DiagnosticBag) -> ImageParts:
    """``(sections, symbols, imports, fixups, entry_symbol)`` for ``pe.link_pe``."""
    problems = program.check_invariants()
    for problem in problems:
        diags.error(f"برنامج مش متسق: {problem}", None, code="bad-program")
    generator = Generator(program, diags)
    return generator.build()


def generate(
    program: Program,
    diags: DiagnosticBag,
    *,
    image_base: int = pe.DEFAULT_IMAGE_BASE,
) -> bytes:
    """The finished PE image."""
    parts = emit_image_parts(program, diags)
    if diags.has_errors:
        return b""
    return pe.link_pe(
        machine="arm64",
        sections=parts.sections,
        symbols=parts.symbols,
        imports=parts.imports,
        entry_symbol=parts.entry_symbol,
        fixups=parts.fixups,
        apply_fixup=apply_fixup,
        image_base=image_base,
    )
