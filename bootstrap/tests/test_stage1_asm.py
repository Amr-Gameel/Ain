"""``@تجميع``: golden programs, and the words it assembles checked independently.

Part 4 §15.  ``@تجميع("…")`` takes a **compile-time** string, assembles it in
``مترجم/تجميع.عين`` and drops the resulting words straight into ``.text``.
This first slice covers the system instructions -- ``nop``, the hints, the
barriers, ``eret``, ``svc``/``hvc``/``smc``/``brk``, ``ret``/``br``/``blr`` and
``mrs``/``msr`` -- because those are what boot code and an interrupt handler
need before anything else.  Everything the architecture has and the assembler
does not answers "لسه ما اتعملتش", which is a different message from "مش تعليمة
معروفة" on purpose: one says the gap is ours, the other says the name is wrong.

Three things are being checked, and they are not the same thing:

``test_asm_programs``
    The golden programs build, run, and print what they say -- including the
    error programs, each pinned by its diagnostic code.

``test_the_assembled_words_are_what_the_manual_says``
    The words that actually land in ``.text`` are decoded by
    :mod:`tests.arm64_decoder`, written from the Arm manual without seeing the
    encoder.  Stage 0 has no ``@تجميع`` at all, so the differential test that
    covers the rest of the compiler is blind here; this is what replaces it.

``test_an_assembled_instruction_really_executes``
    The strongest of the three, and the only one that involves the CPU: a
    program whose ``@تجميع("brk #0")`` must actually trap.  Decoding proves the
    bytes are right; this proves they are in the *right place* in the
    instruction stream and that the processor ran them.

:class:`Stage0StillRefuses` keeps "stage 0 cannot compile this" a checked fact.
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
from test_programs import Expectations, can_run, host_exit_code, normalize  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITE = "تجميع"
FLOOR = 41
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 60.0

_ERROR_LINE = re.compile(r": خطأ: ")

MESSAGE_CODES: list[tuple[str, str]] = [
    ("bad-asm", "نص «@تجميع»: "),
    ("bad-asm-symbol", " مش لافتة في البلوك ده ولا دالة عين"),
    ("unsafe-required", "محتاج «على مسؤوليتي»"),
    ("type mismatch", "(type mismatch)"),
    ("unimplemented", ": لسه ما اتعملش"),
    ("not-a-place", "(not an lvalue)"),
    ("no-such-param", " مفيهاش معامل اسمه "),
    ("bad-naked", "دالة «@بدون_مقدمة» "),
]

#: What ``01_تعليمات_النظام`` must put in ``.text``, in source order.
#:
#: The two ``mrs`` are the same register written two different ways -- once as
#: ``cntvct_el0`` and once as the architectural ``s3_3_c14_c0_2`` -- and the
#: decoder renders both as ``cntvct_el0``, which is the point: the name table
#: and the generic form have to assemble to the identical instruction.
EXPECTED_ASM = [
    "nop",
    "dmb ish",
    "isb",
    "mrs x0, cntvct_el0",
    "dsb sy",
    "mrs x1, cntvct_el0",
]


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


def run_of_instructions(path: str, wanted: list[str]) -> list[str]:
    """The longest run in ``.text`` that starts with ``wanted[0]``.

    ``.text`` also holds the runtime, which has barriers of its own, so the
    words are matched as a **contiguous run** starting at the first candidate
    rather than by filtering the whole section.
    """
    with open(path, "rb") as handle:
        data = handle.read()
    image = pe_inspect.parse_pe(data)
    for section in image.sections:
        if section.name != ".text":
            continue
        start = section.pointer_to_raw_data
        end = min(start + section.size_of_raw_data, len(data))
        words = [
            arm64_decoder.disasm(struct.unpack_from("<I", data, offset)[0])
            for offset in range(start, end - 3, 4)
        ]
        for index, text in enumerate(words):
            if text != wanted[0]:
                continue
            run = words[index : index + len(wanted)]
            if run == wanted:
                return run
        return [w for w in words if w in set(wanted)][: len(wanted)]
    return []


class Stage1InlineAsm(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-asm-")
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

    def test_asm_programs(self) -> None:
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
            elif run.returncode != host_exit_code(expect.exit_code):
                failed.append(
                    (name, f"كود الخروج {run.returncode} مش {expect.exit_code}")
                )

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[{SUITE}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")

    def test_the_assembled_words_are_what_the_manual_says(self) -> None:
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "01_تعليمات_النظام.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج تعليمات النظام")
        out_path = os.path.join(self._tmp.name, "asm_words.exe")
        done = self.stage1_build(entry, out_path, "--هدف", "arm64")
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        self.assertEqual(run_of_instructions(out_path, EXPECTED_ASM), EXPECTED_ASM)

    def test_an_assembled_instruction_really_executes(self) -> None:
        """``brk #0`` assembled inline must actually trap the process.

        Decoding proves the bytes are right.  This proves they are in the right
        *place*: the program prints its first line, the trap happens, and the
        line after ``@تجميع`` never runs.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "02_بتتنفذ_فعلا.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج التنفيذ")
        if not can_run():
            self.skipTest("محتاج ويندوز arm64")
        out_path = os.path.join(self._tmp.name, "asm_brk.exe")
        done = self.stage1_build(entry, out_path)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(normalize(run.stdout.decode("utf-8", "replace")), ["قبل"])
        self.assertNotEqual(run.returncode, 0, "«brk» ما وقّفتش العملية")


    def test_an_assembled_loop_computes_the_right_answer(self) -> None:
        """The whole data-processing slice, checked by running it.

        ``08_حلقة_بلافتة`` sums 1..10 in assembly, compares the result with 55
        and traps when it differs.  ``mov``-immediate, ``add``/``sub``, a
        backward ``cbnz``, ``cmp`` and a forward ``b.eq`` all have to be right,
        and so does label resolution in both directions -- otherwise the
        process dies instead of printing its second line.

        Changing the expected 55 to 54 makes this fail, which is what says the
        test has teeth.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "08_حلقة_بلافتة.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج الحلقة")
        if not can_run():
            self.skipTest("محتاج ويندوز arm64")
        out_path = os.path.join(self._tmp.name, "asm_loop.exe")
        done = self.stage1_build(entry, out_path)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(
            normalize(run.stdout.decode("utf-8", "replace")), ["قبل", "بعد"]
        )
        self.assertEqual(run.returncode, 0)


    def test_a_clobber_declaration_changes_which_register_is_used(self) -> None:
        """``يبوظ`` is not decoration: it moves the allocation.

        ``14_يبوظ_بيغيّر_التوزيع`` runs the *same* assembly twice.  The text
        copies the input to the output and then destroys ``x0``.  Undeclared,
        the output is allocated ``x0`` and is destroyed -- 999.  Declared as
        clobbered, the output moves to ``x1`` and survives -- 7.  If the
        clobber list were ignored, both lines would read 999.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "14_يبوظ_بيغيّر_التوزيع.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج «يبوظ»")
        if not can_run():
            self.skipTest("محتاج ويندوز arm64")
        out_path = os.path.join(self._tmp.name, "asm_clobber.exe")
        done = self.stage1_build(entry, out_path)
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(
            normalize(run.stdout.decode("utf-8", "replace")), ["999", "7"]
        )


    def test_a_naked_function_is_exactly_its_assembly(self) -> None:
        """``@بدون_مقدمة``: no prologue, no epilogue, not one spare word.

        This is the property an exception vector table needs -- each entry is
        32 instructions and no more -- so it is checked on the bytes, not on
        behaviour.  ``18_دالة_عارية`` compiles to ``movz x0, #0x1234`` followed
        by ``ret``, and what comes *before* must not be this function's frame
        setup and what comes *after* must not be a branch to an epilogue.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "18_دالة_عارية.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج الدالة العارية")
        out_path = os.path.join(self._tmp.name, "asm_naked.exe")
        done = self.stage1_build(entry, out_path, "--هدف", "arm64")
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:400]
        )
        with open(out_path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        words: list[str] = []
        for section in image.sections:
            if section.name != ".text":
                continue
            start = section.pointer_to_raw_data
            end = min(start + section.size_of_raw_data, len(data))
            words = [
                arm64_decoder.disasm(struct.unpack_from("<I", data, offset)[0])
                for offset in range(start, end - 3, 4)
            ]
        where = [i for i, w in enumerate(words) if w == "mov x0, #0x1234"]
        self.assertEqual(len(where), 1, "الكلمة المميزة مش مرة واحدة")
        at = where[0]
        self.assertEqual(words[at + 1], "ret", "الجسم مش زي ما اتكتب")
        self.assertNotEqual(
            words[at - 1],
            "stp x29, x30, [sp, #-16]!",
            "العارية اتطلّعت بمقدمة",
        )
        self.assertNotIn(
            words[at + 2],
            ("b #+4", "ldp x29, x30, [sp], #16"),
            "العارية اتطلّعت بخاتمة أو بتفرّع زيادة",
        )


class Stage0StillRefuses(unittest.TestCase):
    """``@تجميع`` is a stage-1 feature; stage 0 must keep saying so."""

    def test_stage0_rejects_inline_asm(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-asm-") as tmp:
            path = os.path.join(tmp, "تجميع.عين")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "دالة ابدأ() {\n    على مسؤوليتي { @تجميع(\"nop\") }\n}\n"
                )
            ok, text = stage0_build(path, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت «@تجميع»")
        self.assertIn("@تجميع", text)


if __name__ == "__main__":
    unittest.main()
