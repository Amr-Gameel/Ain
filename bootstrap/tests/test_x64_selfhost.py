"""The compiler through its own x64 backend: built for x64, and it builds the same compiler.

``test_x64_corpus`` proves the x64 backend on the golden programs.  The
compiler is a different order of workload -- 170,000 lines of IR, every
construct the language has, deep recursion -- and for a long time it did not
even *build* for x64: the tree-path emitters that some builtins still
delegate to had arm64-only corners (``@فسّر`` between a float and its bits,
bounds checks inside ``أكيد``'s argument) that no corpus program reached.

So the check here is the strongest one available on this machine: the
x64-built compiler (run under Windows' x86-64 emulation) builds the compiler
**for arm64**, and the image must be **byte-identical** to the one the arm64
compiler builds from the same source at the same paths.  Every function of
the compiler ran through x64 code to produce it; one wrong instruction
anywhere that touched the output shows up as a differing byte.
"""

from __future__ import annotations

import filecmp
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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
TIMEOUT = 1200.0


@unittest.skipUnless(sys.platform == "win32", "بيشغّل صور ويندوز x64")
class X64SelfHost(unittest.TestCase):
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-selfhost-", ignore_cleanup_errors=True)
        cls.native = os.path.join(cls._tmp.name, "عين_arm64.exe")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _build(self, compiler: str, target: str, out: str) -> None:
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([compiler, "ابني", ENTRY, "--مكتبة", LIBRARY, "--هدف", target,
                               "--ناتج", out], capture_output=True, timeout=TIMEOUT)
        self.assertTrue(os.path.exists(out), done.stderr.decode("utf-8", "replace")[-3000:])

    def test_the_x64_compiler_builds_the_same_arm64_compiler(self) -> None:
        d = self._tmp.name
        x64_compiler = os.path.join(d, "عين_x64.exe")
        self._build(self.native, "x64", x64_compiler)
        by_x64 = os.path.join(d, "من_x64.exe")
        by_arm64 = os.path.join(d, "من_arm64.exe")
        self._build(x64_compiler, "arm64", by_x64)
        self._build(self.native, "arm64", by_arm64)
        self.assertTrue(filecmp.cmp(by_x64, by_arm64, shallow=False),
                        "المترجم المبني بـx64 طلّع مترجم arm64 مختلف")


if __name__ == "__main__":
    unittest.main(verbosity=2)
