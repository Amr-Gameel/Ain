"""M14 — the compiler as a WASI module, rebuilding itself to a fixpoint under node.

The plan's acceptance for ``واسم٣٢`` asks that ``عين.wasm`` compile ``مترجم/`` under
a WASI host to the bytes of the native compiler.  This is how that is shown.

How the compiler gets to WASI
-----------------------------
Exactly the Linux story (``test_linux_selfhost.py``): the compiler is written
against ``bootstrap/مكتبة٠``, which is frozen, so ``--تراكب bootstrap/تراكب_واسي``
replaces ``نظام``/``ذاكرة``/``نظام.ملفات`` with the surfaced copies, gives
``نظام.مضيف`` a single ``@على(واسي)`` line over ``نظام.واسي`` (a byte copy of the
library's), and swaps the compiler's ``منصة`` for a WASI one (no exe path, no
spawning; directories through ``fd_readdir``).  The host is ``c32/wasi_host.mjs``,
a small WASI preview 1 over node:fs -- node's own ``node:wasi`` answers
``fd_readdir`` with ENOSYS on Windows, and the compiler lists directories to find
modules.  Paths inside the module are relative to the preopened directory, so
the chain runs in a scratch directory holding a junction to the project.

What is checked
---------------
1. The overlay copies still match their originals, and its surface is the shipped one.
2. ``عين١`` (stage 0 -> native) builds the compiler for ``واسم٣٢`` (``و١``); under
   node ``و١`` builds ``و٢``, and ``و٢`` builds ``و٣``: ``و٢ == و٣`` byte for byte.
   (``و١`` differs from them only because a Windows host embedded absolute
   Windows paths in its trap messages.)
3. ``و٣`` builds a program for arm64 and for ``واسم٣٢``; both run and print.
4. ``و٣`` builds the **native arm64 compiler** (``أ``); ``أ`` builds the compiler
   natively (``ب``), and ``ب`` is byte-identical to what ``عين١`` builds -- the
   compiler that went through our wasm backend and ran on node produced a
   compiler indistinguishable from the native one.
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
LIBRARY0 = os.path.join(BOOTSTRAP, "مكتبة٠")
OVERLAY = os.path.join(BOOTSTRAP, "تراكب_واسي")
LINUX_OVERLAY = os.path.join(BOOTSTRAP, "تراكب_لينكس")
#: الصورة الأصلية للمضيف اللي الاختبار بيشغّله: ويندوز arm64 (الافتراضي)، وعلى الماك `ماك-arm64` — والمترجم نفسه
#: بتراكب ماك (مكتبة٠ نظامها ويندوز). اللي بيتكتب من node (WASI) مالوش بت التشغيل، فبيتحط بعده.
ON_MAC = sys.platform == "darwin"
HOST_TARGET = ("--هدف", "ماك-arm64") if ON_MAC else ()
HOST_SELF = ("--تراكب", os.path.join(BOOTSTRAP, "تراكب_ماك"), "--هدف", "ماك-arm64") if ON_MAC else ()
HOST_SELF_REL = ("--تراكب", "ain/bootstrap/تراكب_ماك", "--هدف", "ماك-arm64") if ON_MAC else ()
HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
TIMEOUT = 1800.0
HELLO = 'دالة ابدأ() {\n    اطبع("أهلا من مترجم عين شغال على واسي {٦ * ٧}")\n}\n'


def for_library0(text: str) -> str:
    """النسخة زي ما التراكب بيشيلها: `مكتبة٠` المتجمّدة فيها `مخصص` نوع مش صفة، فـ`&أي مخصص` بتبقى `&مخصص`."""
    return text.replace("&أي مخصص", "&مخصص")


class OverlayCopies(unittest.TestCase):
    def test_the_alternative_matches_the_library(self) -> None:
        with open(os.path.join(LIBRARY, "نظام", "واسي.عين"), encoding="utf-8") as handle:
            shipped = for_library0(handle.read())
        with open(os.path.join(OVERLAY, "مكتبة", "نظام", "واسي.عين"), encoding="utf-8") as handle:
            overlay = handle.read()
        self.assertTrue(overlay == shipped, "نسخة التراكب من واسي.عين اتفرقت عن المكتبة")

    @staticmethod
    def _surface_elements(path: str) -> "list[str]":
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        return [ln.rstrip() for ln in lines
                if ln.strip() and not ln.lstrip().startswith("//") and "هات" not in ln]

    def test_the_surface_is_the_shipped_one_with_one_selector(self) -> None:
        shipped = [for_library0(e) for e in self._surface_elements(os.path.join(LIBRARY, "نظام", "مضيف.عين"))]
        overlay = self._surface_elements(os.path.join(OVERLAY, "مكتبة", "نظام", "مضيف.عين"))
        self.assertEqual(overlay, shipped)
        with open(os.path.join(OVERLAY, "مكتبة", "نظام", "مضيف.عين"), encoding="utf-8") as handle:
            selectors = [ln for ln in handle.read().split("\n") if ln.startswith("@على")]
        self.assertEqual(selectors, ["@على(واسي) هات نظام.واسي"])

    def test_the_replaced_files_are_the_linux_overlay_ones(self) -> None:
        """نفس نسخ تراكب لينكس بالحرف إلا جملتين في التعليق اللي فوق بيقولوا النظام."""
        for rel in ("نظام.عين", "ذاكرة.عين", os.path.join("نظام", "ملفات.عين")):
            with open(os.path.join(LINUX_OVERLAY, "مكتبة", rel), encoding="utf-8") as handle:
                linux = handle.read()
            with open(os.path.join(OVERLAY, "مكتبة", rel), encoding="utf-8") as handle:
                wasi = handle.read()
            linux = linux.replace("**نسخة لينكس — تراكب.**", "**نسخة واسي — تراكب.**", 1)
            linux = linux.replace("بـ`نظام.لينكس` لما الهدف لينكس", "بـ`نظام.واسي` لما الهدف واسي", 1)
            self.assertEqual(wasi, linux, rel)


class SelfHostOnNode(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("مفيش node")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-wasi-self-", ignore_cleanup_errors=True)
        cls.native = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        # المسارات جوه الوحدة نسبية للمجلد المفتوح: وصلة للمشروع جوه مجلد الشغل.
        cls.work = os.path.join(cls._tmp.name, "شغل")
        os.makedirs(cls.work)
        # وصلة (junction) على ويندوز، ورابط رمزي على ماك ولينكس.
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(cls.work, "ain"), PROJECT],
                           check=True, capture_output=True)
        else:
            os.symlink(PROJECT, os.path.join(cls.work, "ain"))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            junction = os.path.join(cls.work, "ain")
            # الوصلة/الرابط بس، مش المشروع — وقبل التنضيف عشان ما يمشيش جوّاه.
            if os.path.islink(junction):
                os.unlink(junction)
            elif os.path.isdir(junction):
                os.rmdir(junction)
            cls._tmp.cleanup()

    def node(self, module: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["node", HOST, module, *args], capture_output=True, timeout=TIMEOUT, cwd=self.work)

    def wasi_build(self, compiler: str, out: str, *extra: str) -> None:
        done = self.node(compiler, "ابني", "ain/مترجم/عين.عين", "--مكتبة", "ain/bootstrap/مكتبة٠", *extra,
                         "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])

    def test_the_chain(self) -> None:
        w1 = os.path.join(self.work, "و١.wasm")
        done = subprocess.run([self.native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                               "--هدف", "واسم٣٢", "--ناتج", w1], capture_output=True, timeout=TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        overlay = ("--تراكب", "ain/bootstrap/تراكب_واسي", "--هدف", "واسم٣٢")
        self.wasi_build("و١.wasm", "و٢.wasm", *overlay)
        self.wasi_build("و٢.wasm", "و٣.wasm", *overlay)
        with open(os.path.join(self.work, "و٢.wasm"), "rb") as a, open(os.path.join(self.work, "و٣.wasm"), "rb") as b:
            self.assertEqual(a.read(), b.read(), "و٢ ≠ و٣")

        # برنامج بالمترجم اللي على node، لـarm64 ولواسم٣٢.
        with open(os.path.join(self.work, "أهلا.عين"), "w", encoding="utf-8") as handle:
            handle.write(HELLO)
        expected = "أهلا من مترجم عين شغال على واسي 42\n".encode("utf-8")
        done = self.node("و٣.wasm", "ابني", "أهلا.عين", "--مكتبة", "ain/مكتبة", *HOST_TARGET, "--ناتج", "أهلا.exe")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        os.chmod(os.path.join(self.work, "أهلا.exe"), 0o755)
        ran = subprocess.run([os.path.join(self.work, "أهلا.exe")], capture_output=True, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.replace(b"\r\n", b"\n")), (0, expected))
        done = self.node("و٣.wasm", "ابني", "أهلا.عين", "--مكتبة", "ain/مكتبة", "--هدف", "واسم٣٢",
                         "--ناتج", "أهلا.wasm")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ran = self.node("أهلا.wasm")
        self.assertEqual((ran.returncode, ran.stdout), (0, expected))

        # المترجم الأصلي من المترجم اللي على node، وبعدين بيبني نفسه أصلي زي عين١ بالظبط.
        self.wasi_build("و٣.wasm", "أ.exe", *HOST_SELF_REL)
        native_a = os.path.join(self.work, "أ.exe")
        os.chmod(native_a, 0o755)
        b = os.path.join(self.work, "ب.exe")
        n = os.path.join(self.work, "ن.exe")
        for compiler, out in ((native_a, b), (self.native, n)):
            done = subprocess.run([compiler, "ابني", ENTRY, "--مكتبة", LIBRARY0, *HOST_SELF, "--من_غير_مخزن",
                                   "--ناتج", out],
                                  capture_output=True, timeout=TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        with open(b, "rb") as fb, open(n, "rb") as fn:
            self.assertEqual(fb.read(), fn.read(), "المترجم اللي اتبنى على node بيطلّع بايتات غير الأصلي")

    def test_the_O1_compiler_builds_the_same_module(self) -> None:
        """١٧-هـ: المترجم لواسم٣٢ بـ‎-O1 (آلاف الدوال من التمثيل المنخفض بعد التضمين والتبسيط) على node بيبني
        المترجم لواسم٣٢ بنفس البايتات اللي المترجم بـ‎-O0 بيبنيها."""
        for name, flags in (("م٠.wasm", ()), ("م١.wasm", ("-O1",))):
            # `عين_احصاء_واسم`: كام دالة طلعت من التمثيل المنخفض — ولا واحدة رجعت للطريق القديم.
            done = subprocess.run([self.native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                                   "--هدف", "واسم٣٢", *flags, "--من_غير_مخزن", "--ناتج",
                                   os.path.join(self.work, name)], capture_output=True, timeout=TIMEOUT,
                                  env={**os.environ, "عين_احصاء_واسم": "1"})
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
            if flags:
                self.assertIn("و0 من القديم", done.stderr.decode("utf-8", "replace"),
                              "دوال رجعت للطريق القديم")
                # والتحكّم مبني (loop/block/if) في كل دالة فيها أكتر من كتلة — مفيش رسم مش قابل للاختزال.
                self.assertIn("و0 بالتوزيع", done.stderr.decode("utf-8", "replace"), "دوال طلعت بالتوزيع")
        overlay = ("--تراكب", "ain/bootstrap/تراكب_واسي", "--هدف", "واسم٣٢")
        self.wasi_build("م٠.wasm", "ن٠.wasm", *overlay)
        self.wasi_build("م١.wasm", "ن١.wasm", *overlay)
        with open(os.path.join(self.work, "ن٠.wasm"), "rb") as a, open(os.path.join(self.work, "ن١.wasm"), "rb") as b:
            self.assertEqual(a.read(), b.read(), "مترجم ‎-O1 بيطلّع وحدة غير مترجم ‎-O0")


if __name__ == "__main__":
    unittest.main()
