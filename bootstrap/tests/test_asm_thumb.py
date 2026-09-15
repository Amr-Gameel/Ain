"""M16 W-28 -- ``@تجميع`` on the native Thumb-2 row (``أرم٣٢``, ARMv7-M).

The same three judges as ``test_asm_rv32``:

* **Encodings.** One naked function with every instruction the assembler knows between two ``movw r11`` markers;
  capstone (Thumb, M-class) disassembles the image and each line must match -- 16- and 32-bit forms chosen the same
  way, modified immediates, ``addw``/``movw`` fallbacks, pre/post-index, register lists, ``ldrex``/``strex``, and
  branch targets as offsets from the first marker.
* **Execution.** Operands in and out, a loop, loads and stores through a pointer, ``bl`` to an Ain function,
  ``ldr rd, =global``, ``mrs primask`` and a naked function, on ``mps2-an385`` at -O0/-O1.
* **Refusals.** A write to a reserved register, an unencodable constant, ``cbz`` on a high register, an unknown
  instruction, A64 text on this machine (a target refusal), and ARMv6-M (``أرم٣٢-م٠``) which has no assembler.
"""

from __future__ import annotations

import os
import re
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

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

try:
    import capstone  # type: ignore
except ImportError:  # pragma: no cover
    capstone = None

RUN = r'''حط عداد: ط٣٢ = ٤٢
حط علم: ط٣٢ = ٠

دالة ضعف(س: ص٣٢): ص٣٢ { رجّع س * ٢ }

@بدون_مقدمة
على مسؤوليتي دالة ارفع_العلم() {
    @تجميع("""
        ldr r1, =علم
        movs r2, #77
        str r2, [r1]
        bx lr
    """)
}

دالة ابدأ() {
    حط ناتج: ص٣٢ = ٠
    خلي أ: ص٣٢ = ١٠٠
    خلي ب: ص٣٢ = ٢٣
    على مسؤوليتي {
        @تجميع("add {٠}, {١}, {٢}"، مخرجات: [ناتج]، مدخلات: [أ، ب])
    }
    اطبع("{ناتج}")

    حط ع: ص٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            mov {٠}, #0
            mov r12, #5
        لف:
            add {٠}, {٠}, r12
            subs r12, r12, #1
            bne لف
        """، مخرجات: [ع]، يبوظ: ["r12"])
    }
    اطبع("{ع}")

    حط مصفوفة: [٤]ط٣٢ = [١، ٢، ٣، ٤]
    حط م: *ط٣٢ = على مسؤوليتي { &مصفوفة[٠] زي *ط٣٢ }
    حط مجموع: ط٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            ldr r2, [{١}]
            ldr r3, [{١}, #4]
            add r2, r3
            ldr r3, [{١}, #12]
            adds {٠}, r2, r3
            str {٠}, [{١}, #8]
        """، مخرجات: [مجموع]، مدخلات: [م]، يبوظ: ["r2"، "r3"])
    }
    اطبع("{مجموع} {مصفوفة[٢]}")

    حط كبير: ط٣٢ = ٠
    حط مض: ص٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            ldr {٠}, =0xDEADBEEF
            mov r2, #7
            mvn r3, #5
            mul {١}, r2, r3
            cmp r2, r3
            bgt تمام
            mov {١}, #0
        تمام:
        """، مخرجات: [كبير، مض]، يبوظ: ["r2"، "r3"])
    }
    اطبع("{كبير} {مض}")

    حط مض٢: ص٣٢ = ٠
    خلي واحد_وعشرين: ص٣٢ = ٢١
    على مسؤوليتي {
        @تجميع("""
            mov r0, {١}
            bl ضعف
            mov {٠}, r0
        """، مخرجات: [مض٢]، مدخلات: [واحد_وعشرين])
    }
    اطبع("{مض٢}")

    حط ق: ط٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            ldr r2, =عداد
            ldr {٠}, [r2]
            add r3, {٠}, #1
            str r3, [r2]
        """، مخرجات: [ق]، يبوظ: ["r2"، "r3"])
    }
    اطبع("{ق} {عداد}")

    حط قناع: ط٣٢ = ٩
    على مسؤوليتي { @تجميع("mrs {٠}, primask"، مخرجات: [قناع]) }
    على مسؤوليتي { ارفع_العلم() }
    اطبع("{قناع} {علم}")
}
'''
RUN_EXPECTED = "123\n15\n7 7\n3735928559 -42\n42\n42 43\n0 77\n"

ENC_LINES = """\
movw r11, #0xABCD|movw fp, #0xabcd
add r0, r1, r2|add.w r0, r1, r2
adds r0, r1, r2|adds.w r0, r1, r2
sub r3, r4, r5|sub.w r3, r4, r5
subs r3, r4|subs.w r3, r3, r4
and r0, r1, r2, lsl #3|and.w r0, r1, r2, lsl #3
ands r0, r1, r2|ands.w r0, r1, r2
orr r8, r9, r10|orr.w r8, sb, sl
orrs r8, r9, #0xff|orrs r8, sb, #0xff
eor r0, r1, #0x100|eor r0, r1, #0x100
eors r0, r0, r1|eors.w r0, r0, r1
bic r0, r1, #0xff00|bic r0, r1, #0xff00
bics r0, r1, r2|bics.w r0, r1, r2
orn r0, r1, r2|orn r0, r1, r2
rsb r0, r1, #0|rsb.w r0, r1, #0
rsbs r0, r1, r2, asr #31|rsbs r0, r1, r2, asr #31
adc r0, r1, r2|adc.w r0, r1, r2
sbc r0, r1, #1|sbc r0, r1, #1
add r0, r1, #4095|addw r0, r1, #0xfff
sub sp, sp, #16|sub.w sp, sp, #0x10
add r0, r0, #0x12001200|add.w r0, r0, #0x12001200
add r0, r0, #0x34343434|add.w r0, r0, #0x34343434
add r0, r0, #0x3fc00000|add.w r0, r0, #0x3fc00000
mov r0, r1|mov.w r0, r1
movs r0, #1|movs.w r0, #1
mov r0, #0x1234|movw r0, #0x1234
mvn r0, #0|mvn r0, #0
mvns r0, r1|mvns.w r0, r1
mov r0, r1, lsr #4|lsr.w r0, r1, #4
movt r0, #0xBEEF|movt r0, #0xbeef
ldr r0, =0x12345678|movw r0, #0x5678 ; movt r0, #0x1234
cmp r0, #1|cmp.w r0, #1
cmp r0, r1|cmp.w r0, r1
cmn r0, #1|cmn.w r0, #1
tst r0, #0x80000000|tst.w r0, #-0x80000000
teq r0, r1|teq.w r0, r1
lsl r0, r1, #2|lsl.w r0, r1, #2
lsr r0, r1, #31|lsr.w r0, r1, #0x1f
asr r0, r1, #1|asr.w r0, r1, #1
ror r0, r1, #8|ror.w r0, r1, #8
lsls r0, r1, #2|lsls.w r0, r1, #2
lsl r0, r1, r2|lsl.w r0, r1, r2
asrs r0, r1, r2|asrs.w r0, r1, r2
mul r0, r1, r2|mul r0, r1, r2
sdiv r0, r1, r2|sdiv r0, r1, r2
udiv r0, r1, r2|udiv r0, r1, r2
mls r0, r1, r2, r3|mls r0, r1, r2, r3
umull r0, r1, r2, r3|umull r0, r1, r2, r3
smull r0, r1, r2, r3|smull r0, r1, r2, r3
clz r0, r1|clz r0, r1
rbit r0, r1|rbit r0, r1
rev r0, r1|rev.w r0, r1
ldr r0, [r1]|ldr.w r0, [r1]
ldr r0, [r1, #4]|ldr.w r0, [r1, #4]
ldr r0, [r1, #-4]|ldr r0, [r1, #-0x4]
ldrb r0, [r1, #4095]|ldrb.w r0, [r1, #0xfff]
ldrh r0, [r1, #-255]|ldrh r0, [r1, #-0xff]
ldrsb r0, [r1, #1]|ldrsb.w r0, [r1, #1]
ldrsh r0, [r1, #2]|ldrsh.w r0, [r1, #2]
str r0, [sp, #8]|str.w r0, [sp, #8]
strb r0, [r1, #3]|strb.w r0, [r1, #3]
strh r0, [r1, #-2]|strh r0, [r1, #-0x2]
str r0, [sp, #-4]!|str r0, [sp, #-0x4]!
ldr r0, [sp], #4|ldr r0, [sp], #4
ldr r0, [r1, #8]!|ldr r0, [r1, #8]!
str r0, [r1], #-8|str r0, [r1], #-8
ldr r0, [r1, r2]|ldr.w r0, [r1, r2]
ldr r0, [r1, r2, lsl #2]|ldr.w r0, [r1, r2, lsl #2]
push {{r4, lr}}|push {r4, lr}
pop {{r4, pc}}|pop {r4, pc}
push {{r4-r11, lr}}|push.w {r4, r5, r6, r7, r8, sb, sl, fp, lr}
pop {{r4-r11, pc}}|pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}
push {{r8}}|str r8, [sp, #-0x4]!
pop {{r9}}|ldr sb, [sp], #4
ldrex r0, [r1]|ldrex r0, [r1]
ldrex r0, [r1, #8]|ldrex r0, [r1, #8]
strex r2, r0, [r1]|strex r2, r0, [r1]
فوق:|
b فوق|b.w @308
beq فوق|beq.w @308
bne تحت|bne.w @334
blt تحت|blt.w @334
bhs تحت|bhs.w @334
cbz r0, تحت|cbz r0, @334
cbnz r7, تحت|cbnz r7, @334
nop|nop
تحت:|
bl فوق|bl @308
bx lr|bx lr
blx r3|blx r3
cpsid i|cpsid i
cpsie i|cpsie i
cpsid f|cpsid f
cpsie f|cpsie f
mrs r0, primask|mrs r0, primask
mrs r1, control|mrs r1, control
mrs r2, psp|mrs r2, psp
msr basepri, r0|msr basepri, r0
msr msp, r1|msr msp, r1
msr faultmask, r2|msr faultmask, r2
wfi|wfi
wfe|wfe
yield|yield
sev|sev
svc #0x12|svc #0x12
bkpt #0xab|bkpt #0xab
udf #1|udf #1
isb|isb sy
dsb|dsb sy
dmb|dmb sy
movw r11, #0xDCBA|movw fp, #0xdcba
"""


def enc_program() -> "tuple[str, list[str]]":
    source, expected = [], []
    for line in ENC_LINES.splitlines():
        text, want = line.split("|")
        source.append("        " + text)
        expected.extend(w.strip() for w in want.split(";") if w.strip())
    program = ('دالة ابدأ() { على مسؤوليتي { كتلة() } }\n\n@بدون_مقدمة\nعلى مسؤوليتي دالة كتلة() {\n'
               '    @تجميع("""\n%s\n    """)\n}\n' % "\n".join(source))
    return program, expected


def text_lines(elf: bytes) -> "list[tuple[int, str]]":
    phoff, = struct.unpack_from("<I", elf, 28)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
    md.skipdata = True
    out = []
    for i in range(phnum):
        typ, off, vaddr, _, filesz, _, flags, _ = struct.unpack_from("<8I", elf, phoff + i * phentsize)
        if typ == 1 and flags & 1:
            out.extend((ins.address, re.sub(r"\s+", " ", "%s %s" % (ins.mnemonic, ins.op_str)).strip())
                       for ins in md.disasm(elf[off:off + filesz], vaddr))
    return out


BRANCH = re.compile(r"^(b(?!kpt|ic)\S*|cbn?z)\b(.*)#0x([0-9a-f]+)$")

REFUSALS = [
    ("mov r4, r0", "أرم٣٢", "الرجيستر ده محجوز"),
    ("add r0, r0, #0x12345", "أرم٣٢", "ماتترمّزش كثابت Thumb-2"),
    ("cbz r8, هنا ; هنا:", "أرم٣٢", "عايزة رجيستر من r0 لـr7"),
    ("frob r0", "أرم٣٢", "مش تعليمة معروفة"),
    ("mrs x0, daif", "أرم٣٢", "النص ده A64، والآلة Thumb-2"),
    ("wfi", "أرم٣٢-م٠", "«@تجميع» مش متاحة على الهدف ده"),
]


@unittest.skipUnless(qemu("qemu-system-arm"), "QEMU not installed")
class AsmThumb(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-asm-thumb-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, text: str, row: str, *flags: str) -> "tuple[subprocess.CompletedProcess, str]":
        assert self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        # QEMU على ويندوز مابيفتحش مسار عربي.
        out = os.path.join(self._tmp.name, "img_%s_%s.elf" % (abs(hash(name + row)), len(flags)))
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", row, "--من_غير_مخزن",
                               *flags, "--ناتج", out], capture_output=True, timeout=300)
        return done, out

    @unittest.skipUnless(capstone is not None, "capstone مش موجودة")
    def test_encodings_match_capstone(self) -> None:
        program, expected = enc_program()
        done, elf = self.build("كلمات", program, "أرم٣٢")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        with open(elf, "rb") as f:
            lines = text_lines(f.read())
        start = next(i for i, (_, t) in enumerate(lines) if t == "movw fp, #0xabcd")
        base = lines[start][0]
        got = []
        for _, text in lines[start:start + len(expected)]:
            m = BRANCH.match(text)
            if m:
                text = "%s%s@%d" % (m.group(1), m.group(2), int(m.group(3), 16) - base)
            got.append(text)
        self.assertEqual(expected, got)
        # عارية: قبل أول كلمة «bx lr» بتاعة الدالة اللي قبلها، وبعد آخر كلمة مفيش «bx lr».
        self.assertEqual("bx lr", lines[start - 1][1])
        self.assertNotEqual("bx lr", lines[start + len(expected)][1])

    def test_runs_on_mps2(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                done, elf = self.build("شغّل", RUN, "أرم٣٢", *flags)
                self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
                ran = subprocess.run([qemu("qemu-system-arm"), "-M", "mps2-an385", "-kernel", elf, "-display", "none",
                                      "-monitor", "none", "-serial", "null", "-semihosting-config",
                                      "enable=on,target=native"], capture_output=True, timeout=120)
                self.assertEqual(RUN_EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"))

    def test_refusals_name_their_reason(self) -> None:
        for text, row, reason in REFUSALS:
            with self.subTest(text=text, row=row):
                program = 'دالة ابدأ() {\n    على مسؤوليتي { @تجميع("%s") }\n}\n' % text
                done, _ = self.build("رفض", program, row)
                self.assertNotEqual(0, done.returncode)
                self.assertIn(reason, done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
