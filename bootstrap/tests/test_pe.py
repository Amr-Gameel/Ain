"""Tests for ``ain.backend.pe`` (PE32+ writer) checked with the independent
``pe_inspect`` parser, plus end-to-end runs of the produced executables when
the host can execute them.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v
"""

from __future__ import annotations

import atexit
import contextlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import pe_inspect  # noqa: E402  (independent parser; never imports pe.py)
from ain.backend import pe  # noqa: E402
from ain.backend.pe import BSS, DATA, DIR64, RDATA, TEXT, Fixup, LinkError, Section, link, link_pe  # noqa: E402

NOP = 0xD503201F
RET = 0xD65F03C0
KERNEL32 = {"kernel32.dll": ["ExitProcess", "WriteFile", "GetStdHandle"]}


# --------------------------------------------------------------------------- #
# Test-local fixup appliers (the real ones live in the arm64 backend)         #
# --------------------------------------------------------------------------- #


def arm64_apply_fixup(buf: bytearray, fx: Fixup, place_rva: int, target_rva: int) -> None:
    """Minimal AArch64 relocation support: ADRP, ADD_LO12, LDR64_LO12, BL26."""
    (insn,) = struct.unpack_from("<I", buf, fx.offset)
    if fx.kind == "ADRP":
        delta = (target_rva >> 12) - (place_rva >> 12)
        if not -(1 << 20) <= delta < (1 << 20):
            raise ValueError("ADRP out of range")
        insn |= ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5)
    elif fx.kind == "ADD_LO12":
        insn |= (target_rva & 0xFFF) << 10
    elif fx.kind == "LDR64_LO12":
        if target_rva & 7:
            raise ValueError("LDR64 target not 8-byte aligned")
        insn |= ((target_rva & 0xFFF) >> 3) << 10
    elif fx.kind == "BL26":
        delta = (target_rva - place_rva) >> 2
        insn |= delta & 0x03FFFFFF
    else:
        raise ValueError(f"unknown fixup kind {fx.kind!r}")
    struct.pack_into("<I", buf, fx.offset, insn)


def x64_apply_fixup(buf: bytearray, fx: Fixup, place_rva: int, target_rva: int) -> None:
    """x86-64: REL32 (disp32 relative to the end of the 4-byte field) and ABS32_RVA."""
    if fx.kind == "REL32":
        struct.pack_into("<i", buf, fx.offset, target_rva - (place_rva + 4))
    elif fx.kind == "ABS32_RVA":
        struct.pack_into("<I", buf, fx.offset, target_rva)
    else:
        raise ValueError(f"unknown fixup kind {fx.kind!r}")


@dataclass
class Recorded:
    fixup: Fixup
    place_rva: int
    target_rva: int


class RecordingApplier:
    """Records every call without touching the bytes."""

    def __init__(self) -> None:
        self.calls: list[Recorded] = []

    def __call__(self, buf: bytearray, fx: Fixup, place_rva: int, target_rva: int) -> None:
        assert isinstance(buf, bytearray)
        self.calls.append(Recorded(fx, place_rva, target_rva))


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #


def words(*values: int) -> bytearray:
    return bytearray(struct.pack("<%dI" % len(values), *values))


def minimal_inputs() -> tuple[list[Section], dict[str, tuple[int, int]]]:
    text = Section(".text", words(NOP, NOP, NOP, RET), TEXT)
    rdata = Section(".rdata", bytearray(b"hello\0"), RDATA)
    symbols = {"_start": (0, 0), "msg": (1, 0), "msg_end": (1, 6)}
    return [text, rdata], symbols


def parse_and_validate(blob: bytes) -> tuple[pe_inspect.PEImage, pe_inspect.Report]:
    image = pe_inspect.parse_pe(blob)
    return image, pe_inspect.validate_pe(image)


def native_machine() -> int | None:
    """IMAGE_FILE_MACHINE_* of the host CPU (Windows only), else None."""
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
ERROR_EXE_MACHINE_TYPE_MISMATCH = 216


_EXE_DIR: str | None = None


def exe_dir() -> str:
    """One temporary directory for every executable the end-to-end tests run."""
    global _EXE_DIR
    if _EXE_DIR is None:
        _EXE_DIR = tempfile.mkdtemp(prefix="ain_pe_")
        atexit.register(cleanup_exe_dir)
    return _EXE_DIR


def cleanup_exe_dir(deadline: float = 10.0) -> None:
    """Remove the executables, retrying for a while: antivirus scanners and the
    x64 emulator's XtaCache service may keep a freshly run .exe open after it
    has exited.  Gives up silently (the directory lives in %TEMP%)."""
    global _EXE_DIR
    if _EXE_DIR is None:
        return
    end = time.monotonic() + deadline
    while True:
        try:
            shutil.rmtree(_EXE_DIR)
        except OSError:
            if time.monotonic() < end:
                time.sleep(0.25)
                continue
            return
        _EXE_DIR = None
        return


def run_exe(blob: bytes, name: str) -> subprocess.CompletedProcess[bytes]:
    path = os.path.join(exe_dir(), name)
    with open(path, "wb") as handle:
        handle.write(blob)
    return subprocess.run([path], capture_output=True, timeout=60)


# --------------------------------------------------------------------------- #
# Programs used by the end-to-end tests                                       #
# --------------------------------------------------------------------------- #

HELLO = b"salam ya 3alam\r\n"

Insn = tuple[int, str | None, str | None]  # (word, fixup kind, symbol)

ARM64_PROLOGUE: list[Insn] = [
    (0xD100C3FF, None, None),  # sub  sp, sp, #48
    (0xA9007BFD, None, None),  # stp  x29, x30, [sp]
    (0x910003FD, None, None),  # mov  x29, sp
]


def arm64_call_import(func: str) -> list[Insn]:
    return [
        (0x90000010, "ADRP", "__imp_" + func),  # adrp x16, __imp_func
        (0xF9400210, "LDR64_LO12", "__imp_" + func),  # ldr  x16, [x16, :lo12:__imp_func]
        (0xD63F0200, None, None),  # blr  x16
    ]


def arm64_write_and_exit(exit_code: int) -> list[Insn]:
    """GetStdHandle(-11); WriteFile(h, msg, len, &n, NULL); ExitProcess(exit_code)."""
    return [
        (0x12800140, None, None),  # movn w0, #10             ; w0 = -11 (STD_OUTPUT_HANDLE)
        *arm64_call_import("GetStdHandle"),
        (0x90000001, "ADRP", "msg"),  # adrp x1, msg
        (0x91000021, "ADD_LO12", "msg"),  # add  x1, x1, :lo12:msg
        (0x52800002 | (len(HELLO) << 5), None, None),  # mov  w2, #len
        (0x910083E3, None, None),  # add  x3, sp, #32          ; &bytes_written
        (0xD2800004, None, None),  # mov  x4, #0               ; lpOverlapped
        *arm64_call_import("WriteFile"),
        (0x52800000 | (exit_code << 5), None, None),  # mov  w0, #exit_code
        *arm64_call_import("ExitProcess"),
        (0xD4200000, None, None),  # brk  #0
    ]


def arm64_assemble(program: list[Insn]) -> tuple[bytearray, list[Fixup]]:
    code = bytearray()
    fixups: list[Fixup] = []
    for word, kind, symbol in program:
        if kind is not None:
            assert symbol is not None
            fixups.append(Fixup(0, len(code), kind, symbol, 0))
        code += struct.pack("<I", word)
    return code, fixups


def arm64_hello_program() -> tuple[bytearray, list[Fixup]]:
    return arm64_assemble(ARM64_PROLOGUE + arm64_write_and_exit(42))


def arm64_fnptr_program() -> tuple[bytearray, list[Fixup], int]:
    """``_start`` calls ``worker`` through a pointer stored in .data (DIR64)."""
    start: list[Insn] = [
        *ARM64_PROLOGUE,
        (0x90000010, "ADRP", "fnptr"),  # adrp x16, fnptr
        (0xF9400210, "LDR64_LO12", "fnptr"),  # ldr  x16, [x16, :lo12:fnptr]   ; x16 = worker (relocated)
        (0xD63F0200, None, None),  # blr  x16
        (0x52800560, None, None),  # mov  w0, #43   (only reached if worker returns)
        *arm64_call_import("ExitProcess"),
        (0xD4200000, None, None),  # brk #0
    ]
    worker = ARM64_PROLOGUE + arm64_write_and_exit(42)
    code, fixups = arm64_assemble(start + worker)
    return code, fixups, 4 * len(start)


class X64Asm:
    def __init__(self) -> None:
        self.code = bytearray()
        self.fixups: list[Fixup] = []

    def emit(self, raw: bytes) -> None:
        self.code.extend(raw)

    def emit_rel32(self, prefix: bytes, symbol: str) -> None:
        self.emit(prefix)
        self.fixups.append(Fixup(0, len(self.code), "REL32", symbol, 0))
        self.emit(b"\0\0\0\0")

    def write_and_exit(self, exit_code: int) -> None:
        self.emit(b"\x48\x83\xEC\x38")  # sub rsp, 56
        self.emit(b"\xB9\xF5\xFF\xFF\xFF")  # mov ecx, -11
        self.emit_rel32(b"\xFF\x15", "__imp_GetStdHandle")  # call [rip+__imp_GetStdHandle]
        self.emit(b"\x48\x89\xC1")  # mov rcx, rax
        self.emit_rel32(b"\x48\x8D\x15", "msg")  # lea rdx, [rip+msg]
        self.emit(b"\x41\xB8" + struct.pack("<I", len(HELLO)))  # mov r8d, len
        self.emit(b"\x4C\x8D\x4C\x24\x28")  # lea r9, [rsp+40]
        self.emit(b"\x48\xC7\x44\x24\x20\x00\x00\x00\x00")  # mov qword [rsp+32], 0
        self.emit_rel32(b"\xFF\x15", "__imp_WriteFile")  # call [rip+__imp_WriteFile]
        self.emit(b"\xB9" + struct.pack("<I", exit_code))  # mov ecx, exit_code
        self.emit_rel32(b"\xFF\x15", "__imp_ExitProcess")  # call [rip+__imp_ExitProcess]
        self.emit(b"\xCC")  # int3


def x64_hello_program() -> tuple[bytearray, list[Fixup]]:
    asm = X64Asm()
    asm.write_and_exit(42)
    return asm.code, asm.fixups


def x64_fnptr_program() -> tuple[bytearray, list[Fixup], int]:
    asm = X64Asm()
    asm.emit(b"\x48\x83\xEC\x38")  # sub rsp, 56
    asm.emit_rel32(b"\x48\x8B\x05", "fnptr")  # mov rax, [rip+fnptr]
    asm.emit(b"\xFF\xD0")  # call rax
    asm.emit(b"\xB9\x2B\x00\x00\x00")  # mov ecx, 43
    asm.emit_rel32(b"\xFF\x15", "__imp_ExitProcess")  # call [rip+__imp_ExitProcess]
    asm.emit(b"\xCC")
    worker_offset = len(asm.code)
    asm.write_and_exit(42)
    return asm.code, asm.fixups, worker_offset


# --------------------------------------------------------------------------- #
# Tests                                                                       #
# --------------------------------------------------------------------------- #


class MinimalImageTest(unittest.TestCase):
    """The image from the task statement: 16-byte .text, a .rdata string and
    three kernel32 imports."""

    def setUp(self) -> None:
        self.sections, self.symbols = minimal_inputs()
        self.applier = RecordingApplier()
        self.fixups = [
            Fixup(0, 0, "ADRP", "__imp_ExitProcess", 0),
            Fixup(0, 4, "LDR64_LO12", "__imp_ExitProcess", 0),
            Fixup(0, 8, "ADRP", "msg", 3),
            Fixup(0, 12, "ADD_LO12", "__imp_GetStdHandle", 0),
        ]
        self.result = link(
            machine="arm64",
            sections=self.sections,
            symbols=self.symbols,
            imports=KERNEL32,
            entry_symbol="_start",
            fixups=self.fixups,
            apply_fixup=self.applier,
        )
        self.blob = self.result.image
        self.image, self.report = parse_and_validate(self.blob)

    def test_validates_without_errors(self) -> None:
        self.assertEqual(self.report.errors, [], pe_inspect.dump(self.image, self.report))
        self.assertEqual(self.report.warnings, [], pe_inspect.dump(self.image, self.report))

    def test_headers(self) -> None:
        fh = self.image.file_header
        opt = self.image.optional
        self.assertEqual(fh.machine, 0xAA64)
        self.assertEqual(fh.characteristics, 0x0222)  # relocatable: required by the ARM64 loader
        self.assertEqual(fh.size_of_optional_header, 240)
        self.assertEqual(fh.number_of_sections, 3)
        self.assertEqual(opt.magic, 0x20B)
        self.assertEqual(opt.image_base, 0x140000000)
        self.assertEqual(opt.section_alignment, 0x1000)
        self.assertEqual(opt.file_alignment, 0x200)
        self.assertEqual((opt.major_os_version, opt.minor_os_version), (6, 0))
        self.assertEqual((opt.major_subsystem_version, opt.minor_subsystem_version), (6, 0))
        self.assertEqual(opt.subsystem, 3)
        self.assertEqual(opt.dll_characteristics, 0x8160)  # HIGH_ENTROPY_VA | DYNAMIC_BASE | NX_COMPAT | TS_AWARE
        self.assertEqual(opt.size_of_stack_reserve, 8 * 1024 * 1024)
        self.assertEqual(opt.size_of_stack_commit, 64 * 1024)
        self.assertEqual(opt.number_of_rva_and_sizes, 16)
        self.assertEqual(opt.size_of_headers, 0x200)
        self.assertEqual(opt.size_of_image, 0x4000)
        self.assertEqual(opt.size_of_code, 0x200)
        self.assertEqual(opt.size_of_initialized_data, 0x400)
        self.assertEqual(opt.size_of_uninitialized_data, 0)
        self.assertEqual(opt.base_of_code, 0x1000)
        self.assertEqual(opt.address_of_entry_point, 0x1000)
        self.assertEqual(opt.checksum, 0)
        self.assertEqual(opt.directory(5), (0, 0))  # no .reloc without DIR64 fixups
        self.assertEqual(self.image.dos.e_lfanew, 0x80)
        self.assertIn(b"This program cannot be run in DOS mode.", self.blob[:0x80])
        self.assertEqual(self.result.characteristics, 0x0222)
        self.assertEqual(self.result.dll_characteristics, 0x8160)

    def test_section_layout(self) -> None:
        secs = self.image.sections
        self.assertEqual([s.name for s in secs], [".text", ".rdata", ".idata"])
        self.assertEqual([s.virtual_address for s in secs], [0x1000, 0x2000, 0x3000])
        self.assertEqual([s.pointer_to_raw_data for s in secs], [0x200, 0x400, 0x600])
        self.assertEqual([s.size_of_raw_data for s in secs], [0x200, 0x200, 0x200])
        self.assertEqual([s.characteristics for s in secs], [0x60000020, 0x40000040, 0xC0000040])
        self.assertEqual(secs[0].virtual_size, 16)
        self.assertEqual(secs[1].virtual_size, 6)
        self.assertEqual(len(self.blob), 0x800)
        self.assertEqual(self.blob[0x200:0x210], bytes(self.sections[0].data))
        self.assertEqual(self.blob[0x210:0x400], b"\0" * (0x400 - 0x210))
        self.assertEqual(self.blob[0x400:0x406], b"hello\0")
        self.assertEqual(self.result.section_names, [".text", ".rdata", ".idata"])
        self.assertEqual(self.result.section_rvas, [0x1000, 0x2000, 0x3000])
        self.assertEqual(self.result.section_file_offsets, [0x200, 0x400, 0x600])

    def test_symbols(self) -> None:
        rvas = self.result.symbol_rvas
        self.assertEqual(rvas["_start"], 0x1000)
        self.assertEqual(rvas["msg"], 0x2000)
        self.assertEqual(rvas["msg_end"], 0x2006)
        self.assertEqual(self.result.entry_rva, 0x1000)
        self.assertEqual(self.result.entry_va, 0x140001000)
        self.assertEqual(self.result.symbol_va("msg"), 0x140002000)

    def test_imports_are_parsed(self) -> None:
        self.assertEqual(len(self.image.imports), 1)
        desc = self.image.imports[0]
        self.assertEqual(desc.dll, "kernel32.dll")
        self.assertEqual([f.name for f in desc.functions], ["ExitProcess", "WriteFile", "GetStdHandle"])
        self.assertTrue(all(f.hint == 0 and not f.by_ordinal for f in desc.functions))
        self.assertEqual(self.image.optional.directory(1), (0x3000, 40))
        self.assertNotEqual(desc.original_first_thunk, desc.first_thunk)

    def test_imp_symbols_resolve_inside_iat(self) -> None:
        iat_rva, iat_size = self.image.optional.directory(12)
        self.assertEqual((iat_rva, iat_size), (self.result.iat_rva, self.result.iat_size))
        self.assertEqual(iat_size, 4 * 8)  # three functions + terminator
        self.assertEqual(iat_rva % 8, 0)
        desc = self.image.imports[0]
        by_name = {f.name: f for f in desc.functions}
        for func in KERNEL32["kernel32.dll"]:
            rva = self.result.symbol_rvas["__imp_" + func]
            self.assertTrue(iat_rva <= rva < iat_rva + iat_size, f"__imp_{func} at 0x{rva:X} not in IAT [0x{iat_rva:X}, 0x{iat_rva + iat_size:X})")
            self.assertEqual(rva % 8, 0)
            self.assertEqual(rva, by_name[func].iat_rva)
            self.assertEqual(self.result.import_slots[("kernel32.dll", func)], rva)
            # The slot holds the RVA of the hint/name entry for that very function.
            offset = self.image.rva_to_offset(rva)
            assert offset is not None
            (slot_value,) = struct.unpack_from("<Q", self.blob, offset)
            self.assertEqual(slot_value & (1 << 63), 0)
            hint_offset = self.image.rva_to_offset(slot_value)
            assert hint_offset is not None
            self.assertEqual(self.blob[hint_offset : hint_offset + 2], b"\0\0")
            self.assertEqual(self.blob[hint_offset + 2 : hint_offset + 2 + len(func) + 1], func.encode() + b"\0")
        self.assertEqual(self.result.symbol_rvas["__imp_ExitProcess"] + 8, self.result.symbol_rvas["__imp_WriteFile"])

    def test_fixup_callback_contract(self) -> None:
        calls = self.applier.calls
        self.assertEqual([c.fixup for c in calls], self.fixups)
        self.assertEqual([c.place_rva for c in calls], [0x1000, 0x1004, 0x1008, 0x100C])
        rvas = self.result.symbol_rvas
        self.assertEqual(calls[0].target_rva, rvas["__imp_ExitProcess"])
        self.assertEqual(calls[1].target_rva, rvas["__imp_ExitProcess"])
        self.assertEqual(calls[2].target_rva, rvas["msg"] + 3)
        self.assertEqual(calls[3].target_rva, rvas["__imp_GetStdHandle"])

    def test_link_pe_returns_same_bytes(self) -> None:
        blob = link_pe(
            machine="arm64",
            sections=self.sections,
            symbols=self.symbols,
            imports=KERNEL32,
            entry_symbol="_start",
            fixups=self.fixups,
            apply_fixup=RecordingApplier(),
        )
        self.assertIsInstance(blob, bytes)
        self.assertEqual(blob, self.blob)

    def test_inputs_are_not_mutated(self) -> None:
        self.assertEqual(bytes(self.sections[0].data), words(NOP, NOP, NOP, RET))
        self.assertEqual(bytes(self.sections[1].data), b"hello\0")

    def test_dump_mentions_everything(self) -> None:
        text = pe_inspect.dump(self.image, self.report)
        for needle in ("ARM64", ".text", ".idata", "kernel32.dll", "WriteFile", "0x1000", "OK: 0 error(s)"):
            self.assertIn(needle, text)


class VariantsTest(unittest.TestCase):
    def test_x64_machine_and_default_flags(self) -> None:
        sections, symbols = minimal_inputs()
        for spelling in ("x64", "amd64", 0x8664):
            result = link(machine=spelling, sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
            image, report = parse_and_validate(result.image)
            self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
            self.assertEqual(image.file_header.machine, 0x8664)
            self.assertEqual(image.optional.magic, 0x20B)
            self.assertEqual(image.file_header.characteristics, 0x0223)  # RELOCS_STRIPPED, fixed base
            self.assertEqual(image.optional.dll_characteristics, 0x8100)  # no DYNAMIC_BASE
            self.assertEqual(image.optional.directory(5), (0, 0))

    def test_arm64_spellings(self) -> None:
        sections, symbols = minimal_inputs()
        for spelling in ("arm64", "ARM64", "aarch64", 0xAA64):
            result = link(machine=spelling, sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
            self.assertEqual(result.machine, 0xAA64)

    def test_flag_overrides(self) -> None:
        sections, symbols = minimal_inputs()
        result = link(machine="x64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start", characteristics=0x0222, dll_characteristics=0x8160)
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual(image.file_header.characteristics, 0x0222)
        self.assertEqual(image.optional.dll_characteristics, 0x8160)
        result = link(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start", dll_characteristics=0x8140)
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual(image.optional.dll_characteristics, 0x8140)

    def test_deterministic_output(self) -> None:
        sections, symbols = minimal_inputs()
        first = link_pe(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
        second = link_pe(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
        self.assertEqual(first, second)

    def test_no_imports(self) -> None:
        sections, symbols = minimal_inputs()
        result = link(machine="arm64", sections=sections, symbols=symbols, imports={}, entry_symbol="_start")
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual([s.name for s in image.sections], [".text", ".rdata"])
        self.assertEqual(image.optional.directory(1), (0, 0))
        self.assertEqual(image.optional.directory(12), (0, 0))
        self.assertEqual(image.imports, [])
        self.assertEqual(image.optional.size_of_image, 0x3000)
        self.assertTrue(any("no import table" in w for w in report.warnings))
        self.assertFalse(any(name.startswith("__imp_") for name in result.symbol_rvas))

    def test_multiple_dlls_and_ordinals(self) -> None:
        sections, symbols = minimal_inputs()
        imports = {
            "kernel32.dll": ["GetStdHandle", "WriteFile", "GetStdHandle", "ExitProcess"],  # duplicate is folded
            "user32.dll": ["MessageBoxA", "#2000"],
            "api-ms-win-core-synch-l1-2-0.dll": ["WaitOnAddress"],
        }
        result = link(machine="arm64", sections=sections, symbols=symbols, imports=imports, entry_symbol="_start")
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual([d.dll for d in image.imports], list(imports))
        self.assertEqual([f.name for f in image.imports[0].functions], ["GetStdHandle", "WriteFile", "ExitProcess"])
        user32 = image.imports[1].functions
        self.assertEqual(user32[0].name, "MessageBoxA")
        self.assertTrue(user32[1].by_ordinal)
        self.assertEqual(user32[1].ordinal, 2000)
        self.assertEqual(image.imports[2].functions[0].name, "WaitOnAddress")
        self.assertEqual(image.optional.directory(1)[1], 20 * 4)
        iat_rva, iat_size = image.optional.directory(12)
        self.assertEqual(iat_size, 8 * (3 + 1 + 2 + 1 + 1 + 1))
        for name in ("__imp_GetStdHandle", "__imp_WriteFile", "__imp_ExitProcess", "__imp_MessageBoxA", "__imp_#2000", "__imp_WaitOnAddress"):
            rva = result.symbol_rvas[name]
            self.assertTrue(iat_rva <= rva < iat_rva + iat_size, name)
        # Every IAT slot maps back to exactly one __imp_ symbol.
        slot_rvas = sorted(rva for name, rva in result.symbol_rvas.items() if name.startswith("__imp_"))
        parsed_slots = sorted(f.iat_rva for d in image.imports for f in d.functions)
        self.assertEqual(slot_rvas, parsed_slots)

    def test_bss_and_zero_fill(self) -> None:
        text = Section(".text", words(NOP, RET), TEXT)
        data = Section(".data", bytearray(b"\x01\x02\x03\x04"), DATA, zero_fill=0x3000)
        bss = Section(".bss", bytearray(0x5000), BSS, uninitialized=True)
        symbols = {"_start": (0, 0), "table": (1, 0), "table_tail": (1, 0x2FF0), "buffer": (2, 0x1000), "buffer_end": (2, 0x5000)}
        result = link(machine="arm64", sections=[text, data, bss], symbols=symbols, imports=KERNEL32, entry_symbol="_start")
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        secs = {s.name: s for s in image.sections}
        self.assertEqual(secs[".data"].virtual_size, 4 + 0x3000)
        self.assertEqual(secs[".data"].size_of_raw_data, 0x200)
        self.assertGreater(secs[".data"].virtual_size, secs[".data"].size_of_raw_data)
        self.assertEqual(secs[".bss"].virtual_size, 0x5000)
        self.assertEqual(secs[".bss"].size_of_raw_data, 0)
        self.assertEqual(secs[".bss"].pointer_to_raw_data, 0)
        self.assertEqual(secs[".bss"].characteristics, 0xC0000080)
        self.assertEqual([s.virtual_address for s in image.sections], [0x1000, 0x2000, 0x6000, 0xB000])
        self.assertEqual(image.optional.size_of_image, 0xC000)
        self.assertGreaterEqual(image.optional.size_of_uninitialized_data, 0x5000)
        self.assertEqual(result.symbol_rvas["buffer"], 0x6000 + 0x1000)
        self.assertEqual(result.symbol_rvas["buffer_end"], 0x6000 + 0x5000)
        self.assertEqual(result.symbol_rvas["table_tail"], 0x2000 + 0x2FF0)
        # The .idata section follows the bss section in memory but directly
        # follows .data in the file.
        self.assertEqual(secs[".idata"].pointer_to_raw_data, secs[".data"].raw_end)
        self.assertEqual(len(result.image), secs[".idata"].raw_end)

    def test_many_sections_grow_headers(self) -> None:
        sections = [Section(".text", words(NOP, RET), TEXT)]
        symbols = {"_start": (0, 0)}
        for index in range(7):
            sections.append(Section(f".d{index}", bytearray(b"x" * (index + 1)), RDATA))
        blob = link_pe(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
        image, report = parse_and_validate(blob)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual(image.file_header.number_of_sections, 9)
        self.assertEqual(image.optional.size_of_headers, 0x400)
        self.assertEqual(image.sections[0].virtual_address, 0x1000)
        self.assertEqual(image.sections[0].pointer_to_raw_data, 0x400)

    def test_gui_subsystem_and_custom_base(self) -> None:
        sections, symbols = minimal_inputs()
        blob = link_pe(
            machine="arm64",
            sections=sections,
            symbols=symbols,
            imports=KERNEL32,
            entry_symbol="_start",
            image_base=0x400000,
            subsystem=2,
            stack_reserve=1 << 20,
            stack_commit=1 << 16,
        )
        image, report = parse_and_validate(blob)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual(image.optional.image_base, 0x400000)
        self.assertEqual(image.optional.subsystem, 2)
        self.assertEqual(image.optional.size_of_stack_reserve, 1 << 20)

    def test_fixups_patch_output_bytes(self) -> None:
        text = Section(".text", words(NOP, RET), TEXT)
        data = Section(".data", bytearray(16), DATA)
        symbols = {"_start": (0, 0), "ret_insn": (0, 4), "slot": (1, 8)}
        fixups = [
            Fixup(1, 0, "ABS32_RVA", "ret_insn", 0),
            Fixup(1, 4, "ABS32_RVA", "slot", 1),
            Fixup(1, 8, "ABS32_RVA", "__imp_WriteFile", 0),
        ]
        result = link(machine="x64", sections=[text, data], symbols=symbols, imports=KERNEL32, entry_symbol="_start", fixups=fixups, apply_fixup=x64_apply_fixup)
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        data_offset = image.sections[1].pointer_to_raw_data
        self.assertEqual(struct.unpack_from("<III", result.image, data_offset), (0x1004, 0x2009, result.symbol_rvas["__imp_WriteFile"]))
        self.assertEqual(bytes(data.data), bytes(16))  # caller's buffer untouched


class Dir64RelocationTest(unittest.TestCase):
    """DIR64 fixups: absolute 64-bit pointers plus a synthesised .reloc section."""

    def build(self, machine: str, **extra: object) -> tuple[pe.LinkResult, pe_inspect.PEImage, pe_inspect.Report]:
        text = Section(".text", words(NOP, NOP, RET), TEXT)
        data = Section(".data", bytearray(0x1010), DATA)
        symbols = {"_start": (0, 0), "ret_insn": (0, 8), "table": (1, 0)}
        fixups = [
            Fixup(1, 0, DIR64, "_start", 0),
            Fixup(1, 8, DIR64, "ret_insn", 0),
            Fixup(1, 0x1008, DIR64, "table", 0x10),
            Fixup(1, 0x100, DIR64, "__imp_WriteFile", 0),
        ]
        result = link(machine=machine, sections=[text, data], symbols=symbols, imports=KERNEL32, entry_symbol="_start", fixups=fixups, apply_fixup=RecordingApplier(), **extra)  # type: ignore[arg-type]
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        return result, image, report

    def test_reloc_section_and_pointer_values(self) -> None:
        for machine in ("arm64", "x64"):
            with self.subTest(machine=machine):
                result, image, report = self.build(machine)
                self.assertEqual(result.section_names, [".text", ".data", ".idata", ".reloc"])
                self.assertEqual([s.name for s in image.sections], result.section_names)
                reloc = image.sections[3]
                self.assertEqual(reloc.characteristics, 0x42000040)
                self.assertEqual(image.optional.directory(5), (reloc.virtual_address, reloc.virtual_size))
                self.assertEqual((result.reloc_rva, result.reloc_size), (reloc.virtual_address, reloc.virtual_size))
                # Two pages of .data carry pointers: 0x2000 (3 entries + pad) and 0x3000 (1 entry + pad).
                self.assertEqual([(b.page_rva, b.size_of_block) for b in image.relocations], [(0x2000, 16), (0x3000, 12)])
                sites = sorted(e.rva for b in image.relocations for e in b.entries if e.type == 10)
                self.assertEqual(sites, [0x2000, 0x2008, 0x2100, 0x3008])
                self.assertEqual(sorted(result.relocation_sites), sites)
                pads = [e for b in image.relocations for e in b.entries if e.type == 0]
                self.assertEqual(len(pads), 2)
                data_offset = image.sections[1].pointer_to_raw_data
                base = image.optional.image_base
                self.assertEqual(struct.unpack_from("<Q", result.image, data_offset)[0], base + 0x1000)
                self.assertEqual(struct.unpack_from("<Q", result.image, data_offset + 8)[0], base + 0x1008)
                self.assertEqual(struct.unpack_from("<Q", result.image, data_offset + 0x100)[0], base + result.symbol_rvas["__imp_WriteFile"])
                self.assertEqual(struct.unpack_from("<Q", result.image, data_offset + 0x1008)[0], base + 0x2010)
                # Relocations are present, so RELOCS_STRIPPED is off for both machines.
                self.assertEqual(image.file_header.characteristics, 0x0222)
                self.assertEqual(image.optional.dll_characteristics, 0x8160 if machine == "arm64" else 0x8100)
                self.assertIn("DIR64", pe_inspect.dump(image, report))

    def test_relocs_stripped_conflict(self) -> None:
        with self.assertRaisesRegex(LinkError, "RELOCS_STRIPPED"):
            self.build("x64", characteristics=0x0223)

    def test_dir64_needs_eight_bytes(self) -> None:
        text = Section(".text", words(NOP, RET), TEXT)
        data = Section(".data", bytearray(12), DATA)
        symbols = {"_start": (0, 0)}
        with self.assertRaisesRegex(LinkError, "outside section"):
            link(machine="x64", sections=[text, data], symbols=symbols, imports={}, entry_symbol="_start", fixups=[Fixup(1, 8, DIR64, "_start", 0)])
        with self.assertRaisesRegex(LinkError, "two DIR64"):
            link(machine="x64", sections=[text, data], symbols=symbols, imports={}, entry_symbol="_start", fixups=[Fixup(1, 0, DIR64, "_start", 0), Fixup(1, 0, DIR64, "_start", 4)])
        # DIR64 fixups need no apply_fixup callable at all.
        result = link(machine="x64", sections=[text, data], symbols=symbols, imports={}, entry_symbol="_start", fixups=[Fixup(1, 4, DIR64, "_start", 0)])
        self.assertEqual(result.relocation_sites, [0x2004])


class ErrorTest(unittest.TestCase):
    def link_min(self, **overrides: object) -> pe.LinkResult:
        sections, symbols = minimal_inputs()
        kwargs: dict[str, object] = dict(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start")
        kwargs.update(overrides)
        return link(**kwargs)  # type: ignore[arg-type]

    def test_undefined_symbol(self) -> None:
        with self.assertRaisesRegex(LinkError, "undefined symbol.*'nowhere'"):
            self.link_min(fixups=[Fixup(0, 0, "ADRP", "nowhere", 0)], apply_fixup=RecordingApplier())

    def test_fixups_without_applier(self) -> None:
        with self.assertRaisesRegex(LinkError, "apply_fixup"):
            self.link_min(fixups=[Fixup(0, 0, "ADRP", "msg", 0)])

    def test_missing_entry(self) -> None:
        with self.assertRaisesRegex(LinkError, "entry symbol"):
            self.link_min(entry_symbol="main")

    def test_entry_is_import(self) -> None:
        with self.assertRaisesRegex(LinkError, "import slot"):
            self.link_min(entry_symbol="__imp_ExitProcess")

    def test_entry_in_data_section(self) -> None:
        with self.assertRaisesRegex(LinkError, "non-executable"):
            self.link_min(entry_symbol="msg")

    def test_unknown_machine(self) -> None:
        with self.assertRaisesRegex(LinkError, "machine"):
            self.link_min(machine="riscv64")
        with self.assertRaisesRegex(LinkError, "machine"):
            self.link_min(machine=0x014C)

    def test_arm64_must_be_relocatable(self) -> None:
        with self.assertRaisesRegex(LinkError, "ARM64 only loads relocatable"):
            self.link_min(characteristics=0x0223)
        with self.assertRaisesRegex(LinkError, "ARM64 only loads relocatable"):
            self.link_min(dll_characteristics=0x8100)

    def test_empty_section(self) -> None:
        sections, symbols = minimal_inputs()
        sections.append(Section(".data", bytearray(), DATA))
        with self.assertRaisesRegex(LinkError, "empty"):
            self.link_min(sections=sections)

    def test_no_sections(self) -> None:
        with self.assertRaisesRegex(LinkError, "no sections"):
            self.link_min(sections=[], symbols={})

    def test_long_section_name(self) -> None:
        sections, symbols = minimal_inputs()
        sections[1].name = ".readonlydata"
        with self.assertRaisesRegex(LinkError, "8 bytes"):
            self.link_min(sections=sections)

    def test_duplicate_section_name(self) -> None:
        sections, symbols = minimal_inputs()
        sections[1].name = ".text"
        with self.assertRaisesRegex(LinkError, "duplicate"):
            self.link_min(sections=sections)

    def test_symbol_out_of_range(self) -> None:
        sections, symbols = minimal_inputs()
        symbols["bad"] = (1, 7)
        with self.assertRaisesRegex(LinkError, "outside section"):
            self.link_min(symbols=symbols)
        symbols["bad"] = (5, 0)
        with self.assertRaisesRegex(LinkError, "out of range"):
            self.link_min(symbols=symbols)

    def test_fixup_offset_out_of_range(self) -> None:
        with self.assertRaisesRegex(LinkError, "outside section"):
            self.link_min(fixups=[Fixup(0, 16, "ADRP", "msg", 0)], apply_fixup=RecordingApplier())
        with self.assertRaisesRegex(LinkError, "out of range"):
            self.link_min(fixups=[Fixup(2, 0, "ADRP", "msg", 0)], apply_fixup=RecordingApplier())

    def test_fixup_in_bss(self) -> None:
        sections, symbols = minimal_inputs()
        sections.append(Section(".bss", bytearray(64), BSS, uninitialized=True))
        with self.assertRaisesRegex(LinkError, "uninitialized"):
            self.link_min(sections=sections, fixups=[Fixup(2, 0, "ABS", "msg", 0)], apply_fixup=RecordingApplier())

    def test_applier_must_not_resize(self) -> None:
        def grow(buf: bytearray, fx: Fixup, place: int, target: int) -> None:
            buf.append(0)

        with self.assertRaisesRegex(LinkError, "size"):
            self.link_min(fixups=[Fixup(0, 0, "ADRP", "msg", 0)], apply_fixup=grow)

    def test_ambiguous_import(self) -> None:
        with self.assertRaisesRegex(LinkError, "more than one DLL"):
            self.link_min(imports={"a.dll": ["Foo"], "b.dll": ["Foo"]})

    def test_reserved_prefix(self) -> None:
        sections, symbols = minimal_inputs()
        symbols["__imp_Foo"] = (1, 0)
        with self.assertRaisesRegex(LinkError, "reserved"):
            self.link_min(symbols=symbols)

    def test_synthesised_names_reserved(self) -> None:
        for name in (".idata", ".reloc"):
            sections, symbols = minimal_inputs()
            sections[1].name = name
            with self.assertRaisesRegex(LinkError, "synthesised"):
                self.link_min(sections=sections)

    def test_non_ascii_import(self) -> None:
        with self.assertRaisesRegex(LinkError, "ASCII"):
            self.link_min(imports={"kernel32.dll": ["ExitProcess", "عين"]})

    def test_uninitialized_with_data(self) -> None:
        sections, symbols = minimal_inputs()
        sections.append(Section(".bss", bytearray(b"\0\1"), BSS, uninitialized=True))
        with self.assertRaisesRegex(LinkError, "not all zero"):
            self.link_min(sections=sections)

    def test_bad_image_base(self) -> None:
        with self.assertRaisesRegex(LinkError, "64 KiB"):
            self.link_min(image_base=0x140001000)

    def test_bad_stack(self) -> None:
        with self.assertRaisesRegex(LinkError, "commit"):
            self.link_min(stack_reserve=0x1000, stack_commit=0x2000)


class InspectorSelfTest(unittest.TestCase):
    """Make sure the oracle really rejects broken images."""

    def setUp(self) -> None:
        sections, symbols = minimal_inputs()
        self.blob = bytearray(link_pe(machine="arm64", sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start"))
        self.image = pe_inspect.parse_pe(bytes(self.blob))
        self.opt_offset = self.image.optional.file_offset

    def check_error(self, blob: bytes, needle: str) -> None:
        image = pe_inspect.parse_pe(blob)
        report = pe_inspect.validate_pe(image)
        self.assertTrue(any(needle in e for e in report.errors), f"expected an error containing {needle!r}; got {report.errors}")

    def test_wrong_size_of_image(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<I", blob, self.opt_offset + 56, 0x5000)
        self.check_error(bytes(blob), "SizeOfImage")

    def test_section_gap(self) -> None:
        blob = bytearray(self.blob)
        sec = self.image.sections[1]
        struct.pack_into("<I", blob, sec.file_offset + 12, sec.virtual_address + 0x1000)
        self.check_error(bytes(blob), "gap")

    def test_misaligned_section(self) -> None:
        blob = bytearray(self.blob)
        sec = self.image.sections[0]
        struct.pack_into("<I", blob, sec.file_offset + 12, sec.virtual_address + 0x10)
        self.check_error(bytes(blob), "SectionAlignment")

    def test_iat_directory_outside_sections(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<II", blob, self.opt_offset + 112 + 8 * 12, 0x9000, 32)
        self.check_error(bytes(blob), "IAT")

    def test_broken_import_name(self) -> None:
        blob = bytearray(self.blob)
        desc = self.image.imports[0]
        offset = self.image.rva_to_offset(desc.rva)
        assert offset is not None
        struct.pack_into("<I", blob, offset + 12, 0x77777)
        self.check_error(bytes(blob), "Name RVA")

    def test_entry_outside_code(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<I", blob, self.opt_offset + 16, 0x2000)
        self.check_error(bytes(blob), "non-executable")

    def test_arm64_needs_dynamic_base(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<H", blob, self.opt_offset + 70, 0x8100)  # drop DYNAMIC_BASE (and HIGH_ENTROPY_VA)
        self.check_error(bytes(blob), "DYNAMIC_BASE")

    def test_arm64_rejects_relocs_stripped(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<H", blob, self.image.file_header.file_offset + 18, 0x0223)
        self.check_error(bytes(blob), "RELOCS_STRIPPED")

    def test_reloc_directory_with_zero_size(self) -> None:
        blob = bytearray(self.blob)
        struct.pack_into("<II", blob, self.opt_offset + 112 + 8 * 5, 0x2000, 0)  # refused by the loader
        self.check_error(bytes(blob), "BASERELOC")

    def test_broken_reloc_block(self) -> None:
        text = Section(".text", words(NOP, RET), TEXT)
        data = Section(".data", bytearray(16), DATA)
        blob = bytearray(link_pe(machine="x64", sections=[text, data], symbols={"_start": (0, 0)}, imports=KERNEL32, entry_symbol="_start", fixups=[Fixup(1, 0, DIR64, "_start", 0)]))
        image = pe_inspect.parse_pe(bytes(blob))
        self.assertEqual(pe_inspect.validate_pe(image).errors, [])
        reloc = [s for s in image.sections if s.name == ".reloc"][0]
        struct.pack_into("<I", blob, reloc.pointer_to_raw_data + 4, 4)  # SizeOfBlock 4 < 8
        self.check_error(bytes(blob), "SizeOfBlock")
        struct.pack_into("<I", blob, reloc.pointer_to_raw_data + 4, 12)
        struct.pack_into("<H", blob, reloc.pointer_to_raw_data + 8, (3 << 12) | 0)  # HIGHLOW in a PE32+
        self.check_error(bytes(blob), "unsupported relocation type")

    def test_truncated_file(self) -> None:
        self.check_error(bytes(self.blob[:-0x100]), "past the end of the file")

    def test_not_a_pe(self) -> None:
        with self.assertRaises(pe_inspect.PEFormatError):
            pe_inspect.parse_pe(b"ELF" + bytes(100))
        with self.assertRaises(pe_inspect.PEFormatError):
            pe_inspect.parse_pe(bytes(self.blob[:0x80]) + b"XX\0\0" + bytes(self.blob[0x84:]))

    def test_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain_pe_") as tmp:
            path = os.path.join(tmp, "tiny.exe")
            with open(path, "wb") as handle:
                handle.write(self.blob)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = pe_inspect.main([path])
            self.assertEqual(status, 0)
            self.assertIn("kernel32.dll", out.getvalue())
            with open(path, "wb") as handle:
                handle.write(b"MZ" + bytes(200))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pe_inspect.main([path]), 1)


class EndToEndTest(unittest.TestCase):
    """Run real executables through the Windows loader when the host can."""

    @classmethod
    def tearDownClass(cls) -> None:
        cleanup_exe_dir()

    def build_hello(self, machine: str, **extra: object) -> bytes:
        if machine == "arm64":
            code, fixups = arm64_hello_program()
            applier = arm64_apply_fixup
        else:
            code, fixups = x64_hello_program()
            applier = x64_apply_fixup
        sections = [Section(".text", code, TEXT), Section(".rdata", bytearray(HELLO + b"\0"), RDATA)]
        symbols = {"_start": (0, 0), "msg": (1, 0)}
        blob = link_pe(machine=machine, sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start", fixups=fixups, apply_fixup=applier, **extra)  # type: ignore[arg-type]
        image, report = parse_and_validate(blob)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        return blob

    def build_fnptr(self, machine: str, **extra: object) -> bytes:
        if machine == "arm64":
            code, fixups, worker = arm64_fnptr_program()
            applier = arm64_apply_fixup
        else:
            code, fixups, worker = x64_fnptr_program()
            applier = x64_apply_fixup
        sections = [Section(".text", code, TEXT), Section(".rdata", bytearray(HELLO + b"\0"), RDATA), Section(".data", bytearray(8), DATA)]
        symbols = {"_start": (0, 0), "worker": (0, worker), "msg": (1, 0), "fnptr": (2, 0)}
        fixups = fixups + [Fixup(2, 0, DIR64, "worker", 0)]
        result = link(machine=machine, sections=sections, symbols=symbols, imports=KERNEL32, entry_symbol="_start", fixups=fixups, apply_fixup=applier, **extra)  # type: ignore[arg-type]
        image, report = parse_and_validate(result.image)
        self.assertEqual(report.errors, [], pe_inspect.dump(image, report))
        self.assertEqual(result.relocation_sites, [result.symbol_rvas["fnptr"]])
        return result.image

    def check_run(self, blob: bytes, name: str) -> None:
        try:
            proc = run_exe(blob, name)
        except OSError as exc:
            if getattr(exc, "winerror", None) == ERROR_EXE_MACHINE_TYPE_MISMATCH:
                self.skipTest(f"host cannot execute {name}: {exc}")
            raise
        self.assertEqual(proc.returncode, 42, f"stdout={proc.stdout!r} stderr={proc.stderr!r}")
        self.assertEqual(proc.stdout, HELLO)
        self.assertEqual(proc.stderr, b"")

    def test_programs_validate_everywhere(self) -> None:
        for machine in ("arm64", "x64"):
            self.build_hello(machine)
            self.build_fnptr(machine)

    @unittest.skipUnless(NATIVE == 0xAA64, "needs a Windows on ARM64 host")
    def test_run_arm64_hello(self) -> None:
        self.check_run(self.build_hello("arm64"), "hello_arm64.exe")

    @unittest.skipUnless(NATIVE == 0xAA64, "needs a Windows on ARM64 host")
    def test_run_arm64_function_pointer(self) -> None:
        # ASLR is mandatory on arm64, so this exercises the DIR64 relocation for real.
        self.check_run(self.build_fnptr("arm64"), "fnptr_arm64.exe")

    @unittest.skipUnless(NATIVE in (0x8664, 0xAA64), "needs a Windows x64 host (or ARM64 with x64 emulation)")
    def test_run_x64_hello(self) -> None:
        self.check_run(self.build_hello("x64"), "hello_x64.exe")

    @unittest.skipUnless(NATIVE in (0x8664, 0xAA64), "needs a Windows x64 host (or ARM64 with x64 emulation)")
    def test_run_x64_function_pointer(self) -> None:
        self.check_run(self.build_fnptr("x64"), "fnptr_x64_fixed.exe")  # fixed base, .reloc unused
        self.check_run(self.build_fnptr("x64", dll_characteristics=0x8160), "fnptr_x64_aslr.exe")  # relocated


if __name__ == "__main__":
    unittest.main(verbosity=2)
