"""ELF ديناميكي (M15 W-9، تعديل D-8): برنامج بيستورد من مكتبة مشتركة على لينكس.

الكاتب (``مترجم/ملف_إلف.عين``) بيضيف ``PT_INTERP`` و``PT_DYNAMIC`` وخانة ``GOT`` لكل رمز
عليها ``GLOB_DAT``، والكود بينادي من الخانة زي جدول استيراد ``PE``. والحُكّام مش احنا:

1. ``readelf -d``/``-r`` بيقروا ``DT_NEEDED`` والتموضعات، و``ldd`` بيلاقي ``libc.so.6``.
2. ``ld.so`` بتاع WSL بيحمّل الصورة، و``puts``/``fflush``/``getpid`` بيشتغلوا.
3. ``@محلي_للخيط`` في صورة ديناميكية: المحمّل هو اللي بيعمل الكتلة من ``PT_TLS`` وبيحط
   مؤشر الخيط، و``libc`` نفسها عايشة عليه (``errno`` بعد ``close(999)`` = ``EBADF``).
4. برنامج من غير ``بره`` لسه من غير ``PT_INTERP`` ولا ``PT_DYNAMIC``.
5. لينكس x64 على ``ainbox`` باصطلاح SysV (W-10).
"""

from __future__ import annotations

import os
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

from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402
from test_elf_smoke import Linux, program_headers, wsl, wsl_available  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
HELLO = os.path.join(PROJECT, "examples", "أهلا.عين")
TIMEOUT = 600.0

PT_INTERP = 3
PT_DYNAMIC = 2

LIBC = """\
بره "libc.so.6" {
    @اسم("puts")
    دالة قول(س: *ثابت بايت): ص٣٢
    @اسم("fflush")
    دالة فضّي(م: *فاضي؟): ص٣٢
    @اسم("getpid")
    دالة رقم_العملية(): ص٣٢
}

دالة ابدأ() {
    اطبع("قبل")
    خلي ر = على مسؤوليتي { قول("أهلا من libc".بايتات().مؤشر) }
    على مسؤوليتي { _ = فضّي(مفيش) }
    خلي ع = على مسؤوليتي { رقم_العملية() }
    اطبع("بعد {ر > ٠} {ع > ٠}")
}
"""

TLS = """\
بره "libc.so.6" {
    @اسم("__errno_location")
    دالة مكان_الغلط(): *ص٣٢
    @اسم("close")
    دالة اقفل(م: ص٣٢): ص٣٢
}

@محلي_للخيط
حط عداد: ط٦٤ = ٤٠

@محلي_للخيط
حط تاني: ط٣٢ = ٧

دالة ابدأ() {
    عداد += ٢
    تاني *= ٣
    خلي ر = على مسؤوليتي { اقفل(٩٩٩) }
    خلي غ = على مسؤوليتي { *مكان_الغلط() }
    اطبع("{عداد} {تاني} {ر} {غ}")
}
"""


def segment_types(image: bytes) -> "list[int]":
    return [struct.unpack_from("<I", image, base)[0] for base in program_headers(image)]


class ElfDynamic(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None
    _linux: Linux | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-elf-dyn-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._linux is not None:
            cls._linux.cleanup()
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, source: str, name: str, target: str = "لينكس-arm64") -> "tuple[bytes | None, str]":
        assert self._tmp and self._exe
        path = os.path.join(self._tmp.name, name + ".عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(self._tmp.name, name)
        done = subprocess.run([self._exe, "ابني", path, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=TIMEOUT)
        err = done.stderr.decode("utf-8", "replace")
        if done.returncode != 0 or not os.path.isfile(out):
            return None, err
        with open(out, "rb") as handle:
            return handle.read(), err

    def linux(self) -> Linux:
        if not wsl_available():
            self.skipTest("مفيش WSL arm64")
        if ElfDynamic._linux is None:
            ElfDynamic._linux = Linux()
        return ElfDynamic._linux

    def test_a_program_that_imports_libc_loads_and_runs(self) -> None:
        image, err = self.build(LIBC, "libc")
        self.assertIsNotNone(image, err)
        assert image is not None
        types = segment_types(image)
        self.assertIn(PT_INTERP, types)
        self.assertIn(PT_DYNAMIC, types)
        where = self.linux().put(image, "libc")
        dynamic = wsl("readelf -dW '%s'" % where).stdout.decode("utf-8")
        self.assertIn("Shared library: [libc.so.6]", dynamic)
        self.assertIn("(BIND_NOW)", dynamic)
        relocations = wsl("readelf -rW '%s'" % where).stdout.decode("utf-8")
        for symbol in ("puts", "fflush", "getpid"):
            self.assertRegex(relocations, r"R_AARCH64_GLOB_DAT\s+0+ %s \+ 0" % symbol)
        interp = wsl("readelf -lW '%s'" % where).stdout.decode("utf-8")
        self.assertIn("[Requesting program interpreter: /lib/ld-linux-aarch64.so.1]", interp)
        self.assertIn("libc.so.6 =>", wsl("ldd '%s'" % where).stdout.decode("utf-8"))
        ran = wsl("'%s'" % where)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, "قبل\nأهلا من libc\nبعد صح صح\n"),
                         ran.stderr.decode("utf-8", "replace"))

    def test_thread_locals_live_in_the_loaders_block_next_to_libc(self) -> None:
        image, err = self.build(TLS, "tls")
        self.assertIsNotNone(image, err)
        assert image is not None
        where = self.linux().put(image, "tls")
        ran = wsl("'%s'" % where)
        # ٤٢ و٢١ من الكتلة اللي `ld.so` عملها، و`close(999)` = -١ و`errno` = EBADF (٩) من كتلة libc.
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, "42 21 -1 9\n"),
                         ran.stderr.decode("utf-8", "replace"))

    def test_a_program_without_imports_stays_static(self) -> None:
        with open(HELLO, encoding="utf-8") as handle:
            source = handle.read()
        for target in ("لينكس-arm64", "لينكس-x64"):
            with self.subTest(target):
                image, err = self.build(source, "hello-" + target, target)
                self.assertIsNotNone(image, err)
                assert image is not None
                types = segment_types(image)
                self.assertNotIn(PT_INTERP, types)
                self.assertNotIn(PT_DYNAMIC, types)

    def test_linux_x64_imports_libc_through_sysv(self) -> None:
        """W-10: نفس البرنامج على x86-64 (SysV) على ``ainbox``."""
        from test_linux_corpus import X64_HOST, ssh_available
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        image, err = self.build(LIBC, "libc-x64", "لينكس-x64")
        self.assertIsNotNone(image, err)
        assert self._tmp
        path = os.path.join(self._tmp.name, "libc-x64")
        remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                capture_output=True, timeout=60).stdout.decode().strip()
        try:
            subprocess.run(["scp", "-q", "-o", "BatchMode=yes", path, "%s:%s/p" % (X64_HOST, remote)],
                           check=True, capture_output=True, timeout=120)
            ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                  "cd %s && chmod +x p && ./p" % remote], capture_output=True, timeout=60)
        finally:
            subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                           capture_output=True, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, "قبل\nأهلا من libc\nبعد صح صح\n"),
                         ran.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
