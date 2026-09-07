"""A64 subset interpreter: the THIRD reference for the Ain arm64 encoder.

``ain.backend.arm64.encoder`` (under test) and ``tests/arm64_decoder.py`` (the disassembling
oracle) could in principle share a misreading of the Arm Architecture Reference Manual and
still round-trip perfectly.  This module executes raw 32-bit instruction words the way the
*operation* pseudocode of the Arm ARM (DDI 0487, "A64 instruction set") describes them, so a
word is judged by what it DOES to registers, flags, memory and the PC -- never by how either
of the other two modules names its fields.  It shares no code with them.

Only the encoding classes the encoder emits are implemented; everything else raises
:class:`Unsupported`.  Register width, SP-versus-ZR selection, immediate scaling, extension,
shifting, rounding and flag computation follow the manual's ``AddWithCarry``,
``DecodeBitMasks``, ``ShiftReg``, ``ExtendReg``, ``ConditionHolds``, ``VFPExpandImm``,
``FPToFixed`` and ``FixedToFP`` definitions.

API
---
``State``                machine state (x0..x30, sp, pc, nzcv, v0..v31 as 128-bit ints,
                         byte-addressed memory dict, system registers, exclusive monitor).
``step(state, word)``    execute one word and return the NEW state (the input is untouched).
                         Raises ``Unsupported`` for encodings outside the subset and ``Trap``
                         for SVC/HVC/SMC/BRK/HLT.
``run(state, words)``    execute a straight-line sequence.
Numeric helpers (``add_with_carry``, ``condition_holds``, ``decode_bit_masks``, ``ror``,
``sext``, ``f32_bits`` ...) are exported for the tests' own expectation models.

Pure standard library, Python 3.11+.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple

__all__ = [
    "State", "Unsupported", "Trap", "step", "run",
    "add_with_carry", "condition_holds", "decode_bit_masks", "ror", "sext", "mask",
    "shift_reg", "extend_reg", "vfp_expand_imm", "f64_bits", "bits_f64", "f32_bits", "bits_f32",
    "fp_to_int", "int_to_fp", "fp_compare_flags", "NZCV_KEY", "DEFAULT_NAN64", "DEFAULT_NAN32",
]

M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
NZCV_KEY: Tuple[int, int, int, int, int] = (3, 3, 4, 2, 0)
DEFAULT_NAN64 = 0x7FF8000000000000
DEFAULT_NAN32 = 0x7FC00000


class Unsupported(Exception):
    """The word is outside the implemented subset (or is unallocated / reserved)."""


class Trap(Exception):
    """An exception-generating instruction was executed."""

    def __init__(self, kind: str, imm16: int) -> None:
        super().__init__("%s #%d" % (kind, imm16))
        self.kind = kind
        self.imm16 = imm16


@dataclass
class State:
    x: List[int] = field(default_factory=lambda: [0] * 31)
    sp: int = 0
    pc: int = 0
    nzcv: int = 0  #: N:Z:C:V in bits 3..0
    v: List[int] = field(default_factory=lambda: [0] * 32)  #: 128-bit vector registers
    mem: Dict[int, int] = field(default_factory=dict)  #: byte address -> byte value
    sysreg: Dict[Tuple[int, int, int, int, int], int] = field(default_factory=dict)
    exclusive: bool = False  #: local exclusive monitor

    def copy(self) -> "State":
        return State(list(self.x), self.sp, self.pc, self.nzcv, list(self.v), dict(self.mem),
                     dict(self.sysreg), self.exclusive)


# ----------------------------------------------------------------------------------------
# Bit helpers (Arm ARM shared pseudocode)
# ----------------------------------------------------------------------------------------

def mask(n: int) -> int:
    return (1 << n) - 1


def _f(w: int, hi: int, lo: int) -> int:
    """Field ``w<hi:lo>``."""
    return (w >> lo) & mask(hi - lo + 1)


def sext(v: int, n: int) -> int:
    v &= mask(n)
    return v - (1 << n) if v >> (n - 1) else v


def ror(x: int, r: int, n: int) -> int:
    x &= mask(n)
    r %= n
    return ((x >> r) | (x << (n - r))) & mask(n) if r else x


def _replicate(elem: int, esize: int, n: int) -> int:
    out = 0
    for i in range(n // esize):
        out |= elem << (i * esize)
    return out


def highest_set_bit(v: int) -> int:
    return v.bit_length() - 1


def decode_bit_masks(immn: int, imms: int, immr: int, immediate: bool, m: int) -> Tuple[int, int]:
    """``DecodeBitMasks(immN, imms, immr, immediate)`` -> (wmask, tmask) for datasize ``m``."""
    length = highest_set_bit((immn << 6) | ((~imms) & 0x3F))
    if length < 1:
        raise Unsupported("reserved bitmask immediate (len < 1)")
    esize = 1 << length
    if esize > m:
        raise Unsupported("bitmask element larger than the register")
    levels = esize - 1
    if immediate and (imms & levels) == levels:
        raise Unsupported("reserved bitmask immediate (all-ones element)")
    s = imms & levels
    r = immr & levels
    diff = (s - r) & levels  # 6-bit subtract with borrow, then diff<len-1:0>
    welem = mask(s + 1)
    telem = mask(diff + 1)
    return _replicate(ror(welem, r, esize), esize, m), _replicate(telem, esize, m)


def add_with_carry(x: int, y: int, carry_in: int, n: int) -> Tuple[int, int]:
    """``AddWithCarry`` -> (result, nzcv)."""
    x &= mask(n)
    y &= mask(n)
    unsigned_sum = x + y + carry_in
    signed_sum = sext(x, n) + sext(y, n) + carry_in
    result = unsigned_sum & mask(n)
    nn = (result >> (n - 1)) & 1
    z = 1 if result == 0 else 0
    c = 1 if unsigned_sum != result else 0
    v = 1 if sext(result, n) != signed_sum else 0
    return result, (nn << 3) | (z << 2) | (c << 1) | v


def condition_holds(cond: int, nzcv: int) -> bool:
    """``ConditionHolds(cond)`` on an N:Z:C:V nibble."""
    n, z, c, v = (nzcv >> 3) & 1, (nzcv >> 2) & 1, (nzcv >> 1) & 1, nzcv & 1
    hi = cond >> 1
    if hi == 0:
        result = z == 1
    elif hi == 1:
        result = c == 1
    elif hi == 2:
        result = n == 1
    elif hi == 3:
        result = v == 1
    elif hi == 4:
        result = c == 1 and z == 0
    elif hi == 5:
        result = n == v
    elif hi == 6:
        result = n == v and z == 0
    else:
        result = True
    if cond & 1 and cond != 0b1111:
        result = not result
    return result


def shift_reg(value: int, shift_type: int, amount: int, n: int) -> int:
    """``ShiftReg``: 0 LSL, 1 LSR, 2 ASR, 3 ROR."""
    value &= mask(n)
    if shift_type == 0:
        return (value << amount) & mask(n)
    if shift_type == 1:
        return value >> amount
    if shift_type == 2:
        return (sext(value, n) >> amount) & mask(n)
    return ror(value, amount, n)


def extend_reg(value: int, option: int, shift: int, n: int) -> int:
    """``ExtendReg``: option 0..3 UXTB/H/W/X, 4..7 SXTB/H/W/X, then LSL #shift, to ``n`` bits."""
    unsigned = option < 4
    length = (8, 16, 32, 64)[option & 3]
    length = min(length, n - shift)
    v = value & mask(length)
    if not unsigned:
        v = sext(v, length)
    return (v << shift) & mask(n)


def _nz_flags(result: int, n: int) -> int:
    return (((result >> (n - 1)) & 1) << 3) | ((1 if result == 0 else 0) << 2)


# ----------------------------------------------------------------------------------------
# Floating point helpers
# ----------------------------------------------------------------------------------------

def f64_bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def bits_f64(b: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", b & M64))[0]


def _round_to_f32(x: float) -> float:
    try:
        return struct.unpack("<f", struct.pack("<f", x))[0]
    except OverflowError:
        return math.copysign(math.inf, x)


def f32_bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", _round_to_f32(x)))[0]


def bits_f32(b: int) -> float:
    return struct.unpack("<f", struct.pack("<I", b & M32))[0]


def _default_nan(is_double: bool) -> float:
    return bits_f64(DEFAULT_NAN64) if is_double else bits_f32(DEFAULT_NAN32)


def vfp_expand_imm(imm8: int) -> float:
    """``VFPExpandImm`` (the value is the same for single and double precision)."""
    a = (imm8 >> 7) & 1
    b = (imm8 >> 6) & 1
    cd = (imm8 >> 4) & 3
    efgh = imm8 & 0xF
    exp = (cd - 3) if b else (cd + 1)
    value = math.ldexp(1.0 + efgh / 16.0, exp)
    return -value if a else value


def _frac_round(fr: Fraction, rounding: str) -> int:
    """Round an exact rational to an integer: 'zero', 'floor', 'ceil', 'nearest_away', 'nearest_even'."""
    q, r = divmod(fr.numerator, fr.denominator)  # floor division, r >= 0
    if r == 0:
        return q
    if rounding == "floor":
        return q
    if rounding == "ceil":
        return q + 1
    if rounding == "zero":
        return q if fr > 0 else q + 1
    twice = 2 * r
    if twice > fr.denominator:
        return q + 1
    if twice < fr.denominator:
        return q
    if rounding == "nearest_away":
        return q + 1 if fr > 0 else q
    return q + 1 if q & 1 else q  # nearest_even


def fp_to_int(x: float, unsigned: bool, n: int, rounding: str) -> int:
    """``FPToFixed(x, 0, unsigned, ...)`` with saturation; NaN -> 0."""
    if math.isnan(x):
        return 0
    lo, hi = (0, mask(n)) if unsigned else (-(1 << (n - 1)), (1 << (n - 1)) - 1)
    if math.isinf(x):
        return (hi if x > 0 else lo) & mask(n)
    q = _frac_round(Fraction(x), rounding)
    q = max(lo, min(hi, q))
    return q & mask(n)


def _frac_to_f32(fr: Fraction) -> float:
    """Correctly rounded (nearest even) conversion of an exact rational to single precision."""
    if fr == 0:
        return 0.0
    sign = -1.0 if fr < 0 else 1.0
    fr = abs(fr)
    e = fr.numerator.bit_length() - fr.denominator.bit_length()
    while fr >= Fraction(2) ** (e + 1):
        e += 1
    while fr < Fraction(2) ** e:
        e -= 1
    if e < -126:  # subnormal / underflow range: fall back to double rounding (unused by the tests)
        return sign * _round_to_f32(float(fr))
    scaled = fr * Fraction(2) ** (23 - e)
    q = _frac_round(scaled, "nearest_even")
    if q >= 1 << 24:
        q >>= 1
        e += 1
    if e > 127:
        return sign * math.inf
    return sign * math.ldexp(q, e - 23)


def int_to_fp(i: int, is_double: bool) -> float:
    """``FixedToFP(i, 0, ...)`` rounded to nearest even in the destination precision."""
    if is_double:
        return float(i)  # Python rounds int -> float to nearest even
    return _frac_to_f32(Fraction(i))


def fp_compare_flags(a: float, b: float) -> int:
    """NZCV of ``FPCompare``: 0110 equal, 1000 less, 0010 greater, 0011 unordered."""
    if math.isnan(a) or math.isnan(b):
        return 0b0011
    if a == b:
        return 0b0110
    if a < b:
        return 0b1000
    return 0b0010


def _fp_max(a: float, b: float, nm: bool, is_double: bool) -> float:
    if math.isnan(a) or math.isnan(b):
        if nm:
            if math.isnan(a) and not math.isnan(b):
                return b
            if math.isnan(b) and not math.isnan(a):
                return a
        return _default_nan(is_double)
    if a == 0.0 and b == 0.0:
        return 0.0 if (math.copysign(1.0, a) > 0 or math.copysign(1.0, b) > 0) else -0.0
    return a if a > b else b


def _fp_min(a: float, b: float, nm: bool, is_double: bool) -> float:
    if math.isnan(a) or math.isnan(b):
        if nm:
            if math.isnan(a) and not math.isnan(b):
                return b
            if math.isnan(b) and not math.isnan(a):
                return a
        return _default_nan(is_double)
    if a == 0.0 and b == 0.0:
        return -0.0 if (math.copysign(1.0, a) < 0 or math.copysign(1.0, b) < 0) else 0.0
    return a if a < b else b


def _fp_div(a: float, b: float, is_double: bool) -> float:
    if math.isnan(a) or math.isnan(b):
        return _default_nan(is_double)
    if b == 0.0:
        if a == 0.0:
            return _default_nan(is_double)  # 0 / 0
        return math.copysign(math.inf, a) * math.copysign(1.0, b)  # x / 0 -> signed infinity
    if math.isinf(a) and math.isinf(b):
        return _default_nan(is_double)
    return a / b


def _fp_round(x: float, is_double: bool) -> float:
    return x if is_double else _round_to_f32(x)


# ----------------------------------------------------------------------------------------
# Register / memory access
# ----------------------------------------------------------------------------------------

def _rx(st: State, n: int, width: int) -> int:
    """Read Xn/Wn; 31 is the zero register."""
    return 0 if n == 31 else st.x[n] & mask(width)


def _rsp(st: State, n: int, width: int) -> int:
    """Read Xn/Wn; 31 is SP/WSP."""
    return (st.sp if n == 31 else st.x[n]) & mask(width)


def _wx(st: State, n: int, value: int, width: int) -> None:
    """Write Xn (or Wn, zero-extended); 31 discards."""
    if n != 31:
        st.x[n] = value & mask(width)


def _wsp(st: State, n: int, value: int, width: int) -> None:
    if n == 31:
        st.sp = value & mask(width)
    else:
        st.x[n] = value & mask(width)


def _rv(st: State, n: int, esize: int) -> int:
    return st.v[n] & mask(esize)


def _wv(st: State, n: int, value: int, esize: int) -> None:
    st.v[n] = value & mask(esize)  # scalar writes zero the rest of the vector register


def _ld(st: State, addr: int, nbytes: int) -> int:
    value = 0
    for i in range(nbytes):
        value |= st.mem.get((addr + i) & M64, 0) << (8 * i)
    return value


def _st(st: State, addr: int, nbytes: int, value: int) -> None:
    for i in range(nbytes):
        st.mem[(addr + i) & M64] = (value >> (8 * i)) & 0xFF


def _fp_read(st: State, n: int, is_double: bool) -> float:
    return bits_f64(_rv(st, n, 64)) if is_double else bits_f32(_rv(st, n, 32))


def _fp_write(st: State, n: int, x: float, is_double: bool) -> None:
    if is_double:
        _wv(st, n, f64_bits(x), 64)
    else:
        _wv(st, n, f32_bits(x), 32)


# ----------------------------------------------------------------------------------------
# Data processing -- immediate   (op0<3:1> of bits 28:25 == 100)
# ----------------------------------------------------------------------------------------

def _dp_imm(st: State, w: int, pc: int) -> None:
    op0 = _f(w, 25, 23)
    sf = _f(w, 31, 31)
    n = 64 if sf else 32
    rd, rn = _f(w, 4, 0), _f(w, 9, 5)

    if op0 in (0, 1):
        # PC-rel addressing:  op immlo 10000 immhi Rd
        imm = sext((_f(w, 23, 5) << 2) | _f(w, 30, 29), 21)
        if _f(w, 31, 31):
            _wx(st, rd, (pc & ~0xFFF) + (imm << 12), 64)
        else:
            _wx(st, rd, pc + imm, 64)
        return

    if op0 == 2:
        # Add/subtract (immediate):  sf op S 100010 sh imm12 Rn Rd
        op, s, sh = _f(w, 30, 30), _f(w, 29, 29), _f(w, 22, 22)
        imm = _f(w, 21, 10) << (12 if sh else 0)
        operand1 = _rsp(st, rn, n)
        if op:
            result, nzcv = add_with_carry(operand1, (~imm) & mask(n), 1, n)
        else:
            result, nzcv = add_with_carry(operand1, imm, 0, n)
        if s:
            st.nzcv = nzcv
            _wx(st, rd, result, n)
        else:
            _wsp(st, rd, result, n)
        return

    if op0 == 4:
        # Logical (immediate):  sf opc 100100 N immr imms Rn Rd
        opc = _f(w, 30, 29)
        immn = _f(w, 22, 22)
        if not sf and immn:
            raise Unsupported("logical immediate with N=1 in the 32-bit form")
        imm, _ = decode_bit_masks(immn, _f(w, 15, 10), _f(w, 21, 16), True, n)
        operand1 = _rx(st, rn, n)
        if opc == 0:
            _wsp(st, rd, operand1 & imm, n)
        elif opc == 1:
            _wsp(st, rd, operand1 | imm, n)
        elif opc == 2:
            _wsp(st, rd, operand1 ^ imm, n)
        else:
            result = operand1 & imm
            st.nzcv = _nz_flags(result, n)
            _wx(st, rd, result, n)
        return

    if op0 == 5:
        # Move wide (immediate):  sf opc 100101 hw imm16 Rd
        opc, hw, imm16 = _f(w, 30, 29), _f(w, 22, 21), _f(w, 20, 5)
        if opc == 1 or (not sf and hw > 1):
            raise Unsupported("unallocated move-wide encoding")
        pos = hw * 16
        if opc == 0:
            result = (~(imm16 << pos)) & mask(n)
        elif opc == 2:
            result = imm16 << pos
        else:
            result = (_rx(st, rd, n) & ~(0xFFFF << pos)) | (imm16 << pos)
        _wx(st, rd, result, n)
        return

    if op0 == 6:
        # Bitfield:  sf opc 100110 N immr imms Rn Rd
        opc, immn, immr, imms = _f(w, 30, 29), _f(w, 22, 22), _f(w, 21, 16), _f(w, 15, 10)
        if opc == 3 or immn != sf or (not sf and (immr >= 32 or imms >= 32)):
            raise Unsupported("unallocated bitfield encoding")
        wmask, tmask = decode_bit_masks(immn, imms, immr, False, n)
        src = _rx(st, rn, n)
        rotated = ror(src, immr, n)
        if opc == 0:  # SBFM
            bot = rotated & wmask
            top = mask(n) if (src >> imms) & 1 else 0
            result = (top & ~tmask) | (bot & tmask)
        elif opc == 1:  # BFM
            dst = _rx(st, rd, n)
            bot = (dst & ~wmask) | (rotated & wmask)
            result = (dst & ~tmask) | (bot & tmask)
        else:  # UBFM
            result = rotated & wmask & tmask
        _wx(st, rd, result, n)
        return

    if op0 == 7:
        # Extract:  sf op21 100111 N o0 Rm imms Rn Rd
        if _f(w, 30, 29) != 0 or _f(w, 22, 22) != sf or _f(w, 21, 21) != 0:
            raise Unsupported("unallocated extract encoding")
        rm, lsb = _f(w, 20, 16), _f(w, 15, 10)
        if not sf and lsb >= 32:
            raise Unsupported("extract lsb out of range")
        concat = (_rx(st, rn, n) << n) | _rx(st, rm, n)
        _wx(st, rd, (concat >> lsb) & mask(n), n)
        return

    raise Unsupported("add/subtract (immediate, with tags) is not implemented")


# ----------------------------------------------------------------------------------------
# Branches, exception generation, system   (op0<3:1> == 101)
# ----------------------------------------------------------------------------------------

_EXCEPTIONS: Dict[Tuple[int, int], str] = {
    (0, 1): "svc", (0, 2): "hvc", (0, 3): "smc", (1, 0): "brk", (2, 0): "hlt",
}


def _branch(st: State, w: int, pc: int) -> None:
    if _f(w, 30, 26) == 0b00101:
        # Unconditional branch (immediate):  op 00101 imm26
        target = (pc + sext(_f(w, 25, 0), 26) * 4) & M64
        if _f(w, 31, 31):
            st.x[30] = (pc + 4) & M64
        st.pc = target
        return

    if _f(w, 31, 25) == 0b0101010:
        # Conditional branch (immediate):  0101010 o1 imm19 o0 cond
        if _f(w, 24, 24) or _f(w, 4, 4):
            raise Unsupported("BC.cond / unallocated conditional branch")
        if condition_holds(_f(w, 3, 0), st.nzcv):
            st.pc = (pc + sext(_f(w, 23, 5), 19) * 4) & M64
        return

    if _f(w, 30, 25) == 0b011010:
        # Compare and branch (immediate):  sf 011010 op imm19 Rt
        n = 64 if _f(w, 31, 31) else 32
        value = _rx(st, _f(w, 4, 0), n)
        taken = (value != 0) if _f(w, 24, 24) else (value == 0)
        if taken:
            st.pc = (pc + sext(_f(w, 23, 5), 19) * 4) & M64
        return

    if _f(w, 30, 25) == 0b011011:
        # Test bit and branch (immediate):  b5 011011 op b40 imm14 Rt
        bit = (_f(w, 31, 31) << 5) | _f(w, 23, 19)
        set_ = (_rx(st, _f(w, 4, 0), 64) >> bit) & 1
        taken = (set_ == 1) if _f(w, 24, 24) else (set_ == 0)
        if taken:
            st.pc = (pc + sext(_f(w, 18, 5), 14) * 4) & M64
        return

    if _f(w, 31, 25) == 0b1101011:
        # Unconditional branch (register):  1101011 opc op2 op3 Rn op4
        if _f(w, 20, 16) != 0b11111 or _f(w, 15, 10) != 0 or _f(w, 4, 0) != 0:
            raise Unsupported("unallocated branch (register) encoding")
        opc = _f(w, 24, 21)
        target = _rx(st, _f(w, 9, 5), 64)
        if opc == 0b0000:
            st.pc = target
        elif opc == 0b0001:
            st.x[30] = (pc + 4) & M64
            st.pc = target
        elif opc == 0b0010:
            st.pc = target
        else:
            raise Unsupported("branch (register) opc %d" % opc)
        return

    if _f(w, 31, 24) == 0b11010100:
        # Exception generation:  11010100 opc imm16 op2 LL
        if _f(w, 4, 2):
            raise Unsupported("unallocated exception generation encoding")
        kind = _EXCEPTIONS.get((_f(w, 23, 21), _f(w, 1, 0)))
        if kind is None:
            raise Unsupported("unallocated exception generation encoding")
        raise Trap(kind, _f(w, 20, 5))

    if _f(w, 31, 22) == 0b1101010100:
        # System:  1101010100 L op0 op1 CRn CRm op2 Rt
        l_bit, op0, op1 = _f(w, 21, 21), _f(w, 20, 19), _f(w, 18, 16)
        crn, crm, op2, rt = _f(w, 15, 12), _f(w, 11, 8), _f(w, 7, 5), _f(w, 4, 0)
        if op0 >= 2:
            key = (op0, op1, crn, crm, op2)
            if l_bit:  # MRS
                value = (st.nzcv << 28) if key == NZCV_KEY else st.sysreg.get(key, 0)
                _wx(st, rt, value, 64)
            else:  # MSR (register)
                value = _rx(st, rt, 64)
                if key == NZCV_KEY:
                    st.nzcv = (value >> 28) & 0xF
                else:
                    st.sysreg[key] = value
            return
        if l_bit == 0 and op0 == 0 and op1 == 0b011 and rt == 0b11111:
            if crn == 0b0010:
                return  # hints (NOP, YIELD, WFE, ...) have no architectural effect here
            if crn == 0b0011:
                if op2 == 0b010:
                    st.exclusive = False  # CLREX
                    return
                if op2 in (0b100, 0b101, 0b110):
                    return  # DSB / DMB / ISB
        raise Unsupported("system instruction not implemented")

    raise Unsupported("unallocated branch/system encoding")


# ----------------------------------------------------------------------------------------
# Loads and stores   (bits 28:25 == x1x0)
# ----------------------------------------------------------------------------------------

def _xfer_kind(size: int, v: int, opc: int) -> Tuple[str, int, int, bool]:
    """(op, nbytes, regsize, signed) for size(31:30), V(26), opc(23:22); op in ld/st/ldfp/stfp/prf."""
    if v == 0:
        nbytes = 1 << size
        regsize = 64 if size == 3 else 32
        if opc == 0:
            return "st", nbytes, regsize, False
        if opc == 1:
            return "ld", nbytes, regsize, False
        if size == 3:
            if opc == 2:
                return "prf", 8, 64, False
            raise Unsupported("unallocated load/store opc")
        if opc == 2:
            return "ld", nbytes, 64, True  # LDRSB/LDRSH/LDRSW to X
        if size == 2:
            raise Unsupported("unallocated load/store opc")
        return "ld", nbytes, 32, True  # LDRSB/LDRSH to W
    if size == 0 and opc in (2, 3):
        return ("stfp" if opc == 2 else "ldfp"), 16, 128, False
    if opc in (0, 1):
        nbytes = 1 << size
        return ("stfp" if opc == 0 else "ldfp"), nbytes, nbytes * 8, False
    raise Unsupported("unallocated SIMD&FP load/store opc")


def _access(st: State, op: str, rt: int, addr: int, nbytes: int, regsize: int, signed: bool) -> None:
    if op == "prf":
        return
    if op == "st":
        _st(st, addr, nbytes, _rx(st, rt, 64) & mask(nbytes * 8))
    elif op == "stfp":
        _st(st, addr, nbytes, _rv(st, rt, nbytes * 8))
    elif op == "ld":
        value = _ld(st, addr, nbytes)
        if signed:
            value = sext(value, nbytes * 8) & mask(regsize)
        _wx(st, rt, value, regsize)
    else:
        _wv(st, rt, _ld(st, addr, nbytes), regsize)


def _ldst_single(st: State, w: int) -> None:
    size, v, opc = _f(w, 31, 30), _f(w, 26, 26), _f(w, 23, 22)
    op, nbytes, regsize, signed = _xfer_kind(size, v, opc)
    scale = nbytes.bit_length() - 1
    rn, rt = _f(w, 9, 5), _f(w, 4, 0)
    base = _rsp(st, rn, 64)
    if _f(w, 24, 24):
        # Unsigned immediate:  size 111 V 01 opc imm12 Rn Rt
        _access(st, op, rt, (base + (_f(w, 21, 10) << scale)) & M64, nbytes, regsize, signed)
        return
    if _f(w, 21, 21) == 0:
        # imm9 forms:  size 111 V 00 opc 0 imm9 xx Rn Rt   (00 unscaled, 01 post, 11 pre)
        simm9 = sext(_f(w, 20, 12), 9)
        op4 = _f(w, 11, 10)
        if op4 == 0b10:
            raise Unsupported("unprivileged load/store")
        if op4 != 0 and op == "prf":
            raise Unsupported("prefetch with writeback")
        if op4 != 0 and rn != 31 and rn == rt and op in ("ld", "st"):
            raise Unsupported("constrained unpredictable: writeback base equals Rt")
        addr = base if op4 == 0b01 else (base + simm9) & M64
        _access(st, op, rt, addr, nbytes, regsize, signed)
        if op4:
            _wsp(st, rn, base + simm9, 64)
        return
    if _f(w, 11, 10) != 0b10:
        raise Unsupported("atomic / PAC load-store")
    # Register offset:  size 111 V 00 opc 1 Rm option S 10 Rn Rt
    option = _f(w, 15, 13)
    if option & 0b010 == 0:
        raise Unsupported("register offset option<1> must be 1")
    amount = scale if _f(w, 12, 12) else 0
    offset = extend_reg(_rx(st, _f(w, 20, 16), 64), option, amount, 64)
    _access(st, op, rt, (base + offset) & M64, nbytes, regsize, signed)


def _ldst_pair(st: State, w: int) -> None:
    # opc 101 V 0 op2 L imm7 Rt2 Rn Rt   (op2: 00 no-allocate, 01 post, 10 offset, 11 pre)
    opc, v, op2, l_bit = _f(w, 31, 30), _f(w, 26, 26), _f(w, 24, 23), _f(w, 22, 22)
    imm7 = sext(_f(w, 21, 15), 7)
    rt2, rn, rt = _f(w, 14, 10), _f(w, 9, 5), _f(w, 4, 0)
    signed = False
    if v == 0:
        if opc == 0:
            nbytes, regsize = 4, 32
        elif opc == 1:
            if not l_bit or op2 == 0:
                raise Unsupported("unallocated pair encoding")
            nbytes, regsize, signed = 4, 64, True  # LDPSW
        elif opc == 2:
            nbytes, regsize = 8, 64
        else:
            raise Unsupported("unallocated pair encoding")
        if l_bit and rt == rt2:
            raise Unsupported("constrained unpredictable: LDP with Rt == Rt2")
        if op2 in (1, 3) and rn != 31 and rn in (rt, rt2):
            raise Unsupported("constrained unpredictable: pair writeback base equals Rt/Rt2")
        op = "ld" if l_bit else "st"
    else:
        if opc == 3:
            raise Unsupported("unallocated SIMD&FP pair encoding")
        nbytes = 4 << opc
        regsize = nbytes * 8
        if l_bit and rt == rt2:
            raise Unsupported("constrained unpredictable: LDP with Rt == Rt2")
        op = "ldfp" if l_bit else "stfp"
    base = _rsp(st, rn, 64)
    offset = imm7 * nbytes
    addr = base if op2 == 0b01 else (base + offset) & M64
    _access(st, op, rt, addr, nbytes, regsize, signed)
    _access(st, op, rt2, (addr + nbytes) & M64, nbytes, regsize, signed)
    if op2 in (0b01, 0b11):
        _wsp(st, rn, base + offset, 64)


def _ldr_literal(st: State, w: int, pc: int) -> None:
    # opc 011 V 00 imm19 Rt
    opc, v, rt = _f(w, 31, 30), _f(w, 26, 26), _f(w, 4, 0)
    addr = (pc + sext(_f(w, 23, 5), 19) * 4) & M64
    if v == 0:
        if opc == 3:
            return  # PRFM (literal)
        if opc == 2:
            _access(st, "ld", rt, addr, 4, 64, True)  # LDRSW
        else:
            _access(st, "ld", rt, addr, 8 if opc else 4, 64 if opc else 32, False)
        return
    if opc == 3:
        raise Unsupported("unallocated literal encoding")
    nbytes = 4 << opc
    _access(st, "ldfp", rt, addr, nbytes, nbytes * 8, False)


def _ldst_exclusive(st: State, w: int) -> None:
    # size 001000 o2 L o1 Rs o0 Rt2 Rn Rt
    size = _f(w, 31, 30)
    o2, l_bit, o1 = _f(w, 23, 23), _f(w, 22, 22), _f(w, 21, 21)
    rs, o0, rt2 = _f(w, 20, 16), _f(w, 15, 15), _f(w, 14, 10)
    rn, rt = _f(w, 9, 5), _f(w, 4, 0)
    if o1 or rt2 != 0b11111:
        raise Unsupported("exclusive pair / CAS forms are not implemented")
    nbytes = 1 << size
    regsize = 64 if size == 3 else 32
    addr = _rsp(st, rn, 64)
    if o2 == 0:
        if l_bit:  # LDXR / LDAXR
            if rs != 0b11111:
                raise Unsupported("Rs must be 11111")
            _wx(st, rt, _ld(st, addr, nbytes), regsize)
            st.exclusive = True
        else:  # STXR / STLXR
            if rs == rt or (rs == rn and rn != 31):
                raise Unsupported("constrained unpredictable: exclusive status register overlap")
            status = 1
            if st.exclusive:
                _st(st, addr, nbytes, _rx(st, rt, 64) & mask(nbytes * 8))
                status = 0
            st.exclusive = False
            _wx(st, rs, status, 32)
        return
    if rs != 0b11111:
        raise Unsupported("Rs must be 11111")
    if l_bit:  # LDAR / LDLAR
        _wx(st, rt, _ld(st, addr, nbytes), regsize)
    else:  # STLR / STLLR
        _st(st, addr, nbytes, _rx(st, rt, 64) & mask(nbytes * 8))


def _ldst(st: State, w: int, pc: int) -> None:
    lo = _f(w, 29, 28)
    if lo == 0:
        if _f(w, 26, 26) == 0 and _f(w, 24, 24) == 0:
            _ldst_exclusive(st, w)
            return
        raise Unsupported("SIMD structure / tag / LDAPR loads and stores are not implemented")
    if lo == 1:
        if _f(w, 24, 24) == 0:
            _ldr_literal(st, w, pc)
            return
        raise Unsupported("unallocated load/store encoding")
    if lo == 2:
        _ldst_pair(st, w)
        return
    _ldst_single(st, w)


# ----------------------------------------------------------------------------------------
# Data processing -- register   (bits 28:25 == x101)
# ----------------------------------------------------------------------------------------

def _rev(value: int, group_bits: int, n: int) -> int:
    """Reverse the byte order inside every ``group_bits``-wide container of an ``n``-bit value."""
    out = 0
    for g in range(n // group_bits):
        chunk = (value >> (g * group_bits)) & mask(group_bits)
        rev = int.from_bytes(chunk.to_bytes(group_bits // 8, "little"), "big")
        out |= rev << (g * group_bits)
    return out


def _dp_reg(st: State, w: int) -> None:
    sf = _f(w, 31, 31)
    n = 64 if sf else 32
    op0, op1, op2, op3 = _f(w, 30, 30), _f(w, 28, 28), _f(w, 24, 21), _f(w, 15, 10)
    rd, rn, rm = _f(w, 4, 0), _f(w, 9, 5), _f(w, 20, 16)

    if op1 == 0:
        if op2 & 0b1000 == 0:
            # Logical (shifted register):  sf opc 01010 shift N Rm imm6 Rn Rd
            opc, shift, invert, imm6 = _f(w, 30, 29), _f(w, 23, 22), _f(w, 21, 21), _f(w, 15, 10)
            if not sf and imm6 >= 32:
                raise Unsupported("shift amount out of range")
            operand2 = shift_reg(_rx(st, rm, n), shift, imm6, n)
            if invert:
                operand2 = (~operand2) & mask(n)
            operand1 = _rx(st, rn, n)
            if opc == 0:
                result = operand1 & operand2
            elif opc == 1:
                result = operand1 | operand2
            elif opc == 2:
                result = operand1 ^ operand2
            else:
                result = operand1 & operand2
                st.nzcv = _nz_flags(result, n)
            _wx(st, rd, result, n)
            return
        op, s = _f(w, 30, 30), _f(w, 29, 29)
        if op2 & 1 == 0:
            # Add/subtract (shifted register):  sf op S 01011 shift 0 Rm imm6 Rn Rd
            shift, imm6 = _f(w, 23, 22), _f(w, 15, 10)
            if shift == 3 or (not sf and imm6 >= 32):
                raise Unsupported("unallocated add/sub (shifted register)")
            operand1 = _rx(st, rn, n)
            operand2 = shift_reg(_rx(st, rm, n), shift, imm6, n)
            if op:
                result, nzcv = add_with_carry(operand1, (~operand2) & mask(n), 1, n)
            else:
                result, nzcv = add_with_carry(operand1, operand2, 0, n)
            if s:
                st.nzcv = nzcv
            _wx(st, rd, result, n)
            return
        # Add/subtract (extended register):  sf op S 01011 opt 1 Rm option imm3 Rn Rd
        option, imm3 = _f(w, 15, 13), _f(w, 12, 10)
        if _f(w, 23, 22) != 0 or imm3 > 4:
            raise Unsupported("unallocated add/sub (extended register)")
        operand1 = _rsp(st, rn, n)
        operand2 = extend_reg(_rx(st, rm, 64), option, imm3, n)
        if op:
            result, nzcv = add_with_carry(operand1, (~operand2) & mask(n), 1, n)
        else:
            result, nzcv = add_with_carry(operand1, operand2, 0, n)
        if s:
            st.nzcv = nzcv
            _wx(st, rd, result, n)
        else:
            _wsp(st, rd, result, n)
        return

    if op2 == 0b0110:
        if _f(w, 29, 29):
            raise Unsupported("unallocated data-processing (1/2 source) with S=1")
        if op0 == 0:
            # Data-processing (2 source):  sf 0 S 11010110 Rm opcode Rn Rd
            x, y = _rx(st, rn, n), _rx(st, rm, n)
            if op3 == 0b000010:  # UDIV
                result = 0 if y == 0 else x // y
            elif op3 == 0b000011:  # SDIV
                sx, sy = sext(x, n), sext(y, n)
                result = 0 if sy == 0 else (abs(sx) // abs(sy)) * (1 if (sx < 0) == (sy < 0) else -1)
            elif op3 in (0b001000, 0b001001, 0b001010, 0b001011):
                result = shift_reg(x, op3 & 3, y % n, n)
            else:
                raise Unsupported("data-processing (2 source) opcode %d" % op3)
            _wx(st, rd, result & mask(n), n)
            return
        # Data-processing (1 source):  sf 1 S 11010110 opcode2 opcode Rn Rd
        if _f(w, 20, 16) != 0:
            raise Unsupported("unallocated data-processing (1 source)")
        x = _rx(st, rn, n)
        if op3 == 0:  # RBIT
            result = int("{:0{}b}".format(x, n)[::-1], 2)
        elif op3 == 1:  # REV16
            result = _rev(x, 16, n)
        elif op3 == 2:  # REV32 (64-bit) / REV (32-bit)
            result = _rev(x, 32, n)
        elif op3 == 3:  # REV (64-bit)
            if not sf:
                raise Unsupported("unallocated REV encoding")
            result = _rev(x, 64, n)
        elif op3 == 4:  # CLZ
            result = n - x.bit_length()
        elif op3 == 5:  # CLS
            t = ((x >> 1) ^ x) & mask(n - 1)  # x<N-1:1> EOR x<N-2:0>
            result = (n - 1) - t.bit_length()
        else:
            raise Unsupported("data-processing (1 source) opcode %d" % op3)
        _wx(st, rd, result, n)
        return

    if op2 == 0b0000 and op3 == 0:
        # Add/subtract (with carry):  sf op S 11010000 Rm 000000 Rn Rd
        op, s = _f(w, 30, 30), _f(w, 29, 29)
        operand2 = _rx(st, rm, n)
        if op:
            operand2 = (~operand2) & mask(n)
        result, nzcv = add_with_carry(_rx(st, rn, n), operand2, (st.nzcv >> 1) & 1, n)
        if s:
            st.nzcv = nzcv
        _wx(st, rd, result, n)
        return

    if op2 == 0b0100:
        # Conditional select:  sf op S 11010100 Rm cond op2 Rn Rd
        o2 = _f(w, 11, 10)
        if _f(w, 29, 29) or o2 > 1:
            raise Unsupported("unallocated conditional select")
        if condition_holds(_f(w, 15, 12), st.nzcv):
            result = _rx(st, rn, n)
        else:
            y = _rx(st, rm, n)
            if op0 == 0:
                result = y + o2
            else:
                result = (~y) if o2 == 0 else -y
        _wx(st, rd, result & mask(n), n)
        return

    if op2 & 0b1000:
        # Data-processing (3 source):  sf op54 11011 op31 Rm o0 Ra Rn Rd
        if _f(w, 30, 29):
            raise Unsupported("unallocated data-processing (3 source)")
        op31, o0, ra = _f(w, 23, 21), _f(w, 15, 15), _f(w, 14, 10)
        if op31 == 0:
            product = _rx(st, rn, n) * _rx(st, rm, n)
            acc = _rx(st, ra, n)
            result = acc - product if o0 else acc + product
        else:
            if not sf:
                raise Unsupported("long / high multiplies are 64-bit only")
            if op31 in (1, 5):
                if op31 == 1:
                    a, b = sext(_rx(st, rn, 32), 32), sext(_rx(st, rm, 32), 32)
                else:
                    a, b = _rx(st, rn, 32), _rx(st, rm, 32)
                acc = _rx(st, ra, 64)
                result = acc - a * b if o0 else acc + a * b
            elif op31 in (2, 6):
                if o0 or ra != 0b11111:
                    raise Unsupported("unallocated / unpredictable high multiply")
                if op31 == 2:
                    result = (sext(_rx(st, rn, 64), 64) * sext(_rx(st, rm, 64), 64)) >> 64
                else:
                    result = (_rx(st, rn, 64) * _rx(st, rm, 64)) >> 64
            else:
                raise Unsupported("unallocated data-processing (3 source)")
        _wx(st, rd, result & mask(n), n)
        return

    raise Unsupported("data-processing (register) class not implemented")


# ----------------------------------------------------------------------------------------
# Scalar floating point   (bits 28:25 == x111, bits 30:29 == 00)
# ----------------------------------------------------------------------------------------

def _fp(st: State, w: int) -> None:
    if _f(w, 30, 29) != 0:
        raise Unsupported("Advanced SIMD is not implemented")
    if _f(w, 28, 24) != 0b11110:
        raise Unsupported("FP 3-source / other FP class not implemented")
    sf = _f(w, 31, 31)
    ptype = _f(w, 23, 22)
    if ptype not in (0, 1):
        raise Unsupported("half precision / reserved FP type")
    dbl = ptype == 1
    esize = 64 if dbl else 32
    rd, rn, rm = _f(w, 4, 0), _f(w, 9, 5), _f(w, 20, 16)
    if _f(w, 21, 21) == 0:
        raise Unsupported("fixed-point conversions are not implemented")
    low6 = _f(w, 15, 10)

    if low6 == 0:
        # Conversion between FP and integer:  sf 0 S 11110 type 1 rmode opcode 000000 Rn Rd
        rmode, opcode = _f(w, 20, 19), _f(w, 18, 16)
        n = 64 if sf else 32
        if opcode in (2, 3) and rmode == 0:  # SCVTF / UCVTF
            i = _rx(st, rn, n)
            if opcode == 2:
                i = sext(i, n)
            _fp_write(st, rd, int_to_fp(i, dbl), dbl)
            return
        if opcode in (6, 7) and rmode == 0:  # FMOV to / from general register
            if bool(sf) != dbl:
                raise Unsupported("FMOV (general) width mismatch")
            if opcode == 6:
                _wx(st, rd, _rv(st, rn, esize), n)
            else:
                _wv(st, rd, _rx(st, rn, n), esize)
            return
        if opcode in (0, 1) or (rmode == 0 and opcode in (4, 5)):
            rounding = {0: "nearest_even", 1: "ceil", 2: "floor", 3: "zero"}[rmode]
            if opcode in (4, 5):
                rounding = "nearest_away"
            unsigned = opcode in (1, 5)
            _wx(st, rd, fp_to_int(_fp_read(st, rn, dbl), unsigned, n, rounding), n)
            return
        raise Unsupported("unallocated FP<->integer conversion")

    if sf:
        raise Unsupported("unallocated scalar FP encoding with M=1")

    if low6 & 0b11111 == 0b10000:
        # FP data-processing (1 source):  M 0 S 11110 type 1 opcode 10000 Rn Rd
        opcode = _f(w, 20, 15)
        if opcode == 0:
            _wv(st, rd, _rv(st, rn, esize), esize)
        elif opcode == 1:
            _wv(st, rd, _rv(st, rn, esize) & ~(1 << (esize - 1)), esize)
        elif opcode == 2:
            _wv(st, rd, _rv(st, rn, esize) ^ (1 << (esize - 1)), esize)
        elif opcode == 3:
            x = _fp_read(st, rn, dbl)
            y = _default_nan(dbl) if (math.isnan(x) or x < 0) else math.sqrt(x)  # sqrt(-0.0) is -0.0
            _fp_write(st, rd, _fp_round(y, dbl), dbl)
        elif opcode in (4, 5):  # FCVT to single / double
            to_double = opcode == 5
            if to_double == dbl:
                raise Unsupported("FCVT to the same precision is unallocated")
            _fp_write(st, rd, _fp_read(st, rn, dbl), to_double)
        else:
            raise Unsupported("FP 1-source opcode %d not implemented" % opcode)
        return

    if low6 & 0b1111 == 0b1000 and _f(w, 15, 14) == 0:
        # FP compare:  M 0 S 11110 type 1 Rm op 1000 Rn opcode2
        opcode2 = _f(w, 4, 0)
        if opcode2 & 0b111:
            raise Unsupported("unallocated FP compare")
        a = _fp_read(st, rn, dbl)
        if opcode2 & 0b01000:
            if rm != 0:
                raise Unsupported("FCMP #0.0 with Rm != 0")
            b = 0.0
        else:
            b = _fp_read(st, rm, dbl)
        st.nzcv = fp_compare_flags(a, b)
        return

    if low6 & 0b111 == 0b100:
        # FP immediate:  M 0 S 11110 type 1 imm8 100 imm5 Rd
        if _f(w, 9, 5) != 0:
            raise Unsupported("FP immediate with imm5 != 0")
        _fp_write(st, rd, vfp_expand_imm(_f(w, 20, 13)), dbl)
        return

    if low6 & 0b11 == 0b10:
        # FP data-processing (2 source):  M 0 S 11110 type 1 Rm opcode 10 Rn Rd
        opcode = _f(w, 15, 12)
        a, b = _fp_read(st, rn, dbl), _fp_read(st, rm, dbl)
        if opcode == 0:
            y = a * b
        elif opcode == 1:
            y = _fp_div(a, b, dbl)
        elif opcode == 2:
            y = a + b
        elif opcode == 3:
            y = a - b
        elif opcode == 4:
            y = _fp_max(a, b, False, dbl)
        elif opcode == 5:
            y = _fp_min(a, b, False, dbl)
        elif opcode == 6:
            y = _fp_max(a, b, True, dbl)
        elif opcode == 7:
            y = _fp_min(a, b, True, dbl)
        elif opcode == 8:
            y = -(a * b)
        else:
            raise Unsupported("FP 2-source opcode %d" % opcode)
        _fp_write(st, rd, _fp_round(y, dbl), dbl)
        return

    if low6 & 0b11 == 0b11:
        # FP conditional select:  M 0 S 11110 type 1 Rm cond 11 Rn Rd
        src = rn if condition_holds(_f(w, 15, 12), st.nzcv) else rm
        _wv(st, rd, _rv(st, src, esize), esize)
        return

    raise Unsupported("FP conditional compare / unallocated FP encoding")


# ----------------------------------------------------------------------------------------
# Top level
# ----------------------------------------------------------------------------------------

def step(state: State, word: int) -> State:
    """Execute ``word`` at ``state.pc`` and return the resulting state."""
    if not 0 <= word <= M64 >> 32:
        raise ValueError("instruction word out of range")
    st = state.copy()
    pc = st.pc
    st.pc = (pc + 4) & M64
    op0 = _f(word, 28, 25)
    if op0 & 0b1110 == 0b1000:
        _dp_imm(st, word, pc)
    elif op0 & 0b1110 == 0b1010:
        _branch(st, word, pc)
    elif op0 & 0b0101 == 0b0100:
        _ldst(st, word, pc)
    elif op0 & 0b0111 == 0b0101:
        _dp_reg(st, word)
    elif op0 & 0b0111 == 0b0111:
        _fp(st, word)
    else:
        raise Unsupported("reserved / SVE / SME encoding")
    return st


def run(state: State, words: Sequence[int]) -> State:
    """Execute a straight-line sequence (the PC must reach each word in turn)."""
    for w in words:
        state = step(state, w)
    return state
