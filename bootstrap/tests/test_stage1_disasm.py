"""Differential test: the stage-1 arm64 *disassembler* (written in عين-٠).

``مترجم/مفكّك.عين`` is the inverse of ``مترجم/مرمّز.عين``.  ``مترجم/أدوات/فكّك.عين``
exposes it two ways::

    فكّك.exe --كلمات كلمات.txt   one hex instruction word per line ->
                                 "<mnemonic>\\t<text>\\t<alias>\\t<operands>"
    فكّك.exe --ملخّص برنامج.exe  disassemble the PE's .text, print only the
                                 words it could not decode, then a count line

The ``<operands>`` column is ``key=value`` pairs in a fixed order, using exactly
the operand names ``arm64_decoder.py`` uses, so the two can be compared field by
field.  Three independent things are checked here:

1. **Round trip against the عين encoder.**  ``مترجم/أدوات/اطبع_ترميز.عين``
   encodes the whole deterministic corpus ``test_stage1_encoder`` generates
   (thousands of operand combinations over all 126 instructions the stage-1
   encoder implements); every word it produces is fed back through the عين
   disassembler and the operands that come out must be the ones that went in.
   Zero mismatches is the bar: an encoding is exact.

2. **Agreement with the Python decoder.**  ``bootstrap/tests/arm64_decoder.py``
   was written from the Arm ARM without looking at the encoder.  Every column --
   mnemonic, alias-free text, preferred alias, operands -- must match it, both
   over the encoder's words and over a large deterministic corpus of arbitrary
   32-bit words (which is where the decoder's *rejections* get tested too).

3. **Real generated code.**  The stage-1 compiler is built with stage 0 and its
   own ``.text`` is disassembled: every word must decode to a known instruction,
   and a deterministic sample of it must match the Python decoder.

Building the tools needs stage 0; *running* them needs a Windows arm64 host, so
elsewhere the test compiles them (which still catches a stage-1 source that
stopped compiling) and skips the comparisons.
"""

from __future__ import annotations

import io
import os
import random
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
# ``unittest discover -s tests`` puts HERE on sys.path, ``python -m unittest
# tests.test_stage1_disasm`` does not; insert it either way so the sibling
# helpers below import identically under both.
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

import arm64_decoder  # noqa: E402
from test_programs import HOST_LIBRARY0_FLAGS, can_run  # noqa: E402
from test_stage1_encoder import (  # noqa: E402
    ADDSUB_EXTENDS,
    DECIMAL,
    LDST_EXTENDS,
    MULTIWORD,
    PAIR_MODES,
    SHIFT_NAMES,
    build_corpus,
    spec_line,
)

STAGE1 = os.path.join(PROJECT, "مترجم")
DISASM_TOOL = os.path.join(STAGE1, "أدوات", "فكّك.عين")
ENCODE_TOOL = os.path.join(STAGE1, "أدوات", "اطبع_ترميز.عين")
COMPILER = os.path.join(STAGE1, "عين.عين")
TIMEOUT = 900.0

#: operand keys, in the order ``مفكّك.عين`` writes them
KEYS = (
    "rd", "rn", "rm", "ra", "rt", "rt2", "rs", "is64", "is_double", "imm",
    "imm12", "shift12", "imm16", "shift", "value", "N", "immr", "imms", "lsb",
    "shift_type", "amount", "extend", "scaled", "cond", "offset", "bit", "size",
    "mode", "fp", "form", "src_type", "dst_type", "zero", "nzcv", "option",
    "crm", "crn", "op0", "op1", "op2", "sysreg", "prfop", "fbits", "imm8",
)
KEY_ORDER = {name: i for i, name in enumerate(KEYS)}


def fmt(key: str, value) -> str:
    """One operand value, spelled the way the عين tool spells it."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if key == "value":
        if isinstance(value, float):
            return repr(value)
        return "0x%x" % value
    return str(value)


def render_operands(decoded) -> str:
    """``decoded.operands`` as the عين tool's fourth column."""
    return " ".join(
        "%s=%s" % (key, fmt(key, decoded.operands[key]))
        for key in KEYS
        if key in decoded.operands
    )


def python_line(word: int) -> str:
    """The four columns, as the independent Python decoder sees them."""
    decoded = arm64_decoder.decode(word)
    return "%s\t%s\t%s\t%s" % (
        decoded.mnemonic,
        decoded.text,
        arm64_decoder.alias(decoded),
        render_operands(decoded),
    )


def parse_operands(column: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for piece in column.split():
        key, _, value = piece.partition("=")
        out[key] = value
    return out


# ---------------------------------------------------------------------------
# What every encoder call means, as operands (the round trip's expectations)
# ---------------------------------------------------------------------------

def _bits(is64) -> int:
    return 64 if is64 else 32


def _b(value) -> bool:
    return bool(value)


def _addsub_extend(ext: int, is64) -> str:
    """The encoder's ``8`` means "LSL", which is UXTX for X and UXTW for W."""
    if ext == 8:
        return "UXTX" if is64 else "UXTW"
    return ADDSUB_EXTENDS[ext]


def _mask(value: int, is64) -> int:
    return value & ((1 << _bits(is64)) - 1)


def _size_is64(size: int) -> bool:
    return size == 8


def _log2(size: int) -> int:
    return size.bit_length() - 1


#: ``encoder name -> fields -> the operand keys the decoder must report``.
#: Every one of the 126 instructions is here except ``mov_imm`` (a sequence,
#: whose words are movz/movk and are checked as such) and the three helpers
#: that do not produce an instruction word.
ROUNDTRIP: dict = {}


def _rt(*names):
    def register(fn):
        for name in names:
            ROUNDTRIP[name] = fn
        return fn
    return register


@_rt("movz", "movn", "movk")
def _(f):
    return {"rd": f[0], "imm16": f[1], "shift": f[2], "is64": _b(f[3])}


@_rt("add_imm", "adds_imm", "sub_imm", "subs_imm")
def _(f):
    return {"rd": f[0], "rn": f[1], "imm12": f[2], "shift12": _b(f[3]),
            "is64": _b(f[4])}


@_rt("cmp_imm", "cmn_imm")
def _(f):
    return {"rd": 31, "rn": f[0], "imm12": f[1], "shift12": _b(f[2]),
            "is64": _b(f[3])}


@_rt("mov_sp")
def _(f):
    return {"rd": f[0], "rn": f[1], "imm12": 0, "shift12": False, "is64": _b(f[2])}


@_rt("and_imm", "orr_imm", "eor_imm", "ands_imm")
def _(f):
    return {"rd": f[0], "rn": f[1], "value": _mask(f[2], f[3]), "is64": _b(f[3])}


@_rt("tst_imm")
def _(f):
    return {"rd": 31, "rn": f[0], "value": _mask(f[1], f[2]), "is64": _b(f[2])}


@_rt("sbfm", "bfm", "ubfm")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": f[2], "imms": f[3], "is64": _b(f[4])}


@_rt("lsl_imm")
def _(f):
    n = _bits(f[3])
    return {"rd": f[0], "rn": f[1], "immr": (n - f[2]) % n, "imms": n - 1 - f[2],
            "is64": _b(f[3])}


@_rt("lsr_imm", "asr_imm")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": f[2], "imms": _bits(f[3]) - 1,
            "is64": _b(f[3])}


@_rt("ubfx", "sbfx")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": f[2], "imms": f[2] + f[3] - 1,
            "is64": _b(f[4])}


@_rt("sxtb")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": 0, "imms": 7, "is64": _b(f[2])}


@_rt("sxth")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": 0, "imms": 15, "is64": _b(f[2])}


@_rt("sxtw")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": 0, "imms": 31, "is64": True}


@_rt("uxtb")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": 0, "imms": 7, "is64": False}


@_rt("uxth")
def _(f):
    return {"rd": f[0], "rn": f[1], "immr": 0, "imms": 15, "is64": False}


@_rt("extr")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "lsb": f[3], "is64": _b(f[4])}


@_rt("ror_imm")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[1], "lsb": f[2], "is64": _b(f[3])}


@_rt("adr", "adrp")
def _(f):
    return {"rd": f[0], "imm": f[1]}


@_rt("and_reg", "bic_reg", "orr_reg", "eor_reg", "ands_reg",
     "add_reg", "adds_reg", "sub_reg", "subs_reg")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "shift_type": SHIFT_NAMES[f[3]],
            "amount": f[4], "is64": _b(f[5])}


@_rt("tst_reg", "cmp_reg", "cmn_reg")
def _(f):
    return {"rd": 31, "rn": f[0], "rm": f[1], "shift_type": SHIFT_NAMES[f[2]],
            "amount": f[3], "is64": _b(f[4])}


@_rt("mov_reg", "mvn")
def _(f):
    return {"rd": f[0], "rn": 31, "rm": f[1], "shift_type": "LSL", "amount": 0,
            "is64": _b(f[2])}


@_rt("neg", "negs")
def _(f):
    return {"rd": f[0], "rn": 31, "rm": f[1], "shift_type": "LSL", "amount": 0,
            "is64": _b(f[2])}


@_rt("add_ext", "adds_ext", "sub_ext", "subs_ext")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2],
            "extend": _addsub_extend(f[3], f[5]), "amount": f[4],
            "is64": _b(f[5])}


@_rt("madd", "msub")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "ra": f[3], "is64": _b(f[4])}


@_rt("mul")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "ra": 31, "is64": _b(f[3])}


@_rt("smulh", "umulh")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "is64": True}


@_rt("udiv", "sdiv", "lslv", "lsrv", "asrv", "rorv")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "is64": _b(f[3])}


@_rt("rbit", "rev", "clz")
def _(f):
    return {"rd": f[0], "rn": f[1], "is64": _b(f[2])}


@_rt("csel", "csinc", "csinv")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "cond": f[3], "is64": _b(f[4])}


@_rt("cset")
def _(f):
    return {"rd": f[0], "rn": 31, "rm": 31, "cond": f[1] ^ 1, "is64": _b(f[2])}


@_rt("b", "bl")
def _(f):
    return {"offset": f[0]}


@_rt("b_cond")
def _(f):
    return {"cond": f[0], "offset": f[1]}


@_rt("cbz", "cbnz")
def _(f):
    return {"rt": f[0], "offset": f[1], "is64": _b(f[2])}


@_rt("tbz", "tbnz")
def _(f):
    return {"rt": f[0], "bit": f[1], "offset": f[2]}


@_rt("br", "blr", "ret")
def _(f):
    return {"rn": f[0]}


@_rt("brk")
def _(f):
    return {"imm16": f[0]}


@_rt("nop")
def _(f):
    return {}


@_rt("ldr_imm", "str_imm")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": f[3], "mode": "offset",
            "fp": False, "is64": _size_is64(f[3])}


@_rt("ldr_pre", "str_pre")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": f[3], "mode": "pre",
            "fp": False, "is64": _size_is64(f[3])}


@_rt("ldr_post", "str_post")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": f[3], "mode": "post",
            "fp": False, "is64": _size_is64(f[3])}


@_rt("ldur", "stur")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": f[3],
            "mode": "unscaled", "fp": False, "is64": _size_is64(f[3])}


@_rt("ldr_reg", "str_reg")
def _(f):
    return {"rt": f[0], "rn": f[1], "rm": f[2], "size": f[3], "mode": "reg",
            "fp": False, "is64": _size_is64(f[3]), "scaled": _b(f[4]),
            "extend": LDST_EXTENDS[f[5]],
            "amount": _log2(f[3]) if f[4] else 0}


@_rt("ldrsb")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": 1, "mode": "offset",
            "fp": False, "is64": _b(f[3])}


@_rt("ldrsh")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": 2, "mode": "offset",
            "fp": False, "is64": _b(f[3])}


@_rt("ldrsw")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": 4, "mode": "offset",
            "fp": False, "is64": True}


@_rt("stp", "ldp")
def _(f):
    return {"rt": f[0], "rt2": f[1], "rn": f[2], "imm": f[3],
            "mode": PAIR_MODES[f[4]], "size": 8 if f[5] else 4, "fp": False,
            "is64": _b(f[5])}


@_rt("stp_fp", "ldp_fp")
def _(f):
    return {"rt": f[0], "rt2": f[1], "rn": f[2], "imm": f[3],
            "mode": PAIR_MODES[f[4]], "size": 8 if f[5] else 4, "fp": True,
            "is_double": _b(f[5])}


@_rt("ldr_literal")
def _(f):
    return {"rt": f[0], "offset": f[1], "mode": "literal", "fp": False,
            "is64": _b(f[2]), "size": 8 if f[2] else 4}


@_rt("ldrsw_literal")
def _(f):
    return {"rt": f[0], "offset": f[1], "mode": "literal", "fp": False,
            "is64": True, "size": 4}


@_rt("ldr_literal_fp")
def _(f):
    return {"rt": f[0], "offset": f[1], "mode": "literal", "fp": True,
            "is_double": _b(f[2]), "size": 8 if f[2] else 4}


@_rt("fmul", "fdiv", "fadd", "fsub")
def _(f):
    return {"rd": f[0], "rn": f[1], "rm": f[2], "is_double": _b(f[3])}


@_rt("fneg", "fsqrt")
def _(f):
    return {"rd": f[0], "rn": f[1], "is_double": _b(f[2])}


@_rt("fcmp")
def _(f):
    return {"rn": f[0], "rm": f[1], "is_double": _b(f[2]), "zero": False}


@_rt("fcvt_d2s")
def _(f):
    return {"rd": f[0], "rn": f[1], "src_type": "d", "dst_type": "s"}


@_rt("fcvt_s2d")
def _(f):
    return {"rd": f[0], "rn": f[1], "src_type": "s", "dst_type": "d"}


@_rt("scvtf", "ucvtf")
def _(f):
    return {"rd": f[0], "rn": f[1], "is_double": _b(f[2]), "is64": _b(f[3])}


@_rt("fcvtzs", "fcvtzu")
def _(f):
    return {"rd": f[0], "rn": f[1], "is64": _b(f[2]), "is_double": _b(f[3])}


@_rt("fmov_to_gp")
def _(f):
    return {"rd": f[0], "rn": f[1], "is_double": _b(f[2]), "is64": _b(f[2]),
            "form": "to_gp"}


@_rt("fmov_from_gp")
def _(f):
    return {"rd": f[0], "rn": f[1], "is_double": _b(f[2]), "is64": _b(f[2]),
            "form": "from_gp"}


@_rt("fmov_imm")
def _(f):
    return {"rd": f[0], "is_double": _b(f[3]), "form": "imm",
            "value": float(f[1]) * 2.0 ** f[2]}


@_rt("ldr_fp", "str_fp")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": 8 if f[3] else 4,
            "mode": "offset", "fp": True, "is_double": _b(f[3])}


@_rt("ldur_fp", "stur_fp")
def _(f):
    return {"rt": f[0], "rn": f[1], "imm": f[2], "size": 8 if f[3] else 4,
            "mode": "unscaled", "fp": True, "is_double": _b(f[3])}


# ---------------------------------------------------------------------------
# Arbitrary words: where the decoder's *rejections* get exercised
# ---------------------------------------------------------------------------

def arbitrary_words() -> list[int]:
    """A deterministic corpus of arbitrary 32-bit words.

    Half of it is uniform noise (most of which must come back ``unknown``, and
    must come back unknown on *both* sides); the other half walks every 11-bit
    opcode prefix with random operand bits, so each encoding class is entered
    with field combinations no encoder would ever produce.
    """
    rnd = random.Random(20260908)
    words = [rnd.getrandbits(32) for _ in range(20000)]
    for prefix in range(1 << 11):
        for _ in range(32):
            words.append((prefix << 21) | rnd.getrandbits(21))
    return words


def pe_text_words(path: str) -> tuple[int, list[int]]:
    """``(virtual address, instruction words)`` of a PE file's ``.text``."""
    with open(path, "rb") as handle:
        blob = handle.read()
    start = struct.unpack_from("<I", blob, 0x3C)[0]
    assert blob[start:start + 4] == b"PE\0\0", "مش ملف PE"
    sections = struct.unpack_from("<H", blob, start + 6)[0]
    optional = struct.unpack_from("<H", blob, start + 20)[0]
    table = start + 24 + optional
    for i in range(sections):
        entry = table + i * 40
        if blob[entry:entry + 8].rstrip(b"\0") != b".text":
            continue
        virtual_size = struct.unpack_from("<I", blob, entry + 8)[0]
        address = struct.unpack_from("<I", blob, entry + 12)[0]
        raw_size = struct.unpack_from("<I", blob, entry + 16)[0]
        raw = struct.unpack_from("<I", blob, entry + 20)[0]
        count = min(virtual_size, raw_size) if virtual_size else raw_size
        count -= count % 4
        return address, list(struct.unpack_from("<%dI" % (count // 4), blob, raw))
    raise AssertionError("مفيش قسم .text")


def stage0_build(entry: str, out_path: str) -> None:
    options = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(options, out=buffer)
    rendered = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        raise AssertionError(f"«{os.path.basename(entry)}» مش بيترجم:\n{rendered}")
    with open(out_path, "wb") as handle:
        handle.write(image)


def build_tool(entry: str, out_path: str) -> None:
    """الأداة بالمترجم الجاهز لو فيه (`AIN`، زي البوابة)، وإلا بالمرحلة صفر.

    الأداتين بيتبنوا بمكتبة المرحلة صفر في الحالتين، فالمقارنة هي هي. ومن غيره البوابة ما كانتش
    تقدر تشغّل الحزمة دي: `بمترجم_جاهز` بيبدّل `stage0_build` بـ«انسخ المترجم».
    """
    ready = os.environ.get("AIN")
    if not ready:
        stage0_build(entry, out_path)
        return
    done = subprocess.run([ready, "ابني", entry, "--مكتبة", os.path.join(BOOTSTRAP, "مكتبة٠"), *HOST_LIBRARY0_FLAGS,
                           "--ناتج", out_path],
                          capture_output=True, timeout=TIMEOUT)
    if done.returncode != 0 or not os.path.isfile(out_path):
        err = done.stderr.decode("utf-8", "replace")[-2000:]
        raise AssertionError(f"«{os.path.basename(entry)}» مش بيتبني: {err}")


class Stage1Disassembler(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _disasm: str | None = None
    _encode: str | None = None
    _cases: list = []
    _words: list[int] = []

    @classmethod
    def setUpClass(cls) -> None:
        for tool in (DISASM_TOOL, ENCODE_TOOL):
            if not os.path.isfile(tool):
                raise unittest.SkipTest(f"مفيش {tool}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-dis-")
        cls._disasm = os.path.join(cls._tmp.name, "فكّك.exe")
        build_tool(DISASM_TOOL, cls._disasm)
        cls._encode = os.path.join(cls._tmp.name, "اطبع_ترميز.exe")
        build_tool(ENCODE_TOOL, cls._encode)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # ------------------------------------------------------------------

    def disassemble(self, words) -> list[str]:
        """Run the عين tool over ``words``; one output line per word."""
        assert self._tmp is not None and self._disasm is not None
        spec = os.path.join(self._tmp.name, "كلمات.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("".join("%08x\n" % word for word in words))
        done = subprocess.run(
            [self._disasm, "--كلمات", spec], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            done.returncode,
            0,
            f"الأداة وقعت: {done.stderr.decode('utf-8', 'replace')[:600]}",
        )
        lines = done.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
        while lines and not lines[-1]:
            lines.pop()
        self.assertEqual(len(lines), len(words), "عدد سطور الخرج مختلف عن عدد الكلمات")
        return lines

    def encoder_corpus(self) -> tuple[list, list[int]]:
        """``(cases, one word per case)`` -- encoded by the **عين** encoder."""
        if self._cases and self._words:
            return self._cases, self._words
        assert self._tmp is not None and self._encode is not None
        accepted, _expected, _rejected = build_corpus()
        cases = [
            (name, fields)
            for name, fields in accepted
            if name not in DECIMAL and name not in MULTIWORD
        ]
        spec = os.path.join(self._tmp.name, "حالات.txt")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write("".join(spec_line(n, f) + "\n" for n, f in cases))
        done = subprocess.run(
            [self._encode, spec], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            done.returncode,
            0,
            f"المرمّز وقع: {done.stderr.decode('utf-8', 'replace')[:600]}",
        )
        lines = done.stdout.decode("utf-8").replace("\r\n", "\n").split("\n")
        while lines and not lines[-1]:
            lines.pop()
        self.assertEqual(len(lines), len(cases))
        kept: list = []
        words: list[int] = []
        for case, line in zip(cases, lines):
            if line == "-":  # القيمة مش قابلة للترميز (fmov_imm بره المدى)
                continue
            kept.append(case)
            words.append(int(line, 16))
        type(self)._cases = kept
        type(self)._words = words
        return kept, words

    # ------------------------------------------------------------------

    def test_tools_build(self) -> None:
        """The disassembler and everything it imports still compile."""
        self.assertTrue(self._disasm and os.path.isfile(self._disasm))
        self.assertTrue(self._encode and os.path.isfile(self._encode))

    def test_round_trip_through_the_ain_encoder(self) -> None:
        """Encode with مرمّز.عين, decode with مفكّك.عين, get the operands back.

        This is the acceptance test the module exists for: the two modules are
        inverses, they were written from the same manual but not from each
        other, and every operand that goes into an encoding has to come back
        out of the decoding unchanged.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        cases, words = self.encoder_corpus()
        self.assertGreater(len(cases), 3000, "الفهرس المفروض فيه آلاف الحالات")
        lines = self.disassemble(words)

        checked = 0
        covered: set[str] = set()
        wrong: list[str] = []
        for (name, fields), word, line in zip(cases, words, lines):
            build = ROUNDTRIP.get(name)
            if build is None:
                continue
            want = build(list(fields))
            got = parse_operands(line.split("\t")[3])
            checked += 1
            covered.add(name)
            for key, value in sorted(want.items(), key=lambda kv: KEY_ORDER[kv[0]]):
                if got.get(key) != fmt(key, value):
                    wrong.append(
                        f"{spec_line(name, fields)} -> {word:08x} ({line.split(chr(9))[2]})"
                        f"\n    «{key}»: طلبنا {fmt(key, value)} ورجع {got.get(key)}"
                    )
        self.assertEqual(
            wrong,
            [],
            f"{len(wrong)} وسيط رجع غير اللي دخل:\n" + "\n".join(wrong[:30]),
        )
        self.assertGreater(checked, 3000, "المفروض نفحص آلاف الحالات")
        self.assertEqual(
            sorted(set(ROUNDTRIP) - covered),
            [],
            "فيه تعليمة في جدول الذهاب والجيّة مالهاش ولا حالة",
        )

    def test_no_word_the_encoder_emits_is_unknown(self) -> None:
        """Everything مرمّز.عين can emit, مفكّك.عين can read back."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        cases, words = self.encoder_corpus()
        lines = self.disassemble(words)
        unknown = [
            f"{spec_line(name, fields)} -> {word:08x}"
            for (name, fields), word, line in zip(cases, words, lines)
            if line.split("\t")[0] == "unknown"
        ]
        self.assertEqual(
            unknown, [], "المفكّك مش عارف الكلمات دي:\n" + "\n".join(unknown[:20])
        )

    def test_matches_the_python_decoder_on_the_encoder_corpus(self) -> None:
        """Mnemonic, text, alias and operands, against the independent decoder."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        cases, words = self.encoder_corpus()
        lines = self.disassemble(words)
        mismatches = [
            f"{spec_line(name, fields)} -> {word:08x}\n"
            f"    بايثون: {python_line(word)}\n"
            f"    عين   : {line}"
            for (name, fields), word, line in zip(cases, words, lines)
            if python_line(word) != line
        ]
        self.assertEqual(
            mismatches,
            [],
            f"{len(mismatches)} من {len(words)} كلمة مختلفة:\n"
            + "\n".join(mismatches[:20]),
        )

    def test_matches_the_python_decoder_on_arbitrary_words(self) -> None:
        """The same, over words no encoder would produce.

        This is where the *rejections* are tested: a word both sides refuse is
        as much of an agreement as a word both sides decode, and a disassembler
        that guesses instead of refusing shows up here.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        words = arbitrary_words()
        lines = self.disassemble(words)
        mismatches = [
            f"{word:08x}\n    بايثون: {python_line(word)}\n    عين   : {line}"
            for word, line in zip(words, lines)
            if python_line(word) != line
        ]
        self.assertEqual(
            mismatches,
            [],
            f"{len(mismatches)} من {len(words)} كلمة مختلفة:\n"
            + "\n".join(mismatches[:20]),
        )
        known = sum(1 for line in lines if line.split("\t")[0] != "unknown")
        self.assertGreater(known, 20000, "المفروض آلاف الكلمات دي تعليمات صالحة")

    def test_disassembles_the_compilers_own_text(self) -> None:
        """The honest test: two megabytes of real generated code, no unknowns."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        if not os.path.isfile(COMPILER):
            self.skipTest(f"مفيش {COMPILER}")
        assert self._tmp is not None and self._disasm is not None
        exe = os.path.join(self._tmp.name, "عين١.exe")
        ready = os.environ.get("AIN")
        if sys.platform != "win32" and ready:
            # على ماك نسخة المترجم الجاهز `Mach-O`: الأداة بتقرا «PE»، فالمترجم بيتبني لـarm64 صريح.
            built = subprocess.run([ready, "ابني", COMPILER, "--مكتبة", os.path.join(BOOTSTRAP, "مكتبة٠"),
                                    "--هدف", "arm64", "--ناتج", exe], capture_output=True, timeout=TIMEOUT)
            self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[-800:])
        else:
            stage0_build(COMPILER, exe)

        done = subprocess.run(
            [self._disasm, "--ملخّص", exe], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            done.returncode,
            0,
            f"الأداة وقعت: {done.stderr.decode('utf-8', 'replace')[:600]}",
        )
        output = done.stdout.decode("utf-8").replace("\r\n", "\n").strip().split("\n")
        summary = output[-1]
        self.assertTrue(summary.startswith("# تعليمات="), summary)
        total = int(summary.split("تعليمات=")[1].split()[0])
        unknown = int(summary.split("مجهولة=")[1])
        self.assertGreater(total, 200000, "قسم .text المفروض فيه مئات الآلاف")
        self.assertEqual(
            unknown,
            0,
            "فيه كلمات في .text المفكّك مش عارفها:\n" + "\n".join(output[:20]),
        )
        self.assertEqual(
            output[:-1], [], "الوضع الملخّص المفروض يطبع المجهول بس"
        )

        # ... and a deterministic sample of it must read like the Python decoder.
        _address, words = pe_text_words(exe)
        self.assertEqual(len(words), total)
        sample = words[:: max(1, len(words) // 20000)]
        lines = self.disassemble(sample)
        mismatches = [
            f"{word:08x}\n    بايثون: {python_line(word)}\n    عين   : {line}"
            for word, line in zip(sample, lines)
            if python_line(word) != line
        ]
        self.assertEqual(
            mismatches,
            [],
            f"{len(mismatches)} من {len(sample)} كلمة من .text مختلفة:\n"
            + "\n".join(mismatches[:20]),
        )


if __name__ == "__main__":
    unittest.main()
