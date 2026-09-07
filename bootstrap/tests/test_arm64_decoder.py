"""Tests for the independent AArch64 decoder (tests/arm64_decoder.py).

Every expected word below was derived by hand from the Arm ARM encoding diagrams; the
decoder must reproduce mnemonic, semantic operands, canonical text and preferred alias.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from arm64_decoder import (  # noqa: E402
    COND_NAMES, SUPPORTED_MNEMONICS, Decoded, alias, decode, decode_fp_imm8,
    decode_logical_imm, disasm,
)

# (word, mnemonic, operand subset, canonical text, alias text or None when identical to text)
Case = Tuple[int, str, Dict[str, Any], str, Optional[str]]

CASES: List[Case] = [
    # ---- immediates / moves -------------------------------------------------------------
    (0xD2800020, "movz", {"rd": 0, "imm16": 1, "shift": 0, "is64": True}, "movz x0, #0x1", "mov x0, #0x1"),
    (0x529FFFE0, "movz", {"rd": 0, "imm16": 0xFFFF, "shift": 0, "is64": False}, "movz w0, #0xffff", "mov w0, #0xffff"),
    (0xD2E24680, "movz", {"rd": 0, "imm16": 0x1234, "shift": 48, "is64": True}, "movz x0, #0x1234, lsl #48", "mov x0, #0x1234000000000000"),
    (0x528000A0, "movz", {"rd": 0, "imm16": 5, "shift": 0, "is64": False}, "movz w0, #0x5", "mov w0, #0x5"),
    (0xD2A00000, "movz", {"rd": 0, "imm16": 0, "shift": 16, "is64": True}, "movz x0, #0x0, lsl #16", None),
    (0x92800000, "movn", {"rd": 0, "imm16": 0, "shift": 0, "is64": True}, "movn x0, #0x0", "mov x0, #0xffffffffffffffff"),
    (0x129FFFE0, "movn", {"rd": 0, "imm16": 0xFFFF, "shift": 0, "is64": False}, "movn w0, #0xffff", None),
    (0xF2A24680, "movk", {"rd": 0, "imm16": 0x1234, "shift": 16, "is64": True}, "movk x0, #0x1234, lsl #16", None),
    (0x72BFFFE0, "movk", {"rd": 0, "imm16": 0xFFFF, "shift": 16, "is64": False}, "movk w0, #0xffff, lsl #16", None),
    # ---- arithmetic immediate -----------------------------------------------------------
    (0xD10043FF, "sub", {"rd": 31, "rn": 31, "imm": 16, "imm12": 16, "shift12": False, "is64": True}, "sub sp, sp, #16", None),
    (0x917FFC20, "add", {"rd": 0, "rn": 1, "imm": 4095 << 12, "imm12": 4095, "shift12": True, "is64": True}, "add x0, x1, #4095, lsl #12", None),
    (0x31000420, "adds", {"rd": 0, "rn": 1, "imm": 1, "shift12": False, "is64": False}, "adds w0, w1, #1", None),
    (0x51048C20, "sub", {"rd": 0, "rn": 1, "imm": 0x123, "is64": False}, "sub w0, w1, #291", None),
    (0xF100001F, "subs", {"rd": 31, "rn": 0, "imm": 0, "is64": True}, "subs xzr, x0, #0", "cmp x0, #0"),
    (0xB140043F, "adds", {"rd": 31, "rn": 1, "imm": 1 << 12, "shift12": True, "is64": True}, "adds xzr, x1, #1, lsl #12", "cmn x1, #1, lsl #12"),
    (0x910003E0, "add", {"rd": 0, "rn": 31, "imm": 0, "is64": True}, "add x0, sp, #0", "mov x0, sp"),
    (0x9100001F, "add", {"rd": 31, "rn": 0, "imm": 0, "is64": True}, "add sp, x0, #0", "mov sp, x0"),
    # ---- arithmetic / logical register ----------------------------------------------------
    (0x8B020020, "add", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 0, "is64": True}, "add x0, x1, x2", None),
    (0x8B020C20, "add", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 3, "is64": True}, "add x0, x1, x2, lsl #3", None),
    (0xCB821020, "sub", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "ASR", "amount": 4, "is64": True}, "sub x0, x1, x2, asr #4", None),
    (0x0B421420, "add", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSR", "amount": 5, "is64": False}, "add w0, w1, w2, lsr #5", None),
    (0xEB020020, "subs", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 0, "is64": True}, "subs x0, x1, x2", None),
    (0xEB02003F, "subs", {"rd": 31, "rn": 1, "rm": 2, "is64": True}, "subs xzr, x1, x2", "cmp x1, x2"),
    (0xAB02003F, "adds", {"rd": 31, "rn": 1, "rm": 2, "is64": True}, "adds xzr, x1, x2", "cmn x1, x2"),
    (0xCB0103E0, "sub", {"rd": 0, "rn": 31, "rm": 1, "is64": True}, "sub x0, xzr, x1", "neg x0, x1"),
    (0x8B224820, "add", {"rd": 0, "rn": 1, "rm": 2, "extend": "UXTW", "amount": 2, "is64": True}, "add x0, x1, w2, uxtw #2", None),
    (0x0A020020, "and", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 0, "is64": False}, "and w0, w1, w2", None),
    (0x8AC2FC20, "and", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "ROR", "amount": 63, "is64": True}, "and x0, x1, x2, ror #63", None),
    (0xAA0103E0, "orr", {"rd": 0, "rn": 31, "rm": 1, "shift_type": "LSL", "amount": 0, "is64": True}, "orr x0, xzr, x1", "mov x0, x1"),
    (0xAA020C20, "orr", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 3, "is64": True}, "orr x0, x1, x2, lsl #3", None),
    (0xAA2103E0, "orn", {"rd": 0, "rn": 31, "rm": 1, "is64": True}, "orn x0, xzr, x1", "mvn x0, x1"),
    (0xCA020020, "eor", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "eor x0, x1, x2", None),
    (0xEA02003F, "ands", {"rd": 31, "rn": 1, "rm": 2, "is64": True}, "ands xzr, x1, x2", "tst x1, x2"),
    (0xEA020020, "ands", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "ands x0, x1, x2", None),
    (0x8A220020, "bic", {"rd": 0, "rn": 1, "rm": 2, "shift_type": "LSL", "amount": 0, "is64": True}, "bic x0, x1, x2", None),
    (0x9A020020, "adc", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "adc x0, x1, x2", None),
    # ---- logical immediate ------------------------------------------------------------------
    (0x92401C20, "and", {"rd": 0, "rn": 1, "value": 0xFF, "N": 1, "immr": 0, "imms": 7, "is64": True}, "and x0, x1, #0xff", None),
    (0xB2403C20, "orr", {"rd": 0, "rn": 1, "value": 0xFFFF, "is64": True}, "orr x0, x1, #0xffff", None),
    (0x12000020, "and", {"rd": 0, "rn": 1, "value": 1, "N": 0, "immr": 0, "imms": 0, "is64": False}, "and w0, w1, #0x1", None),
    (0xF2401C1F, "ands", {"rd": 31, "rn": 0, "value": 0xFF, "is64": True}, "ands xzr, x0, #0xff", "tst x0, #0xff"),
    (0xD200F020, "eor", {"rd": 0, "rn": 1, "value": 0x5555555555555555, "is64": True}, "eor x0, x1, #0x5555555555555555", None),
    (0x927CEC20, "and", {"rd": 0, "rn": 1, "value": 0xFFFFFFFFFFFFFFF0, "immr": 60, "imms": 59, "is64": True}, "and x0, x1, #0xfffffffffffffff0", None),
    # Arm ARM, ORR (immediate): MOV (bitmask immediate) is preferred only when
    # "Rn == '11111' && ! MoveWidePreferred(sf, N, imms, immr)".  0x7 is a single MOVZ
    # value, so the alias is NOT preferred and the canonical text stands; 0x5555... is not
    # a move-wide value, so it does become MOV.
    (0xB2400BE0, "orr", {"rd": 0, "rn": 31, "value": 7, "is64": True}, "orr x0, xzr, #0x7", None),
    (0xB200F3E0, "orr", {"rd": 0, "rn": 31, "value": 0x5555555555555555, "is64": True}, "orr x0, xzr, #0x5555555555555555", "mov x0, #0x5555555555555555"),
    # ~0xffff = 0xffffffffffff0000 is a single MOVN (movn x0, #0xffff), so again no MOV alias.
    # 48 ones at bits 16..63: N=1, imms=47, immr=48 (ROR(48 low ones, 48) puts bit 0 at 16)
    #   = 0xB2400000 | 48<<16 | 47<<10 | 31<<5 = 0xB270BFE0
    (0xB270BFE0, "orr", {"rd": 0, "rn": 31, "value": 0xFFFFFFFFFFFF0000, "is64": True}, "orr x0, xzr, #0xffffffffffff0000", None),
    # Arm ARM, ADD (immediate): MOV (to/from SP) needs "sh == '0'": with sh = 1 the value
    # is still zero but the alias condition fails, so the canonical text must stand.
    (0x914003E0, "add", {"rd": 0, "rn": 31, "imm": 0, "imm12": 0, "shift12": True, "is64": True}, "add x0, sp, #0, lsl #12", None),
    # Arm ARM, ADD (extended register): option 011 is "LSL|UXTX" and LSL is preferred
    # (omitted when imm3 == 0) when Rd or Rn is SP; otherwise UXTX is required.
    (0x8B2163E0, "add", {"rd": 0, "rn": 31, "rm": 1, "extend": "UXTX", "amount": 0, "is64": True}, "add x0, sp, x1", None),
    (0x8B216BFF, "add", {"rd": 31, "rn": 31, "rm": 1, "extend": "UXTX", "amount": 2, "is64": True}, "add sp, sp, x1, lsl #2", None),
    (0x8B226020, "add", {"rd": 0, "rn": 1, "rm": 2, "extend": "UXTX", "amount": 0, "is64": True}, "add x0, x1, x2, uxtx", None),
    (0x0B2143E0, "add", {"rd": 0, "rn": 31, "rm": 1, "extend": "UXTW", "amount": 0, "is64": False}, "add w0, wsp, w1", None),
    (0x0B214BE0, "add", {"rd": 0, "rn": 31, "rm": 1, "extend": "UXTW", "amount": 2, "is64": False}, "add w0, wsp, w1, lsl #2", None),
    # subs xzr, sp, x1 (cmp sp, x1): Rd = 31 is ZR for the flag-setting form, Rn = SP.
    (0xEB2163FF, "subs", {"rd": 31, "rn": 31, "rm": 1, "extend": "UXTX", "amount": 0, "is64": True}, "subs xzr, sp, x1", "cmp sp, x1"),
    # subs xzr, x1, x2, uxtx: neither register is SP, so UXTX is spelled out.
    (0xEB22603F, "subs", {"rd": 31, "rn": 1, "rm": 2, "extend": "UXTX", "amount": 0, "is64": True}, "subs xzr, x1, x2, uxtx", "cmp x1, x2, uxtx"),
    (0x32010020, "orr", {"rd": 0, "rn": 1, "value": 0x80000000, "immr": 1, "imms": 0, "is64": False}, "orr w0, w1, #0x80000000", None),
    # ---- multiply / divide ------------------------------------------------------------------
    (0x9B027C20, "madd", {"rd": 0, "rn": 1, "rm": 2, "ra": 31, "is64": True}, "madd x0, x1, x2, xzr", "mul x0, x1, x2"),
    (0x1B027C20, "madd", {"rd": 0, "rn": 1, "rm": 2, "ra": 31, "is64": False}, "madd w0, w1, w2, wzr", "mul w0, w1, w2"),
    (0x9B028C20, "msub", {"rd": 0, "rn": 1, "rm": 2, "ra": 3, "is64": True}, "msub x0, x1, x2, x3", None),
    (0x9B02FC20, "msub", {"rd": 0, "rn": 1, "rm": 2, "ra": 31, "is64": True}, "msub x0, x1, x2, xzr", "mneg x0, x1, x2"),
    (0x9B427C20, "smulh", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "smulh x0, x1, x2", None),
    (0x9BC27C20, "umulh", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "umulh x0, x1, x2", None),
    (0x9B220C20, "smaddl", {"rd": 0, "rn": 1, "rm": 2, "ra": 3, "is64": True}, "smaddl x0, w1, w2, x3", None),
    (0x9AC20C20, "sdiv", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "sdiv x0, x1, x2", None),
    (0x1AC20820, "udiv", {"rd": 0, "rn": 1, "rm": 2, "is64": False}, "udiv w0, w1, w2", None),
    # ---- shifts / bitfields -----------------------------------------------------------------
    (0x9AC22020, "lslv", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "lslv x0, x1, x2", "lsl x0, x1, x2"),
    (0x9AC22420, "lsrv", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "lsrv x0, x1, x2", "lsr x0, x1, x2"),
    (0x9AC22820, "asrv", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "asrv x0, x1, x2", "asr x0, x1, x2"),
    (0x9AC22C20, "rorv", {"rd": 0, "rn": 1, "rm": 2, "is64": True}, "rorv x0, x1, x2", "ror x0, x1, x2"),
    (0xD37DF020, "ubfm", {"rd": 0, "rn": 1, "immr": 61, "imms": 60, "is64": True}, "ubfm x0, x1, #61, #60", "lsl x0, x1, #3"),
    (0xD343FC20, "ubfm", {"rd": 0, "rn": 1, "immr": 3, "imms": 63, "is64": True}, "ubfm x0, x1, #3, #63", "lsr x0, x1, #3"),
    (0x9343FC20, "sbfm", {"rd": 0, "rn": 1, "immr": 3, "imms": 63, "is64": True}, "sbfm x0, x1, #3, #63", "asr x0, x1, #3"),
    (0x531D7020, "ubfm", {"rd": 0, "rn": 1, "immr": 29, "imms": 28, "is64": False}, "ubfm w0, w1, #29, #28", "lsl w0, w1, #3"),
    (0x93401C20, "sbfm", {"rd": 0, "rn": 1, "immr": 0, "imms": 7, "is64": True}, "sbfm x0, x1, #0, #7", "sxtb x0, w1"),
    (0x13003C20, "sbfm", {"rd": 0, "rn": 1, "immr": 0, "imms": 15, "is64": False}, "sbfm w0, w1, #0, #15", "sxth w0, w1"),
    (0x93407C20, "sbfm", {"rd": 0, "rn": 1, "immr": 0, "imms": 31, "is64": True}, "sbfm x0, x1, #0, #31", "sxtw x0, w1"),
    (0x53001C20, "ubfm", {"rd": 0, "rn": 1, "immr": 0, "imms": 7, "is64": False}, "ubfm w0, w1, #0, #7", "uxtb w0, w1"),
    (0x53003C20, "ubfm", {"rd": 0, "rn": 1, "immr": 0, "imms": 15, "is64": False}, "ubfm w0, w1, #0, #15", "uxth w0, w1"),
    (0xD3482C20, "ubfm", {"rd": 0, "rn": 1, "immr": 8, "imms": 11, "is64": True}, "ubfm x0, x1, #8, #11", "ubfx x0, x1, #8, #4"),
    (0xD37C1C20, "ubfm", {"rd": 0, "rn": 1, "immr": 60, "imms": 7, "is64": True}, "ubfm x0, x1, #60, #7", "ubfiz x0, x1, #4, #8"),
    (0x13042C20, "sbfm", {"rd": 0, "rn": 1, "immr": 4, "imms": 11, "is64": False}, "sbfm w0, w1, #4, #11", "sbfx w0, w1, #4, #8"),
    (0xB3780C20, "bfm", {"rd": 0, "rn": 1, "immr": 56, "imms": 3, "is64": True}, "bfm x0, x1, #56, #3", "bfi x0, x1, #8, #4"),
    (0xB3482C20, "bfm", {"rd": 0, "rn": 1, "immr": 8, "imms": 11, "is64": True}, "bfm x0, x1, #8, #11", "bfxil x0, x1, #8, #4"),
    (0x93C21020, "extr", {"rd": 0, "rn": 1, "rm": 2, "lsb": 4, "is64": True}, "extr x0, x1, x2, #4", None),
    (0x93C12020, "extr", {"rd": 0, "rn": 1, "rm": 1, "lsb": 8, "is64": True}, "extr x0, x1, x1, #8", "ror x0, x1, #8"),
    # ---- conditional -------------------------------------------------------------------------
    (0x9A9F17E0, "csinc", {"rd": 0, "rn": 31, "rm": 31, "cond": 1, "is64": True}, "csinc x0, xzr, xzr, ne", "cset x0, eq"),
    (0x1A9F07E0, "csinc", {"rd": 0, "rn": 31, "rm": 31, "cond": 0, "is64": False}, "csinc w0, wzr, wzr, eq", "cset w0, ne"),
    (0x9A9FE7E0, "csinc", {"rd": 0, "rn": 31, "rm": 31, "cond": 14, "is64": True}, "csinc x0, xzr, xzr, al", None),
    (0xDA9F13E0, "csinv", {"rd": 0, "rn": 31, "rm": 31, "cond": 1, "is64": True}, "csinv x0, xzr, xzr, ne", "csetm x0, eq"),
    (0x9A820020, "csel", {"rd": 0, "rn": 1, "rm": 2, "cond": 0, "is64": True}, "csel x0, x1, x2, eq", None),
    (0x5A82B420, "csneg", {"rd": 0, "rn": 1, "rm": 2, "cond": 11, "is64": False}, "csneg w0, w1, w2, lt", None),
    (0x9A82C420, "csinc", {"rd": 0, "rn": 1, "rm": 2, "cond": 12, "is64": True}, "csinc x0, x1, x2, gt", None),
    (0x9A811420, "csinc", {"rd": 0, "rn": 1, "rm": 1, "cond": 1, "is64": True}, "csinc x0, x1, x1, ne", "cinc x0, x1, eq"),
    (0xDA811420, "csneg", {"rd": 0, "rn": 1, "rm": 1, "cond": 1, "is64": True}, "csneg x0, x1, x1, ne", "cneg x0, x1, eq"),
    (0xFA401804, "ccmp", {"rn": 0, "imm": 0, "nzcv": 4, "cond": 1, "is64": True}, "ccmp x0, #0, #4, ne", None),
    (0xFA420020, "ccmp", {"rn": 1, "rm": 2, "nzcv": 0, "cond": 0, "is64": True}, "ccmp x1, x2, #0, eq", None),
    # ---- bit operations ----------------------------------------------------------------------
    (0xDAC01020, "clz", {"rd": 0, "rn": 1, "is64": True}, "clz x0, x1", None),
    (0xDAC01420, "cls", {"rd": 0, "rn": 1, "is64": True}, "cls x0, x1", None),
    (0x5AC00020, "rbit", {"rd": 0, "rn": 1, "is64": False}, "rbit w0, w1", None),
    (0xDAC00C20, "rev", {"rd": 0, "rn": 1, "is64": True}, "rev x0, x1", None),
    (0x5AC00820, "rev", {"rd": 0, "rn": 1, "is64": False}, "rev w0, w1", None),
    (0xDAC00420, "rev16", {"rd": 0, "rn": 1, "is64": True}, "rev16 x0, x1", None),
    (0xDAC00820, "rev32", {"rd": 0, "rn": 1, "is64": True}, "rev32 x0, x1", None),
    # ---- branches --------------------------------------------------------------------------------
    (0x54000040, "b.cond", {"cond": 0, "offset": 2}, "b.eq #+8", None),
    (0x54FFFFC1, "b.cond", {"cond": 1, "offset": -2}, "b.ne #-8", None),
    (0x5400002E, "b.cond", {"cond": 14, "offset": 1}, "b.al #+4", None),
    (0x14000001, "b", {"offset": 1}, "b #+4", None),
    (0x15FFFFFF, "b", {"offset": (1 << 25) - 1}, "b #+134217724", None),
    (0x16000000, "b", {"offset": -(1 << 25)}, "b #-134217728", None),
    (0x94000000, "bl", {"offset": 0}, "bl #+0", None),
    (0x97FFFFFF, "bl", {"offset": -1}, "bl #-4", None),
    (0xB4000080, "cbz", {"rt": 0, "offset": 4, "is64": True}, "cbz x0, #+16", None),
    (0x35FFFFE1, "cbnz", {"rt": 1, "offset": -1, "is64": False}, "cbnz w1, #-4", None),
    (0xB6F80040, "tbz", {"rt": 0, "bit": 63, "offset": 2}, "tbz x0, #63, #+8", None),
    (0x371FFFE2, "tbnz", {"rt": 2, "bit": 3, "offset": -1}, "tbnz w2, #3, #-4", None),
    (0xD61F0060, "br", {"rn": 3}, "br x3", None),
    (0xD63F0200, "blr", {"rn": 16}, "blr x16", None),
    (0xD65F03C0, "ret", {"rn": 30}, "ret", None),
    (0xD65F00A0, "ret", {"rn": 5}, "ret x5", None),
]

CASES += [
    # ---- loads / stores (integer) --------------------------------------------------------------
    (0xF90007E0, "str", {"rt": 0, "rn": 31, "imm": 8, "size": 8, "mode": "offset", "is64": True, "fp": False}, "str x0, [sp, #8]", None),
    (0xF9400020, "ldr", {"rt": 0, "rn": 1, "imm": 0, "size": 8, "mode": "offset", "is64": True, "fp": False}, "ldr x0, [x1]", None),
    (0xF9400420, "ldr", {"rt": 0, "rn": 1, "imm": 8, "size": 8, "mode": "offset", "is64": True}, "ldr x0, [x1, #8]", None),
    (0xF97FFC20, "ldr", {"rt": 0, "rn": 1, "imm": 32760, "size": 8, "mode": "offset", "is64": True}, "ldr x0, [x1, #32760]", None),
    (0x39400020, "ldrb", {"rt": 0, "rn": 1, "imm": 0, "size": 1, "mode": "offset", "is64": False}, "ldrb w0, [x1]", None),
    (0x397FFC20, "ldrb", {"rt": 0, "rn": 1, "imm": 4095, "size": 1, "mode": "offset", "is64": False}, "ldrb w0, [x1, #4095]", None),
    (0xB9400420, "ldr", {"rt": 0, "rn": 1, "imm": 4, "size": 4, "mode": "offset", "is64": False}, "ldr w0, [x1, #4]", None),
    (0xB9000420, "str", {"rt": 0, "rn": 1, "imm": 4, "size": 4, "mode": "offset", "is64": False}, "str w0, [x1, #4]", None),
    (0x39000420, "strb", {"rt": 0, "rn": 1, "imm": 1, "size": 1, "mode": "offset", "is64": False}, "strb w0, [x1, #1]", None),
    (0x79400420, "ldrh", {"rt": 0, "rn": 1, "imm": 2, "size": 2, "mode": "offset", "is64": False}, "ldrh w0, [x1, #2]", None),
    (0x79000020, "strh", {"rt": 0, "rn": 1, "imm": 0, "size": 2, "mode": "offset", "is64": False}, "strh w0, [x1]", None),
    (0x39800020, "ldrsb", {"rt": 0, "rn": 1, "imm": 0, "size": 1, "mode": "offset", "is64": True}, "ldrsb x0, [x1]", None),
    (0x39C00020, "ldrsb", {"rt": 0, "rn": 1, "imm": 0, "size": 1, "mode": "offset", "is64": False}, "ldrsb w0, [x1]", None),
    (0x79800420, "ldrsh", {"rt": 0, "rn": 1, "imm": 2, "size": 2, "mode": "offset", "is64": True}, "ldrsh x0, [x1, #2]", None),
    (0xB9800420, "ldrsw", {"rt": 0, "rn": 1, "imm": 4, "size": 4, "mode": "offset", "is64": True}, "ldrsw x0, [x1, #4]", None),
    (0xF85F8C20, "ldr", {"rt": 0, "rn": 1, "imm": -8, "size": 8, "mode": "pre", "is64": True}, "ldr x0, [x1, #-8]!", None),
    (0xF8408420, "ldr", {"rt": 0, "rn": 1, "imm": 8, "size": 8, "mode": "post", "is64": True}, "ldr x0, [x1], #8", None),
    (0xF8010C20, "str", {"rt": 0, "rn": 1, "imm": 16, "size": 8, "mode": "pre", "is64": True}, "str x0, [x1, #16]!", None),
    (0xF81F0420, "str", {"rt": 0, "rn": 1, "imm": -16, "size": 8, "mode": "post", "is64": True}, "str x0, [x1], #-16", None),
    (0xF85F8020, "ldur", {"rt": 0, "rn": 1, "imm": -8, "size": 8, "mode": "unscaled", "is64": True}, "ldur x0, [x1, #-8]", None),
    (0xB8004020, "stur", {"rt": 0, "rn": 1, "imm": 4, "size": 4, "mode": "unscaled", "is64": False}, "stur w0, [x1, #4]", None),
    (0xF8626820, "ldr", {"rt": 0, "rn": 1, "rm": 2, "size": 8, "mode": "reg", "extend": "LSL", "scaled": False, "amount": 0, "is64": True}, "ldr x0, [x1, x2]", None),
    (0xF8627820, "ldr", {"rt": 0, "rn": 1, "rm": 2, "size": 8, "mode": "reg", "extend": "LSL", "scaled": True, "amount": 3}, "ldr x0, [x1, x2, lsl #3]", None),
    (0xB8225820, "str", {"rt": 0, "rn": 1, "rm": 2, "size": 4, "mode": "reg", "extend": "UXTW", "scaled": True, "amount": 2, "is64": False}, "str w0, [x1, w2, uxtw #2]", None),
    (0x38626820, "ldrb", {"rt": 0, "rn": 1, "rm": 2, "size": 1, "mode": "reg", "extend": "LSL", "scaled": False, "amount": 0}, "ldrb w0, [x1, x2]", None),
    (0x38627820, "ldrb", {"rt": 0, "rn": 1, "rm": 2, "size": 1, "mode": "reg", "extend": "LSL", "scaled": True, "amount": 0}, "ldrb w0, [x1, x2, lsl #0]", None),
    (0x3862C820, "ldrb", {"rt": 0, "rn": 1, "rm": 2, "size": 1, "mode": "reg", "extend": "SXTW", "scaled": False, "amount": 0}, "ldrb w0, [x1, w2, sxtw]", None),
    (0xF862F820, "ldr", {"rt": 0, "rn": 1, "rm": 2, "size": 8, "mode": "reg", "extend": "SXTX", "scaled": True, "amount": 3}, "ldr x0, [x1, x2, sxtx #3]", None),
    (0xA9BF7BFD, "stp", {"rt": 29, "rt2": 30, "rn": 31, "imm": -16, "mode": "pre", "is64": True, "size": 8, "fp": False}, "stp x29, x30, [sp, #-16]!", None),
    (0xA8C17BFD, "ldp", {"rt": 29, "rt2": 30, "rn": 31, "imm": 16, "mode": "post", "is64": True, "size": 8}, "ldp x29, x30, [sp], #16", None),
    (0xA90107E0, "stp", {"rt": 0, "rt2": 1, "rn": 31, "imm": 16, "mode": "offset", "is64": True}, "stp x0, x1, [sp, #16]", None),
    (0xA94107E0, "ldp", {"rt": 0, "rt2": 1, "rn": 31, "imm": 16, "mode": "offset", "is64": True}, "ldp x0, x1, [sp, #16]", None),
    (0x29BF07E0, "stp", {"rt": 0, "rt2": 1, "rn": 31, "imm": -8, "mode": "pre", "is64": False, "size": 4}, "stp w0, w1, [sp, #-8]!", None),
    (0x28C10440, "ldp", {"rt": 0, "rt2": 1, "rn": 2, "imm": 8, "mode": "post", "is64": False, "size": 4}, "ldp w0, w1, [x2], #8", None),
    (0x58000040, "ldr", {"rt": 0, "offset": 2, "mode": "literal", "is64": True, "size": 8, "fp": False}, "ldr x0, #+8", None),
    (0x18FFFFE1, "ldr", {"rt": 1, "offset": -1, "mode": "literal", "is64": False, "size": 4}, "ldr w1, #-4", None),
    (0x98000040, "ldrsw", {"rt": 0, "offset": 2, "mode": "literal", "is64": True, "size": 4}, "ldrsw x0, #+8", None),
    # ---- addressing --------------------------------------------------------------------------------
    (0x90000000, "adrp", {"rd": 0, "imm": 0}, "adrp x0, #+0", None),
    (0xB0000001, "adrp", {"rd": 1, "imm": 1}, "adrp x1, #+4096", None),
    (0xF0FFFFE0, "adrp", {"rd": 0, "imm": -1}, "adrp x0, #-4096", None),
    (0x10000020, "adr", {"rd": 0, "imm": 4}, "adr x0, #+4", None),
    (0x70FFFFE2, "adr", {"rd": 2, "imm": -1}, "adr x2, #-1", None),
    # ---- scalar floating point -----------------------------------------------------------------------
    (0x1E622820, "fadd", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fadd d0, d1, d2", None),
    (0x1E623820, "fsub", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fsub d0, d1, d2", None),
    (0x1E620820, "fmul", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fmul d0, d1, d2", None),
    (0x1E621820, "fdiv", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fdiv d0, d1, d2", None),
    (0x1E624820, "fmax", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fmax d0, d1, d2", None),
    (0x1E625820, "fmin", {"rd": 0, "rn": 1, "rm": 2, "is_double": True}, "fmin d0, d1, d2", None),
    (0x1E222820, "fadd", {"rd": 0, "rn": 1, "rm": 2, "is_double": False}, "fadd s0, s1, s2", None),
    (0x1E614020, "fneg", {"rd": 0, "rn": 1, "is_double": True}, "fneg d0, d1", None),
    (0x1E214020, "fneg", {"rd": 0, "rn": 1, "is_double": False}, "fneg s0, s1", None),
    (0x1E60C020, "fabs", {"rd": 0, "rn": 1, "is_double": True}, "fabs d0, d1", None),
    (0x1E61C020, "fsqrt", {"rd": 0, "rn": 1, "is_double": True}, "fsqrt d0, d1", None),
    (0x1E604020, "fmov", {"rd": 0, "rn": 1, "is_double": True, "form": "reg"}, "fmov d0, d1", None),
    (0x1E612000, "fcmp", {"rn": 0, "rm": 1, "is_double": True, "zero": False}, "fcmp d0, d1", None),
    (0x1E602008, "fcmp", {"rn": 0, "is_double": True, "zero": True}, "fcmp d0, #0.0", None),
    (0x1E222020, "fcmp", {"rn": 1, "rm": 2, "is_double": False, "zero": False}, "fcmp s1, s2", None),
    (0x9E620020, "scvtf", {"rd": 0, "rn": 1, "is_double": True, "is64": True}, "scvtf d0, x1", None),
    (0x9E630020, "ucvtf", {"rd": 0, "rn": 1, "is_double": True, "is64": True}, "ucvtf d0, x1", None),
    (0x1E220020, "scvtf", {"rd": 0, "rn": 1, "is_double": False, "is64": False}, "scvtf s0, w1", None),
    (0x1E620020, "scvtf", {"rd": 0, "rn": 1, "is_double": True, "is64": False}, "scvtf d0, w1", None),
    (0x1E230020, "ucvtf", {"rd": 0, "rn": 1, "is_double": False, "is64": False}, "ucvtf s0, w1", None),
    (0x9E780020, "fcvtzs", {"rd": 0, "rn": 1, "is64": True, "is_double": True}, "fcvtzs x0, d1", None),
    (0x1E780020, "fcvtzs", {"rd": 0, "rn": 1, "is64": False, "is_double": True}, "fcvtzs w0, d1", None),
    (0x9E380020, "fcvtzs", {"rd": 0, "rn": 1, "is64": True, "is_double": False}, "fcvtzs x0, s1", None),
    (0x9E790020, "fcvtzu", {"rd": 0, "rn": 1, "is64": True, "is_double": True}, "fcvtzu x0, d1", None),
    (0x1E390020, "fcvtzu", {"rd": 0, "rn": 1, "is64": False, "is_double": False}, "fcvtzu w0, s1", None),
    (0x9E660020, "fmov", {"rd": 0, "rn": 1, "is_double": True, "is64": True, "form": "to_gp"}, "fmov x0, d1", None),
    (0x9E670020, "fmov", {"rd": 0, "rn": 1, "is_double": True, "is64": True, "form": "from_gp"}, "fmov d0, x1", None),
    (0x1E260020, "fmov", {"rd": 0, "rn": 1, "is_double": False, "is64": False, "form": "to_gp"}, "fmov w0, s1", None),
    (0x1E270020, "fmov", {"rd": 0, "rn": 1, "is_double": False, "is64": False, "form": "from_gp"}, "fmov s0, w1", None),
    (0x1E6E1000, "fmov", {"rd": 0, "is_double": True, "value": 1.0, "imm8": 0x70, "form": "imm"}, "fmov d0, #1.0", None),
    (0x1E2E1000, "fmov", {"rd": 0, "is_double": False, "value": 1.0, "imm8": 0x70, "form": "imm"}, "fmov s0, #1.0", None),
    (0x1E601001, "fmov", {"rd": 1, "is_double": True, "value": 2.0, "imm8": 0x00, "form": "imm"}, "fmov d1, #2.0", None),
    (0x1E7E1000, "fmov", {"rd": 0, "is_double": True, "value": -1.0, "imm8": 0xF0, "form": "imm"}, "fmov d0, #-1.0", None),
    (0x1E6C1000, "fmov", {"rd": 0, "is_double": True, "value": 0.5, "imm8": 0x60, "form": "imm"}, "fmov d0, #0.5", None),
    (0x1E624020, "fcvt", {"rd": 0, "rn": 1, "src_type": "d", "dst_type": "s"}, "fcvt s0, d1", None),
    (0x1E22C020, "fcvt", {"rd": 0, "rn": 1, "src_type": "s", "dst_type": "d"}, "fcvt d0, s1", None),
    (0x1E620C20, "fcsel", {"rd": 0, "rn": 1, "rm": 2, "cond": 0, "is_double": True}, "fcsel d0, d1, d2, eq", None),
    (0x1E221C20, "fcsel", {"rd": 0, "rn": 1, "rm": 2, "cond": 1, "is_double": False}, "fcsel s0, s1, s2, ne", None),
    (0x1F420C20, "fmadd", {"rd": 0, "rn": 1, "rm": 2, "ra": 3, "is_double": True}, "fmadd d0, d1, d2, d3", None),
    (0xFD400020, "ldr", {"rt": 0, "rn": 1, "imm": 0, "size": 8, "mode": "offset", "fp": True, "is_double": True}, "ldr d0, [x1]", None),
    (0xFD000420, "str", {"rt": 0, "rn": 1, "imm": 8, "size": 8, "mode": "offset", "fp": True, "is_double": True}, "str d0, [x1, #8]", None),
    (0xBD400420, "ldr", {"rt": 0, "rn": 1, "imm": 4, "size": 4, "mode": "offset", "fp": True, "is_double": False}, "ldr s0, [x1, #4]", None),
    (0xBD000020, "str", {"rt": 0, "rn": 1, "imm": 0, "size": 4, "mode": "offset", "fp": True, "is_double": False}, "str s0, [x1]", None),
    (0xFC5F8C20, "ldr", {"rt": 0, "rn": 1, "imm": -8, "size": 8, "mode": "pre", "fp": True, "is_double": True}, "ldr d0, [x1, #-8]!", None),
    (0xFC008420, "str", {"rt": 0, "rn": 1, "imm": 8, "size": 8, "mode": "post", "fp": True, "is_double": True}, "str d0, [x1], #8", None),
    (0xFC627820, "ldr", {"rt": 0, "rn": 1, "rm": 2, "size": 8, "mode": "reg", "extend": "LSL", "scaled": True, "amount": 3, "fp": True}, "ldr d0, [x1, x2, lsl #3]", None),
    (0xBC226820, "str", {"rt": 0, "rn": 1, "rm": 2, "size": 4, "mode": "reg", "extend": "LSL", "scaled": False, "fp": True}, "str s0, [x1, x2]", None),
    (0x6D4107E0, "ldp", {"rt": 0, "rt2": 1, "rn": 31, "imm": 16, "mode": "offset", "size": 8, "fp": True, "is_double": True}, "ldp d0, d1, [sp, #16]", None),
    (0x2D0007E0, "stp", {"rt": 0, "rt2": 1, "rn": 31, "imm": 0, "mode": "offset", "size": 4, "fp": True, "is_double": False}, "stp s0, s1, [sp]", None),
    # ---- atomics / barriers --------------------------------------------------------------------------
    (0xC8DFFC20, "ldar", {"rt": 0, "rn": 1, "size": 8, "is64": True}, "ldar x0, [x1]", None),
    (0x88DFFC20, "ldar", {"rt": 0, "rn": 1, "size": 4, "is64": False}, "ldar w0, [x1]", None),
    (0xC89FFC20, "stlr", {"rt": 0, "rn": 1, "size": 8, "is64": True}, "stlr x0, [x1]", None),
    (0x889FFC20, "stlr", {"rt": 0, "rn": 1, "size": 4, "is64": False}, "stlr w0, [x1]", None),
    (0xC85FFC20, "ldaxr", {"rt": 0, "rn": 1, "size": 8, "is64": True}, "ldaxr x0, [x1]", None),
    (0x885FFC20, "ldaxr", {"rt": 0, "rn": 1, "size": 4, "is64": False}, "ldaxr w0, [x1]", None),
    (0xC802FC20, "stlxr", {"rs": 2, "rt": 0, "rn": 1, "size": 8, "is64": True}, "stlxr w2, x0, [x1]", None),
    (0x8802FC20, "stlxr", {"rs": 2, "rt": 0, "rn": 1, "size": 4, "is64": False}, "stlxr w2, w0, [x1]", None),
    (0xC85F7C20, "ldxr", {"rt": 0, "rn": 1, "size": 8, "is64": True}, "ldxr x0, [x1]", None),
    (0xC8027C20, "stxr", {"rs": 2, "rt": 0, "rn": 1, "size": 8, "is64": True}, "stxr w2, x0, [x1]", None),
    (0xD5033BBF, "dmb", {"option": "ish", "crm": 11}, "dmb ish", None),
    (0xD5033FBF, "dmb", {"option": "sy", "crm": 15}, "dmb sy", None),
    (0xD5033B9F, "dsb", {"option": "ish", "crm": 11}, "dsb ish", None),
    (0xD5033FDF, "isb", {"option": "sy", "crm": 15}, "isb", None),
    # ---- system ----------------------------------------------------------------------------------------
    (0xD503201F, "nop", {}, "nop", None),
    (0xD503203F, "yield", {}, "yield", None),
    (0xD4200020, "brk", {"imm16": 1}, "brk #1", None),
    (0xD43FFFE0, "brk", {"imm16": 0xFFFF}, "brk #65535", None),
    (0xD4000001, "svc", {"imm16": 0}, "svc #0", None),
    (0xD4400000, "hlt", {"imm16": 0}, "hlt #0", None),
    (0xD53BD040, "mrs", {"rt": 0, "sysreg": "tpidr_el0", "op0": 3, "op1": 3, "crn": 13, "crm": 0, "op2": 2}, "mrs x0, tpidr_el0", None),
    (0xD51BD040, "msr", {"rt": 0, "sysreg": "tpidr_el0"}, "msr tpidr_el0, x0", None),
]

UNKNOWN_WORDS = [
    0x00000000,  # reserved encoding block
    0xFFFFFFFF,
    0x4E200000,  # Advanced SIMD (not decoded)
    0xD4000000,  # exception generation with LL=00 (unallocated)
    0xBA9F17E0,  # conditional select with S=1 (unallocated)
    0xB2800000,  # move wide with opc=01 (unallocated)
    0x52C00000,  # movz w with hw=10 (unallocated in 32-bit form)
    0x9E5F0000,  # FP<->int with rmode=10 opcode=111 (unallocated)
    0x92400000 | (63 << 10),  # logical imm with imms=111111 (reserved all-ones element)
    0x12400000,  # 32-bit logical immediate with N=1 (reserved)
    0xF9C00000,  # ldr X unsigned-imm with opc=11 (unallocated)
    0x8B200000 | (5 << 10),  # add extended with imm3=5 (reserved)
    # Scalar FP op3 (bits 15:10) patterns that no class claims (found by single-bit flips of
    # fcsel/fmov words): an FP immediate whose imm5 (9:5) is not zero, an FP compare whose
    # op (15:14) is not 00, and op3 = 100000.  None of them is FCSEL (which needs 11:10 = 11).
    0x1E20103F,  # 0 0 0 11110 00 1 imm8=0x00 100 imm5=00001 Rd=31
    0x1E206000,  # 0 0 0 11110 00 1 Rm=0 op=01 1000 Rn=0 opcode2=0
    0x1E208000,  # 0 0 0 11110 00 1 ... op3=100000
]

_MISSING = object()


class TestKnownWords(unittest.TestCase):
    def test_at_least_fifty_cases(self) -> None:
        self.assertGreaterEqual(len(CASES), 50)
        words = [c[0] for c in CASES]
        self.assertEqual(len(words), len(set(words)), "duplicate words in CASES")

    def test_known_words(self) -> None:
        for word, mnemonic, operands, text, alias_text in CASES:
            with self.subTest(word="0x%08X" % word, expect=text):
                d = decode(word)
                self.assertIsInstance(d, Decoded)
                self.assertEqual(d.word, word)
                self.assertEqual(d.mnemonic, mnemonic, "mnemonic for %s" % text)
                for key, expected in operands.items():
                    self.assertEqual(d.operands.get(key, _MISSING), expected,
                                     "operand %r of %s (got %r)" % (key, text, d.operands))
                self.assertEqual(d.text, text)
                self.assertEqual(alias(d), alias_text if alias_text is not None else text)
                self.assertEqual(disasm(word), alias(d))
                self.assertIn(mnemonic, SUPPORTED_MNEMONICS)

    def test_unknown_words(self) -> None:
        for word in UNKNOWN_WORDS:
            with self.subTest(word="0x%08X" % word):
                d = decode(word)
                self.assertEqual(d.mnemonic, "unknown")
                self.assertEqual(d.operands, {})
                self.assertEqual(d.text, ".inst 0x%08x" % word)
                self.assertEqual(alias(d), d.text)

    def test_bad_input(self) -> None:
        with self.assertRaises(ValueError):
            decode(-1)
        with self.assertRaises(ValueError):
            decode(1 << 32)
        with self.assertRaises(TypeError):
            decode("0xD65F03C0")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            decode(True)  # type: ignore[arg-type]


class TestRegisterFields(unittest.TestCase):
    """Sweep every register number through the register fields of a few encodings."""

    def test_add_shifted_register_fields(self) -> None:
        for rd in range(32):
            for rn in range(0, 32, 5):
                for rm in range(0, 32, 7):
                    d = decode(0x8B000000 | (rm << 16) | (rn << 5) | rd)
                    self.assertEqual(d.mnemonic, "add")
                    self.assertEqual((d.operands["rd"], d.operands["rn"], d.operands["rm"]), (rd, rn, rm))
        self.assertEqual(decode(0x8B1F03FF).text, "add xzr, xzr, xzr")

    def test_ldr_unsigned_offset_scaling(self) -> None:
        for imm12 in (0, 1, 2, 100, 4095):
            for size_bits, nbytes in ((0, 1), (1, 2), (2, 4), (3, 8)):
                word = (size_bits << 30) | 0x39400000 | (imm12 << 10) | (7 << 5) | 3
                d = decode(word)
                self.assertEqual(d.operands["imm"], imm12 * nbytes, hex(word))
                self.assertEqual(d.operands["size"], nbytes)
                self.assertEqual((d.operands["rt"], d.operands["rn"]), (3, 7))
                self.assertEqual(d.mnemonic, {1: "ldrb", 2: "ldrh", 4: "ldr", 8: "ldr"}[nbytes])

    def test_stp_imm7_scaling(self) -> None:
        for imm7 in range(-64, 64):
            word = 0xA9000000 | ((imm7 & 0x7F) << 15) | (1 << 10) | (31 << 5) | 0
            d = decode(word)
            self.assertEqual(d.mnemonic, "stp")
            self.assertEqual(d.operands["imm"], imm7 * 8)
            word32 = 0x29000000 | ((imm7 & 0x7F) << 15) | (1 << 10) | (31 << 5) | 0
            self.assertEqual(decode(word32).operands["imm"], imm7 * 4)

    def test_branch_offsets(self) -> None:
        for off in (0, 1, -1, 12345, -12345, (1 << 25) - 1, -(1 << 25)):
            self.assertEqual(decode(0x14000000 | (off & 0x3FFFFFF)).operands["offset"], off)
        for off in (0, 1, -1, 1000, (1 << 18) - 1, -(1 << 18)):
            self.assertEqual(decode(0x54000000 | ((off & 0x7FFFF) << 5) | 3).operands, {"cond": 3, "offset": off})
            self.assertEqual(decode(0xB4000000 | ((off & 0x7FFFF) << 5) | 9).operands, {"rt": 9, "offset": off, "is64": True})
        for off in (0, 1, -1, (1 << 13) - 1, -(1 << 13)):
            for bit in (0, 5, 31, 32, 63):
                b5 = bit >> 5
                word = (b5 << 31) | 0x36000000 | ((bit & 31) << 19) | ((off & 0x3FFF) << 5) | 4
                d = decode(word)
                self.assertEqual(d.mnemonic, "tbz")
                self.assertEqual((d.operands["rt"], d.operands["bit"], d.operands["offset"]), (4, bit, off))

    def test_cond_names(self) -> None:
        for cond in range(16):
            d = decode(0x9A820020 | (cond << 12))  # csel x0, x1, x2, <cond>
            self.assertEqual(d.operands["cond"], cond)
            self.assertTrue(d.text.endswith(", " + COND_NAMES[cond]))
        self.assertEqual(COND_NAMES[:14], ("eq", "ne", "cs", "cc", "mi", "pl", "vs", "vc",
                                           "hi", "ls", "ge", "lt", "gt", "le"))


def _brute_force_logical_imm(value: int, is64: bool) -> Optional[Tuple[int, int, int]]:
    """Reference bitmask-immediate encoder written independently of the decoder."""
    datasize = 64 if is64 else 32
    value &= (1 << datasize) - 1
    for esize in (2, 4, 8, 16, 32, 64):
        if esize > datasize:
            break
        elem = value & ((1 << esize) - 1)
        replicated = 0
        for i in range(datasize // esize):
            replicated |= elem << (i * esize)
        if replicated != value:
            continue
        ones = bin(elem).count("1")
        if ones == 0 or ones == esize:
            return None
        for r in range(esize):
            rotated = ((elem << r) | (elem >> (esize - r))) & ((1 << esize) - 1)
            if rotated == (1 << ones) - 1:
                n = 1 if esize == 64 else 0
                imms = ((-(esize * 2)) & 0x3F) | (ones - 1) if esize < 64 else ones - 1
                return n, r, imms
        return None
    return None


class TestLogicalImmediate(unittest.TestCase):
    def test_known_values(self) -> None:
        self.assertEqual(decode_logical_imm(1, 0, 7, True), 0xFF)
        self.assertEqual(decode_logical_imm(1, 0, 63 - 1, True), 0x7FFFFFFFFFFFFFFF)
        self.assertEqual(decode_logical_imm(0, 0, 0, True), 0x0000000100000001)
        self.assertEqual(decode_logical_imm(0, 0, 0, False), 1)
        self.assertEqual(decode_logical_imm(0, 1, 0, False), 0x80000000)
        self.assertEqual(decode_logical_imm(0, 0, 0b111100, True), 0x5555555555555555)
        self.assertEqual(decode_logical_imm(0, 0, 0b111000, True), 0x1111111111111111)
        self.assertEqual(decode_logical_imm(1, 60, 59, True), 0xFFFFFFFFFFFFFFF0)
        self.assertEqual(decode_logical_imm(1, 4, 3, True), 0xF000000000000000)
        self.assertEqual(decode_logical_imm(1, 4, 7, True), 0xF00000000000000F)
        self.assertEqual(decode_logical_imm(0, 0, 0b011110, True), 0x7FFFFFFF7FFFFFFF)
        self.assertEqual(decode_logical_imm(0, 0, 0b011110, False), 0x7FFFFFFF)

    def test_reserved_encodings(self) -> None:
        self.assertIsNone(decode_logical_imm(1, 0, 63, True))     # all ones, esize 64
        self.assertIsNone(decode_logical_imm(0, 0, 0b111111, True))  # N:imms = 0111111
        self.assertIsNone(decode_logical_imm(0, 0, 0b111110, True))  # esize 1
        self.assertIsNone(decode_logical_imm(0, 0, 0b011111, False))  # 32-bit all ones
        self.assertIsNone(decode_logical_imm(1, 0, 7, False))       # N=1 in 32-bit form

    def test_exhaustive_round_trip(self) -> None:
        # DecodeBitMasks masks immr with 'levels', so immr >= esize are legal (non-canonical)
        # duplicates; uniqueness only holds for the canonical encodings with immr < esize.
        for is64 in (True, False):
            seen: Dict[int, Tuple[int, int, int]] = {}
            for n in (0, 1):
                for immr in range(64):
                    for imms in range(64):
                        value = decode_logical_imm(n, immr, imms, is64)
                        if value is None:
                            continue
                        esize = 1 << (((n << 6) | (~imms & 0x3F)).bit_length() - 1)
                        if immr >= esize:
                            self.assertEqual(value, decode_logical_imm(n, immr % esize, imms, is64))
                            continue
                        self.assertNotIn(value, seen, "value %#x has two encodings" % value)
                        seen[value] = (n, immr, imms)
                        self.assertEqual(_brute_force_logical_imm(value, is64), (n, immr, imms),
                                         "round trip of %#x" % value)
            self.assertEqual(len(seen), 5334 if is64 else 1302)
            self.assertNotIn(0, seen)
            self.assertNotIn((1 << (64 if is64 else 32)) - 1, seen)


class TestFpImmediate(unittest.TestCase):
    def test_known_values(self) -> None:
        self.assertEqual(decode_fp_imm8(0x70), 1.0)
        self.assertEqual(decode_fp_imm8(0x00), 2.0)
        self.assertEqual(decode_fp_imm8(0xF0), -1.0)
        self.assertEqual(decode_fp_imm8(0x60), 0.5)
        self.assertEqual(decode_fp_imm8(0x40), 0.125)
        self.assertEqual(decode_fp_imm8(0x10), 4.0)
        self.assertEqual(decode_fp_imm8(0x08), 3.0)
        self.assertEqual(decode_fp_imm8(0x3F), 31.0)
        self.assertEqual(decode_fp_imm8(0x7F), 1.9375)
        self.assertEqual(decode_fp_imm8(0xBF), -31.0)

    def test_all_distinct_and_in_range(self) -> None:
        values = [decode_fp_imm8(i) for i in range(256)]
        self.assertEqual(len(set(values)), 256)
        for v in values:
            self.assertTrue(0.125 <= abs(v) <= 31.0, v)
            self.assertEqual(v * 16 * 8, int(v * 16 * 8))  # exactly representable

    def test_fmov_imm_words(self) -> None:
        for imm8 in range(256):
            d = decode(0x1E601000 | (imm8 << 13) | 5)
            self.assertEqual(d.mnemonic, "fmov")
            self.assertEqual(d.operands["imm8"], imm8)
            self.assertEqual(d.operands["value"], decode_fp_imm8(imm8))
            self.assertEqual(d.operands["rd"], 5)


class TestRobustness(unittest.TestCase):
    def test_random_words_never_raise(self) -> None:
        rng = random.Random(0xA64)
        for _ in range(30000):
            word = rng.getrandbits(32)
            d = decode(word)
            self.assertIn(d.mnemonic, SUPPORTED_MNEMONICS, hex(word))
            self.assertIsInstance(alias(d), str)
            if d.mnemonic == "unknown":
                self.assertEqual(d.operands, {})
            elif d.mnemonic == "b.cond":
                self.assertTrue(d.text.startswith("b."), d.text)
            else:
                self.assertTrue(d.text.startswith(d.mnemonic), (hex(word), d.text))

    def test_structured_words_never_raise(self) -> None:
        # Vary every bit of each known word individually: a great many near-miss encodings.
        for word, _m, _o, _t, _a in CASES:
            for bit in range(32):
                d = decode(word ^ (1 << bit))
                self.assertIn(d.mnemonic, SUPPORTED_MNEMONICS)
                alias(d)

    def test_supported_mnemonics_are_sorted_unique(self) -> None:
        self.assertEqual(list(SUPPORTED_MNEMONICS), sorted(set(SUPPORTED_MNEMONICS)))
        for required in ("add", "adds", "sub", "subs", "and", "orr", "eor", "ands", "bic", "orn",
                         "movz", "movn", "movk", "madd", "msub", "smulh", "umulh", "sdiv", "udiv",
                         "lslv", "lsrv", "asrv", "rorv", "ubfm", "sbfm", "bfm", "csel", "csinc",
                         "csinv", "csneg", "clz", "rbit", "rev", "rev16", "rev32", "b", "bl",
                         "b.cond", "cbz", "cbnz", "tbz", "tbnz", "br", "blr", "ret", "ldr", "str",
                         "ldrb", "strb", "ldrh", "strh", "ldrsb", "ldrsh", "ldrsw", "ldur", "stur",
                         "ldp", "stp", "adr", "adrp", "fmov", "fadd", "fsub", "fmul", "fdiv", "fmax",
                         "fmin", "fneg", "fabs", "fsqrt", "fcmp", "scvtf", "ucvtf", "fcvtzs",
                         "fcvtzu", "fcvt", "fcsel", "ldar", "stlr", "ldaxr", "stlxr", "dmb", "dsb",
                         "isb", "nop", "brk", "svc", "hlt", "mrs", "unknown"):
            self.assertIn(required, SUPPORTED_MNEMONICS)


if __name__ == "__main__":
    unittest.main()
