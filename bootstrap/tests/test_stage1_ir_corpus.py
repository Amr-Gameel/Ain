"""Every golden program, built both ways, run, and compared (M8).

``test_stage1_ir`` checks hand-written snippets.  This checks the *corpus*:
each program in ``tests/programs/`` is built twice -- once through the AST,
once through ``--من_التمثيل`` -- and both binaries are run.

Three outcomes, and they mean different things:

* **agrees** -- same stdout, same stderr, same exit code.  Counted.
* **refuses** -- the IR path said "not supported".  A known gap, not a bug;
  the whole point of the refusals is that they are loud.
* **differs** -- it built, ran, and behaved differently.  **Only this one is
  a defect**, and it is the reason this module exists: the builder's
  unknown-node counter catches what it did not *understand*, and cannot
  catch what it understood *wrongly*.

That distinction is not hypothetical.  The counter reported a clean tree for
``05_logic`` while the program printed ``أ أ غلط`` instead of ``أ غلط`` --
the lowering hoisted a sub-expression out of a builtin call that the
selector then re-emitted from the AST, so it ran twice.  Nothing about the
IR looked wrong; only running it showed the fault.

The three channels are compared **separately**.  They used to be two: stderr
was concatenated onto stdout and the pair compared as one string, which is
weaker than it looks.  Merged, a path that wrote a trap diagnostic to stdout
instead of stderr -- or that swapped the two streams outright -- still scored
as agreeing, because concatenation throws away which stream each byte came
from.  عين puts diagnostics on stderr and nothing else, so *which* stream is
part of the observable behaviour, not presentation.

``AGREED_AT_LEAST`` is a ratchet, not a target.  It exists so that a change
which *silently narrows* coverage fails here instead of passing quietly.
Raise it when coverage grows; never lower it to make a run pass.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_programs import HOST_LIBRARY0_FLAGS, can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")


def library0_flags(library: str) -> "list[str]":
    """The host overlay when building against the frozen ``مكتبة٠``.

    ``مكتبة٠`` predates the target description: its ``نظام`` is the Windows
    host, and on a Mac the overlay swaps it for the Mac one (خطة-ماك.md, م-٥).
    Without it anything that reaches a Windows import is lowered for
    ``ماك-arm64``: the compiler build died on ``CreateProcessW`` (ten
    arguments, which the Apple convention refuses by name -- right for a
    Windows import on a Mac) before either path was compared.  ``مكتبة``
    needs nothing: its surface picks the host by itself.
    """
    return list(HOST_LIBRARY0_FLAGS) if os.path.abspath(library) == os.path.abspath(LIBRARY) else []
#: Two corpora, and the second one matters more than its size suggests: the
#: compiler's own test programs drive the compiler's own modules, so a single
#: construct that appears once in 30k lines gets exercised here and nowhere
#: else in this file.
PROGRAMS = os.path.join(HERE, "programs")
COMPILER_PROGRAMS = os.path.join(PROJECT, "مترجم", "اختبارات")
#: The suites written against the **stage-1** library, where ``مخصص`` is a
#: trait and every container holds ``&أي مخصص``: every directory under
#: ``مترجم/اختبارات``.  They were missing from this file, and that is how a
#: call through a trait-object receiver that crashed on the very first
#: allocation got past a clean "90 of 90": nothing here ever built against
#: ``مكتبة``.  Programs the tree path cannot build (the expected-error ones,
#: and ``اختبر``'s files, which have no ``ابدأ``) are skipped, not counted.
def stage1_suites() -> list[str]:
    if not os.path.isdir(COMPILER_PROGRAMS):
        return []
    return sorted(name for name in os.listdir(COMPILER_PROGRAMS)
                  if os.path.isdir(os.path.join(COMPILER_PROGRAMS, name)))
STAGE1_LIBRARY = os.path.join(PROJECT, "مكتبة")
#: The frozen عين-٠ library the golden programs are written against.
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: Coverage ratchet -- see the module docstring.
AGREED_AT_LEAST = 182
#: Builds in flight at once.  The Mac mini's memory is the tight resource on
#: the machine that runs this suite there, and ten compilers at once is the
#: load to avoid; four gives the same verdicts as one at a time (290 agreed,
#: 191 skipped on 2026-09-24).
WORKERS = 4 if sys.platform == "darwin" else 10


def programs() -> list[tuple[str, str, str]]:
    """``(name, entry, library)`` for every program either path should agree on."""
    found = []
    for root in (PROGRAMS, COMPILER_PROGRAMS):
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name)
            if os.path.isdir(path):
                main = os.path.join(path, "main.عين")
                if os.path.isfile(main):
                    found.append((name, main, LIBRARY))
            elif name.endswith(".عين"):
                found.append((name[: -len(".عين")], path, LIBRARY))
    for suite in stage1_suites():
        root = os.path.join(COMPILER_PROGRAMS, suite)
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            if name.endswith(".عين"):
                found.append((suite + "/" + name[: -len(".عين")],
                              os.path.join(root, name), STAGE1_LIBRARY))
    return found


class IRCorpus(unittest.TestCase):
    """``--من_التمثيل`` against the AST path, program by program."""

    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-ir-corpus-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    @classmethod
    def _build(cls, name: str, source: str, from_ir: bool, library: str):
        """``(exe, diagnostics)``; ``exe`` is None when the build refused."""
        assert cls._exe and cls._tmp
        out = os.path.join(cls._tmp.name,
                           ("ir_" if from_ir else "ast_") + str(abs(hash(name))) + ".exe")
        # A failed build leaves the previous binary in place, and running it
        # would compare a program against itself.
        if os.path.exists(out):
            os.remove(out)
        argv = [cls._exe, "ابني", source, "--مكتبة", library, *library0_flags(library), "--ناتج", out]
        # Both sides name their path.  The default moved once and moved back;
        # a comparison that relied on it would silently compare a path with
        # itself the next time it moves.
        argv.append("--من_التمثيل" if from_ir else "--من_الشجرة")
        done = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        if not os.path.exists(out):
            return None, (done.stdout + done.stderr).decode("utf-8", "replace")
        return out, ""

    @staticmethod
    def _run(exe: str):
        """``(stdout, stderr, exit code)`` -- three channels, never merged."""
        try:
            done = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "<الوقت خلص>", "", -999
        return (done.stdout.decode("utf-8", "replace"),
                done.stderr.decode("utf-8", "replace"),
                done.returncode)

    @classmethod
    def _one(cls, row):
        name, source, library = row
        ast_exe, _ = cls._build(name, source, False, library)
        if ast_exe is None:
            # The AST path itself cannot build it -- nothing to compare
            # against, and not this module's business.
            return name, "skip", ""
        ir_exe, diags = cls._build(name, source, True, library)
        if ir_exe is None:
            lines = [l for l in diags.strip().splitlines() if "خطأ" in l]
            return name, "refused", (lines[0][:120] if lines else "")
        plain = cls._run(ast_exe)
        from_ir = cls._run(ir_exe)
        if plain == from_ir:
            return name, "agreed", ""
        return name, "differed", "شجرة=%r+%r/%s  تمثيل=%r+%r/%s" % (
            plain[0][:80], plain[1][:80], plain[2],
            from_ir[0][:80], from_ir[1][:80], from_ir[2])

    def test_no_program_builds_and_behaves_differently(self) -> None:
        """The one that matters: built, ran, and got a different answer."""
        rows = programs()
        self.assertGreater(len(rows), 40, "الحزمة المفروض فيها برامج كتير")
        agreed, refused, differed = [], [], []
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for name, verdict, detail in pool.map(self._one, rows):
                if verdict == "agreed":
                    agreed.append(name)
                elif verdict == "refused":
                    refused.append(name)
                elif verdict == "differed":
                    differed.append("%s: %s" % (name, detail))

        self.assertEqual(
            differed, [],
            "برامج اتبنت من التمثيل واتصرّفت غلط:\n  " + "\n  ".join(differed))
        self.assertGreaterEqual(
            len(agreed), AGREED_AT_LEAST,
            "التغطية نزلت: %d برنامج متفقين، والمفروض %d على الأقل.\n"
            "اترفضوا: %d. لو النزول مقصود، الرقم يتعدّل مع سبب مكتوب."
            % (len(agreed), AGREED_AT_LEAST, len(refused)))


    def test_the_compiler_built_from_its_own_ir_is_the_same_compiler(self) -> None:
        """The corpus in one program: 30k lines of عين, built both ways.

        ``عين١`` compiles itself twice -- once through the AST, once through
        ``--من_التمثيل``.  The two images are *not* expected to match: two
        code paths, two layouts.  What must match is what they **produce**:
        point both of them at the compiler's own sources and the two outputs
        have to be the same bytes.

        This is the only check in the suite that exercises the IR path over
        the whole language at once, and it is much stronger than the corpus
        programs: a construct that appears once in 30k lines is covered here
        and nowhere else.
        """
        if not can_run():
            self.skipTest("تشغيل صورة PE عايز مضيف ويندوز arm64")
        assert self._exe and self._tmp
        entry = os.path.join(PROJECT, "مترجم", "عين.عين")
        عبر = {}
        for اسم, من_التمثيل in (("شجرة", False), ("تمثيل", True)):
            out = os.path.join(self._tmp.name, "عين_%s.exe" % اسم)
            argv = [self._exe, "ابني", entry, "--مكتبة", LIBRARY, *HOST_LIBRARY0_FLAGS, "--ناتج", out]
            if من_التمثيل:
                argv.append("--من_التمثيل")
            done = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertTrue(
                os.path.exists(out),
                "المترجم ما اتبناش (%s): %s"
                % (اسم, (done.stdout + done.stderr).decode("utf-8", "replace")[:2000]))
            عبر[اسم] = out

        صور = {}
        for اسم, مترجم in عبر.items():
            out = os.path.join(self._tmp.name, "ناتج_%s.exe" % اسم)
            done = subprocess.run(
                [مترجم, "ابني", entry, "--مكتبة", LIBRARY, *HOST_LIBRARY0_FLAGS, "--ناتج", out],
                capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertTrue(
                os.path.exists(out),
                "المترجم اللي من %s ما عرفش يبني المترجم: %s"
                % (اسم, (done.stdout + done.stderr).decode("utf-8", "replace")[:2000]))
            with open(out, "rb") as handle:
                صور[اسم] = handle.read()

        self.assertEqual(len(صور["شجرة"]), len(صور["تمثيل"]),
                         "حجم الصورة اختلف")
        self.assertEqual(صور["شجرة"], صور["تمثيل"],
                         "المترجم اللي اتبنى من التمثيل بيطلّع صورة مختلفة")


if __name__ == "__main__":
    unittest.main()
