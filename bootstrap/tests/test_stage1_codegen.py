"""The stage-1 arm64 code generator (written in عين-٠), end to end and against stage 0.

``مترجم/أدوات/اطلّع_كود.عين`` builds a :mod:`ain.program`-shaped program **by
hand** -- the stage-1 checker is still being written, so there is no front end to
lean on -- generates arm64 code for it with ``مترجم/مولّد.عين``, links it with
``مترجم/ملف_تنفيذي.عين`` and writes a real PE::

    اطلّع_كود.exe أهلا out.exe [listing.txt]

Nine programs are built, each one adding a piece of the lowering table of
Part 6 §5:

============  =========================================================
``أهلا``      a string literal and ``اطبع`` -- prologue, frame, ``__ain_write``
``حساب``      ``٧ * ٦ + ٥`` with overflow traps, a ``خلي``, an interpolated int
``حلقة``      ``لكل`` over a range, an assignment, a call to another function
``هيكل``      a struct literal, field offsets, two field reads
``شوف``       a tagged union value and a ``شوف`` with a payload binding
``شرط``       ``لو``/``والا``, a ``طول ما`` loop, and a ``بعدين`` replayed at exit
``مصفوفة``    an array literal, a checked index, ``.طول``, a slice, a slice index
``اختياري``   ``فيه(س)``, ``أكيد``, ``مفيش`` and ``والا``
``فخ``        a division by zero: the trap table, ``__ain_trap``, exit code 3
============  =========================================================

Two independent things are asserted:

1. **The executables run** and print exactly what the program says (this needs a
   Windows arm64 host; elsewhere only the build is checked).
2. **The instruction words agree with stage 0.**  For ``أهلا`` and ``حساب`` the
   same program is built again against :mod:`ain.program` and emitted by
   :class:`ain.codegen.FnEmitter`; the words of ``ابدأ`` must be identical.  Any
   difference is rendered through ``tests/arm64_decoder.py``, an independent
   disassembler that neither generator was written from.

The runtime routines (``__ain_write`` and friends) are supplied by the tool
itself: ``مترجم/بيئة_التشغيل.عين`` is being written concurrently, and the code
generator only ever calls those symbols by name, so a hand-written stand-in in
the tool is enough to prove the generated code end to end.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
# Both spellings of the run (``unittest discover -s tests`` and
# ``python -m unittest tests.test_stage1_codegen``) must find the siblings.
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import arm64_decoder  # noqa: E402  (independent disassembler)
from ain import ast, codegen, types  # noqa: E402
from ain import driver  # noqa: E402
from ain.check import DividePlan, LocalRef, PrintCall  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.program import (  # noqa: E402
    FnInstance,
    LocalSlot,
    Program,
    TrapKind,
    WritePiece,
    WriteValue,
)
from ain.source import Span  # noqa: E402

from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
TOOL = os.path.join(STAGE1, "أدوات", "اطلّع_كود.عين")
GENERATOR = os.path.join(STAGE1, "مولّد.عين")
ANNOTATIONS = os.path.join(STAGE1, "تعليقات.عين")
TIMEOUT = 120.0

SPAN = Span(0, 0, 0)

#: ``(kind, expected stdout, expected exit code)``
PROGRAMS = (
    ("أهلا", "أهلا يا دنيا\n", 0),
    ("حساب", "س = 47\n", 0),
    ("حلقة", "المجموع = 45\n", 0),
    ("هيكل", "س=3 ص=4\n", 0),
    ("شوف", "دايرة نق=7\n", 0),
)

#: The one program that ends in a trap: message on stderr, exit code 3.
TRAP_PROGRAM = ("فخ", "برنامج:3:5: قسمة على صفر\n", 3)


# --------------------------------------------------------------------------- #
# The same programs, built against stage 0                                     #
# --------------------------------------------------------------------------- #


def stage0_words(build) -> list[int]:
    """Emit one hand-built function with stage 0 and return its instruction words."""
    prog = Program()
    fn = build(prog)
    prog.functions.append(fn)
    diags = DiagnosticBag()
    gen = codegen.Generator(prog, diags)
    codegen.FnEmitter(gen, fn).run()
    if len(diags):
        raise AssertionError(f"مولّد المرحلة صفر اشتكى: {[d.message for d in diags]}")
    data = gen.text.finalize()
    return [int.from_bytes(data[i : i + 4], "little") for i in range(0, len(data), 4)]


def build_hello(prog: Program) -> FnInstance:
    """``دالة ابدأ() { اطبع("أهلا يا دنيا") }``"""
    message = "أهلا يا دنيا\n"
    sid = prog.strings.intern(message)
    call = ast.Call(SPAN, callee=ast.Ident(SPAN, path=["اطبع"]))
    call.ty = types.UNIT
    call.resolved = PrintCall([WritePiece(sid, len(message.encode("utf-8")))])
    body = ast.Block(SPAN, stmts=[ast.ExprStmt(SPAN, expr=call)])
    body.ty = types.UNIT
    return FnInstance(
        symbol="ابدأ",
        module="",
        name="ابدأ",
        sig=types.FnType(params=[], ret=types.UNIT),
        decl=None,
        body=body,
        is_entry=True,
    )


def build_arith(prog: Program) -> FnInstance:
    """``دالة ابدأ() { خلي س = ٧ * ٦ + ٥ ؛ اطبع("س = {س}") }``"""
    i64 = types.S64
    fn = FnInstance(
        symbol="ابدأ",
        module="",
        name="ابدأ",
        sig=types.FnType(params=[], ret=types.UNIT),
        decl=None,
        body=None,
        is_entry=True,
    )
    slot = LocalSlot(index=0, name="س", ty=i64)
    fn.locals.append(slot)
    mul_trap = prog.traps.add(TrapKind.OVERFLOW, SPAN)
    add_trap = prog.traps.add(TrapKind.OVERFLOW, SPAN)

    def lit(value: int) -> ast.IntLit:
        node = ast.IntLit(SPAN, value=value)
        node.ty = i64
        return node

    mul = ast.Binary(SPAN, op=ast.BinaryOp.MUL, left=lit(7), right=lit(6))
    mul.ty = i64
    mul.resolved = mul_trap
    add = ast.Binary(SPAN, op=ast.BinaryOp.ADD, left=mul, right=lit(5))
    add.ty = i64
    add.resolved = add_trap

    target = ast.BindTarget(SPAN, name="س")
    target.resolved = slot
    let = ast.Let(SPAN, binds=[target], value=add)

    name = ast.Ident(SPAN, path=["س"])
    name.ty = i64
    name.resolved = LocalRef(slot)
    head = prog.strings.intern("س = ")
    tail = prog.strings.intern("\n")
    call = ast.Call(SPAN, callee=ast.Ident(SPAN, path=["اطبع"]))
    call.ty = types.UNIT
    call.resolved = PrintCall(
        [
            WritePiece(head, len("س = ".encode("utf-8"))),
            WriteValue(name, i64, 10),
            WritePiece(tail, 1),
        ]
    )
    body = ast.Block(SPAN, stmts=[let, ast.ExprStmt(SPAN, expr=call)])
    body.ty = types.UNIT
    fn.body = body
    return fn



def build_add(prog: Program) -> FnInstance:
    """``دالة زوّد(أ: ص٦٤، ب: ص٦٤): ص٦٤ { رجّع أ + ب }`` -- parameters and a return."""
    i64 = types.S64
    fn = FnInstance(
        symbol="زوّد",
        module="",
        name="زوّد",
        sig=types.FnType(params=[i64, i64], ret=i64),
        decl=None,
        body=None,
    )
    left_slot = LocalSlot(index=0, name="أ", ty=i64, is_param=True)
    right_slot = LocalSlot(index=1, name="ب", ty=i64, is_param=True)
    fn.params = [left_slot, right_slot]
    fn.locals = [left_slot, right_slot]
    trap = prog.traps.add(TrapKind.OVERFLOW, SPAN)

    def name_of(slot: LocalSlot) -> ast.Ident:
        node = ast.Ident(SPAN, path=[slot.name])
        node.ty = i64
        node.resolved = LocalRef(slot)
        return node

    total = ast.Binary(
        SPAN, op=ast.BinaryOp.ADD, left=name_of(left_slot), right=name_of(right_slot)
    )
    total.ty = i64
    total.resolved = trap
    body = ast.Block(SPAN, stmts=[ast.Return(SPAN, value=total)])
    body.ty = types.UNIT
    fn.body = body
    return fn


def build_trap(prog: Program) -> FnInstance:
    """``دالة ابدأ() { حط ص = ٠ ؛ اطبع("النتيجة = {١٠٠ / ص}") }``"""
    i64 = types.S64
    fn = FnInstance(
        symbol="ابدأ",
        module="",
        name="ابدأ",
        sig=types.FnType(params=[], ret=types.UNIT),
        decl=None,
        body=None,
        is_entry=True,
    )
    slot = LocalSlot(index=0, name="ص", ty=i64, is_mut=True)
    fn.locals.append(slot)
    zero_trap = prog.traps.add(TrapKind.DIVIDE_BY_ZERO, SPAN)
    over_trap = prog.traps.add(TrapKind.DIVIDE_OVERFLOW, SPAN)

    def lit(value: int) -> ast.IntLit:
        node = ast.IntLit(SPAN, value=value)
        node.ty = i64
        return node

    target = ast.BindTarget(SPAN, name="ص")
    target.resolved = slot
    var = ast.Var(SPAN, binds=[target], value=lit(0))

    name = ast.Ident(SPAN, path=["ص"])
    name.ty = i64
    name.resolved = LocalRef(slot)
    div = ast.Binary(SPAN, op=ast.BinaryOp.DIV, left=lit(100), right=name)
    div.ty = i64
    div.resolved = DividePlan(zero_trap, over_trap)

    head = prog.strings.intern("النتيجة = ")
    tail = prog.strings.intern("\n")
    call = ast.Call(SPAN, callee=ast.Ident(SPAN, path=["اطبع"]))
    call.ty = types.UNIT
    call.resolved = PrintCall(
        [
            WritePiece(head, len("النتيجة = ".encode("utf-8"))),
            WriteValue(div, i64, 10),
            WritePiece(tail, 1),
        ]
    )
    body = ast.Block(SPAN, stmts=[var, ast.ExprStmt(SPAN, expr=call)])
    body.ty = types.UNIT
    fn.body = body
    return fn


#: ``kind -> the stage-0 builder for the same function``
DIFFERENTIAL = {
    "أهلا": build_hello,
    "حساب": build_arith,
    "فخ": build_trap,
}

#: ``kind -> (symbol, stage-0 builder)`` for functions other than ``ابدأ``.
DIFFERENTIAL_OTHER = {
    "حلقة": ("زوّد", build_add),
}


# --------------------------------------------------------------------------- #
# Reading the stage-1 listing                                                  #
# --------------------------------------------------------------------------- #


def read_listing(path: str) -> "tuple[dict[str, int], dict[int, int], int]":
    """``(symbol -> offset, offset -> word, .text length)`` from the tool's dump."""
    symbols: dict[str, int] = {}
    words: dict[int, int] = {}
    length = 0
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "text":
                length = int(parts[1])
            elif parts[0] == "sym":
                symbols[parts[2]] = int(parts[1])
            elif parts[0] == "word":
                words[int(parts[1])] = int(parts[2])
    return symbols, words, length


def function_words(path: str, symbol: str, count: int) -> list[int]:
    """``count`` instruction words starting at ``symbol`` in the stage-1 listing."""
    symbols, words, _ = read_listing(path)
    if symbol not in symbols:
        raise AssertionError(f"مفيش رمز «{symbol}» في قايمة المرحلة ١")
    base = symbols[symbol]
    return [words[base + 4 * index] for index in range(count)]


def render(words: "list[int]") -> "list[str]":
    out = []
    for index, word in enumerate(words):
        try:
            text = arm64_decoder.disasm(word)
        except Exception:  # pragma: no cover - the decoder never raises in practice
            text = "?"
        out.append(f"  [{index:2}] 0x{word:08X}  {text}")
    return out


def report(expected: "list[int]", got: "list[int]") -> str:
    lines = []
    if len(expected) != len(got):
        lines.append(f"عدد الكلمات مختلف: المرحلة صفر {len(expected)}، المرحلة ١ {len(got)}")
    limit = min(len(expected), len(got))
    for index in range(limit):
        if expected[index] == got[index]:
            continue
        lines.append(f"الكلمة رقم {index}:")
        lines.append("  المرحلة صفر:" + render([expected[index]])[0][6:])
        lines.append("  المرحلة ١  :" + render([got[index]])[0][6:])
    if not lines:
        return ""
    lines.append("")
    lines.append("المرحلة صفر كاملة:")
    lines.extend(render(expected))
    lines.append("المرحلة ١ كاملة:")
    lines.extend(render(got))
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The test case                                                                #
# --------------------------------------------------------------------------- #


class Stage1Codegen(unittest.TestCase):
    maxDiff = None
    _exe: "str | None" = None
    _dir: "str | None" = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        for path in (GENERATOR, ANNOTATIONS, TOOL):
            if not os.path.isfile(path):
                raise unittest.SkipTest(f"مفيش {path}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-codegen-")
        cls._dir = cls._tmp.name
        exe = os.path.join(cls._dir, "اطلّع_كود.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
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

    def emit(self, kind: str) -> "tuple[str, str]":
        """Generate ``kind``; return ``(exe path, listing path)``."""
        assert self._exe and self._dir
        out = os.path.join(self._dir, f"{kind}.exe")
        listing = os.path.join(self._dir, f"{kind}.txt")
        completed = subprocess.run(
            [self._exe, kind, out, listing], capture_output=True, timeout=TIMEOUT
        )
        stderr = completed.stderr.decode("utf-8", "replace")
        self.assertEqual(completed.returncode, 0, f"اطلّع_كود {kind}: {stderr[:2000]}")
        self.assertEqual(stderr, "", f"اطلّع_كود {kind} كتبت على مجرى الأخطاء: {stderr[:2000]}")
        self.assertTrue(os.path.isfile(out), f"اطلّع_كود {kind} مكتبتش الصورة")
        self.assertTrue(os.path.isfile(listing), f"اطلّع_كود {kind} مكتبتش القايمة")
        return out, listing

    def run_image(self, path: str) -> "subprocess.CompletedProcess[bytes]":
        return subprocess.run([path], capture_output=True, timeout=TIMEOUT)

    # -- tests ------------------------------------------------------------- #

    def test_tool_builds(self) -> None:
        """مولّد.عين and تعليقات.عين still compile with stage 0."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_every_program_generates(self) -> None:
        """Every program produces an image and a listing, on any host."""
        for kind, _, _ in PROGRAMS + (TRAP_PROGRAM,):
            with self.subTest(kind=kind):
                out, listing = self.emit(kind)
                symbols, words, length = read_listing(listing)
                self.assertIn("ابدأ", symbols)
                self.assertIn("__ain_start", symbols)
                self.assertGreater(length, 0)
                self.assertEqual(length % 4, 0)
                self.assertEqual(len(words), length // 4)

    def test_programs_run(self) -> None:
        """Each generated executable prints exactly what its program says."""
        if not can_run():
            self.skipTest("تشغيل ملف PE محتاج ويندوز على arm64")
        for kind, expected, code in PROGRAMS:
            with self.subTest(kind=kind):
                out, _ = self.emit(kind)
                done = self.run_image(out)
                self.assertEqual(
                    done.stdout.decode("utf-8", "replace"),
                    expected,
                    f"{kind}: الخرج مش زي المتوقع (stderr: "
                    f"{done.stderr.decode('utf-8', 'replace')[:400]})",
                )
                self.assertEqual(done.returncode, code, f"{kind}: كود الخروج")

    def test_trap_program_traps(self) -> None:
        """A division by zero prints its trap line on stderr and exits with 3."""
        if not can_run():
            self.skipTest("تشغيل ملف PE محتاج ويندوز على arm64")
        kind, expected, code = TRAP_PROGRAM
        out, _ = self.emit(kind)
        done = self.run_image(out)
        self.assertEqual(done.stdout, b"", "الفخ ماكانش المفروض يطبع أي حاجة على الخرج")
        self.assertEqual(done.stderr.decode("utf-8", "replace"), expected)
        self.assertEqual(done.returncode, code)

    def test_hello_matches_stage0(self) -> None:
        """``ابدأ`` of ``أهلا``: identical instruction words to stage 0."""
        _, listing = self.emit("أهلا")
        expected = stage0_words(DIFFERENTIAL["أهلا"])
        got = function_words(listing, "ابدأ", len(expected))
        self.assertEqual(got, expected, "\n" + report(expected, got))

    def test_arithmetic_matches_stage0(self) -> None:
        """``ابدأ`` of ``حساب``: overflow traps, a local, an interpolated int."""
        _, listing = self.emit("حساب")
        expected = stage0_words(DIFFERENTIAL["حساب"])
        got = function_words(listing, "ابدأ", len(expected))
        self.assertEqual(got, expected, "\n" + report(expected, got))

    def test_divide_matches_stage0(self) -> None:
        """``ابدأ`` of ``فخ``: the zero test, the ``MIN / -1`` test, both traps."""
        _, listing = self.emit("فخ")
        expected = stage0_words(DIFFERENTIAL["فخ"])
        got = function_words(listing, "ابدأ", len(expected))
        self.assertEqual(got, expected, "\n" + report(expected, got))

    def test_callee_matches_stage0(self) -> None:
        """``زوّد`` of ``حلقة``: two parameters spilled, an overflow-checked add,
        and the result placed the way the ABI wants it."""
        _, listing = self.emit("حلقة")
        symbol, build = DIFFERENTIAL_OTHER["حلقة"]
        expected = stage0_words(build)
        got = function_words(listing, symbol, len(expected))
        self.assertEqual(got, expected, "\n" + report(expected, got))

    def test_every_word_decodes(self) -> None:
        """Every word the stage-1 generator emits is a real arm64 instruction."""
        for kind, _, _ in PROGRAMS + (TRAP_PROGRAM,):
            with self.subTest(kind=kind):
                _, listing = self.emit(kind)
                _, words, _ = read_listing(listing)
                unknown = []
                for offset in sorted(words):
                    text = arm64_decoder.disasm(words[offset])
                    if "unknown" in text:
                        unknown.append(f"0x{offset:04X}: 0x{words[offset]:08X} {text}")
                self.assertEqual(unknown, [], f"{kind}: كلمات ما اتفكّكتش:\n" + "\n".join(unknown))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
