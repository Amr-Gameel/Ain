"""M15 leftover -- ``عين ابني --مكتبة_مشتركة`` on native Windows: a DLL.

The image is ``IMAGE_FILE_DLL`` with its ``@تصدير`` functions in the export directory, a ``.reloc`` for every
absolute address (the host and the DLL both ask for the default base, so the loader has to move one of them), and
an entry point ``__ain_dll_main`` that warms the runtime's handle cache and returns TRUE.

Three consumers, same library (arithmetic, a string table, a mutable global, heap allocation, and printing):

* a C host built by clang with no CRT, ``LoadLibraryA`` + ``GetProcAddress``, on arm64 (-O0 and -O1) and on x64
  (which this machine runs emulated);
* an Ain program that imports the DLL with ``بره "dlib.dll"``;
* and ``@محلي_للخيط`` in a DLL is refused by name (the library's TLS directory would load after existing threads).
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SDK = r"C:\Program Files (x86)\Windows Kits\10\Lib\10.0.26100.0\um"
EXPECTED = "42\n8\nأهلا من DLL بتاعة عين\n6 7\n5050\n"

LIB = """\
خلي أسامي = ["صفر"، "واحد"، "اتنين"]
حط عداد: ط٣٢ = ٥

@تصدير @اسم("ain_add3")
دالة زوّد(س: ص٣٢): ص٣٢ = س + ٣

@تصدير @اسم("ain_name_len")
دالة طول_الاسم(ي: مقاس): مقاس = أسامي[ي].بايتات().طول

@تصدير @اسم("ain_greet")
دالة سلّم() {
    اطبع("أهلا من DLL بتاعة عين")
}

@تصدير @اسم("ain_bump")
دالة زوّد_العداد(): ط٣٢ {
    عداد += ١
    رجّع عداد
}

@تصدير @اسم("ain_sum")
دالة اجمع(ن: ط٣٢): ط٣٢ {
    حط ق = قايمة[ط٣٢].جديد(&نظام.مخصص_عمومي)
    بعدين ق.سيب()
    حط ي: ط٣٢ = ١
    طول ما ي ≤ ن { ق.ضيف(ي) والا { رجّع ٠ } ؛ ي += ١ }
    حط س: ط٣٢ = ٠
    لكل ك في ق.شريحة() { س += ك }
    رجّع س
}
"""

HOST = r"""
typedef void *HANDLE;
HANDLE __stdcall LoadLibraryA(const char *);
void *__stdcall GetProcAddress(HANDLE, const char *);
int __stdcall FreeLibrary(HANDLE);
HANDLE __stdcall GetStdHandle(unsigned long);
int __stdcall WriteFile(HANDLE, const void *, unsigned long, unsigned long *, void *);
void __stdcall ExitProcess(unsigned);

static void put(const char *s) {
    unsigned long n = 0, w;
    while (s[n]) n++;
    WriteFile(GetStdHandle((unsigned long)-11), s, n, &w, 0);
}
static void num(unsigned long long v) {
    char b[24]; int i = 23; b[i] = 0;
    do { b[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    put(b + i);
}
void entry(void) {
    HANDLE m = LoadLibraryA("dlib.dll");
    if (!m) { put("load failed\n"); ExitProcess(1); }
    int (*add3)(int) = GetProcAddress(m, "ain_add3");
    unsigned long long (*nlen)(unsigned long long) = GetProcAddress(m, "ain_name_len");
    void (*greet)(void) = GetProcAddress(m, "ain_greet");
    unsigned (*bump)(void) = GetProcAddress(m, "ain_bump");
    unsigned (*sum)(unsigned) = GetProcAddress(m, "ain_sum");
    num((unsigned)add3(39)); put("\n");
    num(nlen(1)); put("\n");
    greet();
    num(bump()); put(" "); num(bump()); put("\n");
    num(sum(100)); put("\n");
    FreeLibrary(m);
    ExitProcess(0);
}
"""

USE = """\
بره "dlib.dll" {
    @اسم("ain_add3")
    دالة زوّد٣(س: ص٣٢): ص٣٢
    @اسم("ain_greet")
    دالة سلّم()
    @اسم("ain_sum")
    دالة اجمع(ن: ط٣٢): ط٣٢
}

دالة ابدأ() {
    على مسؤوليتي {
        اطبع("{زوّد٣(٣٩)}")
        سلّم()
        اطبع("{اجمع(١٠)}")
    }
}
"""


@unittest.skipUnless(sys.platform == "win32", "ويندوز بس")
class Dll(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dll-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def folder(self, name: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, where: str, name: str, text: str) -> str:
        path = os.path.join(where, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def ain(self, where: str, src: str, out: str, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, "ابني", os.path.join(where, src), "--مكتبة", LIBRARY, "--من_غير_مخزن",
                               *flags, "--ناتج", os.path.join(where, out)], capture_output=True, timeout=600)

    def host(self, machine: str, *flags: str) -> None:
        clang = shutil.which("clang")
        lib = os.path.join(SDK, machine)
        if not clang or not os.path.isdir(lib):
            self.skipTest("مفيش clang أو SDK ويندوز لـ" + machine)
        where = self.folder("%s_%d" % (machine, len(flags)))
        self.write(where, "dlib.عين", LIB)
        self.write(where, "host.c", HOST)
        target = "--هدف x64" if machine == "x64" else ""
        done = self.ain(where, "dlib.عين", "dlib.dll", "--مكتبة_مشتركة", *target.split(), *flags)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        triple = "x86_64-pc-windows-msvc" if machine == "x64" else "aarch64-pc-windows-msvc"
        built = subprocess.run([clang, "--target=" + triple, "-O1", "-nostdlib", "-fno-sanitize=undefined",
                                "-mno-stack-arg-probe", "-fuse-ld=lld", "-Wl,/entry:entry", "-Wl,/subsystem:console",
                                "host.c", "-L", lib, "-lkernel32", "-o", "host.exe"], capture_output=True, cwd=where,
                               timeout=300)
        self.assertEqual(0, built.returncode, built.stderr.decode("utf-8", "replace"))
        ran = subprocess.run([os.path.join(where, "host.exe")], capture_output=True, cwd=where, timeout=120)
        self.assertEqual(0, ran.returncode)
        self.assertEqual(EXPECTED, ran.stdout.decode("utf-8").replace("\r\n", "\n"))

    def test_c_host_arm64(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                self.host("arm64", *flags)

    def test_c_host_x64(self) -> None:
        self.host("x64")

    def test_ain_imports_the_dll(self) -> None:
        where = self.folder("ain")
        self.write(where, "dlib.عين", LIB)
        self.write(where, "use.عين", USE)
        done = self.ain(where, "dlib.عين", "dlib.dll", "--مكتبة_مشتركة")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        done = self.ain(where, "use.عين", "use.exe")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        ran = subprocess.run([os.path.join(where, "use.exe")], capture_output=True, cwd=where, timeout=60)
        self.assertEqual("42\nأهلا من DLL بتاعة عين\n55\n", ran.stdout.decode("utf-8").replace("\r\n", "\n"))

    def test_thread_local_is_refused(self) -> None:
        where = self.folder("tls")
        self.write(where, "t.عين", '@محلي_للخيط\nحط س: ص٦٤ = ٠\n\n@تصدير @اسم("f")\nدالة ف(): ص٦٤ { س += ١ ؛ رجّع س }\n')
        done = self.ain(where, "t.عين", "t.dll", "--مكتبة_مشتركة")
        self.assertNotEqual(0, done.returncode)
        self.assertIn("«@محلي_للخيط» في DLL", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
