"""A hand-assembled x64 console program, linked and **run** (M8).

The عين x64 backend does not exist yet.  Before writing it, this establishes
that the ground under it is solid: that the PE writer's x64 path produces an
image Windows will load, that this ARM64 laptop really executes x64 under
emulation, and -- most of the point -- that a specific set of x86-64
*encodings* is right.

Encodings are the part worth being careful about.  On arm64 every instruction
is one 32-bit word and a wrong field usually still decodes to something; x86-64
is variable-length with prefixes, ModRM and SIB, so a wrong byte shifts
everything after it.  Two implementations written from the same recollection
would agree and both be wrong -- the failure this project has already had once.

So the check here is not a second decoder.  It is the CPU: the program calls
``GetStdHandle``/``WriteFile``, prints a known string, and exits with a known
code.  If any byte below is wrong the program crashes or prints nothing.  That
is ground truth no reading of a manual can supply.

Run directly::

    cd bootstrap && py -3.14 tests/x64_smoke.py
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import unittest
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)

from ain.backend import pe  # noqa: E402

BUILD = os.path.join(BOOTSTRAP, "build", "x64")

#: What the program prints, and what it exits with.
MESSAGE = "أهلا من x64\n".encode("utf-8")
EXIT_CODE = 42

STD_OUTPUT_HANDLE = -11
KERNEL32 = {"kernel32.dll": ["GetStdHandle", "WriteFile", "ExitProcess"]}

#: ``call [rip+disp32]`` and ``lea r, [rip+disp32]`` both patch a 4-byte
#: displacement measured from the *end* of the instruction, so the fixup site
#: is always the last four bytes and the addend carries how far that is.
RIP32 = "X64_RIP32"

# Registers, in encoding order.
RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI = range(8)
R8, R9 = 8, 9


class Text:
    """Just enough x86-64 to write the program above."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.fixups: List[Tuple[int, str, int]] = []   # offset, symbol, addend

    # ── primitives ────────────────────────────────────────────────────────
    def emit(self, *values: int) -> None:
        self.data.extend(values)

    def rex(self, w: int, r: int, x: int, b: int) -> int:
        return 0x40 | (w << 3) | ((r >> 3) << 2) | ((x >> 3) << 1) | (b >> 3)

    def modrm(self, mod: int, reg: int, rm: int) -> int:
        return (mod << 6) | ((reg & 7) << 3) | (rm & 7)

    # ── instructions ──────────────────────────────────────────────────────
    def sub_rsp(self, amount: int) -> None:
        """``sub rsp, imm8`` -- REX.W 83 /5 ib."""
        assert 0 <= amount < 128
        self.emit(self.rex(1, 0, 0, RSP), 0x83, self.modrm(3, 5, RSP), amount)

    def mov_r32_imm(self, reg: int, value: int) -> None:
        """``mov r32, imm32`` -- B8+rd id, with REX.B only for r8-r15.

        The 32-bit form zero-extends into the full register, which is why a
        handle constant like -11 is written as its unsigned 32-bit pattern.
        """
        if reg >= 8:
            self.emit(self.rex(0, 0, 0, reg))
        self.emit(0xB8 + (reg & 7))
        self.data.extend(struct.pack("<I", value & 0xFFFFFFFF))

    def mov_r64_r64(self, dst: int, src: int) -> None:
        """``mov r/m64, r64`` -- REX.W 89 /r."""
        self.emit(self.rex(1, src, 0, dst), 0x89, self.modrm(3, src, dst))

    def lea_rip(self, reg: int, symbol: str) -> None:
        """``lea r64, [rip+disp32]`` -- REX.W 8D /r with mod=00, rm=101."""
        self.emit(self.rex(1, reg, 0, 0), 0x8D, self.modrm(0, reg, 5))
        self._rip_slot(symbol)

    def call_rip(self, symbol: str) -> None:
        """``call [rip+disp32]`` -- FF /2 with mod=00, rm=101.

        No REX: the operand of an indirect near call is already 64-bit.
        """
        self.emit(0xFF, self.modrm(0, 2, 5))
        self._rip_slot(symbol)

    def lea_rsp_disp8(self, reg: int, disp: int) -> None:
        """``lea r64, [rsp+disp8]`` -- rm=100 means a SIB byte follows."""
        self.emit(self.rex(1, reg, 0, 0), 0x8D, self.modrm(1, reg, 4),
                  0x24, disp)

    def mov_rsp_disp8_imm0(self, disp: int) -> None:
        """``mov qword [rsp+disp8], 0`` -- REX.W C7 /0 id."""
        self.emit(self.rex(1, 0, 0, 0), 0xC7, self.modrm(1, 0, 4), 0x24, disp)
        self.data.extend(struct.pack("<i", 0))

    def int3(self) -> None:
        self.emit(0xCC)

    def _rip_slot(self, symbol: str) -> None:
        """Reserve the displacement and record where it is.

        The addend is 0 because the displacement is relative to the end of the
        instruction, and the instruction ends exactly where the slot does.
        """
        self.fixups.append((len(self.data), symbol, 0))
        self.data.extend(b"\0\0\0\0")


def apply_fixup(section: bytearray, fixup, place_rva: int, target_rva: int) -> None:
    """RIP-relative displacement: target - (address of the next instruction)."""
    if fixup.kind != RIP32:
        raise ValueError("صنف تصحيح مش معروف لـx64: %r" % (fixup.kind,))
    delta = target_rva - (place_rva + 4)
    if not -(1 << 31) <= delta < (1 << 31):
        raise ValueError("الإزاحة بره مدى ٣٢ بت: %d" % delta)
    struct.pack_into("<i", section, fixup.offset, delta)


def build():
    text = Text()
    imp = pe.IMPORT_SYMBOL_PREFIX

    # Shadow space (32) + the fifth argument slot + a DWORD for the write
    # count, rounded so rsp stays 16-byte aligned at the call.
    text.sub_rsp(0x38)
    text.mov_r32_imm(RCX, STD_OUTPUT_HANDLE)
    text.call_rip(imp + "GetStdHandle")
    text.mov_r64_r64(RCX, RAX)                  # handle
    text.lea_rip(RDX, "الرسالة")                 # buffer
    text.mov_r32_imm(R8, len(MESSAGE))          # bytes to write
    text.lea_rsp_disp8(R9, 0x28)                # &written
    text.mov_rsp_disp8_imm0(0x20)               # lpOverlapped = NULL
    text.call_rip(imp + "WriteFile")
    text.mov_r32_imm(RCX, EXIT_CODE)
    text.call_rip(imp + "ExitProcess")
    text.int3()                                 # never reached

    rdata = bytearray(MESSAGE)
    sections = [
        pe.Section(".text", bytearray(text.data), pe.TEXT),
        pe.Section(".rdata", rdata, pe.RDATA),
    ]
    symbols: Dict[str, Tuple[int, int]] = {"_start": (0, 0), "الرسالة": (1, 0)}
    fixups = [
        pe.Fixup(0, offset, RIP32, symbol, addend)
        for offset, symbol, addend in text.fixups
    ]
    return pe.link(
        machine="x64",
        sections=sections,
        symbols=symbols,
        imports=KERNEL32,
        entry_symbol="_start",
        fixups=fixups,
        apply_fixup=apply_fixup,
    )


def write_image() -> str:
    os.makedirs(BUILD, exist_ok=True)
    path = os.path.join(BUILD, "أهلا.exe")
    with open(path, "wb") as handle:
        handle.write(build().image)
    return path


def run(path: str):
    return subprocess.run([path], capture_output=True, timeout=60)


#: What the program is *meant* to be, instruction by instruction.  Written from
#: the intent above, not read back off the encoder -- so a wrong encoding fails
#: here rather than being blessed.
INTENDED = [
    ("sub",  "rsp, 0x38"),
    ("mov",  "ecx, 0xfffffff5"),          # STD_OUTPUT_HANDLE = -11
    ("call", None),                       # [rip+disp] -- displacement varies
    ("mov",  "rcx, rax"),
    ("lea",  None),                       # rdx, [rip+disp] -- the message
    ("mov",  "r8d, 0x12"),                # len(MESSAGE)
    ("lea",  "r9, [rsp + 0x28]"),
    ("mov",  "qword ptr [rsp + 0x20], 0"),
    ("call", None),
    ("mov",  "ecx, 0x2a"),                # EXIT_CODE = 42
    ("call", None),
    ("int3", ""),
]


class SmokeX64PE(unittest.TestCase):
    """The image loads, prints what it should, and exits with what it should."""

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._image = write_image()

    def test_the_image_is_a_well_formed_x64_pe(self) -> None:
        """Checked with the independent parser, not the writer that made it."""
        import pe_inspect
        with open(self._image, "rb") as handle:
            parsed = pe_inspect.parse_pe(handle.read())
        self.assertEqual(parsed.machine_name, "AMD64")
        self.assertIn(".text", [s.name for s in parsed.sections])
        self.assertIn(".rdata", [s.name for s in parsed.sections])

    def test_capstone_reads_back_what_was_meant(self) -> None:
        """A second witness, independent of the CPU and of this file.

        Running the program proves the encodings work; it does not prove they
        encode what was *intended*.  A wrong-but-valid instruction could still
        happen to produce the right output.  Capstone is a disassembler nobody
        here wrote, and the expected sequence above is written from intent --
        so the two have to agree about every field, not just the outcome.

        Skipped when capstone is not installed; nothing else needs it.
        """
        try:
            from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        except ImportError:
            raise unittest.SkipTest("مفيش capstone")
        import pe_inspect

        with open(self._image, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        text = next(s for s in image.sections if s.name == ".text")
        start = text.pointer_to_raw_data
        code = data[start:start + text.virtual_size]
        base = image.optional.image_base + text.virtual_address

        seen = [
            (ins.mnemonic, ins.op_str)
            for ins in Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, base)
        ]
        self.assertEqual(
            len(seen), len(INTENDED),
            "عدد التعليمات مختلف: %s" % seen,
        )
        for (want_m, want_ops), (got_m, got_ops) in zip(INTENDED, seen):
            self.assertEqual(got_m, want_m, "الاسم مختلف: %s" % (seen,))
            if want_ops is not None:
                self.assertEqual(got_ops, want_ops, "المعاملات مختلفة")

    def test_it_prints_and_exits(self) -> None:
        """The encodings are right because the CPU says so.

        Every byte in ``Text`` above is on the path: a wrong ModRM, a wrong REX
        bit or a wrong displacement and this either prints nothing or dies.
        """
        try:
            done = run(self._image)
        except OSError as failure:
            # The host cannot *launch* an x64 image at all -- a different thing
            # from launching it and getting the wrong answer.  Only the first
            # is a reason to skip; conflating them would let a broken encoding
            # pass as "unsupported host", which is how a test goes quiet
            # exactly when it should shout.
            raise unittest.SkipTest("الجهاز ده مش بيشغّل صور x64: %s" % failure)
        self.assertEqual(
            done.returncode, EXIT_CODE,
            "اتشغّلت وطلّعت كود غلط — الترميز غلط: %s"
            % done.stderr.decode("utf-8", "replace"),
        )
        self.assertEqual(done.stdout, MESSAGE)


if __name__ == "__main__":
    image = write_image()
    print("اتكتبت:", image, os.path.getsize(image), "بايت")
    done = run(image)
    print("الخرج:", done.stdout.decode("utf-8", "replace").rstrip())
    print("كود الخروج:", done.returncode)
