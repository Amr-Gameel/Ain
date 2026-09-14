"""ترويسة سي لصادرات عين (M15 W-13): ``عين ابني … --ترويسة ملف.h``.

``مترجم/ترويسة_سي.عين`` بيكتب الترويسة من جدول الأنواع: ``struct``/``union`` بحقولها بالترتيب،
و``typedef`` لمؤشر الدالة، والمصفوفة جوه الهيكل بأبعادها، والمتغير المصدّر ``extern``. الحُكّام:

1. clang بيقبل الترويسة سي C11 ``-pedantic`` وسي++17 من غير تحذير.
2. برنامج سي بيعمل ``#include`` للترويسة وبيتربط بالـ``.so`` بتاعة عين (lld) وبيتأكد من كل حاجة:
   هيكل عشري بالقيمة، وقايمة متوصّلة بمؤشرات، ومؤشر دالة سي بتناديه عين، واتحاد سي، ومتغير عام —
   على ``ainbox`` (x86-64) وتحت WSL (arm64). لو ترتيب حقل واحد غلط الأرقام بتطلع غلط.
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
@تخطيط(سي)
نوع نقطة { س: ع٦٤، ص: ع٦٤ }

@تخطيط(سي)
نوع عقدة { القيمة: ص٣٢، التالية: *عقدة؟، الاسم: [٨]ط٨ }

اتحاد رقم_أو_كسر { صحيح: ص٦٤، كسر: ع٦٤ }

@تصدير @اسم("ain_norm2")
دالة مربع_الطول(ن: نقطة): ع٦٤ = ن.س * ن.س + ن.ص * ن.ص

@تصدير @اسم("ain_sum_list")
دالة اجمع_القايمة(أول: *عقدة؟): ص٦٤ {
    حط مجموع: ص٦٤ = ٠
    حط ع = أول
    على مسؤوليتي {
        طول ما ع ≠ مفيش {
            خلي ن = أكيد(ع)
            مجموع += ن.القيمة زي ص٦٤
            ع = ن.التالية
        }
    }
    رجّع مجموع
}

@تصدير @اسم("ain_apply")
دالة طبّقها(ف: دالة(ص٦٤): ص٦٤، س: ص٦٤): ص٦٤ = ف(س)

@تصدير @اسم("ain_bits")
دالة بتات(ر: رقم_أو_كسر): ط٦٤ = على مسؤوليتي { ر.صحيح زي ط٦٤ }

@تصدير @اسم("ain_counter")
حط عداد: ص٣٢ = ٧
"""

USER = r"""
#include "ain_hdr.h"
static int64_t twice(int64_t x) { return 2 * x; }
int c_main(void) {
    int code = 0;
    نقطة p = { 3, 4 };
    if (ain_norm2(p) != 25) code |= 1;
    عقدة b = { 5, 0, {0} };
    عقدة a = { 7, &b, {0} };
    if (ain_sum_list(&a) != 12) code |= 2;
    if (ain_apply(twice, 21) != 42) code |= 4;
    رقم_او_كسر r; r.صحيح = 99;
    if (ain_bits(r) != 99) code |= 8;
    if (ain_counter != 7) code |= 16;
    return code;
}
#if defined(__x86_64__)
__asm__(".text\n.globl _start\n_start:\n and $-16, %rsp\n call c_main\n mov %eax, %edi\n mov $60, %eax\n syscall\n");
#elif defined(__aarch64__)
__asm__(".text\n.globl _start\n_start:\n bl c_main\n mov x8, #93\n svc #0\n");
#endif
"""

LOADERS = {"x86_64-linux-gnu": "/lib64/ld-linux-x86-64.so.2", "aarch64-linux-gnu": "/lib/ld-linux-aarch64.so.1"}


@unittest.skipIf(shutil.which("clang") is None, "مفيش clang — هو الحَكَم على الترويسة")
class CHeader(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-hdr-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, target: str, triple: str) -> str:
        assert self._tmp and self._exe
        d = os.path.join(self._tmp.name, triple)
        os.makedirs(d, exist_ok=True)
        src = os.path.join(d, "hdr.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(AIN)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", target, "--مكتبة_مشتركة",
                               "--ترويسة", os.path.join(d, "ain_hdr.h"), "--ناتج", os.path.join(d, "libhdr.so")],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        user = os.path.join(d, "user.c")
        with open(user, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(USER)
        for lang in (["-x", "c", "-std=c11", "-pedantic"], ["-x", "c++", "-std=c++17"]):
            with self.subTest(lang[1]):
                check = subprocess.run(["clang", "--target=" + triple, *lang, "-Wall", "-Wextra", "-Werror",
                                        "-ffreestanding", "-fsyntax-only", "-include", os.path.join(d, "ain_hdr.h"),
                                        "-"], input=b"", capture_output=True, timeout=TIMEOUT)
                self.assertEqual(check.returncode, 0, check.stderr.decode("utf-8", "replace"))
        prog = os.path.join(d, "user")
        link = subprocess.run(["clang", "--target=" + triple, "-O1", "-ffreestanding", "-fno-builtin",
                               "-fno-stack-protector", "-fPIE", "-pie", "-nostdlib", "-fuse-ld=lld",
                               "-Wl,--dynamic-linker=" + LOADERS[triple], user, "-L" + d, "-lhdr", "-o", prog],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(link.returncode, 0, link.stderr.decode("utf-8", "replace"))
        return d

    def test_x64_consumer_on_ainbox(self) -> None:
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        d = self.build("لينكس-x64", "x86_64-linux-gnu")
        remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                capture_output=True, timeout=60).stdout.decode().strip()
        try:
            subprocess.run(["scp", "-q", "-o", "BatchMode=yes", os.path.join(d, "user"), os.path.join(d, "libhdr.so"),
                            "%s:%s/" % (X64_HOST, remote)], check=True, capture_output=True, timeout=120)
            ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                  "cd %s && chmod +x user && LD_LIBRARY_PATH=. ./user" % remote],
                                 capture_output=True, timeout=60)
        finally:
            subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                           capture_output=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))

    def test_arm64_consumer_under_wsl(self) -> None:
        if not wsl_available():
            self.skipTest("مفيش WSL arm64")
        d = self.build("لينكس-arm64", "aarch64-linux-gnu")
        ran = wsl("t=$(mktemp -d) && cp '%s/user' '%s/libhdr.so' \"$t\" && cd \"$t\" && chmod +x user && "
                  "LD_LIBRARY_PATH=. ./user; rc=$?; cd / && rm -rf \"$t\"; exit $rc" % (wsl_path(d), wsl_path(d)))
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
