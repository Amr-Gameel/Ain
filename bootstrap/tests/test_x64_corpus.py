"""The x64 backend against the golden program corpus (M8 step 3, the acceptance test).

The plan (``مترجم/خطة-خلفية-س٦٤.md``) asks that every ``programs/*.عين`` be built
for both targets, run, and their behaviour compared -- the same agree / refuse /
differ discipline ``test_stage1_ir_corpus`` uses between the AST and IR paths,
here between the arm64 and x64 code generators.

Two things are asserted, and the first is the one that matters:

* **``differ`` must be zero.**  A program that builds for x64, runs, and gives a
  different exit code, different stdout **or different stderr** than the arm64
  build is a miscompile -- the failure this whole backend is written to make
  impossible.  The seam turns every un-ported construct into a *refusal* (no
  image), never a wrong image, so the only way to land in ``differ`` is a real
  bug in ported code.

  stderr was not in that list for a long time, and that hole is not theoretical:
  عين writes its trap diagnostic (``<path>:<line>:<col>: <reason>``) and the
  ``ابدأ``-returns-a-result error line to stderr and nowhere else.  A backend
  that dropped the message entirely still scored as agreeing -- the exit code is
  3 (or 1) either way and stdout is untouched.  The C backend did exactly that
  for a whole slice before its own corpus started reading the stream.  Both
  builds get the same entry path, so the path inside the diagnostic matches on
  both sides and the comparison is byte-for-byte.
* **``agree`` is ratcheted.**  ``AGREED_AT_LEAST`` is a floor that rises as slices
  land, so a regression that turns a working program back into a refusal is
  caught.  It is not a target -- much of the corpus still refuses, because the
  x64 selector covers scalars, control flow, Windows-x64 calls, traps, division,
  arrays, globals, small structs, printing and integer interpolation, but not yet
  aggregate returns/args, floats, or trait objects.

Building the compiler needs stage 0; running an x64 image needs x64 emulation, so
where a program cannot be launched the case is skipped, not failed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
PROGRAMS = os.path.join(PROJECT, "bootstrap", "tests", "programs")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: A floor, not a target.  Raise it as x64 slices land; never lower it without a
#: reason written down.  The x64 selector now reaches scalars, control flow,
#: Windows-x64 calls, traps, division/shifts, arrays, globals, small structs,
#: printing and integer interpolation -- the programs that still refuse lean on
#: aggregate returns/args, floats and trait objects.
AGREED_AT_LEAST = 62

#: The compiler's feature suites (``مترجم/اختبارات/<suite>/``) against the
#: **stage-1** library: formatting, derived traits, trait objects and trait
#: comparisons live there and nowhere in the golden corpus.  The ``تجميع`` suite
#: refuses by design (its text is arm64 assembly).
STAGE1_LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITES = os.path.join(PROJECT, "مترجم", "اختبارات")
SUITES_AGREED_AT_LEAST = 76


def suite_programs() -> "list[tuple[str, str]]":
    found = []
    if os.path.isdir(SUITES):
        for suite in sorted(os.listdir(SUITES)):
            root = os.path.join(SUITES, suite)
            if not os.path.isdir(root):
                continue
            # «هدف» برامجها بتطبع هدفها، فبتختلف بين الأهداف عن قصد؛
            # `test_target.py` بيحكم عليها بخرج لكل هدف.
            if suite == "هدف":
                continue
            for name in sorted(os.listdir(root)):
                if name.endswith(".عين"):
                    found.append((suite + "/" + name[: -len(".عين")], os.path.join(root, name)))
    return found


def golden() -> "list[tuple[str, str]]":
    """``(name, entry)`` for every behavioural program under ``programs/``."""
    found = []
    if os.path.isdir(PROGRAMS):
        for name in sorted(os.listdir(PROGRAMS)):
            path = os.path.join(PROGRAMS, name)
            if os.path.isdir(path):
                main = os.path.join(path, "main.عين")
                if os.path.isfile(main):
                    found.append((name, main))
            elif name.endswith(".عين"):
                found.append((name[: -len(".عين")], path))
    return found


class X64Corpus(unittest.TestCase):
    """arm64 vs x64, program by program: agree, refuse loudly, or (never) differ."""

    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-corpus-",
                                               ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def _build(self, entry: str, target: str, name: str, library: str = LIBRARY):
        assert self._exe and self._tmp
        out = os.path.join(self._tmp.name, "%s.%s.exe" % (name.replace("/", "__"), target))
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", library, "--هدف", target,
             "--ناتج", out], capture_output=True, timeout=BUILD_TIMEOUT)
        return (out if os.path.exists(out) else None,
                done.stderr.decode("utf-8", "replace"))

    @staticmethod
    def _run(image: str):
        """``(exit code, stdout, stderr)`` -- all three are the comparison."""
        done = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)
        return done.returncode, done.stdout, done.stderr

    def test_the_feature_suites_never_differ(self) -> None:
        agreed, refused, differed = [], [], []
        reasons: "dict[str, int]" = {}
        for name, entry in suite_programs():
            arm_img, _ = self._build(entry, "arm64", name, STAGE1_LIBRARY)
            if arm_img is None:
                continue
            x_img, x_err = self._build(entry, "x64", name, STAGE1_LIBRARY)
            if x_img is None:
                # «x64: …» من الخلفية، أو «… (x64): …» من المدقق (M11 W-5).
                lines = refusal_reasons(x_err, "x64:", "x64")
                self.assertTrue(lines, "%s: x64 فشل من غير سطر رفض (كراش؟):\n%s" % (name, x_err[:600]))
                why = lines[0]
                reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            arm_out = self._run(arm_img)
            x_out = self._run(x_img)
            if x_out == arm_out:
                agreed.append(name)
            else:
                differed.append("%s (x64=%r arm64=%r)" % (name, x_out[:3], arm_out[:3]))
        print("\nx64 على الحزم: اتفق %d، اترفض %d، اختلف %d" % (len(agreed), len(refused), len(differed)))
        for why, count in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
            print("  %4d  %s" % (count, why))
        self.assertEqual(differed, [], "برامج بتتصرّف غلط على x64:\n" + "\n".join(differed))
        self.assertGreaterEqual(len(agreed), SUITES_AGREED_AT_LEAST,
                                "التغطية نزلت: %d اتفقوا، والحد %d" % (len(agreed), SUITES_AGREED_AT_LEAST))

    def test_no_program_differs_and_the_ratchet_holds(self) -> None:
        programs = golden()
        self.assertGreater(len(programs), 20, "المدوّنة صغيرة على غير المتوقّع")

        agreed: "list[str]" = []
        refused: "list[str]" = []
        differed: "list[str]" = []
        for name, entry in programs:
            arm_img, _ = self._build(entry, "arm64", name)
            if arm_img is None:
                continue  # arm64 itself rejects it -- an error fixture, not ours
            x_img, x_err = self._build(entry, "x64", name)
            if x_img is None:
                self.assertIn("x64", x_err,
                              "%s: x64 فشل من غير رسالة x64 (كراش؟):\n%s"
                              % (name, x_err[:600]))
                refused.append(name)
                continue
            try:
                arm_out = self._run(arm_img)
                x_out = self._run(x_img)
            except OSError:
                self.skipTest("الجهاز ده مش بيشغّل الصور")
            if x_out == arm_out:
                agreed.append(name)
            else:
                differed.append("%s (x64=%r arm64=%r)" % (name, x_out, arm_out))

        self.assertEqual(differed, [],
                         "برامج بتتصرّف غلط على x64:\n" + "\n".join(differed))
        self.assertGreaterEqual(
            len(agreed), AGREED_AT_LEAST,
            "التغطية نزلت: %d اتفقوا، والحد الأدنى %d. لو ده مقصود، نزّل "
            "AGREED_AT_LEAST بسبب مكتوب. (اترفض %d)"
            % (len(agreed), AGREED_AT_LEAST, len(refused)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
