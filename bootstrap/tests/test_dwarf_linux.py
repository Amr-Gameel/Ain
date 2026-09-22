"""DWARF on Linux, judged by readers we did not write: readelf, gdb and addr2line.

D-18 moved DWARF out of M7 because nothing on the Windows host could read it,
and a binary format written without a reader comes out wrong in silence.  WSL
has all three GNU readers, so this is where it is checked -- by asking them.

What ``--معلومات_تصحيح`` writes (``مترجم/دوارف.عين``): DWARF 4 with one
compile unit, a subprogram per emitted function (name, decl file and line,
address and length), ``.debug_ranges``, and a line table whose rows are the
statements the IR selector emitted.  Addresses are relocations the ELF writer
resolves, so the table is built without knowing where anything lands.

The checks
----------
1. **The line table says what the source says.**  readelf's decoded table for a
   small program lists, per function, exactly the lines that hold statements.
2. **gdb stops on source lines and walks the stack.**  A breakpoint on a
   function lands on its first statement (after the prologue, as for C), a
   breakpoint on ``file:line`` lands on that line, ``next`` moves one line, and
   ``bt`` names the caller at the line of the call.  ``addr2line`` agrees.
3. **The compiler itself, under gdb.**  The Linux compiler is built with
   DWARF; gdb stops in its lexer while it checks a file, and for every frame of
   the backtrace the *source line gdb reports contains a call to the function
   one frame in*.  That relation is between our line table, gdb's own
   frame-pointer unwinding and the source text -- none of which can agree by
   accident across a dozen files and five frames.
4. **It changes nothing it should not.**  Without the flag gdb finds no line
   information at all (so the lines above came from our DWARF and nothing
   else), and every loaded segment is byte-identical with and without it.
5. **x86-64** produces the same line sequences (readelf reads any ELF).
"""

from __future__ import annotations

import os
import re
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

from test_spec_samples import stage0_build  # noqa: E402
from test_elf_smoke import wsl_available, wsl_path  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_لينكس")
TIMEOUT = 1200.0

PROGRAM = """\
دالة ضعف(س: ص٦٤): ص٦٤ {
    خلي ن = س * ٢
    رجّع ن
}

دالة ابدأ() {
    خلي أ = ٢١
    خلي ب = ضعف(أ)
    لو ب > ٤٠ {
        اطبع("{ب}")
    }
    اطبع("خلصنا")
}
"""

#: The statement lines of each function, in address order.  The first entry is
#: the declaration: the prologue is attributed to it.
LINES = {"ضعف": [1, 2, 3], "ابدأ": [6, 7, 8, 9, 10, 12]}

#: How the compiler spells a name in a symbol: hamza folded, shadda dropped.
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ئ": "ي", "ؤ": "و", "ّ": None})


def fold(text: str) -> str:
    return text.translate(FOLD)


def sections(text: str) -> "dict[str, str]":
    """Split script output on ``==== name ====`` markers."""
    parts: "dict[str, str]" = {}
    name = ""
    for line in text.split("\n"):
        mark = re.fullmatch(r"==== (\S+) ====", line.strip())
        if mark:
            name = mark.group(1)
            parts[name] = ""
        elif name:
            parts[name] += line + "\n"
    return parts


def decoded_sequences(text: str) -> "list[list[int]]":
    """Line numbers of each sequence in ``readelf --debug-dump=decodedline``."""
    sequences: "list[list[int]]" = []
    current: "list[int]" = []
    for line in text.split("\n"):
        row = re.match(r"^\S.*?\s+(\d+|-)\s+0x[0-9a-f]+(?:\s|$)", line)
        if not row or line.startswith("File name") or line.startswith("CU:"):
            continue
        if row.group(1) == "-":
            sequences.append(current)
            current = []
        else:
            current.append(int(row.group(1)))
    return sequences


def loaded_segments(image: bytes) -> "list[tuple[int, bytes]]":
    """``(vaddr, file bytes)`` of every ``PT_LOAD``.

    The first segment maps the ELF header, and three of its fields describe the
    section headers (``e_shoff``, ``e_shnum``, ``e_shstrndx``) -- which the
    debug sections move.  They are zeroed: nothing at run time reads them.
    """
    image = bytearray(image)
    struct.pack_into("<Q", image, 0x28, 0)
    struct.pack_into("<H", image, 0x3C, 0)
    struct.pack_into("<H", image, 0x3E, 0)
    image = bytes(image)
    phoff = struct.unpack_from("<Q", image, 0x20)[0]
    phnum = struct.unpack_from("<H", image, 0x38)[0]
    out = []
    for i in range(phnum):
        base = phoff + i * 56
        p_type = struct.unpack_from("<I", image, base)[0]
        if p_type != 1:
            continue
        offset, vaddr, _, filesz = struct.unpack_from("<QQQQ", image, base + 8)
        out.append((vaddr, image[offset:offset + filesz]))
    return out


@unittest.skipUnless(sys.platform == "win32", "بيبني من ويندوز وبيسأل قرّاء لينكس تحت WSL")
class DwarfOnLinux(unittest.TestCase):
    _tmp = None
    out: "dict[str, str]" = {}

    @classmethod
    def setUpClass(cls) -> None:
        if not wsl_available():
            raise unittest.SkipTest("مفيش لينكس arm64 تحت wsl.exe")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        native = os.path.join(d, "عين.exe")
        ok, text = stage0_build(ENTRY, native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "t.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)

        def build(args: "list[str]", out: str) -> None:
            done = subprocess.run([native, "ابني", *args, "--ناتج", os.path.join(d, out)],
                                  capture_output=True, timeout=TIMEOUT)
            if not os.path.exists(os.path.join(d, out)):
                raise AssertionError(done.stderr.decode("utf-8", "replace")[-3000:])

        # The Linux compiler, with DWARF of its own; and the program for x86-64.
        build([ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY, "--هدف", "لينكس-arm64",
               "--معلومات_تصحيح"], "ain1")
        build([os.path.join(d, "t.عين"), "--مكتبة", LIBRARY, "--هدف", "لينكس-x64",
               "--معلومات_تصحيح"], "t64")

        here, lib = wsl_path(d), wsl_path(LIBRARY)
        gdb = "gdb -nx -batch -ex 'set pagination off' -ex 'set width 0' "
        script = "\n".join([
            "export LANG=C.UTF-8",
            'w=$(mktemp -d) && cd "$w"',
            "cp '%s/ain1' ./ain1 && chmod +x ./ain1 && cp '%s/t.عين' ./t.عين" % (here, here),
            "./ain1 ابني t.عين --مكتبة '%s' --هدف لينكس-arm64 --معلومات_تصحيح --ناتج t" % lib,
            "./ain1 ابني t.عين --مكتبة '%s' --هدف لينكس-arm64 --ناتج t_bare" % lib,
            "./ain1 ابني t.عين --مكتبة '%s' --هدف لينكس-arm64 --معلومات_تصحيح -O1 --ناتج t_o1" % lib,
            "cp t t_bare '%s/'" % here,
            "echo '==== decoded ===='",
            "readelf --debug-dump=decodedline t",
            "echo '==== info-stderr ===='",
            "readelf -wi t 2>&1 >/dev/null",
            "echo '==== x64-decoded ===='",
            "readelf --debug-dump=decodedline '%s/t64'" % here,
            "echo '==== gdb ===='",
            gdb + "-ex \"break 't.ضعف'\" -ex 'break t.عين:12' -ex run -ex bt -ex next "
                  "-ex 'info line' -ex continue -ex bt -ex continue ./t 2>&1",
            "echo '==== locals ===='",
            gdb + "-ex \"break 't.ضعف'\" -ex run -ex next -ex 'info args' -ex 'info locals' -ex up "
                  "-ex 'p أ' ./t 2>&1",
            "echo '==== o1-decoded ===='",
            "readelf --debug-dump=decodedline t_o1",
            "echo '==== o1-gdb ===='",
            gdb + "-ex 'break t.عين:12' -ex run -ex continue ./t_o1 2>&1",
            "echo '==== o1-variables ===='",
            "readelf -wi t_o1 | grep -c 'DW_TAG_variable\\|DW_TAG_formal_parameter'",
            "echo '==== bare ===='",
            gdb + "-ex \"break 't.ضعف'\" -ex run -ex bt -ex continue ./t_bare 2>&1",
            "echo '==== addr2line ===='",
            "a=$(" + gdb + "-ex \"break 't.ضعف'\" -ex run -ex bt ./t 2>&1 "
                "| sed -n 's/^#1  \\(0x[0-9a-f]*\\) in .*/\\1/p')",
            'addr2line -f -e t "$a"',
            "echo '==== compiler ===='",
            gdb + "-ex \"break 'محلل_لفظي.حلل'\" -ex run -ex 'bt 8' -ex kill "
                  "--args ./ain1 افحص t.عين --مكتبة '%s' 2>&1" % lib,
            "echo '==== end ===='",
            'cd / && rm -rf "$w"',
        ]) + "\n"
        path = os.path.join(d, "dwarf.sh")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        done = subprocess.run(["wsl.exe", "-e", "sh", wsl_path(path)], capture_output=True,
                              timeout=TIMEOUT)
        text = done.stdout.decode("utf-8", "replace")
        cls.report = text[-6000:] + done.stderr.decode("utf-8", "replace")[-2000:]
        cls.out = sections(text)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def section(self, name: str) -> str:
        self.assertIn(name, self.out, self.report)
        return self.out[name]

    def test_the_line_table_lists_the_statement_lines(self) -> None:
        sequences = decoded_sequences(self.section("decoded"))
        self.assertIn(LINES["ضعف"], sequences, self.section("decoded"))
        self.assertIn(LINES["ابدأ"], sequences, self.section("decoded"))
        self.assertEqual(self.section("info-stderr").strip(), "", "readelf شكت من .debug_info")

    def test_x64_has_the_same_line_sequences(self) -> None:
        sequences = decoded_sequences(self.section("x64-decoded"))
        self.assertIn(LINES["ضعف"], sequences, self.section("x64-decoded"))
        self.assertIn(LINES["ابدأ"], sequences, self.section("x64-decoded"))

    def test_gdb_stops_on_lines_and_names_the_caller(self) -> None:
        g = self.section("gdb")
        self.assertRegex(g, r"Breakpoint 1, t\.ضعف \(س=21\) at \S*t\.عين:2\n", g)
        self.assertRegex(g, r"#1  0x[0-9a-f]+ in t\.ابدا \(\) at \S*t\.عين:8\n", g)
        # `next` بعد نقطة الوقوف: السطر ٣.
        self.assertRegex(g, r"\n3\t\s*رجّع ن\n", g)
        self.assertRegex(g, r"Breakpoint 2, t\.ابدا \(\) at \S*t\.عين:12\n", g)
        self.assertIn("42\n", g)
        self.assertIn("exited normally", g)

    def test_gdb_shows_arguments_and_locals(self) -> None:
        """ط-١٩ (محرر عين): `DW_TAG_formal_parameter` و`DW_TAG_variable` بأماكنها — `info args` و`info locals`
        بيقولوا القيم، و`print` بالاسم زي ما اتكتب (`أ` مش المطبّع `ا`) في الإطار اللي فوق."""
        g = self.section("locals")
        self.assertRegex(g, r"\nس = 21\n", g)
        self.assertRegex(g, r"\nن = 42\n", g)
        self.assertRegex(g, r"\n\$1 = 21\n", g)
        self.assertNotIn("No symbol table info", g)

    def test_optimised_code_keeps_the_rows_of_the_code_that_survives(self) -> None:
        """ط-٢١: مع `-O1` خريطة السطور كان فيها أول كل دالة بس، فـgdb ماكانش بيقف على سطر جوّه دالة. دلوقتي
        المسار المنخفض بيسجّل صف لما عقدة التعليمة بتتغيّر: اللي التحسين شاله (٧–٩ اتحسبوا وقت الترجمة)
        صفوفه راحت، والباقي موجود — ووقفة على السطر ١٢ بتقف عليه."""
        sequences = decoded_sequences(self.section("o1-decoded"))
        start = [q for q in sequences if q and q[0] == 6]
        self.assertTrue(start, self.section("o1-decoded"))
        self.assertIn(10, start[0], self.section("o1-decoded"))
        self.assertIn(12, start[0], self.section("o1-decoded"))
        g = self.section("o1-gdb")
        self.assertRegex(g, r"Breakpoint 1, t\.ابدا \(\) at \S*t\.عين:12\n", g)
        self.assertIn("exited normally", g)

    def test_no_variables_after_optimisation(self) -> None:
        """مع `-O1` مرور الخانات بيسيب القيمة في رجيستر، فمكان الخانة ممكن يكذب — مفيش متغيرات أحسن."""
        self.assertEqual(self.section("o1-variables").strip(), "0", self.report)

    def test_addr2line_agrees_with_gdb(self) -> None:
        a = self.section("addr2line").split("\n")
        self.assertEqual(a[0], "t.ابدا", a)
        self.assertRegex(a[1], r"t\.عين:8$", a)

    def test_without_the_flag_there_are_no_lines_and_the_code_is_the_same(self) -> None:
        bare = self.section("bare")
        self.assertIn("Breakpoint 1, 0x", bare, bare)
        self.assertNotRegex(bare, r"t\.عين:\d", bare)
        with open(os.path.join(self._tmp.name, "t"), "rb") as handle:
            with_dwarf = handle.read()
        with open(os.path.join(self._tmp.name, "t_bare"), "rb") as handle:
            without = handle.read()
        self.assertIn(b".debug_line", with_dwarf)
        self.assertNotIn(b".debug_line", without)
        self.assertEqual(loaded_segments(with_dwarf), loaded_segments(without))

    def test_the_compiler_under_gdb_every_frame_line_calls_the_frame_inside_it(self) -> None:
        g = self.section("compiler")
        frames = re.findall(r"^#(\d+)\s+(?:0x[0-9a-f]+ in )?(\S+) \(.*\) at (\S+):(\d+)$", g, re.M)
        self.assertGreaterEqual(len(frames), 5, g)
        self.assertEqual(frames[0][1], "محلل_لفظي.حلل", g)
        for (_, inner, _, _), (_, outer, path, line) in zip(frames, frames[1:]):
            # المترجم اتبنى على ويندوز، فمساراته في `DWARF` مسارات ويندوز.
            if not re.match(r"^[A-Za-z]:\\", path):
                path = subprocess.run(["wsl.exe", "-e", "wslpath", "-w", path], capture_output=True,
                                      timeout=30).stdout.decode("utf-8").strip()
            with open(path, encoding="utf-8") as handle:
                text = handle.read().split("\n")[int(line) - 1]
            callee = inner.rsplit(".", 1)[-1]
            self.assertIn(callee, fold(text),
                          "%s:%s في «%s» مافيهوش نداء لـ«%s»" % (path, line, outer, callee))


if __name__ == "__main__":
    unittest.main(verbosity=2)
