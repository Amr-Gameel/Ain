"""Differential test: the stage-1 PE writer (written in عين-٠) against the stage-0 one.

``مترجم/أدوات/اعمل_صورة.عين`` builds PE32+ images with ``مترجم/ملف_تنفيذي.عين``
and writes them to a path given on the command line::

    اعمل_صورة.exe ثابتة out.exe    a small, fully determined image
    اعمل_صورة.exe أهلا   hello.exe  a hello-world program that really runs

This module builds the *same* images from the *same* inputs with the stage-0
writer (:func:`ain.backend.pe.link_pe`, fixups applied by the real
:func:`ain.backend.arm64.asm.apply_fixup`) and asserts the two files are
**byte-identical**.  A PE image has no slack: every header field, every RVA,
every file offset, the synthesised ``.idata`` and ``.reloc``, and every patched
instruction word has to agree exactly, so a single differing byte is a bug on
one side or the other.

The ``ثابتة`` image is the wide one -- four caller sections (``.text`` with
known instruction words, ``.rdata`` with a string, ``.data`` with a counter and
a relocated pointer, ``.pdata`` reached through data directory 3), imports by
name *and* by ordinal from two DLLs, PAGE21/LO12_LDR_8 fixups through the
backend callback, and one ``DIR64`` fixup, which forces a ``.reloc`` section.
The ``أهلا`` image is the proof that the bytes mean something: it reads the
address of its message out of a ``DIR64`` slot in ``.data``, so it cannot print
anything at all unless the base relocation the writer emitted is correct, and
Windows 11 on arm64 will not even load it unless RELOCS_STRIPPED is clear and
DYNAMIC_BASE is set (Part 6 §5.1).

Both images are also run through ``tests/pe_inspect.py``, an independent PE
parser and validator written without reference to either writer; zero errors and
zero warnings are asserted.

Building the tool needs stage 0; *running* the hello image needs a Windows arm64
host, so elsewhere the images are still built, compared and validated, and only
the run assertions are skipped.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
# Both spellings of the run (``unittest discover -s tests`` and
# ``python -m unittest tests.test_stage1_pe``) must find the sibling helpers.
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import pe_inspect  # noqa: E402  (independent PE parser, never imports pe.py)
from ain import driver  # noqa: E402
from ain.backend import pe  # noqa: E402
from ain.backend.arm64.asm import apply_fixup  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اعمل_صورة.عين")
WRITER = os.path.join(STAGE1, "ملف_تنفيذي.عين")
TIMEOUT = 60.0

#: The message both images carry, and what ``أهلا.exe`` must print.
MESSAGE = "أهلا يا دنيا\n".encode("utf-8")

# --------------------------------------------------------------------------- #
# The instruction words the tool emits (hand-assembled, arm64)                 #
# --------------------------------------------------------------------------- #

STP16 = 0xA9BF7BFD  # stp x29, x30, [sp, #-16]!
STP32 = 0xA9BE7BFD  # stp x29, x30, [sp, #-32]!
MOV_FP = 0x910003FD  # mov x29, sp
MOVZ_W0 = 0x52800000  # mov w0, #0
MOVN_W0 = 0x12800140  # mov w0, #-11   (STD_OUTPUT_HANDLE)
ADRP_X16 = 0x90000010  # adrp x16, …
LDR_X16 = 0xF9400210  # ldr x16, [x16, :lo12:…]
BLR_X16 = 0xD63F0200  # blr x16
BRK = 0xD4200000  # brk #0
NOP = 0xD503201F  # nop
ADRP_X1 = 0x90000001  # adrp x1, …
LDR_X1 = 0xF9400021  # ldr x1, [x1, :lo12:…]
MOV_W2 = 0x528002E2  # mov w2, #23    (len(MESSAGE))
ADD_X3 = 0x910043E3  # add x3, sp, #16
MOV_X4 = 0xD2800004  # mov x4, #0

#: ``.pdata``: one RUNTIME_FUNCTION, BeginAddress = the ``.text`` RVA under this
#: layout.  Data directory 3 points at it.  It is here to exercise the caller
#: directory path, not to be unwound through -- nothing ever unwinds this image.
PDATA_BEGIN = 0x1000
PDATA_UNWIND = 0x00000011


def code(*words: int) -> bytearray:
    out = bytearray()
    for word in words:
        out += word.to_bytes(4, "little")
    return out


def link_fixed() -> bytes:
    """The stage-0 writer's ``ثابتة`` image, from exactly the tool's inputs."""
    sections = [
        pe.Section(".text", code(STP16, MOV_FP, MOVZ_W0, ADRP_X16, LDR_X16, BLR_X16, BRK, NOP), pe.TEXT, align=4),
        pe.Section(".rdata", bytearray(MESSAGE), pe.RDATA, align=1),
        pe.Section(".data", bytearray(16), pe.DATA, align=8),
        pe.Section(".pdata", code(PDATA_BEGIN, PDATA_UNWIND), pe.RDATA, align=4),
    ]
    symbols = {
        "_start": (0, 0),
        "msg": (1, 0),
        "counter": (2, 0),
        "msg_ptr": (2, 8),
        "unwind_table": (3, 0),
    }
    imports = {
        "kernel32.dll": ["GetStdHandle", "WriteFile", "ExitProcess"],
        "advapi32.dll": ["#1"],  # import by ordinal: no hint/name entry
    }
    fixups = [
        pe.Fixup(0, 0x0C, "PAGE21", "__imp_ExitProcess"),
        pe.Fixup(0, 0x10, "LO12_LDR_8", "__imp_ExitProcess"),
        pe.Fixup(2, 0x08, pe.DIR64, "msg"),
    ]
    return pe.link_pe(
        machine="arm64",
        sections=sections,
        symbols=symbols,
        imports=imports,
        entry_symbol="_start",
        fixups=fixups,
        apply_fixup=apply_fixup,
        data_directories={pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION: ("unwind_table", 8)},
    )


def link_hello() -> bytes:
    """The stage-0 writer's ``أهلا`` image, from exactly the tool's inputs."""
    text = code(
        STP32, MOV_FP, MOVN_W0,
        ADRP_X16, LDR_X16, BLR_X16,          # x0 = GetStdHandle(-11)
        ADRP_X1, LDR_X1,                     # x1 = *msg_ptr  (relocated at load)
        MOV_W2, ADD_X3, MOV_X4,
        ADRP_X16, LDR_X16, BLR_X16,          # WriteFile(...)
        MOVZ_W0,
        ADRP_X16, LDR_X16, BLR_X16,          # ExitProcess(0)
        BRK,
    )
    sections = [
        pe.Section(".text", text, pe.TEXT, align=4),
        pe.Section(".rdata", bytearray(MESSAGE), pe.RDATA, align=1),
        pe.Section(".data", bytearray(16), pe.DATA, align=8),
    ]
    symbols = {"_start": (0, 0), "msg": (1, 0), "counter": (2, 0), "msg_ptr": (2, 8)}
    imports = {"kernel32.dll": ["GetStdHandle", "WriteFile", "ExitProcess"]}
    fixups = [
        pe.Fixup(0, 0x0C, "PAGE21", "__imp_GetStdHandle"),
        pe.Fixup(0, 0x10, "LO12_LDR_8", "__imp_GetStdHandle"),
        pe.Fixup(0, 0x18, "PAGE21", "msg_ptr"),
        pe.Fixup(0, 0x1C, "LO12_LDR_8", "msg_ptr"),
        pe.Fixup(0, 0x2C, "PAGE21", "__imp_WriteFile"),
        pe.Fixup(0, 0x30, "LO12_LDR_8", "__imp_WriteFile"),
        pe.Fixup(0, 0x3C, "PAGE21", "__imp_ExitProcess"),
        pe.Fixup(0, 0x40, "LO12_LDR_8", "__imp_ExitProcess"),
        pe.Fixup(2, 0x08, pe.DIR64, "msg"),
    ]
    return pe.link_pe(
        machine="arm64",
        sections=sections,
        symbols=symbols,
        imports=imports,
        entry_symbol="_start",
        fixups=fixups,
        apply_fixup=apply_fixup,
    )


#: ``أقسام``: the paths ``ثابتة`` never reaches -- x64 defaults, a ``.bss``
#: with no file bytes at all, a ``.data`` with a zero-filled tail, and an image
#: with neither ``.idata`` nor ``.reloc``.
DATA_ZERO_FILL = 0x1000
TAIL_OFFSET = 0x808
BSS_SLOT_OFFSET = 0x1008
BSS_SIZE = 0x1010
MARKER = 0x1122334455667788


def link_sections() -> bytes:
    """The stage-0 writer's ``أقسام`` image, from exactly the tool's inputs."""
    text = bytearray(b"\x48\x31\xC0\xC3") + bytearray(b"\xCC" * 12)
    sections = [
        pe.Section(".text", text, pe.TEXT, align=16),
        pe.Section(".data", bytearray(MARKER.to_bytes(8, "little")), pe.DATA, align=8, zero_fill=DATA_ZERO_FILL),
        pe.Section(".bss", bytearray(BSS_SIZE), pe.BSS, align=8, uninitialized=True),
    ]
    symbols = {"_start": (0, 0), "marker": (1, 0), "tail": (1, TAIL_OFFSET), "slot": (2, BSS_SLOT_OFFSET)}
    return pe.link_pe(
        machine="x64",
        sections=sections,
        symbols=symbols,
        imports={},
        entry_symbol="_start",
    )


def first_difference(expected: bytes, got: bytes) -> str:
    """A readable report of where the two images stop agreeing."""
    if len(expected) != len(got):
        head = f"الحجم مختلف: المرحلة صفر {len(expected)} بايت، المرحلة ١ {len(got)} بايت\n"
    else:
        head = ""
    limit = min(len(expected), len(got))
    diffs = [i for i in range(limit) if expected[i] != got[i]]
    if not diffs:
        return head or "مفيش فرق في البايتات المشتركة"
    lines = [head + f"عدد البايتات المختلفة: {len(diffs)}"]
    for offset in diffs[:16]:
        lines.append(f"  0x{offset:04X}: المرحلة صفر 0x{expected[offset]:02X} != المرحلة ١ 0x{got[offset]:02X}")
    if len(diffs) > 16:
        lines.append(f"  … و{len(diffs) - 16} كمان")
    return "\n".join(lines)


class Stage1PE(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _dir: str | None = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(WRITER):
            raise unittest.SkipTest(f"مفيش {WRITER}")
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest(f"مفيش {TOOL}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-pe-")
        cls._dir = cls._tmp.name
        exe = os.path.join(cls._dir, "اعمل_صورة.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        import io

        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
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

    def emit(self, kind: str, name: str) -> str:
        """Run the stage-1 tool and return the path of the image it wrote."""
        assert self._exe and self._dir
        if not can_run():
            self.skipTest("تشغيل ملف PE محتاج ويندوز على arm64")
        out = os.path.join(self._dir, name)
        completed = subprocess.run(
            [self._exe, kind, out], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            completed.returncode,
            0,
            f"اعمل_صورة {kind}: {completed.stderr.decode('utf-8', 'replace')[:800]}",
        )
        self.assertEqual(completed.stderr, b"", f"اعمل_صورة {kind} كتبت على مجرى الأخطاء")
        self.assertTrue(os.path.isfile(out), f"اعمل_صورة {kind} مكتبتش الملف")
        return out

    @staticmethod
    def read_image(path: str) -> bytes:
        with open(path, "rb") as handle:
            return handle.read()

    def assert_identical(self, expected: bytes, path: str, what: str) -> bytes:
        got = self.read_image(path)
        self.assertEqual(
            got, expected, f"{what}: الصورتين مش متطابقتين\n{first_difference(expected, got)}"
        )
        return got

    def assert_clean(
        self, data: bytes, what: str, allowed_warnings: "tuple[str, ...]" = ()
    ) -> "pe_inspect.PEImage":
        """Parse with the independent validator and demand a clean report.

        ``allowed_warnings`` is for warnings that are a property of the *program*
        rather than of the writer -- there is exactly one, and it is spelled out
        at its only use.
        """
        image = pe_inspect.parse_pe(data)
        report = pe_inspect.validate_pe(image)
        self.assertEqual(report.errors, [], f"{what}: {pe_inspect.dump(image, report)}")
        self.assertEqual(
            [w for w in report.warnings if w not in allowed_warnings],
            [],
            f"{what}: {pe_inspect.dump(image, report)}",
        )
        return image

    # -- tests ------------------------------------------------------------- #

    def test_tool_builds(self) -> None:
        """The stage-1 PE writer and its tool still compile with stage 0."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_fixed_image_is_byte_identical(self) -> None:
        """The wide image: four sections, two DLLs, an ordinal import, a DIR64 fixup."""
        path = self.emit("ثابتة", "ثابتة.exe")
        self.assert_identical(link_fixed(), path, "الصورة الثابتة")

    def test_hello_image_is_byte_identical(self) -> None:
        path = self.emit("أهلا", "أهلا.exe")
        self.assert_identical(link_hello(), path, "صورة أهلا")

    def test_sections_image_is_byte_identical(self) -> None:
        """x64 defaults, an uninitialised ``.bss``, a zero-filled ``.data`` tail,
        and an image with neither ``.idata`` nor ``.reloc``."""
        path = self.emit("أقسام", "أقسام.exe")
        self.assert_identical(link_sections(), path, "صورة الأقسام")

    def test_sections_image_validates(self) -> None:
        path = self.emit("أقسام", "أقسام-فحص.exe")
        # This program imports nothing on purpose -- that is what makes it the
        # test of the no-``.idata`` path.  The validator's note about it is about
        # the program, not about the writer, so it is the one allowed warning.
        image = self.assert_clean(
            self.read_image(path),
            "صورة الأقسام",
            allowed_warnings=("executable has no import table",),
        )
        self.assertEqual([s.name for s in image.sections], [".text", ".data", ".bss"])
        self.assertEqual(image.file_header.machine, pe.IMAGE_FILE_MACHINE_AMD64)
        # x64 with no DIR64 fixups: a fixed base, no .reloc, RELOCS_STRIPPED set.
        self.assertTrue(image.file_header.characteristics & pe.IMAGE_FILE_RELOCS_STRIPPED)
        self.assertEqual(image.optional.directory(pe.IMAGE_DIRECTORY_ENTRY_BASERELOC), (0, 0))
        self.assertEqual(image.optional.directory(pe.IMAGE_DIRECTORY_ENTRY_IMPORT), (0, 0))
        self.assertEqual(image.optional.directory(pe.IMAGE_DIRECTORY_ENTRY_IAT), (0, 0))
        bss = next(s for s in image.sections if s.name == ".bss")
        self.assertEqual((bss.size_of_raw_data, bss.pointer_to_raw_data), (0, 0))
        self.assertEqual(bss.virtual_size, BSS_SIZE)
        data = next(s for s in image.sections if s.name == ".data")
        self.assertGreater(data.virtual_size, data.size_of_raw_data)
        self.assertEqual(data.virtual_size, 8 + DATA_ZERO_FILL)
        self.assertGreater(image.optional.size_of_uninitialized_data, 0)

    def test_fixed_image_validates(self) -> None:
        """The independent parser accepts the image with no errors and no warnings."""
        path = self.emit("ثابتة", "ثابتة-فحص.exe")
        image = self.assert_clean(self.read_image(path), "الصورة الثابتة")
        names = [section.name for section in image.sections]
        self.assertEqual(names, [".text", ".rdata", ".data", ".pdata", ".idata", ".reloc"])
        # RELOCS_STRIPPED clear and DYNAMIC_BASE set, or Windows arm64 will not load it.
        self.assertEqual(image.file_header.characteristics & pe.IMAGE_FILE_RELOCS_STRIPPED, 0)
        self.assertTrue(
            image.optional.dll_characteristics & pe.IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE
        )
        # One DIR64 base relocation, for the .data slot that holds &msg.
        sites = [
            entry.rva
            for block in image.relocations
            for entry in block.entries
            if entry.type == pe.IMAGE_REL_BASED_DIR64
        ]
        self.assertEqual(len(sites), 1, "المفروض تصحيح دير٦٤ واحد بالظبط")
        data_section = next(s for s in image.sections if s.name == ".data")
        self.assertEqual(sites[0], data_section.virtual_address + 8)
        # The relocated word really holds ImageBase + RVA(msg) before the loader runs.
        rdata = next(s for s in image.sections if s.name == ".rdata")
        stored = int.from_bytes(image.read(sites[0], 8), "little")
        self.assertEqual(stored, image.optional.image_base + rdata.virtual_address)
        # The ordinal import really went in as an ordinal, with no hint/name entry.
        by_dll = {d.dll: d for d in image.imports}
        self.assertIn("advapi32.dll", by_dll)
        advapi = by_dll["advapi32.dll"].functions
        self.assertEqual([f.by_ordinal for f in advapi], [True])
        self.assertEqual([f.ordinal for f in advapi], [1])
        self.assertIsNone(advapi[0].hint_name_rva)
        self.assertEqual(len(by_dll["kernel32.dll"].functions), 3)
        self.assertEqual(
            [f.name for f in by_dll["kernel32.dll"].functions],
            ["GetStdHandle", "WriteFile", "ExitProcess"],
        )
        # Data directory 3 points at .pdata.
        rva, size = image.optional.directory(pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION)
        pdata = next(s for s in image.sections if s.name == ".pdata")
        self.assertEqual((rva, size), (pdata.virtual_address, 8))

    def test_hello_image_validates(self) -> None:
        path = self.emit("أهلا", "أهلا-فحص.exe")
        image = self.assert_clean(self.read_image(path), "صورة أهلا")
        self.assertEqual(
            [s.name for s in image.sections], [".text", ".rdata", ".data", ".idata", ".reloc"]
        )
        idata = next(s for s in image.sections if s.name == ".idata")
        self.assertTrue(
            idata.characteristics & pe_inspect.SCN_MEM_WRITE,
            ".idata لازم تكون قابلة للكتابة — المحمّل بيكتب جدول العناوين",
        )

    def test_hello_image_runs(self) -> None:
        """The bytes mean something: the image loads, prints and exits 0.

        The message pointer is read out of a DIR64 slot, so a wrong ``.reloc``
        prints garbage or faults instead of failing quietly.
        """
        path = self.emit("أهلا", "أهلا-تشغيل.exe")
        completed = subprocess.run([path], capture_output=True, timeout=TIMEOUT)
        detail = f"stdout={completed.stdout!r} stderr={completed.stderr!r} exit={completed.returncode}"
        self.assertEqual(completed.stdout, MESSAGE, detail)
        self.assertEqual(completed.stderr, b"", detail)
        self.assertEqual(completed.returncode, 0, detail)

    def test_tool_rejects_a_bad_verb(self) -> None:
        assert self._exe and self._dir
        if not can_run():
            self.skipTest("تشغيل ملف PE محتاج ويندوز على arm64")
        completed = subprocess.run(
            [self._exe, "مش-موجود", os.path.join(self._dir, "لا.exe")],
            capture_output=True,
            timeout=TIMEOUT,
        )
        self.assertNotEqual(completed.returncode, 0)


if __name__ == "__main__":
    unittest.main()
