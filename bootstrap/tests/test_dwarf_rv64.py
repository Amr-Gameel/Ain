"""ق-١٠ -- ``--معلومات_تصحيح`` على صف ``ريسك٦٤``: DWARF (نسخة ٤، عناوين ٨ بايت) في صورة ELF64.

الصورة بتاخد ``.debug_abbrev/info/line/ranges`` زي ``ريسك٣٢`` (``test_dwarf32``)، والحَكَم قرّاء إحنا ماكتبناهمش:

* ``llvm-dwarfdump --verify`` مالقاش غلط، وجدول السطور بيسمّي ملف المصدر وبيبدأ كل دالة عند سطر تصريحها.
* كل صف في ``--debug-line`` هو نفس السطر اللي ``llvm-objdump -d --line-numbers`` بيحطه قدّام التعليمة دي.
* ``llvm-symbolizer`` بيحوّل عنوان كل صف للدالة و«ملف:سطر»، و``lldb`` (من غير ما يشغّل حاجة: ``image lookup -a``)
  بيقول نفس السطر.
* البايتات المحمّلة زي ما هي بالراية ومن غيرها: التصحيح عمره ما بيغيّر البرنامج.
* ومع ``--كائن`` أو ``--صيغة عويس`` بيترفض بالاسم (الملف الكائني لسه هيتربط، وعويس ليها جدول سطورها).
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

from test_dwarf32 import DECLARED, SOURCE  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
LLVM = "/opt/homebrew/opt/llvm/bin"


def tool(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    path = os.path.join(LLVM, name)
    return path if os.path.isfile(path) else None


def unescape(text: str) -> str:
    """``llvm-dwarfdump`` بيكتب بايتات UTF-8 بالثماني (``\\331\\205``): رجّعها حروف."""
    return re.sub(r"(?:\\[0-7]{3})+", lambda m: bytes(int(o, 8) for o in m.group(0).split("\\")[1:]).decode("utf-8"),
                  text)


def loadable(image: bytes) -> bytes:
    """بايتات كل ``PT_LOAD`` في ELF64 بالترتيب."""
    phoff, = struct.unpack_from("<Q", image, 32)
    phnum, = struct.unpack_from("<H", image, 56)
    out = b""
    for i in range(phnum):
        p_type, _flags, p_offset, _va, _pa, p_filesz = struct.unpack_from("<IIQQQQ", image, phoff + 56 * i)
        if p_type == 1:
            out += image[p_offset:p_offset + p_filesz]
    return out


@unittest.skipUnless(all(tool(t) for t in ("llvm-dwarfdump", "llvm-objdump", "llvm-symbolizer")), "مفيش أدوات LLVM")
class DwarfRv64(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf64-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls.src = os.path.join(cls._tmp.name, "مصحّح.عين")
        with open(cls.src, "w", encoding="utf-8", newline="\n") as f:
            f.write(SOURCE)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, *flags: str) -> "subprocess.CompletedProcess[bytes]":
        assert self._tmp
        return subprocess.run([self._exe, "ابني", self.src, "--مكتبة", LIBRARY, "--هدف", "ريسك٦٤", "--من_غير_مخزن",
                               *flags, "--ناتج", os.path.join(self._tmp.name, name)], capture_output=True, timeout=300)

    def image(self, name: str, *flags: str) -> str:
        assert self._tmp
        done = self.build(name, *flags)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return os.path.join(self._tmp.name, name)

    def run_tool(self, *args: str) -> str:
        done = subprocess.run([tool(args[0]) or args[0], *args[1:]], capture_output=True, timeout=120)
        self.assertEqual(0, done.returncode, (args, done.stderr.decode("utf-8", "replace")))
        return done.stdout.decode("utf-8", "replace")

    def rows(self, elf: str) -> "list[tuple[int, int, bool]]":
        text = unescape(self.run_tool("llvm-dwarfdump", "--debug-line", elf))
        self.assertIn("مصحّح.عين", text)
        return [(int(a, 16), int(line), "end_sequence" in rest)
                for a, line, rest in re.findall(r"^0x([0-9a-f]{16})\s+(\d+)\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+(.*)$",
                                                text, re.M)]

    def check(self, *flags: str) -> None:
        elf = self.image("d%s.elf" % "".join(flags), "--معلومات_تصحيح", *flags)
        plain = self.image("p%s.elf" % "".join(flags), *flags)
        with open(elf, "rb") as a, open(plain, "rb") as b:
            self.assertEqual(loadable(a.read()), loadable(b.read()), "التصحيح غيّر البايتات المحمّلة")
        verify = self.run_tool("llvm-dwarfdump", "--verify", elf)
        self.assertIn("No errors.", verify)
        rows = self.rows(elf)
        live = [(a, line) for a, line, end in rows if not end]
        self.assertGreaterEqual(len(live), 4, rows)
        # كل دالة بتبدأ عند سطر تصريحها: الـsubprogram بـlow_pc وdecl_line، وأول صف عند low_pc بنفس السطر.
        info = unescape(self.run_tool("llvm-dwarfdump", "--debug-info", elf))
        subs = re.findall(r"DW_TAG_subprogram\s+DW_AT_name\s+\(\"([^\"]+)\"\).*?DW_AT_decl_line\s+\((\d+)\)"
                          r".*?DW_AT_low_pc\s+\(0x([0-9a-f]+)\)", info, re.S)
        names = {}
        for name, decl, low in subs:
            names[name.rsplit(".", 1)[-1]] = (int(decl), int(low, 16))
        # على ‎-O1 «ضعف» بتتضمّن في «ابدأ» فمالهاش كود لوحدها.
        self.assertIn("ابدا", names, names)
        for fn, decl in DECLARED.items():
            if fn not in names and "-O1" in flags:
                continue
            self.assertIn(fn, names, names)
            self.assertEqual(decl, names[fn][0], fn)
            self.assertIn((names[fn][1], decl), live, fn)
        # objdump بيقول نفس السطر قدّام كل صف.
        dump = self.run_tool("llvm-objdump", "-d", "--line-numbers", "--no-show-raw-insn", elf)
        current = 0
        at: "dict[int, int]" = {}
        for line in dump.splitlines():
            m = re.match(r"^; .*مصحّح\.عين:(\d+)", line)
            if m:
                current = int(m.group(1))
                continue
            m = re.match(r"^([0-9a-f]+):", line)
            if m:
                at[int(m.group(1), 16)] = current
        for a, line in live:
            self.assertEqual(line, at.get(a), hex(a))
        # llvm-symbolizer وlldb (قراية بس): العنوان ← الدالة وملف:سطر.
        lldb = shutil.which("lldb")
        for a, line in live:
            sym = self.run_tool("llvm-symbolizer", "--obj=" + elf, hex(a))
            self.assertRegex(sym, r"مصحّح\.عين:%d:" % line, hex(a))
            if lldb:
                look = subprocess.run([lldb, "-b", elf, "-o", "image lookup -a %#x" % a], capture_output=True,
                                      timeout=120).stdout.decode("utf-8", "replace")
                self.assertIn("at مصحّح.عين:%d" % line, look, hex(a))

    def test_dwarf(self) -> None:
        self.check()

    def test_dwarf_optimised(self) -> None:
        self.check("-O1")

    def test_refusals(self) -> None:
        for flags in (["--كائن"], ["--صيغة", "عويس"]):
            with self.subTest(flags=flags):
                done = self.build("x.o", "--معلومات_تصحيح", *flags)
                self.assertEqual(1, done.returncode)
                self.assertIn("خطأ: «--معلومات_تصحيح» على «ريسك٦٤» في صورة ELF بس",
                              done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
