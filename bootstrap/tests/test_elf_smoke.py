"""Hand-assembled aarch64 Linux programs, written by the عين ELF writer and **run** (M9).

``مترجم/ملف_إلف.عين`` is the ELF64 analogue of ``مترجم/ملف_تنفيذي.عين``: it takes
ready-made sections, a symbol table and fixups and returns a static ``ET_EXEC``
image with no linker, no libc and no dynamic loader.  ``مترجم/أدوات/اعمل_إلف.عين``
drives it::

    اعمل_إلف.exe أهلا  out      write(1, …) a known string, exit_group(42)
    اعمل_إلف.exe أقسام out      a long section name, a .bss, a zero-filled tail

There is no stage-0 ELF writer, so unlike ``test_stage1_pe.py`` there is nothing
to diff the bytes against.  What replaces it is better: **this laptop's WSL is
arm64 Linux**, so the file can be handed to a real kernel.

* ``readelf -a`` is an independent parser (binutils, nobody here wrote it) and
  must report no error and no warning.
* ``objdump -d`` is an independent disassembler, and :data:`INTENDED` below is
  written from what the program is *meant* to be -- so a wrong encoding fails
  here instead of being blessed.
* The program **runs**.  If ``p_offset`` and ``p_vaddr`` disagree modulo the
  page size, or a ``PT_LOAD`` is short, or ``e_entry`` is wrong, the kernel
  refuses the image or it dies.  That is ground truth no reading of the ELF
  spec can supply.

Two of the tests here are mutations: they take the good image, break exactly one
field, and demand that the run stops working.  A smoke test that only ever sees
the happy path cannot tell "the writer is right" from "nothing on this path
matters", which is the failure this project has already had more than once.

Run directly::

    cd bootstrap && PYTHONIOENCODING=utf-8 python tests/test_elf_smoke.py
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

STAGE1 = os.path.join(PROJECT, "مترجم")
WRITER = os.path.join(STAGE1, "ملف_إلف.عين")
TOOL = os.path.join(STAGE1, "أدوات", "اعمل_إلف.عين")
TIMEOUT = 120.0

#: What ``أهلا`` prints, and what both programs exit with.
MESSAGE = "أهلا من لينكس\n".encode("utf-8")
EXIT_CODE = 42

#: ``أهلا``'s ``.text``, instruction by instruction, written from the intent in
#: the tool -- not read back off the encoder.  ``objdump`` has to agree.
INTENDED = [
    ("adrp", None),                       # x1, (the page of the pointer slot)
    ("ldr", "x1, [x1, #8]"),              # x1 = *msg_ptr  (an absolute address)
    ("mov", "x0, #0x1"),                  # fd = stdout
    ("mov", "x2, #0x19"),                 # 25 = len(MESSAGE)
    ("mov", "x8, #0x40"),                 # __NR_write        on arm64
    ("svc", "#0x0"),
    ("mov", "x0, #0x2a"),                 # 42
    ("mov", "x8, #0x5e"),                 # __NR_exit_group   on arm64
    ("svc", "#0x0"),
    ("brk", "#0x0"),                      # never reached
]


# --------------------------------------------------------------------------- #
# WSL                                                                          #
# --------------------------------------------------------------------------- #


def wsl_available() -> bool:
    """Is there an arm64 Linux under ``wsl.exe`` on this host?"""
    if sys.platform != "win32":
        return False
    try:
        done = subprocess.run(
            ["wsl.exe", "-e", "uname", "-m"], capture_output=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and done.stdout.strip() in (b"aarch64", b"arm64")


def wsl(command: str, *, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    """Run one ``sh -c`` line inside WSL."""
    return subprocess.run(
        ["wsl.exe", "-e", "sh", "-c", command],
        input=stdin,
        capture_output=True,
        timeout=TIMEOUT,
    )


def wsl_path(windows_path: str) -> str:
    done = subprocess.run(
        ["wsl.exe", "-e", "wslpath", "-a", windows_path],
        capture_output=True,
        timeout=30,
    )
    if done.returncode != 0:
        raise unittest.SkipTest("wslpath فشلت: %s" % done.stderr.decode("utf-8", "replace"))
    return done.stdout.decode("utf-8").strip()


class Linux:
    """A scratch directory inside the WSL filesystem.

    The images are copied out of ``/mnt/c`` before running.  Executing straight
    off the Windows mount usually works, but it depends on how the drive was
    mounted -- and a ``noexec`` mount would make every run test "fail" for a
    reason that has nothing to do with the writer.
    """

    def __init__(self) -> None:
        done = wsl("mktemp -d")
        if done.returncode != 0:
            raise unittest.SkipTest("مش قادر أعمل مجلد مؤقت في WSL")
        self.root = done.stdout.decode("utf-8").strip()

    def put(self, data: bytes, name: str) -> str:
        """Write ``data`` to ``name`` inside WSL and make it executable."""
        target = "%s/%s" % (self.root, name)
        done = wsl("cat > '%s' && chmod +x '%s'" % (target, target), stdin=data)
        if done.returncode != 0:
            raise AssertionError("مش قادر أكتب %s: %s" % (target, done.stderr))
        return target

    def cleanup(self) -> None:
        wsl("rm -rf '%s'" % self.root)


# --------------------------------------------------------------------------- #
# The image bytes                                                              #
# --------------------------------------------------------------------------- #


def elf_sections(data: bytes) -> dict:
    """Section name -> (file offset, size, address), read straight off the file.

    A tiny reader of the parts the mutations need.  It is not a validator --
    ``readelf`` is -- it just locates bytes.
    """
    e_shoff, = struct.unpack_from("<Q", data, 0x28)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    names_off, names_size = struct.unpack_from(
        "<QQ", data, e_shoff + e_shstrndx * e_shentsize + 0x18
    )
    strings = data[names_off:names_off + names_size]
    found = {}
    for index in range(e_shnum):
        base = e_shoff + index * e_shentsize
        sh_name, = struct.unpack_from("<I", data, base)
        end = strings.index(b"\0", sh_name)
        name = strings[sh_name:end].decode("utf-8", "replace")
        sh_addr, sh_offset, sh_size = struct.unpack_from("<QQQ", data, base + 0x10)
        found[name] = (sh_offset, sh_size, sh_addr)
    return found


def program_headers(data: bytes) -> list:
    e_phoff, = struct.unpack_from("<Q", data, 0x20)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    return [e_phoff + i * e_phentsize for i in range(e_phnum)]


# --------------------------------------------------------------------------- #


class ElfSmoke(unittest.TestCase):
    """The image passes readelf, disassembles to what was meant, and runs."""

    maxDiff = None
    _exe: str | None = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _linux: Linux | None = None
    _images: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(WRITER):
            raise unittest.SkipTest("مفيش %s" % WRITER)
        if not os.path.isfile(TOOL):
            raise unittest.SkipTest("مفيش %s" % TOOL)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-elf-")
        exe = os.path.join(cls._tmp.name, "اعمل_إلف.exe")
        opts = driver.Options(verb=driver.BUILD, entry=TOOL, out=exe)
        buffer = io.StringIO()
        result, image = driver.compile_program(opts, out=buffer)
        rendered = result.diags.render_all(result.source_map) if len(result.diags) else ""
        if result.diags.has_errors or not image:
            raise AssertionError("أداة المرحلة ١ مش بتترجم:\n%s" % rendered)
        with open(exe, "wb") as handle:
            handle.write(image)
        cls._exe = exe
        cls._images = {}
        cls._linux = None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._linux is not None:
            cls._linux.cleanup()
            cls._linux = None
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # -- helpers ----------------------------------------------------------- #

    def emit(self, kind: str) -> bytes:
        """Run the stage-1 tool and return the ELF bytes it wrote."""
        if kind in self._images:
            return self._images[kind]
        assert self._exe and self._tmp
        if not can_run():
            self.skipTest("تشغيل أداة PE محتاج ويندوز على arm64")
        out = os.path.join(self._tmp.name, kind)
        done = subprocess.run([self._exe, kind, out], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(
            done.returncode, 0,
            "اعمل_إلف %s: %s" % (kind, done.stderr.decode("utf-8", "replace")[:800]),
        )
        self.assertEqual(done.stderr, b"", "اعمل_إلف %s كتبت على مجرى الأخطاء" % kind)
        with open(out, "rb") as handle:
            data = handle.read()
        self._images[kind] = data
        return data

    def linux(self) -> Linux:
        if not wsl_available():
            self.skipTest("مفيش لينكس arm64 تحت wsl.exe على الجهاز ده")
        if self.__class__._linux is None:
            self.__class__._linux = Linux()
        return self.__class__._linux

    def run_image(self, data: bytes, name: str) -> subprocess.CompletedProcess:
        box = self.linux()
        target = box.put(data, name)
        return wsl("'%s'" % target)

    # -- tests ------------------------------------------------------------- #

    def test_writer_and_tool_build(self) -> None:
        """The stage-1 ELF writer and its tool still compile with stage 0."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_it_looks_like_an_aarch64_executable(self) -> None:
        """The few fields worth checking without a kernel: magic, class, type."""
        data = self.emit("أهلا")
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(data[4], 2, "لازم ELFCLASS64")
        self.assertEqual(data[5], 1, "لازم ترتيب البايت الصغير الأول")
        e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
        self.assertEqual(e_type, 2, "لازم ET_EXEC")
        self.assertEqual(e_machine, 183, "لازم EM_AARCH64")

    def test_every_load_segment_is_congruent(self) -> None:
        """``p_offset ≡ p_vaddr`` mod the page size — the rule the kernel enforces.

        Checked here as well as by the kernel because when the kernel enforces
        it the message is ``ENOEXEC`` and nothing else; here it names the
        segment.
        """
        data = self.emit("أهلا")
        for base in program_headers(data):
            p_type, = struct.unpack_from("<I", data, base)
            if p_type != 1:  # PT_LOAD
                continue
            p_offset, p_vaddr = struct.unpack_from("<QQ", data, base + 0x08)
            self.assertEqual(
                p_offset % 0x1000, p_vaddr % 0x1000,
                "مقطع عند الموضع 0x%X: الملف والذاكرة مش متوافقين على حد الصفحة" % p_offset,
            )

    def test_readelf_is_happy(self) -> None:
        """An independent parser reads the whole file with nothing to say."""
        box = self.linux()
        for kind in ("أهلا", "أقسام"):
            target = box.put(self.emit(kind), "readelf-" + kind)
            done = wsl("readelf -a '%s'" % target)
            self.assertEqual(done.returncode, 0, "readelf فشلت على %s" % kind)
            self.assertEqual(
                done.stderr, b"", "readelf شكت من %s: %s" % (kind, done.stderr)
            )
            text = done.stdout.decode("utf-8", "replace")
            bad = [
                line for line in text.splitlines()
                if re.search(r"\b(Error|Warning|corrupt|unable to|malformed)\b", line, re.I)
            ]
            self.assertEqual(bad, [], "readelf لقت مشاكل في %s" % kind)
            self.assertIn("Type:                              EXEC", text)
            self.assertIn("AArch64", text)

    def test_objdump_reads_back_what_was_meant(self) -> None:
        """A second witness, independent of the CPU and of this file.

        Running the program proves the encodings work; it does not prove they
        encode what was *intended*.  ``objdump`` is a disassembler nobody here
        wrote, and :data:`INTENDED` is written from intent -- so the two have to
        agree about every field, not just about the outcome.
        """
        box = self.linux()
        target = box.put(self.emit("أهلا"), "objdump-أهلا")
        done = wsl("objdump -d '%s'" % target)
        self.assertEqual(done.returncode, 0, "objdump فشلت: %s" % done.stderr)
        seen = []
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            match = re.match(r"\s+[0-9a-f]+:\t[0-9a-f ]+\t(\S+)\s*(.*)", line)
            if match:
                operands = match.group(2).split("//")[0].strip()
                seen.append((match.group(1), operands))
        self.assertEqual(
            len(seen), len(INTENDED), "عدد التعليمات مختلف: %s" % (seen,)
        )
        for (want_name, want_ops), (got_name, got_ops) in zip(INTENDED, seen):
            self.assertEqual(got_name, want_name, "الاسم مختلف: %s" % (seen,))
            if want_ops is not None:
                self.assertEqual(got_ops, want_ops, "المعاملات مختلفة: %s" % (seen,))

    def test_the_symbol_table_names_the_entry(self) -> None:
        """``_start`` is in ``.symtab`` at the entry address, as a FUNC."""
        box = self.linux()
        target = box.put(self.emit("أهلا"), "symtab-أهلا")
        done = wsl("readelf -sW '%s'" % target)
        self.assertEqual(done.returncode, 0, "readelf -s فشلت: %s" % done.stderr)
        text = done.stdout.decode("utf-8", "replace")
        data = self.emit("أهلا")
        entry, = struct.unpack_from("<Q", data, 0x18)
        self.assertRegex(text, r"%016x\s+0 FUNC\s+GLOBAL\s+DEFAULT\s+1 _start" % entry)

    def test_arabic_symbol_names_survive(self) -> None:
        """ELF string tables are raw bytes, so the عين side's names come through.

        The PE writer cannot do this at all — a section name there is eight
        bytes inside the header, with no string table behind it — so nothing
        else in the suite would notice if the bytes got mangled on the way out.

        The witness is ``nm``, not ``readelf``: ``readelf`` filters symbol names
        down to printable ASCII and prints only the lead byte of every UTF-8
        sequence, which looks exactly like a writer bug and is not one.
        """
        box = self.linux()
        target = box.put(self.emit("أهلا"), "nm-أهلا")
        done = wsl("nm '%s'" % target)
        self.assertEqual(done.returncode, 0, "nm فشلت: %s" % done.stderr)
        text = done.stdout.decode("utf-8", "replace")
        self.assertIn("مؤشر_الرسالة", text, "اسم عربي في جدول الرموز اتبهدل")
        self.assertIn("الرسالة", text)

    def test_hello_prints_and_exits(self) -> None:
        """The kernel says the headers are right, and the CPU says the bytes are.

        Everything is on the path: a wrong ``p_offset``, a short ``p_filesz``, a
        wrong ``e_entry``, a wrong ADRP page or LO12 offset, or an absolute
        pointer written without the image base, and this prints nothing or dies.
        """
        done = self.run_image(self.emit("أهلا"), "أهلا")
        self.assertEqual(
            done.returncode, EXIT_CODE,
            "اتشغّل وطلّع كود غلط: %s" % done.stderr.decode("utf-8", "replace"),
        )
        self.assertEqual(done.stdout, MESSAGE)

    def test_sections_image_runs(self) -> None:
        """The paths ``أهلا`` never reaches, each one load-bearing for the code.

        42 = 7 written into ``.bss`` and read back + 0 from ``.data``'s
        zero-filled tail + 35 from ``.data`` itself.  So: a ``SHT_NOBITS``
        section the kernel has to map with no file bytes behind it, a
        ``p_memsz > p_filesz`` tail the kernel has to zero, a non-zero
        ``:lo12:`` on both an ``add`` and an ``ldr``, and a thirteen-byte
        section name that ``PE`` refuses outright.
        """
        done = self.run_image(self.emit("أقسام"), "أقسام")
        self.assertEqual(
            done.returncode, EXIT_CODE,
            "اتشغّل وطلّع كود غلط: %s" % done.stderr.decode("utf-8", "replace"),
        )
        self.assertEqual(done.stdout, b"")

    # -- the mutations ----------------------------------------------------- #

    def test_a_shifted_segment_offset_stops_working(self) -> None:
        """Move ``.text``'s ``p_offset`` by half a page and the image must die.

        This is the proof that the run above is testing something.  The change
        keeps the file byte-for-byte the same size and leaves every other field
        alone; only the congruence between file offset and virtual address
        breaks.  If the program still printed and exited with 42, the run test
        would be watching nothing.
        """
        data = bytearray(self.emit("أهلا"))
        entry, = struct.unpack_from("<Q", bytes(data), 0x18)
        for base in program_headers(bytes(data)):
            p_type, = struct.unpack_from("<I", bytes(data), base)
            if p_type != 1:
                continue
            p_offset, p_vaddr = struct.unpack_from("<QQ", bytes(data), base + 0x08)
            if p_vaddr == entry & ~0xFFF:
                struct.pack_into("<Q", data, base + 0x08, p_offset + 0x800)
                break
        else:
            self.fail("مالقيتش مقطع الكود عشان أبوّظه")
        done = self.run_image(bytes(data), "مبوّظة-مقطع")
        self.assertNotEqual(
            done.returncode, EXIT_CODE,
            "الصورة المبوّظة اشتغلت زي السليمة — يبقى الاختبار السليم مش بيقيس حاجة",
        )

    def test_an_absolute_pointer_of_zero_prints_nothing(self) -> None:
        """Zero the ``مطلق٦٤`` slot and the message must not come out.

        The program never holds the address of its own message: it loads it out
        of ``.data``, where the writer put ``قاعدة_الصورة + الموضع``.  Zero it
        and ``write`` gets a null buffer.  So the output of the run test is
        evidence about the absolute-pointer path specifically, not just about
        the headers.
        """
        data = bytearray(self.emit("أهلا"))
        sections = elf_sections(bytes(data))
        self.assertIn(".data", sections, "مفيش .data في الصورة")
        offset, size, _ = sections[".data"]
        # The slot the tool put the pointer in: ``.data`` + 8.
        struct.pack_into("<Q", data, offset + 8, 0)
        done = self.run_image(bytes(data), "مبوّظة-مؤشر")
        self.assertEqual(
            done.stdout, b"",
            "طبعت الرسالة والمؤشر أصفار — يعني مش بيقراها من الخانة دي أصلا",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
