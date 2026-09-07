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
  :meth:`Assembler.b_sym`, :meth:`Assembler.emit_abs64_sym`,
  :meth:`Assembler.emit_rel32_sym`.  Each records a :class:`Fixup` in
  :attr:`Assembler.fixups`; the linker resolves the symbol and calls
  :func:`apply_fixup` to patch the instruction word (except for
  :data:`FIXUP_DIR64`, which the linker resolves itself).
* **exported symbols** -- :meth:`Assembler.define_symbol` /
  :meth:`Assembler.define_symbol_at` record ``name -> offset`` in
  :attr:`Assembler.symbols_defined`.

Fixup kinds (``Fixup.kind``)::

    PAGE21        ADRP: immhi:immlo = (page(target) - page(place)) >> 12
    LO12          ADD (immediate), 64-bit, sh = 0: imm12 = target & 0xFFF
    LO12_LDR_<n>  LDR/STR (unsigned offset), n = access size in bytes:
                  imm12 = (target & 0xFFF) / n  (must divide exactly)
    BRANCH26      B / BL: imm26 = (target - place) >> 2
    PE_DIR64      a 64-bit absolute pointer in *data*; resolved by the linker
                  (``ain.backend.pe`` stores ``ImageBase + RVA`` and emits a
                  base relocation), never by :func:`apply_fixup`
    REL32         a 32-bit *self-relative* pointer in data: target - place

``apply_fixup`` follows the contract of :mod:`ain.backend.pe`: ``target_rva``
is the *final* target (``rva(symbol) + addend`` -- the addend is already
folded in by the linker) and ``place_rva`` is the RVA of the instruction
being patched.

Absolute addresses
------------------
The images this backend produces are relocatable (Windows on ARM64 refuses to
load anything else), so **code** is always PC-relative and only **data** may
hold an absolute address.  Such a pointer is emitted with
:meth:`Assembler.emit_abs64_sym`, which leaves eight zero bytes and records a
:data:`FIXUP_DIR64` fixup; ``ain.backend.pe.link`` writes ``ImageBase +
RVA(symbol) + addend`` there and adds an ``IMAGE_REL_BASED_DIR64`` entry to the
synthesised ``.reloc`` section, so the loader fixes the pointer up wherever the
image lands.  Never bake an absolute address any other way.  When a
self-relative offset will do (jump tables, ``rva``-style tables),
:meth:`Assembler.emit_rel32_sym` costs no relocation at all.

Branch reach and veneers
------------------------
Label-relative branches are encoded lazily, so a target that is too far away is
only discovered by :meth:`Assembler.resolve_labels`, which raises
:class:`BranchRangeError` (a ``ValueError``) carrying the offset, the label, the
mnemonic and the byte delta.  The reachable range is small for some forms --
``tbz``/``tbnz`` reach +/- 32 KiB, ``b.cond``/``cbz``/``cbnz``/``adr``/
``ldr`` (literal) +/- 1 MiB, ``b``/``bl`` +/- 128 MiB -- so a code generator
should not wait for that exception.  Three tools are provided instead:

* :data:`BRANCH_RANGES` / :func:`fits_branch` -- ask, before emitting, whether a
  byte delta fits a given form;
* :meth:`Assembler.reaches` -- ask whether a *label* is provably reachable from
  a given place (an unbound, i.e. forward, label is never provable and answers
  ``False``);
* ``far=`` on :meth:`Assembler.b_cond`, :meth:`Assembler.cbz`,
  :meth:`Assembler.cbnz`, :meth:`Assembler.tbz`, :meth:`Assembler.tbnz` (and the
  ``*_far`` spellings) -- the two-instruction veneer ``b.<inverted> +8`` /
  ``b label``, which inherits ``b``'s +/- 128 MiB reach for one extra word.
  ``far=None`` picks the short form only when :meth:`Assembler.reaches` proves
  it fits, which makes every backward branch short and every forward branch
  safe.

The recommended strategy for stage 0: emit short forms inside a function (a
single function under 32 KiB can always use them), and ``far=None`` for anything
that may cross a function or a large switch table.  There is no relaxation pass:
instruction offsets are fixed at emission time, on purpose, so that
:attr:`Assembler.symbols_defined` and :attr:`Assembler.fixups` never move.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from . import encoder as enc

FIXUP_PAGE21 = "PAGE21"
FIXUP_LO12 = "LO12"
FIXUP_BRANCH26 = "BRANCH26"
#: 64-bit absolute pointer in data; **must** equal ``ain.backend.pe.DIR64``
#: (spelled out here so that this module needs no import of the linker).
FIXUP_DIR64 = "PE_DIR64"
#: 32-bit self-relative pointer in data (``target - place``); needs no relocation.
FIXUP_REL32 = "REL32"

#: Prefix the linker gives an imported function's IAT slot; must equal
#: ``ain.backend.pe.IMPORT_SYMBOL_PREFIX``.
IMPORT_SYMBOL_PREFIX = "__imp_"


def fixup_lo12_ldr(size: int) -> str:
    """Kind name for a load/store ``:lo12:`` fixup with the given access size.

    ``16`` is the 128-bit (Q register) access size.  It is a valid kind and
    :func:`apply_fixup` handles it, but nothing in this backend emits a Q
    load/store yet, so it can only appear on a hand-built word.
    """
    if size not in (1, 2, 4, 8, 16):
        raise ValueError(f"unsupported load/store size {size!r}")
    return f"LO12_LDR_{size}"


FIXUP_KINDS = (
    FIXUP_PAGE21, FIXUP_LO12, FIXUP_BRANCH26, FIXUP_DIR64, FIXUP_REL32,
    fixup_lo12_ldr(1), fixup_lo12_ldr(2), fixup_lo12_ldr(4), fixup_lo12_ldr(8), fixup_lo12_ldr(16),
)

#: Kinds :func:`apply_fixup` refuses because the linker owns them.
LINKER_RESOLVED_KINDS = (FIXUP_DIR64,)


class BranchRangeError(ValueError):
    """A label reference whose target is out of the encoding's reach.

    A ``ValueError`` (so existing handlers keep working) with the context a code
    generator needs to recover: :attr:`what` (mnemonic), :attr:`offset` (of the
    branch), :attr:`label` (name), :attr:`target` (offset of the label, or
    ``None`` when it is unbound) and :attr:`delta` (``target - offset`` in
    bytes, or ``None``).
    """

    def __init__(self, message: str, *, what: str, offset: int, label: str,
                 target: Optional[int] = None, delta: Optional[int] = None) -> None:
        super().__init__(message)
        self.what = what
        self.offset = offset
        self.label = label
        self.target = target
        self.delta = delta


# ----------------------------------------------------------------------
# Branch reach
# ----------------------------------------------------------------------

def _words_range(bits: int) -> Tuple[int, int]:
    """Inclusive byte range of a signed ``bits``-wide field scaled by 4."""
    return (-(1 << (bits - 1)) * 4, ((1 << (bits - 1)) - 1) * 4)


#: Inclusive ``(min, max)`` byte delta (``target - place``) of every
#: label-relative form, keyed by the mnemonic :class:`Assembler` uses.
BRANCH_RANGES: Dict[str, Tuple[int, int]] = {
    "b": _words_range(26),                 # +/- 128 MiB
    "bl": _words_range(26),
    "b.cond": _words_range(19),            # +/- 1 MiB
    "cbz": _words_range(19),
    "cbnz": _words_range(19),
    "ldr (literal)": _words_range(19),
    "ldrsw (literal)": _words_range(19),
    "ldr (fp literal)": _words_range(19),
    "tbz": _words_range(14),               # +/- 32 KiB
    "tbnz": _words_range(14),
    "adr": (-(1 << 20), (1 << 20) - 1),    # +/- 1 MiB, byte granular
}
#: Byte range of the veneer forms (``b.<inverted> +8`` / ``b label``).
BRANCH_RANGES_FAR: Dict[str, Tuple[int, int]] = {
    what: (BRANCH_RANGES["b"][0] + 4, BRANCH_RANGES["b"][1] + 4)
    for what in ("b.cond", "cbz", "cbnz", "tbz", "tbnz")
}


def branch_range(what: str, far: bool = False) -> Tuple[int, int]:
    """Inclusive ``(min, max)`` byte delta a branch of kind ``what`` can encode."""
    table = BRANCH_RANGES_FAR if far else BRANCH_RANGES
    try:
        return table[what]
    except KeyError:
        raise ValueError(f"unknown branch kind {what!r}; expected one of {sorted(table)}") from None


def fits_branch(what: str, delta: int, far: bool = False) -> bool:
    """Whether ``delta`` bytes (``target - place``) fits the ``what`` encoding."""
    lo, hi = branch_range(what, far)
    return lo <= delta <= hi and (what == "adr" or delta % 4 == 0)


# ----------------------------------------------------------------------
# Immediates and offsets that need more than one instruction
# ----------------------------------------------------------------------

def materialise_imm(rd: int, value: int, is64: bool = True) -> List[int]:
    """Shortest sequence that writes ``value`` into ``Rd`` (1..4 words).

    Considers, and returns the shortest of:

    * ``orr Rd, ZR, #value`` when ``value`` is a bitmask immediate
      (``0x5555555555555555``, ``0xFF``, ``0xFFFFFFFF00000000``, ...);
    * for a 64-bit ``Rd`` holding a value that fits in 32 bits, the 32-bit
      MOVZ/MOVN chain (a W write zero-extends into Xd);
    * :func:`ain.backend.arm64.encoder.mov_imm`'s move-wide chain.

    Ties keep the move-wide form, so a value that already needs one word is
    encoded exactly as ``mov_imm`` encodes it.
    """
    best = enc.mov_imm(rd, value, is64)
    if len(best) == 1:
        return best
    masked = value & ((1 << (64 if is64 else 32)) - 1)
    if enc.encode_logical_imm(masked, is64) is not None and rd != enc.XZR:
        return [enc.orr_imm(rd, enc.XZR, masked, is64)]
    if is64 and masked >> 32 == 0:
        narrow = enc.mov_imm(rd, masked, False)
        if len(narrow) < len(best):
            return narrow
    return best


def addsub_imm_any(rd: int, rn: int, value: int, is64: bool = True, sub: bool = False) -> List[int]:
    """``Rd = Rn +/- value`` for ``|value| <= 0xFFFFFF``, in one or two instructions.

    ADD/SUB (immediate) encode a 12-bit immediate optionally shifted left by 12,
    so anything above 4095 needs the shifted and the unshifted halves.  A
    negative ``value`` flips ADD into SUB (and back).  Register 31 is SP here,
    as in :func:`ain.backend.arm64.encoder.add_imm`; keep ``value`` a multiple
    of 16 when ``rd`` is SP, because the intermediate value is architecturally
    visible.  Values beyond 24 bits must go through a scratch register
    (:func:`materialise_imm` + ``add_ext``).
    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"value must be an int, got {value!r}")
    if value < 0:
        value, sub = -value, not sub
    if value > 0xFFFFFF:
        raise ValueError(
            f"offset {value} does not fit add/sub (immediate) (max 0xFFFFFF); "
            "materialise it in a scratch register and use add_ext/sub_ext"
        )
    make = enc.sub_imm if sub else enc.add_imm
    lo, hi = value & 0xFFF, value >> 12
    if hi and lo:
        return [make(rd, rn, hi, True, is64), make(rd, rd, lo, False, is64)]
    if hi:
        return [make(rd, rn, hi, True, is64)]
    return [make(rd, rn, lo, False, is64)]


def fits_ldst_uimm(offset: int, size: int) -> bool:
    """Whether ``offset`` fits the scaled unsigned form (``0 .. 4095*size``, multiple of ``size``)."""
    return isinstance(offset, int) and not isinstance(offset, bool) and \
        0 <= offset <= 4095 * size and offset % size == 0


def fits_ldst_simm9(offset: int) -> bool:
    """Whether ``offset`` fits the unscaled LDUR/STUR form (``-256 .. 255``)."""
    return isinstance(offset, int) and not isinstance(offset, bool) and -256 <= offset <= 255


def fits_ldst_pair(offset: int, size: int) -> bool:
    """Whether ``offset`` fits LDP/STP's imm7 (``-64*size .. 63*size``, multiple of ``size``)."""
    return isinstance(offset, int) and not isinstance(offset, bool) and \
        -64 * size <= offset <= 63 * size and offset % size == 0


def _ldst_any(load: bool, fp: bool, rt: int, rn: int, offset: int, size: int) -> int:
    if fp:
        if size not in (4, 8):
            raise ValueError(f"FP load/store size must be 4 or 8, got {size!r}")
        is_double = size == 8
        scaled = enc.ldr_fp if load else enc.str_fp
        unscaled = enc.ldur_fp if load else enc.stur_fp
        if fits_ldst_uimm(offset, size):
            return scaled(rt, rn, offset, is_double)
        if fits_ldst_simm9(offset):
            return unscaled(rt, rn, offset, is_double)
    else:
        if fits_ldst_uimm(offset, size):
            return (enc.ldr_imm if load else enc.str_imm)(rt, rn, offset, size)
        if fits_ldst_simm9(offset):
            return (enc.ldur if load else enc.stur)(rt, rn, offset, size)
    raise ValueError(
        f"offset {offset} reaches neither the scaled form (0..{4095 * size} in steps of {size}) "
        "nor the unscaled form (-256..255); materialise it in a scratch register "
        "and use the register-offset form"
    )


def ldr_any(rt: int, rn: int, offset: int, size: int = 8) -> int:
    """LDR Rt, [Rn|SP, #offset] picking the scaled or the unscaled encoding.

    The scaled form takes ``0 .. 4095*size`` in steps of ``size``; everything
    else (negative frame offsets such as ``[x29, #-8]``, unaligned offsets) goes
    to LDUR, which reaches only ``-256 .. 255``.  A ``ValueError`` names both
    ranges when neither fits, instead of the caller having to know which of
    ``ldr_imm`` / ``ldur`` applies.
    """
    return _ldst_any(True, False, rt, rn, offset, size)


def str_any(rt: int, rn: int, offset: int, size: int = 8) -> int:
    """STR Rt, [Rn|SP, #offset]  (encoding chosen as for :func:`ldr_any`)."""
    return _ldst_any(False, False, rt, rn, offset, size)


def ldr_fp_any(rt: int, rn: int, offset: int, size: int = 8) -> int:
    """LDR Dt/St, [Rn|SP, #offset]  (encoding chosen as for :func:`ldr_any`)."""
    return _ldst_any(True, True, rt, rn, offset, size)


def str_fp_any(rt: int, rn: int, offset: int, size: int = 8) -> int:
    """STR Dt/St, [Rn|SP, #offset]  (encoding chosen as for :func:`ldr_any`)."""
    return _ldst_any(False, True, rt, rn, offset, size)


@dataclass(frozen=True)
class Fixup:
    """A patch request against an external symbol.

    Duck-type compatible with ``ain.backend.pe.Fixup`` (same five attributes),
    so the list can be handed to the linker directly.  ``section_index`` is
    the index of the section the assembler's output is placed in.

    The two classes deliberately keep different *positional* orders (this one
    starts at ``offset`` because an assembler knows its own section), so the
    fields are type-checked here: building one with the other's order puts a
    string where an int belongs (or the reverse) and is rejected instead of
    producing a plausible-looking wrong fixup.
    """

    offset: int
    kind: str
    symbol: str
    addend: int = 0
    section_index: int = 0

    def __post_init__(self) -> None:
        _check_fixup_fields(self.offset, self.kind, self.symbol, self.addend, self.section_index,
                            "ain.backend.arm64.asm.Fixup(offset, kind, symbol, addend, section_index)")


def _check_fixup_fields(offset: Any, kind: Any, symbol: Any, addend: Any, section_index: Any,
                        signature: str) -> None:
    def bad(what: str) -> None:
        raise ValueError(f"{what}; the field order is {signature}")

    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        bad(f"fixup offset must be a non-negative int, got {offset!r}")
    if not isinstance(section_index, int) or isinstance(section_index, bool) or section_index < 0:
        bad(f"fixup section_index must be a non-negative int, got {section_index!r}")
    if isinstance(kind, bool) or isinstance(kind, int):
        bad(f"fixup kind must not be an int, got {kind!r}")
    if not isinstance(symbol, str) or not symbol:
        bad(f"fixup symbol must be a non-empty str, got {symbol!r}")
    if not isinstance(addend, int) or isinstance(addend, bool):
        bad(f"fixup addend must be an int, got {addend!r}")


@dataclass(eq=False)
class Label:
    """A position in the output that may be referenced before it is bound.

    ``owner`` is the :class:`Assembler` the label belongs to.  It is set the
    first time the label is bound or referenced, and a later use by a *different*
    assembler is rejected: label deltas are computed inside one buffer, so a
    ``.rdata`` label branched to from ``.text`` would silently encode a branch to
    garbage.  Cross-section references must go through the ``*_sym`` fixups.
    """

    name: str
    offset: Optional[int] = None
    owner: Optional["Assembler"] = field(default=None, repr=False, compare=False)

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
    if word is None:
        raise ValueError(
            "instruction word must be an int in 0..0xFFFFFFFF, got None "
            "(fmov_imm / encode_fp_imm8 return None when the value is not encodable; "
            "test for it, or pass strict=True)"
        )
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
        :meth:`define_symbol` / :meth:`define_symbol_at`.
    fixups
        :class:`Fixup` records for the linker, in emission order.
    locations
        ``byte offset -> loc`` for every ``emit(..., loc=...)``; whatever the
        caller passes (a source span, a line number, an AST node) is kept as is,
        for listings and diagnostics.
    is_code
        ``True`` for a ``.text`` assembler (:meth:`align` pads with NOPs),
        ``False`` for a data assembler (:meth:`align` pads with zeros).  ``None``
        (the default) keeps the historical behaviour: NOP padding unless
        ``fill_nop=False`` is passed explicitly.
    """

    def __init__(self, section_index: int = 0, is_code: Optional[bool] = None) -> None:
        self._buf = bytearray()
        self.section_index = section_index
        self.is_code = is_code
        self.labels: Dict[str, int] = {}
        self.symbols_defined: Dict[str, int] = {}
        self.fixups: List[Fixup] = []
        self.locations: Dict[int, Any] = {}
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

    def emit(self, word: int, loc: Any = None) -> int:
        """Append one instruction word; return its byte offset.

        ``loc`` is an opaque source location recorded in :attr:`locations`.
        """
        if len(self._buf) % _WORD:
            raise ValueError("instruction stream is not 4-byte aligned; call align(4) first")
        data = _u32(word)
        off = len(self._buf)
        self._buf += data
        if loc is not None:
            self.locations[off] = loc
        return off

    def emit_words(self, words: Sequence[int], loc: Any = None) -> int:
        """Append several instruction words (e.g. from ``mov_imm``); return the first offset."""
        off = self.offset
        for w in words:
            self.emit(w, loc)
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

    def align(self, alignment: int, fill_nop: Optional[bool] = None) -> int:
        """Pad to a multiple of ``alignment`` bytes; return the new offset.

        Padding is NOP words when ``fill_nop`` is true and the padding is
        word-aligned (code), zero bytes otherwise (data).  ``fill_nop=None``
        (the default) follows :attr:`is_code`: NOPs for a code assembler, zeros
        for a data one, and -- when ``is_code`` was never set -- NOPs, which is
        what this method has always done.
        """
        if not isinstance(alignment, int) or alignment <= 0 or alignment & (alignment - 1):
            raise ValueError(f"alignment must be a positive power of two, got {alignment!r}")
        if fill_nop is None:
            fill_nop = True if self.is_code is None else self.is_code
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

    def _own(self, label: Label, what: str) -> Label:
        if not isinstance(label, Label):
            raise ValueError(f"{what}: expected a Label, got {label!r}")
        if label.owner is None:
            label.owner = self
        elif label.owner is not self:
            raise ValueError(
                f"{what}: label {label.name!r} belongs to another assembler "
                f"(section {label.owner.section_index}, not {self.section_index}); "
                "cross-section references must use the *_sym fixups"
            )
        return label

    def new_label(self, name: Optional[str] = None) -> Label:
        """Create an unbound label (auto-named ``.L<n>`` when ``name`` is None)."""
        if name is None:
            name = f".L{self._auto_labels}"
            self._auto_labels += 1
        return Label(name, None, self)

    def bind(self, label: Label) -> int:
        """Bind ``label`` to the current offset; return that offset."""
        self._own(label, "bind")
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
        if label is None:
            return self.define_symbol_at(name, len(self._buf))
        self._own(label, "define_symbol")
        if label.offset is None:
            raise ValueError(f"label {label.name!r} is not bound")
        return self.define_symbol_at(name, label.offset)

    def define_symbol_at(self, name: str, offset: int) -> int:
        """Export ``name`` at an arbitrary ``offset`` in this section.

        :meth:`define_symbol` can only name the current position or a bound
        label, which leaves no way to name a place inside a ``zero_fill`` tail or
        a spot computed after the fact.  ``offset`` may therefore be anywhere
        from 0 to the current end of the buffer *or beyond* -- the linker checks
        it against the section's VirtualSize.
        """
        if not name:
            raise ValueError("symbol name must not be empty")
        if name in self.symbols_defined:
            raise ValueError(f"symbol {name!r} already defined")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValueError(f"symbol offset must be a non-negative int, got {offset!r}")
        self.symbols_defined[name] = offset
        self.labels.setdefault(name, offset)
        return offset

    # ------------------------------------------------------------------
    # Label-relative instructions
    # ------------------------------------------------------------------

    def _ref(self, label: Label, unit: int, encode: Callable[[int], int], what: str) -> int:
        self._own(label, what)
        off = self.emit(encode(0))
        self._pending.append(_LabelRef(off, label, unit, encode, what))
        return off

    def reaches(self, what: str, label: Label, at: Optional[int] = None, far: bool = False) -> bool:
        """Whether a ``what`` branch emitted at ``at`` can *provably* reach ``label``.

        ``at`` defaults to the current offset.  An unbound label -- every forward
        branch -- is not provable and answers ``False``, so
        ``if a.reaches("b.cond", target): a.b_cond(c, target) else: a.b_cond_far(...)``
        is always safe, at the cost of one extra word per forward branch.
        """
        if not isinstance(label, Label):
            raise ValueError(f"reaches: expected a Label, got {label!r}")
        if label.offset is None or (label.owner is not None and label.owner is not self):
            return False
        place = self.offset if at is None else at
        return fits_branch(what, label.offset - place, far)

    def _maybe_far(self, what: str, label: Label, far: Optional[bool]) -> bool:
        if far is None:
            return not self.reaches(what, label)
        if not isinstance(far, bool):
            raise ValueError(f"far must be True, False or None, got {far!r}")
        return far

    def _veneer(self, label: Label, skip: int, what: str) -> int:
        """``<inverted test> +8`` followed by ``b label`` (the two-word far form)."""
        self._own(label, what)
        off = self.emit(skip)
        self.b(label)
        return off

    def b(self, label: Label) -> int:
        """B label  (+/- 128 MiB)."""
        return self._ref(label, _WORD, enc.b, "b")

    def bl(self, label: Label) -> int:
        """BL label  (+/- 128 MiB)."""
        return self._ref(label, _WORD, enc.bl, "bl")

    def b_cond(self, cond: Union[int, str], label: Label, far: Optional[bool] = False) -> int:
        """B.cond label  (+/- 1 MiB, or +/- 128 MiB with the two-word veneer).

        ``far=False`` (the default, and what this method has always done)
        forces the single B.cond; ``far=True`` forces the veneer
        (``b.<inverted cond> +8`` / ``b label``); ``far=None`` picks the short
        form only when :meth:`reaches` proves it fits -- exact for a backward
        branch, the veneer for a forward one.  Returns the offset of the first
        word either way.
        """
        if not self._maybe_far("b.cond", label, far):
            return self._ref(label, _WORD, lambda d: enc.b_cond(cond, d), "b.cond")
        return self._veneer(label, enc.b_cond(enc.invert_cond(cond), 2), "b.cond")

    def b_cond_far(self, cond: Union[int, str], label: Label) -> int:
        """``b.<inverted cond> +8`` / ``b label``  (+/- 128 MiB, two words)."""
        return self.b_cond(cond, label, True)

    def cbz(self, rt: int, label: Label, is64: bool = True, far: Optional[bool] = False) -> int:
        """CBZ Rt, label  (``far`` as for :meth:`b_cond`)."""
        if not self._maybe_far("cbz", label, far):
            return self._ref(label, _WORD, lambda d: enc.cbz(rt, d, is64), "cbz")
        return self._veneer(label, enc.cbnz(rt, 2, is64), "cbz")

    def cbz_far(self, rt: int, label: Label, is64: bool = True) -> int:
        """``cbnz Rt, +8`` / ``b label``  (+/- 128 MiB, two words)."""
        return self.cbz(rt, label, is64, True)

    def cbnz(self, rt: int, label: Label, is64: bool = True, far: Optional[bool] = False) -> int:
        """CBNZ Rt, label  (``far`` as for :meth:`b_cond`)."""
        if not self._maybe_far("cbnz", label, far):
            return self._ref(label, _WORD, lambda d: enc.cbnz(rt, d, is64), "cbnz")
        return self._veneer(label, enc.cbz(rt, 2, is64), "cbnz")

    def cbnz_far(self, rt: int, label: Label, is64: bool = True) -> int:
        """``cbz Rt, +8`` / ``b label``  (+/- 128 MiB, two words)."""
        return self.cbnz(rt, label, is64, True)

    def tbz(self, rt: int, bit: int, label: Label, far: Optional[bool] = False) -> int:
        """TBZ Rt, #bit, label  (only +/- 32 KiB; ``far`` as for :meth:`b_cond`)."""
        if not self._maybe_far("tbz", label, far):
            return self._ref(label, _WORD, lambda d: enc.tbz(rt, bit, d), "tbz")
        return self._veneer(label, enc.tbnz(rt, bit, 2), "tbz")

    def tbz_far(self, rt: int, bit: int, label: Label) -> int:
        """``tbnz Rt, #bit, +8`` / ``b label``  (+/- 128 MiB, two words)."""
        return self.tbz(rt, bit, label, True)

    def tbnz(self, rt: int, bit: int, label: Label, far: Optional[bool] = False) -> int:
        """TBNZ Rt, #bit, label  (only +/- 32 KiB; ``far`` as for :meth:`b_cond`)."""
        if not self._maybe_far("tbnz", label, far):
            return self._ref(label, _WORD, lambda d: enc.tbnz(rt, bit, d), "tbnz")
        return self._veneer(label, enc.tbz(rt, bit, 2), "tbnz")

    def tbnz_far(self, rt: int, bit: int, label: Label) -> int:
        """``tbz Rt, #bit, +8`` / ``b label``  (+/- 128 MiB, two words)."""
        return self.tbnz(rt, bit, label, True)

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
        """ADD Xd, Xn, #:lo12:symbol+addend  (LO12 fixup; always the 64-bit ADD)."""
        return self._fixup(self.emit(enc.add_imm(rd, rn, 0, False, True)), FIXUP_LO12, symbol, addend)

    def _lo12_ldst_addend(self, symbol: str, size: int, addend: int) -> None:
        if addend % size:
            raise ValueError(
                f"addend {addend} of {symbol!r} is not a multiple of the {size}-byte access size; "
                "the :lo12: immediate is scaled by the access size, so the linker cannot encode it "
                "(did a size land in the addend slot, or the other way round?)"
            )

    def ldr_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """LDR Rt, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup).

        Mind the argument order: ``size`` comes *before* ``addend`` here, while
        :meth:`add_lo12_sym` has no ``size`` at all, so ``ldr_lo12_sym(0, 1,
        "sym", 4)`` is a **W** load of ``sym+0``, not an X load of ``sym+4``.
        Spell them out (``size=``/``addend=``) when in doubt; an ``addend`` that
        the access size cannot scale is rejected.
        """
        self._lo12_ldst_addend(symbol, size, addend)
        return self._fixup(self.emit(enc.ldr_imm(rt, rn, 0, size)), fixup_lo12_ldr(size), symbol, addend)

    def str_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """STR Rt, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup; order as for :meth:`ldr_lo12_sym`)."""
        self._lo12_ldst_addend(symbol, size, addend)
        return self._fixup(self.emit(enc.str_imm(rt, rn, 0, size)), fixup_lo12_ldr(size), symbol, addend)

    def ldr_fp_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """LDR Dt / St, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup, size 8 or 4)."""
        if size not in (4, 8):
            raise ValueError(f"FP load size must be 4 or 8, got {size!r}")
        self._lo12_ldst_addend(symbol, size, addend)
        return self._fixup(self.emit(enc.ldr_fp(rt, rn, 0, size == 8)), fixup_lo12_ldr(size), symbol, addend)

    def str_fp_lo12_sym(self, rt: int, rn: int, symbol: str, size: int = 8, addend: int = 0) -> int:
        """STR Dt / St, [Xn, #:lo12:symbol+addend]  (LO12_LDR_<size> fixup, size 8 or 4)."""
        if size not in (4, 8):
            raise ValueError(f"FP store size must be 4 or 8, got {size!r}")
        self._lo12_ldst_addend(symbol, size, addend)
        return self._fixup(self.emit(enc.str_fp(rt, rn, 0, size == 8)), fixup_lo12_ldr(size), symbol, addend)

    def bl_sym(self, symbol: str, addend: int = 0) -> int:
        """BL symbol+addend  (BRANCH26 fixup, +/- 128 MiB)."""
        return self._fixup(self.emit(enc.bl(0)), FIXUP_BRANCH26, symbol, addend)

    def b_sym(self, symbol: str, addend: int = 0) -> int:
        """B symbol+addend  (BRANCH26 fixup, +/- 128 MiB)."""
        return self._fixup(self.emit(enc.b(0)), FIXUP_BRANCH26, symbol, addend)

    def adrp_add_sym(self, rd: int, symbol: str, addend: int = 0) -> int:
        """ADRP Xd, symbol / ADD Xd, Xd, :lo12:symbol -- the address of ``symbol+addend``.

        Returns the offset of the ADRP.  This is the only way code may take the
        address of anything: it is PC-relative and needs no relocation.
        """
        off = self.adrp_sym(rd, symbol, addend)
        self.add_lo12_sym(rd, rd, symbol, addend)
        return off

    def call_import(self, func: str, scratch: int = enc.IP0) -> int:
        """Call the imported function ``func`` through its IAT slot.

        Emits the three-instruction idiom every import call needs::

            adrp  Xs, __imp_<func>
            ldr   Xs, [Xs, #:lo12:__imp_<func>]
            blr   Xs

        ``scratch`` defaults to IP0 (x16), the intra-procedure-call scratch
        register, which the AAPCS64 lets a call sequence clobber.  Returns the
        offset of the ``blr`` (the return address is that offset + 4).
        """
        if scratch in (enc.SP, enc.LR):
            raise ValueError("call_import scratch register must not be SP or LR")
        imp = IMPORT_SYMBOL_PREFIX + func
        self.adrp_sym(scratch, imp)
        self.ldr_lo12_sym(scratch, scratch, imp, 8)
        return self.emit(enc.blr(scratch))

    # ------------------------------------------------------------------
    # Absolute and self-relative pointers in data
    # ------------------------------------------------------------------

    def emit_abs64_sym(self, symbol: str, addend: int = 0, aligned: bool = True) -> int:
        """Emit an 8-byte absolute pointer to ``symbol+addend``; return its offset.

        The slot is left zero and a :data:`FIXUP_DIR64` fixup is recorded.  The
        **linker** resolves it (``ain.backend.pe.link`` stores ``ImageBase +
        RVA`` and adds an ``IMAGE_REL_BASED_DIR64`` base relocation, so the
        loader corrects the pointer wherever the image lands); :func:`apply_fixup`
        never sees it.  This is the only supported way to put the address of a
        global, a function or a string into data -- vtables, function-pointer and
        jump tables, string tables, a global initialised with another global's
        address.

        The offset must be 8-byte aligned (call ``align(8, fill_nop=False)``
        first); pass ``aligned=False`` only for a deliberately packed structure.
        Code must never contain one of these: it is PC-relative by construction
        (:meth:`adrp_add_sym`).
        """
        if aligned and len(self._buf) % 8:
            raise ValueError(
                f"an absolute 64-bit pointer must be 8-byte aligned, but the buffer is at "
                f"{len(self._buf):#x}; call align(8, fill_nop=False) first "
                "(or pass aligned=False for a packed layout)"
            )
        return self._fixup(self.emit_u64(0), FIXUP_DIR64, symbol, addend)

    #: Historical spelling of :meth:`emit_abs64_sym`.
    emit_u64_sym = emit_abs64_sym

    def emit_rel32_sym(self, symbol: str, addend: int = 0) -> int:
        """Emit a 4-byte *self-relative* pointer (``target - here``); return its offset.

        A :data:`FIXUP_REL32` fixup, applied by :func:`apply_fixup`.  Unlike
        :meth:`emit_abs64_sym` this needs no base relocation and half the space,
        which makes it the better choice for a jump table whose entries are all
        within +/- 2 GiB of the table (always true inside one image).
        """
        if len(self._buf) % 4:
            raise ValueError(
                f"a 32-bit self-relative pointer must be 4-byte aligned, but the buffer is at "
                f"{len(self._buf):#x}; call align(4, fill_nop=False) first"
            )
        return self._fixup(self.emit_u32(0), FIXUP_REL32, symbol, addend)

    # ------------------------------------------------------------------
    # Output
    # ------------------------------------------------------------------

    def resolve_labels(self) -> None:
        """Patch every label reference (all labels must be bound).

        Raises :class:`BranchRangeError` (a ``ValueError``) when a target is out
        of the encoding's reach; see the module docstring for how to avoid
        getting here.
        """
        for ref in self._pending:
            if ref.label.offset is None:
                raise BranchRangeError(
                    f"{ref.what} at {ref.offset:#x} refers to unbound label {ref.label.name!r}",
                    what=ref.what, offset=ref.offset, label=ref.label.name,
                )
            delta = ref.label.offset - ref.offset
            if delta % ref.unit:
                raise BranchRangeError(
                    f"{ref.what} at {ref.offset:#x}: label {ref.label.name!r} at "
                    f"{ref.label.offset:#x} is not {ref.unit}-byte aligned",
                    what=ref.what, offset=ref.offset, label=ref.label.name,
                    target=ref.label.offset, delta=delta,
                )
            try:
                word = ref.encode(delta // ref.unit)
            except ValueError as exc:
                raise BranchRangeError(
                    f"{ref.what} at {ref.offset:#x} -> {ref.label.name!r}: {exc}",
                    what=ref.what, offset=ref.offset, label=ref.label.name,
                    target=ref.label.offset, delta=delta,
                ) from None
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


def _ldst_access_size(word: int) -> int:
    """Access size in bytes of a load/store (unsigned immediate) word.

    Arm ARM: ``scale = UInt(opc<1>:size)`` for the SIMD&FP forms and ``size``
    for the integer ones, so a Q access is ``size == 00`` with ``opc<1> == 1``.
    """
    size_code = (word >> 30) & 0b11
    v_bit = (word >> 26) & 1
    opc = (word >> 22) & 0b11
    if v_bit:
        return 1 << ((((opc >> 1) & 1) << 2) | size_code)
    return 1 << size_code


def apply_fixup(code: bytearray, fixup: Fixup, place_rva: int, target_rva: int) -> int:
    """Patch the instruction at ``fixup.offset`` in ``code`` in place.

    ``place_rva`` is the RVA of the patched instruction and ``target_rva`` the
    final target address (the linker has already added ``fixup.addend``).
    Returns the patched word.  Raises ``ValueError`` for out-of-range or
    misaligned targets, for a fixup whose kind does not match the instruction it
    sits on, and for unknown fixup kinds.
    """
    kind = fixup.kind
    off = fixup.offset
    if kind in LINKER_RESOLVED_KINDS:
        raise ValueError(
            f"{kind} fixup for {fixup.symbol!r} at {off:#x} is resolved by the linker, not the backend: "
            "ain.backend.pe.link stores ImageBase + RVA itself and emits the base relocation "
            "(apply_fixup must never be called for it)"
        )
    if off % _WORD or not 0 <= off <= len(code) - _WORD:
        raise ValueError(f"fixup offset {off:#x} is not a valid instruction position")
    word = int.from_bytes(code[off:off + _WORD], "little")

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
        # sf = 1, op = 0, S = 0, opcode 100010, sh = 0 -- bits 31..22 of ADD Xd, Xn, #imm12.
        # A W-form ADD would truncate the pointer to 32 bits (fatal under
        # HIGH_ENTROPY_VA) and sh = 1 would shift the low 12 bits up by 12.
        if (word & 0xFFC00000) != 0x91000000:
            raise ValueError(
                f"LO12 fixup at {off:#x} does not target a 64-bit unshifted ADD (immediate) "
                f"(word {word:#010x})"
            )
        word = (word & ~(0xFFF << 10)) | ((target_rva & 0xFFF) << 10)

    elif isinstance(kind, str) and kind.startswith("LO12_LDR_"):
        try:
            size = int(kind[len("LO12_LDR_"):])
        except ValueError:
            raise ValueError(f"unknown fixup kind {kind!r}") from None
        if size not in (1, 2, 4, 8, 16):
            raise ValueError(f"unknown fixup kind {kind!r}")
        if (word & 0x3B000000) != 0x39000000:  # load/store register (unsigned immediate)
            raise ValueError(f"{kind} fixup at {off:#x} does not target an unsigned-offset load/store (word {word:#010x})")
        actual = _ldst_access_size(word)
        if actual != size:
            raise ValueError(
                f"{kind} fixup at {off:#x} sits on a {actual}-byte load/store (word {word:#010x}); "
                "the :lo12: immediate is scaled by the instruction's own access size, so the sizes must agree"
            )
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

    elif kind == FIXUP_REL32:
        delta = target_rva - place_rva
        if not _fits_signed(delta, 32):
            raise ValueError(f"REL32 fixup for {fixup.symbol!r}: delta {delta} does not fit 32 bits")
        word = delta & 0xFFFFFFFF

    else:
        raise ValueError(f"unknown fixup kind {kind!r}")

    code[off:off + _WORD] = word.to_bytes(_WORD, "little")
    return word
