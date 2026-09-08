"""يقارن خرج ``مترجم/اختبارات/كسور/فرق_الكسور.عين`` ببايثون.

Reads the tool's output on stdin (or from a path) and checks every line:

* ``بتات|أقصر|.٠|.١|.٢|.٣|.٦|.١٧`` -- a double: the shortest form must equal
  :func:`repr` and each ``.n`` must equal ``"%.nf"``;
* ``بتات|أقصر`` -- a double, shortest only;
* ``بتات|أقصر|.٢|.٦`` -- a double, three of the columns;
* ``مبتات|أقصر`` -- a **float32**: Python has no float32 ``repr``, so the
  shortest round-tripping form is derived here with Python's own correctly
  rounded ``%.*e`` and re-rendered with عين's fixed/scientific rule.

Every value is also parsed back and its bits compared with the original, which
is the round-trip property stated in ``مترجم/سجل-الكسور.md``.
"""

from __future__ import annotations

import struct
import sys


#: اللي عين بتطبعه للقيم اللي مش أرقام (شوف مترجم/سجل-الكسور.md).
INF_NAME = "لانهاية"
NAN_NAME = "مش رقم"


def bits_to_double(b: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", b))[0]


def bits_to_single(b: int) -> float:
    return struct.unpack("<f", struct.pack("<I", b))[0]


def single_bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]


def render(digits: str, exp10: int, neg: bool) -> str:
    """عين's rule: fixed when -4 <= exp10 < 16, else scientific."""
    sign = "-" if neg else ""
    if -4 <= exp10 < 16:
        if exp10 >= 0:
            if len(digits) < exp10 + 1:
                ip = digits + "0" * (exp10 + 1 - len(digits))
                fp = "0"
            else:
                ip = digits[: exp10 + 1]
                fp = digits[exp10 + 1 :] or "0"
            return sign + ip + "." + fp
        return sign + "0." + "0" * (-exp10 - 1) + digits
    mant = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
    return f"{sign}{mant}e{'+' if exp10 >= 0 else '-'}{abs(exp10):02d}"


def shortest_single(bits: int) -> str:
    """The shortest decimal that round-trips as a float32, rendered عين-style."""
    x = bits_to_single(bits)
    neg = bits >> 31 == 1
    if x == 0.0:
        return ("-" if neg else "") + "0.0"
    for p in range(1, 10):
        text = "%.*e" % (p - 1, abs(x))
        try:
            # التقريب لخانة واحدة ممكن يعدّي أكبر ع٣٢ — ساعتها مش هو المطلوب.
            back = single_bits(float(text) * (-1 if neg else 1))
        except OverflowError:
            continue
        if back != bits:
            continue
        mant, _, exp = text.partition("e")
        digits = mant.replace(".", "").rstrip("0") or "0"
        return render(digits, int(exp), neg)
    raise AssertionError(f"no shortest float32 for {bits:08x}")


def main(argv: list[str]) -> int:
    stream = open(argv[1], encoding="utf-8") if len(argv) > 1 else sys.stdin
    counts = {"double": 0, "single": 0, "special": 0}
    bad: list[str] = []
    checked_fixed = 0
    for lineno, line in enumerate(stream, 1):
        line = line.rstrip("\n").rstrip("\r")
        if not line:
            continue
        parts = line.split("|")
        head = parts[0]
        if head.startswith("م"):
            bits = int(head[1:], 16)
            want = shortest_single(bits)
            if parts[1] != want:
                bad.append(f"{lineno}: ع٣٢ {bits:08x} got={parts[1]} want={want}")
            elif single_bits(float(parts[1])) != bits:
                bad.append(f"{lineno}: ع٣٢ {bits:08x} round-trip {parts[1]}")
            counts["single"] += 1
            continue
        bits = int(head, 16)
        x = bits_to_double(bits)
        if (bits >> 52) & 0x7FF == 0x7FF:
            # مالانهاية و«مش رقم»: أسامي عربية، مش أرقام تتقارن بـrepr.
            mantissa = bits & ((1 << 52) - 1)
            want = NAN_NAME if mantissa else (
                ("-" if bits >> 63 else "") + INF_NAME
            )
            for column in range(1, len(parts)):
                if parts[column] != want:
                    bad.append(
                        f"{lineno}: ع٦٤ {bits:016x} got={parts[column]} want={want}"
                    )
            counts["special"] += 1
            continue
        want = repr(x)
        if parts[1] != want:
            bad.append(f"{lineno}: ع٦٤ {bits:016x} got={parts[1]} want={want}")
        elif struct.unpack("<Q", struct.pack("<d", float(parts[1])))[0] != bits:
            bad.append(f"{lineno}: ع٦٤ {bits:016x} round-trip {parts[1]}")
        counts["double"] += 1
        if len(parts) == 8:
            for column, prec in enumerate((0, 1, 2, 3, 6, 17), start=2):
                w = "%.*f" % (prec, x)
                if parts[column] != w:
                    bad.append(
                        f"{lineno}: ع٦٤ {bits:016x} .{prec} "
                        f"got={parts[column]} want={w}"
                    )
                checked_fixed += 1
        elif len(parts) == 4:
            for column, prec in ((2, 2), (3, 6)):
                w = "%.*f" % (prec, x)
                if parts[column] != w:
                    bad.append(
                        f"{lineno}: ع٦٤ {bits:016x} .{prec} "
                        f"got={parts[column]} want={w}"
                    )
                checked_fixed += 1
        if len(bad) > 40:
            break
    print(
        f"قارنّا {counts['double']} قيمة ع٦٤ و{counts['single']} قيمة ع٣٢ "
        f"و{counts['special']} قيمة مش رقم، "
        f"و{checked_fixed} تنسيق «.ن» — الاختلافات: {len(bad)}"
    )
    for row in bad[:40]:
        print("  " + row)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
