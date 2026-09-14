"""ملف كائني من عين (M15 W-12): ``--كائن`` بيطلّع ``.o`` رابط تاني بيربطه في برنامج سي.

``اربط_كائن`` (``مترجم/ملف_إلف.عين``) مابيحلّش حاجة: كل تصحيح تموضع ``RELA`` على رمز قسم هدفه
(``ADR_PREL_PG_HI21``/``ADD_ABS_LO12_NC``/``LDST*``/``CALL26``/``ABS64`` على arm64، و``PC32``/``64`` على
x86-64)، والصادرات رموز عامة والباقي محلي، والاستيراد خانة عليها تموضع مطلق على رمز مش متعرّف.
الحُكّام رابطين مش احنا: ``ld.lld`` (clang على اللابتوب) وGNU ``ld`` (WSL) بيربطوا الـ``.o`` مع ``_start``
مكتوبة بسي بتنادي صادرات عين، وعين بتنادي دالة سي، والبرنامج بيشتغل تحت WSL وعلى ``ainbox``.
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

from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402
from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402
from test_linux_corpus import X64_HOST, ssh_available  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 600.0

AIN = """\
بره "c" {
    @اسم("c_twice")
    دالة مرتين(س: ص٦٤): ص٦٤
}

@تصدير @اسم("ain_add3")
دالة زوّد(س: ص٦٤): ص٦٤ = على مسؤوليتي { مرتين(س) } + ٨

@تصدير @اسم("ain_mix")
دالة اخلط(أ: ص٦٤، ب: ع٦٤): ع٦٤ = (أ زي ع٦٤) * ب

خلي أسامي = ["صفر"، "واحد"، "اتنين"]

@تصدير @اسم("ain_name_len")
دالة طول_الاسم(ي: مقاس): مقاس = أسامي[ي].بايتات().طول

@تصدير @اسم("ain_greet")
دالة سلّم() {
    اطبع("أهلا من ملف كائني بتاع عين")
}
"""

START = r"""
long ain_add3(long);
double ain_mix(long, double);
unsigned long ain_name_len(unsigned long);
void ain_greet(void);
long c_twice(long x) { return 2 * x; }
int c_main(void) {
    int code = 0;
    if (ain_add3(5) != 18) code |= 1;
    if (ain_mix(3, 2.5) != 7.5) code |= 2;
    if (ain_name_len(2) != 10) code |= 4;
    ain_greet();
    return code;
}
#if defined(__x86_64__)
__asm__(".text\n.globl _start\n_start:\n and $-16, %rsp\n call c_main\n mov %eax, %edi\n mov $60, %eax\n syscall\n");
#elif defined(__aarch64__)
__asm__(".text\n.globl _start\n_start:\n bl c_main\n mov x8, #93\n svc #0\n");
#endif
"""

GREETING = "أهلا من ملف كائني بتاع عين\n"


@unittest.skipIf(shutil.which("clang") is None, "مفيش clang — بيبني _start وبيربط بـlld")
class ElfObject(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-elf-o-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def objects(self, target: str, triple: str) -> "tuple[str, str]":
        assert self._tmp and self._exe
        d = os.path.join(self._tmp.name, target)
        os.makedirs(d, exist_ok=True)
        src = os.path.join(d, "ain.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(AIN)
        ain_o = os.path.join(d, "ain.o")
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", target, "--كائن",
                               "--ناتج", ain_o], capture_output=True, timeout=TIMEOUT)
        self.assertTrue(done.returncode == 0 and os.path.isfile(ain_o), done.stderr.decode("utf-8", "replace"))
        c = os.path.join(d, "start.c")
        with open(c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(START)
        start_o = os.path.join(d, "start.o")
        cc = subprocess.run(["clang", "--target=" + triple, "-O1", "-ffreestanding", "-fno-builtin",
                             "-fno-stack-protector", "-c", c, "-o", start_o], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(cc.returncode, 0, cc.stderr.decode("utf-8", "replace"))
        return start_o, ain_o

    def lld(self, triple: str, start_o: str, ain_o: str, out: str) -> None:
        done = subprocess.run(["clang", "--target=" + triple, "-nostdlib", "-static", "-fuse-ld=lld",
                               start_o, ain_o, "-o", out], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def test_arm64_lld_and_gnu_ld(self) -> None:
        if not wsl_available():
            self.skipTest("مفيش WSL arm64")
        start_o, ain_o = self.objects("لينكس-arm64", "aarch64-linux-gnu")
        d = os.path.dirname(ain_o)
        relocs = wsl("readelf -rsW '%s'" % wsl_path(ain_o)).stdout.decode("utf-8", "replace")
        for kind in ("R_AARCH64_ADR_PREL_PG_HI21", "R_AARCH64_ADD_ABS_LO12_NC", "R_AARCH64_CALL26",
                     "R_AARCH64_ABS64"):
            self.assertIn(kind, relocs)
        self.assertRegex(relocs, r"R_AARCH64_ABS64\s+0+ c_twice \+ 0")
        self.assertRegex(relocs, r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+ ain_add3\n")
        self.lld("aarch64-linux-gnu", start_o, ain_o, os.path.join(d, "p_lld"))
        wd = wsl_path(d)
        linked = wsl("cd '%s' && ld -static -o p_bfd start.o ain.o" % wd)
        self.assertEqual(linked.returncode, 0, linked.stderr.decode("utf-8", "replace"))
        for image in ("p_lld", "p_bfd"):
            with self.subTest(image):
                ran = wsl("t=$(mktemp -d) && cp '%s/%s' \"$t/p\" && chmod +x \"$t/p\" && \"$t/p\"; rc=$?; "
                          "rm -rf \"$t\"; exit $rc" % (wd, image))
                self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, GREETING),
                                 ran.stderr.decode("utf-8", "replace"))

    def test_x64_lld_on_ainbox(self) -> None:
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        start_o, ain_o = self.objects("لينكس-x64", "x86_64-linux-gnu")
        out = os.path.join(os.path.dirname(ain_o), "p_lld")
        self.lld("x86_64-linux-gnu", start_o, ain_o, out)
        remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                capture_output=True, timeout=60).stdout.decode().strip()
        try:
            subprocess.run(["scp", "-q", "-o", "BatchMode=yes", out, "%s:%s/p" % (X64_HOST, remote)],
                           check=True, capture_output=True, timeout=120)
            ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                  "cd %s && chmod +x p && ./p" % remote], capture_output=True, timeout=60)
        finally:
            subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                           capture_output=True, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, GREETING),
                         ran.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
