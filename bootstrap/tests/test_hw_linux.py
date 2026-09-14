"""«عتاد» و«عتاد.لينكس» و«خيوط.لينكس» و«وقت» (M15 W-15/W-16) — على نواة لينكس حقيقية من غير libc.

مفيش GPIO ولا I²C ولا SPI على WSL ولا على ``ainbox`` (والـmock محتاج root)، فالحُكّام:

1. **التخطيط والأرقام**: برنامج عين بيطبع ``@حجم``/``@إزاحة`` هياكل ``عتاد.لينكس`` وأرقام الـ``ioctl``،
   والأرقام بتبقى ``_Static_assert`` على ترويسات UAPI نفسها (``linux/gpio.h`` و``linux/i2c.h`` و``i2c-dev.h``
   و``spi/spidev.h`` و``asm/termbits.h``) وclang بيقبلها للهدف — arm64 وx86-64.
2. **اليوارت على طرفية وهمية حقيقية** (``/dev/ptmx``): ``افتح_منفذ`` بيحط termios خام، فـ``أهلا\\n`` بتوصل
   للطرف التاني ٩ بايت (من غير ``\\r``) و``\\r`` بيوصل زي ما هو؛ والشاهد العكسي: نفس الطرف من غير
   termios بيطلّع ١٠ بايت (``ONLCR``) — يعني الإعداد اتطبّق فعلا.
3. **الوقت الحقيقي**: ``ثبّت_على_نواة(٠)`` والقناع بعدها ١، و``اقفل_الذاكرة``، و``أولوية_حقيقية`` بتنجح أو
   بترجع ``مرفوض`` باسمها (من غير ``CAP_SYS_NICE``)، و١٠٠ دورة ١ كيلوهرتز بـ``وقت.نام_لحد`` عمرها ما
   صحيت بدري ومدتها ~١٠٠ مللي.
4. شريحة GPIO مش موجودة: ``مشكلة_عتاد.مش_موجود``.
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

from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402
from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402
from test_linux_corpus import X64_HOST, ssh_available  # noqa: E402
from test_c_bind import zig_include  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 600.0

TARGETS = {"لينكس-arm64": ("aarch64-linux-gnu", "aarch64"), "لينكس-x64": ("x86_64-linux-gnu", "x86")}

#: هيكل عين → هيكل سي، والحقول اللي إزاحتها بتتقارن.
STRUCTS = [
    ("قيم_خطوط", "struct gpio_v2_line_values", [("القناع", "mask")]),
    ("صفة_خط", "struct gpio_v2_line_attribute", [("القيمة", "values")]),
    ("صفة_إعداد", "struct gpio_v2_line_config_attribute", [("القناع", "mask")]),
    ("إعداد_خطوط", "struct gpio_v2_line_config", [("عدد_الصفات", "num_attrs"), ("الصفات", "attrs")]),
    ("طلب_خطوط", "struct gpio_v2_line_request",
     [("المستهلك", "consumer"), ("الإعداد", "config"), ("عدد_الخطوط", "num_lines"), ("المقبض", "fd")]),
    ("رسالة_i2c", "struct i2c_msg", [("الطول", "len"), ("المخزن", "buf")]),
    ("بيانات_i2c", "struct i2c_rdwr_ioctl_data", [("العدد", "nmsgs")]),
    ("نقلة_spi", "struct spi_ioc_transfer", [("الطول", "len"), ("السرعة", "speed_hz"), ("بتات_الكلمة", "bits_per_word")]),
    ("طرفية", "struct termios", [("المحلي", "c_lflag"), ("الخط", "c_line"), ("الحروف", "c_cc")]),
    ("وقت_نواة", "struct __kernel_timespec", [("نانو", "tv_nsec")]),
]
CONSTANTS = [("GPIO_V2_GET_LINE_IOCTL", "GPIO_V2_GET_LINE_IOCTL"),
             ("GPIO_V2_LINE_GET_VALUES_IOCTL", "GPIO_V2_LINE_GET_VALUES_IOCTL"),
             ("GPIO_V2_LINE_SET_VALUES_IOCTL", "GPIO_V2_LINE_SET_VALUES_IOCTL"),
             ("GPIO_V2_LINE_FLAG_INPUT", "GPIO_V2_LINE_FLAG_INPUT"),
             ("GPIO_V2_LINE_FLAG_OUTPUT", "GPIO_V2_LINE_FLAG_OUTPUT"),
             ("I2C_RDWR", "I2C_RDWR"), ("I2C_M_RD", "I2C_M_RD"),
             ("SPI_IOC_MESSAGE_1", "SPI_IOC_MESSAGE(1)"), ("TCGETS", "TCGETS"), ("TCSETS", "TCSETS")]

PTY = """\
هات عتاد
هات من عتاد { يوارت، مشكلة_عتاد }
هات عتاد.لينكس باسم هل
هات نظام.نواة_لينكس باسم نواة

دالة طرف_تابع(رئيسي: ص٦٤، م: &مسودة) {
    حط قفل: ص٣٢ = ٠
    حط رقم: ط٣٢ = ٠
    هل.تحكّم(رئيسي، 0x40045431، على مسؤوليتي { (&قفل زي مقاس) زي ص٦٤ }) والا |غ| { وقّف("قفل") }
    هل.تحكّم(رئيسي، 0x80045430، على مسؤوليتي { (&رقم زي مقاس) زي ص٦٤ }) والا |غ| { وقّف("رقم") }
    م.ضيف("/dev/pts/")
    م.ضيف_رقم(رقم زي ص٦٤)
}

دالة اقرا_رئيسي(رئيسي: ص٦٤): ص٦٤ {
    حط مخزن: [٦٤]بايت = [٠؛ ٦٤]
    رجّع على مسؤوليتي { نواة.نداء٣(نواة.ن_read، رئيسي، (&مخزن[٠] زي مقاس) زي ص٦٤، ٦٤) }
}

دالة ابدأ() {
    // الشاهد العكسي: طرف من غير termios خام — ONLCR بيحوّل \\n لـ\\r\\n.
    خلي رئيسي١ = هل.افتح_جهاز("/dev/ptmx"، ٢) والا |غ| { وقّف("ptmx") }
    حط م١ = مسودة.جديد(&نظام.مخصص_عمومي)
    طرف_تابع(رئيسي١، &م١)
    خلي عادي = هل.افتح_جهاز(م١.نص() والا { "" }، ٢ | 0o400000) والا |غ| { وقّف("عادي") }
    _ = على مسؤوليتي { نواة.نداء٣(نواة.ن_write، عادي، ("أهلا\\n".بايتات().مؤشر زي مقاس) زي ص٦٤، ٩) }
    اطبع("عادي {اقرا_رئيسي(رئيسي١)}")

    خلي رئيسي = هل.افتح_جهاز("/dev/ptmx"، ٢) والا |غ| { وقّف("ptmx") }
    حط م = مسودة.جديد(&نظام.مخصص_عمومي)
    طرف_تابع(رئيسي، &م)
    حط تابع = هل.افتح_منفذ(م.نص() والا { "" }، ١١٥٢٠٠) والا |غ| { وقّف("منفذ") }
    _ = تابع.اكتب("أهلا\\n".بايتات()) والا |غ| { وقّف("كتابة") }
    اطبع("خام {اقرا_رئيسي(رئيسي)}")
    _ = على مسؤوليتي { نواة.نداء٣(نواة.ن_write، رئيسي، ("سلام\\r".بايتات().مؤشر زي مقاس) زي ص٦٤، ٩) }
    حط مخزن: [٦٤]بايت = [٠؛ ٦٤]
    خلي ن = تابع.اقرا(مخزن[..]) والا |غ| { وقّف("قراية") }
    اطبع("رجوع {ن} {مخزن[ن - ١]}")
    شوف هل.افتح_دبوس("/dev/gpiochip99"، ٣، صح) {
        تمام(_) يبقى اطبع("دبوس؟")
        مشكلة(غ) يبقى شوف غ {
            مشكلة_عتاد.مش_موجود يبقى اطبع("مش_موجود")
            _ يبقى اطبع("غلط تاني")
        }
    }
}
"""

RT = """\
هات وقت
هات خيوط.لينكس باسم خل
هات عتاد
هات من عتاد { مشكلة_عتاد }

دالة ابدأ() {
    خل.ثبّت_على_نواة(٠) والا |غ| { وقّف("تثبيت") }
    خلي قناع = خل.الأنوية_المسموحة() والا |غ| { وقّف("قناع") }
    اطبع("قناع {قناع}")
    خل.اقفل_الذاكرة() والا |غ| { اطبع("قفل الذاكرة اترفض") }
    شوف خل.أولوية_حقيقية(٥٠) {
        تمام(_) يبقى اطبع("أولوية تمام")
        مشكلة(غ) يبقى شوف غ {
            مشكلة_عتاد.مرفوض يبقى اطبع("أولوية مرفوض")
            _ يبقى اطبع("أولوية غلط تاني")
        }
    }
    خلي بداية = وقت.دلوقتي_نانو()
    حط موعد = بداية
    حط بدري: ص٣٢ = ٠
    حط ي: ص٣٢ = ٠
    طول ما ي < ١٠٠ {
        موعد += ١٠٠٠٠٠٠
        وقت.نام_لحد(موعد)
        لو وقت.دلوقتي_نانو() < موعد { بدري += ١ }
        ي += ١
    }
    اطبع("بدري {بدري}")
    اطبع("مللي {(وقت.دلوقتي_نانو() - بداية) / ١٠٠٠٠٠٠}")
}
"""


@unittest.skipIf(shutil.which("clang") is None or zig_include() is None,
                 "محتاج clang وترويسات لينكس اللي zig شاحنها")
class HardwareLinux(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-hw-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_program(self, source: str, name: str, target: str) -> str:
        assert self._tmp and self._exe
        d = os.path.join(self._tmp.name, target)
        os.makedirs(d, exist_ok=True)
        src = os.path.join(d, name + ".عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(d, name)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        if target == "لينكس-arm64":
            if not wsl_available():
                self.skipTest("مفيش WSL arm64")
            ran = wsl("t=$(mktemp -d) && cp '%s' \"$t/p\" && chmod +x \"$t/p\" && \"$t/p\"; rc=$?; rm -rf \"$t\"; "
                      "exit $rc" % wsl_path(out))
        else:
            if not ssh_available(X64_HOST):
                self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
            remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                    capture_output=True, timeout=60).stdout.decode().strip()
            try:
                subprocess.run(["scp", "-q", "-o", "BatchMode=yes", out, "%s:%s/p" % (X64_HOST, remote)],
                               check=True, capture_output=True, timeout=120)
                ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                      "cd %s && chmod +x p && ./p" % remote], capture_output=True, timeout=120)
            finally:
                subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                               capture_output=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        return ran.stdout.decode("utf-8")

    def check_layouts(self, target: str) -> None:
        triple, arch = TARGETS[target]
        lines = ["هات عتاد.لينكس باسم هل", "", "دالة ابدأ() {"]
        for ain, c, fields in STRUCTS:
            lines.append('    اطبع("S|%s|{@حجم(هل.%s)}")' % (c, ain))
            for fa, fc in fields:
                lines.append('    اطبع("O|%s|%s|{@إزاحة(هل.%s، %s)}")' % (c, fc, ain, fa))
        for ain, c in CONSTANTS:
            lines.append('    اطبع("C|%s|{هل.%s}")' % (c, ain))
        lines.append("}")
        output = self.run_program("\n".join(lines) + "\n", "layout", target)
        checks = []
        for row in output.splitlines():
            p = row.split("|")
            if p[0] == "S":
                checks.append("_Static_assert(sizeof(%s) == %s, \"%s\");" % (p[1], p[2], p[1]))
            elif p[0] == "O":
                checks.append("_Static_assert(offsetof(%s, %s) == %s, \"%s.%s\");" % (p[1], p[2], p[3], p[1], p[2]))
            elif p[0] == "C":
                checks.append("_Static_assert((unsigned long long)(%s) == %sULL, \"%s\");" % (p[1], p[2], p[1]))
        self.assertEqual(len(checks), len(STRUCTS) + sum(len(f) for _, _, f in STRUCTS) + len(CONSTANTS), output)
        assert self._tmp
        c_path = os.path.join(self._tmp.name, target, "checks.c")
        with open(c_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("#include <stddef.h>\n#include <linux/gpio.h>\n#include <linux/i2c.h>\n"
                         "#include <linux/i2c-dev.h>\n#include <linux/spi/spidev.h>\n#include <asm/termbits.h>\n"
                         "#include <asm/ioctls.h>\n#include <linux/time_types.h>\n")
            handle.write("\n".join(checks) + "\n")
        z = zig_include()
        assert z
        resource = subprocess.run(["clang", "-print-resource-dir"], capture_output=True, text=True).stdout.strip()
        done = subprocess.run(["clang", "--target=" + triple, "-nostdinc", "-isystem", os.path.join(resource, "include"),
                               "-isystem", os.path.join(z, arch + "-linux-any"), "-isystem", os.path.join(z, "any-linux-any"),
                               "-std=c11", "-fsyntax-only", c_path], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:3000])

    def test_layouts_arm64(self) -> None:
        self.check_layouts("لينكس-arm64")

    def test_layouts_x64(self) -> None:
        self.check_layouts("لينكس-x64")

    def check_pty(self, target: str) -> None:
        self.assertEqual(self.run_program(PTY, "pty", target), "عادي 10\nخام 9\nرجوع 9 13\nمش_موجود\n")

    def test_uart_pty_arm64(self) -> None:
        self.check_pty("لينكس-arm64")

    def test_uart_pty_x64(self) -> None:
        self.check_pty("لينكس-x64")

    def check_rt(self, target: str) -> None:
        out = self.run_program(RT, "rt", target)
        self.assertIn("قناع 1\n", out)
        self.assertRegex(out, r"أولوية (تمام|مرفوض)\n")
        self.assertIn("بدري 0\n", out)
        ms = int(re.search(r"مللي (\d+)", out).group(1))
        self.assertGreaterEqual(ms, 100)
        self.assertLess(ms, 400, out)

    def test_realtime_arm64(self) -> None:
        self.check_rt("لينكس-arm64")

    def test_realtime_x64(self) -> None:
        self.check_rt("لينكس-x64")


if __name__ == "__main__":
    unittest.main()
