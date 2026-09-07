"""End-to-end smoke test of the arm64 toolchain on a Windows-on-ARM64 host.

Seven console programs are hand-assembled with :class:`ain.backend.arm64.asm.Assembler`,
linked into PE32+ images with :func:`ain.backend.pe.link` (fixups applied by the real
:func:`ain.backend.arm64.asm.apply_fixup`), written to ``bootstrap/build/smoke/*.exe``
together with a disassembly listing (``*.lst``, produced by the independent decoder in
``tests/arm64_decoder.py``), validated with the independent ``tests/pe_inspect.py`` parser
and then RUN natively.  Their stdout bytes and exit codes are asserted.

    hello.exe   GetStdHandle / WriteFile of a UTF-8 Arabic string / ExitProcess(0)
    sum.exe     loop 1..100, decimal conversion with udiv/msub/strb, exit sum & 0xFF (186)
    fib.exe     recursive fib(20) with a real frame (stp/ldp, x19/x20), shared print_u64
    float.exe   3.5 from .rdata * 2.0 (fmov from a GP register) -> fcvtzs -> "7", exit 7
    data.exe    a .data counter incremented 10 times through adrp/add + ldr/str, ":lo12:"
                loads/stores with a non-zero page offset, prints "10", exit 10
    bss.exe     stores into an uninitialised .bss section (SizeOfRawData = 0) past its
                first page, reads a .data ``zero_fill`` tail, and calls print_u64 placed
                on the SECOND page of .text (ADRP with place page != section page);
                prints "42", exit 42
    pcrel.exe   .rdata laid out BELOW .text (negative ADRP page delta), print_u64 reached
                through a BRANCH26 ``bl_sym`` fixup, ``ldr`` (literal) and ``adr`` of
                literals inside .text; prints "5555", exit 5555 & 0xFF (179)

Run as a script (prints a result table)::

    cd bootstrap && py -3.14 tests/smoke_arm64_pe.py

or through unittest (``tests/test_smoke_arm64_pe.py`` makes discovery pick it up)::

    cd bootstrap && py -3.14 -m unittest discover -s tests -v

On a host that cannot execute arm64 images the programs are still built, validated and
listed; only the run assertions are skipped.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import time
import unittest
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import arm64_decoder  # noqa: E402  (independent disassembler, for the listings)
import pe_inspect  # noqa: E402  (independent PE parser, never imports pe.py)
from ain.backend import pe  # noqa: E402
from ain.backend.arm64 import encoder as enc  # noqa: E402
from ain.backend.arm64.asm import Assembler, Label, apply_fixup  # noqa: E402
from ain.backend.pe import BSS, DATA, RDATA, TEXT, LinkResult, Section  # noqa: E402

BUILD_DIR = os.path.join(BOOTSTRAP, "build", "smoke")
KERNEL32 = {"kernel32.dll": ["GetStdHandle", "WriteFile", "ExitProcess"]}

SP, FP, LR = enc.SP, enc.FP, enc.LR
IP0 = enc.IP0  # x16: the call-through-IAT scratch register

HELLO_TEXT = "أهلا يا دنيا\n"
HELLO_BYTES = HELLO_TEXT.encode("utf-8")

#: Windows NTSTATUS codes a crashed process reports as its exit code.
NTSTATUS_NAMES = {
    0xC0000005: "STATUS_ACCESS_VIOLATION",
    0xC000001D: "STATUS_ILLEGAL_INSTRUCTION",
    0xC0000018: "STATUS_CONFLICTING_ADDRESSES",
    0xC000007B: "STATUS_INVALID_IMAGE_FORMAT",
    0xC0000096: "STATUS_PRIVILEGED_INSTRUCTION",
    0xC00000FD: "STATUS_STACK_OVERFLOW",
    0xC0000409: "STATUS_STACK_BUFFER_OVERRUN",
    0x80000003: "STATUS_BREAKPOINT",
    0x80000002: "STATUS_DATATYPE_MISALIGNMENT",
}
ERROR_EXE_MACHINE_TYPE_MISMATCH = 216
ERROR_BAD_EXE_FORMAT = 193


# --------------------------------------------------------------------------- #
# Host detection                                                              #
# --------------------------------------------------------------------------- #


def native_machine() -> Optional[int]:
    """IMAGE_FILE_MACHINE_* of the host CPU (Windows only), else None.

    Uses ``IsWow64Process2`` so an x64 Python running under emulation on an ARM64
    machine still reports ARM64 (the emulated process can launch native images).
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        fn = k32.IsWow64Process2
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.USHORT), ctypes.POINTER(wintypes.USHORT)]
        fn.restype = wintypes.BOOL
        proc = wintypes.USHORT()
        native = wintypes.USHORT()
        if not fn(k32.GetCurrentProcess(), ctypes.byref(proc), ctypes.byref(native)):
            return None
        return native.value
    except (AttributeError, OSError):
        return None


NATIVE = native_machine()
CAN_RUN = NATIVE == pe.IMAGE_FILE_MACHINE_ARM64


# --------------------------------------------------------------------------- #
# A translation unit: one .text assembler plus optional data sections         #
# --------------------------------------------------------------------------- #


@dataclass
class SectionSpec:
    name: str
    asm: Assembler
    characteristics: int
    uninitialized: bool = False
    zero_fill: int = 0


@dataclass
class Unit:
    """Sections of one program, in image order (``.text`` is always section 0)."""

    name: str
    text: Assembler = field(default_factory=lambda: Assembler(section_index=0))
    sections: List[SectionSpec] = field(default_factory=list)
    #: ``(offset, length)`` ranges of ``.text`` that hold data (literal pools), not code.
    text_data: List[Tuple[int, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.sections.append(SectionSpec(".text", self.text, TEXT))

    def text_u64(self, value: int) -> int:
        """Emit a 64-bit literal into ``.text`` and remember that it is data."""
        off = self.text.emit_u64(value)
        self.text_data.append((off, 8))
        return off

    def is_text_data(self, offset: int) -> bool:
        return any(start <= offset < start + length for start, length in self.text_data)

    def add_section(self, name: str, characteristics: int, uninitialized: bool = False, zero_fill: int = 0) -> Assembler:
        asm = Assembler(section_index=len(self.sections))
        self.sections.append(SectionSpec(name, asm, characteristics, uninitialized, zero_fill))
        return asm

    def reorder(self, names: List[str]) -> None:
        """Lay the sections out in ``names`` order.  Call before emitting any fixup:
        each assembler's ``section_index`` is rewritten to its new position."""
        by_name = {spec.name: spec for spec in self.sections}
        if sorted(names) != sorted(by_name):
            raise ValueError(f"reorder({names!r}) must name exactly {sorted(by_name)!r}")
        if any(spec.asm.fixups for spec in self.sections):
            raise ValueError("reorder() must be called before any fixup is recorded")
        self.sections = [by_name[name] for name in names]
        for index, spec in enumerate(self.sections):
            spec.asm.section_index = index

    def link(self) -> LinkResult:
        pe_sections: List[Section] = []
        symbols: Dict[str, Tuple[int, int]] = {}
        fixups: list = []
        for index, spec in enumerate(self.sections):
            data = bytearray(spec.asm.finalize())
            pe_sections.append(Section(spec.name, data, spec.characteristics, uninitialized=spec.uninitialized, zero_fill=spec.zero_fill))
            for sym, off in spec.asm.symbols_defined.items():
                if sym in symbols:
                    raise ValueError(f"{self.name}: symbol {sym!r} defined twice")
                symbols[sym] = (index, off)
            fixups.extend(spec.asm.fixups)
        return pe.link(
            machine="arm64",
            sections=pe_sections,
            symbols=symbols,
            imports=KERNEL32,
            entry_symbol="_start",
            fixups=fixups,
            apply_fixup=apply_fixup,
        )


def call_import(a: Assembler, func: str) -> None:
    """``adrp x16, __imp_func ; ldr x16, [x16, :lo12:__imp_func] ; blr x16``."""
    imp = pe.IMPORT_SYMBOL_PREFIX + func
    a.adrp_sym(IP0, imp)
    a.ldr_lo12_sym(IP0, IP0, imp, 8)
    a.emit(enc.blr(IP0))


def emit_decimal(a: Assembler, value_reg: int, buf_end: int) -> None:
    """Render ``Xvalue`` as decimal ASCII followed by ``\\n`` growing DOWN from ``[sp, #buf_end]``.

    Leaves ``x1`` = first byte of the text and ``x2`` = its length.  Clobbers x0, x3-x5.
    """
    a.emit(enc.add_imm(1, SP, buf_end))           # x1 = one past the end of the buffer
    a.emit_words(enc.mov_imm(2, ord("\n"), False))
    a.emit(enc.str_pre(2, 1, -1, 1))              # strb w2, [x1, #-1]!
    a.emit_words(enc.mov_imm(3, 10))
    if value_reg != 0:
        a.emit(enc.mov_reg(0, value_reg))
    digit = a.new_label()
    a.bind(digit)
    a.emit(enc.udiv(4, 0, 3))                     # x4 = x0 / 10
    a.emit(enc.msub(5, 4, 3, 0))                  # x5 = x0 - x4 * 10
    a.emit(enc.add_imm(5, 5, ord("0"), False, False))
    a.emit(enc.str_pre(5, 1, -1, 1))              # strb w5, [x1, #-1]!
    a.emit(enc.mov_reg(0, 4))
    a.cbnz(0, digit)
    a.emit(enc.add_imm(2, SP, buf_end))
    a.emit(enc.sub_reg(2, 2, 1))                  # x2 = length


def emit_print_u64(a: Assembler, entry: Label) -> None:
    """``print_u64(x0)``: write the decimal digits of x0 plus ``\\n`` to stdout.

    Frame (80 bytes): [sp] x29/x30, [sp+16] x19/x20, [sp+32] bytes-written,
    [sp+48 .. sp+80) the digit buffer.  Windows ARM64 ABI: x19/x20 are callee-saved.
    """
    a.bind(entry)
    a.emit(enc.stp(FP, LR, SP, -80, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.stp(19, 20, SP, 16))
    a.emit(enc.mov_reg(19, 0))                    # x19 = value
    a.emit(enc.movn(0, 10, 0, False))             # w0 = -11 = STD_OUTPUT_HANDLE
    call_import(a, "GetStdHandle")
    a.emit(enc.mov_reg(20, 0))                    # x20 = handle
    emit_decimal(a, 19, 80)                       # x1 = text, x2 = length
    a.emit(enc.mov_reg(0, 20))
    a.emit(enc.add_imm(3, SP, 32))                # &bytes_written
    a.emit_words(enc.mov_imm(4, 0))               # lpOverlapped = NULL
    call_import(a, "WriteFile")
    a.emit(enc.ldp(19, 20, SP, 16))
    a.emit(enc.ldp(FP, LR, SP, 80, "post"))
    a.emit(enc.ret())


def emit_print_and_exit(a: Assembler, print_u64: Label) -> None:
    """``print_u64(x19); ExitProcess(w19)`` -- the common tail of the value-printing programs."""
    a.emit(enc.mov_reg(0, 19))
    a.bl(print_u64)
    a.emit(enc.mov_reg(0, 19, False))
    call_import(a, "ExitProcess")
    a.emit(enc.brk(0))


# --------------------------------------------------------------------------- #
# The programs                                                                #
# --------------------------------------------------------------------------- #


@dataclass
class Program:
    name: str
    build: Callable[[Unit], None]
    expected_stdout: bytes
    expected_exit: int


def build_hello(u: Unit) -> None:
    rdata = u.add_section(".rdata", RDATA)
    rdata.define_symbol("msg")
    rdata.emit_bytes(HELLO_BYTES)

    a = u.text
    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))       # [sp+16] = bytes written
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.movn(0, 10, 0, False))             # w0 = -11
    call_import(a, "GetStdHandle")                # x0 = hStdOut
    a.adrp_sym(1, "msg")
    a.add_lo12_sym(1, 1, "msg")                   # x1 = msg
    a.emit_words(enc.mov_imm(2, len(HELLO_BYTES), False))
    a.emit(enc.add_imm(3, SP, 16))                # x3 = &written
    a.emit_words(enc.mov_imm(4, 0))               # x4 = NULL
    call_import(a, "WriteFile")
    a.emit_words(enc.mov_imm(0, 0, False))
    call_import(a, "ExitProcess")
    a.emit(enc.brk(0))


def build_sum(u: Unit) -> None:
    a = u.text
    a.define_symbol("_start")
    # Frame: [sp] x29/x30, [sp+16] x19/x20, [sp+32] written, [sp+48..sp+80) buffer.
    a.emit(enc.stp(FP, LR, SP, -80, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.stp(19, 20, SP, 16))
    a.emit_words(enc.mov_imm(9, 0))               # x9 = sum
    a.emit_words(enc.mov_imm(10, 1))              # x10 = i
    loop = a.label("loop")
    a.emit(enc.add_reg(9, 9, 10))
    a.emit(enc.add_imm(10, 10, 1))
    a.emit(enc.cmp_imm(10, 100))
    a.b_cond("le", loop)
    a.emit(enc.mov_reg(19, 9))                    # x19 = 5050 (callee-saved across calls)
    a.emit(enc.movn(0, 10, 0, False))
    call_import(a, "GetStdHandle")
    a.emit(enc.mov_reg(20, 0))                    # x20 = handle
    emit_decimal(a, 19, 80)                       # x1 = "5050\n", x2 = 5
    a.emit(enc.mov_reg(0, 20))
    a.emit(enc.add_imm(3, SP, 32))
    a.emit_words(enc.mov_imm(4, 0))
    call_import(a, "WriteFile")
    a.emit(enc.and_imm(0, 19, 0xFF, False))       # w0 = sum & 0xFF
    call_import(a, "ExitProcess")
    a.emit(enc.brk(0))


def build_fib(u: Unit) -> None:
    a = u.text
    fib = a.new_label("fib")
    print_u64 = a.new_label("print_u64")

    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -16, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit_words(enc.mov_imm(0, 20))
    a.bl(fib)                                     # x0 = fib(20)
    a.bl(print_u64)
    a.emit_words(enc.mov_imm(0, 0, False))
    call_import(a, "ExitProcess")
    a.emit(enc.brk(0))

    # fib(n): n < 2 ? n : fib(n-1) + fib(n-2); frame keeps x19 = n, x20 = fib(n-1).
    a.bind(fib)
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.stp(19, 20, SP, 16))
    a.emit(enc.mov_reg(19, 0))
    a.emit(enc.cmp_imm(0, 2))
    done = a.new_label("fib.done")
    a.b_cond("lo", done)
    a.emit(enc.sub_imm(0, 19, 1))
    a.bl(fib)
    a.emit(enc.mov_reg(20, 0))
    a.emit(enc.sub_imm(0, 19, 2))
    a.bl(fib)
    a.emit(enc.add_reg(0, 0, 20))
    a.bind(done)
    a.emit(enc.ldp(19, 20, SP, 16))
    a.emit(enc.ldp(FP, LR, SP, 32, "post"))
    a.emit(enc.ret())

    emit_print_u64(a, print_u64)


def build_float(u: Unit) -> None:
    rdata = u.add_section(".rdata", RDATA)
    rdata.align(8, fill_nop=False)
    rdata.define_symbol("three_and_a_half")
    rdata.emit_u64(struct.unpack("<Q", struct.pack("<d", 3.5))[0])

    a = u.text
    print_u64 = a.new_label("print_u64")
    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.str_imm(19, SP, 16))
    a.adrp_sym(0, "three_and_a_half")
    a.add_lo12_sym(0, 0, "three_and_a_half")
    a.emit(enc.ldr_fp(0, 0, 0, True))             # d0 = 3.5
    a.emit_words(enc.mov_imm(1, struct.unpack("<Q", struct.pack("<d", 2.0))[0]))
    a.emit(enc.fmov_from_gp(1, 1, True))          # d1 = 2.0
    a.emit(enc.fmul(0, 0, 1, True))               # d0 = 7.0
    a.emit(enc.fcvtzs(0, 0, True, True))          # x0 = 7
    a.emit(enc.mov_reg(19, 0))
    emit_print_and_exit(a, print_u64)             # prints "7\n", exit 7
    emit_print_u64(a, print_u64)


def build_data(u: Unit) -> None:
    data = u.add_section(".data", DATA)
    data.define_symbol("counter")
    data.emit_u64(0)
    data.define_symbol("copy")                    # at +8: a non-zero :lo12: offset
    data.emit_u64(0)

    a = u.text
    print_u64 = a.new_label("print_u64")
    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.str_imm(19, SP, 16))
    a.emit_words(enc.mov_imm(9, 10))              # x9 = iterations left
    loop = a.label("loop")
    a.adrp_sym(10, "counter")
    a.add_lo12_sym(10, 10, "counter")             # x10 = &counter
    a.emit(enc.ldr_imm(11, 10, 0, 8))
    a.emit(enc.add_imm(11, 11, 1))
    a.emit(enc.str_imm(11, 10, 0, 8))             # counter += 1
    a.emit(enc.subs_imm(9, 9, 1))
    a.b_cond("ne", loop)
    a.adrp_sym(10, "counter")
    a.ldr_lo12_sym(11, 10, "counter", 8)          # x11 = counter  (ldr Xt, [Xn, :lo12:sym])
    a.str_lo12_sym(11, 10, "copy", 8)             # copy = counter (str Xt, [Xn, :lo12:sym+8])
    a.ldr_lo12_sym(19, 10, "copy", 8)             # x19 = copy
    emit_print_and_exit(a, print_u64)             # prints "10\n", exit 10
    emit_print_u64(a, print_u64)


#: .bss layout: 0x1000 bytes of padding, then ``slot`` (so the store lands on the
#: section's second page, which the loader must have committed and zeroed).
BSS_SLOT_OFFSET = 0x1008
BSS_SIZE = 0x1010
#: .data: 8 initialised bytes plus a 0x1000-byte zero-filled tail (VirtualSize > SizeOfRawData);
#: ``tail`` lives in that tail and must read as zero.
DATA_ZERO_FILL = 0x1000
DATA_TAIL_OFFSET = 8 + 0x800
#: NOP padding that pushes print_u64 onto the second page of .text.
TEXT_PAD_BYTES = 0x1200


def build_bss(u: Unit) -> None:
    data = u.add_section(".data", DATA, zero_fill=DATA_ZERO_FILL)
    data.define_symbol("marker")
    data.emit_u64(0x1122334455667788)
    data.symbols_defined["tail"] = DATA_TAIL_OFFSET  # inside the zero-filled tail (no bytes emitted)

    bss = u.add_section(".bss", BSS, uninitialized=True)
    bss.emit_bytes(bytes(BSS_SLOT_OFFSET))
    bss.define_symbol("slot")
    bss.emit_u64(0)
    assert len(bss) == BSS_SIZE

    a = u.text
    print_u64 = a.new_label("print_u64")
    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.str_imm(19, SP, 16))
    a.emit_words(enc.mov_imm(9, 42))
    a.adrp_sym(10, "slot")
    a.add_lo12_sym(10, 10, "slot")                # x10 = &slot (bss, second page)
    a.emit(enc.ldr_imm(11, 10, 0, 8))             # x11 = slot (loader-zeroed: 0)
    a.emit(enc.add_reg(9, 9, 11))
    a.emit(enc.str_imm(9, 10, 0, 8))              # slot = 42
    a.adrp_sym(12, "tail")
    a.ldr_lo12_sym(12, 12, "tail", 8)             # x12 = tail (zero_fill region: 0)
    a.adrp_sym(13, "marker")
    a.ldr_lo12_sym(13, 13, "marker", 8)           # x13 = 0x1122334455667788
    a.emit_words(enc.mov_imm(14, 0x1122334455667788))
    a.emit(enc.sub_reg(13, 13, 14))               # x13 = 0 iff .data was loaded intact
    a.adrp_sym(10, "slot")
    a.ldr_lo12_sym(19, 10, "slot", 8)             # x19 = slot (42)
    a.emit(enc.add_reg(19, 19, 12))
    a.emit(enc.add_reg(19, 19, 13))               # x19 = 42 + 0 + 0
    emit_print_and_exit(a, print_u64)             # prints "42\n", exit 42
    a.align(16)
    while len(a) < TEXT_PAD_BYTES:
        a.emit(enc.nop())
    emit_print_u64(a, print_u64)                  # on the second page of .text


def build_pcrel(u: Unit) -> None:
    """PC-relative corner cases: ``.rdata`` is laid out BEFORE ``.text`` so every ADRP to it
    has a negative page delta; ``print_u64`` is reached through a ``bl_sym`` (BRANCH26)
    fixup instead of a label; literals inside ``.text`` are read with ``ldr`` (literal)
    and ``adr``.  Computes 5000 + 500 + 55 = 5555, prints it, exits 5555 & 0xFF = 179."""
    rdata = u.add_section(".rdata", RDATA)
    u.reorder([".rdata", ".text"])
    rdata.define_symbol("value")
    rdata.emit_u64(5000)

    a = u.text
    lit = a.new_label("lit")
    lit2 = a.new_label("lit2")
    print_u64 = a.new_label("print_u64")
    a.define_symbol("_start")
    a.emit(enc.stp(FP, LR, SP, -32, "pre"))
    a.emit(enc.mov_sp(FP, SP))
    a.emit(enc.str_imm(19, SP, 16))
    a.adrp_sym(0, "value")                        # negative page delta (.rdata is below .text)
    a.ldr_lo12_sym(0, 0, "value", 8)              # x0 = 5000
    a.ldr_literal(1, lit)                         # x1 = 500   (ldr Xt, label)
    a.adr(2, lit2)                                # x2 = &lit2 (adr)
    a.emit(enc.ldr_imm(2, 2, 0, 8))               # x2 = 55
    a.emit(enc.add_reg(19, 0, 1))
    a.emit(enc.add_reg(19, 19, 2))                # x19 = 5555
    a.emit(enc.mov_reg(0, 19))
    a.bl_sym("print_u64")                         # BRANCH26 fixup to a symbol in this section
    a.emit(enc.and_imm(0, 19, 0xFF, False))       # w0 = 179
    call_import(a, "ExitProcess")
    a.emit(enc.brk(0))
    a.align(8)
    a.bind(lit)
    u.text_u64(500)
    a.bind(lit2)
    u.text_u64(55)
    emit_print_u64(a, print_u64)
    a.define_symbol("print_u64", print_u64)


PROGRAMS: List[Program] = [
    Program("hello", build_hello, HELLO_BYTES, 0),
    Program("sum", build_sum, b"5050\n", 5050 & 0xFF),
    Program("fib", build_fib, b"6765\n", 0),
    Program("float", build_float, b"7\n", 7),
    Program("data", build_data, b"10\n", 10),
    Program("bss", build_bss, b"42\n", 42),
    Program("pcrel", build_pcrel, b"5555\n", 5555 & 0xFF),
]


# --------------------------------------------------------------------------- #
# Building, listing, running                                                  #
# --------------------------------------------------------------------------- #


@dataclass
class Built:
    program: Program
    unit: Unit
    result: LinkResult
    exe_path: str
    lst_path: str


def listing(unit: Unit, result: LinkResult) -> str:
    """Disassembly of the final (fixed-up) ``.text`` plus a section/symbol map."""
    lines: List[str] = [f"; {unit.name}.exe  --  image base {result.image_base:#x}, entry RVA {result.entry_rva:#x}", ""]
    for name, rva, size, off in zip(result.section_names, result.section_rvas, result.section_virtual_sizes, result.section_file_offsets):
        lines.append(f"; section {name:<8} rva {rva:#08x}  size {size:#06x}  file {off:#08x}")
    lines.append("")
    for sym, rva in sorted(result.symbol_rvas.items(), key=lambda kv: kv[1]):
        lines.append(f"; symbol  {sym:<24} rva {rva:#08x}")
    lines.append("")

    text = unit.text
    text_index = result.section_names.index(".text")
    text_rva = result.section_rvas[text_index]
    file_off = result.section_file_offsets[text_index]
    code = result.image[file_off:file_off + len(text)]
    by_offset: Dict[int, List[str]] = {}
    for label, off in text.labels.items():
        by_offset.setdefault(off, []).append(label)
    fixup_at = {fx.offset: fx for fx in text.fixups}
    nop_run = 0
    skip_until = 0
    for off in range(0, len(code) - len(code) % 4, 4):
        for label in by_offset.get(off, ()):
            lines.append(f"{label}:")
        if off < skip_until:
            continue
        if unit.is_text_data(off):
            value = int.from_bytes(code[off:off + 8], "little")
            lines.append(f"  {text_rva + off:08x}  {value:016x}  .quad {value:#x}")
            skip_until = off + 8
            continue
        word = int.from_bytes(code[off:off + 4], "little")
        if word == enc.nop() and off not in by_offset:
            nop_run += 1
            if nop_run > 2:
                continue  # collapse padding
        else:
            if nop_run > 2:
                lines.append(f"  ... {nop_run - 2} more nop(s)")
            nop_run = 0
        line = f"  {text_rva + off:08x}  {word:08x}  {arm64_decoder.disasm(word)}"
        fx = fixup_at.get(off)
        if fx is not None:
            target = result.symbol_rvas[fx.symbol] + fx.addend
            addend = f"{fx.addend:+d}" if fx.addend else ""
            line += f"    ; {fx.kind} {fx.symbol}{addend} -> rva {target:#x}"
        lines.append(line)
    if nop_run > 2:
        lines.append(f"  ... {nop_run - 2} more nop(s)")
    lines.append("")
    return "\n".join(lines)


def assemble(program: Program) -> Built:
    """Assemble and link ``program`` in memory (nothing is written to disk)."""
    unit = Unit(program.name)
    program.build(unit)
    result = unit.link()
    return Built(program, unit, result, os.path.join(BUILD_DIR, program.name + ".exe"), os.path.join(BUILD_DIR, program.name + ".lst"))


def write_file(path: str, data: bytes, deadline: float = 10.0) -> None:
    """Write ``data`` to ``path``, retrying for a while on sharing violations.

    Antivirus scanners and the emulator's XtaCache service may keep a freshly run
    executable open for a moment after it exited.
    """
    end = time.monotonic() + deadline
    while True:
        try:
            with open(path, "wb") as handle:
                handle.write(data)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.25)


def build_program(program: Program) -> Built:
    """Assemble, link and write ``<name>.exe`` and ``<name>.lst`` into :data:`BUILD_DIR`."""
    built = assemble(program)
    os.makedirs(BUILD_DIR, exist_ok=True)
    write_file(built.exe_path, built.result.image)
    write_file(built.lst_path, listing(built.unit, built.result).encode("utf-8"))
    return built


def describe_exit(code: int) -> str:
    unsigned = code & 0xFFFFFFFF
    name = NTSTATUS_NAMES.get(unsigned)
    return f"{code} ({unsigned:#010x}{', ' + name if name else ''})"


def run_built(built: Built, timeout: float = 60.0) -> "subprocess.CompletedProcess[bytes]":
    return subprocess.run([built.exe_path], capture_output=True, timeout=timeout)


#: ``name -> (expected_stdout, actual_stdout, expected_exit, actual_exit)`` collected for the table.
RESULTS: Dict[str, Tuple[bytes, Optional[bytes], int, Optional[int]]] = {}


class SmokeArm64PE(unittest.TestCase):
    """Build, validate, list and run each program."""

    maxDiff = None

    def build_and_validate(self, program: Program) -> Built:
        built = build_program(program)
        image = pe_inspect.parse_pe(built.result.image)
        report = pe_inspect.validate_pe(image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        # Every import slot the code loads through must live in a writable section:
        # the loader overwrites the IAT with the resolved addresses.
        idata_index = built.result.section_names.index(".idata")
        idata_rva = built.result.section_rvas[idata_index]
        idata_end = idata_rva + built.result.section_virtual_sizes[idata_index]
        for name, rva in built.result.symbol_rvas.items():
            if name.startswith(pe.IMPORT_SYMBOL_PREFIX):
                self.assertTrue(idata_rva <= rva < idata_end, name)
                self.assertEqual(rva % 8, 0, name)
        sec = next(s for s in image.sections if s.name == ".idata")
        self.assertTrue(sec.characteristics & pe_inspect.SCN_MEM_WRITE, ".idata must be writable")
        self.assertEqual(os.path.getsize(built.exe_path), len(built.result.image))
        return built

    def check(self, program: Program) -> None:
        built = self.build_and_validate(program)
        RESULTS[program.name] = (program.expected_stdout, None, program.expected_exit, None)
        if not CAN_RUN:
            self.skipTest(f"host machine {NATIVE!r} cannot execute arm64 images (built and validated only)")
        try:
            proc = run_built(built)
        except OSError as exc:
            winerror = getattr(exc, "winerror", None)
            if winerror == ERROR_EXE_MACHINE_TYPE_MISMATCH:
                self.skipTest(f"host cannot execute {built.exe_path}: {exc}")
            self.fail(f"the OS refused to start {built.exe_path}: {exc} (winerror {winerror}); see {built.lst_path}")
        RESULTS[program.name] = (program.expected_stdout, proc.stdout, program.expected_exit, proc.returncode)
        detail = (
            f"\n{program.name}.exe: exit {describe_exit(proc.returncode)}, expected {program.expected_exit}"
            f"\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}\nlisting: {built.lst_path}"
        )
        self.assertEqual(proc.stdout, program.expected_stdout, detail)
        self.assertEqual(proc.returncode, program.expected_exit, detail)
        self.assertEqual(proc.stderr, b"", detail)

    def test_1_hello(self) -> None:
        self.check(PROGRAMS[0])

    def test_2_sum(self) -> None:
        self.check(PROGRAMS[1])

    def test_3_fib(self) -> None:
        self.check(PROGRAMS[2])

    def test_4_float(self) -> None:
        self.check(PROGRAMS[3])

    def test_5_data(self) -> None:
        self.check(PROGRAMS[4])

    def test_6_bss(self) -> None:
        self.check(PROGRAMS[5])

    def test_7_pcrel(self) -> None:
        self.check(PROGRAMS[6])

    def test_pcrel_image_layout(self) -> None:
        """The pcrel program really has .rdata below .text and a BRANCH26 fixup."""
        built = assemble(PROGRAMS[6])
        names = built.result.section_names
        self.assertLess(names.index(".rdata"), names.index(".text"))
        self.assertLess(built.result.symbol_rvas["value"], built.result.symbol_rvas["_start"])
        self.assertEqual(built.result.entry_rva, built.result.symbol_rvas["_start"])
        kinds = {fx.kind for fx in built.unit.text.fixups}
        self.assertIn("BRANCH26", kinds)
        self.assertIn("PAGE21", kinds)
        # The fixed-up ADRP to `value` must encode a NEGATIVE page delta.
        text_index = names.index(".text")
        file_off = built.result.section_file_offsets[text_index]
        adrp_off = next(fx.offset for fx in built.unit.text.fixups if fx.symbol == "value" and fx.kind == "PAGE21")
        word = int.from_bytes(built.result.image[file_off + adrp_off:file_off + adrp_off + 4], "little")
        decoded = arm64_decoder.decode(word)
        self.assertEqual(decoded.mnemonic, "adrp")
        self.assertLess(decoded.operands["imm"], 0)

    def test_bss_image_layout(self) -> None:
        """The .bss program really exercises what it claims to."""
        built = assemble(PROGRAMS[5])
        names = built.result.section_names
        bss_index, data_index, text_index = names.index(".bss"), names.index(".data"), names.index(".text")
        image = pe_inspect.parse_pe(built.result.image)
        bss_hdr = image.sections[bss_index]
        self.assertEqual(bss_hdr.size_of_raw_data, 0)
        self.assertEqual(bss_hdr.pointer_to_raw_data, 0)
        self.assertEqual(bss_hdr.virtual_size, BSS_SIZE)
        slot = built.result.symbol_rvas["slot"]
        self.assertGreaterEqual(slot - built.result.section_rvas[bss_index], 0x1000)  # second page
        data_hdr = image.sections[data_index]
        self.assertGreater(data_hdr.virtual_size, data_hdr.size_of_raw_data)
        tail = built.result.symbol_rvas["tail"]
        self.assertGreaterEqual(tail, built.result.section_rvas[data_index] + data_hdr.size_of_raw_data)
        print_u64 = built.unit.text.labels["print_u64"]
        self.assertGreaterEqual(print_u64, 0x1000)  # second page of .text
        self.assertNotEqual((built.result.section_rvas[text_index] + print_u64) >> 12, built.result.section_rvas[text_index] >> 12)

    def test_listings_disassemble_cleanly(self) -> None:
        """Every code word of every final .text must be a known instruction to the independent decoder."""
        for program in PROGRAMS:
            built = assemble(program)
            text_index = built.result.section_names.index(".text")
            file_off = built.result.section_file_offsets[text_index]
            code = built.result.image[file_off:file_off + len(built.unit.text)]
            self.assertEqual(len(code) % 4, 0, program.name)
            for off in range(0, len(code), 4):
                if built.unit.is_text_data(off):
                    continue
                word = int.from_bytes(code[off:off + 4], "little")
                decoded = arm64_decoder.decode(word)
                self.assertNotEqual(decoded.mnemonic, "unknown", f"{program.name} +{off:#x}: {word:#010x}")
            text = listing(built.unit, built.result)
            self.assertIn("blr x16", text, program.name)
            self.assertNotIn("unknown", text, program.name)


def result_table() -> str:
    rows = [("program", "expected stdout", "actual stdout", "expected exit", "actual exit", "status")]
    for program in PROGRAMS:
        entry = RESULTS.get(program.name)
        if entry is None:
            rows.append((program.name + ".exe", repr(program.expected_stdout), "-", str(program.expected_exit), "-", "not built"))
            continue
        exp_out, act_out, exp_exit, act_exit = entry
        if act_out is None or act_exit is None:
            status = "built, not run"
            act_out_s, act_exit_s = "-", "-"
        else:
            ok = act_out == exp_out and act_exit == exp_exit
            status = "PASS" if ok else "FAIL"
            act_out_s, act_exit_s = repr(act_out), describe_exit(act_exit) if not ok else str(act_exit)
        rows.append((program.name + ".exe", repr(exp_out), act_out_s, str(exp_exit), act_exit_s, status))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for index, row in enumerate(rows):
        lines.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
        if index == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    print(f"host: {sys.platform} python {sys.version.split()[0]}, native machine {NATIVE:#06x}" if NATIVE else f"host: {sys.platform}")
    print(f"output: {BUILD_DIR}")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SmokeArm64PE)
    runner = unittest.TextTestRunner(verbosity=2 if "-q" not in args else 1)
    outcome = runner.run(suite)
    print()
    print(result_table())
    return 0 if outcome.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
