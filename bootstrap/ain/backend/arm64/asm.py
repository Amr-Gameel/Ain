"""Tiny AArch64 assembler layer on top of :mod:`ain.backend.arm64.encoder`.

:class:`Assembler` accumulates 32-bit instruction words (and raw data) into a
little-endian byte buffer and adds what the raw encoder lacks:

* **labels** -- :meth:`Assembler.new_label` / :meth:`Assembler.bind`; every
  label-relative instruction (``b``, ``bl``, ``b_cond``, ``cbz``, ``cbnz``,
  ``tbz``, ``tbnz``, ``adr``, ``ldr_literal``, ``ldr_literal_fp``) may refer
  to a label that is bound later.  The placeholders are patched by
  :meth:`Assembler.finalize`.
* **alignment padding** -- :meth:`Assembler.align`.
* **external symbol fixups** for the PE linker -- :meth:`Assembler.adrp_sym`,
  :meth:`Assembler.add_lo12_sym`, :meth:`Assembler.ldr_lo12_sym`,
  :meth:`Assembler.str_lo12_sym`, :meth:`Assembler.bl_sym`,
  :meth:`Assembler.b_sym`.  Each records a :class:`Fixup` in
  :attr:`Assembler.fixups`; the linker resolves the symbol and calls
  :func:`apply_fixup` to patch the instruction word.
* **exported symbols** -- :meth:`Assembler.define_symbol` records
  ``name -> offset`` in :attr:`Assembler.symbols_defined`.

Fixup kinds (``Fixup.kind``)::

    PAGE21        ADRP: immhi:immlo = (page(target) - page(place)) >> 12
    LO12          ADD (immediate): imm12 = target & 0xFFF
    LO12_LDR_<n>  LDR/STR (unsigned offset), n = access size in bytes:
                  imm12 = (target & 0xFFF) / n  (must divide exactly)
    BRANCH26      B / BL: imm26 = (target - place) >> 2

``apply_fixup`` follows the contract of :mod:`ain.backend.pe`: ``target_rva``
is the *final* target (``rva(symbol) + addend`` -- the addend is already
folded in by the linker) and ``place_rva`` is the RVA of the instruction
being patched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Union

from . import encoder as enc

FIXUP_PAGE21 = "PAGE21"
FIXUP_LO12 = "LO12"
FIXUP_BRANCH26 = "BRANCH26"


def fixup_lo12_ldr(size: int) -> str:
    """Kind name for a load/store ``:lo12:`` fixup with the given access size."""
    if size not in (1, 2, 4, 8, 16):
        raise ValueError(f"unsupported load/store size {size!r}")
    return f"LO12_LDR_{size}"


FIXUP_KINDS = (
    FIXUP_PAGE21, FIXUP_LO12, FIXUP_BRANCH26,
    fixup_lo12_ldr(1), fixup_lo12_ldr(2), fixup_lo12_ldr(4), fixup_lo12_ldr(8), fixup_lo12_ldr(16),
)


@dataclass(frozen=True)
class Fixup:
    """A patch request against an external symbol.

    Duck-type compatible with ``ain.backend.pe.Fixup`` (same five attributes),
    so the list can be handed to the linker directly.  ``section_index`` is
    the index of the section the assembler's output is placed in.
    """

    offset: int
    kind: str
    symbol: str
    addend: int = 0
    section_index: int = 0


@dataclass(eq=False)
class Label:
    """A position in the output that may be referenced before it is bound."""

    name: str
    offset: Optional[int] = None

    @property
    def bound(self) -> bool:
        return self.offset is not None

    def __repr__(self) -> str:
        where = "unbound" if self.offset is None else f"{self.offset:#x}"
        return f"Label({self.name!r}, {where})"


@dataclass
class _LabelRef:
    offset: int                 # byte offset of the referencing instruction
    label: Label
    unit: int                   # 4 = offset in words, 1 = offset in bytes
    encode: Callable[[int], int]  # scaled delta -> instruction word
    what: str                   # mnemonic, for error messages


_WORD = 4


def _u32(word: int) -> bytes:
    if not isinstance(word, int) or isinstance(word, bool) or not 0 <= word <= 0xFFFFFFFF:
        raise ValueError(f"instruction word must be an int in 0..0xFFFFFFFF, got {word!r}")
    return word.to_bytes(_WORD, "little")


class Assembler:
    """Accumulates code and data for one section.

    Attributes
    ----------
    labels
        ``name -> byte offset`` of every bound label.
    symbols_defined
        ``name -> byte offset`` of every symbol exported with
        :meth:`define_symbol`.
    fixups
        :class:`Fixup` records for the linker, in emission order.
    """

    def __init__(self, section_index: int = 0) -> None:
        self._buf = bytearray()
        self.section_index = section_index
        self.labels: Dict[str, int] = {}
        self.symbols_defined: Dict[str, int] = {}
        self.fixups: List[Fixup] = []
        self._pending: List[_LabelRef] = []
        self._auto_labels = 0

    # ------------------------------------------------------------------
    # Raw emission
    # ------------------------------------------------------------------

    @property
    def offset(self) -> int:
        """Current byte offset (== number of bytes emitted so far)."""
        return len(self._buf)

    def __len__(self) -> int:
        return len(self._buf)

    def emit(self, word: int) -> int:
        """Append one instruction word; return its byte offset."""
        if len(self._buf) % _WORD:
            raise ValueError("instruction stream is not 4-byte aligned; call align(4) first")
        data = _u32(word)
        off = len(self._buf)
        self._buf += data
        return off

    def emit_words(self, words: Sequence[int]) -> int:
        """Append several instruction words (e.g. from ``mov_imm``); return the first offset."""
        off = self.offset
        for w in words:
            self.emit(w)
        return off

    def emit_bytes(self, data: Union[bytes, bytearray, memoryview]) -> int:
        """Append raw data bytes; return their byte offset."""
        off = len(self._buf)
        self._buf += bytes(data)
        return off

    def _emit_int(self, value: int, size: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"expected an int, got {value!r}")
        bits = size * 8
        if not -(1 << (bits - 1)) <= value < (1 << bits):
            raise ValueError(f"{value} does not fit in {bits} bits")
        return self.emit_bytes((value & ((1 << bits) - 1)).to_bytes(size, "little"))

    def emit_u8(self, value: int) -> int:
        return self._emit_int(value, 1)

    def emit_u16(self, value: int) -> int:
        return self._emit_int(value, 2)

    def emit_u32(self, value: int) -> int:
        return self._emit_int(value, 4)

    def emit_u64(self, value: int) -> int:
        return self._emit_int(value, 8)

    def emit_asciz(self, text: str, encoding: str = "utf-8") -> int:
        """Append a NUL-terminated string; return its byte offset."""
        return self.emit_bytes(text.encode(encoding) + b"\0")

    def align(self, alignment: int, fill_nop: bool = True) -> int:
        """Pad to a multiple of ``alignment`` bytes; return the new offset.

        Padding is NOP words when ``fill_nop`` is true and the padding is
        word-aligned (code), zero bytes otherwise (data).
        """
        if not isinstance(alignment, int) or alignment <= 0 or alignment & (alignment - 1):
            raise ValueError(f"alignment must be a positive power of two, got {alignment!r}")
        pad = (-len(self._buf)) % alignment
        if pad:
            if fill_nop and len(self._buf) % _WORD == 0 and pad % _WORD == 0:
                self._buf += _u32(enc.nop()) * (pad // _WORD)
            else:
                self._buf += bytes(pad)
        return len(self._buf)

    def word_at(self, offset: int) -> int:
        """Read back the instruction word at ``offset`` (for tests / listings)."""
        if offset % _WORD or not 0 <= offset <= len(self._buf) - _WORD:
            raise ValueError(f"no instruction word at offset {offset:#x}")
        return int.from_bytes(self._buf[offset:offset + _WORD], "little")

    # ------------------------------------------------------------------
    # Labels and symbols
    # ------------------------------------------------------------------

    def new_label(self, name: Optional[str] = None) -> Label:
        """Create an unbound label (auto-named ``.L<n>`` when ``name`` is None)."""
        if name is None:
            name = f".L{self._auto_labels}"
            self._auto_labels += 1
        return Label(name)

    def bind(self, label: Label) -> int:
        """Bind ``label`` to the current offset; return that offset."""
        if label.offset is not None:
            raise ValueError(f"label {label.name!r} is already bound at {label.offset:#x}")
        if label.name in self.labels:
            raise ValueError(f"duplicate label name {label.name!r}")
        label.offset = len(self._buf)
        self.labels[label.name] = label.offset
        return label.offset

    def label(self, name: Optional[str] = None) -> Label:
        """Create a label and bind it here (``new_label`` + ``bind``)."""
        lab = self.new_label(name)
        self.bind(lab)
        return lab

    def define_symbol(self, name: str, label: Optional[Label] = None) -> int:
        """Export ``name`` at the current offset (or at a bound ``label``).

        The symbol is also recorded in :attr:`labels`; returns its offset.
        """
        if not name:
            raise ValueError("symbol name must not be empty")
        if name in self.symbols_defined:
            raise ValueError(f"symbol {name!r} already defined")
        if label is None:
            off = len(self._buf)
        elif label.offset is None:
            raise ValueError(f"label {label.name!r} is not bound")
        else:
            off = label.offset
        self.symbols_defined[name] = off
        self.labels.setdefault(name, off)
        return off

    # ------------------------------------------------------------------
    # Label-relative instructions
    # ------------------------------------------------------------------

    def _ref(self, label: Label, unit: int, encode: Callable[[int], int], what: str) -> int:
        if not isinstance(label, Label):
            raise ValueError(f"{what}: expected a Label, got {label!r}")
        off = self.emit(encode(0))
        self._pending.append(_LabelRef(off, label, unit, encode, what))
        return off

    def b(self, label: Label) -> int:
        """B label."""
        return self._ref(label, _WORD, enc.b, "b")

    def bl(self, label: Label) -> int:
        """BL label."""
        return self._ref(label, _WORD, enc.bl, "bl")

    def b_cond(self, cond: Union[int, str], label: Label) -> int:
        """B.cond label."""
        return self._ref(label, _WORD, lambda d: enc.b_cond(cond, d), "b.cond")

    def cbz(self, rt: int, label: Label, is64: bool = True) -> int:
        """CBZ Rt, label."""
        return self._ref(label, _WORD, lambda d: enc.cbz(rt, d, is64), "cbz")

    def cbnz(self, rt: int, label: Label, is64: bool = True) -> int:
        """CBNZ Rt, label."""
        return self._ref(label, _WORD, lambda d: enc.cbnz(rt, d, is64), "cbnz")

    def tbz(self, rt: int, bit: int, label: Label) -> int:
        """TBZ Rt, #bit, label."""
        return self._ref(label, _WORD, lambda d: enc.tbz(rt, bit, d), "tbz")

    def tbnz(self, rt: int, bit: int, label: Label) -> int:
        """TBNZ Rt, #bit, label."""
        return self._ref(label, _WORD, lambda d: enc.tbnz(rt, bit, d), "tbnz")

    def adr(self, rd: int, label: Label) -> int:
        """ADR Xd, label  (byte-granular, +/- 1 MiB)."""
        return self._ref(label, 1, lambda d: enc.adr(rd, d), "adr")

    def ldr_literal(self, rt: int, label: Label, is64: bool = True) -> int:
        """LDR Rt, label  (the label must be 4-byte aligned)."""
        return self._ref(label, _WORD, lambda d: enc.ldr_literal(rt, d, is64), "ldr (literal)")

    def ldrsw_literal(self, rt: int, label: Label) -> int:
        """LDRSW Xt, label."""
        return self._ref(label, _WORD, lambda d: enc.ldrsw_literal(rt, d), "ldrsw (literal)")

    def ldr_literal_fp(self, rt: int, label: Label, is_double: bool = True) -> int:
        """LDR Dt / St, label."""
        return self._ref(label, _WORD, lambda d: enc.ldr_literal_fp(rt, d, is_double), "ldr (fp literal)")

    # ------------------------------------------------------------------
    # External symbol references (resolved by the linker)
    # ------------------------------------------------------------------

    def _fixup(self, off: int, kind: str, symbol: str, addend: int) -> int:
        if not symbol:
            raise ValueError("symbol name must not be empty")
        if not isinstance(addend, int) or isinstance(addend, bool):
            raise ValueError(f"addend must be an int, got {addend!r}")
        self.fixups.append(Fixup(off, kind, symbol, addend, self.section_index))
        return off

    def adrp_sym(self, rd: int, symbol: str, addend: int = 0) -> int:
        """ADRP Xd, symbol+addend  (PAGE21 fixup)."""
        return self._fixup(self.emit(enc.adrp(rd, 0)), FIXUP_PAGE21, symbol, addend)

    def add_lo12_sym(self, rd: int, rn: int, symbol: str, addend: int = 0) -> int:
        """ADD Xd, Xn, #:lo12:symbol+addend  (LO12 fixup)."""
        return self._fixup(self.emit(enc.add_imm(rd, rn, 0, False, True)), FIXUP_LO12, symbol, addend)

    def ldr_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """LDR Rt, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup)."""
        return self._fixup(self.emit(enc.ldr_imm(rt, rn, 0, size)), fixup_lo12_ldr(size), symbol, addend)

    def str_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """STR Rt, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup)."""
        return self._fixup(self.emit(enc.str_imm(rt, rn, 0, size)), fixup_lo12_ldr(size), symbol, addend)

    def bl_sym(self, symbol: str, addend: int = 0) -> int:
        """BL symbol+addend  (BRANCH26 fixup)."""
        return self._fixup(self.emit(enc.bl(0)), FIXUP_BRANCH26, symbol, addend)

    def b_sym(self, symbol: str, addend: int = 0) -> int:
        """B symbol+addend  (BRANCH26 fixup)."""
        return self._fixup(self.emit(enc.b(0)), FIXUP_BRANCH26, symbol, addend)

    # ------------------------------------------------------------------
    # Output
    # ------------------------------------------------------------------

    def resolve_labels(self) -> None:
        """Patch every label reference (all labels must be bound)."""
        for ref in self._pending:
            if ref.label.offset is None:
                raise ValueError(f"{ref.what} at {ref.offset:#x} refers to unbound label {ref.label.name!r}")
            delta = ref.label.offset - ref.offset
            if delta % ref.unit:
                raise ValueError(
                    f"{ref.what} at {ref.offset:#x}: label {ref.label.name!r} at "
                    f"{ref.label.offset:#x} is not {ref.unit}-byte aligned"
                )
            try:
                word = ref.encode(delta // ref.unit)
            except ValueError as exc:
                raise ValueError(f"{ref.what} at {ref.offset:#x} -> {ref.label.name!r}: {exc}") from None
            self._buf[ref.offset:ref.offset + _WORD] = _u32(word)

    def finalize(self) -> bytes:
        """Resolve all label references and return the section bytes.

        May be called more than once; emission may continue afterwards (the
        references are simply re-patched on the next call).
        """
        self.resolve_labels()
        return bytes(self._buf)

    def words(self) -> List[int]:
        """The current buffer as a list of little-endian words (debugging aid)."""
        if len(self._buf) % _WORD:
            raise ValueError("buffer length is not a multiple of 4")
        return [int.from_bytes(self._buf[i:i + _WORD], "little") for i in range(0, len(self._buf), _WORD)]


# ----------------------------------------------------------------------
# Fixup application (called by the linker)
# ----------------------------------------------------------------------

def _fits_signed(value: int, bits: int) -> bool:
    return -(1 << (bits - 1)) <= value < (1 << (bits - 1))


def apply_fixup(code: bytearray, fixup: Fixup, place_rva: int, target_rva: int) -> int:
    """Patch the instruction at ``fixup.offset`` in ``code`` in place.

    ``place_rva`` is the RVA of the patched instruction and ``target_rva`` the
    final target address (the linker has already added ``fixup.addend``).
    Returns the patched word.  Raises ``ValueError`` for out-of-range or
    misaligned targets and unknown fixup kinds.
    """
    off = fixup.offset
    if off % _WORD or not 0 <= off <= len(code) - _WORD:
        raise ValueError(f"fixup offset {off:#x} is not a valid instruction position")
    word = int.from_bytes(code[off:off + _WORD], "little")
    kind = fixup.kind

    if kind == FIXUP_PAGE21:
        if (word & 0x9F000000) != 0x90000000:
            raise ValueError(f"PAGE21 fixup at {off:#x} does not target an ADRP (word {word:#010x})")
        delta = (target_rva & ~0xFFF) - (place_rva & ~0xFFF)
        imm21 = delta >> 12
        if not _fits_signed(imm21, 21):
            raise ValueError(f"PAGE21 fixup for {fixup.symbol!r}: page delta {imm21} out of range")
        imm = imm21 & 0x1FFFFF
        word = (word & ~((0b11 << 29) | (0x7FFFF << 5))) | ((imm & 0b11) << 29) | ((imm >> 2) << 5)

    elif kind == FIXUP_LO12:
        if (word & 0x7F800000) != 0x11000000:  # add/sub (immediate) class, sh must be 0
            raise ValueError(f"LO12 fixup at {off:#x} does not target an ADD (immediate) (word {word:#010x})")
        word = (word & ~(0xFFF << 10)) | ((target_rva & 0xFFF) << 10)

    elif kind.startswith("LO12_LDR_"):
        try:
            size = int(kind[len("LO12_LDR_"):])
        except ValueError:
            raise ValueError(f"unknown fixup kind {kind!r}") from None
        if size not in (1, 2, 4, 8, 16):
            raise ValueError(f"unknown fixup kind {kind!r}")
        if (word & 0x3B000000) != 0x39000000:  # load/store register (unsigned immediate)
            raise ValueError(f"{kind} fixup at {off:#x} does not target an unsigned-offset load/store (word {word:#010x})")
        lo = target_rva & 0xFFF
        if lo % size:
            raise ValueError(f"{kind} fixup for {fixup.symbol!r}: target {target_rva:#x} is not {size}-byte aligned")
        word = (word & ~(0xFFF << 10)) | ((lo // size) << 10)

    elif kind == FIXUP_BRANCH26:
        if (word & 0x7C000000) != 0x14000000:
            raise ValueError(f"BRANCH26 fixup at {off:#x} does not target a B/BL (word {word:#010x})")
        delta = target_rva - place_rva
        if delta % _WORD:
            raise ValueError(f"BRANCH26 fixup for {fixup.symbol!r}: target {target_rva:#x} is not word aligned")
        imm26 = delta >> 2
        if not _fits_signed(imm26, 26):
            raise ValueError(f"BRANCH26 fixup for {fixup.symbol!r}: branch delta {delta} out of range")
        word = (word & ~0x3FFFFFF) | (imm26 & 0x3FFFFFF)

    else:
        raise ValueError(f"unknown fixup kind {kind!r}")

    code[off:off + _WORD] = word.to_bytes(_WORD, "little")
    return word
