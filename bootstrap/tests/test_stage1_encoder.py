"""Differential test: the stage-1 arm64 encoder (written in عين-٠) against the stage-0 one.

``مترجم/أدوات/اطبع_ترميز.عين`` reads a text file with one instruction
specification per line -- the stage-0 encoder function's name followed by its
arguments, all as decimal integers -- and prints the encoded 32-bit word as
eight lowercase hex digits, one line per input line::

    add_imm 0 1 5 0 1        ->  91001420
    mov_imm 0 262145 0       ->  52800020 72a00080
    encode_logical_imm 255 1 ->  1 0 7
    fmov_imm 0 3 -1 1        ->  1e6f1000

Non-integer arguments of the Python encoder (shift types, extends, addressing
modes, conditions, floats) are given a documented integer spelling; see
``KINDS`` below and the tool's own header, which must agree.

This module generates a large deterministic set of operand combinations for
every instruction the stage-1 encoder implements -- edge registers 0, 1, 15,
29, 30, 31; minimum, maximum and typical immediates; every shift type and
amount; all 16 condition codes; both widths; every access size; every
addressing mode -- asks the stage-0 encoder for the answer, writes the cases
the stage-0 encoder accepts to a text file, runs the عين tool over it and
compares every word.  **Zero mismatches is the acceptance bar**: an encoding is
exact, so there is no room for "close enough".

``arm64_decoder.py`` (written from the Arm ARM without seeing the encoder) is
used as an independent second opinion: every word both sides produce is decoded
and must not come back ``unknown``, and a mismatch report shows what the decoder
makes of each side.

Building the tool needs stage 0; *running* it needs a Windows arm64 host, so
elsewhere the test compiles the tool (which still catches a stage-1 source that
stopped compiling) and skips the comparison.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
# ``unittest discover -s tests`` puts HERE on sys.path, ``python -m unittest
# tests.test_stage1_encoder`` does not; insert it either way so the sibling
# helpers below import identically under both.
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402
from ain.backend.arm64 import encoder as enc  # noqa: E402

import arm64_decoder  # noqa: E402
import arm64_sim  # noqa: E402
from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطبع_ترميز.عين")
TIMEOUT = 600.0

# ---------------------------------------------------------------------------
# The integer spelling of the encoder's non-integer arguments
# ---------------------------------------------------------------------------

SHIFT_NAMES = ("LSL", "LSR", "ASR", "ROR")
#: load/store register-offset ``option`` field codes
LDST_EXTENDS = {0b010: "UXTW", 0b011: "LSL", 0b110: "SXTW", 0b111: "SXTX"}
#: add/sub extended-register ``option`` codes, plus 8 for the ``LSL`` spelling
ADDSUB_EXTENDS = {
    0: "UXTB", 1: "UXTH", 2: "UXTW", 3: "UXTX",
    4: "SXTB", 5: "SXTH", 6: "SXTW", 7: "SXTX", 8: "LSL",
}
PAIR_MODES = ("offset", "pre", "post")

#: ``name -> argument kinds``.  One letter per *file* field:
#: ``r`` register, ``i`` plain int, ``z`` access size, ``b`` bool (0/1),
#: ``s`` shift type, ``e`` load/store extend, ``x`` add/sub extend,
#: ``m`` pair mode, ``c`` condition, ``F`` float as two ints (num, exp)
#: meaning ``num * 2**exp``.
KINDS: dict[str, str] = {
    "invert_cond": "c",
    "encode_logical_imm": "ib",
    "encode_fp_imm8": "F",
    # move wide
    "movz": "riib", "movn": "riib", "movk": "riib",
    "mov_imm": "rib",
    # add/sub immediate
    "add_imm": "rribb", "adds_imm": "rribb", "sub_imm": "rribb", "subs_imm": "rribb",
    "cmp_imm": "ribb", "cmn_imm": "ribb", "mov_sp": "rrb",
    # logical immediate
    "and_imm": "rrib", "orr_imm": "rrib", "eor_imm": "rrib", "ands_imm": "rrib",
    "tst_imm": "rib",
    # bitfield
    "sbfm": "rriib", "bfm": "rriib", "ubfm": "rriib",
    "lsl_imm": "rrib", "lsr_imm": "rrib", "asr_imm": "rrib",
    "ubfx": "rriib", "sbfx": "rriib",
    "sxtb": "rrb", "sxth": "rrb", "sxtw": "rrb", "uxtb": "rr", "uxth": "rr",
    "extr": "rrrib", "ror_imm": "rrib",
    # pc-relative
    "adr": "ri", "adrp": "ri",
    # logical register
    "and_reg": "rrrsib", "bic_reg": "rrrsib", "orr_reg": "rrrsib",
    "eor_reg": "rrrsib", "ands_reg": "rrrsib", "tst_reg": "rrsib",
    "mov_reg": "rrb", "mvn": "rrb",
    # add/sub register
    "add_reg": "rrrsib", "adds_reg": "rrrsib", "sub_reg": "rrrsib", "subs_reg": "rrrsib",
    "cmp_reg": "rrsib", "cmn_reg": "rrsib", "neg": "rrb", "negs": "rrb",
    # add/sub extended
    "add_ext": "rrrxib", "adds_ext": "rrrxib", "sub_ext": "rrrxib", "subs_ext": "rrrxib",
    # 3-source / 2-source / 1-source
    "madd": "rrrrb", "msub": "rrrrb", "mul": "rrrb", "smulh": "rrrb", "umulh": "rrrb",
    "udiv": "rrrb", "sdiv": "rrrb", "lslv": "rrrb", "lsrv": "rrrb",
    "asrv": "rrrb", "rorv": "rrrb",
    "rbit": "rrb", "rev": "rrb", "clz": "rrb",
    # conditional select
    "csel": "rrrcb", "csinc": "rrrcb", "csinv": "rrrcb", "cset": "rcb",
    # branches and exceptions
    "b": "i", "bl": "i", "b_cond": "ci", "cbz": "rib", "cbnz": "rib",
    "tbz": "rii", "tbnz": "rii",
    "br": "r", "blr": "r", "ret": "r", "brk": "i", "nop": "",
    # loads and stores
    "ldr_imm": "rriz", "str_imm": "rriz",
    "ldr_pre": "rriz", "ldr_post": "rriz", "str_pre": "rriz", "str_post": "rriz",
    "ldur": "rriz", "stur": "rriz",
    "ldr_reg": "rrrzbe", "str_reg": "rrrzbe",
    "ldrsb": "rrib", "ldrsh": "rrib", "ldrsw": "rri",
    "stp": "rrrimb", "ldp": "rrrimb", "stp_fp": "rrrimb", "ldp_fp": "rrrimb",
    "ldr_literal": "rib", "ldrsw_literal": "ri", "ldr_literal_fp": "rib",
    # floating point
    "fmul": "rrrb", "fdiv": "rrrb", "fadd": "rrrb", "fsub": "rrrb",
    "fneg": "rrb", "fsqrt": "rrb", "fcvt_d2s": "rr", "fcvt_s2d": "rr",
    "fcmp": "rrb",
    "scvtf": "rrbb", "ucvtf": "rrbb", "fcvtzs": "rrbb", "fcvtzu": "rrbb",
    "fmov_to_gp": "rrb", "fmov_from_gp": "rrb", "fmov_imm": "rFb",
    "ldr_fp": "rrib", "str_fp": "rrib", "ldur_fp": "rrib", "stur_fp": "rrib",
}

#: Names whose result is not one instruction word.
DECIMAL = {"invert_cond", "encode_logical_imm", "encode_fp_imm8"}
OPTIONAL = {"encode_logical_imm", "encode_fp_imm8", "fmov_imm"}
MULTIWORD = {"mov_imm"}


def to_python_args(name: str, fields: list[int]) -> list:
    """Turn the file's integer fields into the stage-0 encoder's arguments."""
    out: list = []
    i = 0
    for kind in KINDS[name]:
        value = fields[i]
        if kind == "b":
            out.append(bool(value))
        elif kind == "s":
            out.append(SHIFT_NAMES[value])
        elif kind == "e":
            out.append(LDST_EXTENDS[value])
        elif kind == "x":
            out.append(ADDSUB_EXTENDS[value])
        elif kind == "m":
            out.append(PAIR_MODES[value])
        elif kind == "F":
            out.append(fields[i] * 2.0 ** fields[i + 1])
            i += 1
        else:
            out.append(value)
        i += 1
    assert i == len(fields), f"{name}: {len(fields)} fields for kinds {KINDS[name]!r}"
    return out


def render(name: str, result) -> str:
    """The tool's rendering of one encoder result."""
    if result is None:
        return "-"
    if name in DECIMAL:
        if isinstance(result, tuple):
            return " ".join(str(x) for x in result)
        return str(result)
    if name in MULTIWORD:
        return " ".join(f"{w:08x}" for w in result)
    return f"{result:08x}"


# ---------------------------------------------------------------------------
# Case generation
# ---------------------------------------------------------------------------

REGS = (0, 1, 15, 29, 30, 31)
SMALL = (0, 1, 31)
CONDS = tuple(range(16))
SHIFTS = (0, 1, 2, 3)
SIZES = (1, 2, 4, 8)
BOOLS = (0, 1)

def s64(value: int) -> int:
    """``value`` as a signed 64-bit integer -- the spelling the tool reads back.

    The two spellings of the same 64 bits are NOT interchangeable at the
    encoder's range check (``0xFFFFFFFFFFFFFFFF`` is in range for a 64-bit
    logical immediate but out of range for a 32-bit one, while ``-1`` is in
    range for both), so both sides must use exactly one of them.  The عين tool
    accumulates in ``ط٦٤`` and reinterprets, i.e. it always sees the signed
    spelling; the corpus therefore stores that.
    """
    return ((value + (1 << 63)) % (1 << 64)) - (1 << 63)


#: bitmask immediates that ARE encodable, plus ones that are not
LOGICAL_VALUES = tuple(s64(v) for v in (
    0, 1, 2, 3, 7, 8, 0xFF, 0x100, 0xFFF, 0xFFFF, 0x10000,
    0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0x3333333333333333,
    0xF0F0F0F0F0F0F0F0, 0xFF00FF00FF00FF00, 0xFFFFFFFF, 0xFFFFFFFF00000000,
    0x8000000000000000, 0x7FFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF,
    0x1234, 0x123456789ABCDEF, 6, 0xC0000000, 0x0000FFFF0000FFFF,
    -1, -2, -256, 0x40, 0x8000, 0x80000000, 0xE, 0x1F, 0xFE, 0x7FF,
))
#: values that ARE encodable as a 64-bit bitmask immediate (for and/orr/eor/ands)
LOGICAL_OK64 = tuple(v for v in LOGICAL_VALUES if enc.encode_logical_imm(v, True))
LOGICAL_OK32 = tuple(v for v in LOGICAL_VALUES if enc.encode_logical_imm(v, False))

MOV_VALUES = tuple(s64(v) for v in (
    0, 1, -1, 2, 42, 255, 256, 0xFFFF, 0x10000, 0x1234, 0xFFFFFFFF,
    0x100000000, 0x123456789ABCDEF0, -2, -65536, 0x5555555555555555,
    0xFFFF0000FFFF0000, 0xFFFFFFFFFFFF0000, 0x7FFFFFFFFFFFFFFF,
    -2147483648, 2147483647, 4294967295, 0xABCD0000, 65535, 65536,
    0x0001000200030004, 0xFFFFFFFF00000000, 3, 0x8000000000000000,
))


def _cases():
    """Yield ``(name, [int fields])`` -- every combination worth trying."""

    # ---- move wide -------------------------------------------------------
    for name in ("movz", "movn", "movk"):
        for rd in REGS:
            for imm in (0, 1, 0x7FFF, 0x8000, 0xFFFF):
                for is64, shifts in ((1, (0, 16, 32, 48)), (0, (0, 16))):
                    for sh in shifts:
                        yield name, [rd, imm, sh, is64]
    for rd in REGS:
        for value in MOV_VALUES:
            for is64 in BOOLS:
                yield "mov_imm", [rd, value, is64]

    # ---- add/sub immediate ----------------------------------------------
    for name in ("add_imm", "adds_imm", "sub_imm", "subs_imm"):
        for rd in SMALL:
            for rn in SMALL:
                for imm in (0, 1, 2048, 4094, 4095):
                    for sh12 in BOOLS:
                        for is64 in BOOLS:
                            yield name, [rd, rn, imm, sh12, is64]
    for name in ("cmp_imm", "cmn_imm"):
        for rn in REGS:
            for imm in (0, 1, 4095):
                for sh12 in BOOLS:
                    for is64 in BOOLS:
                        yield name, [rn, imm, sh12, is64]
    for rd in REGS:
        for rn in REGS:
            for is64 in BOOLS:
                yield "mov_sp", [rd, rn, is64]

    # ---- logical immediate ----------------------------------------------
    for value in LOGICAL_VALUES:
        for is64 in BOOLS:
            yield "encode_logical_imm", [value, is64]
    for name in ("and_imm", "orr_imm", "eor_imm", "ands_imm"):
        for rd in SMALL:
            for rn in SMALL:
                for value in LOGICAL_OK64:
                    yield name, [rd, rn, value, 1]
                for value in LOGICAL_OK32:
                    yield name, [rd, rn, value, 0]
    for rn in REGS:
        for value in LOGICAL_OK64:
            yield "tst_imm", [rn, value, 1]
        for value in LOGICAL_OK32:
            yield "tst_imm", [rn, value, 0]

    # ---- bitfield --------------------------------------------------------
    for name in ("sbfm", "bfm", "ubfm"):
        for rd in SMALL:
            for rn in SMALL:
                for immr in (0, 1, 15, 31, 63):
                    for imms in (0, 1, 15, 31, 63):
                        for is64 in BOOLS:
                            yield name, [rd, rn, immr, imms, is64]
    for name in ("lsl_imm", "lsr_imm", "asr_imm", "ror_imm"):
        for rd in SMALL:
            for rn in SMALL:
                for sh in (0, 1, 7, 31, 32, 63):
                    for is64 in BOOLS:
                        yield name, [rd, rn, sh, is64]
    for name in ("ubfx", "sbfx"):
        for rd in SMALL:
            for rn in SMALL:
                for lsb in (0, 1, 31, 63):
                    for width in (1, 8, 32, 33):
                        for is64 in BOOLS:
                            yield name, [rd, rn, lsb, width, is64]
    for name in ("sxtb", "sxth", "sxtw"):
        for rd in REGS:
            for rn in REGS:
                for is64 in BOOLS:
                    yield name, [rd, rn, is64]
    for name in ("uxtb", "uxth"):
        for rd in REGS:
            for rn in REGS:
                yield name, [rd, rn]
    for rd in SMALL:
        for rn in SMALL:
            for rm in SMALL:
                for lsb in (0, 1, 31, 63):
                    for is64 in BOOLS:
                        yield "extr", [rd, rn, rm, lsb, is64]

    # ---- pc-relative -----------------------------------------------------
    for name in ("adr", "adrp"):
        for rd in REGS:
            for imm in (-(1 << 20), -1048577, -4096, -1, 0, 1, 4095, (1 << 20) - 1):
                yield name, [rd, imm]

    # ---- logical / add-sub shifted register ------------------------------
    triples = ((0, 0, 0), (0, 1, 31), (1, 15, 29), (30, 31, 0), (31, 31, 31), (29, 30, 1))
    for name in ("and_reg", "bic_reg", "orr_reg", "eor_reg", "ands_reg",
                 "add_reg", "adds_reg", "sub_reg", "subs_reg"):
        for rd, rn, rm in triples:
            for st in SHIFTS:
                for amount in (0, 1, 7, 31, 32, 63):
                    for is64 in BOOLS:
                        yield name, [rd, rn, rm, st, amount, is64]
    for name in ("tst_reg", "cmp_reg", "cmn_reg"):
        for rn in REGS:
            for rm in SMALL:
                for st in SHIFTS:
                    for amount in (0, 1, 31, 63):
                        for is64 in BOOLS:
                            yield name, [rn, rm, st, amount, is64]
    for name in ("mov_reg", "mvn", "neg", "negs"):
        for rd in REGS:
            for rm in REGS:
                for is64 in BOOLS:
                    yield name, [rd, rm, is64]

    # ---- add/sub extended register ---------------------------------------
    for name in ("add_ext", "adds_ext", "sub_ext", "subs_ext"):
        for rd, rn, rm in triples:
            for ext in range(9):
                for amount in range(5):
                    for is64 in BOOLS:
                        yield name, [rd, rn, rm, ext, amount, is64]

    # ---- 3-source, 2-source, 1-source -------------------------------------
    for name in ("madd", "msub"):
        for rd in SMALL:
            for rn in SMALL:
                for rm in SMALL:
                    for ra in REGS:
                        for is64 in BOOLS:
                            yield name, [rd, rn, rm, ra, is64]
    for name in ("mul", "smulh", "umulh", "udiv", "sdiv",
                 "lslv", "lsrv", "asrv", "rorv"):
        for rd in REGS:
            for rn in SMALL:
                for rm in SMALL:
                    for is64 in BOOLS:
                        yield name, [rd, rn, rm, is64]
    for name in ("rbit", "rev", "clz"):
        for rd in REGS:
            for rn in REGS:
                for is64 in BOOLS:
                    yield name, [rd, rn, is64]

    # ---- conditional select ----------------------------------------------
    for name in ("csel", "csinc", "csinv"):
        for rd, rn, rm in triples:
            for cond in CONDS:
                for is64 in BOOLS:
                    yield name, [rd, rn, rm, cond, is64]
    for rd in REGS:
        for cond in CONDS:
            for is64 in BOOLS:
                yield "cset", [rd, cond, is64]
    for cond in CONDS:
        yield "invert_cond", [cond]

    # ---- branches ---------------------------------------------------------
    for name in ("b", "bl"):
        for imm in (-(1 << 25), -(1 << 25) - 1, -1024, -1, 0, 1, 1024, (1 << 25) - 1, 1 << 25):
            yield name, [imm]
    for cond in CONDS:
        for imm in (-(1 << 18), -1, 0, 1, (1 << 18) - 1):
            yield "b_cond", [cond, imm]
    for name in ("cbz", "cbnz"):
        for rt in REGS:
            for imm in (-(1 << 18), -1, 0, 1, (1 << 18) - 1):
                for is64 in BOOLS:
                    yield name, [rt, imm, is64]
    for name in ("tbz", "tbnz"):
        for rt in REGS:
            for bit in (0, 1, 31, 32, 63, 64):
                for imm in (-(1 << 13), -1, 0, 1, (1 << 13) - 1):
                    yield name, [rt, bit, imm]
    for name in ("br", "blr", "ret"):
        for rn in REGS:
            yield name, [rn]
    for imm in (0, 1, 0xA1A, 0xFFFF):
        yield "brk", [imm]
    yield "nop", []

    # ---- loads and stores --------------------------------------------------
    for name in ("ldr_imm", "str_imm"):
        for rt in REGS:
            for rn in SMALL:
                for size in SIZES:
                    for imm in (0, size, 2 * size, 4095 * size, 4096 * size, 1):
                        yield name, [rt, rn, imm, size]
    for name in ("ldr_pre", "ldr_post", "str_pre", "str_post", "ldur", "stur"):
        for rt in REGS:
            for rn in SMALL:
                for size in SIZES:
                    for imm in (-256, -257, -1, 0, 1, 255, 256):
                        yield name, [rt, rn, imm, size]
    for name in ("ldr_reg", "str_reg"):
        for rt in SMALL:
            for rn in SMALL:
                for rm in SMALL:
                    for size in SIZES:
                        for scaled in BOOLS:
                            for ext in LDST_EXTENDS:
                                yield name, [rt, rn, rm, size, scaled, ext]
    for name in ("ldrsb", "ldrsh"):
        for rt in REGS:
            for rn in SMALL:
                step = 1 if name == "ldrsb" else 2
                for imm in (0, step, 4095 * step, 4096 * step, 1):
                    for is64 in BOOLS:
                        yield name, [rt, rn, imm, is64]
    for rt in REGS:
        for rn in SMALL:
            for imm in (0, 4, 8, 4095 * 4, 4096 * 4, 2):
                yield "ldrsw", [rt, rn, imm]

    # ---- pairs -------------------------------------------------------------
    quads = ((0, 1, 31), (1, 2, 0), (29, 30, 31), (0, 0, 1), (30, 31, 29), (15, 15, 15))
    for name in ("stp", "ldp", "stp_fp", "ldp_fp"):
        for rt, rt2, rn in quads:
            for wide in BOOLS:
                scale = 8 if wide else 4
                for imm in (-64 * scale, -65 * scale, -scale, 0, scale, 63 * scale,
                            64 * scale, 1):
                    for mode in (0, 1, 2):
                        yield name, [rt, rt2, rn, imm, mode, wide]

    # ---- literal loads -----------------------------------------------------
    for name in ("ldr_literal", "ldr_literal_fp"):
        for rt in REGS:
            for imm in (-(1 << 18), -1, 0, 1, (1 << 18) - 1):
                for wide in BOOLS:
                    yield name, [rt, imm, wide]
    for rt in REGS:
        for imm in (-(1 << 18), -1, 0, 1, (1 << 18) - 1):
            yield "ldrsw_literal", [rt, imm]

    # ---- floating point ----------------------------------------------------
    fp_triples = ((0, 0, 0), (0, 1, 31), (1, 15, 30), (31, 31, 31), (30, 29, 1))
    for name in ("fmul", "fdiv", "fadd", "fsub"):
        for rd, rn, rm in fp_triples:
            for dbl in BOOLS:
                yield name, [rd, rn, rm, dbl]
    for name in ("fneg", "fsqrt", "fcmp"):
        for rd in REGS:
            for rn in REGS:
                for dbl in BOOLS:
                    yield name, [rd, rn, dbl]
    for name in ("fcvt_d2s", "fcvt_s2d"):
        for rd in REGS:
            for rn in REGS:
                yield name, [rd, rn]
    for name in ("scvtf", "ucvtf", "fcvtzs", "fcvtzu"):
        for rd in REGS:
            for rn in SMALL:
                for a in BOOLS:
                    for b in BOOLS:
                        yield name, [rd, rn, a, b]
    for name in ("fmov_to_gp", "fmov_from_gp"):
        for rd in REGS:
            for rn in REGS:
                for dbl in BOOLS:
                    yield name, [rd, rn, dbl]
    # every encodable 8-bit FP immediate, plus values that are not encodable
    fp_values = [(0, 0), (1, 0), (33, -4), (17, -5), (1, 5), (1, -6), (7, 0), (5, -2)]
    for sign in (1, -1):
        for k in range(16, 32):
            for e in range(-3, 5):
                fp_values.append((sign * k, e - 4))
    for num, e in fp_values:
        yield "encode_fp_imm8", [num, e]
        for rd in (0, 1, 31):
            for dbl in BOOLS:
                yield "fmov_imm", [rd, num, e, dbl]
    for name in ("ldr_fp", "str_fp"):
        for rt in REGS:
            for rn in SMALL:
                for dbl in BOOLS:
                    scale = 8 if dbl else 4
                    for imm in (0, scale, 4095 * scale, 4096 * scale, 1):
                        yield name, [rt, rn, imm, dbl]
    for name in ("ldur_fp", "stur_fp"):
        for rt in REGS:
            for rn in SMALL:
                for dbl in BOOLS:
                    for imm in (-256, -257, -1, 0, 1, 255, 256):
                        yield name, [rt, rn, imm, dbl]


# ---------------------------------------------------------------------------
# Semantic cases: what the word must DO (third opinion, arm64_sim)
# ---------------------------------------------------------------------------


class Semantic:
    """One instruction, an initial machine state, and the state it must produce.

    ``regs``/``sp``/``mem``/``vecs``/``nzcv`` are the state *before*; ``expect``
    names only what is checked afterwards: ``x`` (register -> value), ``v``
    (128-bit vector register), ``mem`` (byte address -> byte), ``sp``, ``nzcv``
    and ``pc``.  ``pc`` defaults to ``4 * words`` (fall through), ``sp`` and
    ``nzcv`` to the values they started with, so a flag-setting instruction has
    to say what it sets and a conditional one has to set its flags up first.
    """

    __slots__ = ("name", "fields", "regs", "sp", "mem", "vecs", "nzcv", "expect")

    def __init__(self, name, fields, expect, regs=None, sp=0, mem=None, vecs=None,
                 nzcv=0):
        self.name = name
        self.fields = fields
        self.expect = expect
        self.regs = regs or {}
        self.sp = sp
        self.mem = mem or {}
        self.vecs = vecs or {}
        self.nzcv = nzcv


M64 = (1 << 64) - 1
_F64 = __import__("struct").Struct("<d")


def _d(value: float) -> int:
    """The 64 bits of a double, as ``arm64_sim`` keeps a V register's low half."""
    return int.from_bytes(_F64.pack(value), "little")


#: N:Z:C:V packed the way ``arm64_sim.State.nzcv`` keeps them (bits 3..0).
def _flags(n: int, z: int, c: int, v: int) -> int:
    return (n << 3) | (z << 2) | (c << 1) | v


SEMANTICS: list[Semantic] = [
    # add x3, x1, x2                       7 + 5 = 12
    Semantic("add_reg", [3, 1, 2, 0, 0, 1], {"x": {3: 12}}, regs={1: 7, 2: 5}),
    # add x3, x1, x2, lsl #4               7 + (5 << 4) = 87
    Semantic("add_reg", [3, 1, 2, 0, 4, 1], {"x": {3: 87}}, regs={1: 7, 2: 5}),
    # add w3, w1, w2                       32-bit wrap, and the top half is zeroed
    Semantic("add_reg", [3, 1, 2, 0, 0, 0], {"x": {3: 0}},
             regs={1: 0xFFFF_FFFF, 2: 1}),
    # sub x3, x1, x2, asr #1               7 - (-4 >> 1) = 9
    Semantic("sub_reg", [3, 1, 2, 2, 1, 1], {"x": {3: 9}},
             regs={1: 7, 2: (-4) & M64}),
    # subs xzr, x1, x2 (cmp) with equal operands -> Z and C set
    Semantic("cmp_reg", [1, 2, 0, 0, 1], {"x": {}, "nzcv": _flags(0, 1, 1, 0)},
             regs={1: 5, 2: 5}),
    # adds x3, x1, x2 overflowing the signed range -> N and V
    Semantic("adds_reg", [3, 1, 2, 0, 0, 1],
             {"x": {3: 1 << 63}, "nzcv": _flags(1, 0, 0, 1)},
             regs={1: (1 << 63) - 1, 2: 1}),
    # add x0, x1, #4095, lsl #12
    Semantic("add_imm", [0, 1, 4095, 1, 1], {"x": {0: 4095 << 12}}, regs={1: 0}),
    # add sp, sp, #16  (register 31 is SP in this class)
    Semantic("add_imm", [31, 31, 16, 0, 1], {"sp": 0x1010}, sp=0x1000),
    # add x0, sp, x1, uxtx  (register 31 is SP in the extended class too)
    Semantic("add_ext", [0, 31, 1, 3, 0, 1], {"x": {0: 0x1008}}, regs={1: 8}, sp=0x1000),
    # add x0, x1, w2, sxtb #2   sign-extend a byte, then shift left by 2
    Semantic("add_ext", [0, 1, 2, 4, 2, 1], {"x": {0: (100 - 4) & M64}},
             regs={1: 100, 2: 0xFF}),
    # and x0, x1, #0xFF   (bitmask immediate)
    Semantic("and_imm", [0, 1, 0xFF, 1], {"x": {0: 0x34}}, regs={1: 0x1234}),
    # orr x0, xzr, #0x5555555555555555
    Semantic("orr_imm", [0, 31, s64(0x5555555555555555), 1],
             {"x": {0: 0x5555555555555555}}),
    # eor x0, x1, x2, ror #4
    Semantic("eor_reg", [0, 1, 2, 3, 4, 1],
             {"x": {0: 0x0F0F0F0F0F0F0F0F ^ ((0xF << 60) | 0)}},
             regs={1: 0x0F0F0F0F0F0F0F0F, 2: 0xF}),
    # bic x0, x1, x2      1234 & ~0xFF
    Semantic("bic_reg", [0, 1, 2, 0, 0, 1], {"x": {0: 0x1200}},
             regs={1: 0x1234, 2: 0xFF}),
    # mvn x0, x1
    Semantic("mvn", [0, 1, 1], {"x": {0: M64 ^ 0xFF}}, regs={1: 0xFF}),
    # mov x0, x1  /  neg x0, x1
    Semantic("mov_reg", [0, 1, 1], {"x": {0: 99}}, regs={1: 99}),
    Semantic("neg", [0, 1, 1], {"x": {0: (-99) & M64}}, regs={1: 99}),
    # movz / movk build 0x1234_0000_0000_ABCD in two words each
    Semantic("movz", [0, 0x1234, 48, 1], {"x": {0: 0x1234 << 48}}),
    Semantic("movn", [0, 0, 0, 1], {"x": {0: M64}}),
    Semantic("movk", [0, 0xABCD, 0, 1], {"x": {0: 0xFFFF_FFFF_FFFF_ABCD}},
             regs={0: M64}),
    # mov_imm materialises the whole constant
    Semantic("mov_imm", [0, s64(0x1234_0000_0000_ABCD), 1],
             {"x": {0: 0x1234_0000_0000_ABCD}}),
    Semantic("mov_imm", [5, -2, 1], {"x": {5: M64 - 1}}),
    # mul / madd / msub
    Semantic("mul", [0, 1, 2, 1], {"x": {0: 42}}, regs={1: 6, 2: 7}),
    Semantic("madd", [0, 1, 2, 3, 1], {"x": {0: 45}}, regs={1: 6, 2: 7, 3: 3}),
    Semantic("msub", [0, 1, 2, 3, 1], {"x": {0: (3 - 42) & M64}},
             regs={1: 6, 2: 7, 3: 3}),
    # smulh / umulh of 2**63 * 2
    Semantic("umulh", [0, 1, 2, 1], {"x": {0: 1}}, regs={1: 1 << 63, 2: 2}),
    Semantic("smulh", [0, 1, 2, 1], {"x": {0: M64}}, regs={1: 1 << 63, 2: 2}),
    # udiv / sdiv on -7 / 2
    Semantic("udiv", [0, 1, 2, 1], {"x": {0: (M64 - 6) // 2}},
             regs={1: (-7) & M64, 2: 2}),
    Semantic("sdiv", [0, 1, 2, 1], {"x": {0: (-3) & M64}}, regs={1: (-7) & M64, 2: 2}),
    # shifts by register and by immediate
    Semantic("lslv", [0, 1, 2, 1], {"x": {0: 1 << 40}}, regs={1: 1, 2: 40}),
    Semantic("lsrv", [0, 1, 2, 1], {"x": {0: 1}}, regs={1: 1 << 40, 2: 40}),
    Semantic("asrv", [0, 1, 2, 1], {"x": {0: M64}}, regs={1: M64, 2: 40}),
    Semantic("rorv", [0, 1, 2, 1], {"x": {0: 1 << 63}}, regs={1: 1, 2: 1}),
    Semantic("lsl_imm", [0, 1, 63, 1], {"x": {0: 1 << 63}}, regs={1: 1}),
    Semantic("lsr_imm", [0, 1, 63, 1], {"x": {0: 1}}, regs={1: 1 << 63}),
    Semantic("asr_imm", [0, 1, 63, 1], {"x": {0: M64}}, regs={1: 1 << 63}),
    Semantic("ror_imm", [0, 1, 4, 1], {"x": {0: 0x1000_0000_0000_0000}}, regs={1: 1}),
    # extr x0, x1, x2, #32 -- the top 32 bits of x2 in the low half
    Semantic("extr", [0, 1, 2, 32, 1],
             {"x": {0: (0xAAAA_AAAA << 32) | 0xBBBB_BBBB}},
             regs={1: 0xAAAA_AAAA, 2: 0xBBBB_BBBB_0000_0000}),
    # sign / zero extension
    Semantic("sxtb", [0, 1, 1], {"x": {0: M64}}, regs={1: 0xFF}),
    Semantic("sxth", [0, 1, 1], {"x": {0: M64}}, regs={1: 0xFFFF}),
    Semantic("sxtw", [0, 1, 1], {"x": {0: M64}}, regs={1: 0xFFFF_FFFF}),
    Semantic("uxtb", [0, 1], {"x": {0: 0x34}}, regs={1: 0x1234}),
    Semantic("uxth", [0, 1], {"x": {0: 0x1234}}, regs={1: 0xABCD1234}),
    Semantic("ubfx", [0, 1, 8, 8, 1], {"x": {0: 0x12}}, regs={1: 0x1234}),
    Semantic("sbfx", [0, 1, 8, 8, 1], {"x": {0: M64}}, regs={1: 0xFF00}),
    # bit counting and byte reversal
    Semantic("clz", [0, 1, 1], {"x": {0: 63}}, regs={1: 1}),
    Semantic("rbit", [0, 1, 1], {"x": {0: 1 << 63}}, regs={1: 1}),
    Semantic("rev", [0, 1, 1], {"x": {0: 0x0807060504030201}},
             regs={1: 0x0102030405060708}),
    # conditional select and cset, with the flags set up by hand
    Semantic("csel", [0, 1, 2, 0, 1], {"x": {0: 7}},
             regs={1: 7, 2: 9}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("csel", [0, 1, 2, 1, 1], {"x": {0: 9}},
             regs={1: 7, 2: 9}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("csinc", [0, 1, 2, 1, 1], {"x": {0: 10}},
             regs={1: 7, 2: 9}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("csinv", [0, 1, 2, 1, 1], {"x": {0: M64 ^ 9}},
             regs={1: 7, 2: 9}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("cset", [0, 0, 1], {"x": {0: 1}}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("cset", [0, 1, 1], {"x": {0: 0}}, nzcv=_flags(0, 1, 0, 0)),
    # branches move the PC by the right number of words
    Semantic("b", [4], {"pc": 16}),
    Semantic("b", [-4], {"pc": (-16) & M64}),
    Semantic("bl", [2], {"x": {30: 4}, "pc": 8}),
    Semantic("b_cond", [0, 3], {"pc": 12}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("b_cond", [1, 3], {"pc": 4}, nzcv=_flags(0, 1, 0, 0)),
    Semantic("cbz", [1, 5, 1], {"pc": 20}, regs={1: 0}),
    Semantic("cbnz", [1, 5, 1], {"pc": 4}, regs={1: 0}),
    Semantic("tbz", [1, 3, 6], {"pc": 24}, regs={1: 0}),
    Semantic("tbnz", [1, 3, 6], {"pc": 24}, regs={1: 8}),
    Semantic("br", [1], {"pc": 0x40}, regs={1: 0x40}),
    Semantic("blr", [1], {"x": {30: 4}, "pc": 0x40}, regs={1: 0x40}),
    Semantic("ret", [30], {"pc": 0x40}, regs={30: 0x40}),
    Semantic("nop", [], {"pc": 4}),
    Semantic("adr", [0, 8], {"x": {0: 8}}),
    Semantic("adrp", [0, 1], {"x": {0: 4096}}),
    # loads and stores, scaled and unscaled, and the register-offset form
    Semantic("str_imm", [1, 2, 16, 8], {"mem": {0x1010 + i: (0xEF if i == 0 else 0)
                                                for i in range(8)}},
             regs={1: 0xEF, 2: 0x1000}),
    Semantic("ldr_imm", [0, 2, 8, 8], {"x": {0: 0x0102030405060708}},
             regs={2: 0x1000},
             mem={0x1008 + i: b for i, b in enumerate((8, 7, 6, 5, 4, 3, 2, 1))}),
    Semantic("ldr_imm", [0, 2, 1, 1], {"x": {0: 0x7F}}, regs={2: 0x1000},
             mem={0x1001: 0x7F}),
    Semantic("ldrsb", [0, 2, 1, 1], {"x": {0: M64}}, regs={2: 0x1000},
             mem={0x1001: 0xFF}),
    Semantic("ldrsh", [0, 2, 2, 1], {"x": {0: M64}}, regs={2: 0x1000},
             mem={0x1002: 0xFF, 0x1003: 0xFF}),
    Semantic("ldrsw", [0, 2, 4], {"x": {0: M64}}, regs={2: 0x1000},
             mem={0x1004 + i: 0xFF for i in range(4)}),
    Semantic("ldur", [0, 2, -8, 8], {"x": {0: 0xFF}}, regs={2: 0x1008},
             mem={0x1000: 0xFF}),
    Semantic("ldr_reg", [0, 2, 3, 8, 1, 3], {"x": {0: 0xAB}},
             regs={2: 0x1000, 3: 2}, mem={0x1010: 0xAB}),
    Semantic("ldr_post", [0, 2, 8, 8], {"x": {0: 0xAB, 2: 0x1008}},
             regs={2: 0x1000}, mem={0x1000: 0xAB}),
    Semantic("str_pre", [1, 2, -16, 8],
             {"x": {2: 0x0FF0}, "mem": {0x0FF0: 0x5A}},
             regs={1: 0x5A, 2: 0x1000}),
    # stp/ldp round-trip through memory, pre-indexed like a prologue
    Semantic("stp", [29, 30, 31, -16, 1, 1],
             {"sp": 0x0FF0, "mem": {0x0FF0: 0x11, 0x0FF8: 0x22}},
             regs={29: 0x11, 30: 0x22}, sp=0x1000),
    Semantic("ldp", [0, 1, 31, 16, 0, 1], {"x": {0: 0x33, 1: 0x44}},
             sp=0x1000, mem={0x1010: 0x33, 0x1018: 0x44}),
    # literal load: the offset counts words from the instruction itself
    Semantic("ldr_literal", [0, 2, 1], {"x": {0: 0x99}}, mem={8: 0x99}),
    # floating point: bits in, arithmetic, bits out
    Semantic("fmov_from_gp", [0, 1, 1], {"v": {0: _d(2.5)}}, regs={1: _d(2.5)}),
    Semantic("fmov_to_gp", [0, 1, 1], {"x": {0: _d(2.5)}}, vecs={1: _d(2.5)}),
    Semantic("fadd", [0, 1, 2, 1], {"v": {0: _d(3.5)}},
             vecs={1: _d(1.5), 2: _d(2.0)}),
    Semantic("fsub", [0, 1, 2, 1], {"v": {0: _d(-0.5)}},
             vecs={1: _d(1.5), 2: _d(2.0)}),
    Semantic("fmul", [0, 1, 2, 1], {"v": {0: _d(3.0)}},
             vecs={1: _d(1.5), 2: _d(2.0)}),
    Semantic("fdiv", [0, 1, 2, 1], {"v": {0: _d(0.75)}},
             vecs={1: _d(1.5), 2: _d(2.0)}),
    Semantic("fneg", [0, 1, 1], {"v": {0: _d(-1.5)}}, vecs={1: _d(1.5)}),
    Semantic("fsqrt", [0, 1, 1], {"v": {0: _d(3.0)}}, vecs={1: _d(9.0)}),
    Semantic("fmov_imm", [0, 3, -1, 1], {"v": {0: _d(1.5)}}),
    Semantic("scvtf", [0, 1, 1, 1], {"v": {0: _d(-3.0)}}, regs={1: (-3) & M64}),
    Semantic("ucvtf", [0, 1, 1, 1], {"v": {0: _d(3.0)}}, regs={1: 3}),
    Semantic("fcvtzs", [0, 1, 1, 1], {"x": {0: (-3) & M64}}, vecs={1: _d(-3.7)}),
    Semantic("fcvtzu", [0, 1, 1, 1], {"x": {0: 3}}, vecs={1: _d(3.7)}),
    # fcmp sets the flags the Arm ARM's FPCompare defines: 1.5 < 2.0 -> N
    Semantic("fcmp", [1, 2, 1], {"nzcv": _flags(1, 0, 0, 0)},
             vecs={1: _d(1.5), 2: _d(2.0)}),
    Semantic("fcmp", [1, 2, 1], {"nzcv": _flags(0, 1, 1, 0)},
             vecs={1: _d(2.0), 2: _d(2.0)}),
    Semantic("str_fp", [1, 2, 8, 1], {"mem": {0x1008 + i: b for i, b in
                                              enumerate(_F64.pack(1.0))}},
             vecs={1: _d(1.0)}, regs={2: 0x1000}),
    Semantic("ldr_fp", [0, 2, 8, 1], {"v": {0: _d(1.0)}}, regs={2: 0x1000},
             mem={0x1008 + i: b for i, b in enumerate(_F64.pack(1.0))}),
]


def build_corpus() -> tuple[list[tuple[str, list[int]]], list[str], list[tuple[str, list[int]]]]:
    """``(accepted cases, expected output lines, cases stage 0 rejects)``."""
    accepted: list[tuple[str, list[int]]] = []
    expected: list[str] = []
    rejected: list[tuple[str, list[int]]] = []
    for name, fields in _cases():
        assert name in KINDS, f"unknown encoder name {name!r}"
        try:
            result = getattr(enc, name)(*to_python_args(name, fields))
        except ValueError:
            rejected.append((name, fields))
            continue
        if result is None and name not in OPTIONAL:
            rejected.append((name, fields))
            continue
        accepted.append((name, fields))
        expected.append(render(name, result))
    return accepted, expected, rejected


def spec_line(name: str, fields: list[int]) -> str:
    return " ".join([name] + [str(f) for f in fields])


def describe(word_hex: str) -> str:
    """What the independent decoder makes of a word (for failure messages)."""
    try:
        word = int(word_hex, 16)
    except ValueError:
        return word_hex
    try:
        return arm64_decoder.disasm(word)
    except Exception as exc:  # pragma: no cover - only on a decoder bug
        return f"<decoder failed: {exc}>"


class Stage1Encoder(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _cases: list[tuple[str, list[int]]] = []
    _expected: list[str] = []
    _rejected: list[tuple[str, list[int]]] = []

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._cases, cls._expected, cls._rejected = build_corpus()
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-enc-")
        exe = os.path.join(cls._tmp.name, "اطبع_ترميز.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        import io

        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
        rendered = (
            result.diags.render_all(result.source_map) if len(result.diags) else ""
        )
        if result.diags.has_errors or not image:
            raise AssertionError(f"أداة المرحلة ١ مش بتترجم:\n{rendered}")
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # ------------------------------------------------------------------

    def test_tool_builds(self) -> None:
        """The stage-1 encoder and everything it imports still compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_corpus_is_large_and_covers_every_instruction(self) -> None:
        self.assertGreater(len(self._cases), 3000, "الفهرس المفروض فيه آلاف الحالات")
        seen = {name for name, _ in self._cases}
        self.assertEqual(
            sorted(set(KINDS) - seen), [], "فيه تعليمة مالهاش ولا حالة مقبولة"
        )

    def test_matches_stage0_over_every_case(self) -> None:
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._tmp is not None
        spec = os.path.join(self._tmp.name, "حالات.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("# الاسم وبعده وسايطه، كلها أعداد عشرية (اطبع_ترميز)\n")
            for name, fields in self._cases:
                handle.write(spec_line(name, fields) + "\n")

        completed = subprocess.run(
            [self._exe, spec], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            completed.returncode,
            0,
            f"الأداة وقعت: {completed.stderr.decode('utf-8', 'replace')[:600]}",
        )
        got = completed.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
        while got and not got[-1]:
            got.pop()
        self.assertEqual(
            len(got), len(self._expected), "عدد سطور الخرج مختلف عن عدد الحالات"
        )

        mismatches: list[str] = []
        for (name, fields), want, have in zip(self._cases, self._expected, got):
            if want != have:
                mismatches.append(
                    f"{spec_line(name, fields)}\n"
                    f"    المرحلة صفر: {want}   ({describe(want.split()[0])})\n"
                    f"    المرحلة ١  : {have}   ({describe(have.split()[0])})"
                )
        self.assertEqual(
            mismatches,
            [],
            f"{len(mismatches)} من {len(self._cases)} حالة مختلفة:\n"
            + "\n".join(mismatches[:40]),
        )

    def test_the_interpreter_agrees_on_the_semantics(self) -> None:
        """Third opinion: the words the عين tool prints are *executed*.

        ``arm64_sim.py`` was written from the Arm ARM operation pseudocode and
        shares no code with either encoder or with the decoder, so a word is
        judged here by what it does to registers, flags, memory and the PC.
        The expectations below are stated directly, not derived from either
        encoder, which is what makes a transposed field or a wrong opcode
        visible even when both encoders agree.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._tmp is not None
        spec = os.path.join(self._tmp.name, "دلالة.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            for case in SEMANTICS:
                handle.write(spec_line(case.name, case.fields) + "\n")
        completed = subprocess.run(
            [self._exe, spec], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            completed.returncode,
            0,
            f"الأداة وقعت: {completed.stderr.decode('utf-8', 'replace')[:600]}",
        )
        lines = completed.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
        while lines and not lines[-1]:
            lines.pop()
        self.assertEqual(len(lines), len(SEMANTICS))

        wrong: list[str] = []
        for case, line in zip(SEMANTICS, lines):
            words = [int(w, 16) for w in line.split()]
            state = arm64_sim.State()
            for reg, value in case.regs.items():
                state.x[reg] = value
            state.sp = case.sp
            state.nzcv = case.nzcv
            state.mem.update(case.mem)
            state.v = list(state.v)
            for reg, value in case.vecs.items():
                state.v[reg] = value
            try:
                after = arm64_sim.run(state, words)
            except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                wrong.append(f"{spec_line(case.name, case.fields)} -> {line}: {exc!r}")
                continue
            got = {
                "x": {i: after.x[i] for i in case.expect.get("x", {})},
                "sp": after.sp,
                "nzcv": after.nzcv,
                "pc": after.pc,
                "v": {i: after.v[i] for i in case.expect.get("v", {})},
                "mem": {a: after.mem.get(a, 0) for a in case.expect.get("mem", {})},
            }
            want = {
                "x": case.expect.get("x", {}),
                "sp": case.expect.get("sp", state.sp),
                "nzcv": case.expect.get("nzcv", case.nzcv),
                "pc": case.expect.get("pc", 4 * len(words)),
                "v": case.expect.get("v", {}),
                "mem": case.expect.get("mem", {}),
            }
            if got != want:
                wrong.append(
                    f"{spec_line(case.name, case.fields)} -> {line}"
                    f" ({arm64_decoder.disasm(words[0])})\n"
                    f"    مستني: {want}\n    وطلع : {got}"
                )
        self.assertEqual(
            wrong, [], f"{len(wrong)} حالة المفسّر مش موافق عليها:\n" + "\n".join(wrong)
        )

    def test_the_independent_decoder_recognises_every_word(self) -> None:
        """Second opinion: nothing either side emits decodes as ``unknown``.

        The decoder was written from the Arm ARM without seeing the encoder, so
        this catches a bit pattern both sides could agree on and still get wrong.
        """
        unknown: list[str] = []
        for (name, fields), want in zip(self._cases, self._expected):
            if name in DECIMAL or want == "-":
                continue
            for word_hex in want.split():
                decoded = arm64_decoder.decode(int(word_hex, 16))
                if decoded.mnemonic == "unknown":
                    unknown.append(f"{spec_line(name, fields)} -> {word_hex}")
        self.assertEqual(unknown, [], "المفكّك مش عارف الكلمات دي:\n" + "\n".join(unknown[:20]))

    def test_the_independent_decoder_agrees_on_the_operands(self) -> None:
        """Second opinion, stronger: the decoder reads back what we asked for.

        Checked on the classes whose operands the decoder exposes directly, so a
        transposed field (an ``Rn`` written where ``Rm`` belongs) cannot hide
        behind "both implementations do the same wrong thing".
        """
        checks = 0
        for (name, fields), want in zip(self._cases, self._expected):
            if want == "-" or name in DECIMAL or name in MULTIWORD:
                continue
            word = int(want, 16)
            ops = arm64_decoder.decode(word).operands
            kinds = KINDS[name]
            if kinds.startswith("rrr") and name in (
                "add_reg", "adds_reg", "sub_reg", "subs_reg",
                "and_reg", "bic_reg", "orr_reg", "eor_reg", "ands_reg",
            ):
                self.assertEqual(
                    (ops.get("rd"), ops.get("rn"), ops.get("rm"),
                     ops.get("shift_type"), ops.get("amount"), ops.get("is64")),
                    (fields[0], fields[1], fields[2],
                     SHIFT_NAMES[fields[3]], fields[4], bool(fields[5])),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("add_imm", "adds_imm", "sub_imm", "subs_imm"):
                self.assertEqual(
                    (ops.get("rd"), ops.get("rn"), ops.get("imm12"),
                     ops.get("shift12"), ops.get("is64")),
                    (fields[0], fields[1], fields[2], bool(fields[3]), bool(fields[4])),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("movz", "movn", "movk"):
                self.assertEqual(
                    (ops.get("rd"), ops.get("imm16"), ops.get("shift"), ops.get("is64")),
                    (fields[0], fields[1], fields[2], bool(fields[3])),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("csel", "csinc", "csinv"):
                self.assertEqual(
                    (ops.get("rd"), ops.get("rn"), ops.get("rm"), ops.get("cond")),
                    (fields[0], fields[1], fields[2], fields[3]),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("ldr_imm", "str_imm"):
                self.assertEqual(
                    (ops.get("rt"), ops.get("rn"), ops.get("imm"), ops.get("size")),
                    (fields[0], fields[1], fields[2], fields[3]),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("stp", "ldp"):
                self.assertEqual(
                    (ops.get("rt"), ops.get("rt2"), ops.get("rn"),
                     ops.get("imm"), ops.get("mode"), ops.get("is64")),
                    (fields[0], fields[1], fields[2], fields[3],
                     PAIR_MODES[fields[4]], bool(fields[5])),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
            elif name in ("tbz", "tbnz"):
                self.assertEqual(
                    (ops.get("rt"), ops.get("bit"), ops.get("offset")),
                    (fields[0], fields[1], fields[2]),
                    f"{spec_line(name, fields)} -> {want}",
                )
                checks += 1
        self.assertGreater(checks, 500, "المفروض نفحص مئات الحالات على المفكّك")

    def test_stage1_rejects_what_stage0_rejects(self) -> None:
        """A sample of the operand combinations stage 0 refuses must trap here too.

        Every rejection in the عين encoder is an ``اتأكد``, which exits 3, so
        each case needs its own process; a deterministic sample keeps that cheap.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._tmp is not None
        self.assertGreater(len(self._rejected), 50, "المفروض فيه حالات مرفوضة كتير")
        step = max(1, len(self._rejected) // 40)
        sample = self._rejected[::step][:40]
        spec = os.path.join(self._tmp.name, "مرفوضة.txt")
        survived: list[str] = []
        for name, fields in sample:
            with open(spec, "w", encoding="utf-8") as handle:
                handle.write(spec_line(name, fields) + "\n")
            completed = subprocess.run(
                [self._exe, spec], capture_output=True, timeout=TIMEOUT
            )
            if completed.returncode == 0:
                survived.append(
                    f"{spec_line(name, fields)} -> {completed.stdout.decode('utf-8','replace').strip()}"
                )
        self.assertEqual(
            survived,
            [],
            "المرحلة صفر رفضت دول والمرحلة ١ قبلتهم:\n" + "\n".join(survived),
        )


if __name__ == "__main__":
    unittest.main()
