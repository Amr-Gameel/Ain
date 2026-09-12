"""Static Win64 stack-alignment analysis of a built x64 PE image.

Why this exists
---------------
The x64 corpus runs its images under Windows' x86-64 *emulation* on an arm64
laptop, and emulation does not enforce the Win64 rule that ``rsp`` is 16-byte
aligned at every ``call``.  Real silicon does: SSE instructions inside
``KERNELBASE`` fault on a misaligned stack.  On 2026-09-12 every ``38_trap_*``
program exited 3 under emulation and died with ``0xC0000005`` on an i7 --
``__ain_panic`` reserved ``0x38`` and never released it before tail-jumping to
``__ain_exit``.  The corpus was green the whole time.

Running on native hardware catches that, but the native box is usually off.
This analysis catches the *class* on every gate, with no hardware at all.

What it does
------------
Recursive-descent disassembly (capstone) from the PE entry point and from every
function in the ``__ain_symbols`` table, tracking ``rsp mod 16`` along each
control-flow path.  A function is entered with ``rsp ≡ 8`` (the ``call`` pushed
a return address).  The checks:

* at every ``call``                 ``rsp ≡ 0``
* at every ``ret``                  ``rsp ≡ 8``   (the frame was released)
* at every tail ``jmp [import]``    ``rsp ≡ 8``

A direct ``jmp`` is simply followed with the state carried -- which is exactly
right for a tail call, because a tail call *is* a jump.  That is how the
``__ain_panic`` bug shows up: the state flows from ``__ain_trap`` through
``__ain_panic`` into ``__ain_exit`` and arrives misaligned at
``call [ExitProcess]``.

Linear sweep is useless here: routines are padded with zero bytes, which decode
as ``add byte ptr [rax], al`` and desynchronise everything after them.  So the
walk only ever decodes addresses that control flow actually reaches, and treats
a ``00 00`` padding pair as the end of a path -- the emitter never produces that
instruction.

Anything that writes ``rsp`` in a way this model does not understand is reported
as a *gap*, not silently skipped: an analysis that quietly stops looking is how a
green suite hides a bug.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Set, Tuple

import capstone
from capstone import x86_const as X

import ain_symbols
import pe_inspect

#: ``rbp`` unknown (restored from the caller, or never set from ``rsp``).
UNKNOWN = None


@dataclass
class Finding:
    address: int
    instruction: str
    detail: str

    def render(self) -> str:
        return "0x%x  %-32s %s" % (self.address, self.instruction, self.detail)


@dataclass
class Result:
    calls_checked: int = 0
    rets_checked: int = 0
    instructions: int = 0
    violations: List[Finding] = field(default_factory=list)
    gaps: List[Finding] = field(default_factory=list)


def _text(data: bytes, image) -> Tuple[int, bytes]:
    base = image.optional.image_base
    for s in image.sections:
        if s.name == ".text":
            raw = data[s.pointer_to_raw_data:
                       s.pointer_to_raw_data + min(s.virtual_size, s.size_of_raw_data)]
            return base + s.virtual_address, raw
    raise ValueError("no .text section")


def _mem_is_rip_relative(op) -> bool:
    return op.type == X.X86_OP_MEM and op.mem.base == X.X86_REG_RIP


def analyse(data: bytes) -> Result:
    image = pe_inspect.parse_pe(data)
    base = image.optional.image_base
    va0, code = _text(data, image)
    va_end = va0 + len(code)

    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True

    seeds = [base + image.optional.address_of_entry_point]
    table = ain_symbols.find_table(data, image)
    if table:
        seeds.extend(addr for addr, _length, _name in table[2])

    result = Result()
    # (address, rsp mod 16, rbp mod 16 or None)
    work: List[Tuple[int, int, Optional[int]]] = [(s, 8, UNKNOWN) for s in seeds]
    seen: Set[Tuple[int, int, Optional[int]]] = set()

    def violation(ins, detail: str) -> None:
        result.violations.append(
            Finding(ins.address, "%s %s" % (ins.mnemonic, ins.op_str), detail))

    def gap(ins, detail: str) -> None:
        result.gaps.append(
            Finding(ins.address, "%s %s" % (ins.mnemonic, ins.op_str), detail))

    while work:
        addr, rsp, rbp = work.pop()
        while True:
            state = (addr, rsp, rbp)
            if state in seen:
                break
            seen.add(state)
            if not va0 <= addr < va_end:
                break
            off = addr - va0
            if code[off:off + 2] == b"\x00\x00":
                break  # alignment padding: never emitted as an instruction
            decoded = list(md.disasm(code[off:off + 16], addr, count=1))
            if not decoded:
                break
            ins = decoded[0]
            result.instructions += 1
            nxt = addr + ins.size
            m = ins.id
            ops = ins.operands

            if m == X.X86_INS_INT3 or m == X.X86_INS_UD2 or m == X.X86_INS_HLT:
                break

            if m == X.X86_INS_RET:
                result.rets_checked += 1
                if rsp != 8:
                    violation(ins, "ret with rsp%%16=%d (expected 8): frame not released" % rsp)
                break

            if m == X.X86_INS_CALL:
                result.calls_checked += 1
                if rsp != 0:
                    violation(ins, "call with rsp%%16=%d (Win64 requires 0)" % rsp)
                if ops and ops[0].type == X.X86_OP_IMM:
                    work.append((ops[0].imm, 8, UNKNOWN))
                addr = nxt
                continue

            if m == X.X86_INS_JMP:
                op = ops[0]
                if op.type == X.X86_OP_IMM:
                    addr = op.imm  # intra-function branch or tail call: same state
                    continue
                if _mem_is_rip_relative(op):
                    if rsp != 8:
                        violation(ins, "tail jmp to import with rsp%%16=%d (expected 8)" % rsp)
                    break
                gap(ins, "indirect jmp: path not followed")
                break

            if ins.group(X.X86_GRP_JUMP):  # conditional
                if ops and ops[0].type == X.X86_OP_IMM:
                    work.append((ops[0].imm, rsp, rbp))
                addr = nxt
                continue

            # --- instructions that move rsp ---
            if m == X.X86_INS_PUSH:
                rsp = (rsp - 8) % 16
                addr = nxt
                continue
            if m == X.X86_INS_POP:
                rsp = (rsp + 8) % 16
                if ops and ops[0].type == X.X86_OP_REG and ops[0].reg == X.X86_REG_RBP:
                    rbp = UNKNOWN
                addr = nxt
                continue
            if m == X.X86_INS_LEAVE:
                if rbp is UNKNOWN:
                    gap(ins, "leave with rbp not derived from rsp")
                    break
                rsp, rbp = (rbp + 8) % 16, UNKNOWN
                addr = nxt
                continue

            dst = ops[0] if ops else None
            writes_rsp = (dst is not None and dst.type == X.X86_OP_REG
                          and dst.reg == X.X86_REG_RSP)
            writes_rbp = (dst is not None and dst.type == X.X86_OP_REG
                          and dst.reg == X.X86_REG_RBP)
            src = ops[1] if len(ops) > 1 else None

            if writes_rsp:
                if m in (X.X86_INS_SUB, X.X86_INS_ADD) and src.type == X.X86_OP_IMM:
                    delta = src.imm if m == X.X86_INS_ADD else -src.imm
                    rsp = (rsp + delta) % 16
                elif m == X.X86_INS_AND and src.type == X.X86_OP_IMM:
                    rsp = rsp & (src.imm & 0xF)
                elif (m == X.X86_INS_MOV and src.type == X.X86_OP_REG
                      and src.reg == X.X86_REG_RBP):
                    if rbp is UNKNOWN:
                        gap(ins, "mov rsp, rbp with rbp not derived from rsp")
                        break
                    rsp = rbp
                elif (m == X.X86_INS_LEA and src.type == X.X86_OP_MEM
                      and src.mem.index == X.X86_REG_INVALID):
                    b = src.mem.base
                    if b == X.X86_REG_RSP:
                        rsp = (rsp + src.mem.disp) % 16
                    elif b == X.X86_REG_RBP and rbp is not UNKNOWN:
                        rsp = (rbp + src.mem.disp) % 16
                    else:
                        gap(ins, "lea into rsp from an untracked base")
                        break
                else:
                    gap(ins, "unmodelled write to rsp")
                    break
                addr = nxt
                continue

            if writes_rbp:
                if (m == X.X86_INS_MOV and src.type == X.X86_OP_REG
                        and src.reg == X.X86_REG_RSP):
                    rbp = rsp
                elif (m == X.X86_INS_LEA and src.type == X.X86_OP_MEM
                      and src.mem.base == X.X86_REG_RSP
                      and src.mem.index == X.X86_REG_INVALID):
                    rbp = (rsp + src.mem.disp) % 16
                else:
                    rbp = UNKNOWN  # rbp used as a general register
                addr = nxt
                continue

            addr = nxt

    return result
