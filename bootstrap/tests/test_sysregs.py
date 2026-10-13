"""ق-١٩: every AArch64 system-register name, judged against LLVM.

``مترجم/مسجلات_النظام.عين`` is a generated table -- 1252 names, each with its
``op0/op1/CRn/CRm/op2`` and whether it can be read (``mrs``), written
(``msr``) or both.  The assembler and the disassembler both read it.  Before
it existed there were two hand-kept tables, 32 names in the assembler and 14 in
the disassembler, and a kernel had to write ``s3_0_c14_c1_0`` for
``CNTKCTL_EL1``.

LLVM is the oracle here, and nothing in this project descends from it.  Every
possible ``mrs``/``msr`` word (op0 2-3, the rest full range: 65536 words) is
put through ``llvm-objdump --mattr=+all``, and three things must agree with
what it says:

1. **The table** -- same names, same encodings, same directions.  If LLVM grows
   a register, this fails and the generator is re-run.
2. **The assembler** -- every name, in every direction LLVM allows, assembles
   to exactly the word LLVM decodes to that name.  And the direction LLVM
   refuses is refused: ``msr midr_el1`` and ``mrs x0, oslar_el1`` are errors.
3. **The disassembler** -- all 65536 words print exactly as LLVM prints them,
   named or not (``s2_0_c0_c0_0`` for an encoding with no name).

Skipped when the Swift toolchain's clang/llvm-objdump are not installed.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import pe_inspect  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TABLE = os.path.join(STAGE1, "مسجلات_النظام.عين")
DISASM_TOOL = os.path.join(STAGE1, "أدوات", "فكّك.عين")
LIB0 = os.path.join(BOOTSTRAP, "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 900.0

MRS, MSR = 0xD5300000, 0xD5100000
#: ``brk #0x1234`` and ``brk #0x4321`` fence the words under test in ``.text``.
FENCE_START, FENCE_END = 0xD4224680, 0xD4286420


def find_llvm() -> tuple[str, str] | None:
    """``(clang, llvm-objdump)`` from PATH or the Swift toolchain, or ``None``."""
    roots = [os.path.dirname(p) for p in (shutil.which("clang"), shutil.which("llvm-objdump")) if p]
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Swift", "Toolchains")
    if os.path.isdir(base):
        roots += [os.path.join(base, d, "usr", "bin") for d in sorted(os.listdir(base), reverse=True)]
    for root in roots:
        clang = os.path.join(root, "clang.exe" if os.name == "nt" else "clang")
        dump = os.path.join(root, "llvm-objdump.exe" if os.name == "nt" else "llvm-objdump")
        if os.path.isfile(clang) and os.path.isfile(dump):
            return clang, dump
    return None


def every_word() -> list[int]:
    """Every ``mrs`` word, then every ``msr`` word, Rt = x0."""
    words = []
    for base in (MRS, MSR):
        for low in range(1 << 15):  # o0:op1:CRn:CRm:op2 -- bits 19..5
            words.append(base | (low << 5))
    return words


def code_of(word: int) -> int:
    """The table's packing: ``op0<<14 | op1<<11 | CRn<<7 | CRm<<3 | op2``."""
    return ((2 + ((word >> 19) & 1)) << 14) | ((word >> 5) & 0x3FFF)


def word_of(base: int, code: int) -> int:
    """The other way: a table code back into an ``mrs``/``msr`` word with Rt = x0."""
    return base | ((((code >> 14) - 2) << 14 | (code & 0x3FFF)) << 5)


def read_table_code(name: str) -> int:
    return next(code for (n, code) in read_table() if n == name)


def read_table() -> dict[tuple[str, int], str]:
    """The literal in ``الجدول``: one ``name hhhhd`` row per ``\\n`` escape."""
    with open(TABLE, encoding="utf-8") as handle:
        literal = re.search(r'^ثابت الجدول: نص = "(.*)"$', handle.read(), re.M).group(1)
    rows = {}
    for row in literal.split("\\n"):
        m = re.fullmatch(r"([a-z0-9_]+) ([0-9a-f]{4})([rwb])", row)
        if m:
            rows[(m.group(1), int(m.group(2), 16))] = m.group(3)
        elif row:
            raise AssertionError("سطر مش مفهوم في الجدول: " + row)
    return rows


class SystemRegisters(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _llvm_text: list[str] = []
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        tools = find_llvm()
        if tools is None:
            raise unittest.SkipTest("مفيش clang وllvm-objdump")
        clang, dump = tools
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-sysregs-")
        asm = os.path.join(cls._tmp.name, "all.s")
        obj = os.path.join(cls._tmp.name, "all.o")
        with open(asm, "w", encoding="ascii") as handle:
            handle.write(".text\n" + "".join(".inst 0x%08x\n" % w for w in every_word()))
        subprocess.run([clang, "--target=aarch64-linux-gnu", "-c", asm, "-o", obj],
                       check=True, capture_output=True, timeout=TIMEOUT)
        done = subprocess.run([dump, "-d", "--mattr=+all", obj], check=True,
                              capture_output=True, timeout=TIMEOUT)
        text = []
        for line in done.stdout.decode("utf-8").splitlines():
            m = re.search(r"[0-9a-f]{8}\s+(m(?:rs|sr)\s.*)$", line)
            if m:
                text.append(re.sub(r"\s+", " ", m.group(1)).strip().lower())
        if len(text) != len(every_word()):
            raise AssertionError("llvm-objdump ما فكّش كل الكلمات: %d" % len(text))
        cls._llvm_text = text
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, out = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + out)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def llvm_rows(self) -> dict[tuple[str, int], str]:
        """What LLVM names: ``(name, code) -> r|w|b``."""
        seen: dict[tuple[str, int], set] = {}
        for word, text in zip(every_word(), self._llvm_text):
            name = text.split(", ")[1] if text.startswith("mrs") else text.split(" ")[1].rstrip(",")
            if re.fullmatch(r"s\d_\d_c\d+_c\d+_\d", name):
                continue
            seen.setdefault((name, code_of(word)), set()).add("r" if text.startswith("mrs") else "w")
        return {k: ("b" if v == {"r", "w"} else v.pop()) for k, v in seen.items()}

    def build(self, source: str, name: str) -> subprocess.CompletedProcess:
        assert self._tmp and self._exe
        path = os.path.join(self._tmp.name, name + ".عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        # الكلمات بتتقرا من `.text` في صورة PE، فالهدف arm64 بالاسم (على ماك الافتراضي Mach-O).
        return subprocess.run([self._exe, "ابني", path, "--مكتبة", LIBRARY, "--هدف", "arm64", "--ناتج",
                               os.path.join(self._tmp.name, name + ".exe")],
                              capture_output=True, timeout=TIMEOUT)

    def fenced_words(self, name: str) -> list[int]:
        assert self._tmp
        with open(os.path.join(self._tmp.name, name + ".exe"), "rb") as handle:
            data = handle.read()
        for section in pe_inspect.parse_pe(data).sections:
            if section.name == ".text":
                start = section.pointer_to_raw_data
                end = min(start + section.size_of_raw_data, len(data))
                words = [struct.unpack_from("<I", data, at)[0] for at in range(start, end - 3, 4)]
                a = words.index(FENCE_START)
                return words[a + 1 : words.index(FENCE_END, a)]
        return []

    @staticmethod
    def program(lines: list[str]) -> str:
        body = "\n".join("            " + line for line in ["brk #0x1234", *lines, "brk #0x4321"])
        return ("@بدون_مقدمة\nعلى مسؤوليتي دالة كلهم() {\n    @تجميع(\"\"\"\n" + body +
                "\n    \"\"\")\n}\n\nدالة ابدأ() {\n    لو غلط { على مسؤوليتي { كلهم() } }\n}\n")

    # ------------------------------------------------------------------

    def test_the_table_is_what_llvm_says(self) -> None:
        ours, theirs = read_table(), self.llvm_rows()
        self.assertGreater(len(theirs), 1000, "LLVM سمّى أقل من ١٠٠٠ مسجّل؟")
        self.assertEqual(sorted(set(theirs) - set(ours))[:20], [], "LLVM بيعرفهم والجدول لأ")
        self.assertEqual(sorted(set(ours) - set(theirs))[:20], [], "الجدول بيعرفهم وLLVM لأ")
        wrong = [(k, ours[k], theirs[k]) for k in ours if ours[k] != theirs[k]]
        self.assertEqual(wrong[:20], [], "الاتجاه مختلف")

    def test_every_name_assembles_to_llvms_word(self) -> None:
        lines, want = [], []
        for word, text in zip(every_word(), self._llvm_text):
            name = text.split(", ")[1] if text.startswith("mrs") else text.split(" ")[1].rstrip(",")
            if re.fullmatch(r"s\d_\d_c\d+_c\d+_\d", name):
                continue
            lines.append(text)
            want.append(word)
        # الحالة ما بتفرقش: نفس الاسم بحروف كبيرة.
        lines.append("msr CNTKCTL_EL1, x0")
        want.append(word_of(MSR, read_table_code("cntkctl_el1")))
        done = self.build(self.program(lines), "كلهم")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:800])
        got = self.fenced_words("كلهم")
        self.assertEqual(len(got), len(want), "عدد الكلمات مختلف")
        bad = [(lines[i], "%08x" % want[i], "%08x" % got[i]) for i in range(len(want)) if got[i] != want[i]]
        self.assertEqual(bad[:20], [], "كلمات مختلفة عن LLVM")

    def test_the_forbidden_direction_is_refused(self) -> None:
        for line, message in (("msr midr_el1, x0", "للقراية بس"),
                              ("mrs x0, oslar_el1", "للكتابة بس")):
            with self.subTest(line=line):
                done = self.build(self.program([line]), "اتجاه")
                err = done.stderr.decode("utf-8", "replace")
                self.assertNotEqual(done.returncode, 0, "اتقبلت: " + line)
                self.assertIn(message, err)
        # الشكل العام هو المخرج: ما بيتفحصش.
        done = self.build(self.program(["msr s3_0_c0_c0_0, x0"]), "عام")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400])
        self.assertEqual(self.fenced_words("عام"), [word_of(MSR, 3 << 14)])

    def test_the_disassembler_prints_what_llvm_prints(self) -> None:
        assert self._tmp and self._exe
        tool = os.path.join(self._tmp.name, "فكّك.exe")
        # الأداة بتشتغل على المضيف: على ماك `مكتبة٠` (ويندوز) بيبدّل التراكب نظامها.
        host = ["--تراكب", os.path.join(os.path.dirname(LIB0), "تراكب_ماك")] if sys.platform == "darwin" else []
        done = subprocess.run([self._exe, "ابني", DISASM_TOOL, "--مكتبة", LIB0, *host, "--ناتج", tool],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:800])
        spec = os.path.join(self._tmp.name, "كلمات.txt")
        with open(spec, "w", encoding="ascii") as handle:
            handle.write("".join("%08x\n" % w for w in every_word()))
        done = subprocess.run([tool, "--كلمات", spec], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:800])
        ours = [line.split("\t")[1] for line in done.stdout.decode("utf-8").splitlines()]
        self.assertEqual(len(ours), len(self._llvm_text))
        bad = [(w, a, b) for w, a, b in zip(every_word(), self._llvm_text, ours) if a != b]
        self.assertEqual(["%08x llvm=%s عين=%s" % x for x in bad[:20]], [],
                         "%d كلمة مختلفة" % len(bad))


def regenerate() -> None:
    """``--ولّد``: rewrite ``الجدول`` in place from LLVM.  Only that one line changes.

    Run it when ``test_the_table_is_what_llvm_says`` fails because LLVM grew.
    """
    SystemRegisters.setUpClass = classmethod(lambda cls: None)  # no compiler needed
    tools = find_llvm()
    if tools is None:
        raise SystemExit("مفيش clang وllvm-objdump")
    probe = SystemRegisters("test_the_table_is_what_llvm_says")
    with tempfile.TemporaryDirectory(prefix="ain-sysregs-gen-") as tmp:
        clang, dump = tools
        asm, obj = os.path.join(tmp, "all.s"), os.path.join(tmp, "all.o")
        with open(asm, "w", encoding="ascii") as handle:
            handle.write(".text\n" + "".join(".inst 0x%08x\n" % w for w in every_word()))
        subprocess.run([clang, "--target=aarch64-linux-gnu", "-c", asm, "-o", obj], check=True)
        out = subprocess.run([dump, "-d", "--mattr=+all", obj], check=True, capture_output=True)
        SystemRegisters._llvm_text = [
            re.sub(r"\s+", " ", m.group(1)).strip().lower()
            for line in out.stdout.decode("utf-8").splitlines()
            for m in [re.search(r"[0-9a-f]{8}\s+(m(?:rs|sr)\s.*)$", line)] if m
        ]
    rows = sorted(probe.llvm_rows().items())
    literal = "".join("%s %04x%s\\n" % (name, code, d) for (name, code), d in rows)
    with open(TABLE, encoding="utf-8") as handle:
        text = handle.read()
    count = str(len(rows)).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    text = re.sub(r'^ثابت الجدول: نص = ".*"$', lambda _: 'ثابت الجدول: نص = "%s"' % literal, text, flags=re.M)
    text = re.sub(r"^/// الجدول: [٠-٩]+ اسم", "/// الجدول: %s اسم" % count, text, flags=re.M)
    with open(TABLE, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("الجدول: %d اسم" % len(rows))


if __name__ == "__main__":
    if sys.argv[1:] == ["--ولّد"]:
        regenerate()
    else:
        unittest.main()
