"""AArch64 (A64, ARMv8.0-A) instruction encoder for the Ain stage-0 compiler.

Every public encoder function returns exactly one 32-bit instruction word as a
Python ``int`` in ``0 .. 0xFFFFFFFF``.  Words must be stored little-endian in
memory; :mod:`ain.backend.arm64.asm` does that.  ``ValueError`` is raised for
operands that cannot be encoded (out-of-range immediates, misaligned offsets,
bad register numbers, constrained-unpredictable register combinations).

Conventions shared with the (independently written) decoder:

* Register numbers are ``0..31``.  ``31`` means **SP** for add/sub-immediate,
  add/sub-extended-register and load/store base registers, and **XZR/WZR**
  for every other data-processing use.  Register width is selected with
  ``is64`` (``True`` = X register, ``False`` = W register).
* FP/SIMD scalar registers are ``0..31``; ``is_double`` selects D (64-bit)
  versus S (32-bit).
* Branch offsets are given in **instruction words** (bytes / 4), signed,
  relative to the address of the branch instruction itself.  ``adr`` takes a
  byte delta, ``adrp`` a 4 KiB page delta.

Bit numbering follows the Arm Architecture Reference Manual (Arm ARM): bit 31
is the most significant bit of the word.  Every encoding-class docstring
lists its fields from bit 31 down to bit 0 with the bit range of each field.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple, Union

# ---------------------------------------------------------------------------
# Register numbers
# ---------------------------------------------------------------------------

X0, X1, X2, X3, X4, X5, X6, X7 = 0, 1, 2, 3, 4, 5, 6, 7
X8, X9, X10, X11, X12, X13, X14, X15 = 8, 9, 10, 11, 12, 13, 14, 15
X16, X17, X18, X19, X20, X21, X22, X23 = 16, 17, 18, 19, 20, 21, 22, 23
X24, X25, X26, X27, X28, X29, X30 = 24, 25, 26, 27, 28, 29, 30

W0, W1, W2, W3, W4, W5, W6, W7 = 0, 1, 2, 3, 4, 5, 6, 7
W8, W9, W10, W11, W12, W13, W14, W15 = 8, 9, 10, 11, 12, 13, 14, 15
W16, W17, W18, W19, W20, W21, W22, W23 = 16, 17, 18, 19, 20, 21, 22, 23
W24, W25, W26, W27, W28, W29, W30 = 24, 25, 26, 27, 28, 29, 30

D0, D1, D2, D3, D4, D5, D6, D7 = 0, 1, 2, 3, 4, 5, 6, 7
D8, D9, D10, D11, D12, D13, D14, D15 = 8, 9, 10, 11, 12, 13, 14, 15
D16, D17, D18, D19, D20, D21, D22, D23 = 16, 17, 18, 19, 20, 21, 22, 23
D24, D25, D26, D27, D28, D29, D30, D31 = 24, 25, 26, 27, 28, 29, 30, 31

XZR = 31  #: zero register in data-processing contexts
WZR = 31
SP = 31  #: stack pointer in add/sub-immediate and load/store-base contexts
WSP = 31
FP = 29  #: frame pointer (x29)
LR = 30  #: link register (x30)
IP0 = 16  #: intra-procedure-call scratch register (x16)
IP1 = 17  #: intra-procedure-call scratch register (x17)
PR = 18  #: platform register (x18; TEB pointer on Windows)

# ---------------------------------------------------------------------------
# Condition codes
# ---------------------------------------------------------------------------

EQ = 0  #: equal                      Z == 1
NE = 1  #: not equal                  Z == 0
CS = 2  #: carry set / unsigned >=    C == 1
HS = 2
CC = 3  #: carry clear / unsigned <   C == 0
LO = 3
MI = 4  #: minus / negative           N == 1
PL = 5  #: plus / positive or zero    N == 0
VS = 6  #: overflow                   V == 1
VC = 7  #: no overflow                V == 0
HI = 8  #: unsigned >                 C == 1 && Z == 0
LS = 9  #: unsigned <=                !(C == 1 && Z == 0)
GE = 10  #: signed >=                 N == V
LT = 11  #: signed <                  N != V
GT = 12  #: signed >                  Z == 0 && N == V
LE = 13  #: signed <=                 !(Z == 0 && N == V)
AL = 14  #: always
NV = 15  #: always (encoding of "never"; behaves as AL in A64)

COND_NAMES: Tuple[str, ...] = (
    "eq", "ne", "cs", "cc", "mi", "pl", "vs", "vc",
    "hi", "ls", "ge", "lt", "gt", "le", "al", "nv",
)
COND_CODES: Dict[str, int] = {name: code for code, name in enumerate(COND_NAMES)}
COND_CODES["hs"] = CS
COND_CODES["lo"] = CC


def invert_cond(cond: Union[int, str]) -> int:
    """Return the condition that holds exactly when ``cond`` does not.

    A64 conditions come in pairs that differ only in bit 0 (EQ/NE, CS/CC,
    MI/PL, VS/VC, HI/LS, GE/LT, GT/LE), so inversion is ``cond ^ 1``.
    AL and NV have no inverse and raise ``ValueError``.
    """
    c = _cond(cond)
    if c >= AL:
        raise ValueError("condition AL/NV cannot be inverted")
    return c ^ 1


# ---------------------------------------------------------------------------
# Shift / extend option codes
# ---------------------------------------------------------------------------

LSL = 0
LSR = 1
ASR = 2
ROR = 3

_SHIFT_CODES: Dict[str, int] = {"LSL": 0, "LSR": 1, "ASR": 2, "ROR": 3}

#: ``option`` field of the register-offset load/store encodings.
_LDST_EXTEND_CODES: Dict[str, int] = {"UXTW": 0b010, "LSL": 0b011, "SXTW": 0b110, "SXTX": 0b111}

#: ``option`` field of the add/sub (extended register) encodings.
_ADDSUB_EXTEND_CODES: Dict[str, int] = {
    "UXTB": 0b000, "UXTH": 0b001, "UXTW": 0b010, "UXTX": 0b011, "LSL": 0b011,
    "SXTB": 0b100, "SXTH": 0b101, "SXTW": 0b110, "SXTX": 0b111,
}

#: Barrier ``CRm`` option codes for DMB/DSB.
BARRIER_OPTIONS: Dict[str, int] = {
    "OSHLD": 0b0001, "OSHST": 0b0010, "OSH": 0b0011,
    "NSHLD": 0b0101, "NSHST": 0b0110, "NSH": 0b0111,
    "ISHLD": 0b1001, "ISHST": 0b1010, "ISH": 0b1011,
    "LD": 0b1101, "ST": 0b1110, "SY": 0b1111,
}

MASK32 = 0xFFFFFFFF
MASK64 = 0xFFFFFFFFFFFFFFFF


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _reg(r: int, name: str = "register") -> int:
    if not _is_int(r) or not 0 <= r <= 31:
        raise ValueError(f"{name} must be an integer in 0..31, got {r!r}")
    return r


def _ufield(value: int, bits: int, name: str) -> int:
    """Validate an unsigned ``bits``-wide field."""
    if not _is_int(value):
        raise ValueError(f"{name} must be an int, got {value!r}")
    if not 0 <= value < (1 << bits):
        raise ValueError(f"{name}={value} out of range 0..{(1 << bits) - 1}")
    return value


def _sfield(value: int, bits: int, name: str) -> int:
    """Validate a signed ``bits``-wide field and return its two's-complement bits."""
    if not _is_int(value):
        raise ValueError(f"{name} must be an int, got {value!r}")
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    if not lo <= value <= hi:
        raise ValueError(f"{name}={value} out of range {lo}..{hi}")
    return value & ((1 << bits) - 1)


def _flag(value: object, name: str) -> bool:
    """Validate a boolean flag argument (``True``/``False``; ``0``/``1`` accepted).

    A flag selects an *encoding* -- register width, a shift, offset scaling --
    so a non-boolean value in a flag position is almost always an argument that
    landed in the wrong slot, and used to be swallowed by a plain truth test:
    ``ldr_reg(rt, rn, rm, 8, "LSL")`` (the extend string in the ``scaled`` slot)
    silently scaled the offset, ``stp(rt, rt2, rn, 16, "pre", 8)`` (a size in
    the ``is64`` slot) silently encoded the 64-bit form.  Both now raise, in the
    spirit of the ``ldr_imm(size=4, is64=True)`` contradiction check.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise ValueError(
        f"{name} must be a bool, got {value!r}; it selects an encoding, not a value "
        "(a misplaced positional argument?)"
    )


def _alias_flag(value: bool, alias: Optional[bool], name: str, alias_name: str, default: bool) -> bool:
    """Resolve a flag that may also be given through a keyword-only alias.

    Trailing flags are positional for backwards compatibility and their order is
    not the same in every function (``fcvtzs(..., is64_dst, is_double)`` versus
    ``scvtf(..., is_double, is64_src)``), so each such flag also has a
    keyword-only alias with one canonical spelling.  The alias wins when given.
    A contradiction that can be *proved* -- the positional flag differs from its
    own default, so it was passed explicitly, and the alias says the opposite --
    is rejected rather than silently resolved.
    """
    flag = _flag(value, name)
    if alias is None:
        return flag
    resolved = _flag(alias, alias_name)
    if flag != resolved and flag != default:
        raise ValueError(f"{name}={value!r} contradicts {alias_name}={alias!r}")
    return resolved


def _sf(is64: bool) -> int:
    return 1 if _flag(is64, "is64") else 0


def _bits(is64: bool) -> int:
    return 64 if _flag(is64, "is64") else 32


def _cond(cond: Union[int, str]) -> int:
    if isinstance(cond, str):
        try:
            return COND_CODES[cond.lower()]
        except KeyError:
            raise ValueError(f"unknown condition {cond!r}") from None
    return _ufield(cond, 4, "cond")


def _shift_code(shift_type: Union[int, str]) -> int:
    if isinstance(shift_type, str):
        try:
            return _SHIFT_CODES[shift_type.upper()]
        except KeyError:
            raise ValueError(f"unknown shift type {shift_type!r}") from None
    return _ufield(shift_type, 2, "shift_type")


def _size_code(size: int) -> int:
    """Map an access size in bytes to the 2-bit ``size`` field of loads/stores."""
    try:
        return {1: 0, 2: 1, 4: 2, 8: 3}[size]
    except (KeyError, TypeError):
        raise ValueError(f"size must be 1, 2, 4 or 8 bytes, got {size!r}") from None


def _fp_size_code(is_double: bool) -> int:
    return 3 if _flag(is_double, "is_double") else 2


def _fp_type(is_double: bool) -> int:
    """``type`` field of the scalar FP data-processing classes (00 = S, 01 = D)."""
    return 1 if _flag(is_double, "is_double") else 0


# ---------------------------------------------------------------------------
# Data processing -- immediate
# ---------------------------------------------------------------------------

def _movewide(opc: int, rd: int, imm16: int, shift: int, is64: bool) -> int:
    """Move wide (immediate).

    ``sf | opc | 1 0 0 1 0 1 | hw | imm16 | Rd``
    ``31 | 30-29 | 28-23 | 22-21 | 20-5 | 4-0``

    opc: 00 = MOVN, 10 = MOVZ, 11 = MOVK.  hw = shift / 16 and for W
    registers hw must be 0 or 1.
    """
    if shift not in (0, 16, 32, 48):
        raise ValueError(f"move-wide shift must be 0, 16, 32 or 48, got {shift!r}")
    if not is64 and shift > 16:
        raise ValueError("32-bit move-wide shift must be 0 or 16")
    return (
        (_sf(is64) << 31)
        | (opc << 29)
        | (0b100101 << 23)
        | ((shift // 16) << 21)
        | (_ufield(imm16, 16, "imm16") << 5)
        | _reg(rd, "rd")
    )


def movz(rd: int, imm16: int, shift: int = 0, is64: bool = True) -> int:
    """MOVZ Rd, #imm16, LSL #shift  --  Rd = imm16 << shift."""
    return _movewide(0b10, rd, imm16, shift, is64)


def movn(rd: int, imm16: int, shift: int = 0, is64: bool = True) -> int:
    """MOVN Rd, #imm16, LSL #shift  --  Rd = ~(imm16 << shift)."""
    return _movewide(0b00, rd, imm16, shift, is64)


def movk(rd: int, imm16: int, shift: int = 0, is64: bool = True) -> int:
    """MOVK Rd, #imm16, LSL #shift  --  replace 16 bits of Rd, keep the rest."""
    return _movewide(0b11, rd, imm16, shift, is64)


def mov_imm(rd: int, value: int, is64: bool = True) -> List[int]:
    """Materialise an arbitrary integer with the shortest MOVZ/MOVN + MOVK sequence.

    ``value`` may be given signed or unsigned; it is reduced modulo 2**64 (or
    2**32 for W registers).  The sequence starts with MOVZ when at least as
    many 16-bit chunks are ``0x0000`` as are ``0xFFFF``, otherwise with MOVN,
    and one MOVK follows for every remaining chunk that the first instruction
    did not already produce.

    This is the shortest *move-wide* sequence, which is not always the shortest
    sequence: ``0x5555555555555555`` needs four MOVZ/MOVK words but is one
    ``orr x0, xzr, #0x5555555555555555``, and a value that fits in 32 bits can
    be cheaper written to Wd (a W write zero-extends into Xd).
    :func:`ain.backend.arm64.asm.materialise_imm` picks the shortest of the
    three; use it when code size matters and the instruction class does not.
    """
    _reg(rd, "rd")
    if not _is_int(value):
        raise ValueError(f"value must be an int, got {value!r}")
    bits = _bits(is64)
    mask = (1 << bits) - 1
    if not -(1 << (bits - 1)) <= value <= mask:
        raise ValueError(f"value {value:#x} does not fit in {bits} bits")
    v = value & mask
    nchunks = bits // 16
    chunks = [(v >> (16 * i)) & 0xFFFF for i in range(nchunks)]
    zeros = chunks.count(0x0000)
    ones = chunks.count(0xFFFF)
    words: List[int] = []
    if zeros >= ones:
        if zeros == nchunks:
            return [movz(rd, 0, 0, is64)]
        for i, chunk in enumerate(chunks):
            if chunk == 0:
                continue
            if not words:
                words.append(movz(rd, chunk, 16 * i, is64))
            else:
                words.append(movk(rd, chunk, 16 * i, is64))
    else:
        if ones == nchunks:
            return [movn(rd, 0, 0, is64)]
        for i, chunk in enumerate(chunks):
            if chunk == 0xFFFF:
                continue
            if not words:
                words.append(movn(rd, (~chunk) & 0xFFFF, 16 * i, is64))
            else:
                words.append(movk(rd, chunk, 16 * i, is64))
    return words


def _addsub_imm(op: int, s_flag: int, rd: int, rn: int, imm12: int, shift12: bool, is64: bool) -> int:
    """Add/subtract (immediate).  Rn and Rd = 31 mean SP.

    ``sf | op | S | 1 0 0 0 1 0 | sh | imm12 | Rn | Rd``
    ``31 | 30 | 29 | 28-23 | 22 | 21-10 | 9-5 | 4-0``

    op: 0 = ADD, 1 = SUB.  S: set flags.  sh = 1 shifts imm12 left by 12.
    """
    return (
        (_sf(is64) << 31)
        | (op << 30)
        | (s_flag << 29)
        | (0b100010 << 23)
        | ((1 if _flag(shift12, "shift12") else 0) << 22)
        | (_ufield(imm12, 12, "imm12") << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def add_imm(rd: int, rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
            lsl12: Optional[bool] = None) -> int:
    """ADD Rd|SP, Rn|SP, #imm12 {, LSL #12}.

    ``shift12`` may also be spelled ``lsl12=`` (keyword-only), which is what the
    fourth positional argument means: ``add_imm(0, 1, 5, True)`` is
    ``add x0, x1, #5, lsl #12`` and NOT ``add x0, x1, #5`` with a 64-bit
    register -- write ``add_imm(0, 1, 5, lsl12=True)`` or ``is64=`` when that is
    what you mean.  Offsets wider than 12 bits need two instructions; see
    :func:`ain.backend.arm64.asm.addsub_imm_any`.
    """
    return _addsub_imm(0, 0, rd, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def adds_imm(rd: int, rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
             lsl12: Optional[bool] = None) -> int:
    """ADDS Rd, Rn|SP, #imm12 {, LSL #12}  (Rd = 31 is ZR; ``lsl12`` as for :func:`add_imm`)."""
    return _addsub_imm(0, 1, rd, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def sub_imm(rd: int, rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
            lsl12: Optional[bool] = None) -> int:
    """SUB Rd|SP, Rn|SP, #imm12 {, LSL #12}  (``lsl12`` as for :func:`add_imm`)."""
    return _addsub_imm(1, 0, rd, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def subs_imm(rd: int, rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
             lsl12: Optional[bool] = None) -> int:
    """SUBS Rd, Rn|SP, #imm12 {, LSL #12}  (Rd = 31 is ZR; ``lsl12`` as for :func:`add_imm`)."""
    return _addsub_imm(1, 1, rd, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def cmp_imm(rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
            lsl12: Optional[bool] = None) -> int:
    """CMP Rn|SP, #imm12  ==  SUBS ZR, Rn, #imm12  (``lsl12`` as for :func:`add_imm`)."""
    return subs_imm(XZR, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def cmn_imm(rn: int, imm12: int, shift12: bool = False, is64: bool = True, *,
            lsl12: Optional[bool] = None) -> int:
    """CMN Rn|SP, #imm12  ==  ADDS ZR, Rn, #imm12  (``lsl12`` as for :func:`add_imm`)."""
    return adds_imm(XZR, rn, imm12, _alias_flag(shift12, lsl12, "shift12", "lsl12", False), is64)


def mov_sp(rd: int, rn: int, is64: bool = True) -> int:
    """MOV Rd|SP, Rn|SP  ==  ADD Rd, Rn, #0.  Use this to move to/from SP."""
    return add_imm(rd, rn, 0, False, is64)


def encode_logical_imm(value: int, is64: bool = True) -> Optional[Tuple[int, int, int]]:
    """Encode ``value`` as an A64 bitmask immediate ``(N, immr, imms)``.

    A bitmask immediate is a pattern of ``ones`` consecutive one-bits
    (``1 <= ones < esize``) rotated right by ``immr`` inside an element of
    ``esize`` bits (2, 4, 8, 16, 32 or 64) and replicated across the register.
    ``imms`` encodes both ``esize`` and ``ones - 1``::

        esize  N  imms
        64     1  0xxxxx  (6-bit ones-1)
        32     0  0xxxxx
        16     0  10xxxx
        8      0  110xxx
        4      0  1110xx
        2      0  11110x

    Returns ``None`` when ``value`` is not encodable (in particular 0 and
    all-ones are never encodable).  Negative values are taken modulo 2**64
    (or 2**32 for W registers).
    """
    if not _is_int(value):
        raise ValueError(f"value must be an int, got {value!r}")
    bits = _bits(is64)
    full = (1 << bits) - 1
    if not -(1 << (bits - 1)) <= value <= full:
        return None
    v = value & full
    if v == 0 or v == full:
        return None
    # Smallest element size at which the value is a pure repetition.
    size = bits
    while size > 2:
        half = size >> 1
        m = (1 << half) - 1
        if (v & m) != ((v >> half) & m):
            break
        size = half
    emask = (1 << size) - 1
    elem = v & emask
    ones = bin(elem).count("1")
    base = (1 << ones) - 1
    immr = -1
    for r in range(size):
        rotated = ((base >> r) | (base << (size - r))) & emask
        if rotated == elem:
            immr = r
            break
    if immr < 0:
        return None
    imms = ((~((size << 1) - 1)) & 0x3F) | (ones - 1)
    n_bit = 1 if size == 64 else 0
    return (n_bit, immr, imms)


def _logical_imm(opc: int, rd: int, rn: int, value: int, is64: bool) -> int:
    """Logical (immediate).  Rd = 31 means SP for AND/ORR/EOR, ZR for ANDS.

    ``sf | opc | 1 0 0 1 0 0 | N | immr | imms | Rn | Rd``
    ``31 | 30-29 | 28-23 | 22 | 21-16 | 15-10 | 9-5 | 4-0``

    opc: 00 = AND, 01 = ORR, 10 = EOR, 11 = ANDS.  N must be 0 for W registers.
    """
    encoded = encode_logical_imm(value, is64)
    if encoded is None:
        raise ValueError(f"{value:#x} is not encodable as a {_bits(is64)}-bit logical immediate")
    n_bit, immr, imms = encoded
    return (
        (_sf(is64) << 31)
        | (opc << 29)
        | (0b100100 << 23)
        | (n_bit << 22)
        | (immr << 16)
        | (imms << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def and_imm(rd: int, rn: int, value: int, is64: bool = True) -> int:
    """AND Rd|SP, Rn, #bitmask."""
    return _logical_imm(0b00, rd, rn, value, is64)


def orr_imm(rd: int, rn: int, value: int, is64: bool = True) -> int:
    """ORR Rd|SP, Rn, #bitmask."""
    return _logical_imm(0b01, rd, rn, value, is64)


def eor_imm(rd: int, rn: int, value: int, is64: bool = True) -> int:
    """EOR Rd|SP, Rn, #bitmask."""
    return _logical_imm(0b10, rd, rn, value, is64)


def ands_imm(rd: int, rn: int, value: int, is64: bool = True) -> int:
    """ANDS Rd, Rn, #bitmask  (Rd = 31 is ZR)."""
    return _logical_imm(0b11, rd, rn, value, is64)


def tst_imm(rn: int, value: int, is64: bool = True) -> int:
    """TST Rn, #bitmask  ==  ANDS ZR, Rn, #bitmask."""
    return ands_imm(XZR, rn, value, is64)


def _bitfield(opc: int, rd: int, rn: int, immr: int, imms: int, is64: bool) -> int:
    """Bitfield.

    ``sf | opc | 1 0 0 1 1 0 | N | immr | imms | Rn | Rd``
    ``31 | 30-29 | 28-23 | 22 | 21-16 | 15-10 | 9-5 | 4-0``

    opc: 00 = SBFM, 01 = BFM, 10 = UBFM.  N must equal sf; immr and imms
    must be below the register width.
    """
    bits = _bits(is64)
    if not _is_int(immr) or not 0 <= immr < bits:
        raise ValueError(f"immr={immr!r} out of range 0..{bits - 1}")
    if not _is_int(imms) or not 0 <= imms < bits:
        raise ValueError(f"imms={imms!r} out of range 0..{bits - 1}")
    return (
        (_sf(is64) << 31)
        | (opc << 29)
        | (0b100110 << 23)
        | (_sf(is64) << 22)
        | (immr << 16)
        | (imms << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def sbfm(rd: int, rn: int, immr: int, imms: int, is64: bool = True) -> int:
    """SBFM Rd, Rn, #immr, #imms  (signed bitfield move)."""
    return _bitfield(0b00, rd, rn, immr, imms, is64)


def bfm(rd: int, rn: int, immr: int, imms: int, is64: bool = True) -> int:
    """BFM Rd, Rn, #immr, #imms  (bitfield move, keeps other Rd bits)."""
    return _bitfield(0b01, rd, rn, immr, imms, is64)


def ubfm(rd: int, rn: int, immr: int, imms: int, is64: bool = True) -> int:
    """UBFM Rd, Rn, #immr, #imms  (unsigned bitfield move)."""
    return _bitfield(0b10, rd, rn, immr, imms, is64)


def _shift_amount(shift: int, is64: bool) -> int:
    bits = _bits(is64)
    if not _is_int(shift) or not 0 <= shift < bits:
        raise ValueError(f"shift={shift!r} out of range 0..{bits - 1}")
    return shift


def lsl_imm(rd: int, rn: int, shift: int, is64: bool = True) -> int:
    """LSL Rd, Rn, #shift  ==  UBFM Rd, Rn, #(-shift mod bits), #(bits-1-shift)."""
    bits = _bits(is64)
    shift = _shift_amount(shift, is64)
    return ubfm(rd, rn, (bits - shift) % bits, bits - 1 - shift, is64)


def lsr_imm(rd: int, rn: int, shift: int, is64: bool = True) -> int:
    """LSR Rd, Rn, #shift  ==  UBFM Rd, Rn, #shift, #(bits-1)."""
    bits = _bits(is64)
    return ubfm(rd, rn, _shift_amount(shift, is64), bits - 1, is64)


def asr_imm(rd: int, rn: int, shift: int, is64: bool = True) -> int:
    """ASR Rd, Rn, #shift  ==  SBFM Rd, Rn, #shift, #(bits-1)."""
    bits = _bits(is64)
    return sbfm(rd, rn, _shift_amount(shift, is64), bits - 1, is64)


def _bf_width(lsb: int, width: int, is64: bool) -> None:
    bits = _bits(is64)
    if not _is_int(lsb) or not _is_int(width) or not (0 <= lsb < bits and 1 <= width <= bits - lsb):
        raise ValueError(f"bitfield lsb={lsb!r} width={width!r} invalid for {bits}-bit register")


def ubfx(rd: int, rn: int, lsb: int, width: int, is64: bool = True) -> int:
    """UBFX Rd, Rn, #lsb, #width  ==  UBFM Rd, Rn, #lsb, #(lsb+width-1)."""
    _bf_width(lsb, width, is64)
    return ubfm(rd, rn, lsb, lsb + width - 1, is64)


def sbfx(rd: int, rn: int, lsb: int, width: int, is64: bool = True) -> int:
    """SBFX Rd, Rn, #lsb, #width  ==  SBFM Rd, Rn, #lsb, #(lsb+width-1)."""
    _bf_width(lsb, width, is64)
    return sbfm(rd, rn, lsb, lsb + width - 1, is64)


def ubfiz(rd: int, rn: int, lsb: int, width: int, is64: bool = True) -> int:
    """UBFIZ Rd, Rn, #lsb, #width  ==  UBFM Rd, Rn, #(-lsb mod bits), #(width-1)."""
    _bf_width(lsb, width, is64)
    bits = _bits(is64)
    return ubfm(rd, rn, (bits - lsb) % bits, width - 1, is64)


def bfi(rd: int, rn: int, lsb: int, width: int, is64: bool = True) -> int:
    """BFI Rd, Rn, #lsb, #width  ==  BFM Rd, Rn, #(-lsb mod bits), #(width-1)."""
    _bf_width(lsb, width, is64)
    bits = _bits(is64)
    return bfm(rd, rn, (bits - lsb) % bits, width - 1, is64)


def bfxil(rd: int, rn: int, lsb: int, width: int, is64: bool = True) -> int:
    """BFXIL Rd, Rn, #lsb, #width  ==  BFM Rd, Rn, #lsb, #(lsb+width-1)."""
    _bf_width(lsb, width, is64)
    return bfm(rd, rn, lsb, lsb + width - 1, is64)


def sxtb(rd: int, rn: int, is64: bool = True) -> int:
    """SXTB Rd, Wn  ==  SBFM Rd, Rn, #0, #7."""
    return sbfm(rd, rn, 0, 7, is64)


def sxth(rd: int, rn: int, is64: bool = True) -> int:
    """SXTH Rd, Wn  ==  SBFM Rd, Rn, #0, #15."""
    return sbfm(rd, rn, 0, 15, is64)


def sxtw(rd: int, rn: int, is64: bool = True) -> int:
    """SXTW Xd, Wn  ==  SBFM Xd, Xn, #0, #31  (64-bit destination only)."""
    if not is64:
        raise ValueError("sxtw requires a 64-bit destination")
    return sbfm(rd, rn, 0, 31, True)


def uxtb(rd: int, rn: int) -> int:
    """UXTB Wd, Wn  ==  UBFM Wd, Wn, #0, #7."""
    return ubfm(rd, rn, 0, 7, False)


def uxth(rd: int, rn: int) -> int:
    """UXTH Wd, Wn  ==  UBFM Wd, Wn, #0, #15."""
    return ubfm(rd, rn, 0, 15, False)


def extr(rd: int, rn: int, rm: int, lsb: int, is64: bool = True) -> int:
    """EXTR Rd, Rn, Rm, #lsb  (extract from a register pair).

    ``sf | 0 0 | 1 0 0 1 1 1 | N | 0 | Rm | imms | Rn | Rd``
    ``31 | 30-29 | 28-23 | 22 | 21 | 20-16 | 15-10 | 9-5 | 4-0``

    N must equal sf; imms (= lsb) must be below the register width.
    """
    lsb = _shift_amount(lsb, is64)
    return (
        (_sf(is64) << 31)
        | (0b100111 << 23)
        | (_sf(is64) << 22)
        | (_reg(rm, "rm") << 16)
        | (lsb << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def ror_imm(rd: int, rn: int, shift: int, is64: bool = True) -> int:
    """ROR Rd, Rn, #shift  ==  EXTR Rd, Rn, Rn, #shift."""
    return extr(rd, rn, rn, shift, is64)


def _pcrel(op: int, rd: int, imm21: int) -> int:
    """PC-relative addressing.

    ``op | immlo | 1 0 0 0 0 | immhi | Rd``
    ``31 | 30-29 | 28-24 | 23-5 | 4-0``

    op: 0 = ADR (byte offset), 1 = ADRP (4 KiB page offset).  The 21-bit
    signed immediate is split as immhi:immlo.
    """
    imm = _sfield(imm21, 21, "imm21")
    return (op << 31) | ((imm & 0b11) << 29) | (0b10000 << 24) | ((imm >> 2) << 5) | _reg(rd, "rd")


def adr(rd: int, imm21: int) -> int:
    """ADR Xd, #byte_delta  --  Xd = PC + delta (delta relative to this instruction)."""
    return _pcrel(0, rd, imm21)


def adrp(rd: int, imm21: int) -> int:
    """ADRP Xd, #page_delta  --  Xd = (PC & ~0xFFF) + (delta << 12)."""
    return _pcrel(1, rd, imm21)


# ---------------------------------------------------------------------------
# Data processing -- register
# ---------------------------------------------------------------------------

def _logical_reg(opc: int, n_bit: int, rd: int, rn: int, rm: int,
                 shift_type: Union[int, str], amount: int, is64: bool) -> int:
    """Logical (shifted register).  Register 31 is ZR everywhere here.

    ``sf | opc | 0 1 0 1 0 | shift | N | Rm | imm6 | Rn | Rd``
    ``31 | 30-29 | 28-24 | 23-22 | 21 | 20-16 | 15-10 | 9-5 | 4-0``

    opc:N -- 00:0 AND, 00:1 BIC, 01:0 ORR, 01:1 ORN, 10:0 EOR, 10:1 EON,
    11:0 ANDS, 11:1 BICS.  shift: 00 LSL, 01 LSR, 10 ASR, 11 ROR.
    """
    return (
        (_sf(is64) << 31)
        | (opc << 29)
        | (0b01010 << 24)
        | (_shift_code(shift_type) << 22)
        | (n_bit << 21)
        | (_reg(rm, "rm") << 16)
        | (_shift_amount(amount, is64) << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def and_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """AND Rd, Rn, Rm {, shift #amount}."""
    return _logical_reg(0b00, 0, rd, rn, rm, shift_type, amount, is64)


def bic_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """BIC Rd, Rn, Rm {, shift #amount}  --  Rd = Rn & ~shifted(Rm)."""
    return _logical_reg(0b00, 1, rd, rn, rm, shift_type, amount, is64)


def orr_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ORR Rd, Rn, Rm {, shift #amount}."""
    return _logical_reg(0b01, 0, rd, rn, rm, shift_type, amount, is64)


def orn_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ORN Rd, Rn, Rm {, shift #amount}  --  Rd = Rn | ~shifted(Rm)."""
    return _logical_reg(0b01, 1, rd, rn, rm, shift_type, amount, is64)


def eor_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """EOR Rd, Rn, Rm {, shift #amount}."""
    return _logical_reg(0b10, 0, rd, rn, rm, shift_type, amount, is64)


def eon_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """EON Rd, Rn, Rm {, shift #amount}  --  Rd = Rn ^ ~shifted(Rm)."""
    return _logical_reg(0b10, 1, rd, rn, rm, shift_type, amount, is64)


def ands_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ANDS Rd, Rn, Rm {, shift #amount}  (sets NZCV)."""
    return _logical_reg(0b11, 0, rd, rn, rm, shift_type, amount, is64)


def bics_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """BICS Rd, Rn, Rm {, shift #amount}  (sets NZCV)."""
    return _logical_reg(0b11, 1, rd, rn, rm, shift_type, amount, is64)


def tst_reg(rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """TST Rn, Rm  ==  ANDS ZR, Rn, Rm."""
    return ands_reg(XZR, rn, rm, shift_type, amount, is64)


def _check_not_sp(zr: bool, what: str, hint: str, **regs: int) -> None:
    """Reject register 31 in an encoding class where 31 means ZR, not SP.

    ``31`` is SP for add/sub-immediate, add/sub-extended-register and load/store
    base registers, and ZR everywhere else, so the shifted-register and ORR
    forms silently drop stack operations: ``add_reg(SP, SP, x1)`` encodes
    ``add xzr, xzr, x1`` (a no-op), ``cmp_reg(SP, x1)`` encodes ``cmp xzr, x1``
    (compares zero) and ``mov_reg(SP, x1)`` discards the move.  Pass ``zr=False``
    to have those rejected; the default keeps the ZR forms usable (``mov x0,
    xzr``, ``cmp x0, xzr``, ``neg``) exactly as before.
    """
    if zr:
        return
    named = [name for name, value in regs.items() if value == 31]
    if named:
        raise ValueError(
            f"{what}: {', '.join(named)}=31 is the zero register here, not SP; "
            f"{hint} (pass zr=True if the zero register is what you want)"
        )


def mov_reg(rd: int, rm: int, is64: bool = True, *, zr: bool = True) -> int:
    """MOV Rd, Rm  ==  ORR Rd, ZR, Rm.  (Not for SP: use :func:`mov_sp`.)

    ``zr=False`` rejects ``rd == 31`` (``mov xzr, Rm`` discards the move; the
    stack-pointer form is :func:`mov_sp`).  ``rm == 31`` stays legal either way:
    ``mov Rd, xzr`` is the canonical way to zero a register.
    """
    _check_not_sp(zr, "mov_reg", "use mov_sp(rd, rn) to move to or from SP", rd=rd)
    return orr_reg(rd, XZR, rm, "LSL", 0, is64)


def mvn(rd: int, rm: int, is64: bool = True) -> int:
    """MVN Rd, Rm  ==  ORN Rd, ZR, Rm."""
    return orn_reg(rd, XZR, rm, "LSL", 0, is64)


def _addsub_reg(op: int, s_flag: int, rd: int, rn: int, rm: int,
                shift_type: Union[int, str], amount: int, is64: bool) -> int:
    """Add/subtract (shifted register).  Register 31 is ZR everywhere here.

    ``sf | op | S | 0 1 0 1 1 | shift | 0 | Rm | imm6 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-16 | 15-10 | 9-5 | 4-0``

    op: 0 = ADD, 1 = SUB.  S: set flags.  shift: 00 LSL, 01 LSR, 10 ASR
    (ROR is reserved).
    """
    code = _shift_code(shift_type)
    if code == ROR:
        raise ValueError("ROR is not allowed in add/sub (shifted register)")
    return (
        (_sf(is64) << 31)
        | (op << 30)
        | (s_flag << 29)
        | (0b01011 << 24)
        | (code << 22)
        | (_reg(rm, "rm") << 16)
        | (_shift_amount(amount, is64) << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def add_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True, *,
            zr: bool = True) -> int:
    """ADD Rd, Rn, Rm {, shift #amount}.

    Register 31 is ZR in this class, so ``add_reg(SP, SP, x1)`` encodes
    ``add xzr, xzr, x1`` -- a no-op that silently loses a stack adjustment.
    Pass ``zr=False`` to have ``rd``/``rn`` = 31 rejected, or use
    :func:`add_ext` (``add sp, sp, x1, uxtx``) / :func:`add_imm` for SP.
    """
    _check_not_sp(zr, "add_reg", "use add_ext(rd, rn, rm, 'UXTX') or add_imm for SP", rd=rd, rn=rn)
    return _addsub_reg(0, 0, rd, rn, rm, shift_type, amount, is64)


def adds_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ADDS Rd, Rn, Rm {, shift #amount}."""
    return _addsub_reg(0, 1, rd, rn, rm, shift_type, amount, is64)


def sub_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True, *,
            zr: bool = True) -> int:
    """SUB Rd, Rn, Rm {, shift #amount}  (``zr`` as for :func:`add_reg`).

    ``zr=False`` rejects ``rd`` = 31; ``rn`` = 31 stays legal because
    ``sub Rd, xzr, Rm`` is NEG (see :func:`neg`).
    """
    _check_not_sp(zr, "sub_reg", "use sub_ext(rd, rn, rm, 'UXTX') or sub_imm for SP", rd=rd)
    return _addsub_reg(1, 0, rd, rn, rm, shift_type, amount, is64)


def subs_reg(rd: int, rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """SUBS Rd, Rn, Rm {, shift #amount}."""
    return _addsub_reg(1, 1, rd, rn, rm, shift_type, amount, is64)


def cmp_reg(rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True, *,
            zr: bool = True) -> int:
    """CMP Rn, Rm  ==  SUBS ZR, Rn, Rm.

    ``zr=False`` rejects ``rn`` = 31: ``cmp_reg(SP, x1)`` encodes ``cmp xzr, x1``
    and compares zero, not the stack pointer (use ``subs_ext(XZR, SP, rm,
    'UXTX')``).  ``rm`` = 31 stays legal (``cmp Rn, xzr``).
    """
    _check_not_sp(zr, "cmp_reg", "use subs_ext(XZR, SP, rm, 'UXTX') to compare SP", rn=rn)
    return subs_reg(XZR, rn, rm, shift_type, amount, is64)


def cmn_reg(rn: int, rm: int, shift_type: Union[int, str] = "LSL", amount: int = 0, is64: bool = True) -> int:
    """CMN Rn, Rm  ==  ADDS ZR, Rn, Rm."""
    return adds_reg(XZR, rn, rm, shift_type, amount, is64)


def neg(rd: int, rm: int, is64: bool = True) -> int:
    """NEG Rd, Rm  ==  SUB Rd, ZR, Rm."""
    return sub_reg(rd, XZR, rm, "LSL", 0, is64)


def negs(rd: int, rm: int, is64: bool = True) -> int:
    """NEGS Rd, Rm  ==  SUBS Rd, ZR, Rm."""
    return subs_reg(rd, XZR, rm, "LSL", 0, is64)


def _addsub_ext(op: int, s_flag: int, rd: int, rn: int, rm: int, extend: str, amount: int, is64: bool) -> int:
    """Add/subtract (extended register).  Rn (and Rd when S = 0) = 31 means SP.

    ``sf | op | S | 0 1 0 1 1 | 0 0 | 1 | Rm | option | imm3 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-16 | 15-13 | 12-10 | 9-5 | 4-0``

    option: 000 UXTB, 001 UXTH, 010 UXTW, 011 UXTX, 100 SXTB, 101 SXTH,
    110 SXTW, 111 SXTX.  imm3 = left shift 0..4 applied after extension.

    ``LSL`` is not an option of its own: the Arm ARM ``<extend>`` operand of
    ADD/ADDS/SUB/SUBS (extended register) names option 011 ``LSL|UXTX`` in the
    64-bit variant but option 010 ``LSL|UXTW`` in the 32-bit variant (where
    011 is plain UXTX), so ``LSL`` maps to 011 for X registers and 010 for W
    registers.
    """
    try:
        ext = extend.upper()
        option = _ADDSUB_EXTEND_CODES[ext]
    except (KeyError, AttributeError):
        raise ValueError(f"unknown extend {extend!r}") from None
    if ext == "LSL" and not is64:
        option = _ADDSUB_EXTEND_CODES["UXTW"]
    if not _is_int(amount) or not 0 <= amount <= 4:
        raise ValueError("extended-register shift amount must be 0..4")
    return (
        (_sf(is64) << 31)
        | (op << 30)
        | (s_flag << 29)
        | (0b01011 << 24)
        | (1 << 21)
        | (_reg(rm, "rm") << 16)
        | (option << 13)
        | (amount << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def add_ext(rd: int, rn: int, rm: int, extend: str = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ADD Rd|SP, Rn|SP, Rm, extend #amount  (e.g. ``add x0, sp, x1``)."""
    return _addsub_ext(0, 0, rd, rn, rm, extend, amount, is64)


def adds_ext(rd: int, rn: int, rm: int, extend: str = "LSL", amount: int = 0, is64: bool = True) -> int:
    """ADDS Rd, Rn|SP, Rm, extend #amount."""
    return _addsub_ext(0, 1, rd, rn, rm, extend, amount, is64)


def sub_ext(rd: int, rn: int, rm: int, extend: str = "LSL", amount: int = 0, is64: bool = True) -> int:
    """SUB Rd|SP, Rn|SP, Rm, extend #amount  (e.g. ``sub sp, sp, x1``)."""
    return _addsub_ext(1, 0, rd, rn, rm, extend, amount, is64)


def subs_ext(rd: int, rn: int, rm: int, extend: str = "LSL", amount: int = 0, is64: bool = True) -> int:
    """SUBS Rd, Rn|SP, Rm, extend #amount."""
    return _addsub_ext(1, 1, rd, rn, rm, extend, amount, is64)


def _dp3(op31: int, o0: int, rd: int, rn: int, rm: int, ra: int, is64: bool) -> int:
    """Data-processing (3 source).  Register 31 is ZR.

    ``sf | op54 | 1 1 0 1 1 | op31 | Rm | o0 | Ra | Rn | Rd``
    ``31 | 30-29 | 28-24 | 23-21 | 20-16 | 15 | 14-10 | 9-5 | 4-0``

    op54 = 00.  op31:o0 -- 000:0 MADD, 000:1 MSUB, 001:0 SMADDL, 001:1 SMSUBL,
    010:0 SMULH, 101:0 UMADDL, 101:1 UMSUBL, 110:0 UMULH (the long/high
    forms are 64-bit only).
    """
    return (
        (_sf(is64) << 31)
        | (0b11011 << 24)
        | (op31 << 21)
        | (_reg(rm, "rm") << 16)
        | (o0 << 15)
        | (_reg(ra, "ra") << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def madd(rd: int, rn: int, rm: int, ra: int, is64: bool = True) -> int:
    """MADD Rd, Rn, Rm, Ra  --  Rd = Ra + Rn * Rm."""
    return _dp3(0b000, 0, rd, rn, rm, ra, is64)


def msub(rd: int, rn: int, rm: int, ra: int, is64: bool = True) -> int:
    """MSUB Rd, Rn, Rm, Ra  --  Rd = Ra - Rn * Rm."""
    return _dp3(0b000, 1, rd, rn, rm, ra, is64)


def mul(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """MUL Rd, Rn, Rm  ==  MADD Rd, Rn, Rm, ZR."""
    return madd(rd, rn, rm, XZR, is64)


def mneg(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """MNEG Rd, Rn, Rm  ==  MSUB Rd, Rn, Rm, ZR."""
    return msub(rd, rn, rm, XZR, is64)


def _require64(is64: bool, mnemonic: str) -> None:
    if not is64:
        raise ValueError(f"{mnemonic} is only available for 64-bit registers")


def smulh(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """SMULH Xd, Xn, Xm  --  high 64 bits of the signed 128-bit product."""
    _require64(is64, "smulh")
    return _dp3(0b010, 0, rd, rn, rm, XZR, True)


def umulh(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """UMULH Xd, Xn, Xm  --  high 64 bits of the unsigned 128-bit product."""
    _require64(is64, "umulh")
    return _dp3(0b110, 0, rd, rn, rm, XZR, True)


def smaddl(rd: int, rn: int, rm: int, ra: int) -> int:
    """SMADDL Xd, Wn, Wm, Xa  --  Xd = Xa + sext(Wn) * sext(Wm)."""
    return _dp3(0b001, 0, rd, rn, rm, ra, True)


def smsubl(rd: int, rn: int, rm: int, ra: int) -> int:
    """SMSUBL Xd, Wn, Wm, Xa  --  Xd = Xa - sext(Wn) * sext(Wm)."""
    return _dp3(0b001, 1, rd, rn, rm, ra, True)


def umaddl(rd: int, rn: int, rm: int, ra: int) -> int:
    """UMADDL Xd, Wn, Wm, Xa  --  Xd = Xa + zext(Wn) * zext(Wm)."""
    return _dp3(0b101, 0, rd, rn, rm, ra, True)


def umsubl(rd: int, rn: int, rm: int, ra: int) -> int:
    """UMSUBL Xd, Wn, Wm, Xa  --  Xd = Xa - zext(Wn) * zext(Wm)."""
    return _dp3(0b101, 1, rd, rn, rm, ra, True)


def smull(rd: int, rn: int, rm: int) -> int:
    """SMULL Xd, Wn, Wm  ==  SMADDL Xd, Wn, Wm, XZR."""
    return smaddl(rd, rn, rm, XZR)


def umull(rd: int, rn: int, rm: int) -> int:
    """UMULL Xd, Wn, Wm  ==  UMADDL Xd, Wn, Wm, XZR."""
    return umaddl(rd, rn, rm, XZR)


def _dp2(opcode: int, rd: int, rn: int, rm: int, is64: bool) -> int:
    """Data-processing (2 source).  Register 31 is ZR.

    ``sf | 0 | S | 1 1 0 1 0 1 1 0 | Rm | opcode | Rn | Rd``
    ``31 | 30 | 29 | 28-21 | 20-16 | 15-10 | 9-5 | 4-0``

    S = 0.  opcode: 000010 UDIV, 000011 SDIV, 001000 LSLV, 001001 LSRV,
    001010 ASRV, 001011 RORV.
    """
    return (
        (_sf(is64) << 31)
        | (0b11010110 << 21)
        | (_reg(rm, "rm") << 16)
        | (opcode << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def udiv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """UDIV Rd, Rn, Rm."""
    return _dp2(0b000010, rd, rn, rm, is64)


def sdiv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """SDIV Rd, Rn, Rm."""
    return _dp2(0b000011, rd, rn, rm, is64)


def lslv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """LSLV Rd, Rn, Rm  (alias LSL Rd, Rn, Rm)."""
    return _dp2(0b001000, rd, rn, rm, is64)


def lsrv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """LSRV Rd, Rn, Rm  (alias LSR Rd, Rn, Rm)."""
    return _dp2(0b001001, rd, rn, rm, is64)


def asrv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """ASRV Rd, Rn, Rm  (alias ASR Rd, Rn, Rm)."""
    return _dp2(0b001010, rd, rn, rm, is64)


def rorv(rd: int, rn: int, rm: int, is64: bool = True) -> int:
    """RORV Rd, Rn, Rm  (alias ROR Rd, Rn, Rm)."""
    return _dp2(0b001011, rd, rn, rm, is64)


def _dp1(opcode: int, rd: int, rn: int, is64: bool) -> int:
    """Data-processing (1 source).  Register 31 is ZR.

    ``sf | 1 | S | 1 1 0 1 0 1 1 0 | opcode2 | opcode | Rn | Rd``
    ``31 | 30 | 29 | 28-21 | 20-16 | 15-10 | 9-5 | 4-0``

    S = 0, opcode2 = 00000.  opcode: 000000 RBIT, 000001 REV16,
    000010 REV32 (64-bit) / REV (32-bit), 000011 REV (64-bit), 000100 CLZ,
    000101 CLS.
    """
    return (
        (_sf(is64) << 31)
        | (1 << 30)
        | (0b11010110 << 21)
        | (opcode << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def rbit(rd: int, rn: int, is64: bool = True) -> int:
    """RBIT Rd, Rn  (reverse bit order)."""
    return _dp1(0b000000, rd, rn, is64)


def rev16(rd: int, rn: int, is64: bool = True) -> int:
    """REV16 Rd, Rn  (byte-swap each halfword)."""
    return _dp1(0b000001, rd, rn, is64)


def rev32(rd: int, rn: int, is64: bool = True) -> int:
    """REV32 Xd, Xn  (byte-swap each word; 64-bit only)."""
    _require64(is64, "rev32")
    return _dp1(0b000010, rd, rn, True)


def rev(rd: int, rn: int, is64: bool = True) -> int:
    """REV Rd, Rn  (byte-swap the whole register)."""
    return _dp1(0b000011 if is64 else 0b000010, rd, rn, is64)


def clz(rd: int, rn: int, is64: bool = True) -> int:
    """CLZ Rd, Rn  (count leading zeros)."""
    return _dp1(0b000100, rd, rn, is64)


def cls(rd: int, rn: int, is64: bool = True) -> int:
    """CLS Rd, Rn  (count leading sign bits)."""
    return _dp1(0b000101, rd, rn, is64)


def _condsel(op: int, op2: int, rd: int, rn: int, rm: int, cond: Union[int, str], is64: bool) -> int:
    """Conditional select.  Register 31 is ZR.

    ``sf | op | S | 1 1 0 1 0 1 0 0 | Rm | cond | op2 | Rn | Rd``
    ``31 | 30 | 29 | 28-21 | 20-16 | 15-12 | 11-10 | 9-5 | 4-0``

    S = 0.  op:op2 -- 0:00 CSEL, 0:01 CSINC, 1:00 CSINV, 1:01 CSNEG.
    """
    return (
        (_sf(is64) << 31)
        | (op << 30)
        | (0b11010100 << 21)
        | (_reg(rm, "rm") << 16)
        | (_cond(cond) << 12)
        | (op2 << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def csel(rd: int, rn: int, rm: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSEL Rd, Rn, Rm, cond  --  Rd = cond ? Rn : Rm."""
    return _condsel(0, 0b00, rd, rn, rm, cond, is64)


def csinc(rd: int, rn: int, rm: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSINC Rd, Rn, Rm, cond  --  Rd = cond ? Rn : Rm + 1."""
    return _condsel(0, 0b01, rd, rn, rm, cond, is64)


def csinv(rd: int, rn: int, rm: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSINV Rd, Rn, Rm, cond  --  Rd = cond ? Rn : ~Rm."""
    return _condsel(1, 0b00, rd, rn, rm, cond, is64)


def csneg(rd: int, rn: int, rm: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSNEG Rd, Rn, Rm, cond  --  Rd = cond ? Rn : -Rm."""
    return _condsel(1, 0b01, rd, rn, rm, cond, is64)


def cset(rd: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSET Rd, cond  ==  CSINC Rd, ZR, ZR, invert(cond)  --  Rd = cond ? 1 : 0."""
    return csinc(rd, XZR, XZR, invert_cond(cond), is64)


def csetm(rd: int, cond: Union[int, str], is64: bool = True) -> int:
    """CSETM Rd, cond  ==  CSINV Rd, ZR, ZR, invert(cond)  --  Rd = cond ? -1 : 0."""
    return csinv(rd, XZR, XZR, invert_cond(cond), is64)


def cinc(rd: int, rn: int, cond: Union[int, str], is64: bool = True) -> int:
    """CINC Rd, Rn, cond  ==  CSINC Rd, Rn, Rn, invert(cond)."""
    return csinc(rd, rn, rn, invert_cond(cond), is64)


def cneg(rd: int, rn: int, cond: Union[int, str], is64: bool = True) -> int:
    """CNEG Rd, Rn, cond  ==  CSNEG Rd, Rn, Rn, invert(cond)."""
    return csneg(rd, rn, rn, invert_cond(cond), is64)


def cinv(rd: int, rn: int, cond: Union[int, str], is64: bool = True) -> int:
    """CINV Rd, Rn, cond  ==  CSINV Rd, Rn, Rn, invert(cond)."""
    return csinv(rd, rn, rn, invert_cond(cond), is64)


# ---------------------------------------------------------------------------
# Branches, exception generation and system instructions
# ---------------------------------------------------------------------------

def b(imm26: int) -> int:
    """B #offset  (unconditional branch, immediate).  Offset in words.

    ``op | 0 0 1 0 1 | imm26``
    ``31 | 30-26 | 25-0``

    op: 0 = B, 1 = BL.
    """
    return (0b00101 << 26) | _sfield(imm26, 26, "imm26")


def bl(imm26: int) -> int:
    """BL #offset  (branch with link; X30 = return address).  Offset in words."""
    return (1 << 31) | (0b00101 << 26) | _sfield(imm26, 26, "imm26")


def b_cond(cond: Union[int, str], imm19: int) -> int:
    """B.cond #offset  (conditional branch).  Offset in words.

    ``0 1 0 1 0 1 0 | o1 | imm19 | o0 | cond``
    ``31-25 | 24 | 23-5 | 4 | 3-0``

    o1 = 0, o0 = 0 for B.cond.
    """
    return (0b0101010 << 25) | (_sfield(imm19, 19, "imm19") << 5) | _cond(cond)


def _cmpbranch(op: int, rt: int, imm19: int, is64: bool) -> int:
    """Compare and branch (immediate).  Offset in words.

    ``sf | 0 1 1 0 1 0 | op | imm19 | Rt``
    ``31 | 30-25 | 24 | 23-5 | 4-0``

    op: 0 = CBZ, 1 = CBNZ.
    """
    return (
        (_sf(is64) << 31)
        | (0b011010 << 25)
        | (op << 24)
        | (_sfield(imm19, 19, "imm19") << 5)
        | _reg(rt, "rt")
    )


def cbz(rt: int, imm19: int, is64: bool = True) -> int:
    """CBZ Rt, #offset  (branch if Rt == 0)."""
    return _cmpbranch(0, rt, imm19, is64)


def cbnz(rt: int, imm19: int, is64: bool = True) -> int:
    """CBNZ Rt, #offset  (branch if Rt != 0)."""
    return _cmpbranch(1, rt, imm19, is64)


def _testbranch(op: int, rt: int, bit: int, imm14: int) -> int:
    """Test bit and branch (immediate).  Offset in words.

    ``b5 | 0 1 1 0 1 1 | op | b40 | imm14 | Rt``
    ``31 | 30-25 | 24 | 23-19 | 18-5 | 4-0``

    op: 0 = TBZ, 1 = TBNZ.  Bit number = b5:b40 (0..63; b5 = 1 implies an
    X register).
    """
    bit = _ufield(bit, 6, "bit")
    return (
        ((bit >> 5) << 31)
        | (0b011011 << 25)
        | (op << 24)
        | ((bit & 0x1F) << 19)
        | (_sfield(imm14, 14, "imm14") << 5)
        | _reg(rt, "rt")
    )


def tbz(rt: int, bit: int, imm14: int) -> int:
    """TBZ Rt, #bit, #offset  (branch if bit is zero)."""
    return _testbranch(0, rt, bit, imm14)


def tbnz(rt: int, bit: int, imm14: int) -> int:
    """TBNZ Rt, #bit, #offset  (branch if bit is one)."""
    return _testbranch(1, rt, bit, imm14)


def _branch_reg(opc: int, rn: int) -> int:
    """Unconditional branch (register).

    ``1 1 0 1 0 1 1 | opc | op2 | op3 | Rn | op4``
    ``31-25 | 24-21 | 20-16 | 15-10 | 9-5 | 4-0``

    op2 = 11111, op3 = 000000, op4 = 00000.  opc: 0000 BR, 0001 BLR, 0010 RET.
    """
    return (0b1101011 << 25) | (opc << 21) | (0b11111 << 16) | (_reg(rn, "rn") << 5)


def br(rn: int) -> int:
    """BR Xn  (indirect branch)."""
    return _branch_reg(0b0000, rn)


def blr(rn: int) -> int:
    """BLR Xn  (indirect call)."""
    return _branch_reg(0b0001, rn)


def ret(rn: int = LR) -> int:
    """RET {Xn}  (return; defaults to X30)."""
    return _branch_reg(0b0010, rn)


def _exception(opc: int, imm16: int, ll: int) -> int:
    """Exception generation.

    ``1 1 0 1 0 1 0 0 | opc | imm16 | op2 | LL``
    ``31-24 | 23-21 | 20-5 | 4-2 | 1-0``

    op2 = 000.  opc:LL -- 000:01 SVC, 000:10 HVC, 000:11 SMC, 001:00 BRK,
    010:00 HLT.
    """
    return (0b11010100 << 24) | (opc << 21) | (_ufield(imm16, 16, "imm16") << 5) | ll


def svc(imm16: int = 0) -> int:
    """SVC #imm16  (supervisor call)."""
    return _exception(0b000, imm16, 0b01)


def brk(imm16: int = 0) -> int:
    """BRK #imm16  (software breakpoint)."""
    return _exception(0b001, imm16, 0b00)


def hlt(imm16: int = 0) -> int:
    """HLT #imm16  (halt; external-debug breakpoint)."""
    return _exception(0b010, imm16, 0b00)


def nop() -> int:
    """NOP  (hint #0).

    ``1 1 0 1 0 1 0 1 0 0 0 0 0 0 1 1 0 0 1 0 | CRm | op2 | 1 1 1 1 1``
    ``31-12 | 11-8 | 7-5 | 4-0``   with CRm = 0000, op2 = 000  ->  0xD503201F.
    """
    return 0xD503201F


def _barrier(op2: int, crm: int) -> int:
    """Barriers (DSB / DMB / ISB).

    ``1 1 0 1 0 1 0 1 0 0 0 0 0 0 1 1 0 0 1 1 | CRm | op2 | 1 1 1 1 1``
    ``31-12 | 11-8 | 7-5 | 4-0``

    op2: 100 DSB, 101 DMB, 110 ISB.  CRm: barrier option (ISH = 1011,
    SY = 1111, ...).
    """
    return 0xD5033000 | (_ufield(crm, 4, "CRm") << 8) | (op2 << 5) | 0b11111


def _barrier_option(option: Union[int, str]) -> int:
    if isinstance(option, str):
        try:
            return BARRIER_OPTIONS[option.upper()]
        except KeyError:
            raise ValueError(f"unknown barrier option {option!r}") from None
    return _ufield(option, 4, "barrier option")


def dmb(option: Union[int, str] = "SY") -> int:
    """DMB option  (data memory barrier)."""
    return _barrier(0b101, _barrier_option(option))


def dsb(option: Union[int, str] = "SY") -> int:
    """DSB option  (data synchronization barrier)."""
    return _barrier(0b100, _barrier_option(option))


def dmb_ish() -> int:
    """DMB ISH  ->  0xD5033BBF."""
    return dmb("ISH")


def dsb_ish() -> int:
    """DSB ISH  ->  0xD5033B9F."""
    return dsb("ISH")


def isb() -> int:
    """ISB SY  ->  0xD5033FDF."""
    return _barrier(0b110, 0b1111)


def _sysreg_move(l_bit: int, rt: int, op0: int, op1: int, crn: int, crm: int, op2: int) -> int:
    """System register move (MRS / MSR register).

    ``1 1 0 1 0 1 0 1 0 0 | L | 1 | o0 | op1 | CRn | CRm | op2 | Rt``
    ``31-22 | 21 | 20 | 19 | 18-16 | 15-12 | 11-8 | 7-5 | 4-0``

    L: 1 = MRS (read), 0 = MSR (write).  o0 = op0 - 2 (op0 is 2 or 3).
    """
    if op0 not in (2, 3):
        raise ValueError("system register op0 must be 2 or 3")
    return (
        0xD5000000
        | (l_bit << 21)
        | (1 << 20)
        | ((op0 - 2) << 19)
        | (_ufield(op1, 3, "op1") << 16)
        | (_ufield(crn, 4, "CRn") << 12)
        | (_ufield(crm, 4, "CRm") << 8)
        | (_ufield(op2, 3, "op2") << 5)
        | _reg(rt, "rt")
    )


def mrs(rt: int, op0: int, op1: int, crn: int, crm: int, op2: int) -> int:
    """MRS Xt, S<op0>_<op1>_C<n>_C<m>_<op2>  (read a system register)."""
    return _sysreg_move(1, rt, op0, op1, crn, crm, op2)


def msr(op0: int, op1: int, crn: int, crm: int, op2: int, rt: int) -> int:
    """MSR S<op0>_<op1>_C<n>_C<m>_<op2>, Xt  (write a system register)."""
    return _sysreg_move(0, rt, op0, op1, crn, crm, op2)


def mrs_tpidr_el0(rd: int) -> int:
    """MRS Xd, TPIDR_EL0  (S3_3_C13_C0_2, the EL0 thread pointer)  ->  0xD53BD040 | Rd."""
    return mrs(rd, 3, 3, 13, 0, 2)


def msr_tpidr_el0(rn: int) -> int:
    """MSR TPIDR_EL0, Xn."""
    return msr(3, 3, 13, 0, 2, rn)


def mrs_nzcv(rd: int) -> int:
    """MRS Xd, NZCV  (S3_3_C4_C2_0)."""
    return mrs(rd, 3, 3, 4, 2, 0)


def msr_nzcv(rn: int) -> int:
    """MSR NZCV, Xn."""
    return msr(3, 3, 4, 2, 0, rn)


# ---------------------------------------------------------------------------
# Loads and stores
# ---------------------------------------------------------------------------

def _ldst_uimm(size_code: int, v_bit: int, opc: int, rt: int, rn: int, imm12: int) -> int:
    """Load/store register (unsigned immediate).  Rn = 31 means SP.

    ``size | 1 1 1 | V | 0 1 | opc | imm12 | Rn | Rt``
    ``31-30 | 29-27 | 26 | 25-24 | 23-22 | 21-10 | 9-5 | 4-0``

    size: 00 B, 01 H, 10 W, 11 X (for V = 1: S/D by size, Q via opc bit 1).
    opc (integer): 00 STR, 01 LDR, 10 LDRS to X, 11 LDRS to W.
    imm12 is scaled by the access size.
    """
    return (
        (size_code << 30)
        | (0b111 << 27)
        | (v_bit << 26)
        | (0b01 << 24)
        | (opc << 22)
        | (_ufield(imm12, 12, "imm12") << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rt, "rt")
    )


def _ldst_imm9(size_code: int, v_bit: int, opc: int, rt: int, rn: int, simm9: int, mode: int) -> int:
    """Load/store register (unscaled / post-indexed / pre-indexed immediate).

    ``size | 1 1 1 | V | 0 0 | opc | 0 | imm9 | mode | Rn | Rt``
    ``31-30 | 29-27 | 26 | 25-24 | 23-22 | 21 | 20-12 | 11-10 | 9-5 | 4-0``

    mode: 00 unscaled (LDUR/STUR), 01 post-index, 11 pre-index
    (10 is the unprivileged LDTR/STTR form, not emitted here).
    """
    return (
        (size_code << 30)
        | (0b111 << 27)
        | (v_bit << 26)
        | (opc << 22)
        | (_sfield(simm9, 9, "simm9") << 12)
        | (mode << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rt, "rt")
    )


def _ldst_regoff(size_code: int, v_bit: int, opc: int, rt: int, rn: int, rm: int, extend: str, scaled: bool) -> int:
    """Load/store register (register offset).  Rn = 31 means SP; Rm = 31 is ZR.

    ``size | 1 1 1 | V | 0 0 | opc | 1 | Rm | option | S | 1 0 | Rn | Rt``
    ``31-30 | 29-27 | 26 | 25-24 | 23-22 | 21 | 20-16 | 15-13 | 12 | 11-10 | 9-5 | 4-0``

    option: 010 UXTW, 011 LSL (UXTX), 110 SXTW, 111 SXTX.  S = 1 scales the
    offset by the access size (shift = log2(size)).
    """
    try:
        option = _LDST_EXTEND_CODES[extend.upper()]
    except (KeyError, AttributeError):
        raise ValueError(f"unknown extend {extend!r} (use LSL, UXTW, SXTW or SXTX)") from None
    return (
        (size_code << 30)
        | (0b111 << 27)
        | (v_bit << 26)
        | (opc << 22)
        | (1 << 21)
        | (_reg(rm, "rm") << 16)
        | (option << 13)
        | ((1 if _flag(scaled, "scaled") else 0) << 12)
        | (0b10 << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rt, "rt")
    )


def _scaled_uimm(imm: int, size: int) -> int:
    if not _is_int(imm):
        raise ValueError(f"offset must be an int, got {imm!r}")
    if imm < 0 or imm % size:
        raise ValueError(f"offset {imm} must be a non-negative multiple of {size}")
    if imm // size > 4095:
        raise ValueError(f"offset {imm} exceeds {4095 * size}")
    return imm // size


def _check_writeback(rt: int, rn: int) -> None:
    """Rt == Rn with writeback is CONSTRAINED UNPREDICTABLE (Rn != 31)."""
    if rt == rn and rn != SP:
        raise ValueError("Rt must differ from Rn for pre/post-indexed load/store")


def _check_ldst_width(size: int, is64: Optional[bool]) -> None:
    """The transfer register is Xt exactly when ``size == 8``; an explicit ``is64`` must agree.

    The argument exists for signature symmetry with the decoder contract.  Silently
    ignoring a contradictory value (``size=4, is64=True``) would hide a caller's bug behind a
    W-register access, so it is rejected instead.
    """
    if is64 is not None and bool(is64) != (size == 8):
        raise ValueError(f"is64={is64!r} contradicts size={size!r} (Xt is used exactly for 8-byte accesses)")


def ldr_imm(rt: int, rn: int, imm: int = 0, size: int = 8, is64: Optional[bool] = None) -> int:
    """LDR/LDRH/LDRB Rt, [Rn|SP, #imm]  (unsigned scaled offset).

    ``imm`` is in bytes, a multiple of ``size``, ``0 .. 4095*size``.  The
    destination is Xt for ``size == 8`` and Wt otherwise; ``is64`` may be given
    for symmetry with the decoder contract but must then agree with ``size``.
    """
    _check_ldst_width(size, is64)
    return _ldst_uimm(_size_code(size), 0, 0b01, rt, rn, _scaled_uimm(imm, size))


def str_imm(rt: int, rn: int, imm: int = 0, size: int = 8, is64: Optional[bool] = None) -> int:
    """STR/STRH/STRB Rt, [Rn|SP, #imm]  (unsigned scaled offset; ``is64`` as for :func:`ldr_imm`)."""
    _check_ldst_width(size, is64)
    return _ldst_uimm(_size_code(size), 0, 0b00, rt, rn, _scaled_uimm(imm, size))


def ldr_pre(rt: int, rn: int, simm9: int, size: int = 8) -> int:
    """LDR Rt, [Rn|SP, #simm9]!  (pre-indexed)."""
    _check_writeback(rt, rn)
    return _ldst_imm9(_size_code(size), 0, 0b01, rt, rn, simm9, 0b11)


def ldr_post(rt: int, rn: int, simm9: int, size: int = 8) -> int:
    """LDR Rt, [Rn|SP], #simm9  (post-indexed)."""
    _check_writeback(rt, rn)
    return _ldst_imm9(_size_code(size), 0, 0b01, rt, rn, simm9, 0b01)


def str_pre(rt: int, rn: int, simm9: int, size: int = 8) -> int:
    """STR Rt, [Rn|SP, #simm9]!  (pre-indexed)."""
    _check_writeback(rt, rn)
    return _ldst_imm9(_size_code(size), 0, 0b00, rt, rn, simm9, 0b11)


def str_post(rt: int, rn: int, simm9: int, size: int = 8) -> int:
    """STR Rt, [Rn|SP], #simm9  (post-indexed)."""
    _check_writeback(rt, rn)
    return _ldst_imm9(_size_code(size), 0, 0b00, rt, rn, simm9, 0b01)


def ldur(rt: int, rn: int, simm9: int = 0, size: int = 8) -> int:
    """LDUR Rt, [Rn|SP, #simm9]  (unscaled signed offset)."""
    return _ldst_imm9(_size_code(size), 0, 0b01, rt, rn, simm9, 0b00)


def stur(rt: int, rn: int, simm9: int = 0, size: int = 8) -> int:
    """STUR Rt, [Rn|SP, #simm9]  (unscaled signed offset)."""
    return _ldst_imm9(_size_code(size), 0, 0b00, rt, rn, simm9, 0b00)


def ldr_reg(rt: int, rn: int, rm: int, size: int = 8, scaled: bool = False, extend: str = "LSL") -> int:
    """LDR Rt, [Rn|SP, Rm, extend {#shift}]  (register offset)."""
    return _ldst_regoff(_size_code(size), 0, 0b01, rt, rn, rm, extend, scaled)


def str_reg(rt: int, rn: int, rm: int, size: int = 8, scaled: bool = False, extend: str = "LSL") -> int:
    """STR Rt, [Rn|SP, Rm, extend {#shift}]  (register offset)."""
    return _ldst_regoff(_size_code(size), 0, 0b00, rt, rn, rm, extend, scaled)


def ldrsb(rt: int, rn: int, imm: int = 0, is64: bool = True) -> int:
    """LDRSB Rt, [Rn|SP, #imm]  (sign-extend byte to X or W).

    ``is64`` is the *fourth* argument here (there is no ``size``: the access is
    always one byte), so ``ldrsb(rt, rn, 0, 4)`` is a misplaced size and raises.
    """
    return _ldst_uimm(0b00, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, _scaled_uimm(imm, 1))


def ldrsh(rt: int, rn: int, imm: int = 0, is64: bool = True) -> int:
    """LDRSH Rt, [Rn|SP, #imm]  (sign-extend halfword; imm multiple of 2; ``is64`` as for :func:`ldrsb`)."""
    return _ldst_uimm(0b01, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, _scaled_uimm(imm, 2))


def ldrsw(rt: int, rn: int, imm: int = 0) -> int:
    """LDRSW Xt, [Rn|SP, #imm]  (sign-extend word; imm multiple of 4)."""
    return _ldst_uimm(0b10, 0, 0b10, rt, rn, _scaled_uimm(imm, 4))


def ldrsb_reg(rt: int, rn: int, rm: int, is64: bool = True, scaled: bool = False, extend: str = "LSL") -> int:
    """LDRSB Rt, [Rn|SP, Rm, extend {#0}]."""
    return _ldst_regoff(0b00, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, rm, extend, scaled)


def ldrsh_reg(rt: int, rn: int, rm: int, is64: bool = True, scaled: bool = False, extend: str = "LSL") -> int:
    """LDRSH Rt, [Rn|SP, Rm, extend {#1}]."""
    return _ldst_regoff(0b01, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, rm, extend, scaled)


def ldrsw_reg(rt: int, rn: int, rm: int, scaled: bool = False, extend: str = "LSL") -> int:
    """LDRSW Xt, [Rn|SP, Rm, extend {#2}]."""
    return _ldst_regoff(0b10, 0, 0b10, rt, rn, rm, extend, scaled)


def ldursb(rt: int, rn: int, simm9: int = 0, is64: bool = True) -> int:
    """LDURSB Rt, [Rn|SP, #simm9]."""
    return _ldst_imm9(0b00, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, simm9, 0b00)


def ldursh(rt: int, rn: int, simm9: int = 0, is64: bool = True) -> int:
    """LDURSH Rt, [Rn|SP, #simm9]."""
    return _ldst_imm9(0b01, 0, 0b10 if _flag(is64, "is64") else 0b11, rt, rn, simm9, 0b00)


def ldursw(rt: int, rn: int, simm9: int = 0) -> int:
    """LDURSW Xt, [Rn|SP, #simm9]."""
    return _ldst_imm9(0b10, 0, 0b10, rt, rn, simm9, 0b00)


_PAIR_MODES: Dict[str, int] = {"post": 0b001, "offset": 0b010, "pre": 0b011}


def _ldstpair(opc: int, v_bit: int, mode: str, l_bit: int, rt: int, rt2: int, rn: int, imm: int, scale: int) -> int:
    """Load/store register pair.  Rn = 31 means SP.

    ``opc | 1 0 1 | V | mode | L | imm7 | Rt2 | Rn | Rt``
    ``31-30 | 29-27 | 26 | 25-23 | 22 | 21-15 | 14-10 | 9-5 | 4-0``

    opc: 00 32-bit (W / S), 10 64-bit X, 01 LDPSW or D, 10 with V = 1 is Q.
    mode: 001 post-index, 010 signed offset, 011 pre-index.  L: 0 store,
    1 load.  imm7 is scaled by the register size.
    """
    try:
        mode_code = _PAIR_MODES[mode]
    except (KeyError, TypeError):
        raise ValueError(f"pair mode must be 'offset', 'pre' or 'post', got {mode!r}") from None
    if not _is_int(imm) or imm % scale:
        raise ValueError(f"pair offset {imm!r} must be a multiple of {scale}")
    imm7 = _sfield(imm // scale, 7, "imm7")
    _reg(rt, "rt")
    _reg(rt2, "rt2")
    _reg(rn, "rn")
    if l_bit and rt == rt2:
        raise ValueError("LDP with Rt == Rt2 is unpredictable")
    # Arm ARM LDP/STP (integer): wback && (t == n || t2 == n) && n != 31 is CONSTRAINED
    # UNPREDICTABLE.  The SIMD&FP forms (V = 1) carry no such constraint: Rt/Rt2 are
    # V registers while the written-back base Rn is an X register.
    if mode != "offset" and not v_bit and rn != SP and rn in (rt, rt2):
        raise ValueError("pre/post-indexed pair with Rn equal to Rt or Rt2 is unpredictable")
    return (
        (opc << 30)
        | (0b101 << 27)
        | (v_bit << 26)
        | (mode_code << 23)
        | (l_bit << 22)
        | (imm7 << 15)
        | (rt2 << 10)
        | (rn << 5)
        | rt
    )


def stp(rt: int, rt2: int, rn: int, imm: int = 0, mode: str = "offset", is64: bool = True) -> int:
    """STP Rt, Rt2, [Rn|SP, #imm] / [Rn, #imm]! / [Rn], #imm  (imm in bytes)."""
    is64 = _flag(is64, "is64")
    return _ldstpair(0b10 if is64 else 0b00, 0, mode, 0, rt, rt2, rn, imm, 8 if is64 else 4)


def ldp(rt: int, rt2: int, rn: int, imm: int = 0, mode: str = "offset", is64: bool = True) -> int:
    """LDP Rt, Rt2, [Rn|SP, #imm] / [Rn, #imm]! / [Rn], #imm  (imm in bytes)."""
    is64 = _flag(is64, "is64")
    return _ldstpair(0b10 if is64 else 0b00, 0, mode, 1, rt, rt2, rn, imm, 8 if is64 else 4)


def stp_fp(rt: int, rt2: int, rn: int, imm: int = 0, mode: str = "offset", is_double: bool = True) -> int:
    """STP Dt, Dt2 / St, St2, [Rn|SP, #imm] (mode as for :func:`stp`)."""
    is_double = _flag(is_double, "is_double")
    return _ldstpair(0b01 if is_double else 0b00, 1, mode, 0, rt, rt2, rn, imm, 8 if is_double else 4)


def ldp_fp(rt: int, rt2: int, rn: int, imm: int = 0, mode: str = "offset", is_double: bool = True) -> int:
    """LDP Dt, Dt2 / St, St2, [Rn|SP, #imm] (mode as for :func:`ldp`)."""
    is_double = _flag(is_double, "is_double")
    return _ldstpair(0b01 if is_double else 0b00, 1, mode, 1, rt, rt2, rn, imm, 8 if is_double else 4)


def _ldr_lit(opc: int, v_bit: int, rt: int, imm19: int) -> int:
    """Load register (literal).  Offset in words relative to this instruction.

    ``opc | 0 1 1 | V | 0 0 | imm19 | Rt``
    ``31-30 | 29-27 | 26 | 25-24 | 23-5 | 4-0``

    V = 0: opc 00 LDR W, 01 LDR X, 10 LDRSW, 11 PRFM.
    V = 1: opc 00 LDR S, 01 LDR D, 10 LDR Q.
    """
    return (opc << 30) | (0b011 << 27) | (v_bit << 26) | (_sfield(imm19, 19, "imm19") << 5) | _reg(rt, "rt")


def ldr_literal(rt: int, imm19: int, is64: bool = True) -> int:
    """LDR Rt, #offset  (PC-relative literal load)."""
    return _ldr_lit(0b01 if is64 else 0b00, 0, rt, imm19)


def ldrsw_literal(rt: int, imm19: int) -> int:
    """LDRSW Xt, #offset  (PC-relative literal load, sign-extended word)."""
    return _ldr_lit(0b10, 0, rt, imm19)


def ldr_literal_fp(rt: int, imm19: int, is_double: bool = True) -> int:
    """LDR Dt / St, #offset  (PC-relative literal load)."""
    return _ldr_lit(0b01 if is_double else 0b00, 1, rt, imm19)


# ---------------------------------------------------------------------------
# FP / SIMD scalar
# ---------------------------------------------------------------------------

def _fp_dp2(opcode: int, rd: int, rn: int, rm: int, is_double: bool) -> int:
    """Floating-point data-processing (2 source).

    ``M | 0 | S | 1 1 1 1 0 | type | 1 | Rm | opcode | 1 0 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-16 | 15-12 | 11-10 | 9-5 | 4-0``

    M = 0, S = 0.  type: 00 single, 01 double.  opcode: 0000 FMUL, 0001 FDIV,
    0010 FADD, 0011 FSUB, 0100 FMAX, 0101 FMIN, 0110 FMAXNM, 0111 FMINNM,
    1000 FNMUL.
    """
    return (
        (0b11110 << 24)
        | (_fp_type(is_double) << 22)
        | (1 << 21)
        | (_reg(rm, "rm") << 16)
        | (opcode << 12)
        | (0b10 << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def fmul(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FMUL Vd, Vn, Vm."""
    return _fp_dp2(0b0000, rd, rn, rm, is_double)


def fdiv(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FDIV Vd, Vn, Vm."""
    return _fp_dp2(0b0001, rd, rn, rm, is_double)


def fadd(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FADD Vd, Vn, Vm."""
    return _fp_dp2(0b0010, rd, rn, rm, is_double)


def fsub(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FSUB Vd, Vn, Vm."""
    return _fp_dp2(0b0011, rd, rn, rm, is_double)


def fmax(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FMAX Vd, Vn, Vm."""
    return _fp_dp2(0b0100, rd, rn, rm, is_double)


def fmin(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FMIN Vd, Vn, Vm."""
    return _fp_dp2(0b0101, rd, rn, rm, is_double)


def fmaxnm(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FMAXNM Vd, Vn, Vm  (IEEE maxNum)."""
    return _fp_dp2(0b0110, rd, rn, rm, is_double)


def fminnm(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FMINNM Vd, Vn, Vm  (IEEE minNum)."""
    return _fp_dp2(0b0111, rd, rn, rm, is_double)


def fnmul(rd: int, rn: int, rm: int, is_double: bool = True) -> int:
    """FNMUL Vd, Vn, Vm  --  Vd = -(Vn * Vm)."""
    return _fp_dp2(0b1000, rd, rn, rm, is_double)


def _fp_dp1(opcode: int, rd: int, rn: int, type_code: int) -> int:
    """Floating-point data-processing (1 source).

    ``M | 0 | S | 1 1 1 1 0 | type | 1 | opcode | 1 0 0 0 0 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-15 | 14-10 | 9-5 | 4-0``

    opcode: 000000 FMOV, 000001 FABS, 000010 FNEG, 000011 FSQRT,
    000100 FCVT to single, 000101 FCVT to double, 000111 FCVT to half.
    """
    return (
        (0b11110 << 24)
        | (type_code << 22)
        | (1 << 21)
        | (opcode << 15)
        | (0b10000 << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def fmov_reg(rd: int, rn: int, is_double: bool = True) -> int:
    """FMOV Vd, Vn."""
    return _fp_dp1(0b000000, rd, rn, _fp_type(is_double))


def fabs(rd: int, rn: int, is_double: bool = True) -> int:
    """FABS Vd, Vn."""
    return _fp_dp1(0b000001, rd, rn, _fp_type(is_double))


def fneg(rd: int, rn: int, is_double: bool = True) -> int:
    """FNEG Vd, Vn."""
    return _fp_dp1(0b000010, rd, rn, _fp_type(is_double))


def fsqrt(rd: int, rn: int, is_double: bool = True) -> int:
    """FSQRT Vd, Vn."""
    return _fp_dp1(0b000011, rd, rn, _fp_type(is_double))


def fcvt_d2s(sd: int, dn: int) -> int:
    """FCVT Sd, Dn  (double -> single)."""
    return _fp_dp1(0b000100, sd, dn, 0b01)


def fcvt_s2d(dd: int, sn: int) -> int:
    """FCVT Dd, Sn  (single -> double)."""
    return _fp_dp1(0b000101, dd, sn, 0b00)


def _fp_cmp(rn: int, rm: int, opcode2: int, is_double: bool) -> int:
    """Floating-point compare.

    ``M | 0 | S | 1 1 1 1 0 | type | 1 | Rm | op | 1 0 0 0 | Rn | opcode2``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-16 | 15-14 | 13-10 | 9-5 | 4-0``

    op = 00.  opcode2: 00000 FCMP Rm, 01000 FCMP #0.0, 10000 FCMPE Rm,
    11000 FCMPE #0.0.
    """
    return (
        (0b11110 << 24)
        | (_fp_type(is_double) << 22)
        | (1 << 21)
        | (_reg(rm, "rm") << 16)
        | (0b1000 << 10)
        | (_reg(rn, "rn") << 5)
        | opcode2
    )


def fcmp(rn: int, rm: int, is_double: bool = True) -> int:
    """FCMP Vn, Vm  (quiet compare, sets NZCV)."""
    return _fp_cmp(rn, rm, 0b00000, is_double)


def fcmp_zero(rn: int, is_double: bool = True) -> int:
    """FCMP Vn, #0.0."""
    return _fp_cmp(rn, 0, 0b01000, is_double)


def fcmpe(rn: int, rm: int, is_double: bool = True) -> int:
    """FCMPE Vn, Vm  (signalling compare)."""
    return _fp_cmp(rn, rm, 0b10000, is_double)


def fcmpe_zero(rn: int, is_double: bool = True) -> int:
    """FCMPE Vn, #0.0."""
    return _fp_cmp(rn, 0, 0b11000, is_double)


def _fp_int(sf_bit: int, type_code: int, rmode: int, opcode: int, rd: int, rn: int) -> int:
    """Conversion between floating-point and integer.

    ``sf | 0 | S | 1 1 1 1 0 | type | 1 | rmode | opcode | 0 0 0 0 0 0 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-19 | 18-16 | 15-10 | 9-5 | 4-0``

    rmode:opcode -- 00:010 SCVTF, 00:011 UCVTF, 11:000 FCVTZS, 11:001 FCVTZU,
    00:110 FMOV FP->GP, 00:111 FMOV GP->FP, 00:100 FCVTAS, 00:101 FCVTAU,
    00:000 FCVTNS, 00:001 FCVTNU, 01:000 FCVTPS, 01:001 FCVTPU,
    10:000 FCVTMS, 10:001 FCVTMU.
    """
    return (
        (sf_bit << 31)
        | (0b11110 << 24)
        | (type_code << 22)
        | (1 << 21)
        | (rmode << 19)
        | (opcode << 16)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def scvtf(dd: int, xn: int, is_double: bool = True, is64_src: bool = True, *,
          int64: Optional[bool] = None) -> int:
    """SCVTF Vd, Xn|Wn  (signed integer -> FP).

    The two flags of a GP <-> FP conversion have a canonical keyword spelling:
    ``int64=`` is the width of the general-purpose operand (X versus W) and
    ``is_double=`` the width of the FP operand (D versus S), whichever way the
    conversion goes.  The *positional* order differs between the two directions
    (``scvtf(dd, xn, is_double, is64_src)`` but
    ``fcvtzs(xd, dn, is64_dst, is_double)``) and swapping the two booleans
    encodes a valid but different instruction, so prefer the keywords.
    """
    return _fp_int(_sf(_alias_flag(is64_src, int64, "is64_src", "int64", True)),
                   _fp_type(is_double), 0b00, 0b010, dd, xn)


def ucvtf(dd: int, xn: int, is_double: bool = True, is64_src: bool = True, *,
          int64: Optional[bool] = None) -> int:
    """UCVTF Vd, Xn|Wn  (unsigned integer -> FP; ``int64`` as for :func:`scvtf`)."""
    return _fp_int(_sf(_alias_flag(is64_src, int64, "is64_src", "int64", True)),
                   _fp_type(is_double), 0b00, 0b011, dd, xn)


def fcvtzs(xd: int, dn: int, is64_dst: bool = True, is_double: bool = True, *,
           int64: Optional[bool] = None) -> int:
    """FCVTZS Xd|Wd, Vn  (FP -> signed integer, round toward zero).

    ``is64_dst`` may also be spelled ``int64=`` (see :func:`scvtf`): the two
    trailing booleans are in the opposite order to the integer -> FP direction,
    and swapping them encodes a valid but different instruction
    (``fcvtzs(0, 0, True, False)`` is ``fcvtzs x0, s0``).
    """
    return _fp_int(_sf(_alias_flag(is64_dst, int64, "is64_dst", "int64", True)),
                   _fp_type(is_double), 0b11, 0b000, xd, dn)


def fcvtzu(xd: int, dn: int, is64_dst: bool = True, is_double: bool = True, *,
           int64: Optional[bool] = None) -> int:
    """FCVTZU Xd|Wd, Vn  (FP -> unsigned integer, round toward zero; ``int64`` as for :func:`fcvtzs`)."""
    return _fp_int(_sf(_alias_flag(is64_dst, int64, "is64_dst", "int64", True)),
                   _fp_type(is_double), 0b11, 0b001, xd, dn)


def fcvtas(xd: int, dn: int, is64_dst: bool = True, is_double: bool = True, *,
           int64: Optional[bool] = None) -> int:
    """FCVTAS Xd|Wd, Vn  (FP -> signed int, round to nearest ties away; ``int64`` as for :func:`fcvtzs`)."""
    return _fp_int(_sf(_alias_flag(is64_dst, int64, "is64_dst", "int64", True)),
                   _fp_type(is_double), 0b00, 0b100, xd, dn)


def fcvtms(xd: int, dn: int, is64_dst: bool = True, is_double: bool = True, *,
           int64: Optional[bool] = None) -> int:
    """FCVTMS Xd|Wd, Vn  (FP -> signed int, round toward -inf; ``int64`` as for :func:`fcvtzs`)."""
    return _fp_int(_sf(_alias_flag(is64_dst, int64, "is64_dst", "int64", True)),
                   _fp_type(is_double), 0b10, 0b000, xd, dn)


def fmov_to_gp(xd: int, dn: int, is_double: bool = True) -> int:
    """FMOV Xd, Dn  (is_double) or FMOV Wd, Sn  --  move bits FP -> GP."""
    return _fp_int(_sf(is_double), _fp_type(is_double), 0b00, 0b110, xd, dn)


def fmov_from_gp(dd: int, xn: int, is_double: bool = True) -> int:
    """FMOV Dd, Xn  (is_double) or FMOV Sd, Wn  --  move bits GP -> FP."""
    return _fp_int(_sf(is_double), _fp_type(is_double), 0b00, 0b111, dd, xn)


def encode_fp_imm8(value: float) -> Optional[int]:
    """Encode ``value`` as the 8-bit FP immediate ``a:b:c:d:e:f:g:h`` (or ``None``).

    Representable values are ``+/- (16..31)/16 * 2**e`` with ``e`` in
    ``-3..4``.  Decoding (for double precision): sign = a, exponent field =
    ``NOT(b) : Replicate(b, 8) : c:d``, fraction = ``e:f:g:h : Zeros(48)``.
    Zero, infinities and NaNs are not encodable.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"fp immediate must be a number, got {value!r}")
    v = float(value)
    if v == 0.0 or math.isinf(v) or math.isnan(v):
        return None
    sign = 1 if v < 0.0 else 0
    v = abs(v)
    mant, exp = math.frexp(v)  # v == mant * 2**exp, 0.5 <= mant < 1
    mant *= 2.0  # 1 <= mant < 2
    exp -= 1
    if not -3 <= exp <= 4:
        return None
    frac16 = (mant - 1.0) * 16.0
    if frac16 != int(frac16):
        return None
    k = int(frac16)
    if exp <= 0:
        b_bit, cd = 1, exp + 3
    else:
        b_bit, cd = 0, exp - 1
    return (sign << 7) | (b_bit << 6) | (cd << 4) | k


def fmov_imm(dd: int, value: float, is_double: bool = True, *, strict: bool = False) -> Optional[int]:
    """FMOV Vd, #value  or ``None`` if ``value`` is not an 8-bit FP immediate.

    ``M | 0 | S | 1 1 1 1 0 | type | 1 | imm8 | 1 0 0 | imm5 | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-13 | 12-10 | 9-5 | 4-0``

    imm5 = 00000.

    Returning ``None`` is how a caller probes whether a constant is encodable
    (``if fmov_imm(...) is None: load it from .rdata``), but feeding that
    ``None`` straight to an assembler surfaces much later as "instruction word
    must be an int ... got None".  Pass ``strict=True`` to raise ``ValueError``
    here instead, like every other encoder function.
    """
    _reg(dd, "rd")
    imm8 = encode_fp_imm8(value)
    if imm8 is None:
        if strict:
            raise ValueError(
                f"{value!r} is not an 8-bit FP immediate "
                "(only +/- (16..31)/16 * 2**e with e in -3..4); load it from memory instead"
            )
        return None
    return (0b11110 << 24) | (_fp_type(is_double) << 22) | (1 << 21) | (imm8 << 13) | (0b100 << 10) | dd


def fcsel(rd: int, rn: int, rm: int, cond: Union[int, str], is_double: bool = True) -> int:
    """FCSEL Vd, Vn, Vm, cond  --  Vd = cond ? Vn : Vm.

    ``M | 0 | S | 1 1 1 1 0 | type | 1 | Rm | cond | 1 1 | Rn | Rd``
    ``31 | 30 | 29 | 28-24 | 23-22 | 21 | 20-16 | 15-12 | 11-10 | 9-5 | 4-0``
    """
    return (
        (0b11110 << 24)
        | (_fp_type(is_double) << 22)
        | (1 << 21)
        | (_reg(rm, "rm") << 16)
        | (_cond(cond) << 12)
        | (0b11 << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rd, "rd")
    )


def ldr_fp(rt: int, rn: int, imm: int = 0, is_double: bool = True) -> int:
    """LDR Dt / St, [Rn|SP, #imm]  (unsigned scaled offset, imm in bytes)."""
    scale = 8 if _flag(is_double, "is_double") else 4
    return _ldst_uimm(_fp_size_code(is_double), 1, 0b01, rt, rn, _scaled_uimm(imm, scale))


def str_fp(rt: int, rn: int, imm: int = 0, is_double: bool = True) -> int:
    """STR Dt / St, [Rn|SP, #imm]  (unsigned scaled offset, imm in bytes)."""
    scale = 8 if _flag(is_double, "is_double") else 4
    return _ldst_uimm(_fp_size_code(is_double), 1, 0b00, rt, rn, _scaled_uimm(imm, scale))


def ldr_fp_pre(rt: int, rn: int, simm9: int, is_double: bool = True) -> int:
    """LDR Dt / St, [Rn|SP, #simm9]!"""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b01, rt, rn, simm9, 0b11)


def ldr_fp_post(rt: int, rn: int, simm9: int, is_double: bool = True) -> int:
    """LDR Dt / St, [Rn|SP], #simm9"""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b01, rt, rn, simm9, 0b01)


def str_fp_pre(rt: int, rn: int, simm9: int, is_double: bool = True) -> int:
    """STR Dt / St, [Rn|SP, #simm9]!"""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b00, rt, rn, simm9, 0b11)


def str_fp_post(rt: int, rn: int, simm9: int, is_double: bool = True) -> int:
    """STR Dt / St, [Rn|SP], #simm9"""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b00, rt, rn, simm9, 0b01)


def ldur_fp(rt: int, rn: int, simm9: int = 0, is_double: bool = True) -> int:
    """LDUR Dt / St, [Rn|SP, #simm9]  (unscaled)."""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b01, rt, rn, simm9, 0b00)


def stur_fp(rt: int, rn: int, simm9: int = 0, is_double: bool = True) -> int:
    """STUR Dt / St, [Rn|SP, #simm9]  (unscaled)."""
    return _ldst_imm9(_fp_size_code(is_double), 1, 0b00, rt, rn, simm9, 0b00)


def ldr_fp_reg(rt: int, rn: int, rm: int, is_double: bool = True, scaled: bool = False, extend: str = "LSL") -> int:
    """LDR Dt / St, [Rn|SP, Rm, extend {#shift}]."""
    return _ldst_regoff(_fp_size_code(is_double), 1, 0b01, rt, rn, rm, extend, scaled)


def str_fp_reg(rt: int, rn: int, rm: int, is_double: bool = True, scaled: bool = False, extend: str = "LSL") -> int:
    """STR Dt / St, [Rn|SP, Rm, extend {#shift}]."""
    return _ldst_regoff(_fp_size_code(is_double), 1, 0b00, rt, rn, rm, extend, scaled)


# ---------------------------------------------------------------------------
# Atomics (load-acquire / store-release / exclusives)
# ---------------------------------------------------------------------------

def _ldst_excl(size_code: int, o2: int, l_bit: int, o1: int, rs: int, o0: int, rt2: int, rn: int, rt: int) -> int:
    """Load/store exclusive and load-acquire / store-release.  Rn = 31 means SP.

    ``size | 0 0 1 0 0 0 | o2 | L | o1 | Rs | o0 | Rt2 | Rn | Rt``
    ``31-30 | 29-24 | 23 | 22 | 21 | 20-16 | 15 | 14-10 | 9-5 | 4-0``

    o2:L:o1:o0 -- 0:0:0:0 STXR, 0:0:0:1 STLXR, 0:1:0:0 LDXR, 0:1:0:1 LDAXR,
    1:0:0:1 STLR, 1:1:0:1 LDAR.  Unused Rs / Rt2 fields are 11111.
    """
    return (
        (size_code << 30)
        | (0b001000 << 24)
        | (o2 << 23)
        | (l_bit << 22)
        | (o1 << 21)
        | (_reg(rs, "rs") << 16)
        | (o0 << 15)
        | (_reg(rt2, "rt2") << 10)
        | (_reg(rn, "rn") << 5)
        | _reg(rt, "rt")
    )


def ldar(rt: int, rn: int, size: int = 8) -> int:
    """LDAR / LDARH / LDARB Rt, [Rn|SP]  (load-acquire)."""
    return _ldst_excl(_size_code(size), 1, 1, 0, 31, 1, 31, rn, rt)


def stlr(rt: int, rn: int, size: int = 8) -> int:
    """STLR / STLRH / STLRB Rt, [Rn|SP]  (store-release)."""
    return _ldst_excl(_size_code(size), 1, 0, 0, 31, 1, 31, rn, rt)


def ldaxr(rt: int, rn: int, size: int = 8) -> int:
    """LDAXR Rt, [Rn|SP]  (load-acquire exclusive)."""
    return _ldst_excl(_size_code(size), 0, 1, 0, 31, 1, 31, rn, rt)


def ldxr(rt: int, rn: int, size: int = 8) -> int:
    """LDXR Rt, [Rn|SP]  (load exclusive)."""
    return _ldst_excl(_size_code(size), 0, 1, 0, 31, 0, 31, rn, rt)


def _check_excl_store(ws: int, rt: int, rn: int) -> None:
    if ws == rt or (ws == rn and rn != SP):
        raise ValueError("exclusive store status register must differ from Rt and Rn")


def stlxr(ws: int, rt: int, rn: int, size: int = 8) -> int:
    """STLXR Ws, Rt, [Rn|SP]  (store-release exclusive; Ws = 0 on success)."""
    _check_excl_store(ws, rt, rn)
    return _ldst_excl(_size_code(size), 0, 0, 0, ws, 1, 31, rn, rt)


def stxr(ws: int, rt: int, rn: int, size: int = 8) -> int:
    """STXR Ws, Rt, [Rn|SP]  (store exclusive; Ws = 0 on success)."""
    _check_excl_store(ws, rt, rn)
    return _ldst_excl(_size_code(size), 0, 0, 0, ws, 0, 31, rn, rt)
