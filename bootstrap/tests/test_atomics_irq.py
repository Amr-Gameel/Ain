"""``ذرّيات = مقاطعات`` -- atomics by masking interrupts on a single core (``مترجم/خطة-الخيوط.md`` §1.2).

A Cortex-M3 or an RV32IMAC has no atomic operation on a 64-bit cell (``أكبر_ذرّية = 4``), and an M0 has
none at all.  With one core, masking interrupts around a plain load and store *is* atomic, so under this
method every ``@ذرّي_*`` becomes "save and mask, read/modify/write, restore" and a cell of any width up to
64 bits is accepted.  The method is taken on the native 32-bit rows (``أرم٣٢``, ``أرم٣٢-م٠``, ``ريسك٣٢``,
``ريسك٣٢-إ``) and their boards, and refused by name everywhere else; ``قفل_عتاد`` is still refused.

Judges:

* QEMU runs the images: the four rows on ``mps2-an385``/``virt``, and two boards with a SysTick handler
  that increments the same 64-bit cell as ``ابدأ`` across the 32-bit boundary
  (``اختبارات/لوحات/ذرّيات_مقاطعات.عين``; ``mps2-an385`` carries the method in its descriptor);
* ``llvm-objdump`` shows the masking itself (``cpsid i`` / ``csrc mstatus``) in an image built with the
  flag and its absence in the same program built without it.  QEMU cannot be made to interrupt between
  the two word stores (it takes interrupts between translation blocks, and the sequence has no branch),
  so the disassembly -- not a lost update -- is the evidence that the window is closed.
"""

from __future__ import annotations

import os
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
BOARD_PROGRAM = os.path.join(PROJECT, "مترجم", "اختبارات", "لوحات", "ذرّيات_مقاطعات.عين")

#: Every operation on a 64-bit cell, with a carry out of the low word, and a 32-bit one beside it.
WIDE = """\
هات ذرّيات

حط عدّاد = ذرّيات.ذرّي[ط٦٤] {}
حط صغير = ذرّيات.ذرّي[ط٣٢] {}

دالة ابدأ() {
    عدّاد.اكتب(0xFFFF_FFFF)
    خلي قديمة = عدّاد.زوّد(٣)
    خلي وسط = عدّاد.اقرا()
    خلي شافت = عدّاد.بدّل_لو(0x1_0000_0002، ٧)
    خلي ما_اتبدّلتش = عدّاد.بدّل_لو(٩٩، ٥٥)
    خلي آخر = عدّاد.بدّل(0x2_0000_0000)
    _ = صغير.زوّد(٥)
    اطبع("{قديمة} {وسط} {شافت} {ما_اتبدّلتش} {آخر} {عدّاد.اقرا()} {صغير.اقرا()}")
}
"""
WIDE_OUT = "4294967295 4294967298 4294967298 7 7 8589934592 5\n"

#: Only a 32-bit cell: builds with and without the flag, so the two disassemblies can be compared.
NARROW = """\
هات ذرّيات

حط صغير = ذرّيات.ذرّي[ط٣٢] {}

دالة ابدأ() {
    _ = صغير.زوّد(٥)
    اطبع("{صغير.اقرا()}")
}
"""

#: row -> (emulator, machine flags, objdump triple, what masking looks like there).  QEMU's bare ``rv32e``
#: CPU has no CSRs unless asked (``zicsr=on``) -- reading ``mstatus`` is an illegal instruction on it, found
#: when this row hung; a real RV32E part has them.
ROWS = {
    "أرم٣٢": ("qemu-system-arm", ["-M", "mps2-an385"], "thumbv7m", "cpsid"),
    "أرم٣٢-م٠": ("qemu-system-arm", ["-M", "mps2-an385"], "thumbv6m", "cpsid"),
    "ريسك٣٢": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none"], "", "mstatus"),
    "ريسك٣٢-إ": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none", "-cpu", "rv32e,sv32=off,zicsr=on"], "",
                 "mstatus"),
}


def objdump() -> "str | None":
    return shutil.which("llvm-objdump") or next(
        (p for p in ("/opt/homebrew/opt/llvm/bin/llvm-objdump", "/usr/local/opt/llvm/bin/llvm-objdump")
         if os.path.isfile(p)), None)


@unittest.skipUnless(qemu("qemu-system-arm") and qemu("qemu-system-riscv32"), "QEMU not installed")
class AtomicsByMasking(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-atomics-irq-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def source(self, name: str, text: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name + ".عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600)

    def build(self, src: str, out: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._tmp
        return self.ain("ابني", src, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, out), *flags)

    def test_a_64_bit_cell_on_every_native_32_bit_row(self) -> None:
        assert self._tmp
        src = self.source("عريض", WIDE)
        for row, (emulator, machine, _, _) in ROWS.items():
            with self.subTest(row):
                out = "عريض_%d.elf" % list(ROWS).index(row)
                done = self.build(src, out, "--هدف", row, "--ذرّيات", "مقاطعات")
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                ran = subprocess.run([qemu(emulator), *machine, "-kernel", os.path.join(self._tmp.name, out),
                                      "-display", "none", "-monitor", "none", "-serial", "null",
                                      "-semihosting-config", "enable=on,target=native"],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
                self.assertEqual((ran.returncode, ran.stdout.decode("utf-8").replace("\r\n", "\n")), (0, WIDE_OUT))

    def test_without_the_method_the_wide_cell_is_still_refused(self) -> None:
        src = self.source("عريض_مرفوض", WIDE)
        for row in ROWS:
            with self.subTest(row):
                done = self.build(src, "مرفوض.elf", "--هدف", row)
                err = done.stderr.decode("utf-8", "replace")
                self.assertEqual(done.returncode, 1, err)
                self.assertIn(":7:5: خطأ: «ذرّي_اكتب» مش متاحة على الهدف ده (%s): الخلية أعرض من «أكبر_ذرّية» "
                              "بتاع الهدف ده" % row, err)

    def test_the_masking_is_in_the_image(self) -> None:
        tool = objdump()
        if tool is None:
            self.skipTest("مفيش llvm-objdump")
        assert self._tmp
        src = self.source("ضيق", NARROW)
        for row, (_, _, triple, needle) in ROWS.items():
            with self.subTest(row):
                counts = []
                for flags in ((), ("--ذرّيات", "مقاطعات")):
                    done = self.build(src, "ضيق.elf", "--هدف", row, *flags)
                    self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                    cmd = [tool, "-d", os.path.join(self._tmp.name, "ضيق.elf")]
                    if triple:
                        cmd.insert(2, "--triple=" + triple)
                    text = subprocess.run(cmd, capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
                    counts.append(sum(1 for line in text.splitlines() if needle in line))
                self.assertEqual(counts[0], 0, "من غير الطريقة مفيش منع على الصف ده")
                self.assertGreaterEqual(counts[1], 1, "مفيش منع مقاطعات في الصورة")

    def test_a_tick_handler_shares_a_64_bit_cell_on_the_boards(self) -> None:
        """``mps2-an385`` says ``ذرّيات = مقاطعات`` itself; ``lm3s6965evb`` takes it from the command line."""
        want = "الذرّي ٦٤ تمام\nعدّى حد الـ٣٢ بت\n"
        for board, flags in (("mps2-an385", []), ("lm3s6965evb", ["--ذرّيات", "مقاطعات"]),
                             ("lm3s6965evb", ["--ذرّيات", "مقاطعات", "-O1"])):
            with self.subTest(board, flags=flags):
                done = self.ain("شغّل", BOARD_PROGRAM, "--مكتبة", LIBRARY, "--لوحة", board, *flags)
                self.assertEqual((done.returncode, done.stdout.decode("utf-8").replace("\r\n", "\n")), (0, want),
                                 done.stderr.decode("utf-8", "replace"))
        done = self.ain("شغّل", BOARD_PROGRAM, "--مكتبة", LIBRARY, "--لوحة", "lm3s6965evb")
        self.assertEqual(done.returncode, 1)
        self.assertIn("(lm3s6965evb): الخلية أعرض من «أكبر_ذرّية»", done.stderr.decode("utf-8", "replace"))

    def test_the_other_rows_refuse_the_method_by_name(self) -> None:
        src = self.source("ضيق_مرفوض", NARROW)
        reason = "الذرّيات بطريقة «مقاطعات» متعملة على «أرم٣٢» و«ريسك٣٢» الأصليين بس"
        for flags, name in ((["--هدف", "سي-أرم٣٢"], "سي-أرم٣٢"), (["--هدف", "سي-ريسك٣٢"], "سي-ريسك٣٢"),
                            (["--لوحة", "lm3s6965evb", "--بالسي"], "lm3s6965evb")):
            with self.subTest(flags=flags):
                done = self.build(src, "مرفوض.out", *flags, "--ذرّيات", "مقاطعات")
                err = done.stderr.decode("utf-8", "replace")
                self.assertEqual(done.returncode, 1, err)
                self.assertIn("خطأ: «ذرّي_زوّد» مش متاحة على الهدف ده (%s): %s" % (name, reason), err)
        # «قفل_عتاد» لسه: أكتر من نواة ومن غير عمليات ذرّية — مفيش لوحة كده تتجرّب عليها.
        done = self.build(src, "قفل.elf", "--لوحة", "lm3s6965evb", "--ذرّيات", "قفل_عتاد")
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("(lm3s6965evb): الذرّيات بطريقة «قفل_عتاد» لسه ما اتعملتش", err)


if __name__ == "__main__":
    unittest.main()
