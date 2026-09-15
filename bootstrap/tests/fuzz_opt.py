"""M10-B -- differential fuzzer for the optimizer: random عين programs, -O0 against -O1.

    python bootstrap/tests/fuzz_opt.py AIN.exe [--seeds 0:200] [--row arm64|ريسك٣٢|أرم٣٢|أرم٣٢-م٠] [--keep DIR]

Every seed gives one deterministic program: a few functions over ص٦٤/ص٣٢/ط٨ values, slices of a
heap buffer, a small struct, loops (``لكل`` and ``طول ما``), branches, calls, wrapping and checked
arithmetic, and indexes that are *usually* in bounds.  Checked overflow and out-of-bounds are allowed
to happen: a trap is an outcome like any other and must be identical (message, exit code, output
before it).  The program prints running checksums, so a miscompiled value shows up as a different
line, not just a different exit code.

The oracle is the same compiler at -O0 (the tree generator for arm64, the unoptimized low IR for
the 32-bit rows), so this finds optimizer bugs, not front-end ones.  A differing seed is written to
``--keep`` with both outputs for bisecting with ``--من_غير``.
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(HERE))
LIBRARY = os.path.join(PROJECT, "مكتبة")
DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

QEMU = {
    "ريسك٣٢": [r"C:\Program Files\qemu\qemu-system-riscv32.exe", "-M", "virt", "-bios", "none"],
    "أرم٣٢": [r"C:\Program Files\qemu\qemu-system-arm.exe", "-M", "mps2-an385"],
    "أرم٣٢-م٠": [r"C:\Program Files\qemu\qemu-system-arm.exe", "-M", "mps2-an385"],
}


def ar(n: int) -> str:
    """A decimal literal in Arabic-Indic digits (negative through unary minus)."""
    return ("-" if n < 0 else "") + str(abs(n)).translate(DIGITS)


class Gen:
    def __init__(self, seed: int) -> None:
        self.r = random.Random(seed)
        self.lines: "list[str]" = []
        self.funcs: "list[tuple[str, int]]" = []   # (name, number of ص٦٤ params)
        self.box = "ب"                              # `ب` في الدوال مؤشر، وفي ابدأ قيمة
        self.readonly: "set[str]" = set()

    def emit(self, depth: int, text: str) -> None:
        self.lines.append("    " * depth + text)

    # ── expressions (always ص٦٤ unless said) ──
    def atom(self, vars_: "list[str]") -> str:
        r = self.r
        k = r.random()
        if k < 0.35 and vars_:
            return r.choice(vars_)
        if k < 0.55:
            return ar(r.choice([0, 1, 2, 3, 7, 8, 15, 16, 31, 63, 64, 100, 255, 1000, -1, -7, 123456789]))
        if k < 0.65:
            return "(ش[((%s & ٢٥٥) زي مقاس) %% ش.طول])" % self.expr(vars_, 1)
        if k < 0.72:
            return "(ب.س +% ب.ص)"
        if k < 0.80 and vars_:
            return "(((%s & ٦٥٥٣٥) زي ص٣٢) زي ص٦٤)" % r.choice(vars_)
        if k < 0.86 and vars_:
            return "(((%s & ٢٥٥) زي ط٨) زي ص٦٤)" % r.choice(vars_)
        return ar(r.randint(-50, 50))

    def expr(self, vars_: "list[str]", depth: int) -> str:
        r = self.r
        if depth <= 0 or r.random() < 0.3:
            return self.atom(vars_)
        a = self.expr(vars_, depth - 1)
        b = self.expr(vars_, depth - 1)
        op = r.choice(["+%", "-%", "*%", "+", "-", "&", "|", "^", "<<", ">>", "/", "%", "min", "if"] + (["call"] if self.funcs else []))
        if op in ("<<", ">>"):
            return "(%s %s ((%s & ٦٣) زي ط٦٤))" % (a, op, b)
        if op in ("/", "%"):
            return "(%s %s %s)" % (a, op, ar(r.choice([1, 2, 3, 7, 10, 16, -3])))
        if op == "min":
            return "(لو %s < %s { %s } والا { %s })" % (a, b, a, b)
        if op == "call" and self.funcs:
            name, n = r.choice(self.funcs)
            args = ", ".join(self.expr(vars_, depth - 2) for _ in range(n))
            box = "&ب" if self.box == "&ب" else "ب"
            return "%s(%s، ش، %s)" % (name, args.replace(", ", "، "), box) if n else "%s(ش، %s)" % (name, box)
        if op == "if":
            return "(لو %s ≥ %s { %s } والا { %s })" % (a, b, b, a)
        return "(%s %s %s)" % (a, op, b)

    def cond(self, vars_: "list[str]") -> str:
        a = self.expr(vars_, 2)
        b = self.expr(vars_, 1)
        return "%s %s %s" % (a, self.r.choice(["<", "≤", ">", "≥", "==", "≠"]), b)

    # ── statements ──
    def block(self, vars_: "list[str]", depth: int, budget: int, loopvar: bool) -> None:
        r = self.r
        local = list(vars_)
        for _ in range(r.randint(1, budget)):
            k = r.random()
            if k < 0.25:
                name = "م%d" % len(self.lines)
                self.emit(depth, "حط %s: ص٦٤ = %s" % (name, self.expr(local, 3)))
                local.append(name)
            elif k < 0.45 and [x for x in local if x not in self.readonly]:
                v = r.choice([x for x in local if x not in self.readonly])
                self.emit(depth, "%s = %s" % (v, self.expr(local, 3)))
            elif k < 0.55:
                self.emit(depth, "ش[((%s & ٢٥٥) زي مقاس) %% ش.طول] = %s" % (self.expr(local, 2), self.expr(local, 2)))
            elif k < 0.60:
                # أحيانا بره الحدود عن قصد: الفخ نتيجة زي أي نتيجة.
                self.emit(depth, "ش[((%s & ٢٥٥) زي مقاس) %% (ش.طول + ٢)] = %s" % (self.expr(local, 1), self.expr(local, 1)))
            elif k < 0.68:
                self.emit(depth, "ب.س = ب.س +%% %s" % self.expr(local, 2))
            elif k < 0.78 and depth < 4:
                self.emit(depth, "لو %s {" % self.cond(local))
                self.block(local, depth + 1, max(1, budget // 2), loopvar)
                if r.random() < 0.5:
                    self.emit(depth, "} والا {")
                    self.block(local, depth + 1, max(1, budget // 2), loopvar)
                self.emit(depth, "}")
            elif k < 0.88 and depth < 3:
                i = "ي%d" % len(self.lines)
                self.readonly.add("(%s زي ص٦٤)" % i)
                self.emit(depth, "لكل %s في ٠..%s {" % (i, ar(r.randint(0, 12))))
                self.block(local + ["(%s زي ص٦٤)" % i], depth + 1, max(1, budget // 2), True)
                self.emit(depth, "}")
            elif k < 0.94 and depth < 3:
                c = "ع%d" % len(self.lines)
                self.readonly.add(c)
                self.emit(depth, "حط %s: ص٦٤ = %s" % (c, ar(r.randint(0, 9))))
                self.emit(depth, "طول ما %s > ٠ {" % c)
                self.emit(depth + 1, "%s -= ١" % c)
                self.block(local + [c], depth + 1, max(1, budget // 2), True)
                self.emit(depth, "}")
            elif local:
                self.emit(depth, 'اطبع("{%s}")' % r.choice(local))

    def program(self) -> str:
        r = self.r
        self.lines = ["//! مولّد fuzz_opt.py", "",
                      "نوع علبة {", "    س: ص٦٤", "    ص: ص٦٤", "}", ""]
        for f in range(r.randint(1, 4)):
            n = r.randint(0, 3)
            name = "د%d" % f
            params = ["أ%d" % i for i in range(n)]
            sig = "، ".join("%s: ص٦٤" % p for p in params)
            sig = (sig + "، " if sig else "") + "ش: []ص٦٤، ب: &علبة"
            self.emit(0, "دالة %s(%s): ص٦٤ {" % (name, sig))
            locals_ = []
            for p in params:
                self.emit(1, "حط ل%s = %s" % (p, p))
                locals_.append("ل" + p)
            self.block(locals_, 1, 6, False)
            self.emit(1, "رجّع %s" % self.expr(locals_, 3))
            self.emit(0, "}")
            self.emit(0, "")
            self.funcs.append((name, n))
        self.box = "&ب"
        self.emit(0, "دالة ابدأ(): فاضي والا مشكلة_ذاكرة {")
        self.emit(1, "خلي ش = نظام.مخصص_عمومي.احجز[ص٦٤](%s)؟" % ar(r.randint(1, 24)))
        self.emit(1, "لكل ي في ٠..ش.طول { ش[ي] = (ي زي ص٦٤) * ٣ }")
        self.emit(1, "حط ب = علبة { س: %s، ص: %s }" % (ar(r.randint(-9, 9)), ar(r.randint(-9, 9))))
        vars_ = []
        for i in range(r.randint(1, 4)):
            self.emit(1, "حط و%d: ص٦٤ = %s" % (i, ar(r.randint(-100, 100))))
            vars_.append("و%d" % i)
        self.block(vars_, 1, 10, False)
        self.emit(1, "حط مجموع: ص٦٤ = ب.س +% ب.ص")
        self.emit(1, "لكل ي في ٠..ش.طول { مجموع = مجموع *% ٣١ +% ش[ي] }")
        for v in vars_:
            self.emit(1, "مجموع = مجموع *%% ٣١ +%% %s" % v)
        self.emit(1, 'اطبع("مجموع {مجموع}")')
        self.emit(0, "}")
        return "\n".join(self.lines) + "\n"


def run(ain: str, source: str, out: str, row: str, flags: "list[str]") -> "tuple[str, bytes]":
    target = [] if row == "arm64" else ["--هدف", row]
    if os.path.exists(out):
        os.remove(out)
    built = subprocess.run([ain, "ابني", source, "--مكتبة", LIBRARY, *target, *flags, "--ناتج", out],
                           capture_output=True, timeout=300)
    if built.returncode != 0 or not os.path.exists(out):
        return "build", built.stderr[-2000:]
    if row == "arm64":
        cmd = [out]
    else:
        cmd = QEMU[row] + ["-kernel", out, "-display", "none", "-serial", "null", "-monitor", "none",
                           "-semihosting-config", "enable=on,target=native"]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "timeout", b""
    norm = lambda b: b.replace(b"\r\n", b"\n")
    return "ran", b"rc=%d\n" % (done.returncode & 255) + norm(done.stdout) + b"\n--\n" + norm(done.stderr)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("ain")
    ap.add_argument("--seeds", default="0:100")
    ap.add_argument("--row", default="arm64")
    ap.add_argument("--keep", default="")
    ap.add_argument("--flags", default="-O1")
    args = ap.parse_args()
    lo, hi = (int(x) for x in args.seeds.split(":"))
    tmp = tempfile.mkdtemp(prefix="ain-fuzz-")
    differ = builds = 0
    for seed in range(lo, hi):
        src = os.path.join(tmp, "ف%d.عين" % seed)
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(Gen(seed).program())
        k0, o0 = run(args.ain, src, os.path.join(tmp, "o0.exe" if args.row == "arm64" else "o0.elf"), args.row, [])
        if k0 != "ran":
            builds += 1
            if builds <= 3:
                print("seed %d: -O0 %s\n%s" % (seed, k0, o0.decode("utf-8", "replace")[:600]))
            continue
        k1, o1 = run(args.ain, src, os.path.join(tmp, "o1.exe" if args.row == "arm64" else "o1.elf"), args.row,
                     args.flags.split())
        if (k0, o0) != (k1, o1):
            differ += 1
            print("DIFF seed %d (%s)" % (seed, k1))
            if args.keep:
                os.makedirs(args.keep, exist_ok=True)
                with open(os.path.join(args.keep, "ف%d.عين" % seed), "w", encoding="utf-8", newline="\n") as h:
                    h.write(open(src, encoding="utf-8").read())
                with open(os.path.join(args.keep, "ف%d.o0" % seed), "wb") as h:
                    h.write(o0)
                with open(os.path.join(args.keep, "ف%d.o1" % seed), "wb") as h:
                    h.write(o1)
    print("seeds %d..%d: differ %d, -O0 build/run problems %d" % (lo, hi, differ, builds))
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
