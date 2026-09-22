"""The compiler-supplied machine code every عين-٠ program needs (arm64/Windows).

The code generator emits calls to a handful of routines that the language cannot
express in عين-٠ itself -- writing bytes to a handle, formatting an integer,
copying memory, taking a trap, leaving the process.  This module emits those
routines with :class:`ain.backend.arm64.asm.Assembler`, so ``codegen.py`` only
has to call :meth:`Runtime.emit_all` once and then ``bl`` the documented
symbols.

Everything here follows the Windows ARM64 calling convention: integer arguments
in ``x0``-``x7``, results in ``x0``, ``x19``-``x28`` callee-saved, ``x29``/``x30``
the frame pair, ``sp`` 16-byte aligned at every instruction boundary, and
``x18`` (the TEB pointer) never touched.  ``x9``-``x15`` are the scratch
registers used inside the routines; ``x16``/``x17`` are the intra-procedure
scratch pair the IAT call sequence needs.

Symbols
-------

Every symbol is ASCII and starts with ``__ain_`` so it can never collide with a
mangled Arabic name.  ``kind`` is always one of :data:`STD_INPUT` (0),
:data:`STD_OUTPUT` (1), :data:`STD_ERROR` (2).

==================================== ==========================================
``__ain_start``                      the image entry point (§10 of ARCHITECTURE)
``__ain_init``                       ``()`` -- fetch and cache the three
                                     standard handles
``__ain_exit(code)``                 ``ExitProcess(code)``; never returns
``__ain_get_std_handle(kind)``       ``-> HANDLE`` (cached)
``__ain_console_state(kind)``        ``-> 1`` console, ``2`` not a console
``__ain_write(kind, ptr, len)``      ``-> bytes written``
``__ain_read(kind, ptr, cap)``       ``-> bytes read`` (0 at end of file)
``__ain_memcpy(dst, src, n)``        ``-> dst``
``__ain_memset(dst, byte, n)``       ``-> dst``
``__ain_memcmp(a, b, n)``            ``-> 0``, else ``a[i] - b[i]`` as ``ص٣٢``
``__ain_memeq(a, b, n)``             ``-> 1`` equal, ``0`` different
``__ain_fmt_int(buf, val, signed,``  ``-> length`` written at ``buf``
``           radix, upper)``
``__ain_fmt_u64(buf, val)``          ``-> length`` (unsigned decimal)
``__ain_trap(index)``                the trap routine of §7; never returns
``__ain_panic(ptr, len)``            ``وقّف`` with a ready message; never returns
``__ain_alloc_pages(n)``             ``-> ptr`` or 0 (``VirtualAlloc``)
``__ain_free_pages(ptr, n)``         ``-> BOOL`` (``VirtualFree``, ``MEM_RELEASE``)
``__ain_utf8_to_utf16(s, n, d, cap)``  ``-> x0`` units written, ``x1`` bytes read
``__ain_utf16_to_utf8(s, n, d, cap)``  ``-> x0`` bytes written, ``x1`` units read
==================================== ==========================================

Two symbols the *caller* must supply:

``__ain_trap_messages``
    an array of ``{ptr, len}`` pairs (16 bytes each) in ``.rdata``, indexed by
    ``trap_id``; :func:`emit_trap_message_table` builds one.  Only needed when
    ``__ain_trap`` is emitted (the default).
the entry function
    whatever symbol is passed to :meth:`Runtime.emit_start`.

Sections
--------

:class:`Runtime` writes code into one assembler (``.text``) and a 66-byte
mutable block into another (``.data`` -- it *must* be writable, the standard
handles are cached there).

Console versus file
-------------------

``__ain_write`` asks ``GetConsoleMode`` once per handle: when it succeeds the
handle is a console and the bytes go out as UTF-16 through ``WriteConsoleW``
(chunked through a stack buffer, whole scalar values only), otherwise the UTF-8
bytes go out unchanged through ``WriteFile``.  That is ruling 25 / Part 6 §4:
Arabic prints on a console whatever the code page, and redirected output stays
byte-exact so the golden tests can compare it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from ...program import TRAP_BRK_IMM, TRAP_EXIT_CODE, TRAP_STUB_SYMBOL, EntryKind
from .. import pe
from . import encoder as enc
from .asm import Assembler, Fixup

__all__ = [
    "STD_INPUT",
    "STD_OUTPUT",
    "STD_ERROR",
    "PAGE_SIZE",
    "FMT_INT_BUFFER",
    "START_SYMBOL",
    "INIT_SYMBOL",
    "EXIT_SYMBOL",
    "GET_STD_HANDLE_SYMBOL",
    "CONSOLE_STATE_SYMBOL",
    "WRITE_SYMBOL",
    "READ_SYMBOL",
    "MEMCPY_SYMBOL",
    "MEMSET_SYMBOL",
    "MEMCMP_SYMBOL",
    "MEMEQ_SYMBOL",
    "FMT_INT_SYMBOL",
    "FMT_U64_SYMBOL",
    "TRAP_SYMBOL",
    "PANIC_SYMBOL",
    "ALLOC_PAGES_SYMBOL",
    "FREE_PAGES_SYMBOL",
    "UTF8_TO_UTF16_SYMBOL",
    "UTF16_TO_UTF8_SYMBOL",
    "TRAP_MESSAGE_TABLE_SYMBOL",
    "STATE_SYMBOL",
    "NEWLINE_SYMBOL",
    "BAD_TRAP_SYMBOL",
    "BAD_TRAP_MESSAGE",
    "RUNTIME_SYMBOLS",
    "KERNEL32",
    "KERNEL32_IMPORTS",
    "imports",
    "merge_imports",
    "Runtime",
    "emit_trap_message_table",
]

# --------------------------------------------------------------------------- #
# Constants                                                                    #
# --------------------------------------------------------------------------- #

#: ``kind`` argument of :data:`WRITE_SYMBOL` / :data:`READ_SYMBOL`.
STD_INPUT = 0
STD_OUTPUT = 1
STD_ERROR = 2

#: ``GetStdHandle`` argument for ``kind``: ``-10 - kind``.
_STD_HANDLE_BASE = -10

#: Windows page size on arm64; :data:`ALLOC_PAGES_SYMBOL` counts in these.
PAGE_SIZE = 4096

#: Smallest buffer :data:`FMT_INT_SYMBOL` is safe to write into: ``-`` plus the
#: 20 digits of ``18446744073709551615`` / ``-9223372036854775808``, rounded up.
FMT_INT_BUFFER = 24

_MEM_COMMIT_RESERVE = 0x3000
_MEM_RELEASE = 0x8000
_PAGE_READWRITE = 0x04

#: Largest byte count handed to one ``WriteFile`` / ``ReadFile`` call (the API
#: takes a DWORD; the routines loop).
_IO_CHUNK = 0x10000000

START_SYMBOL = "__ain_start"
INIT_SYMBOL = "__ain_init"
EXIT_SYMBOL = "__ain_exit"
GET_STD_HANDLE_SYMBOL = "__ain_get_std_handle"
CONSOLE_STATE_SYMBOL = "__ain_console_state"
WRITE_SYMBOL = "__ain_write"
READ_SYMBOL = "__ain_read"
MEMCPY_SYMBOL = "__ain_memcpy"
MEMSET_SYMBOL = "__ain_memset"
MEMCMP_SYMBOL = "__ain_memcmp"
MEMEQ_SYMBOL = "__ain_memeq"
FMT_INT_SYMBOL = "__ain_fmt_int"
FMT_U64_SYMBOL = "__ain_fmt_u64"
#: ``program.TRAP_STUB_SYMBOL`` -- the name the checker and the code generator
#: already agreed on.
TRAP_SYMBOL = TRAP_STUB_SYMBOL
PANIC_SYMBOL = "__ain_panic"
ALLOC_PAGES_SYMBOL = "__ain_alloc_pages"
FREE_PAGES_SYMBOL = "__ain_free_pages"
UTF8_TO_UTF16_SYMBOL = "__ain_utf8_to_utf16"
UTF16_TO_UTF8_SYMBOL = "__ain_utf16_to_utf8"

#: The trap message table the code generator emits into ``.rdata`` (§7).
TRAP_MESSAGE_TABLE_SYMBOL = "__ain_trap_messages"

#: The runtime's own mutable state (cached handles and console flags).
STATE_SYMBOL = "__ain_rt_state"
NEWLINE_SYMBOL = "__ain_rt_newline"
BAD_TRAP_SYMBOL = "__ain_rt_bad_trap"

#: Printed instead of the message when ``__ain_trap`` is given an index outside
#: the table (only checked when ``trap_message_count`` is known).
BAD_TRAP_MESSAGE = "عين: رقم فخ مش معروف"

#: ``__ain_rt_state`` layout: handles at ``+0``, console flags at ``+32``, both
#: indexed by ``kind`` (0/1/2); the fourth slot of each is padding, so a
#: mis-clamped kind can never write outside the block.
_STATE_HANDLES = 0
_STATE_CONSOLE = 32
_STATE_SIZE = 64

#: Every routine :meth:`Runtime.emit_text` defines, in emission order.
RUNTIME_SYMBOLS: Tuple[str, ...] = (
    INIT_SYMBOL,
    EXIT_SYMBOL,
    GET_STD_HANDLE_SYMBOL,
    CONSOLE_STATE_SYMBOL,
    WRITE_SYMBOL,
    READ_SYMBOL,
    MEMCPY_SYMBOL,
    MEMSET_SYMBOL,
    MEMCMP_SYMBOL,
    MEMEQ_SYMBOL,
    FMT_INT_SYMBOL,
    FMT_U64_SYMBOL,
    PANIC_SYMBOL,
    TRAP_SYMBOL,
    ALLOC_PAGES_SYMBOL,
    FREE_PAGES_SYMBOL,
    UTF8_TO_UTF16_SYMBOL,
    UTF16_TO_UTF8_SYMBOL,
)

KERNEL32 = "kernel32.dll"

#: Every kernel32 function the runtime calls.  ``codegen`` merges this with the
#: user's ``بره`` imports (:func:`merge_imports`) before calling ``pe.link``.
KERNEL32_IMPORTS: Tuple[str, ...] = (
    "ExitProcess",
    "GetConsoleMode",
    "GetStdHandle",
    "IsDebuggerPresent",
    "ReadFile",
    "VirtualAlloc",
    "VirtualFree",
    "WriteConsoleW",
    "WriteFile",
)


def imports() -> Dict[str, List[str]]:
    """``{'kernel32.dll': [...]}`` -- what the runtime needs from the OS."""
    return {KERNEL32: list(KERNEL32_IMPORTS)}


def merge_imports(user: Mapping[str, Sequence[str]]) -> Dict[str, List[str]]:
    """The runtime's imports merged with ``user``'s (``Program.imports()``).

    DLL names are matched case-insensitively (``pe.link`` rejects the same DLL
    twice), function names are kept in order and deduplicated.
    """
    merged: Dict[str, List[str]] = {}
    index: Dict[str, str] = {}
    for table in (dict(user), imports()):
        for dll, functions in table.items():
            key = dll.lower()
            name = index.setdefault(key, dll)
            names = merged.setdefault(name, [])
            for func in functions:
                if func not in names:
                    names.append(func)
    return merged


SP, FP, LR, IP0 = enc.SP, enc.FP, enc.LR, enc.IP0


# --------------------------------------------------------------------------- #
# Small emission helpers                                                       #
# --------------------------------------------------------------------------- #


def _mov(a: Assembler, rd: int, value: int, is64: bool = True) -> None:
    """``mov Rd, #value`` (one to four MOVZ/MOVN/MOVK words)."""
    a.emit_words(enc.mov_imm(rd, value, is64))


def _call_import(a: Assembler, func: str) -> None:
    """``adrp x16, __imp_F; ldr x16, [x16, :lo12:__imp_F]; blr x16`` (§3.4)."""
    if func not in KERNEL32_IMPORTS:
        raise ValueError(f"{func!r} is not in KERNEL32_IMPORTS; add it there too")
    imp = pe.IMPORT_SYMBOL_PREFIX + func
    a.adrp_sym(IP0, imp)
    a.ldr_lo12_sym(IP0, IP0, imp, 8)
    a.emit(enc.blr(IP0))


def _addr_of(a: Assembler, rd: int, symbol: str) -> None:
    """``adrp Rd, sym; add Rd, Rd, :lo12:sym`` -- the address of ``sym`` in Rd."""
    a.adrp_sym(rd, symbol)
    a.add_lo12_sym(rd, rd, symbol)


@dataclass
class _Frame:
    """A standard frame: ``x29``/``x30`` pushed, then saved registers and locals.

    ``sp`` after the prologue points at the saved registers (``[sp, #8*i]``);
    the locals start at :attr:`locals_base` and are ``locals_size`` bytes long.
    """

    saved: Tuple[int, ...]
    locals_size: int = 0

    @property
    def locals_base(self) -> int:
        return 8 * len(self.saved)

    @property
    def rest(self) -> int:
        """Bytes subtracted from ``sp`` after the ``x29``/``x30`` pair."""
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


# --------------------------------------------------------------------------- #
# The trap message table (emitted by the code generator, read by __ain_trap)   #
# --------------------------------------------------------------------------- #


def emit_trap_message_table(
    a: Assembler,
    messages: Sequence[Tuple[str, int]],
    *,
    symbol: str = TRAP_MESSAGE_TABLE_SYMBOL,
) -> int:
    """Emit the ``{ptr, len}`` array ``__ain_trap`` indexes, into ``.rdata``.

    ``messages`` is ``(symbol of the UTF-8 bytes, byte length)`` per trap id, in
    ``trap_id`` order.  The pointer half is left zero and a ``pe.DIR64`` fixup is
    appended to ``a.fixups``; ``pe.link`` stores ``ImageBase + RVA`` there and
    synthesises the ``.reloc`` entry (§3.4).  Returns the table's offset.
    """
    a.align(8, fill_nop=False)
    offset = a.define_symbol(symbol)
    for name, length in messages:
        if length < 0:
            raise ValueError(f"trap message {name!r}: negative length {length}")
        slot = a.emit_u64(0)
        a.fixups.append(Fixup(slot, pe.DIR64, name, 0, a.section_index))
        a.emit_u64(length)
    return offset


# --------------------------------------------------------------------------- #
# The runtime                                                                  #
# --------------------------------------------------------------------------- #


@dataclass
class Runtime:
    """Emits the runtime routines into ``text`` and its state block into ``data``.

    ``data`` must be a **writable** section: the standard handles and the
    per-handle console flag are cached there.

    ``trap_message_count`` is the number of entries the code generator put in
    ``__ain_trap_messages``; when it is given, ``__ain_trap`` range-checks its
    argument and prints :data:`BAD_TRAP_MESSAGE` instead of reading past the
    table.  ``emit_trap`` = False leaves ``__ain_trap`` out entirely (then no
    ``__ain_trap_messages`` symbol is referenced), which is what a build with no
    trap sites at all wants.
    """

    text: Assembler
    data: Assembler
    trap_table_symbol: str = TRAP_MESSAGE_TABLE_SYMBOL
    trap_message_count: Optional[int] = None
    emit_trap: bool = True
    #: UTF-16 units converted per ``WriteConsoleW`` call (stack buffer size / 2).
    utf16_chunk_units: int = 512

    # -- data ----------------------------------------------------------------

    def emit_data(self) -> None:
        """Define ``__ain_rt_state``, ``__ain_rt_newline`` and the fallback text."""
        d = self.data
        d.align(16, fill_nop=False)
        d.define_symbol(STATE_SYMBOL)
        d.emit_bytes(bytes(_STATE_SIZE))
        d.define_symbol(NEWLINE_SYMBOL)
        d.emit_bytes(b"\n")
        d.define_symbol(BAD_TRAP_SYMBOL)
        d.emit_bytes(BAD_TRAP_MESSAGE.encode("utf-8"))

    # -- text ----------------------------------------------------------------

    def emit_text(self) -> None:
        """Emit every routine of :data:`RUNTIME_SYMBOLS` into ``text``.

        ``__ain_trap`` is the one that can be left out (``emit_trap = False``).
        """
        self._emit_init()
        self._emit_exit()
        self._emit_get_std_handle()
        self._emit_console_state()
        self._emit_write()
        self._emit_read()
        self._emit_memcpy()
        self._emit_memset()
        self._emit_memcmp()
        self._emit_memeq()
        self._emit_fmt_int()
        self._emit_fmt_u64()
        self._emit_panic()
        if self.emit_trap:
            self._emit_trap()
        self._emit_alloc_pages()
        self._emit_free_pages()
        self._emit_utf8_to_utf16()
        self._emit_utf16_to_utf8()

    def emit_all(
        self,
        *,
        entry_symbol: Optional[str] = None,
        entry_kind: EntryKind = EntryKind.UNIT,
        result_handler: Optional[str] = None,
    ) -> None:
        """``emit_data`` + ``emit_text`` (+ ``emit_start`` when an entry is given)."""
        self.emit_data()
        self.emit_text()
        if entry_symbol is not None:
            self.emit_start(entry_symbol, entry_kind, result_handler=result_handler)

    def emit_start(
        self,
        entry_symbol: str,
        entry_kind: EntryKind = EntryKind.UNIT,
        *,
        result_handler: Optional[str] = None,
    ) -> None:
        """Emit ``__ain_start``, the image's entry point (ARCHITECTURE §10).

        It caches the standard handles, calls ``entry_symbol`` and exits:

        ``UNIT``       ``ExitProcess(0)``
        ``EXIT_CODE``  ``ExitProcess(w0)`` -- the ``ص٣٢`` the entry returned
        ``RESULT``     ``bl result_handler`` first: a code-generator-supplied
                       function that receives the entry's return value in the
                       registers it came back in, prints a ``مشكلة`` to standard
                       error and leaves the exit code in ``w0`` (1 or 0).  The
                       runtime cannot do it: which union variant names to print
                       is a property of the program's types (Part 4 §19).
        """
        if entry_kind is EntryKind.RESULT and not result_handler:
            raise ValueError("EntryKind.RESULT needs a result_handler symbol")
        a = self.text
        a.align(4)
        a.define_symbol(START_SYMBOL)
        a.emit(enc.stp(FP, LR, SP, -16, "pre"))
        a.emit(enc.mov_sp(FP, SP))
        a.bl_sym(INIT_SYMBOL)
        a.bl_sym(entry_symbol)
        if entry_kind is EntryKind.UNIT:
            _mov(a, 0, 0, False)
        elif entry_kind is EntryKind.RESULT:
            assert result_handler is not None
            a.bl_sym(result_handler)
        a.bl_sym(EXIT_SYMBOL)
        a.emit(enc.brk(0))

    # -- process ------------------------------------------------------------

    def _begin(self, symbol: str) -> Assembler:
        a = self.text
        a.align(4)
        a.define_symbol(symbol)
        return a

    def _emit_init(self) -> None:
        """``__ain_init()``: warm the handle cache before user code runs."""
        a = self._begin(INIT_SYMBOL)
        frame = _Frame(())
        frame.prologue(a)
        for kind in (STD_OUTPUT, STD_ERROR, STD_INPUT):
            _mov(a, 0, kind)
            a.bl_sym(GET_STD_HANDLE_SYMBOL)
        frame.epilogue(a)

    def _emit_exit(self) -> None:
        """``__ain_exit(code)``: ``ExitProcess(w0)``; never returns."""
        a = self._begin(EXIT_SYMBOL)
        _call_import(a, "ExitProcess")
        a.emit(enc.brk(0))

    def _emit_get_std_handle(self) -> None:
        """``__ain_get_std_handle(kind) -> HANDLE``, cached in ``__ain_rt_state``."""
        a = self._begin(GET_STD_HANDLE_SYMBOL)
        frame = _Frame((19, 20))
        frame.prologue(a)
        done = a.new_label(GET_STD_HANDLE_SYMBOL + ".done")
        a.emit(enc.and_imm(19, 0, 3))                       # kind, clamped to 0..3
        _addr_of(a, 20, STATE_SYMBOL)
        a.emit(enc.ldr_reg(0, 20, 19, 8, scaled=True))      # ldr x0, [x20, x19, lsl #3]
        a.cbnz(0, done)
        _mov(a, 0, _STD_HANDLE_BASE, False)                 # w0 = -10
        a.emit(enc.sub_reg(0, 0, 19, is64=False))           # w0 = -10 - kind
        _call_import(a, "GetStdHandle")
        a.emit(enc.str_reg(0, 20, 19, 8, scaled=True))
        a.bind(done)
        frame.epilogue(a)

    def _emit_console_state(self) -> None:
        """``__ain_console_state(kind) -> 1`` console / ``2`` not, cached."""
        a = self._begin(CONSOLE_STATE_SYMBOL)
        frame = _Frame((19, 20, 21), locals_size=16)
        mode = frame.locals_base                            # DWORD out parameter
        frame.prologue(a)
        done = a.new_label(CONSOLE_STATE_SYMBOL + ".done")
        a.emit(enc.and_imm(19, 0, 3))
        _addr_of(a, 20, STATE_SYMBOL)
        a.emit(enc.add_imm(21, 20, _STATE_CONSOLE))
        a.emit(enc.ldr_reg(0, 21, 19, 8, scaled=True))
        a.cbnz(0, done)
        a.emit(enc.mov_reg(0, 19))
        a.bl_sym(GET_STD_HANDLE_SYMBOL)
        a.emit(enc.add_imm(1, SP, mode))
        _call_import(a, "GetConsoleMode")
        a.emit(enc.cmp_imm(0, 0, is64=False))
        a.emit(enc.cset(0, "eq"))                           # 1 when it failed
        a.emit(enc.add_imm(0, 0, 1))                        # 1 console, 2 not
        a.emit(enc.str_reg(0, 21, 19, 8, scaled=True))
        a.bind(done)
        frame.epilogue(a)

    # -- input / output ------------------------------------------------------

    def _emit_write(self) -> None:
        """``__ain_write(kind, ptr, len) -> bytes written``.

        Console handles get UTF-16 through ``WriteConsoleW`` in chunks of
        ``utf16_chunk_units`` units converted into a stack buffer; every other
        handle gets the UTF-8 bytes unchanged through ``WriteFile``.  Both loop
        until the input is exhausted or the OS reports a failure.
        """
        units = self.utf16_chunk_units
        a = self._begin(WRITE_SYMBOL)
        frame = _Frame((19, 20, 21, 22, 23, 24), locals_size=16 + 2 * units)
        scratch = frame.locals_base                         # DWORD written
        buf = frame.locals_base + 16                        # UTF-16 chunk
        frame.prologue(a)

        done = a.new_label(WRITE_SYMBOL + ".done")
        file_path = a.new_label(WRITE_SYMBOL + ".file")
        console_loop = a.new_label(WRITE_SYMBOL + ".console_loop")
        file_loop = a.new_label(WRITE_SYMBOL + ".file_loop")

        a.emit(enc.mov_reg(19, 0))                          # kind
        a.emit(enc.mov_reg(20, 1))                          # ptr
        a.emit(enc.mov_reg(21, 2))                          # length left
        _mov(a, 22, 0)                                      # bytes written
        a.cbz(21, done)
        a.emit(enc.mov_reg(0, 19))
        a.bl_sym(CONSOLE_STATE_SYMBOL)
        a.emit(enc.cmp_imm(0, 1))
        a.b_cond("ne", file_path)

        # ---- console: UTF-8 -> UTF-16 -> WriteConsoleW ----
        a.emit(enc.mov_reg(0, 19))
        a.bl_sym(GET_STD_HANDLE_SYMBOL)
        a.emit(enc.mov_reg(23, 0))                          # handle
        a.bind(console_loop)
        a.emit(enc.mov_reg(0, 20))
        a.emit(enc.mov_reg(1, 21))
        a.emit(enc.add_imm(2, SP, buf))
        _mov(a, 3, units)
        a.bl_sym(UTF8_TO_UTF16_SYMBOL)                      # x0 units, x1 consumed
        a.cbz(0, done)                                      # no progress: give up
        a.emit(enc.mov_reg(24, 1))                          # bytes consumed
        a.emit(enc.mov_reg(2, 0))                           # nNumberOfCharsToWrite
        a.emit(enc.mov_reg(0, 23))
        a.emit(enc.add_imm(1, SP, buf))
        a.emit(enc.add_imm(3, SP, scratch))
        _mov(a, 4, 0)
        _call_import(a, "WriteConsoleW")
        a.cbz(0, done, is64=False)
        a.emit(enc.add_reg(22, 22, 24))
        a.emit(enc.add_reg(20, 20, 24))
        a.emit(enc.subs_reg(21, 21, 24))
        a.b_cond("ne", console_loop)
        a.b(done)

        # ---- file / pipe: the UTF-8 bytes, unchanged ----
        a.bind(file_path)
        a.emit(enc.mov_reg(0, 19))
        a.bl_sym(GET_STD_HANDLE_SYMBOL)
        a.emit(enc.mov_reg(23, 0))
        a.bind(file_loop)
        a.emit(enc.str_imm(31, SP, scratch, 8))             # written = 0
        a.emit(enc.mov_reg(2, 21))
        _mov(a, 9, _IO_CHUNK)
        a.emit(enc.cmp_reg(2, 9))
        a.emit(enc.csel(2, 9, 2, "hi"))                     # min(len, _IO_CHUNK)
        a.emit(enc.mov_reg(0, 23))
        a.emit(enc.mov_reg(1, 20))
        a.emit(enc.add_imm(3, SP, scratch))
        _mov(a, 4, 0)
        _call_import(a, "WriteFile")
        a.cbz(0, done, is64=False)
        a.emit(enc.ldr_imm(9, SP, scratch, 4))              # ldr w9, [sp, #scratch]
        a.cbz(9, done)                                      # no progress: give up
        a.emit(enc.add_reg(22, 22, 9))
        a.emit(enc.add_reg(20, 20, 9))
        a.emit(enc.subs_reg(21, 21, 9))
        a.b_cond("ne", file_loop)

        a.bind(done)
        a.emit(enc.mov_reg(0, 22))
        frame.epilogue(a)

    def _emit_read(self) -> None:
        """``__ain_read(kind, ptr, cap) -> bytes read`` (0 at end of file).

        One ``ReadFile``, so a pipe or a file gives back whatever is ready.  On a
        *console* handle ``ReadFile`` hands back the console's code page, not
        UTF-8; reading Arabic from a console needs ``ReadConsoleW`` plus the
        UTF-16 -> UTF-8 codec, which is stage-1 work (Part 7 §7 only requires
        exact bytes for redirected input).
        """
        a = self._begin(READ_SYMBOL)
        frame = _Frame((19, 20, 21), locals_size=16)
        scratch = frame.locals_base
        frame.prologue(a)
        fail = a.new_label(READ_SYMBOL + ".fail")
        done = a.new_label(READ_SYMBOL + ".done")
        a.emit(enc.mov_reg(19, 0))
        a.emit(enc.mov_reg(20, 1))
        a.emit(enc.mov_reg(21, 2))
        a.emit(enc.str_imm(31, SP, scratch, 8))
        a.emit(enc.mov_reg(0, 19))
        a.bl_sym(GET_STD_HANDLE_SYMBOL)
        a.emit(enc.mov_reg(1, 20))
        a.emit(enc.mov_reg(2, 21))
        _mov(a, 9, _IO_CHUNK)
        a.emit(enc.cmp_reg(2, 9))
        a.emit(enc.csel(2, 9, 2, "hi"))
        a.emit(enc.add_imm(3, SP, scratch))
        _mov(a, 4, 0)
        _call_import(a, "ReadFile")
        a.cbz(0, fail, is64=False)
        a.emit(enc.ldr_imm(0, SP, scratch, 4))              # ldr w0, [sp, #scratch]
        a.b(done)
        a.bind(fail)
        _mov(a, 0, 0)
        a.bind(done)
        frame.epilogue(a)

    # -- memory --------------------------------------------------------------

    # Word-wise (8 bytes) up to the last multiple of eight, then byte by byte -- the same bytes stage 1's
    # ``بيئة_التشغيل.عين`` emits (M17: byte loops were 57% of an -O1 self-build).  **Alignment is a
    # requirement, not an optimisation:** under an OS an unaligned 8-byte access works, but in a kernel with the
    # MMU off all memory is Device memory and it is a Data Abort, so when either side is not 8-aligned the
    # routine goes byte by byte.  ``_AND_NOT_7`` clears the low three bits: ``n & -8``.

    _AND_NOT_7 = 0xFFFF_FFFF_FFFF_FFF8

    def _emit_memcpy(self) -> None:
        """``__ain_memcpy(dst, src, n) -> dst``; the ranges must not overlap.  Touches x9-x11 only."""
        a = self._begin(MEMCPY_SYMBOL)
        done = a.new_label(MEMCPY_SYMBOL + ".done")
        words = a.new_label(MEMCPY_SYMBOL + ".words")
        tail = a.new_label(MEMCPY_SYMBOL + ".bytes")
        loop = a.new_label(MEMCPY_SYMBOL + ".loop")
        a.emit(enc.and_imm(9, 2, self._AND_NOT_7))
        _mov(a, 10, 0)
        a.cbz(9, tail)
        a.emit(enc.and_imm(11, 0, 7))
        a.cbnz(11, tail)
        a.emit(enc.and_imm(11, 1, 7))
        a.cbnz(11, tail)
        a.bind(words)
        a.emit(enc.ldr_reg(11, 1, 10, 8))
        a.emit(enc.str_reg(11, 0, 10, 8))
        a.emit(enc.add_imm(10, 10, 8))
        a.emit(enc.cmp_reg(10, 9))
        a.b_cond("lo", words)
        a.bind(tail)
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("hs", done)
        a.bind(loop)
        a.emit(enc.ldr_reg(11, 1, 10, 1))
        a.emit(enc.str_reg(11, 0, 10, 1))
        a.emit(enc.add_imm(10, 10, 1))
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("lo", loop)
        a.bind(done)
        a.emit(enc.ret())

    def _emit_memset(self) -> None:
        """``__ain_memset(dst, byte, n) -> dst``: the byte repeated in a word (x11), eight at a time."""
        a = self._begin(MEMSET_SYMBOL)
        done = a.new_label(MEMSET_SYMBOL + ".done")
        words = a.new_label(MEMSET_SYMBOL + ".words")
        tail = a.new_label(MEMSET_SYMBOL + ".bytes")
        loop = a.new_label(MEMSET_SYMBOL + ".loop")
        a.emit(enc.and_imm(9, 2, self._AND_NOT_7))
        _mov(a, 10, 0)
        a.cbz(9, tail)
        a.emit(enc.and_imm(11, 0, 7))
        a.cbnz(11, tail)
        a.emit(enc.and_imm(11, 1, 0xFF))
        _mov(a, 10, 0x0101010101010101)
        a.emit(enc.mul(11, 11, 10))
        _mov(a, 10, 0)
        a.bind(words)
        a.emit(enc.str_reg(11, 0, 10, 8))
        a.emit(enc.add_imm(10, 10, 8))
        a.emit(enc.cmp_reg(10, 9))
        a.b_cond("lo", words)
        a.bind(tail)
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("hs", done)
        a.bind(loop)
        a.emit(enc.str_reg(1, 0, 10, 1))
        a.emit(enc.add_imm(10, 10, 1))
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("lo", loop)
        a.bind(done)
        a.emit(enc.ret())

    def _emit_memcmp(self) -> None:
        """``__ain_memcmp(a, b, n)``: 0, else ``a[i] - b[i]`` at the first difference.

        Ruling 41 / Part 7 §6: unsigned bytes subtracted as ``ص٣٢``, so the result is in -255..255 and only its
        sign is an ordering.  Equal words are skipped eight at a time; the first differing word falls through to
        the byte loop from the same place, so the result is still the first differing byte.
        """
        a = self._begin(MEMCMP_SYMBOL)
        loop = a.new_label(MEMCMP_SYMBOL + ".loop")
        same = a.new_label(MEMCMP_SYMBOL + ".same")
        words = a.new_label(MEMCMP_SYMBOL + ".words")
        tail = a.new_label(MEMCMP_SYMBOL + ".bytes")
        a.emit(enc.mov_reg(9, 0))
        _mov(a, 10, 0)
        a.emit(enc.and_imm(13, 2, self._AND_NOT_7))
        a.cbz(13, tail)
        a.emit(enc.and_imm(14, 9, 7))
        a.cbnz(14, tail)
        a.emit(enc.and_imm(14, 1, 7))
        a.cbnz(14, tail)
        a.bind(words)
        a.emit(enc.ldr_reg(11, 9, 10, 8))
        a.emit(enc.ldr_reg(12, 1, 10, 8))
        a.emit(enc.cmp_reg(11, 12))
        a.b_cond("ne", tail)
        a.emit(enc.add_imm(10, 10, 8))
        a.emit(enc.cmp_reg(10, 13))
        a.b_cond("lo", words)
        a.bind(tail)
        a.bind(loop)
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("hs", same)
        a.emit(enc.ldr_reg(11, 9, 10, 1))
        a.emit(enc.ldr_reg(12, 1, 10, 1))
        a.emit(enc.add_imm(10, 10, 1))
        a.emit(enc.cmp_reg(11, 12, is64=False))
        a.b_cond("eq", loop)
        a.emit(enc.sub_reg(0, 11, 12, is64=False))
        a.emit(enc.sxtw(0, 0))
        a.emit(enc.ret())
        a.bind(same)
        _mov(a, 0, 0)
        a.emit(enc.ret())

    def _emit_memeq(self) -> None:
        """``__ain_memeq(a, b, n) -> 1`` when the ranges are equal, else 0 -- words first, then bytes."""
        a = self._begin(MEMEQ_SYMBOL)
        loop = a.new_label(MEMEQ_SYMBOL + ".loop")
        same = a.new_label(MEMEQ_SYMBOL + ".same")
        diff = a.new_label(MEMEQ_SYMBOL + ".diff")
        words = a.new_label(MEMEQ_SYMBOL + ".words")
        tail = a.new_label(MEMEQ_SYMBOL + ".bytes")
        a.emit(enc.mov_reg(9, 0))
        _mov(a, 10, 0)
        a.emit(enc.and_imm(13, 2, self._AND_NOT_7))
        a.cbz(13, tail)
        a.emit(enc.and_imm(14, 9, 7))
        a.cbnz(14, tail)
        a.emit(enc.and_imm(14, 1, 7))
        a.cbnz(14, tail)
        a.bind(words)
        a.emit(enc.ldr_reg(11, 9, 10, 8))
        a.emit(enc.ldr_reg(12, 1, 10, 8))
        a.emit(enc.cmp_reg(11, 12))
        a.b_cond("ne", diff)
        a.emit(enc.add_imm(10, 10, 8))
        a.emit(enc.cmp_reg(10, 13))
        a.b_cond("lo", words)
        a.bind(tail)
        a.bind(loop)
        a.emit(enc.cmp_reg(10, 2))
        a.b_cond("hs", same)
        a.emit(enc.ldr_reg(11, 9, 10, 1))
        a.emit(enc.ldr_reg(12, 1, 10, 1))
        a.emit(enc.add_imm(10, 10, 1))
        a.emit(enc.cmp_reg(11, 12, is64=False))
        a.b_cond("eq", loop)
        a.bind(diff)
        _mov(a, 0, 0)
        a.emit(enc.ret())
        a.bind(same)
        _mov(a, 0, 1)
        a.emit(enc.ret())

    # -- formatting ----------------------------------------------------------

    def _emit_fmt_int(self) -> None:
        """``__ain_fmt_int(buf, val, is_signed, radix, upper) -> length``.

        ``radix`` is 16 when it is exactly 16 and 10 otherwise.  With
        ``is_signed`` a negative value is written as ``-`` and its magnitude --
        including ``-2**63``, whose negation is itself as an unsigned number.
        Part 6 §2.10 wants the two's-complement bits for a negative value in
        hexadecimal; that is the caller's job (mask to the type's width and pass
        ``is_signed = 0``).  ``buf`` needs :data:`FMT_INT_BUFFER` bytes.
        """
        a = self._begin(FMT_INT_SYMBOL)
        frame = _Frame((19, 20, 21, 22, 23, 24), locals_size=32)
        scratch_end = frame.locals_base + 32
        frame.prologue(a)
        unsigned = a.new_label(FMT_INT_SYMBOL + ".unsigned")
        digit = a.new_label(FMT_INT_SYMBOL + ".digit")
        nosign = a.new_label(FMT_INT_SYMBOL + ".nosign")

        a.emit(enc.mov_reg(19, 0))                          # buf
        a.emit(enc.mov_reg(20, 1))                          # magnitude
        a.emit(enc.cmp_imm(3, 16))
        _mov(a, 9, 10)
        a.emit(enc.csel(22, 3, 9, "eq"))                    # radix = 16 or 10
        _mov(a, 9, ord("a") - 10)
        _mov(a, 10, ord("A") - 10)
        a.emit(enc.cmp_imm(4, 0))
        a.emit(enc.csel(23, 10, 9, "ne"))                   # letter base
        _mov(a, 21, 0)                                      # negative?
        a.cbz(2, unsigned)
        a.emit(enc.cmp_imm(20, 0))
        a.b_cond("ge", unsigned)
        a.emit(enc.neg(20, 20))
        _mov(a, 21, 1)
        a.bind(unsigned)
        a.emit(enc.add_imm(24, SP, scratch_end))            # one past the digits
        a.emit(enc.mov_reg(10, 24))                         # cursor
        a.bind(digit)
        a.emit(enc.udiv(11, 20, 22))
        a.emit(enc.msub(12, 11, 22, 20))                    # x12 = value % radix
        a.emit(enc.add_imm(13, 12, ord("0")))
        a.emit(enc.add_reg(14, 12, 23))
        a.emit(enc.cmp_imm(12, 10))
        a.emit(enc.csel(13, 14, 13, "hs"))
        a.emit(enc.str_pre(13, 10, -1, 1))                  # strb w13, [x10, #-1]!
        a.emit(enc.mov_reg(20, 11))
        a.cbnz(20, digit)
        a.cbz(21, nosign)
        _mov(a, 13, ord("-"))
        a.emit(enc.str_pre(13, 10, -1, 1))
        a.bind(nosign)
        a.emit(enc.sub_reg(21, 24, 10))                     # length
        a.emit(enc.mov_reg(0, 19))
        a.emit(enc.mov_reg(1, 10))
        a.emit(enc.mov_reg(2, 21))
        a.bl_sym(MEMCPY_SYMBOL)
        a.emit(enc.mov_reg(0, 21))
        frame.epilogue(a)

    def _emit_fmt_u64(self) -> None:
        """``__ain_fmt_u64(buf, val) -> length`` -- unsigned decimal."""
        a = self._begin(FMT_U64_SYMBOL)
        _mov(a, 2, 0)
        _mov(a, 3, 10)
        _mov(a, 4, 0)
        a.b_sym(FMT_INT_SYMBOL)                             # tail call

    # -- traps ---------------------------------------------------------------

    def _emit_panic(self) -> None:
        """``__ain_panic(ptr, len)``: the message, a newline, then exit 3.

        This is the tail of the trap routine of Part 4 §2.1 and what ``وقّف``
        calls: write to standard error, ``brk #0xA1A`` **only** under a
        debugger, ``ExitProcess(3)``.  Nothing is unwound.
        """
        a = self._begin(PANIC_SYMBOL)
        # The frame is never unwound (the routine does not return); it exists so
        # a debugger stopping on the brk still sees an intact x29 chain.
        _Frame((19, 20)).prologue(a)
        nobrk = a.new_label(PANIC_SYMBOL + ".nobrk")
        a.emit(enc.mov_reg(19, 0))
        a.emit(enc.mov_reg(20, 1))
        _mov(a, 0, STD_ERROR)
        a.emit(enc.mov_reg(1, 19))
        a.emit(enc.mov_reg(2, 20))
        a.bl_sym(WRITE_SYMBOL)
        _mov(a, 0, STD_ERROR)
        _addr_of(a, 1, NEWLINE_SYMBOL)
        _mov(a, 2, 1)
        a.bl_sym(WRITE_SYMBOL)
        _call_import(a, "IsDebuggerPresent")
        a.cbz(0, nobrk, is64=False)
        a.emit(enc.brk(TRAP_BRK_IMM))
        a.bind(nobrk)
        _mov(a, 0, TRAP_EXIT_CODE, False)
        a.bl_sym(EXIT_SYMBOL)
        a.emit(enc.brk(0))

    def _emit_trap(self) -> None:
        """``__ain_trap(index)``: look the message up, then fall into the panic path."""
        a = self._begin(TRAP_SYMBOL)
        _Frame((19, 20)).prologue(a)                        # never unwound, see __ain_panic
        a.emit(enc.mov_reg(19, 0, False))                   # uxtw: the id is a u32
        go = a.new_label(TRAP_SYMBOL + ".go")
        if self.trap_message_count is not None:
            bad = a.new_label(TRAP_SYMBOL + ".bad")
            _mov(a, 9, self.trap_message_count)
            a.emit(enc.cmp_reg(19, 9))
            a.b_cond("hs", bad)
            self._load_trap_message(a)
            a.b(go)
            a.bind(bad)
            _addr_of(a, 0, BAD_TRAP_SYMBOL)
            _mov(a, 1, len(BAD_TRAP_MESSAGE.encode("utf-8")))
        else:
            self._load_trap_message(a)
        a.bind(go)
        a.bl_sym(PANIC_SYMBOL)
        a.emit(enc.brk(0))

    def _load_trap_message(self, a: Assembler) -> None:
        """``x0`` = message pointer, ``x1`` = its length, for the id in ``x19``."""
        _addr_of(a, 20, self.trap_table_symbol)
        a.emit(enc.add_reg(20, 20, 19, "LSL", 4))           # 16 bytes per entry
        a.emit(enc.ldr_imm(0, 20, 0, 8))
        a.emit(enc.ldr_imm(1, 20, 8, 8))

    # -- pages ---------------------------------------------------------------

    def _emit_alloc_pages(self) -> None:
        """``__ain_alloc_pages(n) -> ptr`` (0 on failure): ``n`` * 4 KiB, RW."""
        a = self._begin(ALLOC_PAGES_SYMBOL)
        frame = _Frame(())
        frame.prologue(a)
        a.emit(enc.lsl_imm(1, 0, 12))                       # dwSize = n * PAGE_SIZE
        _mov(a, 0, 0)                                       # lpAddress = NULL
        _mov(a, 2, _MEM_COMMIT_RESERVE, False)
        _mov(a, 3, _PAGE_READWRITE, False)
        _call_import(a, "VirtualAlloc")
        frame.epilogue(a)

    def _emit_free_pages(self) -> None:
        """``__ain_free_pages(ptr, n) -> BOOL``.

        ``MEM_RELEASE`` frees the whole reservation and requires a size of 0, so
        ``n`` is accepted for symmetry with ``__ain_alloc_pages`` and ignored.
        """
        a = self._begin(FREE_PAGES_SYMBOL)
        frame = _Frame(())
        frame.prologue(a)
        _mov(a, 1, 0)                                       # dwSize = 0
        _mov(a, 2, _MEM_RELEASE, False)
        _call_import(a, "VirtualFree")
        frame.epilogue(a)

    # -- Unicode -------------------------------------------------------------

    def _emit_utf8_to_utf16(self) -> None:
        """``__ain_utf8_to_utf16(src, srclen, dst, cap)``.

        Returns the number of UTF-16 units written in ``x0`` and the number of
        source bytes consumed in ``x1``.  It stops on a scalar that no longer
        fits in ``cap`` units, so a caller can convert a long string in chunks
        without ever splitting a surrogate pair.  Every malformed byte --
        a stray continuation, an overlong form, a surrogate, anything above
        U+10FFFF, a truncated tail -- yields one U+FFFD and advances one byte.

        Leaf routine: no stack, no calls, ``x0``-``x15`` only.
        """
        a = self._begin(UTF8_TO_UTF16_SYMBOL)
        s = UTF8_TO_UTF16_SYMBOL
        loop = a.new_label(s + ".loop")
        multi = a.new_label(s + ".multi")
        two = a.new_label(s + ".two")
        three = a.new_label(s + ".three")
        four = a.new_label(s + ".four")
        cont = a.new_label(s + ".cont")
        cont_loop = a.new_label(s + ".cont_loop")
        bad = a.new_label(s + ".bad")
        have = a.new_label(s + ".have")
        pair = a.new_label(s + ".pair")
        advance = a.new_label(s + ".advance")
        finish = a.new_label(s + ".finish")

        # x4 source index, x5 destination index, x6 scalar, x7 byte length,
        # x13 the smallest scalar this length may encode.
        _mov(a, 4, 0)
        _mov(a, 5, 0)
        a.bind(loop)
        a.emit(enc.cmp_reg(4, 1))
        a.b_cond("hs", finish)
        a.emit(enc.ldr_reg(9, 0, 4, 1))                     # ldrb w9, [x0, x4]
        a.emit(enc.cmp_imm(9, 0x80, is64=False))
        a.b_cond("hs", multi)
        a.emit(enc.mov_reg(6, 9))
        _mov(a, 7, 1)
        a.b(have)

        a.bind(multi)
        a.emit(enc.cmp_imm(9, 0xC0, is64=False))
        a.b_cond("lo", bad)                                 # a stray continuation
        a.emit(enc.cmp_imm(9, 0xE0, is64=False))
        a.b_cond("lo", two)
        a.emit(enc.cmp_imm(9, 0xF0, is64=False))
        a.b_cond("lo", three)
        a.emit(enc.cmp_imm(9, 0xF8, is64=False))
        a.b_cond("lo", four)
        a.b(bad)

        a.bind(two)
        a.emit(enc.and_imm(6, 9, 0x1F))
        _mov(a, 7, 2)
        _mov(a, 13, 0x80)
        a.b(cont)
        a.bind(three)
        a.emit(enc.and_imm(6, 9, 0x0F))
        _mov(a, 7, 3)
        _mov(a, 13, 0x800)
        a.b(cont)
        a.bind(four)
        a.emit(enc.and_imm(6, 9, 0x07))
        _mov(a, 7, 4)
        _mov(a, 13, 0x10000)

        a.bind(cont)
        a.emit(enc.add_reg(10, 4, 7))
        a.emit(enc.cmp_reg(10, 1))
        a.b_cond("hi", bad)                                 # truncated at the end
        _mov(a, 12, 1)
        a.bind(cont_loop)
        a.emit(enc.add_reg(10, 4, 12))
        a.emit(enc.ldr_reg(11, 0, 10, 1))
        a.emit(enc.and_imm(14, 11, 0xC0, is64=False))
        a.emit(enc.cmp_imm(14, 0x80, is64=False))
        a.b_cond("ne", bad)
        a.emit(enc.and_imm(11, 11, 0x3F))
        a.emit(enc.lsl_imm(6, 6, 6))
        a.emit(enc.orr_reg(6, 6, 11))
        a.emit(enc.add_imm(12, 12, 1))
        a.emit(enc.cmp_reg(12, 7))
        a.b_cond("lo", cont_loop)
        a.emit(enc.cmp_reg(6, 13))
        a.b_cond("lo", bad)                                 # overlong
        _mov(a, 15, 0x10FFFF)
        a.emit(enc.cmp_reg(6, 15))
        a.b_cond("hi", bad)
        _mov(a, 15, 0xD800)
        a.emit(enc.sub_reg(10, 6, 15))
        a.emit(enc.cmp_imm(10, 0x800))
        a.b_cond("lo", bad)                                 # an encoded surrogate
        a.b(have)

        a.bind(bad)
        _mov(a, 6, 0xFFFD)
        _mov(a, 7, 1)

        a.bind(have)
        _mov(a, 15, 0x10000)
        a.emit(enc.cmp_reg(6, 15))
        a.b_cond("hs", pair)
        a.emit(enc.add_imm(10, 5, 1))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        a.emit(enc.str_reg(6, 2, 5, 2, scaled=True))        # strh w6, [x2, x5, lsl #1]
        a.b(advance)

        a.bind(pair)
        a.emit(enc.add_imm(10, 5, 2))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        _mov(a, 15, 0x10000)
        a.emit(enc.sub_reg(11, 6, 15))
        a.emit(enc.lsr_imm(14, 11, 10))
        _mov(a, 15, 0xD800)
        a.emit(enc.orr_reg(14, 14, 15))
        a.emit(enc.and_imm(11, 11, 0x3FF))
        _mov(a, 15, 0xDC00)
        a.emit(enc.orr_reg(11, 11, 15))
        a.emit(enc.str_reg(14, 2, 5, 2, scaled=True))
        a.emit(enc.add_imm(9, 5, 1))
        a.emit(enc.str_reg(11, 2, 9, 2, scaled=True))

        a.bind(advance)
        a.emit(enc.mov_reg(5, 10))
        a.emit(enc.add_reg(4, 4, 7))
        a.b(loop)

        a.bind(finish)
        a.emit(enc.mov_reg(0, 5))
        a.emit(enc.mov_reg(1, 4))
        a.emit(enc.ret())

    def _emit_utf16_to_utf8(self) -> None:
        """``__ain_utf16_to_utf8(src, srclen, dst, cap)``.

        ``srclen`` and the second result are counted in UTF-16 **units**; ``cap``
        and the first result in bytes.  A well-formed surrogate pair becomes one
        four-byte sequence; an unpaired surrogate becomes U+FFFD.  It stops on a
        scalar that no longer fits in ``cap`` bytes.

        Leaf routine: no stack, no calls, ``x0``-``x15`` only.
        """
        a = self._begin(UTF16_TO_UTF8_SYMBOL)
        s = UTF16_TO_UTF8_SYMBOL
        loop = a.new_label(s + ".loop")
        not_high = a.new_label(s + ".not_high")
        bad = a.new_label(s + ".bad")
        have = a.new_label(s + ".have")
        two = a.new_label(s + ".two")
        three = a.new_label(s + ".three")
        four = a.new_label(s + ".four")
        advance = a.new_label(s + ".advance")
        finish = a.new_label(s + ".finish")

        # x4 source index (units), x5 destination index (bytes), x6 scalar,
        # x7 units consumed by this scalar.
        _mov(a, 4, 0)
        _mov(a, 5, 0)
        a.bind(loop)
        a.emit(enc.cmp_reg(4, 1))
        a.b_cond("hs", finish)
        a.emit(enc.ldr_reg(9, 0, 4, 2, scaled=True))        # ldrh w9, [x0, x4, lsl #1]
        _mov(a, 7, 1)
        a.emit(enc.mov_reg(6, 9))
        _mov(a, 15, 0xD800)
        a.emit(enc.sub_reg(10, 9, 15))
        a.emit(enc.cmp_imm(10, 0x400))
        a.b_cond("hs", not_high)
        a.emit(enc.add_imm(11, 4, 1))
        a.emit(enc.cmp_reg(11, 1))
        a.b_cond("hs", bad)                                 # a high surrogate at the end
        a.emit(enc.ldr_reg(12, 0, 11, 2, scaled=True))
        _mov(a, 15, 0xDC00)
        a.emit(enc.sub_reg(13, 12, 15))
        a.emit(enc.cmp_imm(13, 0x400))
        a.b_cond("hs", bad)                                 # not followed by a low one
        a.emit(enc.lsl_imm(6, 10, 10))
        a.emit(enc.add_reg(6, 6, 13))
        _mov(a, 15, 0x10000)
        a.emit(enc.add_reg(6, 6, 15))
        _mov(a, 7, 2)
        a.b(have)

        a.bind(not_high)
        _mov(a, 15, 0xDC00)
        a.emit(enc.sub_reg(10, 9, 15))
        a.emit(enc.cmp_imm(10, 0x400))
        a.b_cond("hs", have)                                # an ordinary scalar

        a.bind(bad)                                         # an unpaired surrogate
        _mov(a, 6, 0xFFFD)
        _mov(a, 7, 1)

        a.bind(have)
        a.emit(enc.cmp_imm(6, 0x80))
        a.b_cond("hs", two)
        a.emit(enc.add_imm(10, 5, 1))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        a.emit(enc.str_reg(6, 2, 5, 1))
        a.b(advance)

        a.bind(two)
        a.emit(enc.cmp_imm(6, 0x800))
        a.b_cond("hs", three)
        a.emit(enc.add_imm(10, 5, 2))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        a.emit(enc.lsr_imm(11, 6, 6))
        a.emit(enc.orr_imm(11, 11, 0xC0))
        a.emit(enc.str_reg(11, 2, 5, 1))
        a.emit(enc.and_imm(11, 6, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 1))
        a.emit(enc.str_reg(11, 2, 13, 1))
        a.b(advance)

        a.bind(three)
        _mov(a, 15, 0x10000)
        a.emit(enc.cmp_reg(6, 15))
        a.b_cond("hs", four)
        a.emit(enc.add_imm(10, 5, 3))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        a.emit(enc.lsr_imm(11, 6, 12))
        a.emit(enc.orr_imm(11, 11, 0xE0))
        a.emit(enc.str_reg(11, 2, 5, 1))
        a.emit(enc.lsr_imm(11, 6, 6))
        a.emit(enc.and_imm(11, 11, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 1))
        a.emit(enc.str_reg(11, 2, 13, 1))
        a.emit(enc.and_imm(11, 6, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 2))
        a.emit(enc.str_reg(11, 2, 13, 1))
        a.b(advance)

        a.bind(four)
        a.emit(enc.add_imm(10, 5, 4))
        a.emit(enc.cmp_reg(10, 3))
        a.b_cond("hi", finish)
        a.emit(enc.lsr_imm(11, 6, 18))
        a.emit(enc.orr_imm(11, 11, 0xF0))
        a.emit(enc.str_reg(11, 2, 5, 1))
        a.emit(enc.lsr_imm(11, 6, 12))
        a.emit(enc.and_imm(11, 11, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 1))
        a.emit(enc.str_reg(11, 2, 13, 1))
        a.emit(enc.lsr_imm(11, 6, 6))
        a.emit(enc.and_imm(11, 11, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 2))
        a.emit(enc.str_reg(11, 2, 13, 1))
        a.emit(enc.and_imm(11, 6, 0x3F))
        a.emit(enc.orr_imm(11, 11, 0x80))
        a.emit(enc.add_imm(13, 5, 3))
        a.emit(enc.str_reg(11, 2, 13, 1))

        a.bind(advance)
        a.emit(enc.mov_reg(5, 10))
        a.emit(enc.add_reg(4, 4, 7))
        a.b(loop)

        a.bind(finish)
        a.emit(enc.mov_reg(0, 5))
        a.emit(enc.mov_reg(1, 4))
        a.emit(enc.ret())
