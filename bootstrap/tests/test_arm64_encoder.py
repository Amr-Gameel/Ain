"""Tests for the AArch64 encoder and assembler (ain.backend.arm64).

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v

Every expected word in ``KNOWN_ENCODINGS`` is either a constant handed to us
as known-good assembler output or derived bit by bit from the A64 encoding
diagram (the derivation is given in the comment next to it).
"""

from __future__ import annotations

import os
import sys
import unittest
from typing import Callable, List, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ain.backend.arm64 import encoder as enc  # noqa: E402
from ain.backend.arm64.asm import (  # noqa: E402
    FIXUP_BRANCH26,
    FIXUP_LO12,
    FIXUP_PAGE21,
    Assembler,
    Fixup,
    apply_fixup,
    fixup_lo12_ldr,
)

E = enc  # short alias for the table below

# Each entry: (assembly text, expected word, thunk producing the encoder result).
KNOWN_ENCODINGS: List[Tuple[str, int, Callable[[], int]]] = [
    # ---- values supplied as known-good assembler output -----------------
    ("ret", 0xD65F03C0, lambda: E.ret()),
    ("nop", 0xD503201F, lambda: E.nop()),
    ("mov x0, #1 (movz)", 0xD2800020, lambda: E.movz(0, 1)),
    ("mov w0, #0 (movz)", 0x52800000, lambda: E.movz(0, 0, 0, False)),
    ("add x0, x1, x2", 0x8B020020, lambda: E.add_reg(0, 1, 2)),
    ("sub sp, sp, #16", 0xD10043FF, lambda: E.sub_imm(E.SP, E.SP, 16)),
    ("add sp, sp, #16", 0x910043FF, lambda: E.add_imm(E.SP, E.SP, 16)),
    ("stp x29, x30, [sp, #-16]!", 0xA9BF7BFD, lambda: E.stp(29, 30, E.SP, -16, "pre")),
    ("ldp x29, x30, [sp], #16", 0xA8C17BFD, lambda: E.ldp(29, 30, E.SP, 16, "post")),
    ("mov x29, sp", 0x910003FD, lambda: E.mov_sp(E.FP, E.SP)),
    ("str x0, [sp, #8]", 0xF90007E0, lambda: E.str_imm(0, E.SP, 8, 8)),
    ("ldr x0, [x1]", 0xF9400020, lambda: E.ldr_imm(0, 1, 0, 8)),
    ("ldr w0, [x1, #4]", 0xB9400420, lambda: E.ldr_imm(0, 1, 4, 4)),
    ("ldrb w0, [x1]", 0x39400020, lambda: E.ldr_imm(0, 1, 0, 1)),
    ("strb w0, [x1]", 0x39000020, lambda: E.str_imm(0, 1, 0, 1)),
    ("cmp x0, #0", 0xF100001F, lambda: E.cmp_imm(0, 0)),
    ("cmp x0, x1", 0xEB01001F, lambda: E.cmp_reg(0, 1)),
    ("b.eq +8", 0x54000040, lambda: E.b_cond(E.EQ, 2)),
    ("b +4", 0x14000001, lambda: E.b(1)),
    ("bl +0", 0x94000000, lambda: E.bl(0)),
    ("blr x16", 0xD63F0200, lambda: E.blr(16)),
    ("br x16", 0xD61F0200, lambda: E.br(16)),
    ("cbz x0, +8", 0xB4000040, lambda: E.cbz(0, 2)),
    ("mul x0, x1, x2", 0x9B027C20, lambda: E.mul(0, 1, 2)),
    ("sdiv x0, x1, x2", 0x9AC20C20, lambda: E.sdiv(0, 1, 2)),
    ("udiv x0, x1, x2", 0x9AC20820, lambda: E.udiv(0, 1, 2)),
    ("msub x0, x1, x2, x3", 0x9B028C20, lambda: E.msub(0, 1, 2, 3)),
    ("lsl x0, x1, #3", 0xD37DF020, lambda: E.lsl_imm(0, 1, 3)),
    ("lsr x0, x1, #3", 0xD343FC20, lambda: E.lsr_imm(0, 1, 3)),
    ("asr x0, x1, #3", 0x9343FC20, lambda: E.asr_imm(0, 1, 3)),
    ("and x0, x1, x2", 0x8A020020, lambda: E.and_reg(0, 1, 2)),
    ("orr x0, x1, x2", 0xAA020020, lambda: E.orr_reg(0, 1, 2)),
    ("eor x0, x1, x2", 0xCA020020, lambda: E.eor_reg(0, 1, 2)),
    ("cset x0, eq", 0x9A9F17E0, lambda: E.cset(0, E.EQ)),
    ("cset w0, ne", 0x1A9F07E0, lambda: E.cset(0, E.NE, False)),
    ("csel x0, x1, x2, lt", 0x9A82B020, lambda: E.csel(0, 1, 2, E.LT)),
    ("adrp x0, #0", 0x90000000, lambda: E.adrp(0, 0)),
    ("adrp x0, page+1", 0xB0000000, lambda: E.adrp(0, 1)),
    ("add x0, x0, #0x10", 0x91004000, lambda: E.add_imm(0, 0, 0x10)),
    ("sxtw x0, w1", 0x93407C20, lambda: E.sxtw(0, 1)),
    ("fadd d0, d1, d2", 0x1E622820, lambda: E.fadd(0, 1, 2)),
    ("fmul d0, d1, d2", 0x1E620820, lambda: E.fmul(0, 1, 2)),
    ("fcvtzs x0, d1", 0x9E780020, lambda: E.fcvtzs(0, 1)),
    ("scvtf d0, x1", 0x9E620020, lambda: E.scvtf(0, 1)),
    ("fmov d0, x1", 0x9E670020, lambda: E.fmov_from_gp(0, 1)),
    ("fmov x0, d1", 0x9E660020, lambda: E.fmov_to_gp(0, 1)),
    ("ldr d0, [x1]", 0xFD400020, lambda: E.ldr_fp(0, 1, 0)),
    ("str d0, [x1, #8]", 0xFD000420, lambda: E.str_fp(0, 1, 8)),
    ("fcmp d0, d1", 0x1E612000, lambda: E.fcmp(0, 1)),
    ("brk #0", 0xD4200000, lambda: E.brk(0)),
    ("movk x0, #0x1234, lsl #16", 0xF2A24680, lambda: E.movk(0, 0x1234, 16)),
    ("movn x0, #0", 0x92800000, lambda: E.movn(0, 0)),
    ("and x0, x1, #0xff", 0x92401C20, lambda: E.and_imm(0, 1, 0xFF)),
    ("orr x0, x1, #1", 0xB2400020, lambda: E.orr_imm(0, 1, 1)),
    ("tst x0, #1", 0xF240001F, lambda: E.tst_imm(0, 1)),
    ("clz x0, x1", 0xDAC01020, lambda: E.clz(0, 1)),
    ("neg x0, x1", 0xCB0103E0, lambda: E.neg(0, 1)),
    ("mvn x0, x1", 0xAA2103E0, lambda: E.mvn(0, 1)),

    # ---- derived from the encoding diagrams --------------------------------
    # orr x0, xzr, x1: sf=1 opc=01 01010 shift=00 N=0 Rm=1 imm6=0 Rn=31 Rd=0
    #   = 0xAA000000 | 1<<16 | 31<<5 = 0xAA0103E0
    ("mov x0, x1", 0xAA0103E0, lambda: E.mov_reg(0, 1)),
    ("mov w0, w1", 0x2A0103E0, lambda: E.mov_reg(0, 1, False)),
    # sf=1 op=1 S=1 01011 Rm=2 Rn=1 Rd=0 = 0xEB000000 | 2<<16 | 1<<5
    ("subs x0, x1, x2", 0xEB020020, lambda: E.subs_reg(0, 1, 2)),
    ("adds x0, x1, x2", 0xAB020020, lambda: E.adds_reg(0, 1, 2)),
    ("sub x0, x1, x2", 0xCB020020, lambda: E.sub_reg(0, 1, 2)),
    ("add w0, w1, w2", 0x0B020020, lambda: E.add_reg(0, 1, 2, is64=False)),
    # add x0, x1, x2, lsl #3: imm6=3 -> 3<<10 = 0xC00
    ("add x0, x1, x2, lsl #3", 0x8B020C20, lambda: E.add_reg(0, 1, 2, "LSL", 3)),
    # shift=01 (LSR) -> 1<<22 = 0x400000; imm6=4 -> 0x1000
    ("add x0, x1, x2, lsr #4", 0x8B421020, lambda: E.add_reg(0, 1, 2, "LSR", 4)),
    ("add x0, x1, x2, asr #4", 0x8B821020, lambda: E.add_reg(0, 1, 2, "ASR", 4)),
    # add x0, sp, x1 (extended, option=011 UXTX): 0x8B000000|1<<21|1<<16|3<<13|31<<5
    ("add x0, sp, x1", 0x8B2163E0, lambda: E.add_ext(0, E.SP, 1)),
    # add w0, wsp, w1 (32-bit extended register).  Arm ARM ADD (extended register),
    # 32-bit variant: option 010 is "LSL|UXTW" and 011 is plain UXTX (only the 64-bit
    # variant spells 011 "LSL|UXTX"), so LSL must encode as option 010 for W registers:
    # sf=0 op=0 S=0 01011 opt=00 1 Rm=00001 option=010 imm3=000 Rn=11111 Rd=00000
    #   = 0x0B000000 | 1<<21 | 1<<16 | 2<<13 | 31<<5 = 0x0B2143E0
    ("add w0, wsp, w1", 0x0B2143E0, lambda: E.add_ext(0, E.SP, 1, "LSL", 0, False)),
    # same with imm3=2: 2<<10 = 0x800
    ("add w0, wsp, w1, uxtw #2", 0x0B214BE0, lambda: E.add_ext(0, E.SP, 1, "UXTW", 2, False)),
    # sub wsp, wsp, w1: op=1 -> 0x4B000000, Rn=Rd=31
    ("sub wsp, wsp, w1", 0x4B2143FF, lambda: E.sub_ext(E.SP, E.SP, 1, "LSL", 0, False)),
    # cmp wsp, w1 == subs wzr, wsp, w1, uxtw: op=1 S=1 -> 0x6B000000
    ("cmp wsp, w1 (subs_ext)", 0x6B2143FF, lambda: E.subs_ext(E.XZR, E.SP, 1, "LSL", 0, False)),
    # opc=11 (ANDS) N=0
    ("ands x0, x1, x2", 0xEA020020, lambda: E.ands_reg(0, 1, 2)),
    ("tst x0, x1", 0xEA01001F, lambda: E.tst_reg(0, 1)),
    # opc=00 N=1 -> 0x8A000000 | 1<<21
    ("bic x0, x1, x2", 0x8A220020, lambda: E.bic_reg(0, 1, 2)),
    ("orn x0, x1, x2", 0xAA220020, lambda: E.orn_reg(0, 1, 2)),
    # add/sub immediate: sf=1 op=0 S=1 -> 0xB1000000; imm12=1 -> 1<<10 = 0x400
    ("adds x0, x1, #1", 0xB1000420, lambda: E.adds_imm(0, 1, 1)),
    ("subs x0, x1, #1", 0xF1000420, lambda: E.subs_imm(0, 1, 1)),
    ("add x0, x1, #1, lsl #12", 0x91400420, lambda: E.add_imm(0, 1, 1, True)),
    ("add w0, w1, #1", 0x11000420, lambda: E.add_imm(0, 1, 1, False, False)),
    ("sub w0, w1, #1", 0x51000420, lambda: E.sub_imm(0, 1, 1, False, False)),
    ("cmp w0, #0", 0x7100001F, lambda: E.cmp_imm(0, 0, False, False)),
    # sf=1 op=1 S=1 100010 sh=1 (1<<22) imm12=1 (1<<10) Rn=0 Rd=31 -> 0xF1400000|0x400|0x1F
    ("cmp x0, #1, lsl #12", 0xF140041F, lambda: E.cmp_imm(0, 1, True)),
    # logical immediate: eor opc=10 -> 0xD2000000 | N=1<<22; value 1: immr=0 imms=0
    ("eor x0, x1, #1", 0xD2400020, lambda: E.eor_imm(0, 1, 1)),
    # 32-bit 0xff: N=0, immr=0, imms=7 -> 0x12000000 | 7<<10 | 1<<5
    ("and w0, w1, #0xff", 0x12001C20, lambda: E.and_imm(0, 1, 0xFF, False)),
    # 0xffffffff in 64 bits: esize 64, ones=32 -> imms=31 -> 0x92400000 | 31<<10
    ("and x0, x0, #0xffffffff", 0x92407C00, lambda: E.and_imm(0, 0, 0xFFFFFFFF)),
    # 0xff00: ones=8, immr=56 (ROR(0xff,56) == 0xff00): 56<<16 = 0x380000
    ("and x0, x1, #0xff00", 0x92781C20, lambda: E.and_imm(0, 1, 0xFF00)),
    # 0x5555...: esize=2, ones=1, immr=0 -> N=0 imms=0b111100=0x3C -> 0x3C<<10 = 0xF000
    ("mov x0, #0x5555555555555555", 0xB200F3E0, lambda: E.orr_imm(0, E.XZR, 0x5555555555555555)),
    # same element rotated by 1 -> immr=1 -> 1<<16
    ("mov x0, #0xaaaaaaaaaaaaaaaa", 0xB201F3E0, lambda: E.orr_imm(0, E.XZR, 0xAAAAAAAAAAAAAAAA)),
    # -16 = 0xffff...fff0: ones=60 immr=60 imms=59: 60<<16=0x3C0000, 59<<10=0xEC00
    ("and x0, x1, #-16", 0x927CEC20, lambda: E.and_imm(0, 1, -16)),
    # move wide 32-bit: sf=0 opc=10 hw=1 -> 0x52800000 | 1<<21 | 1<<5
    ("movz w0, #1, lsl #16", 0x52A00020, lambda: E.movz(0, 1, 16, False)),
    # sf=0 opc=11 -> 0x72800000 | 0xFFFF<<5 = 0x1FFFE0
    ("movk w0, #0xffff", 0x729FFFE0, lambda: E.movk(0, 0xFFFF, 0, False)),
    # movz x0, #0xabcd, lsl #48: hw=3 -> 3<<21 = 0x600000; 0xabcd<<5 = 0x1579A0
    ("movz x0, #0xabcd, lsl #48", 0xD2F579A0, lambda: E.movz(0, 0xABCD, 48)),
    # bitfield: sxtb x = sbfm x0, x1, #0, #7 -> 0x93400000 | 7<<10 | 1<<5
    ("sxtb x0, w1", 0x93401C20, lambda: E.sxtb(0, 1)),
    ("sxtb w0, w1", 0x13001C20, lambda: E.sxtb(0, 1, False)),
    ("sxth x0, w1", 0x93403C20, lambda: E.sxth(0, 1)),
    ("sxth w0, w1", 0x13003C20, lambda: E.sxth(0, 1, False)),
    # ubfm w0, w1, #0, #7: sf=0 opc=10 N=0 -> 0x53000000
    ("uxtb w0, w1", 0x53001C20, lambda: E.uxtb(0, 1)),
    ("uxth w0, w1", 0x53003C20, lambda: E.uxth(0, 1)),
    # lsl w0, w1, #3 = ubfm w0, w1, #29, #28: 29<<16=0x1D0000, 28<<10=0x7000
    ("lsl w0, w1, #3", 0x531D7020, lambda: E.lsl_imm(0, 1, 3, False)),
    ("lsr w0, w1, #3", 0x53037C20, lambda: E.lsr_imm(0, 1, 3, False)),
    ("asr w0, w1, #3", 0x13037C20, lambda: E.asr_imm(0, 1, 3, False)),
    # bfi x0, x1, #8, #8 = bfm x0, x1, #56, #7: opc=01 -> 0xB3400000 | 56<<16 | 7<<10
    ("bfi x0, x1, #8, #8", 0xB3781C20, lambda: E.bfi(0, 1, 8, 8)),
    # ubfx x0, x1, #8, #8 = ubfm x0, x1, #8, #15: 0xD3400000 | 8<<16 | 15<<10
    ("ubfx x0, x1, #8, #8", 0xD3483C20, lambda: E.ubfx(0, 1, 8, 8)),
    # extr x0, x1, x2, #4: sf=1 100111 N=1 Rm=2 imms=4 -> 0x93800000|1<<22|2<<16|4<<10|1<<5
    ("extr x0, x1, x2, #4", 0x93C21020, lambda: E.extr(0, 1, 2, 4)),
    ("ror x0, x1, #4", 0x93C11020, lambda: E.ror_imm(0, 1, 4)),
    # 3-source: smulh op31=010 -> 2<<21 = 0x400000, Ra=31 -> 0x7C00
    ("smulh x0, x1, x2", 0x9B427C20, lambda: E.smulh(0, 1, 2)),
    ("umulh x0, x1, x2", 0x9BC27C20, lambda: E.umulh(0, 1, 2)),
    # msub with ra=31: o0=1 -> 0x8000, 31<<10 -> 0x7C00 => 0xFC00
    ("mneg x0, x1, x2", 0x9B02FC20, lambda: E.mneg(0, 1, 2)),
    ("madd x0, x1, x2, x3", 0x9B020C20, lambda: E.madd(0, 1, 2, 3)),
    ("mul w0, w1, w2", 0x1B027C20, lambda: E.mul(0, 1, 2, False)),
    # smull x0, w1, w2 = smaddl: op31=001 -> 1<<21 = 0x200000
    ("smull x0, w1, w2", 0x9B227C20, lambda: E.smull(0, 1, 2)),
    ("umull x0, w1, w2", 0x9BA27C20, lambda: E.umull(0, 1, 2)),
    # 2-source: opcode 001000 -> 8<<10 = 0x2000
    ("lsl x0, x1, x2 (lslv)", 0x9AC22020, lambda: E.lslv(0, 1, 2)),
    ("lsr x0, x1, x2 (lsrv)", 0x9AC22420, lambda: E.lsrv(0, 1, 2)),
    ("asr x0, x1, x2 (asrv)", 0x9AC22820, lambda: E.asrv(0, 1, 2)),
    ("ror x0, x1, x2 (rorv)", 0x9AC22C20, lambda: E.rorv(0, 1, 2)),
    ("sdiv w0, w1, w2", 0x1AC20C20, lambda: E.sdiv(0, 1, 2, False)),
    # 1-source: base 0xDAC00000 (64) / 0x5AC00000 (32), opcode<<10
    ("rbit x0, x1", 0xDAC00020, lambda: E.rbit(0, 1)),
    ("rev16 x0, x1", 0xDAC00420, lambda: E.rev16(0, 1)),
    ("rev32 x0, x1", 0xDAC00820, lambda: E.rev32(0, 1)),
    ("rev x0, x1", 0xDAC00C20, lambda: E.rev(0, 1)),
    ("rev w0, w1", 0x5AC00820, lambda: E.rev(0, 1, False)),
    ("clz w0, w1", 0x5AC01020, lambda: E.clz(0, 1, False)),
    # csetm x0, eq = csinv x0, xzr, xzr, ne: op=1 -> 0xDA800000 | 31<<16 | 1<<12 | 31<<5
    ("csetm x0, eq", 0xDA9F13E0, lambda: E.csetm(0, E.EQ)),
    ("csinc x0, x1, x2, eq", 0x9A820420, lambda: E.csinc(0, 1, 2, E.EQ)),
    ("csinv x0, x1, x2, eq", 0xDA820020, lambda: E.csinv(0, 1, 2, E.EQ)),
    ("csneg x0, x1, x2, eq", 0xDA820420, lambda: E.csneg(0, 1, 2, E.EQ)),
    ("csel w0, w1, w2, eq", 0x1A820020, lambda: E.csel(0, 1, 2, "eq", False)),
    # cinc x0, x1, ne = csinc x0, x1, x1, eq
    ("cinc x0, x1, ne", 0x9A810420, lambda: E.cinc(0, 1, E.NE)),
    # branches
    ("b.ne +8", 0x54000041, lambda: E.b_cond(E.NE, 2)),
    # imm19 = -1 -> 0x7FFFF<<5 = 0xFFFFE0; cond LT = 11
    ("b.lt -4", 0x54FFFFEB, lambda: E.b_cond(E.LT, -1)),
    ("b -4", 0x17FFFFFF, lambda: E.b(-1)),
    ("bl -4", 0x97FFFFFF, lambda: E.bl(-1)),
    ("cbnz x0, +8", 0xB5000040, lambda: E.cbnz(0, 2)),
    ("cbz w0, +8", 0x34000040, lambda: E.cbz(0, 2, False)),
    ("cbnz w0, +8", 0x35000040, lambda: E.cbnz(0, 2, False)),
    # tbz x0, #63, +8: b5=1 -> 0x80000000 | 0x36000000 | b40=31<<19=0xF80000 | 2<<5
    ("tbz x0, #63, +8", 0xB6F80040, lambda: E.tbz(0, 63, 2)),
    ("tbnz w0, #0, +8", 0x37000040, lambda: E.tbnz(0, 0, 2)),
    ("ret x1", 0xD65F0020, lambda: E.ret(1)),
    # exception generation: svc LL=01; hlt opc=010 -> 2<<21 = 0x400000
    ("svc #0", 0xD4000001, lambda: E.svc(0)),
    ("hlt #0", 0xD4400000, lambda: E.hlt(0)),
    ("brk #1", 0xD4200020, lambda: E.brk(1)),
    # system: mrs x0, tpidr_el0 (S3_3_C13_C0_2): 0xD5300000|1<<19|3<<16|13<<12|0<<8|2<<5
    ("mrs x0, tpidr_el0", 0xD53BD040, lambda: E.mrs_tpidr_el0(0)),
    ("mrs x1, nzcv", 0xD53B4201, lambda: E.mrs_nzcv(1)),
    # barriers: 0xD5033000 | CRm<<8 | op2<<5 | 0x1F  (ISH=1011, DMB op2=101, DSB=100, ISB=110/SY)
    ("dmb ish", 0xD5033BBF, lambda: E.dmb_ish()),
    ("dsb ish", 0xD5033B9F, lambda: E.dsb_ish()),
    ("isb", 0xD5033FDF, lambda: E.isb()),
    ("dmb sy", 0xD5033FBF, lambda: E.dmb("SY")),
    # loads/stores: ldur x0, [x1, #-8]: imm9=0x1F8<<12 = 0x1F8000, mode 00
    ("ldur x0, [x1, #-8]", 0xF85F8020, lambda: E.ldur(0, 1, -8, 8)),
    ("stur w0, [x1, #-4]", 0xB81FC020, lambda: E.stur(0, 1, -4, 4)),
    # post-index: imm9=8 -> 0x8000, mode 01 -> 0x400
    ("ldr x0, [x1], #8", 0xF8408420, lambda: E.ldr_post(0, 1, 8, 8)),
    # pre-index: imm9=-16 -> 0x1F0<<12 = 0x1F0000, mode 11 -> 0xC00, Rn=sp
    ("str x0, [sp, #-16]!", 0xF81F0FE0, lambda: E.str_pre(0, E.SP, -16, 8)),
    ("ldr x0, [sp, #16]!", 0xF8410FE0, lambda: E.ldr_pre(0, E.SP, 16, 8)),
    # post-index store: 0xF8000000 | imm9=16<<12 (0x10000) | mode 01 (0x400) | sp<<5 (0x3E0)
    ("str x0, [sp], #16", 0xF80107E0, lambda: E.str_post(0, E.SP, 16, 8)),
    # register offset: bit21=1, Rm=2<<16, option LSL=011<<13=0x6000, S, 10<<10=0x800
    ("ldr x0, [x1, x2]", 0xF8626820, lambda: E.ldr_reg(0, 1, 2, 8)),
    ("ldr x0, [x1, x2, lsl #3]", 0xF8627820, lambda: E.ldr_reg(0, 1, 2, 8, True)),
    ("str x0, [x1, x2, lsl #3]", 0xF8227820, lambda: E.str_reg(0, 1, 2, 8, True)),
    # option UXTW=010<<13=0x4000, S=1<<12
    ("ldr w0, [x1, w2, uxtw #2]", 0xB8625820, lambda: E.ldr_reg(0, 1, 2, 4, True, "UXTW")),
    ("ldrb w0, [x1, x2]", 0x38626820, lambda: E.ldr_reg(0, 1, 2, 1)),
    # signed loads: opc=10 (X) -> 2<<22 = 0x800000; opc=11 (W) -> 0xC00000
    ("ldrsb x0, [x1]", 0x39800020, lambda: E.ldrsb(0, 1)),
    ("ldrsb w0, [x1]", 0x39C00020, lambda: E.ldrsb(0, 1, 0, False)),
    ("ldrsh x0, [x1, #2]", 0x79800420, lambda: E.ldrsh(0, 1, 2)),
    ("ldrsw x0, [x1]", 0xB9800020, lambda: E.ldrsw(0, 1)),
    ("ldrh w0, [x1, #2]", 0x79400420, lambda: E.ldr_imm(0, 1, 2, 2)),
    ("strh w0, [x1]", 0x79000020, lambda: E.str_imm(0, 1, 0, 2)),
    ("str w0, [x1, #4]", 0xB9000420, lambda: E.str_imm(0, 1, 4, 4)),
    # ldr x0, [x1, #32760] : imm12 = 4095 -> 0xFFF<<10 = 0x3FFC00
    ("ldr x0, [x1, #32760]", 0xF97FFC20, lambda: E.ldr_imm(0, 1, 32760, 8)),
    # pairs: stp w0, w1, [sp, #8]: opc=00 mode=010 (2<<23) imm7=2<<15 Rt2=1<<10 Rn=31<<5
    ("stp w0, w1, [sp, #8]", 0x290107E0, lambda: E.stp(0, 1, E.SP, 8, "offset", False)),
    ("ldp x0, x1, [sp, #16]", 0xA94107E0, lambda: E.ldp(0, 1, E.SP, 16)),
    ("stp x19, x20, [sp, #16]", 0xA90153F3, lambda: E.stp(19, 20, E.SP, 16)),
    # stp d8, d9, [sp, #-16]!: opc=01 V=1 mode=011 imm7=-2=0x7E<<15 Rt2=9<<10
    ("stp d8, d9, [sp, #-16]!", 0x6DBF27E8, lambda: E.stp_fp(8, 9, E.SP, -16, "pre")),
    ("ldp d8, d9, [sp], #16", 0x6CC127E8, lambda: E.ldp_fp(8, 9, E.SP, 16, "post")),
    # ldp d0, d1, [x0, #16]!: the SIMD&FP pair forms have no Rn-versus-Rt writeback
    # constraint (Rt/Rt2 are V registers, the written-back base Rn is an X register; the
    # Arm ARM lists only t == t2 for LDP (SIMD&FP)), so Rn == Rt must be accepted:
    # opc=01 101 V=1 mode=011 L=1 imm7=0000010 Rt2=00001 Rn=00000 Rt=00000
    #   = 0x6DC00000 | 2<<15 | 1<<10 = 0x6DC10400
    ("ldp d0, d1, [x0, #16]!", 0x6DC10400, lambda: E.ldp_fp(0, 1, 0, 16, "pre")),
    # stp d0, d1, [x0], #16: mode=001 (1<<23), L=0 -> 0x6C800000 | 2<<15 | 1<<10
    ("stp d0, d1, [x0], #16", 0x6C810400, lambda: E.stp_fp(0, 1, 0, 16, "post")),
    # literal: opc=01 011 -> 0x58000000, imm19=2 -> 0x40
    ("ldr x0, +8 (literal)", 0x58000040, lambda: E.ldr_literal(0, 2)),
    ("ldr w0, +8 (literal)", 0x18000040, lambda: E.ldr_literal(0, 2, False)),
    ("ldrsw x0, +8 (literal)", 0x98000040, lambda: E.ldrsw_literal(0, 2)),
    ("ldr d0, +8 (literal)", 0x5C000040, lambda: E.ldr_literal_fp(0, 2)),
    ("ldr s0, +8 (literal)", 0x1C000040, lambda: E.ldr_literal_fp(0, 2, False)),
    # adr: immlo = delta & 3 at bits 30-29, immhi = delta >> 2 at bits 23-5
    ("adr x0, #0", 0x10000000, lambda: E.adr(0, 0)),
    ("adr x0, #4", 0x10000020, lambda: E.adr(0, 4)),
    ("adr x0, #1", 0x30000000, lambda: E.adr(0, 1)),
    # adrp x0, page-1: imm21 = 0x1FFFFF -> immlo=3, immhi=0x7FFFF
    ("adrp x0, page-1", 0xF0FFFFE0, lambda: E.adrp(0, -1)),
    ("adrp x0, page+2", 0xD0000000, lambda: E.adrp(0, 2)),
    # FP 1-source: base 0x1E604000 (D) / 0x1E204000 (S) | opcode<<15
    ("fmov d0, d1", 0x1E604020, lambda: E.fmov_reg(0, 1)),
    ("fmov s0, s1", 0x1E204020, lambda: E.fmov_reg(0, 1, False)),
    ("fabs d0, d1", 0x1E60C020, lambda: E.fabs(0, 1)),
    ("fneg d0, d1", 0x1E614020, lambda: E.fneg(0, 1)),
    ("fsqrt d0, d1", 0x1E61C020, lambda: E.fsqrt(0, 1)),
    ("fcvt s0, d1", 0x1E624020, lambda: E.fcvt_d2s(0, 1)),
    ("fcvt d0, s1", 0x1E22C020, lambda: E.fcvt_s2d(0, 1)),
    # FP 2-source: 0x1E600800 (D) | Rm<<16 | opcode<<12 | Rn<<5
    ("fsub d0, d1, d2", 0x1E623820, lambda: E.fsub(0, 1, 2)),
    ("fdiv d0, d1, d2", 0x1E621820, lambda: E.fdiv(0, 1, 2)),
    ("fmax d0, d1, d2", 0x1E624820, lambda: E.fmax(0, 1, 2)),
    ("fmin d0, d1, d2", 0x1E625820, lambda: E.fmin(0, 1, 2)),
    ("fadd s0, s1, s2", 0x1E222820, lambda: E.fadd(0, 1, 2, False)),
    ("fnmul d0, d1, d2", 0x1E628820, lambda: E.fnmul(0, 1, 2)),
    # FP compare: fcmp d0, #0.0 -> opcode2 = 01000
    ("fcmp d0, #0.0", 0x1E602008, lambda: E.fcmp_zero(0)),
    ("fcmp s0, s1", 0x1E212000, lambda: E.fcmp(0, 1, False)),
    ("fcmpe d0, d1", 0x1E612010, lambda: E.fcmpe(0, 1)),
    # fcsel d0, d1, d2, eq: 0x1E600C00 | 2<<16 | cond<<12 | 1<<5
    ("fcsel d0, d1, d2, eq", 0x1E620C20, lambda: E.fcsel(0, 1, 2, E.EQ)),
    ("fcsel d0, d1, d2, gt", 0x1E62CC20, lambda: E.fcsel(0, 1, 2, E.GT)),
    # FP immediate: 0x1E601000 (D) | imm8<<13.  1.0 -> imm8 0x70 -> 0xE0000
    ("fmov d0, #1.0", 0x1E6E1000, lambda: E.fmov_imm(0, 1.0)),
    ("fmov s0, #1.0", 0x1E2E1000, lambda: E.fmov_imm(0, 1.0, False)),
    ("fmov d0, #2.0", 0x1E601000, lambda: E.fmov_imm(0, 2.0)),
    ("fmov d0, #-1.0", 0x1E7E1000, lambda: E.fmov_imm(0, -1.0)),
    ("fmov d0, #0.5", 0x1E6C1000, lambda: E.fmov_imm(0, 0.5)),
    ("fmov d1, #31.0", 0x1E67F001, lambda: E.fmov_imm(1, 31.0)),
    # FP <-> int: 0x9E600000 (sf=1, D) | rmode<<19 | opcode<<16
    ("fcvtzs w0, d1", 0x1E780020, lambda: E.fcvtzs(0, 1, False, True)),
    ("fcvtzu x0, d1", 0x9E790020, lambda: E.fcvtzu(0, 1)),
    ("fcvtzs x0, s1", 0x9E380020, lambda: E.fcvtzs(0, 1, True, False)),
    ("ucvtf d0, x1", 0x9E630020, lambda: E.ucvtf(0, 1)),
    ("scvtf d0, w1", 0x1E620020, lambda: E.scvtf(0, 1, True, False)),
    ("scvtf s0, x1", 0x9E220020, lambda: E.scvtf(0, 1, False, True)),
    ("fmov w0, s1", 0x1E260020, lambda: E.fmov_to_gp(0, 1, False)),
    ("fmov s0, w1", 0x1E270020, lambda: E.fmov_from_gp(0, 1, False)),
    # FP loads/stores: size=10 V=1 -> 0xBD400000 (ldr s)
    ("ldr s0, [x1]", 0xBD400020, lambda: E.ldr_fp(0, 1, 0, False)),
    ("str s0, [x1, #4]", 0xBD000420, lambda: E.str_fp(0, 1, 4, False)),
    ("ldr d0, [x1, #-8]!", 0xFC5F8C20, lambda: E.ldr_fp_pre(0, 1, -8)),
    ("str d0, [x1], #8", 0xFC008420, lambda: E.str_fp_post(0, 1, 8)),
    ("ldr d0, [x1, x2]", 0xFC626820, lambda: E.ldr_fp_reg(0, 1, 2)),
    ("ldr d0, [x1, x2, lsl #3]", 0xFC627820, lambda: E.ldr_fp_reg(0, 1, 2, True, True)),
    ("ldur d0, [x1, #-8]", 0xFC5F8020, lambda: E.ldur_fp(0, 1, -8)),
    # atomics: 0xC8000000 | o2<<23 | L<<22 | Rs<<16 | o0<<15 | Rt2<<10 | Rn<<5
    ("ldar x0, [x1]", 0xC8DFFC20, lambda: E.ldar(0, 1, 8)),
    ("stlr x0, [x1]", 0xC89FFC20, lambda: E.stlr(0, 1, 8)),
    ("ldaxr x0, [x1]", 0xC85FFC20, lambda: E.ldaxr(0, 1, 8)),
    ("stlxr w2, x0, [x1]", 0xC802FC20, lambda: E.stlxr(2, 0, 1, 8)),
    ("ldar w0, [x1]", 0x88DFFC20, lambda: E.ldar(0, 1, 4)),
    ("ldxr x0, [x1]", 0xC85F7C20, lambda: E.ldxr(0, 1, 8)),
    ("stxr w2, x0, [x1]", 0xC8027C20, lambda: E.stxr(2, 0, 1, 8)),
]


class TestKnownEncodings(unittest.TestCase):
    """Encoder output must match known-good instruction words."""

    def test_table_is_large_enough(self) -> None:
        self.assertGreaterEqual(len(KNOWN_ENCODINGS), 60)

    def test_known_encodings(self) -> None:
        for text, expected, thunk in KNOWN_ENCODINGS:
            with self.subTest(text):
                got = thunk()
                self.assertEqual(
                    got, expected,
                    f"{text}: got {got:#010x}, expected {expected:#010x}",
                )

    def test_every_word_fits_32_bits(self) -> None:
        for text, _expected, thunk in KNOWN_ENCODINGS:
            with self.subTest(text):
                word = thunk()
                self.assertTrue(0 <= word <= 0xFFFFFFFF)

    def test_no_duplicate_table_entries(self) -> None:
        names = [t[0] for t in KNOWN_ENCODINGS]
        self.assertEqual(len(names), len(set(names)))


# ----------------------------------------------------------------------
# mov_imm: check against a simulation of MOVZ / MOVN / MOVK semantics
# ----------------------------------------------------------------------

def simulate_move_wide(words: List[int], is64: bool) -> int:
    """Execute a list of MOVZ/MOVN/MOVK words on a single register."""
    bits = 64 if is64 else 32
    mask = (1 << bits) - 1
    reg = 0
    rd_seen = None
    for w in words:
        assert (w >> 23) & 0x3F == 0b100101, f"not a move-wide instruction: {w:#010x}"
        sf = w >> 31
        assert sf == (1 if is64 else 0), "wrong register width"
        opc = (w >> 29) & 0b11
        hw = (w >> 21) & 0b11
        imm16 = (w >> 5) & 0xFFFF
        rd = w & 0x1F
        if rd_seen is None:
            rd_seen = rd
        assert rd == rd_seen, "sequence writes different registers"
        assert is64 or hw < 2, "hw must be 0 or 1 for W registers"
        shift = hw * 16
        if opc == 0b10:  # MOVZ
            reg = (imm16 << shift) & mask
        elif opc == 0b00:  # MOVN
            reg = (~(imm16 << shift)) & mask
        elif opc == 0b11:  # MOVK
            reg = (reg & ~(0xFFFF << shift) | (imm16 << shift)) & mask
        else:
            raise AssertionError(f"reserved move-wide opc in {w:#010x}")
    return reg


class TestMovImm(unittest.TestCase):
    CASES = [
        (0, 1), (1, 1), (-1, 1), (0xFFFF, 1), (0x10000, 1),
        (0x123456789ABCDEF0, 4), (-2, 1), (0xFFFFFFFF00000000, 2),
        (0xFFFFFFFFFFFF0000, 1), (0xFFFF0000FFFFFFFF, 1), (0x00000000FFFF0000, 1),
        (0x1234000000000000, 1), (0x0000FFFF0000FFFF, 2), (0xFFFF00000000FFFF, 2),
        (-(1 << 63), 1), (0x7FFFFFFFFFFFFFFF, 1), (0x8000000000000001, 2),
        (0xDEADBEEF, 2), (-0x12345, 2), (0x1_0000_0001, 2), (0xFFFFFFFF, 2),
    ]

    def test_64bit_values_round_trip(self) -> None:
        for value, expected_len in self.CASES:
            with self.subTest(value=hex(value)):
                words = enc.mov_imm(5, value, True)
                self.assertEqual(len(words), expected_len)
                self.assertEqual(simulate_move_wide(words, True), value & enc.MASK64)
                self.assertTrue(all(w & 0x1F == 5 for w in words))

    def test_32bit_values_round_trip(self) -> None:
        for value, expected_len in [
            (0, 1), (1, 1), (-1, 1), (0xFFFF, 1), (0x10000, 1), (-2, 1),
            (0xFFFF0000, 1), (0xFFFFFFFF, 1), (0x12345678, 2), (0xDEADBEEF, 2),
            (-(1 << 31), 1), (0x7FFFFFFF, 1), (0x0000FFFE, 1), (0xFFFF0001, 1),
        ]:
            with self.subTest(value=hex(value)):
                words = enc.mov_imm(3, value, False)
                self.assertEqual(len(words), expected_len)
                self.assertEqual(simulate_move_wide(words, False), value & enc.MASK32)

    def test_exhaustive_chunk_patterns(self) -> None:
        # Every combination of {0x0000, 0xFFFF, 0x1234} across the four chunks.
        import itertools
        for chunks in itertools.product((0x0000, 0xFFFF, 0x1234), repeat=4):
            value = sum(c << (16 * i) for i, c in enumerate(chunks))
            words = enc.mov_imm(0, value, True)
            self.assertEqual(simulate_move_wide(words, True), value, hex(value))
            zeros = chunks.count(0)
            ones = chunks.count(0xFFFF)
            self.assertEqual(len(words), 4 - max(zeros, ones) if value not in (0, enc.MASK64) else 1)

    def test_specific_sequences(self) -> None:
        self.assertEqual(enc.mov_imm(0, 1), [0xD2800020])            # movz x0, #1
        self.assertEqual(enc.mov_imm(0, -1), [0x92800000])           # movn x0, #0
        self.assertEqual(enc.mov_imm(0, 0), [0xD2800000])            # movz x0, #0
        self.assertEqual(enc.mov_imm(0, 0x10000), [0xD2A00020])      # movz x0, #1, lsl #16
        self.assertEqual(enc.mov_imm(0, -2), [0x92800020])           # movn x0, #1
        self.assertEqual(enc.mov_imm(0, 0, False), [0x52800000])     # movz w0, #0
        self.assertEqual(
            enc.mov_imm(0, 0x123456789ABCDEF0),
            [enc.movz(0, 0xDEF0), enc.movk(0, 0x9ABC, 16), enc.movk(0, 0x5678, 32), enc.movk(0, 0x1234, 48)],
        )

    def test_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            enc.mov_imm(0, 1 << 64)
        with self.assertRaises(ValueError):
            enc.mov_imm(0, -(1 << 63) - 1)
        with self.assertRaises(ValueError):
            enc.mov_imm(0, 1 << 32, False)


# ----------------------------------------------------------------------
# Logical (bitmask) immediates: round trip against DecodeBitMasks()
# ----------------------------------------------------------------------

def _ror(value: int, amount: int, size: int) -> int:
    mask = (1 << size) - 1
    amount %= size
    return ((value >> amount) | (value << (size - amount))) & mask


def decode_bitmask(n_bit: int, immr: int, imms: int, bits: int) -> int:
    """Arm ARM DecodeBitMasks(), value part only."""
    length = ((n_bit << 6) | ((~imms) & 0x3F)).bit_length() - 1
    assert length >= 1, "reserved"
    esize = 1 << length
    levels = esize - 1
    s = imms & levels
    r = immr & levels
    assert s != levels, "reserved"
    welem = (1 << (s + 1)) - 1
    elem = _ror(welem, r, esize)
    value = 0
    for i in range(bits // esize):
        value |= elem << (i * esize)
    return value


class TestLogicalImm(unittest.TestCase):
    def test_exhaustive_round_trip_64(self) -> None:
        count = 0
        for size in (2, 4, 8, 16, 32, 64):
            n_bit = 1 if size == 64 else 0
            for ones in range(1, size):
                imms = ((~((size << 1) - 1)) & 0x3F) | (ones - 1)
                for immr in range(size):
                    value = decode_bitmask(n_bit, immr, imms, 64)
                    self.assertEqual(enc.encode_logical_imm(value, True), (n_bit, immr, imms), hex(value))
                    count += 1
        self.assertEqual(count, 5334)

    def test_exhaustive_round_trip_32(self) -> None:
        count = 0
        for size in (2, 4, 8, 16, 32):
            for ones in range(1, size):
                imms = ((~((size << 1) - 1)) & 0x3F) | (ones - 1)
                for immr in range(size):
                    value = decode_bitmask(0, immr, imms, 32)
                    self.assertEqual(enc.encode_logical_imm(value, False), (0, immr, imms), hex(value))
                    count += 1
        self.assertEqual(count, 1302)

    def test_not_encodable(self) -> None:
        for value in (0, -1, 0xFFFFFFFFFFFFFFFF, 0x1234567, 0x0F0F0F0F0F0F0F0E, 0x5, 0x1001, 0xFF00FF01):
            with self.subTest(value=hex(value)):
                self.assertIsNone(enc.encode_logical_imm(value, True))
        self.assertIsNone(enc.encode_logical_imm(0xFFFFFFFF, False))
        self.assertIsNone(enc.encode_logical_imm(0, False))
        # A 64-bit-only pattern is not a 32-bit immediate.
        self.assertIsNone(enc.encode_logical_imm(0xFFFFFFFF, False))
        self.assertIsNotNone(enc.encode_logical_imm(0xFFFFFFFF, True))
        with self.assertRaises(ValueError):
            enc.and_imm(0, 1, 0x1234567)

    def test_specific_values(self) -> None:
        self.assertEqual(enc.encode_logical_imm(0xFF, True), (1, 0, 7))
        self.assertEqual(enc.encode_logical_imm(1, True), (1, 0, 0))
        self.assertEqual(enc.encode_logical_imm(0xFF, False), (0, 0, 7))
        self.assertEqual(enc.encode_logical_imm(0x5555555555555555, True), (0, 0, 0x3C))
        self.assertEqual(enc.encode_logical_imm(-16, True), (1, 60, 59))
        self.assertEqual(enc.encode_logical_imm(0x80000000, False), (0, 1, 0))
        self.assertEqual(enc.encode_logical_imm(-16, True), enc.encode_logical_imm(0xFFFFFFFFFFFFFFF0, True))


# ----------------------------------------------------------------------
# FP 8-bit immediates
# ----------------------------------------------------------------------

def decode_fp_imm8(imm8: int) -> float:
    sign = -1.0 if imm8 & 0x80 else 1.0
    b = (imm8 >> 6) & 1
    cd = (imm8 >> 4) & 3
    k = imm8 & 0xF
    exp = (cd - 3) if b else (cd + 1)
    return sign * (1.0 + k / 16.0) * (2.0 ** exp)


class TestFpImm(unittest.TestCase):
    def test_all_256_round_trip(self) -> None:
        for imm8 in range(256):
            value = decode_fp_imm8(imm8)
            self.assertEqual(enc.encode_fp_imm8(value), imm8, f"imm8={imm8:#04x} value={value}")

    def test_known_values(self) -> None:
        self.assertEqual(enc.encode_fp_imm8(1.0), 0x70)
        self.assertEqual(enc.encode_fp_imm8(2.0), 0x00)
        self.assertEqual(enc.encode_fp_imm8(-1.0), 0xF0)
        self.assertEqual(enc.encode_fp_imm8(0.5), 0x60)
        self.assertEqual(enc.encode_fp_imm8(0.125), 0x40)
        self.assertEqual(enc.encode_fp_imm8(31.0), 0x3F)
        self.assertEqual(enc.encode_fp_imm8(-31.0), 0xBF)

    def test_not_encodable(self) -> None:
        for value in (0.0, -0.0, 0.3, 3.0e5, 1e-9, 32.0, 0.0625, float("inf"), float("nan"), 1.03125):
            with self.subTest(value=value):
                self.assertIsNone(enc.encode_fp_imm8(value))
                self.assertIsNone(enc.fmov_imm(0, value))


# ----------------------------------------------------------------------
# Rejection of unencodable operands
# ----------------------------------------------------------------------

class TestValueErrors(unittest.TestCase):
    def assertRaisesValueError(self, thunk: Callable[[], object]) -> None:
        with self.assertRaises(ValueError):
            thunk()

    def test_registers(self) -> None:
        self.assertRaisesValueError(lambda: enc.add_reg(32, 0, 0))
        self.assertRaisesValueError(lambda: enc.add_reg(0, -1, 0))
        self.assertRaisesValueError(lambda: enc.ret(31.0))  # type: ignore[arg-type]
        self.assertRaisesValueError(lambda: enc.ret(True))  # type: ignore[arg-type]

    def test_move_wide(self) -> None:
        self.assertRaisesValueError(lambda: enc.movz(0, 0x10000))
        self.assertRaisesValueError(lambda: enc.movz(0, 1, 8))
        self.assertRaisesValueError(lambda: enc.movz(0, 1, 32, False))
        self.assertRaisesValueError(lambda: enc.movk(0, -1))

    def test_addsub_imm(self) -> None:
        self.assertRaisesValueError(lambda: enc.add_imm(0, 0, 4096))
        self.assertRaisesValueError(lambda: enc.sub_imm(0, 0, -1))

    def test_shifts(self) -> None:
        self.assertRaisesValueError(lambda: enc.add_reg(0, 1, 2, "ROR", 1))
        self.assertRaisesValueError(lambda: enc.add_reg(0, 1, 2, "LSL", 64))
        self.assertRaisesValueError(lambda: enc.and_reg(0, 1, 2, "LSL", 32, False))
        self.assertRaisesValueError(lambda: enc.and_reg(0, 1, 2, "BOGUS"))
        self.assertRaisesValueError(lambda: enc.lsl_imm(0, 1, 64))
        self.assertRaisesValueError(lambda: enc.lsl_imm(0, 1, 32, False))
        self.assertRaisesValueError(lambda: enc.lsr_imm(0, 1, -1))
        self.assertRaisesValueError(lambda: enc.ubfm(0, 1, 64, 0))
        self.assertRaisesValueError(lambda: enc.ubfx(0, 1, 60, 8))
        self.assertRaisesValueError(lambda: enc.sxtw(0, 1, False))

    def test_64bit_only(self) -> None:
        self.assertRaisesValueError(lambda: enc.smulh(0, 1, 2, False))
        self.assertRaisesValueError(lambda: enc.umulh(0, 1, 2, False))
        self.assertRaisesValueError(lambda: enc.rev32(0, 1, False))

    def test_conditions(self) -> None:
        self.assertRaisesValueError(lambda: enc.invert_cond(enc.AL))
        self.assertRaisesValueError(lambda: enc.invert_cond(enc.NV))
        self.assertRaisesValueError(lambda: enc.b_cond(16, 0))
        self.assertRaisesValueError(lambda: enc.b_cond("xx", 0))
        self.assertRaisesValueError(lambda: enc.cset(0, enc.AL))
        self.assertEqual(enc.invert_cond(enc.EQ), enc.NE)
        self.assertEqual(enc.invert_cond(enc.LT), enc.GE)
        self.assertEqual(enc.invert_cond("hi"), enc.LS)

    def test_branches(self) -> None:
        self.assertRaisesValueError(lambda: enc.b(1 << 25))
        self.assertRaisesValueError(lambda: enc.b(-(1 << 25) - 1))
        self.assertRaisesValueError(lambda: enc.bl(1 << 25))
        self.assertRaisesValueError(lambda: enc.b_cond(enc.EQ, 1 << 18))
        self.assertRaisesValueError(lambda: enc.cbz(0, -(1 << 18) - 1))
        self.assertRaisesValueError(lambda: enc.tbz(0, 64, 0))
        self.assertRaisesValueError(lambda: enc.tbz(0, 0, 1 << 13))
        self.assertRaisesValueError(lambda: enc.adr(0, 1 << 20))
        self.assertRaisesValueError(lambda: enc.adrp(0, -(1 << 20) - 1))
        self.assertRaisesValueError(lambda: enc.ldr_literal(0, 1 << 18))
        # extremes are fine
        enc.b((1 << 25) - 1)
        enc.b(-(1 << 25))
        enc.b_cond(enc.EQ, (1 << 18) - 1)
        enc.adr(0, (1 << 20) - 1)
        enc.adr(0, -(1 << 20))

    def test_loads_stores(self) -> None:
        self.assertRaisesValueError(lambda: enc.ldr_imm(0, 1, 4, 8))          # misaligned
        self.assertRaisesValueError(lambda: enc.ldr_imm(0, 1, 32768, 8))      # too large
        self.assertRaisesValueError(lambda: enc.ldr_imm(0, 1, -8, 8))         # negative
        self.assertRaisesValueError(lambda: enc.ldr_imm(0, 1, 0, 3))          # bad size
        self.assertRaisesValueError(lambda: enc.ldr_imm(0, 1, 2, 4))
        self.assertRaisesValueError(lambda: enc.ldrsh(0, 1, 1))
        self.assertRaisesValueError(lambda: enc.ldrsw(0, 1, 2))
        self.assertRaisesValueError(lambda: enc.ldur(0, 1, 256))
        self.assertRaisesValueError(lambda: enc.ldur(0, 1, -257))
        self.assertRaisesValueError(lambda: enc.ldr_pre(0, 1, 256))
        self.assertRaisesValueError(lambda: enc.ldr_pre(1, 1, 8))             # Rt == Rn writeback
        self.assertRaisesValueError(lambda: enc.str_post(1, 1, 8))
        self.assertRaisesValueError(lambda: enc.ldr_reg(0, 1, 2, 8, False, "UXTB"))
        self.assertRaisesValueError(lambda: enc.stp(0, 1, 2, 4))              # not multiple of 8
        self.assertRaisesValueError(lambda: enc.stp(0, 1, 2, 512))            # imm7 overflow
        self.assertRaisesValueError(lambda: enc.stp(0, 1, 2, -520))
        self.assertRaisesValueError(lambda: enc.stp(0, 1, 2, 0, "bogus"))
        self.assertRaisesValueError(lambda: enc.ldp(0, 0, 2, 0))              # Rt == Rt2
        self.assertRaisesValueError(lambda: enc.ldp(0, 1, 1, 16, "post"))     # Rn == Rt2 writeback
        self.assertRaisesValueError(lambda: enc.stp(1, 2, 1, -16, "pre"))     # Rn == Rt writeback
        self.assertRaisesValueError(lambda: enc.ldp_fp(0, 0, 2, 0))           # Rt == Rt2 (SIMD&FP)
        # SIMD&FP pairs: Rn is an X register, Rt/Rt2 are V registers -> no writeback hazard
        enc.ldp_fp(0, 1, 1, 16, "post")
        enc.stp_fp(2, 3, 2, -16, "pre")
        enc.ldp_fp(0, 1, 0, 16, "pre", False)
        self.assertRaisesValueError(lambda: enc.ldr_fp(0, 1, 4, True))
        self.assertRaisesValueError(lambda: enc.ldr_fp(0, 1, 2, False))
        self.assertRaisesValueError(lambda: enc.stlxr(0, 0, 1))               # Ws == Rt
        self.assertRaisesValueError(lambda: enc.stlxr(1, 0, 1))               # Ws == Rn
        self.assertRaisesValueError(lambda: enc.ldar(0, 1, 16))
        # extremes are fine
        enc.stp(0, 1, 2, 504)
        enc.stp(0, 1, 2, -512)
        enc.stp(0, 1, 2, 252, "offset", False)
        enc.ldur(0, 1, 255)
        enc.ldur(0, 1, -256)
        enc.stp(0, 1, enc.SP, -16, "pre")
        enc.ldp(0, 1, enc.SP, 16, "post")

    def test_system(self) -> None:
        self.assertRaisesValueError(lambda: enc.brk(0x10000))
        self.assertRaisesValueError(lambda: enc.svc(-1))
        self.assertRaisesValueError(lambda: enc.dmb("nope"))
        self.assertRaisesValueError(lambda: enc.mrs(0, 1, 0, 0, 0, 0))

    def test_fp(self) -> None:
        self.assertRaisesValueError(lambda: enc.fadd(32, 0, 0))
        self.assertRaisesValueError(lambda: enc.encode_fp_imm8("1.0"))  # type: ignore[arg-type]
        self.assertRaisesValueError(lambda: enc.fmov_imm(32, 1.0))


# ----------------------------------------------------------------------
# Assembler: labels, branches, literals, alignment, fixups
# ----------------------------------------------------------------------

class TestAssembler(unittest.TestCase):
    def test_emit_little_endian(self) -> None:
        a = Assembler()
        a.emit(enc.ret())
        self.assertEqual(a.finalize(), bytes([0xC0, 0x03, 0x5F, 0xD6]))

    def test_forward_branch(self) -> None:
        a = Assembler()
        target = a.new_label()
        a.b(target)            # 0x0 -> 0x8 : +8 bytes = 2 words
        a.emit(enc.nop())      # 0x4
        a.bind(target)         # 0x8
        a.emit(enc.ret())
        words = a.words()
        a.finalize()
        self.assertEqual(a.words()[0], 0x14000002)
        self.assertEqual(words[0], enc.b(0))  # placeholder before finalize

    def test_backward_branch(self) -> None:
        a = Assembler()
        top = a.label("top")   # bound at 0x0 (a label occupies no space)
        a.emit(enc.nop())      # 0x0
        a.b(top)               # 0x4 -> 0x0 : -4 bytes = -1 word
        a.finalize()
        self.assertEqual(len(a), 8)
        self.assertEqual(a.words()[1], enc.b(-1))
        self.assertEqual(a.words()[1], 0x17FFFFFF)
        self.assertEqual(a.labels["top"], 0)
        # a longer backward distance: three words back
        b = Assembler()
        top = b.label()
        b.emit(enc.nop())
        b.emit(enc.nop())
        b.b(top)
        b.finalize()
        self.assertEqual(b.words()[2], enc.b(-2))
        self.assertEqual(b.words()[2], 0x17FFFFFE)

    def test_all_label_branch_kinds(self) -> None:
        a = Assembler()
        target = a.new_label("t")
        a.b_cond(enc.EQ, target)   # 0x00 -> 0x20: +8 words
        a.cbz(0, target)           # 0x04 -> +7
        a.cbnz(1, target, False)   # 0x08 -> +6
        a.tbz(0, 63, target)       # 0x0C -> +5
        a.tbnz(2, 5, target)       # 0x10 -> +4
        a.bl(target)               # 0x14 -> +3
        a.adr(3, target)           # 0x18 -> +8 bytes
        a.ldr_literal(4, target)   # 0x1C -> +1 word
        a.bind(target)             # 0x20
        a.emit_u64(0x1122334455667788)
        code = a.finalize()
        w = a.words()
        self.assertEqual(w[0], enc.b_cond(enc.EQ, 8))
        self.assertEqual(w[1], enc.cbz(0, 7))
        self.assertEqual(w[2], enc.cbnz(1, 6, False))
        self.assertEqual(w[3], enc.tbz(0, 63, 5))
        self.assertEqual(w[4], enc.tbnz(2, 5, 4))
        self.assertEqual(w[5], enc.bl(3))
        self.assertEqual(w[6], enc.adr(3, 8))
        self.assertEqual(w[7], enc.ldr_literal(4, 1))
        self.assertEqual(code[0x20:0x28], (0x1122334455667788).to_bytes(8, "little"))

    def test_fp_literal_and_ldrsw_literal(self) -> None:
        a = Assembler()
        lit = a.new_label()
        a.ldr_literal_fp(0, lit)          # 0x0 -> 0x8
        a.ldrsw_literal(1, lit)           # 0x4 -> 0x8
        a.bind(lit)
        a.emit_u64(0x3FF0000000000000)    # 1.0
        a.finalize()
        self.assertEqual(a.words()[0], enc.ldr_literal_fp(0, 2))
        self.assertEqual(a.words()[1], enc.ldrsw_literal(1, 1))

    def test_unbound_label_is_an_error(self) -> None:
        a = Assembler()
        a.b(a.new_label("never"))
        with self.assertRaises(ValueError):
            a.finalize()

    def test_double_bind_is_an_error(self) -> None:
        a = Assembler()
        lab = a.label()
        with self.assertRaises(ValueError):
            a.bind(lab)

    def test_misaligned_literal_is_an_error(self) -> None:
        a = Assembler()
        lit = a.new_label()
        a.ldr_literal(0, lit)
        a.emit_u8(0)
        a.bind(lit)
        with self.assertRaises(ValueError):
            a.finalize()

    def test_align_with_nops_and_zeros(self) -> None:
        a = Assembler()
        a.emit(enc.ret())
        a.align(16)
        self.assertEqual(a.offset, 16)
        self.assertEqual(a.words()[1:], [enc.nop()] * 3)
        a.emit_asciz("hi")          # 3 bytes -> offset 19
        with self.assertRaises(ValueError):
            a.emit(enc.nop())       # unaligned
        a.align(4)                  # unaligned start -> zero padding even with fill_nop
        self.assertEqual(a.offset, 20)
        self.assertEqual(a.finalize()[19], 0)
        a.emit(enc.nop())           # 20..24
        a.align(8, fill_nop=False)  # 24 is already 8-aligned: no padding
        self.assertEqual(a.offset, 24)
        a.emit_u8(0xAA)             # 24..25
        a.align(8, fill_nop=False)  # -> 32, zero filled
        self.assertEqual(a.offset, 32)
        self.assertEqual(a.finalize()[25:32], bytes(7))
        with self.assertRaises(ValueError):
            a.align(3)
        with self.assertRaises(ValueError):
            a.align(0)

    def test_symbols(self) -> None:
        a = Assembler()
        a.emit(enc.nop())
        a.define_symbol("main")
        a.emit(enc.ret())
        lab = a.label("helper")
        a.emit(enc.ret())
        a.define_symbol("helper_alias", lab)
        self.assertEqual(a.symbols_defined, {"main": 4, "helper_alias": 8})
        self.assertEqual(a.labels["main"], 4)
        self.assertEqual(a.labels["helper"], 8)
        with self.assertRaises(ValueError):
            a.define_symbol("main")

    def test_mov_imm_helper_and_emit_words(self) -> None:
        a = Assembler()
        a.emit_words(enc.mov_imm(0, 0x123456789ABCDEF0))
        self.assertEqual(len(a), 16)
        self.assertEqual(simulate_move_wide(a.words(), True), 0x123456789ABCDEF0)

    def test_fixup_records(self) -> None:
        a = Assembler(section_index=2)
        a.adrp_sym(0, "msg")                    # 0x0
        a.add_lo12_sym(0, 0, "msg", 4)          # 0x4
        a.ldr_lo12_sym(1, 0, "table", 8)        # 0x8
        a.str_lo12_sym(2, 0, "table", 4, 8)     # 0xC
        a.bl_sym("ExitProcess")                 # 0x10
        a.b_sym("loop")                         # 0x14
        self.assertEqual(
            a.fixups,
            [
                Fixup(0x0, FIXUP_PAGE21, "msg", 0, 2),
                Fixup(0x4, FIXUP_LO12, "msg", 4, 2),
                Fixup(0x8, fixup_lo12_ldr(8), "table", 0, 2),
                Fixup(0xC, fixup_lo12_ldr(4), "table", 8, 2),
                Fixup(0x10, FIXUP_BRANCH26, "ExitProcess", 0, 2),
                Fixup(0x14, FIXUP_BRANCH26, "loop", 0, 2),
            ],
        )
        w = a.words()
        self.assertEqual(w[0], enc.adrp(0, 0))
        self.assertEqual(w[1], enc.add_imm(0, 0, 0))
        self.assertEqual(w[2], enc.ldr_imm(1, 0, 0, 8))
        self.assertEqual(w[3], enc.str_imm(2, 0, 0, 4))
        self.assertEqual(w[4], enc.bl(0))
        self.assertEqual(w[5], enc.b(0))
        # Fixup records are duck-type compatible with the PE linker's Fixup.
        fx = a.fixups[0]
        for attr in ("section_index", "offset", "kind", "symbol", "addend"):
            self.assertTrue(hasattr(fx, attr))


class TestApplyFixup(unittest.TestCase):
    def _code(self, *words: int) -> bytearray:
        return bytearray(b"".join(w.to_bytes(4, "little") for w in words))

    def _word(self, code: bytearray, off: int = 0) -> int:
        return int.from_bytes(code[off:off + 4], "little")

    def test_page21(self) -> None:
        code = self._code(enc.adrp(0, 0))
        apply_fixup(code, Fixup(0, FIXUP_PAGE21, "s"), place_rva=0x1000, target_rva=0x3010)
        self.assertEqual(self._word(code), 0xD0000000)        # adrp x0, page+2
        code = self._code(enc.adrp(0, 0))
        apply_fixup(code, Fixup(0, FIXUP_PAGE21, "s"), place_rva=0x3FFC, target_rva=0x1000)
        self.assertEqual(self._word(code), enc.adrp(0, -2))   # 0xD0FFFFE0
        self.assertEqual(self._word(code), 0xD0FFFFE0)
        code = self._code(enc.adrp(5, 0))
        apply_fixup(code, Fixup(0, FIXUP_PAGE21, "s"), place_rva=0x1FFF, target_rva=0x2000)
        self.assertEqual(self._word(code), enc.adrp(5, 1))
        # same page -> delta 0 regardless of low bits
        code = self._code(enc.adrp(5, 0))
        apply_fixup(code, Fixup(0, FIXUP_PAGE21, "s"), place_rva=0x1004, target_rva=0x1FF8)
        self.assertEqual(self._word(code), enc.adrp(5, 0))

    def test_lo12(self) -> None:
        code = self._code(enc.add_imm(0, 0, 0))
        apply_fixup(code, Fixup(0, FIXUP_LO12, "s"), place_rva=0x1000, target_rva=0x3010)
        self.assertEqual(self._word(code), 0x91004000)        # add x0, x0, #0x10
        code = self._code(enc.add_imm(1, 2, 0))
        apply_fixup(code, Fixup(0, FIXUP_LO12, "s"), place_rva=0, target_rva=0x12FFF)
        self.assertEqual(self._word(code), enc.add_imm(1, 2, 0xFFF))

    def test_lo12_ldr(self) -> None:
        code = self._code(enc.ldr_imm(0, 0, 0, 8))
        apply_fixup(code, Fixup(0, fixup_lo12_ldr(8), "s"), place_rva=0x1000, target_rva=0x3010)
        self.assertEqual(self._word(code), enc.ldr_imm(0, 0, 16, 8))   # 0xF9400800
        self.assertEqual(self._word(code), 0xF9400800)
        code = self._code(enc.ldr_imm(3, 4, 0, 1))
        apply_fixup(code, Fixup(0, fixup_lo12_ldr(1), "s"), place_rva=0, target_rva=0x2FFF)
        self.assertEqual(self._word(code), enc.ldr_imm(3, 4, 0xFFF, 1))
        code = self._code(enc.str_imm(3, 4, 0, 4))
        apply_fixup(code, Fixup(0, fixup_lo12_ldr(4), "s"), place_rva=0, target_rva=0x2FFC)
        self.assertEqual(self._word(code), enc.str_imm(3, 4, 0xFFC, 4))
        code = self._code(enc.ldr_imm(0, 0, 0, 8))
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(0, fixup_lo12_ldr(8), "s"), place_rva=0, target_rva=0x3014)

    def test_branch26(self) -> None:
        code = self._code(enc.bl(0))
        apply_fixup(code, Fixup(0, FIXUP_BRANCH26, "f"), place_rva=0x1000, target_rva=0x2000)
        self.assertEqual(self._word(code), 0x94000400)
        code = self._code(enc.b(0))
        apply_fixup(code, Fixup(0, FIXUP_BRANCH26, "f"), place_rva=0x2000, target_rva=0x1000)
        self.assertEqual(self._word(code), enc.b(-0x400))
        code = self._code(enc.bl(0))
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(0, FIXUP_BRANCH26, "f"), place_rva=0, target_rva=2)
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(0, FIXUP_BRANCH26, "f"), place_rva=0, target_rva=1 << 27)

    def test_fixup_at_nonzero_offset_and_bad_kinds(self) -> None:
        code = self._code(enc.nop(), enc.bl(0), enc.nop())
        apply_fixup(code, Fixup(4, FIXUP_BRANCH26, "f"), place_rva=0x1004, target_rva=0x1000)
        self.assertEqual(self._word(code, 4), enc.bl(-1))
        self.assertEqual(self._word(code, 0), enc.nop())
        self.assertEqual(self._word(code, 8), enc.nop())
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(0, "WEIRD", "f"), 0, 0)
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(0, FIXUP_BRANCH26, "f"), 0, 0)       # a NOP is not a branch
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(2, FIXUP_BRANCH26, "f"), 0, 0)       # misaligned offset
        with self.assertRaises(ValueError):
            apply_fixup(code, Fixup(12, FIXUP_BRANCH26, "f"), 0, 0)      # past the end

    def test_end_to_end_symbol_reference(self) -> None:
        """adrp/add/ldr/bl against symbols, then link at concrete RVAs."""
        a = Assembler()
        a.define_symbol("entry")
        a.adrp_sym(0, "message")
        a.add_lo12_sym(0, 0, "message")
        a.adrp_sym(1, "__imp_ExitProcess")
        a.ldr_lo12_sym(1, 1, "__imp_ExitProcess", 8)
        a.bl_sym("helper")
        a.emit(enc.blr(1))
        code = bytearray(a.finalize())
        rvas = {"message": 0x3000 + 0x20, "__imp_ExitProcess": 0x4000 + 0x8, "helper": 0x1000 + 0x100}
        text_rva = 0x1000
        for fx in a.fixups:
            apply_fixup(code, fx, text_rva + fx.offset, rvas[fx.symbol] + fx.addend)
        words = [int.from_bytes(code[i:i + 4], "little") for i in range(0, len(code), 4)]
        self.assertEqual(words[0], enc.adrp(0, 2))                 # 0x3000 - 0x1000 = 2 pages
        self.assertEqual(words[1], enc.add_imm(0, 0, 0x20))
        self.assertEqual(words[2], enc.adrp(1, 3))
        self.assertEqual(words[3], enc.ldr_imm(1, 1, 8, 8))
        self.assertEqual(words[4], enc.bl((0x1100 - 0x1010) // 4))
        self.assertEqual(words[5], enc.blr(1))


if __name__ == "__main__":
    unittest.main()
