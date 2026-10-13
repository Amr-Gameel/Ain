"""Golden programs for `@اشتق`, `جاي_من`, nested patterns and struct-literal
generic inference.

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``اشتقاق``
    Part 4 §7 says ``@اشتق(مطبوع، متساوي، مقارن، هاش، نسخ)`` on a struct or a
    tagged union "generates the obvious implementations inside the compiler
    (no macros)", and the 2026-09-09 decision recorded there fixes what
    ``مطبوع`` prints: **the value the way the source writes it**, so the output
    can be pasted back into a program -- ``اسم { حقل: قيمة، حقل: قيمة }`` for a
    struct, ``احتمال(اسم: قيمة)`` for a named payload, ``احتمال(قيمة، قيمة)``
    for a positional one, the bare name for a payload-less variant.  The
    compiler implements this by **writing عين source and parsing it into the
    same tree** (``مترجم/اشتقاق.عين``), so a derived implementation goes
    through exactly the same ``طبّق`` checking and the same code generator as a
    hand-written one; ``11_غلط_حقل_مش_بيطبّق`` is the half of that which shows
    the spans come back to the user's own field.

    The same directory carries the three features ``٠٥ §12`` needs alongside
    the derive: ``جاي_من`` with the impl key widened to (trait, trait
    arguments, type) so one type can convert from two different errors
    (Part 4 §7.1), ``؟`` widening a narrow error through it (Part 4 §4),
    patterns nested more than one level deep (Part 3 §6), and inferring a
    generic type's arguments from a struct literal's fields (Part 4 §8).

Stage 0 is frozen at عين-٠ and rejects all of it, so the differential tests
that compare the two stages skip this directory the same way they already skip
``صفات``, ``ربط``, ``مخصص`` and the rest.  :class:`Stage0StillRefuses` is the
other half of that skip: it asserts the refusal really happens, so "stage 0
cannot read these" stays a checked fact rather than a silent divergence the day
stage 0 learns the syntax.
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
#: The directory this module owns, and the floor under its size so a shrunken
#: corpus is a failure rather than a pass.
SUITE = "اشتقاق"
FLOOR = 10
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("not-derivable", "ما بتتشتقش"),
    ("empty-derive", "«@اشتق» من غير صفات"),
    ("derive-target", "بتنفع على الهياكل والاتحادات"),
    ("unknown-method", "ده مفيهوش دالة اسمها"),
    ("duplicate-impl", "متطبّقة على"),
    ("propagate-type-mismatch", "محتاج نفس نوع المشكلة"),
    ("copy-field-not-copy", "مش «نسخ»، فـ"),
    ("copy-of-owned-type", "وما ينفعش يبقى «نسخ»"),
    ("trait-not-implemented", "ده مش بيطبّق"),
]


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in the suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, SUITE)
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


class Stage1Derive(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``اشتقاق``."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-derive-")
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

    def test_derive_programs(self) -> None:
        assert self._tmp
        programs = discover()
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

    def test_the_derived_span_points_at_the_field(self) -> None:
        """The blame for a bad derive lands on the **user's** field (Part 4 §7).

        The implementation writes عين source into a synthetic source file, so
        the interesting property is not "it fails" but *where*: the caret must
        be on the field declaration in the user's file, never inside the
        generated text.
        """
        assert self._tmp
        entry = os.path.join(TESTS, SUITE, "11_غلط_حقل_مش_بيطبّق.عين")
        if not os.path.isfile(entry):
            self.skipTest("مفيش برنامج الحقل المش بيطبّق")
        out_path = os.path.join(self._tmp.name, "spans.exe")
        done = self.stage1_build(entry, out_path)
        stderr = done.stderr.decode("utf-8", "replace")
        self.assertNotEqual(done.returncode, 0, stderr)
        lines = [ln for ln in stderr.split("\n") if _ERROR_LINE.search(ln)]
        self.assertTrue(lines, stderr)
        for line in lines:
            self.assertNotIn("<اشتق", line, f"الرسالة جوه النص المتولّد: {line}")
            self.assertIn("11_غلط_حقل_مش_بيطبّق.عين", line, line)
        # The field is on line 11 of the file (`لونها: لون`).
        self.assertIn("لونها", stderr)


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``اشتقاق`` is excluded from the stage-0/stage-1 comparisons because stage 0
    cannot compile it.  If stage 0 ever learned any of this, that exclusion
    would silently become a divergence nobody checks, so the refusal is
    asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-derive-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_derive(self) -> None:
        """``@اشتق`` is a stage-1 attribute (Part 6 §2.2)."""
        text = self.refuse(
            "@اشتق(مطبوع)\n"
            "نوع نقطة { س: ص٦٤ }\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_the_conversion_trait(self) -> None:
        """``طبّق جاي_من[…] على …`` needs traits, which stage 0 has none of."""
        text = self.refuse(
            "نوع غ { يا ذاكرة(مشكلة_ذاكرة) }\n"
            "طبّق جاي_من[مشكلة_ذاكرة] على غ {\n"
            "    دالة جاي_من(س: مشكلة_ذاكرة): ده = ده.ذاكرة(س)\n"
            "}\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_widening_an_error(self) -> None:
        """Part 4 §4: in عين-٠ ``؟`` needs the error types to be identical."""
        text = self.refuse(
            "نوع غ { يا ذاكرة(مشكلة_ذاكرة) }\n"
            "دالة احجز(): مقاس والا مشكلة_ذاكرة { رجّع ٠ }\n"
            "دالة اشتغل(): مقاس والا غ { رجّع احجز()؟ }\n"
            "دالة ابدأ() { _ = اشتغل() }\n"
        )
        self.assertIn("«؟»", text)

    def test_stage0_refuses_nested_patterns(self) -> None:
        """Part 6 §2: عين-٠ stops at one level of sub-pattern."""
        text = self.refuse(
            "نوع جوه { يا صغير(ص٦٤) }\n"
            "دالة ابدأ() {\n"
            "    شوف تمام(جوه.صغير(١)) {\n"
            "        تمام(صغير(س)) يبقى اطبع(\"{س}\")\n"
            "        مشكلة(_) يبقى اطبع(\"لأ\")\n"
            "    }\n"
            "}\n"
        )
        self.assertIn("الأنماط المتداخلة", text)

    def test_stage0_refuses_inferring_from_a_struct_literal(self) -> None:
        """Part 4 §8: stage 0 wants the type arguments written out."""
        text = self.refuse(
            "نوع زوج[أ، ب] { الأول: أ ، التاني: ب }\n"
            "دالة ابدأ() {\n"
            "    خلي ز = زوج { الأول: ١، التاني: ٢ }\n"
            "    اطبع(\"{ز.الأول}\")\n"
            "}\n"
        )
        self.assertIn("بتاخد", text)


if __name__ == "__main__":
    unittest.main()
