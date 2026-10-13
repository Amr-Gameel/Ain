"""صفات العمليات (٠٤ §٧، ٠٧ §٢): «+ - * / %» و«س[ي]» على أنواع المستخدم — نفس الخرج على كل طريق بيشتغل هنا.

المدقق بيربط العملية وقت الفحص بنداء عادي: ``أ + ب`` بتبقى ``أ.اجمع(ب)`` (``جمع``/``طرح``/``ضرب``/``قسمة``/``باقي``)،
و``س += ص`` بتبقى ``س = س + ص``، و``س[ي]`` بتبقى ``*س.عند(ي)`` (``فهرسة[م]``) وبتترقّى لـ``عند_متغير`` لما المكان
يتكتب فيه. الخلفيات ما بتعرفش إن فيه عملية اتربطت، فالحَكَم هنا إن الخرج واحد على كل طريق. والأرقام المدمجة عملياتها
بتفضل تعليمة ماكينة، والمكتبة المتجمّدة (``bootstrap/مكتبة٠``) مافيهاش الصفات دي فالربط مش موجود هناك خالص.

البرنامجين ``مترجم/اختبارات/صفات/40_حساب_بصفة.عين`` و``41_فهرسة_بصفة.عين`` (ومعاهم ``34_إسناد_بيستهلك_هدفه.عين``:
الإسناد اللي يمينه بيستهلك هدفه، وهو اللي ``+=`` على نوع بيتنضف بتنزل له) خرجهم مكتوب في راسهم، وبيتقارن بيه
على: arm64 بالشجرة وبـ‎-O1، و``واسم٣٢`` تحت node (بالاتنين)، و``ريسك٣٢`` و``أرم٣٢`` و``أرم٣٢-م٠`` تحت QEMU
(بالاتنين)؛ وx64 (لينكس) بيتبني بالاتنين من غير رفض — مفيش مضيف x64 هنا يشغّله. وطريق سي في ``test_c_corpus``
(بيلف على كل مجلدات ``مترجم/اختبارات``).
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
FROZEN_LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")
SUITE = os.path.join(PROJECT, "مترجم", "اختبارات", "صفات")
#: برامج الحزمة دي جوّه مجلد «صفات» (اللي الاختبارات الفارقة مع المرحلة صفر بتتخطّاه بالاسم).
NAMES = ("40_حساب_بصفة.عين", "41_فهرسة_بصفة.عين", "34_إسناد_بيستهلك_هدفه.عين")
WASI_HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
HOST = ["--هدف", "ماك-arm64"] if sys.platform == "darwin" else []
OUT = "// يطلع: "

REFUSED = """\
نوع عادي {
    عام س: ص٦٤
}

نوع متجه {
    عام س: ص٦٤
}

طبّق جمع على متجه {
    دالة اجمع(ده، تاني: متجه): متجه { رجّع متجه { س: ده.س + تاني.س } }
}

نوع حلقة {
    عام خ: [٣]ص٦٤
}

طبّق فهرسة[مقاس] على حلقة {
    نوع ناتج = ص٦٤
    دالة عند(&ثابت ده، م: مقاس): &ثابت ص٦٤ { رجّع &ده.خ[م] }
    دالة عند_متغير(&ده، م: مقاس): &ص٦٤ { رجّع &ده.خ[م] }
}

دالة اعمل(): حلقة { رجّع حلقة { خ: [١، ٢، ٣] } }
دالة رقم(): مقاس { رجّع ١ }
دالة غيّر(ر: &ص٦٤) { *ر = ٠ }
دالة من_ورا_ثابت(ح: &ثابت حلقة) { ح[٠] = ١ }

دالة ابدأ() {
    خلي ع = عادي { س: ١ }
    خلي أ = متجه { س: ١ }
    خلي ب١ = ع + ع
    خلي ب٢ = أ - أ
    خلي ب٣ = أ + ٥
    خلي ب٤ = ٥ + أ
    خلي ب٥ = أ +% أ
    خلي ب٦ = -أ
    خلي ث = حلقة { خ: [٥، ٦، ٧] }
    ث[٠] = ١
    غيّر(&ث[١])
    خلي ب٧ = ث["نص"]
    خلي ب٨ = ع[٠]
    خلي ب٩ = اعمل()[١]
    حط م = حلقة { خ: [٥، ٦، ٧] }
    م[٠] = "نص"
    حط ق: [٢]متجه = [أ، أ]
    ق[رقم()] += أ
    ق[٠] -= أ
}
"""
#: (سطر، التشخيص بالحرف) — نوع من غير الصفة، وصفة تانية، وطرف مش من النوع، والمدمج على الشمال، والعمليات اللي
#: مالهاش صفة (`+%` والسالب)، والكتابة من غير `حط` ومن ورا `&ثابت`، وفهرس بنوع غلط، ونوع ما بيتفهرسش، وقيمة مؤقتة،
#: وقيمة بنوع غلط، و`+=` على هدف فيه نداء، و`-=` على نوع عنده `جمع` بس.
REFUSALS = [
    (26, "«ح» معرّف بـ «خلي» فمش بيتغير"),
    (31, "النوع مش مظبوط: مستني «رقم» ولقيت «برنامج.عادي» (type mismatch)"),
    (32, "النوع مش مظبوط: مستني «رقم» ولقيت «برنامج.متجه» (type mismatch)"),
    (33, "النوع مش مظبوط في الوسيط: مستني «برنامج.متجه» ولقيت «ص٦٤» (type mismatch)"),
    (34, "النوع مش مظبوط: مستني «رقم» ولقيت «برنامج.متجه» (type mismatch)"),
    (35, "النوع مش مظبوط: مستني «عدد صحيح» ولقيت «برنامج.متجه» (type mismatch)"),
    (36, "النوع مش مظبوط في «-»: مستني «رقم» ولقيت «برنامج.متجه» (type mismatch)"),
    (38, "«ث» معرّف بـ «خلي» فمش بيتغير"),
    (39, "النوع مش مظبوط في الوسيط: مستني «&ص٦٤» ولقيت «&ثابت ص٦٤» (type mismatch)"),
    (40, "النوع مش مظبوط في الوسيط: مستني «مقاس» ولقيت «نص» (type mismatch)"),
    (41, "«برنامج.عادي» مش بيتفهرس (indexing)"),
    (42, "فهرسة قيمة مؤقتة من «برنامج.حلقة»: «فهرسة» بتاخد المفهرَس بمرجع، والقيمة دي مالهاش مكان"),
    (44, "النوع مش مظبوط في الإسناد: مستني «ص٦٤» ولقيت «نص» (type mismatch)"),
    (46, "«+=» على نوع عمليته بصفة محتاجة هدف بسيط: اسم أو حقل أو فهرس باسم أو برقم"),
    (47, "النوع مش مظبوط: مستني «رقم» ولقيت «برنامج.متجه» (type mismatch)"),
]

#: على المكتبة المتجمّدة الصفات مش موجودة: الربط مش بيحصل، والرفض هو رفض عين-٠ القديم بالحرف.
FROZEN = """\
نوع متجه {
    عام س: ص٦٤
}

دالة ابدأ() {
    خلي أ = متجه { س: ١ }
    خلي ب = أ + أ
    خلي ج = أ[٠]
}
"""
FROZEN_REFUSALS = [
    (7, "النوع مش مظبوط: مستني «رقم» ولقيت «برنامج.متجه» (type mismatch)"),
    (8, "«برنامج.متجه» مش بيتفهرس (indexing)"),
]


def programs() -> "list[str]":
    return [os.path.join(SUITE, name) for name in NAMES]


def expected(program: str) -> str:
    with open(program, encoding="utf-8") as handle:
        return "".join(line[len(OUT):] for line in handle if line.startswith(OUT))


class OperatorTraits(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-optraits-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, program: str, out: str, *flags: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, out)
        done = subprocess.run([self._exe, "ابني", program, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags,
                               "--ناتج", path], capture_output=True, timeout=600)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return path

    def check(self, program: str, done: "subprocess.CompletedProcess[bytes]") -> None:
        self.assertEqual((expected(program), 0),
                         (done.stdout.decode("utf-8").replace("\r\n", "\n"), done.returncode))

    def test_corpus_is_there(self) -> None:
        for program in programs():
            self.assertTrue(expected(program), program)

    def test_native(self) -> None:
        for index, program in enumerate(programs()):
            for flags in ((), ("-O1",)):
                with self.subTest(program=os.path.basename(program), flags=flags):
                    image = self.build(program, "a%d%d.exe" % (index, len(flags)), *HOST, *flags)
                    self.check(program, subprocess.run([image], capture_output=True, timeout=60))

    @unittest.skipUnless(shutil.which("node"), "مفيش node")
    def test_wasm(self) -> None:
        for index, program in enumerate(programs()):
            for flags in ((), ("-O1",)):
                with self.subTest(program=os.path.basename(program), flags=flags):
                    module = self.build(program, "w%d%d.wasm" % (index, len(flags)), "--هدف", "واسم٣٢", *flags)
                    self.check(program, subprocess.run(["node", "--no-warnings", WASI_HOST, module],
                                                       capture_output=True, timeout=120))

    def test_rows32(self) -> None:
        rows = (("ريسك٣٢", "qemu-system-riscv32", ["-M", "virt", "-bios", "none"]),
                ("أرم٣٢", "qemu-system-arm", ["-M", "mps2-an385"]),
                ("أرم٣٢-م٠", "qemu-system-arm", ["-M", "mps2-an385"]))
        for index, program in enumerate(programs()):
            for row_index, (row, binary, machine) in enumerate(rows):
                for flags in ((), ("-O1",)):
                    with self.subTest(program=os.path.basename(program), row=row, flags=flags):
                        exe = qemu(binary)
                        if not exe:
                            self.skipTest("مفيش " + binary)
                        elf = self.build(program, "r%d%d%d.elf" % (index, row_index, len(flags)), "--هدف", row,
                                         *flags)
                        self.check(program, subprocess.run(
                            [exe, *machine, "-kernel", elf, "-display", "none", "-monitor", "none", "-serial",
                             "null", "-semihosting-config", "enable=on,target=native"],
                            capture_output=True, timeout=300))

    def test_x64_builds(self) -> None:
        """x64 بالطريقين بيتبني من غير رفض (التشغيل محتاج مضيف x64)."""
        for index, program in enumerate(programs()):
            for flags in ((), ("-O1",)):
                with self.subTest(program=os.path.basename(program), flags=flags):
                    image = self.build(program, "x%d%d" % (index, len(flags)), "--هدف", "لينكس-x64", *flags)
                    self.assertGreater(os.path.getsize(image), 0)

    def refusals(self, source: str, library: str) -> "list[tuple[int, str]]":
        assert self._tmp
        path = os.path.join(self._tmp.name, "برنامج.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        done = subprocess.run([self._exe, "افحص", path, "--مكتبة", library], capture_output=True, timeout=300)
        self.assertEqual(1, done.returncode, done.stderr.decode("utf-8", "replace"))
        lines = [line.split("برنامج.عين:", 1)[1] for line in done.stderr.decode("utf-8").splitlines()
                 if ": خطأ: " in line]
        return [(int(line.split(":")[0]), line.split(": خطأ: ", 1)[1]) for line in lines]

    def test_refusals(self) -> None:
        self.assertEqual(REFUSALS, self.refusals(REFUSED, LIBRARY))

    def test_frozen_library_has_no_binding(self) -> None:
        self.assertEqual(FROZEN_REFUSALS, self.refusals(FROZEN, FROZEN_LIBRARY))


if __name__ == "__main__":
    unittest.main()
