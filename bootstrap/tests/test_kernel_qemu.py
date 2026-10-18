"""The kernel in ``نواة/`` is built and **booted** under QEMU.

Every other test in this suite inspects an artefact: it decodes words, reads
section headers, compares two compilers.  This one runs a kernel on a CPU and
reads what it says over the UART, which is the only check that covers the whole
chain at once -- the raw-image writer, the boot stub, ``SP`` setup, a symbol
branch out of ``@تجميع``, a 128-byte-aligned vector table, ``VBAR_EL1``, the
``SYS`` family, and address translation.

Skipped when ``qemu-system-aarch64`` is not installed; the rest of the suite
does not depend on it.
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
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
KERNEL = os.path.join(PROJECT, "نواة", "بداية.عين")

#: Where ``-kernel`` puts a raw image on ``-machine virt``, established with
#: ``-d in_asm`` rather than taken from documentation.
LOAD_ADDRESS = 0x40080000

BUILD_TIMEOUT = 300.0
BOOT_SECONDS = 25.0

#: Extra places to look on Windows, where winget does not touch PATH.
QEMU_DIRS = [
    r"C:\Program Files\qemu",
    r"C:\Program Files (x86)\qemu",
]


def find_qemu() -> str | None:
    found = shutil.which("qemu-system-aarch64")
    if found:
        return found
    for directory in QEMU_DIRS:
        candidate = os.path.join(directory, "qemu-system-aarch64.exe")
        if os.path.isfile(candidate):
            return candidate
    return None


class KernelBoots(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _output: str = ""
    _qemu: str | None = None
    _image: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(KERNEL):
            raise unittest.SkipTest("مفيش نواة")
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-kernel-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

        image = os.path.join(cls._tmp.name, "نواة.bin")
        done = subprocess.run(
            [exe, "ابني", KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError(
                "النواة مش بتترجم:\n"
                + done.stderr.decode("utf-8", "replace")[:2000]
            )

        cls._qemu = qemu
        cls._image = image
        cls._output = cls.boot()

    @classmethod
    def boot(cls, extra: list[str] | None = None) -> str:
        """Run the kernel and return what it said over the UART.

        It halts in ``wfi`` and never exits, so the timeout *is* the end of
        the run and the output produced before it is what we read.
        """
        assert cls._qemu and cls._image
        argv = [cls._qemu, "-machine", "virt", "-cpu", "cortex-a72",
                "-nographic", "-kernel", cls._image] + list(extra or ())
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=BOOT_SECONDS)
            raw = ran.stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        return raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_kernel_reaches_ain_code_and_reads_its_own_registers(self) -> None:
        """Boot stub, stack, symbol branch, then عين with strings and calls."""
        self.assertIn("عين — نواة بتشتغل", self._output)
        self.assertIn("مستوى الاستثناء: EL1", self._output)
        # MIDR of the CPU we asked QEMU for; read by the kernel, not by us.
        self.assertIn("MIDR_EL1: 0x00000000410fd083", self._output)

    def test_address_translation_is_actually_on(self) -> None:
        """``SCTLR_EL1.M`` read back, not assumed.

        Every line before this one would print identically with the MMU off --
        that is the point of reading the bit rather than trusting that the
        sequence ran.
        """
        self.assertIn("الذاكرة الافتراضية اشتغلت.", self._output)
        self.assertIn("SCTLR_EL1.M = 1", self._output)

    def test_the_kernel_reads_its_memory_from_the_device_tree(self) -> None:
        """RAM size is discovered, not assumed.

        QEMU hands a flattened device tree in ``x0`` (the arm64 Linux boot
        protocol), and the kernel walks it: header magic, the struct block's
        tokens, the ``memory`` node, its ``reg`` property.  Everything in a
        DTB is big-endian, so every read is byte-swapped by hand.

        Booting once and seeing "128 MiB" would prove nothing -- that is
        QEMU's default, and a hardcoded constant would look identical.  So the
        machine is given a *different* amount and the kernel must report that
        instead.
        """
        self.assertIn("الرام: 0x0000000040000000", self._output)
        self.assertIn("وحجمها 0x0000000008000000", self._output)   # 128 MiB

        bigger = self.boot(["-m", "256"])
        self.assertIn("وحجمها 0x0000000010000000", bigger)         # 256 MiB
        self.assertNotIn("وحجمها 0x0000000008000000", bigger)

    def test_a_hardware_interrupt_is_taken_and_returned_from(self) -> None:
        """The timer fires, ``@نداء(مقاطعة)`` handles it, and control resumes.

        This is the first time the kernel touches a real device.  The chain is
        long and every link is load-bearing: the GIC is programmed over MMIO,
        the virtual timer is armed from ``CNTFRQ_EL0``, ``DAIF`` is unmasked,
        entry 5 of the vector table (current EL, ``SP_ELx``, IRQ) branches to a
        عين function, the compiler writes the register save/restore and the
        ``eret`` around it, and the handler acknowledges through ``GICC_IAR``
        and ``GICC_EOIR`` so the next one can arrive.

        Three ticks rather than one: a single tick could be an interrupt that
        fired and never returned properly.  Three means ``eret`` put the world
        back each time, and the main loop's ``wfi`` woke and re-slept.

        The line after them is what proves the return: ordinary عين code
        running again, after the handler.
        """
        for tick in ("دقّة 1", "دقّة 2", "دقّة 3"):
            self.assertIn(tick, self._output)
        self.assertIn("تلات دقّات وصلوا.", self._output)

    def test_a_read_only_page_is_enforced_by_the_hardware(self) -> None:
        """Reading the protected block works; writing to it faults.

        The page tables are two levels deep -- a table descriptor at level 1
        pointing at 512 two-megabyte blocks at level 2 -- and the tables
        themselves come out of the kernel's own page allocator.  One block is
        mapped ``AP=10``, read-only at EL1.

        ``ESR_EL1 = 0x9600004E`` says three separate things at once, which is
        why it is asserted whole rather than by parts:

        * ``EC = 0x25`` -- data abort taken from the current exception level;
        * ``WnR`` (bit 6) set -- it was a *write* that faulted, so the read
          before it really did succeed;
        * ``DFSC = 0b001110`` -- **permission** fault at **level 2**.

        That last one is the interesting part.  A permission fault at level 2
        can only be reported if the walk descended a level-1 table descriptor
        and found a level-2 block -- so it proves the translation is real, not
        merely that ``SCTLR_EL1.M`` is set.  A translation fault would have
        proved much less.
        """
        self.assertIn("قرينا من المنطقة المحمية، عدّت.", self._output)
        self.assertIn("!! استثناء", self._output)
        self.assertIn("ESR_EL1 = 0x000000009600004e", self._output)
        self.assertIn("(EC = 0x0000000000000025)", self._output)
        self.assertIn("FAR_EL1 = 0x0000000040400000", self._output)

    def test_thread_local_block_comes_from_the_template(self) -> None:
        """W-4: ``معدن.جهّز_كتلة_الخيط`` copies the ``@محلي_للخيط`` template (99) and
        points ``tpidr_el1`` at the block; the kernel reads the variable through it."""
        self.assertIn("محلي الخيط من القالب: 0x0000000000000063", self._output)

    def test_interrupt_masking_nests(self) -> None:
        """``معدن.امنع_المقاطعات`` twice, restored inner then outer.

        The inner restore must leave ``DAIF.I`` set and the outer one must put
        back exactly what was there -- the kernel reads ``DAIF`` itself at each
        step and prints one line only when all three agree.
        """
        self.assertIn("تداخل منع المقاطعات: سليم", self._output)

    def test_one_core_is_told_there_is_no_second(self) -> None:
        """Without ``-smp 2`` PSCI ``CPU_ON`` fails and the kernel says so.

        ``-2`` is ``INVALID_PARAMETERS``: there is no CPU with MPIDR 1.  The
        kernel keeps going instead of waiting for a core that never comes.
        """
        self.assertIn("CPU_ON رجّع 0xfffffffffffffffe", self._output)
        self.assertIn("قرينا من المنطقة المحمية، عدّت.", self._output)

    def test_two_cores_race_without_the_spin_lock_and_agree_with_it(self) -> None:
        """M12-أ W-2: two cores, one counter, 100000 increments each.

        The second core is started with PSCI ``CPU_ON`` over the conduit the
        device tree names (``hvc`` on ``virt``), gets the shared block's
        address in ``context_id`` and turns on translation with the same
        tables.  Both cores first increment the counter with a plain
        load-add-store: the sum **must be wrong**.  That is the oracle check --
        if QEMU ran the cores one after the other the second half proves
        nothing.  Then both increment through ``معدن.قفل_دوّار[ص٦٤]`` and the
        sum must be exactly 200000.
        """
        output = self.boot(["-smp", "2"])
        match = re.search(r"نواتين من غير قفل: (\d+)", output)
        self.assertIsNotNone(match, output[-2000:])
        assert match
        self.assertLess(int(match.group(1)), 200000,
                        "من غير القفل طلع صح — المسخّر مش مشغّل النواتين مع بعض")
        self.assertIn("نواتين بالقفل الدوّار: 200000", output)
        # W-4: «@محلي_للخيط» من غير نظام نسخة لكل معالج — كل نواة كتبت رقمها في نسختها
        # وقرته بعد ما التانية كتبت في نسختها هي.
        self.assertIn("محلي الخيط لكل نواة: 0 1", output)
        self.assertIn("ESR_EL1 = 0x000000009600004e", output)


FRAME_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "01_إطار_المقاطعة.عين")


class InterruptFrame(unittest.TestCase):
    """``@نداء(مقاطعة)`` with ``(إطار: &معدن.إطار_مقاطعة)``: changes survive ``eret``.

    A syscall needs to set the caller's return register and a context switch
    needs to choose where execution resumes -- neither is possible if the
    compiler restores exactly what it saved.  The kernel takes a ``brk``, whose
    ``ELR_EL1`` points *at* the ``brk``: the handler adds four and writes 42 into
    ``x0``.  Oracle, checked by hand when this landed: without the ELR change the
    kernel loops on the same exception and never prints «بعد البرك»; without the
    ``x0`` write it prints 7.
    """

    _tmp = None
    _output = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-frame-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        image = os.path.join(cls._tmp.name, "إطار.bin")
        done = subprocess.run(
            [exe, "ابني", FRAME_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)],
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة الإطار مش بتترجم:\n" + done.stderr.decode("utf-8", "replace")[:2000])
        argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            raw = subprocess.run(argv, capture_output=True, timeout=10).stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        cls._output = raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_handler_moves_the_resume_address(self) -> None:
        self.assertIn("بعد البرك", self._output, self._output[-1000:])
        self.assertIn("المعالج اشتغل 1 مرة", self._output)

    def test_a_register_written_in_the_frame_is_what_the_code_sees(self) -> None:
        self.assertIn("x0 = 42", self._output)

    def test_the_saved_state_reads_back(self) -> None:
        self.assertIn("الوضع اللي اتقاطع: 5", self._output)   # EL1h



EL2_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "07_مقاطعة_EL2.عين")


class InterruptFrameAtEL2(unittest.TestCase):
    """``@نداء(مقاطعة، EL2)``: the frame holds ``ELR_EL2``/``SPSR_EL2``, so a hypervisor's handler is not naked.

    ``-M virt,virtualization=on`` starts the kernel at EL2.  A ``brk`` at EL2 enters one handler, which adds four
    to ``الرجوع`` and writes 42 into ``س[٠]``; then the kernel drops to EL1 with ``eret`` and EL1 does ``hvc #0``,
    which enters the second handler through the lower-EL entry, and it adds 100 to ``x0``.  Each reads the saved
    mode back from ``الحالة``: 9 is ``EL2h``, 5 is ``EL1h``.  Oracle, checked when this landed: the compiler before
    it accepted the attribute and saved ``ELR_EL1``, so the change to ``الرجوع`` went nowhere and the kernel looped
    on the ``brk`` forever after «بدأنا في EL2».
    """

    _tmp = None
    _output = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-el2-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        image = os.path.join(cls._tmp.name, "el2.bin")
        done = subprocess.run(
            [exe, "ابني", EL2_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)],
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة EL2 مش بتترجم:\n" + done.stderr.decode("utf-8", "replace")[:2000])
        argv = [qemu, "-machine", "virt,virtualization=on", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            raw = subprocess.run(argv, capture_output=True, timeout=10).stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        cls._output = raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_kernel_starts_at_el2(self) -> None:
        self.assertIn("بدأنا في EL2", self._output, self._output[-1000:])

    def test_a_same_level_exception_moves_elr_el2_and_writes_x0(self) -> None:
        self.assertIn("بعد البرك: x0 = 42", self._output, self._output[-1000:])
        self.assertIn("معالج البرك اشتغل 1 مرة، الوضع 9", self._output)   # EL2h

    def test_a_hypervisor_call_from_el1_returns_through_the_frame(self) -> None:
        self.assertIn("في EL1", self._output, self._output[-1000:])
        self.assertIn("بعد hvc: x0 = 107", self._output)
        # EC 0x16 = HVC من AArch64، والوضع ٥ = EL1h.
        self.assertIn("معالج hvc اشتغل 1 مرة، الوضع 5، السبب 22", self._output)
        self.assertIn("خلص", self._output)


SCAN_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "08_مسح_من_غير_MMU.عين")


class WordScanWithTheMmuOff(unittest.TestCase):
    """17-d: ``نص.دوّر``/``سطور()``/``اقسم`` scan word by word, and a kernel with the MMU off still runs them.

    With the MMU off all memory is Device memory, where an unaligned word load is a Data Abort.  The kernel
    scans strings starting at every offset 0..7, at -O0 and -O1; the answer (1856) is the byte-by-byte
    library's.  Oracle, checked when this landed: the same scan with the aligned head removed (word loads from
    the string's first byte) passes every hosted test and takes the exception here («استثناء»).
    """

    _tmp = None
    _outputs: "dict[str, str]" = {}

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-scan-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._outputs = {}
        for flags in ([], ["-O1"]):
            image = os.path.join(cls._tmp.name, "مسح%s.bin" % "".join(flags))
            done = subprocess.run(
                [exe, "ابني", SCAN_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
                 "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + flags,
                capture_output=True, timeout=BUILD_TIMEOUT)
            if done.returncode != 0 or not os.path.isfile(image):
                raise AssertionError("نواة المسح مش بتترجم:\n" + done.stderr.decode("utf-8", "replace")[:2000])
            argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
            try:
                raw = subprocess.run(argv, capture_output=True, timeout=10).stdout
            except subprocess.TimeoutExpired as expired:
                raw = expired.stdout or b""
            cls._outputs["".join(flags) or "-O0"] = raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_every_offset_scans_without_a_fault(self) -> None:
        for level, output in self._outputs.items():
            with self.subTest(level):
                self.assertNotIn("استثناء", output)
                self.assertIn("المجموع 1856", output, output[-500:])
                self.assertIn("خلص", output)


X64_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "02_x64_مقاطعات_وخيط.عين")
X64_ROUTINES = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "09_x64_روتينات_البايتات.عين")
X64_FLOAT_COERCION = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "13_x64_تعويض_عشري.عين")
X64_ZERO_COUNTS = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "14_x64_عدّ_الأصفار.عين")
REQUESTS_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "03_طلبات_النواة.عين")


class KernelRequests(unittest.TestCase):
    """Three things a kernel asked the compiler for, booted together on ``qemu-system-aarch64``.

    Each line of output is a thing that did not compile before: a naked function with parameters and a
    return value (a context switch needs both), the section-bound symbols a kernel reads to give its own
    ``.text`` and ``.data`` different permissions, and ``وقّف`` in a freestanding build -- which used to
    drag in printing and fail the link on ``__ain_write`` even though the trap hook worked.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _output = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-requests-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        image = os.path.join(cls._tmp.name, "طلبات.bin")
        done = subprocess.run(
            [exe, "ابني", REQUESTS_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)],
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة الطلبات مش بتترجم:\n"
                                 + done.stderr.decode("utf-8", "replace")[:2000])
        argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=BOOT_SECONDS)
            raw = ran.stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        cls._output = raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_a_naked_function_takes_parameters_and_returns(self) -> None:
        """``@بدون_مقدمة`` with parameters: the convention puts them in x0/x1 and the result in x0."""
        self.assertIn("عارية: 42", self._output)

    def test_a_naked_function_can_swap_through_a_pointer(self) -> None:
        """The shape a context switch needs: read through a pointer parameter, write it, return the old."""
        self.assertIn("بدّل: 7 99", self._output)

    def test_section_bounds_are_readable_at_runtime(self) -> None:
        """``__ain_sec_<name>_start|_end``: text is non-empty, the stack section is above it, both in the image.

        Ordering is the point -- a kernel uses these to mark its code executable and its data writable, so
        bounds that overlapped or ran backwards would hand it the wrong pages.
        """
        self.assertIn("النص: 1 1 1", self._output)

    def test_panic_reaches_the_hook_with_its_message(self) -> None:
        """``وقّف("…")`` freestanding: the literal goes in the trap table and the halt hook receives it.

        Before this, the message was written with the same machinery as ``اطبع`` and the link failed on
        ``__ain_write`` -- in a build that by definition has no output device.
        """
        self.assertIn("الخطّاف: الليد مش بيرد", self._output)
        self.assertIn("خلص", self._output)


PRINT_HOOK_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "10_خطاف_الطباعة.عين")


class PrintHook(unittest.TestCase):
    """``نظام.عند_الطباعة`` in a kernel with no board descriptor, on ``qemu-system-aarch64``.

    Without the hook ``اطبع`` is a compile error on this row (no output device). A program that installs
    one gets ``__ain_write`` as a call into it: bytes printed before the installation are dropped, the
    channel arrives with the bytes, and the trap writes its ``file:line:col: reason`` line through the same
    hook before the halt hook runs.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""
    _qemu = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._qemu = qemu
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-print-hook-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def boot(self, name: str, extra: "list[str]") -> "list[str]":
        assert self._tmp
        image = os.path.join(self._tmp.name, name + ".bin")
        done = subprocess.run(
            [self._exe, "ابني", PRINT_HOOK_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + extra,
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        argv = [self._qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            raw = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=6.0).stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        return raw.decode("utf-8", "replace").replace("\r\n", "\n").splitlines()

    def test_printing_and_the_trap_line_go_through_the_hook(self) -> None:
        lines = self.boot("خطاف", [])
        self.assertEqual(len(lines), 4, lines)
        self.assertEqual(lines[:2], ["أهلا من النواة 42", "!على الأخطاء!"])
        self.assertTrue(lines[2].startswith("!") and lines[2].endswith("10_خطاف_الطباعة.عين:58:10: فهرس بره المدى!"),
                        lines)
        self.assertEqual(lines[3], "الخطّاف خد الرسالة")

    def test_the_call_chain_is_written_through_the_hook(self) -> None:
        """``--رموز`` freestanding: the frame walker writes through ``__ain_write`` -- the hook.

        The chain has a frame record that is not عين's in the middle (return address ``0x1000``, built by
        hand in ``بإطار_غريب``): it gets the marker line instead of vanishing. And the MMU is off here, so
        the walker's unaligned read of a name length -- fine under an OS -- has to be done bytewise.
        """
        lines = self.boot("خطاف_رموز", ["--رموز"])
        module = "اختبارات.نواة.10_خطاف_الطباعة."
        self.assertEqual(lines[3:], [
            "!سلسلة النداء:!",
            "!  عند !" + module + "الجوانية!",
            "!  عند !" + module + "باطار_غريب!",
            "!  عند ؟ (إطار مش في جدول الأسامي)!",
            "!  عند !" + module + "الوسطانية!",
            "!  عند !" + module + "الرييسية!",
            "الخطّاف خد الرسالة",
        ], lines)

    def test_without_the_hook_printing_is_still_a_compile_error(self) -> None:
        """The same row without ``نظام.عند_الطباعة``: exactly the diagnostic it always was."""
        assert self._tmp
        path = os.path.join(self._tmp.name, "من_غير_خطاف.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('@تصدير @اسم("_start")\nدالة بداية() {\n    اطبع("أهلا")\n}\n')
        done = subprocess.run(
            [self._exe, "ابني", path, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, "لا.bin"),
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 1)
        self.assertIn("خطأ: «اطبع» مش موجودة في البناء من غير نظام تحتك (من_غير_نظام-arm64)",
                      done.stderr.decode("utf-8", "replace"))


HALT_HOOK_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "11_خطاف_الوقف.عين")


class HaltHook(unittest.TestCase):
    """``نظام.عند_الوقف`` in a freestanding arm64 kernel.

    The library call used to be refused everywhere but native Linux, so a kernel could only install a hook
    by exporting ``__ain_panic_hook`` itself. Now the call stores into a slot of its own: the trap hands
    it the message, and when it returns the kernel's exported slot is still called.
    """

    def test_the_library_hook_runs_and_then_the_kernel_slot(self) -> None:
        qemu = find_qemu()
        if qemu is None:
            self.skipTest("مفيش qemu-system-aarch64")
        with tempfile.TemporaryDirectory(prefix="ain-halt-kernel-", ignore_cleanup_errors=True) as tmp:
            exe = os.environ.get("AIN")
            if not exe:
                exe = os.path.join(tmp, "عين١.exe")
                ok, text = stage0_build(ENTRY, exe)
                self.assertTrue(ok, text)
            image = os.path.join(tmp, "وقف.bin")
            done = subprocess.run(
                [exe, "ابني", HALT_HOOK_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
                 "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)], capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
            argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
            try:
                raw = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=6.0).stdout
            except subprocess.TimeoutExpired as expired:
                raw = expired.stdout or b""
        self.assertEqual(raw.decode("utf-8", "replace").replace("\r\n", "\n").splitlines(),
                         ["قبل الفخ", "عند_الوقف: فهرس بره المدى", "خانة النواة: فهرس بره المدى"])


ELECTION_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "12_انتخاب_الفخ.عين")
FREESTANDING_ROW = os.path.join(PROJECT, "مترجم", "أهداف", "من_غير_نظام-arm64.هدف")


class TrapElection(unittest.TestCase):
    """Two cores trap at the same moment (``-smp 2``): one message, not two interleaved.

    The hosted runtimes elect one trapping thread (``__ain_elect``, S6); the freestanding trap did not, so
    two cores both walked into the kernel's halt hook and their bytes mixed on the UART.  A descriptor that
    says ``الأنوية = 2`` now gets the same election in ``__ain_trap``: the first core in calls the hooks,
    every later one sleeps in ``wfi``.  The shipped row leaves the count unset, and such an image is
    byte-for-byte what it was -- which is why the first boot below still shows the mixed output, and that
    is the oracle: if QEMU ran the cores one after the other this test would prove nothing.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""
    _qemu = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._qemu = qemu
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-election-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def boot(self, name: str, extra: "list[str]") -> bytes:
        assert self._tmp
        image = os.path.join(self._tmp.name, name + ".bin")
        done = subprocess.run(
            [self._exe, "ابني", ELECTION_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + extra,
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        argv = [self._qemu, "-machine", "virt", "-cpu", "cortex-a72", "-smp", "2", "-nographic", "-kernel", image]
        try:
            return subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=6.0).stdout
        except subprocess.TimeoutExpired as expired:
            return expired.stdout or b""

    def test_two_cores_trapping_at_once_print_one_message(self) -> None:
        assert self._tmp
        two = os.path.join(self._tmp.name, "نواتين.هدف")
        with open(FREESTANDING_ROW, encoding="utf-8") as handle:
            row = handle.read()
        with open(two, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(row + "الأنوية = 2\n")
        want = "<فهرس بره المدى>\n".encode("utf-8")
        mixed = self.boot("من_غير_انتخاب", []).replace(b"\r\n", b"\n")
        self.assertEqual(mixed.count(b"<"), 2, "النواتين ما وقعوش مع بعض — المسخّر مش مشغّلهم في نفس الوقت")
        self.assertNotEqual(mixed, want)
        for attempt in range(3):
            with self.subTest(attempt=attempt):
                self.assertEqual(self.boot("بانتخاب", ["--هدف", two]).replace(b"\r\n", b"\n"), want)


GUARD_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "04_حارس_المكدس.عين")


class StackGuard(unittest.TestCase):
    """``--حارس_مكدس``: a kernel stack overflow is caught instead of silently stomping memory.

    The same kernel is booted twice -- with the flag and without -- and that pair is the whole point.
    With it, the prologue that crosses ``__ain_stack_limit`` disarms the limit and jumps to the kernel's
    ``__ain_stack_overflow`` handler, which prints the depth it died at. Without it, the recursion runs off
    the stack and the kernel dies with nothing to say, which is exactly the complaint.

    The first line also guards a separate fix: a local array copied from an unaligned template. The
    word-wise memory routines (M17) read 8 bytes from an odd address, which is fine under an OS and a Data
    Abort in a kernel with the MMU off -- every byte of memory is Device-nGnRnE there.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _guarded = ""
    _bare = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-guard-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._guarded = cls.boot(exe, qemu, "محروسة", ["--حارس_مكدس"])
        cls._bare = cls.boot(exe, qemu, "عريانة", [])

    @classmethod
    def boot(cls, exe: str, qemu: str, name: str, extra: "list[str]") -> str:
        assert cls._tmp
        image = os.path.join(cls._tmp.name, name + ".bin")
        done = subprocess.run(
            [exe, "ابني", GUARD_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + extra,
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة الحارس مش بتترجم:\n"
                                 + done.stderr.decode("utf-8", "replace")[:2000])
        argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=BOOT_SECONDS)
            raw = ran.stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        return raw.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_an_unaligned_local_copy_survives_with_the_mmu_off(self) -> None:
        """Both builds print this: the memory routines fall back to bytes when either side is unaligned."""
        self.assertIn("النسخة: 9", self._guarded)
        self.assertIn("النسخة: 9", self._bare)

    def test_the_guard_catches_the_overflow_and_names_the_depth(self) -> None:
        """32 KiB of stack over ~208-byte frames is ~157 calls, and the handler says which one died."""
        self.assertIn("فاض عند عمق", self._guarded)
        self.assertIn("خلص", self._guarded)
        depth = int(self._guarded.split("فاض عند عمق")[1].split()[0])
        self.assertGreater(depth, 100, self._guarded)
        self.assertLess(depth, 400, self._guarded)

    def test_without_the_flag_the_kernel_dies_silently(self) -> None:
        """The oracle: this is the behaviour the guard exists to replace, not a hypothetical."""
        self.assertNotIn("فاض عند عمق", self._bare)
        self.assertNotIn("ما فاضش", self._bare)


PAC_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "05_توقيع_الرجوع.عين")
#: ‏`BTI C` — تلميح رقم ٣٤، الكلمة اللي كل دالة بتبدأ بيها مع `--تعليم_الفروع`.
BTI_C = 0xD503245F


class PointerAuthentication(unittest.TestCase):
    """ق-٥: ``--توقيع_الرجوع`` (PAC) stops a forged return address, and ``--تعليم_الفروع`` (BTI) emits
    a landing pad at every function entry.

    The kernel forges its own saved ``x30`` to point at a "hacker" function -- the shape of a ROP gadget --
    and the three runs below are the whole argument:

    * ``-cpu max`` with the flag: the hacker never runs. ``autiasp`` poisons the forged pointer.
    * ``-cpu max`` without it: the hacker prints. This is the oracle -- the attack does work.
    * ``cortex-a72`` with the flag: the hacker prints too, and the kernel runs *at all*, which is the
      portability claim: PAC instructions are hints, so an image built with them still runs on a CPU
      that has no pointer authentication.

    BTI is checked on the image rather than by running: enforcement needs the kernel's own page tables to
    mark pages Guarded and ``SCTLR_EL1.BT``, which is the kernel's half of the contract, not the compiler's.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _guarded_max = ""
    _bare_max = ""
    _guarded_old = ""
    _bti_words = 0
    _plain_words = 0

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-pac-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        signed = cls.build(exe, "موقّعة", ["--توقيع_الرجوع"])
        plain = cls.build(exe, "عادية", [])
        marked = cls.build(exe, "معلّمة", ["--تعليم_الفروع"])
        cls._guarded_max = cls.boot(qemu, signed, "max")
        cls._bare_max = cls.boot(qemu, plain, "max")
        cls._guarded_old = cls.boot(qemu, signed, "cortex-a72")
        cls._bti_words = cls.count_words(marked, BTI_C)
        cls._plain_words = cls.count_words(plain, BTI_C)

    @classmethod
    def build(cls, exe: str, name: str, extra: "list[str]") -> str:
        assert cls._tmp
        image = os.path.join(cls._tmp.name, name + ".bin")
        done = subprocess.run(
            [exe, "ابني", PAC_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + extra,
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة PAC مش بتترجم:\n" + done.stderr.decode("utf-8", "replace")[:2000])
        return image

    @classmethod
    def boot(cls, qemu: str, image: str, cpu: str) -> str:
        argv = [qemu, "-machine", "virt", "-cpu", cpu, "-nographic", "-kernel", image]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=BOOT_SECONDS)
            raw = ran.stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        return raw.decode("utf-8", "replace")

    @staticmethod
    def count_words(image: str, word: int) -> int:
        with open(image, "rb") as handle:
            data = handle.read()
        return sum(1 for off in range(0, len(data) - 3, 4)
                   if struct.unpack_from("<I", data, off)[0] == word)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_a_forged_return_address_is_caught(self) -> None:
        self.assertIn("PAC اتفعّل", self._guarded_max)
        self.assertNotIn("اتسرقت", self._guarded_max)

    def test_without_signing_the_forgery_works(self) -> None:
        """The oracle. Without this run, "the hacker did not print" would prove nothing."""
        self.assertIn("اتسرقت", self._bare_max)

    def test_a_signed_image_still_runs_where_there_is_no_pac(self) -> None:
        """PAC instructions are hints: on ``cortex-a72`` they are ``nop`` and the kernel runs unprotected."""
        self.assertIn("مفيش PAC", self._guarded_old)
        self.assertIn("اتسرقت", self._guarded_old)

    def test_bti_lands_a_pad_at_every_function(self) -> None:
        """``--تعليم_الفروع`` adds ``BTI C`` words; without it the image has none."""
        self.assertEqual(self._plain_words, 0)
        self.assertGreater(self._bti_words, 3, "مفيش علامات هدف نداء في الصورة")


RELOC_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "06_جدول_التموضع.عين")
#: The kernel copies itself here, 0xF80000 above where ``-kernel`` put it.
RELOC_TARGET = 0x41000000


class RelocationTable(unittest.TestCase):
    """ق-٦: ``--جدول_التموضع`` makes a raw image self-relocatable, and the kernel proves it by moving.

    Code عين emits is PC-relative, so it already runs anywhere.  What does not move is an **absolute pointer
    stored in data** -- a `نص` global holds the address of its bytes, and that address is baked in at link
    time.  Copy the image elsewhere and every such pointer still names the old copy.  The table is the list
    of those words: a ``ط٣٢`` count at byte 8, a ``ط٣٢`` table offset at byte 12, then one ``ط٣٢`` RVA per
    64-bit word that holds an address.

    The boot is the whole argument, and it carries its own oracle in one run.  The kernel copies itself to
    ``RELOC_TARGET``, **scribbles ``?`` over the greeting's bytes in the old image**, then reads the greeting
    through the new copy's still-unfixed pointer -- which prints question marks, because that pointer is still
    aimed at the old bytes.  Only then does it add the delta to every word the table names and branch into the
    new copy, where the same greeting prints intact.  Built without the flag the count is zero and the kernel
    says so, which is the other half of the oracle: without the table it cannot move at all.

    The search in step 3 matters too: the kernel does not trust an RVA handed to it, it scans the table for
    the entry whose word equals the greeting's old address.  If the linker had left that pointer out, the
    kernel would print ``مش في الجدول`` and this test would fail on a table that merely looked plausible.
    """

    _tmp: "tempfile.TemporaryDirectory | None" = None
    _moved = ""
    _plain = ""
    _image = b""
    _plain_image = b""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = find_qemu()
        if qemu is None:
            raise unittest.SkipTest("مفيش qemu-system-aarch64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-reloc-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._moved, cls._image = cls.boot(exe, qemu, "بجدول", ["--جدول_التموضع"])
        cls._plain, cls._plain_image = cls.boot(exe, qemu, "عريانة", [])

    @classmethod
    def boot(cls, exe: str, qemu: str, name: str, extra: "list[str]") -> "tuple[str, bytes]":
        assert cls._tmp
        image = os.path.join(cls._tmp.name, name + ".bin")
        done = subprocess.run(
            [exe, "ابني", RELOC_KERNEL, "--مكتبة", LIBRARY, "--ناتج", image,
             "--خام", "--أساس_الصورة", str(LOAD_ADDRESS)] + extra,
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة التموضع مش بتترجم:\n"
                                 + done.stderr.decode("utf-8", "replace")[:2000])
        with open(image, "rb") as handle:
            blob = handle.read()
        argv = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", image]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=BOOT_SECONDS)
            raw = ran.stdout
        except subprocess.TimeoutExpired as expired:
            raw = expired.stdout or b""
        return raw.decode("utf-8", "replace"), blob

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_table_is_where_the_contract_says(self) -> None:
        """Count at byte 8, offset at byte 12, and the table runs to the end of the image."""
        count, offset = struct.unpack_from("<II", self._image, 8)
        self.assertGreater(count, 0)
        self.assertEqual(offset % 8, 0, "الجدول مش متحاذي")
        self.assertEqual(offset + count * 4, len(self._image), "الجدول مش آخر حاجة في الصورة")

    def test_every_entry_names_a_word_holding_an_image_address(self) -> None:
        """Not "the table has entries" -- each RVA is read and the word there must point inside the image."""
        count, offset = struct.unpack_from("<II", self._image, 8)
        for rva in struct.unpack_from("<%dI" % count, self._image, offset):
            self.assertLessEqual(rva + 8, len(self._image), f"مدخل بره الصورة: {rva:#x}")
            word = struct.unpack_from("<Q", self._image, rva)[0]
            self.assertTrue(LOAD_ADDRESS <= word < LOAD_ADDRESS + len(self._image),
                            f"الكلمة عند {rva:#x} مش عنوان في الصورة: {word:#x}")

    def test_the_kernel_runs_from_the_new_address(self) -> None:
        """Two ``adr`` readings a whole image apart: the second line is the moved copy talking."""
        self.assertIn("قبل النقل", self._moved)
        self.assertIn("اتنقلت", self._moved)
        found = re.findall(r"(?:قبل النقل|اتنقلت)\n([0-9a-f]{8})", self._moved)
        self.assertEqual(len(found), 2, self._moved)
        before, after = (int(x, 16) for x in found)
        self.assertEqual(after - before, RELOC_TARGET - LOAD_ADDRESS, self._moved)

    def test_the_unfixed_pointer_reads_the_scribbled_bytes(self) -> None:
        """The oracle, in the same boot: before the delta is applied the copy still reads the old image."""
        self.assertIn("?" * 20, self._moved, self._moved)

    def test_the_fixed_pointer_reads_the_greeting(self) -> None:
        """And after it: the same global, now resolving inside the new copy."""
        self.assertIn("النسخة المنقولة بتتكلم", self._moved.split("اتنقلت")[1])
        self.assertIn("خلص", self._moved)
        self.assertNotIn("مش في الجدول", self._moved)

    def test_x64_multiboot_image_refuses_the_table_by_name(self) -> None:
        """A multiboot header needs 32-bit absolute addresses (``.long الترويسة``), and the table's words are
        64-bit: since ق-٣٥ the linker refuses that pair by name instead of writing a table that misses them.

        This test used to assert that the x64 kernel boots with the table appended.  It had been failing since
        the refusal landed, unseen: the Mac gate runs without QEMU on its PATH, so the whole class was skipped.
        """
        assert self._tmp is not None
        exe = os.environ.get("AIN") or os.path.join(self._tmp.name, "عين١.exe")
        image = os.path.join(self._tmp.name, "x64-reloc.bin")
        done = subprocess.run(
            [exe, "ابني", X64_KERNEL, "--مكتبة", LIBRARY, "--هدف", "x64", "--من_غير_نظام",
             "--خام", "--أساس_الصورة", str(X64_LOAD), "--ناتج", image, "--جدول_التموضع"],
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("عنوان مطلق ٣٢ بت", done.stderr.decode("utf-8", "replace"))

    def test_without_the_flag_there_is_no_table_and_no_move(self) -> None:
        """The other half of the oracle, and the image is smaller by exactly the table."""
        self.assertIn("مفيش جدول", self._plain)
        self.assertNotIn("اتنقلت", self._plain)
        self.assertEqual(struct.unpack_from("<II", self._plain_image, 8), (0, 0))
        count = struct.unpack_from("<I", self._image, 8)[0]
        self.assertGreaterEqual(len(self._image) - len(self._plain_image), count * 4)


X64_LOAD = 0x100000
MULTIBOOT_MAGIC = 0x1BADB002


class X64KernelBoots(unittest.TestCase):
    """x64 from no OS, on ``qemu-system-x86_64``: inline assembly, interrupt frames and thread-locals together.

    QEMU's multiboot loader reads the header out of the image, loads it at 1 MiB and enters 32-bit protected
    mode at ``entry_addr``.  The whole trampoline -- multiboot header, page tables, PAE/LME/paging, a GDT with
    a 64-bit code segment, ``retf`` into long mode -- is عين source now (``.كود٣٢``, ``.محاذاة``,
    ``(label - label)`` displacements, ``.long label`` for an absolute address); it used to be bytes pasted
    from GNU ``as`` with the header's addresses patched into the image by this test after the build.
    **The test no longer writes to the image**: it checks that the compiler put the right address there.

    Oracles, checked by hand when this landed: ``int3`` returns 33 only because the handler wrote ``rax`` in the
    frame (7 otherwise); ``ud2`` and the ``#GP`` load only continue because the handlers moved ``RIP`` (the
    kernel loops on the fault otherwise and QEMU never exits with 33); the thread-local reads 42 only after
    ``جهّز_كتلة_الخيط`` set ``FS_BASE``.
    """

    _tmp = None
    _output = ""
    _rc = None
    _header = (0, 0, 0)

    @classmethod
    def setUpClass(cls) -> None:
        qemu = os.path.join(os.path.dirname(find_qemu() or ""), "qemu-system-x86_64.exe")
        if not os.path.isfile(qemu):
            # على ماك ولينكس من غير `.exe`، وعلى الـPATH (brew).
            qemu = shutil.which("qemu-system-x86_64") or ""
        if not find_qemu() or not qemu:
            raise unittest.SkipTest("مفيش qemu-system-x86_64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-kernel-", ignore_cleanup_errors=True)
        exe = os.environ.get("AIN")
        if not exe:
            exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        image = os.path.join(cls._tmp.name, "x64.bin")
        done = subprocess.run(
            [exe, "ابني", X64_KERNEL, "--مكتبة", LIBRARY, "--هدف", "x64", "--من_غير_نظام", "--خام",
             "--أساس_الصورة", hex(X64_LOAD), "--ناتج", image],
            capture_output=True, timeout=BUILD_TIMEOUT)
        if done.returncode != 0 or not os.path.isfile(image):
            raise AssertionError("نواة x64 مش بتترجم:\n" + done.stderr.decode("utf-8", "replace")[:2000])
        with open(image, "rb") as handle:
            data = handle.read()
        offset = -1
        for i in range(0, min(len(data), 8192) - 32, 4):
            magic, flags, check = struct.unpack_from("<III", data, i)
            if magic == MULTIBOOT_MAGIC and (magic + flags + check) & 0xFFFFFFFF == 0:
                offset = i
                break
        if offset < 0:
            raise AssertionError("مفيش ترويسة multiboot في أول ٨ كيبي من الصورة")
        # العناوين اللي المترجم كتبها (`.long لافتة` = تصحيح عنوان مطلق): الترويسة بتقول مكانها هي،
        # والتحميل على ١ ميجا. لو دي غلط المحمّل مش هيشغّل الصورة أصلا.
        header_addr, load_addr = struct.unpack_from("<II", data, offset + 12)
        cls._header = (offset, header_addr, load_addr)
        argv = [qemu, "-kernel", image, "-serial", "stdio", "-display", "none", "-monitor", "none",
                "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04", "-no-reboot"]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=30)
            cls._output, cls._rc = ran.stdout.decode("utf-8", "replace"), ran.returncode
        except subprocess.TimeoutExpired as expired:
            cls._output = (expired.stdout or b"").decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_compiler_wrote_the_header_addresses(self) -> None:
        """`.long لافتة` جوّه `@تجميع` بيطلّع عنوان مطلق — من غيره الصورة دي ما كانتش تتحمّل."""
        offset, header_addr, load_addr = self._header
        self.assertEqual(header_addr, X64_LOAD + offset, "عنوان الترويسة اللي المترجم كتبه مش مكانها")
        self.assertEqual(load_addr, X64_LOAD)

    def test_the_kernel_reaches_the_exit_port(self) -> None:
        # isa-debug-exit: (0x10 << 1) | 1.
        self.assertEqual(self._rc, 33, self._output[-1000:])
        self.assertIn("خلص", self._output)

    def test_a_thread_local_through_fs_base(self) -> None:
        self.assertIn("محلي الخيط: 42", self._output)

    def test_frame_writes_survive_iretq(self) -> None:
        self.assertIn("int3: rax = 33", self._output)
        self.assertIn("ud2: rax = 5", self._output)
        self.assertIn("المعالجات: 1 1", self._output)

    def test_an_error_code_handler_gets_its_code(self) -> None:
        self.assertIn("gp: rax = 9، الكود 0", self._output)

    def test_memory_protection_is_enforced_and_recoverable(self) -> None:
        """A write to a read-only 2 MiB page faults, the handler reopens it, and ``iretq`` retries the store.

        Oracle, checked when this landed: without ``CR0.WP`` the same kernel printed ``الصفحة: 0`` -- ring 0
        ignores the read-only bit -- so the count and the error code (3 = present + write) are what prove the
        page tables and the vector are both real.
        """
        self.assertIn("الصفحة: 1، الكود 3، القيمة 9", self._output)

    def test_a_device_interrupt_arrives_and_the_cpu_sleeps_for_it(self) -> None:
        """IRQ0 from the PIT through a remapped 8259 into ``@نداء(مقاطعة)``, with ``معدن`` opening and halting.

        ``نام_لحد_مقاطعة`` is ``hlt``: if the vector, the PIC remap or ``sti`` were wrong the kernel would sit
        there and QEMU would time out instead of printing three ticks.
        """
        self.assertIn("دقّات: 3", self._output)


class X64RoutinesKernel(unittest.TestCase):
    """ق-٣٩ (عويس): روتينات البايتات في صورة x64 من غير نظام لازم تبقى تعليمات x64 وتتطلب لوحدها.

    قبل الإصلاح الصورة دي ما كانتش بتتربط («رمز مش متعرّف: __ain_fmt_int»)، و``__ain_memcpy`` لما كان بيتطلب
    كان بيطلع من مجمّع A64 (أول كلمة ``927df049``) فأول نداء ``#UD``. الحَكَم هنا المعالج نفسه: النواة بتنسخ
    وتصفّر وتقارن وتحشي أرقام تحت ``qemu-system-x86_64``، ومجاميعها محسوبة بالإيد؛ وعلى ‎-O0 و‎-O1.
    """

    EXPECTED = (
        "النسخ: 1340 1047",
        "الملا: 385",
        "انسخ: 200 0550",
        "قارن: أصغر",
        "النصوص: تمام",
        "الحشو: -12345 18446744073709551615 ffffffffffffffff",
        "خلص",
    )

    SOURCE = X64_ROUTINES
    _tmp = None
    _exe = ""
    _qemu = ""

    @classmethod
    def setUpClass(cls) -> None:
        qemu = os.path.join(os.path.dirname(find_qemu() or ""), "qemu-system-x86_64.exe")
        if not os.path.isfile(qemu):
            qemu = shutil.which("qemu-system-x86_64") or ""
        if not find_qemu() or not qemu:
            raise unittest.SkipTest("مفيش qemu-system-x86_64")
        cls._qemu = qemu
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-routines-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or ""
        if not cls._exe:
            cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def boot(self, name: str, *flags: str) -> tuple[int | None, str]:
        assert self._tmp
        image = os.path.join(self._tmp.name, name)
        done = subprocess.run(
            [self._exe, "ابني", self.SOURCE, "--مكتبة", LIBRARY, "--هدف", "x64", "--من_غير_نظام", "--خام",
             "--أساس_الصورة", hex(X64_LOAD), *flags, "--ناتج", image],
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        argv = [self._qemu, "-kernel", image, "-serial", "stdio", "-display", "none", "-monitor", "none",
                "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04", "-no-reboot"]
        try:
            ran = subprocess.run(argv, capture_output=True, timeout=30)
            return ran.returncode, ran.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired as expired:
            return None, (expired.stdout or b"").decode("utf-8", "replace")

    def check(self, name: str, *flags: str) -> None:
        rc, output = self.boot(name, *flags)
        self.assertEqual(rc, 33, output[-1000:])
        for line in self.EXPECTED:
            self.assertIn(line, output)

    def test_the_routines_run_at_o0(self) -> None:
        self.check("o0.bin")

    def test_the_routines_run_at_o1(self) -> None:
        self.check("o1.bin", "-O1")


class X64FloatCoercionKernel(X64RoutinesKernel):
    """ق-٤٧ (عويس): ``ع٣٢`` بيتعوّض لـ``ع٦٤`` ضمني في صورة x64 من غير نظام — إسناد ورجوع ومعامل.

    مولّد x64 كان بيرفض التعويض العشري كله («x64: تعويض عشري لسه»)، فالصورة ما كانتش بتتبني خالص («جبهة» وقعت
    بيه). الحَكَم المعالج: ``1.5`` بيوصل ``ع٦٤`` ويتضرب في ١٠٠ (وفي ٢ في المعامل) تحت ``qemu-system-x86_64``.
    """

    SOURCE = X64_FLOAT_COERCION
    EXPECTED = (
        "إسناد: 150",
        "رجوع: 150",
        "معامل: 300",
        "خلص",
    )


class X64ZeroCountKernel(X64RoutinesKernel):
    """ق-٥١ (عويس): ``@عدّ_أصفار_البداية``/``@عدّ_أصفار_النهاية`` صح على معالج x64 من غير ABM/BMI1.

    المولّد كان بيطلّع ``LZCNT``/``TZCNT``، و``qemu64`` (الافتراضي، زي إنتل قبل Haswell) بينفّذهم ``BSR``/``BSF``:
    عدّ أصفار ط٣٢ طلع ٣٢ لـ١ ولـ١٠، فالمترجم على عويس س٦٤ وقع بـ«فيض» في أول قيمة حرفية عشرية. QEMU هنا من غير
    ``-cpu`` عن قصد.
    """

    SOURCE = X64_ZERO_COUNTS
    EXPECTED = (
        "بداية٨: 8 7 4 0 ",
        "بداية١٦: 16 15 12 0 ",
        "بداية٣٢: 32 31 28 0 ",
        "بداية٦٤: 64 63 60 0 ",
        "نهاية٣٢: 32 0 3 31 ",
        "نهاية٦٤: 64 0 3 63 ",
        "خلص",
    )


if __name__ == "__main__":
    unittest.main()
