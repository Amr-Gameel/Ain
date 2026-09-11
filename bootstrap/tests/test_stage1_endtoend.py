"""End to end: the عين compiler compiled by stage 0, then used as a compiler.

``مترجم/عين.عين`` is the stage-1 driver.  This module builds it with stage 0,
then hands it every golden program under ``tests/programs/`` (and the stage-1
programs under ``مترجم/اختبارات/``) and compares what comes out against the
same program compiled by stage 0:

* the **image** is compared byte for byte where stage 0 also produced one --
  that is the strongest statement available, and it is what M5 needs;
* the compiled program is then **run**, and its stdout, stderr and exit code
  are compared against the golden header, exactly the way ``test_programs``
  does it for stage 0;
* for a ``// خطأ:`` program, only the fact that the compile failed is compared
  (the diagnostic *codes* are already compared file by file by
  ``test_stage1_checker``).

The whole corpus passes today, so the assertion is exact: every program either
compiles to the same bytes and runs the same way, or is rejected by both
stages.  A new golden program that stage 1 cannot compile turns this red, which
is the point -- the summary line and the per-program reason are printed either
way.

Building the compiler needs stage 0; *running* it needs a Windows arm64 host,
so elsewhere the test only builds it and skips the comparison.
"""

from __future__ import annotations

import io
import os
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
    TRAP_LINE,
    can_run,
    discover,
    normalize,
)
from ain.program import TRAP_EXIT_CODE  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: A floor under the exact assertion, so a shrunken corpus cannot pass silently.
MIN_PASSING = 160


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


class Stage1EndToEnd(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-e2e-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str,
                     extra: list[str] | None = None) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [
                self._exe,
                "ابني",
                entry,
                "--مكتبة",
                LIBRARY,
                "--ناتج",
                out_path,
            ]
            + list(extra or ()),
            capture_output=True,
            timeout=TIMEOUT,
        )

    # -- the two smoke tests ------------------------------------------------ #

    def test_compiler_builds(self) -> None:
        """``مترجم/عين.عين`` and everything it imports still compile."""
        self.assertTrue(self._exe and os.path.isfile(self._exe))

    def test_hello_world(self) -> None:
        """The headline: stage 1 compiles أهلا.عين and the program prints."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        source = os.path.join(PROJECT, "examples", "أهلا.عين")
        with tempfile.TemporaryDirectory(prefix="ain-hello-") as directory:
            out = os.path.join(directory, "أهلا.exe")
            built = self.stage1_build(source, out)
            self.assertEqual(
                built.returncode,
                0,
                built.stderr.decode("utf-8", "replace")[:2000],
            )
            self.assertTrue(os.path.isfile(out))
            ran = subprocess.run([out], capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual(ran.returncode, 0)
            self.assertEqual(
                normalize(ran.stdout.decode("utf-8", "replace")), ["أهلا يا دنيا"]
            )

    def test_help_screen(self) -> None:
        """``عين مساعدة`` prints the Egyptian help screen and exits 0."""
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        done = subprocess.run([self._exe, "مساعدة"], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0)
        text = done.stdout.decode("utf-8", "replace")
        for word in ("ابني", "شغّل", "افحص", "--ناتج", "--من_غير_نظام"):
            self.assertIn(word, text)

    def test_bad_command_line_exits_2(self) -> None:
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        done = subprocess.run([self._exe, "طير"], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 2)

    def _build_chain(self, directory: str, extra: list[str]) -> list[bytes]:
        """``عين١ → عين٢ → عين٣`` down one code-generation path."""
        assert self._exe
        images = []
        second = os.path.join(directory, "عين٢.exe")
        third = os.path.join(directory, "عين٣.exe")
        for compiler, out in ((self._exe, second), (second, third)):
            done = subprocess.run(
                [compiler, "ابني", ENTRY, "--مكتبة", LIBRARY, "--ناتج", out]
                + extra,
                capture_output=True,
                timeout=TIMEOUT,
            )
            self.assertEqual(
                done.returncode,
                0,
                done.stderr.decode("utf-8", "replace")[:2000],
            )
        for path in (second, third):
            with open(path, "rb") as handle:
                images.append(handle.read())
        return images

    def test_fixed_point_matches_stage_zero(self) -> None:
        """M5: stage 0 and stage 1 agree, byte for byte, on their own sources.

        ``عين١`` came out of stage 0; ``عين٢`` came out of ``عين١``; ``عين٣``
        came out of ``عين٢``.  All three being byte-identical says the two
        compilers agree on *their own* 30k lines, which is the strongest
        statement the project can make -- and it is what lets the Python go.

        ``--من_الشجرة`` is not a weakening of that.  Stage 1 generates from
        the intermediate representation by default now (M8), and stage 0 --
        frozen by D-12 -- only ever walked the tree; two different code
        generators cannot be expected to pick the same instructions.  The
        flag asks stage 1 for the path stage 0 has, so the claim being tested
        is still exactly the original one.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        assert self._exe
        with tempfile.TemporaryDirectory(prefix="ain-fixed-") as directory:
            second_image, third_image = self._build_chain(
                directory, ["--من_الشجرة"])
            with open(self._exe, "rb") as handle:
                first_image = handle.read()
            self.assertEqual(len(first_image), len(second_image))
            self.assertEqual(first_image, second_image, "عين١ ≠ عين٢")
            self.assertEqual(second_image, third_image, "عين٢ ≠ عين٣")

    def test_fixed_point_of_the_default_path(self) -> None:
        """The default path is a fixed point of itself.

        The first image out of the IR path is *not* expected to match the one
        stage 0 produced -- different generator, different instructions.  What
        must hold is that it stops moving: the compiler the IR path builds,
        asked to build the compiler again, produces the same bytes.  A
        generator whose output depended on anything but its input would drift
        here and nowhere else.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        with tempfile.TemporaryDirectory(prefix="ain-fixed-ir-") as directory:
            second_image, third_image = self._build_chain(directory, [])
            self.assertEqual(len(second_image), len(third_image))
            self.assertEqual(second_image, third_image, "عين٢ ≠ عين٣")

    # -- the corpus --------------------------------------------------------- #

    def test_matches_stage0(self) -> None:
        """Every golden program, compiled by both stages and run.

        The images must match **byte for byte**, which is a claim about two
        code generators picking the same instructions -- so stage 1 is asked
        for ``--من_الشجرة``, the path stage 0 has.  Stage 1 generates from the
        intermediate representation by default since M8, and stage 0 is frozen
        (D-12) at walking the tree; expecting those two to agree on bytes
        would be expecting one of them to have been written twice.

        The default path is checked by behaviour instead, over these same
        programs, in ``test_stage1_ir_corpus``.
        """
        if not can_run():
            self.skipTest("running a PE needs a Windows arm64 host")
        programs = discover()
        self.assertGreater(len(programs), 50)

        passed: list[str] = []
        failed: list[tuple[str, str]] = []
        identical = 0
        with tempfile.TemporaryDirectory(prefix="ain-corpus-") as directory:
            for name, entry in programs:
                expect = Expectations(entry)
                if expect.skip:
                    continue
                out0 = os.path.join(directory, f"{name}.0.exe")
                out1 = os.path.join(directory, f"{name}.1.exe")
                ok0, _ = stage0_build(entry, out0)
                try:
                    built = self.stage1_build(entry, out1, ["--من_الشجرة"])
                except subprocess.TimeoutExpired:
                    failed.append((name, "المترجم علّق (timeout)"))
                    continue

                if expect.errors or not ok0:
                    # A program stage 0 rejects: stage 1 must reject it too.
                    if built.returncode == 0:
                        failed.append((name, "المرحلة ١ قبلت برنامج المرحلة ٠ رفضته"))
                    else:
                        passed.append(name)
                    continue

                if built.returncode != 0:
                    note = built.stderr.decode("utf-8", "replace").strip()
                    failed.append((name, note.splitlines()[0] if note else "فشل من غير رسالة"))
                    continue
                if not os.path.isfile(out1):
                    failed.append((name, "مفيش صورة اتكتبت"))
                    continue

                with open(out0, "rb") as handle:
                    image0 = handle.read()
                with open(out1, "rb") as handle:
                    image1 = handle.read()
                same = image0 == image1
                if same:
                    identical += 1

                try:
                    ran = subprocess.run(
                        [out1], capture_output=True, timeout=RUN_TIMEOUT
                    )
                except subprocess.TimeoutExpired:
                    failed.append((name, "البرنامج علّق وهو بيشتغل"))
                    continue
                problem = self.compare(expect, ran)
                if problem:
                    failed.append((name, problem))
                    continue
                if not same:
                    failed.append(
                        (
                            name,
                            "الصورة مش مطابقة للمرحلة ٠ (%d بايت مقابل %d)"
                            % (len(image1), len(image0)),
                        )
                    )
                    continue
                passed.append(name)

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        summary = "برامج: %d، عدّت: %d، وقعت: %d، صور مطابقة بايت ببايت: %d" % (
            len(programs),
            len(passed),
            len(failed),
            identical,
        )
        print("\n" + summary)
        if failed:
            print(report)
        self.assertGreaterEqual(len(passed), MIN_PASSING, summary)
        self.assertEqual(failed, [], f"{summary}\n{report}")

    def compare(
        self, expect: Expectations, ran: subprocess.CompletedProcess
    ) -> str:
        """``""`` when the run matches the golden header."""
        got_out = normalize(ran.stdout.decode("utf-8", "replace"))
        if got_out != normalize("\n".join(expect.stdout)):
            return "الخرج مختلف: %r مقابل %r" % (got_out[:4], expect.stdout[:4])
        got_err = normalize(ran.stderr.decode("utf-8", "replace"))
        if expect.must_trap:
            if ran.returncode != TRAP_EXIT_CODE:
                return "كود الخروج %d مش %d" % (ran.returncode, TRAP_EXIT_CODE)
            if not got_err or not TRAP_LINE.match(got_err[-1]):
                return "سطر الفخ ناقص: %r" % (got_err[-1:],)
            return ""
        if expect.stderr and normalize("\n".join(expect.stderr)) != got_err:
            return "مجرى الأخطاء مختلف: %r" % (got_err[:4],)
        if ran.returncode != expect.exit_code:
            return "كود الخروج %d مش %d" % (ran.returncode, expect.exit_code)
        return ""


if __name__ == "__main__":
    unittest.main()
