"""Acceptance test: the stage-1 runtime (written in عين-٠) against the stage-0 one.

``مترجم/بيئة_التشغيل.عين`` is the port of :mod:`ain.backend.arm64.runtime`: the
machine code the compiler emits into every عين program -- the entry stub,
console and file output, the memory routines, integer formatting, the trap
handler, page allocation and the UTF-8/UTF-16 codecs.  ``مترجم/أدوات/اعمل_تشغيل.عين``
drives it two ways::

    اعمل_تشغيل.exe بايتات              dump the emitted bytes, symbols and fixups
    اعمل_تشغيل.exe أرقام out.exe       build a real program that calls the routines

This module therefore checks the port twice over, from both ends:

*Byte identity.*  For every configuration the tool can dump (trap emitted or
not, trap-id range check on or off, all three entry kinds, a non-default console
chunk size, and the trap message table on its own -- which is every knob
:class:`~ain.backend.arm64.runtime.Runtime` has) the stage-0 ``Runtime`` is
asked for the same thing and the two must agree byte for byte, fixup for fixup
and symbol offset for symbol offset.  Machine code has no slack, so a single
differing byte is a bug on one side or the other.

*Behaviour.*  Every routine is then exercised by a program that is linked with
the stage-1 PE writer and **run natively**, with its exact stdout bytes, stderr
bytes and exit code asserted: Arabic printed to a pipe as exact UTF-8, integer
formatting for 0, 1, -1, both 64-bit extremes and hexadecimal, the memory
routines including the zero-length and overlapping cases, UTF-8/UTF-16 round
trips for ASCII, Arabic, an astral character (so surrogate pairs are exercised)
and malformed input, page allocation, reading standard input, both non-unit
entry kinds, and the trap handler printing its message and exiting with the
documented code 3.

The console half of ``__ain_write`` cannot be seen through a pipe -- a pipe is
exactly what makes it take the ``WriteFile`` branch -- so one test runs the same
program attached to a **pseudoconsole** (:func:`run_on_a_pseudoconsole`) and
asserts that ``__ain_console_state`` now says "console", that the Arabic really
comes back out of ``WriteConsoleW``, and that a line longer than the 512-unit
chunk buffer survives the chunking loop intact.

Building the tool needs stage 0; running anything needs a Windows arm64 host, so
elsewhere the test still compiles the stage-1 sources (which catches a source
that stopped compiling) and skips the rest.
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
# ``unittest discover -s tests`` puts HERE on sys.path, ``python -m unittest
# tests.test_stage1_runtime`` does not; insert both so the sibling helpers below
# import identically under either spelling.
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import pe_inspect  # noqa: E402  (independent PE parser, never imports pe.py)
from ain import driver  # noqa: E402
from ain.backend.arm64 import runtime as rt  # noqa: E402
from ain.backend.arm64.asm import Assembler  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اعمل_تشغيل.عين")
RUNTIME = os.path.join(STAGE1, "بيئة_التشغيل.عين")
TIMEOUT = 120.0

#: Section indices the tool gives its three assemblers.
TEXT_SECTION = 0
RDATA_SECTION = 1
DATA_SECTION = 2

#: The entry and result-handler symbols the tool emits.
ENTRY = "prog_main"
RESULT_HANDLER = "prog_result"

#: ``__ain_trap`` message texts the tool puts in its table, in trap-id order.
TRAP_MESSAGES = (
    "برنامج.عين:1:1: قسمة على صفر",
    "برنامج.عين:3:5: خرجت بره حدود القايمة",
)
PANIC_MESSAGE = "وقّف: البرنامج وقّف نفسه"

#: ``ابني_طرفية`` writes this many Arabic letters on one line; it is above the
#: 512-unit ``WriteConsoleW`` chunk so the console loop has to go round twice.
LONG_LINE = 600
ARABIC_BEH = "ب"


def lines(*items: str) -> bytes:
    """The UTF-8 bytes of ``items``, each followed by a newline."""
    return "".join(item + "\n" for item in items).encode("utf-8")


# --------------------------------------------------------------------------- #
# The stage-0 answer                                                           #
# --------------------------------------------------------------------------- #


class Emitted:
    """What one side emitted: the bytes, the fixups and the symbol offsets."""

    def __init__(self, code: bytes, data: bytes, fixups, symbols) -> None:
        self.code = code
        self.data = data
        self.fixups = fixups          # [(offset, kind, symbol, addend, section)]
        self.symbols = symbols        # {name: offset}


def stage0_runtime(
    *,
    trap_message_count=None,
    emit_trap: bool = True,
    entry_kind: rt.EntryKind = rt.EntryKind.UNIT,
    utf16_chunk_units: int = 512,
) -> Emitted:
    """``Runtime.emit_all`` under the stage-1 tool's exact configuration."""
    text = Assembler(TEXT_SECTION, is_code=True)
    data = Assembler(DATA_SECTION, is_code=False)
    runtime = rt.Runtime(
        text=text,
        data=data,
        trap_message_count=trap_message_count,
        emit_trap=emit_trap,
        utf16_chunk_units=utf16_chunk_units,
    )
    runtime.emit_all(
        entry_symbol=ENTRY,
        entry_kind=entry_kind,
        result_handler=RESULT_HANDLER if entry_kind is rt.EntryKind.RESULT else None,
    )
    both = dict(data.symbols_defined)
    both.update(text.symbols_defined)
    return Emitted(
        text.finalize(),
        data.finalize(),
        [(f.offset, f.kind, f.symbol, f.addend, f.section_index) for f in text.fixups],
        both,
    )


def stage0_trap_table() -> Emitted:
    """The ``.rdata`` the tool's ``حط_جدول_الفخ`` builds: the two message strings,
    then the ``{ptr, len}`` array ``__ain_trap`` indexes."""
    a = Assembler(RDATA_SECTION, is_code=False)
    entries = []
    for index, message in enumerate(TRAP_MESSAGES):
        name = f"trap{index}"
        a.define_symbol(name)
        raw = message.encode("utf-8")
        a.emit_bytes(raw)
        entries.append((name, len(raw)))
    rt.emit_trap_message_table(a, entries)
    return Emitted(
        a.finalize(),
        b"",
        [(f.offset, f.kind, f.symbol, f.addend, f.section_index) for f in a.fixups],
        dict(a.symbols_defined),
    )


def parse_dump(text: str) -> Emitted:
    """Parse what ``اعمل_تشغيل بايتات…`` printed."""
    code = data = b""
    fixups = []
    symbols = {}
    for line in text.splitlines():
        if not line:
            continue
        head, _, rest = line.partition(" ")
        if head == "كود":
            code = bytes.fromhex(rest)
        elif head == "بيانات":
            data = bytes.fromhex(rest)
        elif head == "ر":
            name, offset = rest.rsplit(" ", 1)
            symbols[name] = int(offset)
        elif head == "ت":
            offset, kind, symbol, addend, section = rest.split(" ")
            fixups.append((int(offset), kind, symbol, int(addend), int(section)))
    return Emitted(code, data, fixups, symbols)


def first_difference(expected: bytes, got: bytes) -> str:
    """A readable report of where two byte strings stop agreeing."""
    if expected == got:
        return "مفيش فرق"
    head = ""
    if len(expected) != len(got):
        head = f"الطول مختلف: المرحلة صفر {len(expected)} بايت، المرحلة ١ {len(got)}\n"
    for i in range(min(len(expected), len(got))):
        if expected[i] != got[i]:
            word = i // 4 * 4
            return (
                head
                + f"أول فرق عند البايت {i} (كلمة {word // 4}، إزاحة 0x{word:X}):\n"
                + f"  المرحلة صفر {expected[word:word + 4].hex()}\n"
                + f"  المرحلة ١   {got[word:word + 4].hex()}"
            )
    return head + "الأقصر بادئة من الأطول"


# --------------------------------------------------------------------------- #
# A pseudoconsole, so the console half of __ain_write can be seen              #
# --------------------------------------------------------------------------- #

#: ``ctypes.wintypes`` only exists on Windows; the structures below and the
#: pseudoconsole test are skipped everywhere else.
try:
    from ctypes import wintypes as _wt
except (ImportError, ValueError):  # pragma: no cover - not Windows
    _wt = None


if _wt is not None:

    class _COORD(ctypes.Structure):
        _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

    class _STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", _wt.DWORD), ("lpReserved", _wt.LPWSTR),
            ("lpDesktop", _wt.LPWSTR), ("lpTitle", _wt.LPWSTR),
            ("dwX", _wt.DWORD), ("dwY", _wt.DWORD),
            ("dwXSize", _wt.DWORD), ("dwYSize", _wt.DWORD),
            ("dwXCountChars", _wt.DWORD), ("dwYCountChars", _wt.DWORD),
            ("dwFillAttribute", _wt.DWORD), ("dwFlags", _wt.DWORD),
            ("wShowWindow", _wt.WORD), ("cbReserved2", _wt.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
            ("hStdInput", _wt.HANDLE), ("hStdOutput", _wt.HANDLE),
            ("hStdError", _wt.HANDLE),
        ]

    class _STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class _PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", _wt.HANDLE), ("hThread", _wt.HANDLE),
            ("dwProcessId", _wt.DWORD), ("dwThreadId", _wt.DWORD),
        ]


_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_STARTF_USESTDHANDLES = 0x00000100


#: What conhost mixes into a pseudoconsole's output: an OSC string (ends at BEL
#: or ST), a CSI sequence (ends at a byte in @-~), and a bare two-byte escape.
_VT = re.compile(
    "\x1b\\][^\x07\x1b]*(?:\x07|\x1b\\\\)"      # OSC … BEL / ST
    "|\x1b\\[[0-9;?]*[ -/]*[@-~]"                # CSI … final
    "|\x1b[@-Z\\\\-_]"                           # ESC + one byte
)


def strip_vt(text: str) -> str:
    """``text`` with the terminal control sequences taken out."""
    return _VT.sub("", text)


def conpty_available() -> bool:
    """Is ``CreatePseudoConsole`` there (Windows 10 1809 and later)?"""
    if sys.platform != "win32" or _wt is None:
        return False
    try:
        return hasattr(ctypes.WinDLL("kernel32"), "CreatePseudoConsole")
    except OSError:  # pragma: no cover
        return False


def run_on_a_pseudoconsole(path: str, *, cols: int = 200, rows: int = 60,
                           timeout_ms: int = 30000):
    """Run a console program attached to a pseudoconsole.

    ``CreatePseudoConsole`` gives conhost a pipe instead of a window, so the
    child really is talking to a console -- ``GetConsoleMode`` succeeds and
    ``WriteConsoleW`` is the only way its output reaches us -- and what it
    printed comes back as UTF-8 with VT sequences mixed in.  Returns
    ``(exit code, raw bytes)``.

    The standard handles must be nulled explicitly (``STARTF_USESTDHANDLES``
    with three NULLs): without that ``CreateProcess`` copies the *parent's*
    standard handles into the child, and under a test runner those are pipes --
    the child would attach to the pseudoconsole and still write to a pipe, which
    is exactly the case this helper exists to rule out.
    """
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    HPCON = _wt.HANDLE
    LIST = ctypes.c_void_p

    k32.CreatePipe.argtypes = [
        ctypes.POINTER(_wt.HANDLE), ctypes.POINTER(_wt.HANDLE),
        ctypes.c_void_p, _wt.DWORD,
    ]
    k32.CreatePipe.restype = _wt.BOOL
    k32.CreatePseudoConsole.argtypes = [
        _COORD, _wt.HANDLE, _wt.HANDLE, _wt.DWORD, ctypes.POINTER(HPCON),
    ]
    k32.CreatePseudoConsole.restype = ctypes.c_long
    k32.ClosePseudoConsole.argtypes = [HPCON]
    k32.ClosePseudoConsole.restype = None
    k32.InitializeProcThreadAttributeList.argtypes = [
        LIST, _wt.DWORD, _wt.DWORD, ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.InitializeProcThreadAttributeList.restype = _wt.BOOL
    k32.UpdateProcThreadAttribute.argtypes = [
        LIST, _wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
        ctypes.c_size_t, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.UpdateProcThreadAttribute.restype = _wt.BOOL
    k32.DeleteProcThreadAttributeList.argtypes = [LIST]
    k32.DeleteProcThreadAttributeList.restype = None
    k32.CreateProcessW.argtypes = [
        _wt.LPCWSTR, _wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
        _wt.BOOL, _wt.DWORD, ctypes.c_void_p, _wt.LPCWSTR,
        ctypes.POINTER(_STARTUPINFOEXW), ctypes.POINTER(_PROCESS_INFORMATION),
    ]
    k32.CreateProcessW.restype = _wt.BOOL
    k32.ReadFile.argtypes = [
        _wt.HANDLE, ctypes.c_void_p, _wt.DWORD,
        ctypes.POINTER(_wt.DWORD), ctypes.c_void_p,
    ]
    k32.ReadFile.restype = _wt.BOOL

    inr, inw = _wt.HANDLE(), _wt.HANDLE()
    outr, outw = _wt.HANDLE(), _wt.HANDLE()
    if not k32.CreatePipe(ctypes.byref(inr), ctypes.byref(inw), None, 0):
        raise OSError(ctypes.get_last_error())
    if not k32.CreatePipe(ctypes.byref(outr), ctypes.byref(outw), None, 0):
        raise OSError(ctypes.get_last_error())
    console = HPCON()
    status = k32.CreatePseudoConsole(_COORD(cols, rows), inr, outw, 0,
                                     ctypes.byref(console))
    if status != 0:
        raise OSError(f"CreatePseudoConsole 0x{status & 0xFFFFFFFF:08X}")
    k32.CloseHandle(inr)
    k32.CloseHandle(outw)

    size = ctypes.c_size_t(0)
    k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    attributes = ctypes.cast(buffer, LIST)
    if not k32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
        raise OSError(ctypes.get_last_error())
    if not k32.UpdateProcThreadAttribute(
        attributes, 0, ctypes.c_size_t(_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE),
        ctypes.cast(console, ctypes.c_void_p), ctypes.sizeof(HPCON), None, None,
    ):
        raise OSError(ctypes.get_last_error())

    info = _STARTUPINFOEXW()
    info.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
    info.lpAttributeList = attributes
    info.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
    info.StartupInfo.hStdInput = None
    info.StartupInfo.hStdOutput = None
    info.StartupInfo.hStdError = None
    process = _PROCESS_INFORMATION()
    command = ctypes.create_unicode_buffer('"' + path + '"')
    if not k32.CreateProcessW(
        None, command, None, None, False, _EXTENDED_STARTUPINFO_PRESENT,
        None, None, ctypes.byref(info), ctypes.byref(process),
    ):
        raise OSError(ctypes.get_last_error())

    chunks = []

    def reader() -> None:
        block = ctypes.create_string_buffer(8192)
        read = _wt.DWORD()
        while k32.ReadFile(outr, block, 8192, ctypes.byref(read), None) and read.value:
            chunks.append(block.raw[:read.value])

    pump = threading.Thread(target=reader, daemon=True)
    pump.start()
    k32.WaitForSingleObject(process.hProcess, timeout_ms)
    code = _wt.DWORD()
    k32.GetExitCodeProcess(process.hProcess, ctypes.byref(code))
    # conhost keeps rendering for a moment after the child leaves, and
    # ``ClosePseudoConsole`` cuts the pipe, so drain until nothing new arrives
    # for a while -- otherwise the tail of a long line goes missing.
    seen = -1
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        now = sum(len(chunk) for chunk in chunks)
        if now == seen:
            break
        seen = now
        time.sleep(0.2)
    k32.ClosePseudoConsole(console)     # this is what ends the reader's pipe
    pump.join(10)
    for handle in (outr, inw, process.hThread, process.hProcess):
        k32.CloseHandle(handle)
    k32.DeleteProcThreadAttributeList(attributes)
    return code.value, b"".join(chunks)


# --------------------------------------------------------------------------- #
# The test                                                                     #
# --------------------------------------------------------------------------- #


class Stage1Runtime(unittest.TestCase):
    maxDiff = None
    _exe = None
    _dir = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        # بيئة تشغيل المرحلة ١ مقابل المرحلة صفر بايت ببايت، والبرامج صور ويندوز بتتشغّل — ويندوز بس.
        if sys.platform != "win32":
            raise unittest.SkipTest("بيقارن بيئة تشغيل «PE» بالمرحلة صفر وبيشغّلها — ويندوز بس")
        for path in (RUNTIME, TOOL):
            if not os.path.isfile(path):
                raise unittest.SkipTest(f"مفيش {path}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-runtime-")
        cls._dir = cls._tmp.name
        exe = os.path.join(cls._dir, "اعمل_تشغيل.exe")
        import io

        options = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        result, image = driver.compile_program(options, out=io.StringIO())
        rendered = result.diags.render_all(result.source_map) if len(result.diags) else ""
        if result.diags.has_errors or not image:
            raise AssertionError(f"أداة المرحلة ١ مش بتترجم:\n{rendered}")
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # -- helpers ----------------------------------------------------------- #

    def need_host(self) -> None:
        if not can_run():
            self.skipTest("تشغيل ملف PE محتاج ويندوز على arm64")

    def dump(self, verb: str) -> Emitted:
        """Run the tool's dump verb and parse what it printed."""
        self.need_host()
        completed = subprocess.run(
            [self._exe, verb], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            completed.returncode, 0,
            f"اعمل_تشغيل {verb}: {completed.stderr.decode('utf-8', 'replace')[:800]}",
        )
        self.assertEqual(completed.stderr, b"", f"اعمل_تشغيل {verb} كتبت على مجرى الأخطاء")
        return parse_dump(completed.stdout.decode("utf-8"))

    def build(self, verb: str, name: str) -> str:
        """Run the tool and return the path of the image it wrote."""
        self.need_host()
        out = os.path.join(self._dir, name)
        completed = subprocess.run(
            [self._exe, verb, out], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            completed.returncode, 0,
            f"اعمل_تشغيل {verb}: {completed.stderr.decode('utf-8', 'replace')[:800]}",
        )
        self.assertEqual(completed.stderr, b"", f"اعمل_تشغيل {verb} كتبت على مجرى الأخطاء")
        self.assertTrue(os.path.isfile(out), f"اعمل_تشغيل {verb} مكتبتش الملف")
        return out

    def run_image(self, verb: str, name: str, stdin: bytes = b""):
        """Build the program, run it, and hand back the completed process."""
        path = self.build(verb, name)
        return subprocess.run([path], input=stdin, capture_output=True, timeout=TIMEOUT)

    def assert_emitted(self, expected: Emitted, got: Emitted, what: str) -> None:
        self.assertEqual(
            got.code, expected.code,
            f"{what}: بايتات الكود مش متطابقة\n{first_difference(expected.code, got.code)}",
        )
        self.assertEqual(
            got.data, expected.data,
            f"{what}: بايتات البيانات مش متطابقة\n{first_difference(expected.data, got.data)}",
        )
        self.assertEqual(got.fixups, expected.fixups, f"{what}: التصحيحات مش متطابقة")
        self.assertTrue(got.symbols, f"{what}: مفيش رموز في الخرج")
        for name, offset in got.symbols.items():
            self.assertEqual(
                offset, expected.symbols.get(name, -1),
                f"{what}: الرمز {name} في مكان مختلف",
            )

    def assert_run(self, completed, out: bytes, err: bytes, code: int, what: str) -> None:
        detail = (
            f"{what}\nstdout={completed.stdout!r}\nstderr={completed.stderr!r}\n"
            f"exit={completed.returncode}"
        )
        self.assertEqual(completed.stdout, out, detail)
        self.assertEqual(completed.stderr, err, detail)
        self.assertEqual(completed.returncode, code, detail)

    # -- the sources still build ------------------------------------------- #

    def test_tool_builds(self) -> None:
        """The stage-1 runtime and its tool still compile with stage 0."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    # -- byte identity with the stage-0 runtime ---------------------------- #

    def test_runtime_bytes_are_identical(self) -> None:
        """Every routine, the default configuration: byte for byte."""
        self.assert_emitted(stage0_runtime(), self.dump("بايتات"), "بيئة التشغيل")

    def test_runtime_bytes_with_a_checked_trap_id(self) -> None:
        """``trap_message_count`` makes ``__ain_trap`` range-check its argument."""
        self.assert_emitted(
            stage0_runtime(trap_message_count=7), self.dump("بايتات_محدود"),
            "بيئة التشغيل بفحص مدى الفخ",
        )

    def test_runtime_bytes_without_the_trap_routine(self) -> None:
        """``emit_trap = False`` leaves ``__ain_trap`` (and its table) out."""
        got = self.dump("بايتات_بدون_فخ")
        expected = stage0_runtime(emit_trap=False)
        self.assertEqual(got.symbols.pop(rt.TRAP_SYMBOL, None), -1,
                         "من غير فخ المفروض __ain_trap مش متعرّف")
        self.assert_emitted(expected, got, "بيئة التشغيل من غير فخ")
        self.assertNotIn(
            rt.TRAP_MESSAGE_TABLE_SYMBOL, [fixup[2] for fixup in got.fixups],
            "من غير فخ مفيش إشارة لجدول الرسايل",
        )

    def test_entry_stub_for_an_exit_code(self) -> None:
        """``EntryKind.EXIT_CODE``: the entry's ``w0`` goes straight to ExitProcess."""
        self.assert_emitted(
            stage0_runtime(entry_kind=rt.EntryKind.EXIT_CODE), self.dump("بايتات_كود"),
            "__ain_start بكود خروج",
        )

    def test_entry_stub_for_a_result(self) -> None:
        """``EntryKind.RESULT``: the caller's result handler is called first."""
        got = self.dump("بايتات_نتيجة")
        self.assert_emitted(
            stage0_runtime(entry_kind=rt.EntryKind.RESULT), got, "__ain_start بنتيجة",
        )
        self.assertIn(RESULT_HANDLER, [fixup[2] for fixup in got.fixups])

    def test_console_chunk_size_is_wired_through(self) -> None:
        """``utf16_chunk_units`` sizes the stack buffer __ain_write converts into."""
        self.assert_emitted(
            stage0_runtime(utf16_chunk_units=64), self.dump("بايتات_قطعة"),
            "قطعة WriteConsoleW ٦٤ وحدة",
        )

    def test_trap_message_table_is_identical(self) -> None:
        """The ``{ptr, len}`` array, with a ``PE_DIR64`` fixup per entry."""
        got = self.dump("بايتات_جدول")
        self.assert_emitted(stage0_trap_table(), got, "جدول رسايل الفخ")
        self.assertEqual([fixup[1] for fixup in got.fixups], ["PE_DIR64", "PE_DIR64"])

    def test_every_documented_symbol_is_defined(self) -> None:
        """The symbol contract the code generator emits calls against."""
        got = self.dump("بايتات")
        for symbol in rt.RUNTIME_SYMBOLS + (rt.START_SYMBOL, rt.STATE_SYMBOL,
                                            rt.NEWLINE_SYMBOL, rt.BAD_TRAP_SYMBOL):
            self.assertIn(symbol, got.symbols, f"الرمز {symbol} مش متعرّف")
            self.assertGreaterEqual(got.symbols[symbol], 0, symbol)

    # -- the routines, running natively ------------------------------------ #

    def test_arabic_to_a_pipe_is_exact_utf8(self) -> None:
        """Redirected output stays byte-exact UTF-8 (the ``WriteFile`` branch)."""
        completed = self.run_image("عربي", "عربي.exe")
        self.assert_run(
            completed,
            "أهلا يا دنيا\nعين: لغة برمجة بالعربي\nASCII 0123456789\n".encode("utf-8"),
            "عين: لغة برمجة بالعربي\n".encode("utf-8"),
            0,
            "__ain_write على أنبوبة",
        )

    def test_integer_formatting(self) -> None:
        """``__ain_fmt_int`` and ``__ain_fmt_u64`` over the whole 64-bit range."""
        completed = self.run_image("أرقام", "أرقام.exe")
        self.assert_run(
            completed,
            lines(
                "0",                        # صفر
                "1",
                "-1",
                "-9223372036854775808",     # أصغر ص٦٤: سالبها هو نفسه
                "9223372036854775807",      # أكبر ص٦٤
                "18446744073709551615",     # نفس البتات من غير إشارة
                "deadbeef",                 # ستّاشري صغير
                "DEADBEEF",                 # ستّاشري كبير
                "ff",
                "8000000000000000",
                "12345",                    # أساس مش ١٦ يبقى ١٠
                "0",                        # __ain_fmt_u64
                "18446744073709551615",
            ),
            b"",
            0,
            "__ain_fmt_int",
        )

    def test_memory_routines(self) -> None:
        """copy, fill, compare and equality -- zero length and overlap included."""
        completed = self.run_image("ذاكرة", "ذاكرة.exe")
        self.assert_run(
            completed,
            lines(
                "========",                 # __ain_memset
                "0123456789abcdef",         # __ain_memcpy
                "zzzz",                     # نسخ بطول صفر مبيلمسش الهدف
                "456789abcdef",             # تداخل، الهدف قبل المصدر
                "AAAAAAAA",                 # تداخل، الهدف بعد المصدر: نشر البايت
                "0",                        # memcmp متساويين
                "-1",                       # "abc" < "abd"
                "1",                        # "abd" > "abc"
                "0",                        # memcmp بطول صفر
                "0",                        # أول حرفين متساويين
                "254",                      # 0xFF مقابل 0x01 — البايتات من غير إشارة
                "-254",
                "1",                        # memeq متساويين
                "0",
                "1",
                "1",                        # memeq بطول صفر
            ),
            b"",
            0,
            "روتينات الذاكرة",
        )

    def test_unicode_round_trips(self) -> None:
        """UTF-8 <-> UTF-16 for ASCII, Arabic, an astral scalar and bad bytes."""
        completed = self.run_image("يونيكود", "يونيكود.exe")
        self.assert_run(
            completed,
            lines(
                # آسكي: تلات وحدات، تلات بايتات
                "Hi!", "3", "3", "3",
                # عربي: أربع وحدات من تمن بايتات
                "عربي", "4", "8", "8",
                # فوق المستوى الأساسي: وحدتين (زوج بدايل) من أربع بايتات
                "\U0001D11E", "2", "4", "4",
                # بايتات بايظة: استكمال شارد، بادئة مقطوعة، وبعدين 'A'
                "��A", "3", "3", "7",
                # السعة بتقطع عند حد قيمة كاملة، مبتقسمش زوج بدايل
                "عر", "2", "4", "4",
                # زوج بدايل سليم في يونيكود-١٦
                "\U0001D11E", "4", "2",
                # بديل شارد بيبقى U+FFFD
                "A�B", "5", "3",
                # مفيش مكان لأربع بايتات: مفيش تقدّم خالص
                "", "0", "0",
            ),
            b"",
            0,
            "محوّلات اليونيكود",
        )

    def test_page_allocation(self) -> None:
        """``__ain_alloc_pages`` commits a whole page, ``__ain_free_pages`` returns it."""
        completed = self.run_image("صفحات", "صفحات.exe")
        self.assert_run(
            completed, lines("PPPPP", "QQQQQQ", "1"), b"", 0, "الصفحات",
        )

    def test_read_echoes_standard_input(self) -> None:
        """``__ain_read`` gives back the exact bytes a pipe carried in."""
        payload = "سلام يا عالم\nسطر تاني\n".encode("utf-8")
        completed = self.run_image("قراية", "قراية.exe", stdin=payload)
        self.assert_run(completed, payload, b"", 0, "__ain_read")

    def test_entry_returning_an_exit_code(self) -> None:
        completed = self.run_image("كود", "كود.exe")
        self.assert_run(completed, b"", b"", 42, "دخول بكود خروج")

    def test_entry_returning_a_result(self) -> None:
        """The caller's handler prints and decides the exit code."""
        completed = self.run_image("نتيجة", "نتيجة.exe")
        self.assert_run(
            completed, b"", "مشكلة: البرنامج رجّع غلطة\n".encode("utf-8"), 1,
            "دخول بنتيجة",
        )

    def test_trap_prints_its_message_and_exits_three(self) -> None:
        """``__ain_trap(1)``: the message from the table, a newline, exit 3."""
        completed = self.run_image("فخ", "فخ.exe")
        self.assert_run(
            completed, b"", (TRAP_MESSAGES[1] + "\n").encode("utf-8"),
            rt.TRAP_EXIT_CODE, "__ain_trap",
        )

    def test_trap_index_outside_the_table(self) -> None:
        """With a known message count a bad id prints the fallback, not garbage."""
        completed = self.run_image("فخ_غلط", "فخ_غلط.exe")
        self.assert_run(
            completed, b"", (rt.BAD_TRAP_MESSAGE + "\n").encode("utf-8"),
            rt.TRAP_EXIT_CODE, "__ain_trap برقم بره الجدول",
        )

    def test_panic(self) -> None:
        """``__ain_panic``: a ready message on standard error, exit 3."""
        completed = self.run_image("وقف", "وقف.exe")
        self.assert_run(
            completed, b"", (PANIC_MESSAGE + "\n").encode("utf-8"),
            rt.TRAP_EXIT_CODE, "__ain_panic",
        )

    # -- the console branch ------------------------------------------------ #

    def test_console_state_says_pipe_when_redirected(self) -> None:
        """Through a pipe: state 2, and the bytes come out unchanged."""
        completed = self.run_image("طرفية", "طرفية-أنبوبة.exe")
        self.assert_run(
            completed,
            lines("2", "2", "أهلا يا دنيا", ARABIC_BEH * LONG_LINE),
            b"",
            0,
            "الطريق المحوّل",
        )

    def test_console_path_through_a_pseudoconsole(self) -> None:
        """On a real console: state 1, and Arabic goes out through WriteConsoleW.

        A raw ``WriteFile`` of UTF-8 does not print Arabic on a Windows console,
        so this is the branch ruling 25 exists for.  The long line is above the
        512-unit chunk buffer, so the ``WriteConsoleW`` loop has to go round more
        than once and every letter still has to arrive.
        """
        self.need_host()
        if not conpty_available():
            self.skipTest("مفيش CreatePseudoConsole على الجهاز ده")
        path = self.build("طرفية", "طرفية-طرفية.exe")
        code, raw = run_on_a_pseudoconsole(path)
        text = strip_vt(raw.decode("utf-8", "replace"))
        detail = f"exit={code} bytes={len(raw)}\n{text[:400]!r}"
        self.assertEqual(code, 0, detail)
        # ‎__ain_console_state‎ said "console" for both standard output and error.
        self.assertIn("1\r\n1\r\n", text, f"المفروض الحالة ١ للاتنين\n{detail}")
        self.assertIn("أهلا يا دنيا", text, f"العربي مطلعش من الطرفية\n{detail}")
        # Every letter of the long line survived the chunked WriteConsoleW loop
        # (conhost wraps it across rows, so only the count can be asserted).
        self.assertEqual(
            text.count(ARABIC_BEH), LONG_LINE,
            f"لفة القطع ضيّعت حروف: لقينا {text.count(ARABIC_BEH)}\n{detail}",
        )

    # -- the images themselves --------------------------------------------- #

    def test_images_validate(self) -> None:
        """The independent PE parser accepts what the tool linked."""
        for verb, name in (("عربي", "عربي-فحص.exe"), ("فخ", "فخ-فحص.exe")):
            with self.subTest(verb=verb):
                with open(self.build(verb, name), "rb") as handle:
                    data = handle.read()
                image = pe_inspect.parse_pe(data)
                report = pe_inspect.validate_pe(image)
                self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
                self.assertEqual(report.warnings, [], pe_inspect.dump(image, report))
                names = [section.name for section in image.sections]
                self.assertEqual(names[:3], [".text", ".rdata", ".data"])
                by_dll = {d.dll: d for d in image.imports}
                self.assertEqual(
                    [f.name for f in by_dll["kernel32.dll"].functions],
                    list(rt.KERNEL32_IMPORTS),
                    "لازم كل استيرادات بيئة التشغيل تكون موجودة وبالترتيب",
                )


if __name__ == "__main__":
    unittest.main()
