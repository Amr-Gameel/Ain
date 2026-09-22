"""The compiler hosted on macOS through C: from the source alone to a fixed point (خطة-ماك.md).

How it gets there with nothing carried over
-------------------------------------------
Stage 0 emits Windows arm64 PE images only.  ``bootstrap/إقلاع_ماك`` bridges
that on an Apple Silicon Mac: ``pe_run`` maps the image stage 0 built and binds
its 29 ``kernel32`` imports to POSIX (same CPU, same AAPCS64 for those calls).
That compiler then builds the compiler **through the macOS overlay** --
``--تراكب bootstrap/تراكب_ماك --هدف سي-ماك-arm64`` -- to one C file whose
every OS call is ``libSystem`` (``نظام.ماك``), and the Mac's own clang links it.
From there no shim is involved: the result is an ordinary Mach-O compiler.

What is checked
---------------
1. The overlay copies: ``ماك.عين`` is the library's module with ``&أي مخصص`` ->
   ``&مخصص`` (``مكتبة٠``'s allocator), the surface is the shipped surface with
   one ``@على(ماك)`` line, and the three replaced files are the Linux overlay's,
   byte for byte below their header -- a library module that knew its OS
   would be a bug.
2. A changed signature in the overlay's ``ماك.عين`` breaks the bootstrap build
   by name (the oracle, run before trusting 1).
3. On a Mac: source -> ``م١`` (via ``pe_run``) -> ``م٢.c`` -> ``م٢`` ->
   ``م٣.c``, and ``م٢.c == م٣.c``.  ``م١`` differs from ``م٢`` only in the path
   separator baked into trap messages (its platform module is Windows').
4. ``م٢`` builds the compiler for arm64, x64 and ``لينكس-arm64`` byte-identical
   to ``م٣`` -- the whole compiler ran through clang's code, twice.

The goldens that name ``سي-ماك-arm64`` run natively in ``test_target``'s runner.
"""

from __future__ import annotations

import filecmp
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
from test_target import CLANG_MAC  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_ماك")
LINUX_OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_لينكس")
BRIDGE = os.path.join(PROJECT, "bootstrap", "إقلاع_ماك")
TIMEOUT = 1800.0
#: المترجم بيتعمّق: ٢٥٦ ميجا للخيط الرئيسي (`-stack_size`).
CLANG_COMPILER = ["-O2", "-w", "-fno-sanitize=undefined", "-Wl,-stack_size,0x10000000"]

MAC_BUILD = ["--مكتبة", LIBRARY0, "--تراكب", OVERLAY, "--هدف", "سي-ماك-arm64"]


def for_library0(text: str) -> str:
    """النسخة زي ما التراكب بيشيلها: `مكتبة٠` المتجمّدة فيها `مخصص` نوع مش صفة."""
    return text.replace("&أي مخصص", "&مخصص")


def below_header(text: str) -> str:
    """الوحدة من غير أول تعليق `//!`: التراكبين بيختلفوا في جملة «نسخة لينكس/ماك» بس."""
    lines = text.split("\n")
    i = 0
    while i < len(lines) and lines[i].lstrip("‏").startswith("//!"):
        i += 1
    return "\n".join(lines[i:])


def surface_elements(path: str) -> "list[str]":
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    return [ln.rstrip() for ln in lines if ln.strip() and not ln.lstrip("‏").lstrip().startswith("//") and "هات" not in ln]


def can_run_windows_compiler() -> bool:
    """المرحلة صفر بتبني صورة ويندوز arm64: بتشتغل على ويندوز، أو هنا لو `AIN` مترجم جاهز."""
    return sys.platform == "win32" or bool(os.environ.get("AIN"))


class OverlayCopies(unittest.TestCase):

    def read(self, *parts: str) -> str:
        with open(os.path.join(*parts), encoding="utf-8") as handle:
            return handle.read()

    def test_the_overlay_mac_module_matches_the_library(self) -> None:
        self.assertTrue(self.read(OVERLAY, "مكتبة", "نظام", "ماك.عين") ==
                        for_library0(self.read(LIBRARY, "نظام", "ماك.عين")),
                        "نسخة التراكب من ماك.عين اتفرقت عن المكتبة")

    def test_the_overlay_surface_has_the_shipped_elements(self) -> None:
        shipped = [for_library0(e) for e in surface_elements(os.path.join(LIBRARY, "نظام", "مضيف.عين"))]
        overlay = surface_elements(os.path.join(OVERLAY, "مكتبة", "نظام", "مضيف.عين"))
        self.assertEqual(overlay, shipped)
        lines = [ln for ln in self.read(OVERLAY, "مكتبة", "نظام", "مضيف.عين").split("\n") if ln.startswith("@على")]
        self.assertEqual(lines, ["@على(ماك) هات نظام.ماك"])

    def test_the_replaced_files_are_the_linux_overlays(self) -> None:
        for rel in ("ذاكرة.عين", "نظام.عين", os.path.join("نظام", "ملفات.عين"),
                    os.path.join("نظام", "علم_الخيوط.عين")):
            with self.subTest(rel):
                mac = below_header(self.read(OVERLAY, "مكتبة", rel))
                linux = below_header(self.read(LINUX_OVERLAY, "مكتبة", rel))
                self.assertTrue(mac == linux, "%s في تراكب ماك اتفرق عن تراكب لينكس" % rel)

    def test_the_library_selects_mac(self) -> None:
        lines = [ln for ln in self.read(LIBRARY, "نظام", "مضيف.عين").split("\n") if ln.startswith("@على")]
        self.assertIn("@على(ماك) هات نظام.ماك", lines)


@unittest.skipUnless(can_run_windows_compiler(), "المترجم المبني بالمرحلة صفر صورة ويندوز arm64")
class OverlayMutation(unittest.TestCase):
    """الحَكَم الأول: توقيع مختلف في بديل التراكب لازم يوقّع بناء الإقلاع بالاسم."""

    def test_a_changed_overlay_signature_breaks_the_bootstrap_build(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-mac-mutation-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين.exe")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:4000])
            overlay = os.path.join(d, "تراكب")
            shutil.copytree(OVERLAY, overlay)
            path = os.path.join(overlay, "مكتبة", "نظام", "ماك.عين")
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            self.assertEqual(source.count("عام دالة مضيف_اقفل(مقبض: مقاس) {"), 1)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source.replace("عام دالة مضيف_اقفل(مقبض: مقاس) {", "عام دالة مضيف_اقفل(مقبض: ط٦٤) {"))
            done = subprocess.run([native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", overlay,
                                   "--هدف", "سي-ماك-arm64", "--ناتج", os.path.join(d, "ain.c")],
                                  capture_output=True, timeout=TIMEOUT)
            err = done.stderr.decode("utf-8", "replace")
            self.assertNotEqual(done.returncode, 0, err[-2000:])
            self.assertIn("«مضيف_اقفل» في «نظام.ماك» مش زي تصريحها في السطح «نظام.مضيف»", err)


@unittest.skipUnless(sys.platform == "darwin" and os.uname().machine == "arm64" and shutil.which("clang"),
                     "على ماك arm64 وفيه clang بس")
class MacSelfHost(unittest.TestCase):
    """من المصدر لوحده لنقطة ثابتة على ماك (البند ٣ و٤ فوق)."""

    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-mac-selfhost-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        # المرحلة صفر في نفس العملية (بايثون)، والجسر بـclang.
        cls.stage0 = os.path.join(d, "ain0.exe")
        ok, text = stage0_build(ENTRY, cls.stage0)
        if not ok:
            raise AssertionError("المرحلة صفر مش بتبني المترجم:\n%s" % text[:4000])
        cls.pe_run = os.path.join(d, "pe_run")
        cls.sh([shutil.which("clang"), "-O2", "-w", "-o", cls.pe_run,
                 os.path.join(BRIDGE, "pe_run.c"), os.path.join(BRIDGE, "k32.c")])
        cls.m = {}
        c1 = os.path.join(d, "م١.c")
        cls.sh([cls.pe_run, cls.stage0, "ابني", ENTRY, *MAC_BUILD, "--ناتج", c1])
        cls.m[1] = cls.clang(c1)
        cls.c = {1: c1}
        for n in (2, 3):
            cls.c[n] = os.path.join(d, "م%d.c" % n)
            cls.sh([cls.m[n - 1], "ابني", ENTRY, *MAC_BUILD, "--ناتج", cls.c[n]])
            if n == 2:
                cls.m[2] = cls.clang(cls.c[2])
        cls.m[3] = cls.clang(cls.c[3])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    @classmethod
    def sh(cls, argv: "list[str]") -> None:
        done = subprocess.run(argv, capture_output=True, timeout=TIMEOUT)
        if done.returncode != 0:
            raise AssertionError("%s وقع:\n%s" % (os.path.basename(argv[0]),
                                                  done.stderr.decode("utf-8", "replace")[-3000:]))

    @classmethod
    def clang(cls, source: str) -> str:
        exe = source[: -len(".c")]
        cls.sh([shutil.which("clang"), *CLANG_COMPILER, source, "-o", exe])
        return exe

    def test_it_is_a_mach_o_on_libsystem_only(self) -> None:
        done = subprocess.run(["otool", "-L", self.m[2]], capture_output=True, timeout=60)
        libraries = [ln.strip().split(" ")[0] for ln in done.stdout.decode().splitlines()[1:] if ln.strip()]
        self.assertEqual(libraries, ["/usr/lib/libSystem.B.dylib"])
        with open(self.c[2], encoding="utf-8") as handle:
            self.assertNotIn("kernel32", handle.read())

    def test_it_reaches_a_fixed_point(self) -> None:
        self.assertTrue(filecmp.cmp(self.c[2], self.c[3], shallow=False), "م٢.c ≠ م٣.c")

    def test_the_first_generation_differs_only_in_separators(self) -> None:
        with open(self.c[1], "rb") as handle:
            one = handle.read()
        with open(self.c[2], "rb") as handle:
            two = handle.read()
        # في الـC المسارات بتتكتب أرقام بايتات: «92» (\) عند م١ و«47» (/) عند م٢، وبنفس الطول.
        self.assertEqual(one.replace(b",92,", b",47,"), two.replace(b",92,", b",47,"))

    def test_both_generations_build_the_same_compilers(self) -> None:
        d = self._tmp.name
        for target, extra in (("arm64", []), ("x64", []),
                              ("لينكس-arm64", ["--تراكب", os.path.join(PROJECT, "bootstrap", "تراكب_لينكس")])):
            with self.subTest(target):
                outs = []
                for n in (2, 3):
                    out = os.path.join(d, "%s.%d" % (target, n))
                    self.sh([self.m[n], "ابني", ENTRY, "--مكتبة", LIBRARY0, *extra, "--هدف", target, "--ناتج", out])
                    outs.append(out)
                self.assertTrue(filecmp.cmp(outs[0], outs[1], shallow=False))

    def test_a_program_runs_natively(self) -> None:
        d = self._tmp.name
        src = os.path.join(d, "أهلا.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write('دالة ابدأ() {\n    اطبع("أهلا من ماك")\n}\n')
        c = os.path.join(d, "أهلا.c")
        self.sh([self.m[2], "ابني", src, "--مكتبة", LIBRARY, "--هدف", "سي-ماك-arm64", "--ناتج", c])
        exe = c[: -len(".c")]
        self.sh([shutil.which("clang"), *CLANG_MAC, c, "-o", exe])
        done = subprocess.run([exe], capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.decode("utf-8")), (0, "أهلا من ماك\n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
