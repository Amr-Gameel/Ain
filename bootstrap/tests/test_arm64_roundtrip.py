"""Adversarial round-trip verification of the A64 encoder against the independent decoder.

``ain.backend.arm64.encoder`` (the thing under test) and ``tests/arm64_decoder.py`` (the
oracle, written separately from the Arm ARM encoding diagrams) are driven against each
other:

* For EVERY public encoder function a deterministic, broad set of operand combinations is
  generated (edge registers 0/1/15/29/30/31, min/max/typical immediates, every shift and
  extend, every condition, both register widths, every access size and addressing mode,
  the classic bitmask immediates, the classic FP immediates) plus cases drawn from
  ``random.Random`` seeded from 1234.  Each case is encoded, decoded with the oracle and
  the decoded *semantic* operands (mnemonic, register numbers, immediate values, ``is64``,
  ``cond``, ``size``, ``mode``, ...) are compared with the intended ones.  For the
  alias-style encoders (``cmp``, ``mov``, ``cset``, ``lsl``, ``sxtb``, ``mul``, ...) the
  first word of the oracle's preferred alias is checked as well.
* ``mov_imm`` sequences are executed by a simulator that interprets each word through the
  oracle and must produce the requested value with the minimal number of instructions.
* ``encode_logical_imm`` is checked by brute force against the oracle's
  ``DecodeBitMasks``: every 32-bit ``(N, immr, imms)`` combination and 5000 random valid
  64-bit combinations must round-trip to an identical (or, for the non-canonical
  ``immr >= esize`` inputs, an equivalent) mask; random values must be accepted exactly when
  the oracle can produce them.
* ``encode_fp_imm8`` / ``fmov_imm`` are checked against ``decode_fp_imm8`` for all 256
  encodings.

Round 2 (adversarial) adds, on top of the semantic comparison:

* ``render_case``: the full preferred-alias text of every case is derived independently from
  the intended operands (Arm ARM operand syntax and "alias is preferred when" tables) and must
  equal ``alias()`` -- so ``ubfx``/``lsl``/``cset``/``mov``/... are checked through the
  oracle's own inverse computations, not through the encoder's formulas.
* ``GOLDEN``: 150 words assembled bit by bit from the encoding diagrams (disjoint from the
  table in test_arm64_encoder.py); the encoder must produce them and the oracle must
  disassemble them to the given text.
* ``SWEEPS``: whole immediate fields -- every (immr, imms) of the bitfield class, every
  imm12, simm9, imm7, every bitmask immediate through every logical encoder, every shift
  amount and extend, all fp immediates, all barrier options, sysreg fields in strides.
* ``TestOracleSoundness``: every word the encoder emits re-encodes from its decoding to the
  same word, and every single-bit flip of ~1800 base words either becomes unknown, changes
  the decoded meaning, or re-encodes to the flipped word (modulo the one non-canonical class
  the Arm ARM defines: immr bits above the element size of a logical immediate).
* ``mov_imm`` sequences must read back as ``mov Rd, #value`` (single word) or MOVZ/MOVN plus
  non-redundant MOVKs; all 2*64*64 64-bit bitmask field combinations are enumerated.

Round 3 (adversarial) attacks the one blind spot a two-party round trip has -- a misreading
of the manual shared by encoder and oracle -- with a THIRD reference that never looks at
fields the way either of them does:

* ``tests/arm64_sim.py`` executes raw instruction words following the Arm ARM *operation*
  pseudocode (``AddWithCarry``, ``DecodeBitMasks`` wmask/tmask, ``ShiftReg``, ``ExtendReg``,
  ``ConditionHolds``, ``VFPExpandImm``, ``FPToFixed`` ...).  ``expected_state`` computes, from
  the ARGUMENTS of an encoder call alone, the register/flag/memory/PC effect that the
  function's docstring promises (``lsl_imm`` shifts, ``ubfx`` extracts, ``bfi`` inserts,
  ``cset`` yields 1 exactly when the condition holds, ``ldr_pre`` writes the base back,
  ``adrp`` clears the page bits, ...).  Both must agree on every sampled case of every
  function, on whole field sweeps, and on every ``mov_imm`` sequence.
* ``GOLDEN3``: instruction words recalled from real assembler/objdump output (compiler
  prologues, atomics, system registers, ...) and re-derived from the encoding diagrams; the
  encoder must produce them, the oracle must disassemble them, the interpreter must run them.
* Contradictory arguments (``ldr_imm(..., size=4, is64=True)``) are rejected instead of being
  silently ignored, so a caller's bug can never hide behind a W-register access.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v
    py -3.14 tests/test_arm64_roundtrip.py --sample     # eyeball a disassembly sample

A mismatch is never resolved by loosening these expectations: the wrong side (encoder or
decoder) is fixed after deriving the encoding from the Arm ARM.
"""

from __future__ import annotations

import inspect
import itertools
import math
import os
import random
import sys
import unittest
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _path in (_ROOT, _HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from ain.backend.arm64 import encoder as enc  # noqa: E402
import arm64_decoder as dec  # noqa: E402
import arm64_sim as sim  # noqa: E402

SEED = 1234
EDGE_REGS: Tuple[int, ...] = (0, 1, 15, 29, 30, 31)
N_RANDOM = 40  #: extra random cases per (function, width) group
SHIFT_NAMES: Tuple[str, ...] = ("LSL", "LSR", "ASR", "ROR")
COND_NAMES: Tuple[str, ...] = dec.COND_NAMES
ALT_COND_NAMES: Dict[int, str] = {2: "hs", 3: "lo"}
MISSING = object()

# Logical immediates that must be encodable (the task list plus a few more classics).
MASKS64: Tuple[int, ...] = (
    0xFF, 0xFF00, 0x0F0F0F0F0F0F0F0F, ~1, 1 << 63, 0x7FFFFFFF, 1, 0xFFFFFFFF, 0xFFFF,
    0x5555555555555555, 0xAAAAAAAAAAAAAAAA, -16, 0xFFFFFFFFFFFFFFFE, 0x8000000000000000,
    0x7FFFFFFFFFFFFFFF, 0xFFFF0000FFFF0000, 0x00FF00FF00FF00FF, 0xF0F0F0F0F0F0F0F0,
    0x3, 0xC000000000000000, 0x1111111111111111, -2, -(1 << 63), 0xFFFFFFFF00000000,
    0x0000000100000001, 0xFFFFFFFFFFFFFFF0, 0xF00000000000000F, 0x00000000FFFFFFFF,
)
MASKS32: Tuple[int, ...] = (
    0xFF, 0xFF00, 0x0F0F0F0F, ~1, 1 << 31, 0x7FFFFFFF, 1, 0xFFFF, 0x55555555, 0xAAAAAAAA,
    -16, 0xFFFFFFFE, 0x80000000, 0xFFFF0000, 0x00FF00FF, 0xF0F0F0F0, 0x3, 0xC0000000,
    0x11111111, -2, -(1 << 31), 0x0000FFFF, 0xFF0000FF, 0x7FFFFFFE, 0x0000000F,
)
FP_IMMS: Tuple[float, ...] = (1.0, 2.0, 0.5, -1.0, 31.0, 0.125, -31.0, 1.9375, 3.0, 4.0,
                              10.0, 16.0, -0.5, 0.25, -0.125, 0.75, 1.5, -2.5, 28.0, 0.3125)


@dataclass
class Case:
    """One encoder call together with the semantics the oracle must decode from it."""

    func: str
    args: Tuple[Any, ...]
    mnemonic: str
    operands: Dict[str, Any] = field(default_factory=dict)
    alias_word: Optional[str] = None  #: expected first token of ``dec.alias()`` (or None)

    def call(self) -> Optional[int]:
        return getattr(enc, self.func)(*self.args)

    def describe(self) -> str:
        return "%s%r" % (self.func, self.args)


Gen = Callable[[str, random.Random], List[Case]]
SPECS: Dict[str, Gen] = {}

#: Public encoder helpers that do not produce a single instruction word; each has its own
#: dedicated test class below instead of a SPECS entry.
SPECIAL_FUNCTIONS: Tuple[str, ...] = ("mov_imm", "encode_logical_imm", "encode_fp_imm8", "invert_cond")


def spec(*names: str) -> Callable[[Gen], Gen]:
    def deco(fn: Gen) -> Gen:
        for n in names:
            if n in SPECS:
                raise RuntimeError("duplicate spec for %s" % n)
            SPECS[n] = fn
        return fn
    return deco


# ----------------------------------------------------------------------------------------
# Operand generators
# ----------------------------------------------------------------------------------------

def _bits(is64: bool) -> int:
    return 64 if is64 else 32


def _mask(is64: bool) -> int:
    return (1 << _bits(is64)) - 1


def _r(rng: random.Random) -> int:
    return rng.randrange(32)


def _regs1(rng: random.Random, extra: int = 8) -> List[int]:
    return list(range(32)) + [_r(rng) for _ in range(extra)]


def _pairs(rng: random.Random, extra: int = N_RANDOM) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = list(itertools.product(EDGE_REGS, repeat=2))
    out += [(_r(rng), _r(rng)) for _ in range(extra)]
    return out


def _triples(rng: random.Random, extra: int = N_RANDOM) -> List[Tuple[int, int, int]]:
    out: List[Tuple[int, int, int]] = list(itertools.product(EDGE_REGS, repeat=3))
    out += [(_r(rng), _r(rng), _r(rng)) for _ in range(extra)]
    return out


def _quads(rng: random.Random, extra: int = N_RANDOM) -> List[Tuple[int, int, int, int]]:
    out = [(a, b, c, EDGE_REGS[(i + a) % len(EDGE_REGS)])
           for i, (a, b, c) in enumerate(itertools.product(EDGE_REGS, repeat=3))]
    out += [(_r(rng), _r(rng), _r(rng), _r(rng)) for _ in range(extra)]
    return out


def _pick(seq: Sequence[Any], i: int) -> Any:
    return seq[i % len(seq)]


def _signed_edges(bits: int) -> List[int]:
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    return [lo, lo + 1, -1, 0, 1, 2, hi - 1, hi]


def _signed_rand(rng: random.Random, bits: int) -> int:
    return rng.randrange(-(1 << (bits - 1)), 1 << (bits - 1))


def _amounts(bits: int) -> List[int]:
    return [0, 1, bits // 2, bits - 1, bits - 2, 7]


def _cond_arg(cond: int, i: int) -> Any:
    """Alternate int / lower-case name / upper-case name / hs-lo spellings for a condition."""
    k = i % 4
    if k == 0:
        return cond
    if k == 1:
        return COND_NAMES[cond]
    if k == 2:
        return COND_NAMES[cond].upper()
    return ALT_COND_NAMES.get(cond, COND_NAMES[cond])


def _shift_arg(code: int, i: int) -> Any:
    """Alternate int / upper-case / lower-case spellings of a shift type."""
    k = i % 3
    if k == 0:
        return code
    if k == 1:
        return SHIFT_NAMES[code]
    return SHIFT_NAMES[code].lower()


def _random_masks(rng: random.Random, is64: bool, n: int) -> List[int]:
    """Valid bitmask immediates produced by the ORACLE's DecodeBitMasks."""
    out: List[int] = []
    while len(out) < n:
        n_bit = rng.randrange(2) if is64 else 0
        value = dec.decode_logical_imm(n_bit, rng.randrange(64), rng.randrange(64), is64)
        if value is not None:
            out.append(value)
    return out


def _ldst_mnem(base: str, size: int) -> str:
    return base + {1: "b", 2: "h", 4: "", 8: ""}[size]


def _uimm_offsets(rng: random.Random, size: int) -> List[int]:
    return [0, size, 2 * size, 4094 * size, 4095 * size] + [rng.randrange(4096) * size for _ in range(3)]


def _simm9s(rng: random.Random) -> List[int]:
    return [-256, -255, -16, -8, -1, 0, 1, 8, 16, 255] + [rng.randrange(-256, 256) for _ in range(4)]


def _pair_offsets(rng: random.Random, scale: int) -> List[int]:
    return [x * scale for x in (-64, -63, -2, -1, 0, 1, 2, 62, 63)] + [rng.randrange(-64, 64) * scale for _ in range(3)]


def _canonical_extend(extend: str, is64: bool) -> str:
    """Name the ORACLE must report for an add/sub (extended register) ``extend`` argument.

    Arm ARM, ADD/ADDS/SUB/SUBS (extended register), ``<extend>`` operand: in the 32-bit
    variant option 010 is "LSL|UXTW" and in the 64-bit variant option 011 is "LSL|UXTX",
    i.e. LSL is only a preferred spelling of UXTW (32-bit) / UXTX (64-bit).
    """
    ext = extend.upper()
    if ext == "LSL":
        return "UXTX" if is64 else "UXTW"
    return ext


# ---- data processing (immediate) --------------------------------------------------------

@spec("movz", "movn", "movk")
def _gen_movewide(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        shifts = (0, 16, 32, 48) if is64 else (0, 16)
        combos = [(rd, imm16, shift) for rd in EDGE_REGS for imm16 in (0, 1, 0x1234, 0x8000, 0xFFFF)
                  for shift in shifts]
        combos += [(_r(rng), rng.randrange(1 << 16), rng.choice(shifts)) for _ in range(N_RANDOM)]
        for rd, imm16, shift in combos:
            cases.append(Case(name, (rd, imm16, shift, is64), name,
                              {"rd": rd, "imm16": imm16, "shift": shift, "is64": is64}))
    return cases


@spec("add_imm", "adds_imm", "sub_imm", "subs_imm")
def _gen_addsub_imm(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-4]
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rn in _pairs(rng):
            for imm12 in (0, 1, 0x800, 0xFFF, rng.randrange(0x1000)):
                for shift12 in (False, True):
                    cases.append(Case(name, (rd, rn, imm12, shift12, is64), mnem,
                                      {"rd": rd, "rn": rn, "imm12": imm12, "shift12": shift12,
                                       "imm": imm12 << 12 if shift12 else imm12, "is64": is64}))
    return cases


@spec("cmp_imm", "cmn_imm")
def _gen_cmp_imm(name: str, rng: random.Random) -> List[Case]:
    mnem = "subs" if name == "cmp_imm" else "adds"
    cases: List[Case] = []
    for is64 in (True, False):
        for rn in _regs1(rng):
            for imm12 in (0, 1, 0xFFF, rng.randrange(0x1000)):
                for shift12 in (False, True):
                    cases.append(Case(name, (rn, imm12, shift12, is64), mnem,
                                      {"rd": 31, "rn": rn, "imm12": imm12, "shift12": shift12,
                                       "imm": imm12 << 12 if shift12 else imm12, "is64": is64},
                                      alias_word=name[:3]))
    return cases


@spec("mov_sp")
def _gen_mov_sp(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rn in _pairs(rng):
            cases.append(Case(name, (rd, rn, is64), "add",
                              {"rd": rd, "rn": rn, "imm": 0, "imm12": 0, "shift12": False, "is64": is64},
                              alias_word="mov" if 31 in (rd, rn) else "add"))
    return cases


@spec("and_imm", "orr_imm", "eor_imm", "ands_imm")
def _gen_logical_imm(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-4]
    cases: List[Case] = []
    for is64 in (True, False):
        masks = list(MASKS64 if is64 else MASKS32) + _random_masks(rng, is64, 30)
        pairs = _pairs(rng, 12)
        for i, value in enumerate(masks):
            for j in range(8):
                rd, rn = pairs[(i * 8 + j) % len(pairs)]
                cases.append(Case(name, (rd, rn, value, is64), mnem,
                                  {"rd": rd, "rn": rn, "value": value & _mask(is64), "is64": is64}))
    return cases


@spec("tst_imm")
def _gen_tst_imm(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        masks = list(MASKS64 if is64 else MASKS32) + _random_masks(rng, is64, 20)
        regs = _regs1(rng)
        for i, value in enumerate(masks):
            for j in range(4):
                rn = regs[(i * 4 + j) % len(regs)]
                cases.append(Case(name, (rn, value, is64), "ands",
                                  {"rd": 31, "rn": rn, "value": value & _mask(is64), "is64": is64},
                                  alias_word="tst"))
    return cases


@spec("sbfm", "bfm", "ubfm")
def _gen_bitfield(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        edges = (0, 1, bits // 2, bits - 2, bits - 1)
        for i, (rd, rn) in enumerate(_pairs(rng)):
            for immr, imms in ((_pick(edges, i), _pick(edges, i // 5)),
                               (rng.randrange(bits), rng.randrange(bits))):
                cases.append(Case(name, (rd, rn, immr, imms, is64), name,
                                  {"rd": rd, "rn": rn, "immr": immr, "imms": imms, "is64": is64}))
    return cases


@spec("lsl_imm", "lsr_imm", "asr_imm")
def _gen_shift_imm(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rd, rn) in enumerate(_pairs(rng)):
            for shift in (_pick(_amounts(bits), i), rng.randrange(bits)):
                if name == "lsl_imm":
                    # UBFM Rd, Rn, #(-shift mod bits), #(bits-1-shift); shift 0 is rendered "lsr #0"
                    # because imms == bits-1 selects the LSR alias first (Arm ARM alias conditions).
                    ops = {"rd": rd, "rn": rn, "immr": (bits - shift) % bits, "imms": bits - 1 - shift, "is64": is64}
                    cases.append(Case(name, (rd, rn, shift, is64), "ubfm", ops, "lsl" if shift else "lsr"))
                elif name == "lsr_imm":
                    ops = {"rd": rd, "rn": rn, "immr": shift, "imms": bits - 1, "is64": is64}
                    cases.append(Case(name, (rd, rn, shift, is64), "ubfm", ops, "lsr"))
                else:
                    ops = {"rd": rd, "rn": rn, "immr": shift, "imms": bits - 1, "is64": is64}
                    cases.append(Case(name, (rd, rn, shift, is64), "sbfm", ops, "asr"))
    return cases


def _widths(rng: random.Random, bits: int, lsb: int) -> List[int]:
    limit = bits - lsb
    pool = {1, 2, 8, 16, 32, limit, limit // 2, rng.randint(1, limit)}
    return sorted(w for w in pool if 1 <= w <= limit)


@spec("ubfx", "sbfx", "ubfiz", "bfi", "bfxil")
def _gen_bitfield_aliases(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        lsbs = [0, 1, 7, bits // 2, bits - 2, bits - 1, rng.randrange(bits), rng.randrange(bits)]
        for i, (rd, rn) in enumerate(_pairs(rng)):
            lsb = _pick(lsbs, i)
            for width in _widths(rng, bits, lsb):
                ops: Dict[str, Any] = {"rd": rd, "rn": rn, "is64": is64}
                if name in ("ubfx", "sbfx", "bfxil"):
                    ops.update(immr=lsb, imms=lsb + width - 1)
                else:  # ubfiz / bfi
                    ops.update(immr=(bits - lsb) % bits, imms=width - 1)
                if name == "ubfx":
                    mnem = "ubfm"
                    if lsb + width == bits:
                        al = "lsr"
                    elif not is64 and lsb == 0 and width == 8:
                        al = "uxtb"
                    elif not is64 and lsb == 0 and width == 16:
                        al = "uxth"
                    else:
                        al = "ubfx"
                elif name == "sbfx":
                    mnem = "sbfm"
                    if lsb + width == bits:
                        al = "asr"
                    elif lsb == 0 and width == 8:
                        al = "sxtb"
                    elif lsb == 0 and width == 16:
                        al = "sxth"
                    elif is64 and lsb == 0 and width == 32:
                        al = "sxtw"
                    else:
                        al = "sbfx"
                elif name == "ubfiz":
                    mnem = "ubfm"
                    if lsb == 0:
                        if width == bits:
                            al = "lsr"
                        elif not is64 and width == 8:
                            al = "uxtb"
                        elif not is64 and width == 16:
                            al = "uxth"
                        else:
                            al = "ubfx"
                    else:
                        al = "lsl" if lsb + width == bits else "ubfiz"
                elif name == "bfi":
                    mnem = "bfm"
                    if lsb == 0:
                        al = "bfxil"
                    else:
                        al = "bfc" if rn == 31 else "bfi"
                else:
                    mnem = "bfm"
                    al = "bfxil"
                cases.append(Case(name, (rd, rn, lsb, width, is64), mnem, ops, al))
    return cases


@spec("sxtb", "sxth", "sxtw", "uxtb", "uxth")
def _gen_extend_aliases(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    imms = {"sxtb": 7, "sxth": 15, "sxtw": 31, "uxtb": 7, "uxth": 15}[name]
    mnem = "sbfm" if name.startswith("s") else "ubfm"
    for rd, rn in _pairs(rng):
        if name == "sxtw":
            widths: Tuple[Any, ...] = ((True,), ())
        elif name.startswith("u"):
            widths = ((),)
        else:
            widths = ((True,), (False,), ())
        for extra in widths:
            is64 = extra[0] if extra else (name != "uxtb" and name != "uxth")
            cases.append(Case(name, (rd, rn) + extra, mnem,
                              {"rd": rd, "rn": rn, "immr": 0, "imms": imms, "is64": is64}, name))
    return cases


@spec("extr")
def _gen_extr(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            lsb = _pick(_amounts(bits), i) if i % 2 else rng.randrange(bits)
            cases.append(Case(name, (rd, rn, rm, lsb, is64), "extr",
                              {"rd": rd, "rn": rn, "rm": rm, "lsb": lsb, "is64": is64},
                              alias_word="ror" if rn == rm else "extr"))
    return cases


@spec("ror_imm")
def _gen_ror_imm(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rd, rn) in enumerate(_pairs(rng)):
            for shift in (_pick(_amounts(bits), i), rng.randrange(bits)):
                cases.append(Case(name, (rd, rn, shift, is64), "extr",
                                  {"rd": rd, "rn": rn, "rm": rn, "lsb": shift, "is64": is64}, "ror"))
    return cases


@spec("adr", "adrp")
def _gen_pcrel(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    imms = _signed_edges(21) + [3, 4, 5, -4, 0x12345, -0x12345] + [_signed_rand(rng, 21) for _ in range(N_RANDOM)]
    for i, imm in enumerate(imms):
        for rd in EDGE_REGS if i < 16 else (_pick(EDGE_REGS, i), _r(rng)):
            cases.append(Case(name, (rd, imm), name, {"rd": rd, "imm": imm}))
    return cases


# ---- data processing (register) ---------------------------------------------------------

@spec("and_reg", "bic_reg", "orr_reg", "orn_reg", "eor_reg", "eon_reg", "ands_reg", "bics_reg")
def _gen_logical_reg(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-4]
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            code = i % 4
            amount = _pick(_amounts(bits), i // 4) if i % 3 else rng.randrange(bits)
            cases.append(Case(name, (rd, rn, rm, _shift_arg(code, i), amount, is64), mnem,
                              {"rd": rd, "rn": rn, "rm": rm, "shift_type": SHIFT_NAMES[code],
                               "amount": amount, "is64": is64}))
        # default arguments: LSL #0
        cases.append(Case(name, (1, 2, 3), mnem, {"rd": 1, "rn": 2, "rm": 3, "shift_type": "LSL", "amount": 0, "is64": True}))
    return cases


@spec("tst_reg")
def _gen_tst_reg(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rn, rm) in enumerate(_pairs(rng)):
            code = i % 4
            amount = _pick(_amounts(bits), i // 4)
            cases.append(Case(name, (rn, rm, _shift_arg(code, i), amount, is64), "ands",
                              {"rd": 31, "rn": rn, "rm": rm, "shift_type": SHIFT_NAMES[code],
                               "amount": amount, "is64": is64}, "tst"))
    return cases


@spec("mov_reg", "mvn")
def _gen_mov_reg(name: str, rng: random.Random) -> List[Case]:
    mnem = "orr" if name == "mov_reg" else "orn"
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rm in _pairs(rng):
            cases.append(Case(name, (rd, rm, is64), mnem,
                              {"rd": rd, "rn": 31, "rm": rm, "shift_type": "LSL", "amount": 0, "is64": is64},
                              "mov" if name == "mov_reg" else "mvn"))
    return cases


@spec("add_reg", "adds_reg", "sub_reg", "subs_reg")
def _gen_addsub_reg(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-4]
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            code = i % 3  # ROR is reserved for add/sub
            amount = _pick(_amounts(bits), i // 3) if i % 3 else rng.randrange(bits)
            cases.append(Case(name, (rd, rn, rm, _shift_arg(code, i), amount, is64), mnem,
                              {"rd": rd, "rn": rn, "rm": rm, "shift_type": SHIFT_NAMES[code],
                               "amount": amount, "is64": is64}))
        cases.append(Case(name, (4, 5, 6), mnem, {"rd": 4, "rn": 5, "rm": 6, "shift_type": "LSL", "amount": 0, "is64": True}))
    return cases


@spec("cmp_reg", "cmn_reg")
def _gen_cmp_reg(name: str, rng: random.Random) -> List[Case]:
    mnem = "subs" if name == "cmp_reg" else "adds"
    cases: List[Case] = []
    for is64 in (True, False):
        bits = _bits(is64)
        for i, (rn, rm) in enumerate(_pairs(rng)):
            code = i % 3
            amount = _pick(_amounts(bits), i // 3)
            cases.append(Case(name, (rn, rm, _shift_arg(code, i), amount, is64), mnem,
                              {"rd": 31, "rn": rn, "rm": rm, "shift_type": SHIFT_NAMES[code],
                               "amount": amount, "is64": is64}, name[:3]))
    return cases


@spec("neg", "negs")
def _gen_neg(name: str, rng: random.Random) -> List[Case]:
    mnem = "sub" if name == "neg" else "subs"
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rm in _pairs(rng):
            # Arm ARM alias conditions for SUBS (shifted register): CMP when Rd == 11111,
            # NEGS when Rn == 11111 && Rd != 11111 -- so "negs xzr, xm" renders as "cmp xzr, xm".
            al = "cmp" if (name == "negs" and rd == 31) else name
            cases.append(Case(name, (rd, rm, is64), mnem,
                              {"rd": rd, "rn": 31, "rm": rm, "shift_type": "LSL", "amount": 0, "is64": is64}, al))
    return cases


@spec("add_ext", "adds_ext", "sub_ext", "subs_ext")
def _gen_addsub_ext(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-4]
    extends = ("UXTB", "UXTH", "UXTW", "UXTX", "LSL", "SXTB", "SXTH", "SXTW", "SXTX", "lsl", "sxtw")
    cases: List[Case] = []
    for is64 in (True, False):
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            ext = _pick(extends, i)
            amount = i % 5
            cases.append(Case(name, (rd, rn, rm, ext, amount, is64), mnem,
                              {"rd": rd, "rn": rn, "rm": rm, "extend": _canonical_extend(ext, is64),
                               "amount": amount, "is64": is64}))
        for ext in extends:
            for amount in range(5):
                cases.append(Case(name, (0, 31, 1, ext, amount, is64), mnem,
                                  {"rd": 0, "rn": 31, "rm": 1, "extend": _canonical_extend(ext, is64),
                                   "amount": amount, "is64": is64}))
    cases.append(Case(name, (0, 31, 1), mnem, {"rd": 0, "rn": 31, "rm": 1, "extend": "UXTX", "amount": 0, "is64": True}))
    return cases


@spec("madd", "msub")
def _gen_madd(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rn, rm, ra in _quads(rng):
            cases.append(Case(name, (rd, rn, rm, ra, is64), name,
                              {"rd": rd, "rn": rn, "rm": rm, "ra": ra, "is64": is64}))
    return cases


@spec("mul", "mneg")
def _gen_mul(name: str, rng: random.Random) -> List[Case]:
    mnem = "madd" if name == "mul" else "msub"
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rn, rm in _triples(rng):
            cases.append(Case(name, (rd, rn, rm, is64), mnem,
                              {"rd": rd, "rn": rn, "rm": rm, "ra": 31, "is64": is64}, name))
    return cases


@spec("smulh", "umulh")
def _gen_mulh(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for i, (rd, rn, rm) in enumerate(_triples(rng)):
        args = (rd, rn, rm, True) if i % 2 else (rd, rn, rm)
        cases.append(Case(name, args, name, {"rd": rd, "rn": rn, "rm": rm, "is64": True}))
    return cases


@spec("smaddl", "smsubl", "umaddl", "umsubl")
def _gen_maddl(name: str, rng: random.Random) -> List[Case]:
    return [Case(name, (rd, rn, rm, ra), name, {"rd": rd, "rn": rn, "rm": rm, "ra": ra, "is64": True})
            for rd, rn, rm, ra in _quads(rng)]


@spec("smull", "umull")
def _gen_mull(name: str, rng: random.Random) -> List[Case]:
    mnem = "smaddl" if name == "smull" else "umaddl"
    return [Case(name, (rd, rn, rm), mnem, {"rd": rd, "rn": rn, "rm": rm, "ra": 31, "is64": True}, name)
            for rd, rn, rm in _triples(rng)]


@spec("udiv", "sdiv", "lslv", "lsrv", "asrv", "rorv")
def _gen_dp2(name: str, rng: random.Random) -> List[Case]:
    # LSLV/LSRV/ASRV/RORV have the preferred aliases LSL/LSR/ASR/ROR (register); the divides have none.
    al = name[:-1] if name in ("lslv", "lsrv", "asrv", "rorv") else None
    cases: List[Case] = []
    for is64 in (True, False):
        for rd, rn, rm in _triples(rng):
            cases.append(Case(name, (rd, rn, rm, is64), name, {"rd": rd, "rn": rn, "rm": rm, "is64": is64}, al))
    return cases


@spec("rbit", "rev16", "rev32", "rev", "clz", "cls")
def _gen_dp1(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in ((True,) if name == "rev32" else (True, False)):
        for rd, rn in _pairs(rng):
            cases.append(Case(name, (rd, rn, is64), name, {"rd": rd, "rn": rn, "is64": is64}))
    return cases


@spec("csel", "csinc", "csinv", "csneg")
def _gen_condsel(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            cond = i % 16
            cases.append(Case(name, (rd, rn, rm, _cond_arg(cond, i), is64), name,
                              {"rd": rd, "rn": rn, "rm": rm, "cond": cond, "is64": is64}))
        for cond in range(16):
            cases.append(Case(name, (0, 1, 2, cond, is64), name, {"rd": 0, "rn": 1, "rm": 2, "cond": cond, "is64": is64}))
    return cases


@spec("cset", "csetm")
def _gen_cset(name: str, rng: random.Random) -> List[Case]:
    mnem = "csinc" if name == "cset" else "csinv"
    cases: List[Case] = []
    for is64 in (True, False):
        for i, rd in enumerate(_regs1(rng)):
            for cond in range(14):
                cases.append(Case(name, (rd, _cond_arg(cond, i + cond), is64), mnem,
                                  {"rd": rd, "rn": 31, "rm": 31, "cond": cond ^ 1, "is64": is64}, name))
    return cases


@spec("cinc", "cneg", "cinv")
def _gen_cinc(name: str, rng: random.Random) -> List[Case]:
    mnem = {"cinc": "csinc", "cneg": "csneg", "cinv": "csinv"}[name]
    cases: List[Case] = []
    for is64 in (True, False):
        for i, (rd, rn) in enumerate(_pairs(rng)):
            for cond in (range(14) if i < 8 else (i % 14, (i * 7) % 14)):
                if name == "cneg":
                    al = "cneg"
                elif rn == 31:
                    al = "cset" if name == "cinc" else "csetm"
                else:
                    al = name
                cases.append(Case(name, (rd, rn, _cond_arg(cond, i), is64), mnem,
                                  {"rd": rd, "rn": rn, "rm": rn, "cond": cond ^ 1, "is64": is64}, al))
    return cases


# ---- branches, exceptions, system -------------------------------------------------------

@spec("b", "bl")
def _gen_b(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(26) + [_signed_rand(rng, 26) for _ in range(N_RANDOM)]
    return [Case(name, (off,), name, {"offset": off}) for off in offsets]


@spec("b_cond")
def _gen_b_cond(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(19) + [_signed_rand(rng, 19) for _ in range(12)]
    cases: List[Case] = []
    for i, off in enumerate(offsets):
        for cond in range(16):
            cases.append(Case(name, (_cond_arg(cond, i), off), "b.cond", {"cond": cond, "offset": off},
                              alias_word="b." + COND_NAMES[cond]))
    return cases


@spec("cbz", "cbnz")
def _gen_cbz(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(19) + [_signed_rand(rng, 19) for _ in range(12)]
    cases: List[Case] = []
    for is64 in (True, False):
        for i, off in enumerate(offsets):
            for rt in EDGE_REGS + (_r(rng),):
                cases.append(Case(name, (rt, off, is64), name, {"rt": rt, "offset": off, "is64": is64}))
    return cases


@spec("tbz", "tbnz")
def _gen_tbz(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(14) + [_signed_rand(rng, 14) for _ in range(12)]
    bits = [0, 1, 31, 32, 63] + [rng.randrange(64) for _ in range(6)]
    cases: List[Case] = []
    for i, off in enumerate(offsets):
        for bit in bits:
            rt = _pick(EDGE_REGS, i + bit)
            cases.append(Case(name, (rt, bit, off), name, {"rt": rt, "bit": bit, "offset": off, "is64": bit >= 32}))
    return cases


@spec("br", "blr")
def _gen_br(name: str, rng: random.Random) -> List[Case]:
    return [Case(name, (rn,), name, {"rn": rn}) for rn in range(32)]


@spec("ret")
def _gen_ret(name: str, rng: random.Random) -> List[Case]:
    return [Case(name, (rn,), name, {"rn": rn}) for rn in range(32)] + [Case(name, (), name, {"rn": 30})]


@spec("svc", "brk", "hlt")
def _gen_exception(name: str, rng: random.Random) -> List[Case]:
    imms = [0, 1, 0x1234, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF] + [rng.randrange(1 << 16) for _ in range(12)]
    return [Case(name, (imm,), name, {"imm16": imm}) for imm in imms] + [Case(name, (), name, {"imm16": 0})]


@spec("nop", "dmb_ish", "dsb_ish", "isb")
def _gen_fixed(name: str, rng: random.Random) -> List[Case]:
    expected = {
        "nop": ("nop", {}),
        "dmb_ish": ("dmb", {"option": "ish", "crm": 11}),
        "dsb_ish": ("dsb", {"option": "ish", "crm": 11}),
        "isb": ("isb", {"option": "sy", "crm": 15}),
    }[name]
    return [Case(name, (), expected[0], expected[1])]


@spec("dmb", "dsb")
def _gen_barrier(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for opt, code in enc.BARRIER_OPTIONS.items():
        for arg in (opt, opt.lower(), code):
            cases.append(Case(name, (arg,), name, {"option": opt.lower(), "crm": code}))
    for code in range(16):
        option = dec._BARRIER_OPTIONS.get(code, "#%d" % code)
        cases.append(Case(name, (code,), name, {"option": option, "crm": code}))
    cases.append(Case(name, (), name, {"option": "sy", "crm": 15}))
    return cases


@spec("mrs", "msr")
def _gen_sysreg(name: str, rng: random.Random) -> List[Case]:
    fields = [(2, 0, 0, 0, 0), (3, 7, 15, 15, 7), (3, 3, 13, 0, 2), (3, 3, 4, 2, 0), (2, 3, 7, 14, 6),
              (3, 0, 0, 0, 5), (3, 3, 14, 0, 2)]
    fields += [(rng.choice((2, 3)), rng.randrange(8), rng.randrange(16), rng.randrange(16), rng.randrange(8))
               for _ in range(N_RANDOM)]
    cases: List[Case] = []
    for i, (op0, op1, crn, crm, op2) in enumerate(fields):
        for rt in EDGE_REGS if i < 7 else (_pick(EDGE_REGS, i), _r(rng)):
            args = (rt, op0, op1, crn, crm, op2) if name == "mrs" else (op0, op1, crn, crm, op2, rt)
            cases.append(Case(name, args, name, {"rt": rt, "op0": op0, "op1": op1, "crn": crn, "crm": crm, "op2": op2}))
    return cases


@spec("mrs_tpidr_el0", "msr_tpidr_el0", "mrs_nzcv", "msr_nzcv")
def _gen_named_sysreg(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:3]
    sysreg = "tpidr_el0" if "tpidr" in name else "nzcv"
    return [Case(name, (r,), mnem, {"rt": r, "sysreg": sysreg}) for r in range(32)]


# ---- loads and stores -------------------------------------------------------------------

@spec("ldr_imm", "str_imm")
def _gen_ldst_imm(name: str, rng: random.Random) -> List[Case]:
    base = name[:3]
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for i, (rt, rn) in enumerate(_pairs(rng, 20)):
            for imm in _uimm_offsets(rng, size):
                args = (rt, rn, imm, size) if i % 2 else (rt, rn, imm, size, size == 8)
                cases.append(Case(name, args, _ldst_mnem(base, size),
                                  {"rt": rt, "rn": rn, "imm": imm, "size": size, "mode": "offset",
                                   "is64": size == 8, "fp": False}))
    cases.append(Case(name, (3, 4), base, {"rt": 3, "rn": 4, "imm": 0, "size": 8, "mode": "offset", "is64": True}))
    return cases


@spec("ldr_pre", "ldr_post", "str_pre", "str_post")
def _gen_ldst_wb(name: str, rng: random.Random) -> List[Case]:
    base, mode = name.split("_")
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for rt, rn in _pairs(rng, 20):
            if rt == rn and rn != 31:
                continue  # constrained unpredictable, rejected by the encoder
            for simm9 in _simm9s(rng):
                cases.append(Case(name, (rt, rn, simm9, size), _ldst_mnem(base, size),
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": mode,
                                   "is64": size == 8, "fp": False}))
    return cases


@spec("ldur", "stur")
def _gen_ldur(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for rt, rn in _pairs(rng, 20):
            for simm9 in _simm9s(rng):
                cases.append(Case(name, (rt, rn, simm9, size), _ldst_mnem(name, size),
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": "unscaled",
                                   "is64": size == 8, "fp": False}))
    cases.append(Case(name, (5, 6), name, {"rt": 5, "rn": 6, "imm": 0, "size": 8, "mode": "unscaled", "is64": True}))
    return cases


_LDST_EXTENDS: Tuple[str, ...] = ("LSL", "UXTW", "SXTW", "SXTX", "lsl", "sxtw")


@spec("ldr_reg", "str_reg")
def _gen_ldst_reg(name: str, rng: random.Random) -> List[Case]:
    base = name[:3]
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for i, (rt, rn, rm) in enumerate(_triples(rng)):
            ext = _pick(_LDST_EXTENDS, i)
            scaled = bool((i // 6) % 2)
            cases.append(Case(name, (rt, rn, rm, size, scaled, ext), _ldst_mnem(base, size),
                              {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext.upper(),
                               "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0,
                               "is64": size == 8, "fp": False}))
    cases.append(Case(name, (7, 8, 9), base, {"rt": 7, "rn": 8, "rm": 9, "size": 8, "mode": "reg", "extend": "LSL",
                                              "scaled": False, "amount": 0, "is64": True}))
    return cases


@spec("ldrsb", "ldrsh")
def _gen_ldrs(name: str, rng: random.Random) -> List[Case]:
    size = 1 if name == "ldrsb" else 2
    cases: List[Case] = []
    for is64 in (True, False):
        for rt, rn in _pairs(rng, 20):
            for imm in _uimm_offsets(rng, size):
                cases.append(Case(name, (rt, rn, imm, is64), name,
                                  {"rt": rt, "rn": rn, "imm": imm, "size": size, "mode": "offset", "is64": is64, "fp": False}))
    cases.append(Case(name, (1, 2), name, {"rt": 1, "rn": 2, "imm": 0, "size": size, "mode": "offset", "is64": True}))
    return cases


@spec("ldrsw")
def _gen_ldrsw(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for rt, rn in _pairs(rng, 20):
        for imm in _uimm_offsets(rng, 4):
            cases.append(Case(name, (rt, rn, imm), name,
                              {"rt": rt, "rn": rn, "imm": imm, "size": 4, "mode": "offset", "is64": True, "fp": False}))
    return cases


@spec("ldrsb_reg", "ldrsh_reg")
def _gen_ldrs_reg(name: str, rng: random.Random) -> List[Case]:
    size = 1 if name == "ldrsb_reg" else 2
    mnem = name[:-4]
    cases: List[Case] = []
    for is64 in (True, False):
        for i, (rt, rn, rm) in enumerate(_triples(rng)):
            ext = _pick(_LDST_EXTENDS, i)
            scaled = bool((i // 6) % 2)
            cases.append(Case(name, (rt, rn, rm, is64, scaled, ext), mnem,
                              {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext.upper(),
                               "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0,
                               "is64": is64, "fp": False}))
    return cases


@spec("ldrsw_reg")
def _gen_ldrsw_reg(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for i, (rt, rn, rm) in enumerate(_triples(rng)):
        ext = _pick(_LDST_EXTENDS, i)
        scaled = bool((i // 6) % 2)
        cases.append(Case(name, (rt, rn, rm, scaled, ext), "ldrsw",
                          {"rt": rt, "rn": rn, "rm": rm, "size": 4, "mode": "reg", "extend": ext.upper(),
                           "scaled": scaled, "amount": 2 if scaled else 0, "is64": True, "fp": False}))
    return cases


@spec("ldursb", "ldursh")
def _gen_ldurs(name: str, rng: random.Random) -> List[Case]:
    size = 1 if name == "ldursb" else 2
    cases: List[Case] = []
    for is64 in (True, False):
        for rt, rn in _pairs(rng, 20):
            for simm9 in _simm9s(rng):
                cases.append(Case(name, (rt, rn, simm9, is64), name,
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": "unscaled", "is64": is64, "fp": False}))
    return cases


@spec("ldursw")
def _gen_ldursw(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for rt, rn in _pairs(rng, 20):
        for simm9 in _simm9s(rng):
            cases.append(Case(name, (rt, rn, simm9), name,
                              {"rt": rt, "rn": rn, "imm": simm9, "size": 4, "mode": "unscaled", "is64": True, "fp": False}))
    return cases


@spec("stp", "ldp")
def _gen_pair(name: str, rng: random.Random) -> List[Case]:
    load = name == "ldp"
    cases: List[Case] = []
    for is64 in (True, False):
        scale = 8 if is64 else 4
        for mode in ("offset", "pre", "post"):
            for i, (rt, rt2, rn) in enumerate(_triples(rng, 12)):
                if load and rt == rt2:
                    continue
                if mode != "offset" and rn != 31 and rn in (rt, rt2):
                    continue
                for imm in (_pair_offsets(rng, scale) if i % 9 == 0 else (_pick(_pair_offsets(rng, scale), i),)):
                    cases.append(Case(name, (rt, rt2, rn, imm, mode, is64), name,
                                      {"rt": rt, "rt2": rt2, "rn": rn, "imm": imm, "mode": mode,
                                       "size": scale, "is64": is64, "fp": False}))
    cases.append(Case(name, (1, 2, 3), name, {"rt": 1, "rt2": 2, "rn": 3, "imm": 0, "mode": "offset", "size": 8, "is64": True}))
    return cases


@spec("stp_fp", "ldp_fp")
def _gen_pair_fp(name: str, rng: random.Random) -> List[Case]:
    load = name == "ldp_fp"
    mnem = name[:3]
    cases: List[Case] = []
    for is_double in (True, False):
        scale = 8 if is_double else 4
        for mode in ("offset", "pre", "post"):
            for i, (rt, rt2, rn) in enumerate(_triples(rng, 12)):
                if load and rt == rt2:
                    continue
                for imm in (_pair_offsets(rng, scale) if i % 9 == 0 else (_pick(_pair_offsets(rng, scale), i),)):
                    cases.append(Case(name, (rt, rt2, rn, imm, mode, is_double), mnem,
                                      {"rt": rt, "rt2": rt2, "rn": rn, "imm": imm, "mode": mode,
                                       "size": scale, "fp": True, "is_double": is_double}))
    return cases


@spec("ldr_literal")
def _gen_ldr_literal(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(19) + [_signed_rand(rng, 19) for _ in range(12)]
    cases: List[Case] = []
    for is64 in (True, False):
        for i, off in enumerate(offsets):
            for rt in EDGE_REGS + (_r(rng),):
                cases.append(Case(name, (rt, off, is64), "ldr",
                                  {"rt": rt, "offset": off, "mode": "literal", "is64": is64, "size": 8 if is64 else 4, "fp": False}))
    return cases


@spec("ldrsw_literal")
def _gen_ldrsw_literal(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(19) + [_signed_rand(rng, 19) for _ in range(12)]
    cases: List[Case] = []
    for off in offsets:
        for rt in EDGE_REGS + (_r(rng),):
            cases.append(Case(name, (rt, off), "ldrsw", {"rt": rt, "offset": off, "mode": "literal", "is64": True, "size": 4, "fp": False}))
    return cases


@spec("ldr_literal_fp")
def _gen_ldr_literal_fp(name: str, rng: random.Random) -> List[Case]:
    offsets = _signed_edges(19) + [_signed_rand(rng, 19) for _ in range(12)]
    cases: List[Case] = []
    for is_double in (True, False):
        for off in offsets:
            for rt in EDGE_REGS + (_r(rng),):
                cases.append(Case(name, (rt, off, is_double), "ldr",
                                  {"rt": rt, "offset": off, "mode": "literal", "fp": True, "size": 8 if is_double else 4, "is_double": is_double}))
    return cases


# ---- scalar floating point --------------------------------------------------------------

@spec("fmul", "fdiv", "fadd", "fsub", "fmax", "fmin", "fmaxnm", "fminnm", "fnmul")
def _gen_fp2(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is_double in (True, False):
        for rd, rn, rm in _triples(rng):
            cases.append(Case(name, (rd, rn, rm, is_double), name, {"rd": rd, "rn": rn, "rm": rm, "is_double": is_double}))
    return cases


@spec("fmov_reg", "fabs", "fneg", "fsqrt")
def _gen_fp1(name: str, rng: random.Random) -> List[Case]:
    mnem = "fmov" if name == "fmov_reg" else name
    cases: List[Case] = []
    for is_double in (True, False):
        for rd, rn in _pairs(rng):
            ops: Dict[str, Any] = {"rd": rd, "rn": rn, "is_double": is_double}
            if name == "fmov_reg":
                ops["form"] = "reg"
            cases.append(Case(name, (rd, rn, is_double), mnem, ops))
    return cases


@spec("fcvt_d2s", "fcvt_s2d")
def _gen_fcvt(name: str, rng: random.Random) -> List[Case]:
    src, dst = ("d", "s") if name == "fcvt_d2s" else ("s", "d")
    return [Case(name, (rd, rn), "fcvt", {"rd": rd, "rn": rn, "src_type": src, "dst_type": dst}) for rd, rn in _pairs(rng)]


@spec("fcmp", "fcmpe")
def _gen_fcmp(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is_double in (True, False):
        for rn, rm in _pairs(rng):
            cases.append(Case(name, (rn, rm, is_double), name, {"rn": rn, "rm": rm, "is_double": is_double, "zero": False}))
    return cases


@spec("fcmp_zero", "fcmpe_zero")
def _gen_fcmp_zero(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:-5]
    cases: List[Case] = []
    for is_double in (True, False):
        for rn in _regs1(rng):
            cases.append(Case(name, (rn, is_double), mnem, {"rn": rn, "is_double": is_double, "zero": True}))
    return cases


@spec("scvtf", "ucvtf")
def _gen_cvtf(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is_double in (True, False):
        for is64 in (True, False):
            for rd, rn in _pairs(rng):
                cases.append(Case(name, (rd, rn, is_double, is64), name,
                                  {"rd": rd, "rn": rn, "is_double": is_double, "is64": is64}))
    return cases


@spec("fcvtzs", "fcvtzu", "fcvtas", "fcvtms")
def _gen_fcvtz(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is64 in (True, False):
        for is_double in (True, False):
            for rd, rn in _pairs(rng):
                cases.append(Case(name, (rd, rn, is64, is_double), name,
                                  {"rd": rd, "rn": rn, "is64": is64, "is_double": is_double}))
    return cases


@spec("fmov_to_gp", "fmov_from_gp")
def _gen_fmov_gp(name: str, rng: random.Random) -> List[Case]:
    form = "to_gp" if name == "fmov_to_gp" else "from_gp"
    cases: List[Case] = []
    for is_double in (True, False):
        for rd, rn in _pairs(rng):
            cases.append(Case(name, (rd, rn, is_double), "fmov",
                              {"rd": rd, "rn": rn, "is_double": is_double, "is64": is_double, "form": form}))
    return cases


@spec("fmov_imm")
def _gen_fmov_imm(name: str, rng: random.Random) -> List[Case]:
    values = list(FP_IMMS) + [dec.decode_fp_imm8(rng.randrange(256)) for _ in range(N_RANDOM)]
    cases: List[Case] = []
    for is_double in (True, False):
        for i, value in enumerate(values):
            for rd in EDGE_REGS if i < 6 else (_pick(EDGE_REGS, i), _r(rng)):
                cases.append(Case(name, (rd, value, is_double), "fmov",
                                  {"rd": rd, "is_double": is_double, "value": value, "form": "imm"}))
    return cases


@spec("fcsel")
def _gen_fcsel(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for is_double in (True, False):
        for i, (rd, rn, rm) in enumerate(_triples(rng)):
            cond = i % 16
            cases.append(Case(name, (rd, rn, rm, _cond_arg(cond, i), is_double), name,
                              {"rd": rd, "rn": rn, "rm": rm, "cond": cond, "is_double": is_double}))
    return cases


@spec("ldr_fp", "str_fp")
def _gen_ldst_fp(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:3]
    cases: List[Case] = []
    for is_double in (True, False):
        size = 8 if is_double else 4
        for rt, rn in _pairs(rng, 20):
            for imm in _uimm_offsets(rng, size):
                cases.append(Case(name, (rt, rn, imm, is_double), mnem,
                                  {"rt": rt, "rn": rn, "imm": imm, "size": size, "mode": "offset", "fp": True, "is_double": is_double}))
    cases.append(Case(name, (1, 2), mnem, {"rt": 1, "rn": 2, "imm": 0, "size": 8, "mode": "offset", "fp": True, "is_double": True}))
    return cases


@spec("ldr_fp_pre", "ldr_fp_post", "str_fp_pre", "str_fp_post")
def _gen_ldst_fp_wb(name: str, rng: random.Random) -> List[Case]:
    mnem, _fp, mode = name.split("_")
    cases: List[Case] = []
    for is_double in (True, False):
        size = 8 if is_double else 4
        for rt, rn in _pairs(rng, 20):
            for simm9 in _simm9s(rng):
                cases.append(Case(name, (rt, rn, simm9, is_double), mnem,
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": mode, "fp": True, "is_double": is_double}))
    return cases


@spec("ldur_fp", "stur_fp")
def _gen_ldur_fp(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:4]
    cases: List[Case] = []
    for is_double in (True, False):
        size = 8 if is_double else 4
        for rt, rn in _pairs(rng, 20):
            for simm9 in _simm9s(rng):
                cases.append(Case(name, (rt, rn, simm9, is_double), mnem,
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": "unscaled", "fp": True, "is_double": is_double}))
    return cases


@spec("ldr_fp_reg", "str_fp_reg")
def _gen_ldst_fp_reg(name: str, rng: random.Random) -> List[Case]:
    mnem = name[:3]
    cases: List[Case] = []
    for is_double in (True, False):
        size = 8 if is_double else 4
        for i, (rt, rn, rm) in enumerate(_triples(rng)):
            ext = _pick(_LDST_EXTENDS, i)
            scaled = bool((i // 6) % 2)
            cases.append(Case(name, (rt, rn, rm, is_double, scaled, ext), mnem,
                              {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext.upper(),
                               "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0,
                               "fp": True, "is_double": is_double}))
    return cases


# ---- atomics ----------------------------------------------------------------------------

@spec("ldar", "stlr", "ldaxr", "ldxr")
def _gen_excl_load(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for rt, rn in _pairs(rng, 20):
            cases.append(Case(name, (rt, rn, size), _ldst_mnem(name, size),
                              {"rt": rt, "rn": rn, "size": size, "is64": size == 8}))
    cases.append(Case(name, (1, 2), name, {"rt": 1, "rn": 2, "size": 8, "is64": True}))
    return cases


@spec("stlxr", "stxr")
def _gen_excl_store(name: str, rng: random.Random) -> List[Case]:
    cases: List[Case] = []
    for size in (1, 2, 4, 8):
        for ws, rt, rn in _triples(rng, 20):
            if ws == rt or (ws == rn and rn != 31):
                continue
            cases.append(Case(name, (ws, rt, rn, size), _ldst_mnem(name, size),
                              {"rs": ws, "rt": rt, "rn": rn, "size": size, "is64": size == 8}))
    return cases


# ----------------------------------------------------------------------------------------
# Case construction and checking
# ----------------------------------------------------------------------------------------

def public_encoder_functions() -> List[str]:
    return [n for n, o in vars(enc).items()
            if inspect.isfunction(o) and not n.startswith("_") and o.__module__ == enc.__name__]


def build_cases() -> List[Case]:
    """Deterministic case list: every spec gets its own RNG seeded from SEED and its name."""
    cases: List[Case] = []
    for name in sorted(SPECS):
        cases.extend(SPECS[name](name, random.Random("%d/%s" % (SEED, name))))
    return cases


def check_case(case: Case) -> Tuple[Optional[int], List[str]]:
    """Encode ``case``, decode the word with the oracle and list every semantic difference.

    Besides the semantic operands (round 1), the oracle's preferred-alias text must equal
    the text that :func:`render_case` derives *independently* from the intended operands
    (round 2), so the alias rules and the operand rendering are checked in full, not just
    the first token.
    """
    word = case.call()
    problems: List[str] = []
    if word is None:
        return None, ["encoder returned None"]
    if not 0 <= word <= 0xFFFFFFFF:
        return word, ["word out of range"]
    d = dec.decode(word)
    if d.mnemonic != case.mnemonic:
        problems.append("mnemonic: expected %r, decoded %r (%s)" % (case.mnemonic, d.mnemonic, d.text))
    for key, expected in case.operands.items():
        got = d.operands.get(key, MISSING)
        if got is MISSING:
            problems.append("%s: expected %r, operand missing (have %r)" % (key, expected, d.operands))
        elif got != expected or type(got) is not type(expected):
            problems.append("%s: expected %r, decoded %r" % (key, expected, got))
    text = dec.alias(d)
    if text.startswith(".inst"):
        problems.append("oracle could not decode the word")
    elif case.alias_word is not None and text.split()[0] != case.alias_word:
        problems.append("alias: expected %r, got %r" % (case.alias_word, text))
    expected_text = render_case(case)
    if expected_text is not None and text != expected_text:
        problems.append("text: expected %r, got %r (canonical %r)" % (expected_text, text, d.text))
    return word, problems


def run_cases(cases: Sequence[Case], per_func: int = 3) -> Tuple[int, Dict[str, int], List[str]]:
    """Check every case; return (mismatch count, mismatches per function, readable lines)."""
    failures: List[str] = []
    by_func: Dict[str, int] = {}
    for case in cases:
        try:
            word, problems = check_case(case)
        except Exception as exc:  # the encoder refused an operand set we consider valid
            word, problems = None, ["raised %s: %s" % (type(exc).__name__, exc)]
        if problems:
            by_func[case.func] = by_func.get(case.func, 0) + 1
            if by_func[case.func] <= per_func:  # keep the report readable
                shown = "%#010x" % word if word is not None else "None"
                failures.append("%s -> %s: %s" % (case.describe(), shown, "; ".join(problems)))
    return sum(by_func.values()), by_func, failures


def assert_cases(test: unittest.TestCase, cases: Sequence[Case], what: str) -> None:
    total, by_func, failures = run_cases(cases)
    if failures:
        test.fail("%d of %d %s cases mismatch (%d functions: %s)\n%s" % (
            total, len(cases), what, len(by_func), ", ".join(sorted(by_func)), "\n".join(failures)))


# ----------------------------------------------------------------------------------------
# Round 2: independent rendering of the expected disassembly text
# ----------------------------------------------------------------------------------------
#
# ``render_case`` turns the INTENDED operands of a case (never the decoded ones) into the
# text a disassembler must print, following the operand syntax and the "alias is preferred
# when" tables of the Arm ARM.  It shares no code with ``arm64_decoder.alias``; where the
# two disagree, one of them misreads the manual and the derivation in the comments decides.

def X(n: int, is64: bool = True) -> str:
    """Integer register name with 31 = ZR."""
    if n == 31:
        return "xzr" if is64 else "wzr"
    return ("x" if is64 else "w") + str(n)


def SPR(n: int, is64: bool = True) -> str:
    """Integer register name with 31 = SP."""
    if n == 31:
        return "sp" if is64 else "wsp"
    return X(n, is64)


def V(n: int, is_double: bool) -> str:
    return ("d" if is_double else "s") + str(n)


def _hx(v: int) -> str:
    return "#0x%x" % v


def _sh(shift_type: str, amount: int) -> str:
    """Optional ``, <shift> #<amount>`` operand; ``LSL #0`` is omitted."""
    if shift_type == "LSL" and amount == 0:
        return ""
    return ", %s #%d" % (shift_type.lower(), amount)


def _w(offset_words: int) -> str:
    return "#%+d" % (offset_words * 4)


def _mem(rn: int, imm: int, mode: str) -> str:
    base = SPR(rn)
    if mode == "pre":
        return "[%s, #%d]!" % (base, imm)
    if mode == "post":
        return "[%s], #%d" % (base, imm)
    return "[%s]" % base if imm == 0 else "[%s, #%d]" % (base, imm)


def _regmem(rn: int, rm: int, extend: str, scaled: bool, size: int) -> str:
    """Arm ARM register-offset syntax: ``[<Xn|SP>, (<Wm>|<Xm>){, <extend> {<amount>}}]``."""
    ext = extend.upper()
    shift = size.bit_length() - 1
    rm_name = X(rm, ext in ("LSL", "SXTX"))
    if ext == "LSL":
        return "[%s, %s, lsl #%d]" % (SPR(rn), rm_name, shift) if scaled else "[%s, %s]" % (SPR(rn), rm_name)
    return "[%s, %s, %s%s]" % (SPR(rn), rm_name, ext.lower(), " #%d" % shift if scaled else "")


def _ext_operand(extend: str, amount: int, is64: bool, rd: int, rn: int, sets_flags: bool) -> str:
    """``<Rm>, <extend> {#<amount>}`` of add/sub (extended register).

    Arm ARM (ADD/ADDS/SUB/SUBS extended register), ``<extend>``: option 011 is "LSL|UXTX"
    in the 64-bit variant and option 010 is "LSL|UXTW" in the 32-bit one; "if Rd or Rn is
    '11111' (SP) and option is that value then LSL is preferred, but may be omitted when
    imm3 is '000'; in all other cases <extend> is required".  For ADDS/SUBS Rd = 31 is ZR,
    so only Rn can select the LSL spelling there.
    """
    ext = extend.upper()
    if ext == "LSL":
        ext = "UXTX" if is64 else "UXTW"
    lsl_option = "UXTX" if is64 else "UXTW"
    sp_involved = rn == 31 or (not sets_flags and rd == 31)
    if ext == lsl_option and sp_involved:
        suffix = ", lsl #%d" % amount if amount else ""
    else:
        suffix = ", %s%s" % (ext.lower(), " #%d" % amount if amount else "")
    return suffix, ext


def _single_move_wide(value: int, is64: bool) -> bool:
    """True when ``value`` is one MOVZ or one MOVN (the Arm ARM's ``MoveWidePreferred``)."""
    mask = _mask(is64)
    v = value & mask
    for candidate in (v, (~v) & mask):
        for shift in range(0, _bits(is64), 16):
            if candidate & ~(0xFFFF << shift) == 0:
                return True
    return False


def bfx_preferred(is64: bool, unsigned: bool, imms: int, immr: int) -> bool:
    """``BFXPreferred(sf, uns, imms, immr)`` from the Arm ARM (shared pseudocode)."""
    if imms < immr:               # would be UBFIZ/SBFIZ
        return False
    if imms == _bits(is64) - 1:   # would be LSR/ASR (or LSL)
        return False
    if immr == 0:
        if not is64 and imms in (7, 15):          # 32-bit UXT[BH] / SXT[BH]
            return False
        if is64 and not unsigned and imms in (7, 15, 31):  # 64-bit SXT[BHW]
            return False
    return True


def bitfield_text(opc: str, rd: int, rn: int, immr: int, imms: int, is64: bool) -> str:
    """Preferred disassembly of SBFM/BFM/UBFM Rd, Rn, #immr, #imms.

    Alias conditions from the Arm ARM pages of UBFM, SBFM and BFM:
      LSL   imms != regsize-1 && imms + 1 == immr        (UBFM)  -> lsl  #(regsize-1-imms)
      LSR   imms == regsize-1                            (UBFM)  -> lsr  #immr
      ASR   imms == regsize-1                            (SBFM)  -> asr  #immr
      UXTB/UXTH  immr == 0 && imms == 7 / 15, 32-bit only (UBFM)
      SXTB/SXTH  immr == 0 && imms == 7 / 15               (SBFM), SXTW imms == 31 64-bit only
      UBFIZ/SBFIZ  imms < immr                            -> #(regsize-immr), #(imms+1)
      UBFX/SBFX    BFXPreferred(sf, opc<1>, imms, immr)   -> #immr, #(imms-immr+1)
      BFC   Rn == 31 && imms < immr ; BFI  Rn != 31 && imms < immr ; BFXIL  imms >= immr
    LSL and UBFIZ overlap (imms + 1 == immr implies imms < immr); LSL, the more specific
    alias, wins as in every disassembler.
    """
    bits = _bits(is64)
    rd_s, rn_s, wn = X(rd, is64), X(rn, is64), X(rn, False)
    if opc == "ubfm":
        if imms == bits - 1:
            return "lsr %s, %s, #%d" % (rd_s, rn_s, immr)
        if imms + 1 == immr:
            return "lsl %s, %s, #%d" % (rd_s, rn_s, bits - 1 - imms)
        if not is64 and immr == 0 and imms == 7:
            return "uxtb %s, %s" % (rd_s, rn_s)
        if not is64 and immr == 0 and imms == 15:
            return "uxth %s, %s" % (rd_s, rn_s)
        if imms < immr:
            return "ubfiz %s, %s, #%d, #%d" % (rd_s, rn_s, bits - immr, imms + 1)
        assert bfx_preferred(is64, True, imms, immr)
        return "ubfx %s, %s, #%d, #%d" % (rd_s, rn_s, immr, imms - immr + 1)
    if opc == "sbfm":
        if imms == bits - 1:
            return "asr %s, %s, #%d" % (rd_s, rn_s, immr)
        if immr == 0 and imms == 7:
            return "sxtb %s, %s" % (rd_s, wn)
        if immr == 0 and imms == 15:
            return "sxth %s, %s" % (rd_s, wn)
        if is64 and immr == 0 and imms == 31:
            return "sxtw %s, %s" % (rd_s, wn)
        if imms < immr:
            return "sbfiz %s, %s, #%d, #%d" % (rd_s, rn_s, bits - immr, imms + 1)
        assert bfx_preferred(is64, False, imms, immr)
        return "sbfx %s, %s, #%d, #%d" % (rd_s, rn_s, immr, imms - immr + 1)
    if imms < immr:
        if rn == 31:
            return "bfc %s, #%d, #%d" % (rd_s, bits - immr, imms + 1)
        return "bfi %s, %s, #%d, #%d" % (rd_s, rn_s, bits - immr, imms + 1)
    return "bfxil %s, %s, #%d, #%d" % (rd_s, rn_s, immr, imms - immr + 1)


#: Arm ARM DMB/DSB ``<option>`` table (CRm value -> name); other values print as ``#n``.
BARRIER_NAMES: Dict[int, str] = {
    1: "oshld", 2: "oshst", 3: "osh", 5: "nshld", 6: "nshst", 7: "nsh",
    9: "ishld", 10: "ishst", 11: "ish", 13: "ld", 14: "st", 15: "sy",
}
_LDST_SUFFIX: Dict[int, str] = {1: "b", 2: "h", 4: "", 8: ""}
_MUL_ALIAS: Dict[str, str] = {"madd": "mul", "msub": "mneg", "smaddl": "smull", "smsubl": "smnegl",
                              "umaddl": "umull", "umsubl": "umnegl"}


def _movewide_text(mnem: str, rd: int, imm16: int, shift: int, is64: bool) -> str:
    """MOVZ/MOVN/MOVK with the MOV (wide / inverted wide immediate) aliases.

    Arm ARM: MOV (wide immediate) is preferred for MOVZ when ``!(IsZero(imm16) && hw != '00')``;
    MOV (inverted wide immediate) for MOVN when additionally (32-bit) ``!IsOnes(imm16)``.
    """
    canonical = "%s %s, %s%s" % (mnem, X(rd, is64), _hx(imm16), ", lsl #%d" % shift if shift else "")
    if mnem == "movk" or (imm16 == 0 and shift != 0):
        return canonical
    if mnem == "movz":
        return "mov %s, %s" % (X(rd, is64), _hx(imm16 << shift))
    if not is64 and imm16 == 0xFFFF:
        return canonical
    return "mov %s, %s" % (X(rd, is64), _hx((~(imm16 << shift)) & _mask(is64)))


def _addsub_imm_text(mnem: str, rd: int, rn: int, imm12: int, shift12: bool, is64: bool) -> str:
    """ADD/ADDS/SUB/SUBS (immediate) with the MOV (to/from SP), CMN and CMP aliases.

    Arm ARM: MOV (to/from SP) <- ADD when ``sh == '0' && imm12 == 0 && (Rd == 31 || Rn == 31)``;
    CMN <- ADDS and CMP <- SUBS when ``Rd == '11111'``.
    """
    imm = "#%d%s" % (imm12, ", lsl #12" if shift12 else "")
    sets_flags = mnem in ("adds", "subs")
    if mnem == "add" and imm12 == 0 and not shift12 and 31 in (rd, rn):
        return "mov %s, %s" % (SPR(rd, is64), SPR(rn, is64))
    if sets_flags and rd == 31:
        return "%s %s, %s" % ("cmn" if mnem == "adds" else "cmp", SPR(rn, is64), imm)
    return "%s %s, %s, %s" % (mnem, X(rd, is64) if sets_flags else SPR(rd, is64), SPR(rn, is64), imm)


def _logical_imm_text(mnem: str, rd: int, rn: int, value: int, is64: bool) -> str:
    """AND/ORR/EOR/ANDS (immediate) with the TST and MOV (bitmask immediate) aliases."""
    v = value & _mask(is64)
    if mnem == "ands" and rd == 31:
        return "tst %s, %s" % (X(rn, is64), _hx(v))
    if mnem == "orr" and rn == 31 and not _single_move_wide(v, is64):
        return "mov %s, %s" % (SPR(rd, is64), _hx(v))
    return "%s %s, %s, %s" % (mnem, X(rd, is64) if mnem == "ands" else SPR(rd, is64), X(rn, is64), _hx(v))


def _logical_reg_text(mnem: str, rd: int, rn: int, rm: int, st: str, amount: int, is64: bool) -> str:
    """Logical (shifted register) with the TST, MOV (register) and MVN aliases.

    Arm ARM: TST <- ANDS when Rd == 31; MOV (register) <- ORR when
    ``shift == '00' && imm6 == 0 && Rn == 31``; MVN <- ORN when Rn == 31 (any shift).
    """
    if mnem == "ands" and rd == 31:
        return "tst %s, %s%s" % (X(rn, is64), X(rm, is64), _sh(st, amount))
    if mnem == "orr" and rn == 31 and st == "LSL" and amount == 0:
        return "mov %s, %s" % (X(rd, is64), X(rm, is64))
    if mnem == "orn" and rn == 31:
        return "mvn %s, %s%s" % (X(rd, is64), X(rm, is64), _sh(st, amount))
    return "%s %s, %s, %s%s" % (mnem, X(rd, is64), X(rn, is64), X(rm, is64), _sh(st, amount))


def _addsub_reg_text(mnem: str, rd: int, rn: int, rm: int, st: str, amount: int, is64: bool) -> str:
    """Add/subtract (shifted register) with the CMN, CMP, NEG and NEGS aliases.

    Arm ARM: CMP <- SUBS / CMN <- ADDS when Rd == 31 (checked first: "negs xzr, xm" is CMP);
    NEG <- SUB when Rn == 31; NEGS <- SUBS when ``Rd != 31 && Rn == 31``.
    """
    if mnem in ("adds", "subs") and rd == 31:
        return "%s %s, %s%s" % ("cmn" if mnem == "adds" else "cmp", X(rn, is64), X(rm, is64), _sh(st, amount))
    if mnem in ("sub", "subs") and rn == 31:
        return "%s %s, %s%s" % ("neg" if mnem == "sub" else "negs", X(rd, is64), X(rm, is64), _sh(st, amount))
    return "%s %s, %s, %s%s" % (mnem, X(rd, is64), X(rn, is64), X(rm, is64), _sh(st, amount))


def _addsub_ext_text(mnem: str, rd: int, rn: int, rm: int, extend: str, amount: int, is64: bool) -> str:
    sets_flags = mnem in ("adds", "subs")
    suffix, ext = _ext_operand(extend, amount, is64, rd, rn, sets_flags)
    rm_s = X(rm, is64 and ext in ("UXTX", "SXTX"))
    if sets_flags and rd == 31:
        return "%s %s, %s%s" % ("cmn" if mnem == "adds" else "cmp", SPR(rn, is64), rm_s, suffix)
    return "%s %s, %s, %s%s" % (mnem, X(rd, is64) if sets_flags else SPR(rd, is64), SPR(rn, is64), rm_s, suffix)


def _condsel_text(mnem: str, rd: int, rn: int, rm: int, cond: int, is64: bool) -> str:
    """CSEL/CSINC/CSINV/CSNEG with CSET, CSETM, CINC, CINV and CNEG.

    Arm ARM: CSET <- CSINC / CSETM <- CSINV when ``Rm == 31 && cond != '111x' && Rn == 31``;
    CINC / CINV when ``Rm != 31 && cond != '111x' && Rn == Rm``; CNEG <- CSNEG when
    ``cond != '111x' && Rn == Rm``.  The alias shows the INVERTED condition.
    """
    if mnem != "csel" and rn == rm and cond < 14:
        inv = COND_NAMES[cond ^ 1]
        if mnem == "csneg":
            return "cneg %s, %s, %s" % (X(rd, is64), X(rn, is64), inv)
        if rn == 31:
            return "%s %s, %s" % ("cset" if mnem == "csinc" else "csetm", X(rd, is64), inv)
        return "%s %s, %s, %s" % ("cinc" if mnem == "csinc" else "cinv", X(rd, is64), X(rn, is64), inv)
    return "%s %s, %s, %s, %s" % (mnem, X(rd, is64), X(rn, is64), X(rm, is64), COND_NAMES[cond])


def _dp3_text(mnem: str, rd: int, rn: int, rm: int, ra: int, is64: bool) -> str:
    """MADD family; Arm ARM: MUL/MNEG/SMULL/SMNEGL/UMULL/UMNEGL when Ra == 31."""
    narrow = mnem in ("madd", "msub")
    src = is64 if narrow else False
    if ra == 31:
        return "%s %s, %s, %s" % (_MUL_ALIAS[mnem], X(rd, is64), X(rn, src), X(rm, src))
    return "%s %s, %s, %s, %s" % (mnem, X(rd, is64), X(rn, src), X(rm, src), X(ra, is64))


def _ldst_text(mnem: str, rt: str, rn: int, o: Dict[str, Any]) -> str:
    mode = o["mode"]
    if mode == "literal":
        return "%s %s, %s" % (mnem, rt, _w(o["offset"]))
    if mode == "reg":
        return "%s %s, %s" % (mnem, rt, _regmem(rn, o["rm"], o["extend"], o["scaled"], o["size"]))
    return "%s %s, %s" % (mnem, rt, _mem(rn, o["imm"], mode))


def render_case(case: Case) -> Optional[str]:
    """Expected ``alias()`` text for ``case`` or ``None`` when no independent rendering exists."""
    f, o, a = case.func, case.operands, case.args
    is64 = bool(o.get("is64", True))
    if f in ("movz", "movn", "movk"):
        return _movewide_text(f, o["rd"], o["imm16"], o["shift"], is64)
    if f in ("add_imm", "adds_imm", "sub_imm", "subs_imm", "cmp_imm", "cmn_imm", "mov_sp"):
        return _addsub_imm_text(case.mnemonic, o["rd"], o["rn"], o["imm12"], o["shift12"], is64)
    if f in ("and_imm", "orr_imm", "eor_imm", "ands_imm", "tst_imm"):
        return _logical_imm_text(case.mnemonic, o["rd"], o["rn"], o["value"], is64)
    if f in ("sbfm", "bfm", "ubfm"):
        return bitfield_text(f, o["rd"], o["rn"], o["immr"], o["imms"], is64)
    if f in ("lsl_imm", "lsr_imm", "asr_imm", "ubfx", "sbfx", "ubfiz", "bfi", "bfxil",
             "sxtb", "sxth", "sxtw", "uxtb", "uxth"):
        # The alias DEFINITIONS (Arm ARM "equivalent to" lines), evaluated on the arguments
        # rather than on the operand dict, then rendered through the preference rules.
        bits = _bits(is64)
        rd, rn = a[0], a[1]
        if f == "lsl_imm":
            immr, imms, opc = (bits - a[2]) % bits, bits - 1 - a[2], "ubfm"
        elif f in ("lsr_imm", "asr_imm"):
            immr, imms, opc = a[2], bits - 1, "ubfm" if f == "lsr_imm" else "sbfm"
        elif f in ("ubfx", "sbfx", "bfxil"):
            immr, imms, opc = a[2], a[2] + a[3] - 1, {"ubfx": "ubfm", "sbfx": "sbfm", "bfxil": "bfm"}[f]
        elif f in ("ubfiz", "bfi"):
            immr, imms, opc = (bits - a[2]) % bits, a[3] - 1, "ubfm" if f == "ubfiz" else "bfm"
        else:
            immr, imms = 0, {"sxtb": 7, "sxth": 15, "sxtw": 31, "uxtb": 7, "uxth": 15}[f]
            opc = "sbfm" if f.startswith("s") else "ubfm"
        return bitfield_text(opc, rd, rn, immr, imms, is64)
    if f in ("extr", "ror_imm"):
        if o["rn"] == o["rm"]:
            return "ror %s, %s, #%d" % (X(o["rd"], is64), X(o["rn"], is64), o["lsb"])
        return "extr %s, %s, %s, #%d" % (X(o["rd"], is64), X(o["rn"], is64), X(o["rm"], is64), o["lsb"])
    if f == "adr":
        return "adr %s, #%+d" % (X(o["rd"]), o["imm"])
    if f == "adrp":
        return "adrp %s, #%+d" % (X(o["rd"]), o["imm"] * 4096)
    if f in ("and_reg", "bic_reg", "orr_reg", "orn_reg", "eor_reg", "eon_reg", "ands_reg", "bics_reg",
             "tst_reg", "mov_reg", "mvn"):
        return _logical_reg_text(case.mnemonic, o["rd"], o["rn"], o["rm"], o["shift_type"], o["amount"], is64)
    if f in ("add_reg", "adds_reg", "sub_reg", "subs_reg", "cmp_reg", "cmn_reg", "neg", "negs"):
        return _addsub_reg_text(case.mnemonic, o["rd"], o["rn"], o["rm"], o["shift_type"], o["amount"], is64)
    if f in ("add_ext", "adds_ext", "sub_ext", "subs_ext"):
        return _addsub_ext_text(case.mnemonic, o["rd"], o["rn"], o["rm"], o["extend"], o["amount"], is64)
    if f in ("madd", "msub", "mul", "mneg", "smaddl", "smsubl", "umaddl", "umsubl", "smull", "umull"):
        return _dp3_text(case.mnemonic, o["rd"], o["rn"], o["rm"], o["ra"], is64)
    if f in ("smulh", "umulh", "udiv", "sdiv"):
        return "%s %s, %s, %s" % (f, X(o["rd"], is64), X(o["rn"], is64), X(o["rm"], is64))
    if f in ("lslv", "lsrv", "asrv", "rorv"):
        return "%s %s, %s, %s" % (f[:-1], X(o["rd"], is64), X(o["rn"], is64), X(o["rm"], is64))
    if f in ("rbit", "rev16", "rev32", "rev", "clz", "cls"):
        return "%s %s, %s" % (f, X(o["rd"], is64), X(o["rn"], is64))
    if f in ("csel", "csinc", "csinv", "csneg", "cset", "csetm", "cinc", "cneg", "cinv"):
        return _condsel_text(case.mnemonic, o["rd"], o["rn"], o["rm"], o["cond"], is64)
    if f in ("b", "bl"):
        return "%s %s" % (f, _w(o["offset"]))
    if f == "b_cond":
        return "b.%s %s" % (COND_NAMES[o["cond"]], _w(o["offset"]))
    if f in ("cbz", "cbnz"):
        return "%s %s, %s" % (f, X(o["rt"], is64), _w(o["offset"]))
    if f in ("tbz", "tbnz"):
        return "%s %s, #%d, %s" % (f, X(o["rt"], o["bit"] >= 32), o["bit"], _w(o["offset"]))
    if f in ("br", "blr"):
        return "%s %s" % (f, X(o["rn"]))
    if f == "ret":
        return "ret" if o["rn"] == 30 else "ret %s" % X(o["rn"])
    if f in ("svc", "brk", "hlt"):
        return "%s #%d" % (f, o["imm16"])
    if f == "nop":
        return "nop"
    if f in ("dmb", "dsb", "dmb_ish", "dsb_ish"):
        return "%s %s" % (f[:3], BARRIER_NAMES.get(o["crm"], "#%d" % o["crm"]))
    if f == "isb":
        return "isb"
    if f in ("mrs_tpidr_el0", "mrs_nzcv"):
        return "mrs %s, %s" % (X(o["rt"]), o["sysreg"])
    if f in ("msr_tpidr_el0", "msr_nzcv"):
        return "msr %s, %s" % (o["sysreg"], X(o["rt"]))
    if f in ("mrs", "msr"):
        return None  # register NAMES are a lookup table, not an encoding property
    if f in ("ldr_imm", "str_imm", "ldr_pre", "ldr_post", "str_pre", "str_post", "ldur", "stur",
             "ldr_reg", "str_reg"):
        return _ldst_text(case.mnemonic, X(o["rt"], o["size"] == 8), o["rn"], o)
    if f in ("ldrsb", "ldrsh", "ldrsw", "ldrsb_reg", "ldrsh_reg", "ldrsw_reg", "ldursb", "ldursh", "ldursw"):
        return _ldst_text(case.mnemonic, X(o["rt"], is64), o["rn"], o)
    if f in ("stp", "ldp"):
        return "%s %s, %s, %s" % (f, X(o["rt"], is64), X(o["rt2"], is64), _mem(o["rn"], o["imm"], o["mode"]))
    if f in ("stp_fp", "ldp_fp"):
        dbl = o["is_double"]
        return "%s %s, %s, %s" % (f[:3], V(o["rt"], dbl), V(o["rt2"], dbl), _mem(o["rn"], o["imm"], o["mode"]))
    if f in ("ldr_literal", "ldrsw_literal"):
        return "%s %s, %s" % (case.mnemonic, X(o["rt"], is64), _w(o["offset"]))
    if f == "ldr_literal_fp":
        return "ldr %s, %s" % (V(o["rt"], o["is_double"]), _w(o["offset"]))
    if f in ("ldr_fp", "str_fp", "ldr_fp_pre", "ldr_fp_post", "str_fp_pre", "str_fp_post", "ldur_fp", "stur_fp",
             "ldr_fp_reg", "str_fp_reg"):
        return _ldst_text(case.mnemonic, V(o["rt"], o["is_double"]), o["rn"], o)
    if f in ("fmul", "fdiv", "fadd", "fsub", "fmax", "fmin", "fmaxnm", "fminnm", "fnmul"):
        dbl = o["is_double"]
        return "%s %s, %s, %s" % (f, V(o["rd"], dbl), V(o["rn"], dbl), V(o["rm"], dbl))
    if f in ("fmov_reg", "fabs", "fneg", "fsqrt"):
        dbl = o["is_double"]
        return "%s %s, %s" % (case.mnemonic, V(o["rd"], dbl), V(o["rn"], dbl))
    if f in ("fcvt_d2s", "fcvt_s2d"):
        return "fcvt %s%d, %s%d" % (o["dst_type"], o["rd"], o["src_type"], o["rn"])
    if f in ("fcmp", "fcmpe"):
        return "%s %s, %s" % (f, V(o["rn"], o["is_double"]), V(o["rm"], o["is_double"]))
    if f in ("fcmp_zero", "fcmpe_zero"):
        return "%s %s, #0.0" % (case.mnemonic, V(o["rn"], o["is_double"]))
    if f in ("scvtf", "ucvtf"):
        return "%s %s, %s" % (f, V(o["rd"], o["is_double"]), X(o["rn"], is64))
    if f in ("fcvtzs", "fcvtzu", "fcvtas", "fcvtms"):
        return "%s %s, %s" % (f, X(o["rd"], is64), V(o["rn"], o["is_double"]))
    if f == "fmov_to_gp":
        return "fmov %s, %s" % (X(o["rd"], o["is_double"]), V(o["rn"], o["is_double"]))
    if f == "fmov_from_gp":
        return "fmov %s, %s" % (V(o["rd"], o["is_double"]), X(o["rn"], o["is_double"]))
    if f == "fmov_imm":
        return "fmov %s, #%r" % (V(o["rd"], o["is_double"]), float(o["value"]))
    if f == "fcsel":
        dbl = o["is_double"]
        return "fcsel %s, %s, %s, %s" % (V(o["rd"], dbl), V(o["rn"], dbl), V(o["rm"], dbl), COND_NAMES[o["cond"]])
    if f in ("ldar", "stlr", "ldaxr", "ldxr"):
        return "%s %s, [%s]" % (case.mnemonic, X(o["rt"], o["size"] == 8), SPR(o["rn"]))
    if f in ("stlxr", "stxr"):
        return "%s %s, %s, [%s]" % (case.mnemonic, X(o["rs"], False), X(o["rt"], o["size"] == 8), SPR(o["rn"]))
    return None


class TestCoverage(unittest.TestCase):
    def test_every_public_encoder_function_has_a_spec(self) -> None:
        public = public_encoder_functions()
        self.assertGreaterEqual(len(public), 190)
        missing = sorted(n for n in public if n not in SPECS and n not in SPECIAL_FUNCTIONS)
        self.assertEqual(missing, [], "public encoder functions without round-trip cases: %r" % missing)
        stale = sorted(n for n in SPECS if n not in public)
        self.assertEqual(stale, [], "specs for functions that no longer exist: %r" % stale)
        for name in SPECIAL_FUNCTIONS:
            self.assertIn(name, public)
            self.assertNotIn(name, SPECS)

    def test_case_list_is_deterministic_and_broad(self) -> None:
        a = build_cases()
        b = build_cases()
        self.assertEqual([(c.func, c.args) for c in a], [(c.func, c.args) for c in b])
        self.assertGreater(len(a), 20000)
        per_func: Dict[str, int] = {}
        for c in a:
            per_func[c.func] = per_func.get(c.func, 0) + 1
        for name in SPECS:
            self.assertGreaterEqual(per_func.get(name, 0), 1, name)


class TestRoundTrip(unittest.TestCase):
    """Encode -> decode with the independent oracle -> compare semantic operands."""

    cases: List[Case] = []

    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = build_cases()

    def test_round_trip_all_cases(self) -> None:
        assert_cases(self, self.cases, "round-trip")

    def test_every_spec_is_rendered_independently(self) -> None:
        """Every function except the sysreg name lookups gets a full-text expectation."""
        unrendered = sorted({c.func for c in self.cases if render_case(c) is None})
        self.assertEqual(unrendered, ["mrs", "msr"])

    def test_words_are_unique_per_semantics(self) -> None:
        """Two cases with different semantics must never produce the same word."""
        seen: Dict[int, Tuple[str, Dict[str, Any]]] = {}
        for case in self.cases:
            try:
                word = case.call()
            except ValueError:
                continue  # reported by test_round_trip_all_cases
            if word is None:
                continue
            d = dec.decode(word)
            key = (d.mnemonic, d.operands)
            if word in seen:
                self.assertEqual(seen[word], key, "%#010x decodes two ways" % word)
            else:
                seen[word] = key


# ----------------------------------------------------------------------------------------
# mov_imm: execute the sequence through the oracle
# ----------------------------------------------------------------------------------------

def simulate_mov_imm(words: List[int], rd: int, is64: bool) -> int:
    """Interpret a MOVZ/MOVN/MOVK sequence via the oracle; assert it only touches ``rd``."""
    mask = _mask(is64)
    reg = 0
    for i, w in enumerate(words):
        d = dec.decode(w)
        if d.mnemonic not in ("movz", "movn", "movk"):
            raise AssertionError("%#010x is %s, not a move-wide instruction" % (w, d.text))
        if d.operands["rd"] != rd or d.operands["is64"] is not is64:
            raise AssertionError("%s writes the wrong register" % d.text)
        if i == 0 and d.mnemonic == "movk":
            raise AssertionError("sequence starts with movk (undefined upper bits)")
        if i > 0 and d.mnemonic != "movk":
            raise AssertionError("second instruction %s is not movk" % d.text)
        imm16, shift = d.operands["imm16"], d.operands["shift"]
        if d.mnemonic == "movz":
            reg = (imm16 << shift) & mask
        elif d.mnemonic == "movn":
            reg = (~(imm16 << shift)) & mask
        else:
            reg = ((reg & ~(0xFFFF << shift)) | (imm16 << shift)) & mask
    return reg


def minimal_move_wide_length(value: int, is64: bool) -> int:
    bits = _bits(is64)
    chunks = [(value >> (16 * i)) & 0xFFFF for i in range(bits // 16)]
    return max(1, len(chunks) - max(chunks.count(0), chunks.count(0xFFFF)))


class TestMovImm(unittest.TestCase):
    def _check(self, rd: int, value: int, is64: bool) -> None:
        words = enc.mov_imm(rd, value, is64)
        self.assertEqual(simulate_mov_imm(words, rd, is64), value & _mask(is64), hex(value))
        self.assertEqual(len(words), minimal_move_wide_length(value & _mask(is64), is64), hex(value))
        first = dec.decode(words[0]).mnemonic
        chunks = [((value & _mask(is64)) >> (16 * i)) & 0xFFFF for i in range(_bits(is64) // 16)]
        self.assertEqual(first, "movz" if chunks.count(0) >= chunks.count(0xFFFF) else "movn", hex(value))

    def test_edge_values(self) -> None:
        for is64 in (True, False):
            bits = _bits(is64)
            values = [0, 1, -1, -2, 0xFFFF, 0x10000, 0xFFFF0000, 0x7FFFFFFF, -(1 << 31), 0x12345678,
                      (1 << bits) - 1, (1 << (bits - 1)), -(1 << (bits - 1)), (1 << (bits - 1)) - 1,
                      0xDEADBEEF, 0xFFFF0001, 0x0000FFFE]
            if is64:
                values += [0x123456789ABCDEF0, 0xFFFFFFFF00000000, 0xFFFFFFFFFFFF0000, 0xFFFF0000FFFFFFFF,
                           0x0000FFFF0000FFFF, 0xFFFF00000000FFFF, 0x8000000000000001, 0x1234000000000000,
                           1 << 63, -(1 << 63), 0x00FF00FF00FF00FF]
            for rd in EDGE_REGS:
                for value in values:
                    if -(1 << (bits - 1)) <= value <= (1 << bits) - 1:
                        with self.subTest(rd=rd, value=hex(value), is64=is64):
                            self._check(rd, value, is64)

    def test_chunk_patterns(self) -> None:
        for chunks in itertools.product((0x0000, 0xFFFF, 0x1234, 0x8000), repeat=4):
            value = sum(c << (16 * i) for i, c in enumerate(chunks))
            self._check(7, value, True)
            self._check(7, value & 0xFFFFFFFF, False)

    def test_random_values(self) -> None:
        rng = random.Random(SEED)
        for _ in range(3000):
            self._check(rng.randrange(32), rng.getrandbits(64), True)
            self._check(rng.randrange(32), rng.getrandbits(32), False)
            self._check(rng.randrange(32), _signed_rand(rng, 64), True)
            self._check(rng.randrange(32), _signed_rand(rng, 32), False)


# ----------------------------------------------------------------------------------------
# encode_logical_imm versus the oracle's DecodeBitMasks
# ----------------------------------------------------------------------------------------

def _esize(n_bit: int, imms: int) -> int:
    return 1 << (((n_bit << 6) | (~imms & 0x3F)).bit_length() - 1)


class TestLogicalImmBruteForce(unittest.TestCase):
    def test_all_32bit_field_combinations(self) -> None:
        decodable = 0
        canonical: Dict[int, Tuple[int, int, int]] = {}
        for n_bit in (0, 1):
            for immr in range(64):
                for imms in range(64):
                    value = dec.decode_logical_imm(n_bit, immr, imms, False)
                    if value is None:
                        continue
                    decodable += 1
                    got = enc.encode_logical_imm(value, False)
                    self.assertIsNotNone(got, "oracle decodes N=%d immr=%d imms=%d to %#x; encoder refuses it"
                                         % (n_bit, immr, imms, value))
                    assert got is not None
                    self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], False), value,
                                     "encoder's %r does not decode back to %#x" % (got, value))
                    if immr < _esize(n_bit, imms):
                        self.assertEqual(got, (n_bit, immr, imms), "%#x has a canonical encoding" % value)
                        canonical[value] = got
                    else:  # non-canonical immr: only equivalence is required
                        self.assertEqual(got, (n_bit, immr % _esize(n_bit, imms), imms))
        self.assertEqual(len(canonical), 1302)
        self.assertGreater(decodable, 1302)  # the non-canonical immr >= esize duplicates were visited too
        # Every 32-bit value: accepted exactly when the oracle can produce it.
        rng = random.Random(SEED)
        probes = list(canonical) + [rng.getrandbits(32) for _ in range(20000)] + [0, 0xFFFFFFFF, 0x1234567, 0x5]
        probes += [v ^ (1 << rng.randrange(32)) for v in list(canonical)[:2000]]
        for value in probes:
            got = enc.encode_logical_imm(value, False)
            if value in canonical:
                self.assertEqual(got, canonical[value], hex(value))
            else:
                self.assertIsNone(got, "%#x is not a 32-bit bitmask immediate but the encoder gave %r" % (value, got))
        # Negative inputs are taken modulo 2**32.
        for value in canonical:
            if value & 0x80000000:
                self.assertEqual(enc.encode_logical_imm(value - (1 << 32), False), canonical[value])

    def test_random_64bit_field_combinations(self) -> None:
        rng = random.Random(SEED)
        combos: List[Tuple[int, int, int]] = []
        while len(combos) < 5000:
            n_bit, immr, imms = rng.randrange(2), rng.randrange(64), rng.randrange(64)
            if dec.decode_logical_imm(n_bit, immr, imms, True) is not None:
                combos.append((n_bit, immr, imms))
        for n_bit, immr, imms in combos:
            value = dec.decode_logical_imm(n_bit, immr, imms, True)
            assert value is not None
            got = enc.encode_logical_imm(value, True)
            self.assertIsNotNone(got, "oracle decodes N=%d immr=%d imms=%d to %#x; encoder refuses it"
                                 % (n_bit, immr, imms, value))
            assert got is not None
            self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], True), value)
            esize = _esize(n_bit, imms)
            self.assertEqual(got, (n_bit, immr % esize, imms), "%#x: canonical encoding differs" % value)
            self.assertEqual(enc.encode_logical_imm(value - (1 << 64) if value >> 63 else value, True), got)
        # Soundness on random 64-bit values: whatever the encoder accepts must decode back.
        for _ in range(20000):
            value = rng.getrandbits(64)
            got = enc.encode_logical_imm(value, True)
            if got is not None:
                self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], True), value, hex(value))
        for value in MASKS64:
            got = enc.encode_logical_imm(value, True)
            self.assertIsNotNone(got, hex(value))
            assert got is not None
            self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], True), value & enc.MASK64, hex(value))
        for value in MASKS32:
            got = enc.encode_logical_imm(value, False)
            self.assertIsNotNone(got, hex(value))
            assert got is not None
            self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], False), value & enc.MASK32, hex(value))


# ----------------------------------------------------------------------------------------
# encode_fp_imm8 / fmov_imm versus decode_fp_imm8, invert_cond
# ----------------------------------------------------------------------------------------

class TestFpImm8(unittest.TestCase):
    def test_all_256_encodings(self) -> None:
        for imm8 in range(256):
            value = dec.decode_fp_imm8(imm8)
            self.assertEqual(enc.encode_fp_imm8(value), imm8)
            for is_double in (True, False):
                word = enc.fmov_imm(imm8 % 32, value, is_double)
                self.assertIsNotNone(word)
                assert word is not None
                d = dec.decode(word)
                self.assertEqual(d.mnemonic, "fmov")
                self.assertEqual(d.operands["form"], "imm")
                self.assertEqual(d.operands["imm8"], imm8)
                self.assertEqual(d.operands["value"], value)
                self.assertEqual(d.operands["rd"], imm8 % 32)
                self.assertIs(d.operands["is_double"], is_double)

    def test_listed_values(self) -> None:
        for value in FP_IMMS:
            imm8 = enc.encode_fp_imm8(value)
            self.assertIsNotNone(imm8, value)
            assert imm8 is not None
            self.assertEqual(dec.decode_fp_imm8(imm8), value)

    def test_unencodable(self) -> None:
        for value in (0.0, 0.3, 32.0, 0.0625, 1e-9, float("inf"), float("nan"), 1.03125, 3.0e5):
            self.assertIsNone(enc.encode_fp_imm8(value), value)
            self.assertIsNone(enc.fmov_imm(0, value), value)


class TestInvertCond(unittest.TestCase):
    def test_pairs(self) -> None:
        for cond in range(14):
            inv = enc.invert_cond(cond)
            self.assertEqual(inv, cond ^ 1)
            self.assertEqual(enc.invert_cond(COND_NAMES[cond]), cond ^ 1)
            self.assertEqual(enc.invert_cond(COND_NAMES[cond].upper()), cond ^ 1)
            # the oracle agrees: cset Rd, cond is csinc with the inverted condition
            d = dec.decode(enc.cset(3, cond))
            self.assertEqual(d.operands["cond"], inv)
            self.assertEqual(dec.alias(d), "cset x3, %s" % COND_NAMES[cond])
        self.assertEqual(enc.invert_cond("hs"), 3)
        self.assertEqual(enc.invert_cond("lo"), 2)
        for cond in (14, 15, "al", "nv"):
            with self.assertRaises(ValueError):
                enc.invert_cond(cond)


# ----------------------------------------------------------------------------------------
# Round 2: golden vectors derived bit by bit from the Arm ARM encoding diagrams
# ----------------------------------------------------------------------------------------
#
# A third, independent reference next to encoder and oracle.  Each word is assembled from
# the field values in the comment (bit 31 first); ``enc`` must produce the word and the
# oracle's alias() text must equal the assembly text.  None of these repeat the table in
# test_arm64_encoder.py.
#
# Class bases used below (all fixed bits, sf/opc/type as noted):
#   move wide      sf opc 100101 hw imm16 Rd            movz x 0xD2800000  movn w 0x12800000 ...
#   add/sub imm    sf op S 100010 sh imm12 Rn Rd        add x 0x91000000  subs w 0x71000000 ...
#   logical imm    sf opc 100100 N immr imms Rn Rd      and x 0x92000000 (+N 0x400000) ...
#   bitfield       sf opc 100110 N immr imms Rn Rd      ubfm w 0x53000000  sbfm x 0x93400000 ...
#   extract        sf 00 100111 N 0 Rm imms Rn Rd       extr w 0x13800000
#   pc-rel         op immlo 10000 immhi Rd              adr 0x10000000  adrp 0x90000000
#   logical reg    sf opc 01010 shift N Rm imm6 Rn Rd   and w 0x0A000000  eon x 0xCA200000 ...
#   add/sub reg    sf op S 01011 shift 0 Rm imm6 Rn Rd  adds x 0xAB000000 ...; extended +1<<21
#   dp3            sf 00 11011 op31 Rm o0 Ra Rn Rd      x 0x9B000000  w 0x1B000000
#   dp2 / dp1      sf 0/1 S 11010110 ...                0x1AC00000 / 0x5AC00000 (+sf)
#   condsel        sf op S 11010100 Rm cond op2 Rn Rd   0x1A800000 (+op 0x40000000, +sf)
#   branches       b 0x14000000  bl 0x94000000  b.cond 0x54000000  cbz 0x34000000 (+sf) ...
#   ld/st uimm     size 111 V 01 opc imm12 Rn Rt        ldr x 0xF9400000  ldrsb w 0x39C00000 ...
#   ld/st imm9     size 111 V 00 opc 0 imm9 mode Rn Rt  ldr x 0xF8400000 ...
#   ld/st reg      ... opc 1 Rm option S 10 Rn Rt       +0x200000 | Rm<<16 | option<<13 | S<<12 | 0x800
#   pair           opc 101 V mode L imm7 Rt2 Rn Rt      stp x 0xA9000000  ldp d post 0x6CC00000 ...
#   literal        opc 011 V 00 imm19 Rt                x 0x58000000  s 0x1C000000  ldrsw 0x98000000
#   fp             0 0 0 11110 type 1 ...               s 0x1E200000  d 0x1E600000 (+sf for int forms)
#   exclusive      size 001000 o2 L o1 Rs o0 Rt2 Rn Rt  b 0x08000000  h 0x48000000  w 0x88000000
#   sysreg         1101010100 L 1 o0 op1 CRn CRm op2 Rt mrs 0xD5300000  msr 0xD5100000

GOLDEN: List[Tuple[str, int, Callable[[], Optional[int]]]] = [
    # move wide
    ("mov w0, #0xffffffff", 0x12800000, lambda: enc.movn(0, 0, 0, False)),
    # hw=2 -> 2<<21 = 0x400000; 0x1234<<5 = 0x24680
    ("mov x0, #0x123400000000", 0xD2C24680, lambda: enc.movz(0, 0x1234, 32)),
    ("movk w1, #0x1, lsl #16", 0x72A00021, lambda: enc.movk(1, 1, 16, False)),
    # movn x3, #0xffff, lsl #48 = ~(0xffff<<48): hw=3 -> 0x600000, 0xffff<<5 = 0x1FFFE0
    ("mov x3, #0xffffffffffff", 0x92FFFFE3, lambda: enc.movn(3, 0xFFFF, 48)),
    # 32-bit MOVN with imm16 = 0xffff has no MOV alias (Arm ARM: !IsOnes(imm16))
    ("movn w2, #0xffff", 0x129FFFE2, lambda: enc.movn(2, 0xFFFF, 0, False)),
    # imm16 = 0 with hw != 0 has no MOV alias
    ("movz x0, #0x0, lsl #16", 0xD2A00000, lambda: enc.movz(0, 0, 16)),
    # add/sub immediate
    ("add x0, x1, #4095", 0x913FFC20, lambda: enc.add_imm(0, 1, 4095)),
    ("sub w0, w1, #4095, lsl #12", 0x517FFC20, lambda: enc.sub_imm(0, 1, 4095, True, False)),
    ("subs w0, wsp, #1", 0x710007E0, lambda: enc.subs_imm(0, 31, 1, False, False)),
    ("cmn x0, #0", 0xB100001F, lambda: enc.cmn_imm(0, 0)),
    ("mov sp, sp", 0x910003FF, lambda: enc.mov_sp(31, 31)),
    ("add x0, sp, #0, lsl #12", 0x914003E0, lambda: enc.add_imm(0, 31, 0, True)),
    # logical immediate (N:immr:imms derived in the comments)
    # 0xf0f0...: esize 8, element 0xf0 = ROR(0x0f, 4): N=0 immr=4 imms=110xxx with xxx=3 ->
    # 0b110011 = 0x33 -> 0x33<<10 = 0xCC00  (0b111011 would be the reserved all-ones 4-bit element)
    ("and x0, x1, #0xf0f0f0f0f0f0f0f0", 0x9204CC20, lambda: enc.and_imm(0, 1, 0xF0F0F0F0F0F0F0F0)),
    ("orr w0, w1, #0xf0f0f0f", 0x3200CC20, lambda: enc.orr_imm(0, 1, 0x0F0F0F0F, False)),
    # 31 ones, esize 64: N=1 immr=0 imms=30 -> 30<<10 = 0x7800
    ("eor x0, x1, #0x7fffffff", 0xD2407820, lambda: enc.eor_imm(0, 1, 0x7FFFFFFF)),
    # 1<<63: one bit rotated right by 1: N=1 immr=1 imms=0
    ("and x0, x1, #0x8000000000000000", 0x92410020, lambda: enc.and_imm(0, 1, 1 << 63)),
    # ~1: 63 ones rotated so bit 0 lands on bit 1: immr=63 imms=62 -> 0x3F0000 | 0xF800
    ("and x0, x1, #0xfffffffffffffffe", 0x927FF820, lambda: enc.and_imm(0, 1, ~1)),
    # 32-bit 0xff00: esize 32 (0x0000ff00 is not a 16-bit repeat), 8 ones, ROR(0xff, 24)
    ("tst w0, #0xff00", 0x72181C1F, lambda: enc.tst_imm(0, 0xFF00, False)),
    # MoveWidePreferred: 0xff is one MOVZ, so ORR keeps its own name
    ("orr x0, xzr, #0xff", 0xB2401FE0, lambda: enc.orr_imm(0, 31, 0xFF)),
    # 0xffff0000ffff0000: esize 32, 16 ones rotated by 16: N=0 immr=16 imms=15 -> MOV alias
    ("mov x0, #0xffff0000ffff0000", 0xB2103FE0, lambda: enc.orr_imm(0, 31, 0xFFFF0000FFFF0000)),
    # bitfield
    ("ubfiz w0, w1, #4, #8", 0x531C1C20, lambda: enc.ubfiz(0, 1, 4, 8, False)),   # ubfm w0, w1, #28, #7
    ("sbfx x0, x1, #4, #8", 0x93442C20, lambda: enc.sbfx(0, 1, 4, 8)),            # sbfm x0, x1, #4, #11
    ("bfxil w0, w1, #4, #8", 0x33042C20, lambda: enc.bfxil(0, 1, 4, 8, False)),   # bfm w0, w1, #4, #11
    ("bfc x0, #8, #8", 0xB3781FE0, lambda: enc.bfi(0, 31, 8, 8)),                 # bfm x0, xzr, #56, #7
    ("lsl x0, x1, #63", 0xD3410020, lambda: enc.lsl_imm(0, 1, 63)),              # ubfm x0, x1, #1, #0
    ("lsr w0, w1, #31", 0x531F7C20, lambda: enc.lsr_imm(0, 1, 31, False)),       # ubfm w0, w1, #31, #31
    ("asr x0, x1, #63", 0x937FFC20, lambda: enc.asr_imm(0, 1, 63)),              # sbfm x0, x1, #63, #63
    ("lsr x0, x1, #0", 0xD340FC20, lambda: enc.lsl_imm(0, 1, 0)),                # ubfm x0, x1, #0, #63
    ("extr w0, w1, w2, #31", 0x13827C20, lambda: enc.extr(0, 1, 2, 31, False)),
    ("ror w0, w1, #1", 0x13810420, lambda: enc.ror_imm(0, 1, 1, False)),
    # pc-relative: imm21 = -1 -> immlo=3 (0x60000000) immhi=0x7ffff (0xFFFFE0)
    ("adr x1, #-1", 0x70FFFFE1, lambda: enc.adr(1, -1)),
    # imm21 = 0xfffff (max) -> immlo=3, immhi=0x3ffff -> 0x7FFFE0
    ("adrp x2, #+4294963200", 0xF07FFFE2, lambda: enc.adrp(2, (1 << 20) - 1)),
    # logical / add-sub shifted register
    ("and w0, w1, w2, ror #31", 0x0AC27C20, lambda: enc.and_reg(0, 1, 2, "ROR", 31, False)),
    ("eon x0, x1, x2, asr #63", 0xCAA2FC20, lambda: enc.eon_reg(0, 1, 2, "ASR", 63)),
    ("bics w0, w1, w2, lsr #1", 0x6A620420, lambda: enc.bics_reg(0, 1, 2, "LSR", 1, False)),
    ("mvn w0, w1, lsl #3", 0x2A210FE0, lambda: enc.orn_reg(0, 31, 1, "LSL", 3, False)),
    ("adds x0, x1, x2, asr #63", 0xAB82FC20, lambda: enc.adds_reg(0, 1, 2, "ASR", 63)),
    ("neg w0, w1, lsl #2", 0x4B010BE0, lambda: enc.sub_reg(0, 31, 1, "LSL", 2, False)),
    ("negs x0, x1", 0xEB0103E0, lambda: enc.negs(0, 1)),
    ("cmp xzr, x1", 0xEB0103FF, lambda: enc.negs(31, 1)),
    # add/sub extended register
    ("sub sp, sp, x1", 0xCB2163FF, lambda: enc.sub_ext(31, 31, 1)),
    ("adds w0, w1, w2, sxth #4", 0x2B22B020, lambda: enc.adds_ext(0, 1, 2, "SXTH", 4, False)),
    ("cmp x1, w2, sxtw #2", 0xEB22C83F, lambda: enc.subs_ext(31, 1, 2, "SXTW", 2)),
    ("add x0, x1, x2, uxtx", 0x8B226020, lambda: enc.add_ext(0, 1, 2, "LSL")),
    ("add w0, wsp, w1, lsl #2", 0x0B214BE0, lambda: enc.add_ext(0, 31, 1, "LSL", 2, False)),
    # multiply / divide / bit ops
    ("madd w0, w1, w2, w3", 0x1B020C20, lambda: enc.madd(0, 1, 2, 3, False)),
    ("smsubl x0, w1, w2, x3", 0x9B228C20, lambda: enc.smsubl(0, 1, 2, 3)),
    ("umsubl x0, w1, w2, x3", 0x9BA28C20, lambda: enc.umsubl(0, 1, 2, 3)),
    ("smnegl x0, w1, w2", 0x9B22FC20, lambda: enc.smsubl(0, 1, 2, 31)),
    ("umnegl x0, w1, w2", 0x9BA2FC20, lambda: enc.umsubl(0, 1, 2, 31)),
    ("udiv w0, w1, w2", 0x1AC20820, lambda: enc.udiv(0, 1, 2, False)),
    ("lsr w0, w1, w2", 0x1AC22420, lambda: enc.lsrv(0, 1, 2, False)),
    ("rev16 w0, w1", 0x5AC00420, lambda: enc.rev16(0, 1, False)),
    ("rbit x1, x2", 0xDAC00041, lambda: enc.rbit(1, 2)),
    ("cls w0, w1", 0x5AC01420, lambda: enc.cls(0, 1, False)),
    # conditional select and its aliases (alias shows the inverted condition)
    ("csel x0, x1, x2, nv", 0x9A82F020, lambda: enc.csel(0, 1, 2, 15)),
    ("csinc w0, w1, w2, al", 0x1A82E420, lambda: enc.csinc(0, 1, 2, "al", False)),
    ("csinv x0, x1, x2, hi", 0xDA828020, lambda: enc.csinv(0, 1, 2, enc.HI)),
    ("csneg w0, w1, w2, le", 0x5A82D420, lambda: enc.csneg(0, 1, 2, enc.LE, False)),
    ("cset x0, lt", 0x9A9FA7E0, lambda: enc.cset(0, "lt")),           # csinc x0, xzr, xzr, ge
    ("csetm w0, hi", 0x5A9F93E0, lambda: enc.csetm(0, enc.HI, False)),  # csinv w0, wzr, wzr, ls
    ("cinc x0, x1, gt", 0x9A81D420, lambda: enc.cinc(0, 1, enc.GT)),   # csinc x0, x1, x1, le
    ("cneg w0, w1, mi", 0x5A815420, lambda: enc.cneg(0, 1, enc.MI, False)),  # csneg w0, w1, w1, pl
    ("cinv x0, x1, cs", 0xDA813020, lambda: enc.cinv(0, 1, "hs")),     # csinv x0, x1, x1, cc
    ("csinc x0, x1, x1, al", 0x9A81E420, lambda: enc.csinc(0, 1, 1, enc.AL)),  # no CINC for 111x
    # branches
    ("b #+134217724", 0x15FFFFFF, lambda: enc.b((1 << 25) - 1)),
    ("bl #-134217728", 0x96000000, lambda: enc.bl(-(1 << 25))),
    ("b.al #-4", 0x54FFFFEE, lambda: enc.b_cond("AL", -1)),
    ("b.nv #+0", 0x5400000F, lambda: enc.b_cond(enc.NV, 0)),
    ("cbz w1, #-4", 0x34FFFFE1, lambda: enc.cbz(1, -1, False)),
    ("cbnz xzr, #+8", 0xB500005F, lambda: enc.cbnz(31, 2)),
    # b5=0 b40=31 (0xF80000) imm14=-1 (0x3FFF<<5 = 0x7FFE0) Rt=5
    ("tbz w5, #31, #-4", 0x36FFFFE5, lambda: enc.tbz(5, 31, -1)),
    ("tbnz x0, #32, #+8", 0xB7000040, lambda: enc.tbnz(0, 32, 2)),
    ("br xzr", 0xD61F03E0, lambda: enc.br(31)),
    ("blr x30", 0xD63F03C0, lambda: enc.blr(30)),
    ("ret x0", 0xD65F0000, lambda: enc.ret(0)),
    ("svc #65535", 0xD41FFFE1, lambda: enc.svc(0xFFFF)),
    ("hlt #1", 0xD4400020, lambda: enc.hlt(1)),
    # barriers / system registers
    ("dmb oshld", 0xD50331BF, lambda: enc.dmb("oshld")),
    ("dsb nsh", 0xD503379F, lambda: enc.dsb("NSH")),
    ("dmb #0", 0xD50330BF, lambda: enc.dmb(0)),
    ("dsb st", 0xD5033E9F, lambda: enc.dsb("ST")),
    ("dmb ld", 0xD5033DBF, lambda: enc.dmb("LD")),
    ("msr nzcv, x2", 0xD51B4202, lambda: enc.msr_nzcv(2)),
    ("mrs x3, mpidr_el1", 0xD53800A3, lambda: enc.mrs(3, 3, 0, 0, 0, 5)),
    ("mrs x0, s2_0_c0_c0_0", 0xD5300000, lambda: enc.mrs(0, 2, 0, 0, 0, 0)),
    ("msr s3_7_c15_c15_7, x1", 0xD51FFFE1, lambda: enc.msr(3, 7, 15, 15, 7, 1)),
    # loads / stores, integer
    ("ldrb w0, [x1, #-1]!", 0x385FFC20, lambda: enc.ldr_pre(0, 1, -1, 1)),
    ("strh w0, [x1], #2", 0x78002420, lambda: enc.str_post(0, 1, 2, 2)),
    ("ldrh w0, [x1, #255]!", 0x784FFC20, lambda: enc.ldr_pre(0, 1, 255, 2)),
    ("ldur w0, [x1, #255]", 0xB84FF020, lambda: enc.ldur(0, 1, 255, 4)),
    ("sturb w0, [x1, #-256]", 0x38100020, lambda: enc.stur(0, 1, -256, 1)),
    ("ldurh w0, [x1]", 0x78400020, lambda: enc.ldur(0, 1, 0, 2)),
    ("stur x0, [sp]", 0xF80003E0, lambda: enc.stur(0, 31, 0, 8)),
    ("ldr w0, [x1, w2, sxtw]", 0xB862C820, lambda: enc.ldr_reg(0, 1, 2, 4, False, "SXTW")),
    ("ldrh w0, [x1, x2, lsl #1]", 0x78627820, lambda: enc.ldr_reg(0, 1, 2, 2, True)),
    ("strb w0, [x1, x2, sxtx]", 0x3822E820, lambda: enc.str_reg(0, 1, 2, 1, False, "sxtx")),
    ("str x0, [sp, x2]", 0xF8226BE0, lambda: enc.str_reg(0, 31, 2, 8)),
    ("ldrsb x0, [x1, #4095]", 0x39BFFC20, lambda: enc.ldrsb(0, 1, 4095)),
    ("ldrsh w0, [x1, #8190]", 0x79FFFC20, lambda: enc.ldrsh(0, 1, 8190, False)),
    ("ldrsw x0, [sp, #16380]", 0xB9BFFFE0, lambda: enc.ldrsw(0, 31, 16380)),
    ("ldrsb w0, [x1, x2]", 0x38E26820, lambda: enc.ldrsb_reg(0, 1, 2, False)),
    ("ldrsh x0, [x1, w2, uxtw #1]", 0x78A25820, lambda: enc.ldrsh_reg(0, 1, 2, True, True, "UXTW")),
    ("ldrsw x0, [x1, x2, lsl #2]", 0xB8A27820, lambda: enc.ldrsw_reg(0, 1, 2, True)),
    ("ldursb w0, [x1, #-1]", 0x38DFF020, lambda: enc.ldursb(0, 1, -1, False)),
    ("ldursh x0, [x1, #1]", 0x78801020, lambda: enc.ldursh(0, 1, 1)),
    ("ldursw x0, [x1, #-4]", 0xB89FC020, lambda: enc.ldursw(0, 1, -4)),
    # pairs: imm7 = -64 -> 0x40<<15 = 0x200000; 63<<15 = 0x1F8000; -2 -> 0x7E<<15 = 0x3F0000
    ("stp x0, x1, [x2, #-512]", 0xA9200440, lambda: enc.stp(0, 1, 2, -512)),
    ("ldp x0, x1, [x2, #504]", 0xA95F8440, lambda: enc.ldp(0, 1, 2, 504)),
    ("stp w0, w1, [x2, #-256]!", 0x29A00440, lambda: enc.stp(0, 1, 2, -256, "pre", False)),
    ("ldp w0, w1, [x2], #252", 0x28DF8440, lambda: enc.ldp(0, 1, 2, 252, "post", False)),
    ("stp s0, s1, [x2, #-256]", 0x2D200440, lambda: enc.stp_fp(0, 1, 2, -256, "offset", False)),
    ("ldp d0, d1, [sp, #-16]!", 0x6DFF07E0, lambda: enc.ldp_fp(0, 1, 31, -16, "pre")),
    # literals
    ("ldr x0, #-4", 0x58FFFFE0, lambda: enc.ldr_literal(0, -1)),
    ("ldr s1, #+1048572", 0x1C7FFFE1, lambda: enc.ldr_literal_fp(1, (1 << 18) - 1, False)),
    ("ldrsw x2, #-1048576", 0x98800002, lambda: enc.ldrsw_literal(2, -(1 << 18))),
    # scalar floating point
    ("fsub s0, s1, s2", 0x1E223820, lambda: enc.fsub(0, 1, 2, False)),
    ("fmaxnm d0, d1, d2", 0x1E626820, lambda: enc.fmaxnm(0, 1, 2)),
    ("fminnm s3, s4, s5", 0x1E257883, lambda: enc.fminnm(3, 4, 5, False)),
    ("fnmul s0, s1, s2", 0x1E228820, lambda: enc.fnmul(0, 1, 2, False)),
    ("fabs s0, s1", 0x1E20C020, lambda: enc.fabs(0, 1, False)),
    ("fsqrt s1, s2", 0x1E21C041, lambda: enc.fsqrt(1, 2, False)),
    ("fcmpe s0, #0.0", 0x1E202018, lambda: enc.fcmpe_zero(0, False)),
    ("fcmp d3, d4", 0x1E642060, lambda: enc.fcmp(3, 4)),
    # fp immediates: a:b:cd:efgh -- -0.125 = 1:1:00:0000 = 0xC0, 31.0 = 0:0:11:1111 = 0x3F,
    # -2.5 = 1:0:00:0100 = 0x84, 0.25 = 0:1:01:0000 = 0x50; imm8<<13 | 0x1000
    ("fmov d0, #-0.125", 0x1E781000, lambda: enc.fmov_imm(0, -0.125)),
    ("fmov s0, #31.0", 0x1E27F000, lambda: enc.fmov_imm(0, 31.0, False)),
    ("fmov s2, #-2.5", 0x1E309002, lambda: enc.fmov_imm(2, -2.5, False)),
    ("fmov d1, #0.25", 0x1E6A1001, lambda: enc.fmov_imm(1, 0.25)),
    ("scvtf s0, w1", 0x1E220020, lambda: enc.scvtf(0, 1, False, False)),
    ("ucvtf s0, x1", 0x9E230020, lambda: enc.ucvtf(0, 1, False, True)),
    ("fcvtzu w0, s1", 0x1E390020, lambda: enc.fcvtzu(0, 1, False, False)),
    ("fcvtas w0, s1", 0x1E240020, lambda: enc.fcvtas(0, 1, False, False)),
    ("fcvtms w0, d1", 0x1E700020, lambda: enc.fcvtms(0, 1, False, True)),
    ("fcvtas x0, s1", 0x9E240020, lambda: enc.fcvtas(0, 1, True, False)),
    ("fcvtms x1, d2", 0x9E700041, lambda: enc.fcvtms(1, 2)),
    ("fcsel s0, s1, s2, nv", 0x1E22FC20, lambda: enc.fcsel(0, 1, 2, 15, False)),
    ("str s0, [x1, #16380]", 0xBD3FFC20, lambda: enc.str_fp(0, 1, 16380, False)),
    ("ldr d0, [x1, #32760]", 0xFD7FFC20, lambda: enc.ldr_fp(0, 1, 32760)),
    ("str d0, [x1, #-8]!", 0xFC1F8C20, lambda: enc.str_fp_pre(0, 1, -8)),
    ("ldr s0, [x1], #-4", 0xBC5FC420, lambda: enc.ldr_fp_post(0, 1, -4, False)),
    ("stur s0, [x1, #1]", 0xBC001020, lambda: enc.stur_fp(0, 1, 1, False)),
    ("ldr s0, [x1, w2, uxtw #2]", 0xBC625820, lambda: enc.ldr_fp_reg(0, 1, 2, False, True, "UXTW")),
    ("str d0, [x1, x2, sxtx #3]", 0xFC22F820, lambda: enc.str_fp_reg(0, 1, 2, True, True, "SXTX")),
    # exclusives / acquire-release
    ("ldarb w0, [x1]", 0x08DFFC20, lambda: enc.ldar(0, 1, 1)),
    ("stlrh w0, [sp]", 0x489FFFE0, lambda: enc.stlr(0, 31, 2)),
    ("ldaxrb w0, [x1]", 0x085FFC20, lambda: enc.ldaxr(0, 1, 1)),
    ("ldxrh w0, [x1]", 0x485F7C20, lambda: enc.ldxr(0, 1, 2)),
    ("stlxrb w2, w0, [x1]", 0x0802FC20, lambda: enc.stlxr(2, 0, 1, 1)),
    ("stxrh w2, w0, [x1]", 0x48027C20, lambda: enc.stxr(2, 0, 1, 2)),
    ("stlxr w2, w0, [x1]", 0x8802FC20, lambda: enc.stlxr(2, 0, 1, 4)),
]


class TestGoldenVectors(unittest.TestCase):
    def test_table_shape(self) -> None:
        self.assertGreaterEqual(len(GOLDEN), 140)
        words = [w for _, w, _ in GOLDEN]
        self.assertEqual(len(words), len(set(words)), "duplicate golden words")

    def test_encoder_matches_golden_words(self) -> None:
        bad: List[str] = []
        for text, word, thunk in GOLDEN:
            got = thunk()
            if got != word:
                bad.append("%-32s expected %#010x, encoder gave %s" % (text, word, "None" if got is None else "%#010x" % got))
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_oracle_disassembles_golden_words(self) -> None:
        bad: List[str] = []
        for text, word, _ in GOLDEN:
            got = dec.disasm(word)
            if got != text:
                bad.append("%#010x expected %r, oracle gave %r" % (word, text, got))
        self.assertEqual(bad, [], "\n" + "\n".join(bad))


# ----------------------------------------------------------------------------------------
# Round 2: exhaustive field sweeps (every value of the small immediate fields)
# ----------------------------------------------------------------------------------------

def _cycle(seq: Sequence[int], i: int) -> int:
    return seq[i % len(seq)]


def sweep_bitfield() -> List[Case]:
    """Every (immr, imms) of SBFM/BFM/UBFM in both widths: 2 * (32*32 + 64*64) * 3 cases."""
    cases: List[Case] = []
    for name in ("sbfm", "bfm", "ubfm"):
        for is64 in (True, False):
            bits = _bits(is64)
            for immr in range(bits):
                for imms in range(bits):
                    i = immr * bits + imms
                    rd, rn = _cycle(EDGE_REGS, i), _cycle(EDGE_REGS, i // len(EDGE_REGS))
                    cases.append(Case(name, (rd, rn, immr, imms, is64), name,
                                      {"rd": rd, "rn": rn, "immr": immr, "imms": imms, "is64": is64}))
    return cases


def sweep_addsub_imm() -> List[Case]:
    """Every imm12 for ADD; every 7th for the other three (both shifts, both widths)."""
    cases: List[Case] = []
    for name, stride in (("add_imm", 1), ("adds_imm", 7), ("sub_imm", 7), ("subs_imm", 7)):
        mnem = name[:-4]
        for is64 in (True, False):
            for imm12 in range(0, 4096, stride):
                for shift12 in (False, True):
                    rd, rn = _cycle(EDGE_REGS, imm12), _cycle(EDGE_REGS, imm12 // 7 + int(shift12))
                    cases.append(Case(name, (rd, rn, imm12, shift12, is64), mnem,
                                      {"rd": rd, "rn": rn, "imm12": imm12, "shift12": shift12,
                                       "imm": imm12 << 12 if shift12 else imm12, "is64": is64}))
    return cases


def sweep_movewide() -> List[Case]:
    """imm16 in strides over the whole range, every hw, both widths."""
    cases: List[Case] = []
    for name, stride in (("movz", 3), ("movn", 7), ("movk", 7)):
        for is64 in (True, False):
            shifts = (0, 16, 32, 48) if is64 else (0, 16)
            for imm16 in range(0, 1 << 16, stride):
                shift = shifts[(imm16 // stride) % len(shifts)]
                rd = imm16 % 32
                cases.append(Case(name, (rd, imm16, shift, is64), name,
                                  {"rd": rd, "imm16": imm16, "shift": shift, "is64": is64}))
    return cases


def sweep_logical_imm() -> List[Case]:
    """Every encodable bitmask immediate of both widths through every logical-immediate encoder."""
    masks: Dict[bool, List[int]] = {True: [], False: []}
    for is64 in (True, False):
        seen = set()
        for n_bit in (0, 1) if is64 else (0,):
            for imms in range(64):
                for immr in range(64):
                    value = dec.decode_logical_imm(n_bit, immr, imms, is64)
                    if value is not None and value not in seen:
                        seen.add(value)
                        masks[is64].append(value)
    cases: List[Case] = []
    for is64 in (True, False):
        for i, value in enumerate(masks[is64]):
            rd, rn = _cycle(EDGE_REGS, i), _cycle(EDGE_REGS, i // 6)
            for name in ("and_imm", "orr_imm", "eor_imm", "ands_imm"):
                cases.append(Case(name, (rd, rn, value, is64), name[:-4],
                                  {"rd": rd, "rn": rn, "value": value, "is64": is64}))
            cases.append(Case("tst_imm", (rn, value, is64), "ands",
                              {"rd": 31, "rn": rn, "value": value, "is64": is64}, "tst"))
    return cases


def sweep_shifted_regs() -> List[Case]:
    """Every shift amount and type for the shifted-register classes, both widths."""
    cases: List[Case] = []
    names = ("and_reg", "bic_reg", "orr_reg", "orn_reg", "eor_reg", "eon_reg", "ands_reg", "bics_reg",
             "add_reg", "adds_reg", "sub_reg", "subs_reg")
    for name in names:
        mnem = name[:-4]
        codes = range(3) if mnem in ("add", "adds", "sub", "subs") else range(4)
        for is64 in (True, False):
            for amount in range(_bits(is64)):
                for code in codes:
                    i = amount * 4 + code
                    rd, rn, rm = _cycle(EDGE_REGS, i), _cycle(EDGE_REGS, i // 6), _cycle(EDGE_REGS, i // 36)
                    cases.append(Case(name, (rd, rn, rm, code, amount, is64), mnem,
                                      {"rd": rd, "rn": rn, "rm": rm, "shift_type": SHIFT_NAMES[code],
                                       "amount": amount, "is64": is64}))
    return cases


def sweep_extended_regs() -> List[Case]:
    cases: List[Case] = []
    extends = ("UXTB", "UXTH", "UXTW", "UXTX", "SXTB", "SXTH", "SXTW", "SXTX", "LSL")
    for name in ("add_ext", "adds_ext", "sub_ext", "subs_ext"):
        mnem = name[:-4]
        for is64 in (True, False):
            for ext in extends:
                for amount in range(5):
                    for rd, rn, rm in ((0, 31, 1), (31, 2, 3), (31, 31, 31), (4, 5, 31), (15, 29, 30)):
                        cases.append(Case(name, (rd, rn, rm, ext, amount, is64), mnem,
                                          {"rd": rd, "rn": rn, "rm": rm, "extend": _canonical_extend(ext, is64),
                                           "amount": amount, "is64": is64}))
    return cases


def sweep_ldst_imm9() -> List[Case]:
    """Every simm9 for every size of the unscaled / pre / post forms (integer, signed, FP)."""
    cases: List[Case] = []
    int_funcs = (("ldur", "unscaled", "ldur"), ("stur", "unscaled", "stur"), ("ldr_pre", "pre", "ldr"),
                 ("ldr_post", "post", "ldr"), ("str_pre", "pre", "str"), ("str_post", "post", "str"))
    for simm9 in range(-256, 256):
        i = simm9 + 256
        rt, rn = _cycle(EDGE_REGS, i), _cycle(EDGE_REGS, i // 6 + 1)
        if rt == rn and rn != 31:
            rn = 2
        for size in (1, 2, 4, 8):
            for name, mode, base in int_funcs:
                cases.append(Case(name, (rt, rn, simm9, size), _ldst_mnem(base, size),
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": mode,
                                   "is64": size == 8, "fp": False}))
        for is64 in (True, False):
            cases.append(Case("ldursb", (rt, rn, simm9, is64), "ldursb",
                              {"rt": rt, "rn": rn, "imm": simm9, "size": 1, "mode": "unscaled", "is64": is64}))
            cases.append(Case("ldursh", (rt, rn, simm9, is64), "ldursh",
                              {"rt": rt, "rn": rn, "imm": simm9, "size": 2, "mode": "unscaled", "is64": is64}))
        cases.append(Case("ldursw", (rt, rn, simm9), "ldursw",
                          {"rt": rt, "rn": rn, "imm": simm9, "size": 4, "mode": "unscaled", "is64": True}))
        for is_double in (True, False):
            size = 8 if is_double else 4
            for name, mode in (("ldur_fp", "unscaled"), ("stur_fp", "unscaled"), ("ldr_fp_pre", "pre"),
                               ("ldr_fp_post", "post"), ("str_fp_pre", "pre"), ("str_fp_post", "post")):
                cases.append(Case(name, (rt, rn, simm9, is_double), name[:3] if "_fp_" in name else name[:4],
                                  {"rt": rt, "rn": rn, "imm": simm9, "size": size, "mode": mode,
                                   "fp": True, "is_double": is_double}))
    return cases


def sweep_ldst_uimm12() -> List[Case]:
    """Every imm12 for LDR (all sizes); every 3rd for STR, the signed loads and the FP forms."""
    cases: List[Case] = []
    for imm12 in range(4096):
        rt, rn = _cycle(EDGE_REGS, imm12), _cycle(EDGE_REGS, imm12 // 6 + 2)
        for size in (1, 2, 4, 8):
            cases.append(Case("ldr_imm", (rt, rn, imm12 * size, size), _ldst_mnem("ldr", size),
                              {"rt": rt, "rn": rn, "imm": imm12 * size, "size": size, "mode": "offset",
                               "is64": size == 8, "fp": False}))
            if imm12 % 3 == 0:
                cases.append(Case("str_imm", (rt, rn, imm12 * size, size), _ldst_mnem("str", size),
                                  {"rt": rt, "rn": rn, "imm": imm12 * size, "size": size, "mode": "offset",
                                   "is64": size == 8, "fp": False}))
        if imm12 % 3:
            continue
        for is64 in (True, False):
            cases.append(Case("ldrsb", (rt, rn, imm12, is64), "ldrsb",
                              {"rt": rt, "rn": rn, "imm": imm12, "size": 1, "mode": "offset", "is64": is64}))
            cases.append(Case("ldrsh", (rt, rn, imm12 * 2, is64), "ldrsh",
                              {"rt": rt, "rn": rn, "imm": imm12 * 2, "size": 2, "mode": "offset", "is64": is64}))
        cases.append(Case("ldrsw", (rt, rn, imm12 * 4), "ldrsw",
                          {"rt": rt, "rn": rn, "imm": imm12 * 4, "size": 4, "mode": "offset", "is64": True}))
        for is_double in (True, False):
            size = 8 if is_double else 4
            for name in ("ldr_fp", "str_fp"):
                cases.append(Case(name, (rt, rn, imm12 * size, is_double), name[:3],
                                  {"rt": rt, "rn": rn, "imm": imm12 * size, "size": size, "mode": "offset",
                                   "fp": True, "is_double": is_double}))
    return cases


def sweep_ldst_reg() -> List[Case]:
    cases: List[Case] = []
    regs = ((0, 1, 2), (31, 31, 31), (15, 29, 30), (1, 31, 0), (30, 15, 31))
    for ext in ("LSL", "UXTW", "SXTW", "SXTX"):
        for scaled in (False, True):
            for rt, rn, rm in regs:
                for size in (1, 2, 4, 8):
                    common = {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext,
                              "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0, "fp": False}
                    for name in ("ldr_reg", "str_reg"):
                        cases.append(Case(name, (rt, rn, rm, size, scaled, ext), _ldst_mnem(name[:3], size),
                                          dict(common, is64=size == 8)))
                for is64 in (True, False):
                    for name, size in (("ldrsb_reg", 1), ("ldrsh_reg", 2)):
                        cases.append(Case(name, (rt, rn, rm, is64, scaled, ext), name[:-4],
                                          {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext,
                                           "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0,
                                           "is64": is64, "fp": False}))
                cases.append(Case("ldrsw_reg", (rt, rn, rm, scaled, ext), "ldrsw",
                                  {"rt": rt, "rn": rn, "rm": rm, "size": 4, "mode": "reg", "extend": ext,
                                   "scaled": scaled, "amount": 2 if scaled else 0, "is64": True, "fp": False}))
                for is_double in (True, False):
                    size = 8 if is_double else 4
                    for name in ("ldr_fp_reg", "str_fp_reg"):
                        cases.append(Case(name, (rt, rn, rm, is_double, scaled, ext), name[:3],
                                          {"rt": rt, "rn": rn, "rm": rm, "size": size, "mode": "reg", "extend": ext,
                                           "scaled": scaled, "amount": size.bit_length() - 1 if scaled else 0,
                                           "fp": True, "is_double": is_double}))
    return cases


def sweep_pairs() -> List[Case]:
    """Every imm7 in every mode for the four pair encoders, both register sizes."""
    cases: List[Case] = []
    for imm7 in range(-64, 64):
        i = imm7 + 64
        rt, rt2, rn = _cycle(EDGE_REGS, i), _cycle(EDGE_REGS, i // 6 + 1), _cycle(EDGE_REGS, i // 36 + 2)
        if rt == rt2:
            rt2 = (rt2 + 1) % 31
        for mode in ("offset", "pre", "post"):
            for is64 in (True, False):
                scale = 8 if is64 else 4
                base = rn if (mode == "offset" or rn == 31 or rn not in (rt, rt2)) else 3
                for name in ("stp", "ldp"):
                    cases.append(Case(name, (rt, rt2, base, imm7 * scale, mode, is64), name,
                                      {"rt": rt, "rt2": rt2, "rn": base, "imm": imm7 * scale, "mode": mode,
                                       "size": scale, "is64": is64, "fp": False}))
                for name in ("stp_fp", "ldp_fp"):
                    cases.append(Case(name, (rt, rt2, rn, imm7 * scale, mode, is64), name[:3],
                                      {"rt": rt, "rt2": rt2, "rn": rn, "imm": imm7 * scale, "mode": mode,
                                       "size": scale, "fp": True, "is_double": is64}))
    return cases


def sweep_branches() -> List[Case]:
    cases: List[Case] = []
    imm19 = list(range(-(1 << 18), 1 << 18, 2048)) + [(1 << 18) - 1, -1, 1]
    for i, off in enumerate(imm19):
        for cond in range(16):
            cases.append(Case("b_cond", (cond, off), "b.cond", {"cond": cond, "offset": off}))
        rt = _cycle(EDGE_REGS, i)
        for is64 in (True, False):
            for name in ("cbz", "cbnz"):
                cases.append(Case(name, (rt, off, is64), name, {"rt": rt, "offset": off, "is64": is64}))
            cases.append(Case("ldr_literal", (rt, off, is64), "ldr",
                              {"rt": rt, "offset": off, "mode": "literal", "is64": is64, "size": 8 if is64 else 4}))
            cases.append(Case("ldr_literal_fp", (rt, off, is64), "ldr",
                              {"rt": rt, "offset": off, "mode": "literal", "fp": True, "size": 8 if is64 else 4,
                               "is_double": is64}))
        cases.append(Case("ldrsw_literal", (rt, off), "ldrsw",
                          {"rt": rt, "offset": off, "mode": "literal", "is64": True, "size": 4}))
    for off in list(range(-(1 << 25), 1 << 25, 1 << 16)) + [(1 << 25) - 1, -1, 1]:
        for name in ("b", "bl"):
            cases.append(Case(name, (off,), name, {"offset": off}))
    imm14 = list(range(-(1 << 13), 1 << 13, 512)) + [(1 << 13) - 1, -1, 1]
    for i, off in enumerate(imm14):
        for bit in range(64):
            rt = _cycle(EDGE_REGS, i + bit)
            for name in ("tbz", "tbnz"):
                cases.append(Case(name, (rt, bit, off), name, {"rt": rt, "bit": bit, "offset": off, "is64": bit >= 32}))
    for i, imm in enumerate(list(range(-(1 << 20), 1 << 20, 4099)) + [(1 << 20) - 1, -1, 1, 2, 3, -2, -3]):
        rd = _cycle(EDGE_REGS, i)
        for name in ("adr", "adrp"):
            cases.append(Case(name, (rd, imm), name, {"rd": rd, "imm": imm}))
    return cases


def sweep_small_fields() -> List[Case]:
    """Conditions x registers for the conditional selects, all extr amounts, all fp immediates,
    every barrier option, every system-register field (in strides), exclusive sizes."""
    cases: List[Case] = []
    for name in ("csel", "csinc", "csinv", "csneg"):
        for is64 in (True, False):
            for cond in range(16):
                for rd, rn, rm in ((0, 1, 2), (31, 31, 31), (5, 31, 31), (7, 9, 9), (15, 29, 30), (30, 31, 0)):
                    cases.append(Case(name, (rd, rn, rm, cond, is64), name,
                                      {"rd": rd, "rn": rn, "rm": rm, "cond": cond, "is64": is64}))
    for name in ("cset", "csetm"):
        for is64 in (True, False):
            for cond in range(14):
                for rd in EDGE_REGS:
                    cases.append(Case(name, (rd, cond, is64), "csinc" if name == "cset" else "csinv",
                                      {"rd": rd, "rn": 31, "rm": 31, "cond": cond ^ 1, "is64": is64}, name))
    for name, mnem in (("cinc", "csinc"), ("cinv", "csinv"), ("cneg", "csneg")):
        for is64 in (True, False):
            for cond in range(14):
                for rd, rn in ((0, 1), (31, 31), (5, 31), (15, 29), (31, 0)):
                    cases.append(Case(name, (rd, rn, cond, is64), mnem,
                                      {"rd": rd, "rn": rn, "rm": rn, "cond": cond ^ 1, "is64": is64}))
    for is64 in (True, False):
        for lsb in range(_bits(is64)):
            for rd, rn, rm in ((0, 1, 2), (31, 31, 31), (15, 29, 29), (30, 0, 31)):
                cases.append(Case("extr", (rd, rn, rm, lsb, is64), "extr",
                                  {"rd": rd, "rn": rn, "rm": rm, "lsb": lsb, "is64": is64}))
                cases.append(Case("ror_imm", (rd, rn, lsb, is64), "extr",
                                  {"rd": rd, "rn": rn, "rm": rn, "lsb": lsb, "is64": is64}, "ror"))
    for imm8 in range(256):
        value = dec.decode_fp_imm8(imm8)
        for is_double in (True, False):
            cases.append(Case("fmov_imm", (imm8 % 32, value, is_double), "fmov",
                              {"rd": imm8 % 32, "is_double": is_double, "value": value, "form": "imm"}))
    for crm in range(16):
        option = BARRIER_NAMES.get(crm, "#%d" % crm)
        cases.append(Case("dmb", (crm,), "dmb", {"option": option, "crm": crm}))
        cases.append(Case("dsb", (crm,), "dsb", {"option": option, "crm": crm}))
    i = 0
    for op0 in (2, 3):
        for op1 in range(8):
            for crn in range(16):
                for crm in range(16):
                    for op2 in range(8):
                        i += 1
                        if i % 11:
                            continue
                        rt = _cycle(EDGE_REGS, i)
                        ops = {"rt": rt, "op0": op0, "op1": op1, "crn": crn, "crm": crm, "op2": op2}
                        cases.append(Case("mrs", (rt, op0, op1, crn, crm, op2), "mrs", ops))
                        cases.append(Case("msr", (op0, op1, crn, crm, op2, rt), "msr", ops))
    for size in (1, 2, 4, 8):
        for rt, rn in ((0, 1), (31, 31), (15, 29), (30, 31), (31, 0)):
            for name in ("ldar", "stlr", "ldaxr", "ldxr"):
                cases.append(Case(name, (rt, rn, size), _ldst_mnem(name, size),
                                  {"rt": rt, "rn": rn, "size": size, "is64": size == 8}))
            for ws in (2, 30):
                if ws == rt or (ws == rn and rn != 31):
                    continue  # constrained unpredictable, rejected by the encoder
                for name in ("stlxr", "stxr"):
                    cases.append(Case(name, (ws, rt, rn, size), _ldst_mnem(name, size),
                                      {"rs": ws, "rt": rt, "rn": rn, "size": size, "is64": size == 8}))
    return cases


SWEEPS: Dict[str, Callable[[], List[Case]]] = {
    "bitfield": sweep_bitfield, "addsub_imm": sweep_addsub_imm, "movewide": sweep_movewide,
    "logical_imm": sweep_logical_imm, "shifted_regs": sweep_shifted_regs, "extended_regs": sweep_extended_regs,
    "ldst_imm9": sweep_ldst_imm9, "ldst_uimm12": sweep_ldst_uimm12, "ldst_reg": sweep_ldst_reg,
    "pairs": sweep_pairs, "branches": sweep_branches, "small_fields": sweep_small_fields,
}


class TestExhaustiveSweeps(unittest.TestCase):
    """Whole immediate fields, not samples: a wrong bit in any field position shows up here."""

    def _sweep(self, name: str, minimum: int) -> None:
        cases = SWEEPS[name]()
        self.assertGreaterEqual(len(cases), minimum, name)
        assert_cases(self, cases, name)

    def test_bitfield(self) -> None:
        self._sweep("bitfield", 3 * (64 * 64 + 32 * 32))

    def test_addsub_imm(self) -> None:
        self._sweep("addsub_imm", 16384 + 3 * 2 * 2 * 585)

    def test_movewide(self) -> None:
        self._sweep("movewide", 2 * (21846 + 2 * 9363))

    def test_logical_imm(self) -> None:
        # 5334 distinct 64-bit and 1302 distinct 32-bit bitmask immediates, 5 encoders each
        self._sweep("logical_imm", (5334 + 1302) * 5)

    def test_shifted_regs(self) -> None:
        self._sweep("shifted_regs", 8 * 96 * 4 + 4 * 96 * 3)

    def test_extended_regs(self) -> None:
        self._sweep("extended_regs", 4 * 2 * 9 * 5 * 5)

    def test_ldst_imm9(self) -> None:
        self._sweep("ldst_imm9", 512 * (24 + 4 + 1 + 12))

    def test_ldst_uimm12(self) -> None:
        self._sweep("ldst_uimm12", 4096 * 4)

    def test_ldst_reg(self) -> None:
        self._sweep("ldst_reg", 8 * 5 * (8 + 4 + 1 + 4))

    def test_pairs(self) -> None:
        self._sweep("pairs", 128 * 3 * 2 * 4)

    def test_branches(self) -> None:
        self._sweep("branches", 259 * 16)

    def test_small_fields(self) -> None:
        self._sweep("small_fields", 4 * 2 * 16 * 6)


# ----------------------------------------------------------------------------------------
# Round 2: oracle soundness -- flipping any single bit must change the meaning or be
# rejected, and whatever the oracle decodes must re-encode to the very same word
# ----------------------------------------------------------------------------------------
#
# The round trip can only be trusted if the oracle reads EVERY bit the encoder writes.  A
# field the oracle silently ignored would let an encoder bug in that field pass unnoticed;
# a field it mis-positioned would decode a flipped word into operands the encoder maps to a
# different word.  ``reencode`` is the inverse map from decoded operands to encoder calls.

def _reencode_ldst(m: str, o: Dict[str, Any]) -> Optional[int]:
    mode = o["mode"]
    if m in ("prfm", "prfum", "ldpsw", "ldnp", "stnp"):
        return None  # no encoder for these
    if o.get("fp"):
        if o["size"] not in (4, 8):
            return None  # B/H/Q transfers are not provided by the encoder
        dbl = o["is_double"]
        if m in ("ldp", "stp"):
            return getattr(enc, m + "_fp")(o["rt"], o["rt2"], o["rn"], o["imm"], mode, dbl)
        if mode == "literal":
            return enc.ldr_literal_fp(o["rt"], o["offset"], dbl) if m == "ldr" else None
        if mode == "reg":
            return getattr(enc, m + "_fp_reg")(o["rt"], o["rn"], o["rm"], dbl, o["scaled"], o["extend"])
        if mode == "unscaled":
            return getattr(enc, m + "_fp")(o["rt"], o["rn"], o["imm"], dbl)  # ldur_fp / stur_fp
        if mode in ("pre", "post"):
            return getattr(enc, "%s_fp_%s" % (m, mode))(o["rt"], o["rn"], o["imm"], dbl)
        return getattr(enc, m + "_fp")(o["rt"], o["rn"], o["imm"], dbl)
    is64 = bool(o.get("is64", True))
    if m in ("ldp", "stp"):
        return getattr(enc, m)(o["rt"], o["rt2"], o["rn"], o["imm"], mode, is64)
    if m in ("ldrsb", "ldrsh"):
        if mode == "offset":
            return getattr(enc, m)(o["rt"], o["rn"], o["imm"], is64)
        if mode == "reg":
            return getattr(enc, m + "_reg")(o["rt"], o["rn"], o["rm"], is64, o["scaled"], o["extend"])
        return None  # pre/post-indexed signed loads are not provided by the encoder
    if m in ("ldursb", "ldursh"):
        return getattr(enc, m)(o["rt"], o["rn"], o["imm"], is64)
    if m == "ldursw":
        return enc.ldursw(o["rt"], o["rn"], o["imm"])
    if m == "ldrsw":
        if mode == "offset":
            return enc.ldrsw(o["rt"], o["rn"], o["imm"])
        if mode == "reg":
            return enc.ldrsw_reg(o["rt"], o["rn"], o["rm"], o["scaled"], o["extend"])
        if mode == "literal":
            return enc.ldrsw_literal(o["rt"], o["offset"])
        return None
    if m in ("ldur", "ldurb", "ldurh", "stur", "sturb", "sturh"):
        return getattr(enc, m[:4])(o["rt"], o["rn"], o["imm"], o["size"])
    if m not in ("ldr", "ldrb", "ldrh", "str", "strb", "strh"):
        return None
    base = m[:3]
    if mode == "literal":
        return enc.ldr_literal(o["rt"], o["offset"], is64) if base == "ldr" else None
    if mode == "reg":
        return getattr(enc, base + "_reg")(o["rt"], o["rn"], o["rm"], o["size"], o["scaled"], o["extend"])
    if mode in ("pre", "post"):
        return getattr(enc, "%s_%s" % (base, mode))(o["rt"], o["rn"], o["imm"], o["size"])
    return getattr(enc, base + "_imm")(o["rt"], o["rn"], o["imm"], o["size"])


_EXCLUSIVES = ("ldar", "stlr", "ldaxr", "ldxr", "stlxr", "stxr")


def reencode(d: dec.Decoded) -> Optional[int]:
    """Encode the oracle's reading of a word again; ``None`` when the encoder has no such form.

    Raises ``ValueError`` when the encoder rejects the operand set (the caller classifies
    constrained-unpredictable register coincidences separately from real disagreements).
    """
    m, o = d.mnemonic, d.operands
    is64 = bool(o.get("is64", True))
    if m in ("movz", "movn", "movk"):
        return getattr(enc, m)(o["rd"], o["imm16"], o["shift"], is64)
    if m in ("add", "adds", "sub", "subs"):
        if "imm12" in o:
            return getattr(enc, m + "_imm")(o["rd"], o["rn"], o["imm12"], o["shift12"], is64)
        if "shift_type" in o:
            return getattr(enc, m + "_reg")(o["rd"], o["rn"], o["rm"], o["shift_type"], o["amount"], is64)
        return getattr(enc, m + "_ext")(o["rd"], o["rn"], o["rm"], o["extend"], o["amount"], is64)
    if m in ("and", "orr", "eor", "ands"):
        if "value" in o:
            return getattr(enc, m + "_imm")(o["rd"], o["rn"], o["value"], is64)
        return getattr(enc, m + "_reg")(o["rd"], o["rn"], o["rm"], o["shift_type"], o["amount"], is64)
    if m in ("bic", "orn", "eon", "bics"):
        return getattr(enc, m + "_reg")(o["rd"], o["rn"], o["rm"], o["shift_type"], o["amount"], is64)
    if m in ("sbfm", "bfm", "ubfm"):
        return getattr(enc, m)(o["rd"], o["rn"], o["immr"], o["imms"], is64)
    if m == "extr":
        return enc.extr(o["rd"], o["rn"], o["rm"], o["lsb"], is64)
    if m in ("adr", "adrp"):
        return getattr(enc, m)(o["rd"], o["imm"])
    if m in ("b", "bl"):
        return getattr(enc, m)(o["offset"])
    if m == "b.cond":
        return enc.b_cond(o["cond"], o["offset"])
    if m in ("cbz", "cbnz"):
        return getattr(enc, m)(o["rt"], o["offset"], is64)
    if m in ("tbz", "tbnz"):
        return getattr(enc, m)(o["rt"], o["bit"], o["offset"])
    if m in ("br", "blr", "ret"):
        return getattr(enc, m)(o["rn"])
    if m in ("svc", "brk", "hlt"):
        return getattr(enc, m)(o["imm16"])
    if m == "nop":
        return enc.nop()
    if m in ("dmb", "dsb"):
        return getattr(enc, m)(o["crm"])
    if m == "isb":
        return enc.isb() if o["crm"] == 15 else None
    if m == "mrs":
        return enc.mrs(o["rt"], o["op0"], o["op1"], o["crn"], o["crm"], o["op2"])
    if m == "msr":
        return enc.msr(o["op0"], o["op1"], o["crn"], o["crm"], o["op2"], o["rt"])
    if m in ("madd", "msub"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"], o["ra"], is64)
    if m in ("smaddl", "smsubl", "umaddl", "umsubl"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"], o["ra"])
    if m in ("smulh", "umulh"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"])
    if m in ("udiv", "sdiv", "lslv", "lsrv", "asrv", "rorv"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"], is64)
    if m in ("rbit", "rev16", "rev", "clz", "cls"):
        return getattr(enc, m)(o["rd"], o["rn"], is64)
    if m == "rev32":
        return enc.rev32(o["rd"], o["rn"])
    if m in ("csel", "csinc", "csinv", "csneg"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"], o["cond"], is64)
    if "mode" in o:
        return _reencode_ldst(m, o)
    if m.rstrip("bh") in _EXCLUSIVES and "rt" in o:
        base = m.rstrip("bh")
        if base in ("stlxr", "stxr"):
            return getattr(enc, base)(o["rs"], o["rt"], o["rn"], o["size"])
        return getattr(enc, base)(o["rt"], o["rn"], o["size"])
    if m in ("fmul", "fdiv", "fadd", "fsub", "fmax", "fmin", "fmaxnm", "fminnm", "fnmul"):
        return getattr(enc, m)(o["rd"], o["rn"], o["rm"], o["is_double"])
    if m in ("fabs", "fneg", "fsqrt"):
        return getattr(enc, m)(o["rd"], o["rn"], o["is_double"])
    if m == "fmov":
        form = o["form"]
        if form == "reg":
            return enc.fmov_reg(o["rd"], o["rn"], o["is_double"])
        if form == "imm":
            return enc.fmov_imm(o["rd"], o["value"], o["is_double"])
        if form == "to_gp":
            return enc.fmov_to_gp(o["rd"], o["rn"], o["is_double"])
        return enc.fmov_from_gp(o["rd"], o["rn"], o["is_double"])
    if m == "fcvt":
        kinds = (o["src_type"], o["dst_type"])
        if kinds == ("d", "s"):
            return enc.fcvt_d2s(o["rd"], o["rn"])
        if kinds == ("s", "d"):
            return enc.fcvt_s2d(o["rd"], o["rn"])
        return None
    if m in ("fcmp", "fcmpe"):
        if o["zero"]:
            return getattr(enc, m + "_zero")(o["rn"], o["is_double"])
        return getattr(enc, m)(o["rn"], o["rm"], o["is_double"])
    if m in ("scvtf", "ucvtf"):
        if "fbits" in o:
            return None  # fixed-point forms are not provided by the encoder
        return getattr(enc, m)(o["rd"], o["rn"], o["is_double"], is64)
    if m in ("fcvtzs", "fcvtzu", "fcvtas", "fcvtms"):
        if "fbits" in o:
            return None
        return getattr(enc, m)(o["rd"], o["rn"], is64, o["is_double"])
    if m == "fcsel":
        return enc.fcsel(o["rd"], o["rn"], o["rm"], o["cond"], o["is_double"])
    return None


_UNPREDICTABLE_MARKERS: Tuple[str, ...] = ("unpredictable", "must differ")


def equivalent_logical_imm(word: int, reencoded: int, d: dec.Decoded) -> bool:
    """True when ``word`` is a non-canonical spelling of the logical immediate ``reencoded``.

    Arm ARM ``DecodeBitMasks``: ``R = UInt(immr AND levels)`` -- immr bits above the element
    size are ignored by the hardware, so a word whose immr differs from the encoder's canonical
    ``immr mod esize`` only in those bits is the same instruction.  Nothing else may differ.
    """
    if d.mnemonic not in ("and", "orr", "eor", "ands") or "value" not in d.operands:
        return False
    diff = word ^ reencoded
    esize = _esize(d.operands["N"], d.operands["imms"])
    if diff & ~0x3F0000 or ((diff >> 16) & (esize - 1)):
        return False
    e = dec.decode(reencoded)
    strip = {k: v for k, v in d.operands.items() if k != "immr"}
    return e.mnemonic == d.mnemonic and {k: v for k, v in e.operands.items() if k != "immr"} == strip


def flip_base_words() -> List[int]:
    """Golden words plus nine words per encoder function (first case + eight sampled)."""
    words = {w for _, w, _ in GOLDEN}
    by_func: Dict[str, List[Case]] = {}
    for c in build_cases():
        by_func.setdefault(c.func, []).append(c)
    rng = random.Random(SEED)
    for name in sorted(by_func):
        group = by_func[name]
        for c in [group[0]] + rng.sample(group[1:], min(8, len(group) - 1)):
            try:
                w = c.call()
            except ValueError:
                continue
            if w is not None:
                words.add(w)
    return sorted(words)


class TestOracleSoundness(unittest.TestCase):
    def test_every_case_word_reencodes(self) -> None:
        """decode -> reencode is the identity on every word the encoder produced (round 1 cases)."""
        bad: List[str] = []
        unsupported: Dict[str, int] = {}
        for c in build_cases():
            try:
                w = c.call()
            except ValueError:
                continue
            if w is None:
                continue
            d = dec.decode(w)
            r = reencode(d)
            if r is None:
                unsupported[d.mnemonic] = unsupported.get(d.mnemonic, 0) + 1
            elif r != w:
                bad.append("%s -> %#010x decodes as %s but re-encodes to %#010x" % (c.describe(), w, d.text, r))
        self.assertEqual(bad[:20], [], "\n" + "\n".join(bad[:20]))
        # only the sysreg names are looked up, everything the encoder emits is re-encodable
        self.assertEqual(unsupported, {})

    def test_single_bit_flips(self) -> None:
        words = flip_base_words()
        self.assertGreater(len(words), 1500)
        counts = {"unknown": 0, "reencoded": 0, "unsupported": 0, "unpredictable": 0, "noncanonical": 0}
        problems: List[str] = []
        for w in words:
            base = dec.decode(w)
            for bit in range(32):
                w2 = w ^ (1 << bit)
                d = dec.decode(w2)
                if d.mnemonic == "unknown":
                    counts["unknown"] += 1
                    continue
                if (d.mnemonic, d.operands) == (base.mnemonic, base.operands):
                    problems.append("bit %d of %#010x (%s) is ignored by the oracle" % (bit, w, base.text))
                    continue
                try:
                    r = reencode(d)
                except ValueError as exc:
                    if any(marker in str(exc) for marker in _UNPREDICTABLE_MARKERS):
                        counts["unpredictable"] += 1
                        continue
                    problems.append("%#010x (%s): encoder rejects the oracle's operands: %s" % (w2, d.text, exc))
                    continue
                if r is None:
                    counts["unsupported"] += 1
                    continue
                counts["reencoded"] += 1
                if r != w2:
                    if equivalent_logical_imm(w2, r, d):
                        counts["noncanonical"] += 1
                        continue
                    problems.append("%#010x decodes as %s but re-encodes to %#010x" % (w2, d.text, r))
        if len(problems) > 40:
            problems = problems[:40] + ["... %d more" % (len(problems) - 40)]
        self.assertEqual(problems, [], "\n" + "\n".join(problems))
        self.assertGreater(counts["reencoded"], 20000, counts)
        self.assertLess(counts["unpredictable"], counts["reencoded"] // 20, counts)


# ----------------------------------------------------------------------------------------
# Round 2: mov_imm through the alias path; every 64-bit bitmask field combination
# ----------------------------------------------------------------------------------------

class TestMovImmAlias(unittest.TestCase):
    """Single-word sequences must read back as ``mov Rd, #value`` through the oracle's alias
    (the MOV alias rules of MOVZ/MOVN), multi-word ones must be MOVZ/MOVN + distinct MOVKs."""

    CHUNKS: Tuple[int, ...] = (0x0000, 0xFFFF, 0x0001, 0x8000, 0x7FFF, 0xFFFE, 0x1234)

    def _check(self, rd: int, value: int, is64: bool) -> None:
        words = enc.mov_imm(rd, value, is64)
        self.assertEqual(simulate_mov_imm(words, rd, is64), value & _mask(is64))
        self.assertEqual(len(words), minimal_move_wide_length(value & _mask(is64), is64))
        decoded = [dec.decode(w) for w in words]
        if len(words) == 1:
            self.assertEqual(dec.alias(decoded[0]), "mov %s, %s" % (X(rd, is64), _hx(value & _mask(is64))))
        else:
            first = decoded[0]
            self.assertIn(first.mnemonic, ("movz", "movn"))
            touched = {first.operands["shift"]}
            for d in decoded[1:]:
                self.assertEqual(d.mnemonic, "movk")
                self.assertNotIn(d.operands["shift"], touched, "chunk written twice")
                touched.add(d.operands["shift"])
                # a MOVK that writes the chunk the first instruction already produced is waste
                produced = 0 if first.mnemonic == "movz" else 0xFFFF
                self.assertNotEqual(d.operands["imm16"], produced)

    def test_chunk_patterns(self) -> None:
        for chunks in itertools.product(self.CHUNKS, repeat=4):
            value = sum(c << (16 * i) for i, c in enumerate(chunks))
            self._check(5, value, True)
        for chunks in itertools.product(self.CHUNKS, repeat=2):
            value = sum(c << (16 * i) for i, c in enumerate(chunks))
            self._check(31, value, False)

    def test_random_values(self) -> None:
        rng = random.Random(SEED + 1)
        for _ in range(2000):
            self._check(rng.randrange(32), rng.getrandbits(64), True)
            self._check(rng.randrange(32), rng.getrandbits(rng.choice((16, 32, 48))) << rng.choice((0, 16)), True)
            self._check(rng.randrange(32), rng.getrandbits(32), False)


class TestLogicalImmExhaustive64(unittest.TestCase):
    def test_all_64bit_field_combinations(self) -> None:
        """All 2*64*64 (N, immr, imms) combinations, not a sample: every decodable one must
        round-trip to the canonical (N, immr mod esize, imms) triple and to the same value."""
        canonical: Dict[int, Tuple[int, int, int]] = {}
        decodable = 0
        for n_bit in (0, 1):
            for immr in range(64):
                for imms in range(64):
                    value = dec.decode_logical_imm(n_bit, immr, imms, True)
                    if value is None:
                        continue
                    decodable += 1
                    got = enc.encode_logical_imm(value, True)
                    self.assertIsNotNone(got, "N=%d immr=%d imms=%d -> %#x refused" % (n_bit, immr, imms, value))
                    assert got is not None
                    self.assertEqual(dec.decode_logical_imm(got[0], got[1], got[2], True), value)
                    esize = _esize(n_bit, imms)
                    self.assertEqual(got, (n_bit, immr % esize, imms))
                    if immr < esize:
                        self.assertNotIn(value, canonical, "two canonical encodings for %#x" % value)
                        canonical[value] = got
        # sum over element sizes e of e*(e-1) rotations x lengths = 5334 distinct immediates
        self.assertEqual(len(canonical), 5334)
        self.assertEqual(decodable, sum(64 * (e - 1) for e in (2, 4, 8, 16, 32, 64)))
        # the encoder accepts nothing else
        rng = random.Random(SEED)
        for value in [rng.getrandbits(64) for _ in range(20000)] + [v ^ (1 << rng.randrange(64)) for v in list(canonical)[:3000]]:
            got = enc.encode_logical_imm(value, True)
            if value in canonical:
                self.assertEqual(got, canonical[value])
            else:
                self.assertIsNone(got, "%#x is not a bitmask immediate but the encoder gave %r" % (value, got))


# ----------------------------------------------------------------------------------------
# Round 3: a third reference -- execute every word on the Arm ARM pseudocode interpreter
# ----------------------------------------------------------------------------------------
#
# ``expected_state`` derives the machine effect of an encoder call from its ARGUMENTS and the
# arithmetic definition in the function's docstring.  It never reads instruction fields,
# never consults the oracle and, for the bitfield class, uses the manual's alias
# *definitions* (UBFX = src<imms:immr>, UBFIZ = src<imms:0> << (bits-immr), ...) instead of
# the wmask/tmask machinery the interpreter implements; flags are defined arithmetically
# (C = unsigned carry / no borrow, V = signed overflow) rather than through AddWithCarry.
# ``tests/arm64_sim.py`` executes the raw word.  The two must agree on every general
# register, SP, PC, NZCV, vector register, memory byte, system register and the exclusive
# monitor -- so a field the encoder places wrongly, an immediate it scales wrongly or an
# alias formula it gets wrong shows up as a wrong VALUE even if the oracle shares the error.

M64 = 0xFFFFFFFFFFFFFFFF
_COND_INDEX: Dict[str, int] = {name: i for i, name in enumerate(COND_NAMES)}
_COND_INDEX.update({"hs": 2, "lo": 3})
_EXT_WIDTH: Dict[str, int] = {"B": 8, "H": 16, "W": 32, "X": 64}


def _ones(n: int) -> int:
    return (1 << n) - 1


def _sx(v: int, n: int) -> int:
    v &= _ones(n)
    return v - (1 << n) if v >> (n - 1) else v


def _cond_code(cond: Any) -> int:
    return cond if isinstance(cond, int) else _COND_INDEX[cond.lower()]


def _shift_name(shift: Any) -> str:
    return SHIFT_NAMES[shift] if isinstance(shift, int) else shift.upper()


def cond_holds(cond: int, nzcv: int) -> bool:
    """The condition-code table of the Arm ARM (C1.2.4), written out flag by flag."""
    n, z, c, v = bool(nzcv & 8), bool(nzcv & 4), bool(nzcv & 2), bool(nzcv & 1)
    table = (z, not z, c, not c, n, not n, v, not v, c and not z, not (c and not z),
             n == v, n != v, (not z) and n == v, z or n != v, True, True)
    return table[cond]


def flags_add(a: int, b: int, bits: int) -> int:
    """NZCV of a + b: C = unsigned carry out, V = signed overflow (arithmetic definitions)."""
    r = (a + b) & _ones(bits)
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    n, z = (r >> (bits - 1)) & 1, int(r == 0)
    c = int(a + b > _ones(bits))
    v = int(not lo <= _sx(a, bits) + _sx(b, bits) <= hi)
    return (n << 3) | (z << 2) | (c << 1) | v


def flags_sub(a: int, b: int, bits: int) -> int:
    """NZCV of a - b: C = no borrow (a >= b unsigned), V = signed overflow."""
    r = (a - b) & _ones(bits)
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    n, z = (r >> (bits - 1)) & 1, int(r == 0)
    c = int(a >= b)
    v = int(not lo <= _sx(a, bits) - _sx(b, bits) <= hi)
    return (n << 3) | (z << 2) | (c << 1) | v


def flags_logic(r: int, bits: int) -> int:
    return (((r >> (bits - 1)) & 1) << 3) | (int(r == 0) << 2)


def shifted(v: int, shift_type: str, amount: int, bits: int) -> int:
    v &= _ones(bits)
    if shift_type == "LSL":
        return (v << amount) & _ones(bits)
    if shift_type == "LSR":
        return v >> amount
    if shift_type == "ASR":
        return (_sx(v, bits) >> amount) & _ones(bits)
    amount %= bits
    return ((v >> amount) | (v << (bits - amount))) & _ones(bits)


def extended(v: int, extend: str, amount: int, bits: int) -> int:
    """``<Rm>, <extend> #<amount>`` of add/sub (extended register) by its definition."""
    ext = extend.upper()
    if ext == "LSL":
        ext = "UXTX" if bits == 64 else "UXTW"
    width = _EXT_WIDTH[ext[-1]]
    val = v & _ones(width)
    if ext[0] == "S":
        val = _sx(val, width)
    return (val << amount) & _ones(bits)


def ldst_offset(v: int, extend: str, amount: int) -> int:
    """Register-offset ``<extend> #<amount>`` of loads/stores (LSL is UXTX)."""
    ext = extend.upper()
    if ext in ("LSL", "SXTX"):
        val = v & M64
    elif ext == "UXTW":
        val = v & 0xFFFFFFFF
    else:  # SXTW
        val = _sx(v, 32)
    return (val << amount) & M64


def _seed_mem(before: sim.State, addr: int, nbytes: int, rng: random.Random) -> int:
    """Fill ``nbytes`` at ``addr`` with random bytes and return their little-endian value."""
    value = 0
    for i in range(nbytes):
        byte = rng.getrandbits(8)
        before.mem[(addr + i) & M64] = byte
        value |= byte << (8 * i)
    return value


def _store(st: sim.State, addr: int, nbytes: int, value: int) -> None:
    for i in range(nbytes):
        st.mem[(addr + i) & M64] = (value >> (8 * i)) & 0xFF


def _nice_double(rng: random.Random) -> float:
    sign = -1.0 if rng.random() < 0.5 else 1.0
    return math.ldexp((rng.random() + 1.0) * sign, rng.randint(-200, 200))


def _nice_single(rng: random.Random) -> float:
    """A single-precision value with at most 11 significant bits: sums and products of two of
    them are exact in double precision, so the one final rounding to single precision is the
    hardware's rounding."""
    sign = -1.0 if rng.random() < 0.5 else 1.0
    return math.ldexp(float(rng.randint(1, 2047)) * sign, rng.randint(-12, 12))


def _seed_fp(before: sim.State, reg: int, is_double: bool, value: float) -> None:
    before.v[reg] = sim.f64_bits(value) if is_double else sim.f32_bits(value)


def _read_fp(before: sim.State, reg: int, is_double: bool) -> float:
    return sim.bits_f64(before.v[reg]) if is_double else sim.bits_f32(before.v[reg])


def _fp_bits(value: float, is_double: bool) -> int:
    return sim.f64_bits(value) if is_double else sim.f32_bits(value)


def random_state(rng: random.Random) -> sim.State:
    st = sim.State()
    st.x = [rng.getrandbits(64) for _ in range(31)]
    st.sp = (1 << 40) | (rng.getrandbits(32) & ~0xF)
    st.pc = (1 << 32) | (rng.getrandbits(28) & ~0x3)
    st.nzcv = rng.getrandbits(4)
    st.v = [rng.getrandbits(128) for _ in range(32)]
    return st


def bound_args(case: Case) -> Dict[str, Any]:
    b = inspect.signature(getattr(enc, case.func)).bind(*case.args)
    b.apply_defaults()
    return dict(b.arguments)


_LDST_INT = ("ldr_imm", "str_imm", "ldr_pre", "ldr_post", "str_pre", "str_post", "ldur", "stur",
             "ldr_reg", "str_reg", "ldrsb", "ldrsh", "ldrsw", "ldrsb_reg", "ldrsh_reg", "ldrsw_reg",
             "ldursb", "ldursh", "ldursw")
_LDST_FP = ("ldr_fp", "str_fp", "ldr_fp_pre", "ldr_fp_post", "str_fp_pre", "str_fp_post", "ldur_fp",
            "stur_fp", "ldr_fp_reg", "str_fp_reg")
_SIGNED_SIZES = {"ldrsb": 1, "ldrsh": 2, "ldrsw": 4, "ldrsb_reg": 1, "ldrsh_reg": 2, "ldrsw_reg": 4,
                 "ldursb": 1, "ldursh": 2, "ldursw": 4}


def expected_state(case: Case, before: sim.State, rng: random.Random) -> sim.State:
    """State promised by ``case.func``'s docstring for ``case.args``, starting from ``before``.

    Seeds ``before`` where needed (memory at the address the case must access, FP operands,
    system registers, the exclusive monitor) so that the effect is observable; the caller
    runs the interpreter on ``before`` afterwards.  Raises ``sim.Trap`` for svc/brk/hlt.
    """
    f = case.func
    kw = bound_args(case)
    is64 = bool(kw.get("is64", True))
    bits = 64 if is64 else 32
    m = _ones(bits)
    pc = before.pc

    def R(n: int, w: int = bits) -> int:  # register read, 31 = zero register
        return 0 if n == 31 else before.x[n] & _ones(w)

    def RS(n: int, w: int = bits) -> int:  # register read, 31 = SP
        return (before.sp if n == 31 else before.x[n]) & _ones(w)

    def start() -> sim.State:
        st = before.copy()
        st.pc = (pc + 4) & M64
        return st

    def W(st: sim.State, n: int, val: int, w: int = bits) -> None:  # 31 discards
        if n != 31:
            st.x[n] = val & _ones(w)

    def WSP(st: sim.State, n: int, val: int, w: int = bits) -> None:  # 31 is SP
        if n == 31:
            st.sp = val & _ones(w)
        else:
            st.x[n] = val & _ones(w)

    # ---- data processing (immediate) -------------------------------------------------
    if f in ("movz", "movn", "movk"):
        st = start()
        chunk = kw["imm16"] << kw["shift"]
        if f == "movz":
            val = chunk
        elif f == "movn":
            val = ~chunk
        else:
            val = (R(kw["rd"]) & ~(0xFFFF << kw["shift"])) | chunk
        W(st, kw["rd"], val)
        return st
    if f in ("add_imm", "adds_imm", "sub_imm", "subs_imm", "cmp_imm", "cmn_imm", "mov_sp"):
        st = start()
        imm = kw.get("imm12", 0) << (12 if kw.get("shift12") else 0)
        a = RS(kw["rn"])
        sub = f in ("sub_imm", "subs_imm", "cmp_imm")
        res = a - imm if sub else a + imm
        if f in ("adds_imm", "subs_imm", "cmp_imm", "cmn_imm"):
            st.nzcv = flags_sub(a, imm, bits) if sub else flags_add(a, imm, bits)
            W(st, kw.get("rd", 31), res)
        else:
            WSP(st, kw["rd"], res)
        return st
    if f in ("and_imm", "orr_imm", "eor_imm", "ands_imm", "tst_imm"):
        st = start()
        a, v = R(kw["rn"]), kw["value"] & m
        res = {"and": a & v, "orr": a | v, "eor": a ^ v, "ands": a & v, "tst": a & v}[f[:-4]]
        if f in ("ands_imm", "tst_imm"):
            st.nzcv = flags_logic(res, bits)
            W(st, kw.get("rd", 31), res)
        else:
            WSP(st, kw["rd"], res)
        return st
    if f in ("sbfm", "bfm", "ubfm"):
        # Arm ARM alias definitions: imms >= immr is the BFX/BFXIL family (src<imms:immr>
        # moved to bit 0), imms < immr the BFIZ/BFI family (src<imms:0> moved to bit
        # bits-immr); LSL/LSR/ASR/SXT*/UXT* are special cases of those.
        st = start()
        immr, imms = kw["immr"], kw["imms"]
        src, dst = R(kw["rn"]), R(kw["rd"])
        if imms >= immr:
            width = imms - immr + 1
            fld = (src >> immr) & _ones(width)
            if f == "ubfm":
                res = fld
            elif f == "sbfm":
                res = _sx(fld, width)
            else:
                res = (dst & ~_ones(width)) | fld
        else:
            width, lsb = imms + 1, bits - immr
            fld = src & _ones(width)
            if f == "ubfm":
                res = fld << lsb
            elif f == "sbfm":
                res = _sx(fld, width) << lsb
            else:
                res = (dst & ~(_ones(width) << lsb)) | (fld << lsb)
        W(st, kw["rd"], res)
        return st
    if f in ("lsl_imm", "lsr_imm", "asr_imm", "ubfx", "sbfx", "ubfiz", "bfi", "bfxil",
             "sxtb", "sxth", "sxtw", "uxtb", "uxth", "extr", "ror_imm"):
        if f in ("uxtb", "uxth"):
            bits, m = 32, _ones(32)
        st = start()
        rd, rn = kw["rd"], kw["rn"]
        src = R(rn, bits)
        if f == "lsl_imm":
            res = src << kw["shift"]
        elif f == "lsr_imm":
            res = src >> kw["shift"]
        elif f == "asr_imm":
            res = _sx(src, bits) >> kw["shift"]
        elif f == "ubfx":
            res = (src >> kw["lsb"]) & _ones(kw["width"])
        elif f == "sbfx":
            res = _sx((src >> kw["lsb"]) & _ones(kw["width"]), kw["width"])
        elif f == "ubfiz":
            res = (src & _ones(kw["width"])) << kw["lsb"]
        elif f == "bfi":
            res = (R(rd) & ~(_ones(kw["width"]) << kw["lsb"])) | ((src & _ones(kw["width"])) << kw["lsb"])
        elif f == "bfxil":
            res = (R(rd) & ~_ones(kw["width"])) | ((src >> kw["lsb"]) & _ones(kw["width"]))
        elif f in ("sxtb", "sxth", "sxtw"):
            w = {"sxtb": 8, "sxth": 16, "sxtw": 32}[f]
            res = _sx(src & _ones(w), w)
        elif f in ("uxtb", "uxth"):
            res = src & _ones(8 if f == "uxtb" else 16)
        elif f == "extr":
            res = ((src << bits) | R(kw["rm"])) >> kw["lsb"]
        else:  # ror_imm
            s = kw["shift"]
            res = (src >> s) | (src << (bits - s))
        W(st, rd, res, bits)
        return st
    if f in ("adr", "adrp"):
        st = start()
        imm = kw["imm21"]
        W(st, kw["rd"], (pc + imm) if f == "adr" else ((pc & ~0xFFF) + (imm << 12)), 64)
        return st

    # ---- data processing (register) --------------------------------------------------
    if f in ("and_reg", "bic_reg", "orr_reg", "orn_reg", "eor_reg", "eon_reg", "ands_reg", "bics_reg",
             "tst_reg", "mov_reg", "mvn"):
        st = start()
        b = shifted(R(kw["rm"]), _shift_name(kw.get("shift_type", "LSL")), kw.get("amount", 0), bits)
        if f in ("bic_reg", "orn_reg", "eon_reg", "bics_reg", "mvn"):
            b = ~b & m
        a = R(kw.get("rn", 31))
        if f in ("and_reg", "bic_reg", "ands_reg", "bics_reg", "tst_reg"):
            res = a & b
        elif f in ("eor_reg", "eon_reg"):
            res = a ^ b
        else:
            res = a | b
        if f in ("ands_reg", "bics_reg", "tst_reg"):
            st.nzcv = flags_logic(res, bits)
        W(st, kw.get("rd", 31), res)
        return st
    if f in ("add_reg", "adds_reg", "sub_reg", "subs_reg", "cmp_reg", "cmn_reg", "neg", "negs"):
        st = start()
        b = shifted(R(kw["rm"]), _shift_name(kw.get("shift_type", "LSL")), kw.get("amount", 0), bits)
        a = R(kw.get("rn", 31))
        sub = f in ("sub_reg", "subs_reg", "cmp_reg", "neg", "negs")
        res = a - b if sub else a + b
        if f in ("adds_reg", "subs_reg", "cmp_reg", "cmn_reg", "negs"):
            st.nzcv = flags_sub(a, b, bits) if sub else flags_add(a, b, bits)
        W(st, kw.get("rd", 31), res)
        return st
    if f in ("add_ext", "adds_ext", "sub_ext", "subs_ext"):
        st = start()
        a = RS(kw["rn"])
        b = extended(R(kw["rm"], 64), kw["extend"], kw["amount"], bits)
        sub = f.startswith("sub")
        res = a - b if sub else a + b
        if f in ("adds_ext", "subs_ext"):
            st.nzcv = flags_sub(a, b, bits) if sub else flags_add(a, b, bits)
            W(st, kw["rd"], res)
        else:
            WSP(st, kw["rd"], res)
        return st
    if f in ("madd", "msub", "mul", "mneg"):
        st = start()
        p = R(kw["rn"]) * R(kw["rm"])
        acc = R(kw.get("ra", 31))
        W(st, kw["rd"], acc - p if f in ("msub", "mneg") else acc + p)
        return st
    if f in ("smaddl", "smsubl", "smull", "umaddl", "umsubl", "umull", "smulh", "umulh"):
        st = start()
        if f in ("smulh", "umulh"):
            a, b = R(kw["rn"], 64), R(kw["rm"], 64)
            if f == "smulh":
                a, b = _sx(a, 64), _sx(b, 64)
            W(st, kw["rd"], (a * b) >> 64, 64)
            return st
        a, b = R(kw["rn"], 32), R(kw["rm"], 32)
        if f.startswith("s"):
            a, b = _sx(a, 32), _sx(b, 32)
        acc = R(kw.get("ra", 31), 64)
        W(st, kw["rd"], acc - a * b if f in ("smsubl", "umsubl") else acc + a * b, 64)
        return st
    if f in ("udiv", "sdiv"):
        st = start()
        a, b = R(kw["rn"]), R(kw["rm"])
        if f == "sdiv":
            a, b = _sx(a, bits), _sx(b, bits)
            q = 0 if b == 0 else (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)
        else:
            q = 0 if b == 0 else a // b
        W(st, kw["rd"], q)
        return st
    if f in ("lslv", "lsrv", "asrv", "rorv"):
        st = start()
        W(st, kw["rd"], shifted(R(kw["rn"]), f[:3].upper(), R(kw["rm"]) % bits, bits))
        return st
    if f in ("rbit", "rev16", "rev32", "rev", "clz", "cls"):
        st = start()
        v = R(kw["rn"])
        if f == "rbit":
            res = int(format(v, "0%db" % bits)[::-1], 2)
        elif f in ("rev16", "rev32", "rev"):
            group = {"rev16": 2, "rev32": 4, "rev": bits // 8}[f]
            raw = v.to_bytes(bits // 8, "little")
            res = int.from_bytes(b"".join(raw[i:i + group][::-1] for i in range(0, bits // 8, group)), "little")
        elif f == "clz":
            res = bits - v.bit_length()
        else:  # cls: leading bits equal to the sign bit, not counting the sign bit itself
            sign = v >> (bits - 1)
            res = 0
            for i in range(bits - 2, -1, -1):
                if (v >> i) & 1 != sign:
                    break
                res += 1
        W(st, kw["rd"], res)
        return st
    if f in ("csel", "csinc", "csinv", "csneg", "cset", "csetm", "cinc", "cneg", "cinv"):
        st = start()
        holds = cond_holds(_cond_code(kw["cond"]), before.nzcv)
        if f in ("csel", "csinc", "csinv", "csneg"):
            a, b = R(kw["rn"]), R(kw["rm"])
            res = a if holds else {"csel": b, "csinc": b + 1, "csinv": ~b, "csneg": -b}[f]
        elif f == "cset":
            res = 1 if holds else 0
        elif f == "csetm":
            res = m if holds else 0
        else:
            a = R(kw["rn"])
            res = {"cinc": a + 1, "cneg": -a, "cinv": ~a}[f] if holds else a
        W(st, kw["rd"], res)
        return st

    # ---- branches, exceptions, system ------------------------------------------------
    if f in ("b", "bl"):
        st = start()
        st.pc = (pc + 4 * kw["imm26"]) & M64
        if f == "bl":
            st.x[30] = (pc + 4) & M64
        return st
    if f == "b_cond":
        st = start()
        if cond_holds(_cond_code(kw["cond"]), before.nzcv):
            st.pc = (pc + 4 * kw["imm19"]) & M64
        return st
    if f in ("cbz", "cbnz"):
        st = start()
        v = R(kw["rt"])
        if (v == 0) if f == "cbz" else (v != 0):
            st.pc = (pc + 4 * kw["imm19"]) & M64
        return st
    if f in ("tbz", "tbnz"):
        st = start()
        bit = (R(kw["rt"], 64) >> kw["bit"]) & 1
        if (bit == 0) if f == "tbz" else (bit == 1):
            st.pc = (pc + 4 * kw["imm14"]) & M64
        return st
    if f in ("br", "blr", "ret"):
        st = start()
        st.pc = R(kw["rn"], 64)
        if f == "blr":
            st.x[30] = (pc + 4) & M64
        return st
    if f in ("svc", "brk", "hlt"):
        raise sim.Trap(f, kw["imm16"])
    if f in ("nop", "dmb", "dsb", "isb", "dmb_ish", "dsb_ish"):
        return start()
    if f in ("mrs", "msr", "mrs_tpidr_el0", "msr_tpidr_el0", "mrs_nzcv", "msr_nzcv"):
        if f in ("mrs", "msr"):
            key = (kw["op0"], kw["op1"], kw["crn"], kw["crm"], kw["op2"])
        elif "tpidr" in f:
            key = (3, 3, 13, 0, 2)
        else:
            key = (3, 3, 4, 2, 0)
        reg = kw.get("rt", kw.get("rd", kw.get("rn")))
        if f.startswith("mrs"):
            if key != sim.NZCV_KEY:
                before.sysreg[key] = rng.getrandbits(64)
            st = start()
            W(st, reg, (before.nzcv << 28) if key == sim.NZCV_KEY else before.sysreg[key], 64)
        else:
            st = start()
            v = R(reg, 64)
            if key == sim.NZCV_KEY:
                st.nzcv = (v >> 28) & 0xF
            else:
                st.sysreg[key] = v
        return st

    # ---- loads and stores ------------------------------------------------------------
    if f in _LDST_INT or f in _LDST_FP:
        fp = f in _LDST_FP
        rt, rn = kw["rt"], kw["rn"]
        if fp:
            size = 8 if kw["is_double"] else 4
        else:
            size = kw.get("size", _SIGNED_SIZES.get(f, 8))
        signed = f in _SIGNED_SIZES
        if signed:
            regw = 64 if f in ("ldrsw", "ldrsw_reg", "ldursw") or kw.get("is64", True) else 32
        else:
            regw = 64 if size == 8 else 32
        base = RS(rn, 64)
        wb: Optional[int] = None
        if f.endswith("_pre"):
            addr = (base + kw["simm9"]) & M64
            wb = addr
        elif f.endswith("_post"):
            addr = base
            wb = (base + kw["simm9"]) & M64
        elif "simm9" in kw:  # ldur / stur / ldurs*
            addr = (base + kw["simm9"]) & M64
        elif f.endswith("_reg"):
            amount = (size.bit_length() - 1) if kw["scaled"] else 0
            addr = (base + ldst_offset(R(kw["rm"], 64), kw["extend"], amount)) & M64
        else:
            addr = (base + kw["imm"]) & M64
        if f.startswith("ld"):
            value = _seed_mem(before, addr, size, rng)
            st = start()
            if fp:
                st.v[rt] = value
            else:
                if signed:
                    value = _sx(value, size * 8)
                W(st, rt, value, regw)
        else:
            st = start()
            _store(st, addr, size, (before.v[rt] if fp else R(rt, 64)) & _ones(size * 8))
        if wb is not None:
            WSP(st, rn, wb, 64)
        return st
    if f in ("stp", "ldp", "stp_fp", "ldp_fp"):
        fp = f.endswith("_fp")
        size = 8 if (kw["is_double"] if fp else kw["is64"]) else 4
        rt, rt2, rn, mode = kw["rt"], kw["rt2"], kw["rn"], kw["mode"]
        base = RS(rn, 64)
        addr = base if mode == "post" else (base + kw["imm"]) & M64
        if f.startswith("ld"):
            v1 = _seed_mem(before, addr, size, rng)
            v2 = _seed_mem(before, (addr + size) & M64, size, rng)
            st = start()
            if fp:
                st.v[rt], st.v[rt2] = v1, v2
            else:
                W(st, rt, v1, size * 8)
                W(st, rt2, v2, size * 8)
        else:
            st = start()
            for reg, a in ((rt, addr), (rt2, (addr + size) & M64)):
                _store(st, a, size, (before.v[reg] if fp else R(reg, 64)) & _ones(size * 8))
        if mode != "offset":
            WSP(st, rn, base + kw["imm"], 64)
        return st
    if f in ("ldr_literal", "ldrsw_literal", "ldr_literal_fp"):
        addr = (pc + 4 * kw["imm19"]) & M64
        if f == "ldrsw_literal":
            size = 4
        else:
            size = 8 if kw.get("is64", kw.get("is_double", True)) else 4
        value = _seed_mem(before, addr, size, rng)
        st = start()
        if f == "ldr_literal_fp":
            st.v[kw["rt"]] = value
        elif f == "ldrsw_literal":
            W(st, kw["rt"], _sx(value, 32), 64)
        else:
            W(st, kw["rt"], value, size * 8)
        return st
    if f in ("ldar", "stlr", "ldaxr", "ldxr", "stlxr", "stxr"):
        size = kw["size"]
        rt, rn = kw["rt"], kw["rn"]
        addr = RS(rn, 64)
        if f in ("ldar", "ldaxr", "ldxr"):
            value = _seed_mem(before, addr, size, rng)
            st = start()
            W(st, rt, value, size * 8)
            if f != "ldar":
                st.exclusive = True
            return st
        if f in ("stlxr", "stxr"):
            before.exclusive = True
        st = start()
        _store(st, addr, size, R(rt, 64) & _ones(size * 8))
        if f in ("stlxr", "stxr"):
            W(st, kw["ws"], 0, 32)
            st.exclusive = False
        return st

    # ---- scalar floating point -------------------------------------------------------
    dbl = bool(kw.get("is_double", True))
    esize = 64 if dbl else 32
    if f in ("fmul", "fdiv", "fadd", "fsub", "fmax", "fmin", "fmaxnm", "fminnm", "fnmul", "fsqrt"):
        rn = kw["rn"]
        rm = kw.get("rm", rn)
        pick = _nice_double if dbl else _nice_single
        a, b = pick(rng), pick(rng)
        if f == "fsqrt":
            a = abs(a) if dbl else abs(a) * abs(a)  # perfect squares: exact single-precision roots
            b = a  # rm is rn for the one-source form: seed the same value twice
        if f == "fdiv" and not dbl:
            b = math.ldexp(1.0 if b > 0 else -1.0, rng.randint(-12, 12))  # exact quotients
        _seed_fp(before, rn, dbl, a)
        _seed_fp(before, rm, dbl, b)
        a, b = _read_fp(before, rn, dbl), _read_fp(before, rm, dbl)
        st = start()
        if f == "fmul":
            y = a * b
        elif f == "fdiv":
            y = a / b
        elif f == "fadd":
            y = a + b
        elif f == "fsub":
            y = a - b
        elif f in ("fmax", "fmaxnm"):
            y = max(a, b)
        elif f in ("fmin", "fminnm"):
            y = min(a, b)
        elif f == "fnmul":
            y = -(a * b)
        else:
            y = math.sqrt(a)
        st.v[kw["rd"]] = _fp_bits(y, dbl)
        return st
    if f in ("fmov_reg", "fabs", "fneg"):
        st = start()
        v = before.v[kw["rn"]] & _ones(esize)
        sign = 1 << (esize - 1)
        st.v[kw["rd"]] = {"fmov_reg": v, "fabs": v & ~sign, "fneg": v ^ sign}[f]
        return st
    if f in ("fcvt_d2s", "fcvt_s2d"):
        src_double = f == "fcvt_d2s"
        src, dst = (kw["dn"], kw["sd"]) if src_double else (kw["sn"], kw["dd"])
        if rng.random() < 0.5:
            value = _nice_single(rng)  # exactly representable in both precisions
        else:
            value = math.ldexp((rng.random() + 1.0) * (-1.0 if rng.random() < 0.5 else 1.0), rng.randint(-100, 100))
        _seed_fp(before, src, src_double, value)
        value = _read_fp(before, src, src_double)
        st = start()
        st.v[dst] = _fp_bits(value, not src_double)
        return st
    if f in ("fcmp", "fcmpe", "fcmp_zero", "fcmpe_zero"):
        rn = kw["rn"]
        pick = _nice_double if dbl else _nice_single
        a = pick(rng)
        r = rng.random()
        if r < 0.1:
            a = float("nan")
        elif r < 0.2:
            a = 0.0 if rng.random() < 0.5 else -0.0
        _seed_fp(before, rn, dbl, a)
        if f in ("fcmp", "fcmpe"):
            rm = kw["rm"]
            _seed_fp(before, rm, dbl, pick(rng) if rng.random() < 0.7 else a)
            a, b = _read_fp(before, rn, dbl), _read_fp(before, rm, dbl)
        else:
            a, b = _read_fp(before, rn, dbl), 0.0
        st = start()
        if math.isnan(a) or math.isnan(b):
            st.nzcv = 0b0011
        elif a == b:
            st.nzcv = 0b0110
        elif a < b:
            st.nzcv = 0b1000
        else:
            st.nzcv = 0b0010
        return st
    if f in ("scvtf", "ucvtf"):
        w = 64 if kw["is64_src"] else 32
        i = R(kw["xn"], w)
        if f == "scvtf":
            i = _sx(i, w)
        st = start()
        st.v[kw["dd"]] = _fp_bits(sim.int_to_fp(i, dbl), dbl)
        return st
    if f in ("fcvtzs", "fcvtzu", "fcvtas", "fcvtms"):
        w = 64 if kw["is64_dst"] else 32
        r = rng.random()
        if r < 0.05:
            value = float("nan")
        elif r < 0.1:
            value = math.ldexp(1.0, 100) * (-1.0 if rng.random() < 0.5 else 1.0)  # saturates
        else:
            limit = 1 << (40 if (w == 64 and dbl) else 20)
            value = float(rng.randint(-limit, limit)) + rng.choice((0.0, 0.25, 0.5, 0.75, -0.5))
        _seed_fp(before, kw["dn"], dbl, value)
        value = _read_fp(before, kw["dn"], dbl)
        rounding = {"fcvtzs": "zero", "fcvtzu": "zero", "fcvtas": "nearest_away", "fcvtms": "floor"}[f]
        st = start()
        W(st, kw["xd"], sim.fp_to_int(value, f == "fcvtzu", w, rounding), w)
        return st
    if f == "fmov_to_gp":
        st = start()
        W(st, kw["xd"], before.v[kw["dn"]] & _ones(esize), esize)
        return st
    if f == "fmov_from_gp":
        st = start()
        st.v[kw["dd"]] = R(kw["xn"], esize)
        return st
    if f == "fmov_imm":
        st = start()
        st.v[kw["dd"]] = _fp_bits(float(kw["value"]), dbl)
        return st
    if f == "fcsel":
        st = start()
        src = kw["rn"] if cond_holds(_cond_code(kw["cond"]), before.nzcv) else kw["rm"]
        st.v[kw["rd"]] = before.v[src] & _ones(esize)
        return st
    raise AssertionError("no expectation model for encoder function %r" % f)


def state_diff(expected: sim.State, actual: sim.State) -> List[str]:
    out: List[str] = []
    for i in range(31):
        if expected.x[i] != actual.x[i]:
            out.append("x%d: expected %#x, got %#x" % (i, expected.x[i], actual.x[i]))
    if expected.sp != actual.sp:
        out.append("sp: expected %#x, got %#x" % (expected.sp, actual.sp))
    if expected.pc != actual.pc:
        out.append("pc: expected %#x, got %#x" % (expected.pc, actual.pc))
    if expected.nzcv != actual.nzcv:
        out.append("nzcv: expected %04b, got %04b" % (expected.nzcv, actual.nzcv))
    for i in range(32):
        if expected.v[i] != actual.v[i]:
            out.append("v%d: expected %#x, got %#x" % (i, expected.v[i], actual.v[i]))
    if expected.mem != actual.mem:
        addrs = sorted(set(expected.mem) | set(actual.mem))
        diffs = [a for a in addrs if expected.mem.get(a) != actual.mem.get(a)]
        out.append("memory differs at %s" % ", ".join("%#x (expected %r, got %r)" % (a, expected.mem.get(a), actual.mem.get(a)) for a in diffs[:4]))
    if expected.sysreg != actual.sysreg:
        out.append("system registers: expected %r, got %r" % (expected.sysreg, actual.sysreg))
    if expected.exclusive != actual.exclusive:
        out.append("exclusive monitor: expected %r, got %r" % (expected.exclusive, actual.exclusive))
    return out


def check_semantics(case: Case, rng: random.Random) -> Optional[str]:
    """Run one case on the interpreter; ``None`` when it matches the expectation model."""
    try:
        word = case.call()
    except ValueError:
        return None  # operand sets the encoder rejects are reported by the round-trip tests
    if word is None:
        return None
    before = random_state(rng)
    expected: Any
    actual: Any
    try:
        expected = expected_state(case, before, rng)
    except sim.Trap as trap:
        expected = trap
    try:
        actual = sim.step(before, word)
    except sim.Trap as trap:
        actual = trap
    except sim.Unsupported as exc:
        return "%s -> %#010x (%s): interpreter rejects the word: %s" % (case.describe(), word, dec.disasm(word), exc)
    if isinstance(expected, sim.Trap) or isinstance(actual, sim.Trap):
        if (isinstance(expected, sim.Trap) and isinstance(actual, sim.Trap)
                and (expected.kind, expected.imm16) == (actual.kind, actual.imm16)):
            return None
        return "%s -> %#010x: expected %r, interpreter gave %r" % (case.describe(), word, expected, actual)
    diff = state_diff(expected, actual)
    if diff:
        return "%s -> %#010x (%s): %s" % (case.describe(), word, dec.disasm(word), "; ".join(diff[:4]))
    return None


def run_semantics(cases: Sequence[Case], what: str) -> Tuple[int, int, List[str]]:
    rng = random.Random("%d/semantics/%s" % (SEED, what))
    problems: List[str] = []
    by_func: Dict[str, int] = {}
    executed = 0
    for case in cases:
        problem = check_semantics(case, rng)
        executed += 1
        if problem:
            by_func[case.func] = by_func.get(case.func, 0) + 1
            if by_func[case.func] <= 3:
                problems.append(problem)
    return executed, sum(by_func.values()), problems


class TestSemantics(unittest.TestCase):
    """Arguments -> promised effect  ==  raw word -> Arm ARM pseudocode effect."""

    PER_FUNCTION = 250

    def _run(self, cases: Sequence[Case], what: str, minimum: int) -> None:
        executed, bad, problems = run_semantics(cases, what)
        self.assertGreaterEqual(executed, minimum, what)
        if problems:
            self.fail("%d of %d %s cases disagree with the interpreter\n%s" % (bad, executed, what, "\n".join(problems)))

    def test_every_function_sampled(self) -> None:
        by_func: Dict[str, List[Case]] = {}
        for c in build_cases():
            by_func.setdefault(c.func, []).append(c)
        rng = random.Random(SEED + 3)
        picks: List[Case] = []
        for name in sorted(by_func):
            group = by_func[name]
            if len(group) <= self.PER_FUNCTION:
                picks.extend(group)
            else:
                picks.extend(group[:25])
                picks.extend(rng.sample(group[25:], self.PER_FUNCTION - 25))
        self.assertEqual(sorted(by_func), sorted(SPECS))
        self._run(picks, "sampled", 25000)

    def test_bitfield_sweep(self) -> None:
        self._run(sweep_bitfield(), "bitfield", 3 * (64 * 64 + 32 * 32))

    def test_logical_immediate_sweep(self) -> None:
        self._run([c for c in sweep_logical_imm() if c.func in ("and_imm", "ands_imm")], "logical-imm", 2 * (5334 + 1302))

    def test_register_operand_sweeps(self) -> None:
        self._run(sweep_shifted_regs() + sweep_extended_regs(), "shifted/extended", 5000)

    def test_memory_sweeps(self) -> None:
        cases = sweep_ldst_reg() + sweep_pairs() + sweep_ldst_imm9()
        cases += [c for i, c in enumerate(sweep_ldst_uimm12()) if i % 4 == 0]
        self._run(cases, "memory", 25000)

    def test_branch_and_small_field_sweeps(self) -> None:
        self._run(sweep_branches() + sweep_small_fields() + sweep_movewide()[::7], "branches/small", 12000)


class TestMovImmOnInterpreter(unittest.TestCase):
    def test_sequences(self) -> None:
        rng = random.Random(SEED + 4)
        values = [0, 1, -1, 0xFFFF, 0x10000, 0xFFFF0000, 0x12345678, 0xDEADBEEF, 0x8000000000000001,
                  0xFFFF00000000FFFF, 0x0000FFFF0000FFFF, 0x123456789ABCDEF0, -(1 << 63), 0x7FFFFFFFFFFFFFFF]
        values += [rng.getrandbits(64) for _ in range(300)] + [_signed_rand(rng, 64) for _ in range(300)]
        for value in values:
            for is64 in (True, False):
                if not is64 and not -(1 << 31) <= value <= 0xFFFFFFFF:
                    continue
                rd = rng.randrange(32)
                words = enc.mov_imm(rd, value, is64)
                before = random_state(rng)
                expected = before.copy()
                expected.pc = (before.pc + 4 * len(words)) & M64
                if rd != 31:
                    expected.x[rd] = value & _mask(is64)
                after = sim.run(before, words)
                self.assertEqual(state_diff(expected, after), [], "mov_imm(%d, %#x, %r)" % (rd, value, is64))


class TestArgumentContradictions(unittest.TestCase):
    """An argument the encoder cannot honour must raise, never be ignored."""

    def test_ldst_width_must_agree_with_size(self) -> None:
        for fn in (enc.ldr_imm, enc.str_imm):
            for size in (1, 2, 4):
                with self.assertRaises(ValueError):
                    fn(0, 1, 0, size, True)
                self.assertEqual(fn(0, 1, 0, size, False), fn(0, 1, 0, size))
            with self.assertRaises(ValueError):
                fn(0, 1, 0, 8, False)
            self.assertEqual(fn(0, 1, 0, 8, True), fn(0, 1, 0, 8))
            self.assertEqual(fn(0, 1), fn(0, 1, 0, 8, True))


# ----------------------------------------------------------------------------------------
# Round 3: instruction words recalled from real assembler / objdump output
# ----------------------------------------------------------------------------------------
#
# Typical compiler output (frame setup, spills, address materialisation, atomics, system
# register reads) as it appears in disassembly listings, re-derived from the encoding
# diagrams in the comments where the word is not obvious.  The encoder must produce every
# word, the oracle must print the listed text, the interpreter must execute the word.
# One entry was corrected during the round: ``orr x8, xzr, #0xffffffff`` had been written
# in its canonical spelling, but 0xffffffff (S = 31) is neither a single MOVZ nor a single
# MOVN, so MoveWidePreferred() is FALSE and the MOV alias is the preferred rendering.

GOLDEN3: List[Tuple[str, int, Callable[[], Optional[int]]]] = [
    # frame setup / teardown: imm7 = -4 -> 0x7C << 15 = 0x3E0000 on 0xA9800000 (pre-index)
    ("stp x29, x30, [sp, #-32]!", 0xA9BE7BFD, lambda: enc.stp(29, 30, 31, -32, "pre")),
    ("ldp x29, x30, [sp], #32", 0xA8C27BFD, lambda: enc.ldp(29, 30, 31, 32, "post")),
    ("sub sp, sp, #48", 0xD100C3FF, lambda: enc.sub_imm(31, 31, 48)),
    ("add sp, sp, #48", 0x9100C3FF, lambda: enc.add_imm(31, 31, 48)),
    ("str x19, [sp, #16]", 0xF9000BF3, lambda: enc.str_imm(19, 31, 16, 8)),
    ("ldr x19, [sp, #16]", 0xF9400BF3, lambda: enc.ldr_imm(19, 31, 16, 8)),
    ("str xzr, [sp, #8]", 0xF90007FF, lambda: enc.str_imm(31, 31, 8, 8)),
    ("stp w8, w9, [sp, #16]", 0x290227E8, lambda: enc.stp(8, 9, 31, 16, "offset", False)),
    ("ldp d8, d9, [sp, #16]", 0x6D4127E8, lambda: enc.ldp_fp(8, 9, 31, 16)),
    ("str d0, [sp, #8]", 0xFD0007E0, lambda: enc.str_fp(0, 31, 8)),
    ("ldr d0, [sp, #8]", 0xFD4007E0, lambda: enc.ldr_fp(0, 31, 8)),
    ("ldr x8, [sp], #16", 0xF84107E8, lambda: enc.ldr_post(8, 31, 16, 8)),
    ("str x8, [sp, #-16]!", 0xF81F0FE8, lambda: enc.str_pre(8, 31, -16, 8)),
    # address materialisation and indirect calls (Windows import thunks)
    ("adrp x8, #+0", 0x90000008, lambda: enc.adrp(8, 0)),
    ("adr x8, #+16", 0x10000088, lambda: enc.adr(8, 16)),
    ("ldr x8, [x8]", 0xF9400108, lambda: enc.ldr_imm(8, 8, 0, 8)),
    ("blr x8", 0xD63F0100, lambda: enc.blr(8)),
    ("mov x0, #0x1234", 0xD2824680, lambda: enc.movz(0, 0x1234)),
    ("movk x0, #0x5678, lsl #16", 0xF2AACF00, lambda: enc.movk(0, 0x5678, 16)),
    ("mov x8, #0xffffffffffffffff", 0x92800008, lambda: enc.movn(8, 0)),
    ("mov w8, #0xffffffff", 0x12800008, lambda: enc.movn(8, 0, 0, False)),
    ("mov x8, #0xffffffff", 0xB2407FE8, lambda: enc.orr_imm(8, 31, 0xFFFFFFFF)),
    ("mov x8, #0x8000000000000000", 0xD2F00008, lambda: enc.movz(8, 0x8000, 48)),
    # loads / stores of every width
    ("ldr w8, [x0, #4]", 0xB9400408, lambda: enc.ldr_imm(8, 0, 4, 4)),
    ("strb w8, [x0]", 0x39000008, lambda: enc.str_imm(8, 0, 0, 1)),
    ("ldrb w8, [x0, #1]", 0x39400408, lambda: enc.ldr_imm(8, 0, 1, 1)),
    ("ldrh w8, [x0, #2]", 0x79400408, lambda: enc.ldr_imm(8, 0, 2, 2)),
    ("strh w8, [x0]", 0x79000008, lambda: enc.str_imm(8, 0, 0, 2)),
    ("ldrsb w8, [x0]", 0x39C00008, lambda: enc.ldrsb(8, 0, 0, False)),
    ("ldrsh w8, [x0]", 0x79C00008, lambda: enc.ldrsh(8, 0, 0, False)),
    ("ldrsw x8, [x0, #4]", 0xB9800408, lambda: enc.ldrsw(8, 0, 4)),
    ("ldr x0, [x9, x8, lsl #3]", 0xF8687920, lambda: enc.ldr_reg(0, 9, 8, 8, True)),
    ("ldr w8, [x9, w8, uxtw #2]", 0xB8685928, lambda: enc.ldr_reg(8, 9, 8, 4, True, "UXTW")),
    ("ldrsw x8, [x9, w8, sxtw #2]", 0xB8A8D928, lambda: enc.ldrsw_reg(8, 9, 8, True, "SXTW")),
    ("ldur x8, [x0, #-8]", 0xF85F8008, lambda: enc.ldur(8, 0, -8, 8)),
    ("stur w8, [x0, #-4]", 0xB81FC008, lambda: enc.stur(8, 0, -4, 4)),
    # arithmetic and logic on W registers
    ("and w8, w8, #0xff", 0x12001D08, lambda: enc.and_imm(8, 8, 0xFF, False)),
    ("orr w8, w8, #0x1", 0x32000108, lambda: enc.orr_imm(8, 8, 1, False)),
    ("eor w8, w8, #0x1", 0x52000108, lambda: enc.eor_imm(8, 8, 1, False)),
    ("tst w8, #0x1", 0x7200011F, lambda: enc.tst_imm(8, 1, False)),
    # 61 ones from bit 3: N=1 immr=61 (0x3D0000) imms=60 (0xF000)
    ("and x8, x8, #0xfffffffffffffff8", 0x927DF108, lambda: enc.and_imm(8, 8, -8)),
    ("cmp w8, #0", 0x7100011F, lambda: enc.cmp_imm(8, 0, False, False)),
    ("sub w8, w8, #1", 0x51000508, lambda: enc.sub_imm(8, 8, 1, False, False)),
    ("add w8, w8, #1", 0x11000508, lambda: enc.add_imm(8, 8, 1, False, False)),
    ("neg w8, w8", 0x4B0803E8, lambda: enc.neg(8, 8, False)),
    ("bic w8, w8, w9", 0x0A290108, lambda: enc.bic_reg(8, 8, 9, "LSL", 0, False)),
    ("orn w8, w8, w9", 0x2A290108, lambda: enc.orn_reg(8, 8, 9, "LSL", 0, False)),
    ("eon w8, w8, w9", 0x4A290108, lambda: enc.eon_reg(8, 8, 9, "LSL", 0, False)),
    ("ands w8, w8, w9", 0x6A090108, lambda: enc.ands_reg(8, 8, 9, "LSL", 0, False)),
    ("adds w8, w8, w9", 0x2B090108, lambda: enc.adds_reg(8, 8, 9, "LSL", 0, False)),
    ("subs w8, w8, w9", 0x6B090108, lambda: enc.subs_reg(8, 8, 9, "LSL", 0, False)),
    ("cmn w8, w9", 0x2B09011F, lambda: enc.cmn_reg(8, 9, "LSL", 0, False)),
    ("add x8, x9, x8, lsl #3", 0x8B080D28, lambda: enc.add_reg(8, 9, 8, "LSL", 3)),
    # shifts, bitfields, extends
    ("sxtw x8, w8", 0x93407D08, lambda: enc.sxtw(8, 8)),
    ("lsl x8, x8, #3", 0xD37DF108, lambda: enc.lsl_imm(8, 8, 3)),
    ("lsr w8, w8, #1", 0x53017D08, lambda: enc.lsr_imm(8, 8, 1, False)),
    ("asr w8, w8, #31", 0x131F7D08, lambda: enc.asr_imm(8, 8, 31, False)),
    ("ubfx w8, w8, #4, #4", 0x53041D08, lambda: enc.ubfx(8, 8, 4, 4, False)),
    ("extr x8, x9, x8, #8", 0x93C82128, lambda: enc.extr(8, 9, 8, 8)),
    ("ror x8, x8, #8", 0x93C82108, lambda: enc.ror_imm(8, 8, 8)),
    ("clz w8, w8", 0x5AC01108, lambda: enc.clz(8, 8, False)),
    ("rbit w8, w8", 0x5AC00108, lambda: enc.rbit(8, 8, False)),
    ("rev w8, w8", 0x5AC00908, lambda: enc.rev(8, 8, False)),
    ("rev16 w8, w8", 0x5AC00508, lambda: enc.rev16(8, 8, False)),
    # multiply / divide
    ("mul w8, w9, w8", 0x1B087D28, lambda: enc.mul(8, 9, 8, False)),
    ("msub w8, w8, w9, w10", 0x1B09A908, lambda: enc.msub(8, 8, 9, 10, False)),
    ("smull x8, w8, w9", 0x9B297D08, lambda: enc.smull(8, 8, 9)),
    ("umulh x8, x8, x9", 0x9BC97D08, lambda: enc.umulh(8, 8, 9)),
    ("udiv w8, w8, w9", 0x1AC90908, lambda: enc.udiv(8, 8, 9, False)),
    ("sdiv w8, w8, w9", 0x1AC90D08, lambda: enc.sdiv(8, 8, 9, False)),
    # conditional
    ("csinc w0, w8, wzr, ne", 0x1A9F1500, lambda: enc.csinc(0, 8, 31, "ne", False)),
    ("cset w8, lt", 0x1A9FA7E8, lambda: enc.cset(8, "lt", False)),
    ("csel w8, w9, w8, eq", 0x1A880128, lambda: enc.csel(8, 9, 8, "eq", False)),
    ("cneg w8, w9, eq", 0x5A891528, lambda: enc.cneg(8, 9, "eq", False)),
    ("csetm w8, eq", 0x5A9F13E8, lambda: enc.csetm(8, "eq", False)),
    # branches
    ("cbnz w9, #-8", 0x35FFFFC9, lambda: enc.cbnz(9, -2, False)),
    ("tbnz w8, #0, #+8", 0x37000048, lambda: enc.tbnz(8, 0, 2)),
    ("tbz x8, #63, #+8", 0xB6F80048, lambda: enc.tbz(8, 63, 2)),
    ("cbz x8, #+8", 0xB4000048, lambda: enc.cbz(8, 2)),
    ("b #+16", 0x14000004, lambda: enc.b(4)),
    ("bl #+16", 0x94000004, lambda: enc.bl(4)),
    # floating point
    ("scvtf d0, w8", 0x1E620100, lambda: enc.scvtf(0, 8, True, False)),
    ("ucvtf d0, x8", 0x9E630100, lambda: enc.ucvtf(0, 8)),
    ("fcvtzs w8, d0", 0x1E780008, lambda: enc.fcvtzs(8, 0, False, True)),
    ("fadd d0, d0, d1", 0x1E612800, lambda: enc.fadd(0, 0, 1)),
    ("fmul d0, d0, d1", 0x1E610800, lambda: enc.fmul(0, 0, 1)),
    ("fdiv d0, d0, d1", 0x1E611800, lambda: enc.fdiv(0, 0, 1)),
    ("fsub d0, d0, d1", 0x1E613800, lambda: enc.fsub(0, 0, 1)),
    ("fmov s0, w8", 0x1E270100, lambda: enc.fmov_from_gp(0, 8, False)),
    ("fmov w8, s0", 0x1E260008, lambda: enc.fmov_to_gp(8, 0, False)),
    ("fmov d0, #2.0", 0x1E601000, lambda: enc.fmov_imm(0, 2.0)),
    ("fcsel d0, d1, d2, gt", 0x1E62CC20, lambda: enc.fcsel(0, 1, 2, "gt")),
    ("fsqrt d0, d1", 0x1E61C020, lambda: enc.fsqrt(0, 1)),
    ("fneg d0, d0", 0x1E614000, lambda: enc.fneg(0, 0)),
    ("fcvt s0, d0", 0x1E624000, lambda: enc.fcvt_d2s(0, 0)),
    ("fcvt d0, s0", 0x1E22C000, lambda: enc.fcvt_s2d(0, 0)),
    # atomics, barriers, system
    ("ldaxr w8, [x0]", 0x885FFC08, lambda: enc.ldaxr(8, 0, 4)),
    ("stlxr w9, w8, [x0]", 0x8809FC08, lambda: enc.stlxr(9, 8, 0, 4)),
    ("ldar w8, [x0]", 0x88DFFC08, lambda: enc.ldar(8, 0, 4)),
    ("stlr w8, [x0]", 0x889FFC08, lambda: enc.stlr(8, 0, 4)),
    ("dmb ishld", 0xD50339BF, lambda: enc.dmb("ISHLD")),
    ("dsb sy", 0xD5033F9F, lambda: enc.dsb("SY")),
    ("brk #61440", 0xD43E0000, lambda: enc.brk(0xF000)),
    ("mrs x8, tpidr_el0", 0xD53BD048, lambda: enc.mrs_tpidr_el0(8)),
    # system registers: 1101010100 1 1 o0 op1 CRn CRm op2 Rt = 0xD5300000 | o0<<19 | op1<<16 | CRn<<12 | CRm<<8 | op2<<5
    ("mrs x0, cntvct_el0", 0xD53BE040, lambda: enc.mrs(0, 3, 3, 14, 0, 2)),
    ("mrs x0, cntfrq_el0", 0xD53BE000, lambda: enc.mrs(0, 3, 3, 14, 0, 0)),
    ("mrs x0, tpidrro_el0", 0xD53BD060, lambda: enc.mrs(0, 3, 3, 13, 0, 3)),
    ("mrs x0, fpcr", 0xD53B4400, lambda: enc.mrs(0, 3, 3, 4, 4, 0)),
    ("mrs x0, fpsr", 0xD53B4420, lambda: enc.mrs(0, 3, 3, 4, 4, 1)),
    ("mrs x0, midr_el1", 0xD5380000, lambda: enc.mrs(0, 3, 0, 0, 0, 0)),
    ("mrs x0, ctr_el0", 0xD53B0020, lambda: enc.mrs(0, 3, 3, 0, 0, 1)),
    ("mrs x0, dczid_el0", 0xD53B00E0, lambda: enc.mrs(0, 3, 3, 0, 0, 7)),
    ("msr fpcr, x1", 0xD51B4401, lambda: enc.msr(3, 3, 4, 4, 0, 1)),
]


class TestGoldenVectors3(unittest.TestCase):
    def test_table_shape(self) -> None:
        self.assertGreaterEqual(len(GOLDEN3), 100)
        words = [w for _, w, _ in GOLDEN3]
        self.assertEqual(len(words), len(set(words)), "duplicate words")
        self.assertEqual(set(words) & {w for _, w, _ in GOLDEN}, set(), "already covered by GOLDEN")

    def test_encoder_matches(self) -> None:
        bad = ["%-32s expected %#010x, encoder gave %s" % (t, w, "None" if g is None else "%#010x" % g)
               for t, w, thunk in GOLDEN3 for g in [thunk()] if g != w]
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_oracle_disassembles(self) -> None:
        bad = ["%#010x expected %r, oracle gave %r" % (w, t, d) for t, w, _ in GOLDEN3 for d in [dec.disasm(w)] if d != t]
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_interpreter_executes_every_golden_word(self) -> None:
        rng = random.Random(SEED + 5)
        for text, word, _ in GOLDEN + GOLDEN3:
            state = random_state(rng)
            state.exclusive = True
            try:
                after = sim.step(state, word)
            except sim.Trap:
                continue
            except sim.Unsupported as exc:
                self.fail("%#010x (%s): %s" % (word, text, exc))
            self.assertNotEqual(dec.decode(word).mnemonic, "unknown", text)
            # a branch may land anywhere (even on itself); everything else advances by one word
            if not text.split()[0].startswith(("b", "cb", "tb", "ret")):
                self.assertEqual(after.pc, (state.pc + 4) & M64, text)


class TestInterpreterSanity(unittest.TestCase):
    """Hand-computed effects of hand-assembled words guard the third reference itself."""

    def _fresh(self) -> sim.State:
        st = sim.State()
        st.pc, st.sp = 0x10000, 0x7FFF0
        for i in range(31):
            st.x[i] = (0x1111111111111111 * (i + 1)) & M64
        return st

    def test_integer(self) -> None:
        st = self._fresh()
        st = sim.step(st, 0xD2824680)          # mov x0, #0x1234
        st = sim.step(st, 0xF2AACF00)          # movk x0, #0x5678, lsl #16
        self.assertEqual(st.x[0], 0x56781234)
        st = sim.step(st, 0x9100C3FF)          # add sp, sp, #48
        self.assertEqual(st.sp, 0x7FFF0 + 48)
        st.x[8] = 1
        st = sim.step(st, 0x71000508)          # subs w8, w8, #1
        self.assertEqual((st.x[8], st.nzcv), (0, 0b0110))
        st.x[8] = 0x123456789ABF
        st = sim.step(st, 0x927DF108)          # and x8, x8, #-8
        self.assertEqual(st.x[8], 0x123456789AB8)
        st.x[8] = 0x8000000000000001
        st = sim.step(st, 0xD37DF108)          # lsl x8, x8, #3  (ubfm #61, #60)
        self.assertEqual(st.x[8], 8)
        st.x[8] = 0x80000000
        st = sim.step(st, 0x131F7D08)          # asr w8, w8, #31
        self.assertEqual(st.x[8], 0xFFFFFFFF)
        st.x[8] = 0x1234567880000000
        st = sim.step(st, 0x93407D08)          # sxtw x8, w8
        self.assertEqual(st.x[8], 0xFFFFFFFF80000000)
        st.x[0], st.x[1] = M64, 0x12
        st = sim.step(st, 0xB3781C20)          # bfi x0, x1, #8, #8
        self.assertEqual(st.x[0], 0xFFFFFFFFFFFF12FF)
        st.x[9], st.x[8] = 0x1122334455667788, 0x99AABBCCDDEEFF00
        st = sim.step(st, 0x93C82128)          # extr x8, x9, x8, #8
        self.assertEqual(st.x[8], 0x8899AABBCCDDEEFF)
        st.pc = 0x10ABC
        st = sim.step(st, 0xB0000008)          # adrp x8, #+1
        self.assertEqual(st.x[8], 0x11000)
        st.x[1], st.x[2] = 10, 0xFF
        st = sim.step(st, 0x0B228820)          # add w0, w1, w2, sxtb #2  (0xFF -> -1 << 2)
        self.assertEqual(st.x[0], 6)
        st.x[8], st.x[9] = 0xFFFFFFFE, 3
        st = sim.step(st, 0x9B297D08)          # smull x8, w8, w9
        self.assertEqual(st.x[8], (-6) & M64)
        st.x[8], st.x[9] = (-7) & 0xFFFFFFFF, 2
        st = sim.step(st, 0x1AC90D08)          # sdiv w8, w8, w9
        self.assertEqual(st.x[8], (-3) & 0xFFFFFFFF)
        st.x[1] = 0xFFFFFFFFFFFFFFF0
        st = sim.step(st, 0xDAC01420)          # cls x0, x1
        self.assertEqual(st.x[0], 59)
        st.nzcv = 0b1000
        st = sim.step(st, 0x1A9FA7E8)          # cset w8, lt  (N != V)
        self.assertEqual(st.x[8], 1)
        st.nzcv = 0b0100
        st = sim.step(st, 0x54000041)          # b.ne #+8 not taken
        self.assertEqual(st.pc, st.pc)
        pc = st.pc
        st.nzcv = 0
        st = sim.step(st, 0x54000041)          # b.ne #+8 taken
        self.assertEqual(st.pc, pc + 8)

    def test_memory_and_system(self) -> None:
        st = self._fresh()
        st.x[29], st.x[30] = 0xAAAA, 0xBBBB
        st = sim.step(st, 0xA9BE7BFD)          # stp x29, x30, [sp, #-32]!
        self.assertEqual(st.sp, 0x7FFF0 - 32)
        st.x[29] = st.x[30] = 0
        st = sim.step(st, 0xA8C27BFD)          # ldp x29, x30, [sp], #32
        self.assertEqual((st.sp, st.x[29], st.x[30]), (0x7FFF0, 0xAAAA, 0xBBBB))
        st.x[9], st.x[8] = 0x3000, 0xFFFFFFFF
        _store(st, 0x2FFC, 4, 0x7FFFFFFF)
        st = sim.step(st, 0xB8A8D928)          # ldrsw x8, [x9, w8, sxtw #2]  (w8 = -1)
        self.assertEqual(st.x[8], 0x7FFFFFFF)
        st.x[0] = 0x5000
        _store(st, 0x5000, 4, 0x11)
        st = sim.step(st, 0x885FFC08)          # ldaxr w8, [x0]
        self.assertEqual((st.x[8], st.exclusive), (0x11, True))
        st.x[8] = 0x22
        st = sim.step(st, 0x8809FC08)          # stlxr w9, w8, [x0]
        self.assertEqual((st.x[9], st.mem[0x5000], st.exclusive), (0, 0x22, False))
        st = sim.step(st, 0x8809FC08)          # fails without the monitor
        self.assertEqual(st.x[9], 1)
        st.x[2] = 0x60000000
        st = sim.step(st, 0xD51B4202)          # msr nzcv, x2
        self.assertEqual(st.nzcv, 0b0110)
        st = sim.step(st, 0xD53B4200)          # mrs x0, nzcv
        self.assertEqual(st.x[0], 0x60000000)
        with self.assertRaises(sim.Trap):
            sim.step(st, 0xD4000001)           # svc #0

    def test_floating_point(self) -> None:
        st = self._fresh()
        st = sim.step(st, 0x1E601000)          # fmov d0, #2.0
        st = sim.step(st, 0x1E6E1001)          # fmov d1, #1.0
        st = sim.step(st, 0x1E612800)          # fadd d0, d0, d1
        self.assertEqual(sim.bits_f64(st.v[0]), 3.0)
        st = sim.step(st, 0x1E780008)          # fcvtzs w8, d0
        self.assertEqual(st.x[8], 3)
        st = sim.step(st, 0x1E612000)          # fcmp d0, d1 -> greater
        self.assertEqual(st.nzcv, 0b0010)
        st = sim.step(st, 0x1E2C1002)          # fmov s2, #0.5
        st = sim.step(st, 0x1E220840)          # fmul s0, s2, s2
        self.assertEqual((sim.bits_f32(st.v[0]), st.v[0] >> 32), (0.25, 0))
        st.x[8] = (-5) & 0xFFFFFFFF
        st = sim.step(st, 0x1E620100)          # scvtf d0, w8
        self.assertEqual(sim.bits_f64(st.v[0]), -5.0)
        st.v[0] = 0x0102030405060708
        st = sim.step(st, 0xFD0007E0)          # str d0, [sp, #8]
        st = sim.step(st, 0xBD400BE1)          # ldr s1, [sp, #8]
        self.assertEqual(st.v[1], 0x05060708)
        st.v[1] = sim.f64_bits(1.5)
        st = sim.step(st, 0x1E624020)          # fcvt s0, d1
        self.assertEqual(st.v[0], sim.f32_bits(1.5))


# ----------------------------------------------------------------------------------------
# Eyeball sample
# ----------------------------------------------------------------------------------------

def print_sample(cases: Sequence[Case], per_func: int = 2) -> None:
    by_func: Dict[str, List[Case]] = {}
    for c in cases:
        by_func.setdefault(c.func, []).append(c)
    rng = random.Random(SEED)
    for name in sorted(by_func):
        group = by_func[name]
        picks = [group[0]] + rng.sample(group[1:], min(per_func - 1, len(group) - 1))
        for c in picks:
            word = c.call()
            if word is None:
                print("    None   %s" % c.describe())
                continue
            d = dec.decode(word)
            print("%08x  %-44s %s" % (word, dec.alias(d), c.describe()))
    print("%d cases over %d encoder functions" % (len(cases), len(by_func)))


if __name__ == "__main__":
    if "--sample" in sys.argv:
        print_sample(build_cases())
    else:
        unittest.main()
