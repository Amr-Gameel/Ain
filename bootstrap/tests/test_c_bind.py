"""«عين اربط» (M15 W-14): ربوط عين من ترويسات سي بعد المعالج المسبق.

``مترجم/اربط_سي.عين`` بيقرا خرج ``cc -E`` (ومعاه ``-dM``) وبيكتب هياكل ``@تخطيط(سي)`` واتحادات وبدايل
وثوابت تعداد وماكروهات محسوبة وبلوك ``عام بره``. الترويسات الحقيقية هنا من الترويسات اللي zig شاحنها
للينكس (UAPI بتاع النواة وglibc)، وclang هو المعالج المسبق والحَكَم:

1. ``linux/gpio.h`` و``linux/i2c-dev.h`` و``linux/spi/spidev.h`` على arm64 وx86-64: برنامج عين بيطبع
   ``@حجم`` و``@إزاحة`` كل حقل في كل هيكل مربوط، وقيمة كل ثابت (ومنهم ``GPIO_V2_GET_LINE_IOCTL`` اللي
   جواها ``_IOWR`` و``sizeof``). الأرقام دي بتتحوّل لـ``_Static_assert`` على الترويسة الأصلية نفسها
   وclang بيترجمها للهدف ده — لو هيكل أو إزاحة أو ثابت واحد غلط، clang بيرفض.
2. ``string.h`` و``stdio.h`` و``stdlib.h`` من glibc: برنامج بينادي ``strlen`` و``snprintf`` (متغيرة) و``qsort``
   بدالة مقارنة من عين، ويشتغل تحت WSL وعلى ``ainbox``.
"""

from __future__ import annotations

import glob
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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 600.0

ARCHES = {
    "لينكس-arm64": ("aarch64-linux-gnu", "aarch64"),
    "لينكس-x64": ("x86_64-linux-gnu", "x86"),
}
HEADERS = [("linux/gpio.h", "GPIO"), ("linux/i2c-dev.h", "I2C_"), ("linux/spi/spidev.h", "SPI_")]

LIBC_MAIN = """\
هات c_string
هات c_stdio
هات c_stdlib

دالة قارن_أعداد(أ_: *ثابت فاضي؟، ب_: *ثابت فاضي؟): ص٣٢ {
    على مسؤوليتي {
        خلي س = *(أكيد(أ_) زي *ثابت ص٣٢)
        خلي ص = *(أكيد(ب_) زي *ثابت ص٣٢)
        لو س < ص { رجّع -١ }
        لو س > ص { رجّع ١ }
        رجّع ٠
    }
}

دالة ابدأ() {
    حط مخزن: [٦٤]ط٨ = [٠؛ ٦٤]
    حط أعداد: [٥]ص٣٢ = [٥، ٣، ٩، ١، ٧]
    على مسؤوليتي {
        خلي ن = c_string.strlen("أهلا يا سي\\0".بايتات().مؤشر زي *ثابت CHAR)
        _ = c_stdio.snprintf(&مخزن[٠] زي *CHAR، ٦٤، "%d+%d=%d\\0".بايتات().مؤشر زي *ثابت CHAR، ٢٠، ٢٢، ٤٢)
        c_stdlib.qsort(&أعداد[٠] زي *فاضي، ٥، ٤، قارن_أعداد)
        _ = c_stdio.puts(&مخزن[٠] زي *ثابت CHAR)
        _ = c_stdio.fflush(مفيش)
        اطبع("{ن} {أعداد[٠]}{أعداد[١]}{أعداد[٢]}{أعداد[٣]}{أعداد[٤]}")
    }
}
"""


def zig_include() -> "str | None":
    root = os.environ.get("LOCALAPPDATA", "")
    found = glob.glob(os.path.join(root, "Microsoft", "WinGet", "Packages", "zig.zig_*", "zig-*", "lib", "libc", "include"))
    return found[0] if found else None


@unittest.skipIf(shutil.which("clang") is None or zig_include() is None,
                 "محتاج clang (المعالج والحَكَم) وترويسات لينكس اللي zig شاحنها")
class CBind(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-bind-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def cflags(self, triple: str, arch: str) -> "list[str]":
        z = zig_include()
        assert z
        resource = subprocess.run(["clang", "-print-resource-dir"], capture_output=True, text=True).stdout.strip()
        return ["--target=" + triple, "-nostdinc", "-isystem", os.path.join(resource, "include"),
                "-isystem", os.path.join(z, arch + "-linux-gnu"), "-isystem", os.path.join(z, "generic-glibc"),
                "-isystem", os.path.join(z, arch + "-linux-any"), "-isystem", os.path.join(z, "any-linux-any")]

    def preprocess(self, d: str, includes: "list[str]", flags: "list[str]") -> "tuple[str, str]":
        c = os.path.join(d, "all.c")
        with open(c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join("#include <%s>\n" % h for h in includes))
        out_i = os.path.join(d, "all.i")
        out_dm = os.path.join(d, "all_dm.txt")
        for extra, out in (([], out_i), (["-dM"], out_dm)):
            done = subprocess.run(["clang", *flags, "-E", *extra, c, "-o", out], capture_output=True, timeout=TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out_i, out_dm

    def bind(self, *args: str) -> None:
        assert self._exe
        done = subprocess.run([self._exe, "اربط", *args], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def build(self, src: str, target: str, out: str) -> None:
        assert self._exe
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])

    def run_on(self, target: str, d: str, image: str) -> str:
        if target == "لينكس-arm64":
            if not wsl_available():
                self.skipTest("مفيش WSL arm64")
            ran = wsl("t=$(mktemp -d) && cp '%s/%s' \"$t/p\" && chmod +x \"$t/p\" && \"$t/p\"; rc=$?; rm -rf \"$t\"; "
                      "exit $rc" % (wsl_path(d), image))
        else:
            if not ssh_available(X64_HOST):
                self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
            remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                    capture_output=True, timeout=60).stdout.decode().strip()
            try:
                subprocess.run(["scp", "-q", "-o", "BatchMode=yes", os.path.join(d, image),
                                "%s:%s/p" % (X64_HOST, remote)], check=True, capture_output=True, timeout=120)
                ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                      "cd %s && chmod +x p && ./p" % remote], capture_output=True, timeout=60)
            finally:
                subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                               capture_output=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        return ran.stdout.decode("utf-8")

    def check_layouts(self, target: str) -> None:
        assert self._tmp
        triple, arch = ARCHES[target]
        d = os.path.join(self._tmp.name, "uapi-" + arch)
        os.makedirs(d, exist_ok=True)
        flags = self.cflags(triple, arch)
        pre, dm = self.preprocess(d, [h for h, _ in HEADERS], flags)
        with open(pre, encoding="utf-8") as handle:
            preprocessed = handle.read()
        lines = []
        checks = []
        imports = []
        for index, (header, prefix) in enumerate(HEADERS):
            module = "b%d" % index
            out = os.path.join(d, module + ".عين")
            self.bind(pre, "--ماكروهات", dm, "--من", header, "--بادئة", prefix, "--هدف", target, "--ناتج", out)
            imports.append("هات %s" % module)
            with open(out, encoding="utf-8") as handle:
                text = handle.read()
            for kind, name, body in re.findall(r"^عام (نوع|اتحاد) (\w+) \{ (.*) \}$", text, re.M):
                if name.startswith("__anon"):
                    continue
                if re.search(r"\bstruct %s\b" % name, preprocessed):
                    spelled = "struct " + name
                elif re.search(r"\bunion %s\b" % name, preprocessed):
                    spelled = "union " + name
                else:
                    spelled = name
                lines.append('    اطبع("S|%s|{@حجم(%s.%s)}")' % (spelled, module, name))
                for field in re.findall(r"عام (\w+):", body):
                    if field.startswith("__anon"):
                        continue
                    lines.append('    اطبع("O|%s|%s|{@إزاحة(%s.%s، %s)}")' % (spelled, field, module, name, field))
            for name in re.findall(r"^عام ثابت ((?:%s)\w*):" % prefix, text, re.M):
                lines.append('    اطبع("C|%s|{%s.%s}")' % (name, module, name))
        self.assertTrue(any("GPIO_V2_GET_LINE_IOCTL" in l for l in lines), "الماكرو اللي جواه sizeof ما اتحسبش")
        self.assertTrue(any("gpio_v2_line_request" in l for l in lines))
        prog = os.path.join(d, "layout.عين")
        with open(prog, "w", encoding="utf-8") as handle:
            handle.write("\n".join(imports) + "\n\nدالة ابدأ() {\n" + "\n".join(lines) + "\n}\n")
        self.build(prog, target, os.path.join(d, "layout"))
        output = self.run_on(target, d, "layout")
        for row in output.splitlines():
            parts = row.split("|")
            if parts[0] == "S":
                checks.append("_Static_assert(sizeof(%s) == %s, \"%s\");" % (parts[1], parts[2], parts[1]))
            elif parts[0] == "O":
                checks.append("_Static_assert(offsetof(%s, %s) == %s, \"%s.%s\");"
                              % (parts[1], parts[2], parts[3], parts[1], parts[2]))
            elif parts[0] == "C":
                checks.append("_Static_assert((long long)(%s) == %sLL, \"%s\");" % (parts[1], parts[2], parts[1]))
        self.assertGreater(len(checks), 100, output[:2000])
        c = os.path.join(d, "checks.c")
        with open(c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("#include <stddef.h>\n" + "".join("#include <%s>\n" % h for h, _ in HEADERS))
            handle.write("\n".join(checks) + "\n")
        done = subprocess.run(["clang", *flags, "-std=c11", "-fsyntax-only", c], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:3000])

    def test_uapi_layouts_arm64(self) -> None:
        self.check_layouts("لينكس-arm64")

    def test_uapi_layouts_x64(self) -> None:
        self.check_layouts("لينكس-x64")

    def check_libc(self, target: str) -> None:
        assert self._tmp
        triple, arch = ARCHES[target]
        d = os.path.join(self._tmp.name, "libc-" + arch)
        os.makedirs(d, exist_ok=True)
        pre, _dm = self.preprocess(d, ["string.h", "stdio.h", "stdlib.h"], self.cflags(triple, arch))
        for header in ("string", "stdio", "stdlib"):
            self.bind(pre, "--من", header + ".h", "--هدف", target, "--ناتج", os.path.join(d, "c_%s.عين" % header))
        prog = os.path.join(d, "main.عين")
        with open(prog, "w", encoding="utf-8") as handle:
            # `char` بإشارة على x86-64 ومن غير إشارة على arm64 — والربط بيتبع الهدف.
            handle.write(LIBC_MAIN.replace("CHAR", "ص٨" if target == "لينكس-x64" else "ط٨"))
        self.build(prog, target, os.path.join(d, "main"))
        self.assertEqual(self.run_on(target, d, "main"), "20+22=42\n18 13579\n")

    def test_libc_arm64(self) -> None:
        self.check_libc("لينكس-arm64")

    def test_libc_x64(self) -> None:
        self.check_libc("لينكس-x64")


if __name__ == "__main__":
    unittest.main()
