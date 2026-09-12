"""Win64 stack alignment across the whole golden corpus, checked statically.

``test_x64_corpus.py`` runs every program under Windows' x86-64 *emulation*, and
emulation does not enforce the Win64 rule that ``rsp`` is 16-byte aligned at
every ``call``.  Real silicon does.  So a misaligned call scores as *agreement*
there -- and on 2026-09-12 seven ``38_trap_*`` programs did exactly that: exit 3
emulated, ``0xC0000005`` inside ``KERNELBASE`` on an i7, with the gate green.

This test closes that blind spot without needing x64 hardware.  Every program
is built for x64 and handed to ``x64_stack.analyse``, which walks the code that
control flow actually reaches and checks ``rsp mod 16`` at every ``call``,
``ret`` and tail ``jmp`` into an import.  See that module for the model.

Three assertions keep it honest:

* **zero violations** -- the property itself;
* **zero gaps** -- the analysis met no ``rsp`` write it could not model.  A
  checker that silently stops looking at code it does not understand is how a
  green suite hides a bug;
* **it can fail** -- the exact bug is reintroduced into a built image by
  NOP-ing ``__ain_panic``'s frame release, and the analysis must report it.
  Without that, "zero violations" might only mean the walk never reached the
  interesting code.

capstone is installed under ``py -3.14`` only -- run the gate the documented way.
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

try:
    import capstone  # noqa: F401
    import x64_stack
except ImportError:  # pragma: no cover - environment-dependent
    x64_stack = None

from test_spec_samples import stage0_build  # noqa: E402
# نفس تعداد المدوّنة بالظبط، عشان الاختبارين ما يتفرقوش في البرامج اللي بيبصوا عليها.
from test_c_corpus import LIBRARY, golden  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
BUILD_TIMEOUT = 600.0

#: A walk that checked fewer calls than this across the corpus did not really
#: look.  The first run measured 3832.
MIN_CALLS = 2000

#: ``__ain_panic``'s tail: ``mov ecx, 3 ; add rsp, 0x38 ; jmp __ain_exit``.
#: The middle instruction is the fix; removing it is the bug.
PANIC_TAIL = bytes.fromhex("b903000000" "4883c438" "e9")
PANIC_RELEASE = slice(5, 9)


@unittest.skipIf(x64_stack is None, "capstone مش موجود — شغّل البوابة بـ py -3.14")
class X64StackAlignment(unittest.TestCase):
    _tmp = None
    _images: "dict[str, str]" = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-stack-",
                                               ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        cls._images = {}
        for name, entry in golden():
            out = os.path.join(cls._tmp.name, name + ".exe")
            subprocess.run([exe, "ابني", entry, "--مكتبة", LIBRARY,
                            "--هدف", "x64", "--رموز", "--ناتج", out],
                           capture_output=True, timeout=BUILD_TIMEOUT)
            if os.path.exists(out):
                cls._images[name] = out

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_every_call_in_the_corpus_is_aligned(self) -> None:
        self.assertGreater(len(self._images), 50, "المدوّنة ما اتبنتش على x64")
        calls = 0
        violations, gaps = [], []
        for name, path in sorted(self._images.items()):
            with open(path, "rb") as handle:
                result = x64_stack.analyse(handle.read())
            calls += result.calls_checked
            violations += ["%s: %s" % (name, f.render()) for f in result.violations]
            gaps += ["%s: %s" % (name, f.render()) for f in result.gaps]
        self.assertEqual(gaps, [], "التحليل قابل كتابة في rsp مش فاهمها — "
                                   "يعني بطّل يبص، مش إن الكود سليم")
        self.assertEqual(violations, [], "نداء على مكدس مش متحاذي ١٦ — "
                                         "بيعدّي بالمحاكاة وبيقع على الحديد")
        self.assertGreaterEqual(calls, MIN_CALLS, "المشي ما وصلش لكود كفاية")

    def test_the_check_catches_the_bug_it_was_written_for(self) -> None:
        path = self._images.get("38_trap_add")
        self.assertIsNotNone(path, "38_trap_add ما اتبناش على x64")
        with open(path, "rb") as handle:
            data = bytearray(handle.read())

        clean = x64_stack.analyse(bytes(data))
        self.assertEqual(clean.violations, [])

        at = data.find(PANIC_TAIL)
        self.assertNotEqual(at, -1, "ذيل __ain_panic اتغيّر شكله — حدّث PANIC_TAIL")
        self.assertEqual(data.find(PANIC_TAIL, at + 1), -1,
                         "ذيل __ain_panic ظهر أكتر من مرة — الطفرة مش محددة")
        start = at + PANIC_RELEASE.start
        data[start:at + PANIC_RELEASE.stop] = b"\x90" * 4  # add rsp,0x38 -> nops

        broken = x64_stack.analyse(bytes(data))
        self.assertTrue(broken.violations,
                        "شلنا استرجاع الإطار والتحليل ما شافش حاجة — الاختبار مش بيقدر يفشل")
        self.assertTrue(any(f.instruction.startswith("call") for f in broken.violations),
                        "الطفرة لازم تظهر عند نداء: %r" % broken.violations)


if __name__ == "__main__":
    unittest.main(verbosity=2)
