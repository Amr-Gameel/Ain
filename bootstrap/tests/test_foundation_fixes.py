"""Regression tests for the arm64/PE foundation review findings.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v
    python -m unittest discover -s tests -v      (3.11)

One class per finding.  Every expected instruction word is either derived bit by
bit from the A64 encoding diagram in the comment next to it, or checked against
``tests/arm64_decoder.py`` (the independent oracle already in this repo).
:class:`TestLogicalImmediateOracle` is deliberately *not* allowed to use that
oracle: it re-implements the Arm ARM ``DecodeBitMasks`` pseudocode from scratch,
so that a shared misreading of the manual cannot hide.
"""

from __future__ import annotations

import os
import random
import struct
import subprocess
import sys
import tempfile
import unittest
from typing import List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import arm64_decoder as dec  # noqa: E402
import pe_inspect  # noqa: E402
from ain.backend import pe  # noqa: E402
from ain.backend.arm64 import asm, encoder as enc  # noqa: E402


# --------------------------------------------------------------------------- #
# Host detection (the DIR64 end-to-end test runs a real .exe when it can)      #
# --------------------------------------------------------------------------- #

def _native_machine() -> Optional[int]:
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
        proc, native = wintypes.USHORT(), wintypes.USHORT()
        if not fn(k32.GetCurrentProcess(), ctypes.byref(proc), ctypes.byref(native)):
            return None
        return native.value
    except (AttributeError, OSError):
        return None


CAN_RUN = _native_machine() == pe.IMAGE_FILE_MACHINE_ARM64


def _u64_at(blob: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", blob, offset)[0]


# --------------------------------------------------------------------------- #
# Finding 1 (major): no way to emit a 64-bit absolute address                  #
# --------------------------------------------------------------------------- #

class TestAbsolute64Pointers(unittest.TestCase):
    """``Assembler.emit_abs64_sym`` -> ``pe.DIR64`` -> a relocated pointer."""

    def test_kind_constant_matches_the_linker(self) -> None:
        self.assertEqual(asm.FIXUP_DIR64, pe.DIR64)
        self.assertIn(asm.FIXUP_DIR64, asm.FIXUP_KINDS)
        self.assertEqual(asm.IMPORT_SYMBOL_PREFIX, pe.IMPORT_SYMBOL_PREFIX)

    def test_emit_abs64_sym_records_a_dir64_fixup(self) -> None:
        a = asm.Assembler(2, is_code=False)
        a.emit_u64(0x1122334455667788)
        off = a.emit_abs64_sym("table", 16)
        self.assertEqual(off, 8)
        self.assertEqual(a.finalize()[8:16], b"\0" * 8, "the slot must be left zero for the linker")
        self.assertEqual(a.fixups, [asm.Fixup(8, pe.DIR64, "table", 16, 2)])

    def test_emit_u64_sym_is_the_same_method(self) -> None:
        a = asm.Assembler(0, is_code=False)
        a.emit_u64_sym("x")
        self.assertEqual(a.fixups[0].kind, pe.DIR64)

    def test_alignment_is_enforced_and_can_be_waived(self) -> None:
        a = asm.Assembler(0, is_code=False)
        a.emit_u32(1)
        with self.assertRaisesRegex(ValueError, "8-byte aligned"):
            a.emit_abs64_sym("x")
        self.assertEqual(a.emit_abs64_sym("x", aligned=False), 4)
        b = asm.Assembler(0, is_code=False)
        b.emit_u32(1)
        b.align(8, fill_nop=False)
        self.assertEqual(b.emit_abs64_sym("x"), 8)

    def test_apply_fixup_refuses_a_dir64(self) -> None:
        code = bytearray(8)
        with self.assertRaisesRegex(ValueError, "resolved by the linker"):
            asm.apply_fixup(code, asm.Fixup(0, pe.DIR64, "x"), 0x1000, 0x2000)

    def test_rel32_needs_no_relocation(self) -> None:
        a = asm.Assembler(0, is_code=False)
        off = a.emit_rel32_sym("target", 4)
        code = bytearray(a.finalize())
        asm.apply_fixup(code, a.fixups[0], 0x1000, 0x1000 - 0x40)
        self.assertEqual(off, 0)
        self.assertEqual(struct.unpack_from("<i", code, 0)[0], -0x40)
        with self.assertRaisesRegex(ValueError, "does not fit 32 bits"):
            asm.apply_fixup(code, a.fixups[0], 0, 1 << 33)

    # ---- end to end ------------------------------------------------------

    def _build_function_pointer_exe(self) -> Tuple[bytes, pe.LinkResult]:
        """``_start`` calls ``target`` through an absolute pointer in .rdata."""
        text = asm.Assembler(0, is_code=True)
        rdata = asm.Assembler(1, is_code=False)

        text.define_symbol("_start")
        text.adrp_sym(9, "fnptr")
        text.ldr_lo12_sym(9, 9, "fnptr", 8)     # x9 = the absolute VA of target
        text.emit(enc.blr(9))
        text.call_import("ExitProcess")          # exit(x0)
        text.emit(enc.brk(0))
        text.align(4)
        target = text.define_symbol("target")
        text.emit_words(enc.mov_imm(0, 77))
        text.emit(enc.ret())

        rdata.align(8, fill_nop=False)
        rdata.define_symbol("fnptr")
        rdata.emit_abs64_sym("target")

        text_bytes, rdata_bytes = text.finalize(), rdata.finalize()
        symbols = {name: (0, off) for name, off in text.symbols_defined.items()}
        symbols.update({name: (1, off) for name, off in rdata.symbols_defined.items()})
        result = pe.link(
            machine="arm64",
            sections=[
                pe.Section(".text", bytearray(text_bytes), pe.TEXT),
                pe.Section(".rdata", bytearray(rdata_bytes), pe.RDATA),
            ],
            symbols=symbols,
            imports={"kernel32.dll": ["ExitProcess"]},
            entry_symbol="_start",
            fixups=list(text.fixups) + list(rdata.fixups),
            apply_fixup=asm.apply_fixup,
        )
        self.assertEqual(target, symbols["target"][1])
        return result.image, result

    def test_dir64_is_stored_and_relocated(self) -> None:
        image, result = self._build_function_pointer_exe()
        ptr_rva = result.symbol_rvas["fnptr"]
        self.assertEqual(ptr_rva % 8, 0)
        self.assertEqual(result.relocation_sites, [ptr_rva])
        rdata_index = result.section_names.index(".rdata")
        file_offset = result.section_file_offsets[rdata_index] + (ptr_rva - result.section_rvas[rdata_index])
        self.assertEqual(
            _u64_at(image, file_offset),
            result.image_base + result.symbol_rvas["target"],
            "the linker must store ImageBase + RVA(target)",
        )
        # The image must be relocatable and carry a .reloc block for that page.
        self.assertIn(".reloc", result.section_names)
        parsed = pe_inspect.parse_pe(image)
        report = pe_inspect.validate_pe(parsed)
        self.assertEqual(report.errors, [], pe_inspect.dump(parsed, report))
        self.assertEqual(report.warnings, [], pe_inspect.dump(parsed, report))

    @unittest.skipUnless(CAN_RUN, "running a PE needs a Windows arm64 host")
    def test_dir64_function_pointer_runs(self) -> None:
        image, _ = self._build_function_pointer_exe()
        with tempfile.TemporaryDirectory(prefix="ain-dir64-") as directory:
            exe = os.path.join(directory, "dir64.exe")
            with open(exe, "wb") as handle:
                handle.write(image)
            try:
                completed = subprocess.run([exe], capture_output=True, timeout=60)
            except OSError as problem:  # pragma: no cover - unusual host
                self.skipTest(f"cannot run the image here: {problem}")
            self.assertEqual(completed.returncode, 77, completed.stderr[:400])


# --------------------------------------------------------------------------- #
# Finding 2 (major): branch range is only reported at finalize()               #
# --------------------------------------------------------------------------- #

class TestBranchRange(unittest.TestCase):
    def test_ranges_match_the_encoding_widths(self) -> None:
        # imm26/imm19/imm14 are signed word counts; adr's imm21 counts bytes.
        self.assertEqual(asm.BRANCH_RANGES["b"], (-(1 << 27), (1 << 27) - 4))
        self.assertEqual(asm.BRANCH_RANGES["bl"], (-(1 << 27), (1 << 27) - 4))
        self.assertEqual(asm.BRANCH_RANGES["b.cond"], (-(1 << 20), (1 << 20) - 4))
        self.assertEqual(asm.BRANCH_RANGES["cbz"], (-(1 << 20), (1 << 20) - 4))
        self.assertEqual(asm.BRANCH_RANGES["tbz"], (-(1 << 15), (1 << 15) - 4))
        self.assertEqual(asm.BRANCH_RANGES["adr"], (-(1 << 20), (1 << 20) - 1))
        for what, (lo, hi) in asm.BRANCH_RANGES.items():
            with self.subTest(what=what):
                self.assertTrue(asm.fits_branch(what, lo))
                self.assertTrue(asm.fits_branch(what, hi if what == "adr" else hi))
                self.assertFalse(asm.fits_branch(what, lo - 4))
                self.assertFalse(asm.fits_branch(what, hi + 4))
        self.assertFalse(asm.fits_branch("b.cond", 2), "a branch delta must be word aligned")
        self.assertTrue(asm.fits_branch("adr", 3), "adr is byte granular")
        with self.assertRaisesRegex(ValueError, "unknown branch kind"):
            asm.branch_range("blx")

    def test_far_range_is_the_b_range(self) -> None:
        for what in ("b.cond", "cbz", "cbnz", "tbz", "tbnz"):
            with self.subTest(what=what):
                lo, hi = asm.branch_range(what, far=True)
                # The B sits one word after the place the caller asked about.
                self.assertEqual((lo, hi), (-(1 << 27) + 4, (1 << 27)))
                self.assertTrue(asm.fits_branch(what, 1 << 20, far=True))

    def test_out_of_range_raises_branch_range_error_with_context(self) -> None:
        a = asm.Assembler(0, is_code=True)
        target = a.new_label("far")
        a.b_cond("eq", target)
        a.emit_bytes(b"\0" * (1 << 20))
        a.bind(target)
        with self.assertRaises(asm.BranchRangeError) as caught:
            a.finalize()
        problem = caught.exception
        self.assertIsInstance(problem, ValueError, "existing handlers catch ValueError")
        self.assertEqual(problem.what, "b.cond")
        self.assertEqual(problem.offset, 0)
        self.assertEqual(problem.label, "far")
        self.assertEqual(problem.delta, 4 + (1 << 20))
        self.assertEqual(problem.target, 4 + (1 << 20))

    def test_unbound_label_is_also_a_branch_range_error(self) -> None:
        a = asm.Assembler()
        a.b(a.new_label("nowhere"))
        with self.assertRaisesRegex(asm.BranchRangeError, "unbound label 'nowhere'"):
            a.finalize()

    def test_reaches(self) -> None:
        a = asm.Assembler(0, is_code=True)
        here = a.label("here")
        self.assertTrue(a.reaches("tbz", here))
        a.emit_bytes(b"\0" * (1 << 16))
        self.assertFalse(a.reaches("tbz", here), "beyond +/- 32 KiB")
        self.assertTrue(a.reaches("b.cond", here))
        self.assertFalse(a.reaches("b.cond", a.new_label("forward")), "a forward label is never provable")
        other = asm.Assembler(1)
        self.assertFalse(a.reaches("b", other.label("elsewhere")))

    def _decode(self, word: int) -> str:
        return dec.alias(dec.decode(word))

    def test_far_forms_are_inverted_test_plus_b(self) -> None:
        cases = [
            ("b_cond_far", lambda a, lab: a.b_cond_far("eq", lab), "b.ne"),
            ("cbz_far", lambda a, lab: a.cbz_far(3, lab), "cbnz"),
            ("cbnz_far", lambda a, lab: a.cbnz_far(3, lab), "cbz"),
            ("tbz_far", lambda a, lab: a.tbz_far(3, 40, lab), "tbnz"),
            ("tbnz_far", lambda a, lab: a.tbnz_far(3, 40, lab), "tbz"),
        ]
        for name, emit, inverted in cases:
            with self.subTest(name=name):
                a = asm.Assembler(0, is_code=True)
                target = a.new_label("t")
                self.assertEqual(emit(a, target), 0)
                a.emit_bytes(b"\0" * (1 << 20))       # past every short form's reach
                a.bind(target)
                words = a.finalize()
                first = int.from_bytes(words[0:4], "little")
                second = int.from_bytes(words[4:8], "little")
                self.assertTrue(self._decode(first).startswith(inverted), self._decode(first))
                self.assertEqual(dec.decode(first).operands["offset"], 2,
                                 "the veneer's test skips exactly one word")
                self.assertEqual(dec.decode(second).mnemonic, "b")
                # The b sits one word after the test, and the label is one word
                # past the padding, so it carries (1 << 20) + 4 bytes.
                self.assertEqual(dec.decode(second).operands["offset"] * 4, (1 << 20) + 4,
                                 "the b carries the whole distance")

    def test_far_keyword_and_auto(self) -> None:
        a = asm.Assembler(0, is_code=True)
        back = a.label("back")
        self.assertEqual(len(a), 0)
        a.b_cond("eq", back)                      # default: short, as always
        self.assertEqual(len(a), 4)
        a.b_cond("eq", back, far=True)
        self.assertEqual(len(a), 12)
        a.b_cond("eq", back, far=None)            # in range -> short
        self.assertEqual(len(a), 16)
        forward = a.new_label("fwd")
        a.b_cond("eq", forward, far=None)         # unbound -> veneer
        self.assertEqual(len(a), 24)
        a.bind(forward)
        a.finalize()
        with self.assertRaisesRegex(ValueError, "far must be"):
            a.b_cond("eq", back, far="yes")       # type: ignore[arg-type]

    def test_short_forms_are_unchanged(self) -> None:
        a = asm.Assembler()
        target = a.label("t")
        a.b_cond("eq", target)
        a.cbz(1, target)
        a.cbnz(1, target)
        a.tbz(1, 3, target)
        a.tbnz(1, 3, target)
        self.assertEqual(len(a), 20, "one word each, exactly as before")


# --------------------------------------------------------------------------- #
# Finding 3 (major): trailing positional flags                                 #
# --------------------------------------------------------------------------- #

class TestFlagArguments(unittest.TestCase):
    def test_misplaced_positional_arguments_raise(self) -> None:
        with self.assertRaisesRegex(ValueError, "shift12 must be a bool"):
            enc.add_imm(0, 1, 5, 64)              # a width in the shift12 slot
        with self.assertRaisesRegex(ValueError, "scaled must be a bool"):
            enc.ldr_reg(0, 1, 2, 8, "LSL")        # an extend in the scaled slot
        with self.assertRaisesRegex(ValueError, "is64 must be a bool"):
            enc.stp(0, 1, 2, 16, "pre", 8)        # a size in the is64 slot
        with self.assertRaisesRegex(ValueError, "is64 must be a bool"):
            enc.ldrsb(0, 1, 0, 4)                 # a size, but ldrsb has no size
        with self.assertRaisesRegex(ValueError, "is_double must be a bool"):
            enc.ldr_fp(0, 1, 0, 8)                # a size in the is_double slot
        with self.assertRaisesRegex(ValueError, "is64 must be a bool"):
            enc.mov_imm(0, 1, 64)

    def test_zero_and_one_still_mean_false_and_true(self) -> None:
        self.assertEqual(enc.add_imm(0, 1, 5, 0, 1), enc.add_imm(0, 1, 5, False, True))
        self.assertEqual(enc.ldr_reg(0, 1, 2, 8, 1), enc.ldr_reg(0, 1, 2, 8, True))

    def test_keyword_aliases_agree_with_the_positional_forms(self) -> None:
        self.assertEqual(enc.add_imm(0, 1, 5, True), enc.add_imm(0, 1, 5, lsl12=True))
        self.assertEqual(enc.sub_imm(0, 1, 5, True, False), enc.sub_imm(0, 1, 5, False, False, lsl12=True))
        # fcvtzs(..., is64_dst, is_double) and scvtf(..., is_double, is64_src) have the
        # two booleans in opposite orders; int64= spells the same thing in both.
        self.assertEqual(enc.fcvtzs(0, 0, True, False), enc.fcvtzs(0, 0, is_double=False, int64=True))
        self.assertEqual(enc.scvtf(0, 0, False, True), enc.scvtf(0, 0, is_double=False, int64=True))
        self.assertEqual(enc.fcvtzs(0, 0, False, True), enc.fcvtzs(0, 0, int64=False))
        self.assertEqual(enc.ucvtf(0, 0, True, False), enc.ucvtf(0, 0, int64=False))
        self.assertEqual(enc.fcvtzu(0, 0, False), enc.fcvtzu(0, 0, int64=False))
        self.assertEqual(enc.fcvtas(0, 0, False), enc.fcvtas(0, 0, int64=False))
        self.assertEqual(enc.fcvtms(0, 0, False), enc.fcvtms(0, 0, int64=False))

    def test_contradictions_raise(self) -> None:
        with self.assertRaisesRegex(ValueError, "shift12=True contradicts lsl12=False"):
            enc.add_imm(0, 1, 5, True, lsl12=False)
        with self.assertRaisesRegex(ValueError, "is64_dst=False contradicts int64=True"):
            enc.fcvtzs(0, 0, False, int64=True)
        with self.assertRaisesRegex(ValueError, "is64_src=False contradicts int64=True"):
            enc.scvtf(0, 0, True, False, int64=True)

    def test_fcvtzs_swap_still_encodes_what_it_always_did(self) -> None:
        # FCVTZS X0, S0: sf 1, type 00 (S), rmode 11, opcode 000 -> 0x9E380000
        self.assertEqual(enc.fcvtzs(0, 0, True, False), 0x9E380000)

    def test_fmov_imm_strict(self) -> None:
        self.assertIsNone(enc.fmov_imm(0, 3.3), "probing must keep returning None")
        with self.assertRaisesRegex(ValueError, "not an 8-bit FP immediate"):
            enc.fmov_imm(0, 3.3, strict=True)
        self.assertEqual(enc.fmov_imm(0, 1.0, strict=True), enc.fmov_imm(0, 1.0))

    def test_emitting_none_names_the_culprit(self) -> None:
        a = asm.Assembler()
        with self.assertRaisesRegex(ValueError, "fmov_imm"):
            a.emit(enc.fmov_imm(0, 3.3))

    def test_lo12_load_store_addend_must_match_the_access_size(self) -> None:
        a = asm.Assembler()
        with self.assertRaisesRegex(ValueError, "not a multiple of the 8-byte access size"):
            a.ldr_lo12_sym(0, 1, "sym", 8, 4)
        a.str_lo12_sym(2, 0, "table", 4, 8)       # the existing, correct spelling
        self.assertEqual(a.fixups[-1], asm.Fixup(0, "LO12_LDR_4", "table", 8, 0))


# --------------------------------------------------------------------------- #
# Finding 4 (minor): LO12_LDR_<n> trusted the kind instead of the instruction  #
# --------------------------------------------------------------------------- #

class TestLo12LoadStoreSize(unittest.TestCase):
    def _patch(self, word: int, kind: str, target: int) -> int:
        code = bytearray(struct.pack("<I", word))
        return asm.apply_fixup(code, asm.Fixup(0, kind, "sym"), 0x1000, target)

    def test_size_mismatch_is_rejected(self) -> None:
        ldr_w0 = enc.ldr_imm(0, 0, 0, 4)          # ldr w0, [x0]
        with self.assertRaisesRegex(ValueError, "sits on a 4-byte load/store"):
            self._patch(ldr_w0, asm.fixup_lo12_ldr(8), 0x2010)
        ldr_x0 = enc.ldr_imm(0, 0, 0, 8)
        with self.assertRaisesRegex(ValueError, "sits on a 8-byte load/store"):
            self._patch(ldr_x0, asm.fixup_lo12_ldr(4), 0x2010)

    def test_every_access_size_is_derived_from_the_word(self) -> None:
        cases = [
            (enc.ldr_imm(0, 0, 0, 1), 1), (enc.str_imm(0, 0, 0, 2), 2),
            (enc.ldr_imm(0, 0, 0, 4), 4), (enc.str_imm(0, 0, 0, 8), 8),
            (enc.ldrsb(0, 0), 1), (enc.ldrsh(0, 0), 2), (enc.ldrsw(0, 0), 4),
            (enc.ldr_fp(0, 0, 0, True), 8), (enc.str_fp(0, 0, 0, False), 4),
            (0x3D800000, 16),                     # str q0, [x0]  (V=1, size=00, opc=10)
            (0x3DC00000, 16),                     # ldr q0, [x0]
        ]
        for word, size in cases:
            with self.subTest(word=hex(word)):
                self.assertEqual(asm._ldst_access_size(word), size)
                patched = self._patch(word, asm.fixup_lo12_ldr(size), 0x2000 + size * 3)
                self.assertEqual((patched >> 10) & 0xFFF, 3, "imm12 is the target/size")

    def test_fp_lo12_helpers(self) -> None:
        a = asm.Assembler()
        a.ldr_fp_lo12_sym(0, 1, "d", 8)
        a.str_fp_lo12_sym(2, 1, "f", 4, 8)
        self.assertEqual([f.kind for f in a.fixups], ["LO12_LDR_8", "LO12_LDR_4"])
        code = bytearray(a.finalize())
        asm.apply_fixup(code, a.fixups[0], 0x1000, 0x2018)
        asm.apply_fixup(code, a.fixups[1], 0x1004, 0x2010)
        self.assertEqual(dec.alias(dec.decode(int.from_bytes(code[0:4], "little"))), "ldr d0, [x1, #24]")
        self.assertEqual(dec.alias(dec.decode(int.from_bytes(code[4:8], "little"))), "str s2, [x1, #16]")
        with self.assertRaisesRegex(ValueError, "must be 4 or 8"):
            a.ldr_fp_lo12_sym(0, 1, "d", 2)


# --------------------------------------------------------------------------- #
# Finding 5 (minor): the LO12 mask checked neither sh nor sf                   #
# --------------------------------------------------------------------------- #

class TestLo12AddMask(unittest.TestCase):
    def _patch(self, word: int) -> int:
        code = bytearray(struct.pack("<I", word))
        return asm.apply_fixup(code, asm.Fixup(0, asm.FIXUP_LO12, "sym"), 0x1000, 0x2ABC)

    def test_the_right_instruction_still_works(self) -> None:
        self.assertEqual(self._patch(enc.add_imm(0, 0, 0)), enc.add_imm(0, 0, 0xABC))

    def test_shifted_add_is_rejected(self) -> None:
        # add x0, x0, #0, lsl #12 -- the low 12 bits would land 12 bits too high.
        with self.assertRaisesRegex(ValueError, "unshifted ADD"):
            self._patch(enc.add_imm(0, 0, 0, True))

    def test_w_form_add_is_rejected(self) -> None:
        # add w0, w0, #0 -- would truncate the pointer to 32 bits, fatal under
        # HIGH_ENTROPY_VA where the image can load above 4 GiB.
        with self.assertRaisesRegex(ValueError, "64-bit"):
            self._patch(enc.add_imm(0, 0, 0, False, False))

    def test_sub_and_adds_are_still_rejected(self) -> None:
        for word in (enc.sub_imm(0, 0, 0), enc.adds_imm(0, 0, 0), enc.subs_imm(0, 0, 0)):
            with self.subTest(word=hex(word)):
                with self.assertRaises(ValueError):
                    self._patch(word)


# --------------------------------------------------------------------------- #
# Finding 6 (minor): labels had no owner                                       #
# --------------------------------------------------------------------------- #

class TestLabelOwnership(unittest.TestCase):
    def test_a_foreign_label_is_refused(self) -> None:
        text = asm.Assembler(0, is_code=True)
        rdata = asm.Assembler(1, is_code=False)
        foreign = rdata.label("in_rdata")
        with self.assertRaisesRegex(ValueError, "belongs to another assembler"):
            text.b(foreign)
        with self.assertRaisesRegex(ValueError, "belongs to another assembler"):
            text.bind(rdata.new_label("later"))
        with self.assertRaisesRegex(ValueError, "belongs to another assembler"):
            text.define_symbol("x", foreign)

    def test_a_hand_made_label_is_adopted_by_its_first_user(self) -> None:
        a = asm.Assembler()
        b = asm.Assembler(1)
        free = asm.Label("free")
        self.assertIsNone(free.owner)
        a.bind(free)
        self.assertIs(free.owner, a)
        with self.assertRaisesRegex(ValueError, "belongs to another assembler"):
            b.b(free)

    def test_own_assembler_still_works(self) -> None:
        a = asm.Assembler()
        target = a.new_label()
        a.b(target)
        a.bind(target)
        self.assertEqual(a.finalize(), struct.pack("<I", enc.b(1)))


# --------------------------------------------------------------------------- #
# Finding 7 (minor): shortest materialisation of an immediate                  #
# --------------------------------------------------------------------------- #

class TestMaterialiseImm(unittest.TestCase):
    def test_mov_imm_is_untouched(self) -> None:
        # The move-wide contract other modules rely on must not change.
        self.assertEqual(len(enc.mov_imm(0, 0x5555555555555555)), 4)
        self.assertEqual(enc.mov_imm(0, 1), [0xD2800020])
        self.assertEqual(enc.mov_imm(0, -1), [0x92800000])

    def test_logical_immediates_collapse_to_one_word(self) -> None:
        # orr x0, xzr, #0x5555555555555555: sf 1, opc 01, 100100, N 1, immr 0,
        # imms 0b111100 (esize 2, one 1), Rn 31, Rd 0.
        self.assertEqual(asm.materialise_imm(0, 0x5555555555555555), [0xB200F3E0])
        self.assertEqual(asm.materialise_imm(0, 0xFFFFFFFF), [0xB2407FE0])
        for value in (0xFF, 0x7FFFFFFF, 0xFFFFFFFF00000000, 0x0000FFFF0000FFFF, 0xF0F0F0F0F0F0F0F0):
            with self.subTest(value=hex(value)):
                self.assertEqual(len(asm.materialise_imm(0, value)), 1, hex(value))

    def test_a_32_bit_write_zero_extends(self) -> None:
        self.assertEqual(asm.materialise_imm(5, 0xFFFF0001), enc.mov_imm(5, 0xFFFF0001, False))
        self.assertEqual(len(asm.materialise_imm(5, 0xFFFF0001)), 1)
        self.assertEqual(len(enc.mov_imm(5, 0xFFFF0001, True)), 2)

    def test_never_longer_than_mov_imm_and_always_correct(self) -> None:
        rng = random.Random(20260907)
        values = [0, 1, -1, -2, 0xFFFF, 0x10000, 0x123456789ABCDEF0, (1 << 63), (1 << 64) - 1]
        values += [rng.getrandbits(64) for _ in range(400)]
        values += [((1 << rng.randrange(1, 64)) - 1) << rng.randrange(0, 32) for _ in range(200)]
        for value in values:
            for is64 in (True, False):
                masked = value & ((1 << (64 if is64 else 32)) - 1)
                if not is64 and value >= (1 << 32):
                    continue
                with self.subTest(value=hex(masked), is64=is64):
                    words = asm.materialise_imm(7, masked, is64)
                    self.assertLessEqual(len(words), len(enc.mov_imm(7, masked, is64)))
                    self.assertEqual(self._run(words, is64), masked)
                    for word in words:
                        self.assertEqual(dec.decode(word).operands["rd"], 7)

    def _run(self, words: List[int], is64: bool) -> int:
        """Execute a MOVZ/MOVN/MOVK or ORR sequence with the independent decoder."""
        mask = (1 << (64 if is64 else 32)) - 1
        reg = 0
        for word in words:
            d = dec.decode(word)
            if d.mnemonic == "orr":
                self.assertEqual(d.operands["rn"], 31)
                reg = d.operands["value"] & mask
                continue
            imm, shift = d.operands["imm16"], d.operands["shift"]
            if d.mnemonic == "movz":
                reg = (imm << shift) & mask
            elif d.mnemonic == "movn":
                reg = (~(imm << shift)) & mask
            elif d.mnemonic == "movk":
                reg = ((reg & ~(0xFFFF << shift)) | (imm << shift)) & mask
            else:
                self.fail(f"unexpected {d.text}")
        return reg


# --------------------------------------------------------------------------- #
# Finding 8 (minor): immediates and offsets that need more than one form       #
# --------------------------------------------------------------------------- #

class TestWideOffsets(unittest.TestCase):
    def test_addsub_imm_any(self) -> None:
        self.assertEqual(asm.addsub_imm_any(0, 1, 5), [enc.add_imm(0, 1, 5)])
        self.assertEqual(asm.addsub_imm_any(0, 1, 4096), [enc.add_imm(0, 1, 1, True)])
        self.assertEqual(asm.addsub_imm_any(0, 1, 0x12345),
                         [enc.add_imm(0, 1, 0x12, True), enc.add_imm(0, 0, 0x345)])
        self.assertEqual(asm.addsub_imm_any(0, 1, -5), [enc.sub_imm(0, 1, 5)])
        self.assertEqual(asm.addsub_imm_any(0, 1, -5, sub=True), [enc.add_imm(0, 1, 5)])
        self.assertEqual(asm.addsub_imm_any(31, 31, 0x10000, sub=True), [enc.sub_imm(31, 31, 0x10, True)])
        with self.assertRaisesRegex(ValueError, "scratch register"):
            asm.addsub_imm_any(0, 1, 0x1000000)

    def test_ldr_str_any_pick_the_reachable_form(self) -> None:
        self.assertEqual(asm.ldr_any(0, 29, 8), enc.ldr_imm(0, 29, 8, 8))
        self.assertEqual(asm.ldr_any(0, 29, -8), enc.ldur(0, 29, -8, 8))
        self.assertEqual(asm.ldr_any(0, 29, 4, 8), enc.ldur(0, 29, 4, 8), "unaligned -> ldur")
        self.assertEqual(asm.str_any(0, 31, 4095 * 8, 8), enc.str_imm(0, 31, 4095 * 8, 8))
        self.assertEqual(asm.ldr_fp_any(0, 29, -8), enc.ldur_fp(0, 29, -8, True))
        self.assertEqual(asm.str_fp_any(0, 29, 16, 4), enc.str_fp(0, 29, 16, False))
        for bad in (4096 * 8, -257):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "scratch register"):
                    asm.ldr_any(0, 29, bad, 8)

    def test_predicates(self) -> None:
        self.assertTrue(asm.fits_ldst_uimm(4095 * 4, 4))
        self.assertFalse(asm.fits_ldst_uimm(4096 * 4, 4))
        self.assertFalse(asm.fits_ldst_uimm(2, 4))
        self.assertFalse(asm.fits_ldst_uimm(-4, 4))
        self.assertTrue(asm.fits_ldst_simm9(-256))
        self.assertFalse(asm.fits_ldst_simm9(-257))
        self.assertTrue(asm.fits_ldst_pair(63 * 8, 8))
        self.assertFalse(asm.fits_ldst_pair(64 * 8, 8))
        self.assertTrue(asm.fits_ldst_pair(-64 * 8, 8))
        self.assertFalse(asm.fits_ldst_pair(4, 8))
        # The predicates must agree with the encoders they describe.
        for offset in range(-600, 600):
            with self.subTest(offset=offset):
                ok = True
                try:
                    enc.ldr_imm(0, 1, offset, 8)
                except ValueError:
                    ok = False
                self.assertEqual(ok, asm.fits_ldst_uimm(offset, 8))
                ok = True
                try:
                    enc.ldp(0, 1, 2, offset)
                except ValueError:
                    ok = False
                self.assertEqual(ok, asm.fits_ldst_pair(offset, 8))


# --------------------------------------------------------------------------- #
# Finding 9 (minor): the two Fixup classes have different field orders         #
# --------------------------------------------------------------------------- #

class TestFixupFieldOrder(unittest.TestCase):
    def test_correct_constructions_still_work(self) -> None:
        self.assertEqual(asm.Fixup(8, pe.DIR64, "s", 0, 1).section_index, 1)
        self.assertEqual(pe.Fixup(1, 8, pe.DIR64, "s", 0).section_index, 1)

    def test_the_other_class_field_order_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "kind must not be an int"):
            asm.Fixup(1, 8, pe.DIR64, "s", 0)          # pe's order in asm's class
        with self.assertRaisesRegex(pe.LinkError, "offset must be a non-negative int"):
            pe.Fixup(8, pe.DIR64, "s", 0, 1)           # asm's order in pe's class

    def test_field_types(self) -> None:
        for bad in (lambda: asm.Fixup(-1, "K", "s"), lambda: asm.Fixup(0, "K", ""),
                    lambda: asm.Fixup(0, "K", "s", "x"), lambda: asm.Fixup(0, "K", "s", 0, -1)):
            with self.assertRaises(ValueError):
                bad()
        for bad_pe in (lambda: pe.Fixup(0, 0, "K", 5), lambda: pe.Fixup(0, 0, "K", "s", 1.5)):
            with self.assertRaises(pe.LinkError):
                bad_pe()

    def test_duck_typing_still_holds(self) -> None:
        one = asm.Fixup(8, "K", "s", 3, 1)
        other = pe.Fixup(1, 8, "K", "s", 3)
        for name in ("section_index", "offset", "kind", "symbol", "addend"):
            self.assertEqual(getattr(one, name), getattr(other, name), name)


# --------------------------------------------------------------------------- #
# Finding 10 (minor): link() leaked ValueError / struct.error                  #
# --------------------------------------------------------------------------- #

def _minimal_link(**overrides: object) -> pe.LinkResult:
    text = pe.Section(".text", bytearray(struct.pack("<I", enc.ret())), pe.TEXT)
    data = pe.Section(".data", bytearray(16), pe.DATA)
    kwargs: dict = dict(
        machine="arm64",
        sections=[text, data],
        symbols={"_start": (0, 0), "slot": (1, 0)},
        imports={"kernel32.dll": ["ExitProcess"]},
        entry_symbol="_start",
    )
    kwargs.update(overrides)  # type: ignore[arg-type]
    return pe.link(**kwargs)  # type: ignore[arg-type]


class TestLinkErrors(unittest.TestCase):
    def test_a_backend_failure_becomes_a_fixup_error_with_context(self) -> None:
        far = pe.Section(".far", bytearray(4), pe.TEXT)
        with self.assertRaises(pe.FixupError) as caught:
            _minimal_link(
                sections=[pe.Section(".text", bytearray(struct.pack("<I", enc.bl(0))), pe.TEXT), far],
                symbols={"_start": (0, 0), "away": (1, 0)},
                fixups=[asm.Fixup(0, asm.FIXUP_BRANCH26, "away", 1 << 27, 0)],
                apply_fixup=asm.apply_fixup,
            )
        message = str(caught.exception)
        self.assertIsInstance(caught.exception, pe.LinkError)
        self.assertIsInstance(caught.exception, ValueError)
        self.assertIn(".text", message)
        self.assertIn("'away'", message)
        self.assertIn("BRANCH26", message)
        self.assertIn("out of range", message)

    def test_header_fields_are_checked_before_packing(self) -> None:
        for field, value in (("stack_reserve", 1 << 64), ("heap_reserve", 1 << 64),
                             ("stack_commit", -1), ("heap_commit", -1)):
            with self.subTest(field=field):
                with self.assertRaises(pe.LinkError):
                    _minimal_link(**{field: value})
        with self.assertRaisesRegex(pe.LinkError, "timestamp"):
            _minimal_link(timestamp="now")
        with self.assertRaisesRegex(pe.LinkError, "too large for a 64-bit"):
            _minimal_link(image_base=1 << 64)
        with self.assertRaisesRegex(pe.LinkError, "64 KiB"):
            _minimal_link(image_base=0x140000008)

    def test_a_valid_link_still_works(self) -> None:
        result = _minimal_link()
        self.assertTrue(result.image.startswith(b"MZ"))


# --------------------------------------------------------------------------- #
# Finding 11 (minor): no way to fill the EXCEPTION / TLS / LOAD_CONFIG dirs    #
# --------------------------------------------------------------------------- #

class TestDataDirectories(unittest.TestCase):
    def _directory(self, image: bytes, index: int) -> Tuple[int, int]:
        e_lfanew = struct.unpack_from("<I", image, 0x3C)[0]
        base = e_lfanew + 4 + 20 + pe.SIZE_OF_OPTIONAL_HEADER64 - 8 * pe.NUMBER_OF_DIRECTORY_ENTRIES
        return struct.unpack_from("<II", image, base + 8 * index)

    def test_exception_directory_points_at_pdata(self) -> None:
        pdata = pe.Section(".pdata", bytearray(4 * 8), pe.RDATA)
        result = _minimal_link(
            sections=[pe.Section(".text", bytearray(struct.pack("<I", enc.ret())), pe.TEXT), pdata],
            symbols={"_start": (0, 0), "unwind": (1, 0)},
            data_directories={pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION: ("unwind", 32)},
        )
        self.assertEqual(
            self._directory(result.image, pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION),
            (result.symbol_rvas["unwind"], 32),
        )
        parsed = pe_inspect.parse_pe(result.image)
        self.assertEqual(pe_inspect.validate_pe(parsed).errors, [])

    def test_linker_owned_directories_are_refused(self) -> None:
        for index in pe.LINKER_OWNED_DIRECTORIES:
            with self.subTest(index=index):
                with self.assertRaisesRegex(pe.LinkError, "filled in by the linker"):
                    _minimal_link(data_directories={index: ("slot", 8)})

    def test_bad_entries_are_refused(self) -> None:
        with self.assertRaisesRegex(pe.LinkError, "out of range"):
            _minimal_link(data_directories={16: ("slot", 8)})
        with self.assertRaisesRegex(pe.LinkError, "not a symbol"):
            _minimal_link(data_directories={pe.IMAGE_DIRECTORY_ENTRY_TLS: ("nope", 8)})
        with self.assertRaisesRegex(pe.LinkError, "runs past the end"):
            _minimal_link(data_directories={pe.IMAGE_DIRECTORY_ENTRY_TLS: ("slot", 64)})
        with self.assertRaisesRegex(pe.LinkError, "expected \\(symbol, size\\)"):
            _minimal_link(data_directories={pe.IMAGE_DIRECTORY_ENTRY_TLS: "slot"})

    def test_link_pe_passes_the_directories_through(self) -> None:
        image = pe.link_pe(
            machine="arm64",
            sections=[pe.Section(".text", bytearray(struct.pack("<I", enc.ret())), pe.TEXT),
                      pe.Section(".pdata", bytearray(8), pe.RDATA)],
            symbols={"_start": (0, 0), "unwind": (1, 0)},
            imports={},
            entry_symbol="_start",
            data_directories={pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION: ("unwind", 8)},
        )
        self.assertEqual(self._directory(image, pe.IMAGE_DIRECTORY_ENTRY_EXCEPTION)[1], 8)


# --------------------------------------------------------------------------- #
# Finding 12 (minor): import edge cases                                        #
# --------------------------------------------------------------------------- #

class TestImportEdgeCases(unittest.TestCase):
    def test_a_dll_with_no_functions_is_refused(self) -> None:
        with self.assertRaisesRegex(pe.LinkError, "no function is imported"):
            _minimal_link(imports={"kernel32.dll": []})

    def test_ordinal_zero_is_refused(self) -> None:
        with self.assertRaisesRegex(pe.LinkError, "ordinals run 1..65535"):
            _minimal_link(imports={"kernel32.dll": ["#0"]})
        with self.assertRaisesRegex(pe.LinkError, "out of range"):
            _minimal_link(imports={"kernel32.dll": ["#65536"]})

    def test_valid_ordinals_still_link(self) -> None:
        result = _minimal_link(imports={"kernel32.dll": ["#1", "#65535", "ExitProcess"]})
        parsed = pe_inspect.parse_pe(result.image)
        report = pe_inspect.validate_pe(parsed)
        self.assertEqual(report.errors, [], pe_inspect.dump(parsed, report))

    def test_section_align_is_documented_as_unused(self) -> None:
        self.assertIn("not used", pe.Section.__doc__ or "")


# --------------------------------------------------------------------------- #
# Finding 13 (minor): the Assembler API gaps                                   #
# --------------------------------------------------------------------------- #

class TestAssemblerApi(unittest.TestCase):
    def test_define_symbol_at(self) -> None:
        a = asm.Assembler(1, is_code=False)
        a.emit_u64(0)
        a.define_symbol_at("tail", 0x808)
        self.assertEqual(a.symbols_defined["tail"], 0x808)
        with self.assertRaisesRegex(ValueError, "already defined"):
            a.define_symbol_at("tail", 0)
        with self.assertRaisesRegex(ValueError, "non-negative"):
            a.define_symbol_at("bad", -1)

    def test_call_import(self) -> None:
        a = asm.Assembler(0, is_code=True)
        blr = a.call_import("WriteFile")
        self.assertEqual(blr, 8)
        self.assertEqual([(f.offset, f.kind, f.symbol) for f in a.fixups],
                         [(0, asm.FIXUP_PAGE21, "__imp_WriteFile"),
                          (4, "LO12_LDR_8", "__imp_WriteFile")])
        words = a.words()
        self.assertEqual(dec.decode(words[0]).mnemonic, "adrp")
        self.assertEqual(dec.decode(words[1]).mnemonic, "ldr")
        self.assertEqual(dec.decode(words[2]).mnemonic, "blr")
        self.assertEqual(dec.decode(words[2]).operands["rn"], enc.IP0)
        b = asm.Assembler(0, is_code=True)
        b.call_import("ExitProcess", scratch=9)
        self.assertEqual(dec.decode(b.words()[2]).operands["rn"], 9)
        with self.assertRaisesRegex(ValueError, "must not be SP or LR"):
            b.call_import("ExitProcess", scratch=enc.LR)

    def test_is_code_selects_the_align_fill(self) -> None:
        code = asm.Assembler(0, is_code=True)
        code.emit_u8(1)
        code.align(4)
        code.align(8)
        self.assertEqual(code.finalize()[4:8], struct.pack("<I", enc.nop()))
        data = asm.Assembler(1, is_code=False)
        data.emit_u8(1)
        data.align(8)
        self.assertEqual(data.finalize(), b"\x01" + b"\0" * 7)
        legacy = asm.Assembler(0)                     # is_code unset: NOPs, as before
        legacy.align(4)
        legacy.emit_u32(0)
        legacy.align(8)
        self.assertEqual(legacy.finalize()[4:8], struct.pack("<I", enc.nop()))
        self.assertEqual(asm.Assembler(0, is_code=True).align(8, fill_nop=False), 0)

    def test_source_locations(self) -> None:
        a = asm.Assembler(0, is_code=True)
        a.emit(enc.nop(), loc="main.عين:3:1")
        a.emit(enc.ret())
        a.emit_words(enc.mov_imm(0, 1), loc=("main.عين", 4))
        self.assertEqual(a.locations, {0: "main.عين:3:1", 8: ("main.عين", 4)})

    def test_adrp_add_sym(self) -> None:
        a = asm.Assembler(0, is_code=True)
        self.assertEqual(a.adrp_add_sym(3, "msg", 8), 0)
        self.assertEqual([(f.offset, f.kind, f.addend) for f in a.fixups],
                         [(0, asm.FIXUP_PAGE21, 8), (4, asm.FIXUP_LO12, 8)])


# --------------------------------------------------------------------------- #
# Finding 14 (minor): register 31 is SP or ZR depending on the class           #
# --------------------------------------------------------------------------- #

class TestRegister31(unittest.TestCase):
    def test_the_zero_register_forms_are_unchanged_by_default(self) -> None:
        # tests/test_arm64_roundtrip.py sweeps these with every register, 31
        # included, so 31 must keep meaning ZR unless the caller asks otherwise.
        self.assertEqual(enc.mov_reg(31, 1), enc.orr_reg(31, 31, 1))
        self.assertEqual(enc.cmp_reg(31, 1), enc.subs_reg(31, 31, 1))
        self.assertEqual(enc.add_reg(31, 31, 1), 0x8B0103FF)   # add xzr, xzr, x1

    def test_zr_false_rejects_the_stack_pointer_mistakes(self) -> None:
        with self.assertRaisesRegex(ValueError, "mov_sp"):
            enc.mov_reg(31, 1, zr=False)
        with self.assertRaisesRegex(ValueError, "subs_ext"):
            enc.cmp_reg(31, 1, zr=False)
        with self.assertRaisesRegex(ValueError, "add_ext"):
            enc.add_reg(31, 31, 1, zr=False)
        with self.assertRaisesRegex(ValueError, "sub_ext"):
            enc.sub_reg(31, 1, 2, zr=False)

    def test_zr_false_still_allows_the_legitimate_zero_register_uses(self) -> None:
        self.assertEqual(enc.mov_reg(0, 31, zr=False), enc.mov_reg(0, 31))
        self.assertEqual(enc.cmp_reg(0, 31, zr=False), enc.cmp_reg(0, 31))
        self.assertEqual(enc.sub_reg(0, 31, 1, zr=False), enc.neg(0, 1))

    def test_the_correct_stack_pointer_forms(self) -> None:
        # add sp, sp, x1, uxtx: op 0, S 0, 01011, opt 001, Rm 1, option 011,
        # imm3 000, Rn 31, Rd 31.
        self.assertEqual(enc.add_ext(31, 31, 1, "UXTX"), 0x8B2163FF)
        self.assertEqual(enc.mov_sp(0, 31), enc.add_imm(0, 31, 0))


# --------------------------------------------------------------------------- #
# Finding 15: an independent oracle for the logical immediates and goldens     #
# --------------------------------------------------------------------------- #

def _highest_set_bit(value: int) -> int:
    return value.bit_length() - 1


def _replicate(pattern: int, esize: int, width: int) -> int:
    out = 0
    for shift in range(0, width, esize):
        out |= pattern << shift
    return out & ((1 << width) - 1)


def _decode_bit_masks(n: int, imms: int, immr: int, width: int) -> Optional[int]:
    """Arm ARM ``DecodeBitMasks(N, imms, immr, TRUE, M)`` -- wmask, or None if UNDEFINED.

    Written from the pseudocode for this test alone; it shares no code and no
    field layout with :func:`ain.backend.arm64.encoder.encode_logical_imm`.
    """
    length = _highest_set_bit((n << 6) | ((~imms) & 0x3F))
    if length < 1 or (1 << length) > width:
        return None
    levels = (1 << length) - 1
    if (imms & levels) == levels:  # immediate = TRUE forbids the all-ones element
        return None
    s = imms & levels
    r = immr & levels
    esize = 1 << length
    welem = (1 << (s + 1)) - 1
    rotated = ((welem >> r) | (welem << (esize - r))) & ((1 << esize) - 1) if r else welem
    return _replicate(rotated, esize, width)


class TestLogicalImmediateOracle(unittest.TestCase):
    """``encode_logical_imm`` against an independent ``DecodeBitMasks``."""

    def _encodable(self, width: int) -> dict:
        table = {}
        for n in ((0, 1) if width == 64 else (0,)):
            for immr in range(64):
                for imms in range(64):
                    value = _decode_bit_masks(n, imms, immr, width)
                    if value is not None:
                        table.setdefault(value, (n, immr, imms))
        return table

    def test_every_encodable_value_round_trips(self) -> None:
        for width, is64 in ((64, True), (32, False)):
            table = self._encodable(width)
            self.assertGreater(len(table), 1200 if width == 32 else 5000)
            for value in table:
                with self.subTest(width=width, value=hex(value)):
                    fields = enc.encode_logical_imm(value, is64)
                    self.assertIsNotNone(fields, hex(value))
                    n, immr, imms = fields  # type: ignore[misc]
                    self.assertEqual(_decode_bit_masks(n, imms, immr, width), value)
                    if width == 32:
                        self.assertEqual(n, 0, "N must be 0 for the 32-bit form")

    def test_non_encodable_values_are_rejected(self) -> None:
        rng = random.Random(0xA1A1)
        for width, is64 in ((64, True), (32, False)):
            table = self._encodable(width)
            mask = (1 << width) - 1
            tried = 0
            for _ in range(4000):
                value = rng.getrandbits(width) & mask
                if value in table:
                    continue
                tried += 1
                with self.subTest(width=width, value=hex(value)):
                    self.assertIsNone(enc.encode_logical_imm(value, is64))
            self.assertGreater(tried, 100)
            self.assertIsNone(enc.encode_logical_imm(0, is64))
            self.assertIsNone(enc.encode_logical_imm(mask, is64), "all ones is not encodable")


#: Words recalled from real assembler output and re-derived from the encoding
#: diagrams; the table shares nothing with tests/arm64_decoder.py.
GOLDEN: List[Tuple[str, int, object]] = [
    ("orr x0, xzr, #0x5555555555555555", 0xB200F3E0, lambda: enc.orr_imm(0, 31, 0x5555555555555555)),
    ("orr x0, xzr, #0xffffffff", 0xB2407FE0, lambda: enc.orr_imm(0, 31, 0xFFFFFFFF)),
    ("movn w0, #0", 0x12800000, lambda: enc.movn(0, 0, 0, False)),
    ("movn w0, #0xfffe", 0x129FFFC0, lambda: enc.movn(0, 0xFFFE, 0, False)),
    ("add x0, x1, #5, lsl #12", 0x91401420, lambda: enc.add_imm(0, 1, 5, lsl12=True)),
    ("add x0, x1, #5", 0x91001420, lambda: enc.add_imm(0, 1, 5)),
    ("fcvtzs x0, s0", 0x9E380000, lambda: enc.fcvtzs(0, 0, is_double=False, int64=True)),
    ("fcvtzs w0, d0", 0x1E780000, lambda: enc.fcvtzs(0, 0, is_double=True, int64=False)),
    ("scvtf d0, w0", 0x1E620000, lambda: enc.scvtf(0, 0, is_double=True, int64=False)),
    ("blr x16", 0xD63F0200, lambda: enc.blr(16)),
    ("ldr x16, [x16]", 0xF9400210, lambda: enc.ldr_imm(16, 16, 0, 8)),
    ("adrp x16, .", 0x90000010, lambda: enc.adrp(16, 0)),
    ("b.ne .+8", 0x54000041, lambda: enc.b_cond("ne", 2)),
    ("cbnz x3, .+8", 0xB5000043, lambda: enc.cbnz(3, 2)),
    ("tbnz x3, #40, .+8", 0xB7400043, lambda: enc.tbnz(3, 40, 2)),
    ("b .+4194304", 0x14100000, lambda: enc.b(1 << 20)),
    ("add sp, sp, x1, uxtx", 0x8B2163FF, lambda: enc.add_ext(31, 31, 1, "UXTX")),
    ("ldur x0, [x29, #-8]", 0xF85F83A0, lambda: asm.ldr_any(0, 29, -8)),
    ("str s2, [x1, #16]", 0xBD001022, lambda: asm.str_fp_any(2, 1, 16, 4)),
]


class TestGoldenWords(unittest.TestCase):
    def test_golden(self) -> None:
        for text, expected, thunk in GOLDEN:
            with self.subTest(text=text):
                self.assertEqual(thunk(), expected, f"{text}: {thunk():#010x} != {expected:#010x}")  # type: ignore[operator]


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
