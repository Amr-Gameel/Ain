"""المتجهات (M17 ١٧-ج) واصطلاح الوسايط (١٧-ز): ``مترجم/اختبارات/متجهات/`` و``اصطلاح/`` على arm64، والاصطلاح
كمان على لينكس x64 (بيشتغل على ``ainbox`` لو بيرد).

كل برنامج بيتبني تلات مرات — ‎-O0، و‎-O1، و‎-O1 ``--من_غير المتجهات`` — والتلاتة لازم يطلّعوا خرج ``// يطلع:``
بالحرف (البتات كمان: البرامج بتطبع بتات العشري ومعاها NaN بحمولتين). وعشان الاختبار ما يعدّيش والمرور مش
شغّال أصلا، الصورة بتاعة ‎-O1 لازم يبقى فيها ``STR Qt, [Xn]`` (كلمة ‎0x3D8…‎) أكتر من الصورة اللي المرور مقفول فيها.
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

from test_programs import Expectations, can_run, can_run_pe, normalize  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITE = os.path.join(PROJECT, "مترجم", "اختبارات", "متجهات")
#: برامج الاصطلاح: نفس الخرج بالكلمات ومن غيرها، وعلى x64 كمان.
CONVENTION = os.path.join(PROJECT, "مترجم", "اختبارات", "اصطلاح")


def neon_stores(image: str) -> int:
    """عدد كلمات ``STR Qt, [Xn, #imm]`` على حدود ٤ بايت."""
    data = open(image, "rb").read()
    count = 0
    for off in range(0, len(data) - 3, 4):
        (word,) = struct.unpack_from("<I", data, off)
        if word & 0xFFC00000 == 0x3D800000:
            count += 1
    return count


class Vectorize(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("محتاج arm64 يشغّل الصور")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-vectorize-")
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build_run(self, entry: str, name: str, *flags: str) -> "tuple[list[str], str]":
        assert self._tmp
        out = os.path.join(self._tmp.name, name + ".exe")
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-1500:])
        run = subprocess.run([out], capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace")[-800:])
        return normalize(run.stdout.decode("utf-8", "replace")), out

    def test_programs(self) -> None:
        names = sorted(n for n in os.listdir(SUITE) if n.endswith(".عين"))
        self.assertGreaterEqual(len(names), 3)
        for i, name in enumerate(names):
            with self.subTest(name):
                entry = os.path.join(SUITE, name)
                expect = Expectations(entry)
                o0, _ = self.build_run(entry, f"{i}o0")
                o1, img1 = self.build_run(entry, f"{i}o1", "-O1")
                off, img_off = self.build_run(entry, f"{i}off", "-O1", "--من_غير", "المتجهات")
                self.assertEqual(o0, expect.stdout)
                self.assertEqual(o1, expect.stdout)
                self.assertEqual(off, expect.stdout)
                self.assertGreater(neon_stores(img1), neon_stores(img_off), "المرور ما اشتغلش على البرنامج ده")

    def test_convention_programs(self) -> None:
        """الشرايح كلمتين: نفس الخرج مع المرور ومن غيره، وعلى x64 (اللي مابيقسمش)."""
        names = sorted(n for n in os.listdir(CONVENTION) if n.endswith(".عين"))
        self.assertGreaterEqual(len(names), 1)
        for i, name in enumerate(names):
            with self.subTest(name):
                entry = os.path.join(CONVENTION, name)
                expect = Expectations(entry)
                rows = [("o0", ()), ("o1", ("-O1",)), ("off", ("-O1", "--من_غير", "الكلمات"))]
                # صورة x64 لويندوز: بتشتغل على ويندوز بس.
                if can_run_pe():
                    rows.append(("x64", ("--هدف", "x64", "-O1")))
                for tag, flags in rows:
                    got, _ = self.build_run(entry, f"conv{i}{tag}", *flags)
                    self.assertEqual(got, expect.stdout, tag)

    def build_only(self, entry: str, name: str, *flags: str) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, name)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-1500:])
        return out

    def test_convention_on_linux_x64(self) -> None:
        """الشرايح كلمتين على لينكس x64 (SysV بيحط الشريحة في رجيسترين زي AAPCS64): صورة ‎-O1 غير اللي الكلمات
        مقفولة فيها (المترجم القديم كان بيطلّعهم زي بعض — الكلمات كانت arm64 بس). ولو ``ainbox`` بيرد، التلاتة
        بيشتغلوا عليه وبيطلّعوا الخرج المتوقع."""
        names = sorted(n for n in os.listdir(CONVENTION) if n.endswith(".عين"))
        host = os.environ.get("AIN_LINUX_HOST", "ainbox")
        probe = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "true"],
                               capture_output=True, timeout=30)
        for i, name in enumerate(names):
            with self.subTest(name):
                entry = os.path.join(CONVENTION, name)
                target = ("--هدف", "لينكس-x64")
                images = {
                    "o0": self.build_only(entry, f"lx{i}o0", *target),
                    "o1": self.build_only(entry, f"lx{i}o1", *target, "-O1"),
                    "off": self.build_only(entry, f"lx{i}off", *target, "-O1", "--من_غير", "الكلمات"),
                }
                with open(images["o1"], "rb") as a, open(images["off"], "rb") as b:
                    self.assertTrue(a.read() != b.read(), "الكلمات ما اشتغلتش على لينكس x64")
                if probe.returncode != 0:
                    continue
                expect = Expectations(entry)
                remote = f"/tmp/ain_conv_{os.getpid()}_{i}"
                subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", host, f"mkdir -p {remote}"], check=True, timeout=60)
                subprocess.run(["scp", "-q", "-o", "BatchMode=yes", *images.values(), f"{host}:{remote}/"],
                               check=True, timeout=120)
                for tag, image in images.items():
                    base = os.path.basename(image)
                    # من غير pty: الـpty بيقلب LF لـCRLF.
                    run = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", host,
                                          f"chmod +x {remote}/{base} && {remote}/{base}"],
                                         capture_output=True, timeout=120)
                    self.assertEqual(run.returncode, 0, tag + ": " + run.stderr.decode("utf-8", "replace")[-800:])
                    self.assertEqual(normalize(run.stdout.decode("utf-8", "replace")), expect.stdout, tag)
                subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", host, f"rm -rf {remote}"], timeout=60)

    def test_fill_loops_become_memset(self) -> None:
        """لفّة الملا (١٧): اللفّة اللي بتكتب بايت ثابت بتبقى نداء ``__ain_memset`` — من الأول، ومن النص، ومن بعد
        الحد، والعدّاد بعدها هو هو. نفس الخرج بـ‎-O0 و‎-O1 ومن غير المرور، والنداءات في مجمّع ‎-O1 بس."""
        entry = os.path.join(HERE, "data", "لفة_ملا.عين")
        expect = Expectations(entry)
        o0, _ = self.build_run(entry, "fill_o0")
        o1, _ = self.build_run(entry, "fill_o1", "-O1")
        off, _ = self.build_run(entry, "fill_off", "-O1", "--من_غير", "المتجهات")
        self.assertEqual(o0, expect.stdout)
        self.assertEqual(o1, expect.stdout)
        self.assertEqual(off, expect.stdout)

        def calls(*flags: str) -> int:
            assert self._tmp
            done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--اطبع_المجمع",
                                   "--ناتج", os.path.join(self._tmp.name, "fill_asm")], capture_output=True, timeout=300)
            return (done.stdout + done.stderr).decode("utf-8", "replace").count("BRANCH26 __ain_memset")

        self.assertEqual(calls("-O1"), 3, "اللفّات التلاتة اللي من غير فخ (من الأول، ومن ٥٠، ومن ١٢٠)")
        self.assertEqual(calls("-O1", "--من_غير", "المتجهات"), 0)

    def test_nan_payload_order(self) -> None:
        """الحارة بتاخد NaN من المعامل الأول زي العددي على arm64 (البتات نفسها، مش «مش رقم» بس)."""
        entry = os.path.join(HERE, "data", "متجهات_NaN.عين")
        expect = Expectations(entry)
        o0, _ = self.build_run(entry, "nan_o0")
        o1, img = self.build_run(entry, "nan_o1", "-O1")
        self.assertEqual(o0, expect.stdout)
        self.assertEqual(o1, expect.stdout)
        self.assertGreater(neon_stores(img), 0)
        # ونفس البتات على x64 بالمولّدين (الحمولة بتتاخد من المعامل الأول في الاتنين) — صور ويندوز.
        if not can_run_pe():
            return
        for flags in ((["--هدف", "x64"]), (["--هدف", "x64", "-O1"])):
            got, _ = self.build_run(entry, "nan_x64_" + str(len(flags)), *flags)
            self.assertEqual(got, expect.stdout, " ".join(flags))


if __name__ == "__main__":
    unittest.main()
