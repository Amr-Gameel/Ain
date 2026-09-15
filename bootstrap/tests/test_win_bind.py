"""M10-B -- ``عين اربط`` on ``windows.h``: LLP64, ``#pragma pack``, ``aligned``, and calls into kernel32.

The headers are the mingw-w64 ``windows.h`` that zig ships (the Windows SDK needs MSVC's CRT headers,
which are not installed here); clang preprocesses them for ``aarch64-windows-gnu`` and
``x86_64-windows-gnu`` and is also the judge:

1. The core API headers (processes and threads, synchronization, files, handles, memory, system
   information, errors, modules, environment, console) are bound for each target.  A عين program prints
   ``@حجم`` of every bound struct and ``@إزاحة`` of each field, plus every constant under a few prefixes;
   those numbers become ``_Static_assert`` lines over the original ``windows.h`` that clang must accept for
   the same target.  ``long`` being 4 bytes, ``#pragma pack(push, 4)`` regions and
   ``__attribute__((aligned(16)))`` structs all show up in these numbers.
2. A program calls through the bindings on arm64 (native) and x64 (emulated): its process id matches the
   one Python started, ``GetSystemInfo`` agrees with ``os.cpu_count()``, a file written with
   ``CreateFileW``/``WriteFile`` reads back, ``VirtualAlloc`` memory is usable, ``QueryPerformanceCounter``
   fills a ``LARGE_INTEGER`` (a union with an anonymous struct), and ``GetLastError`` reports
   ``ERROR_PATH_NOT_FOUND`` for a missing directory.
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TIMEOUT = 600

TARGETS = {"arm64": "aarch64-windows-gnu", "x64": "x86_64-windows-gnu"}
HEADERS = ["processthreadsapi.h", "synchapi.h", "fileapi.h", "handleapi.h", "memoryapi.h", "sysinfoapi.h",
           "errhandlingapi.h", "libloaderapi.h", "processenv.h", "consoleapi.h", "profileapi.h", "winnt.h"]
PREFIXES = "GENERIC_|FILE_|CREATE_|OPEN_|PAGE_|MEM_|ERROR_|STD_|WAIT_|INFINITE"

RUNTIME = """\
هات w_fileapi
هات w_handleapi
هات w_memoryapi
هات w_sysinfoapi
هات w_processthreadsapi
هات w_errhandlingapi
هات w_profileapi

دالة عريض(نصه: نص، مخزن: &[٢٦٠]ط١٦) {
    حط ي: مقاس = ٠
    لكل ب في نصه.بايتات() {
        مخزن[ي] = ب زي ط١٦
        ي += ١
    }
    مخزن[ي] = ٠
}

دالة ابدأ() {
    خلي وسايط = نظام.وسيطات(&نظام.مخصص_عمومي) والا { رجّع }
    حط مسار: [٢٦٠]ط١٦ = [٠؛ ٢٦٠]
    عريض(وسايط[١]، &مسار)
    حط غلط_: [٢٦٠]ط١٦ = [٠؛ ٢٦٠]
    عريض(وسايط[٢]، &غلط_)
    على مسؤوليتي {
        اطبع("pid {w_processthreadsapi.GetCurrentProcessId()}")
        حط م: w_sysinfoapi.SYSTEM_INFO = @مش_مهيأ
        w_sysinfoapi.GetSystemInfo(&م)
        اطبع("page {م.dwPageSize} cpus {م.dwNumberOfProcessors}")
        خلي ملف = w_fileapi.CreateFileW(&مسار[٠]، w_fileapi.GENERIC_WRITE زي ط٣٢، ٠، مفيش، w_fileapi.CREATE_ALWAYS زي ط٣٢،
            w_fileapi.FILE_ATTRIBUTE_NORMAL زي ط٣٢، مفيش)
        خلي كلام = "ahlan min 3ein\\n"
        حط اتكتب: ط٣٢ = ٠
        خلي تم = w_fileapi.WriteFile(ملف، كلام.بايتات().مؤشر زي *ثابت فاضي، كلام.طول زي ط٣٢، &اتكتب، مفيش)
        _ = w_handleapi.CloseHandle(ملف)
        اطبع("wrote {تم} {اتكتب}")
        خلي ص = w_memoryapi.VirtualAlloc(مفيش، ٤٠٩٦، (w_memoryapi.MEM_COMMIT | w_memoryapi.MEM_RESERVE) زي ط٣٢،
            w_memoryapi.PAGE_READWRITE زي ط٣٢) والا { اطبع("VirtualAlloc") ؛ رجّع }
        خلي بايتات = (ص زي مقاس) زي *[٤٠٩٦]ط٨
        (*بايتات)[٤٠٩٥] = ٤٢
        اطبع("mem {(*بايتات)[٤٠٩٥]} {w_memoryapi.VirtualFree(ص، ٠، w_memoryapi.MEM_RELEASE زي ط٣٢)}")
        حط عداد: w_profileapi.LARGE_INTEGER = @مش_مهيأ
        _ = w_profileapi.QueryPerformanceCounter(&عداد)
        اطبع("qpc {عداد.QuadPart > ٠}")
        _ = w_fileapi.CreateFileW(&غلط_[٠]، w_fileapi.GENERIC_READ زي ط٣٢، ٠، مفيش، w_fileapi.OPEN_EXISTING زي ط٣٢، ٠، مفيش)
        اطبع("err {w_errhandlingapi.GetLastError()}")
    }
}
"""


def zig_include() -> "str | None":
    root = os.environ.get("LOCALAPPDATA", "")
    found = glob.glob(os.path.join(root, "Microsoft", "WinGet", "Packages", "zig.zig_*", "zig-*", "lib", "libc", "include"))
    return found[0] if found else None


@unittest.skipIf(shutil.which("clang") is None or zig_include() is None,
                 "محتاج clang (المعالج والحَكَم) وترويسات ويندوز اللي zig شاحنها (mingw-w64)")
class WinBind(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-winbind-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def cflags(self, target: str) -> "list[str]":
        z = zig_include()
        assert z
        resource = subprocess.run(["clang", "-print-resource-dir"], capture_output=True, text=True).stdout.strip()
        return ["--target=" + TARGETS[target], "-nostdinc", "-isystem", os.path.join(resource, "include"),
                "-isystem", os.path.join(z, "any-windows-any")]

    def prepare(self, target: str) -> "tuple[str, str, str]":
        assert self._tmp and self._exe
        d = os.path.join(self._tmp.name, target)
        os.makedirs(d, exist_ok=True)
        c = os.path.join(d, "w.c")
        with open(c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("#define WIN32_LEAN_AND_MEAN\n#include <windows.h>\n")
        pre, dm = os.path.join(d, "w.i"), os.path.join(d, "w_dm.txt")
        for extra, out in (([], pre), (["-dM"], dm)):
            done = subprocess.run(["clang", *self.cflags(target), "-E", *extra, c, "-o", out], capture_output=True,
                                  timeout=TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        for header in HEADERS:
            out = os.path.join(d, "w_%s.عين" % header[:-2])
            done = subprocess.run([self._exe, "اربط", pre, "--ماكروهات", dm, "--من", header, "--بادئة", PREFIXES,
                                   "--هدف", target, "--ناتج", out], capture_output=True, timeout=TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return d, pre, c

    def build(self, src: str, target: str, out: str) -> None:
        assert self._exe
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])

    def check_layouts(self, target: str) -> None:
        d, pre, c = self.prepare(target)
        with open(pre, encoding="utf-8") as handle:
            preprocessed = handle.read()
        lines: "list[str]" = []
        seen: "set[str]" = set()
        imports = []
        for header in HEADERS:
            module = "w_%s" % header[:-2]
            imports.append("هات %s" % module)
            with open(os.path.join(d, module + ".عين"), encoding="utf-8") as handle:
                text = handle.read()
            for kind, name, body in re.findall(r"^(?:@[^\n]*\n)?عام (نوع|اتحاد) (\w+) \{ (.*) \}$", text, re.M):
                if name.startswith("__anon") or name in seen:
                    continue
                seen.add(name)
                attr = r"(?:__attribute__\s*\(\(.*?\)\)\s*)?"
                if re.search(r"\bstruct\s+%s%s\b" % (attr, name), preprocessed):
                    spelled = "struct " + name
                elif re.search(r"\bunion\s+%s%s\b" % (attr, name), preprocessed):
                    spelled = "union " + name
                else:
                    spelled = name
                lines.append('    اطبع("S|%s|{@حجم(%s.%s)}|{@محاذاة(%s.%s)}")' % (spelled, module, name, module, name))
                for field in re.findall(r"عام (\w+):", body):
                    if field.startswith("__anon") or field.startswith("__bits"):
                        continue
                    lines.append('    اطبع("O|%s|%s|{@إزاحة(%s.%s، %s)}")' % (spelled, field, module, name, field))
            for name in re.findall(r"^عام ثابت ((?:%s)\w*):" % PREFIXES, text, re.M):
                if name not in seen:
                    seen.add(name)
                    lines.append('    اطبع("C|%s|{%s.%s}")' % (name, module, name))
        for must in ("_SYSTEM_INFO", "_CONTEXT", "_OVERLAPPED", "_WIN32_FIND_DATAW", "_MEMORY_BASIC_INFORMATION",
                     "_IMAGE_OPTIONAL_HEADER64", "_M128A"):
            self.assertIn(must, seen)
        # `#pragma pack` و`aligned` لازم يكونوا اتكتبوا فعلا، مش بس اتحسبوا.
        with open(os.path.join(d, "w_winnt.عين"), encoding="utf-8") as handle:
            winnt = handle.read()
        self.assertGreater(winnt.count("@مضغوط("), 10)
        self.assertIn("@محاذاة(16)", winnt)
        prog = os.path.join(d, "layout.عين")
        with open(prog, "w", encoding="utf-8") as handle:
            handle.write("\n".join(imports) + "\n\nدالة ابدأ() {\n" + "\n".join(lines) + "\n}\n")
        image = os.path.join(d, "layout.exe")
        self.build(prog, target, image)
        ran = subprocess.run([image], capture_output=True, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        checks = []
        for row in ran.stdout.decode("utf-8").splitlines():
            parts = row.split("|")
            if parts[0] == "S":
                checks.append('_Static_assert(sizeof(%s) == %s, "%s");' % (parts[1], parts[2], parts[1]))
                checks.append('_Static_assert(_Alignof(%s) == %s, "align %s");' % (parts[1], parts[3], parts[1]))
            elif parts[0] == "O":
                checks.append('_Static_assert(offsetof(%s, %s) == %s, "%s.%s");'
                              % (parts[1], parts[2], parts[3], parts[1], parts[2]))
            elif parts[0] == "C":
                checks.append('_Static_assert((long long)(%s) == %sLL, "%s");' % (parts[1], parts[2], parts[1]))
        self.assertGreater(len(checks), 400)
        checks_c = os.path.join(d, "checks.c")
        with open(checks_c, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("#define WIN32_LEAN_AND_MEAN\n#include <stddef.h>\n#include <windows.h>\n")
            handle.write("\n".join(checks) + "\n")
        done = subprocess.run(["clang", *self.cflags(target), "-std=c11", "-fsyntax-only", "-ferror-limit=0", checks_c],
                              capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:4000])

    def test_layouts_arm64(self) -> None:
        self.check_layouts("arm64")

    def test_layouts_x64(self) -> None:
        self.check_layouts("x64")

    def check_calls(self, target: str) -> None:
        d, _pre, _c = self.prepare(target)
        prog = os.path.join(d, "calls.عين")
        with open(prog, "w", encoding="utf-8") as handle:
            handle.write(RUNTIME)
        image = os.path.join(d, "calls.exe")
        self.build(prog, target, image)
        written = os.path.join(d, "out.txt")
        missing = os.path.join(d, "no-such-dir", "x.txt")
        proc = subprocess.Popen([image, written, missing], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = proc.communicate(timeout=120)
        self.assertEqual(proc.returncode, 0, err.decode("utf-8", "replace"))
        text = out.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(text, "pid %d\npage 4096 cpus %d\nwrote 1 15\nmem 42 1\nqpc صح\nerr 3\n"
                         % (proc.pid, os.cpu_count()))
        with open(written, "rb") as handle:
            self.assertEqual(handle.read(), b"ahlan min 3ein\n")

    def test_calls_arm64(self) -> None:
        self.check_calls("arm64")

    def test_calls_x64(self) -> None:
        self.check_calls("x64")


if __name__ == "__main__":
    unittest.main()
