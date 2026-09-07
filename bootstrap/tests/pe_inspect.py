"""Independent PE inspector: parses a PE image from raw bytes and checks the
invariants the Windows loader cares about.

This module deliberately does NOT import ``ain.backend.pe`` -- it only ever
sees the produced bytes, so it can act as an oracle for the writer.

Usage as a script::

    py -3.14 tests/pe_inspect.py program.exe [more.exe ...]

Exit status is 1 when any image has validation errors.

Usage as a library::

    image = parse_pe(data)          # raises PEFormatError if not a PE image at all
    report = validate_pe(image)     # Report(errors=[...], warnings=[...])
    print(dump(image, report))
"""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- #
# Constants (subset of winnt.h)                                               #
# --------------------------------------------------------------------------- #

MACHINE_NAMES = {
    0x0000: "UNKNOWN",
    0x014C: "I386",
    0x01C4: "ARMNT",
    0x8664: "AMD64",
    0xAA64: "ARM64",
    0xA641: "ARM64EC",
    0xA64E: "ARM64X",
}

FILE_RELOCS_STRIPPED = 0x0001
FILE_EXECUTABLE_IMAGE = 0x0002
FILE_LARGE_ADDRESS_AWARE = 0x0020
FILE_32BIT_MACHINE = 0x0100
FILE_DEBUG_STRIPPED = 0x0200
FILE_DLL = 0x2000

FILE_CHARACTERISTIC_NAMES = {
    0x0001: "RELOCS_STRIPPED",
    0x0002: "EXECUTABLE_IMAGE",
    0x0004: "LINE_NUMS_STRIPPED",
    0x0008: "LOCAL_SYMS_STRIPPED",
    0x0010: "AGGRESSIVE_WS_TRIM",
    0x0020: "LARGE_ADDRESS_AWARE",
    0x0080: "BYTES_REVERSED_LO",
    0x0100: "32BIT_MACHINE",
    0x0200: "DEBUG_STRIPPED",
    0x0400: "REMOVABLE_RUN_FROM_SWAP",
    0x0800: "NET_RUN_FROM_SWAP",
    0x1000: "SYSTEM",
    0x2000: "DLL",
    0x4000: "UP_SYSTEM_ONLY",
    0x8000: "BYTES_REVERSED_HI",
}

DLL_HIGH_ENTROPY_VA = 0x0020
DLL_DYNAMIC_BASE = 0x0040
DLL_FORCE_INTEGRITY = 0x0080
DLL_NX_COMPAT = 0x0100
DLL_NO_SEH = 0x0400
DLL_GUARD_CF = 0x4000
DLL_TERMINAL_SERVER_AWARE = 0x8000

DLL_CHARACTERISTIC_NAMES = {
    0x0020: "HIGH_ENTROPY_VA",
    0x0040: "DYNAMIC_BASE",
    0x0080: "FORCE_INTEGRITY",
    0x0100: "NX_COMPAT",
    0x0200: "NO_ISOLATION",
    0x0400: "NO_SEH",
    0x0800: "NO_BIND",
    0x1000: "APPCONTAINER",
    0x2000: "WDM_DRIVER",
    0x4000: "GUARD_CF",
    0x8000: "TERMINAL_SERVER_AWARE",
}

SUBSYSTEM_NAMES = {
    0: "UNKNOWN",
    1: "NATIVE",
    2: "WINDOWS_GUI",
    3: "WINDOWS_CUI",
    9: "WINDOWS_CE_GUI",
    10: "EFI_APPLICATION",
    16: "WINDOWS_BOOT_APPLICATION",
}

DIRECTORY_NAMES = [
    "EXPORT",
    "IMPORT",
    "RESOURCE",
    "EXCEPTION",
    "CERTIFICATE",
    "BASERELOC",
    "DEBUG",
    "ARCHITECTURE",
    "GLOBALPTR",
    "TLS",
    "LOAD_CONFIG",
    "BOUND_IMPORT",
    "IAT",
    "DELAY_IMPORT",
    "CLR_RUNTIME",
    "RESERVED",
]
DIR_IMPORT = 1
DIR_CERTIFICATE = 4
DIR_BASERELOC = 5
DIR_BOUND_IMPORT = 11
DIR_IAT = 12
DIR_RESERVED = 15

SCN_CNT_CODE = 0x00000020
SCN_CNT_INITIALIZED_DATA = 0x00000040
SCN_CNT_UNINITIALIZED_DATA = 0x00000080
SCN_MEM_DISCARDABLE = 0x02000000
SCN_MEM_EXECUTE = 0x20000000
SCN_MEM_READ = 0x40000000
SCN_MEM_WRITE = 0x80000000

SECTION_FLAG_NAMES = {
    0x00000020: "CODE",
    0x00000040: "INITIALIZED_DATA",
    0x00000080: "UNINITIALIZED_DATA",
    0x01000000: "LNK_NRELOC_OVFL",
    0x02000000: "DISCARDABLE",
    0x04000000: "NOT_CACHED",
    0x08000000: "NOT_PAGED",
    0x10000000: "SHARED",
    0x20000000: "EXECUTE",
    0x40000000: "READ",
    0x80000000: "WRITE",
}

PE32_MAGIC = 0x10B
PE32PLUS_MAGIC = 0x20B

MAX_DOS_HEADER = 256 * 1024 * 1024  # RTL_IMAGE_MAX_DOS_HEADER


class PEFormatError(Exception):
    """The bytes are not a PE image the parser can make sense of."""


# --------------------------------------------------------------------------- #
# Parsed structures                                                           #
# --------------------------------------------------------------------------- #


@dataclass
class DosHeader:
    e_magic: bytes
    e_lfanew: int


@dataclass
class FileHeader:
    machine: int
    number_of_sections: int
    time_date_stamp: int
    pointer_to_symbol_table: int
    number_of_symbols: int
    size_of_optional_header: int
    characteristics: int
    file_offset: int


@dataclass
class OptionalHeader:
    magic: int
    major_linker_version: int
    minor_linker_version: int
    size_of_code: int
    size_of_initialized_data: int
    size_of_uninitialized_data: int
    address_of_entry_point: int
    base_of_code: int
    base_of_data: int | None  # PE32 only
    image_base: int
    section_alignment: int
    file_alignment: int
    major_os_version: int
    minor_os_version: int
    major_image_version: int
    minor_image_version: int
    major_subsystem_version: int
    minor_subsystem_version: int
    win32_version_value: int
    size_of_image: int
    size_of_headers: int
    checksum: int
    subsystem: int
    dll_characteristics: int
    size_of_stack_reserve: int
    size_of_stack_commit: int
    size_of_heap_reserve: int
    size_of_heap_commit: int
    loader_flags: int
    number_of_rva_and_sizes: int
    data_directories: list[tuple[int, int]]
    file_offset: int
    size: int

    @property
    def is_pe32plus(self) -> bool:
        return self.magic == PE32PLUS_MAGIC

    def directory(self, index: int) -> tuple[int, int]:
        if index < len(self.data_directories):
            return self.data_directories[index]
        return (0, 0)


@dataclass
class SectionHeader:
    index: int
    name: str
    virtual_size: int
    virtual_address: int
    size_of_raw_data: int
    pointer_to_raw_data: int
    pointer_to_relocations: int
    pointer_to_linenumbers: int
    number_of_relocations: int
    number_of_linenumbers: int
    characteristics: int
    file_offset: int

    def contains_rva(self, rva: int, section_alignment: int) -> bool:
        end = self.virtual_address + max(self.virtual_size, self.size_of_raw_data)
        end = align_up(end, section_alignment) if self.virtual_size else end
        return self.virtual_address <= rva < end

    @property
    def raw_end(self) -> int:
        return self.pointer_to_raw_data + self.size_of_raw_data


@dataclass
class ImportedFunction:
    ilt_rva: int
    iat_rva: int
    ilt_value: int
    iat_value: int
    by_ordinal: bool
    ordinal: int | None = None
    hint: int | None = None
    name: str | None = None
    hint_name_rva: int | None = None

    def describe(self) -> str:
        if self.by_ordinal:
            return f"#{self.ordinal}"
        return f"{self.name} (hint {self.hint})"


@dataclass
class ImportDescriptor:
    index: int
    rva: int
    original_first_thunk: int
    time_date_stamp: int
    forwarder_chain: int
    name_rva: int
    first_thunk: int
    dll: str | None = None
    functions: list[ImportedFunction] = field(default_factory=list)


@dataclass
class RelocEntry:
    rva: int
    type: int


@dataclass
class RelocBlock:
    rva: int  # RVA of the IMAGE_BASE_RELOCATION header
    page_rva: int
    size_of_block: int
    entries: list[RelocEntry] = field(default_factory=list)


RELOC_TYPE_NAMES = {0: "ABSOLUTE", 1: "HIGH", 2: "LOW", 3: "HIGHLOW", 4: "HIGHADJ", 10: "DIR64"}


@dataclass
class PEImage:
    data: bytes
    dos: DosHeader
    file_header: FileHeader
    optional: OptionalHeader
    sections: list[SectionHeader]
    imports: list[ImportDescriptor] = field(default_factory=list)
    #: Problems discovered while walking the import tables (also reported by
    #: :func:`validate_pe`).
    import_problems: list[str] = field(default_factory=list)
    relocations: list[RelocBlock] = field(default_factory=list)
    reloc_problems: list[str] = field(default_factory=list)

    # ---- address helpers -------------------------------------------------
    @property
    def machine_name(self) -> str:
        return MACHINE_NAMES.get(self.file_header.machine, f"0x{self.file_header.machine:04X}")

    @property
    def headers_end(self) -> int:
        """File offset just past the last section header."""
        return self.file_header.file_offset + 20 + self.file_header.size_of_optional_header + 40 * self.file_header.number_of_sections

    def section_for_rva(self, rva: int) -> SectionHeader | None:
        for sec in self.sections:
            if sec.contains_rva(rva, self.optional.section_alignment):
                return sec
        return None

    def rva_to_offset(self, rva: int) -> int | None:
        """Map an RVA to a file offset, or None if it has no file backing."""
        if rva < self.optional.size_of_headers:
            return rva if rva < len(self.data) else None
        sec = self.section_for_rva(rva)
        if sec is None:
            return None
        delta = rva - sec.virtual_address
        if delta >= sec.size_of_raw_data:
            return None
        return sec.pointer_to_raw_data + delta

    def read(self, rva: int, size: int) -> bytes | None:
        offset = self.rva_to_offset(rva)
        if offset is None or offset + size > len(self.data):
            return None
        # Make sure the whole range is backed by the same section's raw data.
        if rva >= self.optional.size_of_headers:
            sec = self.section_for_rva(rva)
            if sec is None or rva + size > sec.virtual_address + sec.size_of_raw_data:
                return None
        return self.data[offset : offset + size]

    def read_cstring(self, rva: int, limit: int = 4096) -> str | None:
        offset = self.rva_to_offset(rva)
        if offset is None:
            return None
        end = self.data.find(b"\0", offset, offset + limit)
        if end < 0:
            return None
        return self.data[offset:end].decode("latin-1")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #


def align_up(value: int, alignment: int) -> int:
    if alignment <= 0:
        return value
    return (value + alignment - 1) // alignment * alignment


def is_pow2(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0


def flag_names(value: int, table: dict[int, str]) -> str:
    names = [name for bit, name in sorted(table.items()) if value & bit]
    unknown = value & ~sum(table)
    if unknown:
        names.append(f"0x{unknown:X}")
    return "|".join(names) if names else "0"


# --------------------------------------------------------------------------- #
# Parsing                                                                     #
# --------------------------------------------------------------------------- #


def parse_pe(data: bytes) -> PEImage:
    """Parse headers, section table and import tables from ``data``."""
    data = bytes(data)
    if len(data) < 64:
        raise PEFormatError("file shorter than an IMAGE_DOS_HEADER")
    e_magic = data[:2]
    if e_magic != b"MZ":
        raise PEFormatError(f"bad DOS signature {e_magic!r}")
    (e_lfanew,) = struct.unpack_from("<I", data, 0x3C)
    if e_lfanew < 0x40 or e_lfanew >= MAX_DOS_HEADER or e_lfanew + 4 + 20 > len(data):
        raise PEFormatError(f"e_lfanew 0x{e_lfanew:X} is out of range")
    dos = DosHeader(e_magic, e_lfanew)

    if data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
        raise PEFormatError("bad PE signature")
    fh_offset = e_lfanew + 4
    fh_fields = struct.unpack_from("<HHIIIHH", data, fh_offset)
    file_header = FileHeader(*fh_fields, file_offset=fh_offset)

    opt_offset = fh_offset + 20
    if opt_offset + 2 > len(data):
        raise PEFormatError("optional header truncated")
    (magic,) = struct.unpack_from("<H", data, opt_offset)
    if magic == PE32PLUS_MAGIC:
        fmt = "<HBBIIIIIQIIHHHHHHIIIIHHQQQQII"
    elif magic == PE32_MAGIC:
        fmt = "<HBBIIIIIIIIIHHHHHHIIIIHHIIIIII"
    else:
        raise PEFormatError(f"unknown optional header magic 0x{magic:X}")
    fixed_size = struct.calcsize(fmt)
    if opt_offset + fixed_size > len(data):
        raise PEFormatError("optional header truncated")
    fields = list(struct.unpack_from(fmt, data, opt_offset))
    if magic == PE32_MAGIC:
        base_of_data: int | None = fields[8]
        del fields[8]
    else:
        base_of_data = None
    (
        _magic,
        major_linker,
        minor_linker,
        size_of_code,
        size_of_init,
        size_of_uninit,
        entry,
        base_of_code,
        image_base,
        section_alignment,
        file_alignment,
        major_os,
        minor_os,
        major_image,
        minor_image,
        major_subsys,
        minor_subsys,
        win32_version,
        size_of_image,
        size_of_headers,
        checksum,
        subsystem,
        dll_characteristics,
        stack_reserve,
        stack_commit,
        heap_reserve,
        heap_commit,
        loader_flags,
        num_dirs,
    ) = fields
    dirs: list[tuple[int, int]] = []
    dir_offset = opt_offset + fixed_size
    dir_count = min(num_dirs, 16)
    if dir_offset + 8 * dir_count > len(data):
        raise PEFormatError("data directories truncated")
    for index in range(dir_count):
        dirs.append(struct.unpack_from("<II", data, dir_offset + 8 * index))
    optional = OptionalHeader(
        magic=magic,
        major_linker_version=major_linker,
        minor_linker_version=minor_linker,
        size_of_code=size_of_code,
        size_of_initialized_data=size_of_init,
        size_of_uninitialized_data=size_of_uninit,
        address_of_entry_point=entry,
        base_of_code=base_of_code,
        base_of_data=base_of_data,
        image_base=image_base,
        section_alignment=section_alignment,
        file_alignment=file_alignment,
        major_os_version=major_os,
        minor_os_version=minor_os,
        major_image_version=major_image,
        minor_image_version=minor_image,
        major_subsystem_version=major_subsys,
        minor_subsystem_version=minor_subsys,
        win32_version_value=win32_version,
        size_of_image=size_of_image,
        size_of_headers=size_of_headers,
        checksum=checksum,
        subsystem=subsystem,
        dll_characteristics=dll_characteristics,
        size_of_stack_reserve=stack_reserve,
        size_of_stack_commit=stack_commit,
        size_of_heap_reserve=heap_reserve,
        size_of_heap_commit=heap_commit,
        loader_flags=loader_flags,
        number_of_rva_and_sizes=num_dirs,
        data_directories=dirs,
        file_offset=opt_offset,
        size=fixed_size + 8 * num_dirs,
    )

    sec_offset = opt_offset + file_header.size_of_optional_header
    sections: list[SectionHeader] = []
    for index in range(file_header.number_of_sections):
        at = sec_offset + 40 * index
        if at + 40 > len(data):
            raise PEFormatError(f"section header {index} truncated")
        raw = struct.unpack_from("<8sIIIIIIHHI", data, at)
        name = raw[0].rstrip(b"\0").decode("latin-1")
        sections.append(SectionHeader(index, name, *raw[1:], file_offset=at))

    image = PEImage(data, dos, file_header, optional, sections)
    _parse_imports(image)
    _parse_relocations(image)
    return image


def _parse_relocations(image: PEImage) -> None:
    opt = image.optional
    dir_rva, dir_size = opt.directory(DIR_BASERELOC)
    if dir_rva == 0:
        return
    problems = image.reloc_problems
    pos = dir_rva
    end = dir_rva + dir_size
    while pos < end:
        header = image.read(pos, 8)
        if header is None:
            problems.append(f"relocation block at RVA 0x{pos:X} is outside section raw data")
            return
        page_rva, size_of_block = struct.unpack("<II", header)
        block = RelocBlock(pos, page_rva, size_of_block)
        image.relocations.append(block)
        if size_of_block < 8:
            problems.append(f"relocation block at RVA 0x{pos:X}: SizeOfBlock {size_of_block} < 8")
            return
        if pos + size_of_block > end:
            problems.append(f"relocation block at RVA 0x{pos:X} (size 0x{size_of_block:X}) extends past the directory end 0x{end:X}")
            return
        body = image.read(pos + 8, size_of_block - 8)
        if body is None:
            problems.append(f"relocation block at RVA 0x{pos:X} entries are outside section raw data")
            return
        for index in range((size_of_block - 8) // 2):
            (entry,) = struct.unpack_from("<H", body, 2 * index)
            block.entries.append(RelocEntry(page_rva + (entry & 0xFFF), entry >> 12))
        pos += size_of_block


def _parse_imports(image: PEImage) -> None:
    opt = image.optional
    dir_rva, dir_size = opt.directory(DIR_IMPORT)
    if dir_rva == 0:
        return
    problems = image.import_problems
    thunk_size = 8 if opt.is_pe32plus else 4
    thunk_fmt = "<Q" if opt.is_pe32plus else "<I"
    ordinal_bit = 1 << (thunk_size * 8 - 1)
    index = 0
    while True:
        rva = dir_rva + 20 * index
        raw = image.read(rva, 20)
        if raw is None:
            problems.append(f"import descriptor {index} at RVA 0x{rva:X} is not inside a section's raw data")
            return
        fields = struct.unpack("<IIIII", raw)
        if not any(fields):
            break
        desc = ImportDescriptor(index, rva, *fields)
        image.imports.append(desc)
        index += 1
        if index > 4096:
            problems.append("import descriptor table has no terminator")
            return
        desc.dll = image.read_cstring(desc.name_rva, 1024)
        if desc.dll is None:
            problems.append(f"import descriptor {desc.index}: Name RVA 0x{desc.name_rva:X} does not point at a string")
        lookup_rva = desc.original_first_thunk or desc.first_thunk
        if desc.first_thunk == 0:
            problems.append(f"import descriptor {desc.index} ({desc.dll}): FirstThunk (IAT) is 0")
            continue
        slot = 0
        while True:
            ilt_rva = lookup_rva + slot * thunk_size
            iat_rva = desc.first_thunk + slot * thunk_size
            ilt_raw = image.read(ilt_rva, thunk_size)
            iat_raw = image.read(iat_rva, thunk_size)
            if ilt_raw is None or iat_raw is None:
                problems.append(f"import {desc.dll}: thunk {slot} (ILT 0x{ilt_rva:X} / IAT 0x{iat_rva:X}) is outside section raw data")
                break
            (ilt_value,) = struct.unpack(thunk_fmt, ilt_raw)
            (iat_value,) = struct.unpack(thunk_fmt, iat_raw)
            if ilt_value == 0:
                if iat_value != 0:
                    problems.append(f"import {desc.dll}: IAT has more entries than the ILT")
                break
            func = ImportedFunction(ilt_rva, iat_rva, ilt_value, iat_value, by_ordinal=bool(ilt_value & ordinal_bit))
            if func.by_ordinal:
                func.ordinal = ilt_value & 0xFFFF
                if ilt_value & ~(ordinal_bit | 0xFFFF):
                    problems.append(f"import {desc.dll}: ordinal thunk {slot} has reserved bits set (0x{ilt_value:X})")
            else:
                if ilt_value & ~0x7FFFFFFF:
                    problems.append(f"import {desc.dll}: name thunk {slot} has reserved bits set (0x{ilt_value:X})")
                hint_rva = ilt_value & 0x7FFFFFFF
                func.hint_name_rva = hint_rva
                hint_raw = image.read(hint_rva, 2)
                name = image.read_cstring(hint_rva + 2, 4096) if hint_raw is not None else None
                if hint_raw is None or name is None:
                    problems.append(f"import {desc.dll}: thunk {slot} hint/name RVA 0x{hint_rva:X} is not inside section raw data")
                else:
                    (func.hint,) = struct.unpack("<H", hint_raw)
                    func.name = name
            desc.functions.append(func)
            slot += 1
            if slot > 65536:
                problems.append(f"import {desc.dll}: thunk list has no terminator")
                break


# --------------------------------------------------------------------------- #
# Validation                                                                  #
# --------------------------------------------------------------------------- #


def validate_pe(image: PEImage) -> Report:
    """Check the invariants the Windows loader (and common sense) require."""
    rep = Report()
    data = image.data
    fh = image.file_header
    opt = image.optional
    sa = opt.section_alignment
    fa = opt.file_alignment
    is_dll = bool(fh.characteristics & FILE_DLL)

    # ---- DOS / signature -------------------------------------------------
    if image.dos.e_lfanew % 4:
        rep.warn(f"e_lfanew 0x{image.dos.e_lfanew:X} is not 4-byte aligned")

    # ---- file header -----------------------------------------------------
    if fh.machine not in MACHINE_NAMES or fh.machine == 0:
        rep.error(f"unknown machine 0x{fh.machine:04X}")
    if fh.machine in (0x8664, 0xAA64, 0xA641, 0xA64E) and not opt.is_pe32plus:
        rep.error(f"machine {image.machine_name} requires a PE32+ optional header")
    if fh.machine == 0x014C and opt.is_pe32plus:
        rep.error("I386 image with a PE32+ optional header")
    if not fh.characteristics & FILE_EXECUTABLE_IMAGE:
        rep.error("Characteristics lacks EXECUTABLE_IMAGE")
    if opt.is_pe32plus and not fh.characteristics & FILE_LARGE_ADDRESS_AWARE:
        rep.warn("64-bit image without LARGE_ADDRESS_AWARE")
    if fh.number_of_sections == 0:
        rep.error("NumberOfSections is 0")
    if fh.number_of_sections > 96:
        rep.error(f"NumberOfSections {fh.number_of_sections} exceeds the loader limit of 96")
    expected_opt = 240 if opt.is_pe32plus else 224
    if fh.size_of_optional_header != expected_opt:
        rep.error(f"SizeOfOptionalHeader {fh.size_of_optional_header} != {expected_opt}")
    if fh.pointer_to_symbol_table or fh.number_of_symbols:
        rep.warn("COFF symbol table present in an image (deprecated)")

    # ---- optional header -------------------------------------------------
    if not is_pow2(fa) or fa < 512 or fa > 0x10000:
        rep.error(f"FileAlignment 0x{fa:X} must be a power of two between 512 and 64K")
    if not is_pow2(sa):
        rep.error(f"SectionAlignment 0x{sa:X} must be a power of two")
    elif sa < fa:
        rep.error(f"SectionAlignment 0x{sa:X} < FileAlignment 0x{fa:X}")
    elif sa < 0x1000:
        rep.warn(f"SectionAlignment 0x{sa:X} smaller than a page")
    if opt.image_base == 0:
        rep.error("ImageBase is 0")
    elif opt.image_base % 0x10000:
        rep.error(f"ImageBase 0x{opt.image_base:X} is not a multiple of 64K")
    if opt.is_pe32plus and opt.image_base + opt.size_of_image > (1 << 64):
        rep.error("image does not fit below the end of the 64-bit address space")
    if not opt.is_pe32plus and opt.image_base + opt.size_of_image > (1 << 32):
        rep.error("image does not fit below 4 GiB")
    if opt.number_of_rva_and_sizes != 16:
        rep.warn(f"NumberOfRvaAndSizes is {opt.number_of_rva_and_sizes} (usually 16)")
    if opt.number_of_rva_and_sizes > 16:
        rep.error(f"NumberOfRvaAndSizes {opt.number_of_rva_and_sizes} > 16")
    if opt.win32_version_value:
        rep.warn("Win32VersionValue is non-zero (reserved, must be 0)")
    if opt.loader_flags:
        rep.warn("LoaderFlags is non-zero (reserved, must be 0)")
    if opt.subsystem not in SUBSYSTEM_NAMES:
        rep.error(f"unknown subsystem {opt.subsystem}")
    if (opt.major_subsystem_version, opt.minor_subsystem_version) < (6, 0) and opt.is_pe32plus:
        rep.warn(f"subsystem version {opt.major_subsystem_version}.{opt.minor_subsystem_version} < 6.0")
    if opt.size_of_stack_commit > opt.size_of_stack_reserve:
        rep.error("SizeOfStackCommit > SizeOfStackReserve")
    if opt.size_of_heap_commit > opt.size_of_heap_reserve:
        rep.error("SizeOfHeapCommit > SizeOfHeapReserve")
    if opt.size_of_stack_reserve == 0:
        rep.warn("SizeOfStackReserve is 0 (loader default will be used)")

    # ---- headers size ----------------------------------------------------
    headers_end = image.headers_end
    if opt.size_of_headers < headers_end:
        rep.error(f"SizeOfHeaders 0x{opt.size_of_headers:X} < actual header size 0x{headers_end:X}")
    if opt.size_of_headers % fa:
        rep.error(f"SizeOfHeaders 0x{opt.size_of_headers:X} is not a multiple of FileAlignment")
    if opt.size_of_headers > len(data):
        rep.error("SizeOfHeaders exceeds the file size")
    if opt.size_of_headers >= opt.size_of_image:
        rep.error("SizeOfHeaders >= SizeOfImage")

    # ---- sections --------------------------------------------------------
    if opt.size_of_image % sa:
        rep.error(f"SizeOfImage 0x{opt.size_of_image:X} is not a multiple of SectionAlignment")
    sections = image.sections
    expected_va = align_up(opt.size_of_headers, sa) if sections else 0
    highest_end = 0
    file_cursor = opt.size_of_headers
    for sec in sections:
        tag = f"section {sec.index} {sec.name!r}"
        if not sec.name:
            rep.warn(f"{tag}: empty name")
        if sec.virtual_size == 0:
            rep.error(f"{tag}: VirtualSize is 0")
        if sec.virtual_address % sa:
            rep.error(f"{tag}: VirtualAddress 0x{sec.virtual_address:X} is not SectionAlignment aligned")
        if sec.virtual_address < opt.size_of_headers:
            rep.error(f"{tag}: VirtualAddress 0x{sec.virtual_address:X} overlaps the headers (SizeOfHeaders 0x{opt.size_of_headers:X})")
        if sec.virtual_address != expected_va:
            if sec.virtual_address < expected_va:
                rep.error(f"{tag}: VirtualAddress 0x{sec.virtual_address:X} overlaps or precedes the previous section (expected 0x{expected_va:X})")
            else:
                rep.error(f"{tag}: gap before section: VirtualAddress 0x{sec.virtual_address:X}, expected 0x{expected_va:X} (sections must be contiguous)")
        expected_va = sec.virtual_address + align_up(sec.virtual_size, sa)
        highest_end = max(highest_end, expected_va)
        if sec.size_of_raw_data:
            if sec.pointer_to_raw_data % fa:
                rep.error(f"{tag}: PointerToRawData 0x{sec.pointer_to_raw_data:X} is not FileAlignment aligned")
            if sec.size_of_raw_data % fa:
                rep.error(f"{tag}: SizeOfRawData 0x{sec.size_of_raw_data:X} is not a multiple of FileAlignment")
            if sec.pointer_to_raw_data < opt.size_of_headers:
                rep.error(f"{tag}: raw data overlaps the headers")
            if sec.raw_end > len(data):
                rep.error(f"{tag}: raw data [0x{sec.pointer_to_raw_data:X}, 0x{sec.raw_end:X}) extends past the end of the file (0x{len(data):X})")
            if sec.pointer_to_raw_data < file_cursor:
                rep.error(f"{tag}: raw data overlaps the previous section's raw data")
            elif sec.pointer_to_raw_data > file_cursor:
                rep.warn(f"{tag}: unused file space before raw data (0x{file_cursor:X} .. 0x{sec.pointer_to_raw_data:X})")
            file_cursor = max(file_cursor, sec.raw_end)
            if sec.size_of_raw_data > align_up(sec.virtual_size, fa):
                rep.warn(f"{tag}: SizeOfRawData 0x{sec.size_of_raw_data:X} larger than VirtualSize rounded to FileAlignment")
        else:
            if sec.pointer_to_raw_data:
                rep.warn(f"{tag}: SizeOfRawData is 0 but PointerToRawData is 0x{sec.pointer_to_raw_data:X}")
            if not sec.characteristics & SCN_CNT_UNINITIALIZED_DATA:
                rep.warn(f"{tag}: no raw data but not flagged UNINITIALIZED_DATA")
        if sec.pointer_to_relocations or sec.number_of_relocations:
            rep.warn(f"{tag}: COFF relocations are meaningless in an image")
        if sec.pointer_to_linenumbers or sec.number_of_linenumbers:
            rep.warn(f"{tag}: COFF line numbers are meaningless in an image")
        flags = sec.characteristics
        if not flags & (SCN_CNT_CODE | SCN_CNT_INITIALIZED_DATA | SCN_CNT_UNINITIALIZED_DATA):
            rep.warn(f"{tag}: no CNT_* content flag")
        if not flags & SCN_MEM_READ:
            rep.warn(f"{tag}: not readable")
        if flags & SCN_MEM_EXECUTE and flags & SCN_MEM_WRITE:
            rep.warn(f"{tag}: writable and executable (W^X violation)")
        if flags & SCN_CNT_CODE and not flags & SCN_MEM_EXECUTE:
            rep.warn(f"{tag}: CODE but not EXECUTE")
        if flags & SCN_CNT_UNINITIALIZED_DATA and sec.size_of_raw_data and sec.size_of_raw_data >= align_up(sec.virtual_size, fa):
            rep.warn(f"{tag}: flagged UNINITIALIZED_DATA but fully backed by file data")
    if sections and opt.size_of_image != highest_end:
        rep.error(f"SizeOfImage 0x{opt.size_of_image:X} != end of last section rounded up 0x{highest_end:X}")
    if sections and sections[0].virtual_address > align_up(opt.size_of_headers, sa):
        rep.warn("first section does not start right after the headers")
    if file_cursor != len(data):
        if file_cursor < len(data):
            rep.warn(f"0x{len(data) - file_cursor:X} trailing bytes after the last section's raw data")
        # file_cursor > len(data) is already reported as an error above.
    seen_names: set[str] = set()
    for sec in sections:
        if sec.name in seen_names:
            rep.warn(f"duplicate section name {sec.name!r}")
        seen_names.add(sec.name)

    # ---- size accounting (informational fields, still worth checking) ----
    code_sum = sum(s.size_of_raw_data for s in sections if s.characteristics & SCN_CNT_CODE)
    init_sum = sum(s.size_of_raw_data for s in sections if s.characteristics & SCN_CNT_INITIALIZED_DATA)
    if opt.size_of_code != code_sum:
        rep.warn(f"SizeOfCode 0x{opt.size_of_code:X} != sum of CODE section raw sizes 0x{code_sum:X}")
    if opt.size_of_initialized_data != init_sum:
        rep.warn(f"SizeOfInitializedData 0x{opt.size_of_initialized_data:X} != sum of INITIALIZED_DATA raw sizes 0x{init_sum:X}")
    code_sections = [s for s in sections if s.characteristics & SCN_CNT_CODE]
    if code_sections and opt.base_of_code != code_sections[0].virtual_address:
        rep.warn(f"BaseOfCode 0x{opt.base_of_code:X} != first code section RVA 0x{code_sections[0].virtual_address:X}")

    # ---- entry point -----------------------------------------------------
    entry = opt.address_of_entry_point
    if entry == 0:
        if not is_dll:
            rep.error("AddressOfEntryPoint is 0 in an executable")
    else:
        sec = image.section_for_rva(entry)
        if sec is None:
            rep.error(f"AddressOfEntryPoint 0x{entry:X} is not inside any section")
        else:
            if not sec.characteristics & SCN_MEM_EXECUTE:
                rep.error(f"AddressOfEntryPoint 0x{entry:X} is in non-executable section {sec.name!r}")
            if entry >= sec.virtual_address + sec.virtual_size:
                rep.error(f"AddressOfEntryPoint 0x{entry:X} is past the VirtualSize of section {sec.name!r}")
            if entry - sec.virtual_address >= sec.size_of_raw_data:
                rep.error(f"AddressOfEntryPoint 0x{entry:X} points at zero-filled memory (no raw data)")
        if fh.machine in (0xAA64, 0xA641, 0xA64E, 0x01C4) and entry % 4:
            rep.error(f"AddressOfEntryPoint 0x{entry:X} is not 4-byte aligned for {image.machine_name}")

    # ---- relocation policy -----------------------------------------------
    reloc_rva, reloc_size = opt.directory(DIR_BASERELOC)
    dllc = opt.dll_characteristics
    if dllc & DLL_DYNAMIC_BASE and fh.characteristics & FILE_RELOCS_STRIPPED:
        rep.error("DYNAMIC_BASE together with RELOCS_STRIPPED: the loader cannot relocate the image")
    if fh.machine == 0xAA64:
        # Verified on Windows 11 arm64: the loader answers ERROR_BAD_EXE_FORMAT
        # unless the image is relocatable (MSVC likewise rejects /FIXED for ARM).
        if not dllc & DLL_DYNAMIC_BASE:
            rep.error("ARM64 image without DYNAMIC_BASE: Windows on ARM64 refuses non-relocatable images")
        if fh.characteristics & FILE_RELOCS_STRIPPED:
            rep.error("ARM64 image with RELOCS_STRIPPED: Windows on ARM64 refuses non-relocatable images")
    elif fh.machine == 0x01C4 and not dllc & DLL_DYNAMIC_BASE:
        rep.warn("ARMNT image without DYNAMIC_BASE (Windows on ARM expects relocatable images)")
    if dllc & DLL_HIGH_ENTROPY_VA and not dllc & DLL_DYNAMIC_BASE:
        rep.warn("HIGH_ENTROPY_VA without DYNAMIC_BASE")
    if reloc_rva and fh.characteristics & FILE_RELOCS_STRIPPED:
        rep.warn("RELOCS_STRIPPED is set although a base relocation directory exists")
    if not dllc & DLL_NX_COMPAT:
        rep.warn("NX_COMPAT not set")
    if dllc & DLL_GUARD_CF:
        rep.warn("GUARD_CF set (needs a load configuration directory)")

    # ---- base relocations ------------------------------------------------
    for problem in image.reloc_problems:
        rep.error("relocations: " + problem)
    if reloc_rva:
        allowed_types = {0, 10} if opt.is_pe32plus else {0, 3}
        covered = sum(block.size_of_block for block in image.relocations)
        if not image.reloc_problems and covered != reloc_size:
            rep.warn(f"relocation blocks cover 0x{covered:X} bytes but the directory size is 0x{reloc_size:X}")
        reloc_sec = image.section_for_rva(reloc_rva)
        if reloc_sec is not None and not reloc_sec.characteristics & SCN_MEM_DISCARDABLE:
            rep.warn(f"relocations live in non-discardable section {reloc_sec.name!r}")
        sites: set[int] = set()
        for block in image.relocations:
            tag = f"relocation block at RVA 0x{block.rva:X} (page 0x{block.page_rva:X})"
            if block.page_rva % sa:
                rep.error(f"{tag}: page RVA is not SectionAlignment aligned")
            if block.size_of_block % 4:
                rep.warn(f"{tag}: SizeOfBlock 0x{block.size_of_block:X} is not a multiple of 4")
            if image.section_for_rva(block.page_rva) is None:
                rep.error(f"{tag}: page is not inside any section")
            for entry in block.entries:
                if entry.type == 0:
                    continue  # ABSOLUTE = padding
                if entry.type not in allowed_types:
                    rep.error(f"{tag}: unsupported relocation type {entry.type} ({RELOC_TYPE_NAMES.get(entry.type, '?')}) at 0x{entry.rva:X}")
                    continue
                width = 8 if entry.type == 10 else 4
                sec = image.section_for_rva(entry.rva)
                if sec is None or entry.rva + width > sec.virtual_address + sec.virtual_size:
                    rep.error(f"{tag}: relocation site 0x{entry.rva:X} is not inside a section")
                elif entry.rva + width > sec.virtual_address + sec.size_of_raw_data:
                    rep.warn(f"{tag}: relocation site 0x{entry.rva:X} is in zero-filled memory")
                if entry.rva in sites:
                    rep.warn(f"{tag}: relocation site 0x{entry.rva:X} listed twice")
                sites.add(entry.rva)

    # ---- data directories ------------------------------------------------
    for index, (va, size) in enumerate(opt.data_directories):
        if va == 0 and size == 0:
            continue
        name = DIRECTORY_NAMES[index] if index < len(DIRECTORY_NAMES) else str(index)
        if index == DIR_RESERVED:
            rep.error("data directory 15 (reserved) must be zero")
            continue
        if index == DIR_CERTIFICATE:
            if va + size > len(data):
                rep.error(f"certificate table [0x{va:X}, 0x{va + size:X}) (file offsets) extends past the file")
            continue
        if va == 0 or size == 0:
            rep.error(f"data directory {name}: VirtualAddress 0x{va:X} / Size 0x{size:X} -- one is zero")
            continue
        if index == DIR_BOUND_IMPORT and va < opt.size_of_headers:
            continue  # lives in the headers by design
        start_sec = image.section_for_rva(va)
        end_sec = image.section_for_rva(va + size - 1)
        if start_sec is None:
            rep.error(f"data directory {name} [0x{va:X}, 0x{va + size:X}) is not inside any section")
        elif end_sec is not start_sec:
            rep.error(f"data directory {name} [0x{va:X}, 0x{va + size:X}) spans more than one section")
        elif va + size > start_sec.virtual_address + start_sec.virtual_size:
            rep.error(f"data directory {name} [0x{va:X}, 0x{va + size:X}) exceeds VirtualSize of section {start_sec.name!r}")
        elif va + size > start_sec.virtual_address + start_sec.size_of_raw_data:
            rep.error(f"data directory {name} [0x{va:X}, 0x{va + size:X}) is not fully backed by raw data in section {start_sec.name!r}")

    # ---- imports ---------------------------------------------------------
    for problem in image.import_problems:
        rep.error("import table: " + problem)
    import_rva, import_size = opt.directory(DIR_IMPORT)
    iat_rva, iat_size = opt.directory(DIR_IAT)
    if import_rva == 0:
        if not is_dll:
            rep.warn("executable has no import table")
        if iat_rva:
            rep.error("IAT directory set but no import directory")
    else:
        needed = 20 * (len(image.imports) + 1)
        if import_size < needed:
            rep.warn(f"import directory Size 0x{import_size:X} smaller than the descriptor table incl. terminator (0x{needed:X})")
        if import_rva % 4:
            rep.warn("import directory is not 4-byte aligned")
        if not image.imports:
            rep.warn("import directory present but empty")
        thunk_size = 8 if opt.is_pe32plus else 4
        seen_dlls: set[str] = set()
        for desc in image.imports:
            tag = f"import {desc.dll!r}"
            if desc.dll is not None:
                if not desc.dll:
                    rep.error(f"{tag}: empty DLL name")
                if desc.dll.lower() in seen_dlls:
                    rep.warn(f"{tag}: DLL listed more than once")
                seen_dlls.add(desc.dll.lower())
                if any(ord(ch) > 126 or ord(ch) < 32 for ch in desc.dll):
                    rep.warn(f"{tag}: DLL name contains non-printable characters")
            if desc.original_first_thunk == 0:
                rep.warn(f"{tag}: OriginalFirstThunk (ILT) is 0 -- IAT doubles as lookup table (cannot be re-resolved)")
            if desc.original_first_thunk % thunk_size or desc.first_thunk % thunk_size:
                rep.warn(f"{tag}: thunk tables are not {thunk_size}-byte aligned")
            if desc.time_date_stamp not in (0, 0xFFFFFFFF):
                rep.warn(f"{tag}: TimeDateStamp 0x{desc.time_date_stamp:X} (bound import?)")
            if desc.forwarder_chain not in (0, 0xFFFFFFFF):
                rep.warn(f"{tag}: ForwarderChain 0x{desc.forwarder_chain:X}")
            if not desc.functions:
                rep.warn(f"{tag}: imports no functions")
            seen_funcs: set[str] = set()
            for slot, func in enumerate(desc.functions):
                if func.ilt_value != func.iat_value:
                    rep.error(f"{tag}: slot {slot}: ILT entry 0x{func.ilt_value:X} != IAT entry 0x{func.iat_value:X} (unbound image)")
                if iat_rva and not (iat_rva <= func.iat_rva and func.iat_rva + thunk_size <= iat_rva + iat_size):
                    rep.error(f"{tag}: slot {slot}: IAT entry at 0x{func.iat_rva:X} lies outside the IAT directory [0x{iat_rva:X}, 0x{iat_rva + iat_size:X})")
                if not func.by_ordinal:
                    if func.hint_name_rva is not None and func.hint_name_rva % 2:
                        rep.warn(f"{tag}: slot {slot}: hint/name entry not 2-byte aligned")
                    if func.name is not None:
                        if not func.name:
                            rep.error(f"{tag}: slot {slot}: empty function name")
                        if func.name in seen_funcs:
                            rep.warn(f"{tag}: {func.name} imported twice")
                        seen_funcs.add(func.name)
                        if any(ord(ch) > 126 or ord(ch) < 33 for ch in func.name):
                            rep.warn(f"{tag}: function name {func.name!r} contains unusual characters")
            # The terminator must also lie inside the IAT directory.
            term_rva = desc.first_thunk + len(desc.functions) * thunk_size
            if iat_rva and not (iat_rva <= term_rva and term_rva + thunk_size <= iat_rva + iat_size):
                rep.error(f"{tag}: IAT terminator at 0x{term_rva:X} lies outside the IAT directory")
        if iat_rva == 0:
            rep.warn("no IAT directory (loader still works, but debuggers/CFG tooling expect one)")
        elif iat_size % thunk_size:
            rep.warn(f"IAT directory size 0x{iat_size:X} is not a multiple of {thunk_size}")
    return rep


# --------------------------------------------------------------------------- #
# Dumping                                                                     #
# --------------------------------------------------------------------------- #


def dump(image: PEImage, report: Report | None = None) -> str:
    fh = image.file_header
    opt = image.optional
    lines: list[str] = []
    add = lines.append
    add("== DOS header ==")
    add(f"  e_lfanew              0x{image.dos.e_lfanew:X}")
    add("== File header ==")
    add(f"  Machine               0x{fh.machine:04X} ({image.machine_name})")
    add(f"  NumberOfSections      {fh.number_of_sections}")
    add(f"  TimeDateStamp         0x{fh.time_date_stamp:08X}")
    add(f"  SizeOfOptionalHeader  {fh.size_of_optional_header}")
    add(f"  Characteristics       0x{fh.characteristics:04X} ({flag_names(fh.characteristics, FILE_CHARACTERISTIC_NAMES)})")
    add("== Optional header ==")
    add(f"  Magic                 0x{opt.magic:X} ({'PE32+' if opt.is_pe32plus else 'PE32'})")
    add(f"  LinkerVersion         {opt.major_linker_version}.{opt.minor_linker_version}")
    add(f"  SizeOfCode            0x{opt.size_of_code:X}")
    add(f"  SizeOfInitializedData 0x{opt.size_of_initialized_data:X}")
    add(f"  SizeOfUninitializedData 0x{opt.size_of_uninitialized_data:X}")
    add(f"  AddressOfEntryPoint   0x{opt.address_of_entry_point:X}")
    add(f"  BaseOfCode            0x{opt.base_of_code:X}")
    add(f"  ImageBase             0x{opt.image_base:X}")
    add(f"  SectionAlignment      0x{opt.section_alignment:X}")
    add(f"  FileAlignment         0x{opt.file_alignment:X}")
    add(f"  OSVersion             {opt.major_os_version}.{opt.minor_os_version}")
    add(f"  ImageVersion          {opt.major_image_version}.{opt.minor_image_version}")
    add(f"  SubsystemVersion      {opt.major_subsystem_version}.{opt.minor_subsystem_version}")
    add(f"  SizeOfImage           0x{opt.size_of_image:X}")
    add(f"  SizeOfHeaders         0x{opt.size_of_headers:X}")
    add(f"  CheckSum              0x{opt.checksum:08X}")
    add(f"  Subsystem             {opt.subsystem} ({SUBSYSTEM_NAMES.get(opt.subsystem, '?')})")
    add(f"  DllCharacteristics    0x{opt.dll_characteristics:04X} ({flag_names(opt.dll_characteristics, DLL_CHARACTERISTIC_NAMES)})")
    add(f"  StackReserve/Commit   0x{opt.size_of_stack_reserve:X} / 0x{opt.size_of_stack_commit:X}")
    add(f"  HeapReserve/Commit    0x{opt.size_of_heap_reserve:X} / 0x{opt.size_of_heap_commit:X}")
    add(f"  NumberOfRvaAndSizes   {opt.number_of_rva_and_sizes}")
    add("== Data directories ==")
    for index, (va, size) in enumerate(opt.data_directories):
        if va or size:
            name = DIRECTORY_NAMES[index] if index < len(DIRECTORY_NAMES) else str(index)
            add(f"  [{index:2}] {name:<13} RVA 0x{va:08X} size 0x{size:X}")
    add("== Sections ==")
    add("  idx name      VirtAddr   VirtSize   RawPtr     RawSize    Characteristics")
    for sec in image.sections:
        add(
            f"  {sec.index:<3} {sec.name:<9} 0x{sec.virtual_address:08X} 0x{sec.virtual_size:08X} "
            f"0x{sec.pointer_to_raw_data:08X} 0x{sec.size_of_raw_data:08X} 0x{sec.characteristics:08X} "
            f"({flag_names(sec.characteristics, SECTION_FLAG_NAMES)})"
        )
    add("== Imports ==")
    if not image.imports:
        add("  (none)")
    for desc in image.imports:
        add(f"  {desc.dll}  ILT 0x{desc.original_first_thunk:X}  IAT 0x{desc.first_thunk:X}  Name 0x{desc.name_rva:X}")
        for func in desc.functions:
            add(f"      IAT[0x{func.iat_rva:X}] -> {func.describe()}")
    for problem in image.import_problems:
        add(f"  !! {problem}")
    add("== Base relocations ==")
    if not image.relocations:
        add("  (none)")
    for block in image.relocations:
        kinds: dict[str, int] = {}
        for entry in block.entries:
            name = RELOC_TYPE_NAMES.get(entry.type, str(entry.type))
            kinds[name] = kinds.get(name, 0) + 1
        summary = ", ".join(f"{count} {name}" for name, count in sorted(kinds.items()))
        add(f"  page 0x{block.page_rva:08X}  size 0x{block.size_of_block:X}  {summary or 'empty'}")
        for entry in block.entries:
            if entry.type:
                add(f"      0x{entry.rva:08X} {RELOC_TYPE_NAMES.get(entry.type, str(entry.type))}")
    for problem in image.reloc_problems:
        add(f"  !! {problem}")
    entry_sec = image.section_for_rva(opt.address_of_entry_point)
    add("== Entry ==")
    add(
        f"  RVA 0x{opt.address_of_entry_point:X}  VA 0x{opt.image_base + opt.address_of_entry_point:X}"
        f"  section {entry_sec.name if entry_sec else '<none>'}"
    )
    if report is not None:
        add("== Validation ==")
        for message in report.errors:
            add(f"  ERROR   {message}")
        for message in report.warnings:
            add(f"  warning {message}")
        add(f"  {'OK' if report.ok else 'FAILED'}: {len(report.errors)} error(s), {len(report.warnings)} warning(s)")
    return "\n".join(lines)


def inspect_file(path: str) -> tuple[PEImage, Report]:
    with open(path, "rb") as handle:
        data = handle.read()
    image = parse_pe(data)
    return image, validate_pe(image)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    status = 0
    for path in args:
        print(f"### {path}")
        try:
            image, report = inspect_file(path)
        except (OSError, PEFormatError) as exc:
            print(f"  ERROR {exc}")
            status = 1
            continue
        print(dump(image, report))
        if not report.ok:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
