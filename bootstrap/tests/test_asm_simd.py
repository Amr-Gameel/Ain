"""ق-٢٢ (عويس): رجيسترات الـSIMD وتوجيه `.كلمة` في المجمّع المضمّن — الكلمات بالبايت زي مجمّع clang.

المجمّع (`مترجم/تجميع.عين`) كان بيعرف `x`/`w` بس. دلوقتي `ldr`/`str`/`ldur`/`stur` بـ`b`/`h`/`s`/`d`/`q`، و`ldp`/`stp`
بـ`s`/`d`/`q` (إزاحة وقبل وبعد)، و`movi` بالبايت (`8b`/`16b`) وبقناع الـ٦٤ بت (`2d` و`dN`)، و`.كلمة`/`.word`. الحَكَم:
دالة عارية جوّاها البلوك ده بس، والكلمات اللي في صورة الماك بتتقارن **كلمة كلمة** بالكلمات اللي clang بيطلّعها لنفس
النص. والتشغيل الحقيقي (الذاكرة بتتكتب وتتقري بالرجيسترات دي) في `مترجم/اختبارات/تجميع/43_…`.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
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

from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
LINES = """\
ldr q0, [x0]
ldr q31, [sp, #65520]
str q7, [x1, #16]
ldr d1, [x2, #8]
str d30, [x3, #32760]
ldr s2, [x4, #4]
str s3, [x5, #16380]
ldr h4, [x6, #2]
str h5, [x7]
ldr b6, [x8, #4095]
str b7, [x9, #1]
ldr q8, [x10, #-16]
ldr d9, [x11, #3]
ldur s10, [x12, #-4]
stur q11, [x13, #255]
ldr q12, [x14, #16]!
str d13, [x15, #-8]!
ldr s14, [x16], #4
str q15, [sp], #-256
stp q0, q1, [sp, #-32]!
ldp q0, q1, [sp], #32
stp q30, q31, [x0, #1008]
ldp q2, q3, [x1, #-1024]
stp d8, d9, [sp, #16]
ldp d10, d11, [x2, #-512]
stp s0, s1, [x3, #252]
ldp s2, s3, [x4], #8
stp d14, d15, [x5, #-16]!
movi v0.16b, #0x5a
movi v31.8b, #255
movi v1.2d, #0xff00ff00ff00ff00
movi v2.2d, #0
movi d3, #0xffffffffffffffff
movi d4, #0
.word 0xd503201f
.word 0x12345678
"""
#: `.كلمة` بالاسم العربي هي هي `.word`.
ARABIC = LINES.replace(".word", ".كلمة")


def words_of(data: bytes, start: int, count: int) -> "list[int]":
    return list(struct.unpack_from("<%dI" % count, data, start))


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang") and shutil.which("otool"),
                     "محتاج clang وotool (ماك)")
class SimdWordsMatchClang(unittest.TestCase):

    def test_words(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-asm-simd-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            # clang: نفس السطور في ملف .s.
            src = os.path.join(d, "ref.s")
            with open(src, "w", encoding="utf-8") as handle:
                handle.write(".text\n.globl _f\n_f:\n" + LINES)
            obj = os.path.join(d, "ref.o")
            done = subprocess.run(["clang", "-c", "-arch", "arm64", src, "-o", obj], capture_output=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            listing = subprocess.run(["otool", "-t", obj], capture_output=True, timeout=60).stdout.decode()
            theirs = [int(w, 16) for line in listing.splitlines()[2:] for w in line.split()[1:]]
            count = len(LINES.strip().splitlines())
            self.assertEqual(len(theirs), count)
            # عين: دالة عارية جوّاها البلوك بس، وكلماتها من الصورة بمكان رمزها.
            prog = os.path.join(d, "م.عين")
            body = "\n".join("            " + line for line in ARABIC.strip().splitlines())
            with open(prog, "w", encoding="utf-8") as handle:
                handle.write('@بدون_مقدمة\nعلى مسؤوليتي دالة بلوك() {\n    @تجميع("""\n' + body +
                             '\n    """)\n}\n\n'
                             # الدالة لازم تبقى متوصّلة عشان تتطلّع، بس ما تتنفذش (عناوينها مش حقيقية).
                             'دالة ابدأ() {\n    حط أبدا = غلط\n    لو أبدا { على مسؤوليتي { بلوك() } }\n'
                             '    اطبع("أهلا")\n}\n')
            image = os.path.join(d, "م")
            done = subprocess.run([native, "ابني", prog, "--مكتبة", LIBRARY, "--هدف", "ماك-arm64", "--من_غير_مخزن",
                                   "--ناتج", image], capture_output=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
            symbols = subprocess.run(["nm", image], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
            found = re.search(r"^([0-9a-f]+) [tT] \S*بلوك$", symbols, re.M)
            self.assertTrue(found, symbols[:2000])
            data = open(image, "rb").read()
            ours = words_of(data, int(found.group(1), 16) - 0x1_0000_0000, count)
            diffs = ["%s: عين %08x clang %08x" % (line, a, b)
                     for line, a, b in zip(LINES.strip().splitlines(), ours, theirs) if a != b]
            self.assertEqual(diffs, [])


if __name__ == "__main__":
    unittest.main()
