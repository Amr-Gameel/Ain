"""M16 leftover -- ``عين ابني --كائن`` on the native 32-bit rows: a relocatable ELF32 that another linker finishes.

The same library (a ``بره`` callback into the other side, a string table, a mutable global, heap allocation, and
semihosting output) is linked by ``ld.lld`` and run under QEMU:

* **Thumb-2** (``أرم٣٢``) and **ARMv6-M** (``أرم٣٢-م٠``): with a C program built by clang (vector table, a tiny
  semihosting stub, and ``c_twice``) -- ``R_ARM_THM_CALL``, ``MOVW``/``MOVT``, the Thumb-1 ``ALU_ABS_G*`` group and
  ``ABS32`` resolved by a real linker, with Ain calling C and C calling Ain.
* **RV32** (``ريسك٣٢``): there is no RISC-V C compiler here, so the other side is two more Ain objects -- a naked
  ``_start`` written with ``@تجميع`` and a "main" that imports the library -- which still makes ``lld`` resolve
  ``CALL_PLT``, ``HI20``/``LO12_I`` and ``R_RISCV_32`` across three objects.

Every image prints the same five lines. A board object (``--لوحة lm3s6965evb --كائن``) exports its SysTick handler as
``SysTick_Handler`` and the board setup as ``ain_board_init``; a C vector table and reset handler drive it, and the
SysTick interrupt lands in Ain while its text goes out through the board's UART driver. ``__ain_heap_start`` comes from the linker script. An object with no
``@تصدير`` is refused by name.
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
EXPECTED = "42\n8\nأهلا من ملف كائني بتاع عين\n6 7\n5050\n"

LIB = """\
بره "c" {
    @اسم("c_twice")
    دالة مرتين(س: ص٣٢): ص٣٢
}

@تصدير @اسم("ain_add3")
دالة زوّد(س: ص٣٢): ص٣٢ = على مسؤوليتي { مرتين(س) } + ٨

خلي أسامي = ["صفر"، "واحد"، "اتنين"]

@تصدير @اسم("ain_name_len")
دالة طول_الاسم(ي: مقاس): مقاس = أسامي[ي].بايتات().طول

@تصدير @اسم("ain_greet")
دالة سلّم() {
    اطبع("أهلا من ملف كائني بتاع عين")
}

حط عداد: ط٣٢ = ٥

@تصدير @اسم("ain_bump")
دالة زوّد_العداد(): ط٣٢ {
    عداد += ١
    رجّع عداد
}

@تصدير @اسم("ain_sum")
دالة اجمع(ن: ط٣٢): ط٣٢ {
    حط ق = قايمة[ط٣٢].جديد(&نظام.مخصص_عمومي)
    بعدين ق.سيب()
    حط ي: ط٣٢ = ١
    طول ما ي ≤ ن { ق.ضيف(ي) والا { رجّع ٠ } ؛ ي += ١ }
    حط س: ط٣٢ = ٠
    لكل ك في ق.شريحة() { س += ك }
    رجّع س
}
"""

MAIN_C = r"""
int ain_add3(int);
unsigned ain_name_len(unsigned);
void ain_greet(void);
unsigned ain_bump(void);
unsigned ain_sum(unsigned);

int semihost(int op, void *arg);
__asm__(".syntax unified\n.thumb\n.text\n.global semihost\n.type semihost,%function\n.thumb_func\nsemihost:\n bkpt 0xab\n bx lr\n");

int c_twice(int x) { return 2 * x; }

static void put(const char *s) { semihost(4, (void *)s); }

static void num(unsigned v) {
    char b[12];
    int i = 11;
    b[i] = 0;
    do {
        unsigned q = 0;
        while (v >= 10) { v -= 10; q++; }
        b[--i] = (char)('0' + v);
        v = q;
    } while (v);
    put(b + i);
}

void reset(void) {
    num((unsigned)ain_add3(17)); put("\n");
    num(ain_name_len(1)); put("\n");
    ain_greet();
    num(ain_bump()); put(" "); num(ain_bump()); put("\n");
    num(ain_sum(100)); put("\n");
    semihost(0x18, (void *)0x20026);
    for (;;) {}
}

__attribute__((section(".vectors"), used))
const void *vectors[2] = { (void *)0x20400000, (void *)reset };
"""

LINK_ARM = """\
MEMORY { RAM0 (rwx) : ORIGIN = 0, LENGTH = 4M }
SECTIONS {
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > RAM0
  .data : { *(.data*) *(.bss*) *(COMMON) } > RAM0
}
__ain_heap_start = 0x21000000;
ENTRY(reset)
"""

START_RV = """\
بره "c" {
    @اسم("ain_main")
    دالة رئيسي()
}

دالة مدخل() {
    على مسؤوليتي { رئيسي() }
}

@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ_هنا() {
    @تجميع(\"\"\"
        li sp, 0x88000000
        call مدخل
        li a0, 0x18
        li a1, 0x20026
        slli zero, zero, 0x1f
        ebreak
        srai zero, zero, 7
    \"\"\")
}
"""

MAIN_RV = """\
بره "c" {
    @اسم("ain_add3")
    دالة زوّد٣(س: ص٣٢): ص٣٢
    @اسم("ain_name_len")
    دالة طول_اسم(ي: مقاس): مقاس
    @اسم("ain_greet")
    دالة سلّم()
    @اسم("ain_bump")
    دالة زوّد(): ط٣٢
    @اسم("ain_sum")
    دالة اجمع(ن: ط٣٢): ط٣٢
}

@تصدير @اسم("c_twice")
دالة مرتين(س: ص٣٢): ص٣٢ = س * ٢

@تصدير @اسم("ain_main")
دالة رئيسي() {
    على مسؤوليتي {
        اطبع("{زوّد٣(١٧)}")
        اطبع("{طول_اسم(١)}")
        سلّم()
        اطبع("{زوّد()} {زوّد()}")
        اطبع("{اجمع(١٠٠)}")
    }
}
"""

LINK_RV = """\
SECTIONS {
  . = 0x80000000;
  .text : { start.o(.text) *(.text) }
  .data : { *(.data) }
}
__ain_heap_start = 0x80400000;
ENTRY(_start)
"""


BOARD = """\
هات لوحة
حط نبضات: ط٣٢ = ٠

@متجه("نبض")
@نداء(مقاطعة)
دالة نبضة() {
    نبضات += ١
}

@تصدير @اسم("ain_hello")
دالة سلّم(): ط٣٢ {
    اطبع("أهلا من لوحة")
    رجّع نبضات
}

@تصدير @اسم("ain_start_tick")
دالة ابدأ_النبض() {
    لوحة.شغّل_النبض(١٠٠)
}
"""

MAIN_BOARD_C = r"""
unsigned ain_hello(void);
void ain_board_init(void);
void ain_start_tick(void);
void SysTick_Handler(void);

int semihost(int op, void *arg);
__asm__(".syntax unified\n.thumb\n.text\n.global semihost\n.type semihost,%function\n.thumb_func\nsemihost:\n bkpt 0xab\n bx lr\n");

static void put(const char *s) { semihost(4, (void *)s); }

void reset(void) {
    ain_board_init();
    /* النبض من عين: «لوحة.شغّل_النبض(١٠٠)». */
    ain_start_tick();
    while (ain_hello() < 3) {
        for (volatile int i = 0; i < 100000; i++) {}
    }
    *(unsigned *)0xE000E010 = 0;
    put("ticks ok\n");
    semihost(0x18, (void *)0x20026);
    for (;;) {}
}

__attribute__((section(".vectors"), used))
const void *vectors[16] = {
    (void *)0x20010000, (void *)reset, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, (void *)SysTick_Handler,
};
"""

LINK_BOARD = """\
MEMORY { FLASH (rx) : ORIGIN = 0, LENGTH = 256K  RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 64K }
SECTIONS {
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > FLASH
  .data : { *(.data*) *(.bss*) *(COMMON) } > RAM
}
__ain_heap_start = 0x20008000;
ENTRY(reset)
"""


@unittest.skipUnless(shutil.which("ld.lld") and shutil.which("clang"), "مفيش clang وld.lld")
class ElfObject32(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-obj32-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def dir_for(self, name: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, where: str, name: str, text: str) -> str:
        path = os.path.join(where, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def ain_object(self, where: str, name: str, text: str, row: str, *flags: str) -> str:
        src = self.write(where, name + ".عين", text)
        out = os.path.join(where, name + ".o")
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", row, "--كائن", "--من_غير_مخزن",
                               *flags, "--ناتج", out], capture_output=True, timeout=300)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return out

    def run_checked(self, args: "list[str]", cwd: str) -> None:
        # «ld.lld» على ويندوز: CreateProcess مابيزوّدش «.exe» لاسم فيه نقطة، فالمسار الكامل من which.
        done = subprocess.run([shutil.which(args[0]) or args[0], *args[1:]], capture_output=True, cwd=cwd, timeout=300)
        self.assertEqual(0, done.returncode, (args[0], done.stderr.decode("utf-8", "replace")))

    def arm(self, row: str, triple: str, cpu: str, opt: str, *flags: str) -> None:
        exe = qemu("qemu-system-arm")
        if not exe:
            self.skipTest("مفيش qemu-system-arm")
        where = self.dir_for("arm_%s_%d" % (cpu, len(flags)))
        self.ain_object(where, "lib", LIB, row, *flags)
        self.write(where, "main.c", MAIN_C)
        self.write(where, "link.ld", LINK_ARM)
        self.run_checked(["clang", "--target=" + triple, "-mcpu=" + cpu, "-ffreestanding", "-nostdlib", opt, "-c",
                          "main.c", "-o", "main.o"], where)
        self.run_checked(["ld.lld", "-T", "link.ld", "main.o", "lib.o", "-o", "out.elf"], where)
        ran = subprocess.run([exe, "-M", "mps2-an385", "-kernel", os.path.join(where, "out.elf"), "-display", "none",
                              "-monitor", "none", "-serial", "null", "-semihosting-config", "enable=on,target=native"],
                             capture_output=True, timeout=120)
        # سطور سي بـ`SYS_WRITE0` بتروح لـstderr بتاع QEMU، وعين بتكتب على المقبض ١ (stdout): كل قناة لوحدها.
        self.assertEqual("أهلا من ملف كائني بتاع عين\n", ran.stdout.decode("utf-8").replace("\r\n", "\n"))
        self.assertEqual("42\n8\n6 7\n5050\n", ran.stderr.decode("utf-8").replace("\r\n", "\n"))
        self.assertEqual(0, ran.returncode)

    def test_thumb2_links_with_c(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                self.arm("أرم٣٢", "thumbv7m-none-eabi", "cortex-m3", "-O1", *flags)

    def test_armv6m_links_with_c(self) -> None:
        # الـC بـ-O0: clang بيرجّع لفّة الطرح قسمة، وARMv6-M مالهاش `__aeabi_uidiv` هنا.
        self.arm("أرم٣٢-م٠", "thumbv6m-none-eabi", "cortex-m0", "-O0")

    def test_rv32_links_three_objects(self) -> None:
        exe = qemu("qemu-system-riscv32")
        if not exe:
            self.skipTest("مفيش qemu-system-riscv32")
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                where = self.dir_for("rv_%d" % len(flags))
                self.ain_object(where, "start", START_RV, "ريسك٣٢", *flags)
                self.ain_object(where, "main", MAIN_RV, "ريسك٣٢", *flags)
                self.ain_object(where, "lib", LIB, "ريسك٣٢", *flags)
                self.write(where, "link.ld", LINK_RV)
                self.run_checked(["ld.lld", "-T", "link.ld", "start.o", "main.o", "lib.o", "-o", "out.elf"], where)
                ran = subprocess.run([exe, "-M", "virt", "-bios", "none", "-kernel", os.path.join(where, "out.elf"),
                                      "-display", "none", "-monitor", "none", "-serial", "null",
                                      "-semihosting-config", "enable=on,target=native"], capture_output=True, timeout=120)
                self.assertEqual(EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"))

    def test_board_object_links_with_c(self) -> None:
        # «--لوحة» مع «--كائن»: `SysTick_Handler` و`ain_board_init` عامين، والخرج من سواق يوارت اللوحة.
        exe = qemu("qemu-system-arm")
        if not exe:
            self.skipTest("مفيش qemu-system-arm")
        where = self.dir_for("board")
        src = self.write(where, "board.عين", BOARD)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--لوحة", "lm3s6965evb", "--كائن",
                               "--من_غير_مخزن", "--ناتج", os.path.join(where, "board.o")], capture_output=True, timeout=300)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        self.write(where, "main.c", MAIN_BOARD_C)
        self.write(where, "link.ld", LINK_BOARD)
        self.run_checked(["clang", "--target=thumbv7m-none-eabi", "-mcpu=cortex-m3", "-ffreestanding", "-nostdlib",
                          "-O1", "-c", "main.c", "-o", "main.o"], where)
        self.run_checked(["ld.lld", "-T", "link.ld", "main.o", "board.o", "-o", "out.elf"], where)
        ran = subprocess.run([exe, "-M", "lm3s6965evb", "-kernel", os.path.join(where, "out.elf"), "-display", "none",
                              "-monitor", "none", "-serial", "stdio", "-semihosting-config", "enable=on,target=native"],
                             capture_output=True, timeout=120)
        out = ran.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        self.assertIn("أهلا من لوحة\n", out)
        self.assertIn("ticks ok", ran.stderr.decode("utf-8", "replace"))
        self.assertEqual(0, ran.returncode)

    def test_object_without_exports_is_refused(self) -> None:
        where = self.dir_for("empty")
        src = self.write(where, "فاضي.عين", "دالة مساعد(): ص٣٢ = ٤٢\n")
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", "ريسك٣٢", "--كائن",
                               "--من_غير_مخزن", "--ناتج", os.path.join(where, "x.o")], capture_output=True, timeout=300)
        self.assertNotEqual(0, done.returncode)
        self.assertIn("من غير ولا دالة «@تصدير»", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
