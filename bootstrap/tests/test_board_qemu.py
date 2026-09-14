"""M13 W-4/W-5 — boards through C, judged by QEMU (``مترجم/خطة-اللوحات.md`` §2.1, B-1..B-9).

``عين ابني --لوحة <اسم> --بالسي ملف.عين`` writes ``X.c`` **and** ``X.ld`` from the
board descriptor chain (``مترجم/أهداف/lm3s6965evb.هدف`` -> ``cortex-m3.هدف``) and stops;
the C compiler here plays "the user's toolchain":

==============  ==================================  ================================
board           C compiler                          machine
==============  ==================================  ================================
lm3s6965evb     clang ``thumbv7m`` (Cortex-M3)      QEMU, PL011 on ``-serial stdio``
netduinoplus2   clang ``thumbv7em`` (Cortex-M4)     QEMU, STM32 USART1 on stdio
sifive_e        ``riscv32-esp-elf-gcc`` (RV32IMAC)  QEMU, semihosting output
==============  ==================================  ================================

The same source (``اختبارات/لوحات/أهلا.عين``) runs on all three: a SysTick /
machine-timer handler bound with ``@متجه("نبض")``, ``لوحة.الليد``, ``لوحة.شغّل_النبض``,
and a trap at the end that exits 3 through semihosting.  Nothing in the program is
board-specific; the vector table, reset routine, output driver and linker script
all come from the descriptor.  A hang is a timeout and a failure.

``بيانات.عين`` proves B-2's LMA/VMA split: its initialised global lives in RAM
with its bytes in flash (checked on the program headers with ``llvm-readelf``),
and the generated reset copies it -- without the copy the program printed ``0 1``.

Found while making these pass, and kept in the descriptors: QEMU's M-profile
reads ``DHCSR.C_DEBUGEN`` as 0 even with semihosting on (hence ``فيه_منقّح = صح``
on the QEMU twins); QEMU's ``sifive_uart`` never clears its FIFO-full bit under a
busy wait (the ``sifive_e`` twin prints through semihosting); and ``sifive_e``'s
machine timer runs at 32768 Hz, not 10 MHz.
"""

from __future__ import annotations

import os
import re
import shutil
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
from test_c32_corpus import ESP_GCC, qemu  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BOARDS = os.path.join(PROJECT, "مترجم", "اختبارات", "لوحات")
HELLO = os.path.join(BOARDS, "أهلا.عين")
DATA = os.path.join(BOARDS, "بيانات.عين")
TIMEOUT = 60.0

#: board -> (compiler kind, C flags, QEMU binary, machine, output on serial?)
MACHINES = {
    "lm3s6965evb": ("clang", ["--target=thumbv7m-none-eabi", "-mcpu=cortex-m3"], "qemu-system-arm", "lm3s6965evb", True),
    "netduinoplus2": ("clang", ["--target=thumbv7em-none-eabi", "-mcpu=cortex-m4"], "qemu-system-arm", "netduinoplus2", True),
    "sifive_e": ("gcc", ["-march=rv32imac_zicsr_zifencei", "-mabi=ilp32", "-mcmodel=medany"],
                 "qemu-system-riscv32", "sifive_e", False),
}


class Boards(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("clang") or not qemu("qemu-system-arm"):
            raise unittest.SkipTest("مفيش clang أو qemu-system-arm")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-boards-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600)

    def build_board(self, source: str, board: str, stem: str) -> str:
        """``X.c`` + ``X.ld`` from the compiler, then an ELF from the C toolchain."""
        assert self._tmp
        base = os.path.join(self._tmp.name, stem)
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--لوحة", board, "--بالسي", "--ناتج", base + ".c")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertTrue(os.path.isfile(base + ".ld"), "مفيش سكربت ربط جنب الملف")
        out = done.stdout.decode("utf-8", "replace")
        self.assertIn("اتكتب:", out)
        self.assertIn("كمّل بـ:", out)
        kind, flags, _, _, _ = MACHINES[board]
        if kind == "clang":
            cmd = ["clang", *flags, "-O1", "-ffreestanding", "-nostdlib", "-fuse-ld=lld", "-w",
                   "-T", base + ".ld", base + ".c", "-o", base + ".elf"]
        else:
            if not os.path.isfile(ESP_GCC):
                self.skipTest("مفيش riscv32-esp-elf-gcc")
            cmd = [ESP_GCC, *flags, "-O1", "-ffreestanding", "-nostdlib", "-w",
                   "-T", base + ".ld", base + ".c", "-lgcc", "-o", base + ".elf"]
        built = subprocess.run(cmd, capture_output=True, timeout=300)
        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:3000])
        return base + ".elf"

    def run_board(self, elf: str, board: str) -> "tuple[int, str]":
        _, _, binary, machine, serial = MACHINES[board]
        exe = qemu(binary)
        if exe is None:
            self.skipTest("مفيش %s" % binary)
        cmd = [exe, "-M", machine, "-kernel", elf, "-display", "none", "-monitor", "none",
               "-serial", "stdio" if serial else "null", "-semihosting-config", "enable=on,target=native"]
        try:
            ran = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            self.fail("%s: البرنامج علّق (مهلة = وقوع)" % board)
        return ran.returncode, (ran.stdout + ran.stderr).decode("utf-8", "replace").replace("\r\n", "\n")

    def test_the_acceptance_program_on_every_board(self) -> None:
        for board in MACHINES:
            with self.subTest(board):
                elf = self.build_board(HELLO, board, "hello_" + board)
                rc, out = self.run_board(elf, board)
                lines = out.splitlines()
                self.assertEqual(lines[:4], ["أهلا من عين على %s" % board, "دقّة 1", "دقّة 2", "دقّة 3"], out)
                self.assertEqual(len(lines), 5, out)
                self.assertTrue(lines[4].endswith("أهلا.عين:39:5: خلصنا"), out)
                self.assertEqual(rc, 3, out)

    def test_data_is_loaded_in_flash_and_copied_to_ram(self) -> None:
        readelf = shutil.which("llvm-readelf")
        elf = self.build_board(DATA, "lm3s6965evb", "data")
        rc, out = self.run_board(elf, "lm3s6965evb")
        self.assertEqual((rc, out), (0, "42 43\nعين\n"))
        if readelf is None:
            self.skipTest("مفيش llvm-readelf")
        headers = subprocess.run([readelf, "-lW", elf], capture_output=True, timeout=60).stdout.decode()
        split = []
        for line in headers.splitlines():
            parts = line.split()
            if len(parts) >= 6 and parts[0] == "LOAD":
                virt, phys, filesz = int(parts[2], 16), int(parts[3], 16), int(parts[4], 16)
                if virt != phys and filesz > 0:
                    split.append((virt, phys))
        self.assertEqual(len(split), 1, headers)
        virt, phys = split[0]
        self.assertTrue(0x20000000 <= virt < 0x20010000, headers)   # الرام
        self.assertTrue(phys < 0x00040000, headers)                  # الفلاش

    def test_vector_refusals(self) -> None:
        assert self._tmp
        cases = [
            ('@متجه("مش_موجود")\n@نداء(مقاطعة)\nدالة م() { }\n', "«مش_موجود» مش في جدول متجهات اللوحة «lm3s6965evb»"),
            ('@متجه("نبض")\nدالة م() { }\n', "«@متجه» عايزة «@نداء(مقاطعة)» على نفس الدالة"),
        ]
        for i, (body, expected) in enumerate(cases):
            path = os.path.join(self._tmp.name, "متجه_%d.عين" % i)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(body + "\nدالة ابدأ() { }\n")
            with self.subTest(expected):
                done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--لوحة", "lm3s6965evb", "--بالسي")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(expected, done.stderr.decode("utf-8", "replace"))
        # `@متجه` على هدف مالوش جدول.
        path = os.path.join(self._tmp.name, "متجه_ويندوز.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('@تصدير @اسم("vec")\n@متجه("نبض")\n@نداء(مقاطعة)\nدالة م() { }\n\n'
                         '@تصدير @اسم("_start")\nدالة بداية() { }\n')
        done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--هدف", "arm64", "--من_غير_نظام")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("مفيش جدول متجهات", done.stderr.decode("utf-8", "replace"))

    def test_soft_f64_is_a_warning_on_a_board_without_an_fpu(self) -> None:
        """C-5: `ع٦٤` على Cortex-M3 مساعدات برمجية — تحذير بالهدف، والبرنامج بيتبني عادي."""
        assert self._tmp
        path = os.path.join(self._tmp.name, "عشري.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('دالة ابدأ() {\n    خلي س = ١٫٥\n    اطبع("{س}")\n}\n')
        done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--لوحة", "lm3s6965evb", "--بالسي")
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 0, err)
        self.assertIn("«١٫٥» بتبقى «ع٦٤» بالبرمجة على «cortex-m3»", err)
        done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--هدف", "سي-أرم٣٢")
        self.assertNotIn("بالبرمجة", done.stderr.decode("utf-8", "replace"))

    def test_a_board_needs_the_c_route(self) -> None:
        done = self.ain("افحص", HELLO, "--مكتبة", LIBRARY, "--لوحة", "lm3s6965evb")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("--بالسي", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
