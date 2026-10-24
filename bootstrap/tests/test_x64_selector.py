"""The x64 instruction selector's first slice, compiled by the compiler and run.

M8 step 3 ports the emission helpers to x64 one reachable set at a time, guided
by the loud refusals the ``--هدف x64`` seam raises.  This is the first slice: a
function that returns an exit code -- prologue, epilogue, a stack slot stored and
loaded, an integer constant, and the branch to the return label.

``test_x64_runtime`` proved a hand-linked program runs.  This proves the layer
above it: the **compiler itself**, driven with ``--هدف x64``, lowers a عين
function through the IR and the selector into x64 that runs and exits with the
value the function returned.

Two things are asserted, because a backend has to be right in both directions:

* a program the slice covers **runs and exits with the right code**, and the
  x64 and arm64 builds of it agree -- the same agree/differ discipline the IR
  corpus uses, now across targets;
* a program the slice does not cover yet (one that saturates at 64 bits) **fails
  to compile**, loudly, rather than emitting an image with arm64 bytes inside
  it.  The whole seam exists so that the gap is a refusal, never a wrong image.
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

COMPILER = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0


class X64Selector(unittest.TestCase):
    """The compiler, targeting x64, on the first slice of the selector."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _compiler: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(COMPILER):
            raise unittest.SkipTest("مفيش %s" % COMPILER)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-sel-",
                                               ignore_cleanup_errors=True)
        compiler = os.path.join(cls._tmp.name, "عين.exe")
        ok, text = stage0_build(COMPILER, compiler)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._compiler = compiler

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    # -- helpers ----------------------------------------------------------- #

    def _compile(self, source: str, target: str, name: str, *extra: str):
        """Compile ``source`` for ``target``; return (returncode, image|None, stderr)."""
        assert self._compiler and self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        out = os.path.join(self._tmp.name, "%s.%s.exe" % (name, target))
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run(
            [self._compiler, "ابني", src, "--مكتبة", LIBRARY,
             "--هدف", target, "--ناتج", out, *extra],
            capture_output=True, timeout=BUILD_TIMEOUT)
        image = out if os.path.exists(out) else None
        return done.returncode, image, done.stderr.decode("utf-8", "replace")

    def _run(self, image: str) -> int:
        try:
            done = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)
        except OSError as failure:  # cannot launch (not: launched and wrong)
            self.skipTest("الجهاز ده مش بيشغّل صور المعمارية دي: %s" % failure)
        self.assertEqual(done.stdout, b"", "طبع حاجة مش متوقّعة: %r" % done.stdout)
        return done.returncode

    # -- the slice runs, and both targets agree ---------------------------- #

    def test_return_code_runs_on_x64_and_agrees_with_arm64(self) -> None:
        for value in (0, 1, 42, 200):
            with self.subTest(value=value):
                source = "دالة ابدأ(): ص٣٢ {\n    رجّع %d\n}\n" % value
                rc_x, img_x, err_x = self._compile(source, "x64", "ret%d" % value)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                self.assertIsNotNone(img_x, "x64 مكتبش صورة")
                assert img_x

                rc_a, img_a, err_a = self._compile(source, "arm64", "ret%d" % value)
                self.assertEqual(rc_a, 0, "arm64 ما ترجمش: %s" % err_a)
                assert img_a

                got_x = self._run(img_x)
                got_a = self._run(img_a)
                self.assertEqual(got_x, value, "x64 خرج بكود غلط")
                self.assertEqual(got_a, got_x, "الهدفين اختلفوا في كود الخروج")

    def test_integer_expressions_run_on_x64_and_agree_with_arm64(self) -> None:
        """Non-trapping integer arithmetic, bitwise and comparisons.

        Each expression is returned as ``ص٣٢`` (comparisons cast to it), built
        for both targets, run, and the exit codes must match each other and the
        value computed on the host here.
        """
        cases = [
            ("٤ + ٣", 7),
            ("١٠ - ٧", 3),
            ("٦ * ٧", 42),
            ("(١٢٣ - ١٠٠) * ٢", 46),
            ("١٥ & ٩", 9),
            ("١٢ | ٣", 15),
            ("٦ ^ ٥", 3),
            ("(٥ == ٥) زي ص٣٢", 1),
            ("(٧ < ٣) زي ص٣٢", 0),
            ("(١٠٠ > ٩٩) زي ص٣٢", 1),
            ("(٨ >= ٨) زي ص٣٢", 1),
        ]
        for i, (expr, want) in enumerate(cases):
            with self.subTest(expr=expr):
                source = "دالة ابدأ(): ص٣٢ {\n    رجّع %s\n}\n" % expr
                rc_x, img_x, err_x = self._compile(source, "x64", "expr%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش «%s»: %s" % (expr, err_x))
                assert img_x
                rc_a, img_a, err_a = self._compile(source, "arm64", "expr%d" % i)
                self.assertEqual(rc_a, 0, "arm64 ما ترجمش «%s»: %s" % (expr, err_a))
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want, "x64: «%s» طلّع %d" % (expr, got_x))
                self.assertEqual(got_a, got_x, "الهدفين اختلفوا على «%s»" % expr)

    def test_control_flow_runs_on_x64_and_agrees_with_arm64(self) -> None:
        """``لو``/``والا`` and a ``طول ما`` loop with mutable locals.

        These exercise the conditional branches (``test``/``jz``/``jnz``), the
        stack slots a local lives in, and assignment back into one.
        """
        cases = [
            ("لو ٥ > ٣ { رجّع ١ }\n    رجّع ٠", 1),
            ("لو ٢ > ٩ { رجّع ٧ } والا { رجّع ٣ }", 3),
            # 0+1+...+9 = 45, with wrapping adds so no overflow trap is needed yet
            ("حط مجموع: ص٣٢ = ٠\n    حط ي: ص٣٢ = ٠\n"
             "    طول ما ي < ١٠ {\n        مجموع = مجموع +% ي\n"
             "        ي = ي +% ١\n    }\n    رجّع مجموع", 45),
        ]
        for i, (body, want) in enumerate(cases):
            with self.subTest(case=i):
                source = "دالة ابدأ(): ص٣٢ {\n    %s\n}\n" % body
                rc_x, img_x, err_x = self._compile(source, "x64", "flow%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                assert img_x
                rc_a, img_a, err_a = self._compile(source, "arm64", "flow%d" % i)
                self.assertEqual(rc_a, 0, "arm64 ما ترجمش: %s" % err_a)
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want, "x64 طلّع %d" % got_x)
                self.assertEqual(got_a, got_x, "الهدفين اختلفوا")

    def test_checked_arithmetic_on_variables_agrees(self) -> None:
        """``+``/``-``/``*`` on variables carry overflow traps; both build and agree."""
        cases = [
            ("حط أ: ص٣٢ = ٦\n    حط ب: ص٣٢ = ٧\n    رجّع أ * ب", 42),
            ("حط أ: ص٣٢ = ٢٠\n    حط ب: ص٣٢ = ٥\n    رجّع أ + ب", 25),
            ("حط أ: ص٣٢ = ١٠٠\n    حط ب: ص٣٢ = ٥٨\n    رجّع أ - ب", 42),
            # a checked multiply run in a loop: 1 -> 32
            ("حط س: ص٣٢ = ١\n    حط ي: ص٣٢ = ٠\n"
             "    طول ما ي < ٥ {\n        س = س * ٢\n        ي = ي + ١\n    }\n"
             "    رجّع س", 32),
        ]
        for i, (body, want) in enumerate(cases):
            with self.subTest(case=i):
                source = "دالة ابدأ(): ص٣٢ {\n    %s\n}\n" % body
                rc_x, img_x, err_x = self._compile(source, "x64", "chk%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                assert img_x
                rc_a, img_a, _ = self._compile(source, "arm64", "chk%d" % i)
                self.assertEqual(rc_a, 0)
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want)
                self.assertEqual(got_a, got_x)

    def test_overflow_traps_with_exit_code_three_on_both_targets(self) -> None:
        """An overflow must call ``__ain_trap`` and exit 3, on x64 and arm64 alike.

        This exercises the whole call path on x64 -- the 32-byte shadow space in
        the frame, the 16-byte alignment at the call, and ``__ain_trap`` itself.
        (arm64's trap also prints a message to stderr; the x64 print path is not
        ported yet, so only the exit code is compared, which is the trap's
        documented contract.)
        """
        overflow = ("دالة ابدأ(): ص٣٢ {\n    حط أ: ص٣٢ = ٢٠٠٠٠٠٠٠٠٠\n"
                    "    حط ب: ص٣٢ = ٢\n    رجّع أ * ب\n}\n")
        for target in ("x64", "arm64"):
            with self.subTest(target=target):
                rc, image, err = self._compile(overflow, target, "ovf")
                self.assertEqual(rc, 0, "ما ترجمش: %s" % err)
                assert image
                try:
                    done = subprocess.run([image], capture_output=True,
                                          timeout=RUN_TIMEOUT)
                except OSError as failure:
                    self.skipTest("مش بيشغّل صور %s: %s" % (target, failure))
                self.assertEqual(done.returncode, 3,
                                 "الفيضان المفروض يفخّ ويخرج ٣ (%s)" % target)

    def test_function_calls_run_on_x64_and_agree_with_arm64(self) -> None:
        """Scalar function calls: register args, stack args, and recursion.

        Exercises the Windows-x64 call convention -- the four register args in
        ``rcx rdx r8 r9``, further args on the stack above the 32-byte shadow
        space, incoming parameters spilled to slots, and a scalar return in
        ``rax``. ``مضروب`` recurses, so it both stores incoming params and makes
        outgoing calls inside one frame.
        """
        programs = [
            ("دالة جمع(أ: ص٣٢، ب: ص٣٢): ص٣٢ {\n    رجّع أ + ب\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    رجّع جمع(٤٠، ٢)\n}\n", 42),
            ("دالة مضروب(ن: ص٣٢): ص٣٢ {\n    لو ن <= ١ { رجّع ١ }\n"
             "    رجّع ن *% مضروب(ن -% ١)\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    رجّع مضروب(٥)\n}\n", 120),
            # seven args: positions 4,5,6 land on the stack above shadow space
            ("دالة سباعي(أ: ص٦٤، ب: ص٦٤، ج: ص٦٤، د: ص٦٤، ن: ص٦٤، م: ص٦٤، ك: ص٦٤): ص٣٢ {\n"
             "    رجّع (أ +% ب +% ج +% د +% ن +% م +% ك) زي ص٣٢\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    رجّع سباعي(١، ٢، ٣، ٤، ٥، ٦، ٧)\n}\n", 28),
        ]
        for i, (source, want) in enumerate(programs):
            with self.subTest(case=i):
                rc_x, img_x, err_x = self._compile(source, "x64", "call%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                assert img_x
                rc_a, img_a, _ = self._compile(source, "arm64", "call%d" % i)
                self.assertEqual(rc_a, 0)
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want)
                self.assertEqual(got_a, got_x)

    def test_printing_runs_on_x64_and_matches_arm64_byte_for_byte(self) -> None:
        """``اطبع`` of string literals: the bytes on stdout must match arm64.

        This drives the whole output path on x64 -- the string in ``.rdata``,
        its RIP-relative address, and ``__ain_write`` called with the stream,
        pointer and length in ``rcx``/``rdx``/``r8``.  A pipe takes the raw
        ``WriteFile`` branch, so the bytes are exact UTF-8 on both targets.
        """
        # ‏اطبع appends its own newline, so the literals carry none.
        source = ('دالة ابدأ() {\n'
                  '    اطبع("أهلا يا دنيا من x64")\n'
                  '    اطبع("سطر تاني")\n'
                  '}\n')
        expected = "أهلا يا دنيا من x64\nسطر تاني\n".encode("utf-8")
        rc_x, img_x, err_x = self._compile(source, "x64", "hello")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "hello")
        self.assertEqual(rc_a, 0)
        assert img_a
        try:
            out_x = subprocess.run([img_x], capture_output=True, timeout=RUN_TIMEOUT)
            out_a = subprocess.run([img_a], capture_output=True, timeout=RUN_TIMEOUT)
        except OSError as failure:
            self.skipTest("مش بيشغّل الصور: %s" % failure)
        self.assertEqual(out_x.returncode, 0, "x64 خرج بكود غلط")
        self.assertEqual(out_x.stdout, expected, "x64 طبع بايتات مختلفة")
        self.assertEqual(out_x.stdout, out_a.stdout, "الهدفين طبعوا مختلف")

    def test_array_indexing_runs_on_x64_and_agrees(self) -> None:
        """A fixed array written and read by index, in a loop.

        Exercises ``عنوان_مقيس`` (``lea`` with a scaled index) and ``افحص_حد``
        (the unsigned bounds check that traps and, when in range, leaves the
        index alone) on x64.
        """
        source = ("دالة ابدأ(): ص٣٢ {\n"
                  "    حط أ: [5]ص٣٢ = [2، 4، 6، 8، 10]\n"
                  "    أ[2] = 30\n"
                  "    رجّع أ[0] +% أ[1] +% أ[2] +% أ[3] +% أ[4]\n}\n")
        rc_x, img_x, err_x = self._compile(source, "x64", "arr")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "arr")
        self.assertEqual(rc_a, 0)
        assert img_a
        got_x, got_a = self._run(img_x), self._run(img_a)
        self.assertEqual(got_x, 54)
        self.assertEqual(got_a, got_x)

    def test_small_structs_and_globals_run_on_x64_and_agree(self) -> None:
        """A small struct built and read, and a global variable read/written.

        The struct exercises zeroing (``ع_صفّر``) and the small inline copy in
        ``خزّن_عنصر``/``حمّل_عنصر``; the global exercises ``عنوان_رمز`` (its
        RIP-relative address), both under the register-range guard.
        """
        programs = [
            ("نوع نقطة {\n    س: ص٣٢\n    ص: ص٣٢\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    حط ن = نقطة { س: ١٥, ص: ٢٧ }\n"
             "    رجّع ن.س + ن.ص\n}\n", 42),
            ("عام حط ج: ص٣٢ = ٣٠\n"
             "دالة ابدأ(): ص٣٢ {\n    ج = ج + ١٢\n    رجّع ج\n}\n", 42),
        ]
        for i, (source, want) in enumerate(programs):
            with self.subTest(case=i):
                rc_x, img_x, err_x = self._compile(source, "x64", "agg%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                assert img_x
                rc_a, img_a, _ = self._compile(source, "arm64", "agg%d" % i)
                self.assertEqual(rc_a, 0)
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want)
                self.assertEqual(got_a, got_x)

    def test_integer_interpolation_matches_arm64_byte_for_byte(self) -> None:
        """``اطبع("…{ن}…")`` for integers — decimal, negative, and hex.

        Drives ``__ain_fmt_int`` in the x64 runtime (digit extraction, sign,
        the hex-uppercase letters) and the Windows-x64 five-argument call
        ``زوج_قيمة_٦٤`` makes into it. The stdout bytes must match arm64.
        """
        source = ('دالة ابدأ() {\n'
                  '    حط ن: ص٣٢ = ٤٢\n'
                  '    اطبع("القيمة {ن}")\n'
                  '    اطبع("والسالب {٠ -% ٧}")\n'
                  '    اطبع("والستّاشري {255:x}")\n'
                  '}\n')
        expected = "القيمة 42\nوالسالب -7\nوالستّاشري ff\n".encode("utf-8")
        rc_x, img_x, err_x = self._compile(source, "x64", "interp")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "interp")
        self.assertEqual(rc_a, 0)
        assert img_a
        try:
            out_x = subprocess.run([img_x], capture_output=True, timeout=RUN_TIMEOUT)
            out_a = subprocess.run([img_a], capture_output=True, timeout=RUN_TIMEOUT)
        except OSError as failure:
            self.skipTest("مش بيشغّل الصور: %s" % failure)
        self.assertEqual(out_x.returncode, 0)
        self.assertEqual(out_x.stdout, expected, "x64 نسّق غلط")
        self.assertEqual(out_x.stdout, out_a.stdout, "الهدفين اختلفوا")

    def test_small_struct_passed_and_returned_by_value(self) -> None:
        """An 8-byte struct returned from one call and passed into another.

        Exercises the Windows-x64 rule that a 1/2/4/8-byte aggregate travels *by
        value* in a register: ``استلم_النتيجة_٦٤`` re-homes the returned bytes to a
        slot, ``حط_الرجوع_٦٤`` loads them into ``rax``, and ``حمّل_الوسايط_٦٤``
        dereferences the staged address to pass the value.
        """
        source = ("نوع زوج {\n    أ: ص٣٢\n    ب: ص٣٢\n}\n"
                  "دالة اعمل(س: ص٣٢، ص: ص٣٢): زوج {\n    رجّع زوج { أ: س، ب: ص }\n}\n"
                  "دالة جمع(ز: زوج): ص٣٢ {\n    رجّع ز.أ +% ز.ب\n}\n"
                  "دالة ابدأ(): ص٣٢ {\n    حط ز = اعمل(١٥، ٢٧)\n    رجّع جمع(ز)\n}\n")
        rc_x, img_x, err_x = self._compile(source, "x64", "sbv")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "sbv")
        self.assertEqual(rc_a, 0)
        assert img_a
        got_x, got_a = self._run(img_x), self._run(img_a)
        self.assertEqual(got_x, 42)
        self.assertEqual(got_a, got_x)

    def test_large_struct_argument_passed_by_address(self) -> None:
        """A 12-byte struct argument — Windows-x64 passes it by a caller copy.

        The struct is not 1/2/4/8 bytes, so ``حمّل_الوسايط_٦٤`` makes a copy in the
        caller frame and passes its address, and ``خزّن_المعاملات_٦٤`` copies from
        that pointer into the parameter slot.
        """
        source = ("نوع ثلاثي {\n    أ: ص٣٢\n    ب: ص٣٢\n    ج: ص٣٢\n}\n"
                  "دالة مجموع(ت: ثلاثي): ص٣٢ {\n    رجّع ت.أ +% ت.ب +% ت.ج\n}\n"
                  "دالة ابدأ(): ص٣٢ {\n    حط ت = ثلاثي { أ: ١٠، ب: ١٥، ج: ١٧ }\n"
                  "    رجّع مجموع(ت)\n}\n")
        rc_x, img_x, err_x = self._compile(source, "x64", "bigarg")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "bigarg")
        self.assertEqual(rc_a, 0)
        assert img_a
        got_x, got_a = self._run(img_x), self._run(img_a)
        self.assertEqual(got_x, 42)
        self.assertEqual(got_a, got_x)

    def test_large_struct_returned_indirectly(self) -> None:
        """A 12-byte struct returned — Windows-x64's hidden first argument.

        The caller reserves a buffer and passes its address in ``rcx``, which
        shifts every real argument one position along (``ir2`` has three, so
        they land in rdx/r8/r9); the callee copies its result into that buffer
        and hands the pointer back in ``rax``. The same struct is then passed
        by address into a second call, so both aggregate mechanisms compose.
        Distinct from arm64, whose buffer travels in ``x8`` and shifts nothing.
        """
        programs = [
            ("نوع ثلاثي {\n    أ: ص٣٢\n    ب: ص٣٢\n    ج: ص٣٢\n}\n"
             "دالة اعمل(س: ص٣٢): ثلاثي {\n"
             "    رجّع ثلاثي { أ: س، ب: س *% ٢، ج: س *% ٣ }\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    حط ت = اعمل(٧)\n"
             "    رجّع ت.أ +% ت.ب +% ت.ج\n}\n", 42),
            ("نوع ثلاثي {\n    أ: ص٣٢\n    ب: ص٣٢\n    ج: ص٣٢\n}\n"
             "دالة اعمل(س: ص٣٢، ص: ص٣٢، ع: ص٣٢): ثلاثي {\n"
             "    رجّع ثلاثي { أ: س، ب: ص، ج: ع }\n}\n"
             "دالة مجموع(ت: ثلاثي): ص٣٢ {\n    رجّع ت.أ +% ت.ب +% ت.ج\n}\n"
             "دالة ابدأ(): ص٣٢ {\n    رجّع مجموع(اعمل(١٠، ١٥، ١٧))\n}\n", 42),
        ]
        for i, (source, want) in enumerate(programs):
            with self.subTest(case=i):
                rc_x, img_x, err_x = self._compile(source, "x64", "iret%d" % i)
                self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
                assert img_x
                rc_a, img_a, _ = self._compile(source, "arm64", "iret%d" % i)
                self.assertEqual(rc_a, 0)
                assert img_a
                got_x, got_a = self._run(img_x), self._run(img_a)
                self.assertEqual(got_x, want)
                self.assertEqual(got_a, got_x)

    def test_unary_operators_match_arm64(self) -> None:
        """``مش`` (logical not), ``~`` (bit invert) and unary ``-`` in a print.

        These flow through the tree emitter interpolation drives, and through the
        IR selector for plain statements; both call the shared ``أحادي_٦٤``.
        """
        source = ('دالة ابدأ() {\n    حط س = ٥\n    حط ص = ٧\n'
                  '    اطبع("{مش س == ص} {~س} {-س} {س < ص} {مش (س > ص)}")\n}\n')
        expected = "صح -6 -5 صح صح\n".encode("utf-8")
        rc_x, img_x, err_x = self._compile(source, "x64", "unary")
        self.assertEqual(rc_x, 0, "x64 ما ترجمش: %s" % err_x)
        assert img_x
        rc_a, img_a, _ = self._compile(source, "arm64", "unary")
        self.assertEqual(rc_a, 0)
        assert img_a
        try:
            out_x = subprocess.run([img_x], capture_output=True, timeout=RUN_TIMEOUT)
            out_a = subprocess.run([img_a], capture_output=True, timeout=RUN_TIMEOUT)
        except OSError as failure:
            self.skipTest("مش بيشغّل الصور: %s" % failure)
        self.assertEqual(out_x.stdout, expected, "x64 نتيجة أحادية غلط: %r" % out_x.stdout)
        self.assertEqual(out_x.stdout, out_a.stdout, "الهدفين اختلفوا")

    def test_the_x64_image_is_amd64(self) -> None:
        import pe_inspect

        rc, image, err = self._compile(
            "دالة ابدأ(): ص٣٢ {\n    رجّع ٥\n}\n", "x64", "amd64check")
        self.assertEqual(rc, 0, err)
        assert image
        with open(image, "rb") as handle:
            self.assertEqual(pe_inspect.parse_pe(handle.read()).machine_name, "AMD64")

    # -- the last construct on the refusal list is ported ------------------ #

    def test_saturating_at_64_bits_is_ported_and_agrees_with_arm64(self) -> None:
        """التشبّع على ٦٤ بت كان آخر حاجة في قايمة الرفض (والاختبار ده كان «لازم يرفض»)؛ الخلفية
        x64 كملت، فالاختبار بقى بيقارن الناتج: الجمع العادي، والتشبّع فوق وتحت، على الهدفين."""
        source = ("دالة ابدأ(): ص٣٢ {\n"
                  "    حط أ: ص٦٤ = ٧\n    حط ب: ص٦٤ = ٥\n"
                  "    حط كبير: ص٦٤ = ٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٠\n    حط صغير: ص٦٤ = -كبير\n"
                  "    حط ن: ص٣٢ = (أ +| ب) زي ص٣٢\n"
                  "    لو كبير +| ١٠ == ٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٧ { ن += ١٠ }\n"
                  "    لو صغير -| ١٠ == -٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٧ - ١ { ن += ٢٠ }\n"
                  "    رجّع ن\n}\n")
        codes = []
        for target in ("x64", "arm64"):
            rc, image, err = self._compile(source, target, "satwide")
            self.assertEqual(rc, 0, err)
            assert image
            codes.append(self._run(image))
        self.assertEqual(codes, [42, 42])

    # -- callee-saved registers ----------------------------------------- #

    def test_string_equality_leaves_callee_saved_registers_alone(self) -> None:
        """«==» على النصوص في الطريق القديم كانت بتقرا الطول التاني في ``r12`` — محفوظ عند المنادى على ويندوز
        وSysV. دالة ‎-O1 شايلة جدول صفة فيه عبر النداء لقته اتغيّر (ط-٨ بتاع «عسقل»: حَكَم الخدمة وقع على لينكس
        x64). البرنامجين نفس الكود إلا المقارنة، فالمقارنة ما تزوّدش ولا ذكر لـ``r12``–``r15`` أو ``rbx``."""
        import re
        import shutil

        objdump = shutil.which("llvm-objdump")
        if objdump is None:
            self.skipTest("مفيش llvm-objdump")
        body = ("دالة ف(أ: نص، ب: نص): منطقي = %s\n"
                "دالة ابدأ(): ص٣٢ {\n    خلي س = \"سلام\"\n    لو ف(س، \"سلام\") { رجّع ١ }\n    رجّع ٠\n}\n")
        counts = []
        for name, expression in (("بمقارنة", "أ == ب"), ("من_غير", "أ.طول == ب.طول")):
            rc, image, err = self._compile(body % expression, "x64", "محفوظ_" + name)
            self.assertEqual(rc, 0, err)
            assert image
            text = subprocess.run([objdump, "-d", "--no-show-raw-insn", image],
                                  capture_output=True, text=True, timeout=RUN_TIMEOUT).stdout
            counts.append(len(re.findall(r"%(?:r1[2-5]|rbx)\b", text)))
        self.assertEqual(counts[0], counts[1], "«==» على النصوص بتلمس رجيستر محفوظ عند المنادى")

    def test_o1_folds_constants_into_instructions(self) -> None:
        """‎-O1 على x64 بيحط الثابت جوّه التعليمة (`imul r, r, imm` و`add/and/cmp r, imm` و`shl r, imm`) بدل ما ياخد
        رجيستر — من غيره كل ثابت كان رجيستر وهمي بيتركن ويتقري من المكدس جوّه اللفّة (ط-١٤ بتاع «ترمس»)."""
        import re
        import shutil

        objdump = shutil.which("llvm-objdump")
        if objdump is None:
            self.skipTest("مفيش llvm-objdump")
        source = ("دالة ف(أ: ص٦٤): ص٦٤ = ((أ *% ١٠٠٣) +% ٧٧) & ٤٠٩٥\n"
                  "دالة ابدأ(): ص٣٢ {\n    حط ه: دالة(ص٦٤): ص٦٤ = ف\n    رجّع (ه(٥) & ١٢٧) زي ص٣٢\n}\n")
        rc, image, err = self._compile(source, "x64", "طي_الثوابت", "-O1")
        self.assertEqual(rc, 0, err)
        assert image
        text = subprocess.run([objdump, "-d", "--no-show-raw-insn", image],
                              capture_output=True, text=True, timeout=RUN_TIMEOUT).stdout
        self.assertRegex(text, r"imul\w*\s+\$0x3eb,", "الضرب في ثابت ما اتطواش")
        self.assertRegex(text, r"and\w*\s+\$0xfff,", "«و» بثابت ما اتطواش")

    def test_o1_keeps_asm_blocks_and_element_addresses(self) -> None:
        """ط-١٧ («ترمس»): دالة فيها `@تجميع` بكلمات خام أو `&س[i] زي مقاس` بتفضل على مسار ‎-O1 (كانت بترجع كلها
        للقديم: «عملية داخلية» و«تحويل مش متغطّى») — على x64 وarm64."""
        path = os.path.join(PROJECT, "مترجم", "اختبارات", "هدف", "53_تجميع_بالمحسّن.عين")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        for target in ("لينكس-x64", "لينكس-arm64"):
            with self.subTest(target=target):
                rc, image, err = self._compile(source, target, "تجميع_بالمحسّن", "-O1", "--اطبع_التحسين")
                self.assertEqual(rc, 0, err)
                self.assertIn("و0 رجعت للقديم", err, err[-2000:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
