"""ط-١٦ («ترمس»): حساب المتجهات في `@تجميع` — الكلمات والبايتات زي مجمّع clang.

arm64 (NEON بترتيب `vN.T`): «تلاتة زي بعض» (`add sub mul mla mls smax smin umax umin sqdmulh sqrdmulh sqadd uqadd
sqsub uqsub shadd uhadd srhadd urhadd sabd uabd saba uaba addp smaxp sminp umaxp uminp cmeq cmtst cmgt cmge cmhi cmhs sshl
ushl srshl urshl`) والمنطق على البايتات (`and orr orn bic bsl bit bif`)، و«تلاتة مختلفين» بالتوسيع (`saddl uaddl saddw
uaddw ssubl usubl ssubw usubw sabal uabal sabdl uabdl smlal umlal smlsl umlsl smull umull sqdmull` و`…2`)، والضرب بعنصر
(`mul mla mls sqdmulh sqrdmulh smull umull smlal umlal smlsl umlsl sqdmull v2.h[3]`)، والزحف بقيمة (`sshr ushr ssra usra
srshr urshr srsra ursra sri shl sli sqshl uqshl sqshlu`، والتوسيع `sshll ushll sxtl uxtl`، والتضييق `shrn rshrn sqshrn
uqshrn sqrshrn uqrshrn sqshrun sqrshrun` و`…2`)، و«اتنين متفرقات» (`xtn sqxtn uqxtn sqxtun rev64 rev32 rev16 cls clz cnt
not mvn abs neg sqabs sqneg saddlp uaddlp`)، والخلط (`zip1 zip2 uzp1 uzp2 trn1 trn2 ext tbl tbx`)، و`dup` من عنصر أو من
رجيستر عام، و`ld2 ld3 ld4 st2 st3 st4`.

x64 (SSE2/SSSE3/SSE4.1): `padd* psub* pmullw pmulhw pmulhuw pmulhrsw pmaddwd pmaddubsw pmulld pmuldq pmuludq pack*
punpck* pmin* pmax* pavgb pavgw psadbw pandn pcmpeq* pcmpgt* pabs* pmovzx* pmovsx* phaddw phaddd`، والزحف بالعنصر
بـ`xmm` أو بقيمة (`psraw psrad psrlw psrld psrlq psllw pslld psllq`)، و`movd`/`movq`.

نفس حَكَم `test_asm_crypto`: دالة عارية جوّاها البلوك بس، وكلماتها/بايتاتها من الصورة بمكان رمزها.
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
from test_asm_crypto import elf_offset, words_of  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
A64 = """\
add v0.8h, v1.8h, v2.8h
add v3.16b, v4.16b, v5.16b
add v6.2d, v7.2d, v16.2d
add v17.2s, v18.2s, v19.2s
sub v20.4s, v21.4s, v22.4s
mul v0.8h, v1.8h, v2.8h
mul v0.4s, v1.4s, v31.4s
mla v3.8h, v4.8h, v5.8h
mls v3.4h, v4.4h, v5.4h
smax v0.8h, v1.8h, v2.8h
smin v0.16b, v1.16b, v2.16b
umax v0.4s, v1.4s, v2.4s
umin v0.8b, v1.8b, v2.8b
sqrdmulh v0.8h, v1.8h, v2.8h
sqdmulh v0.4s, v1.4s, v2.4s
sqadd v0.8h, v1.8h, v2.8h
uqadd v0.16b, v1.16b, v2.16b
sqsub v0.8h, v1.8h, v2.8h
uqsub v0.16b, v1.16b, v2.16b
urhadd v0.16b, v1.16b, v2.16b
srhadd v0.8h, v1.8h, v2.8h
uhadd v0.8h, v1.8h, v2.8h
sabd v0.8h, v1.8h, v2.8h
uabd v0.16b, v1.16b, v2.16b
uaba v0.16b, v1.16b, v2.16b
addp v0.8h, v1.8h, v2.8h
addp v0.2d, v1.2d, v2.2d
cmeq v0.8h, v1.8h, v2.8h
cmgt v0.4s, v1.4s, v2.4s
cmhi v0.16b, v1.16b, v2.16b
cmge v0.8h, v1.8h, v2.8h
cmhs v0.8h, v1.8h, v2.8h
cmtst v0.16b, v1.16b, v2.16b
sshl v0.8h, v1.8h, v2.8h
ushl v0.4s, v1.4s, v2.4s
srshl v0.8h, v1.8h, v2.8h
smaxp v0.8h, v1.8h, v2.8h
uminp v0.16b, v1.16b, v2.16b
and v0.16b, v1.16b, v2.16b
orr v0.8b, v1.8b, v2.8b
bic v0.16b, v1.16b, v2.16b
orn v0.16b, v1.16b, v2.16b
bsl v0.16b, v1.16b, v2.16b
bit v0.16b, v1.16b, v2.16b
bif v0.8b, v1.8b, v2.8b
smull v0.4s, v1.4h, v2.4h
smull2 v0.4s, v1.8h, v2.8h
umull v0.8h, v1.8b, v2.8b
umull2 v0.8h, v1.16b, v2.16b
smlal v0.4s, v1.4h, v2.4h
smlal2 v0.4s, v1.8h, v2.8h
umlal v0.8h, v1.8b, v2.8b
umlal2 v3.2d, v4.4s, v5.4s
smlsl v0.4s, v1.4h, v2.4h
saddl v0.8h, v1.8b, v2.8b
uaddl2 v0.4s, v1.8h, v2.8h
ssubl v0.4s, v1.4h, v2.4h
usubl v0.8h, v1.8b, v2.8b
saddw v0.8h, v1.8h, v2.8b
uaddw2 v0.4s, v1.4s, v2.8h
usubw v0.8h, v1.8h, v2.8b
sqdmull v0.4s, v1.4h, v2.4h
uabdl v0.8h, v1.8b, v2.8b
sshr v0.8h, v1.8h, #3
sshr v0.4s, v1.4s, #32
ushr v0.16b, v1.16b, #1
ushr v0.2d, v1.2d, #63
ssra v0.8h, v1.8h, #2
usra v0.4s, v1.4s, #7
srshr v0.8h, v1.8h, #6
urshr v0.16b, v1.16b, #4
shl v0.8h, v1.8h, #0
shl v0.4s, v1.4s, #31
shl v0.16b, v1.16b, #7
sli v0.8h, v1.8h, #4
sri v0.8h, v1.8h, #4
sqshl v0.8h, v1.8h, #2
uqshl v0.16b, v1.16b, #3
sqshlu v0.8h, v1.8h, #1
sshll v0.8h, v1.8b, #0
sshll2 v0.4s, v1.8h, #3
ushll v0.4s, v1.4h, #5
ushll2 v0.8h, v1.16b, #2
sxtl v0.8h, v1.8b
uxtl v0.4s, v1.4h
uxtl2 v0.8h, v1.16b
sxtl2 v0.2d, v1.4s
shrn v0.8b, v1.8h, #4
shrn2 v0.16b, v1.8h, #8
rshrn v0.4h, v1.4s, #16
sqshrn v0.8b, v1.8h, #2
uqshrn v0.4h, v1.4s, #5
sqrshrn v0.8b, v1.8h, #6
sqrshrn2 v0.16b, v1.8h, #6
sqrshrun v0.8b, v1.8h, #7
sqrshrun2 v0.8h, v1.4s, #12
sqshrun v0.4h, v1.4s, #1
uqrshrn v0.8b, v1.8h, #3
xtn v0.8b, v1.8h
xtn2 v0.16b, v1.8h
xtn v0.2s, v1.2d
sqxtn v0.4h, v1.4s
uqxtn v0.8b, v1.8h
sqxtun v0.8b, v1.8h
sqxtun2 v0.16b, v1.8h
rev64 v0.8h, v1.8h
rev32 v0.16b, v1.16b
rev16 v0.16b, v1.16b
abs v0.8h, v1.8h
neg v0.4s, v1.4s
cnt v0.16b, v1.16b
not v0.16b, v1.16b
mvn v0.8b, v1.8b
clz v0.4s, v1.4s
cls v0.8h, v1.8h
sqabs v0.8h, v1.8h
sqneg v0.16b, v1.16b
saddlp v0.8h, v1.16b
uaddlp v0.4s, v1.8h
uaddlp v0.4h, v1.8b
zip1 v0.16b, v1.16b, v2.16b
zip2 v0.8h, v1.8h, v2.8h
uzp1 v0.4s, v1.4s, v2.4s
uzp2 v0.8b, v1.8b, v2.8b
trn1 v0.8h, v1.8h, v2.8h
trn2 v0.2d, v1.2d, v2.2d
ext v0.16b, v1.16b, v2.16b, #3
ext v0.8b, v1.8b, v2.8b, #7
dup v0.8h, v1.h[3]
dup v0.16b, v1.b[15]
dup v0.4s, v31.s[1]
dup v0.2d, v1.d[1]
dup v0.8h, w1
dup v0.16b, w2
dup v0.2d, x3
dup v0.2s, w4
tbl v0.16b, {v1.16b}, v2.16b
tbl v0.16b, {v1.16b, v2.16b}, v3.16b
tbl v0.8b, {v4.16b-v7.16b}, v3.8b
tbx v0.16b, {v1.16b, v2.16b, v3.16b}, v4.16b
ld2 {v0.8h, v1.8h}, [x0]
ld2 {v2.16b-v3.16b}, [x1], #32
ld3 {v4.16b, v5.16b, v6.16b}, [x2]
ld3 {v4.8b, v5.8b, v6.8b}, [x2], #24
ld4 {v16.4s, v17.4s, v18.4s, v19.4s}, [x3]
ld4 {v0.8b-v3.8b}, [x4], #32
st2 {v0.8h, v1.8h}, [x0], #32
st3 {v1.16b, v2.16b, v3.16b}, [x5]
st4 {v4.16b-v7.16b}, [x6], #64
st4 {v28.4h, v29.4h, v30.4h, v31.4h}, [sp]
mul v0.8h, v1.8h, v2.h[3]
mul v0.4s, v1.4s, v31.s[3]
mla v0.8h, v1.8h, v15.h[7]
mls v0.4h, v1.4h, v2.h[0]
sqrdmulh v0.8h, v1.8h, v2.h[5]
sqdmulh v0.4s, v1.4s, v20.s[2]
smull v0.4s, v1.4h, v2.h[1]
smull2 v0.4s, v1.8h, v2.h[6]
umull v0.2d, v1.2s, v17.s[1]
smlal v0.4s, v1.4h, v2.h[2]
umlal2 v0.4s, v1.8h, v9.h[4]
smlsl v0.2d, v1.2s, v2.s[0]
sqdmull v0.4s, v1.4h, v2.h[7]
"""
#: في نص عين `{` بتبدأ تعبير، فقايمة الرجيسترات بتتكتب `{{…}}`.
ARABIC = A64.replace("{", "{{").replace("}", "}}")

X64 = """\
paddb xmm0, xmm1
paddw xmm2, xmm3
paddd xmm8, xmm15
paddq xmm4, [rax]
paddsw xmm0, xmm1
paddusb xmm1, xmm2
psubw xmm0, xmm1
psubusb xmm9, [rsi + 16]
pmullw xmm0, xmm1
pmulhw xmm2, xmm3
pmulhuw xmm0, xmm1
pmulhrsw xmm0, xmm1
pmaddwd xmm10, xmm11
pmaddubsw xmm0, xmm1
pmulld xmm0, xmm1
packuswb xmm0, xmm1
packsswb xmm0, xmm1
packssdw xmm0, xmm1
packusdw xmm0, xmm1
punpcklbw xmm0, xmm1
punpckhbw xmm0, xmm1
punpcklwd xmm0, xmm1
punpckhwd xmm12, xmm13
punpckldq xmm0, xmm1
punpcklqdq xmm0, xmm1
punpckhqdq xmm0, xmm1
pminsw xmm0, xmm1
pmaxsw xmm0, xmm1
pminub xmm0, xmm1
pmaxub xmm0, xmm1
pminsd xmm0, xmm1
pmaxuw xmm0, xmm1
pavgb xmm0, xmm1
pavgw xmm0, xmm1
psadbw xmm0, xmm1
pandn xmm0, xmm1
pcmpeqw xmm0, xmm1
pcmpgtw xmm0, xmm1
pabsw xmm0, xmm1
pmovzxbw xmm0, xmm1
pmovsxwd xmm0, xmm1
phaddw xmm0, xmm1
psraw xmm0, xmm1
psraw xmm0, 3
psrad xmm9, 31
psrlw xmm0, 8
psrld xmm0, xmm2
psrlq xmm0, 32
psllw xmm0, 2
pslld xmm14, 5
psllq xmm0, 1
movd xmm0, eax
movd xmm9, r10d
movd eax, xmm1
movd ecx, xmm12
movq xmm0, rax
movq xmm8, r15
movq rdx, xmm3
movq xmm0, xmm1
movq xmm0, qword ptr [rax]
movq qword ptr [rbx + 8], xmm2
movd xmm0, dword ptr [rcx]
movd dword ptr [rdx], xmm4
"""


def program(body: str) -> str:
    return ('@بدون_مقدمة\nعلى مسؤوليتي دالة بلوك() {\n    @تجميع("""\n' +
            "\n".join("            " + line for line in body.strip().splitlines()) +
            '\n    """)\n}\n\n'
            # الدالة لازم تبقى متوصّلة عشان تتطلّع، بس ما تتنفذش.
            'دالة ابدأ() {\n    حط أبدا = غلط\n    لو أبدا { على مسؤوليتي { بلوك() } }\n    اطبع("أهلا")\n}\n')


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang") and shutil.which("otool") and shutil.which("nm"),
                     "محتاج clang وotool وnm (ماك)")
class SimdMatchesClang(unittest.TestCase):

    def build(self, d: str, native: str, text: str, target: str) -> str:
        prog = os.path.join(d, "م.عين")
        with open(prog, "w", encoding="utf-8") as handle:
            handle.write(text)
        image = os.path.join(d, "م")
        done = subprocess.run([native, "ابني", prog, "--مكتبة", LIBRARY, "--هدف", target, "--من_غير_مخزن",
                               "--ناتج", image], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        return image

    def block_address(self, image: str) -> int:
        symbols = subprocess.run(["nm", image], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
        found = re.search(r"^([0-9a-f]+) [tT] \S*بلوك$", symbols, re.M)
        self.assertTrue(found, symbols[:2000])
        assert found
        return int(found.group(1), 16)

    def clang(self, d: str, text: str, arch: str) -> bytes:
        src = os.path.join(d, "ref.s")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(text)
        obj = os.path.join(d, "ref.o")
        done = subprocess.run(["clang", "-c", "-arch", arch, src, "-o", obj], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        listing = subprocess.run(["otool", "-t", obj], capture_output=True, timeout=60).stdout.decode()
        return bytes(int(b, 16) for line in listing.splitlines()[2:] for b in line.split()[1:]) if arch == "x86_64" \
            else b"".join(struct.pack("<I", int(w, 16)) for line in listing.splitlines()[2:] for w in line.split()[1:])

    def test_arm64_words(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-asm-simd-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            theirs = list(struct.unpack("<%dI" % (len(self.clang(d, ".text\n.globl _f\n_f:\n" + A64, "arm64")) // 4),
                                        self.clang(d, ".text\n.globl _f\n_f:\n" + A64, "arm64")))
            lines = A64.strip().splitlines()
            self.assertEqual(len(theirs), len(lines))
            image = self.build(d, native, program(ARABIC), "ماك-arm64")
            data = open(image, "rb").read()
            ours = words_of(data, self.block_address(image) - 0x1_0000_0000, len(lines))
            diffs = ["%s: عين %08x clang %08x" % (line, a, b) for line, a, b in zip(lines, ours, theirs) if a != b]
            self.assertEqual(diffs, [])

    def test_x64_bytes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-asm-simd-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:3000])
            theirs = self.clang(d, ".intel_syntax noprefix\n.text\n_f:\n" + X64, "x86_64")
            image = self.build(d, native, program(X64), "لينكس-x64")
            data = open(image, "rb").read()
            at = elf_offset(data, self.block_address(image))
            self.assertEqual(data[at:at + len(theirs)].hex(" "), theirs.hex(" "))


if __name__ == "__main__":
    unittest.main()
