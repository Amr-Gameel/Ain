"""The compiler through its own C backend: emitted, compiled by clang, identical.

This is M9's portable bootstrap route, proven rather than planned.  On a new
host the roadmap says ``cc عين.c -o عين`` -- where ``عين.c`` is the C backend's
output for the *whole compiler*.  That only means something if the compiler
built that way is the same compiler.  So this test checks the strongest form:

* the native compiler emits itself as C with **no refusal at all**;
* clang ``-O2`` compiles that C into a working compiler;
* that compiler builds the compiler for arm64 **byte-identical** to the native
  build -- the whole lexer/parser/checker/IR/codegen/PE path ran through C;
* it re-emits the compiler as C **byte-identical** to the C it was built from
  (a fixed point through C);
* and it agrees byte-for-byte with the native compiler on corpus programs for
  all three targets.

Why ``-O2`` and not ``-O0``
---------------------------
Measured on this host: clang ``-O0`` 10s + self-build 71s; ``-O1`` 70s + 8s;
``-O2`` 89s + **2s**.  The costs are close, and ``-O2`` checks more: an
optimiser exploits undefined behaviour, so identical output under ``-O2`` is
evidence the emitted C has none that matters.  (And the C-built compiler at
``-O2`` builds the compiler six times faster than the native one, which has no
optimiser yet -- M10.)

What getting here took, each found only by trying
--------------------------------------------------
The corpus agreed long before the compiler fitted through C, and each of these
hid in code the corpus never exercised: ``اتأكد``'s condition was not in the IR
(99 sites); ``@مش_مهيأ`` reached the backend as an intrinsic folded to a
constant (15); operand evaluation order was unspecified C (every
``f(ده.التالي()، ده.التالي())``); writes through a *loaded* pointer passed the
address without a cast (6 clang errors in 171,877 lines); and frames over a page
needed ``__chkstk``, which ``-nostdlib`` does not provide.
"""

from __future__ import annotations

import filecmp
import os
import shutil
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
from test_c_corpus import LIBRARY, golden  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
TIMEOUT = 1200.0

#: The compiler recurses deeply; 64 MiB committed up front (see STACK_COMMIT in
#: ``test_c_corpus.py`` for why it is committed rather than probed).
STACK = "/stack:67108864,67108864"

#: A handful across the features the compiler leans on -- not the whole corpus,
#: which ``test_c_corpus`` already covers through the native compiler.
PROGRAMS = ("03_int_arith", "16_structs", "21_results", "26_list",
            "33_sort_search", "43_floats", "49_intrinsics", "53_assert_lazy",
            "54_eval_order")


@unittest.skipIf(shutil.which("clang") is None, "مفيش clang — الإقلاع من C محتاجه")
@unittest.skipUnless(sys.platform == "win32", "بيربط لويندوز arm64 ويشغّل هنا — نظيره على ماك test_mac_selfhost")
class CSelfHost(unittest.TestCase):
    maxDiff = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-c-selfhost-",
                                               ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين_أصلي.exe")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

        cls.self_c = os.path.join(d, "عين.c")
        done = subprocess.run([cls.native, "ابني", ENTRY, "--مكتبة", LIBRARY,
                               "--هدف", "سي", "--ناتج", cls.self_c],
                              capture_output=True, timeout=TIMEOUT)
        cls.refusals = refusal_reasons(done.stderr.decode("utf-8", "replace"), "سي:", "سي")
        cls.c_built = os.path.join(d, "عين_من_سي.exe")
        cls.clang_log = ""
        if os.path.exists(cls.self_c):
            c = subprocess.run(
                ["clang", "-O2", "--target=aarch64-pc-windows-msvc", "-nostdlib",
                 "-fno-sanitize=undefined", "-mno-stack-arg-probe", "-fuse-ld=lld",
                 "-Wl,/entry:ain_entry", "-Wl,/subsystem:console",
                 "-Xlinker", STACK, cls.self_c, "-lkernel32", "-o", cls.c_built],
                capture_output=True, timeout=TIMEOUT)
            cls.clang_log = c.stderr.decode("utf-8", "replace")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _build(self, compiler: str, entry: str, target: str, out: str) -> "tuple[bool, bytes]":
        if os.path.exists(out):
            os.remove(out)
        r = subprocess.run([compiler, "ابني", entry, "--مكتبة", LIBRARY,
                            "--هدف", target, "--ناتج", out],
                           capture_output=True, timeout=TIMEOUT)
        return os.path.exists(out), r.stderr

    def test_1_the_compiler_emits_itself_as_c_without_refusal(self) -> None:
        self.assertEqual(self.refusals, [], "المترجم مش بيعدّي من خلفية سي كله")
        self.assertTrue(os.path.exists(self.self_c))

    def test_2_clang_compiles_it_into_a_working_compiler(self) -> None:
        self.assertTrue(os.path.exists(self.c_built),
                        "clang ما طلّعش مترجم:\n%s" % self.clang_log[-3000:])
        r = subprocess.run([self.c_built, "--مساعدة"], capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertIn("عين", r.stdout.decode("utf-8", "replace"))

    def test_3_it_builds_the_compiler_byte_identical_to_the_native_build(self) -> None:
        self.assertTrue(os.path.exists(self.c_built))
        d = self._tmp.name
        n_ok, n_err = self._build(self.native, ENTRY, "arm64", os.path.join(d, "ن.exe"))
        c_ok, c_err = self._build(self.c_built, ENTRY, "arm64", os.path.join(d, "س.exe"))
        self.assertTrue(n_ok, n_err[-2000:])
        self.assertTrue(c_ok, c_err[-2000:])
        self.assertTrue(filecmp.cmp(os.path.join(d, "ن.exe"), os.path.join(d, "س.exe"),
                                    shallow=False),
                        "المترجم المبني من C طلّع مترجم مختلف عن الأصلي")

    def test_4_it_re_emits_the_same_c_a_fixed_point_through_c(self) -> None:
        self.assertTrue(os.path.exists(self.c_built))
        again = os.path.join(self._tmp.name, "عين_تاني.c")
        ok, err = self._build(self.c_built, ENTRY, "سي", again)
        self.assertTrue(ok, err[-2000:])
        self.assertTrue(filecmp.cmp(self.self_c, again, shallow=False),
                        "المترجم المبني من C طلّع C مختلف عن اللي اتبنى منه")

    def test_5_it_agrees_with_the_native_compiler_on_programs(self) -> None:
        self.assertTrue(os.path.exists(self.c_built))
        entries = dict(golden())
        d = self._tmp.name
        mismatches = []
        for name in PROGRAMS:
            self.assertIn(name, entries, "البرنامج %s مش في المدوّنة" % name)
            for target in ("arm64", "x64", "سي"):
                on = os.path.join(d, "%s.%s.ن" % (name, target))
                oc = os.path.join(d, "%s.%s.س" % (name, target))
                n_ok, n_err = self._build(self.native, entries[name], target, on)
                c_ok, c_err = self._build(self.c_built, entries[name], target, oc)
                if n_ok != c_ok:
                    mismatches.append("%s/%s: واحد اتبنى والتاني لأ" % (name, target))
                elif n_ok and not filecmp.cmp(on, oc, shallow=False):
                    mismatches.append("%s/%s: الناتج مختلف" % (name, target))
                elif not n_ok and n_err != c_err:
                    mismatches.append("%s/%s: رسالة الرفض مختلفة" % (name, target))
        self.assertEqual(mismatches, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
