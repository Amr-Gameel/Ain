"""Golden programs for the Part 7 library additions (``مترجم/اختبارات/مكتبة/``).

Everything here is **library code written in عين** judged from outside:

``مكتبة/NN_*.عين``
    One program per addition, built by the stage-1 compiler against ``مكتبة/`` and
    run on the host; stdout and the exit code are the header's.  The same programs
    are then built for every other row the library supports -- a program that is
    not portable says so with ``// صفوف: مضيف`` -- and the portable ones are **run**
    as WASI modules under node and on the two native 32-bit rows under QEMU, where
    ``مقاس`` is 32 bits and (on ``أرم٣٢-م٠``/``ريسك٣٢``) floating point is the
    library's own software implementation.

``مكتبة/اختبر/``
    Files for the ``اختبر`` verb: ``اتأكد_يساوي`` and ``اتأكد_مشكلة``.

``مكتبة/مقارنة/``
    Programs that print raw bits for a corpus, compared here with Python:
    ``ع٦٤.من_نص`` against ``float()`` (both are specified as correctly rounded, so
    the comparison is bit for bit, no tolerance), and ``أرضية``/``سقف``/``قرّب``
    against ``math.floor``/``math.ceil`` and round-half-away-from-zero.
"""

from __future__ import annotations

import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal, getcontext

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_programs import Expectations, can_run, normalize  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402
from test_c32_corpus import qemu  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITE = os.path.join(PROJECT, "مترجم", "اختبارات", "مكتبة")
WASI_HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
#: A shrunken corpus is a failure, not a pass.
FLOOR = 13
PORTABLE_FLOOR = 12
TEST_FLOOR = 1
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 120.0

#: Every row besides the host's.  ``// صفوف: مضيف`` in a header keeps a program off them.
OTHER_ROWS = ["arm64", "x64", "لينكس-arm64", "لينكس-x64", "واسم٣٢", "ريسك٣٢", "أرم٣٢", "أرم٣٢-م٠", "ريسك٦٤"]
#: Rows with an operating system under them (files, threads, the environment).
HOSTED_ROWS = ["arm64", "x64", "لينكس-arm64", "لينكس-x64"]
HOSTED_ONLY = "// صفوف: مضيف"
#: Native 32-bit rows that can be run here, and how.
QEMU_ROWS = {
    "ريسك٣٢": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none"]),
    "أرم٣٢-م٠": ("qemu-system-arm", ["-M", "mps2-an385"]),
}


def discover(directory: str) -> "list[tuple[str, str]]":
    found = []
    if os.path.isdir(directory):
        for name in sorted(os.listdir(directory)):
            path = os.path.join(directory, name)
            if os.path.isfile(path) and name.endswith(".عين"):
                found.append((os.path.splitext(name)[0], path))
    return found


def hosted_only(path: str) -> bool:
    with open(path, encoding="utf-8") as handle:
        return any(line.startswith(HOSTED_ONLY) for line in handle)


def bits_of(value: float) -> str:
    return "%x" % struct.unpack("<Q", struct.pack("<d", value))[0]


def from_bits(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def float_corpus(count: int, seed: int) -> "list[str]":
    """Decimal strings that stress a decimal-to-binary conversion.

    Shortest representations of random doubles; the **exact halfway points** between
    adjacent doubles (up to 767 significant digits) and their neighbours one digit
    either side, including a difference 900 digits further on; subnormals and the
    overflow boundary; digit strings around the 800-digit cut the library makes;
    plain short decimals (the fast path); and exact expansions of random doubles.
    """
    getcontext().prec = 2000
    rng = random.Random(seed)
    out: "list[str]" = []

    def halfway(bits: int) -> Decimal:
        low = Decimal(from_bits(bits))
        high = Decimal(from_bits(bits + 1)) if bits + 1 < 0x7FF0000000000000 else Decimal(2) ** 1024
        return (low + high) / 2

    def variants(mid: Decimal) -> "list[str]":
        text = format(mid, "f") if abs(mid.adjusted()) < 400 and rng.random() < 0.5 else format(mid, "e")
        if "e" in text.lower():
            mantissa, exponent = text.lower().split("e")
            return [text, mantissa + "1e" + exponent, mantissa + "0" * 25 + "1e" + exponent,
                    mantissa[:-1] + str((int(mantissa[-1]) + 9) % 10) + "e" + exponent,
                    mantissa + "0" * 900 + "1e" + exponent, mantissa + "0" * 900 + "e" + exponent]
        if "." not in text:
            text += "."
        return [text, text + "1", text + "0" * 30 + "1", text + "0" * 900 + "1", text + "0" * 900]

    edges = [1, 2, 3, 0x000FFFFFFFFFFFFF, 0x0010000000000000, 0x0010000000000001, 0x7FEFFFFFFFFFFFFF,
             0x7FEFFFFFFFFFFFFE, 0x3FF0000000000000, 0x3FEFFFFFFFFFFFFF, 0x4340000000000000, 0x433FFFFFFFFFFFFF]
    for bits in edges:
        for delta in (-1, 0):
            out.extend(variants(halfway(bits + delta)))
        out.append(repr(from_bits(bits)))
        out.append(format(Decimal(from_bits(bits)), "f"))
    out.append(format(Decimal(2) ** -1075, "e"))
    out.append(format(Decimal(2) ** -1075, "f"))
    out += ["1e309", "1e308", "1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308",
            "0", "-0", "0.0", "0e0", "0e999999999999", "1e-999999999999", "1e999999999999", "-1e999999999999",
            "0." + "0" * 400 + "1", "1" + "0" * 400, "0" * 500 + "1", "0." + "0" * 5000 + "1e5001",
            "1" + "0" * 5000 + "e-5000", ".5", "5.", "+1.5", "1e+5", "1E-5", "9007199254740993",
            "9007199254740992.5", "9007199254740993.0000000001", "9007199254740995", "2.2250738585072011e-308",
            "2.2250738585072012e-308", "2.2250738585072014e-308", "4.9406564584124654e-324",
            "2.4703282292062327e-324", "2.4703282292062328e-324", "1e23", "8.5e22", "9.5e22",
            "123456789012345e22", "123456789012345e-22", "1234567890123456e22", "999999999999999e22",
            "6.9294956446009195e15", "0.1", "0.2", "0.3", "17.5", "1e22", "1e-22", "0.000001", "1e15", "1e16",
            "0x10", "0xFFFFFFFFFFFFFFFF", "0x20000000000001", "0x20000000000003", "0x1FFFFFFFFFFFFF8",
            "0x1FFFFFFFFFFFFFC", "0x1FFFFFFFFFFFFFC0000000000001", "0x0", "0x" + "F" * 256, "0x" + "F" * 255,
            "0x1" + "0" * 255, "0x1" + "0" * 256]
    while len(out) < count:
        pick = rng.random()
        if pick < 0.2:
            bits = rng.getrandbits(63) if rng.random() < 0.9 else rng.getrandbits(52)
            if (bits >> 52) != 0x7FF:
                out.append(repr(from_bits(bits)))
        elif pick < 0.35:
            bits = rng.getrandbits(63)
            if (bits >> 52) != 0x7FF:
                out.extend(variants(halfway(bits))[:3 if rng.random() < 0.9 else 6])
        elif pick < 0.45:
            bits = rng.getrandbits(52) if rng.random() < 0.5 else rng.getrandbits(10)
            out.extend(variants(halfway(bits))[:3])
        elif pick < 0.65:
            digits = rng.choice([1, 2, 5, 10, 15, 16, 17, 18, 19, 20, 21, 25, 40])
            text = "".join(rng.choice("0123456789") for _ in range(digits))
            exponent = rng.randint(-30, 30) if rng.random() < 0.6 else rng.randint(-345, 320)
            point = rng.randint(0, digits)
            if rng.random() < 0.7:
                text = text[:point] + "." + text[point:]
            out.append(text + ("e%d" % exponent if rng.random() < 0.8 else ""))
        elif pick < 0.8:
            digits = rng.choice([30, 60, 100, 300, 760, 770, 799, 800, 801, 805, 1200])
            text = "".join(rng.choice("0123456789") for _ in range(digits))
            out.append(text + "e%d" % rng.randint(-340 - digits, 310))
        elif pick < 0.9:
            out.append(("%." + str(rng.randint(0, 12)) + "f") % rng.uniform(-1e6, 1e6))
        else:
            bits = rng.getrandbits(63)
            if (bits >> 52) != 0x7FF:
                value = Decimal(from_bits(bits))
                out.append(format(value, "f") if rng.random() < 0.5 else format(value, "e"))
    return out


MASK64 = (1 << 64) - 1


class ReferenceGenerator:
    """xoshiro256** seeded through SplitMix64, transcribed from Vigna's reference C -- the judge of ``عشوائي``.

    SplitMix64 itself is pinned by the published vector for seed 1234567 (``test_seeded_generator``).
    """

    def __init__(self, seed: int) -> None:
        self.state = splitmix64(seed, 4)

    def next(self) -> int:
        s = self.state
        result = (rotl64((s[1] * 5) & MASK64, 7) * 9) & MASK64
        t = (s[1] << 17) & MASK64
        s[2] ^= s[0]
        s[3] ^= s[1]
        s[1] ^= s[2]
        s[0] ^= s[3]
        s[2] ^= t
        s[3] = rotl64(s[3], 45)
        return result

    def within(self, low: int, high: int) -> int:
        """Unbiased draw from ``[low, high)``: a draw below ``(2**64 - n) % n`` is thrown away."""
        n = (high - low) & MASK64
        limit = ((1 << 64) - n) % n
        while True:
            draw = self.next()
            if draw >= limit:
                value = (low + draw % n) & MASK64
                return value - (1 << 64) if value >> 63 else value


def rotl64(value: int, count: int) -> int:
    return ((value << count) | (value >> (64 - count))) & MASK64


def splitmix64(seed: int, count: int) -> "list[int]":
    out = []
    for _ in range(count):
        seed = (seed + 0x9E3779B97F4A7C15) & MASK64
        z = seed
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        out.append(z ^ (z >> 31))
    return out


def seeded_generator_expected() -> "list[str]":
    """What ``مكتبة/13_عشوائي.عين`` must print, computed here and not by the program."""
    out = []
    zero = ReferenceGenerator(0)
    out.append("%d %d %d" % (zero.next(), zero.next(), zero.next()))
    gen = ReferenceGenerator(42)
    out.append("%d %d %d" % (gen.next(), gen.next(), gen.next()))
    digest = total = 0
    for _ in range(10000):
        draw = gen.next()
        digest = ((digest ^ draw) * 31) & MASK64
        total = (total + draw) & MASK64
    out.append("%d %d" % (digest, total))
    dice = [0] * 6
    for _ in range(6000):
        dice[gen.within(1, 7) - 1] += 1
    out.append(" ".join(str(count) for count in dice))
    out.append("%d %d %d %d" % (gen.within(-5, 5), gen.within(-5, 5), gen.within(-5, 5), gen.within(7, 8)))
    low, high = -4611686018427387904, 4611686018427387905
    out.append("%d %d %d" % (gen.within(low, high), gen.within(low, high), gen.within(low, high)))
    return out + ["صح صح", "غلط"]


def python_float(text: str) -> float:
    if text.lower().startswith("0x"):
        value = int(text, 16)
        # ``float(int)`` raises instead of rounding to infinity.
        return float(value) if value < 2 ** 1024 - 2 ** 970 else math.inf
    return float(text)


def rounding_corpus(count: int, seed: int) -> "list[float]":
    rng = random.Random(seed)
    out = [0.0, -0.0, 0.5, -0.5, 0.49999999999999994, -0.49999999999999994, 1.5, 2.5, -1.5, -2.5,
           4503599627370495.5, 4503599627370496.0, 9007199254740992.0, 2251799813685247.5, 2251799813685248.5,
           5e-324, -5e-324, 1e300, -1e300, 0.9999999999999999, 1.0000000000000002, math.inf, -math.inf]
    while len(out) < count:
        pick = rng.random()
        if pick < 0.3:
            bits = rng.getrandbits(64)
            if (bits >> 52) & 0x7FF != 0x7FF:
                out.append(from_bits(bits))
        elif pick < 0.6:
            out.append(rng.uniform(-1000.0, 1000.0))
        elif pick < 0.8:
            out.append(rng.randint(-10 ** 6, 10 ** 6) + rng.choice([0.0, 0.5, -0.5, 0.25, 0.75]))
        else:
            # حوالين ٢ أس ٥١..٥٣، هناك آخر بت كسري بيختفي.
            out.append(math.ldexp(rng.random() + 1.0, rng.randint(48, 54)) * rng.choice([1, -1]))
    return out


def python_rounding(value: float) -> "tuple[str, str, str]":
    if math.isinf(value):
        return bits_of(value), bits_of(value), bits_of(value)
    floor = float(math.floor(value))
    ceil = float(math.ceil(value))
    whole = math.floor(abs(value))
    # ``abs(value) - whole`` is exact, so the tie is decided without a second rounding.
    away = float(whole + 1 if abs(value) - whole >= 0.5 else whole)
    # The sign of a zero result is the argument's.
    return tuple(bits_of(math.copysign(part, value) if part == 0 else part)  # type: ignore[return-value]
                 for part in (floor, ceil, math.copysign(away, value)))


class Stage1Library(unittest.TestCase):
    maxDiff = None
    _exe: "str | None" = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-library-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, out: str, *flags: str) -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return done.returncode == 0 and os.path.exists(out), done.stderr.decode("utf-8", "replace")

    def path(self, name: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, name)

    # ───────────────────────── البرامج على المضيف ─────────────────────────

    def test_programs_on_the_host(self) -> None:
        programs = discover(SUITE)
        self.assertGreaterEqual(len(programs), FLOOR, "الحزمة اتصغّرت")
        if not can_run():
            self.skipTest("البرامج المبنية مش بتشتغل على المضيف ده")
        failed = []
        for index, (name, entry) in enumerate(programs):
            expect = Expectations(entry)
            out = self.path("host_%d.exe" % index)
            ok, err = self.build(entry, out)
            if not ok:
                failed.append("%s: ما اترجمش: %s" % (name, err[:600]))
                continue
            workdir = self.path("host_%d.d" % index)
            os.makedirs(workdir, exist_ok=True)
            run = subprocess.run([out], capture_output=True, timeout=RUN_TIMEOUT, cwd=workdir)
            got = normalize(run.stdout.decode("utf-8", "replace"))
            if got != expect.stdout:
                failed.append("%s: الخرج %s مقابل %s — %s" % (name, got, expect.stdout,
                                                             run.stderr.decode("utf-8", "replace")[:300]))
            elif run.returncode != expect.exit_code:
                failed.append("%s: كود الخروج %d مش %d" % (name, run.returncode, expect.exit_code))
        print("\n[مكتبة] برامج: %d، وقعت: %d" % (len(programs), len(failed)))
        self.assertEqual(failed, [], "\n" + "\n".join(failed))

    def test_the_test_helpers(self) -> None:
        assert self._exe
        programs = discover(os.path.join(SUITE, "اختبر"))
        self.assertGreaterEqual(len(programs), TEST_FLOOR, "الحزمة اتصغّرت")
        if not can_run():
            self.skipTest("«اختبر» بيشغّل الصورة")
        for name, entry in programs:
            expect = Expectations(entry)
            done = subprocess.run([self._exe, "اختبر", entry, "--مكتبة", LIBRARY], capture_output=True,
                                  timeout=BUILD_TIMEOUT + RUN_TIMEOUT)
            self.assertEqual(normalize(done.stdout.decode("utf-8", "replace")), expect.stdout,
                             "%s: %s" % (name, done.stderr.decode("utf-8", "replace")[:600]))
            self.assertEqual(done.returncode, expect.exit_code, name)

    def test_assert_equal_prints_both_values(self) -> None:
        """The failing ``اتأكد_يساوي`` names the two values on stderr, exactly."""
        assert self._exe
        if not can_run():
            self.skipTest("«اختبر» بيشغّل الصورة")
        entry = os.path.join(SUITE, "اختبر", "01_مساعدات.عين")
        done = subprocess.run([self._exe, "اختبر", entry, "--مكتبة", LIBRARY], capture_output=True,
                              timeout=BUILD_TIMEOUT + RUN_TIMEOUT)
        lines = normalize(done.stderr.decode("utf-8", "replace"))
        self.assertIn("اتأكد_يساوي: «2» مش «3»", lines)
        self.assertIn("اتأكد_يساوي: «أهلا» مش «اهلا»", lines)
        self.assertEqual([line.split(": ", 1)[1] for line in lines if "اتأكد_مشكلة" in line],
                         ["اتأكد_مشكلة: النتيجة «تمام» والمستني مشكلة"])

    # ───────────────────────── الصفوف التانية ─────────────────────────

    def test_programs_build_for_every_row(self) -> None:
        failed = []
        built = 0
        for index, (name, entry) in enumerate(discover(SUITE)):
            rows = HOSTED_ROWS if hosted_only(entry) else OTHER_ROWS
            for row in rows:
                ok, err = self.build(entry, self.path("row_%d.bin" % index), "--هدف", row)
                if ok:
                    built += 1
                else:
                    failed.append("%s على %s: %s" % (name, row, err[:400]))
        print("\n[مكتبة] صور للصفوف التانية: %d، وقعت: %d" % (built, len(failed)))
        self.assertEqual(failed, [], "\n" + "\n".join(failed))

    def test_portable_programs_run_as_wasi_modules(self) -> None:
        if not shutil.which("node"):
            self.skipTest("مفيش node")
        failed = []
        ran = 0
        for index, (name, entry) in enumerate(discover(SUITE)):
            if hosted_only(entry):
                continue
            expect = Expectations(entry)
            out = self.path("wasi_%d.wasm" % index)
            ok, err = self.build(entry, out, "--هدف", "واسم٣٢")
            if not ok:
                failed.append("%s: ما اترجمش: %s" % (name, err[:400]))
                continue
            workdir = self.path("wasi_%d.d" % index)
            os.makedirs(workdir, exist_ok=True)
            run = subprocess.run(["node", "--no-warnings", WASI_HOST, out], capture_output=True,
                                 timeout=RUN_TIMEOUT, cwd=workdir)
            ran += 1
            got = normalize(run.stdout.decode("utf-8", "replace"))
            if got != expect.stdout or run.returncode != expect.exit_code:
                failed.append("%s: كود %d، الخرج %s مقابل %s — %s" % (
                    name, run.returncode, got, expect.stdout, run.stderr.decode("utf-8", "replace")[:300]))
        print("\n[مكتبة] واسي تحت node: %d، وقعت: %d" % (ran, len(failed)))
        self.assertGreaterEqual(ran, PORTABLE_FLOOR)
        self.assertEqual(failed, [], "\n" + "\n".join(failed))

    def test_portable_programs_run_on_native_32_bit_rows(self) -> None:
        ran = 0
        failed = []
        for row, (emulator, machine) in QEMU_ROWS.items():
            if not qemu(emulator):
                continue
            for index, (name, entry) in enumerate(discover(SUITE)):
                if hosted_only(entry):
                    continue
                expect = Expectations(entry)
                out = self.path("q_%d.elf" % index)
                ok, err = self.build(entry, out, "--هدف", row)
                if not ok:
                    failed.append("%s على %s: ما اترجمش: %s" % (name, row, err[:400]))
                    continue
                try:
                    run = subprocess.run([qemu(emulator), *machine, "-kernel", out, "-display", "none", "-serial",
                                          "null", "-monitor", "none", "-semihosting-config",
                                          "enable=on,target=native"], capture_output=True, timeout=RUN_TIMEOUT * 3)
                except subprocess.TimeoutExpired:
                    failed.append("%s على %s: مهلة" % (name, row))
                    continue
                ran += 1
                got = normalize(run.stdout.decode("utf-8", "replace"))
                if got != expect.stdout or run.returncode != expect.exit_code:
                    failed.append("%s على %s: كود %d، الخرج %s مقابل %s — %s" % (
                        name, row, run.returncode, got[-6:], expect.stdout[-6:],
                        run.stderr.decode("utf-8", "replace")[:300]))
        if not ran and not failed:
            self.skipTest("مفيش QEMU لصفوف ٣٢ بت")
        print("\n[مكتبة] صفوف ٣٢ بت تحت QEMU: %d، وقعت: %d" % (ran, len(failed)))
        self.assertEqual(failed, [], "\n" + "\n".join(failed))

    # ───────────────────────── الحَكَم: بايثون ─────────────────────────

    def judged(self, program: str, corpus: "list[str]", *run: str) -> "list[str]":
        """Build ``مقارنة/<program>`` (natively, or for WASI when ``run`` is a node command) and feed it the corpus."""
        entry = os.path.join(SUITE, "مقارنة", program + ".عين")
        workdir = self.path("judge_%s_%d" % (program, len(run)))
        os.makedirs(workdir, exist_ok=True)
        with open(os.path.join(workdir, "corpus.txt"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(corpus) + "\n")
        out = os.path.join(workdir, "judge.wasm" if run else "judge.exe")
        ok, err = self.build(entry, out, *(("--هدف", "واسم٣٢") if run else ()))
        self.assertTrue(ok, err[:2000])
        done = subprocess.run([*run, out], capture_output=True, timeout=RUN_TIMEOUT * 5, cwd=workdir)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:1000])
        lines = normalize(done.stdout.decode("utf-8", "replace"))
        self.assertEqual(len(lines), len(corpus))
        return lines

    def check_float_parse(self, corpus: "list[str]", *run: str) -> None:
        got = self.judged("عشري_من_نص", corpus, *run)
        wrong = [(text[:60], len(text), bits_of(python_float(text)), mine)
                 for text, mine in zip(corpus, got) if bits_of(python_float(text)) != mine]
        self.assertEqual(wrong[:10], [], "%d من %d اختلفوا عن float() بتاعة بايثون" % (len(wrong), len(corpus)))

    def test_float_parsing_agrees_with_python(self) -> None:
        """``ع٦٤.من_نص`` gives ``float()``'s bits on 40 000 strings -- every one, not within a tolerance."""
        if not can_run():
            self.skipTest("البرامج المبنية مش بتشتغل على المضيف ده")
        self.check_float_parse(float_corpus(40000, 20261012))

    def test_float_parsing_agrees_with_python_on_wasm32(self) -> None:
        """The same on a 32-bit row (``مقاس`` is 32 bits there, and the big-number code is word-size sensitive)."""
        if not shutil.which("node"):
            self.skipTest("مفيش node")
        self.check_float_parse(float_corpus(6000, 7), "node", "--no-warnings", WASI_HOST)

    def test_rounding_agrees_with_python(self) -> None:
        if not can_run():
            self.skipTest("البرامج المبنية مش بتشتغل على المضيف ده")
        values = rounding_corpus(20000, 20261012)
        # اللانهاية بتتكتب زي ما عين بتطبعها: «inf» بتاعة بايثون مش رقم عند `ع٦٤.من_نص`.
        got = self.judged("تقريب", [repr(value).replace("inf", "لانهاية") for value in values])
        wrong = [(repr(value), python_rounding(value), mine)
                 for value, mine in zip(values, got) if " ".join(python_rounding(value)) != mine]
        self.assertEqual(wrong[:10], [], "%d من %d اختلفوا عن بايثون" % (len(wrong), len(values)))

    def test_seeded_generator(self) -> None:
        """``عشوائي``: the header of ``13_عشوائي`` is the reference's output, not the program's own.

        (``test_programs_on_the_host`` and the row tests then hold every row to that header.)
        """
        self.assertEqual([6457827717110365317, 3203168211198807973, 9817491932198370423, 4593380528125082431,
                          16408922859458223821], splitmix64(1234567, 5))
        entry = os.path.join(SUITE, "13_عشوائي.عين")
        self.assertEqual(seeded_generator_expected(), Expectations(entry).stdout)

    def test_read_line_splits_stdin_like_python(self) -> None:
        """``نظام.اقرا_سطر``: ``\\n`` and ``\\r\\n`` end a line, a lone ``\\r`` does not, the last line needs no
        terminator, and an empty input is no line at all."""
        if not can_run():
            self.skipTest("البرامج المبنية مش بتشتغل على المضيف ده")
        out = self.path("readline.exe")
        ok, err = self.build(os.path.join(SUITE, "مقارنة", "اقرا_سطر.عين"), out)
        self.assertTrue(ok, err[:2000])
        long_line = "س" * 5000
        for data in ("", "\n", "واحد", "واحد\n", "أول سطر\r\n\nتالت\rجوه\nآخر من غير نهاية\r", "a\r\r\nb\n\n",
                     long_line + "\n" + long_line, "\r", "\r\n\r\n"):
            # ``split`` on "\n" alone, then one trailing "\r" off each piece: exactly the rule above.
            pieces = data.split("\n")
            if pieces[-1] == "":
                pieces.pop()
            lines = [piece[:-1] if piece.endswith("\r") and index < len(pieces) - 1 or
                     (piece.endswith("\r") and data.endswith("\n")) else piece
                     for index, piece in enumerate(pieces)]
            want = ["[%s] %d" % (line, len(line.encode("utf-8"))) for line in lines] + ["خلص بعد %d" % len(lines)]
            done = subprocess.run([out], input=data.encode("utf-8"), capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:500])
            # الخرج بيتقسم على "\n" بس: «\r» اللي جوه سطر لازم تفضل زي ما هي.
            got = done.stdout.decode("utf-8").split("\n")[:-1]
            self.assertEqual(got, want, repr(data[:60]))

    # ───────────────────────── واسي: المجلدات والوقت ─────────────────────────

    def directory_and_time(self, *run: str) -> None:
        """``مقارنة/مجلد_ووقت`` under one WASI host (or natively when ``run`` is empty) against Python."""
        workdir = self.path("dirs_%d" % len(run))
        inner = os.path.join(workdir, "دليل", "جوه")
        os.makedirs(inner, exist_ok=True)
        for name in ("ب.txt", "أ.txt", "z", "Z", "فاضي.d"):
            open(os.path.join(workdir, "دليل", name), "w").close()
        for link, target in (("رابط_مجلد", "جوه"), ("رابط_ملف", "أ.txt")):
            if not os.path.lexists(os.path.join(workdir, "دليل", link)):
                os.symlink(target, os.path.join(workdir, "دليل", link))
        # ٣٠٠ اسم طويل: أكتر من مخزن `fd_readdir` بتاع المكتبة (٢٠٤٨ بايت) بكتير، فالكوكي بيتجرّب.
        for index in range(300):
            open(os.path.join(inner, "ملف_طويل_الاسم_عشان_المخزن_يتملى_%d.txt" % index), "w").close()
        out = os.path.join(workdir, "prog.wasm" if run else "prog.exe")
        ok, err = self.build(os.path.join(SUITE, "مقارنة", "مجلد_ووقت.عين"), out, *(("--هدف", "واسم٣٢") if run else ()))
        self.assertTrue(ok, err[:2000])
        before = __import__("time").time()
        done = subprocess.run([*run, out], capture_output=True, timeout=RUN_TIMEOUT, cwd=workdir)
        after = __import__("time").time()
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:1000])
        got = normalize(done.stdout.decode("utf-8", "replace"))
        want = []
        for relative in ("دليل", "دليل/جوه"):
            folder = os.path.join(workdir, *relative.split("/"))
            names = sorted(os.listdir(folder), key=lambda name: name.encode("utf-8"))
            want += ["%s %s" % ("م" if os.path.isdir(os.path.join(folder, name)) else "ف", name) for name in names]
            want.append("%s: %d" % (relative, len(names)))
        want.append("مش_موجود: الملف مش موجود")
        self.assertEqual(got[:len(want)], want)
        slept, unix, year = got[len(want):]
        nanos = int(slept.split()[1])
        self.assertGreaterEqual(nanos, 50_000_000, "النوم رجع بدري")
        self.assertLess(nanos, 5_000_000_000)
        self.assertTrue(before - 2 <= int(unix.split()[1]) <= after + 2, unix)
        self.assertEqual(year, "سنة %d" % __import__("time").gmtime().tm_year)

    def test_directory_listing_and_time_on_the_host(self) -> None:
        if not can_run():
            self.skipTest("البرامج المبنية مش بتشتغل على المضيف ده")
        self.directory_and_time()

    def test_directory_listing_and_time_under_the_wasi_shim(self) -> None:
        if not shutil.which("node"):
            self.skipTest("مفيش node")
        self.directory_and_time("node", "--no-warnings", WASI_HOST)

    def test_directory_listing_and_time_under_node_wasi(self) -> None:
        """The same under node's own ``node:wasi`` (uvwasi) -- a host this project did not write."""
        if not shutil.which("node") or sys.platform == "win32":
            self.skipTest("node:wasi: `fd_readdir` مش متعملة على ويندوز")
        self.directory_and_time("node", "--no-warnings", os.path.join(HERE, "c32", "wasi_node.mjs"))


class Stage0StillRefuses(unittest.TestCase):
    """``مكتبة`` is in ``test_stage1_diagnostics.SKIP_DIRS`` because stage 0 cannot read these programs;
    the refusal is asserted, not assumed."""

    def test_stage0_refuses_a_library_program(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-library-") as tmp:
            ok, _ = stage0_build(os.path.join(SUITE, "05_محوّلات_لفّاف.عين"), os.path.join(tmp, "o.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت برنامج من «مكتبة»: شيل المجلد من SKIP_DIRS")


if __name__ == "__main__":
    unittest.main()
