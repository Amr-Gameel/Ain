"""تنسيق الكسور: الاختبار الفارق مع بايثون.

Printing a double is the one place in the compiler where "looks right" is not
good enough: the shortest decimal that round-trips is a specific string, and a
formatter that is off by one in the last digit produces *plausible* output on
every value you happen to look at.  So this module does not check a handful of
numbers -- it checks a corpus, against an independent implementation:

* ``مترجم/اختبارات/كسور/فرق_الكسور.عين`` is built with **عين١** (itself built from
  source by stage 0) and run.  For each of tens of thousands of doubles it
  prints the raw bits and the formatted value: the shortest form and, for part
  of the corpus, ``.0 .1 .2 .3 .6 .17``.
* :mod:`floats_compare` reads that and asserts, for every line, that the
  shortest form equals Python's :func:`repr` (which *is* the shortest
  round-tripping representation), that each ``.n`` equals ``"%.nf"``, and that
  parsing the printed text back gives the identical bits.
* ``ع٣٢`` values are checked the same way; Python has no float32 ``repr``, so
  the reference is derived there from Python's own correctly rounded ``%.*e``.

The corpus is deliberately adversarial: every binary exponent with four
significands each, the first five hundred subnormals, six neighbours either
side of eleven well-known values (0.1, 0.5, 2.675, the largest double, the
smallest subnormal, …), and pseudo-random bit patterns both over the whole
range and concentrated where real programs live.  Passing ``كامل`` to the tool
multiplies the random part by ten; the numbers in ``مترجم/سجل-الكسور.md`` come
from that run.

``مترجم/اختبارات/كسور/80_تنسيق_كسور.عين`` is the small golden program that pins
the specification's own examples (§3's ``4277.57``, §7's ``6.40``, §18's
``1.414``) and the Arabic-digit flag.  It lives in its own directory, and
``كسور`` is in the ``SKIP_DIRS`` of the checker, types and diagnostics
differentials, for the same reason ``صفات`` is: stage 0 rejects the program by
construction, so comparing the two stages there is meaningless.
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
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from ain import driver  # noqa: E402

import float_literals  # noqa: E402
import floats_compare  # noqa: E402
from test_programs import HOST_LIBRARY0_FLAGS, Expectations, can_run, normalize  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات", "كسور")
TOOL = os.path.join(TESTS, "فرق_الكسور.عين")
GOLDEN = os.path.join(TESTS, "80_تنسيق_كسور.عين")
REINTERPRET = os.path.join(TESTS, "85_تفسير_بين_الصحيح_والعشري.عين")
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 300.0

#: A floor under the corpus, so a shrunken tool cannot pass silently.
MIN_DOUBLES = 15000
MIN_SINGLES = 4000
MIN_FIXED = 25000

#: ``{س:مواصفة}`` that must be **rejected**, with the code the checker gives.
BAD_FORMATS: list[tuple[str, str, str]] = [
    ("خلي س: ص٦٤ = ١", "{س:.٢}", "type mismatch"),
    ("خلي س: نص = \"أ\"", "{س:ع}", "type mismatch"),
    ("خلي س: ع٦٤ = ١٫٠", "{س:x}", "type mismatch"),
    ("خلي س: ص٦٤ = ١", "{س:x ع}", "not-in-subset"),
    # ``{س:>٦}`` used to be here: alignment and width are implemented now
    # (``مترجم/سجل-المخصص-والتنسيق.md``).  ``>`` with **no** width after it is
    # still not a spec, and that is what this line pins.
    ("خلي س: ص٦٤ = ١", "{س:>}", "not-in-subset"),
    ("خلي س: ع٦٤ = ١٫٠", "{س:.}", "not-in-subset"),
    ("خلي س: ع٦٤ = ١٫٠", "{س:.١٠٠٠}", "precision-too-large"),
    ("خلي س: ص٦٤ = ١", "{س:١٠٠٠}", "width-too-large"),
    ("خلي س: نص = \"أ\"", "{س:٠٦}", "type mismatch"),
    ("خلي س: نص = \"أ\"", "{س:b}", "type mismatch"),
    ("خلي س: ص٦٤ = ١", "{س:xع}", "arabic-with-hex"),
    ("خلي س: ص٦٤ = ١", "{س:Xع}", "arabic-with-hex"),
]

#: The rendered message each of those codes starts with, after ``خطأ: ``.
CODE_NEEDLES: list[tuple[str, str]] = [
    ("precision-too-large", "الدقة كبيرة أوي"),
    ("width-too-large", "العرض كبير أوي"),
    ("arabic-with-hex", "«ع» مع الستّاشري"),
    ("not-in-subset", "مش موجود في عين-٠"),
    ("type mismatch", "النوع مش مظبوط"),
]


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def first_code(stderr: str) -> str:
    for line in stderr.replace("\r\n", "\n").split("\n"):
        if ": خطأ: " not in line and not line.startswith("خطأ: "):
            continue
        for code, needle in CODE_NEEDLES:
            if needle in line:
                return code
        return "?"
    return ""


class Stage1Floats(unittest.TestCase):
    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY) or not os.path.isfile(TOOL):
            raise unittest.SkipTest("مفيش مصادر المرحلة ١")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-floats-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, out_path: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, *HOST_LIBRARY0_FLAGS, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )

    def test_the_differential_against_python(self) -> None:
        """كل قيمة في العيّنة: أقصر تمثيل زي «repr»، و«.ن» زي «%.nf»."""
        assert self._tmp
        out_path = os.path.join(self._tmp.name, "فرق.exe")
        done = self.build(TOOL, out_path)
        self.assertEqual(
            done.returncode,
            0,
            done.stderr.decode("utf-8", "replace")[:2000],
        )
        if not can_run():
            self.skipTest("تشغيل PE محتاج ويندوز على arm64")
        run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        text = run.stdout.decode("utf-8", "replace")

        doubles = singles = specials = fixed = 0
        bad: list[str] = []
        for lineno, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
            line = line.strip()
            if not line:
                continue
            kind, rows = check_line(lineno, line)
            bad.extend(rows)
            if kind == "single":
                singles += 1
            elif kind == "special":
                specials += 1
            else:
                doubles += 1
                fixed += 6 if line.count("|") == 7 else (2 if line.count("|") == 3 else 0)
        print(
            f"\n[كسور] ع٦٤: {doubles}، ع٣٢: {singles}، مش أرقام: {specials}، "
            f"تنسيقات «.ن»: {fixed}، اختلافات: {len(bad)}"
        )
        self.assertEqual(bad[:20], [], "\n" + "\n".join(bad[:20]))
        self.assertGreaterEqual(doubles, MIN_DOUBLES, "عيّنة ع٦٤ قلّت")
        self.assertGreaterEqual(singles, MIN_SINGLES, "عيّنة ع٣٢ قلّت")
        self.assertGreaterEqual(fixed, MIN_FIXED, "تنسيقات «.ن» قلّت")

    def test_literals_are_correctly_rounded(self) -> None:
        """٠٢ §٣: كل قيمة حرفية عشرية بتاخد بتات «float()» بتاعة بايثون، و«ع٣٢» بتتقرّب مرة واحدة من العشري.

        The corpus (:mod:`float_literals`) is compiled and each literal printed as a bit pattern.  Before
        ``مترجم/عشري_حرفي.عين`` the lexer multiplied a 64-bit mantissa by a power of ten in floating point:
        ``1.5e300`` printed ``1.5000000000000004e+300`` and more than half of this corpus was off by an ulp.
        """
        assert self._tmp
        literals = float_literals.corpus(seed=2026, count=3000)
        source, expect = float_literals.program(literals)
        path = os.path.join(self._tmp.name, "قيم_حرفية.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        out_path = os.path.join(self._tmp.name, "قيم_حرفية.exe")
        done = self.build(path, out_path)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        if not can_run():
            self.skipTest("تشغيل PE محتاج ويندوز على arm64")
        run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        bad = float_literals.differences(literals, expect, run.stdout.decode("utf-8", "replace"))
        singles = sum(kind != "d" for _, kind in literals)
        print(f"\n[كسور] قيم حرفية: ع٦٤ {len(literals) - singles}، ع٣٢ {singles}، اختلافات: {len(bad)}")
        self.assertEqual(bad[:20], [], "\n" + "\n".join(bad[:20]))
        self.assertGreaterEqual(len(literals), 4000, "عيّنة القيم الحرفية قلّت")

    def test_the_golden_program(self) -> None:
        """البرنامج الذهبي: أمثلة المواصفة نفسها وحالات التعادل."""
        assert self._tmp
        expect = Expectations(GOLDEN)
        out_path = os.path.join(self._tmp.name, "ذهبي.exe")
        done = self.build(GOLDEN, out_path)
        self.assertEqual(
            done.returncode,
            0,
            done.stderr.decode("utf-8", "replace")[:2000],
        )
        if not can_run():
            self.skipTest("تشغيل PE محتاج ويندوز على arm64")
        run = subprocess.run([out_path], capture_output=True, timeout=30.0)
        self.assertEqual(
            normalize(run.stdout.decode("utf-8", "replace")), expect.stdout
        )
        self.assertEqual(run.returncode, expect.exit_code)

    def test_reinterpret_between_integers_and_floats(self) -> None:
        """«@فسّر» بين الصحيح والعشري بنفس العرض، في الاتجاهين: نمط البتات بيتنقل زي ما هو.

        The header was checked against Python's ``struct``; the row sweeps (``test_wasm_corpus``,
        ``test_native32``, ``test_native_rv64``, the C rows, the ``-O1`` corpus) run the same file and
        compare with this native output, which is what keeps every backend on the same bits.
        """
        assert self._tmp
        expect = Expectations(REINTERPRET)
        out_path = os.path.join(self._tmp.name, "تفسير.exe")
        done = self.build(REINTERPRET, out_path)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        if not can_run():
            self.skipTest("تشغيل PE محتاج ويندوز على arm64")
        run = subprocess.run([out_path], capture_output=True, timeout=30.0)
        self.assertEqual(normalize(run.stdout.decode("utf-8", "replace")), expect.stdout)
        self.assertEqual(run.returncode, expect.exit_code)

    def test_bad_format_specifications_are_rejected(self) -> None:
        """المواصفات اللي مالهاش معنى بتديك تشخيص، مش خرج غلط."""
        assert self._tmp
        wrong: list[str] = []
        for index, (binding, hole, want) in enumerate(BAD_FORMATS):
            source = os.path.join(self._tmp.name, f"غلط{index}.عين")
            with open(source, "w", encoding="utf-8") as handle:
                handle.write(f'دالة ابدأ() {{\n    {binding}\n    اطبع("{hole}")\n}}\n')
            out_path = os.path.join(self._tmp.name, f"غلط{index}.exe")
            done = self.build(source, out_path)
            got = first_code(done.stderr.decode("utf-8", "replace"))
            if done.returncode == 0:
                wrong.append(f"  {hole}: اترجم وهو المفروض يترفض")
            elif got != want:
                wrong.append(f"  {hole}: الكود «{got}» مش «{want}»")
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))


def check_line(lineno: int, line: str) -> tuple[str, list[str]]:
    """سطر واحد من الأداة مقابل بايثون — نفس منطق :mod:`floats_compare`."""
    import struct

    parts = line.split("|")
    head = parts[0]
    if head.startswith("م"):
        bits = int(head[1:], 16)
        want = floats_compare.shortest_single(bits)
        if parts[1] != want:
            return "single", [f"{lineno}: ع٣٢ {bits:08x} {parts[1]} ≠ {want}"]
        if floats_compare.single_bits(float(parts[1])) != bits:
            return "single", [f"{lineno}: ع٣٢ {bits:08x} ما رجعش لنفس البتات"]
        return "single", []
    bits = int(head, 16)
    if (bits >> 52) & 0x7FF == 0x7FF:
        want = (
            floats_compare.NAN_NAME
            if bits & ((1 << 52) - 1)
            else ("-" if bits >> 63 else "") + floats_compare.INF_NAME
        )
        rows = [
            f"{lineno}: {bits:016x} {column} ≠ {want}"
            for column in parts[1:]
            if column != want
        ]
        return "special", rows
    x = floats_compare.bits_to_double(bits)
    rows = []
    if parts[1] != repr(x):
        rows.append(f"{lineno}: ع٦٤ {bits:016x} {parts[1]} ≠ {repr(x)}")
    elif struct.unpack("<Q", struct.pack("<d", float(parts[1])))[0] != bits:
        rows.append(f"{lineno}: ع٦٤ {bits:016x} ما رجعش لنفس البتات")
    columns = (
        ((2, 0), (3, 1), (4, 2), (5, 3), (6, 6), (7, 17))
        if len(parts) == 8
        else (((2, 2), (3, 6)) if len(parts) == 4 else ())
    )
    for column, precision in columns:
        want = "%.*f" % (precision, x)
        if parts[column] != want:
            rows.append(
                f"{lineno}: ع٦٤ {bits:016x} .{precision} {parts[column]} ≠ {want}"
            )
    return "double", rows


if __name__ == "__main__":
    unittest.main()
