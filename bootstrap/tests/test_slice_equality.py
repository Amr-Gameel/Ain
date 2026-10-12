"""«==» و«≠» على شرايح عنصرها مش بايت (باقي عسقل ط-٥) — نفس الخرج على كل طريق بيشتغل هنا.

شرايح البايتات كانت بتتقارن بالبايت زي ``نص``، وأي شريحة تانية كانت بتترفض («مفيهاش «==» في عين-٠»). دلوقتي
المقارنة عنصر بعنصر بـ``==`` بتاعة العنصر نفسه: المدقق بيربطها بـ``صفات.شرايح_متساوية[ت]`` متخصّصة على العنصر،
بنفس حل «مقارنة بصفة»، فالخلفيات كلها بتطلّعها نداء عادي. والعنصر اللي مالوش ``==`` (نوع من غير ``متساوي``) لسه
مرفوض، والترتيب (``<``) مش متعرّف على الشرايح خالص.

البرنامج ``مترجم/اختبارات/نصوص/41_مساواة_شرايح.عين`` (أعداد بعروضها، ومنطقي، وحروف، واتحاد من غير حمولة،
وعشري بـ``مش_رقم`` و``-٠``، ونصوص، ونوع بيطبّق ``متساوي``، وشرايح جوّه شرايح، وثابتة مع متغيّرة) خرجه مكتوب في
راسه، وبيتقارن بيه على: arm64 بالشجرة وبـ‎-O1، و``واسم٣٢`` تحت node (بالاتنين)، و``ريسك٣٢`` و``أرم٣٢`` و``أرم٣٢-م٠``
تحت QEMU؛ وx64 (لينكس) بيتبني بالاتنين من غير رفض — مفيش مضيف x64 هنا يشغّله. وطريق سي في ``test_c_corpus``.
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

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
PROGRAM = os.path.join(PROJECT, "مترجم", "اختبارات", "نصوص", "41_مساواة_شرايح.عين")
WASI_HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
HOST = ["--هدف", "ماك-arm64"] if sys.platform == "darwin" else []
OUT = "// يطلع: "

REFUSED = """\
نوع علبة {
    ق: ص٦٤
}

دالة ابدأ() {
    خلي أ: [٢]علبة = [علبة { ق: ١ }، علبة { ق: ٢ }]
    لو أ[..] == أ[..] { اطبع("؟") }
    لو أ[..] ≠ أ[..] { اطبع("؟") }
    خلي ج: []ثابت بايت = "أ".بايتات()
    لو ج < ج { اطبع("؟") }
    خلي د: [٢]ص٦٤ = [١، ٢]
    لو د[..] < د[..] { اطبع("؟") }
    خلي هـ: [٢]ع٦٤ = [١٫٠، ٢٫٠]
    لو د[..] == هـ[..] { اطبع("؟") }
}
"""
#: (سطر، التشخيص بالحرف) — العنصر اللي مالوش «==»، والترتيب، وعنصرين مختلفين.
REFUSALS = [
    (7, "«[]ثابت برنامج.علبة» مفيهاش «==» في عين-٠"),
    (8, "«[]ثابت برنامج.علبة» مفيهاش «≠» في عين-٠"),
    (10, "«[]ثابت ط٨» مفيهاش «<» في عين-٠"),
    (12, "«[]ثابت ص٦٤» مفيهاش «<» في عين-٠"),
    (14, "النوع مش مظبوط: مستني «[]ثابت ص٦٤» ولقيت «[]ثابت ع٦٤» (type mismatch)"),
]


def expected() -> str:
    with open(PROGRAM, encoding="utf-8") as handle:
        return "".join(line[len(OUT):] for line in handle if line.startswith(OUT))


class SliceEquality(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-sliceeq-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, out: str, *flags: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, out)
        done = subprocess.run([self._exe, "ابني", PROGRAM, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags,
                               "--ناتج", path], capture_output=True, timeout=600)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return path

    def check(self, done: "subprocess.CompletedProcess[bytes]") -> None:
        self.assertEqual((expected(), 0), (done.stdout.decode("utf-8").replace("\r\n", "\n"), done.returncode))

    def test_native(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                image = self.build("a%d.exe" % len(flags), *HOST, *flags)
                self.check(subprocess.run([image], capture_output=True, timeout=60))

    @unittest.skipUnless(shutil.which("node"), "مفيش node")
    def test_wasm(self) -> None:
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                module = self.build("w%d.wasm" % len(flags), "--هدف", "واسم٣٢", *flags)
                self.check(subprocess.run(["node", "--no-warnings", WASI_HOST, module], capture_output=True,
                                          timeout=120))

    def test_rows32(self) -> None:
        rows = (("ريسك٣٢", "qemu-system-riscv32", ["-M", "virt", "-bios", "none"]),
                ("أرم٣٢", "qemu-system-arm", ["-M", "mps2-an385"]),
                ("أرم٣٢-م٠", "qemu-system-arm", ["-M", "mps2-an385"]))
        for index, (row, binary, machine) in enumerate(rows):
            with self.subTest(row=row):
                exe = qemu(binary)
                if not exe:
                    self.skipTest("مفيش " + binary)
                elf = self.build("r%d.elf" % index, "--هدف", row, "-O1")
                self.check(subprocess.run([exe, *machine, "-kernel", elf, "-display", "none", "-monitor", "none",
                                           "-serial", "null", "-semihosting-config", "enable=on,target=native"],
                                          capture_output=True, timeout=300))

    def test_x64_builds(self) -> None:
        """x64 بالطريقين بيتبني من غير رفض (التشغيل محتاج مضيف x64)."""
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                image = self.build("x%d" % len(flags), "--هدف", "لينكس-x64", *flags)
                self.assertGreater(os.path.getsize(image), 0)

    def test_refusals(self) -> None:
        assert self._tmp
        path = os.path.join(self._tmp.name, "برنامج.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(REFUSED)
        done = subprocess.run([self._exe, "افحص", path, "--مكتبة", LIBRARY], capture_output=True, timeout=300)
        self.assertEqual(1, done.returncode)
        lines = [line.split("برنامج.عين:", 1)[1] for line in done.stderr.decode("utf-8").splitlines()
                 if ": خطأ: " in line]
        got = [(int(line.split(":")[0]), line.split(": خطأ: ", 1)[1]) for line in lines]
        self.assertEqual(REFUSALS, got)


if __name__ == "__main__":
    unittest.main()
