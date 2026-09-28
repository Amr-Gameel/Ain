"""ط-٨ (عوام): تعليمات التشفير في `@تجميع` — الكلمات والبايتات زي مجمّع clang.

arm64: `aese`/`aesd`/`aesmc`/`aesimc`، و`pmull`/`pmull2` (‏`1q` من `1d`/`2d` و`8h` من `8b`/`16b`)، و`eor` بترتيب
المتجهات، و`ld1`/`st1` بقايمة لحد أربع رجيسترات (بفواصل أو شرطة، ومن `v31` لـ`v0`؛ وفي نص عين القايمة `{{…}}`) ومن غير إزاحة أو بزيادة بحجمهم.
الحَكَم نفس `test_asm_simd`: دالة عارية جوّاها البلوك ده بس، وكلماتها في صورة الماك **كلمة كلمة** زي clang.
وبرّه الدالة العارية الكتابة في `v8`–`v15` بتترفض (محفوظة عند المنادي)، و`v0`–`v7` بتعدّي.

x64: `xmm0`–`xmm15`، و`movdqu movdqa pxor por pand pshufb pshufd pslldq psrldq`، وAES-NI كلها، و`pclmulqdq` — بايت بايت
زي clang بصيغة Intel، في دالة عارية على صورة لينكس x64. وبرّه الدالة العارية الكتابة في `xmm6`–`xmm15` بتترفض.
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
aese v0.16b, v1.16b
aesd v31.16b, v30.16b
aesmc v2.16b, v3.16b
aesimc v4.16b, v5.16b
pmull v6.1q, v7.1d, v16.1d
pmull2 v17.1q, v18.2d, v19.2d
pmull v20.8h, v21.8b, v22.8b
pmull2 v23.8h, v24.16b, v25.16b
eor v0.16b, v1.16b, v2.16b
eor v3.8b, v4.8b, v5.8b
ld1 {v0.16b}, [x0]
ld1 {v1.16b, v2.16b}, [x1]
ld1 {v4.16b-v7.16b}, [x2], #64
ld1 {v16.2d, v17.2d, v18.2d}, [x3], #48
ld1 {v31.16b, v0.16b}, [x5]
ld1 {v9.8b}, [sp], #8
st1 {v0.16b}, [x0], #16
st1 {v8.4s}, [x4]
st1 {v30.1d, v31.1d}, [sp]
st1 {v2.8h-v5.8h}, [x6], #64
"""
#: في نص عين `{` بتبدأ تعبير، فقايمة الرجيسترات بتتكتب `{{…}}` (بتبقى `{…}` قبل المجمّع).
ARABIC = LINES.replace("{", "{{").replace("}", "}}")


def words_of(data: bytes, start: int, count: int) -> "list[int]":
    return list(struct.unpack_from("<%dI" % count, data, start))


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang") and shutil.which("otool"),
                     "محتاج clang وotool (ماك)")
class CryptoWordsMatchClang(unittest.TestCase):

    def test_words(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-asm-crypto-", ignore_cleanup_errors=True) as d:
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

    def test_callee_saved_vectors_refused_outside_bare(self) -> None:
        """برّه الدالة العارية: `aese v8…` و`ld1 {v14…v15}` بيترفضوا بالرسالة، و`aese v0…` بيعدّي."""
        with tempfile.TemporaryDirectory(prefix="ain-asm-crypto-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            for line, refused in (("aese v0.16b, v1.16b", False), ("aese v8.16b, v1.16b", True),
                                  ("ld1 {{v14.16b, v15.16b}}, [{٠}]", True), ("ldr q9, [{٠}]", True),
                                  ("st1 {{v8.16b}}, [{٠}]", False)):
                with self.subTest(line):
                    prog = os.path.join(d, "ق.عين")
                    with open(prog, "w", encoding="utf-8") as handle:
                        handle.write('دالة ابدأ() {\n    حط م: [١٦]بايت = [٠؛ ١٦]\n    على مسؤوليتي {\n'
                                     '        @تجميع("' + line + '"، مدخلات: [(&م[٠] زي مقاس)])\n    }\n    اطبع("أهلا")\n}\n')
                    done = subprocess.run([native, "ابني", prog, "--مكتبة", LIBRARY, "--هدف", "ماك-arm64",
                                           "--من_غير_مخزن", "--ناتج", os.path.join(d, "ق")],
                                          capture_output=True, timeout=300)
                    err = done.stderr.decode("utf-8", "replace")
                    if refused:
                        self.assertNotEqual(done.returncode, 0, "اتقبلت")
                        self.assertIn("v8–v15 محفوظة عند المنادي", err)
                    else:
                        self.assertEqual(done.returncode, 0, err[-2000:])


X64 = """\
movdqu xmm0, [rax]
movdqu xmmword ptr [rcx + 16], xmm15
movdqa xmm8, xmm1
movdqu xmm2, [rsp + 32]
pxor xmm3, xmm4
pxor xmm9, [rdx + r8*4 + 128]
por xmm1, xmm2
pand xmm10, xmm11
pshufb xmm0, xmm12
pshufd xmm1, xmm2, 0xff
pshufd xmm14, [rbx], 27
aesenc xmm1, xmm2
aesenclast xmm15, xmm8
aesdec xmm3, [rsi]
aesdeclast xmm4, xmm5
aesimc xmm6, xmm7
aeskeygenassist xmm2, xmm1, 0x36
pclmulqdq xmm0, xmm1, 0x00
pclmulqdq xmm13, [rax + 16], 0x11
pslldq xmm1, 4
psrldq xmm9, 8
"""


def elf_offset(data: bytes, vaddr: int) -> int:
    """مكان العنوان ده في ملف ELF64 من جداول `PT_LOAD`."""
    phoff, = struct.unpack_from("<Q", data, 0x20)
    size, count = struct.unpack_from("<HH", data, 0x36)
    for i in range(count):
        kind, _, offset, start, _, filesz = struct.unpack_from("<IIQQQQ", data, phoff + i * size)
        if kind == 1 and start <= vaddr < start + filesz:
            return offset + vaddr - start
    raise AssertionError("العنوان مش في أي قطعة")


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang") and shutil.which("otool") and shutil.which("nm"),
                     "محتاج clang وotool وnm (ماك)")
class X64BytesMatchClang(unittest.TestCase):
    """x64: `xmm0`–`xmm15` وSSE2 وAES-NI و`pclmulqdq` — البايتات زي clang بصيغة Intel، على صورة لينكس x64."""

    def build(self, d: str, native: str, prog_text: str, name: str) -> "subprocess.CompletedProcess[bytes]":
        prog = os.path.join(d, name + ".عين")
        with open(prog, "w", encoding="utf-8") as handle:
            handle.write(prog_text)
        return subprocess.run([native, "ابني", prog, "--مكتبة", LIBRARY, "--هدف", "لينكس-x64", "--من_غير_مخزن",
                               "--ناتج", os.path.join(d, name)], capture_output=True, timeout=300)

    def test_bytes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-asm-x64-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            src = os.path.join(d, "ref.s")
            with open(src, "w", encoding="utf-8") as handle:
                handle.write(".intel_syntax noprefix\n.text\n_f:\n" + X64)
            obj = os.path.join(d, "ref.o")
            done = subprocess.run(["clang", "-c", "-arch", "x86_64", src, "-o", obj], capture_output=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            listing = subprocess.run(["otool", "-t", obj], capture_output=True, timeout=60).stdout.decode()
            theirs = bytes(int(b, 16) for line in listing.splitlines()[2:] for b in line.split()[1:])
            body = "\n".join("            " + line for line in X64.strip().splitlines())
            done = self.build(d, native, '@بدون_مقدمة\nعلى مسؤوليتي دالة بلوك() {\n    @تجميع("""\n' + body +
                              '\n    """)\n}\n\nدالة ابدأ() {\n    حط أبدا = غلط\n    لو أبدا { على مسؤوليتي { بلوك() } }\n'
                              '    اطبع("أهلا")\n}\n', "م")
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
            image = os.path.join(d, "م")
            symbols = subprocess.run(["nm", image], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
            found = re.search(r"^([0-9a-f]+) [tT] \S*بلوك$", symbols, re.M)
            self.assertTrue(found, symbols[:2000])
            data = open(image, "rb").read()
            at = elf_offset(data, int(found.group(1), 16))
            ours = data[at:at + len(theirs)]
            self.assertEqual(ours.hex(" "), theirs.hex(" "))

    def test_callee_saved_xmm_refused_outside_bare(self) -> None:
        """برّه الدالة العارية: الكتابة في `xmm6`–`xmm15` بتترفض، و`xmm0`–`xmm5` والتخزين من `xmm7` بيعدّوا."""
        with tempfile.TemporaryDirectory(prefix="ain-asm-x64-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            for line, refused in (("aesenc xmm0, xmm1", False), ("aesenc xmm6, xmm1", True),
                                  ("movdqu xmm12, [{٠}]", True), ("movdqu [{٠}], xmm7", False),
                                  ("pslldq xmm9, 4", True)):
                with self.subTest(line):
                    done = self.build(d, native, 'دالة ابدأ() {\n    حط م: [١٦]بايت = [٠؛ ١٦]\n    على مسؤوليتي {\n'
                                      '        @تجميع("' + line + '"، مدخلات: [(&م[٠] زي مقاس)])\n    }\n'
                                      '    اطبع("أهلا")\n}\n', "ق")
                    err = done.stderr.decode("utf-8", "replace")
                    if refused:
                        self.assertNotEqual(done.returncode, 0, "اتقبلت")
                        self.assertIn("xmm6–xmm15 محفوظة عند المنادى", err)
                    else:
                        self.assertEqual(done.returncode, 0, err[-2000:])


if __name__ == "__main__":
    unittest.main()
