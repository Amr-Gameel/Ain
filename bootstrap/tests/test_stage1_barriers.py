"""Golden programs for ``@حاجز``, and an independent check of the words it emits.

``@حاجز(نوع)`` is Part 4 §15: ``قراءة`` is ``dmb ishld``, ``كتابة`` is
``dmb ishst``, ``كامل`` is ``dmb ish``, and ``مترجم`` emits **nothing** -- it is
a barrier for the compiler, not for the machine.  It is the first piece of the
work an operating system written in عين needs (decision D-11), and the smallest:
one instruction each, no operand parsing.

**Why this file exists at all.**  The differential test against stage 0 -- the
thing that has caught most of this project's real bugs -- cannot cover this.
Stage 0 is frozen at عين-٠ (decision D-12), which has no ``@حاجز``, so there is
no second implementation to disagree with.  What replaces it is a round trip
through a decoder written from the Arm manual *without looking at the encoder*:
:mod:`tests.arm64_decoder`.
:meth:`Stage1Barriers.test_the_emitted_words_are_the_barriers_the_manual_names`
builds a program, walks its ``.text`` word by word and asks that decoder what it
sees.  Agreement between two implementations written separately from the same
manual is the argument the encoder itself rests on (``test_arm64_roundtrip``);
the عين side of it lives in ``مترجم/اختبارات/32_مفكّك.عين``, which round-trips
the same words through ``مترجم/مفكّك.عين``.

:class:`Stage0StillRefuses` is the other half: it asserts stage 0 really does
reject ``@حاجز``, so "stage 0 cannot compile this" stays a checked fact rather
than an assumption.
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

import arm64_decoder  # noqa: E402
import pe_inspect  # noqa: E402
from test_programs import Expectations, can_run, normalize  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITE = "حواجز"
#: A floor, so a suite that quietly loses programs is a failure and not a pass.
FLOOR = 4
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 60.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: Enough of each message to tell the codes apart.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("bad-barrier", ": مش نوع حاجز"),
    ("wrong-arg-count", " بتاخد "),
    ("unimplemented", ": لسه ما اتعملش"),
    ("not-in-subset", " مش موجود في عين-٠"),
]

#: What ``01_الأربعة`` must put in ``.text``, in source order.  ``مترجم`` is
#: absent on purpose: a compiler barrier is not an instruction.
EXPECTED_BARRIERS = ["dmb ishld", "dmb ishst", "dmb ish"]

#: The two programs of :meth:`test_a_compiler_barrier_costs_nothing`, identical
#: but for the barrier.
_PROGRAM_HEAD = 'دالة ابدأ() {\n    اطبع("واحد")\n'
_PROGRAM_TAIL = '    اطبع("اتنين")\n}\n'
_COMPILER_BARRIER = "    @حاجز(مترجم)\n"


def discover(suite: str) -> list[tuple[str, str]]:
    root = os.path.join(TESTS, suite)
    if not os.path.isdir(root):
        return []
    found = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((os.path.splitext(name)[0], path))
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


def barriers_in_text(path: str) -> list[str]:
    """Every barrier instruction in the image's ``.text``, in address order.

    The words are read straight out of the section and handed to the
    independent decoder; nothing here knows what the encoder produced.
    """
    with open(path, "rb") as handle:
        data = handle.read()
    image = pe_inspect.parse_pe(data)
    found: list[str] = []
    for section in image.sections:
        if section.name != ".text":
            continue
        start = section.pointer_to_raw_data
        end = min(start + section.size_of_raw_data, len(data))
        for offset in range(start, end - 3, 4):
            word = struct.unpack_from("<I", data, offset)[0]
            decoded = arm64_decoder.decode(word)
            if decoded.mnemonic in ("dmb", "dsb", "isb"):
                found.append(arm64_decoder.disasm(word))
    return found


class Stage1Barriers(unittest.TestCase):
    """Builds ``عين١`` once, then runs the ``حواجز`` suite with it."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-barriers-")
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

    def test_barrier_programs(self) -> None:
        assert self._tmp
        programs = discover(SUITE)
        self.assertGreaterEqual(len(programs), FLOOR, f"{SUITE}: الحزمة اتصغّرت")
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for index, (name, entry) in enumerate(programs):
            expect = Expectations(entry)
            if expect.skip:
                continue
            out_path = os.path.join(self._tmp.name, f"{SUITE}_{index}.exe")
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
            f"\n[{SUITE}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")

    def test_the_emitted_words_are_the_barriers_the_manual_names(self) -> None:
        """The independent decoder must read back exactly the three barriers.

        This is the whole verification argument for ``@حاجز``: the encoder in
        ``مترجم/مرمّز.عين`` and :mod:`tests.arm64_decoder` were written from the
        Arm ARM separately, so agreeing on the word means the word is right.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "01_الأربعة.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج الأربعة")
        out_path = os.path.join(self._tmp.name, "barriers.exe")
        done = self.stage1_build(entry, out_path, "--هدف", "arm64")  # بيتقرا كـ«PE»: الهدف صريح عشان المضيف الافتراضي ممكن يبقى ماك
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        self.assertEqual(barriers_in_text(out_path), EXPECTED_BARRIERS)

    def test_a_compiler_barrier_costs_nothing(self) -> None:
        """``@حاجز(مترجم)`` must not change a single byte of the image.

        The generator emits in source order and never moves a load or a store,
        so the guarantee already holds; the annotation exists for the optimiser
        that does not exist yet (M10).  If that ever stops being true, this test
        is what says so.
        """
        assert self._tmp
        images = []
        for index, middle in enumerate(("", _COMPILER_BARRIER)):
            path = os.path.join(self._tmp.name, f"compiler_barrier_{index}.عين")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(_PROGRAM_HEAD + middle + _PROGRAM_TAIL)
            out_path = os.path.join(self._tmp.name, f"compiler_barrier_{index}.exe")
            # «PE» صريح: صورة ماك فيها اسم ملف الجذر في التوقيع، والملفين هنا اسمهم مختلف.
            done = self.stage1_build(path, out_path, "--هدف", "arm64")
            self.assertEqual(
                done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
            )
            with open(out_path, "rb") as handle:
                images.append(handle.read())
        self.assertEqual(images[0], images[1], "«@حاجز(مترجم)» غيّرت الصورة")


class Stage0StillRefuses(unittest.TestCase):
    """``@حاجز`` is a stage-1 feature; stage 0 must keep saying so."""

    def test_stage0_rejects_the_barrier(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-barrier-") as tmp:
            path = os.path.join(tmp, "حاجز.عين")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("دالة ابدأ() {\n    @حاجز(كامل)\n}\n")
            ok, text = stage0_build(path, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت «@حاجز»")
        self.assertIn("@حاجز", text)


if __name__ == "__main__":
    unittest.main()
