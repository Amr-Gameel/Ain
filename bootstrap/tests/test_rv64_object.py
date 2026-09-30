"""ق-١٠ -- ``عين ابني --كائن`` على صف ``ريسك٦٤``: ملف ELF64 قابل للربط (``ET_REL``، ``EM_RISCV``) رابط تاني بيكمّله.

نفس مكتبة ``test_elf32_object`` (نداء ``بره`` للناحية التانية، وجدول نصوص، وعام بيتغير، وحجز من الكومة، وخرج
semihosting) بتتبني ``--هدف ريسك٦٤ --كائن``، ومعاها ملفين عين كمان -- ``_start`` عاري بـ``@تجميع`` و«رئيسي» بيستورد
المكتبة -- و``ld.lld`` بيربط التلاتة ويحل ``R_RISCV_CALL_PLT`` و``R_RISCV_PCREL_HI20``/``PCREL_LO12_I`` و``R_RISCV_64``
بين الملفات. الحَكَم مش قارينا:

* ``llvm-readelf`` بيقول ``REL``/``RISC-V``/``ELF64`` وبيعدّ التموضعات، و``llvm-objdump -dr`` بيفكّ الكود وبيسمّي
  كل تموضع (ولا واحد ``R_RISCV_NONE`` أو صنف مش معروف)، وكل ``PCREL_LO12_I`` رمزه لافتة على ``auipc`` عليها ``HI20``.
* الصورة المربوطة بتشتغل تحت ``qemu-system-riscv64 -M virt -bios none -m 128M`` بنفس خرج صورة ``ريسك٦٤`` المباشرة
  لبرنامج واحد بيعمل نفس الحاجة، على ‎-O0 و‎-O1.
* ملف كائني من غير ``@تصدير`` بيترفض بالاسم، و``--كائن`` مع ``--صيغة عويس`` كمان.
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

from test_c32_corpus import qemu  # noqa: E402
from test_elf32_object import EXPECTED, LIB, MAIN_RV  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
LLVM = "/opt/homebrew/opt/llvm/bin"
MACHINE = ["-M", "virt", "-bios", "none", "-m", "128M", "-display", "none", "-monitor", "none", "-serial", "null",
           "-semihosting-config", "enable=on,target=native"]


def tool(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    path = os.path.join(LLVM, name)
    return path if os.path.isfile(path) else None


# الخروج على RV64 بكتلة {السبب، الكود} مش بالسبب في `a1` زي RV32.
START = """\
بره "c" {
    @اسم("ain_main")
    دالة رئيسي()
}

دالة مدخل() {
    على مسؤوليتي { رئيسي() }
}

@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ_هنا() {
    @تجميع(\"\"\"
        li sp, 0x88000000
        call مدخل
        addi sp, sp, -16
        li t0, 0x20026
        sd t0, 0(sp)
        sd zero, 8(sp)
        li a0, 0x18
        mv a1, sp
        slli zero, zero, 0x1f
        ebreak
        srai zero, zero, 7
    \"\"\")
}
"""

LINK = """\
SECTIONS {
  . = 0x80000000;
  .text : { start.o(.text) *(.text) }
  .data : { *(.data) }
}
__ain_heap_start = 0x80400000;
ENTRY(_start)
"""

# نفس الخمس سطور من صورة واحدة من غير رابط: الحَكَم على إن الربط ماغيّرش حاجة.
DIRECT = LIB.replace('بره "c" {\n    @اسم("c_twice")\n    دالة مرتين(س: ص٣٢): ص٣٢\n}\n', "") + """
دالة مرتين(س: ص٣٢): ص٣٢ = س * ٢

دالة ابدأ() {
    اطبع("{زوّد(١٧)}")
    اطبع("{طول_الاسم(١)}")
    سلّم()
    اطبع("{زوّد_العداد()} {زوّد_العداد()}")
    اطبع("{اجمع(١٠٠)}")
}
"""

KNOWN = {"R_RISCV_CALL_PLT", "R_RISCV_PCREL_HI20", "R_RISCV_PCREL_LO12_I", "R_RISCV_64"}


@unittest.skipUnless(tool("ld.lld") and tool("llvm-readelf") and tool("llvm-objdump"), "مفيش ld.lld وأدوات LLVM")
class Rv64Object(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-obj64-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def dir_for(self, name: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, where: str, name: str, text: str) -> str:
        path = os.path.join(where, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def ain(self, src: str, out: str, *flags: str) -> "subprocess.CompletedProcess[bytes]":
        return subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", "ريسك٦٤", "--من_غير_مخزن", *flags,
                               "--ناتج", out], capture_output=True, timeout=300)

    def ain_object(self, where: str, name: str, text: str, *flags: str) -> str:
        src = self.write(where, name + ".عين", text)
        out = os.path.join(where, name + ".o")
        done = self.ain(src, out, "--كائن", *flags)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return out

    def check(self, args: "list[str]", cwd: str) -> str:
        done = subprocess.run([tool(args[0]) or args[0], *args[1:]], capture_output=True, cwd=cwd, timeout=300)
        self.assertEqual(0, done.returncode, (args[0], done.stderr.decode("utf-8", "replace")))
        self.assertEqual(b"", done.stderr, (args, done.stderr.decode("utf-8", "replace")))
        return done.stdout.decode("utf-8", "replace")

    def judge_object(self, where: str, obj: str) -> None:
        """قرّاء LLVM: ترويسة ELF64 قابلة للربط، وكل تموضع صنفه معروف، وكل ‏LO12 رمزه لافتة على HI20."""
        head = self.check(["llvm-readelf", "-h", obj], where)
        self.assertRegex(head, r"Class:\s+ELF64")
        self.assertRegex(head, r"Type:\s+REL \(Relocatable file\)")
        self.assertRegex(head, r"Machine:\s+RISC-V")
        relocs = self.check(["llvm-readelf", "-r", "-s", obj], where)
        kinds = set(re.findall(r"\b(R_RISCV_\w+)", relocs))
        self.assertTrue(kinds, relocs)
        self.assertLessEqual(kinds, KNOWN, relocs)
        dump = self.check(["llvm-objdump", "-dr", "--no-show-raw-insn", obj], where)
        # `auipc` عليها HI20 عند عنوان X، والـLO12 اللي بعدها رمزه لافتة قيمتها X.
        labels = {int(v, 16): n for v, n in re.findall(r"^\s*\d+:\s+([0-9a-f]{16})\s+0\s+NOTYPE\s+LOCAL\s+\w+\s+1\s+"
                                                        r"(\.Lpcrel_hi\d+)$", relocs, re.M)}
        his = {int(a, 16) for a in re.findall(r"^\s*([0-9a-f]+):\s+R_RISCV_PCREL_HI20\b", dump, re.M)}
        los = re.findall(r"^\s*[0-9a-f]+:\s+R_RISCV_PCREL_LO12_I\s+(\S+)", dump, re.M)
        self.assertTrue(his and los, dump[:2000])
        self.assertEqual(len(his), len(los))
        for name in los:
            where_ = next((a for a, n in labels.items() if n == name), None)
            self.assertIsNotNone(where_, name)
            self.assertIn(where_, his, name)

    def run_image(self, image: str) -> "subprocess.CompletedProcess[bytes]":
        return subprocess.run([qemu("qemu-system-riscv64") or "", *MACHINE, "-kernel", image], capture_output=True,
                              timeout=120)

    def test_three_objects_link_and_run(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                where = self.dir_for("rv64_%d" % len(flags))
                start = self.ain_object(where, "start", START, *flags)
                main = self.ain_object(where, "main", MAIN_RV, *flags)
                lib = self.ain_object(where, "lib", LIB, *flags)
                for obj in (start, main, lib):
                    self.judge_object(where, obj)
                self.write(where, "link.ld", LINK)
                self.check(["ld.lld", "-T", "link.ld", "start.o", "main.o", "lib.o", "-o", "out.elf"], where)
                if not qemu("qemu-system-riscv64"):
                    continue
                ran = self.run_image(os.path.join(where, "out.elf"))
                self.assertEqual(EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"), ran.stderr[-400:])
                self.assertEqual(0, ran.returncode)
                # والصورة المباشرة (من غير رابط) بتطبع نفس السطور.
                direct = os.path.join(where, "direct.elf")
                done = self.ain(self.write(where, "direct.عين", DIRECT), direct, *flags)
                self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
                ran = self.run_image(direct)
                self.assertEqual(EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"), ran.stderr[-400:])

    def test_refusals(self) -> None:
        where = self.dir_for("refused")
        src = self.write(where, "فاضي.عين", "دالة مساعد(): ص٣٢ = ٤٢\n")
        done = self.ain(src, os.path.join(where, "x.o"), "--كائن")
        self.assertEqual(1, done.returncode)
        self.assertIn("خطأ: ريسك٦٤: «--كائن» من غير ولا دالة «@تصدير»", done.stderr.decode("utf-8", "replace"))
        src = self.write(where, "مصدّرة.عين", "@تصدير @اسم(\"f\")\nدالة مساعد(): ص٣٢ = ٤٢\n")
        done = self.ain(src, os.path.join(where, "y.o"), "--كائن", "--صيغة", "عويس")
        self.assertEqual(1, done.returncode)
        self.assertIn("خطأ: «--كائن» و«--صيغة عويس» مع بعض مالهمش معنى", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
