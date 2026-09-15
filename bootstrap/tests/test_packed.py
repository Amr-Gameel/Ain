"""M10-B -- ``@مضغوط`` and ``@مضغوط(ن)`` (Part 2 §7, Part 4 §16) in the self-hosted compiler.

Stage 0 still reports both as stage 1; ``عين اربط`` needs them for ``#pragma pack`` in ``windows.h``.
One program declares a packed struct, a ``@مضغوط(٢)`` struct with a ``ط٦٤`` member and a ``@مضغوط(٤)``
struct holding the second one, prints ``@حجم``/``@محاذاة``/``@إزاحة``, and reads and writes every field at its
unaligned offset.  The layout numbers become ``_Static_assert`` lines over the same structs under
``#pragma pack`` that clang must accept; the values must agree on arm64 at -O0 and -O1 and on x64.
"""

from __future__ import annotations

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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

PROGRAM = """\
@تخطيط(سي) @مضغوط
نوع أ {
    س: ط٨
    ص: ط٣٢
    ع: ص١٦
}

@تخطيط(سي) @مضغوط(٢)
نوع ب {
    س: ط٨
    ص: ط٦٤
    ع: ط٨
}

@مضغوط(٤)
نوع ج {
    س: ط١٦
    ص: ع٦٤
    ع: ب
}

دالة ابدأ() {
    اطبع("{@حجم(أ)} {@محاذاة(أ)} {@إزاحة(أ، ص)} {@إزاحة(أ، ع)}")
    اطبع("{@حجم(ب)} {@محاذاة(ب)} {@إزاحة(ب، ص)} {@إزاحة(ب، ع)}")
    اطبع("{@حجم(ج)} {@محاذاة(ج)} {@إزاحة(ج، ص)} {@إزاحة(ج، ع)}")
    حط م: [٣]ج = [ج { س: ٠، ص: ٠٫٠، ع: ب { س: ٠، ص: ٠، ع: ٠ } }؛ ٣]
    حط ي: مقاس = ٠
    طول ما ي < ٣ {
        م[ي].س = (ي زي ط١٦) + ٧
        م[ي].ص = (ي زي ع٦٤) * ١٫٥
        م[ي].ع.ص = 0x1122334455667788 + (ي زي ط٦٤)
        م[ي].ع.ع = ٩ + (ي زي ط٨)
        ي += ١
    }
    حط ك = أ { س: ١، ص: 0xDEADBEEF، ع: -٣ }
    ك.ص = ك.ص +% ١
    اطبع("{م[٢].س} {م[١].ص} {م[٢].ع.ص} {م[٢].ع.ع} {ك.ص} {ك.ع}")
}
"""

C_STRUCTS = """\
typedef unsigned char u8; typedef unsigned short u16; typedef short i16; typedef unsigned int u32;
typedef unsigned long long u64;
#pragma pack(push, 1)
struct A { u8 s; u32 p; i16 e; };
#pragma pack(pop)
#pragma pack(push, 2)
struct B { u8 s; u64 p; u8 e; };
#pragma pack(pop)
#pragma pack(push, 4)
struct C { u16 s; double p; struct B e; };
#pragma pack(pop)
"""


class Packed(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-packed-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_row(self, name: str, flags: "list[str]") -> str:
        assert self._tmp and self._exe
        src = os.path.join(self._tmp.name, "مضغوط.عين")
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        out = os.path.join(self._tmp.name, name + ".exe")
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ran = subprocess.run([out], capture_output=True, timeout=60)
        self.assertEqual(ran.returncode, 0)
        return ran.stdout.decode("utf-8").replace("\r\n", "\n")

    def test_layout_and_access(self) -> None:
        arm = self.run_row("arm64", [])
        self.assertEqual(arm.splitlines()[3], "9 1.5 1234605616436508554 11 3735928560 -3")
        self.assertEqual(self.run_row("arm64_o1", ["-O1"]), arm)
        self.assertEqual(self.run_row("x64", ["--هدف", "x64"]), arm)
        if shutil.which("clang") is None:
            return
        assert self._tmp
        checks = [C_STRUCTS]
        for tag, row in zip("ABC", arm.splitlines()[:3]):
            size, align, off_p, off_e = row.split()
            checks.append("_Static_assert(sizeof(struct %s) == %s, \"size %s\");" % (tag, size, tag))
            checks.append("_Static_assert(_Alignof(struct %s) == %s, \"align %s\");" % (tag, align, tag))
            checks.append("_Static_assert(__builtin_offsetof(struct %s, p) == %s, \"p %s\");" % (tag, off_p, tag))
            checks.append("_Static_assert(__builtin_offsetof(struct %s, e) == %s, \"e %s\");" % (tag, off_e, tag))
        c = os.path.join(self._tmp.name, "packed.c")
        with open(c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(checks) + "\n")
        for triple in ("aarch64-windows-gnu", "x86_64-windows-gnu"):
            done = subprocess.run(["clang", "--target=" + triple, "-std=c11", "-fsyntax-only", c],
                                  capture_output=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
