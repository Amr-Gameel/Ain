"""مكتبة مشتركة من عين (M15 W-11): ``--مكتبة_مشتركة`` بتطلّع ``.so`` بايثون بتناديها بـ``ctypes``.

الكاتب (``مترجم/ملف_إلف.عين``) بيطلّع ``ET_DYN`` بقاعدة صفر: الكود نسبي للعداد أصلا، وكل عنوان
مطلق ``R_*_RELATIVE``، والقسم اللي فيه عنوان مطلق بيبقى قابل للكتابة (مفيش ``DT_TEXTREL``). الصادرات
في ``.dynsym`` بهاش SysV حقيقي، و``DT_SONAME`` اسم الملف. الحُكّام:

1. ``readelf``: ``DYN``، و``SONAME``، و``RELATIVE``، ومفيش ``TEXTREL``، والصادرات ``FUNC GLOBAL``.
2. ``ctypes`` بتلاقي الصادرات بالاسم وبتناديها: صحيح، وهيكل عشري بالقيمة، وجدول نصوص (عناوين
   مطلقة اتحرّكت)، وطباعة — تحت WSL (arm64) وعلى ``ainbox`` (x86-64، SysV).
3. ``نظام.عند_الوقف``: فخ حدود جوه الـ``.so`` بيوصل لخطّاف بايثون بالرسالة، وبعدين خروج بـ٣.
4. الرفض بالاسم: ``@محلي_للخيط`` في مكتبة مشتركة، و``--مكتبة_مشتركة`` على ويندوز.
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

from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402
from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402
from test_linux_corpus import X64_HOST, ssh_available  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 600.0

LIB = """\
@تخطيط(سي)
نوع نقطة { س: ع٦٤، ص: ع٦٤ }

@تصدير @اسم("ain_add")
دالة اجمع(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ + ب

@تصدير @اسم("ain_norm2")
دالة مربع_الطول(ن: نقطة): ع٦٤ = ن.س * ن.س + ن.ص * ن.ص

خلي أسامي = ["صفر"، "واحد"، "اتنين"]

@تصدير @اسم("ain_name_len")
دالة طول_الاسم(ي: مقاس): مقاس = أسامي[ي].بايتات().طول

@تصدير @اسم("ain_greet")
دالة سلّم() {
    اطبع("أهلا من .so بتاعة عين")
}

خلي أرقام = [١٠، ٢٠، ٣٠]

@تصدير @اسم("ain_on_halt")
دالة ركّب(ف: دالة(نص)) {
    نظام.عند_الوقف(ف)
}

@تصدير @اسم("ain_at")
دالة عند(ي: مقاس): ص٦٤ = أرقام[ي]
"""

HOST = """\
import ctypes, os, sys
l = ctypes.CDLL(os.path.abspath(sys.argv[1]))
def out(x):
    sys.stdout.write(str(x) + "\\n"); sys.stdout.flush()
out(l.ain_add(ctypes.c_int64(40), ctypes.c_int64(2)))
class P(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
l.ain_norm2.restype = ctypes.c_double
l.ain_norm2.argtypes = [P]
out(l.ain_norm2(P(3, 4)))
l.ain_name_len.restype = ctypes.c_size_t
out(l.ain_name_len(2))
l.ain_greet()
HOOK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_size_t)
def on_halt(p, n):
    out("HOOK " + ctypes.string_at(p, n).decode("utf-8").rsplit(": ", 1)[-1])
h = HOOK(on_halt)
l.ain_on_halt(h)
l.ain_at.restype = ctypes.c_int64
out(l.ain_at(1))
out(l.ain_at(7))
out("مش المفروض نوصل هنا")
"""

EXPECTED = "42\n25.0\n10\nأهلا من .so بتاعة عين\n20\nHOOK فهرس بره المدى\n"


class ElfShared(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-elf-so-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        with open(os.path.join(cls._tmp.name, "host.py"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HOST)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, source: str, name: str, target: str, *extra: str) -> "tuple[bool, str, str]":
        assert self._tmp and self._exe
        path = os.path.join(self._tmp.name, name + ".عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(self._tmp.name, name + ".so")
        done = subprocess.run([self._exe, "ابني", path, "--مكتبة", LIBRARY, "--هدف", target,
                               "--مكتبة_مشتركة", *extra, "--ناتج", out], capture_output=True, timeout=TIMEOUT)
        return done.returncode == 0 and os.path.isfile(out), out, done.stderr.decode("utf-8", "replace")

    def test_arm64_readelf_and_ctypes(self) -> None:
        if not wsl_available():
            self.skipTest("مفيش WSL arm64")
        ok, so, err = self.build(LIB, "libain_a", "لينكس-arm64")
        self.assertTrue(ok, err)
        where = wsl_path(so)
        header = wsl("readelf -hdrW --dyn-syms '%s'" % where).stdout.decode("utf-8")
        self.assertIn("DYN (Shared object file)", header)
        self.assertIn("Library soname: [libain_a.so]", header)
        self.assertNotIn("TEXTREL", header)
        self.assertIn("R_AARCH64_RELATIVE", header)
        for name in ("ain_add", "ain_norm2", "ain_name_len", "ain_greet", "ain_on_halt", "ain_at"):
            self.assertRegex(header, r"FUNC\s+GLOBAL\s+DEFAULT\s+\d+ %s\n" % name)
        ran = wsl("python3 '%s' '%s'" % (wsl_path(os.path.join(self._tmp.name, "host.py")), where))
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (3, EXPECTED),
                         ran.stderr.decode("utf-8", "replace"))
        self.assertIn("فهرس بره المدى", ran.stderr.decode("utf-8", "replace"))

    def test_x64_ctypes_on_ainbox(self) -> None:
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        ok, so, err = self.build(LIB, "libain_x", "لينكس-x64")
        self.assertTrue(ok, err)
        remote = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "mktemp -d"],
                                capture_output=True, timeout=60).stdout.decode().strip()
        try:
            subprocess.run(["scp", "-q", "-o", "BatchMode=yes", so, os.path.join(self._tmp.name, "host.py"),
                            "%s:%s/" % (X64_HOST, remote)], check=True, capture_output=True, timeout=120)
            ran = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST,
                                  "cd %s && python3 host.py libain_x.so" % remote],
                                 capture_output=True, timeout=120)
        finally:
            subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", X64_HOST, "rm -rf %s" % remote],
                           capture_output=True, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (3, EXPECTED),
                         ran.stderr.decode("utf-8", "replace"))

    def test_refusals_by_name(self) -> None:
        tls = "@محلي_للخيط\nحط ع: ص٦٤ = ٠\n@تصدير @اسم(\"f\")\nدالة ف(): ص٦٤ = ع\n"
        ok, _so, err = self.build(tls, "tls", "لينكس-arm64")
        self.assertFalse(ok)
        self.assertIn("«@محلي_للخيط» في مكتبة مشتركة أو ملف كائني لسه", err)
        # ويندوز بقى DLL (test_dll)؛ طريق سي هو اللي لسه بيرفض.
        ok, _so, err = self.build("@تصدير @اسم(\"f\")\nدالة ف() { }\n", "c", "سي")
        self.assertFalse(ok)
        self.assertIn("«--مكتبة_مشتركة» على لينكس وويندوز الأصليين بس", err)


if __name__ == "__main__":
    unittest.main()
