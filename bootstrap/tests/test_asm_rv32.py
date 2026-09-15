"""M16 W-22 -- ``@تجميع`` on the native RV32 rows (``ريسك٣٢`` and ``ريسك٣٢-إ``).

Three judges:

* **Encodings.** One naked function holds every instruction the assembler knows, between two ``lui t6`` markers;
  capstone disassembles the image and the lines must match, word for word -- branch offsets, ``li`` splitting,
  CSR names and the atomics included. Nothing may sit before the first marker or after the last one inside the
  function (``@بدون_مقدمة`` means no prologue, no epilogue and no return).
* **Execution.** Operands in and out, a loop with a clobbered ``t0``, loads and stores through a pointer, ``call``
  to an Ain function, ``la`` of a global, a CSR read and a naked function, on ``ريسك٣٢`` at -O0/-O1 and on
  ``ريسك٣٢-إ`` at -O1, under QEMU semihosting; the expected lines are computed by hand.
* **Refusals.** A write to a reserved register, a register rv32e does not have, an unknown instruction, a missing
  label, and a 64-bit operand on a 32-bit machine each name their reason.
"""

from __future__ import annotations

import os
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

RUN = r'''
حط عداد: ط٣٢ = ٤٢
حط علم: ط٣٢ = ٠

دالة ضعف(س: ص٣٢): ص٣٢ { رجّع س * ٢ }

@بدون_مقدمة
على مسؤوليتي دالة ارفع_العلم() {
    @تجميع("""
        la t0, علم
        li t1, 77
        sw t1, 0(t0)
        ret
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
            li {٠}, 0
            li t0, 5
        لف:
            add {٠}, {٠}, t0
            addi t0, t0, -1
            bnez t0, لف
        """، مخرجات: [ع]، يبوظ: ["t0"])
    }
    اطبع("{ع}")

    حط مصفوفة: [٤]ط٣٢ = [١، ٢، ٣، ٤]
    حط م: *ط٣٢ = على مسؤوليتي { &مصفوفة[٠] زي *ط٣٢ }
    حط مجموع: ط٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            lw t1, 0({١})
            lw t2, 4({١})
            add t1, t1, t2
            lw t2, 12({١})
            add {٠}, t1, t2
            sw {٠}, 8({١})
        """، مخرجات: [مجموع]، مدخلات: [م]، يبوظ: ["t1"، "t2"])
    }
    اطبع("{مجموع} {مصفوفة[٢]}")

    حط كبير: ط٣٢ = ٠
    حط مض: ص٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            li {٠}, 0xDEADBEEF
            li t0, 7
            li t1, -6
            sub {١}, t1, t0
            bgt t0, t1, تمام
            li {١}, 0
        تمام:
        """، مخرجات: [كبير، مض]، يبوظ: ["t0"، "t1"])
    }
    اطبع("{كبير} {مض}")

    حط مض٢: ص٣٢ = ٠
    خلي واحد_وعشرين: ص٣٢ = ٢١
    على مسؤوليتي {
        @تجميع("""
            mv a0, {١}
            call ضعف
            mv {٠}, a0
        """، مخرجات: [مض٢]، مدخلات: [واحد_وعشرين])
    }
    اطبع("{مض٢}")

    حط ق: ط٣٢ = ٠
    على مسؤوليتي {
        @تجميع("""
            la t0, عداد
            lw {٠}, 0(t0)
            addi t1, {٠}, 1
            sw t1, 0(t0)
        """، مخرجات: [ق]، يبوظ: ["t0"، "t1"])
    }
    اطبع("{ق} {عداد}")

    حط هارت: ط٣٢ = ٩
    على مسؤوليتي { @تجميع("csrr {٠}, mhartid"، مخرجات: [هارت]) }
    على مسؤوليتي { ارفع_العلم() }
    اطبع("{هارت} {علم}")
}
'''
RUN_EXPECTED = "123\n15\n7 7\n3735928559 -13\n42\n42 43\n0 77\n"

ENC_LINES = """\
lui t6, 0xABCDE|lui t6, 0xabcde
add a0, a1, a2|add a0, a1, a2
sub t0, t1, t2|sub t0, t1, t2
sll a3, a4, a5|sll a3, a4, a5
slt a6, a7, t3|slt a6, a7, t3
sltu t4, t5, t6|sltu t4, t5, t6
xor s0, s1, s2|xor s0, s1, s2
srl s3, s4, s5|srl s3, s4, s5
sra s6, s7, s8|sra s6, s7, s8
or s9, s10, s11|or s9, s10, s11
and ra, sp, gp|and ra, sp, gp
mul a0, a1, a2|mul a0, a1, a2
mulh x10, x11, x12|mulh a0, a1, a2
mulhsu a0, a1, a2|mulhsu a0, a1, a2
mulhu a0, a1, a2|mulhu a0, a1, a2
div a0, a1, a2|div a0, a1, a2
divu a0, a1, a2|divu a0, a1, a2
rem a0, a1, a2|rem a0, a1, a2
remu a0, a1, a2|remu a0, a1, a2
addi a0, a1, -2048|addi a0, a1, -0x800
slti a0, a1, 2047|slti a0, a1, 0x7ff
sltiu a0, a1, 1|seqz a0, a1
xori a0, a1, -1|not a0, a1
ori a0, a1, 0x7f|ori a0, a1, 0x7f
andi a0, a1, #0xff|andi a0, a1, 0xff
slli a0, a1, 31|slli a0, a1, 0x1f
srli a0, a1, 1|srli a0, a1, 1
srai a0, a1, 7|srai a0, a1, 7
lui a0, 0xfffff|lui a0, 0xfffff
auipc a0, 0x12345|auipc a0, 0x12345
lb a0, -1(a1)|lb a0, -1(a1)
lh a0, 2(a1)|lh a0, 2(a1)
lw a0, (a1)|lw a0, 0(a1)
lbu a0, 2047(a1)|lbu a0, 0x7ff(a1)
lhu a0, -2048(a1)|lhu a0, -0x800(a1)
sb a0, -1(a1)|sb a0, -1(a1)
sh a0, 2(a1)|sh a0, 2(a1)
sw a0, 100(sp)|sw a0, 0x64(sp)
beq a0, a1, فوق|beq a0, a1, 8
bne a0, a1, فوق|bne a0, a1, 4
فوق:|
blt a0, a1, فوق|blt a0, a1, 0
bge a0, a1, تحت|bge a0, a1, 0x24
bltu a0, a1, تحت|bltu a0, a1, 0x20
bgeu a0, a1, تحت|bgeu a0, a1, 0x1c
bgt a0, a1, تحت|blt a1, a0, 0x18
ble a0, a1, تحت|bge a1, a0, 0x14
bgtu a0, a1, تحت|bltu a1, a0, 0x10
bleu a0, a1, تحت|bgeu a1, a0, 0xc
beqz a0, تحت|beqz a0, 8
bnez a0, تحت|bnez a0, 4
تحت:|
jal فوق|jal -0x28
jal t0, تحت|jal t0, -4
j فوق|j -0x30
jalr a0|jalr a0
jalr t0, 4(a1)|jalr t0, a1, 4
jr a2|jr a2
ret|ret
nop|nop
li a0, -5|addi a0, zero, -5
li a0, 0x12345678|lui a0, 0x12345 ; addi a0, a0, 0x678
li a0, 0x800|lui a0, 1 ; addi a0, a0, -0x800
mv a0, a1|mv a0, a1
not a0, a1|not a0, a1
neg a0, a1|neg a0, a1
seqz a0, a1|seqz a0, a1
snez a0, a1|snez a0, a1
ecall|ecall
ebreak|ebreak
wfi|wfi
mret|mret
sret|sret
fence.i|fence.i
csrrw a0, mstatus, a1|csrrw a0, mstatus, a1
csrrs a0, mie, a1|csrrs a0, mie, a1
csrrc a0, 0x344, a1|csrrc a0, mip, a1
csrrwi a0, mtvec, 5|csrrwi a0, mtvec, 5
csrrsi a0, mepc, 31|csrrsi a0, mepc, 0x1f
csrrci a0, mcause, 1|csrrci a0, mcause, 1
csrr a0, mhartid|csrr a0, mhartid
csrw mscratch, a1|csrw mscratch, a1
csrs mstatus, a1|csrs mstatus, a1
csrc mstatus, a1|csrc mstatus, a1
lr.w a0, (a1)|lr.w a0, (a1)
sc.w a0, a2, (a1)|sc.w a0, a2, (a1)
amoswap.w a0, a2, (a1)|amoswap.w a0, a2, (a1)
amoadd.w a0, a2, (a1)|amoadd.w a0, a2, (a1)
amoand.w a0, a2, (a1)|amoand.w a0, a2, (a1)
amoor.w a0, a2, (a1)|amoor.w a0, a2, (a1)
amoxor.w a0, a2, (a1)|amoxor.w a0, a2, (a1)
آخر: .word 0x00000013|nop
lui t6, 0xFEDCB|lui t6, 0xfedcb
"""


def enc_program() -> "tuple[str, list[str]]":
    source, expected = [], []
    for line in ENC_LINES.splitlines():
        text, want = line.split("|")
        source.append("        " + text)
        expected.extend(w.strip() for w in want.split(";") if w.strip())
    body = "\n".join(source)
    program = ('دالة ابدأ() { على مسؤوليتي { كتلة() } }\n\n@بدون_مقدمة\nعلى مسؤوليتي دالة كتلة() {\n    @تجميع("""\n%s\n    """)\n}\n'
               % body)
    return program, expected


def text_words(elf: bytes) -> "list[tuple[int, str]]":
    import struct
    phoff, = struct.unpack_from("<I", elf, 28)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    md = capstone.Cs(capstone.CS_ARCH_RISCV, capstone.CS_MODE_RISCV32 | capstone.CS_MODE_RISCVC)
    out = []
    for i in range(phnum):
        typ, off, vaddr, _, filesz, _, flags, _ = struct.unpack_from("<8I", elf, phoff + i * phentsize)
        if typ == 1 and flags & 1:
            out.extend((ins.address, ("%s %s" % (ins.mnemonic, ins.op_str)).strip())
                       for ins in md.disasm(elf[off:off + filesz], vaddr))
    return out


REFUSALS = [
    ("mv s1, a0", "ريسك٣٢", "الرجيستر ده محجوز"),
    ("li a6, 1", "ريسك٣٢-إ", "مش موجود على rv32e"),
    ("frob a0", "ريسك٣٢", "مش تعليمة معروفة"),
    ("j مكان", "ريسك٣٢", "بيتوصل بـ«call» أو «la» بس"),
]


@unittest.skipUnless(qemu("qemu-system-riscv32"), "QEMU not installed")
class AsmRV32(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-asm-rv32-", ignore_cleanup_errors=True)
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
        out = os.path.join(self._tmp.name, "img_%s_%s.elf" % (abs(hash(name)), len(flags)))
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", row, "--من_غير_مخزن",
                               *flags, "--ناتج", out], capture_output=True, timeout=300)
        return done, out

    def run_image(self, elf: str, cpu: "list[str]") -> str:
        done = subprocess.run([qemu("qemu-system-riscv32"), "-M", "virt", "-bios", "none", *cpu, "-kernel", elf,
                               "-display", "none", "-monitor", "none", "-serial", "null",
                               "-semihosting-config", "enable=on,target=native"], capture_output=True, timeout=120)
        return done.stdout.decode("utf-8").replace("\r\n", "\n")

    @unittest.skipUnless(capstone is not None, "capstone مش موجودة")
    def test_encodings_match_capstone(self) -> None:
        program, expected = enc_program()
        done, elf = self.build("كلمات", program, "ريسك٣٢")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        with open(elf, "rb") as f:
            words = text_words(f.read())
        start = next(i for i, (_, t) in enumerate(words) if t == "lui t6, 0xabcde")
        got = [t for _, t in words[start:start + len(expected)]]
        self.assertEqual(expected, got)
        # عارية: قبل أول كلمة آخر خاتمة الدالة اللي قبلها، وبعد آخر كلمة مفيش «ret».
        self.assertEqual("ret", words[start - 1][1])
        self.assertNotEqual("ret", words[start + len(expected)][1])

    def test_runs_on_rv32(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                done, elf = self.build("شغّل", RUN, "ريسك٣٢", *flags)
                self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
                self.assertEqual(RUN_EXPECTED, self.run_image(elf, []))

    def test_runs_on_rv32e(self) -> None:
        done, elf = self.build("شغّل_إ", RUN, "ريسك٣٢-إ", "-O1")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        # «rv32e» في QEMU معالج عريان: من غير Zicsr الـ«csrr» بتقع.
        self.assertEqual(RUN_EXPECTED, self.run_image(elf, ["-cpu", "rv32e,zicsr=true,sv32=off"]))

    def test_refusals_name_their_reason(self) -> None:
        for text, row, reason in REFUSALS:
            with self.subTest(text=text, row=row):
                program = 'دالة ابدأ() {\n    على مسؤوليتي { @تجميع("%s") }\n}\n' % text
                done, _ = self.build("رفض", program, row)
                self.assertNotEqual(0, done.returncode)
                self.assertIn(reason, done.stderr.decode("utf-8", "replace"))
        program = ('دالة ابدأ() {\n    حط س: ص٦٤ = ٠\n'
                   '    على مسؤوليتي { @تجميع("li {٠}, 1"، مخرجات: [س]) }\n}\n')
        done, _ = self.build("عرض", program, "ريسك٣٢")
        self.assertNotEqual(0, done.returncode)
        self.assertIn("مش بعرض رجيستر الآلة", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
