"""Golden programs for M6's three "one feature away from a sample" features.

Three directories under ``مترجم/اختبارات/``, one per feature, all run by the
**stage-1** compiler:

``اتحادات``
    ``اتحاد`` -- the untagged C union (Part 3 §1, Part 4 §1.2 and §15).  Every
    field sits at offset 0, a literal initializes exactly one field, and
    *reading* a field needs ``على مسؤوليتي`` because the compiler cannot know
    which variant is live.  This is the only thing Part 5 §15 was missing.

``تصدير``
    ``@تصدير`` -- the PE export directory (Part 4 §17).  An exported function is
    a **root** of the instantiation graph (nobody in the program calls it), its
    signature must cross the same FFI boundary a ``بره`` signature does, and the
    linker emits ``.edata`` plus data directory 0.  This is the only thing
    Part 5 §19 was missing.

``وسائط``
    Named and default arguments (Part 3 §1 and §5, Part 5 §4).  Both are
    resolved **at the call site** -- the checker rewrites the call's argument
    list into declaration order and splices a copy of each default -- so nothing
    of either exists at run time.  Together with tuples this is Part 5 §4.

Stage 0 is frozen at the عين-٠ subset and rejects all three, so the differential
tests that compare the two stages skip these directories, exactly as they
already skip ``صفات``, ``إغلاقات``, ``كائنات`` and ``أزواج``.  This module is
what covers them instead: every program is built with ``عين١`` (itself built
from source by stage 0), run, and its stdout / exit code compared against the
header inside the file -- or, for a program whose header is ``// خطأ: <code>``,
compiled and its **diagnostic codes** compared against the header.

:class:`Stage0StillRefuses` is the other half of the skip: it asserts stage 0
really does reject each of the three, so "stage 0 cannot read these" stays a
checked fact rather than becoming a silent divergence the day stage 0 learns
the syntax.

:class:`ExportDirectory` is the part a golden program cannot express: a running
program cannot see its own PE export directory, so the directory is parsed out
of the linked image and checked field by field -- present, well formed, name
table sorted, every RVA inside ``.text``.

The other half of the correctness argument is the fixed point:
``test_stage1_endtoend.py::test_fixed_point`` still requires عين١، عين٢ and عين٣
to be byte-identical.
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
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

from test_programs import (  # noqa: E402
    Expectations,
    can_run,
    normalize,
)

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات")
#: The directories this module owns, and the floor under each one's size so a
#: shrunken corpus is a failure rather than a pass.
SUITES: list[tuple[str, int]] = [("اتحادات", 7), ("تصدير", 4), ("وسائط", 7)]
#: The **stage-1** library (decision D-13): ``bootstrap/مكتبة٠`` is frozen at the
#: عين-٠ subset, and these programs are built by stage 1.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: ``…: خطأ: <message>`` -- the header line of one rendered diagnostic.
_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  The stage-1
#: driver renders the Arabic message only, so a golden ``// خطأ: <code>`` is
#: matched through this table.  Every entry is a **prefix-free** substring of
#: the rendered message after ``خطأ: ``.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("unsafe-required", " محتاج «على مسؤوليتي»"),
    ("union-one-field", " اتحاد: القيمة بتهيّئ حقل واحد"),
    ("no-such-field", " ده مفيهوش حقل اسمه "),
    ("export-generic", " دالة عامة، و«@تصدير»"),
    ("ffi-unsafe-type", " مينفعش على حدود «بره»"),
    ("no-such-param", " مفيهاش معامل اسمه "),
    ("no-such-param", " مابتاخدش حجج بالاسم"),
    ("arg-twice", " اتحدد مرتين"),
    ("missing-arg", "ناقص وسائط في "),
    ("wrong-arg-count", " وانت مديها "),
    ("type-mismatch", "النوع مش مظبوط"),
]


def discover(suite: str) -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in one suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, suite)
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((os.path.splitext(name)[0], path))
        elif os.path.isdir(path):
            for extension in SOURCE_EXTENSIONS:
                entry = os.path.join(path, "main" + extension)
                if os.path.isfile(entry):
                    found.append((name, entry))
                    break
    return found


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    """Compile with stage 0.  ``(succeeded, rendered diagnostics)``."""
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def codes_in(stderr: str) -> list[str]:
    """The diagnostic codes the stage-1 compiler reported, in order."""
    codes: list[str] = []
    for line in stderr.replace("\r\n", "\n").split("\n"):
        if not _ERROR_LINE.search(line) and not line.startswith("خطأ: "):
            continue
        for code, needle in MESSAGE_CODES:
            if needle in line:
                codes.append(code)
                break
        else:
            codes.append("?")
    return codes


# --------------------------------------------------------------------------- #
# قراية دليل التصدير من الصورة                                                #
# --------------------------------------------------------------------------- #


class Image:
    """Just enough PE32+ to read section headers and one data directory."""

    def __init__(self, path: str) -> None:
        with open(path, "rb") as handle:
            self.data = handle.read()
        lfanew, = struct.unpack_from("<I", self.data, 0x3C)
        if self.data[lfanew : lfanew + 4] != b"PE\0\0":
            raise AssertionError("مش صورة PE")
        coff = lfanew + 4
        nsections, = struct.unpack_from("<H", self.data, coff + 2)
        optional_size, = struct.unpack_from("<H", self.data, coff + 16)
        self.optional = coff + 20
        magic, = struct.unpack_from("<H", self.data, self.optional)
        assert magic == 0x20B, hex(magic)
        self.directories = self.optional + 112
        self.sections: list[tuple[str, int, int, int, int]] = []
        for i in range(nsections):
            off = self.optional + optional_size + 40 * i
            name = self.data[off : off + 8].rstrip(b"\0").decode("ascii")
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", self.data, off + 8)
            self.sections.append((name, vaddr, vsize, rawptr, rawsize))

    @property
    def section_names(self) -> list[str]:
        return [s[0] for s in self.sections]

    def directory(self, index: int) -> tuple[int, int]:
        return struct.unpack_from("<II", self.data, self.directories + 8 * index)

    def section_of(self, rva: int) -> tuple[str, int, int, int, int]:
        for entry in self.sections:
            _, vaddr, vsize, _, rawsize = entry
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return entry
        raise AssertionError(f"الموضع النسبي {rva:#x} مش جوه أي قسم")

    def offset(self, rva: int) -> int:
        _, vaddr, _, rawptr, _ = self.section_of(rva)
        return rawptr + (rva - vaddr)

    def string(self, rva: int) -> str:
        start = self.offset(rva)
        end = self.data.index(b"\0", start)
        return self.data[start:end].decode("utf-8")

    def exports(self) -> tuple[str, list[tuple[str, int, int]]]:
        """``(module name, [(name, ordinal, rva)])`` from data directory 0."""
        rva, size = self.directory(0)
        assert rva and size, "مفيش دليل تصدير"
        base_off = self.offset(rva)
        (_, _, _, _, name_rva, ordinal_base, n_functions, n_names,
         eat_rva, names_rva, ordinals_rva) = struct.unpack_from(
            "<IIHHIIIIIII", self.data, base_off
        )
        assert n_functions == n_names, (n_functions, n_names)
        found: list[tuple[str, int, int]] = []
        for i in range(n_names):
            name_ptr, = struct.unpack_from("<I", self.data, self.offset(names_rva) + 4 * i)
            which, = struct.unpack_from("<H", self.data, self.offset(ordinals_rva) + 2 * i)
            function, = struct.unpack_from("<I", self.data, self.offset(eat_rva) + 4 * which)
            found.append((self.string(name_ptr), ordinal_base + which, function))
        return self.string(name_rva), found


# --------------------------------------------------------------------------- #
# الحزم الذهبية                                                               #
# --------------------------------------------------------------------------- #


class BuiltByStage1(unittest.TestCase):
    """Builds ``عين١`` once, and compiles one program with it."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-m6b-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )


class Stage1M6(BuiltByStage1):
    def run_suite(self, suite: str, floor: int) -> None:
        assert self._tmp
        programs = discover(suite)
        self.assertGreaterEqual(len(programs), floor, f"{suite}: الحزمة اتصغّرت")
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for index, (name, entry) in enumerate(programs):
            expect = Expectations(entry)
            if expect.skip:
                continue
            out_path = os.path.join(self._tmp.name, f"{suite}_{index}.exe")
            done = self.stage1_build(entry, out_path)
            stderr = done.stderr.decode("utf-8", "replace")

            if expect.errors:
                got = codes_in(stderr)
                if got != expect.errors:
                    failed.append((name, f"الأكواد: {got} مقابل {expect.errors}"))
                else:
                    compiled += 1
                continue

            if done.returncode != 0 or not os.path.isfile(out_path):
                failed.append((name, f"ما اترجمش: {stderr[:400]}"))
                continue
            compiled += 1
            if not can_run():
                continue
            run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
            ran += 1
            got_out = normalize(run.stdout.decode("utf-8", "replace"))
            if got_out != expect.stdout:
                failed.append((name, f"الخرج: {got_out} مقابل {expect.stdout}"))
            elif run.returncode != expect.exit_code:
                failed.append(
                    (name, f"كود الخروج {run.returncode} مش {expect.exit_code}")
                )

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[{suite}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")

    def test_union_programs(self) -> None:
        self.run_suite(*SUITES[0])

    def test_export_programs(self) -> None:
        self.run_suite(*SUITES[1])

    def test_named_and_default_argument_programs(self) -> None:
        self.run_suite(*SUITES[2])


class ExportDirectory(BuiltByStage1):
    """What a golden program cannot check: the ``.edata`` the linker wrote."""

    def build_image(self, source: str, name: str) -> Image:
        assert self._tmp
        entry = os.path.join(self._tmp.name, f"{name}.عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(source)
        out_path = os.path.join(self._tmp.name, f"{name}.exe")
        done = self.stage1_build(entry, out_path, "--هدف", "arm64")  # بيتقرا كـ«PE»: الهدف صريح عشان المضيف الافتراضي ممكن يبقى ماك
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000]
        )
        return Image(out_path)

    def test_export_directory_is_written_and_well_formed(self) -> None:
        image = self.build_image(
            "@تصدير @اسم(\"ain_zed\")\n"
            "دالة زد(س: ص٣٢): ص٣٢ = س + ١\n"
            "\n"
            "@تصدير @اسم(\"ain_alef\")\n"
            "دالة ألف(): ص٣٢ = ١\n"
            "\n"
            "@تصدير\n"
            "دالة ain_mid(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ * ب\n"
            "\n"
            "دالة ابدأ() { اطبع(\"{زد(١)}\") }\n",
            "صادرات",
        )
        self.assertIn(".edata", image.section_names)
        module, exports = image.exports()
        self.assertEqual(module, "صادرات.exe")
        names = [name for name, _, _ in exports]
        # Part 4 §17: the name from @اسم, or the function's own name.
        self.assertEqual(names, ["ain_alef", "ain_mid", "ain_zed"])
        # GetProcAddress binary-searches the name table, so it must be sorted.
        self.assertEqual(names, sorted(names))
        # Ordinals are dense from Base, and every RVA lands inside .text.
        self.assertEqual([o for _, o, _ in exports], [1, 2, 3])
        for name, _, rva in exports:
            self.assertEqual(image.section_of(rva)[0], ".text", name)
        # Data directory 0 covers exactly the section the linker made.
        rva, size = image.directory(0)
        for section_name, vaddr, vsize, _, _ in image.sections:
            if section_name == ".edata":
                self.assertEqual(rva, vaddr)
                self.assertEqual(size, vsize)
                break
        else:  # pragma: no cover
            self.fail("مفيش .edata")

    def test_no_exports_means_no_directory(self) -> None:
        image = self.build_image("دالة ابدأ() { اطبع(\"س\") }\n", "بلا_صادرات")
        self.assertNotIn(".edata", image.section_names)
        self.assertEqual(image.directory(0), (0, 0))


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``اتحادات``, ``تصدير`` and ``وسائط`` are excluded from the stage-0/stage-1
    comparisons because stage 0 cannot compile them.  If stage 0 ever learned
    any of the three, that exclusion would silently become a divergence nobody
    checks, so the refusal is asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-m6-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_unions(self) -> None:
        text = self.refuse(
            "اتحاد كلمة {\n    كعدد: ط٣٢\n    كبايتات: [٤]بايت\n}\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_export(self) -> None:
        # Part 6 §3: stage 0 takes @تصدير on the freestanding entry only, and
        # this build is hosted.
        text = self.refuse(
            "@تصدير @اسم(\"ain_add\")\n"
            "دالة اجمع(أ: ص٣٢، ب: ص٣٢): ص٣٢ = أ + ب\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_default_arguments(self) -> None:
        text = self.refuse(
            "دالة كرر(كلمة: نص، مرات: مقاس = ١) { _ = كلمة ؛ _ = مرات }\n"
            "دالة ابدأ() { كرر(\"س\"، ٢) }\n"
        )
        self.assertIn("القيم الافتراضية", text)

    def test_stage0_refuses_named_arguments(self) -> None:
        text = self.refuse(
            "دالة اتنين(أ: ص٦٤، ب: ص٦٤) { _ = أ ؛ _ = ب }\n"
            "دالة ابدأ() { اتنين(١، ب: ٢) }\n"
        )
        self.assertIn("بالاسم", text)


if __name__ == "__main__":
    unittest.main()
