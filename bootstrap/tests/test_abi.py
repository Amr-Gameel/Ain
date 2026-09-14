"""M8's ABI acceptance: a C harness calling into ``@تصدير`` functions of every shape.

The roadmap asks for this twice.  M8: "``tests/abi/`` gains a C harness calling
*into* ``@تصدير`` functions of every signature shape."  R-4 (Windows arm64
calling-convention mistakes): aggregates of every size, HFAs, indirect results,
varargs -- "and a C harness calling in both directions".  clang is the oracle:
whatever it does with a C signature is, by definition, the platform's C ABI,
and ``@نداء(عين) == @نداء(سي)`` (Part 4 §17) says عين must do the same.

How it is built
---------------
One generated عين program and one generated C DLL (``abi_c.dll``, clang,
``-nostdlib``).  Neither side is hand-written: a table of *shapes* below is the
single source, so both sides always agree on what a signature is.

Every scalar leaf of every argument and every return value is a distinct
literal, and **the receiving side checks it**: a callee checks its arguments,
a caller checks the return.  A mismatch calls ``c_fail(side, path, shape,
leaf)``, which prints one ``ABI-FAIL`` line.  Three paths per shape:

1. **C → عين** -- the DLL finds ``ain_sN`` in the main module with
   ``GetProcAddress(GetModuleHandleW(NULL))`` and calls it: the export table
   and the عين callee's prologue.
2. **عين → C, imported** -- عين calls ``c_sN`` through ``بره "abi_c"`` (the
   IAT call sequence).
3. **عين → C, through a pointer** -- C hands ``c_sN`` to ``ain_pN``, whose
   parameter is a ``دالة(…)`` pointer; عين calls it (the indirect-call
   sequence, where the target lives in a register next to the arguments).

Plus two families that the three paths cannot express:

* **Varargs** (عين → C): C reads them with ``va_arg``, so the promotions of
  Part 4 §17 and "floats travel in ``x`` registers" are checked by C itself.
* **Dirty upper bits.**  Neither Windows ABI promises anything above a narrow
  integer's width, and clang does not extend.  So C calls عين exports through a
  pointer typed with ``u64`` parameters, passing garbage above the narrow value
  (and a *zero*-extended negative, which عين must sign-extend itself); and C
  functions typed to return ``u64`` are imported as returning ``ص٨``/``منطقي``.
  A ``منطقي`` is one byte (``_Bool``): ``0xFF…00`` is false.

``test_the_harness_catches_wrong_values`` mutates two expected literals and
checks that exactly those two failures are reported -- a green run from a
harness that cannot fail would prove nothing.

Linux (M15 W-10)
----------------
The same shapes, with the C side as ``libabi_c.so`` (clang, ``-nostdlib``, output
through a two-line ``write`` syscall stub) and the عين side a dynamic ELF image
importing it (W-9).  An executable exports nothing, so C cannot look عين up by
name: عين hands every ``ain_*`` function to C through ``c_set_*`` setters first
-- the same values, just delivered as pointers.  x86-64 (SysV) runs on
``ainbox``; arm64 (AAPCS64, whose varargs follow the fixed rules) runs under WSL.
"""

from __future__ import annotations

import os
import re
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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

# --------------------------------------------------------------------------- #
# الأنواع                                                                      #
# --------------------------------------------------------------------------- #

_AR_DIGITS = str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩٫")


def ar(n: "int | str") -> str:
    return str(n).translate(_AR_DIGITS)


class Scalar:
    def __init__(self, ain: str, c: str, kind: str, size: int) -> None:
        self.ain, self.c, self.kind, self.size = ain, c, kind, size

    def promoted_c(self) -> str:
        """The type ``va_arg`` must name after C's default promotions."""
        if self.kind == "f":
            return "double"
        if self.kind == "b" or self.size < 4:
            return "int"
        return self.c


I8 = Scalar("ص٨", "i8", "i", 1)
I16 = Scalar("ص١٦", "i16", "i", 2)
I32 = Scalar("ص٣٢", "i32", "i", 4)
I64 = Scalar("ص٦٤", "i64", "i", 8)
U8 = Scalar("ط٨", "u8", "u", 1)
U16 = Scalar("ط١٦", "u16", "u", 2)
U32 = Scalar("ط٣٢", "u32", "u", 4)
U64 = Scalar("ط٦٤", "u64", "u", 8)
USIZE = Scalar("مقاس", "u64", "u", 8)
ISIZE = Scalar("فرق", "i64", "i", 8)
F32 = Scalar("ع٣٢", "float", "f", 4)
F64 = Scalar("ع٦٤", "double", "d", 8)
BOOL = Scalar("منطقي", "_Bool", "b", 1)
SCALARS = (I8, I16, I32, I64, U8, U16, U32, U64, USIZE, ISIZE, F32, F64, BOOL)


class Array:
    def __init__(self, elem: "Scalar | Struct", n: int) -> None:
        self.elem, self.n = elem, n


class Struct:
    def __init__(self, fields: list, union: bool = False) -> None:
        self.fields, self.union = fields, union
        self.index = 0  # بيتحط لما النوع يتسجّل

    @property
    def ain(self) -> str:
        return "هيكل_" + ar(self.index)

    @property
    def c(self) -> str:
        return "S%d" % self.index


def S(*fields) -> Struct:
    return Struct(list(fields))


def U(*fields) -> Struct:
    return Struct(list(fields), union=True)


def ain_type(t) -> str:
    if isinstance(t, Array):
        return "[%s]%s" % (ar(t.n), ain_type(t.elem))
    return t.ain


# --------------------------------------------------------------------------- #
# الأشكال                                                                      #
# --------------------------------------------------------------------------- #

class Shape:
    """A signature: parameters, a return type (``None`` = no value), varargs."""

    def __init__(self, params: list, ret, varargs: "list | None" = None) -> None:
        self.params, self.ret, self.varargs = params, ret, varargs
        self.index = 0
        self.arg_values: list = []
        self.var_values: list = []
        self.ret_value = None


class DirtyArgs:
    """C calls ``ain_dN`` through a pointer whose parameters are all ``u64``."""

    def __init__(self, types: list, raws: list, expected: list) -> None:
        self.types, self.raws, self.expected = types, raws, expected
        self.index = 0


class DirtyRet:
    """A C function returning ``u64``, imported by عين as returning ``t``."""

    def __init__(self, t: Scalar, raw: int, expected) -> None:
        self.t, self.raw, self.expected = t, raw, expected
        self.index = 0


def byte_struct(n: int) -> Struct:
    return S(*([U8] * n))


def shapes() -> list:
    out: list = []
    # ١) كل سلّمي لوحده، رايح وراجع.
    for t in SCALARS:
        out.append(Shape([t], t))
    out.append(Shape([], None))
    out.append(Shape([I32], None))
    # ٢) سلّميات كتير: بتفيض على المكدس، وعدّادين السجلات مستقلين.
    out.append(Shape([I8, U16, I32, U64, U8, I16, U32, I64, I8, U16, I32, U8], I8))
    out.append(Shape([F32, F64] * 5, F32))
    out.append(Shape([F64] * 10, F64))
    out.append(Shape([I32, F64] * 9, F64))
    out.append(Shape([F32, U8, F64, I64] * 3, U32))
    out.append(Shape([BOOL] * 10, BOOL))
    # ٣) تجميعات بايتات بكل حجم: ≤ ١٦ في سجلين على arm64، و١/٢/٤/٨ بس في
    #    سجل على x64 (٣ و٥ و٦ و٧ بمؤشر)، والأكبر بنسخة ومؤشر.
    bytes_by_size = {}
    for n in list(range(1, 18)) + [20, 24, 31, 32, 40]:
        bytes_by_size[n] = byte_struct(n)
        out.append(Shape([bytes_by_size[n]], bytes_by_size[n]))
    # ٤) بمحاذاة وحشو، ومخلوطة صحيح وعشري.
    aligned = [
        S(U8, U32), S(U16, U64), S(U32, U32, U32), S(U64, U64), S(U64, U64, U64),
        S(I8, F64), S(F32, F64), S(F64, U64), S(BOOL, I16, I32), S(S(U64, U64), U8),
        S(F64, U64, F64), S(Array(U8, 5), U16),
    ]
    for t in aligned:
        out.append(Shape([t], t))
        out.append(Shape([F64, t, I8], t))
    # ٥) التجميعات العشرية المتجانسة (HFA): ١ لـ٤ في سجلات v، و٥ مش HFA.
    hfa_f = {n: S(*([F32] * n)) for n in range(1, 6)}
    hfa_d = {n: S(*([F64] * n)) for n in range(1, 6)}
    for n in range(1, 6):
        out.append(Shape([hfa_f[n]], hfa_f[n]))
        out.append(Shape([hfa_d[n]], hfa_d[n]))
    nested = [S(S(F64, F64), F64), S(Array(F32, 4)), S(Array(F64, 2), F64),
              S(S(F32), S(F32, F32))]
    for t in nested:
        out.append(Shape([t], t))
    # ٦) اتحادات.
    for t in (U(U64, F64), U(F64, F64), U(Array(U32, 3), F64), U(F32, U32)):
        out.append(Shape([t], t))
    # ٧) المواضع: تجميعة مالهاش مكان في السجلات بتروح المكدس كلها.
    for n in (3, 9, 16, 17, 24):
        out.append(Shape([I32] * 7 + [bytes_by_size[n], U64], bytes_by_size[n]))
    out.append(Shape([F64] * 7 + [hfa_d[2], F64], hfa_d[2]))
    out.append(Shape([F64] * 6 + [hfa_f[4], F32], hfa_d[3]))
    out.append(Shape([U64] * 8 + [aligned[4]], aligned[4]))
    out.append(Shape([aligned[3]] * 4, aligned[4]))
    out.append(Shape([aligned[3]] * 5, aligned[3]))
    out.append(Shape([F32, aligned[3], F64, bytes_by_size[3], U8, hfa_d[3], I16,
                      bytes_by_size[17]], hfa_d[4]))
    # ٨) وسايط متغيرة (عين ← سي بس).
    out.append(Shape([I32], I32, varargs=[I32, F64, U64, F32, I8, BOOL, U16]))
    out.append(Shape([I32], I32, varargs=[F64] * 9))
    out.append(Shape([F64, I32], I32, varargs=[F64, I64, F64]))
    out.append(Shape([I32] * 7, I32, varargs=[F64, U64, F32]))
    out.append(Shape([F64], I32, varargs=[F64, F64, F64]))

    # ٩) البتات اللي فوق العرض.
    ones = 0xFFFF_FFFF_FFFF_FFFF
    junk = 0xA5A5_A5A5_A5A5_A5A5
    for t, v in ((I8, -93), (U8, 0xA3), (I16, -23_645), (U16, 0xA3B4),
                 (I32, -1_549_556_828), (U32, 0xA3B4_C5D6)):
        bits = v & ((1 << (8 * t.size)) - 1)
        for hi in (0, ones, junk):
            raw = (hi & ~((1 << (8 * t.size)) - 1) & ones) | bits
            out.append(DirtyArgs([t], [raw], [v]))
            out.append(DirtyRet(t, raw, v))
    for raw, v in ((0xFFFF_FFFF_FFFF_FF00, False), (0x100, False),
                   (0xA5A5_A5A5_A5A5_A501, True)):
        out.append(DirtyArgs([BOOL], [raw], [v]))
        out.append(DirtyRet(BOOL, raw, v))
    # ضيّقين على المكدس: الخامس على x64، والتاسع على arm64.
    out.append(DirtyArgs([U64] * 4 + [I16] + [U64] * 3 + [I8],
                         [1, 2, 3, 4, junk & ~0xFFFF | 0x8001, 6, 7, 8, junk & ~0xFF | 0x80],
                         [1, 2, 3, 4, -32_767, 6, 7, 8, -128]))
    for i, s in enumerate(out, 1):
        s.index = i
    return out


# --------------------------------------------------------------------------- #
# القيم                                                                        #
# --------------------------------------------------------------------------- #

class Values:
    def __init__(self) -> None:
        self.k = 0

    def of(self, t):
        if isinstance(t, Array):
            return [self.of(t.elem) for _ in range(t.n)]
        if isinstance(t, Struct):
            if t.union:
                return [self.of(t.fields[0])]
            return [self.of(f) for f in t.fields]
        self.k += 1
        k = self.k
        if t.kind == "b":
            return k % 3 != 0
        if t.kind == "f":
            return float(((k * 37) % 2001) - 1000) + (0.25, 0.5, 0.75, 0.125)[k % 4]
        if t.kind == "d":
            return float(((k * 7919) % 2_000_001) - 1_000_000) + (k % 16) / 16.0
        raw = [(k * 29 + i * 71 + 0x5B) & 0xFF for i in range(t.size)]
        raw[-1] = raw[-1] | 0x80 if k % 2 else raw[-1] & 0x7F
        if t.size == 8 and raw[-1] == 0x80 and not any(raw[:-1]):
            raw[0] = 1  # مش أصغر ص٦٤: الحرفية بتاعته مش بتتكتب من غير تحويل
        return int.from_bytes(bytes(raw), "little", signed=(t.kind == "i"))


def leaves(t, value, ain_path: str, c_path: str) -> list:
    """(مسار عين، مسار سي، النوع السلّمي، القيمة) لكل ورقة."""
    if isinstance(t, Array):
        out = []
        for i, v in enumerate(value):
            out += leaves(t.elem, v, "%s[%s]" % (ain_path, ar(i)), "%s[%d]" % (c_path, i))
        return out
    if isinstance(t, Struct):
        out = []
        fields = t.fields[:1] if t.union else t.fields
        for i, (f, v) in enumerate(zip(fields, value)):
            out += leaves(f, v, "%s.ح%s" % (ain_path, ar(i)), "%s.f%d" % (c_path, i))
        return out
    return [(ain_path, c_path, t, value)]


def ain_lit(t, v) -> str:
    if isinstance(t, Array):
        return "[%s]" % "، ".join(ain_lit(t.elem, x) for x in v)
    if isinstance(t, Struct):
        fields = t.fields[:1] if t.union else t.fields
        return "%s { %s }" % (t.ain, "، ".join(
            "ح%s: %s" % (ar(i), ain_lit(f, x)) for i, (f, x) in enumerate(zip(fields, v))))
    if t.kind == "b":
        return "صح" if v else "غلط"
    if t.kind in "fd":
        return ar(repr(v))
    return ar(v)


def c_init(t, v) -> str:
    if isinstance(t, Array):
        return "{%s}" % ", ".join(c_init(t.elem, x) for x in v)
    if isinstance(t, Struct):
        if t.union:
            return "{ .f0 = %s }" % c_init(t.fields[0], v[0])
        return "{%s}" % ", ".join(c_init(f, x) for f, x in zip(t.fields, v))
    if t.kind == "b":
        return "1" if v else "0"
    if t.kind == "f":
        return repr(v) + "f"
    if t.kind == "d":
        return repr(v)
    return "(%s)0x%xULL" % (t.c, v & ((1 << (8 * t.size)) - 1))


def c_lit(t, v) -> str:
    if isinstance(t, Struct):
        return "(%s)%s" % (t.c, c_init(t, v))
    return c_init(t, v)


def bump(t: Scalar, v):
    """قيمة غلط بقصد، لاختبار إن المسخّر نفسه بيمسك."""
    if t.kind == "b":
        return not v
    if t.kind in "fd":
        return v + 1.0
    return v + 1 if t.kind == "u" and v < (1 << (8 * t.size)) - 1 or t.kind == "i" and v < 0 else v - 1


# --------------------------------------------------------------------------- #
# التوليد                                                                      #
# --------------------------------------------------------------------------- #

SIDE_AIN, SIDE_C = 1, 2


def generate(mutate: "set[tuple[str, int, int]] | None" = None,
             platform: str = "windows") -> "tuple[str, str, list]":
    """(مصدر عين، مصدر سي، الأشكال). ``mutate``: {(الجهة، الشكل، الورقة)}.

    ``platform``: ``windows`` (DLL و``GetProcAddress``) أو ``linux`` (``.so`` ومحدّدات ``c_set_*``).
    """
    mutate = mutate or set()
    linux = platform == "linux"
    EXP = '__attribute__((visibility("default")))' if linux else "__declspec(dllexport)"
    all_shapes = shapes()
    structs: list[Struct] = []

    def register(t) -> None:
        if isinstance(t, Array):
            register(t.elem)
        elif isinstance(t, Struct) and t.index == 0:
            for f in t.fields:
                register(f)
            structs.append(t)
            t.index = len(structs)

    values = Values()
    for s in all_shapes:
        if isinstance(s, Shape):
            for t in s.params + ([s.ret] if s.ret else []):
                register(t)
            s.arg_values = [values.of(t) for t in s.params]
            s.var_values = [values.of(t) for t in (s.varargs or [])]
            s.ret_value = values.of(s.ret) if s.ret else None

    A: list[str] = []   # عين
    C: list[str] = []   # سي

    A.append("//! مولّد من `bootstrap/tests/test_abi.py` — ماتعدّلوش بالإيد.\n")
    for t in structs:
        if t.union:
            A.append("اتحاد %s { %s }" % (t.ain, "، ".join(
                "ح%s: %s" % (ar(i), ain_type(f)) for i, f in enumerate(t.fields))))
        else:
            A.append("@تخطيط(سي)\nنوع %s { %s }" % (t.ain, "، ".join(
                "ح%s: %s" % (ar(i), ain_type(f)) for i, f in enumerate(t.fields))))
    A.append("")

    C.append("/* مولّد من bootstrap/tests/test_abi.py — ماتعدّلوش بالإيد. */")
    C.append("#include <stdarg.h>")
    C.append("int _fltused = 0;")
    C.append("typedef signed char i8; typedef short i16; typedef int i32; typedef long long i64;")
    C.append("typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;")
    C.append("typedef unsigned long long u64; typedef void *HANDLE;")
    if linux:
        C.append(r"""
#if defined(__x86_64__)
__asm__(".text\n.globl ain_sys_write\nain_sys_write:\n mov $1, %eax\n syscall\n ret\n");
#elif defined(__aarch64__)
__asm__(".text\n.globl ain_sys_write\nain_sys_write:\n mov x8, #64\n svc #0\n ret\n");
#endif
long ain_sys_write(long fd, const char *p, long n);
void *memcpy(void *d, const void *s, unsigned long n) {
    unsigned char *a = d; const unsigned char *b = s;
    while (n--) *a++ = *b++;
    return d;
}
void *memset(void *d, int c, unsigned long n) {
    unsigned char *a = d;
    while (n--) *a++ = (unsigned char)c;
    return d;
}
static int fails, path;
static void put(const char *s) {
    const char *e = s;
    while (*e) e++;
    ain_sys_write(1, s, e - s);
}""")
    else:
        C.append("__declspec(dllimport) HANDLE __stdcall GetModuleHandleW(const unsigned short *);")
        C.append("__declspec(dllimport) void *__stdcall GetProcAddress(HANDLE, const char *);")
        C.append("__declspec(dllimport) HANDLE __stdcall GetStdHandle(u32);")
        C.append("__declspec(dllimport) int __stdcall WriteFile(HANDLE, const void *, u32, u32 *, void *);")
        C.append(r"""
static int fails, path;
static void put(const char *s) {
    u32 n = 0; const char *e = s;
    while (*e) e++;
    WriteFile(GetStdHandle((u32)-11), s, (u32)(e - s), &n, 0);
}""")
    C.append(r"""
static void putn(i64 v) {
    char b[24]; int i = 23; u64 u = v < 0 ? 0 - (u64)v : (u64)v;
    b[i] = 0;
    do { b[--i] = (char)('0' + u % 10); u /= 10; } while (u);
    if (v < 0) b[--i] = '-';
    put(b + i);
}
EXPORT void c_fail(i32 side, i32 p, i32 shape, i32 leaf) {
    fails++;
    put("ABI-FAIL side="); putn(side); put(" path="); putn(p);
    put(" shape="); putn(shape); put(" leaf="); putn(leaf); put("\n");
}
EXPORT i32 c_fails(void) { return fails; }
EXPORT void c_path(i32 p) { path = p; }
""".replace("EXPORT", EXP))
    for t in structs:
        body = []
        for i, f in enumerate(t.fields):
            if isinstance(f, Array):
                body.append("%s f%d[%d];" % (f.elem.c, i, f.n))
            else:
                body.append("%s f%d;" % (f.c, i))
        C.append("typedef %s { %s } %s;" % ("union" if t.union else "struct", " ".join(body), t.c))
    C.append("")

    imports: list[str] = [
        '    @اسم("c_fail") @آمن دالة فشل(جهة: ص٣٢، مسار: ص٣٢، شكل: ص٣٢، ورقة: ص٣٢)',
        '    @اسم("c_fails") @آمن دالة عدد_الأغلاط(): ص٣٢',
        '    @اسم("c_path") @آمن دالة حدد_المسار(م: ص٣٢)',
        '    @اسم("c_call_ain") @آمن دالة نادي_عين()',
    ]
    ain_calls: list[str] = []      # جوه `ابدأ`، مسار ٢
    c_calls: list[str] = []        # جوه `c_call_ain`
    setters: list[str] = []        # لينكس: جوه `ابدأ` قبل `نادي_عين`

    def expected(side: str, s, leaf: int, t: Scalar, v):
        return bump(t, v) if (side, s.index, leaf) in mutate else v

    def ain_checks(s, side_key: str, path: int, lv: list, indent: str) -> list:
        out = []
        for j, (ap, _cp, t, v) in enumerate(lv):
            e = expected(side_key, s, j, t, v)
            out.append("%sلو %s ≠ %s { فشل(١، %s، %s، %s) }"
                       % (indent, ap, ain_lit(t, e), ar(path), ar(s.index), ar(j)))
        return out

    def c_checks(s, side_key: str, lv: list, indent: str, path: str) -> list:
        out = []
        for j, (_ap, cp, t, v) in enumerate(lv):
            e = expected(side_key, s, j, t, v)
            out.append("%sif (%s != %s) c_fail(%d, %s, %d, %d);"
                       % (indent, cp, c_lit(t, e), SIDE_C, path, s.index, j))
        return out

    for s in all_shapes:
        n = s.index
        if isinstance(s, Shape):
            p_ain = ["م%s: %s" % (ar(i), ain_type(t)) for i, t in enumerate(s.params)]
            p_c = ["%s a%d" % (t.c, i) for i, t in enumerate(s.params)]
            ret_ain = (": " + ain_type(s.ret)) if s.ret else ""
            ret_c = s.ret.c if s.ret else "void"
            arg_leaves = []
            for i, (t, v) in enumerate(zip(s.params, s.arg_values)):
                arg_leaves += leaves(t, v, "م" + ar(i), "a%d" % i)
            ret_leaves = leaves(s.ret, s.ret_value, "ر", "r") if s.ret else []
            args_ain = "، ".join(ain_lit(t, v) for t, v in zip(s.params, s.arg_values))
            args_c = ", ".join(c_lit(t, v) for t, v in zip(s.params, s.arg_values))

            if s.varargs:
                # C: بيقرا بـva_arg بالترقيات.
                C.append("%s %s c_v%d(%s, ...) {" % (EXP, ret_c, n, ", ".join(p_c)))
                C.append("    va_list ap;")
                C.append("    va_start(ap, a%d);" % (len(s.params) - 1))
                C += c_checks(s, "c-arg", arg_leaves, "    ", "path")
                base = len(arg_leaves)
                for i, (t, v) in enumerate(zip(s.varargs, s.var_values)):
                    e = expected("c-arg", s, base + i, t, v)
                    C.append("    { %s x = va_arg(ap, %s); if (x != (%s)%s) c_fail(%d, path, %d, %d); }"
                             % (t.promoted_c(), t.promoted_c(), t.promoted_c(), c_lit(t, e),
                                SIDE_C, n, base + i))
                C.append("    va_end(ap);")
                C.append("    return %s;" % c_lit(s.ret, s.ret_value))
                C.append("}")
                imports.append('    @اسم("c_v%d") @آمن دالة سي_متغير_%s(%s، ...)%s'
                               % (n, ar(n), "، ".join(p_ain), ret_ain))
                A.append("دالة جرّب_%s() {" % ar(n))
                A.append("    على مسؤوليتي {")
                names = []
                for i, (t, v) in enumerate(zip(s.varargs, s.var_values)):
                    A.append("        خلي و%s: %s = %s" % (ar(i), t.ain, ain_lit(t, v)))
                    names.append("و" + ar(i))
                A.append("        خلي ر = سي_متغير_%s(%s)" % (ar(n), "، ".join([args_ain] + names)))
                A += ain_checks(s, "ain-ret", 2, ret_leaves, "        ")
                A.append("    }")
                A.append("}")
                ain_calls.append("    جرّب_%s()" % ar(n))
                continue

            # ── عين: المصدّرة (مسار ١)، والمستوردة، والمنادي بمؤشر (مسار ٣) ──
            if not linux:
                A.append('@تصدير @اسم("ain_s%d")' % n)
            A.append("دالة عين_ش_%s(%s)%s {" % (ar(n), "، ".join(p_ain), ret_ain))
            A.append("    على مسؤوليتي {")
            A += ain_checks(s, "ain-arg", 1, arg_leaves, "        ")
            A.append("    }")
            for i in range(len(s.params)):
                A.append("    _ = م%s" % ar(i))
            if s.ret:
                A.append("    رجّع %s" % ain_lit(s.ret, s.ret_value))
            A.append("}")
            imports.append('    @اسم("c_s%d") @آمن دالة سي_ش_%s(%s)%s'
                           % (n, ar(n), "، ".join(p_ain), ret_ain))
            fn_type = "دالة(%s)%s" % ("، ".join(ain_type(t) for t in s.params), ret_ain)
            for kind, path, caller in (("s", 2, "سي_ش_%s" % ar(n)), ("p", 3, "ف")):
                if kind == "s":
                    A.append("دالة جرّب_%s() {" % ar(n))
                else:
                    if not linux:
                        A.append('@تصدير @اسم("ain_p%d")' % n)
                    A.append("دالة عين_مؤشر_%s(ف: %s) {" % (ar(n), fn_type))
                A.append("    على مسؤوليتي {")
                if s.ret:
                    A.append("        خلي ر = %s(%s)" % (caller, args_ain))
                    A += ain_checks(s, "ain-ret", path, ret_leaves, "        ")
                else:
                    A.append("        %s(%s)" % (caller, args_ain))
                A.append("    }")
                A.append("}")
            ain_calls.append("    جرّب_%s()" % ar(n))

            # ── سي: المستوردة (مسار ٢ و٣)، والمنادي (مسار ١) ──
            C.append("%s %s c_s%d(%s) {"
                     % (EXP, ret_c, n, ", ".join(p_c) if p_c else "void"))
            C += c_checks(s, "c-arg", arg_leaves, "    ", "path")
            if s.ret:
                C.append("    return %s;" % c_lit(s.ret, s.ret_value))
            C.append("}")
            sig = "%s (*)(%s)" % (ret_c, ", ".join(t.c if not isinstance(t, Array) else "?"
                                                     for t in s.params) or "void")
            c_calls.append("    {")
            params_c = ", ".join(t.c for t in s.params) or "void"
            if linux:
                C.append("static %s (*F_s%d)(%s); static void (*G_p%d)(%s);" % (ret_c, n, params_c, n, sig))
                C.append("%s void c_set_s%d(%s (*f)(%s), void (*g)(%s)) { F_s%d = f; G_p%d = g; }"
                         % (EXP, n, ret_c, params_c, sig, n, n))
                imports.append('    @اسم("c_set_s%d") @آمن دالة سي_ضبط_ش_%s(ف: %s، ج: دالة(%s))'
                               % (n, ar(n), fn_type, fn_type))
                setters.append("    سي_ضبط_ش_%s(عين_ش_%s، عين_مؤشر_%s)" % (ar(n), ar(n), ar(n)))
                c_calls.append("        %s (*f)(%s) = F_s%d;" % (ret_c, params_c, n))
                c_calls.append("        void (*g)(%s) = G_p%d;" % (sig, n))
            else:
                c_calls.append("        %s (*f)(%s) = (%s)GetProcAddress(m, \"ain_s%d\");"
                               % (ret_c, params_c, sig, n))
                c_calls.append("        void (*g)(%s) = (void (*)(%s))GetProcAddress(m, \"ain_p%d\");"
                               % (sig, sig, n))
            c_calls.append("        if (!f || !g) c_fail(%d, 0, %d, -1);" % (SIDE_C, n))
            c_calls.append("        else {")
            c_calls.append("            path = 1;")
            if s.ret:
                c_calls.append("            %s r = f(%s);" % (ret_c, args_c))
                c_calls += c_checks(s, "c-ret", ret_leaves, "            ", "1")
            else:
                c_calls.append("            f(%s);" % args_c)
            c_calls.append("            path = 3;")
            c_calls.append("            g(c_s%d);" % n)
            c_calls.append("        }")
            c_calls.append("    }")

        elif isinstance(s, DirtyArgs):
            if not linux:
                A.append('@تصدير @اسم("ain_d%d")' % n)
            A.append("دالة عين_وسخ_%s(%s) {" % (ar(n), "، ".join(
                "م%s: %s" % (ar(i), t.ain) for i, t in enumerate(s.types))))
            for i, (t, v) in enumerate(zip(s.types, s.expected)):
                e = bump(t, v) if ("ain-arg", n, i) in mutate else v
                if t.kind == "b":
                    A.append("    لو م%s ≠ %s { فشل(١، ١، %s، %s) }" % (ar(i), ain_lit(t, e), ar(n), ar(i)))
                    A.append("    لو (م%s ≠ غلط) ≠ %s { فشل(١، ١، %s، %s) }"
                             % (ar(i), ain_lit(t, e), ar(n), ar(i)))
                else:
                    wide = "ص٦٤" if t.kind == "i" else "ط٦٤"
                    A.append("    لو م%s ≠ %s { فشل(١، ١، %s، %s) }" % (ar(i), ain_lit(t, e), ar(n), ar(i)))
                    A.append("    لو (م%s زي %s) ≠ %s { فشل(١، ١، %s، %s) }"
                             % (ar(i), wide, ain_lit(t, e), ar(n), ar(i)))
            A.append("}")
            params = ", ".join(["u64"] * len(s.types))
            c_calls.append("    {")
            if linux:
                C.append("static void (*F_d%d)(%s);" % (n, params))
                C.append("%s void c_set_d%d(void (*f)(%s)) { F_d%d = f; }" % (EXP, n, params, n))
                imports.append('    @اسم("c_set_d%d") @آمن دالة سي_ضبط_وسخ_%s(ف: دالة(%s))'
                               % (n, ar(n), "، ".join(t.ain for t in s.types)))
                setters.append("    سي_ضبط_وسخ_%s(عين_وسخ_%s)" % (ar(n), ar(n)))
                c_calls.append("        void (*f)(%s) = F_d%d;" % (params, n))
            else:
                c_calls.append("        void (*f)(%s) = (void (*)(%s))GetProcAddress(m, \"ain_d%d\");"
                               % (params, params, n))
            c_calls.append("        if (!f) c_fail(%d, 0, %d, -1); else f(%s);"
                           % (SIDE_C, n, ", ".join("0x%xULL" % r for r in s.raws)))
            c_calls.append("    }")

        elif isinstance(s, DirtyRet):
            C.append("%s u64 c_r%d(void) { return 0x%xULL; }" % (EXP, n, s.raw))
            imports.append('    @اسم("c_r%d") @آمن دالة سي_وسخ_%s(): %s' % (n, ar(n), s.t.ain))
            e = bump(s.t, s.expected) if ("ain-ret", n, 0) in mutate else s.expected
            for kind, path in (("s", 2), ("p", 3)):
                if kind == "s":
                    A.append("دالة جرّب_%s() {" % ar(n))
                    A.append("    خلي ر = سي_وسخ_%s()" % ar(n))
                else:
                    if not linux:
                        A.append('@تصدير @اسم("ain_q%d")' % n)
                    A.append("دالة عين_وسخ_مؤشر_%s(ف: دالة(): %s) {" % (ar(n), s.t.ain))
                    A.append("    خلي ر = ف()")
                A.append("    لو ر ≠ %s { فشل(١، %s، %s، ٠) }" % (ain_lit(s.t, e), ar(path), ar(n)))
                if s.t.kind == "b":
                    A.append("    لو (ر ≠ غلط) ≠ %s { فشل(١، %s، %s، ٠) }"
                             % (ain_lit(s.t, e), ar(path), ar(n)))
                else:
                    wide = "ص٦٤" if s.t.kind == "i" else "ط٦٤"
                    A.append("    لو (ر زي %s) ≠ %s { فشل(١، %s، %s، ٠) }"
                             % (wide, ain_lit(s.t, e), ar(path), ar(n)))
                A.append("}")
            ain_calls.append("    جرّب_%s()" % ar(n))
            c_calls.append("    {")
            if linux:
                C.append("static void (*G_q%d)(u64 (*)(void));" % n)
                C.append("%s void c_set_q%d(void (*g)(u64 (*)(void))) { G_q%d = g; }" % (EXP, n, n))
                imports.append('    @اسم("c_set_q%d") @آمن دالة سي_ضبط_وسخ_مؤشر_%s(ف: دالة(دالة(): %s))'
                               % (n, ar(n), s.t.ain))
                setters.append("    سي_ضبط_وسخ_مؤشر_%s(عين_وسخ_مؤشر_%s)" % (ar(n), ar(n)))
                c_calls.append("        void (*g)(u64 (*)(void)) = G_q%d;" % n)
            else:
                c_calls.append("        void (*g)(u64 (*)(void)) = (void (*)(u64 (*)(void)))"
                               "GetProcAddress(m, \"ain_q%d\");" % n)
            c_calls.append("        path = 3;")
            c_calls.append("        if (!g) c_fail(%d, 0, %d, -1); else g(c_r%d);" % (SIDE_C, n, n))
            c_calls.append("    }")

    C.append("%s void c_call_ain(void) {" % EXP)
    if not linux:
        C.append("    HANDLE m = GetModuleHandleW(0);")
    C += c_calls
    C.append("}")

    A.append('بره "libabi_c.so" {' if linux else 'بره "abi_c" {')
    A += imports
    A.append("}")
    A.append("")
    A.append("دالة ابدأ() {")
    A.append("    حدد_المسار(٢)")
    A += ain_calls
    A += setters
    A.append("    نادي_عين()")
    A.append("    خلي عدد = عدد_الأغلاط()")
    A.append("    لو عدد == ٠ {")
    A.append('        اطبع("ABI-OK {%s}")' % ar(len(all_shapes)))
    A.append("    } والا {")
    A.append('        اطبع("ABI-FAILED {عدد}")')
    A.append("    }")
    A.append("}")
    return "\n".join(A) + "\n", "\n".join(C) + "\n", all_shapes


# --------------------------------------------------------------------------- #
# الاختبار                                                                     #
# --------------------------------------------------------------------------- #

CLANG_TARGETS = {"arm64": "aarch64-pc-windows-msvc", "x64": "x86_64-pc-windows-msvc"}
FAIL_LINE = re.compile(r"ABI-FAIL side=(\d+) path=(\d+) shape=(\d+) leaf=(-?\d+)")


@unittest.skipIf(shutil.which("clang") is None, "مفيش clang — هو الحَكَم بتاع الـABI")
@unittest.skipUnless(sys.platform == "win32", "المسخّر بيحمّل DLL على ويندوز")
class AbiHarness(unittest.TestCase):
    maxDiff = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-abi-", ignore_cleanup_errors=True)
        cls.compiler = os.path.join(cls._tmp.name, "عين.exe")
        ok, text = stage0_build(ENTRY, cls.compiler)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _run(self, target: str, name: str, mutate=None) -> "tuple[str, list]":
        d = os.path.join(self._tmp.name, name)
        os.makedirs(d, exist_ok=True)
        ain_src, c_src, all_shapes = generate(mutate)
        ain_path = os.path.join(d, "abi.عين")
        c_path = os.path.join(d, "abi_c.c")
        with open(ain_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(ain_src)
        with open(c_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(c_src)
        dll = os.path.join(d, "abi_c.dll")
        cc = subprocess.run(
            ["clang", "--target=" + CLANG_TARGETS[target], "-O2", "-shared", "-nostdlib",
             "-ffreestanding", "-fno-builtin",
             "-fno-sanitize=undefined", "-mno-stack-arg-probe", "-fuse-ld=lld",
             "-Wl,-noentry", c_path, "-lkernel32", "-o", dll],
            capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertTrue(os.path.exists(dll), cc.stderr.decode("utf-8", "replace")[-3000:])
        exe = os.path.join(d, "abi.exe")
        b = subprocess.run([self.compiler, "ابني", ain_path, "--مكتبة", LIBRARY,
                            "--هدف", target, "--ناتج", exe],
                           capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertTrue(os.path.exists(exe), b.stderr.decode("utf-8", "replace")[-3000:])
        r = subprocess.run([exe], cwd=d, capture_output=True, timeout=RUN_TIMEOUT)
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, "المسخّر وقع (%#x):\n%s" % (r.returncode & 0xFFFFFFFF, out[-3000:]))
        return out, all_shapes

    def _describe(self, all_shapes: list, out: str) -> list:
        rows = []
        for side, path, shape, leaf in FAIL_LINE.findall(out):
            s = all_shapes[int(shape) - 1]
            if isinstance(s, Shape):
                what = "(%s)%s%s" % (
                    "، ".join(ain_type(t) for t in s.params),
                    ": " + ain_type(s.ret) if s.ret else "",
                    " ... %s" % "، ".join(ain_type(t) for t in s.varargs) if s.varargs else "")
            elif isinstance(s, DirtyArgs):
                what = "وسخ وسايط (%s)" % "، ".join(t.ain for t in s.types)
            else:
                what = "وسخ راجع %s" % s.t.ain
            rows.append("جهة %s مسار %s شكل %s ورقة %s: %s" % (side, path, shape, leaf, what))
        return rows

    def _assert_clean(self, target: str) -> None:
        out, all_shapes = self._run(target, target)
        self.assertEqual(self._describe(all_shapes, out), [])
        self.assertIn("ABI-OK %d" % len(all_shapes), out)

    def test_arm64(self) -> None:
        self._assert_clean("arm64")

    def test_x64(self) -> None:
        self._assert_clean("x64")

    def test_the_harness_catches_wrong_values(self) -> None:
        all_shapes = shapes()
        struct_shape = next(s for s in all_shapes
                            if isinstance(s, Shape) and isinstance(s.ret, Struct)
                            and not s.varargs and len(s.params) > 3)
        dirty = next(s for s in all_shapes if isinstance(s, DirtyRet) and s.t is I8)
        mutate = {("c-arg", struct_shape.index, 2), ("ain-ret", dirty.index, 0)}
        out, _ = self._run("arm64", "mutated", mutate)
        got = sorted((int(a), int(b), int(c), int(d)) for a, b, c, d in FAIL_LINE.findall(out))
        want = sorted([
            (SIDE_C, 2, struct_shape.index, 2), (SIDE_C, 3, struct_shape.index, 2),
            (SIDE_AIN, 2, dirty.index, 0), (SIDE_AIN, 2, dirty.index, 0),
            (SIDE_AIN, 3, dirty.index, 0), (SIDE_AIN, 3, dirty.index, 0),
        ])
        self.assertEqual(got, want, out[-3000:])
        self.assertIn("ABI-FAILED %d" % len(want), out)


LINUX_CLANG = {"لينكس-x64": "x86_64-linux-gnu", "لينكس-arm64": "aarch64-linux-gnu"}


@unittest.skipIf(shutil.which("clang") is None, "مفيش clang — هو الحَكَم بتاع الـABI")
@unittest.skipUnless(sys.platform == "win32", "المترجم والـ.so بيتبنوا هنا وبيشتغلوا على لينكس")
class LinuxAbiHarness(unittest.TestCase):
    """نفس الأشكال على لينكس: SysV على ``ainbox``، وAAPCS64 تحت WSL (M15 W-10)."""

    maxDiff = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-abi-linux-", ignore_cleanup_errors=True)
        cls.compiler = os.path.join(cls._tmp.name, "عين.exe")
        ok, text = stage0_build(ENTRY, cls.compiler)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _build(self, target: str, name: str, mutate=None) -> "tuple[str, list]":
        d = os.path.join(self._tmp.name, name)
        os.makedirs(d, exist_ok=True)
        ain_src, c_src, all_shapes = generate(mutate, "linux")
        ain_path = os.path.join(d, "abi.عين")
        c_path = os.path.join(d, "abi_c.c")
        with open(ain_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(ain_src)
        with open(c_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(c_src)
        so = os.path.join(d, "libabi_c.so")
        cc = subprocess.run(
            ["clang", "--target=" + LINUX_CLANG[target], "-O2", "-shared", "-nostdlib", "-fPIC",
             "-ffreestanding", "-fno-builtin", "-fno-sanitize=undefined", "-fuse-ld=lld",
             c_path, "-o", so], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertTrue(os.path.exists(so), cc.stderr.decode("utf-8", "replace")[-3000:])
        exe = os.path.join(d, "abi")
        b = subprocess.run([self.compiler, "ابني", ain_path, "--مكتبة", LIBRARY, "--هدف", target,
                            "--ناتج", exe], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertTrue(os.path.exists(exe), b.stderr.decode("utf-8", "replace")[-3000:])
        return d, all_shapes

    def _run_x64(self, d: str) -> str:
        from test_linux_corpus import X64_HOST, ssh_available
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                capture_output=True, timeout=60).stdout.decode().strip()
        self.assertTrue(remote.startswith("/"))
        try:
            up = subprocess.run(["scp", "-q", "-o", "BatchMode=yes", os.path.join(d, "abi"),
                                 os.path.join(d, "libabi_c.so"), "%s:%s/" % (X64_HOST, remote)],
                                capture_output=True, timeout=120)
            self.assertEqual(up.returncode, 0, up.stderr.decode("utf-8", "replace"))
            r = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                "cd %s && chmod +x abi && LD_LIBRARY_PATH=. ./abi; echo rc=$?" % remote],
                               capture_output=True, timeout=RUN_TIMEOUT)
            return r.stdout.decode("utf-8", "replace")
        finally:
            subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                           capture_output=True, timeout=60)

    def _run_arm64(self, d: str) -> str:
        from test_elf_smoke import wsl, wsl_available, wsl_path
        if not wsl_available():
            self.skipTest("مفيش WSL arm64")
        r = wsl("t=$(mktemp -d) && cp '%s/abi' '%s/libabi_c.so' \"$t\" && cd \"$t\" && chmod +x abi && "
                "LD_LIBRARY_PATH=. ./abi; echo rc=$?; cd / && rm -rf \"$t\"" % (wsl_path(d), wsl_path(d)))
        return r.stdout.decode("utf-8", "replace")

    def _assert_clean(self, target: str, run) -> None:
        d, all_shapes = self._build(target, target)
        out = run(d)
        fails = FAIL_LINE.findall(out)
        rows = AbiHarness._describe(self, all_shapes, out)
        self.assertEqual(rows, [], out[-3000:])
        self.assertIn("ABI-OK %d" % len(all_shapes), out)
        self.assertIn("rc=0", out)
        self.assertEqual(fails, [])

    def test_linux_x64_sysv(self) -> None:
        self._assert_clean("لينكس-x64", self._run_x64)

    def test_linux_arm64_aapcs64(self) -> None:
        self._assert_clean("لينكس-arm64", self._run_arm64)

    def test_the_linux_harness_catches_wrong_values(self) -> None:
        all_shapes = shapes()
        struct_shape = next(s for s in all_shapes
                            if isinstance(s, Shape) and isinstance(s.ret, Struct)
                            and not s.varargs and len(s.params) > 3)
        mutate = {("c-arg", struct_shape.index, 2)}
        d, _ = self._build("لينكس-x64", "mutated", mutate)
        out = self._run_x64(d)
        got = sorted((int(a), int(b), int(c), int(e)) for a, b, c, e in FAIL_LINE.findall(out))
        self.assertEqual(got, [(SIDE_C, 2, struct_shape.index, 2), (SIDE_C, 3, struct_shape.index, 2)],
                         out[-3000:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
