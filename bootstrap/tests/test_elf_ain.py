"""عين source, compiled by the عين compiler, running on a Linux kernel (M9).

``test_elf_smoke.py`` proves the ELF writer with hand-assembled instructions.
This one goes the rest of the way: a real عين program in
``مترجم/اختبارات/بدون_نظام/22_لينكس_تحية.عين`` calls ``نظام.لينكس.اكتب_كله``
and ``نظام.لينكس.اطلع``, both of which end in ``نظام.نواة_لينكس.نداء_نظام`` -- an
``@مدمج`` whose body the generator writes (``svc #0``) -- in the stage-1
standard library, and the whole thing is put in front of WSL's arm64 kernel.

**How it gets there, since nothing selects a target yet.**  The driver emits PE
and only PE; teaching it to emit ELF is a separate piece of work.  What already
exists is the freestanding *raw image* of Part 4 §19 -- "the sections at their
RVAs, the gaps zeroed, loaded at a known address" -- which is exactly what a
single ``PT_LOAD`` wants::

    عين١ ابني … --بدون_نظام --خام --أساس_الصورة 0x400000 -> صورة.bin
    اعمل_إلف خام صورة.bin out                            -> a runnable ELF

So this is a bridge, not the M9 path: one read-write-execute segment, because
the raw image is one block and the writer cannot see where the code stops.  The
point is not the packaging.  The point is that **the syscall numbers, the
register convention and the compiler's own code generation are all being
judged by a kernel** instead of by a disassembler that
agrees with whoever wrote it.

The mutation at the end is what stops this from being a test that cannot fail:
turn every ``svc #0`` into a ``nop`` and the program has to stop working.

Run directly::

    cd bootstrap && PYTHONIOENCODING=utf-8 python tests/test_elf_ain.py
"""

from __future__ import annotations

import io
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
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from ain import driver  # noqa: E402

from test_programs import can_run  # noqa: E402
from test_elf_smoke import Linux, wsl, wsl_available  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
COMPILER = os.path.join(STAGE1, "عين.عين")
TOOL = os.path.join(STAGE1, "أدوات", "اعمل_إلف.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
# الأرقام والـ`svc` في وحدة المعالج — `نظام.لينكس` بتستوردهم من `نظام.نواة_لينكس`.
SYSCALLS = os.path.join(LIBRARY, "نظام", "لينكس_arm64.عين")
PROGRAM = os.path.join(STAGE1, "اختبارات", "بدون_نظام", "22_لينكس_تحية.عين")
TIMEOUT = 300.0

#: Must match ``الرسالة`` and ``كود_النجاح`` in the program.
MESSAGE = "أهلا من عين على لينكس\n".encode("utf-8")
EXIT_CODE = 42

#: Must match ``عنوان_الخام`` in ``مترجم/أدوات/اعمل_إلف.عين``: the address the
#: raw image is linked for, and the address the ELF must map it at.
LOAD_ADDRESS = 0x400000

SVC_0 = 0xD4000001
NOP = 0xD503201F

#: The aarch64 numbers the program depends on, and the kernel is the witness:
#: if either is wrong the run test cannot pass.  Asserted against the library
#: source so the two can never drift apart silently.
NUMBERS = {"ن_write": 64, "ن_exit_group": 94, "ن_read": 63, "ن_openat": 56,
           "ن_close": 57, "ن_mmap": 222, "ن_munmap": 215, "ن_fstat": 80,
           "ن_getcwd": 17}

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def build_with_stage0(entry: str, out_path: str) -> str:
    """Compile ``entry`` with stage 0; returns the diagnostics, raises on error."""
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        raise AssertionError("%s مش بيترجم:\n%s" % (entry, text))
    with open(out_path, "wb") as handle:
        handle.write(image)
    return text


class AinOnLinux(unittest.TestCase):
    maxDiff = None
    _compiler: str | None = None
    _tool: str | None = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _linux: Linux | None = None
    _elf: bytes | None = None

    @classmethod
    def setUpClass(cls) -> None:
        for path in (COMPILER, TOOL, PROGRAM, SYSCALLS):
            if not os.path.isfile(path):
                raise unittest.SkipTest("مفيش %s" % path)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-elf-linux-")
        cls._compiler = os.path.join(cls._tmp.name, "عين١.exe")
        build_with_stage0(COMPILER, cls._compiler)
        cls._tool = os.path.join(cls._tmp.name, "اعمل_إلف.exe")
        build_with_stage0(TOOL, cls._tool)
        cls._linux = None
        cls._elf = None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._linux is not None:
            cls._linux.cleanup()
            cls._linux = None
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # -- helpers ----------------------------------------------------------- #

    def elf(self) -> bytes:
        """Compile the program to a raw image and wrap it in an ELF."""
        if self.__class__._elf is not None:
            return self.__class__._elf
        assert self._compiler and self._tool and self._tmp
        if not can_run():
            self.skipTest("تشغيل المترجم محتاج ويندوز على arm64")
        raw = os.path.join(self._tmp.name, "تحية.bin")
        done = subprocess.run(
            [self._compiler, "ابني", PROGRAM, "--مكتبة", LIBRARY,
             "--بدون_نظام", "--خام", "--أساس_الصورة", hex(LOAD_ADDRESS),
             "--ناتج", raw],
            capture_output=True, timeout=TIMEOUT,
        )
        self.assertEqual(
            done.returncode, 0,
            "بناء الصورة الخام فشل: %s" % done.stdout.decode("utf-8", "replace")[:2000],
        )
        out = os.path.join(self._tmp.name, "تحية.elf")
        done = subprocess.run(
            [self._tool, "خام", raw, out], capture_output=True, timeout=TIMEOUT
        )
        self.assertEqual(
            done.returncode, 0,
            "لف الصورة في ELF فشل: %s" % done.stderr.decode("utf-8", "replace")[:800],
        )
        with open(out, "rb") as handle:
            data = handle.read()
        self.__class__._elf = data
        return data

    def linux(self) -> Linux:
        if not wsl_available():
            self.skipTest("مفيش لينكس arm64 تحت wsl.exe على الجهاز ده")
        if self.__class__._linux is None:
            self.__class__._linux = Linux()
        return self.__class__._linux

    def run_elf(self, data: bytes, name: str) -> subprocess.CompletedProcess:
        target = self.linux().put(data, name)
        return wsl("'%s'" % target)

    def image_body(self, data: bytes) -> "tuple[int, int]":
        """``(file offset, length)`` of the loaded block inside the ELF."""
        e_phoff, = struct.unpack_from("<Q", data, 0x20)
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
        for index in range(e_phnum):
            base = e_phoff + index * e_phentsize
            p_type, p_flags = struct.unpack_from("<II", data, base)
            if p_type == 1 and (p_flags & 1):  # PT_LOAD, executable
                p_offset, _, _, p_filesz = struct.unpack_from("<QQQQ", data, base + 0x08)
                return p_offset, p_filesz
        self.fail("مفيش مقطع قابل للتنفيذ في الصورة")

    # -- tests ------------------------------------------------------------- #

    def test_the_syscall_module_compiles(self) -> None:
        """Building anything with ``مكتبة/`` type-checks ``نظام/لينكس.عين`` too.

        The library walk parses and checks every file under the library root,
        so every syscall wrapper in there has already been checked before the
        raw image below could exist at all.
        """
        self.assertTrue(self.elf())

    def test_the_numbers_match_the_library_source(self) -> None:
        """The syscall numbers the kernel accepted are the ones in the library.

        The run tests prove ``write`` is 64 and ``exit_group`` is 94, because
        nothing else prints or exits.  This ties that evidence to the constants
        the rest of the library will use, which are otherwise only checkable by
        reading them and agreeing with yourself.
        """
        with io.open(SYSCALLS, encoding="utf-8") as handle:
            source = handle.read()
        for name, number in NUMBERS.items():
            match = re.search(r"عام ثابت %s: ص٦٤ = ([٠-٩]+)" % re.escape(name), source)
            self.assertIsNotNone(match, "مفيش ثابت اسمه %s" % name)
            assert match
            got = int(match.group(1).translate(ARABIC_DIGITS))
            self.assertEqual(got, number, "رقم نداء النظام %s اتغيّر" % name)

    def test_readelf_is_happy(self) -> None:
        box = self.linux()
        target = box.put(self.elf(), "readelf-تحية")
        done = wsl("readelf -a '%s'" % target)
        self.assertEqual(done.returncode, 0, "readelf فشلت")
        self.assertEqual(done.stderr, b"", "readelf شكت: %s" % done.stderr)
        text = done.stdout.decode("utf-8", "replace")
        bad = [
            line for line in text.splitlines()
            if re.search(r"\b(Error|Warning|corrupt|unable to|malformed)\b", line, re.I)
        ]
        self.assertEqual(bad, [], "readelf لقت مشاكل")
        self.assertIn("Entry point address:               0x%x" % LOAD_ADDRESS, text)

    def test_ain_code_runs_on_linux(self) -> None:
        """The whole chain, judged by a kernel.

        عين source → the عين compiler → the ``نداء_نظام`` builtin under
        ``مكتبة/نظام/لينكس.عين`` → the عين ELF writer → Linux.  A wrong syscall
        number gives ``ENOSYS``, a wrong argument register writes the wrong
        thing or nothing, and a wrong load address makes every absolute
        pointer in ``.data`` point at nothing.
        """
        done = self.run_elf(self.elf(), "تحية")
        self.assertEqual(
            done.returncode, EXIT_CODE,
            "كود الخروج غلط: %s" % done.stderr.decode("utf-8", "replace")[:400],
        )
        self.assertEqual(done.stdout, MESSAGE)

    def test_without_svc_it_stops_working(self) -> None:
        """Turn every ``svc #0`` into a ``nop``; nothing may print.

        The proof that the run above is measuring the syscalls and not just the
        packaging.  Nothing else in the image is touched, and the instruction
        count and every offset stay identical.

        The mutated program does not crash, it **spins**: ``نظام.لينكس.اطلع``
        ends in ``طول ما صح { }`` after ``exit_group``, and with the ``svc``
        gone that loop is all that is left.  So the run is bounded by
        ``timeout`` inside WSL.  The first version of this test had no bound,
        hung for two minutes, and left the process burning a core after the
        harness gave up -- which is also the plainest evidence there is that
        ``exit_group`` was the only thing ending the program.
        """
        data = bytearray(self.elf())
        start, length = self.image_body(bytes(data))
        patched = 0
        for offset in range(start, start + length - 3, 4):
            if struct.unpack_from("<I", data, offset)[0] == SVC_0:
                struct.pack_into("<I", data, offset, NOP)
                patched += 1
        # المدمجة جسمها واحد: `svc` واحدة في الصورة كلها بتشيل كل النداءات.
        self.assertGreaterEqual(patched, 1, "مفيش «svc #0» في الصورة أصلا")
        target = self.linux().put(bytes(data), "تحية-من-غير-svc")
        done = wsl("timeout -s KILL 10 '%s'" % target)
        self.assertEqual(
            done.stdout, b"",
            "طبعت من غير ولا نداء نظام — يعني الاختبار السليم مش بيقيس النداءات",
        )
        self.assertNotEqual(done.returncode, EXIT_CODE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
