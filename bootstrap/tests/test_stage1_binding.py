"""Golden programs for binding the operators and interpolation to the traits.

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``ربط``
    Part 4 §7 says the operators and value interpolation are *bound to traits*:
    ``==``/``≠`` to ``متساوي.يساوي``, ``<`` ``>`` ``≤`` ``≥`` to
    ``مقارن.قارن`` (which returns ``ترتيب``), and ``"{س}"`` to
    ``مطبوع.اطبع_في``.  The built-in types keep their direct machine
    instructions -- comparing two integers is still a ``cmp``, and printing an
    integer is still the frozen ``__ain_fmt_int`` -- and the trait route is
    what a user-defined type gets instead of a diagnostic.

    Interpolation has exactly two landing places (Part 4 §12) and both are
    covered here: the stack buffer of ``اطبع``, and the caller's ``مسودة``
    (``م.ضيف("…{س}…")``).  Neither allocates: the value is written through
    ``صفات.اطبع_في_مخزن[ت]`` into a fixed stack buffer wrapped in a ``مسودة``
    whose allocator is ``ذاكرة.مقفول`` -- one that hands out nothing, so the
    overflow truncates instead of growing.

Stage 0 is frozen at عين-٠ and rejects all of it, so the differential tests
that compare the two stages skip this directory the same way they already skip
``صفات``, ``مخصص``, ``تنسيق`` and the rest.  :class:`Stage0StillRefuses` is the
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
SUITE = "ربط"
FLOOR = 6
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("type mismatch", "النوع مش مظبوط"),
    ("no-operator", "مفيهاش «<»"),
    ("missing-method", "التطبيق ده ناقصه من "),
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


class Stage1TraitBinding(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``ربط``."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-binding-")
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

    def test_binding_programs(self) -> None:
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


class Stage0StillRefuses(unittest.TestCase):
    """The skip in every differential test has to stay **justified**.

    ``ربط`` is excluded from the stage-0/stage-1 comparisons because stage 0
    cannot compile it.  If stage 0 ever learned any of this, that exclusion
    would silently become a divergence nobody checks, so the refusal is
    asserted here rather than assumed.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-bind-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
            self.assertFalse(ok, f"المرحلة صفر ترجمت اللي المفروض ترفضه:\n{source}")
            return text

    def test_stage0_refuses_impl_blocks(self) -> None:
        """``طبّق مطبوع على ت`` is the shape every program in ``ربط`` opens with."""
        text = self.refuse(
            "نوع نقطة { س: ص٦٤ }\n"
            "طبّق مطبوع على نقطة {\n"
            "    دالة اطبع_في(ده، م: &مسودة) { م.ضيف_رقم(ده.س) }\n"
            "}\n"
            "دالة ابدأ() { }\n"
        )
        self.assertIn("المرحلة ١", text)

    def test_stage0_refuses_interpolating_a_struct(self) -> None:
        """Part 2 §4.1: عين-٠ interpolates integers, ``نص``, ``حرف``,
        ``منطقي`` and pointers -- nothing else."""
        text = self.refuse(
            "نوع نقطة { س: ص٦٤ }\n"
            "دالة ابدأ() { خلي ن = نقطة { س: ١ } ؛ اطبع(\"{ن}\") }\n"
        )
        self.assertIn("يتطبع", text)

    def test_stage0_refuses_comparing_a_struct(self) -> None:
        text = self.refuse(
            "نوع نقطة { س: ص٦٤ }\n"
            "دالة ابدأ() {\n"
            "    خلي أ = نقطة { س: ١ }\n"
            "    خلي ب = نقطة { س: ٢ }\n"
            "    لو أ < ب { اطبع(\"أصغر\") }\n"
            "}\n"
        )
        self.assertIn("«<»", text)

    def test_stage0_refuses_interpolation_outside_print(self) -> None:
        """``م.ضيف("…{س}…")`` is the *caller's مسودة* half of Part 4 §12.

        Part 2 §4.1 pins stage 0's rule by name: an ``ISTRING`` is accepted
        **only** as the direct argument of ``اطبع``/``اكتب``/``اطبع_خطأ``.
        """
        text = self.refuse(
            "هات ذاكرة\n"
            "دالة ابدأ() {\n"
            "    حط ساحة = ذاكرة.ساحة.جديد(&ذاكرة.صفحات)\n"
            "    حط م = مسودة.جديد(ساحة.مخصص())\n"
            "    م.ضيف(\"{٤٢}\")\n"
            "}\n"
        )
        self.assertIn("مش مسموح هنا", text)

    def test_the_frozen_library_still_has_no_traits(self) -> None:
        """``bootstrap/مكتبة٠`` is frozen: stage 0 builds the compiler with it,
        and a single ``صفة`` in it would break that build (decision D-13)."""
        root = os.path.join(BOOTSTRAP, "مكتبة٠")
        for directory, _subdirs, names in os.walk(root):
            for name in sorted(names):
                if not name.endswith(".عين"):
                    continue
                path = os.path.join(directory, name)
                with open(path, encoding="utf-8") as handle:
                    text = handle.read()
                self.assertNotIn("\nصفة ", text, path)
                self.assertNotIn("\nعام صفة ", text, path)


if __name__ == "__main__":
    unittest.main()
