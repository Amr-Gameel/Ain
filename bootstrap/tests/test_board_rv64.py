"""ق-١٠ — boards from a descriptor on the native ``ريسك٦٤`` row, judged by QEMU and by LLVM's readers.

``عين ابني --لوحة <اسم> ملف.عين`` with a 64-bit RISC-V descriptor (``مترجم/أهداف/virt_rv64.هدف`` and
``sifive_u.هدف``, both inheriting ``rv64im.هدف``) makes ``خلفية/ريسك٦٤.عين`` lay the ELF64 image out the way
the 32-bit rows do (``test_board_qemu.py``): ``_start`` and the trap routine first in the descriptor's flash,
then code and constants, then the bytes of the writable data, whose address is in RAM after the stack
(``p_paddr != p_vaddr``) and which the generated entry copies before ``لوحة.جهّز()`` and ``ابدأ``.

==============  ====================================  ==================================================
board           QEMU                                  what it adds
==============  ====================================  ==================================================
``virt_rv64``   ``-M virt -bios none``                NS16550 on ``-serial stdio``; one hart; the image
                                                      region is the start of RAM (where ``-kernel`` boots)
``sifive_u``    ``-M sifive_u,msel=1 -bios none``     real flash at ``0x2000_0000`` and RAM at
                                                      ``0x8000_0000``; SiFive UART; two harts (hart 1 parks)
==============  ====================================  ==================================================

The same board-independent programs as the 32-bit boards (``اختبارات/لوحات/أهلا.عين``, ``بيانات.عين``,
``مقاطعات.عين``) must print the same lines at ``-O0`` and ``-O1``, and ``data/لوحة_ريسك٦٤.عين`` adds what is
specific to the 64-bit trap routine: a ``@متجه`` handler that takes ``معدن.إطار_مقاطعة_ريسك`` (the whole frame is
saved, 8-byte slots), a software interrupt, the descriptor's heap, and a plain ``@نداء(مقاطعة)`` handler that
still gets its own save/``mret`` routine.  A hang is a timeout and a failure.

The layout is read back with tools we did not write: ``llvm-readelf`` for the header and the two ``PT_LOAD``
segments, ``llvm-objdump -d -M no-aliases`` for ``_start`` (hart parking, the zero-extended stack top, ``mtvec``
pointing at the first instruction of the trap routine).

Everything a descriptor can ask for that the row cannot honour is refused by name, and the tests match the whole
diagnostic line and the exit code: a crash is a third outcome, not a refusal.

Found while making these pass: device status registers must be read with ``منخفض.متقلب`` or ``-O1`` hoists the
read out of the busy-wait (the SiFive UART then hangs or drops characters); and QEMU's SiFive UART drains its
FIFO from a timer, so the semihosting exit waits for the transmitter to empty first.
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

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TARGETS = os.path.join(PROJECT, "مترجم", "أهداف")
BOARDS = os.path.join(PROJECT, "مترجم", "اختبارات", "لوحات")
HELLO = os.path.join(BOARDS, "أهلا.عين")
DATA = os.path.join(BOARDS, "بيانات.عين")
INTERRUPTS = os.path.join(BOARDS, "مقاطعات.عين")
RV64 = os.path.join(HERE, "data", "لوحة_ريسك٦٤.عين")
LLVM = "/opt/homebrew/opt/llvm/bin"
TIMEOUT = 90.0
STACK = 64 * 1024

#: board -> (QEMU machine, flash base, flash size, RAM base, RAM size)
MACHINES = {
    "virt_rv64": ("virt", 0x80000000, 16 << 20, 0x81000000, 112 << 20),
    "sifive_u": ("sifive_u,msel=1", 0x20000000, 256 << 20, 0x80000000, 128 << 20),
}
FLAGS: "tuple[list[str], ...]" = ([], ["-O1"])


def tool(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    path = os.path.join(LLVM, name)
    return path if os.path.isfile(path) else None


class BoardsRv64(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not qemu("qemu-system-riscv64"):
            raise unittest.SkipTest("مفيش qemu-system-riscv64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-boards64-", ignore_cleanup_errors=True)
        compiler = os.environ.get("AIN")
        if compiler:
            cls._exe = compiler
            return
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # ── helpers ──

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600)

    def build(self, source: str, board: str, stem: str, flags: "list[str]") -> str:
        """The ELF straight from the compiler; ``board`` is a shipped name or a path to a ``.هدف`` file."""
        assert self._tmp
        elf = os.path.join(self._tmp.name, stem + "".join(flags) + ".elf")
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--لوحة", board, *flags, "--ناتج", elf)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertTrue(os.path.isfile(elf))
        return elf

    def run_board(self, elf: str, machine: str, serial: bool = True, timeout: float = TIMEOUT) -> "tuple[int, str]":
        cmd = [qemu("qemu-system-riscv64"), "-M", machine, "-bios", "none", "-kernel", elf, "-display", "none",
               "-monitor", "none", "-serial", "stdio" if serial else "null",
               "-semihosting-config", "enable=on,target=native"]
        try:
            ran = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            self.fail("%s: البرنامج علّق (مهلة = وقوع)" % machine)
        return ran.returncode, (ran.stdout + ran.stderr).decode("utf-8", "replace").replace("\r\n", "\n")

    def source(self, name: str, text: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def descriptor(self, name: str, lines: "list[str]", parent: str = "rv64im") -> str:
        """A descriptor in the temp directory; its ``أصل`` is read next to it."""
        assert self._tmp
        shutil.copy(os.path.join(TARGETS, parent + ".هدف"), self._tmp.name)
        return self.source(name + ".هدف", 'أصل = "%s"\n' % parent + "\n".join(lines) + "\n")

    def llvm(self, name: str, *args: str) -> str:
        exe = tool(name)
        if exe is None:
            self.skipTest("مفيش %s" % name)
        done = subprocess.run([exe, *args], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        return done.stdout.decode("utf-8", "replace")

    def segments(self, elf: str) -> "list[dict[str, int | str]]":
        """``PT_LOAD`` rows as ``llvm-readelf -lW`` prints them."""
        rows = []
        for line in self.llvm("llvm-readelf", "-lW", elf).splitlines():
            found = re.match(r"\s*LOAD\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)"
                             r"\s+(.{3})\s+0x([0-9a-f]+)", line)
            if found:
                rows.append({"offset": int(found.group(1), 16), "vaddr": int(found.group(2), 16),
                             "paddr": int(found.group(3), 16), "filesz": int(found.group(4), 16),
                             "memsz": int(found.group(5), 16), "flags": found.group(6).replace(" ", ""),
                             "align": int(found.group(7), 16)})
        return rows

    # ── the programs ──

    def test_the_acceptance_program_on_every_board(self) -> None:
        for board, (machine, *_rest) in MACHINES.items():
            for flags in FLAGS:
                with self.subTest(board, flags=flags):
                    rc, out = self.run_board(self.build(HELLO, board, "hello_" + board, flags), machine)
                    lines = out.splitlines()
                    self.assertEqual(lines[:4], ["أهلا من عين على %s" % board, "دقّة 1", "دقّة 2", "دقّة 3"], out)
                    self.assertEqual(len(lines), 5, out)
                    self.assertTrue(lines[4].endswith("أهلا.عين:39:5: خلصنا"), out)
                    self.assertEqual(rc, 3, out)

    def test_interrupt_masking_and_atomics_with_a_tick(self) -> None:
        for board, (machine, *_rest) in MACHINES.items():
            for flags in FLAGS:
                with self.subTest(board, flags=flags):
                    rc, out = self.run_board(self.build(INTERRUPTS, board, "irq_" + board, flags), machine)
                    self.assertEqual((rc, out), (0, "الذرّي تمام\nالممنوع تمام\n"))

    def test_frame_handler_software_interrupt_heap_and_a_private_handler(self) -> None:
        for board, (machine, flash, _fsize, ram, _rsize) in MACHINES.items():
            for flags in FLAGS:
                with self.subTest(board, flags=flags):
                    elf = self.build(RV64, board, "rv64_" + board, flags)
                    rc, out = self.run_board(elf, machine)
                    found = re.fullmatch("برمجية: 1\nالمكدس ([0-9]+) والرجوع ([0-9]+)\nنبضات: صح\nالكومة: 499500\n"
                                         "ecall: 42 \\(1\\)\n", out)
                    self.assertIsNotNone(found, out)
                    self.assertEqual(rc, 0, out)
                    assert found
                    # الإطار اللي المعالج شافه: المكدس اللي اتقاطع جوّه مكدس الواصف، والرجوع جوّه قطعة الفلاش.
                    stack, resume = int(found.group(1)), int(found.group(2))
                    self.assertTrue(ram < stack <= ram + STACK, hex(stack))
                    code = self.segments(elf)[0]
                    self.assertTrue(flash <= resume < flash + int(code["filesz"]), hex(resume))

    def test_data_is_loaded_in_flash_and_copied_to_ram(self) -> None:
        for board, (machine, flash, fsize, ram, rsize) in MACHINES.items():
            for flags in FLAGS:
                with self.subTest(board, flags=flags):
                    elf = self.build(DATA, board, "data_" + board, flags)
                    rc, out = self.run_board(elf, machine)
                    self.assertEqual((rc, out), (0, "42 43\nعين\n"))
                    rows = self.segments(elf)
                    self.assertEqual(len(rows), 2, rows)
                    code, data = rows
                    # الفلاش: الكود والثوابت في عنوانهم، للقراية والتنفيذ.
                    self.assertEqual((code["vaddr"], code["paddr"], code["flags"]), (flash, flash, "RE"), rows)
                    self.assertEqual(code["filesz"], code["memsz"])
                    # الرام: بعد المكدس على طول، للقراية والكتابة، وحمولته في الفلاش بعد القطعة الأولى.
                    self.assertEqual((data["vaddr"], data["flags"]), (ram + STACK, "RW"), rows)
                    self.assertEqual(data["filesz"], data["memsz"])
                    self.assertTrue(int(data["filesz"]) > 0, rows)
                    end = flash + int(code["filesz"])
                    self.assertTrue(end <= int(data["paddr"]) < end + 8, rows)
                    self.assertEqual(int(data["paddr"]) % 8, 0, rows)
                    self.assertTrue(int(data["paddr"]) + int(data["filesz"]) <= flash + fsize, rows)
                    self.assertTrue(int(data["vaddr"]) + int(data["memsz"]) <= ram + rsize, rows)
                    self.assertEqual(int(data["offset"]) - int(code["offset"]), int(data["paddr"]) - flash, rows)
                    # الحمولة نفسها: القيمتين الأوليتين (٤٢ والتلات بايتات) في بايتات القطعة التانية.
                    with open(elf, "rb") as handle:
                        handle.seek(int(data["offset"]))
                        payload = handle.read(int(data["filesz"]))
                    self.assertIn((42).to_bytes(4, "little"), payload)
                    self.assertIn(b"\xd8\xb9\x20", payload)

    # ── the layout, read by LLVM ──

    def test_header_and_start_code_as_llvm_reads_them(self) -> None:
        for board, (_machine, flash, _fsize, ram, _rsize) in MACHINES.items():
            for flags in FLAGS:
                with self.subTest(board, flags=flags):
                    elf = self.build(HELLO, board, "layout_" + board, flags)
                    header = self.llvm("llvm-readelf", "-hW", elf)
                    self.assertRegex(header, r"Class:\s+ELF64")
                    self.assertRegex(header, r"Machine:\s+RISC-V")
                    self.assertRegex(header, r"Type:\s+EXEC")
                    self.assertRegex(header, r"Entry point address:\s+0x%x\b" % flash)
                    self.assertRegex(header, r"Number of program headers:\s+2\b")
                    self.check_start(board, flash, ram, self.llvm("llvm-objdump", "-d", "-M", "no-aliases", elf))

    def check_start(self, board: str, flash: int, ram: int, dump: str) -> None:
        listing: "list[tuple[int, str]]" = []
        for line in dump.splitlines():
            found = re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(.*)$", line)
            if found:
                text = re.sub(r"\s+", " ", found.group(2).split("<")[0]).strip()
                listing.append((int(found.group(1), 16), text))
        at = dict(listing)
        self.assertEqual(listing[0][0], flash, dump[:400])
        here = flash
        if board == "sifive_u":
            # نواتين: اللي مش صفر بتنام للأبد قبل ما تلمس المكدس.
            self.assertEqual([at[flash + 4 * i] for i in range(4)],
                             ["csrrs t0, mhartid, zero", "beq t0, zero, 0x%x" % (flash + 16), "wfi",
                              "jal zero, 0x%x" % (flash + 8)], dump[:800])
            here += 16
        else:
            self.assertNotIn("mhartid", dump)
        # قمة المكدس: آخر مكدس الواصف، ٣٢ بت ممدودة بأصفار.
        top = ram + STACK
        lui = re.fullmatch(r"lui sp, 0x([0-9a-f]+)", at[here])
        addi = re.fullmatch(r"addi sp, sp, (-?)0x([0-9a-f]+)", at[here + 4])
        self.assertTrue(lui and addi, dump[:800])
        assert lui and addi
        low = int(addi.group(2), 16) * (-1 if addi.group(1) else 1)
        self.assertEqual(((int(lui.group(1), 16) << 12) + low) & 0xFFFFFFFF, top)
        self.assertEqual((at[here + 8], at[here + 12]), ("slli sp, sp, 0x20", "srli sp, sp, 0x20"))
        # mtvec: عنوان أول تعليمة في روتين الفخ (اللي بتحجز الإطار: ٢٧٢ بايت).
        self.assertEqual(at[here + 16], "auipc t0, 0x0")
        delta = re.fullmatch(r"addi t0, t0, 0x([0-9a-f]+)", at[here + 20])
        self.assertIsNotNone(delta, at[here + 20])
        assert delta
        self.assertEqual(at[here + 24], "csrrw zero, mtvec, t0")
        trap = here + 16 + int(delta.group(1), 16)
        self.assertEqual(trap % 4, 0)
        self.assertEqual(at[trap], "addi sp, sp, -0x110")
        # الروتين: الإطار كله (x0 وx1 وx3–x31، وsp القديم، وmepc وmstatus)، والتوزيع على mcause، وmret.
        body = [text for address, text in listing if address >= trap]
        self.assertIn("mret", body)
        body = body[:body.index("mret") + 1]
        saved = [text for text in body if text.startswith("sd ")]
        self.assertEqual(len(saved), 34, saved)
        self.assertEqual(len([text for text in body if text.startswith("ld ")]), 33)
        self.assertIn("sd t6, 0xf8(sp)", saved)
        self.assertIn("csrrs t0, mepc, zero", body)
        self.assertIn("csrrs t0, mstatus, zero", body)
        self.assertIn("csrrs t1, mcause, zero", body)
        self.assertIn("ld sp, 0x10(sp)", body)
        self.assertIn("mret", body)

    def test_debug_info_rides_on_a_board_image(self) -> None:
        """``--معلومات_تصحيح`` مع لوحة: DWARF سليم، والبايتات المحمّلة (القطعتين) زي ما هي من غير الراية."""
        assert self._tmp
        plain = self.build(HELLO, "sifive_u", "plain", [])
        debug = self.build(HELLO, "sifive_u", "debug", ["--معلومات_تصحيح"])
        self.assertIn("No errors.", self.llvm("llvm-dwarfdump", "--verify", debug))
        loaded = []
        for elf in (plain, debug):
            self.llvm("llvm-objcopy", "-O", "binary", elf, elf + ".bin")
            with open(elf + ".bin", "rb") as handle:
                loaded.append(handle.read())
        self.assertEqual(loaded[0], loaded[1])
        self.assertTrue(len(loaded[0]) > 1000)
        # عنوان «ابدأ» من جدول الرموز، والمرمِّز بيرجّعه لملفها وسطرها.
        start = [line.split() for line in self.llvm("llvm-readelf", "-sW", debug).splitlines()
                 if line.rstrip().endswith(".ابدا")]
        self.assertEqual(len(start), 1, start)
        symbol = self.llvm("llvm-symbolizer", "--obj=" + debug, "0x" + start[0][1])
        self.assertRegex(symbol, r"أهلا\.عين:3[0-9]:")
        rc, out = self.run_board(debug, "sifive_u,msel=1")
        self.assertEqual((rc, out.splitlines()[0]), (3, "أهلا من عين على sifive_u"))

    # ── the default handler, the exit rules, the output devices ──

    def test_a_trap_without_a_handler_is_the_default_handler(self) -> None:
        ecall = 'دالة ابدأ() {\n    اطبع("قبل")\n    على مسؤوليتي { @تجميع("ecall") }\n    اطبع("بعد")\n}\n'
        soft = ('دالة ابدأ() {\n    اطبع("قبل")\n    على مسؤوليتي {\n'
                '        @تجميع("li t0, 8 ; csrs mie, t0 ; csrs mstatus, t0"، يبوظ: ["t0"])\n'
                '        @اكتب_متقلب(0x0200_0000 زي *ط٣٢، ١ زي ط٣٢)\n    }\n'
                '    حط ي: ط٣٢ = ٠\n    طول ما ي < ١٠٠٠٠٠٠ { ي += ١ }\n    اطبع("بعد {ي}")\n}\n')
        for name, text in (("استثناء", ecall), ("مقاطعة", soft)):
            path = self.source("من_غير_معالج_%s.عين" % name, text)
            for board, (machine, *_rest) in MACHINES.items():
                for flags in FLAGS:
                    with self.subTest(name, board=board, flags=flags):
                        rc, out = self.run_board(self.build(path, board, "default_%s_%s" % (name, board), flags), machine)
                        self.assertEqual((rc, out), (3, "قبل\nمقاطعة مالهاش معالج\n"))

    def test_semihosting_output_and_exit_without_a_debugger(self) -> None:
        program = self.source("خروج.عين", 'دالة ابدأ() {\n    اطبع("أهلا")\n    وقّف("خلاص")\n}\n')
        base = ['فلاش = "0x80000000 16M"', 'رام = "0x81000000 16M"', 'مكدس = "64K"', 'كومة = "1M"', "الأنوية = 1"]
        # الخرج من semihosting (اليوارت متقفل: `-serial null`)، والخروج بكود الفخ.
        semi = self.descriptor("نصف_مضيف", base + ['جهاز_الخرج = "semihosting"', "عند_الفخ = خروج"])
        for flags in FLAGS:
            with self.subTest("semihosting", flags=flags):
                rc, out = self.run_board(self.build(program, semi, "semi", flags), "virt", serial=False)
                lines = out.splitlines()
                self.assertEqual(lines[0], "أهلا", out)
                self.assertTrue(len(lines) == 2 and lines[1].endswith("خروج.عين:3:5: خلاص"), out)
                self.assertEqual(rc, 3, out)
        # من غير منقّح الخروج رسالة على اليوارت ولفة للأبد: المحاكي لازم يفضل شغّال.
        stop = self.descriptor("وقوف", base + ['جهاز_الخرج = "ns16550 0x10000000"', "عند_الفخ = وقوف", "فيه_منقّح = غلط"])
        for flags in FLAGS:
            with self.subTest("وقوف", flags=flags):
                elf = self.build(program, stop, "stop", flags)
                cmd = [qemu("qemu-system-riscv64"), "-M", "virt", "-bios", "none", "-kernel", elf, "-display", "none",
                       "-monitor", "none", "-serial", "stdio", "-semihosting-config", "enable=on,target=native"]
                with self.assertRaises(subprocess.TimeoutExpired) as caught:
                    subprocess.run(cmd, capture_output=True, timeout=6)
                out = (caught.exception.stdout or b"").decode("utf-8", "replace").replace("\r\n", "\n")
                lines = out.splitlines()
                self.assertEqual(len(lines), 3, out)
                self.assertEqual(lines[0], "أهلا", out)
                self.assertTrue(lines[1].endswith("خروج.عين:3:5: خلاص"), out)
                self.assertEqual(lines[2], "[البرنامج وقف — كود 3]", out)

    def test_run_goes_through_the_descriptor_emulator(self) -> None:
        hello = self.source("شغّل.عين", 'دالة ابدأ() {\n    اطبع("أهلا من اللوحة {٤٠ + ٢}")\n}\n')
        trap = self.source("شغّل_فخ.عين", 'دالة ابدأ() {\n    اطبع("قبل")\n    حط أ: [٣]ص٦٤ = [١، ٢، ٣]\n'
                           '    حط ي: مقاس = ٢\n    ي += ٢\n    اطبع("{أ[ي]}")\n}\n')
        for board in MACHINES:
            with self.subTest(board):
                done = self.ain("شغّل", hello, "--مكتبة", LIBRARY, "--لوحة", board)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                self.assertEqual(done.stdout.decode("utf-8").replace("\r\n", "\n"), "أهلا من اللوحة 42\n")
                done = self.ain("شغّل", trap, "--مكتبة", LIBRARY, "--لوحة", board)
                self.assertEqual(done.returncode, 3)
                text = (done.stdout + done.stderr).decode("utf-8", "replace")
                self.assertIn("قبل", text)
                self.assertIn("فهرس بره المدى", text)

    # ── refusals: the whole line and the exit code ──

    def test_what_a_descriptor_asks_and_the_row_cannot_honour_is_refused(self) -> None:
        good = ['فلاش = "0x20000000 1M"', 'رام = "0x80000000 1M"', 'جهاز_الخرج = "semihosting"']

        def with_(*lines: str) -> "list[str]":
            keys = [line.split("=")[0].strip() for line in lines]
            return [line for line in good if line.split("=")[0].strip() not in keys] + list(lines)

        cases = [
            (with_('جهاز_الخرج = "pl011 0x10000000"'),
             "«جهاز_الخرج» على «ريسك٦٤» واحد من «ns16550 sifive_uart semihosting»"),
            (with_('جهاز_الخرج = "ns16550"'), "«جهاز_الخرج» محتاج عنوان: «pl011 0x4000C000»"),
            (with_('جهاز_الخرج = "ns16550 0x100000000"'), "عنوان «جهاز_الخرج» على «ريسك٦٤» تحت ٤ جيجا"),
            (with_('المعالج = "rv32imac"'), "«المعالج» على «ريسك٦٤» بيبدأ بـ«rv64» زي «rv64imac»"),
            (with_('المعالج = "rv64i"'),
             "«المعالج» على «ريسك٦٤» لازم فيه امتداد الضرب والقسمة (M): الخلفية RV64IM"),
            (with_("اصطلاح_العشري = صلب"),
             "«اصطلاح_العشري» على «ريسك٦٤» «لين» بس: العشري برمجي (lp64) ومفيش رجيسترات عشري"),
            (with_("متجهات = 4"),
             "«متجهات» على «ريسك٦٤» صفر: مقاطعات الشريحة من PLIC، ومعالج «MachineExternal» هو اللي بيوزّعها"),
            (with_("عند_الفخ = إعادة"),
             "«عند_الفخ = إعادة» مش على «ريسك٦٤»: مفيش إعادة تشغيل قياسية في RISC-V — «خروج» أو «وقوف»"),
            (with_('عيلة_uf2 = "0xE48BFF59"'), "«عيلة_uf2» مش على «ريسك٦٤»: صورة اللوحة ELF64 بس"),
            (with_('نبض = "SysTick"'), "«نبض» على «ريسك٦٤» «MachineTimer» بس (مؤقّت الآلة في CLINT)"),
            (with_('مقاطعات_النواة = "MachineTimer SupervisorTimer"'),
             "«مقاطعات_النواة» على «ريسك٦٤» من «MachineSoftware MachineTimer MachineExternal» بس"),
            (with_('فلاش = "0x100000000 1M"'),
             "«فلاش» و«رام» على «ريسك٦٤» تحت ٤ جيجا: الخلفية بتحسب عناوين الصورة بـ٣٢ بت"),
            (with_('رام = "0xFFFF0000 1M"'),
             "«فلاش» و«رام» على «ريسك٦٤» تحت ٤ جيجا: الخلفية بتحسب عناوين الصورة بـ٣٢ بت"),
            (with_('رام = "0x20080000 1M"'), "«فلاش» و«رام» راكبين على بعض"),
            (with_('فلاش = "0x0 1M"'),
             "«فلاش» و«رام» على «ريسك٦٤» أبعد من ٢ جيجا عن بعض: الكود بيوصل للبيانات نسبي للعدّاد (auipc)"),
            (with_('فلاش = "0xA0000000 1M"', 'رام = "0x1000 1M"'),
             "«فلاش» و«رام» على «ريسك٦٤» أبعد من ٢ جيجا عن بعض: الكود بيوصل للبيانات نسبي للعدّاد (auipc)"),
        ]
        for index, (lines, expected) in enumerate(cases):
            with self.subTest(expected, lines=lines):
                path = self.descriptor("مرفوض_%d" % index, lines)
                done = self.ain("ابني", DATA, "--مكتبة", LIBRARY, "--هدف", path, "--ناتج", path + ".elf")
                err = done.stderr.decode("utf-8", "replace")
                self.assertEqual(done.returncode, 2, err)
                self.assertEqual(err.splitlines()[0], "%s: %s" % (path, expected))
                self.assertFalse(os.path.exists(path + ".elf"))
        # الواصف السليم نفسه بيتبني: الرفض من السطر اللي اتغيّر، مش من الباقي.
        path = self.descriptor("سليم", good)
        done = self.ain("ابني", DATA, "--مكتبة", LIBRARY, "--هدف", path, "--ناتج", path + ".elf")
        self.assertEqual((done.returncode, done.stderr), (0, b""))

    def test_the_c_route_and_the_other_image_forms_are_refused_on_a_board(self) -> None:
        assert self._tmp
        out = os.path.join(self._tmp.name, "مرفوض")
        shipped = os.path.join(TARGETS, "virt_rv64.هدف")
        done = self.ain("ابني", DATA, "--مكتبة", LIBRARY, "--لوحة", "virt_rv64", "--بالسي", "--ناتج", out + ".c")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stderr.decode("utf-8", "replace").splitlines()[0],
                         "%s: لوحات «ريسك٦٤» بالخلفية الأصلية بس — من غير «--بالسي»" % shipped)
        elf64 = "خطأ: لوحة «ريسك٦٤» صورتها ELF64 بس — مش مع «--صيغة عويس» ولا «--كائن»\n"
        cases = [
            (["--كائن", "--ناتج", out + ".o"], elf64),
            (["--صيغة", "عويس", "--ناتج", out + ".عويس"], elf64),
            (["--أساس_الصورة", "0x90000000", "--ناتج", out + ".elf"],
             "خطأ: «--أساس_الصورة» مش مع لوحة: الصورة بتبدأ من «فلاش» الواصف\n"),
            (["--ناتج", out + ".uf2"], "خطأ: «.uf2» و«.hex» للوحات ٣٢ بت بس — لوحة «ريسك٦٤» صورتها ELF64\n"),
            (["--ناتج", out + ".hex"], "خطأ: «.uf2» و«.hex» للوحات ٣٢ بت بس — لوحة «ريسك٦٤» صورتها ELF64\n"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                done = self.ain("ابني", DATA, "--مكتبة", LIBRARY, "--لوحة", "virt_rv64", *args)
                self.assertEqual((done.returncode, done.stderr.decode("utf-8", "replace")), (1, expected))
                self.assertFalse(os.path.exists(args[-1]))

    def test_an_image_that_does_not_fit_is_refused(self) -> None:
        base = ['جهاز_الخرج = "semihosting"']
        cases = [
            (base + ['فلاش = "0x20000000 1M"', 'رام = "0x80000000 8K"', 'مكدس = "4K"', 'كومة = "8K"'],
             "خطأ: ريسك٦٤: المكدس والبيانات والكومة أكبر من رام اللوحة\n"),
            (base + ['فلاش = "0x20000000 1K"', 'رام = "0x80000000 1M"'], "خطأ: ريسك٦٤: الصورة أكبر من فلاش اللوحة\n"),
        ]
        for index, (lines, expected) in enumerate(cases):
            with self.subTest(expected):
                path = self.descriptor("ضيّق_%d" % index, lines)
                done = self.ain("ابني", DATA, "--مكتبة", LIBRARY, "--هدف", path, "--ناتج", path + ".elf")
                self.assertEqual((done.returncode, done.stderr.decode("utf-8", "replace")), (1, expected))
                self.assertFalse(os.path.exists(path + ".elf"))

    def test_vector_names_are_the_machine_interrupts_only(self) -> None:
        path = self.source("متجه_شريحة.عين", '@متجه("IRQ0")\n@نداء(مقاطعة)\nدالة م() { }\n\nدالة ابدأ() { }\n')
        done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--لوحة", "virt_rv64")
        self.assertEqual(done.returncode, 1)
        self.assertIn("«IRQ0» مش في جدول متجهات اللوحة «virt_rv64»", done.stderr.decode("utf-8", "replace"))

    def test_ns16550_is_a_64_bit_board_device(self) -> None:
        path = self.descriptor("يوارت٣٢", ['فلاش = "0x20400000 4M"', 'رام = "0x80000000 16K"',
                                            'جهاز_الخرج = "ns16550 0x10000000"'], parent="rv32imac")
        done = self.ain("افحص", DATA, "--مكتبة", LIBRARY, "--هدف", path)
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stderr.decode("utf-8", "replace").splitlines()[0],
                         "%s: «جهاز_الخرج» «ns16550» على لوحات «ريسك٦٤» بس" % path)


if __name__ == "__main__":
    unittest.main()
