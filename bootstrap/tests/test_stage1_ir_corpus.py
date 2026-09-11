"""Every golden program, built both ways, run, and compared (M8).

``test_stage1_ir`` checks hand-written snippets.  This checks the *corpus*:
each program in ``tests/programs/`` is built twice -- once through the AST,
once through ``--من_التمثيل`` -- and both binaries are run.

Three outcomes, and they mean different things:

* **agrees** -- same stdout, same exit code.  Counted.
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
PROGRAMS = os.path.join(HERE, "programs")
#: The frozen عين-٠ library the golden programs are written against.
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: Coverage ratchet -- see the module docstring.
AGREED_AT_LEAST = 50


def programs() -> list[tuple[str, str]]:
    found = []
    for name in sorted(os.listdir(PROGRAMS)):
        path = os.path.join(PROGRAMS, name)
        if os.path.isdir(path):
            main = os.path.join(path, "main.عين")
            if os.path.isfile(main):
                found.append((name, main))
        elif name.endswith(".عين"):
            found.append((name[: -len(".عين")], path))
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
    def _build(cls, name: str, source: str, from_ir: bool):
        """``(exe, diagnostics)``; ``exe`` is None when the build refused."""
        assert cls._exe and cls._tmp
        out = os.path.join(cls._tmp.name,
                           ("ir_" if from_ir else "ast_") + str(abs(hash(name))) + ".exe")
        # A failed build leaves the previous binary in place, and running it
        # would compare a program against itself.
        if os.path.exists(out):
            os.remove(out)
        argv = [cls._exe, "ابني", source, "--مكتبة", LIBRARY, "--ناتج", out]
        if from_ir:
            argv.append("--من_التمثيل")
        done = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        if not os.path.exists(out):
            return None, (done.stdout + done.stderr).decode("utf-8", "replace")
        return out, ""

    @staticmethod
    def _run(exe: str):
        try:
            done = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "<الوقت خلص>", -999
        return (done.stdout + done.stderr).decode("utf-8", "replace"), done.returncode

    @classmethod
    def _one(cls, row):
        name, source = row
        ast_exe, _ = cls._build(name, source, False)
        if ast_exe is None:
            # The AST path itself cannot build it -- nothing to compare
            # against, and not this module's business.
            return name, "skip", ""
        ir_exe, diags = cls._build(name, source, True)
        if ir_exe is None:
            lines = [l for l in diags.strip().splitlines() if "خطأ" in l]
            return name, "refused", (lines[0][:120] if lines else "")
        plain = cls._run(ast_exe)
        from_ir = cls._run(ir_exe)
        if plain == from_ir:
            return name, "agreed", ""
        return name, "differed", "شجرة=%r/%s  تمثيل=%r/%s" % (
            plain[0][:80], plain[1], from_ir[0][:80], from_ir[1])

    def test_no_program_builds_and_behaves_differently(self) -> None:
        """The one that matters: built, ran, and got a different answer."""
        rows = programs()
        self.assertGreater(len(rows), 40, "الحزمة المفروض فيها برامج كتير")
        agreed, refused, differed = [], [], []
        with ThreadPoolExecutor(max_workers=10) as pool:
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


if __name__ == "__main__":
    unittest.main()
