"""M13 W-4/W-5 and M16 W-21 — boards through C and natively, judged by QEMU (``مترجم/خطة-اللوحات.md`` §2.1).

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

M16 W-21: without ``--بالسي`` the same descriptors drive the native 32-bit back ends
(``خلفية/ريسك٣٢.عين``): the compiler writes the ELF itself -- vector table or ``_start`` plus
the RV32 trap routine, the device driver, the exit rules, the RAM copy -- and the same three
programs must print the same lines.  ``مقاطعات.عين`` adds interrupt masking and atomics shared
with a tick handler; its read-spin-write window was checked to fail («الممنوع ضاع منه») on a
back end whose masking was emptied.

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
INTERRUPTS = os.path.join(BOARDS, "مقاطعات.عين")
PRINT_HOOK = os.path.join(BOARDS, "خطاف_الطباعة.عين")

#: ``نظام.عند_الطباعة`` on RV32 (``sifive_e`` prints through semihosting, so the hook has no second device
#: to write to): the hook only counts what it is handed, and the exit code carries the counts out.
HOOK_COUNTS = """\
هات نظام

حط خرج: ص٣٢ = ٠
حط أخطاء: ص٣٢ = ٠

دالة عدّاد(قناة: ط٣٢، بايتات: []ثابت بايت) {
    لو قناة == ١ { خرج += بايتات.طول زي ص٣٢ }
    لو قناة == ٢ { أخطاء += بايتات.طول زي ص٣٢ }
}

دالة ابدأ() {
    اطبع("قبل")
    نظام.عند_الطباعة(عدّاد)
    اطبع("بعد {٤٠ + ٢}")
    اطبع_خطأ("خطأ")
    نظام.اطلع(خرج + ١٠ * أخطاء)
}
"""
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

    def build_native(self, source: str, board: str, stem: str) -> str:
        """M16 W-21: the ELF straight from the compiler, no C toolchain."""
        assert self._tmp
        elf = os.path.join(self._tmp.name, stem + ".elf")
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--لوحة", board, "--ناتج", elf)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertTrue(os.path.isfile(elf))
        return elf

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
            for native in (False, True):
                with self.subTest(board, native=native):
                    self.check_hello(board, native)

    def check_hello(self, board: str, native: bool) -> None:
        stem = ("native_hello_" if native else "hello_") + board
        elf = self.build_native(HELLO, board, stem) if native else self.build_board(HELLO, board, stem)
        rc, out = self.run_board(elf, board)
        lines = out.splitlines()
        self.assertEqual(lines[:4], ["أهلا من عين على %s" % board, "دقّة 1", "دقّة 2", "دقّة 3"], out)
        self.assertEqual(len(lines), 5, out)
        self.assertTrue(lines[4].endswith("أهلا.عين:39:5: خلصنا"), out)
        self.assertEqual(rc, 3, out)

    def test_interrupt_masking_and_atomics_with_a_tick(self) -> None:
        for board in MACHINES:
            for native in (False, True):
                with self.subTest(board, native=native):
                    stem = ("native_irq_" if native else "irq_") + board
                    elf = (self.build_native(INTERRUPTS, board, stem) if native
                           else self.build_board(INTERRUPTS, board, stem))
                    rc, out = self.run_board(elf, board)
                    self.assertEqual((rc, out), (0, "الذرّي تمام\nالممنوع تمام\n"))

    def test_the_print_hook_takes_over_the_output(self) -> None:
        """``نظام.عند_الطباعة``: before it is installed the descriptor's device prints; after it every
        byte of ``اطبع``/``اطبع_خطأ`` and the trap line goes to the hook with its channel."""
        for native in (False, True):
            with self.subTest(native=native):
                stem = "native_hook" if native else "hook"
                elf = (self.build_native(PRINT_HOOK, "lm3s6965evb", stem) if native
                       else self.build_board(PRINT_HOOK, "lm3s6965evb", stem))
                rc, out = self.run_board(elf, "lm3s6965evb")
                lines = out.splitlines()
                self.assertEqual(lines[:3], ["قبل الخطّاف", "بعد الخطّاف 42|1", "على الأخطاء|2"], out)
                self.assertEqual(len(lines), 4, out)
                self.assertTrue(lines[3].endswith("خطاف_الطباعة.عين:35:12: فهرس بره المدى|2"), out)
                self.assertEqual(rc, 3, out)

    def test_the_print_hook_on_riscv(self) -> None:
        """The same hook on RV32: "بعد 42\\n" is 10 bytes on channel 1 and "خطأ\\n" 7 on channel 2, and
        nothing after the hook is installed reaches the semihosting console."""
        assert self._tmp
        path = os.path.join(self._tmp.name, "خطاف_عدّاد.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HOOK_COUNTS)
        rc, out = self.run_board(self.build_native(path, "sifive_e", "native_hook_rv"), "sifive_e")
        self.assertEqual((rc, out), (10 + 10 * 7, "قبل\n"))

    def test_the_print_hook_is_refused_where_there_is_an_os(self) -> None:
        """A hosted target prints through its OS: the hook is a build error naming itself, not a silent no-op."""
        assert self._tmp
        path = os.path.join(self._tmp.name, "خطاف_مستضاف.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HOOK_COUNTS)
        for target in ("ماك-arm64", "لينكس-arm64", "لينكس-x64", "arm64", "x64"):
            with self.subTest(target):
                done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", target,
                                "--ناتج", os.path.join(self._tmp.name, "مستضاف.out"))
                self.assertEqual(done.returncode, 1)
                self.assertEqual(done.stderr.decode("utf-8", "replace").strip(),
                                 "خطأ: «نظام.عند_الطباعة» في البناء من غير نظام بس")

    def test_data_is_loaded_in_flash_and_copied_to_ram(self) -> None:
        for native in (False, True):
            with self.subTest(native=native):
                self.check_data(native)

    def check_data(self, native: bool) -> None:
        readelf = shutil.which("llvm-readelf")
        elf = self.build_native(DATA, "lm3s6965evb", "native_data") if native else self.build_board(DATA, "lm3s6965evb", "data")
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

    def test_a_board_is_32_bit_or_riscv64(self) -> None:
        """«ريسك٦٤» بقى ليه لوحات (ق-١٠، ``test_board_rv64.py``)؛ arm64 وx64 لسه لأ."""
        assert self._tmp
        # «أصل» بيتقرا جنب الملف.
        shutil.copy(os.path.join(PROJECT, "مترجم", "أهداف", "من_غير_نظام-arm64.هدف"), self._tmp.name)
        path = os.path.join(self._tmp.name, "لوحة64.هدف")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('أصل = "من_غير_نظام-arm64"\nفلاش = "0x0 1M"\nرام = "0x40000000 1M"\n')
        done = self.ain("افحص", HELLO, "--مكتبة", LIBRARY, "--هدف", path)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("لوحة64.هدف: اللوحات «أرم٣٢» أو «ريسك٣٢» أو «ريسك٦٤» بس\n", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
