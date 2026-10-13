"""``@محلي_للخيط`` on bare-metal RV32, through ``tp`` (``مترجم/خطة-الخيوط.md`` §1.3).

The native 32-bit back end refused every thread-local ("لسه").  On ``ريسك٣٢`` the image now lays the
thread-locals out contiguously in RAM, ``_start`` points ``tp`` at that block, and every access is
``tp + offset`` -- the block is the image's one thread's, its initial values arrive with the rest of the
data (copied from flash on a board), and code that wants a second block for a second hart copies it and
moves ``tp``.

The program below is the proof that the access really goes through ``tp`` rather than to a fixed address:
it re-points ``tp`` at a zeroed buffer, and the same code then sees zeros, writes there, and finds the
first block untouched when ``tp`` is put back (at -O0: an optimiser is entitled to keep ``tp + offset``
across a call).  A plainer program runs at -O0 and -O1 on ``virt`` and on the ``sifive_e`` board, whose
RAM -- the block's initial values included -- is copied from flash.

Still refused by name: RV32E (``tp`` is one of the back end's scratch registers there), Cortex-M (no
thread-pointer register), ``--كائن`` output, and ``ريسك٦٤`` (left to the RV64 board work).
"""

from __future__ import annotations

import os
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

PROGRAM = """\
@محلي_للخيط
حط عدّاد: ص٦٤ = ٤٠

@محلي_للخيط
حط جدول: [٣]ص٣٢ = [١، ٢، ٣]

حط كتلة_تانية: [٦٤]ط٨ = [٠؛ ٦٤]

دالة مؤشر_الخيط(): مقاس {
    حط م: مقاس = ٠
    على مسؤوليتي { @تجميع("mv {٠}, tp"، مخرجات: [م]) }
    رجّع م
}

@بدون_مقدمة
على مسؤوليتي دالة حط_مؤشر_الخيط(م: مقاس) {
    @تجميع("mv tp, a0 ; ret")
}

دالة زوّد() {
    عدّاد += ٢
    جدول[١] += ١٠
}

دالة ابدأ() {
    زوّد()
    اطبع("الأولى: {عدّاد} {جدول[٠]} {جدول[١]} {جدول[٢]}")
    خلي الأولى = مؤشر_الخيط()
    على مسؤوليتي { حط_مؤشر_الخيط(&كتلة_تانية[٠] زي *ط٨ زي مقاس) }
    زوّد()
    اطبع("التانية: {عدّاد} {جدول[٠]} {جدول[١]} {جدول[٢]}")
    على مسؤوليتي { حط_مؤشر_الخيط(الأولى) }
    اطبع("ورجعنا: {عدّاد} {جدول[٠]} {جدول[١]} {جدول[٢]}")
}
"""

EXPECTED = "الأولى: 42 1 12 3\nالتانية: 2 0 10 0\nورجعنا: 42 1 12 3\n"

#: Thread-locals of three shapes beside an ordinary global, read and written through a call: no ``tp``
#: games, so it is valid at -O1 too (an optimiser may keep ``tp + offset`` across a call, as on every
#: target) and small enough for ``sifive_e``'s 2K stack.
SIMPLE = """\
@محلي_للخيط
حط عدّاد: ص٦٤ = ٤٠

@محلي_للخيط
حط حرف_: ط٨ = ٧

@محلي_للخيط
حط جدول: [٣]ص٣٢ = [١، ٢، ٣]

حط عادي: ص٣٢ = ٥

دالة زوّد() {
    عدّاد += ٢
    جدول[١] += ١٠
}

دالة ابدأ() {
    زوّد()
    اطبع("{عدّاد} {حرف_} {جدول[٠]} {جدول[١]} {جدول[٢]} {عادي}")
}
"""
SIMPLE_OUT = "42 7 1 12 3 5\n"


@unittest.skipUnless(qemu("qemu-system-riscv32"), "QEMU not installed")
class ThreadLocalOnRv32(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""
    _src = ""
    _simple = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-tls-rv32-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._src = os.path.join(cls._tmp.name, "خيط.عين")
        with open(cls._src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        cls._simple = os.path.join(cls._tmp.name, "بسيط.عين")
        with open(cls._simple, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(SIMPLE)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600)

    def test_the_row_under_qemu(self) -> None:
        assert self._tmp
        for src, flags, want in ((self._src, [], EXPECTED), (self._simple, [], SIMPLE_OUT),
                                     (self._simple, ["-O1"], SIMPLE_OUT)):
            with self.subTest(os.path.basename(src), flags=flags):
                elf = os.path.join(self._tmp.name, "خيط.elf")
                done = self.ain("ابني", src, "--مكتبة", LIBRARY, "--هدف", "ريسك٣٢", "--ناتج", elf, *flags)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                ran = subprocess.run([qemu("qemu-system-riscv32"), "-M", "virt", "-bios", "none", "-kernel", elf,
                                      "-display", "none", "-monitor", "none", "-serial", "null",
                                      "-semihosting-config", "enable=on,target=native"],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
                self.assertEqual((ran.returncode, ran.stdout.decode("utf-8").replace("\r\n", "\n")), (0, want))

    def test_a_board_whose_ram_is_copied_from_flash(self) -> None:
        for flags in ([], ["-O1"]):
            with self.subTest(flags=flags):
                done = self.ain("شغّل", self._simple, "--مكتبة", LIBRARY, "--لوحة", "sifive_e", *flags)
                self.assertEqual((done.returncode, done.stdout.decode("utf-8").replace("\r\n", "\n")), (0, SIMPLE_OUT),
                                 done.stderr.decode("utf-8", "replace"))

    def test_the_rows_without_it_refuse_by_name(self) -> None:
        assert self._tmp
        plain = os.path.join(self._tmp.name, "خيط_بس.عين")
        with open(plain, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("@محلي_للخيط\nحط عدّاد: ص٦٤ = ٤٠\n\n@تصدير @اسم(\"f\")\nدالة ف(): ص٦٤ = عدّاد\n\n"
                         "دالة ابدأ() {\n    عدّاد += ٢\n}\n")
        cases = [
            (["--هدف", "ريسك٣٢-إ"], "خطأ: ريسك٣٢-إ: «@محلي_للخيط» على RV32E لسه («tp» رجيستر شغل للخلفية هناك) — خيط_بس.عداد"),
            (["--هدف", "أرم٣٢"], "خطأ: أرم٣٢: «@محلي_للخيط» على Cortex-M لسه (مفيش رجيستر خيط زي «tp») — خيط_بس.عداد"),
            (["--هدف", "أرم٣٢-م٠"], "خطأ: أرم٣٢-م٠: «@محلي_للخيط» على Cortex-M لسه (مفيش رجيستر خيط زي «tp») — خيط_بس.عداد"),
            (["--هدف", "ريسك٣٢", "--كائن"], "خطأ: ريسك٣٢: «@محلي_للخيط» في ملف «--كائن» لسه — خيط_بس.عداد"),
            (["--هدف", "ريسك٦٤"], "خطأ: ريسك٦٤: «@محلي_للخيط» لسه — خيط_بس.عداد"),
        ]
        for flags, expected in cases:
            with self.subTest(flags=flags):
                done = self.ain("ابني", plain, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, "لا.o"), *flags)
                self.assertEqual(done.returncode, 1)
                self.assertIn(expected, done.stderr.decode("utf-8", "replace").splitlines())


if __name__ == "__main__":
    unittest.main()
