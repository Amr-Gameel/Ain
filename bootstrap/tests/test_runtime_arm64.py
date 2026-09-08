"""Tests for ``ain.backend.arm64.runtime`` -- the compiler-supplied routines.

Two layers, both of them independent of the module under test:

``RuntimeInSimulator``
    runs the pure routines (``memcpy``/``memset``/``memcmp``/``memeq``,
    ``fmt_int``/``fmt_u64`` and the two Unicode codecs) inside
    ``tests/arm64_sim.py``, the A64 interpreter that shares no code with the
    encoder.  These cases run on any host and pin every corner value the task
    asks for: 0, -1, 2**63-1, -2**63, hexadecimal, memcmp orderings, and
    UTF-8 <-> UTF-16 round trips over ASCII, Arabic, emoji (surrogate pairs),
    the ill-formed sequences and the chunk boundaries.

``RuntimeNative``
    hand-assembles one tiny program per routine, links it with
    ``pe.link``, writes it to ``bootstrap/build/runtime/*.exe`` (plus a ``*.lst``
    disassembly for debugging) and **runs it natively**, asserting stdout,
    stderr and the exit code.  On a host that cannot execute arm64 images the
    programs are still built and validated with ``tests/pe_inspect.py``; only
    the run assertions are skipped.

The console path of ``__ain_write`` is covered by running one program twice:
once with its output redirected to a pipe (``GetConsoleMode`` fails, the exact
UTF-8 bytes go out through ``WriteFile`` and are compared byte for byte) and
once with ``CREATE_NO_WINDOW``, which gives the child a real -- but invisible --
console, so ``GetConsoleMode`` succeeds and the text goes out as UTF-16 through
``WriteConsoleW`` -- with a four-unit conversion window, so the chunking loop
runs hundreds of times.  The second run's output cannot be captured (capturing it
would turn the handle back into a pipe), so it is checked through the exit
code the program computes from the console flag and the byte count
``__ain_write`` returned.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import arm64_decoder  # noqa: E402  (independent disassembler)
import arm64_sim  # noqa: E402  (independent A64 interpreter)
import pe_inspect  # noqa: E402  (independent PE parser)
from ain.backend import pe  # noqa: E402
from ain.backend.arm64 import encoder as enc  # noqa: E402
from ain.backend.arm64 import runtime as rt  # noqa: E402
from ain.backend.arm64.asm import Assembler, apply_fixup  # noqa: E402
from ain.program import TRAP_EXIT_CODE, EntryKind  # noqa: E402
from smoke_arm64_pe import CAN_RUN, NATIVE, describe_exit, write_file  # noqa: E402

BUILD_DIR = os.path.join(BOOTSTRAP, "build", "runtime")
IMAGE_BASE = pe.DEFAULT_IMAGE_BASE
SP, FP, LR = enc.SP, enc.FP, enc.LR

#: A hidden console for the child, so ``GetConsoleMode`` succeeds without a window.
CREATE_NO_WINDOW = 0x08000000

#: The messages every test image puts in ``__ain_trap_messages``.
DEFAULT_TRAP_MESSAGES: Tuple[str, ...] = ("رسالة الفخ رقم صفر", "الفهرس بره المدى")


# --------------------------------------------------------------------------- #
# Assembling a test program                                                    #
# --------------------------------------------------------------------------- #


@dataclass
class Frame:
    """The same frame shape the runtime uses, for the test programs' own code."""

    saved: Tuple[int, ...] = ()
    locals_size: int = 0

    @property
    def locals_base(self) -> int:
        return 8 * len(self.saved)

    @property
    def rest(self) -> int:
        return (self.locals_base + self.locals_size + 15) & ~15

    def prologue(self, a: Assembler) -> None:
        a.emit(enc.stp(FP, LR, SP, -16, "pre"))
        a.emit(enc.mov_sp(FP, SP))
        if self.rest:
            a.emit(enc.sub_imm(SP, SP, self.rest))
        for i, reg in enumerate(self.saved):
            a.emit(enc.str_imm(reg, SP, 8 * i, 8))

    def epilogue(self, a: Assembler) -> None:
        for i, reg in enumerate(self.saved):
            a.emit(enc.ldr_imm(reg, SP, 8 * i, 8))
        if self.rest:
            a.emit(enc.add_imm(SP, SP, self.rest))
        a.emit(enc.ldp(FP, LR, SP, 16, "post"))
        a.emit(enc.ret())


def mov(a: Assembler, rd: int, value: int, is64: bool = True) -> None:
    a.emit_words(enc.mov_imm(rd, value, is64))


def addr_of(a: Assembler, rd: int, symbol: str) -> None:
    a.adrp_sym(rd, symbol)
    a.add_lo12_sym(rd, rd, symbol)


class Unit:
    """One test executable: ``.text`` + ``.rdata`` + ``.data``, plus the runtime."""

    def __init__(
        self,
        name: str,
        *,
        trap_messages: Sequence[str] = DEFAULT_TRAP_MESSAGES,
        trap_message_count: Optional[int] = None,
        utf16_chunk_units: int = 512,
    ) -> None:
        self.name = name
        self.text = Assembler(section_index=0)
        self.rdata = Assembler(section_index=1)
        self.data = Assembler(section_index=2)
        self.trap_messages = list(trap_messages)
        self.runtime = rt.Runtime(
            text=self.text,
            data=self.data,
            trap_message_count=trap_message_count,
            utf16_chunk_units=utf16_chunk_units,
        )
        self._blobs = 0
        self._buffers = 0
        self.newline = self.blob(b"\n")[0]

    # -- data ------------------------------------------------------------

    def blob(self, data: bytes | str) -> Tuple[str, int]:
        """Intern ``data`` in ``.rdata``; return ``(symbol, byte length)``."""
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        symbol = f"blob{self._blobs}"
        self._blobs += 1
        self.rdata.align(8, fill_nop=False)
        self.rdata.define_symbol(symbol)
        self.rdata.emit_bytes(raw)
        return symbol, len(raw)

    def buffer(self, size: int) -> str:
        """A zeroed, writable buffer in ``.data``; return its symbol."""
        symbol = f"buf{self._buffers}"
        self._buffers += 1
        self.data.align(16, fill_nop=False)
        self.data.define_symbol(symbol)
        self.data.emit_bytes(bytes(size))
        return symbol

    # -- helpers the programs call ---------------------------------------

    def emit_print_int(self) -> None:
        """``print_int(x0)``: the signed decimal of x0 and a newline, to stdout."""
        a = self.text
        a.align(4)
        a.define_symbol("print_int")
        frame = Frame((19, 20), locals_size=32)
        buf = frame.locals_base
        frame.prologue(a)
        a.emit(enc.mov_reg(19, 0))
        a.emit(enc.add_imm(0, SP, buf))
        a.emit(enc.mov_reg(1, 19))
        mov(a, 2, 1)                                  # signed
        mov(a, 3, 10)
        mov(a, 4, 0)
        a.bl_sym(rt.FMT_INT_SYMBOL)
        a.emit(enc.mov_reg(2, 0))
        mov(a, 0, rt.STD_OUTPUT)
        a.emit(enc.add_imm(1, SP, buf))
        a.bl_sym(rt.WRITE_SYMBOL)
        mov(a, 0, rt.STD_OUTPUT)
        addr_of(a, 1, self.newline)
        mov(a, 2, 1)
        a.bl_sym(rt.WRITE_SYMBOL)
        frame.epilogue(a)

    def emit_write_blob(self, kind: int, symbol: str, length: int) -> None:
        """``__ain_write(kind, symbol, length)``; leaves the byte count in x0."""
        a = self.text
        mov(a, 0, kind)
        addr_of(a, 1, symbol)
        mov(a, 2, length)
        a.bl_sym(rt.WRITE_SYMBOL)

    # -- linking ----------------------------------------------------------

    def finish(
        self,
        *,
        entry_symbol: str = "main",
        entry_kind: EntryKind = EntryKind.EXIT_CODE,
        result_handler: Optional[str] = None,
    ) -> None:
        messages = [self.blob(text) for text in self.trap_messages]
        rt.emit_trap_message_table(self.rdata, messages)
        self.runtime.emit_all(
            entry_symbol=entry_symbol, entry_kind=entry_kind, result_handler=result_handler
        )

    def link(self) -> pe.LinkResult:
        sections: List[pe.Section] = []
        symbols: Dict[str, Tuple[int, int]] = {}
        fixups: List[object] = []
        table = ((".text", self.text, pe.TEXT), (".rdata", self.rdata, pe.RDATA), (".data", self.data, pe.DATA))
        for index, (name, asm, characteristics) in enumerate(table):
            assert asm.section_index == index
            sections.append(pe.Section(name, bytearray(asm.finalize()), characteristics))
            for symbol, offset in asm.symbols_defined.items():
                if symbol in symbols:
                    raise ValueError(f"{self.name}: symbol {symbol!r} defined twice")
                symbols[symbol] = (index, offset)
            fixups.extend(asm.fixups)
        return pe.link(
            machine="arm64",
            sections=sections,
            symbols=symbols,
            imports=rt.merge_imports({}),
            entry_symbol=rt.START_SYMBOL,
            fixups=fixups,
            apply_fixup=apply_fixup,
            image_base=IMAGE_BASE,
        )


def listing(unit: Unit, result: pe.LinkResult) -> str:
    """A disassembly of the linked ``.text`` (independent decoder) plus a map."""
    lines = [f"; {unit.name}.exe  image base {result.image_base:#x}  entry rva {result.entry_rva:#x}", ""]
    for name, rva, size in zip(result.section_names, result.section_rvas, result.section_virtual_sizes):
        lines.append(f"; section {name:<8} rva {rva:#08x} size {size:#06x}")
    for symbol, rva in sorted(result.symbol_rvas.items(), key=lambda kv: kv[1]):
        lines.append(f"; symbol  {symbol:<28} rva {rva:#08x}")
    lines.append("")
    index = result.section_names.index(".text")
    text_rva = result.section_rvas[index]
    file_off = result.section_file_offsets[index]
    code = result.image[file_off:file_off + len(unit.text)]
    by_offset: Dict[int, List[str]] = {}
    for label, off in unit.text.labels.items():
        by_offset.setdefault(off, []).append(label)
    fixup_at = {fx.offset: fx for fx in unit.text.fixups}
    for off in range(0, len(code) - len(code) % 4, 4):
        for label in by_offset.get(off, ()):
            lines.append(f"{label}:")
        word = int.from_bytes(code[off:off + 4], "little")
        line = f"  {text_rva + off:08x}  {word:08x}  {arm64_decoder.disasm(word)}"
        fx = fixup_at.get(off)
        if fx is not None:
            line += f"    ; {fx.kind} {fx.symbol}"
        lines.append(line)
    return "\n".join(lines) + "\n"


@dataclass
class Built:
    unit: Unit
    result: pe.LinkResult
    exe_path: str
    lst_path: str


def build_image(unit: Unit) -> Built:
    result = unit.link()
    os.makedirs(BUILD_DIR, exist_ok=True)
    exe_path = os.path.join(BUILD_DIR, unit.name + ".exe")
    lst_path = os.path.join(BUILD_DIR, unit.name + ".lst")
    write_file(exe_path, result.image)
    write_file(lst_path, listing(unit, result).encode("utf-8"))
    return Built(unit, result, exe_path, lst_path)


# --------------------------------------------------------------------------- #
# The simulator harness (pure routines, any host)                              #
# --------------------------------------------------------------------------- #


class Machine:
    """A linked runtime image loaded into ``arm64_sim`` memory, callable by symbol."""

    SENTINEL = 0xDEAD_0000
    STACK = IMAGE_BASE + 0x0080_0000
    HEAP = IMAGE_BASE + 0x0010_0000

    def __init__(self, result: pe.LinkResult) -> None:
        self.result = result
        self.mem: Dict[int, int] = {}
        for rva, file_off, vsize in zip(
            result.section_rvas, result.section_file_offsets, result.section_virtual_sizes
        ):
            if file_off == 0:
                continue
            blob = result.image[file_off:file_off + vsize]
            for i, byte in enumerate(blob):
                self.mem[IMAGE_BASE + rva + i] = byte
        self.heap = self.HEAP

    def alloc(self, data: bytes | int) -> int:
        """Copy ``data`` (or reserve that many zero bytes) into memory; return its address."""
        raw = bytes(data) if isinstance(data, (bytes, bytearray)) else bytes(int(data))
        addr = self.heap
        for i, byte in enumerate(raw):
            self.mem[addr + i] = byte
        self.heap += (len(raw) + 31) & ~15
        return addr

    def read(self, addr: int, count: int) -> bytes:
        return bytes(self.mem.get(addr + i, 0) for i in range(count))

    def call(self, symbol: str, *args: int, limit: int = 5_000_000) -> Tuple[int, int]:
        """Execute ``symbol`` to its ``ret``; return ``(x0, x1)``.

        Also asserts the two ABI invariants that matter here: ``x18`` is never
        touched and ``sp`` comes back where it started.
        """
        state = arm64_sim.State()
        state.mem = dict(self.mem)
        state.sp = self.STACK
        state.x[30] = self.SENTINEL
        state.x[18] = 0x1818_1818
        for i, value in enumerate(args):
            state.x[i] = value & 0xFFFF_FFFF_FFFF_FFFF
        state.pc = IMAGE_BASE + self.result.symbol_rvas[symbol]
        steps = 0
        while state.pc != self.SENTINEL:
            word = int.from_bytes(bytes(state.mem.get(state.pc + i, 0) for i in range(4)), "little")
            state = arm64_sim.step(state, word)
            steps += 1
            if steps > limit:
                raise AssertionError(f"{symbol}: did not return after {limit} instructions")
        assert state.x[18] == 0x1818_1818, f"{symbol} clobbered x18"
        assert state.sp == self.STACK, f"{symbol} left sp at {state.sp:#x}"
        self.mem = state.mem
        return state.x[0], state.x[1]


def signed(value: int) -> int:
    return arm64_sim.sext(value & 0xFFFF_FFFF_FFFF_FFFF, 64)


_MACHINE: Optional[Machine] = None


def machine() -> Machine:
    """A fresh :class:`Machine` over a linked image of the whole runtime."""
    global _MACHINE
    unit = Unit("sim")
    unit.finish(entry_symbol=rt.EXIT_SYMBOL)  # any symbol: the stub is never run here
    result = unit.link()
    _MACHINE = Machine(result)
    return _MACHINE


# --------------------------------------------------------------------------- #
# Unit tests: the module's own contract                                        #
# --------------------------------------------------------------------------- #


class RuntimeModule(unittest.TestCase):
    def test_symbols_are_ascii_and_prefixed(self) -> None:
        names = list(rt.RUNTIME_SYMBOLS) + [
            rt.START_SYMBOL, rt.STATE_SYMBOL, rt.NEWLINE_SYMBOL,
            rt.BAD_TRAP_SYMBOL, rt.TRAP_MESSAGE_TABLE_SYMBOL,
        ]
        for name in names:
            self.assertTrue(name.startswith("__ain_"), name)
            self.assertTrue(name.isascii(), name)

    def test_trap_symbol_is_the_one_program_py_promises(self) -> None:
        from ain import program

        self.assertEqual(rt.TRAP_SYMBOL, program.TRAP_STUB_SYMBOL)

    def test_imports(self) -> None:
        self.assertEqual(rt.imports(), {"kernel32.dll": list(rt.KERNEL32_IMPORTS)})
        for func in ("GetStdHandle", "WriteFile", "WriteConsoleW", "GetConsoleMode",
                     "ReadFile", "ExitProcess", "IsDebuggerPresent", "VirtualAlloc", "VirtualFree"):
            self.assertIn(func, rt.KERNEL32_IMPORTS)

    def test_merge_imports_is_case_insensitive_and_ordered(self) -> None:
        merged = rt.merge_imports({"KERNEL32.DLL": ["WriteFile", "GetLastError"], "user32.dll": ["MessageBoxW"]})
        self.assertEqual(sorted(merged), ["KERNEL32.DLL", "user32.dll"])
        self.assertEqual(merged["KERNEL32.DLL"][:2], ["WriteFile", "GetLastError"])
        self.assertEqual(merged["KERNEL32.DLL"].count("WriteFile"), 1)
        for func in rt.KERNEL32_IMPORTS:
            self.assertIn(func, merged["KERNEL32.DLL"])
        self.assertEqual(merged["user32.dll"], ["MessageBoxW"])

    def test_every_routine_is_defined_once(self) -> None:
        unit = Unit("symbols")
        unit.finish()
        for symbol in rt.RUNTIME_SYMBOLS:
            self.assertIn(symbol, unit.text.symbols_defined, symbol)
        self.assertIn(rt.START_SYMBOL, unit.text.symbols_defined)
        for symbol in (rt.STATE_SYMBOL, rt.NEWLINE_SYMBOL, rt.BAD_TRAP_SYMBOL):
            self.assertIn(symbol, unit.data.symbols_defined, symbol)

    def test_emit_trap_can_be_left_out(self) -> None:
        unit = Unit("notrap")
        unit.runtime.emit_trap = False
        unit.runtime.emit_all()
        self.assertNotIn(rt.TRAP_SYMBOL, unit.text.symbols_defined)
        self.assertNotIn(rt.TRAP_MESSAGE_TABLE_SYMBOL, {fx.symbol for fx in unit.text.fixups})

    def test_result_entry_needs_a_handler(self) -> None:
        unit = Unit("badentry")
        with self.assertRaises(ValueError):
            unit.runtime.emit_start("main", EntryKind.RESULT)

    def test_every_text_word_decodes(self) -> None:
        """The independent disassembler must recognise every emitted word."""
        unit = Unit("decode")
        unit.finish()
        code = unit.text.finalize()
        self.assertEqual(len(code) % 4, 0)
        bad = []
        for off in range(0, len(code), 4):
            word = int.from_bytes(code[off:off + 4], "little")
            text = arm64_decoder.disasm(word)
            if text.startswith(".inst"):
                bad.append(f"{off:#06x}: {text}")
        self.assertEqual(bad, [])

    def test_trap_message_table_layout(self) -> None:
        rdata = Assembler(section_index=1)
        rdata.define_symbol("m0")
        rdata.emit_bytes(b"first")
        rdata.define_symbol("m1")
        rdata.emit_bytes(b"second")
        offset = rt.emit_trap_message_table(rdata, [("m0", 5), ("m1", 6)])
        self.assertEqual(offset % 8, 0)
        blob = rdata.finalize()
        self.assertEqual(int.from_bytes(blob[offset + 8:offset + 16], "little"), 5)
        self.assertEqual(int.from_bytes(blob[offset + 24:offset + 32], "little"), 6)
        # the pointer halves are left to the linker, with a DIR64 fixup each
        self.assertEqual(int.from_bytes(blob[offset:offset + 8], "little"), 0)
        dir64 = [fx for fx in rdata.fixups if fx.kind == pe.DIR64]
        self.assertEqual([(fx.offset, fx.symbol) for fx in dir64], [(offset, "m0"), (offset + 16, "m1")])
        self.assertTrue(all(fx.section_index == 1 for fx in dir64))


# --------------------------------------------------------------------------- #
# The pure routines, in the simulator                                          #
# --------------------------------------------------------------------------- #


class RuntimeInSimulator(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.m = machine()

    # -- memory ----------------------------------------------------------

    def test_memcpy(self) -> None:
        m = self.m
        src = m.alloc(b"hello world")
        dst = m.alloc(16)
        result, _ = m.call(rt.MEMCPY_SYMBOL, dst, src, 11)
        self.assertEqual(result, dst, "memcpy returns dst")
        self.assertEqual(m.read(dst, 12), b"hello world\x00")

    def test_memcpy_zero_length(self) -> None:
        m = self.m
        dst = m.alloc(b"abcd")
        m.call(rt.MEMCPY_SYMBOL, dst, m.alloc(b"ZZZZ"), 0)
        self.assertEqual(m.read(dst, 4), b"abcd")

    def test_memset(self) -> None:
        m = self.m
        buf = m.alloc(8)
        result, _ = m.call(rt.MEMSET_SYMBOL, buf, 0x41, 5)
        self.assertEqual(result, buf)
        self.assertEqual(m.read(buf, 6), b"AAAAA\x00")
        m.call(rt.MEMSET_SYMBOL, buf, 0xFF, 0)
        self.assertEqual(m.read(buf, 6), b"AAAAA\x00")

    def test_memcmp_orderings(self) -> None:
        m = self.m
        abc, abd = m.alloc(b"abc"), m.alloc(b"abd")
        self.assertEqual(signed(m.call(rt.MEMCMP_SYMBOL, abc, abd, 3)[0]), -1)
        self.assertEqual(signed(m.call(rt.MEMCMP_SYMBOL, abd, abc, 3)[0]), 1)
        self.assertEqual(m.call(rt.MEMCMP_SYMBOL, abc, abc, 3)[0], 0)
        self.assertEqual(m.call(rt.MEMCMP_SYMBOL, abc, abd, 2)[0], 0, "only the first n bytes")
        self.assertEqual(m.call(rt.MEMCMP_SYMBOL, abc, abd, 0)[0], 0)

    def test_memcmp_compares_bytes_unsigned(self) -> None:
        """Ruling 41: the value is ``a[i] - b[i]`` over *unsigned* bytes."""
        m = self.m
        high, low = m.alloc(bytes([0xFF])), m.alloc(bytes([0x01]))
        self.assertEqual(signed(m.call(rt.MEMCMP_SYMBOL, high, low, 1)[0]), 254)
        self.assertEqual(signed(m.call(rt.MEMCMP_SYMBOL, low, high, 1)[0]), -254)

    def test_memeq(self) -> None:
        m = self.m
        abc, abd = m.alloc(b"abc"), m.alloc(b"abd")
        self.assertEqual(m.call(rt.MEMEQ_SYMBOL, abc, abc, 3)[0], 1)
        self.assertEqual(m.call(rt.MEMEQ_SYMBOL, abc, abd, 3)[0], 0)
        self.assertEqual(m.call(rt.MEMEQ_SYMBOL, abc, abd, 2)[0], 1)
        self.assertEqual(m.call(rt.MEMEQ_SYMBOL, abc, abd, 0)[0], 1)

    # -- formatting -------------------------------------------------------

    def fmt(self, value: int, is_signed: int = 1, radix: int = 10, upper: int = 0) -> str:
        buf = self.m.alloc(rt.FMT_INT_BUFFER + 8)
        length, _ = self.m.call(rt.FMT_INT_SYMBOL, buf, value, is_signed, radix, upper)
        self.assertLessEqual(length, rt.FMT_INT_BUFFER)
        return self.m.read(buf, length).decode("ascii")

    def test_fmt_int_decimal(self) -> None:
        self.assertEqual(self.fmt(0), "0")
        self.assertEqual(self.fmt(7), "7")
        self.assertEqual(self.fmt(-1), "-1")
        self.assertEqual(self.fmt(2**63 - 1), "9223372036854775807")
        self.assertEqual(self.fmt(-(2**63)), "-9223372036854775808")
        self.assertEqual(self.fmt(-(2**63) + 1), "-9223372036854775807")

    def test_fmt_int_unsigned(self) -> None:
        self.assertEqual(self.fmt(0, 0), "0")
        self.assertEqual(self.fmt(-1, 0), "18446744073709551615")
        self.assertEqual(self.fmt(2**63, 0), "9223372036854775808")

    def test_fmt_int_hex(self) -> None:
        self.assertEqual(self.fmt(0, 0, 16), "0")
        self.assertEqual(self.fmt(255, 0, 16), "ff")
        self.assertEqual(self.fmt(255, 0, 16, 1), "FF")
        self.assertEqual(self.fmt(0xDEADBEEF, 0, 16), "deadbeef")
        self.assertEqual(self.fmt(0xDEADBEEF, 0, 16, 1), "DEADBEEF")
        self.assertEqual(self.fmt(-1, 0, 16), "ffffffffffffffff")
        self.assertEqual(self.fmt(0xFF, 1, 16), "ff", "a positive signed value is unchanged")

    def test_fmt_int_unknown_radix_is_decimal(self) -> None:
        self.assertEqual(self.fmt(255, 0, 8), "255")
        self.assertEqual(self.fmt(255, 0, 0), "255", "radix 0 must not divide by zero")

    def test_fmt_u64(self) -> None:
        buf = self.m.alloc(rt.FMT_INT_BUFFER + 8)
        for value, text in ((0, "0"), (1234567890, "1234567890"), (2**64 - 1, "18446744073709551615")):
            length, _ = self.m.call(rt.FMT_U64_SYMBOL, buf, value)
            self.assertEqual(self.m.read(buf, length).decode("ascii"), text)

    def test_fmt_int_writes_nothing_past_the_length(self) -> None:
        buf = self.m.alloc(bytes([0x7E]) * 40)
        length, _ = self.m.call(rt.FMT_INT_SYMBOL, buf, 42, 1, 10, 0)
        self.assertEqual(length, 2)
        self.assertEqual(self.m.read(buf, 4), b"42\x7e\x7e")

    # -- Unicode ----------------------------------------------------------

    def to_utf16(self, raw: bytes, cap: int = 64) -> Tuple[bytes, int]:
        src = self.m.alloc(raw)
        dst = self.m.alloc(cap * 2)
        units, consumed = self.m.call(rt.UTF8_TO_UTF16_SYMBOL, src, len(raw), dst, cap)
        return self.m.read(dst, units * 2), consumed

    def to_utf8(self, units: bytes, cap: int = 256) -> Tuple[bytes, int]:
        src = self.m.alloc(units)
        dst = self.m.alloc(cap)
        count, consumed = self.m.call(rt.UTF16_TO_UTF8_SYMBOL, src, len(units) // 2, dst, cap)
        return self.m.read(dst, count), consumed

    def test_utf_round_trip(self) -> None:
        samples = [
            "",
            "A",
            "Hello, world!\n",
            "أهلا يا دنيا\n",
            "😀",
            "Aأ😀ب\n",
            "\u0000\u007f\u0080\u07ff\u0800\uffff",   # every UTF-8 length boundary
            "\U00010000\U0010ffff",                   # the ends of the astral planes
            "عين\U0001F600نص",
        ]
        for text in samples:
            with self.subTest(text=text):
                raw = text.encode("utf-8")
                units, consumed = self.to_utf16(raw)
                self.assertEqual(units, text.encode("utf-16-le"))
                self.assertEqual(consumed, len(raw))
                back, used = self.to_utf8(units)
                self.assertEqual(back, raw)
                self.assertEqual(used, len(units) // 2)

    def test_utf8_ill_formed_becomes_replacement(self) -> None:
        cases = {
            b"\xffA": "�A",                    # invalid leading byte
            b"\x80": "�",                      # a stray continuation byte
            b"\xc0\x80": "��",            # overlong NUL
            b"\xe0\x80\x80": "���",  # overlong 3-byte form
            b"\xed\xa0\x80": "���",  # U+D800 encoded as UTF-8
            b"\xf4\x90\x80\x80": "�" * 4,      # above U+10FFFF
            b"\xf0\x9f\x98": "���",  # truncated emoji
            b"\xe0\xa0": "��",            # truncated 3-byte form
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                units, consumed = self.to_utf16(raw)
                self.assertEqual(units, expected.encode("utf-16-le"))
                self.assertEqual(consumed, len(raw))

    def test_utf16_unpaired_surrogates_become_replacement(self) -> None:
        cases = {
            b"\x3d\xd8": ("�".encode("utf-8"), 1),          # a lone high surrogate
            b"\x00\xde": ("�".encode("utf-8"), 1),          # a lone low surrogate
            b"\x3d\xd8\x41\x00": ("�A".encode("utf-8"), 2),  # high surrogate then 'A'
            b"\x00\xde\x3d\xd8": ("��".encode("utf-8"), 2),  # reversed pair
        }
        for units, (expected, used) in cases.items():
            with self.subTest(units=units):
                self.assertEqual(self.to_utf8(units), (expected, used))

    def test_utf8_to_utf16_never_splits_a_surrogate_pair(self) -> None:
        m = self.m
        raw = "😀A".encode("utf-8")
        src, dst = m.alloc(raw), m.alloc(64)
        self.assertEqual(m.call(rt.UTF8_TO_UTF16_SYMBOL, src, len(raw), dst, 1), (0, 0))
        self.assertEqual(m.call(rt.UTF8_TO_UTF16_SYMBOL, src, len(raw), dst, 2), (2, 4))
        self.assertEqual(m.call(rt.UTF8_TO_UTF16_SYMBOL, src, len(raw), dst, 3), (3, 5))

    def test_utf16_to_utf8_stops_on_a_full_buffer(self) -> None:
        m = self.m
        units = "😀A".encode("utf-16-le")
        src, dst = m.alloc(units), m.alloc(64)
        self.assertEqual(m.call(rt.UTF16_TO_UTF8_SYMBOL, src, 3, dst, 3), (0, 0))
        self.assertEqual(m.call(rt.UTF16_TO_UTF8_SYMBOL, src, 3, dst, 4), (4, 2))
        self.assertEqual(m.call(rt.UTF16_TO_UTF8_SYMBOL, src, 3, dst, 5), (5, 3))

    def test_utf_empty_input(self) -> None:
        m = self.m
        dst = m.alloc(16)
        self.assertEqual(m.call(rt.UTF8_TO_UTF16_SYMBOL, m.alloc(b""), 0, dst, 8), (0, 0))
        self.assertEqual(m.call(rt.UTF16_TO_UTF8_SYMBOL, m.alloc(b""), 0, dst, 8), (0, 0))

    def test_chunking_a_long_string_the_way_write_does(self) -> None:
        """Convert 'أهلا😀' repeatedly through a 4-unit window, as __ain_write does."""
        text = "أهلا😀يا دنيا"
        raw = text.encode("utf-8")
        m = self.m
        src, dst = m.alloc(raw), m.alloc(64)
        collected = b""
        offset = 0
        while offset < len(raw):
            units, consumed = m.call(rt.UTF8_TO_UTF16_SYMBOL, src + offset, len(raw) - offset, dst, 4)
            self.assertGreater(units, 0)
            self.assertGreater(consumed, 0)
            collected += m.read(dst, units * 2)
            offset += consumed
        self.assertEqual(collected, text.encode("utf-16-le"))


# --------------------------------------------------------------------------- #
# Native programs                                                              #
# --------------------------------------------------------------------------- #

HELLO = "أهلا يا دنيا\n"
STDERR_TEXT = "خطأ: حاجة وقعت\n"
UNICODE_SAMPLE = "Aأ😀ب\n"


def build_hello(u: Unit) -> None:
    """Write Arabic to stdout and to stderr, checking both byte counts."""
    out, out_len = u.blob(HELLO)
    err, err_len = u.blob(STDERR_TEXT)
    a = u.text
    a.define_symbol("main")
    frame = Frame((19,))
    frame.prologue(a)
    bad = a.new_label("main.bad")
    u.emit_write_blob(rt.STD_OUTPUT, out, out_len)
    a.emit(enc.cmp_imm(0, out_len))
    a.b_cond("ne", bad)
    u.emit_write_blob(rt.STD_ERROR, err, err_len)
    a.emit(enc.cmp_imm(0, err_len))
    a.b_cond("ne", bad)
    mov(a, 0, 0, False)
    frame.epilogue(a)
    a.bind(bad)
    mov(a, 0, 1, False)
    frame.epilogue(a)


FMT_CASES: List[Tuple[int, int, int, int, str]] = [
    (0, 1, 10, 0, "0"),
    (-1, 1, 10, 0, "-1"),
    (2**63 - 1, 1, 10, 0, "9223372036854775807"),
    (-(2**63), 1, 10, 0, "-9223372036854775808"),
    (2**64 - 1, 0, 10, 0, "18446744073709551615"),
    (0xDEADBEEF, 0, 16, 0, "deadbeef"),
    (0xDEADBEEF, 0, 16, 1, "DEADBEEF"),
    (2**64 - 1, 0, 16, 0, "ffffffffffffffff"),
    (255, 0, 16, 0, "ff"),
]
FMT_U64_CASE = 1234567890


def build_fmt(u: Unit) -> None:
    """Format every corner value into a stack buffer and write it out."""
    a = u.text
    a.define_symbol("main")
    frame = Frame((19,), locals_size=32)
    buf = frame.locals_base
    frame.prologue(a)
    for value, is_signed, radix, upper, _text in FMT_CASES:
        a.emit(enc.add_imm(0, SP, buf))
        mov(a, 1, value & 0xFFFF_FFFF_FFFF_FFFF)
        mov(a, 2, is_signed)
        mov(a, 3, radix)
        mov(a, 4, upper)
        a.bl_sym(rt.FMT_INT_SYMBOL)
        a.emit(enc.mov_reg(2, 0))
        mov(a, 0, rt.STD_OUTPUT)
        a.emit(enc.add_imm(1, SP, buf))
        a.bl_sym(rt.WRITE_SYMBOL)
        mov(a, 0, rt.STD_OUTPUT)
        addr_of(a, 1, u.newline)
        mov(a, 2, 1)
        a.bl_sym(rt.WRITE_SYMBOL)
    a.emit(enc.add_imm(0, SP, buf))
    mov(a, 1, FMT_U64_CASE)
    a.bl_sym(rt.FMT_U64_SYMBOL)
    a.emit(enc.mov_reg(2, 0))
    mov(a, 0, rt.STD_OUTPUT)
    a.emit(enc.add_imm(1, SP, buf))
    a.bl_sym(rt.WRITE_SYMBOL)
    mov(a, 0, rt.STD_OUTPUT)
    addr_of(a, 1, u.newline)
    mov(a, 2, 1)
    a.bl_sym(rt.WRITE_SYMBOL)
    mov(a, 0, 0, False)
    frame.epilogue(a)


MEM_EXPECTED = [0, -1, 1, 0, 1, 0, 1, 254]


def build_mem(u: Unit) -> None:
    """memset / memcpy / memcmp / memeq, printing one number per check."""
    u.emit_print_int()
    aaaaa, _ = u.blob(b"AAAAA")
    abc, _ = u.blob(b"abc")
    abd, _ = u.blob(b"abd")
    hello, hello_len = u.blob(b"hello world")
    high, _ = u.blob(bytes([0xFF]))
    low, _ = u.blob(bytes([0x01]))
    scratch = u.buffer(32)
    copy = u.buffer(32)

    a = u.text
    a.align(4)
    a.define_symbol("main")
    frame = Frame((19,))
    frame.prologue(a)

    def compare(symbol: str, left: str, right: str, count: int) -> None:
        addr_of(a, 0, left)
        addr_of(a, 1, right)
        mov(a, 2, count)
        a.bl_sym(symbol)
        a.bl_sym("print_int")

    addr_of(a, 0, scratch)
    mov(a, 1, 0x41)
    mov(a, 2, 5)
    a.bl_sym(rt.MEMSET_SYMBOL)
    compare(rt.MEMCMP_SYMBOL, scratch, aaaaa, 5)     # 0
    compare(rt.MEMCMP_SYMBOL, abc, abd, 3)           # -1
    compare(rt.MEMCMP_SYMBOL, abd, abc, 3)           # 1
    compare(rt.MEMCMP_SYMBOL, abc, abd, 0)           # 0
    compare(rt.MEMEQ_SYMBOL, abc, abc, 3)            # 1
    compare(rt.MEMEQ_SYMBOL, abc, abd, 3)            # 0
    addr_of(a, 0, copy)
    addr_of(a, 1, hello)
    mov(a, 2, hello_len)
    a.bl_sym(rt.MEMCPY_SYMBOL)
    compare(rt.MEMEQ_SYMBOL, copy, hello, hello_len)  # 1
    compare(rt.MEMCMP_SYMBOL, high, low, 1)           # 254
    mov(a, 0, 0, False)
    frame.epilogue(a)


def build_unicode(u: Unit) -> None:
    """UTF-8 -> UTF-16 -> UTF-8 through the runtime, then print the counts."""
    u.emit_print_int()
    raw = UNICODE_SAMPLE.encode("utf-8")
    source, source_len = u.blob(raw)
    utf16 = u.buffer(256)
    utf8 = u.buffer(256)

    a = u.text
    a.align(4)
    a.define_symbol("main")
    frame = Frame((19, 20, 21, 22))
    frame.prologue(a)
    addr_of(a, 0, source)
    mov(a, 1, source_len)
    addr_of(a, 2, utf16)
    mov(a, 3, 128)
    a.bl_sym(rt.UTF8_TO_UTF16_SYMBOL)
    a.emit(enc.mov_reg(19, 0))                        # units
    a.emit(enc.mov_reg(20, 1))                        # bytes consumed
    addr_of(a, 0, utf16)
    a.emit(enc.mov_reg(1, 19))
    addr_of(a, 2, utf8)
    mov(a, 3, 256)
    a.bl_sym(rt.UTF16_TO_UTF8_SYMBOL)
    a.emit(enc.mov_reg(21, 0))                        # bytes written
    a.emit(enc.mov_reg(22, 1))                        # units consumed
    for reg in (19, 20, 21, 22):
        a.emit(enc.mov_reg(0, reg))
        a.bl_sym("print_int")
    addr_of(a, 0, utf8)
    addr_of(a, 1, source)
    mov(a, 2, source_len)
    a.bl_sym(rt.MEMEQ_SYMBOL)
    a.bl_sym("print_int")
    mov(a, 0, rt.STD_OUTPUT)
    addr_of(a, 1, utf8)
    a.emit(enc.mov_reg(2, 21))
    a.bl_sym(rt.WRITE_SYMBOL)
    mov(a, 0, 0, False)
    frame.epilogue(a)


TRAP_BEFORE = "قبل الفخ\n"


def build_trap(u: Unit) -> None:
    """Print a line, then take trap #1 -- which must not return."""
    before, before_len = u.blob(TRAP_BEFORE)
    a = u.text
    a.define_symbol("main")
    frame = Frame(())
    frame.prologue(a)
    u.emit_write_blob(rt.STD_OUTPUT, before, before_len)
    mov(a, 0, 1, False)
    a.bl_sym(rt.TRAP_SYMBOL)
    mov(a, 0, 99, False)                              # never reached
    frame.epilogue(a)


def build_bad_trap(u: Unit) -> None:
    """Trap with an index past the end of the table."""
    a = u.text
    a.define_symbol("main")
    frame = Frame(())
    frame.prologue(a)
    mov(a, 0, 5, False)
    a.bl_sym(rt.TRAP_SYMBOL)
    mov(a, 0, 99, False)
    frame.epilogue(a)


PANIC_TEXT = "وقّف: الدنيا وقعت"


def build_panic(u: Unit) -> None:
    message, message_len = u.blob(PANIC_TEXT)
    a = u.text
    a.define_symbol("main")
    frame = Frame(())
    frame.prologue(a)
    addr_of(a, 0, message)
    mov(a, 1, message_len)
    a.bl_sym(rt.PANIC_SYMBOL)
    mov(a, 0, 99, False)
    frame.epilogue(a)


PAGES_EXPECTED = [0xAB + 0xAB, 0, 1]


def build_pages(u: Unit) -> None:
    """Two pages from VirtualAlloc: store, read back, check zero-fill, release."""
    u.emit_print_int()
    a = u.text
    a.align(4)
    a.define_symbol("main")
    frame = Frame((19, 20, 21))
    frame.prologue(a)
    fail = a.new_label("main.fail")
    mov(a, 0, 2)
    a.bl_sym(rt.ALLOC_PAGES_SYMBOL)
    a.cbz(0, fail)
    a.emit(enc.mov_reg(19, 0))
    mov(a, 9, 0xAB)
    a.emit(enc.str_imm(9, 19, 0, 1))                  # first byte
    mov(a, 10, 2 * rt.PAGE_SIZE - 1)
    a.emit(enc.add_reg(20, 19, 10))
    a.emit(enc.str_imm(9, 20, 0, 1))                  # last byte of the second page
    a.emit(enc.ldr_imm(11, 19, 0, 1))
    a.emit(enc.ldr_imm(12, 20, 0, 1))
    a.emit(enc.add_reg(21, 11, 12))
    a.emit(enc.mov_reg(0, 21))
    a.bl_sym("print_int")                             # 342
    a.emit(enc.ldr_imm(0, 19, 100, 1))                # fresh pages are zeroed
    a.bl_sym("print_int")                             # 0
    a.emit(enc.mov_reg(0, 19))
    mov(a, 1, 2)
    a.bl_sym(rt.FREE_PAGES_SYMBOL)
    a.emit(enc.cmp_imm(0, 0, is64=False))
    a.emit(enc.cset(0, "ne"))
    a.bl_sym("print_int")                             # 1
    mov(a, 0, 0, False)
    frame.epilogue(a)
    a.bind(fail)
    mov(a, 0, 1, False)
    frame.epilogue(a)


def build_read(u: Unit) -> None:
    """Read stdin once, print the count, echo the bytes back."""
    u.emit_print_int()
    buf = u.buffer(256)
    a = u.text
    a.align(4)
    a.define_symbol("main")
    frame = Frame((19,))
    frame.prologue(a)
    mov(a, 0, rt.STD_INPUT)
    addr_of(a, 1, buf)
    mov(a, 2, 256)
    a.bl_sym(rt.READ_SYMBOL)
    a.emit(enc.mov_reg(19, 0))
    a.bl_sym("print_int")
    mov(a, 0, rt.STD_OUTPUT)
    addr_of(a, 1, buf)
    a.emit(enc.mov_reg(2, 19))
    a.bl_sym(rt.WRITE_SYMBOL)
    mov(a, 0, 0, False)
    frame.epilogue(a)


#: Long enough, and with enough surrogate pairs, that a 4-unit conversion window
#: has to loop hundreds of times and meet a pair at every offset inside it.
CONSOLE_TEXT = "عين😀 " * 200 + "\n"


def build_console(u: Unit) -> None:
    """Exit code = 10 * console_state + (all bytes written ? 0 : 1)."""
    out, out_len = u.blob(CONSOLE_TEXT)
    a = u.text
    a.define_symbol("main")
    frame = Frame((19, 20))
    frame.prologue(a)
    mov(a, 0, rt.STD_OUTPUT)
    a.bl_sym(rt.CONSOLE_STATE_SYMBOL)
    a.emit(enc.mov_reg(19, 0))
    u.emit_write_blob(rt.STD_OUTPUT, out, out_len)
    a.emit(enc.mov_reg(20, 0))
    mov(a, 9, 10)
    a.emit(enc.mul(0, 19, 9))
    a.emit(enc.cmp_imm(20, out_len))
    a.emit(enc.cset(9, "ne"))
    a.emit(enc.add_reg(0, 0, 9))
    frame.epilogue(a)


def build_exit_code(u: Unit) -> None:
    a = u.text
    a.define_symbol("main")
    mov(a, 0, 42, False)
    a.emit(enc.ret())


def build_unit_entry(u: Unit) -> None:
    """A ``فاضي`` entry: whatever it leaves in w0, the stub must exit 0."""
    a = u.text
    a.define_symbol("main")
    mov(a, 0, 77, False)
    a.emit(enc.ret())


RESULT_TEXT = "مشكلة: مش لاقي الملف\n"


def build_result_entry(u: Unit) -> None:
    """A ``فاضي والا غ`` entry: the handler prints and picks the exit code."""
    message, message_len = u.blob(RESULT_TEXT)
    a = u.text
    a.define_symbol("main")
    mov(a, 0, 1)                                      # "there is a مشكلة"
    a.emit(enc.ret())
    a.align(4)
    a.define_symbol("result_handler")
    frame = Frame((19,))
    frame.prologue(a)
    done = a.new_label("result_handler.done")
    a.emit(enc.mov_reg(19, 0))
    a.cbz(19, done)
    u.emit_write_blob(rt.STD_ERROR, message, message_len)
    a.bind(done)
    a.emit(enc.cmp_imm(19, 0))
    a.emit(enc.cset(0, "ne"))                         # 1 on مشكلة, 0 on تمام
    frame.epilogue(a)


BIG_WRITE_TEXT = "عين" * 400 + "\n"


def build_big_write(u: Unit) -> None:
    """A string far longer than one UTF-16 chunk, through a 4-unit window."""
    blob, length = u.blob(BIG_WRITE_TEXT)
    a = u.text
    a.define_symbol("main")
    frame = Frame(())
    frame.prologue(a)
    u.emit_write_blob(rt.STD_OUTPUT, blob, length)
    mov(a, 9, length)
    a.emit(enc.cmp_reg(0, 9))
    a.emit(enc.cset(0, "ne"))
    frame.epilogue(a)


# --------------------------------------------------------------------------- #
# Running them                                                                 #
# --------------------------------------------------------------------------- #


class RuntimeNative(unittest.TestCase):
    maxDiff = None

    def build(self, name: str, builder, **kwargs) -> Built:
        entry_kind = kwargs.pop("entry_kind", None)
        unit = Unit(name, **kwargs)
        builder(unit)
        unit.finish(
            entry_kind=EntryKind.EXIT_CODE if entry_kind is None else entry_kind,
            result_handler="result_handler" if entry_kind is EntryKind.RESULT else None,
        )
        built = build_image(unit)
        image = pe_inspect.parse_pe(built.result.image)
        report = pe_inspect.validate_pe(image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        return built

    def run_exe(
        self,
        built: Built,
        *,
        stdin: bytes = b"",
        timeout: float = 60.0,
        creationflags: int = 0,
        capture: bool = True,
    ) -> "subprocess.CompletedProcess[bytes]":
        if not CAN_RUN:
            self.skipTest(f"host machine {NATIVE!r} cannot execute arm64 images (built and validated only)")
        kwargs = {"timeout": timeout, "creationflags": creationflags}
        if capture:
            kwargs.update(input=stdin, capture_output=True)
        # Without `capture` nothing is redirected at all: redirecting even one
        # stream sets STARTF_USESTDHANDLES, which makes Windows hand the child
        # the *parent's* handles for the other two -- and then the new console
        # CREATE_NO_WINDOW made is not what GetStdHandle returns.
        try:
            return subprocess.run([built.exe_path], **kwargs)  # type: ignore[arg-type]
        except OSError as exc:
            self.fail(f"the OS refused to start {built.exe_path}: {exc}; see {built.lst_path}")

    def check(
        self,
        name: str,
        builder,
        *,
        stdout: bytes = b"",
        stderr: bytes = b"",
        exit_code: int = 0,
        stdin: bytes = b"",
        **kwargs,
    ) -> "subprocess.CompletedProcess[bytes]":
        built = self.build(name, builder, **kwargs)
        proc = self.run_exe(built, stdin=stdin)
        detail = (
            f"\n{name}.exe: exit {describe_exit(proc.returncode)} (expected {exit_code})"
            f"\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}\nlisting: {built.lst_path}"
        )
        self.assertEqual(proc.stdout, stdout, detail)
        self.assertEqual(proc.stderr, stderr, detail)
        self.assertEqual(proc.returncode, exit_code, detail)
        return proc

    # -- the programs -----------------------------------------------------

    def test_write_utf8_to_a_pipe(self) -> None:
        """Redirected output is the exact UTF-8 bytes (the WriteFile path)."""
        self.check(
            "write",
            build_hello,
            stdout=HELLO.encode("utf-8"),
            stderr=STDERR_TEXT.encode("utf-8"),
        )

    def test_write_longer_than_one_utf16_chunk(self) -> None:
        self.check("bigwrite", build_big_write, stdout=BIG_WRITE_TEXT.encode("utf-8"), utf16_chunk_units=4)

    def test_write_to_a_real_console(self) -> None:
        """CREATE_NO_WINDOW gives the child a console, so WriteConsoleW runs.

        Its output goes to that console and cannot be captured (capturing it
        would make the handle a pipe again), so the program reports what
        happened through its exit code: ``10`` = console detected and every byte
        written, ``20`` = the handle was not a console after all.
        """
        built = self.build("console", build_console, utf16_chunk_units=4)
        piped = self.run_exe(built)
        self.assertEqual(piped.stdout, CONSOLE_TEXT.encode("utf-8"))
        self.assertEqual(piped.returncode, 20, "a pipe must take the WriteFile path")
        console = self.run_exe(built, creationflags=CREATE_NO_WINDOW, capture=False)
        if console.returncode == 20:
            self.skipTest("this session gave the child process no console; the WriteFile path ran instead")
        self.assertEqual(
            console.returncode,
            10,
            f"console run: exit {describe_exit(console.returncode)}; see {built.lst_path}",
        )

    def test_fmt_int(self) -> None:
        expected = "".join(text + "\n" for *_ignored, text in FMT_CASES) + f"{FMT_U64_CASE}\n"
        self.check("fmt", build_fmt, stdout=expected.encode("ascii"))

    def test_memory_routines(self) -> None:
        expected = "".join(f"{value}\n" for value in MEM_EXPECTED)
        self.check("mem", build_mem, stdout=expected.encode("ascii"))

    def test_unicode_round_trip(self) -> None:
        raw = UNICODE_SAMPLE.encode("utf-8")
        units = UNICODE_SAMPLE.encode("utf-16-le")
        expected = f"{len(units) // 2}\n{len(raw)}\n{len(raw)}\n{len(units) // 2}\n1\n".encode("ascii") + raw
        self.check("unicode", build_unicode, stdout=expected)

    def test_trap(self) -> None:
        self.check(
            "trap",
            build_trap,
            stdout=TRAP_BEFORE.encode("utf-8"),
            stderr=(DEFAULT_TRAP_MESSAGES[1] + "\n").encode("utf-8"),
            exit_code=TRAP_EXIT_CODE,
        )

    def test_trap_with_an_index_past_the_table(self) -> None:
        self.check(
            "badtrap",
            build_bad_trap,
            stderr=(rt.BAD_TRAP_MESSAGE + "\n").encode("utf-8"),
            exit_code=TRAP_EXIT_CODE,
            trap_message_count=2,
        )

    def test_panic(self) -> None:
        self.check(
            "panic",
            build_panic,
            stderr=(PANIC_TEXT + "\n").encode("utf-8"),
            exit_code=TRAP_EXIT_CODE,
        )

    def test_alloc_pages(self) -> None:
        expected = "".join(f"{value}\n" for value in PAGES_EXPECTED)
        self.check("pages", build_pages, stdout=expected.encode("ascii"))

    def test_read_from_stdin(self) -> None:
        self.check("read", build_read, stdin=b"hello\n", stdout=b"6\nhello\n")

    def test_read_at_end_of_file(self) -> None:
        self.check("read_eof", build_read, stdin=b"", stdout=b"0\n")

    def test_entry_exit_code(self) -> None:
        self.check("exit42", build_exit_code, exit_code=42)

    def test_entry_unit_always_exits_zero(self) -> None:
        self.check("exit0", build_unit_entry, exit_code=0, entry_kind=EntryKind.UNIT)

    def test_entry_result(self) -> None:
        self.check(
            "result",
            build_result_entry,
            stderr=RESULT_TEXT.encode("utf-8"),
            exit_code=1,
            entry_kind=EntryKind.RESULT,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
