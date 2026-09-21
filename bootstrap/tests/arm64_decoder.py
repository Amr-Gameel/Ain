"""Independent AArch64 (A64) instruction decoder used to cross-check the Ain arm64 encoder.

This module was written directly from the ARM Architecture Reference Manual (Arm ARM,
"A64 instruction set encoding") encoding diagrams, deliberately WITHOUT looking at the
encoder in ``ain.backend.arm64``, so it can serve as an adversarial oracle for it.

Pure standard library, Python 3.11+.

API
---
``decode(word) -> Decoded``
    ``Decoded.mnemonic``  lowercase canonical A64 mnemonic ('add', 'subs', 'ubfm', 'csinc',
                          'ldr', 'ldrb', 'stp', 'b.cond', 'fadd', ...) or 'unknown'.
    ``Decoded.operands``  dict of semantic fields (see "Operand keys" below).
    ``Decoded.text``      alias-free disassembly, e.g. 'orr x0, xzr, x1'.
    ``Decoded.word``      the instruction word.
``alias(decoded) -> str``   preferred-alias rendering ('mov x0, x1', 'cmp x0, #0', 'lsl ...',
                            'cset ...', 'mul ...', 'sxtb ...').  Falls back to ``text``.
``disasm(word) -> str``     ``alias(decode(word))``.
``decode_logical_imm(n, immr, imms, is64) -> int | None``   bitmask-immediate expansion.
``decode_fp_imm8(imm8) -> float``                            8-bit FP immediate expansion.

Operand keys (only the keys that apply to an instruction are present)
--------------------------------------------------------------------
Registers are plain integers 0..31 under 'rd', 'rn', 'rm', 'ra', 'rt', 'rt2', 'rs'.  31 is
rendered as sp/wsp where the encoding uses SP (add/sub immediate, add/sub extended, logical
immediate destination, memory base registers) and as xzr/wzr elsewhere.
'is64'       bool: X (True) or W (False) form for integer instructions.  For loads/stores it is
             the width of the transfer register (ldrb/ldrh/ldr-w -> False, ldrsw -> True, ...).
             For FP<->integer conversions (scvtf/ucvtf/fcvtz*/fmov) it is the GP register width.
'is_double'  bool: D (True) or S (False) scalar FP registers.
'imm'        decoded immediate VALUE: add/sub imm with the LSL #12 already applied; memory
             offsets in BYTES (pre/post/offset/unscaled); adr/adrp imm21 (byte / page delta).
'imm12', 'shift12'    raw add/sub immediate fields.  'imm16', 'shift' (0/16/32/48) for movz/movn/movk.
'value'      decoded logical-immediate mask (64- or 32-bit, unsigned).  'N','immr','imms' raw.
             For fmov (immediate) 'value' is the float and 'imm8' the raw field.
'immr', 'imms'        bitfield instructions (ubfm/sbfm/bfm).  'lsb' for extr.
'shift_type' ('LSL'|'LSR'|'ASR'|'ROR') and 'amount' for shifted-register forms.
'extend' ('UXTB'..'SXTX') and 'amount' for add/sub extended register.
'cond'       condition code as int (EQ=0 NE=1 CS=2 CC=3 MI=4 PL=5 VS=6 VC=7 HI=8 LS=9 GE=10
             LT=11 GT=12 LE=13 AL=14 NV=15).
'offset'     branch / literal offset in INSTRUCTION WORDS (signed), relative to the instruction.
'bit'        tested bit number for tbz/tbnz.
'size'       transfer size in bytes for loads/stores (1/2/4/8/16).
'mode'       addressing mode: 'offset' (unsigned scaled), 'pre', 'post', 'unscaled' (ldur/stur),
             'reg' (register offset: 'rm', 'extend' in LSL/UXTW/SXTW/SXTX, 'scaled' bool, 'amount'),
             'literal' (pc-relative: 'offset' in words).
'fp'         True when the transfer register of a load/store is a FP/SIMD register (b/h/s/d/q).
'form'       fmov variant: 'reg', 'imm', 'to_gp' (X/W <- D/S), 'from_gp' (D/S <- X/W).
'src_type', 'dst_type'   fcvt: 's', 'd' or 'h'.
'zero'       True for the fcmp/fcmpe ``#0.0`` forms.
'nzcv'       conditional compare flags.  'option'/'crm' for barriers.  'sysreg' for mrs/msr.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

__all__ = [
    "Decoded", "decode", "alias", "disasm", "decode_logical_imm", "decode_fp_imm8",
    "move_wide_preferred", "COND_NAMES", "SUPPORTED_MNEMONICS", "xreg", "freg",
]

COND_NAMES: Tuple[str, ...] = (
    "eq", "ne", "cs", "cc", "mi", "pl", "vs", "vc",
    "hi", "ls", "ge", "lt", "gt", "le", "al", "nv",
)


@dataclass
class Decoded:
    """Result of decoding one 32-bit A64 instruction word."""

    mnemonic: str
    operands: Dict[str, Any] = field(default_factory=dict)
    text: str = ""
    word: int = 0


# ----------------------------------------------------------------------------------------
# Bit helpers
# ----------------------------------------------------------------------------------------

def _bits(word: int, hi: int, lo: int) -> int:
    """Return bits ``hi:lo`` (inclusive) of ``word`` as an unsigned integer."""
    return (word >> lo) & ((1 << (hi - lo + 1)) - 1)


def _bit(word: int, i: int) -> int:
    return (word >> i) & 1


def _sext(value: int, nbits: int) -> int:
    """Sign-extend an ``nbits``-bit unsigned field to a Python int."""
    sign = 1 << (nbits - 1)
    return (value & (sign - 1)) - (value & sign)


def _ror(value: int, amount: int, esize: int) -> int:
    mask = (1 << esize) - 1
    value &= mask
    amount %= esize
    if amount == 0:
        return value
    return ((value >> amount) | (value << (esize - amount))) & mask


# ----------------------------------------------------------------------------------------
# Register / operand rendering
# ----------------------------------------------------------------------------------------

def xreg(n: int, is64: bool, sp: bool = False) -> str:
    """Name of integer register ``n``; 31 -> sp/wsp when ``sp`` else xzr/wzr."""
    if n == 31:
        if sp:
            return "sp" if is64 else "wsp"
        return "xzr" if is64 else "wzr"
    return ("x" if is64 else "w") + str(n)


def freg(n: int, is_double: bool) -> str:
    return ("d" if is_double else "s") + str(n)


def vreg(n: int, kind: str) -> str:
    """Scalar FP/SIMD register name for kind in 'b','h','s','d','q'."""
    return kind + str(n)


def _signed(v: int) -> str:
    return ("+" if v >= 0 else "-") + str(abs(v))


def _off(words: int) -> str:
    """Render a word offset as a signed BYTE offset, e.g. '#+8'."""
    return "#" + _signed(words * 4)


def _hex(v: int) -> str:
    return "#0x%x" % v


def _shift_suffix(shift_type: str, amount: int) -> str:
    if amount == 0 and shift_type == "LSL":
        return ""
    return ", %s #%d" % (shift_type.lower(), amount)


# ----------------------------------------------------------------------------------------
# Immediate decoders
# ----------------------------------------------------------------------------------------

def decode_logical_imm(n: int, immr: int, imms: int, is64: bool) -> Optional[int]:
    """Expand a logical (bitmask) immediate ``N:immr:imms`` into its mask value.

    Follows ``DecodeBitMasks(N, imms, immr, immediate=TRUE)`` from the Arm ARM.  Returns
    ``None`` for the reserved/undefined encodings (including all-ones elements).
    """
    datasize = 64 if is64 else 32
    if n not in (0, 1) or not (0 <= immr < 64) or not (0 <= imms < 64):
        return None
    if not is64 and n != 0:
        return None
    combined = (n << 6) | ((~imms) & 0x3F)
    if combined == 0:
        return None
    length = combined.bit_length() - 1  # HighestSetBit
    if length < 1:
        return None
    levels = (1 << length) - 1
    if (imms & levels) == levels:  # all-ones element is reserved
        return None
    s = imms & levels
    r = immr & levels
    esize = 1 << length
    if esize > datasize:
        return None
    welem = (1 << (s + 1)) - 1
    elem = _ror(welem, r, esize)
    value = 0
    for i in range(datasize // esize):
        value |= elem << (i * esize)
    return value


def decode_fp_imm8(imm8: int) -> float:
    """Expand an 8-bit FP immediate (a:b:c:d:e:f:g:h) per ``VFPExpandImm``.

    value = (-1)^a * 2^exp * (1 + efgh/16) with exp = cd - 3 if b == 1 else cd + 1.
    The numeric value is the same for the single and double precision forms.
    """
    a = (imm8 >> 7) & 1
    b = (imm8 >> 6) & 1
    cd = (imm8 >> 4) & 3
    efgh = imm8 & 0xF
    exp = (cd - 3) if b else (cd + 1)
    value = (2.0 ** exp) * (1.0 + efgh / 16.0)
    return -value if a else value


def _fp_imm_text(value: float) -> str:
    return "#" + repr(value)


def move_wide_preferred(value: int, is64: bool) -> bool:
    """``MoveWidePreferred()`` from the Arm ARM, evaluated on the expanded mask.

    The Arm ARM defines it as "TRUE if a bitmask immediate encoding would generate an
    immediate value that could also be represented by a single MOVZ or MOVN instruction"
    and uses it to *suppress* the ``MOV (bitmask immediate)`` alias of ``ORR (immediate)``:
    such values disassemble as ``orr Rd, zr, #imm`` because the assembler would have
    chosen a move-wide instruction for ``mov Rd, #imm``.

    A value is a single MOVZ when all of its bits lie in one 16-bit chunk, and a single
    MOVN when the bits of its complement (within the register width) do.

    Note (round 3): the manual's *field-based* pseudocode of the same name gates the MOVN
    case with ``S >= width - 15`` (at most 14 zeros), which contradicts its own prose for
    the 18 masks with exactly 15 or 16 zeros inside one halfword (e.g.
    0xffffffffffff0000, a single ``movn x0, #0xffff``): the pseudocode would print the MOV
    alias, the prose -- and LLVM's and binutils' disassemblers -- keep ``orr``.  This
    module follows the prose.  Only the alias text is affected, never an encoding.
    """
    width = 64 if is64 else 32
    mask = (1 << width) - 1
    value &= mask
    for candidate in (value, (~value) & mask):
        for shift in range(0, width, 16):
            if candidate & ~(0xFFFF << shift) == 0:
                return True
    return False


# ----------------------------------------------------------------------------------------
# Data processing -- immediate   (bits 28:25 = 100x)
# ----------------------------------------------------------------------------------------

def _dp_imm(w: int) -> Optional[Decoded]:
    op0 = _bits(w, 25, 23)
    sf = _bit(w, 31)
    is64 = sf == 1
    rd = _bits(w, 4, 0)
    rn = _bits(w, 9, 5)

    if op0 in (0, 1):
        # PC-rel addressing: op(31) immlo(30:29) 10000 immhi(23:5) Rd
        immlo = _bits(w, 30, 29)
        immhi = _bits(w, 23, 5)
        imm = _sext((immhi << 2) | immlo, 21)
        if _bit(w, 31):
            return Decoded("adrp", {"rd": rd, "imm": imm},
                           "adrp %s, #%s" % (xreg(rd, True), _signed(imm << 12)))
        return Decoded("adr", {"rd": rd, "imm": imm},
                       "adr %s, #%s" % (xreg(rd, True), _signed(imm)))

    if op0 == 2:
        # Add/subtract (immediate): sf op S 100010 sh imm12 Rn Rd
        op = _bit(w, 30)
        s = _bit(w, 29)
        sh = _bit(w, 22)
        imm12 = _bits(w, 21, 10)
        mnem = ("add", "adds", "sub", "subs")[op * 2 + s]
        imm = imm12 << 12 if sh else imm12
        text = "%s %s, %s, #%d%s" % (mnem, xreg(rd, is64, sp=(s == 0)), xreg(rn, is64, sp=True),
                                     imm12, ", lsl #12" if sh else "")
        return Decoded(mnem, {"rd": rd, "rn": rn, "imm": imm, "imm12": imm12,
                              "shift12": sh == 1, "is64": is64}, text)

    if op0 == 4:
        # Logical (immediate): sf opc 100100 N immr imms Rn Rd
        opc = _bits(w, 30, 29)
        n = _bit(w, 22)
        immr = _bits(w, 21, 16)
        imms = _bits(w, 15, 10)
        value = decode_logical_imm(n, immr, imms, is64)
        if value is None:
            return None
        mnem = ("and", "orr", "eor", "ands")[opc]
        text = "%s %s, %s, %s" % (mnem, xreg(rd, is64, sp=(opc != 3)), xreg(rn, is64), _hex(value))
        return Decoded(mnem, {"rd": rd, "rn": rn, "value": value, "N": n, "immr": immr,
                              "imms": imms, "is64": is64}, text)

    if op0 == 5:
        # Move wide (immediate): sf opc 100101 hw imm16 Rd
        opc = _bits(w, 30, 29)
        hw = _bits(w, 22, 21)
        imm16 = _bits(w, 20, 5)
        if opc == 1 or (not is64 and hw > 1):
            return None
        mnem = {0: "movn", 2: "movz", 3: "movk"}[opc]
        shift = hw * 16
        text = "%s %s, %s%s" % (mnem, xreg(rd, is64), _hex(imm16),
                                ", lsl #%d" % shift if shift else "")
        return Decoded(mnem, {"rd": rd, "imm16": imm16, "shift": shift, "is64": is64}, text)

    if op0 == 6:
        # Bitfield: sf opc 100110 N immr imms Rn Rd
        opc = _bits(w, 30, 29)
        n = _bit(w, 22)
        immr = _bits(w, 21, 16)
        imms = _bits(w, 15, 10)
        if opc == 3 or n != sf or (not is64 and (immr > 31 or imms > 31)):
            return None
        mnem = ("sbfm", "bfm", "ubfm")[opc]
        text = "%s %s, %s, #%d, #%d" % (mnem, xreg(rd, is64), xreg(rn, is64), immr, imms)
        return Decoded(mnem, {"rd": rd, "rn": rn, "immr": immr, "imms": imms, "is64": is64}, text)

    if op0 == 7:
        # Extract: sf op21 100111 N o0 Rm imms Rn Rd
        op21 = _bits(w, 30, 29)
        n = _bit(w, 22)
        o0 = _bit(w, 21)
        rm = _bits(w, 20, 16)
        imms = _bits(w, 15, 10)
        if op21 != 0 or o0 != 0 or n != sf or (not is64 and imms > 31):
            return None
        text = "extr %s, %s, %s, #%d" % (xreg(rd, is64), xreg(rn, is64), xreg(rm, is64), imms)
        return Decoded("extr", {"rd": rd, "rn": rn, "rm": rm, "lsb": imms, "is64": is64}, text)

    return None  # op0 == 3: add/subtract with tags (MTE) -- not decoded


# ----------------------------------------------------------------------------------------
# Branches, exception generating and system instructions   (bits 28:25 = 101x)
# ----------------------------------------------------------------------------------------

def _load_sysreg_names() -> Dict[Tuple[int, int, int, int, int, bool], str]:
    """System-register names, keyed by (op0, op1, CRn, CRm, op2, is_write).

    Read from ``مترجم/مسجلات_النظام.عين``, the table the عين assembler and
    disassembler share.  This is the one place this decoder is *not* an
    independent opinion -- a name is a label, not an encoding, and the table is
    itself generated from LLVM and judged against it by ``test_sysregs.py``.
    Two hand-kept copies (14 names here, 32 in the assembler) had drifted apart.
    """
    import os
    import re
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "مترجم", "مسجلات_النظام.عين")
    names: Dict[Tuple[int, int, int, int, int, bool], str] = {}
    with open(path, encoding="utf-8") as handle:
        literal = re.search(r'^ثابت الجدول: نص = "(.*)"$', handle.read(), re.M).group(1)
    for row in literal.split("\\n"):
        m = re.fullmatch(r"([a-z0-9_]+) ([0-9a-f]{4})([rwb])", row)
        if m:
            code = int(m.group(2), 16)
            key = (code >> 14, (code >> 11) & 7, (code >> 7) & 15, (code >> 3) & 15, code & 7)
            if m.group(3) in "rb":
                names[key + (False,)] = m.group(1)
            if m.group(3) in "wb":
                names[key + (True,)] = m.group(1)
    return names


_SYSREG_NAMES = _load_sysreg_names()

_HINT_NAMES: Dict[int, str] = {
    0: "nop", 1: "yield", 2: "wfe", 3: "wfi", 4: "sev", 5: "sevl", 7: "xpaclri",
    16: "esb", 17: "psb csync", 18: "tsb csync", 20: "csdb",
    # The PAC hints are grouped sign-then-authenticate, not interleaved.
    # This table had them interleaved, and the عين one had the same mistake --
    # two implementations written from the same wrong memory agree with each
    # other, so the differential test could never catch it.  Ground truth was
    # Windows' own arm64 binaries: functions whose .pdata says CR=2 ("return
    # address signed with pacibsp") start with hint 27, so 27 is pacibsp.
    24: "paciaz", 25: "paciasp", 26: "pacibz", 27: "pacibsp",
    28: "autiaz", 29: "autiasp", 30: "autibz", 31: "autibsp",
}

_BARRIER_OPTIONS: Dict[int, str] = {
    15: "sy", 14: "st", 13: "ld", 11: "ish", 10: "ishst", 9: "ishld",
    7: "nsh", 6: "nshst", 5: "nshld", 3: "osh", 2: "oshst", 1: "oshld",
}

#: ``MSR <field>, #imm`` fields, by (op1, op2).  Only the two the project has
#: needed; anything else decodes to a generic name rather than to a guess.
_PSTATE_FIELDS: Dict[Tuple[int, int], str] = {
    (3, 6): "daifset",
    (3, 7): "daifclr",
}

_EXCEPTION_NAMES: Dict[Tuple[int, int], str] = {
    (0, 1): "svc", (0, 2): "hvc", (0, 3): "smc",
    (1, 0): "brk", (2, 0): "hlt",
    (5, 1): "dcps1", (5, 2): "dcps2", (5, 3): "dcps3",
}


def _sysreg_name(op0: int, op1: int, crn: int, crm: int, op2: int, write: bool) -> str:
    name = _SYSREG_NAMES.get((op0, op1, crn, crm, op2, write))
    if name is None:
        name = "s%d_%d_c%d_c%d_%d" % (op0, op1, crn, crm, op2)
    return name


def _branch_sys(w: int) -> Optional[Decoded]:
    op0 = _bits(w, 31, 29)

    if op0 == 0b010:
        # Conditional branch (immediate): 0101010 o1 imm19 o0 cond
        if _bit(w, 25) != 0 or _bit(w, 24) != 0 or _bit(w, 4) != 0:
            return None
        imm19 = _sext(_bits(w, 23, 5), 19)
        cond = _bits(w, 3, 0)
        return Decoded("b.cond", {"cond": cond, "offset": imm19},
                       "b.%s %s" % (COND_NAMES[cond], _off(imm19)))

    if op0 == 0b110:
        if _bit(w, 25) == 1:
            # Unconditional branch (register): 1101011 opc op2 op3 Rn op4
            opc = _bits(w, 24, 21)
            op2 = _bits(w, 20, 16)
            op3 = _bits(w, 15, 10)
            rn = _bits(w, 9, 5)
            op4 = _bits(w, 4, 0)
            if op2 != 0b11111 or op3 != 0 or op4 != 0:
                return None
            if opc == 0:
                return Decoded("br", {"rn": rn}, "br %s" % xreg(rn, True))
            if opc == 1:
                return Decoded("blr", {"rn": rn}, "blr %s" % xreg(rn, True))
            if opc == 2:
                return Decoded("ret", {"rn": rn}, "ret" if rn == 30 else "ret %s" % xreg(rn, True))
            if opc == 4 and rn == 31:
                return Decoded("eret", {}, "eret")
            if opc == 5 and rn == 31:
                return Decoded("drps", {}, "drps")
            return None
        if _bit(w, 24) == 0:
            # Exception generation: 11010100 opc imm16 op2 LL
            opc = _bits(w, 23, 21)
            imm16 = _bits(w, 20, 5)
            op2 = _bits(w, 4, 2)
            ll = _bits(w, 1, 0)
            if op2 != 0:
                return None
            mnem = _EXCEPTION_NAMES.get((opc, ll))
            if mnem is None:
                return None
            return Decoded(mnem, {"imm16": imm16}, "%s #%d" % (mnem, imm16))
        # System: 1101010100 L op0 op1 CRn CRm op2 Rt
        if _bits(w, 23, 22) != 0:
            return None
        l_bit = _bit(w, 21)
        sop0 = _bits(w, 20, 19)
        op1 = _bits(w, 18, 16)
        crn = _bits(w, 15, 12)
        crm = _bits(w, 11, 8)
        op2 = _bits(w, 7, 5)
        rt = _bits(w, 4, 0)
        if sop0 >= 2:
            name = _sysreg_name(sop0, op1, crn, crm, op2, not l_bit)
            ops = {"rt": rt, "sysreg": name, "op0": sop0, "op1": op1, "crn": crn,
                   "crm": crm, "op2": op2}
            if l_bit:
                return Decoded("mrs", ops, "mrs %s, %s" % (xreg(rt, True), name))
            return Decoded("msr", ops, "msr %s, %s" % (name, xreg(rt, True)))
        if l_bit == 0 and sop0 == 0 and crn == 4 and rt == 0b11111:
            # MSR (immediate): a small value written into a PSTATE field.  The
            # value lives in CRm; op1 and op2 pick the field.
            ops = {"op1": op1, "crm": crm, "op2": op2}
            field = _PSTATE_FIELDS.get((op1, op2))
            if field is None:
                return Decoded("msr", ops,
                               "msr pstate_%d_%d, #%d" % (op1, op2, crm))
            return Decoded("msr", ops, "msr %s, #%d" % (field, crm))
        if sop0 == 1:
            # SYS / SYSL -- the same encoding with op0 == 1.  TLBI, DC, IC and
            # AT are all aliases of SYS; this decodes only the raw form and
            # leaves the alias names to whoever reads the fields, so that the
            # alias tables stay a separate artefact from this decoder.
            ops = {"rt": rt, "op0": sop0, "op1": op1, "crn": crn,
                   "crm": crm, "op2": op2}
            fields = "#%d, c%d, c%d, #%d" % (op1, crn, crm, op2)
            if l_bit:
                return Decoded("sysl", ops,
                               "sysl %s, %s" % (xreg(rt, True), fields))
            if rt == 31:
                return Decoded("sys", ops, "sys %s" % fields)
            return Decoded("sys", ops, "sys %s, %s" % (fields, xreg(rt, True)))
        if l_bit == 0 and sop0 == 0 and op1 == 3 and rt == 31:
            if crn == 2:
                hint = (crm << 3) | op2
                name = _HINT_NAMES.get(hint)
                if name is None:
                    return Decoded("hint", {"imm": hint}, "hint #%d" % hint)
                return Decoded(name, {}, name)
            if crn == 3:
                if op2 == 2:
                    return Decoded("clrex", {"crm": crm}, "clrex" if crm == 15 else "clrex #%d" % crm)
                if op2 in (4, 5):
                    mnem = "dsb" if op2 == 4 else "dmb"
                    option = _BARRIER_OPTIONS.get(crm, "#%d" % crm)
                    return Decoded(mnem, {"option": option, "crm": crm}, "%s %s" % (mnem, option))
                if op2 == 6:
                    return Decoded("isb", {"option": "sy" if crm == 15 else "#%d" % crm, "crm": crm},
                                   "isb" if crm == 15 else "isb #%d" % crm)
        return None

    if op0 in (0b000, 0b100):
        # Unconditional branch (immediate): op 00101 imm26
        imm26 = _sext(_bits(w, 25, 0), 26)
        mnem = "bl" if _bit(w, 31) else "b"
        return Decoded(mnem, {"offset": imm26}, "%s %s" % (mnem, _off(imm26)))

    if op0 in (0b001, 0b101):
        rt = _bits(w, 4, 0)
        if _bit(w, 25) == 0:
            # Compare and branch (immediate): sf 011010 op imm19 Rt
            is64 = _bit(w, 31) == 1
            op = _bit(w, 24)
            imm19 = _sext(_bits(w, 23, 5), 19)
            mnem = "cbnz" if op else "cbz"
            return Decoded(mnem, {"rt": rt, "offset": imm19, "is64": is64},
                           "%s %s, %s" % (mnem, xreg(rt, is64), _off(imm19)))
        # Test and branch (immediate): b5 011011 op b40 imm14 Rt
        b5 = _bit(w, 31)
        op = _bit(w, 24)
        b40 = _bits(w, 23, 19)
        imm14 = _sext(_bits(w, 18, 5), 14)
        bit = (b5 << 5) | b40
        mnem = "tbnz" if op else "tbz"
        return Decoded(mnem, {"rt": rt, "bit": bit, "offset": imm14, "is64": b5 == 1},
                       "%s %s, #%d, %s" % (mnem, xreg(rt, b5 == 1), bit, _off(imm14)))

    return None


# ----------------------------------------------------------------------------------------
# Loads and stores   (bits 28:25 = x1x0)
# ----------------------------------------------------------------------------------------

# kind = (op, suffix, is64, nbytes, fp_kind); op in {'ld', 'st', 'lds', 'prf'}
_LdKind = Tuple[str, str, bool, int, Optional[str]]

_OP_MNEM: Dict[str, Dict[str, str]] = {
    "scaled": {"ld": "ldr", "st": "str", "lds": "ldrs", "prf": "prfm"},
    "unscaled": {"ld": "ldur", "st": "stur", "lds": "ldurs", "prf": "prfum"},
}


def _ldst_kind(size: int, v: int, opc: int) -> Optional[_LdKind]:
    """Classify a single-register load/store from its size(31:30), V(26) and opc(23:22)."""
    if v == 0:
        if size == 0:
            return (("st", "b", False, 1, None), ("ld", "b", False, 1, None),
                    ("lds", "b", True, 1, None), ("lds", "b", False, 1, None))[opc]
        if size == 1:
            return (("st", "h", False, 2, None), ("ld", "h", False, 2, None),
                    ("lds", "h", True, 2, None), ("lds", "h", False, 2, None))[opc]
        if size == 2:
            return (("st", "", False, 4, None), ("ld", "", False, 4, None),
                    ("lds", "w", True, 4, None), None)[opc]
        return (("st", "", True, 8, None), ("ld", "", True, 8, None),
                ("prf", "", True, 8, None), None)[opc]
    if size == 0:
        return (("st", "", False, 1, "b"), ("ld", "", False, 1, "b"),
                ("st", "", False, 16, "q"), ("ld", "", False, 16, "q"))[opc]
    if opc > 1:
        return None
    fp_kind, nbytes = (("h", 2), ("s", 4), ("d", 8))[size - 1]
    return ("st" if opc == 0 else "ld", "", False, nbytes, fp_kind)


def _xfer_reg(rt: int, kind: _LdKind) -> str:
    op, _suffix, is64, _nbytes, fp_kind = kind
    if fp_kind is not None:
        return vreg(rt, fp_kind)
    if op == "prf":
        return "#%d" % rt
    return xreg(rt, is64)


def _base_ops(rt: int, rn: int, kind: _LdKind, mode: str) -> Dict[str, Any]:
    op, _suffix, is64, nbytes, fp_kind = kind
    ops: Dict[str, Any] = {"rt": rt, "rn": rn, "size": nbytes, "mode": mode,
                           "fp": fp_kind is not None}
    if fp_kind is None:
        if op == "prf":
            ops["prfop"] = rt
        else:
            ops["is64"] = is64
    elif fp_kind in ("s", "d"):
        ops["is_double"] = fp_kind == "d"
    return ops


def _addr(rn: int, imm: int, mode: str) -> str:
    base = xreg(rn, True, sp=True)
    if mode == "pre":
        return "[%s, #%d]!" % (base, imm)
    if mode == "post":
        return "[%s], #%d" % (base, imm)
    if imm == 0:
        return "[%s]" % base
    return "[%s, #%d]" % (base, imm)


def _ldst_unsigned(w: int) -> Optional[Decoded]:
    # size 111 V 01 opc imm12 Rn Rt
    kind = _ldst_kind(_bits(w, 31, 30), _bit(w, 26), _bits(w, 23, 22))
    if kind is None:
        return None
    rt, rn = _bits(w, 4, 0), _bits(w, 9, 5)
    scale = kind[3].bit_length() - 1
    imm = _bits(w, 21, 10) << scale
    mnem = _OP_MNEM["scaled"][kind[0]] + kind[1]
    ops = _base_ops(rt, rn, kind, "offset")
    ops["imm"] = imm
    return Decoded(mnem, ops, "%s %s, %s" % (mnem, _xfer_reg(rt, kind), _addr(rn, imm, "offset")))


def _ldst_imm9(w: int, mode: str) -> Optional[Decoded]:
    # size 111 V 00 opc 0 imm9 xx Rn Rt   (xx = 00 unscaled, 01 post, 11 pre)
    kind = _ldst_kind(_bits(w, 31, 30), _bit(w, 26), _bits(w, 23, 22))
    if kind is None:
        return None
    if kind[0] == "prf" and mode != "unscaled":
        return None
    rt, rn = _bits(w, 4, 0), _bits(w, 9, 5)
    imm = _sext(_bits(w, 20, 12), 9)
    mnem = _OP_MNEM["unscaled" if mode == "unscaled" else "scaled"][kind[0]] + kind[1]
    ops = _base_ops(rt, rn, kind, mode)
    ops["imm"] = imm
    addr = _addr(rn, imm, "offset" if mode == "unscaled" else mode)
    return Decoded(mnem, ops, "%s %s, %s" % (mnem, _xfer_reg(rt, kind), addr))


_EXTEND_OPTIONS: Dict[int, str] = {2: "UXTW", 3: "LSL", 6: "SXTW", 7: "SXTX"}


def _ldst_regoff(w: int) -> Optional[Decoded]:
    # size 111 V 00 opc 1 Rm option S 10 Rn Rt
    option = _bits(w, 15, 13)
    extend = _EXTEND_OPTIONS.get(option)
    if extend is None:
        return None
    kind = _ldst_kind(_bits(w, 31, 30), _bit(w, 26), _bits(w, 23, 22))
    if kind is None:
        return None
    rt, rn, rm = _bits(w, 4, 0), _bits(w, 9, 5), _bits(w, 20, 16)
    s = _bit(w, 12)
    scale = kind[3].bit_length() - 1
    amount = scale if s else 0
    mnem = _OP_MNEM["scaled"][kind[0]] + kind[1]
    ops = _base_ops(rt, rn, kind, "reg")
    ops.update({"rm": rm, "extend": extend, "scaled": s == 1, "amount": amount})
    base = xreg(rn, True, sp=True)
    rm_name = xreg(rm, extend in ("LSL", "SXTX"))
    if extend == "LSL":
        addr = "[%s, %s, lsl #%d]" % (base, rm_name, scale) if s else "[%s, %s]" % (base, rm_name)
    else:
        addr = "[%s, %s, %s%s]" % (base, rm_name, extend.lower(), " #%d" % scale if s else "")
    return Decoded(mnem, ops, "%s %s, %s" % (mnem, _xfer_reg(rt, kind), addr))


def _ldst_pair(w: int) -> Optional[Decoded]:
    # opc 101 V 0 mode L imm7 Rt2 Rn Rt     (mode: 00 no-allocate, 01 post, 10 offset, 11 pre)
    opc = _bits(w, 31, 30)
    v = _bit(w, 26)
    mode_bits = _bits(w, 24, 23)
    l_bit = _bit(w, 22)
    imm7 = _sext(_bits(w, 21, 15), 7)
    rt2, rn, rt = _bits(w, 14, 10), _bits(w, 9, 5), _bits(w, 4, 0)
    nontemporal = mode_bits == 0
    mode = ("offset", "post", "offset", "pre")[mode_bits]
    fp_kind: Optional[str] = None
    is64 = False
    if v == 0:
        if opc == 0:
            nbytes = 4
        elif opc == 1:
            if not l_bit or nontemporal:
                return None
            nbytes, is64 = 4, True
        elif opc == 2:
            nbytes, is64 = 8, True
        else:
            return None
    else:
        if opc == 3:
            return None
        fp_kind, nbytes = (("s", 4), ("d", 8), ("q", 16))[opc]
    imm = imm7 * nbytes
    if nontemporal:
        mnem = "ldnp" if l_bit else "stnp"
    elif v == 0 and opc == 1:
        mnem = "ldpsw"
    else:
        mnem = "ldp" if l_bit else "stp"
    ops: Dict[str, Any] = {"rt": rt, "rt2": rt2, "rn": rn, "imm": imm, "mode": mode,
                           "size": nbytes, "fp": fp_kind is not None}
    if fp_kind is None:
        ops["is64"] = is64
        r1, r2 = xreg(rt, is64), xreg(rt2, is64)
    else:
        if fp_kind != "q":
            ops["is_double"] = fp_kind == "d"
        r1, r2 = vreg(rt, fp_kind), vreg(rt2, fp_kind)
    return Decoded(mnem, ops, "%s %s, %s, %s" % (mnem, r1, r2, _addr(rn, imm, mode)))


def _ldr_literal(w: int) -> Optional[Decoded]:
    # opc 011 V 00 imm19 Rt
    opc = _bits(w, 31, 30)
    v = _bit(w, 26)
    imm19 = _sext(_bits(w, 23, 5), 19)
    rt = _bits(w, 4, 0)
    ops: Dict[str, Any] = {"rt": rt, "offset": imm19, "mode": "literal", "fp": v == 1}
    if v == 0:
        if opc == 3:
            ops.update({"prfop": rt, "size": 8})
            return Decoded("prfm", ops, "prfm #%d, %s" % (rt, _off(imm19)))
        mnem = "ldrsw" if opc == 2 else "ldr"
        is64 = opc != 0
        ops.update({"size": 8 if opc == 1 else 4, "is64": is64})
        return Decoded(mnem, ops, "%s %s, %s" % (mnem, xreg(rt, is64), _off(imm19)))
    if opc == 3:
        return None
    fp_kind, nbytes = (("s", 4), ("d", 8), ("q", 16))[opc]
    ops["size"] = nbytes
    if fp_kind != "q":
        ops["is_double"] = fp_kind == "d"
    return Decoded("ldr", ops, "ldr %s, %s" % (vreg(rt, fp_kind), _off(imm19)))


def _ldst_exclusive(w: int) -> Optional[Decoded]:
    # size 001000 o2 L o1 Rs o0 Rt2 Rn Rt
    size = _bits(w, 31, 30)
    o2, l_bit, o1 = _bit(w, 23), _bit(w, 22), _bit(w, 21)
    rs, o0, rt2 = _bits(w, 20, 16), _bit(w, 15), _bits(w, 14, 10)
    rn, rt = _bits(w, 9, 5), _bits(w, 4, 0)
    if o1 or rt2 != 31:
        return None  # exclusive pair / compare-and-swap forms are not decoded
    if o2 == 0:
        if l_bit == 0:
            mnem = "stlxr" if o0 else "stxr"
        else:
            if rs != 31:
                return None
            mnem = "ldaxr" if o0 else "ldxr"
    else:
        if rs != 31:
            return None
        if l_bit == 0:
            mnem = "stlr" if o0 else "stllr"
        else:
            mnem = "ldar" if o0 else "ldlar"
    nbytes = 1 << size
    is64 = size == 3
    full = mnem + ("b", "h", "", "")[size]
    ops: Dict[str, Any] = {"rt": rt, "rn": rn, "size": nbytes, "is64": is64}
    base = xreg(rn, True, sp=True)
    if mnem in ("stlxr", "stxr"):
        ops["rs"] = rs
        text = "%s %s, %s, [%s]" % (full, xreg(rs, False), xreg(rt, is64), base)
    else:
        text = "%s %s, [%s]" % (full, xreg(rt, is64), base)
    return Decoded(full, ops, text)


def _ldst(w: int) -> Optional[Decoded]:
    sub = _bits(w, 29, 28)
    if sub == 0:
        # op2 (24:23) = 00 -> load/store exclusive register, 01 -> load/store ordered (o2 = bit 23)
        if _bit(w, 26) == 0 and _bit(w, 24) == 0:
            return _ldst_exclusive(w)
        return None  # Advanced SIMD structure loads/stores, memory tags, LDAPR/STLUR
    if sub == 1:
        if _bit(w, 24) == 0:
            return _ldr_literal(w)
        return None
    if sub == 2:
        return _ldst_pair(w)
    if _bit(w, 24) == 1:
        return _ldst_unsigned(w)
    op4 = _bits(w, 11, 10)
    if _bit(w, 21) == 0:
        if op4 == 0:
            return _ldst_imm9(w, "unscaled")
        if op4 == 1:
            return _ldst_imm9(w, "post")
        if op4 == 3:
            return _ldst_imm9(w, "pre")
        return None  # unprivileged (ldtr/sttr)
    if op4 == 2:
        return _ldst_regoff(w)
    return None  # atomic memory operations / PAC loads


# ----------------------------------------------------------------------------------------
# Data processing -- register   (bits 28:25 = x101)
# ----------------------------------------------------------------------------------------

_SHIFT_TYPES: Tuple[str, ...] = ("LSL", "LSR", "ASR", "ROR")
_EXTEND_TYPES: Tuple[str, ...] = ("UXTB", "UXTH", "UXTW", "UXTX", "SXTB", "SXTH", "SXTW", "SXTX")


def _extend_suffix(ext: str, imm3: int, is64: bool, rd: int, rn: int, s: int) -> str:
    """Render the ``<extend> {#<amount>}`` operand of add/sub (extended register).

    Arm ARM, ADD/ADDS/SUB/SUBS (extended register), ``<extend>`` operand: the 64-bit
    variant names option 011 "LSL|UXTX" and the 32-bit variant names option 010
    "LSL|UXTW".  "If Rd or Rn is '11111' (SP) and option is that value then LSL is
    preferred, but may be omitted when imm3 is '000'.  In all other cases <extend> is
    required and must be UXTX/UXTW".  For the flag-setting forms Rd = 31 is ZR, not SP,
    so only Rn selects the LSL spelling there.
    """
    lsl_option = "UXTX" if is64 else "UXTW"
    sp_involved = rn == 31 or (s == 0 and rd == 31)
    if ext == lsl_option and sp_involved:
        return ", lsl #%d" % imm3 if imm3 else ""
    return ", %s%s" % (ext.lower(), " #%d" % imm3 if imm3 else "")
_DP2_NAMES: Dict[int, str] = {2: "udiv", 3: "sdiv", 8: "lslv", 9: "lsrv", 10: "asrv", 11: "rorv"}
_DP3_NAMES: Dict[Tuple[int, int], str] = {
    (0, 0): "madd", (0, 1): "msub", (1, 0): "smaddl", (1, 1): "smsubl", (2, 0): "smulh",
    (5, 0): "umaddl", (5, 1): "umsubl", (6, 0): "umulh",
}


def _dp_reg(w: int) -> Optional[Decoded]:
    sf = _bit(w, 31)
    is64 = sf == 1
    op0 = _bit(w, 30)
    op1 = _bit(w, 28)
    op2 = _bits(w, 24, 21)
    op3 = _bits(w, 15, 10)
    rd, rn, rm = _bits(w, 4, 0), _bits(w, 9, 5), _bits(w, 20, 16)

    if op1 == 0:
        if op2 & 0b1000 == 0:
            # Logical (shifted register): sf opc 01010 shift N Rm imm6 Rn Rd
            opc = _bits(w, 30, 29)
            shift = _bits(w, 23, 22)
            n = _bit(w, 21)
            imm6 = _bits(w, 15, 10)
            if not is64 and imm6 >= 32:
                return None
            mnem = (("and", "bic"), ("orr", "orn"), ("eor", "eon"), ("ands", "bics"))[opc][n]
            stype = _SHIFT_TYPES[shift]
            text = "%s %s, %s, %s%s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64),
                                        _shift_suffix(stype, imm6))
            return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "shift_type": stype,
                                  "amount": imm6, "is64": is64}, text)
        op = _bit(w, 30)
        s = _bit(w, 29)
        mnem = ("add", "adds", "sub", "subs")[op * 2 + s]
        if op2 & 1 == 0:
            # Add/subtract (shifted register): sf op S 01011 shift 0 Rm imm6 Rn Rd
            shift = _bits(w, 23, 22)
            imm6 = _bits(w, 15, 10)
            if shift == 3 or (not is64 and imm6 >= 32):
                return None
            stype = _SHIFT_TYPES[shift]
            text = "%s %s, %s, %s%s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64),
                                        _shift_suffix(stype, imm6))
            return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "shift_type": stype,
                                  "amount": imm6, "is64": is64}, text)
        # Add/subtract (extended register): sf op S 01011 opt 1 Rm option imm3 Rn Rd
        opt = _bits(w, 23, 22)
        option = _bits(w, 15, 13)
        imm3 = _bits(w, 12, 10)
        if opt != 0 or imm3 > 4:
            return None
        ext = _EXTEND_TYPES[option]
        rm_is64 = is64 and option in (3, 7)
        text = "%s %s, %s, %s%s" % (mnem, xreg(rd, is64, sp=(s == 0)), xreg(rn, is64, sp=True),
                                    xreg(rm, rm_is64), _extend_suffix(ext, imm3, is64, rd, rn, s))
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "extend": ext, "amount": imm3,
                              "is64": is64}, text)

    if op2 == 0b0110:
        if _bit(w, 29):
            return None
        if op0 == 0:
            # Data-processing (2 source): sf 0 S 11010110 Rm opcode Rn Rd
            mnem = _DP2_NAMES.get(op3)
            if mnem is None:
                return None
            return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "is64": is64},
                           "%s %s, %s, %s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64)))
        # Data-processing (1 source): sf 1 S 11010110 opcode2 opcode Rn Rd
        if _bits(w, 20, 16) != 0:
            return None
        if op3 == 0:
            mnem = "rbit"
        elif op3 == 1:
            mnem = "rev16"
        elif op3 == 2:
            mnem = "rev32" if is64 else "rev"
        elif op3 == 3:
            if not is64:
                return None
            mnem = "rev"
        elif op3 == 4:
            mnem = "clz"
        elif op3 == 5:
            mnem = "cls"
        else:
            return None
        return Decoded(mnem, {"rd": rd, "rn": rn, "is64": is64},
                       "%s %s, %s" % (mnem, xreg(rd, is64), xreg(rn, is64)))

    if op2 == 0 and op3 == 0:
        # Add/subtract (with carry): sf op S 11010000 Rm 000000 Rn Rd
        mnem = ("adc", "adcs", "sbc", "sbcs")[_bit(w, 30) * 2 + _bit(w, 29)]
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "is64": is64},
                       "%s %s, %s, %s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64)))

    if op2 == 0b0010:
        # Conditional compare: sf op 1 11010010 Rm|imm5 cond imm(11) 0 Rn 0 nzcv
        if _bit(w, 29) != 1 or _bit(w, 10) or _bit(w, 4):
            return None
        mnem = "ccmp" if _bit(w, 30) else "ccmn"
        cond = _bits(w, 15, 12)
        nzcv = _bits(w, 3, 0)
        if _bit(w, 11):
            imm5 = _bits(w, 20, 16)
            return Decoded(mnem, {"rn": rn, "imm": imm5, "nzcv": nzcv, "cond": cond, "is64": is64},
                           "%s %s, #%d, #%d, %s" % (mnem, xreg(rn, is64), imm5, nzcv, COND_NAMES[cond]))
        return Decoded(mnem, {"rn": rn, "rm": rm, "nzcv": nzcv, "cond": cond, "is64": is64},
                       "%s %s, %s, #%d, %s" % (mnem, xreg(rn, is64), xreg(rm, is64), nzcv,
                                               COND_NAMES[cond]))

    if op2 == 0b0100:
        # Conditional select: sf op S 11010100 Rm cond op2 Rn Rd
        o2 = _bits(w, 11, 10)
        if _bit(w, 29) or o2 > 1:
            return None
        mnem = (("csel", "csinc"), ("csinv", "csneg"))[_bit(w, 30)][o2]
        cond = _bits(w, 15, 12)
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "cond": cond, "is64": is64},
                       "%s %s, %s, %s, %s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64),
                                              COND_NAMES[cond]))

    if op2 & 0b1000:
        # Data-processing (3 source): sf op54 11011 op31 Rm o0 Ra Rn Rd
        if _bits(w, 30, 29) != 0:
            return None
        op31 = _bits(w, 23, 21)
        o0 = _bit(w, 15)
        ra = _bits(w, 14, 10)
        mnem = _DP3_NAMES.get((op31, o0))
        if mnem is None:
            return None
        if mnem in ("madd", "msub"):
            text = "%s %s, %s, %s, %s" % (mnem, xreg(rd, is64), xreg(rn, is64), xreg(rm, is64),
                                          xreg(ra, is64))
            return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "ra": ra, "is64": is64}, text)
        if not is64:
            return None
        if mnem in ("smulh", "umulh"):
            if ra != 31:
                return None
            return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "is64": True},
                           "%s %s, %s, %s" % (mnem, xreg(rd, True), xreg(rn, True), xreg(rm, True)))
        text = "%s %s, %s, %s, %s" % (mnem, xreg(rd, True), xreg(rn, False), xreg(rm, False),
                                      xreg(ra, True))
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "ra": ra, "is64": True}, text)

    return None


# ----------------------------------------------------------------------------------------
# Data processing -- scalar floating-point   (bits 28:25 = x111, bits 30:29 = 00)
# ----------------------------------------------------------------------------------------

_FP_2SRC: Dict[int, str] = {
    0: "fmul", 1: "fdiv", 2: "fadd", 3: "fsub", 4: "fmax", 5: "fmin", 6: "fmaxnm",
    7: "fminnm", 8: "fnmul",
}
_FP_1SRC: Dict[int, str] = {
    0: "fmov", 1: "fabs", 2: "fneg", 3: "fsqrt", 8: "frintn", 9: "frintp", 10: "frintm",
    11: "frintz", 12: "frinta", 14: "frintx", 15: "frinti",
}
_FP_INT_CVT: Dict[Tuple[int, int], str] = {
    (0, 0): "fcvtns", (0, 1): "fcvtnu", (0, 2): "scvtf", (0, 3): "ucvtf", (0, 4): "fcvtas",
    (0, 5): "fcvtau", (0, 6): "fmov", (0, 7): "fmov", (1, 0): "fcvtps", (1, 1): "fcvtpu",
    (2, 0): "fcvtms", (2, 1): "fcvtmu", (3, 0): "fcvtzs", (3, 1): "fcvtzu",
}
_FP_TYPE_LETTERS: Dict[int, str] = {0: "s", 1: "d", 3: "h"}


def _fp(w: int) -> Optional[Decoded]:
    if _bit(w, 30) != 0 or _bit(w, 29) != 0:
        return None  # Advanced SIMD -- not decoded
    sf = _bit(w, 31)
    is64 = sf == 1
    ptype = _bits(w, 23, 22)
    rd, rn, rm = _bits(w, 4, 0), _bits(w, 9, 5), _bits(w, 20, 16)

    if _bits(w, 28, 24) == 0b11111:
        # FP data-processing (3 source): M 0 S 11111 ptype o1 Rm o0 Ra Rn Rd
        if sf or ptype not in (0, 1):
            return None
        is_double = ptype == 1
        mnem = (("fmadd", "fmsub"), ("fnmadd", "fnmsub"))[_bit(w, 21)][_bit(w, 15)]
        ra = _bits(w, 14, 10)
        text = "%s %s, %s, %s, %s" % (mnem, freg(rd, is_double), freg(rn, is_double),
                                      freg(rm, is_double), freg(ra, is_double))
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "ra": ra, "is_double": is_double}, text)

    if _bits(w, 28, 24) != 0b11110 or ptype not in (0, 1):
        return None  # (half precision and reserved types are not decoded)
    is_double = ptype == 1

    if _bit(w, 21) == 0:
        # Conversion between FP and fixed-point: sf 0 0 11110 ptype 0 rmode opcode scale Rn Rd
        key = (_bits(w, 20, 19), _bits(w, 18, 16))
        fbits = 64 - _bits(w, 15, 10)
        if key not in ((0, 2), (0, 3), (3, 0), (3, 1)) or (not is64 and fbits > 32):
            return None
        mnem = _FP_INT_CVT[key]
        ops = {"rd": rd, "rn": rn, "is_double": is_double, "is64": is64, "fbits": fbits}
        if key[0] == 0:  # integer -> FP
            text = "%s %s, %s, #%d" % (mnem, freg(rd, is_double), xreg(rn, is64), fbits)
        else:
            text = "%s %s, %s, #%d" % (mnem, xreg(rd, is64), freg(rn, is_double), fbits)
        return Decoded(mnem, ops, text)

    low6 = _bits(w, 15, 10)
    if low6 == 0:
        # Conversion between FP and integer: sf 0 0 11110 ptype 1 rmode opcode 000000 Rn Rd
        rmode, opcode = _bits(w, 20, 19), _bits(w, 18, 16)
        mnem = _FP_INT_CVT.get((rmode, opcode))
        if mnem is None:
            return None
        if opcode == 6:  # FMOV X/W <- D/S
            if is64 != is_double:
                return None
            return Decoded("fmov", {"rd": rd, "rn": rn, "is_double": is_double, "is64": is64,
                                    "form": "to_gp"},
                           "fmov %s, %s" % (xreg(rd, is64), freg(rn, is_double)))
        if opcode == 7:  # FMOV D/S <- X/W
            if is64 != is_double:
                return None
            return Decoded("fmov", {"rd": rd, "rn": rn, "is_double": is_double, "is64": is64,
                                    "form": "from_gp"},
                           "fmov %s, %s" % (freg(rd, is_double), xreg(rn, is64)))
        if mnem in ("scvtf", "ucvtf"):
            return Decoded(mnem, {"rd": rd, "rn": rn, "is_double": is_double, "is64": is64},
                           "%s %s, %s" % (mnem, freg(rd, is_double), xreg(rn, is64)))
        return Decoded(mnem, {"rd": rd, "rn": rn, "is64": is64, "is_double": is_double},
                       "%s %s, %s" % (mnem, xreg(rd, is64), freg(rn, is_double)))

    if sf:
        return None  # all remaining classes have M == 0

    if low6 & 0b111 == 0b100 and _bits(w, 9, 5) == 0:
        # FP immediate: M 0 S 11110 ptype 1 imm8 100 00000 Rd
        imm8 = _bits(w, 20, 13)
        value = decode_fp_imm8(imm8)
        return Decoded("fmov", {"rd": rd, "is_double": is_double, "value": value, "imm8": imm8,
                                "form": "imm"},
                       "fmov %s, %s" % (freg(rd, is_double), _fp_imm_text(value)))

    if low6 & 0b1111 == 0b1000 and _bits(w, 15, 14) == 0:
        # FP compare: M 0 S 11110 ptype 1 Rm op 1000 Rn opcode2
        opcode2 = _bits(w, 4, 0)
        if opcode2 & 0b111:
            return None
        mnem = "fcmpe" if opcode2 & 0x10 else "fcmp"
        if opcode2 & 0x8:
            if rm != 0:
                return None
            return Decoded(mnem, {"rn": rn, "is_double": is_double, "zero": True},
                           "%s %s, #0.0" % (mnem, freg(rn, is_double)))
        return Decoded(mnem, {"rn": rn, "rm": rm, "is_double": is_double, "zero": False},
                       "%s %s, %s" % (mnem, freg(rn, is_double), freg(rm, is_double)))

    if low6 & 0b11111 == 0b10000:
        # FP data-processing (1 source): M 0 S 11110 ptype 1 opcode 10000 Rn Rd
        opcode = _bits(w, 20, 15)
        if opcode in (4, 5, 7):
            dst = _FP_TYPE_LETTERS[opcode & 3]
            src = "d" if is_double else "s"
            if dst == src:
                return None
            return Decoded("fcvt", {"rd": rd, "rn": rn, "src_type": src, "dst_type": dst},
                           "fcvt %s, %s" % (vreg(rd, dst), vreg(rn, src)))
        mnem = _FP_1SRC.get(opcode)
        if mnem is None:
            return None
        ops: Dict[str, Any] = {"rd": rd, "rn": rn, "is_double": is_double}
        if mnem == "fmov":
            ops["form"] = "reg"
        return Decoded(mnem, ops, "%s %s, %s" % (mnem, freg(rd, is_double), freg(rn, is_double)))

    if low6 & 0b11 == 0b10:
        # FP data-processing (2 source): M 0 S 11110 ptype 1 Rm opcode 10 Rn Rd
        mnem = _FP_2SRC.get(_bits(w, 15, 12))
        if mnem is None:
            return None
        return Decoded(mnem, {"rd": rd, "rn": rn, "rm": rm, "is_double": is_double},
                       "%s %s, %s, %s" % (mnem, freg(rd, is_double), freg(rn, is_double),
                                          freg(rm, is_double)))

    cond = _bits(w, 15, 12)
    if low6 & 0b11 == 0b01:
        # FP conditional compare: M 0 S 11110 ptype 1 Rm cond 01 Rn op nzcv
        mnem = "fccmpe" if _bit(w, 4) else "fccmp"
        nzcv = _bits(w, 3, 0)
        return Decoded(mnem, {"rn": rn, "rm": rm, "nzcv": nzcv, "cond": cond, "is_double": is_double},
                       "%s %s, %s, #%d, %s" % (mnem, freg(rn, is_double), freg(rm, is_double), nzcv,
                                               COND_NAMES[cond]))

    if low6 & 0b11 == 0b11:
        # FP conditional select: M 0 S 11110 ptype 1 Rm cond 11 Rn Rd
        return Decoded("fcsel", {"rd": rd, "rn": rn, "rm": rm, "cond": cond, "is_double": is_double},
                       "fcsel %s, %s, %s, %s" % (freg(rd, is_double), freg(rn, is_double),
                                                 freg(rm, is_double), COND_NAMES[cond]))
    # Arm ARM "Data Processing -- Scalar Floating-Point" op3 (bits 15:10) classification:
    # xxxx11 select, xxxx10 2-source, xxxx01 conditional compare, xxx100 immediate (imm5 == 0),
    # xx1000 compare (op == 00), x10000 1-source, 000000 int conversion.  Everything else --
    # an immediate with imm5 != 0, a compare with op != 00, x00000 / 1x0000 -- is unallocated.
    return None


# ----------------------------------------------------------------------------------------
# Top-level dispatch
# ----------------------------------------------------------------------------------------

def decode(word: int) -> Decoded:
    """Decode one 32-bit A64 instruction word.  Unknown/unsupported words -> 'unknown'."""
    if isinstance(word, bool) or not isinstance(word, int):
        raise TypeError("instruction word must be an int, got %r" % (word,))
    if not 0 <= word <= 0xFFFFFFFF:
        raise ValueError("instruction word out of range: %#x" % word)
    op0 = _bits(word, 28, 25)
    result: Optional[Decoded] = None
    if op0 & 0b1110 == 0b1000:
        result = _dp_imm(word)
    elif op0 & 0b1110 == 0b1010:
        result = _branch_sys(word)
    elif op0 & 0b0101 == 0b0100:
        result = _ldst(word)
    elif op0 & 0b0111 == 0b0101:
        result = _dp_reg(word)
    elif op0 & 0b0111 == 0b0111:
        result = _fp(word)
    if result is None:
        return Decoded("unknown", {}, ".inst 0x%08x" % word, word)
    result.word = word
    return result


# ----------------------------------------------------------------------------------------
# Preferred aliases
# ----------------------------------------------------------------------------------------

def _ubfm_alias(o: Dict[str, Any], is64: bool) -> str:
    regsize = 64 if is64 else 32
    rd, rn, immr, imms = xreg(o["rd"], is64), xreg(o["rn"], is64), o["immr"], o["imms"]
    if imms == regsize - 1:
        return "lsr %s, %s, #%d" % (rd, rn, immr)
    if imms + 1 == immr:
        return "lsl %s, %s, #%d" % (rd, rn, regsize - 1 - imms)
    if not is64 and immr == 0 and imms == 7:
        return "uxtb %s, %s" % (rd, rn)
    if not is64 and immr == 0 and imms == 15:
        return "uxth %s, %s" % (rd, rn)
    if imms < immr:
        return "ubfiz %s, %s, #%d, #%d" % (rd, rn, regsize - immr, imms + 1)
    return "ubfx %s, %s, #%d, #%d" % (rd, rn, immr, imms - immr + 1)


def _sbfm_alias(o: Dict[str, Any], is64: bool) -> str:
    regsize = 64 if is64 else 32
    rd, rn, immr, imms = xreg(o["rd"], is64), xreg(o["rn"], is64), o["immr"], o["imms"]
    wn = xreg(o["rn"], False)
    if imms == regsize - 1:
        return "asr %s, %s, #%d" % (rd, rn, immr)
    if immr == 0 and imms == 7:
        return "sxtb %s, %s" % (rd, wn)
    if immr == 0 and imms == 15:
        return "sxth %s, %s" % (rd, wn)
    if is64 and immr == 0 and imms == 31:
        return "sxtw %s, %s" % (rd, wn)
    if imms < immr:
        return "sbfiz %s, %s, #%d, #%d" % (rd, rn, regsize - immr, imms + 1)
    return "sbfx %s, %s, #%d, #%d" % (rd, rn, immr, imms - immr + 1)


def _bfm_alias(o: Dict[str, Any], is64: bool) -> str:
    regsize = 64 if is64 else 32
    rd, rn, immr, imms = xreg(o["rd"], is64), xreg(o["rn"], is64), o["immr"], o["imms"]
    if imms < immr:
        if o["rn"] == 31:
            return "bfc %s, #%d, #%d" % (rd, regsize - immr, imms + 1)
        return "bfi %s, %s, #%d, #%d" % (rd, rn, regsize - immr, imms + 1)
    return "bfxil %s, %s, #%d, #%d" % (rd, rn, immr, imms - immr + 1)


_MUL_ALIASES: Dict[str, str] = {
    "madd": "mul", "msub": "mneg", "smaddl": "smull", "smsubl": "smnegl",
    "umaddl": "umull", "umsubl": "umnegl",
}


def alias(d: Decoded) -> str:
    """Render ``d`` using the preferred A64 alias when one applies, else ``d.text``."""
    m = d.mnemonic
    o = d.operands
    is64 = bool(o.get("is64", True))

    if m in ("add", "adds", "sub", "subs"):
        cmp_name = "cmn" if m == "adds" else "cmp"
        if "imm12" in o:
            # Arm ARM, ADD (immediate), alias table: MOV (to/from SP) is preferred when
            # "sh == '0' && imm12 == '000000000000' && (Rd == '11111' || Rn == '11111')".
            # The shift bit is part of the condition even though "#0, lsl #12" is still zero.
            if m == "add" and o["imm12"] == 0 and not o["shift12"] and (o["rd"] == 31 or o["rn"] == 31):
                return "mov %s, %s" % (xreg(o["rd"], is64, sp=True), xreg(o["rn"], is64, sp=True))
            if m in ("adds", "subs") and o["rd"] == 31:
                return "%s %s, #%d%s" % (cmp_name, xreg(o["rn"], is64, sp=True), o["imm12"],
                                         ", lsl #12" if o["shift12"] else "")
        elif "shift_type" in o:
            sh = _shift_suffix(o["shift_type"], o["amount"])
            if m in ("adds", "subs") and o["rd"] == 31:
                return "%s %s, %s%s" % (cmp_name, xreg(o["rn"], is64), xreg(o["rm"], is64), sh)
            if m in ("sub", "subs") and o["rn"] == 31:
                return "%s %s, %s%s" % ("neg" if m == "sub" else "negs", xreg(o["rd"], is64),
                                        xreg(o["rm"], is64), sh)
        elif "extend" in o:
            if m in ("adds", "subs") and o["rd"] == 31:
                rm_is64 = is64 and o["extend"] in ("UXTX", "SXTX")
                return "%s %s, %s%s" % (cmp_name, xreg(o["rn"], is64, sp=True), xreg(o["rm"], rm_is64),
                                        _extend_suffix(o["extend"], o["amount"], is64, o["rd"], o["rn"], 1))
    elif m == "ands" and o["rd"] == 31:
        if "value" in o:
            return "tst %s, %s" % (xreg(o["rn"], is64), _hex(o["value"]))
        return "tst %s, %s%s" % (xreg(o["rn"], is64), xreg(o["rm"], is64),
                                 _shift_suffix(o["shift_type"], o["amount"]))
    elif m == "orr" and o["rn"] == 31:
        if "value" in o:
            # Arm ARM, ORR (immediate), alias table: MOV (bitmask immediate) is preferred
            # when "Rn == '11111' && ! MoveWidePreferred(sf, N, imms, immr)".
            if move_wide_preferred(o["value"], is64):
                return d.text
            return "mov %s, %s" % (xreg(o["rd"], is64, sp=True), _hex(o["value"]))
        if o["shift_type"] == "LSL" and o["amount"] == 0:
            return "mov %s, %s" % (xreg(o["rd"], is64), xreg(o["rm"], is64))
    elif m == "orn" and "shift_type" in o and o["rn"] == 31:
        return "mvn %s, %s%s" % (xreg(o["rd"], is64), xreg(o["rm"], is64),
                                 _shift_suffix(o["shift_type"], o["amount"]))
    elif m == "movz":
        if not (o["imm16"] == 0 and o["shift"] != 0):
            return "mov %s, %s" % (xreg(o["rd"], is64), _hex(o["imm16"] << o["shift"]))
    elif m == "movn":
        if not (o["imm16"] == 0 and o["shift"] != 0) and not (not is64 and o["imm16"] == 0xFFFF):
            mask = (1 << (64 if is64 else 32)) - 1
            return "mov %s, %s" % (xreg(o["rd"], is64), _hex((~(o["imm16"] << o["shift"])) & mask))
    elif m == "ubfm":
        return _ubfm_alias(o, is64)
    elif m == "sbfm":
        return _sbfm_alias(o, is64)
    elif m == "bfm":
        return _bfm_alias(o, is64)
    elif m in ("csinc", "csinv", "csneg"):
        if o["rn"] == o["rm"] and o["cond"] < 14:
            inv = COND_NAMES[o["cond"] ^ 1]
            rd = xreg(o["rd"], is64)
            if m == "csneg":
                return "cneg %s, %s, %s" % (rd, xreg(o["rn"], is64), inv)
            if o["rn"] == 31:
                return "%s %s, %s" % ("cset" if m == "csinc" else "csetm", rd, inv)
            return "%s %s, %s, %s" % ("cinc" if m == "csinc" else "cinv", rd, xreg(o["rn"], is64), inv)
    elif m in _MUL_ALIASES and o["ra"] == 31:
        src64 = is64 and m in ("madd", "msub")
        return "%s %s, %s, %s" % (_MUL_ALIASES[m], xreg(o["rd"], is64), xreg(o["rn"], src64),
                                  xreg(o["rm"], src64))
    elif m in ("lslv", "lsrv", "asrv", "rorv"):
        return "%s %s, %s, %s" % (m[:-1], xreg(o["rd"], is64), xreg(o["rn"], is64), xreg(o["rm"], is64))
    elif m == "extr" and o["rn"] == o["rm"]:
        return "ror %s, %s, #%d" % (xreg(o["rd"], is64), xreg(o["rn"], is64), o["lsb"])
    elif m in ("sbc", "sbcs") and o["rn"] == 31:
        return "%s %s, %s" % ("ngc" if m == "sbc" else "ngcs", xreg(o["rd"], is64), xreg(o["rm"], is64))
    return d.text


def disasm(word: int) -> str:
    """Alias-preferring disassembly of one instruction word."""
    return alias(decode(word))


def _exclusive_names() -> Tuple[str, ...]:
    names = []
    for base in ("stlxr", "stxr", "ldaxr", "ldxr", "stlr", "stllr", "ldar", "ldlar"):
        for suffix in ("", "b", "h"):
            names.append(base + suffix)
    return tuple(names)


SUPPORTED_MNEMONICS: Tuple[str, ...] = tuple(sorted(set(
    # data processing -- immediate
    ("adr", "adrp", "add", "adds", "sub", "subs", "and", "orr", "eor", "ands", "movn", "movz",
     "movk", "sbfm", "bfm", "ubfm", "extr")
    # branches / exceptions / system
    + ("b.cond", "b", "bl", "br", "blr", "ret", "eret", "drps", "cbz", "cbnz", "tbz", "tbnz",
       "svc", "hvc", "smc", "brk", "hlt", "dcps1", "dcps2", "dcps3", "mrs", "msr",
       "sys", "sysl",
       "nop", "yield", "wfe", "wfi", "sev", "sevl", "esb", "csdb", "xpaclri", "hint",
       "paciaz", "autiaz", "paciasp", "autiasp", "pacibz", "autibz", "pacibsp", "autibsp",
       "psb csync", "tsb csync", "clrex", "dsb", "dmb", "isb")
    # loads / stores
    + ("ldr", "str", "ldrb", "strb", "ldrh", "strh", "ldrsb", "ldrsh", "ldrsw", "prfm",
       "ldur", "stur", "ldurb", "sturb", "ldurh", "sturh", "ldursb", "ldursh", "ldursw", "prfum",
       "ldp", "stp", "ldpsw", "ldnp", "stnp")
    + _exclusive_names()
    # data processing -- register
    + ("bic", "orn", "eon", "bics", "udiv", "sdiv", "lslv", "lsrv", "asrv", "rorv",
       "rbit", "rev16", "rev", "rev32", "clz", "cls", "adc", "adcs", "sbc", "sbcs",
       "ccmp", "ccmn", "csel", "csinc", "csinv", "csneg",
       "madd", "msub", "smaddl", "smsubl", "smulh", "umaddl", "umsubl", "umulh")
    # scalar floating point
    + ("fmadd", "fmsub", "fnmadd", "fnmsub", "scvtf", "ucvtf", "fcvtzs", "fcvtzu", "fcvtns",
       "fcvtnu", "fcvtas", "fcvtau", "fcvtps", "fcvtpu", "fcvtms", "fcvtmu", "fmov", "fcmp",
       "fcmpe", "fcvt", "fabs", "fneg", "fsqrt", "frintn", "frintp", "frintm", "frintz", "frinta",
       "frintx", "frinti", "fmul", "fdiv", "fadd", "fsub", "fmax", "fmin", "fmaxnm", "fminnm",
       "fnmul", "fccmp", "fccmpe", "fcsel")
    + ("unknown",)
)))


if __name__ == "__main__":  # pragma: no cover - tiny CLI: python arm64_decoder.py 0xD65F03C0 ...
    import sys

    for arg in sys.argv[1:]:
        dec = decode(int(arg, 0))
        print("%08x  %-32s %-10s %s" % (dec.word, alias(dec), dec.mnemonic, dec.operands))
