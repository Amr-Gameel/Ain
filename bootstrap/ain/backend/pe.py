"""Windows PE32+ image writer (ARM64 / x64) for the Ain stage-0 compiler.

Pure standard library, Python 3.11+.  Produces a runnable console ``.exe``
from raw section bytes, a symbol table, an import specification and a list of
target-specific fixups.  This module knows nothing about instruction encodings:
every fixup is applied by a callable supplied by the target backend (with one
target-independent exception, ``DIR64``, see below).

Image layout produced by :func:`link` / :func:`link_pe`
=======================================================

File::

    0x000  IMAGE_DOS_HEADER (64 bytes) + DOS stub            -> 0x80 bytes, e_lfanew = 0x80
    0x080  "PE\\0\\0"
    0x084  IMAGE_FILE_HEADER              (20 bytes)
    0x098  IMAGE_OPTIONAL_HEADER64        (240 bytes, 16 data directories)
    0x188  IMAGE_SECTION_HEADER * N       (40 bytes each)
    ....   zero padding up to SizeOfHeaders (multiple of FileAlignment = 0x200)
    ....   section raw data, in section order, each padded to FileAlignment
           (uninitialised sections occupy no file space)

Memory (RVAs)::

    0x0000  headers
    0x1000  first caller section, then the rest in the given order, contiguous,
            each starting on a SectionAlignment (0x1000) boundary
    ....    synthesised ``.idata`` (only when there are imports), index ``len(sections)``
    ....    synthesised ``.reloc`` (only when there are DIR64 fixups), last
    SizeOfImage = end of the last section rounded up to 0x1000

``.idata`` internal layout (all RVAs absolute, nothing relocatable)::

    +0x00  IMAGE_IMPORT_DESCRIPTOR * (num_dlls + 1)   (20 bytes each, last is all-zero)
    +...   (8-aligned) Import Lookup Table:  per DLL, 64-bit entries + 0 terminator
    +...   Import Address Table:              same shape, same content, own block
           -> data directory 12 (IAT) covers exactly this block
    +...   hint/name entries: u16 hint (0) + ASCII name + NUL, 2-byte aligned
    +...   DLL name strings, NUL terminated

For every imported function ``F`` a symbol ``__imp_F`` is defined that points at
its IAT slot, so code can reach the function with ``adrp/ldr`` (arm64) or
``call [rip+disp32]`` (x64).

Header policy
-------------
Windows on ARM64 refuses to load an image that is not relocatable (verified on
Windows 11 arm64: ``ERROR_BAD_EXE_FORMAT`` unless DYNAMIC_BASE is set and
RELOCS_STRIPPED is clear; MSVC's linker likewise rejects ``/FIXED`` for ARM
targets).  Because all code we emit is PC-relative, an image without any base
relocation is trivially relocatable, so the defaults are:

* arm64: Characteristics 0x0222 (EXECUTABLE_IMAGE | LARGE_ADDRESS_AWARE |
  DEBUG_STRIPPED), DllCharacteristics 0x8160 (HIGH_ENTROPY_VA | DYNAMIC_BASE |
  NX_COMPAT | TERMINAL_SERVER_AWARE).  ASLR is therefore active: the image may
  load at any base, ``image_base`` is only a preference.
* x64: Characteristics 0x0223 (the above + RELOCS_STRIPPED), DllCharacteristics
  0x8100 (NX_COMPAT | TERMINAL_SERVER_AWARE): a fixed base at ``image_base``
  and no relocations.  When DIR64 fixups are present RELOCS_STRIPPED is
  dropped automatically (the image then carries a ``.reloc`` section).

Both can be overridden with ``characteristics=`` / ``dll_characteristics=``.
OS version 6.0, subsystem version 6.0, subsystem CONSOLE (3) by default,
CheckSum 0 (only drivers and signed system images need one).

Fixup contract
--------------
``apply_fixup(section_bytes: bytearray, fixup, place_rva: int, target_rva: int)``
is called once per fixup, where ``place_rva`` is the RVA of ``fixup.offset``
inside its section and ``target_rva`` is ``rva(fixup.symbol) + fixup.addend``.
The callable patches ``section_bytes`` in place (the linker works on private
copies of the caller's section data).  ``fixup.kind`` is opaque to this module,
except for :data:`DIR64`: such fixups are resolved by the linker itself.  It
stores the 64-bit virtual address ``image_base + target_rva`` at the fixup
location and emits an IMAGE_REL_BASED_DIR64 base relocation for it in a
synthesised ``.reloc`` section, so the loader patches the pointer when the
image is relocated.  Backends must never bake absolute addresses any other way.
(``ain.backend.arm64.asm.Assembler.emit_abs64_sym`` is the arm64 spelling of
that.)  Anything the backend's ``apply_fixup`` refuses is re-raised as
:class:`FixupError` -- a :class:`LinkError` *and* a ``ValueError`` -- with the
section, offset and symbol added.

Data directories
----------------
:func:`link` fills in IMPORT (1), BASERELOC (5) and IAT (12) itself.  Every
other directory is the caller's, through ``data_directories={index: (symbol,
size)}``; the linker resolves the symbol after layout.  Directory 3 (EXCEPTION)
matters on ARM64: ``RtlVirtualUnwind`` cannot walk a frame that has no
``.pdata`` RUNTIME_FUNCTION entry, so without it an exception raised anywhere
below one of our frames unwinds into nothing, and debuggers and crash dumps stop
at the same place.  The table must be sorted by BeginAddress.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

__all__ = [
    "Section",
    "Fixup",
    "LinkError",
    "FixupError",
    "LinkResult",
    "link",
    "link_pe",
    "DIR64",
    "TEXT",
    "RDATA",
    "DATA",
    "IDATA",
    "BSS",
    "RELOC",
    "IMAGE_FILE_MACHINE_ARM64",
    "IMAGE_FILE_MACHINE_AMD64",
    "MACHINES",
    "FILE_ALIGNMENT",
    "SECTION_ALIGNMENT",
    "DEFAULT_IMAGE_BASE",
    "IMAGE_SUBSYSTEM_WINDOWS_GUI",
    "IMAGE_SUBSYSTEM_WINDOWS_CUI",
    "default_characteristics",
    "default_dll_characteristics",
    "IMAGE_DIRECTORY_ENTRY_IMPORT",
    "IMAGE_DIRECTORY_ENTRY_EXCEPTION",
    "IMAGE_DIRECTORY_ENTRY_BASERELOC",
    "IMAGE_DIRECTORY_ENTRY_TLS",
    "IMAGE_DIRECTORY_ENTRY_LOAD_CONFIG",
    "IMAGE_DIRECTORY_ENTRY_IAT",
    "LINKER_OWNED_DIRECTORIES",
    "IMPORT_SYMBOL_PREFIX",
]

# --------------------------------------------------------------------------- #
# Constants (names follow winnt.h)                                            #
# --------------------------------------------------------------------------- #

IMAGE_FILE_MACHINE_AMD64 = 0x8664
IMAGE_FILE_MACHINE_ARM64 = 0xAA64

#: Accepted spellings for the ``machine`` argument.
MACHINES: dict[str, int] = {
    "arm64": IMAGE_FILE_MACHINE_ARM64,
    "aarch64": IMAGE_FILE_MACHINE_ARM64,
    "x64": IMAGE_FILE_MACHINE_AMD64,
    "amd64": IMAGE_FILE_MACHINE_AMD64,
    "x86_64": IMAGE_FILE_MACHINE_AMD64,
}

IMAGE_FILE_RELOCS_STRIPPED = 0x0001
IMAGE_FILE_EXECUTABLE_IMAGE = 0x0002
IMAGE_FILE_LARGE_ADDRESS_AWARE = 0x0020
IMAGE_FILE_DEBUG_STRIPPED = 0x0200
#: x64 default: RELOCS_STRIPPED | EXECUTABLE_IMAGE | LARGE_ADDRESS_AWARE | DEBUG_STRIPPED
DEFAULT_CHARACTERISTICS_X64 = 0x0223
#: arm64 default: EXECUTABLE_IMAGE | LARGE_ADDRESS_AWARE | DEBUG_STRIPPED (must be relocatable)
DEFAULT_CHARACTERISTICS_ARM64 = 0x0222

IMAGE_DLLCHARACTERISTICS_HIGH_ENTROPY_VA = 0x0020
IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE = 0x0040
IMAGE_DLLCHARACTERISTICS_NX_COMPAT = 0x0100
IMAGE_DLLCHARACTERISTICS_TERMINAL_SERVER_AWARE = 0x8000
#: x64 default: NX_COMPAT | TERMINAL_SERVER_AWARE (fixed base, no .reloc)
DEFAULT_DLL_CHARACTERISTICS_X64 = 0x8100
#: arm64 default: HIGH_ENTROPY_VA | DYNAMIC_BASE | NX_COMPAT | TERMINAL_SERVER_AWARE
DEFAULT_DLL_CHARACTERISTICS_ARM64 = 0x8160

IMAGE_SUBSYSTEM_WINDOWS_GUI = 2
IMAGE_SUBSYSTEM_WINDOWS_CUI = 3

IMAGE_NT_OPTIONAL_HDR64_MAGIC = 0x20B

IMAGE_SCN_CNT_CODE = 0x00000020
IMAGE_SCN_CNT_INITIALIZED_DATA = 0x00000040
IMAGE_SCN_CNT_UNINITIALIZED_DATA = 0x00000080
IMAGE_SCN_MEM_DISCARDABLE = 0x02000000
IMAGE_SCN_MEM_EXECUTE = 0x20000000
IMAGE_SCN_MEM_READ = 0x40000000
IMAGE_SCN_MEM_WRITE = 0x80000000

#: ``.text``  = CODE | EXECUTE | READ
TEXT = IMAGE_SCN_CNT_CODE | IMAGE_SCN_MEM_EXECUTE | IMAGE_SCN_MEM_READ  # 0x60000020
#: ``.rdata`` = INITIALIZED_DATA | READ
RDATA = IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ  # 0x40000040
#: ``.data``  = INITIALIZED_DATA | READ | WRITE
DATA = IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ | IMAGE_SCN_MEM_WRITE  # 0xC0000040
#: ``.idata`` = INITIALIZED_DATA | READ | WRITE (the loader writes the IAT)
IDATA = DATA  # 0xC0000040
#: ``.bss``   = UNINITIALIZED_DATA | READ | WRITE
BSS = IMAGE_SCN_CNT_UNINITIALIZED_DATA | IMAGE_SCN_MEM_READ | IMAGE_SCN_MEM_WRITE  # 0xC0000080
#: ``.reloc`` = INITIALIZED_DATA | DISCARDABLE | READ
RELOC = IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_DISCARDABLE | IMAGE_SCN_MEM_READ  # 0x42000040

IMAGE_DIRECTORY_ENTRY_EXPORT = 0
IMAGE_DIRECTORY_ENTRY_IMPORT = 1
IMAGE_DIRECTORY_ENTRY_RESOURCE = 2
#: ``.pdata``: the sorted RUNTIME_FUNCTION table.  Every non-leaf ARM64 function
#: needs one, or RtlVirtualUnwind cannot walk through its frame.
IMAGE_DIRECTORY_ENTRY_EXCEPTION = 3
IMAGE_DIRECTORY_ENTRY_BASERELOC = 5
IMAGE_DIRECTORY_ENTRY_DEBUG = 6
IMAGE_DIRECTORY_ENTRY_TLS = 9
IMAGE_DIRECTORY_ENTRY_LOAD_CONFIG = 10
IMAGE_DIRECTORY_ENTRY_IAT = 12
NUMBER_OF_DIRECTORY_ENTRIES = 16
#: Directories :func:`link` fills in itself; ``data_directories`` may not set them.
LINKER_OWNED_DIRECTORIES = (
    IMAGE_DIRECTORY_ENTRY_IMPORT,
    IMAGE_DIRECTORY_ENTRY_BASERELOC,
    IMAGE_DIRECTORY_ENTRY_IAT,
)

IMAGE_REL_BASED_ABSOLUTE = 0
IMAGE_REL_BASED_DIR64 = 10

FILE_ALIGNMENT = 0x200
SECTION_ALIGNMENT = 0x1000
DEFAULT_IMAGE_BASE = 0x140000000
DEFAULT_STACK_RESERVE = 8 * 1024 * 1024
DEFAULT_STACK_COMMIT = 64 * 1024
DEFAULT_HEAP_RESERVE = 1024 * 1024
DEFAULT_HEAP_COMMIT = 4096

IMPORT_SYMBOL_PREFIX = "__imp_"

#: Fixup kind handled by the linker itself: store the 64-bit VA of
#: ``symbol + addend`` at the location and emit a base relocation for it.
DIR64 = "PE_DIR64"

_DOS_HEADER_FMT = "<2s13H4H2H10HI"  # 64 bytes
_FILE_HEADER_FMT = "<HHIIIHH"  # 20 bytes
_OPTIONAL_HEADER64_FMT = "<HBBIIIIIQIIHHHHHHIIIIHHQQQQII"  # 112 bytes + 16 * 8 directories
_DATA_DIRECTORY_FMT = "<II"
_SECTION_HEADER_FMT = "<8sIIIIIIHHI"  # 40 bytes
_IMPORT_DESCRIPTOR_FMT = "<IIIII"  # 20 bytes

SIZE_OF_OPTIONAL_HEADER64 = struct.calcsize(_OPTIONAL_HEADER64_FMT) + 8 * NUMBER_OF_DIRECTORY_ENTRIES  # 240
SIZE_OF_SECTION_HEADER = struct.calcsize(_SECTION_HEADER_FMT)  # 40

assert struct.calcsize(_DOS_HEADER_FMT) == 64
assert struct.calcsize(_FILE_HEADER_FMT) == 20
assert SIZE_OF_OPTIONAL_HEADER64 == 240
assert SIZE_OF_SECTION_HEADER == 40

# 16-bit DOS program: print the message and exit(1).  Loaded at CS:0 because the
# DOS header is exactly 4 paragraphs (e_cparhdr = 4).
_DOS_STUB = bytes(
    [
        0x0E,  # push cs
        0x1F,  # pop ds
        0xBA, 0x0E, 0x00,  # mov dx, 0x0E   (offset of the message below)
        0xB4, 0x09,  # mov ah, 9      (DOS: write string)
        0xCD, 0x21,  # int 21h
        0xB8, 0x01, 0x4C,  # mov ax, 4C01h  (DOS: exit with code 1)
        0xCD, 0x21,  # int 21h
    ]
) + b"This program cannot be run in DOS mode.\r\r\n$"


def default_characteristics(machine: str | int) -> int:
    """COFF Characteristics used when the caller does not override them."""
    return DEFAULT_CHARACTERISTICS_ARM64 if _machine_id(machine) == IMAGE_FILE_MACHINE_ARM64 else DEFAULT_CHARACTERISTICS_X64


def default_dll_characteristics(machine: str | int) -> int:
    """DllCharacteristics used when the caller does not override them."""
    return DEFAULT_DLL_CHARACTERISTICS_ARM64 if _machine_id(machine) == IMAGE_FILE_MACHINE_ARM64 else DEFAULT_DLL_CHARACTERISTICS_X64


# --------------------------------------------------------------------------- #
# Public data types                                                           #
# --------------------------------------------------------------------------- #


class LinkError(Exception):
    """Raised for any inconsistency in the link inputs."""


class FixupError(LinkError, ValueError):
    """A backend ``apply_fixup`` refused a fixup.

    Both a :class:`LinkError` (so a compiler driver can catch every link failure
    in one place) and a ``ValueError`` (so callers written before this class
    existed keep working).  The message names the section, the offset and the
    symbol, which the backend's own exception cannot know.
    """


@dataclass
class Section:
    """One image section supplied by the caller.

    ``data``            raw bytes of the section (copied; never mutated).
    ``characteristics`` IMAGE_SCN_* flags (use :data:`TEXT`, :data:`RDATA`,
                        :data:`DATA`, :data:`BSS`).
    ``align``           alignment the section contents were laid out for.  It
                        is validated (a power of two <= SectionAlignment) and
                        then *not used*: every section starts on a 0x1000
                        boundary, which satisfies any value in that range, and
                        alignment *inside* a section is the assembler's job
                        (``asm.Assembler.align``).  It is documentation, not a
                        placement request.
    ``uninitialized``   ``.bss``-like flag: ``len(data)`` bytes are reserved and
                        zero-filled by the loader, nothing is stored in the file
                        (SizeOfRawData = 0, PointerToRawData = 0).  ``data`` must
                        then be all zero (it is only used for its length).
    ``zero_fill``       extra zero bytes appended in memory after ``data``
                        (VirtualSize > SizeOfRawData); handy for a ``.data``
                        section with a trailing bss region.
    """

    name: str
    data: bytearray
    characteristics: int
    align: int = 16
    uninitialized: bool = False
    zero_fill: int = 0

    @property
    def virtual_size(self) -> int:
        return len(self.data) + self.zero_fill

    @property
    def raw_size(self) -> int:
        """Number of meaningful bytes stored in the file (before padding)."""
        return 0 if self.uninitialized else len(self.data)


@dataclass(frozen=True)
class Fixup:
    """A patch request: ``symbol + addend`` must be encoded at
    ``sections[section_index].data[offset:]`` in a target-specific way.

    ``kind`` is opaque to the linker (except :data:`DIR64`) and forwarded to
    ``apply_fixup``.  Any object with these five attributes is accepted (duck
    typing), so a backend may use its own class.

    ``ain.backend.arm64.asm.Fixup`` deliberately keeps a different *positional*
    order (``offset, kind, symbol, addend, section_index`` -- an assembler knows
    its own section), so the fields are type-checked here: building one with the
    other's order puts a string where an int belongs, or an int where the kind
    belongs, and is rejected instead of producing a plausible-looking wrong
    fixup.
    """

    section_index: int
    offset: int
    kind: Any
    symbol: str
    addend: int = 0

    def __post_init__(self) -> None:
        order = "ain.backend.pe.Fixup(section_index, offset, kind, symbol, addend)"
        for name, value in (("section_index", self.section_index), ("offset", self.offset)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise LinkError(f"fixup {name} must be a non-negative int, got {value!r}; the field order is {order}")
        if isinstance(self.kind, int):  # bool is an int too
            raise LinkError(f"fixup kind must not be an int, got {self.kind!r}; the field order is {order}")
        if not isinstance(self.symbol, str) or not self.symbol:
            raise LinkError(f"fixup symbol must be a non-empty str, got {self.symbol!r}; the field order is {order}")
        if not isinstance(self.addend, int) or isinstance(self.addend, bool):
            raise LinkError(f"fixup addend must be an int, got {self.addend!r}; the field order is {order}")


FixupApplier = Callable[[bytearray, Any, int, int], None]


@dataclass
class LinkResult:
    """Everything :func:`link` decided, for tests, listings and map files."""

    image: bytes
    machine: int
    image_base: int
    entry_rva: int
    size_of_image: int
    size_of_headers: int
    characteristics: int
    dll_characteristics: int
    #: Names of the sections as laid out (caller sections, then ``.idata`` and ``.reloc``).
    section_names: list[str]
    #: RVA of each laid-out section (same indexing as ``section_names``).
    section_rvas: list[int]
    #: VirtualSize of each laid-out section.
    section_virtual_sizes: list[int]
    #: File offset of each section's raw data (0 for uninitialised sections).
    section_file_offsets: list[int]
    #: RVA of every symbol, including the synthesised ``__imp_*`` ones.
    symbol_rvas: dict[str, int]
    #: ``(dll, function) -> RVA of its IAT slot``.
    import_slots: dict[tuple[str, str], int] = field(default_factory=dict)
    import_dir_rva: int = 0
    import_dir_size: int = 0
    iat_rva: int = 0
    iat_size: int = 0
    reloc_rva: int = 0
    reloc_size: int = 0
    #: RVAs of the 64-bit pointers covered by base relocations (DIR64 fixups).
    relocation_sites: list[int] = field(default_factory=list)

    @property
    def entry_va(self) -> int:
        return self.image_base + self.entry_rva

    def symbol_va(self, name: str) -> int:
        return self.image_base + self.symbol_rvas[name]


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #


def _align_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def _is_pow2(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0


def _machine_id(machine: str | int) -> int:
    if isinstance(machine, int):
        if machine in (IMAGE_FILE_MACHINE_ARM64, IMAGE_FILE_MACHINE_AMD64):
            return machine
        raise LinkError(f"unsupported machine id 0x{machine:04X}")
    key = machine.strip().lower()
    if key not in MACHINES:
        raise LinkError(f"unsupported machine {machine!r}; expected one of {sorted(MACHINES)}")
    return MACHINES[key]


def _ascii(value: str, what: str) -> bytes:
    if not value:
        raise LinkError(f"{what} must not be empty")
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise LinkError(f"{what} {value!r} is not ASCII") from exc
    if b"\0" in raw:
        raise LinkError(f"{what} {value!r} contains NUL")
    return raw


def _section_name_bytes(name: str) -> bytes:
    raw = _ascii(name, "section name")
    if len(raw) > 8:
        raise LinkError(f"section name {name!r} is longer than 8 bytes (images have no string table)")
    return raw.ljust(8, b"\0")


def _dos_header_and_stub() -> bytes:
    total = _align_up(64 + len(_DOS_STUB), 16)  # 0x80
    header = struct.pack(
        _DOS_HEADER_FMT,
        b"MZ",  # e_magic
        total % 512,  # e_cblp   bytes on the last page
        (total + 511) // 512,  # e_cp     pages in file
        0,  # e_crlc   relocations
        4,  # e_cparhdr header size in paragraphs (64 bytes)
        0,  # e_minalloc
        0xFFFF,  # e_maxalloc
        0,  # e_ss
        0xB8,  # e_sp
        0,  # e_csum
        0,  # e_ip
        0,  # e_cs
        0x40,  # e_lfarlc relocation table offset
        0,  # e_ovno
        0, 0, 0, 0,  # e_res[4]
        0,  # e_oemid
        0,  # e_oeminfo
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0,  # e_res2[10]
        total,  # e_lfanew -> PE signature
    )
    return header + _DOS_STUB + b"\0" * (total - 64 - len(_DOS_STUB))


@dataclass
class _ImportLayout:
    data: bytearray
    slot_offsets: dict[tuple[str, str], int]  # (dll, func) -> offset of IAT slot within .idata
    dir_offset: int
    dir_size: int
    iat_offset: int
    iat_size: int


def _normalise_imports(imports: Mapping[str, Sequence[str]]) -> list[tuple[str, list[str]]]:
    result: list[tuple[str, list[str]]] = []
    seen_dlls: set[str] = set()
    for dll, functions in imports.items():
        _ascii(dll, "DLL name")
        if dll.lower() in seen_dlls:
            raise LinkError(f"DLL {dll!r} listed twice in imports")
        seen_dlls.add(dll.lower())
        ordered: list[str] = []
        for func in functions:
            _ascii(func, f"imported function name ({dll})")
            _ordinal_of(func)  # validate the "#<n>" spelling up front
            if func not in ordered:
                ordered.append(func)
        if not ordered:
            raise LinkError(
                f"DLL {dll!r} is listed in imports but no function is imported from it; "
                "an import descriptor whose tables hold only the terminator is never what a "
                "code generator means -- drop the entry instead"
            )
        result.append((dll, ordered))
    return result


def _ordinal_of(func: str) -> int | None:
    """``'#123'`` requests an import by ordinal; anything else is by name."""
    if func.startswith("#") and func[1:].isdigit():
        ordinal = int(func[1:])
        # Export ordinals are 1-based (the export directory's Base is normally 1),
        # so #0 can never resolve; 16 bits is all IMAGE_ORDINAL_FLAG64 leaves.
        if not 1 <= ordinal <= 0xFFFF:
            raise LinkError(f"ordinal {func!r} out of range (export ordinals run 1..65535)")
        return ordinal
    return None


def _build_idata(dlls: list[tuple[str, list[str]]], base_rva: int) -> _ImportLayout:
    """Build the ``.idata`` section contents for ``dlls`` placed at ``base_rva``."""
    dir_size = (len(dlls) + 1) * struct.calcsize(_IMPORT_DESCRIPTOR_FMT)
    ilt_offset = _align_up(dir_size, 8)
    thunks_size = sum((len(funcs) + 1) * 8 for _, funcs in dlls)
    iat_offset = ilt_offset + thunks_size
    names_offset = iat_offset + thunks_size

    buf = bytearray(names_offset)  # descriptors + ILT + IAT, zero-initialised

    # Hint/name table.
    hint_name_rva: dict[tuple[str, str], int] = {}
    for dll, funcs in dlls:
        for func in funcs:
            if _ordinal_of(func) is not None:
                continue
            if len(buf) & 1:
                buf.append(0)
            hint_name_rva[(dll, func)] = base_rva + len(buf)
            buf += struct.pack("<H", 0) + func.encode("ascii") + b"\0"

    # DLL name strings.
    dll_name_rva: dict[str, int] = {}
    for dll, _ in dlls:
        dll_name_rva[dll] = base_rva + len(buf)
        buf += dll.encode("ascii") + b"\0"

    # Descriptors, ILT and IAT.
    slot_offsets: dict[tuple[str, str], int] = {}
    ilt_pos = ilt_offset
    iat_pos = iat_offset
    for index, (dll, funcs) in enumerate(dlls):
        struct.pack_into(
            _IMPORT_DESCRIPTOR_FMT,
            buf,
            index * 20,
            base_rva + ilt_pos,  # OriginalFirstThunk -> ILT
            0,  # TimeDateStamp (0 = not bound)
            0,  # ForwarderChain
            dll_name_rva[dll],  # Name
            base_rva + iat_pos,  # FirstThunk -> IAT
        )
        for func in funcs:
            ordinal = _ordinal_of(func)
            if ordinal is not None:
                entry = (1 << 63) | ordinal
            else:
                entry = hint_name_rva[(dll, func)]
            struct.pack_into("<Q", buf, ilt_pos, entry)
            struct.pack_into("<Q", buf, iat_pos, entry)
            slot_offsets[(dll, func)] = iat_pos
            ilt_pos += 8
            iat_pos += 8
        ilt_pos += 8  # NULL terminator (already zero)
        iat_pos += 8
    # The trailing all-zero descriptor is already present (buffer was zeroed).

    return _ImportLayout(buf, slot_offsets, 0, dir_size, iat_offset, thunks_size)


def _build_reloc(site_rvas: Sequence[int]) -> bytearray:
    """Base relocation blocks (IMAGE_BASE_RELOCATION + u16 entries) for DIR64 sites."""
    pages: dict[int, list[int]] = {}
    for rva in sorted(site_rvas):
        pages.setdefault(rva & ~0xFFF, []).append(rva & 0xFFF)
    buf = bytearray()
    for page_rva, offsets in sorted(pages.items()):
        entries = [(IMAGE_REL_BASED_DIR64 << 12) | offset for offset in offsets]
        if len(entries) & 1:
            entries.append(IMAGE_REL_BASED_ABSOLUTE << 12)  # keep every block 4-byte aligned
        buf += struct.pack("<II", page_rva, 8 + 2 * len(entries))
        buf += struct.pack("<%dH" % len(entries), *entries)
    return buf


# --------------------------------------------------------------------------- #
# Linking                                                                     #
# --------------------------------------------------------------------------- #


def link(
    *,
    machine: str | int,
    sections: Sequence[Section],
    symbols: Mapping[str, tuple[int, int]],
    imports: Mapping[str, Sequence[str]],
    entry_symbol: str,
    fixups: Sequence[Any] = (),
    apply_fixup: FixupApplier | None = None,
    image_base: int = DEFAULT_IMAGE_BASE,
    subsystem: int = IMAGE_SUBSYSTEM_WINDOWS_CUI,
    stack_reserve: int = DEFAULT_STACK_RESERVE,
    stack_commit: int = DEFAULT_STACK_COMMIT,
    heap_reserve: int = DEFAULT_HEAP_RESERVE,
    heap_commit: int = DEFAULT_HEAP_COMMIT,
    timestamp: int = 0,
    characteristics: int | None = None,
    dll_characteristics: int | None = None,
    linker_version: tuple[int, int] = (0, 1),
    data_directories: Mapping[int, tuple[str, int]] = {},
) -> LinkResult:
    """Lay out and emit a PE32+ image; see the module docstring for the layout.

    ``data_directories`` maps an ``IMAGE_DIRECTORY_ENTRY_*`` index to
    ``(symbol, size)``: the directory is filled with ``RVA(symbol)`` and
    ``size``, after layout, once the symbol's address is known.  This is how a
    backend points directory 3 (EXCEPTION) at its ``.pdata`` RUNTIME_FUNCTION
    table -- required on Windows ARM64, where a frame without an unwind record
    stops RtlVirtualUnwind and therefore every exception, debugger stack walk
    and crash dump -- and later directories 9 (TLS) and 10 (LOAD_CONFIG).  The
    ``.pdata`` table must be sorted by BeginAddress and the ``size`` a whole
    number of records; the linker checks only that the range stays inside the
    symbol's section.  Directories 1, 5 and 12 belong to the linker and are
    rejected.

    Returns a :class:`LinkResult` whose ``image`` holds the file bytes.
    """
    machine_id = _machine_id(machine)
    file_alignment = FILE_ALIGNMENT
    section_alignment = SECTION_ALIGNMENT

    if image_base <= 0 or image_base % 0x10000:
        raise LinkError(f"image_base 0x{image_base:X} must be a positive multiple of 64 KiB")
    if image_base + (1 << 32) > (1 << 64):
        raise LinkError("image_base too large for a 64-bit address space")
    if not 0 <= subsystem <= 0xFFFF:
        raise LinkError("subsystem out of range")
    # Header fields have fixed widths; check them here so an out-of-range value is a
    # LinkError naming the field, not a struct.error from the pack at the very end.
    for _name, _value in (
        ("stack_reserve", stack_reserve), ("stack_commit", stack_commit),
        ("heap_reserve", heap_reserve), ("heap_commit", heap_commit),
    ):
        if not isinstance(_value, int) or isinstance(_value, bool) or not 0 <= _value < (1 << 64):
            raise LinkError(f"{_name}={_value!r} does not fit the 64-bit header field")
    if not isinstance(timestamp, int) or isinstance(timestamp, bool):
        raise LinkError(f"timestamp={timestamp!r} must be an int")
    if stack_commit > stack_reserve or heap_commit > heap_reserve:
        raise LinkError("commit size must not exceed reserve size")

    # ---- validate caller sections ---------------------------------------
    user_sections = list(sections)
    seen_names: set[str] = set()
    for index, sec in enumerate(user_sections):
        if not isinstance(sec, Section):
            raise LinkError(f"sections[{index}] is not a Section")
        _section_name_bytes(sec.name)
        if sec.name in seen_names:
            raise LinkError(f"duplicate section name {sec.name!r}")
        seen_names.add(sec.name)
        if sec.name in (".idata", ".reloc"):
            raise LinkError(f"{sec.name!r} is synthesised by the linker; pick another name")
        if not _is_pow2(sec.align) or sec.align > section_alignment:
            raise LinkError(f"section {sec.name!r}: align must be a power of two <= 0x{section_alignment:X}")
        if sec.zero_fill < 0:
            raise LinkError(f"section {sec.name!r}: zero_fill must be >= 0")
        if sec.virtual_size == 0:
            raise LinkError(f"section {sec.name!r} is empty (the loader rejects zero-size sections)")
        if sec.uninitialized and any(sec.data):
            raise LinkError(f"section {sec.name!r} is uninitialized but its data is not all zero")
        if not 0 <= sec.characteristics <= 0xFFFFFFFF:
            raise LinkError(f"section {sec.name!r}: characteristics out of range")

    # ---- imports and fixup partition -------------------------------------
    dlls = _normalise_imports(imports)
    has_idata = bool(dlls)

    fixup_list = list(fixups)
    dir64_fixups = [fx for fx in fixup_list if fx.kind == DIR64]
    other_fixups = [fx for fx in fixup_list if fx.kind != DIR64]
    has_reloc = bool(dir64_fixups)
    if other_fixups and apply_fixup is None:
        raise LinkError("fixups given but no apply_fixup callable")

    # ---- header flags ------------------------------------------------------
    if characteristics is None:
        characteristics = default_characteristics(machine_id)
        if has_reloc:
            characteristics &= ~IMAGE_FILE_RELOCS_STRIPPED
    if dll_characteristics is None:
        dll_characteristics = default_dll_characteristics(machine_id)
    if not 0 <= characteristics <= 0xFFFF or not 0 <= dll_characteristics <= 0xFFFF:
        raise LinkError("characteristics / dll_characteristics out of range")
    if has_reloc and characteristics & IMAGE_FILE_RELOCS_STRIPPED:
        raise LinkError("DIR64 fixups produce base relocations; RELOCS_STRIPPED must not be set")
    if machine_id == IMAGE_FILE_MACHINE_ARM64 and (
        characteristics & IMAGE_FILE_RELOCS_STRIPPED or not dll_characteristics & IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE
    ):
        raise LinkError(
            "Windows on ARM64 only loads relocatable images: RELOCS_STRIPPED must be clear and DYNAMIC_BASE set "
            f"(characteristics=0x{characteristics:04X}, dll_characteristics=0x{dll_characteristics:04X})"
        )

    # ---- header sizes and RVAs -------------------------------------------
    total_sections = len(user_sections) + (1 if has_idata else 0) + (1 if has_reloc else 0)
    if len(user_sections) == 0:
        raise LinkError("no sections")
    if total_sections > 96:
        raise LinkError("too many sections (max 96)")
    dos = _dos_header_and_stub()
    headers_raw_size = len(dos) + 4 + struct.calcsize(_FILE_HEADER_FMT) + SIZE_OF_OPTIONAL_HEADER64 + SIZE_OF_SECTION_HEADER * total_sections
    size_of_headers = _align_up(headers_raw_size, file_alignment)

    names: list[str] = [sec.name for sec in user_sections]
    rvas: list[int] = []
    vsizes: list[int] = []
    chars: list[int] = []
    raw_blobs: list[bytearray] = []  # private copies (fixups patch these)
    uninit_flags: list[bool] = []

    rva = _align_up(size_of_headers, section_alignment)
    for sec in user_sections:
        rvas.append(rva)
        vsizes.append(sec.virtual_size)
        chars.append(sec.characteristics)
        raw_blobs.append(bytearray() if sec.uninitialized else bytearray(sec.data))
        uninit_flags.append(sec.uninitialized)
        rva += _align_up(sec.virtual_size, section_alignment)

    import_layout: _ImportLayout | None = None
    idata_index = len(user_sections)
    if has_idata:
        import_layout = _build_idata(dlls, rva)
        names.append(".idata")
        rvas.append(rva)
        vsizes.append(len(import_layout.data))
        chars.append(IDATA)
        raw_blobs.append(import_layout.data)
        uninit_flags.append(False)
        rva += _align_up(len(import_layout.data), section_alignment)
    reloc_index = len(names)  # filled in after the fixups are known
    reloc_rva = rva if has_reloc else 0

    # ---- symbols ---------------------------------------------------------
    symbol_rvas: dict[str, int] = {}
    for name, location in symbols.items():
        if not isinstance(name, str) or not name:
            raise LinkError(f"invalid symbol name {name!r}")
        try:
            sec_index, offset = location
        except (TypeError, ValueError) as exc:
            raise LinkError(f"symbol {name!r}: expected (section_index, offset)") from exc
        if not 0 <= sec_index < len(user_sections):
            raise LinkError(f"symbol {name!r}: section index {sec_index} out of range")
        if not 0 <= offset <= vsizes[sec_index]:
            raise LinkError(f"symbol {name!r}: offset {offset} outside section {names[sec_index]!r} (size {vsizes[sec_index]})")
        if name.startswith(IMPORT_SYMBOL_PREFIX) and has_idata:
            raise LinkError(f"symbol {name!r}: the {IMPORT_SYMBOL_PREFIX!r} prefix is reserved for imports")
        symbol_rvas[name] = rvas[sec_index] + offset

    import_slots: dict[tuple[str, str], int] = {}
    if import_layout is not None:
        for (dll, func), slot_offset in import_layout.slot_offsets.items():
            imp_name = IMPORT_SYMBOL_PREFIX + func
            slot_rva = rvas[idata_index] + slot_offset
            if imp_name in symbol_rvas:
                raise LinkError(f"function {func!r} is imported from more than one DLL; {imp_name!r} would be ambiguous")
            symbol_rvas[imp_name] = slot_rva
            import_slots[(dll, func)] = slot_rva

    # ---- entry point -----------------------------------------------------
    if entry_symbol not in symbol_rvas:
        raise LinkError(f"entry symbol {entry_symbol!r} is not defined")
    if entry_symbol not in symbols:
        raise LinkError("entry symbol cannot be an import slot")
    entry_sec, _ = symbols[entry_symbol]
    if not chars[entry_sec] & IMAGE_SCN_MEM_EXECUTE:
        raise LinkError(f"entry symbol {entry_symbol!r} is in non-executable section {names[entry_sec]!r}")
    entry_rva = symbol_rvas[entry_symbol]
    if entry_rva == 0:
        raise LinkError("entry point RVA must not be 0")

    # ---- fixups ----------------------------------------------------------
    undefined: list[str] = []
    for fx in fixup_list:
        if fx.symbol not in symbol_rvas and fx.symbol not in undefined:
            undefined.append(fx.symbol)
    if undefined:
        raise LinkError("undefined symbol(s): " + ", ".join(repr(s) for s in undefined))

    def _locate(fx: Any, width: int) -> tuple[bytearray, int, int]:
        sec_index = fx.section_index
        if not 0 <= sec_index < len(user_sections):
            raise LinkError(f"fixup for {fx.symbol!r}: section index {sec_index} out of range")
        if uninit_flags[sec_index]:
            raise LinkError(f"fixup for {fx.symbol!r}: cannot patch uninitialized section {names[sec_index]!r}")
        blob = raw_blobs[sec_index]
        if not 0 <= fx.offset <= len(blob) - width:
            raise LinkError(f"fixup for {fx.symbol!r}: offset {fx.offset} outside section {names[sec_index]!r} data ({len(blob)} bytes)")
        place_rva = rvas[sec_index] + fx.offset
        target_rva = symbol_rvas[fx.symbol] + fx.addend
        return blob, place_rva, target_rva

    for fx in other_fixups:
        blob, place_rva, target_rva = _locate(fx, 1)
        before = len(blob)
        assert apply_fixup is not None
        try:
            apply_fixup(blob, fx, place_rva, target_rva)
        except LinkError:
            raise
        except ValueError as exc:
            raise FixupError(
                f"fixup in {names[fx.section_index]!r}+0x{fx.offset:X} (RVA 0x{place_rva:X}) "
                f"-> {fx.symbol!r} (RVA 0x{target_rva:X}), kind {fx.kind!r}: {exc}"
            ) from exc
        if len(blob) != before:
            raise LinkError(f"apply_fixup changed the size of section {names[fx.section_index]!r}")

    relocation_sites: list[int] = []
    for fx in dir64_fixups:
        blob, place_rva, target_rva = _locate(fx, 8)
        if not 0 <= target_rva < (1 << 32):
            raise LinkError(f"DIR64 fixup for {fx.symbol!r}: target RVA 0x{target_rva:X} out of range")
        if place_rva in relocation_sites:
            raise LinkError(f"two DIR64 fixups at RVA 0x{place_rva:X}")
        struct.pack_into("<Q", blob, fx.offset, (image_base + target_rva) & 0xFFFFFFFFFFFFFFFF)
        relocation_sites.append(place_rva)

    reloc_data = bytearray()
    if has_reloc:
        reloc_data = _build_reloc(relocation_sites)
        names.append(".reloc")
        rvas.append(reloc_rva)
        vsizes.append(len(reloc_data))
        chars.append(RELOC)
        raw_blobs.append(reloc_data)
        uninit_flags.append(False)
        rva += _align_up(len(reloc_data), section_alignment)
    size_of_image = rva
    assert len(names) == total_sections

    # ---- file layout -----------------------------------------------------
    file_offsets: list[int] = []
    raw_sizes: list[int] = []
    file_pos = size_of_headers
    for blob, uninit in zip(raw_blobs, uninit_flags):
        if uninit or not blob:
            file_offsets.append(0)
            raw_sizes.append(0)
        else:
            file_offsets.append(file_pos)
            padded = _align_up(len(blob), file_alignment)
            raw_sizes.append(padded)
            file_pos += padded

    size_of_code = 0
    size_of_initialized = 0
    size_of_uninitialized = 0
    base_of_code = 0
    for index in range(total_sections):
        flags = chars[index]
        if flags & IMAGE_SCN_CNT_CODE:
            size_of_code += raw_sizes[index]
            if base_of_code == 0:
                base_of_code = rvas[index]
        if flags & IMAGE_SCN_CNT_INITIALIZED_DATA:
            size_of_initialized += raw_sizes[index]
        if flags & IMAGE_SCN_CNT_UNINITIALIZED_DATA:
            size_of_uninitialized += _align_up(vsizes[index], file_alignment)
        elif vsizes[index] > raw_sizes[index]:
            size_of_uninitialized += _align_up(vsizes[index] - raw_sizes[index], file_alignment)

    # ---- headers ---------------------------------------------------------
    file_header = struct.pack(
        _FILE_HEADER_FMT,
        machine_id,
        total_sections,
        timestamp & 0xFFFFFFFF,
        0,  # PointerToSymbolTable
        0,  # NumberOfSymbols
        SIZE_OF_OPTIONAL_HEADER64,
        characteristics,
    )

    directories = [(0, 0)] * NUMBER_OF_DIRECTORY_ENTRIES
    import_dir_rva = import_dir_size = iat_rva = iat_size = 0
    if import_layout is not None:
        import_dir_rva = rvas[idata_index] + import_layout.dir_offset
        import_dir_size = import_layout.dir_size
        iat_rva = rvas[idata_index] + import_layout.iat_offset
        iat_size = import_layout.iat_size
        directories[IMAGE_DIRECTORY_ENTRY_IMPORT] = (import_dir_rva, import_dir_size)
        directories[IMAGE_DIRECTORY_ENTRY_IAT] = (iat_rva, iat_size)
    reloc_size = len(reloc_data)
    if has_reloc:
        directories[IMAGE_DIRECTORY_ENTRY_BASERELOC] = (rvas[reloc_index], reloc_size)

    for index, entry in data_directories.items():
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < NUMBER_OF_DIRECTORY_ENTRIES:
            raise LinkError(f"data directory index {index!r} out of range 0..{NUMBER_OF_DIRECTORY_ENTRIES - 1}")
        if index in LINKER_OWNED_DIRECTORIES:
            raise LinkError(
                f"data directory {index} is filled in by the linker "
                "(1 = IMPORT, 5 = BASERELOC, 12 = IAT); it cannot be set by hand"
            )
        try:
            dir_symbol, dir_size = entry
        except (TypeError, ValueError) as exc:
            raise LinkError(f"data directory {index}: expected (symbol, size), got {entry!r}") from exc
        if dir_symbol not in symbols:
            raise LinkError(f"data directory {index}: {dir_symbol!r} is not a symbol defined in a caller section")
        if not isinstance(dir_size, int) or isinstance(dir_size, bool) or not 0 <= dir_size < (1 << 32):
            raise LinkError(f"data directory {index}: size {dir_size!r} does not fit the 32-bit header field")
        dir_sec, dir_off = symbols[dir_symbol]
        if dir_off + dir_size > vsizes[dir_sec]:
            raise LinkError(
                f"data directory {index}: {dir_symbol!r}+{dir_size} runs past the end of section "
                f"{names[dir_sec]!r} (VirtualSize {vsizes[dir_sec]})"
            )
        directories[index] = (symbol_rvas[dir_symbol], dir_size)

    optional_header = struct.pack(
        _OPTIONAL_HEADER64_FMT,
        IMAGE_NT_OPTIONAL_HDR64_MAGIC,
        linker_version[0] & 0xFF,
        linker_version[1] & 0xFF,
        size_of_code,
        size_of_initialized,
        size_of_uninitialized,
        entry_rva,
        base_of_code,
        image_base,
        section_alignment,
        file_alignment,
        6, 0,  # MajorOperatingSystemVersion, Minor
        0, 0,  # MajorImageVersion, Minor
        6, 0,  # MajorSubsystemVersion, Minor
        0,  # Win32VersionValue
        size_of_image,
        size_of_headers,
        0,  # CheckSum
        subsystem,
        dll_characteristics,
        stack_reserve,
        stack_commit,
        heap_reserve,
        heap_commit,
        0,  # LoaderFlags
        NUMBER_OF_DIRECTORY_ENTRIES,
    ) + b"".join(struct.pack(_DATA_DIRECTORY_FMT, va, size) for va, size in directories)
    assert len(optional_header) == SIZE_OF_OPTIONAL_HEADER64

    section_headers = b"".join(
        struct.pack(
            _SECTION_HEADER_FMT,
            _section_name_bytes(names[index]),
            vsizes[index],
            rvas[index],
            raw_sizes[index],
            file_offsets[index],
            0, 0, 0, 0,  # relocations / line numbers
            chars[index],
        )
        for index in range(total_sections)
    )

    out = bytearray()
    out += dos
    out += b"PE\0\0"
    out += file_header
    out += optional_header
    out += section_headers
    assert len(out) == headers_raw_size
    out += b"\0" * (size_of_headers - len(out))
    for index in range(total_sections):
        if raw_sizes[index]:
            assert len(out) == file_offsets[index]
            out += raw_blobs[index]
            out += b"\0" * (raw_sizes[index] - len(raw_blobs[index]))
    assert len(out) == file_pos

    return LinkResult(
        image=bytes(out),
        machine=machine_id,
        image_base=image_base,
        entry_rva=entry_rva,
        size_of_image=size_of_image,
        size_of_headers=size_of_headers,
        characteristics=characteristics,
        dll_characteristics=dll_characteristics,
        section_names=names,
        section_rvas=rvas,
        section_virtual_sizes=vsizes,
        section_file_offsets=file_offsets,
        symbol_rvas=symbol_rvas,
        import_slots=import_slots,
        import_dir_rva=import_dir_rva,
        import_dir_size=import_dir_size,
        iat_rva=iat_rva,
        iat_size=iat_size,
        reloc_rva=rvas[reloc_index] if has_reloc else 0,
        reloc_size=reloc_size,
        relocation_sites=relocation_sites,
    )


def link_pe(
    *,
    machine: str | int,
    sections: Sequence[Section],
    symbols: Mapping[str, tuple[int, int]],
    imports: Mapping[str, Sequence[str]],
    entry_symbol: str,
    fixups: Sequence[Any] = (),
    apply_fixup: FixupApplier | None = None,
    image_base: int = DEFAULT_IMAGE_BASE,
    subsystem: int = IMAGE_SUBSYSTEM_WINDOWS_CUI,
    stack_reserve: int = DEFAULT_STACK_RESERVE,
    stack_commit: int = DEFAULT_STACK_COMMIT,
    **extra: Any,
) -> bytes:
    """Link a PE32+ executable and return the file bytes.

    ``machine``      ``'arm64'`` (0xAA64) or ``'x64'`` (0x8664).
    ``sections``     caller sections in the order they should appear.
    ``symbols``      ``name -> (section_index, offset)``.
    ``imports``      ``dll_name -> [function, ...]``; defines ``__imp_<function>``.
    ``entry_symbol`` symbol whose RVA becomes AddressOfEntryPoint.
    ``fixups``       objects with ``section_index, offset, kind, symbol, addend``.
    ``apply_fixup``  ``(section_bytes, fixup, place_rva, target_rva) -> None``.
    Extra keyword arguments (``data_directories``, ``characteristics``,
    ``timestamp``, ...) are passed through to :func:`link`.
    """
    return link(
        machine=machine,
        sections=sections,
        symbols=symbols,
        imports=imports,
        entry_symbol=entry_symbol,
        fixups=fixups,
        apply_fixup=apply_fixup,
        image_base=image_base,
        subsystem=subsystem,
        stack_reserve=stack_reserve,
        stack_commit=stack_commit,
        **extra,
    ).image
