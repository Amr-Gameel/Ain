"""Golden programs for the allocator trait and for the format specification.

Three directories under ``مترجم/اختبارات/``, all run by the **stage-1**
compiler against the **stage-1 library** ``مكتبة/``:

``مخصص``
    ``مخصص`` is a **trait** now (Part 7 §6), the way the specification always
    said, instead of the struct-of-function-pointers that عين-٠ forced on the
    library before traits existed.  ``ذاكرة.صفحات``, ``ذاكرة.ساحة`` and
    ``نظام.مخصص_عمومي`` implement it, every container holds ``&أي مخصص``, and
    the three raw methods dispatch through the vtable while the typed helpers
    (``احجز[ت]`` and friends) are generic default methods copied in at each
    call site -- which is exactly what makes them callable on a trait object
    at all (Part 4 §7).

``تنسيق``
    The rest of the format specification (Part 2 §4.1): fill and width
    (``{س:٠٤}``), alignment (``<`` ``>`` ``^``), and the radix flags ``x`` ``X``
    ``b`` ``o``.  ``x``/``X`` ride the frozen ``__ain_fmt_int``; ``b``/``o``
    need a new code-generator helper, ``__ain_fmt_radix``, because the runtime
    is byte-compared against stage 0 and cannot grow (decision D-12).  The
    padding is *computed*, not copied: ``__ain_pad`` returns the split and the
    generator emits up to four writes, so ``{س:>٦}`` works on a string whose
    length is not known until run time.

``نصوص``
    Raw strings and triple-quoted strings (Part 2 §4), plus ``نص.اقسم``,
    ``نص.لزّق``,
    ``نص_مملوك``, ``مسودة.اقفل`` and ``.عدد_الحروف()`` in the library
    (Part 7 §3).

Stage 0 is frozen at عين-٠ and rejects all of it, so the differential tests
that compare the two stages skip these three directories the same way they
already skip ``صفات``, ``كائنات``, ``اتحادات`` and the rest.
:class:`Stage0StillRefuses` is the other half of that skip: it asserts the
refusal really happens, so "stage 0 cannot read these" stays a checked fact
rather than a silent divergence the day stage 0 learns the syntax.
"""

from __future__ import annotations

import io
import os
import re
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
SUITES: list[tuple[str, int]] = [("مخصص", 3), ("تنسيق", 6), ("نصوص", 4)]
#: The **stage-1** library (decision D-13): ``مخصص`` is a trait only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's and lexer's messages, by the ``Diagnostic.code`` they carry.
#: Every entry is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("arabic-with-hex", "«ع» مع الستّاشري"),
    ("width-too-large", "العرض كبير أوي"),
    ("precision-too-large", "الدقة كبيرة أوي"),
    ("not-in-subset", " مش موجود في عين-٠"),
    ("missing-method", "التطبيق ده ناقصه من "),
    ("parent-marker-missing", " بتطلبها من كل اللي بيطبّقها"),
    ("lex", "إزاحته أقل من إزاحة"),
    ("type mismatch", "النوع مش مظبوط"),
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


class BuiltByStage1(unittest.TestCase):
    """Builds ``عين١`` once, and compiles one program with it."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-alloc-fmt-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )


class Stage1AllocatorAndFormat(BuiltByStage1):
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

    def test_allocator_trait_programs(self) -> None:
        self.run_suite(*SUITES[0])

    def test_format_specification_programs(self) -> None:
        self.run_suite(*SUITES[1])

    def test_string_literal_programs(self) -> None:
        self.run_suite(*SUITES[2])


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``مخصص``, ``تنسيق`` and ``نصوص`` are excluded from the stage-0/stage-1
    comparisons because stage 0 cannot compile them.  If stage 0 ever learned
    any of these, that exclusion would silently become a divergence nobody
    checks, so the refusal is asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-fmt-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_raw_strings(self) -> None:
        text = self.refuse('دالة ابدأ() { اطبع(خام"C:\\أ") }\n')
        self.assertIn("خام", text)
        self.assertIn("عين-٠", text)

    def test_stage0_refuses_triple_quoted_strings(self) -> None:
        text = self.refuse('دالة ابدأ() { اطبع("""أ""") }\n')
        self.assertIn("عين-٠", text)

    def test_stage0_refuses_width_and_alignment(self) -> None:
        for spec in ("٠٤", ">٦", "<٦", "^٦"):
            text = self.refuse(
                "دالة ابدأ() { خلي س: ص٦٤ = ١ ؛ اطبع(\"{س:" + spec + "}\") }\n"
            )
            self.assertIn("عين-٠", text)

    def test_stage0_refuses_the_new_radix_flags(self) -> None:
        for spec in ("X", "b", "o"):
            text = self.refuse(
                "دالة ابدأ() { خلي س: ص٦٤ = ١ ؛ اطبع(\"{س:" + spec + "}\") }\n"
            )
            self.assertIn("عين-٠", text)

    def test_stage0_refuses_the_allocator_trait(self) -> None:
        # Two independent reasons, and both matter: ``أي`` is stage 1, and the
        # frozen ``bootstrap/مكتبة٠`` still defines ``مخصص`` as a struct.
        text = self.refuse(
            "هات ذاكرة\n"
            "دالة ف(مخ: &أي مخصص): مقاس { رجّع ٠ }\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("«أي»", text)

    def test_the_frozen_library_still_has_the_struct(self) -> None:
        """``bootstrap/مكتبة٠`` is frozen: stage 0 builds the compiler with it."""
        path = os.path.join(BOOTSTRAP, "مكتبة٠", "ذاكرة.عين")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("عام نوع مخصص {", text)
        self.assertNotIn("صفة مخصص", text)


if __name__ == "__main__":
    unittest.main()
