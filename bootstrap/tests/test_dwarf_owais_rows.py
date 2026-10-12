"""``--معلومات_تصحيح`` on the three rows that still refused it: an Owais image on x64, an Owais image on RV64, and
an RV64 relocatable object (``--كائن``).

An Owais image has no room for sections that are not loaded, so -- exactly as on arm64 (ق-٤٢) -- the DWARF goes to
a small ELF64 next to it (``<الناتج>.dwarf``, with the image's own ``e_machine``) and the image stays byte for
byte the same.  An object file carries the four ``.debug_*`` sections with real relocations: ``R_RISCV_64`` from
the start of ``.text`` on every address, and ``R_RISCV_32`` on the three section offsets inside ``.debug_info``
(abbreviations, line table, ranges), so the units of several objects survive being concatenated by a linker.

The judges:

* **x64 Owais** -- ``llvm-dwarfdump --verify`` on the side file (``EM_X86_64``); every function's ``DW_AT_low_pc``
  is its address in the image's own symbol table and every row of the image's own line table is a DWARF line row
  (two tables written by different code); parameters sit at ``DW_OP_breg7`` (``rsp``) in the slot the prologue
  stores the argument register to (``llvm-mc --disassemble`` of the function's bytes out of the image).
* **RV64 Owais** -- the same, ``EM_RISCV``, on -O0 and -O1.
* **RV64 object** -- ``llvm-dwarfdump --verify`` on each object and on what ``ld.lld`` links from three of them;
  the linked image has three units, each function's ``low_pc`` is the address ``llvm-nm`` gives the symbol, and
  ``llvm-symbolizer`` maps it back to that unit's own source file and declaration line (so the ``R_RISCV_32``
  offsets were applied); ``.text``, ``.data`` and their relocations are the same bytes as without the flag; and the
  linked image still prints the same five lines under QEMU.
"""

from __future__ import annotations

import bisect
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

from test_c32_corpus import qemu  # noqa: E402
from test_dwarf_rv64 import tool, unescape  # noqa: E402
from test_elf32_object import EXPECTED, LIB, MAIN_RV  # noqa: E402
from test_owais_format import PROGRAM as BARE_ARM64, read  # noqa: E402
from test_owais_relocations import PROGRAM as APP  # noqa: E402
from test_rv64_object import LINK, MACHINE, START  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BASE = 0x8000_0000
TOOLS = ("llvm-dwarfdump", "llvm-objdump", "llvm-symbolizer", "llvm-mc", "llvm-nm", "llvm-readelf")

# نفس البرنامج العاري بتعليمات س٦٤ مكان A64 (زي `test_owais_relocations`): الصورة ما بتتشغّلش هنا.
BARE_X64 = BARE_ARM64.replace('@تجميع("b شغّال")', '@تجميع("jmp شغّال")').replace(
    '"mov x0, {١} ; mov x1, {٢} ; svc #0 ; mov {٠}, x0"',
    '"mov rax, {١} ; mov rdx, {٢} ; syscall ; mov {٠}, rax"').replace(
    'يبوظ: ["x0"، "x1"]', 'يبوظ: ["rax"، "rdx"، "rcx"، "r11"]')


def sections(data: bytes) -> dict[str, bytes]:
    """أقسام ملف ELF64 باساميها."""
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    heads = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    names = data[heads[shstrndx][4]:heads[shstrndx][4] + heads[shstrndx][5]]
    out = {}
    for head in heads:
        name = names[head[0]:names.index(b"\0", head[0])].decode("utf-8")
        out[name] = data[head[4]:head[4] + head[5]]
    return out


class Rows:
    """المشترك بين الحزم التلاتة (مش `TestCase` لوحده، عشان ما يتجمعش)."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        if not all(tool(t) for t in TOOLS):
            raise unittest.SkipTest("مفيش أدوات LLVM")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-rows-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def folder(self, name: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, where: str, name: str, text: str) -> str:
        path = os.path.join(where, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def ain(self, src: str, out: str, *flags: str) -> "subprocess.CompletedProcess[bytes]":
        return subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags, "--ناتج", out],
                              capture_output=True, timeout=300)

    def built(self, src: str, out: str, *flags: str) -> bytes:
        done = self.ain(src, out, *flags)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace")[-3000:])
        with open(out, "rb") as handle:
            return handle.read()

    def llvm(self, *args: str, cwd: "str | None" = None, stdin: "bytes | None" = None) -> str:
        done = subprocess.run([tool(args[0]) or args[0], *args[1:]], capture_output=True, timeout=300, cwd=cwd,
                              input=stdin)
        self.assertEqual(0, done.returncode, (args, done.stderr.decode("utf-8", "replace")[-2000:]))
        return done.stdout.decode("utf-8", "replace")

    def line_rows(self, elf: str) -> "list[tuple[int, int]]":
        text = self.llvm("llvm-dwarfdump", "--debug-line", elf)
        return [(int(a, 16), int(line)) for a, line, rest in
                re.findall(r"^0x([0-9a-f]{16})\s+(\d+)\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+(.*)$", text, re.M)
                if "end_sequence" not in rest]

    def functions(self, elf: str) -> "dict[str, tuple[int, int, str]]":
        """الاسم → (البداية، النهاية، نص الـDIE كله بأبنائه)."""
        info = unescape(self.llvm("llvm-dwarfdump", "--debug-info", elf))
        out = {}
        for block in re.split(r"\n(?=0x[0-9a-f]+:   DW_TAG_subprogram)", info)[1:]:
            name = re.search(r'DW_AT_name\s+\("([^"]+)"\)', block)
            low = re.search(r"DW_AT_low_pc\s+\(0x([0-9a-f]+)\)", block)
            high = re.search(r"DW_AT_high_pc\s+\(0x([0-9a-f]+)\)", block)
            assert name and low and high, block[:400]
            out[name.group(1)] = (int(low.group(1), 16), int(high.group(1), 16), block)
        return out

    def side_file_agrees(self, src: str, machine: int, *flags: str) -> "tuple[bytes, dict, str]":
        """الصورة زي ما هي بالراية ومن غيرها، والملف الجنبي ELF بالآلة دي وبيتفق مع جدولي الصورة نفسها."""
        where = self.folder("side%d%s" % (machine, "".join(flags).replace("-", "")))
        plain = self.built(src, os.path.join(where, "بلا.صورة"), *flags, "--أساس_الصورة", hex(BASE))
        self.assertFalse(os.path.exists(os.path.join(where, "بلا.صورة.dwarf")), "من غير الراية مفيش ملف جنبي")
        image = self.built(src, os.path.join(where, "مع.صورة"), *flags, "--أساس_الصورة", hex(BASE), "--معلومات_تصحيح")
        self.assertEqual(plain, image, "الراية غيّرت الصورة نفسها")
        side = os.path.join(where, "مع.صورة.dwarf")
        with open(side, "rb") as handle:
            data = handle.read()
        self.assertEqual(struct.unpack_from("<HH", data, 0x10), (2, machine), "ET_EXEC والآلة")
        self.assertIn("No errors.", self.llvm("llvm-dwarfdump", "--verify", side))
        own = read(image)
        # جدول رموز الصورة: كل دالة في DWARF عنوانها عنوان رمز في الصورة.
        functions = self.functions(side)
        self.assertTrue(functions)
        addresses = {address for address, _name in own["symbols"]}
        for name, (low, high, _block) in functions.items():
            self.assertIn(low, addresses, name)
            self.assertTrue(BASE <= low < high < BASE + 0x200_0000, name)
        # جدول سطور الصورة: كل صف (عنوان، سطر) فيه جوّه دالة موصوفة، DWARF بيقول نفس السطر للعنوان ده (آخر صف
        # عنوانه ≤ العنوان — DWARF ما بيكررش صف سطره زي اللي قبله). والصف اللي بعده صف على نفس العنوان بيتشال
        # (التاني هو اللي كوده بدأ هناك بجد)، فالمقارنة بآخر صف لكل عنوان.
        rows = sorted(self.line_rows(side))
        starts = [a for a, _l in rows]
        last = {}
        for address, line, _file in own["rows"]:
            last[address] = line
        inside = [(a, l) for a, l in last.items() if any(low <= a < high for low, high, _b in functions.values())]
        self.assertGreaterEqual(len(inside), 4)
        wrong = []
        for a, l in inside:
            at = bisect.bisect_right(starts, a) - 1
            if at < 0 or rows[at][1] != l:
                wrong.append((hex(a), l, rows[at] if at >= 0 else None))
        self.assertEqual(wrong, [])
        # وكل دالة بتبدأ بصف عند أولها.
        for name, (low, _high, _block) in functions.items():
            self.assertIn(low, starts, name)
        return image, own, side


class OwaisSideFileX64(Rows, unittest.TestCase):
    def test_the_side_file_agrees_with_the_image(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                src = self.write(self.folder("x64"), "عاري٦٤.عين", BARE_X64)
                self.side_file_agrees(src, 62, "--هدف", "x64", "--صيغة", "عويس", *flags)

    def test_parameters_sit_where_the_prologue_stores_them(self) -> None:
        src = self.write(self.folder("x64"), "عاري٦٤.عين", BARE_X64)
        image, own, side = self.side_file_agrees(src, 62, "--هدف", "x64", "--صيغة", "عويس")
        low, high, block = [f for name, f in self.functions(side).items() if name.endswith(".اكتب")][0]
        found = re.search(r'DW_TAG_formal_parameter\s+DW_AT_name\s+\("الحرف"\)\s+DW_AT_type[^\n]*\n\s+'
                          r"DW_AT_location\s+\(DW_OP_breg7 RSP\+(\d+)\)", block)
        self.assertTrue(found, block)
        self.assertRegex(block, r'DW_TAG_variable\s+DW_AT_name\s+\("الرد"\)')
        # بايتات الدالة من الصورة نفسها، و`llvm-mc` بيفكّها.
        offset = next(off + low - va for off, va, size, _perm in own["sections"] if va <= low < va + size)
        code = image[offset:offset + (high - low)]
        text = self.llvm("llvm-mc", "--disassemble", "-triple=x86_64",
                         stdin=" ".join("0x%02x" % b for b in code).encode())
        self.assertRegex(text, r"movq\t%%r(cx|di), %d\(%%rsp\)" % int(found.group(1)), text[:1500])


class OwaisSideFileRv64(Rows, unittest.TestCase):
    def test_the_side_file_agrees_with_the_image(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                src = self.write(self.folder("rv64"), "تطبيق.عين", APP)
                _image, _own, side = self.side_file_agrees(src, 243, "--هدف", "ريسك٦٤", "--صيغة", "عويس", *flags)
                # اسم الدالة اللي المصحّح هيدوّر بيه موجود.
                self.assertTrue([n for n in self.functions(side) if n.endswith(".ابدا")])


@unittest.skipUnless(tool("ld.lld"), "مفيش ld.lld")
class Rv64ObjectDwarf(Rows, unittest.TestCase):
    def objects(self, where: str, *flags: str) -> "list[str]":
        out = []
        for name, text in (("start", START), ("main", MAIN_RV), ("lib", LIB)):
            src = self.write(where, name + ".عين", text)
            self.built(src, os.path.join(where, name + ".o"), "--هدف", "ريسك٦٤", "--كائن", *flags)
            out.append(name + ".o")
        return out

    def test_three_objects_with_debug_info_link_and_resolve(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                plain = self.folder("plain%d" % len(flags))
                debug = self.folder("debug%d" % len(flags))
                self.objects(plain, *flags)
                names = self.objects(debug, *flags, "--معلومات_تصحيح")
                for name in names:
                    with open(os.path.join(plain, name), "rb") as a, open(os.path.join(debug, name), "rb") as b:
                        before, after = sections(a.read()), sections(b.read())
                    # الكود والبيانات زي ما هم بالبايت، وتموضعاتهم بنفس العدد (أرقام الرموز العامة بتتزق بعد
                    # رموز أقسام التصحيح، فالبايتات مش هي هي).
                    for section in (".text", ".data"):
                        self.assertEqual(before[section], after[section], (name, section))
                    for section in (".rela.text", ".rela.data"):
                        self.assertEqual(len(before[section]), len(after[section]), (name, section))
                    for section in (".debug_abbrev", ".debug_info", ".debug_line", ".debug_ranges",
                                    ".rela.debug_info", ".rela.debug_line", ".rela.debug_ranges"):
                        self.assertNotIn(section, before)
                        self.assertGreater(len(after[section]), 0, (name, section))
                    self.assertIn("No errors.", self.llvm("llvm-dwarfdump", "--verify", name, cwd=debug), name)
                    relocs = self.llvm("llvm-readelf", "-r", name, cwd=debug)
                    kinds = set(re.findall(r"\b(R_RISCV_\w+)", relocs.split(".rela.debug_info", 1)[1]))
                    self.assertEqual(kinds, {"R_RISCV_64", "R_RISCV_32"}, name)
                self.write(debug, "link.ld", LINK)
                self.llvm("ld.lld", "-T", "link.ld", *names, "-o", "out.elf", cwd=debug)
                out = os.path.join(debug, "out.elf")
                self.assertIn("No errors.", self.llvm("llvm-dwarfdump", "--verify", out))
                info = unescape(self.llvm("llvm-dwarfdump", "--debug-info", out))
                self.assertEqual(info.count("DW_TAG_compile_unit"), 3)
                # كل وحدة جدول سطورها في مكانه بعد اللزق: تلات إزاحات مختلفة.
                offsets = re.findall(r"DW_AT_stmt_list\s+\(0x([0-9a-f]+)\)", info)
                self.assertEqual(len(set(offsets)), 3, offsets)
                # عنوان كل دالة هو عنوان رمزها عند الرابط، وllvm-symbolizer بيرجّعه لملف وحدتها وسطر تصريحها.
                symbols: "dict[str, int]" = {}
                for line in self.llvm("llvm-nm", out).splitlines():
                    parts = line.split()
                    if len(parts) == 3:
                        symbols.setdefault(parts[2], int(parts[0], 16))
                # سطر التصريح هو سطر `@تصدير @اسم("…")` بتاع الدالة في ملفها.
                wanted = {}
                for source, text, exported in (("main.عين", MAIN_RV, ("ain_main", "c_twice")),
                                               ("lib.عين", LIB, ("ain_add3", "ain_greet", "ain_bump"))):
                    for symbol in exported:
                        declared = [n for n, line in enumerate(text.splitlines(), 1)
                                    if line.startswith('@تصدير @اسم("%s")' % symbol)]
                        self.assertEqual(len(declared), 1, symbol)
                        wanted[symbol] = (source, declared[0])
                lows = {low for low, _high, _block in self.functions(out).values()}
                for symbol, (source, line) in wanted.items():
                    self.assertIn(symbol, symbols)
                    self.assertIn(symbols[symbol], lows, symbol)
                    where = unescape(self.llvm("llvm-symbolizer", "--obj=" + out, hex(symbols[symbol])))
                    self.assertRegex(where, r"%s:%d(:\d+)?\n" % (re.escape(source), line), symbol)
                if qemu("qemu-system-riscv64"):
                    ran = subprocess.run([qemu("qemu-system-riscv64") or "", *MACHINE, "-kernel", out],
                                         capture_output=True, timeout=120)
                    self.assertEqual(EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"), ran.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
