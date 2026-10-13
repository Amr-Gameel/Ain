"""A corpus of decimal floating literals and the bits Python gives them (٠٢ §٣).

The stage-1 lexer rounds a ``FLOAT`` literal itself (``مترجم/عشري_حرفي.عين``), so "looks right" is not a test: the
reference is :func:`float` (correctly rounded, the same conversion stage 0 uses) for ``ع٦٤``, and exact rational
arithmetic for ``ع٣٢`` -- one rounding from the decimal, *not* decimal -> double -> single.

:func:`program` returns a عين source that prints the bit pattern of every literal, one per line, and the lines it
must print.  The corpus is adversarial: random digit strings and exponents, the shortest ``repr`` of random
doubles, exact halfway points between neighbouring doubles and a hair either side, subnormals, the edges of the
range, literals of more than 800 significant digits, and for ``ع٣٢`` the halfway points a second rounding gets
wrong.  A third of the literals are spelled with Arabic-Indic digits (some with «٫»), some with «_», and a
seventh are negated.

    python3 bootstrap/tests/float_literals.py <compiler> [--seed N] [--count N] [--target T] [-O1]
"""

from __future__ import annotations

import os
import random
import struct
import subprocess
import sys
import tempfile
from decimal import Decimal, getcontext
from fractions import Fraction

getcontext().prec = 1200

#: Literals every run carries: the three the defect report named, the edges of both ranges, classic traps.
FIXED_DOUBLES = [
    "1.5e300", "4503599627370495.5", "0.49999999999999994",
    "1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308", "1e309", "1e-400",
    "4.9e-324", "5e-324", "2.4703282292062327e-324", "2.4703282292062328e-324",
    "2.2250738585072011e-308", "2.2250738585072012e-308", "2.2250738585072014e-308",
    "0.1", "0.3", "9007199254740993.0", "9007199254740992.5", "123456789012345678901234567890.0",
    "0.0", "0e0", "0.000e10", "1e22", "1e23", "8.5e15", "1e-22", "1e-23",
    # 2**1024 - 2**970 is the rounding boundary to infinity: a hair below it, and exactly on it.
    str(2**1024 - 2**970 - 1) + ".9999999999999999999999", str(2**1024 - 2**970) + ".0",
]
FIXED_SINGLES = [
    "3.4028234663852886e38", "3.4028235677973366e38", "3.40282356779733661637539395458142568447e38",
    "3.40282356779733661637539395458142568448e38", "3.40282356779733661637539395458142568449e38", "1e39",
    "1.401298464324817e-45", "7.006492321624085e-46", "7.0064923216240853546186479164495806564013097093825788587853e-46",
    "7.0064923216240853546186479164495806564013097093825788587854e-46",
    "7.00649232162408535461864791644958065640130970938257885878535e-46", "1e-46",
    # the double nearest to this is exactly halfway between two singles; the decimal itself is below it.
    "1.00000017881393421514957253748434595763683319091796875001",
]
ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def double_bits(text: str) -> int:
    return struct.unpack("<Q", struct.pack("<d", float(text)))[0]


def _single(bits: int) -> Fraction:
    return Fraction(struct.unpack("<f", struct.pack("<I", bits))[0])


def _double(bits: int) -> Fraction:
    return Fraction(struct.unpack("<d", struct.pack("<Q", bits))[0])


def single_bits(text: str) -> int:
    """The float32 nearest to the exact decimal, ties to even -- exact arithmetic, one rounding."""
    value = Fraction(Decimal(text))
    if value == 0:
        return 0
    near = float(value)
    start = struct.unpack("<I", struct.pack("<f", near))[0] if near < 3.4028234e38 else 0x7F7FFFFF
    best: "tuple[tuple[Fraction, int], int] | None" = None
    for bits in (start - 1, start, start + 1):
        if bits < 0 or bits > 0x7F800000:
            continue
        # infinity competes as if it were the next value, 2**128 (IEEE 754 §4.3.1).
        candidate = Fraction(2) ** 128 if bits == 0x7F800000 else _single(bits)
        key = (abs(candidate - value), bits & 1)
        if best is None or key < best[0]:
            best = (key, bits)
    assert best is not None
    return best[1]


def exact(value: Fraction) -> str:
    """The exact decimal expansion of a dyadic rational."""
    text = format(Decimal(value.numerator) / Decimal(value.denominator), "f")
    return text if "." in text else text + ".0"


def nudge(text: str, up: bool) -> str:
    """The decimal a hair above ``text``, or a hair below it."""
    if up:
        return text + "0000000001"
    digits = list(text)
    at = len(digits) - 1
    while digits[at] in ".0":
        if digits[at] == "0":
            digits[at] = "9"
        at -= 1
    digits[at] = str(int(digits[at]) - 1)
    return "".join(digits) + "9999999999"


def corpus(seed: int = 1, count: int = 6000) -> "list[tuple[str, str]]":
    """``(decimal text, kind)``: ``d`` a double, ``f`` a ``ع٣٢`` binding, ``c`` a literal cast to ``ع٣٢``."""
    rng = random.Random(seed)
    found: "list[tuple[str, str]]" = []

    def add(text: str, kind: str = "d") -> None:
        if "." not in text and "e" not in text:
            text += ".0"
        found.append((text, kind))

    def digits(n: int) -> str:
        return str(rng.randint(1, 9)) + "".join(rng.choice("0123456789") for _ in range(n - 1))

    for text in FIXED_DOUBLES:
        add(text)
    for text in FIXED_SINGLES:
        add(text, "f")
        add(text, "c")
    each = max(1, count // 12)
    for _ in range(each * 2):          # random digits and exponents
        body = digits(rng.randint(1, 40))
        cut = rng.randint(1, len(body))
        add(body[:cut] + "." + (body[cut:] or "0") + "e%d" % rng.randint(-350, 320))
    for _ in range(each):              # plain decimals
        add(digits(rng.randint(1, 25)) + "." + "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 30))))
    for _ in range(each):              # the shortest repr of a random double must read back as itself
        bits = rng.getrandbits(63)
        if (bits >> 52) != 0x7FF:
            add(repr(struct.unpack("<d", struct.pack("<Q", bits))[0]))
    for _ in range(each):              # exactly halfway between neighbouring doubles, and a hair off
        bits = rng.getrandbits(63)
        if (bits >> 52) < 0x7FE:
            middle = exact((_double(bits) + _double(bits + 1)) / 2)
            add(middle)
            add(nudge(middle, True))
            add(nudge(middle, False))
    for _ in range(each):              # subnormals
        bits = rng.getrandbits(rng.randint(1, 52))
        middle = exact((_double(bits) + _double(bits + 1)) / 2)
        add(middle)
        add(nudge(middle, True))
        add(nudge(middle, False))
        add(repr(float(_double(bits + 1))))
    for _ in range(each // 4):         # more significant digits than the lexer keeps (800)
        add(digits(rng.randint(801, 1100)) + "e%d" % rng.randint(-1300, -480))
        add("0." + "0" * rng.randint(0, 300) + digits(rng.randint(801, 900)))
    for _ in range(each):              # the top and the bottom of the range
        add("%d.%se%d" % (rng.randint(1, 9), digits(rng.randint(1, 20)),
                          rng.choice([306, 307, 308, 309, -322, -323, -324, -325, -308, -307])))
    for _ in range(each):              # ع٣٢: random decimals
        add("%d.%se%d" % (rng.randint(1, 9), digits(rng.randint(1, 20)), rng.randint(-48, 39)), rng.choice("fc"))
    for _ in range(each):              # ع٣٢: halfway between neighbouring singles -- the double-rounding traps
        bits = rng.getrandbits(31)
        if (bits >> 23) >= 0xFE:
            continue
        middle = (_single(bits) + _single(bits + 1)) / 2
        kind = rng.choice("fc")
        add(exact(middle), kind)
        # within half a double ulp of it, the double lands *on* the halfway point and a second rounding goes wrong.
        ulp = abs(_double(double_bits(exact(middle)) + 1) - middle)
        for offset in (ulp / 4, -ulp / 4, ulp / 2, -ulp / 2):
            add(exact(middle + offset), kind)
    return found


def spelling(text: str, index: int) -> str:
    """The عين spelling: every third literal in Arabic-Indic digits (half of those with «٫»), some with «_»."""
    head, _, rest = text.partition(".")
    if index % 5 == 0 and rest and len(head) > 3:
        text = head[:2] + "_" + head[2:] + "." + rest
    if index % 3 == 0:
        text = text.translate(ARABIC)
        if index % 2:
            text = text.replace(".", "٫")
    return text


def program(literals: "list[tuple[str, str]]") -> "tuple[str, list[str]]":
    """A عين source printing each literal's bits in hex, and the lines Python says it must print."""
    lines: "list[str]" = []
    expect: "list[str]" = []
    for index, (text, kind) in enumerate(literals):
        if index % 200 == 0:
            if index:
                lines.append("}")
            lines.append("دالة ج%d() {" % (index // 200))
        negative = index % 7 == 0
        written = ("-" if negative else "") + spelling(text, index)
        if kind == "d":
            lines.append('    اطبع("{@بتات(%s):x}")' % written)
            expect.append("%x" % (double_bits(text) | (1 << 63 if negative else 0)))
            continue
        if kind == "f":
            lines.append("    خلي س%d: ع٣٢ = %s" % (index, written))
            lines.append('    اطبع("{@بتات(س%d):x}")' % index)
        else:
            lines.append('    اطبع("{@بتات(%s زي ع٣٢):x}")' % written)
        expect.append("%x" % (single_bits(text) | (1 << 31 if negative else 0)))
    lines.append("}")
    lines.append("دالة ابدأ() {")
    for group in range((len(literals) + 199) // 200):
        lines.append("    ج%d()" % group)
    lines.append("}")
    return "\n".join(lines) + "\n", expect


def differences(literals: "list[tuple[str, str]]", expect: "list[str]", stdout: str) -> "list[str]":
    got = stdout.replace("\r\n", "\n").split("\n")
    if got and got[-1] == "":
        got.pop()
    bad = []
    if len(got) != len(expect):
        bad.append("عدد السطور %d مش %d" % (len(got), len(expect)))
    for (text, kind), have, want in zip(literals, got, expect):
        if have != want:
            bad.append("%s %s: طلع %s والمفروض %s" % ("ع٦٤" if kind == "d" else "ع٣٢", text[:70], have, want))
    return bad


def main(argv: "list[str]") -> int:
    def option(name: str, default: str) -> str:
        return argv[argv.index(name) + 1] if name in argv else default

    here = os.path.dirname(os.path.abspath(__file__))
    project = os.path.dirname(os.path.dirname(here))
    target = option("--target", "ماك-arm64" if sys.platform == "darwin" else "arm64")
    flags = ["-O1"] if "-O1" in argv else []
    literals = corpus(int(option("--seed", "1")), int(option("--count", "6000")))
    source, expect = program(literals)
    with tempfile.TemporaryDirectory(prefix="ain-float-literals-") as tmp:
        path = os.path.join(tmp, "قيم.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(tmp, "قيم.wasm" if target.startswith("واسم") else "قيم.exe")
        env = {k: v for k, v in os.environ.items() if k not in ("LANG", "LC_ALL")}
        done = subprocess.run([argv[0], "ابني", path, "--مكتبة", os.path.join(project, "مكتبة"), "--هدف", target,
                               *flags, "--ناتج", out], capture_output=True, env=env)
        if done.returncode != 0:
            print(done.stderr.decode("utf-8", "replace")[:2000])
            return 2
        command = ["node", "--no-warnings", os.path.join(here, "c32", "wasi_host.mjs"), out] if target.startswith("واسم") else [out]
        ran = subprocess.run(command, capture_output=True)
    bad = differences(literals, expect, ran.stdout.decode("utf-8", "replace"))
    for row in bad[:12]:
        print(row)
    print("قيم حرفية: %d (ع٦٤ %d، ع٣٢ %d)، غلط: %d" % (
        len(literals), sum(kind == "d" for _, kind in literals), sum(kind != "d" for _, kind in literals), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
